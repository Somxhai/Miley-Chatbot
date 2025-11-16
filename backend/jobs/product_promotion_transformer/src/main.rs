use deltalake::{
    arrow::{
        array::{
            ArrayRef, BooleanArray, Date32Array, Decimal128Array, Float32Array, Float64Array,
            Int32Array, Int64Array, RecordBatch, StringArray, TimestampMicrosecondArray,
        },
        datatypes::DataType,
    },
    datafusion::prelude::SessionContext,
};
use eyre::Result;
use futures::stream::StreamExt;
use shared::delta_lake::open_read;
use sqlx::{PgPool, postgres::PgPoolOptions};
use std::sync::Arc;
use tracing::{error, info}; // <-- เพิ่ม error

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt().init();
    dotenv::dotenv().ok();
    deltalake::aws::register_handlers(None);

    // Setup PostgreSQL connection pool
    let database_url = std::env::var("DATABASE_URL").expect("DATABASE_URL must be set");

    let pool = PgPoolOptions::new()
        .max_connections(5)
        .connect(&database_url)
        .await?;

    info!("Connected to PostgreSQL");

    // Open Delta Lake table
    let reader = open_read().await?;
    let ctx = SessionContext::new();
    ctx.register_table("product_promotion", Arc::new(reader))?;

    info!("Reading from Delta Lake...");

    let df = ctx.sql("SELECT * FROM product_promotion").await?;
    let mut stream = df.execute_stream().await?;

    let mut total_rows = 0;
    let mut batch_count = 0;
    let mut column_names: Option<Vec<String>> = None;

    while let Some(batch_result) = stream.next().await {
        let batch = batch_result?;
        let rows_in_batch = batch.num_rows();
        total_rows += rows_in_batch;
        batch_count += 1;

        // Extract column names from first batch
        if column_names.is_none() {
            column_names = Some(get_column_names(&batch));
            info!("Detected columns: {:?}", column_names.as_ref().unwrap());
        }

        info!(
            "Processing batch {} with {} rows...",
            batch_count, rows_in_batch
        );

        // Convert Arrow batch → Vec<Vec<Option<String>>>
        let rows = record_batch_to_rows(&batch)?;

        // Insert into PostgreSQL in chunks to avoid parameter limit (65535)
        const CHUNK_SIZE: usize = 1000;
        for (chunk_index, chunk) in rows.chunks(CHUNK_SIZE).enumerate() {
            // *** ลบการ log product_id เดิมจากตรงนี้ ***
            // log_product_ids_in_chunk(column_names.as_ref().unwrap(), chunk);

            let total_chunks = (rows.len() as f64 / CHUNK_SIZE as f64).ceil() as usize;

            // Log which chunk we are trying
            info!(
                "Attempting to insert chunk {}/{} of batch {}",
                chunk_index + 1,
                total_chunks,
                batch_count
            );

            // Get the product IDs in this specific chunk
            let product_ids_in_chunk =
                get_product_ids_in_chunk(column_names.as_ref().unwrap(), chunk);

            match insert_into_postgres(&pool, column_names.as_ref().unwrap(), chunk).await {
                Ok(_) => {
                    // This chunk was successful
                    info!(
                        "Chunk {}/{} of batch {} inserted successfully",
                        chunk_index + 1,
                        total_chunks,
                        batch_count
                    );
                }
                Err(e) => {
                    // This chunk failed!
                    error!(
                        "Failed to insert chunk {}/{} of batch {}. Error: {}",
                        chunk_index + 1,
                        total_chunks,
                        batch_count,
                        e
                    );
                    error!(
                        "The failing chunk contained the following {} product_ids: {:?}",
                        product_ids_in_chunk.len(),
                        product_ids_in_chunk
                    );

                    // Propagate the error to stop the program
                    return Err(e);
                }
            }
        }

        info!("Batch {} processed successfully", batch_count); // เปลี่ยนจาก inserted -> processed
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
fn record_batch_to_rows(batch: &RecordBatch) -> Result<Vec<Vec<Option<String>>>> {
    let num_rows = batch.num_rows();
    let num_cols = batch.num_columns();

    let mut rows = Vec::with_capacity(num_rows);

    for row_idx in 0..num_rows {
        let mut row = Vec::with_capacity(num_cols);

        for col_idx in 0..num_cols {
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
fn array_value_to_string(array: &ArrayRef, index: usize) -> String {
    match array.data_type() {
        DataType::Utf8 => {
            let arr = array.as_any().downcast_ref::<StringArray>().unwrap();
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
            arr.value(index).to_string()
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

/// *** เปลี่ยนชื่อและ return type ของฟังก์ชัน ***
/// Get all product_ids in the current chunk
fn get_product_ids_in_chunk(
    column_names: &[String],
    rows: &[Vec<Option<String>>],
) -> Vec<Option<String>> {
    // Find the product_id column index
    let product_id_idx = match column_names.iter().position(|name| name == "product_id") {
        Some(idx) => idx,
        None => {
            tracing::warn!("'product_id' column not found in batch. Cannot log IDs.");
            return Vec::new();
        }
    };

    // Collect all product_ids in this chunk for debugging
    rows.iter()
        .map(|row| row.get(product_id_idx).cloned().flatten())
        .collect()
}

/// Insert rows into PostgreSQL with proper type casting for UUID and other types
async fn insert_into_postgres(
    pool: &PgPool,
    column_names: &[String],
    rows: &[Vec<Option<String>>],
) -> Result<()> {
    if rows.is_empty() {
        return Ok(());
    }

    // --- โค้ดส่วนนี้ถูกย้ายไปที่ฟังก์ชัน `log_product_ids_in_chunk` ---
    //
    // Find the product_id column index
    // let product_id_idx = column_names
    //     .iter()
    //     .position(|name| name == "product_id")
    //     .expect("product_id column not found"); // Or handle more gracefully
    //
    // // Log all product_ids in this chunk for debugging
    // let ids_in_chunk: Vec<Option<String>> = rows
    //     .iter()
    //     .map(|row| row[product_id_idx].clone())
    //     .collect();
    //
    // info!("Attempting to insert/update with product_ids: {:?}", ids_in_chunk);
    // --- สิ้นสุดส่วนที่ย้าย ---

    // Define which columns need type casting
    let uuid_columns = ["promotion_id"];
    let timestamp_columns = ["start_at", "end_at", "created_at"];
    let decimal_columns = ["value"];
    let boolean_columns = ["is_active"];

    // Build query manually with proper casting
    let mut query = String::from("INSERT INTO product_promotion (");
    query.push_str(&column_names.join(", "));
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
                    if uuid_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::uuid", param_index));
                    } else if timestamp_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::timestamptz", param_index));
                    } else if decimal_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::decimal", param_index));
                    } else if boolean_columns.contains(&col_name.as_str()) {
                        query.push_str(&format!("${}::boolean", param_index));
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
    query.push_str(" ON CONFLICT (promotion_id) DO UPDATE SET ");

    // Update all columns except promotion_id
    let update_columns: Vec<String> = column_names
        .iter()
        .filter(|col| *col != "promotion_id")
        .map(|col| format!("{} = EXCLUDED.{}", col, col))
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

    sqlx_query.execute(pool).await?; // <- Error จะยังคงเกิดขึ้นที่นี่

    Ok(())
}
