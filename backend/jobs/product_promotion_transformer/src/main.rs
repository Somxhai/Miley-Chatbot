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
use sqlx::{PgPool, postgres::PgPoolOptions, types::Decimal};
use std::sync::Arc;
use tracing::{error, info};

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

    let df = ctx
        .sql("SELECT * FROM product_promotion WHERE ingest_date = CURRENT_DATE")
        .await?;
    let mut stream = df.execute_stream().await?;

    let mut total_rows = 0;
    let mut batch_count = 0;

    while let Some(batch_result) = stream.next().await {
        let batch = batch_result?;
        let rows_in_batch = batch.num_rows();
        total_rows += rows_in_batch;
        batch_count += 1;

        info!(
            "Processing batch {} with {} rows...",
            batch_count, rows_in_batch
        );

        // Insert into PostgreSQL in chunks to avoid parameter limit (65535)
        const CHUNK_SIZE: usize = 1000;
        let num_rows = batch.num_rows();

        for chunk_start in (0..num_rows).step_by(CHUNK_SIZE) {
            let chunk_end = (chunk_start + CHUNK_SIZE).min(num_rows);
            let chunk_batch = batch.slice(chunk_start, chunk_end - chunk_start);

            let chunk_index = chunk_start / CHUNK_SIZE;
            let total_chunks = (num_rows + CHUNK_SIZE - 1) / CHUNK_SIZE;

            info!(
                "Attempting to insert chunk {}/{} of batch {} (rows {}-{})",
                chunk_index + 1,
                total_chunks,
                batch_count,
                chunk_start,
                chunk_end - 1
            );

            match insert_into_postgres(&pool, &chunk_batch).await {
                Ok(_) => {
                    info!(
                        "Chunk {}/{} of batch {} inserted successfully",
                        chunk_index + 1,
                        total_chunks,
                        batch_count
                    );
                }
                Err(e) => {
                    error!(
                        "Failed to insert chunk {}/{} of batch {}. Error: {}",
                        chunk_index + 1,
                        total_chunks,
                        batch_count,
                        e
                    );

                    // Try to get product_ids for debugging
                    if let Some(product_id_col) = chunk_batch.column_by_name("product_id") {
                        let product_ids = extract_string_column(product_id_col);
                        error!(
                            "The failing chunk contained {} product_ids: {:?}",
                            product_ids.len(),
                            product_ids.iter().take(10).collect::<Vec<_>>()
                        );
                    }

                    return Err(e);
                }
            }
        }

        info!("Batch {} processed successfully", batch_count);
    }

    info!(
        "Stream processing complete. Total rows inserted: {} (across {} batches)",
        total_rows, batch_count
    );

    Ok(())
}

/// Extract string values from a column for debugging
fn extract_string_column(array: &ArrayRef) -> Vec<Option<String>> {
    let mut values = Vec::new();
    for i in 0..array.len() {
        if array.is_null(i) {
            values.push(None);
        } else if let Some(arr) = array.as_any().downcast_ref::<StringArray>() {
            values.push(Some(arr.value(i).to_string()));
        }
    }
    values
}

/// Insert RecordBatch into PostgreSQL with proper type handling
async fn insert_into_postgres(pool: &PgPool, batch: &RecordBatch) -> Result<()> {
    if batch.num_rows() == 0 {
        return Ok(());
    }

    let schema = batch.schema();

    // 1. สร้างตัวกรอง: เอาทุกคอลัมน์ "ยกเว้น" ingest_date
    let mut target_indices: Vec<usize> = Vec::new();
    let mut column_names: Vec<String> = Vec::new();

    for (i, field) in schema.fields().iter().enumerate() {
        if field.name() != "ingest_date" {
            target_indices.push(i);
            column_names.push(field.name().clone());
        }
    }

    // 2. สร้าง SQL Query จาก column_names ที่กรองแล้ว
    let mut query = String::from("INSERT INTO product_promotion (");
    query.push_str(&column_names.join(", "));
    query.push_str(") VALUES ");

    let num_rows = batch.num_rows();
    let num_cols = column_names.len(); // ใช้จำนวนคอลัมน์ที่กรองแล้ว

    let mut param_index = 1;

    for row_idx in 0..num_rows {
        if row_idx > 0 {
            query.push_str(", ");
        }
        query.push('(');

        // วนลูปตามคอลัมน์ที่กรองแล้ว เพื่อสร้าง placeholder ($1, $2, ...)
        for (i, &batch_col_idx) in target_indices.iter().enumerate() {
            if i > 0 {
                query.push_str(", ");
            }

            // ดึงข้อมูลจริงเพื่อเช็คว่าเป็น NULL หรือไม่
            let column = batch.column(batch_col_idx);

            if column.is_null(row_idx) {
                query.push_str("NULL");
            } else {
                query.push_str(&format!("${}", param_index));
                param_index += 1;
            }
        }

        query.push(')');
    }

    // 3. เพิ่ม ON CONFLICT (ใช้ column_names ที่กรองแล้วเช่นกัน)
    query.push_str(" ON CONFLICT (promotion_id) DO UPDATE SET ");
    let update_columns: Vec<String> = column_names
        .iter()
        .filter(|col| *col != "promotion_id")
        .map(|col| format!("{} = EXCLUDED.{}", col, col))
        .collect();
    query.push_str(&update_columns.join(", "));

    // 4. Bind ค่าลงไปใน Query
    let mut sqlx_query = sqlx::query(&query);

    for row_idx in 0..num_rows {
        // สำคัญ: ต้องวนลูป bind ค่าตาม target_indices เท่านั้น
        for (i, &batch_col_idx) in target_indices.iter().enumerate() {
            let column = batch.column(batch_col_idx);
            let column_name = &column_names[i];

            if !column.is_null(row_idx) {
                sqlx_query = bind_value(sqlx_query, column, row_idx, column_name)?;
            }
        }
    }

    // Execute
    sqlx_query.execute(pool).await?;

    Ok(())
}

/// Bind a value from Arrow array to SQLx query with proper type
fn bind_value<'a>(
    query: sqlx::query::Query<'a, sqlx::Postgres, sqlx::postgres::PgArguments>,
    array: &ArrayRef,
    index: usize,
    column_name: &str,
) -> Result<sqlx::query::Query<'a, sqlx::Postgres, sqlx::postgres::PgArguments>> {
    use sqlx::types::chrono::DateTime;

    // Special handling for columns that might be stored as strings in Delta but need conversion
    let query = match array.data_type() {
        DataType::Utf8 => {
            let arr = array.as_any().downcast_ref::<StringArray>().unwrap();
            let value = arr.value(index);

            // Handle columns that should be integers but are stored as strings
            match column_name {
                "buy_qty" | "get_qty" => {
                    // Try to parse as integer, bind as Option<i32>
                    if value.is_empty() || value.trim().is_empty() {
                        query.bind(None::<i32>)
                    } else {
                        match value.parse::<i32>() {
                            Ok(int_val) => query.bind(Some(int_val)),
                            Err(_) => {
                                return Err(eyre::eyre!(
                                    "Failed to parse '{}' as i32 for column '{}'",
                                    value,
                                    column_name
                                ));
                            }
                        }
                    }
                }
                "value" => {
                    // Handle decimal values stored as strings
                    if value.is_empty() || value.trim().is_empty() {
                        query.bind(None::<Decimal>)
                    } else {
                        match value.parse::<Decimal>() {
                            Ok(decimal_val) => query.bind(Some(decimal_val)),
                            Err(_) => {
                                return Err(eyre::eyre!(
                                    "Failed to parse '{}' as Decimal for column '{}'",
                                    value,
                                    column_name
                                ));
                            }
                        }
                    }
                }
                "is_active" => {
                    // Handle boolean values stored as strings
                    let bool_val = value.eq_ignore_ascii_case("true")
                        || value == "1"
                        || value.eq_ignore_ascii_case("t");
                    query.bind(bool_val)
                }
                _ => {
                    // Regular string columns - clone to avoid lifetime issues
                    query.bind(value.to_string())
                }
            }
        }
        DataType::Int32 => {
            let arr = array.as_any().downcast_ref::<Int32Array>().unwrap();
            query.bind(arr.value(index))
        }
        DataType::Int64 => {
            let arr = array.as_any().downcast_ref::<Int64Array>().unwrap();
            query.bind(arr.value(index))
        }
        DataType::Float32 => {
            let arr = array.as_any().downcast_ref::<Float32Array>().unwrap();
            query.bind(arr.value(index))
        }
        DataType::Float64 => {
            let arr = array.as_any().downcast_ref::<Float64Array>().unwrap();
            query.bind(arr.value(index))
        }
        DataType::Boolean => {
            let arr = array.as_any().downcast_ref::<BooleanArray>().unwrap();
            query.bind(arr.value(index))
        }
        DataType::Date32 => {
            let arr = array.as_any().downcast_ref::<Date32Array>().unwrap();
            let days = arr.value(index);
            let date = chrono::NaiveDate::from_ymd_opt(1970, 1, 1)
                .unwrap()
                .checked_add_days(chrono::Days::new(days as u64))
                .unwrap();
            query.bind(date)
        }
        DataType::Timestamp(_, _) => {
            let arr = array
                .as_any()
                .downcast_ref::<TimestampMicrosecondArray>()
                .unwrap();
            let micros = arr.value(index);
            let seconds = micros / 1_000_000;
            let nanos = ((micros % 1_000_000) * 1000) as u32;
            let datetime = DateTime::from_timestamp(seconds, nanos).unwrap();
            query.bind(datetime)
        }
        DataType::Decimal128(_precision, scale) => {
            let arr = array.as_any().downcast_ref::<Decimal128Array>().unwrap();
            let value = arr.value(index);

            let scale_factor = 10_i128.pow(*scale as u32);
            let decimal_str = if scale_factor > 1 {
                let integer_part = value / scale_factor;
                let fractional_part = (value % scale_factor).abs();
                let width = *scale as usize;
                format!("{}.{:0width$}", integer_part, fractional_part)
            } else {
                value.to_string()
            };

            let decimal: Decimal = decimal_str
                .parse()
                .map_err(|e| eyre::eyre!("Failed to parse decimal: {}", e))?;
            query.bind(decimal)
        }
        _ => {
            return Err(eyre::eyre!(
                "Unsupported data type: {:?} for column '{}'",
                array.data_type(),
                column_name
            ));
        }
    };

    Ok(query)
}
