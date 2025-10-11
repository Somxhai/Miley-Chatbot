use std::sync::Arc;

use axum::{
    Json, Router,
    extract::State,
    routing::{get, post},
};

use deltalake::{
    arrow::json::{self, Writer},
    datafusion::prelude::SessionContext,
    operations::write,
    writer::JsonWriter,
};
use serde_json::{Value, json};
use shared::delta_lake::open_read;

use crate::error::AppError;

pub fn product_routes() -> Router<()> {
    Router::new()
        .route("/", get(get_product_catalog_from_data_lake))
        .route("/catalog", get(serving_product_cataog))
}

async fn get_product_catalog_from_data_lake() -> Result<Json<Value>, AppError> {
    let reader = open_read().await?;

    let ctx = SessionContext::new();
    ctx.register_table("product_catalog", Arc::new(reader))?;

    let df = ctx
        .sql("SELECT * FROM product_catalog WHERE ingest_date = CURRENT_DATE LIMIT 100")
        .await?;
    let batches = df.collect().await?;

    let mut records = Vec::new();
    for batch in batches {
        let mut buffer = Vec::new();
        let mut writer = deltalake::arrow::json::LineDelimitedWriter::new(&mut buffer);
        writer.write(&batch)?;
        writer.finish()?;

        let json_str = String::from_utf8(buffer).map_err(|_| AppError::Internal)?;
        for line in json_str.lines() {
            if !line.trim().is_empty() {
                let record: Value = serde_json::from_str(line).map_err(|_| AppError::Internal)?;
                records.push(record);
            }
        }
    }

    Ok(Json(json!({
        "data": records
    })))
}

async fn serving_product_cataog() -> Result<(), AppError> {
    Ok(())
}
