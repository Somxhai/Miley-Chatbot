use crate::{app::AppState, data::product_catalog::ProductCatalog, error::AppError};
use axum::{
    Json, Router,
    extract::{Query, State},
    routing::get,
};
use serde::{Deserialize, Serialize};

pub fn product_route() -> Router<AppState> {
    Router::new().route("/catalog", get(get_catalog))
}

#[derive(Debug, Deserialize)]
struct PaginationParams {
    #[serde(default = "default_limit")]
    limit: usize,
    cursor: Option<String>,
}

fn default_limit() -> usize {
    30
}

#[derive(Debug, Serialize)]
struct PaginationResponse {
    products: Vec<ProductCatalog>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
    limit: usize,
}

async fn get_catalog(
    Query(params): Query<PaginationParams>,
    State(state): State<AppState>,
) -> Result<Json<PaginationResponse>, AppError> {
    let products = &state.data.product_catalogs;
    // Sort ascending for consistent ordering
    let mut products = products.clone();
    products.sort_by(|a, b| a.product_id.cmp(&b.product_id));

    let batch: Vec<ProductCatalog> = if let Some(cursor) = &params.cursor {
        products
            .into_iter()
            .filter(|p| p.product_id > *cursor)
            .take(params.limit)
            .collect()
    } else {
        products.into_iter().take(params.limit).collect()
    };

    let next_cursor = batch.last().map(|p| p.product_id.clone());

    Ok(Json(PaginationResponse {
        products: batch,
        next_cursor,
        limit: params.limit,
    }))
}
