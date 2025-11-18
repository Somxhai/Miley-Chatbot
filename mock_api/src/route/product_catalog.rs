use crate::{app::AppState, data::product_catalog::ProductCatalog, error::AppError};
use axum::{
    Json, Router,
    extract::{Query, State},
    routing::get,
};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

pub fn product_route() -> Router<AppState> {
    Router::new().route("/catalog", get(get_catalog))
}

#[derive(Debug, Deserialize)]
struct PaginationParams {
    #[serde(default = "default_limit")]
    limit: usize,
    cursor: Option<Uuid>,
}

fn default_limit() -> usize {
    30
}

#[derive(Debug, Serialize)]
struct PaginationResponse {
    products: Vec<ProductCatalog>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<Uuid>,
    limit: usize,
}

async fn get_catalog(
    Query(params): Query<PaginationParams>,
    State(state): State<AppState>,
) -> Result<Json<PaginationResponse>, AppError> {
    let mut products = state.data.product_catalogs.clone();

    // Sort ascending for consistent ordering
    products.sort_by(|a, b| a.product_id.cmp(&b.product_id));

    // Find the starting position based on cursor
    let start_index = if let Some(cursor) = &params.cursor {
        products
            .iter()
            .position(|p| &p.product_id == cursor)
            .map(|idx| idx + 1)
            .unwrap_or(0)
    } else {
        0
    };

    // Take the batch
    let end_index = (start_index + params.limit).min(products.len());
    let batch: Vec<ProductCatalog> = products[start_index..end_index].to_vec();

    // Only set next_cursor if there are more items remaining
    let next_cursor = if end_index < products.len() {
        batch.last().map(|p| p.product_id)
    } else {
        None
    };

    Ok(Json(PaginationResponse {
        products: batch,
        next_cursor,
        limit: params.limit,
    }))
}
