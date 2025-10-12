use std::sync::Arc;

use axum::extract::{Query, State};
use axum::routing::post;
use axum::{Json, Router, routing::get};

use deltalake::datafusion::prelude::SessionContext;
use sea_orm::{ColumnTrait, EntityTrait, QueryFilter};
use serde::Deserialize;
use serde_json::{Value, json};
use shared::delta_lake::open_read;

pub fn product_routes() -> Router<AppState> {
    Router::new()
        .route("/", get(get_product_catalog_from_data_lake))
        .route("/catalog", get(get_product_by_id))
        .route("/catalog", post(filter_product))
}

async fn get_product_catalog_from_data_lake() -> Result<Json<Value>, AppError> {
    let reader = open_read().await?;

    let ctx = SessionContext::new();
    ctx.register_table("product_catalog", Arc::new(reader))?;

    let df = ctx.sql("SELECT * FROM product_catalog LIMIT 10").await?;
    // TODO: Streaming json response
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

use crate::model::product_catalog::{self};
use crate::{app::AppState, error::AppError};

#[derive(Deserialize)]
struct ProductQuery {
    id: String,
}

#[axum::debug_handler]
async fn get_product_by_id(
    Query(query): Query<ProductQuery>,
    State(state): State<AppState>,
) -> Result<Json<product_catalog::Model>, AppError> {
    let product = product_catalog::Entity::find_by_id(&query.id)
        .one(&state.db)
        .await
        .map_err(AppError::DbError)?; // Map database error into our custom AppError
    let product = product.ok_or(AppError::NotFound)?;
    Ok(Json(product))
}

#[derive(Debug, Deserialize)]
pub struct ProductFilter {
    pub min_price: Option<f64>,
    pub max_price: Option<f64>,
    // pub category: Option<String>,
    // pub in_stock: Option<bool>,
}

async fn filter_product(
    State(state): State<AppState>,
    Json(filter): Json<ProductFilter>,
) -> Result<Json<Vec<product_catalog::Model>>, AppError> {
    let mut base = product_catalog::Entity::find();
    if let (Some(min), Some(max)) = (filter.min_price, filter.max_price) {
        if min > max {
            return Err(AppError::BadRequest(
                "min_price cannot be greater than max_price".to_string(),
            ));
        }
    }

    if let Some(min) = filter.min_price {
        base = base.filter(product_catalog::Column::UnitPrice.gte(min));
    }

    if let Some(max) = filter.max_price {
        base = base.filter(product_catalog::Column::UnitPrice.lte(max));
    }

    let products = base.all(&state.db).await?;

    Ok(Json(products))
}
