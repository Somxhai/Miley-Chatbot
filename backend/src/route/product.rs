use crate::{app::AppState, error::AppError};
use axum::extract::{Query, State};
use axum::routing::post;
use axum::{Json, Router, routing::get};
use sea_orm::ColumnTrait;
use sea_orm::{EntityTrait, PaginatorTrait, QueryFilter, QueryOrder};
use shared::model::product_catalog::{self};
use std::sync::Arc;

use deltalake::datafusion::prelude::SessionContext;
use serde::{Deserialize, Serialize};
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

#[derive(Deserialize)]
struct ProductQuery {
    id: String,
}

#[axum::debug_handler]
async fn get_product_by_id(
    Query(query): Query<ProductQuery>,
    State(state): State<AppState>,
) -> Result<Json<product_catalog::Model>, AppError> {
    let product = product_catalog::Entity::find()
        .filter(product_catalog::Column::ProductId.eq(query.id))
        .one(&state.db)
        .await
        .map_err(AppError::DbError)?; // Map database error into our custom AppError
    let product = product.ok_or(AppError::NotFound)?;
    Ok(Json(product))
}

#[derive(Debug, Deserialize)]
pub enum SortOrder {
    #[serde(rename = "asc")]
    Asc,
    #[serde(rename = "desc")]
    Desc,
}

#[derive(Debug, Deserialize)]
pub struct ProductFilter {
    // Price range
    pub min_price: Option<f64>,
    pub max_price: Option<f64>,

    // Text search
    pub name_contains: Option<String>,

    // Exact match filters
    pub category: Option<String>,
    pub status: Option<String>,
    pub supplier_id: Option<String>,

    // Boolean-style filter
    pub in_stock: Option<bool>,

    // Sorting
    pub sort_by: Option<String>, // e.g., "price", "name", "stock_quantity"
    pub sort_order: Option<SortOrder>,

    // Pagination
    pub page: Option<u64>,
    pub page_size: Option<u64>,
}

#[derive(Debug, Serialize)]
pub struct PaginatedResult<T> {
    pub items: Vec<T>,
    pub total_items: u64,
    pub total_pages: u64,
    pub current_page: u64,
}

async fn filter_product(
    State(state): State<AppState>,
    Json(filter): Json<ProductFilter>,
) -> Result<Json<PaginatedResult<product_catalog::Model>>, AppError> {
    let mut query = product_catalog::Entity::find();

    // 1. Filtering Logic

    // Improved Price Filter
    query = match (filter.min_price, filter.max_price) {
        (Some(min), Some(max)) => {
            if min > max {
                return Err(AppError::BadRequest(
                    "min_price cannot be greater than max_price".to_string(),
                ));
            }
            query.filter(product_catalog::Column::UnitPrice.between(min, max))
        }
        (Some(min), None) => query.filter(product_catalog::Column::UnitPrice.gte(min)),
        (None, Some(max)) => query.filter(product_catalog::Column::UnitPrice.lte(max)),
        (None, None) => query, // No price filter
    };

    // Category Filter
    if let Some(category) = filter.category {
        query = query.filter(product_catalog::Column::Category.eq(category));
    }

    // Status Filter
    if let Some(status) = filter.status {
        query = query.filter(product_catalog::Column::Status.eq(status));
    }

    // Supplier ID Filter
    if let Some(supplier_id) = filter.supplier_id {
        query = query.filter(product_catalog::Column::SupplierId.eq(supplier_id));
    }

    // Partial Name Search
    if let Some(name) = filter.name_contains {
        query = query.filter(product_catalog::Column::ProductName.contains(name));
    }

    // "In Stock" Boolean Filter
    if let Some(in_stock) = filter.in_stock {
        if in_stock {
            // Only items with stock > 0
            query = query.filter(product_catalog::Column::StockQuantity.gt(0));
        } else {
            // Only items with stock <= 0
            query = query.filter(product_catalog::Column::StockQuantity.lte(0));
        }
    }

    // 2. Sorting Logic

    let sort_order = match filter.sort_order {
        Some(SortOrder::Desc) => sea_orm::Order::Desc,
        _ => sea_orm::Order::Asc, // Default to Ascending
    };

    if let Some(sort_by_field) = filter.sort_by {
        query = match sort_by_field.as_str() {
            "price" => query.order_by(product_catalog::Column::UnitPrice, sort_order),
            "name" => query.order_by(product_catalog::Column::ProductName, sort_order),
            "stock" => query.order_by(product_catalog::Column::StockQuantity, sort_order),
            "expiry" => query.order_by(product_catalog::Column::ExpirationDate, sort_order),
            // Add more sortable fields as needed
            _ => query, // Default: no sort or sort by primary key
        };
    } else {
        // Default sort order if none is provided
        query = query.order_by(product_catalog::Column::ProductId, sea_orm::Order::Asc);
    }

    // 3. Pagination Logic

    let page = filter.page.unwrap_or(1); // Default to page 1
    let page_size = filter.page_size.unwrap_or(25); // Default to 25 items per page

    if page == 0 {
        return Err(AppError::BadRequest(
            "Page number must be 1 or greater.".to_string(),
        ));
    }

    // Create paginator
    let paginator = query.paginate(&state.db, page_size);
    let total_items = paginator.num_items().await?;
    let total_pages = paginator.num_pages().await?;

    // Fetch the requested page
    // SeaORM pages are 0-indexed, so we subtract 1
    let items = paginator.fetch_page(page - 1).await?;

    // Build the response
    let response = PaginatedResult {
        items,
        total_items,
        total_pages,
        current_page: page,
    };

    Ok(Json(response))
}
