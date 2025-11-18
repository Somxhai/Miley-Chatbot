use deltalake::{
    DeltaOps, DeltaResult, arrow::array::RecordBatch, datafusion::prelude::SessionContext,
};
use dotenv::dotenv;
use eyre::Result;
use futures::stream::StreamExt;
use shared::delta_lake::open_read;
use std::sync::Arc;
use tracing::info;

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt().init();
    dotenv().ok();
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
    let mut processor = BatchProcessor::new();

    while let Some(batch_result) = stream.next().await {
        let batch = batch_result?;
        batch_count += 1;

        let rows_in_batch = processor.process_and_insert(&pool, &batch).await?;
        total_rows += rows_in_batch;

        info!(
            "Batch {} inserted successfully ({} rows)",
            batch_count, rows_in_batch
        );
    }

    info!(
        "Stream processing complete. Total rows inserted: {} (across {} batches)",
        total_rows, batch_count
    );

    Ok(())
}

// ============================================================================
// Batch Processor - Handles all batch processing logic
// ============================================================================

struct BatchProcessor {
    column_names: Option<Vec<String>>,
    skip_col_index: Option<usize>,
}

impl BatchProcessor {
    fn new() -> Self {
        Self {
            column_names: None,
            skip_col_index: None,
        }
    }

    async fn process_and_insert(
        &mut self,
        pool: &sqlx::PgPool,
        batch: &RecordBatch,
    ) -> Result<usize> {
        // Initialize column names on first batch
        if self.column_names.is_none() {
            self.init_columns(batch);
        }

        // Convert batch to rows
        let rows = self.batch_to_rows(batch)?;
        let row_count = rows.len();

        // Insert in chunks to avoid parameter limit (65535)
        const CHUNK_SIZE: usize = 1000;
        for chunk in rows.chunks(CHUNK_SIZE) {
            self.upsert_to_postgres(pool, chunk).await?;
        }

        Ok(row_count)
    }

    fn init_columns(&mut self, batch: &RecordBatch) {
        let mut names: Vec<String> = batch
            .schema()
            .fields()
            .iter()
            .map(|f| f.name().clone())
            .collect();

        // Fix typo: catagory -> category
        if let Some(pos) = names.iter().position(|name| name == "catagory") {
            info!("Correcting 'catagory' to 'category'");
            names[pos] = "category".to_string();
        }

        // Exclude ingest_date from insertion
        if let Some(pos) = names.iter().position(|name| name == "ingest_date") {
            info!("Excluding 'ingest_date' column from insertion");
            self.skip_col_index = Some(pos);
            names.remove(pos);
        }

        info!("Detected columns for insertion: {:?}", names);
        self.column_names = Some(names);
    }

    fn batch_to_rows(&self, batch: &RecordBatch) -> Result<Vec<Vec<Option<String>>>> {
        let num_rows = batch.num_rows();
        let num_cols = batch.num_columns();
        let mut rows = Vec::with_capacity(num_rows);

        for row_idx in 0..num_rows {
            let mut row = Vec::new();

            for col_idx in 0..num_cols {
                // Skip ingest_date column
                if Some(col_idx) == self.skip_col_index {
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

    async fn upsert_to_postgres(
        &self,
        pool: &sqlx::PgPool,
        rows: &[Vec<Option<String>>],
    ) -> Result<()> {
        if rows.is_empty() {
            return Ok(());
        }

        let column_names = self.column_names.as_ref().unwrap();
        let query = build_upsert_query(column_names, rows);

        // Execute with bindings
        let mut sqlx_query = sqlx::query(&query);
        for row in rows {
            for value in row {
                if let Some(v) = value {
                    sqlx_query = sqlx_query.bind(v);
                }
            }
        }

        sqlx_query.execute(pool).await?;
        Ok(())
    }
}

// ============================================================================
// Query Builder - Builds UPSERT SQL with proper type casting
// ============================================================================

fn build_upsert_query(column_names: &[String], rows: &[Vec<Option<String>>]) -> String {
    const DATE_COLUMNS: &[&str] = &["date_received", "last_order_date", "expiration_date"];
    const INTEGER_COLUMNS: &[&str] = &[
        "stock_quantity",
        "reorder_level",
        "reorder_quantity",
        "sales_volume",
    ];
    const DOUBLE_COLUMNS: &[&str] = &["unit_price", "inventory_turnover_rate"];

    let mut query = String::from("INSERT INTO product_catalog (");
    let quoted_cols: Vec<String> = column_names.iter().map(|n| format!("\"{}\"", n)).collect();
    query.push_str(&quoted_cols.join(", "));
    query.push_str(") VALUES ");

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

            match value {
                Some(_) => {
                    let col_name = &column_names[col_idx];
                    let cast =
                        get_type_cast(col_name, DATE_COLUMNS, INTEGER_COLUMNS, DOUBLE_COLUMNS);
                    query.push_str(&format!("${}{}", param_index, cast));
                    param_index += 1;
                }
                None => {
                    query.push_str("NULL");
                }
            }
        }

        query.push(')');
    }

    // Add ON CONFLICT clause for upsert behavior
    query.push_str(" ON CONFLICT (product_id) DO UPDATE SET ");

    let update_columns: Vec<String> = column_names
        .iter()
        .filter(|col| *col != "product_id")
        .map(|col| {
            let quoted_col = format!("\"{}\"", col);
            let excluded_col = format!("EXCLUDED.\"{}\"", col);
            let cast = get_type_cast(col, DATE_COLUMNS, INTEGER_COLUMNS, DOUBLE_COLUMNS);
            format!("{} = {}{}", quoted_col, excluded_col, cast)
        })
        .collect();

    query.push_str(&update_columns.join(", "));
    query
}

fn get_type_cast(
    col_name: &str,
    date_cols: &[&str],
    int_cols: &[&str],
    double_cols: &[&str],
) -> &'static str {
    if date_cols.contains(&col_name) {
        "::date"
    } else if int_cols.contains(&col_name) {
        "::integer"
    } else if double_cols.contains(&col_name) {
        "::double precision"
    } else {
        ""
    }
}

// ============================================================================
// Arrow Type Converter - Converts Arrow arrays to strings
// ============================================================================

fn array_value_to_string(array: &deltalake::arrow::array::ArrayRef, index: usize) -> String {
    use deltalake::arrow::{array::*, datatypes::DataType};

    match array.data_type() {
        DataType::Utf8 => array
            .as_any()
            .downcast_ref::<StringArray>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::LargeUtf8 => array
            .as_any()
            .downcast_ref::<LargeStringArray>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::Int32 => array
            .as_any()
            .downcast_ref::<Int32Array>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::Int64 => array
            .as_any()
            .downcast_ref::<Int64Array>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::Float32 => array
            .as_any()
            .downcast_ref::<Float32Array>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::Float64 => array
            .as_any()
            .downcast_ref::<Float64Array>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::Boolean => array
            .as_any()
            .downcast_ref::<BooleanArray>()
            .unwrap()
            .value(index)
            .to_string(),
        DataType::Date32 => {
            let days = array
                .as_any()
                .downcast_ref::<Date32Array>()
                .unwrap()
                .value(index);
            use chrono::{Duration, NaiveDate};
            let epoch = NaiveDate::from_ymd_opt(1970, 1, 1).unwrap();
            (epoch + Duration::days(days as i64))
                .format("%Y-%m-%d")
                .to_string()
        }
        DataType::Timestamp(_, _) => {
            let micros = array
                .as_any()
                .downcast_ref::<TimestampMicrosecondArray>()
                .unwrap()
                .value(index);
            let seconds = micros / 1_000_000;
            let nanos = ((micros % 1_000_000) * 1000) as u32;
            use chrono::{DateTime, Utc};
            DateTime::from_timestamp(seconds, nanos)
                .expect("Invalid timestamp")
                .to_rfc3339()
        }
        DataType::Decimal128(_, _) => array
            .as_any()
            .downcast_ref::<Decimal128Array>()
            .unwrap()
            .value(index)
            .to_string(),
        _ => format!("{:?}", array.slice(index, 1)),
    }
}

// ============================================================================
// Delta Lake Writer with Merge/Upsert Support
// ============================================================================

pub async fn upsert_to_delta(
    ops: DeltaOps,
    new_data: RecordBatch,
    merge_key: &str,
) -> DeltaResult<DeltaOps> {
    use deltalake::datafusion::prelude::SessionContext;

    // Get column names from the schema
    let schema = new_data.schema();
    let column_names: Vec<String> = schema.fields().iter().map(|f| f.name().clone()).collect();

    // Create a DataFrame from RecordBatch
    let ctx = SessionContext::new();
    let df = ctx.read_batch(new_data)?;

    // Build merge condition (as expression, not string)
    let merge_condition = format!("target.{} = source.{}", merge_key, merge_key);

    // Build merge operation
    let merge_builder = ops
        .merge(df, merge_condition)
        .with_source_alias("source")
        .with_target_alias("target")
        .when_matched_update(|update| {
            let mut u = update;
            for col in &column_names {
                u = u.update(col, col.as_str()); // Use col() for expressions
            }
            u
        })?
        .when_not_matched_insert(|insert| {
            let mut i = insert;
            for col in &column_names {
                i = i.set(col, col.as_str());
            }
            i
        })?;

    // Execute merge and return updated ops
    let (table, _metrics) = merge_builder.await?;

    // Reload the table as DeltaOps
    Ok(DeltaOps::from(table))
}

// Example usage:
// let ops = open_write().await?;
// let new_data = create_record_batch(...);
// let ops = upsert_to_delta(ops, new_data, "product_id").await?;
