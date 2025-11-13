use deltalake::{arrow::array::RecordBatch, datafusion::prelude::SessionContext};
use eyre::Result;
use futures::stream::StreamExt;
use shared::delta_lake::open_read;
use std::sync::Arc;
use tracing::info;

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt().init();
    #[cfg(debug_assertions)]
    {
        match dotenv::dotenv() {
            Ok(path) => tracing::info!("Loaded .env from: {:?}", path),
            Err(_) => tracing::warn!(".env file not found, using system environment variables"),
        }
    }
    deltalake::aws::register_handlers(None);

    // Setup PostgreSQL connection pool
    let database_url = std::env::var("DATABASE_URL").expect("DATABASE_URL must be set");

    let pool = sqlx::postgres::PgPoolOptions::new()
        .max_connections(5)
        .connect(&database_url)
        .await?;

    info!("Connected to PostgreSQL");

    // Open Delta Lake table
    let reader = open_read().await?;
    let ctx = SessionContext::new();
    ctx.register_table("product_catalog", Arc::new(reader))?;

    info!("Reading from Delta Lake...");

    // Filter for today's data only
    let df = ctx
        .sql("SELECT * FROM product_catalog WHERE ingest_date = CURRENT_DATE")
        .await?;
    let mut stream = df.execute_stream().await?;

    let mut total_rows = 0;
    let mut batch_count = 0;
    let mut column_names: Option<Vec<String>> = None;
    let mut ingest_date_col_index: Option<usize> = None; // To skip this column's data

    while let Some(batch_result) = stream.next().await {
        let batch = batch_result?;
        let rows_in_batch = batch.num_rows();
        total_rows += rows_in_batch;
        batch_count += 1;

        // Extract column names from first batch
        if column_names.is_none() {
            let mut names = get_column_names(&batch);

            // FIX: Correct potential typo from source data
            if let Some(pos) = names.iter().position(|name| name == "catagory") {
                info!("Found typo 'catagory', correcting to 'category'");
                names[pos] = "category".to_string();
            }

            // FIX: Find and store index of 'ingest_date' to exclude from insertion
            if let Some(pos) = names.iter().position(|name| name == "ingest_date") {
                info!(
                    "Found 'ingest_date' column at index {}. It will be excluded from insertion.",
                    pos
                );
                ingest_date_col_index = Some(pos);
                names.remove(pos); // Remove from list used for insertion
            }

            column_names = Some(names);
            info!(
                "Detected columns for insertion: {:?}",
                column_names.as_ref().unwrap()
            );
        }

        info!(
            "Processing batch {} with {} rows...",
            batch_count, rows_in_batch
        );

        // Convert Arrow batch → Vec<Vec<Option<String>>>
        let rows = record_batch_to_rows(&batch, ingest_date_col_index)?;

        // Insert into PostgreSQL in chunks to avoid parameter limit (65535)
        const CHUNK_SIZE: usize = 1000;
        for chunk in rows.chunks(CHUNK_SIZE) {
            insert_into_postgres(&pool, column_names.as_ref().unwrap(), chunk).await?;
        }

        info!("Batch {} inserted successfully", batch_count);
    }

    info!(
        "Stream processing complete. Total rows inserted: {} (across {} batches)",
        total_rows, batch_count
    );

    Ok(())
}

/// Get column names from RecordBatch schema
fn get_column_names(batch: &RecordBatch) -> Vec<String> {
    batch
        .schema()
        .fields()
        .iter()
        .map(|f| f.name().clone())
        .collect()
}

/// Convert Arrow RecordBatch to Vec<Vec<Option<String>>>
fn record_batch_to_rows(
    batch: &RecordBatch,
    skip_col_index: Option<usize>,
) -> Result<Vec<Vec<Option<String>>>> {
    let num_rows = batch.num_rows();
    let num_cols = batch.num_columns();

    // DEBUG: Log all column names and their data types
    info!("DEBUG: Batch schema:");
    for (idx, field) in batch.schema().fields().iter().enumerate() {
        info!(
            "  Column {}: '{}' - Type: {:?}",
            idx,
            field.name(),
            field.data_type()
        );
    }

    // DEBUG: Find description column index and log first 5 values
    let desc_col_index = batch
        .schema()
        .fields()
        .iter()
        .position(|f| f.name() == "description");

    if let Some(idx) = desc_col_index {
        info!("DEBUG: Found 'description' column at index {}.", idx);
        let column = batch.column(idx);
        info!(
            "DEBUG: 'description' column data type: {:?}",
            column.data_type()
        );
        if num_rows > 0 {
            info!("DEBUG: First 5 'description' values:");
            for i in 0..std::cmp::min(5, num_rows) {
                if column.is_null(i) {
                    info!("  Row {}: NULL", i);
                } else {
                    let val = array_value_to_string(column, i);
                    info!("  Row {}: '{}'", i, val);
                }
            }
        }
    } else {
        info!("DEBUG: 'description' column NOT FOUND in this batch's schema.");
    }

    let mut rows = Vec::with_capacity(num_rows);

    for row_idx in 0..num_rows {
        let mut row = Vec::with_capacity(num_cols);

        for col_idx in 0..num_cols {
            // Skip the column index if it matches ingest_date's index
            if Some(col_idx) == skip_col_index {
                continue;
            }

            let column = batch.column(col_idx);
            let value = if column.is_null(row_idx) {
                None
            } else {
                Some(array_value_to_string(column, row_idx))
            };
            row.push(value);
        }

        rows.push(row);
    }

    Ok(rows)
}

/// Convert Arrow array value at index to String
fn array_value_to_string(array: &deltalake::arrow::array::ArrayRef, index: usize) -> String {
    use deltalake::arrow::{
        array::{
            BooleanArray, Date32Array, Decimal128Array, Float32Array, Float64Array, Int32Array,
            Int64Array, LargeStringArray, StringArray, TimestampMicrosecondArray,
        },
        datatypes::DataType,
    };

    match array.data_type() {
        DataType::Utf8 => {
            let arr = array.as_any().downcast_ref::<StringArray>().unwrap();
            arr.value(index).to_string()
        }
        DataType::LargeUtf8 => {
            let arr = array.as_any().downcast_ref::<LargeStringArray>().unwrap();
            arr.value(index).to_string()
        }
        DataType::Int32 => {
            let arr = array.as_any().downcast_ref::<Int32Array>().unwrap();
            arr.value(index).to_string()
        }
        DataType::Int64 => {
            let arr = array.as_any().downcast_ref::<Int64Array>().unwrap();
            arr.value(index).to_string()
        }
        DataType::Float32 => {
            let arr = array.as_any().downcast_ref::<Float32Array>().unwrap();
            arr.value(index).to_string()
        }
        DataType::Float64 => {
            let arr = array.as_any().downcast_ref::<Float64Array>().unwrap();
            arr.value(index).to_string()
        }
        DataType::Boolean => {
            let arr = array.as_any().downcast_ref::<BooleanArray>().unwrap();
            arr.value(index).to_string()
        }
        DataType::Date32 => {
            let arr = array.as_any().downcast_ref::<Date32Array>().unwrap();
            // Convert days since epoch to date string
            let days = arr.value(index);
            use chrono::{Duration, NaiveDate};
            let epoch = NaiveDate::from_ymd_opt(1970, 1, 1).unwrap();
            let date = epoch + Duration::days(days as i64);
            date.format("%Y-%m-%d").to_string()
        }
        DataType::Timestamp(_, _) => {
            let arr = array
                .as_any()
                .downcast_ref::<TimestampMicrosecondArray>()
                .unwrap();
            // Convert microseconds to ISO 8601 timestamp
            let micros = arr.value(index);
            let seconds = micros / 1_000_000;
            let nanos = ((micros % 1_000_000) * 1000) as u32;

            use chrono::{DateTime, NaiveDateTime, Utc};
            let datetime: DateTime<Utc> =
                DateTime::from_timestamp(seconds, nanos).expect("Invalid timestamp");
            let naive: NaiveDateTime = datetime.naive_utc();
            let datetime: DateTime<Utc> = DateTime::from_naive_utc_and_offset(naive, Utc);
            datetime.to_rfc3339()
        }
        DataType::Decimal128(_, _) => {
            let arr = array.as_any().downcast_ref::<Decimal128Array>().unwrap();
            arr.value(index).to_string()
        }
        _ => format!("{:?}", array.slice(index, 1)),
    }
}

/// Insert rows into PostgreSQL with proper type casting
async fn insert_into_postgres(
    pool: &sqlx::PgPool,
    column_names: &[String],
    rows: &[Vec<Option<String>>],
) -> Result<()> {
    if rows.is_empty() {
        return Ok(());
    }

    // Define which columns need type casting based on PostgreSQL schema
    let date_columns = vec!["date_received", "last_order_date", "expiration_date"];
    let integer_columns = vec![
        "stock_quantity",
        "reorder_level",
        "reorder_quantity",
        "sales_volume",
    ];
    let double_columns = vec!["unit_price", "inventory_turnover_rate"];

    // Build query manually with proper casting
    let mut query = String::from("INSERT INTO product_catalog (");
    // Quote all column names to handle case-sensitivity
    let quoted_column_names: Vec<String> =
        column_names.iter().map(|n| format!("\"{}\"", n)).collect();
    query.push_str(&quoted_column_names.join(", "));
    query.push_str(") VALUES ");

    let mut bind_params: Vec<String> = Vec::new();
    let mut param_index = 1;

    for (row_idx, row) in rows.iter().enumerate() {
        if row_idx > 0 {
            query.push_str(", ");
        }

        query.push('(');

        for (col_idx, value) in row.iter().enumerate() {
            if col_idx > 0 {
                query.push_str(", ");
            }

            let col_name = &column_names[col_idx];

            match value {
                Some(v) => {
                    // Add parameter with type cast
                    if date_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::date", param_index));
                    } else if integer_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::integer", param_index));
                    } else if double_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::double precision", param_index));
                    } else {
                        query.push_str(&format!("${}", param_index));
                    }
                    bind_params.push(v.clone());
                    param_index += 1;
                }
                None => {
                    query.push_str("NULL");
                }
            }
        }

        query.push(')');
    }

    // Add ON CONFLICT clause to replace existing data
    query.push_str(" ON CONFLICT (product_id) DO UPDATE SET ");

    // Update all columns except product_id
    let update_columns: Vec<String> = column_names
        .iter()
        .filter(|col| *col != "product_id")
        .map(|col| {
            let col_name = col.as_str();
            let quoted_col = format!("\"{}\"", col);
            let excluded_col = format!("EXCLUDED.\"{}\"", col);

            if date_columns.contains(&col_name) {
                format!("{} = {}::date", quoted_col, excluded_col)
            } else if integer_columns.contains(&col_name) {
                format!("{} = {}::integer", quoted_col, excluded_col)
            } else if double_columns.contains(&col_name) {
                format!("{} = {}::double precision", quoted_col, excluded_col)
            } else {
                format!("{} = {}", quoted_col, excluded_col)
            }
        })
        .collect();

    query.push_str(&update_columns.join(", "));

    // Debug: Print first 500 chars of query
    if query.len() > 500 {
        info!("Generated query (first 500 chars): {}", &query[..500]);
    } else {
        info!("Generated query: {}", query);
    }
    info!("Total parameters: {}", bind_params.len());

    // Execute with bindings
    let mut sqlx_query = sqlx::query(&query);
    for param in &bind_params {
        sqlx_query = sqlx_query.bind(param);
    }

    sqlx_query.execute(pool).await?;

    Ok(())
}
