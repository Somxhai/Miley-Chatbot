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
    let mut products = state.data.product_catalogs.clone();

    // Sort ascending for consistent ordering
    products.sort_by(|a, b| a.product_id.cmp(&b.product_id));

    // Use Box<dyn Iterator> to handle cursor pagination
    let mut iter: Box<dyn Iterator<Item = ProductCatalog>> = if let Some(cursor) = &params.cursor {
        Box::new(
            products
                .into_iter()
                .skip_while(move |p| &p.product_id <= cursor),
        )
    } else {
        Box::new(products.into_iter())
    };

    // Take the batch
    let batch: Vec<ProductCatalog> = iter.by_ref().take(params.limit).collect();

    // Only set next_cursor if there are more items remaining
    let next_cursor = if iter.next().is_some() {
        batch.last().map(|p| p.product_id.clone())
    } else {
        None
    };

    Ok(Json(PaginationResponse {
        products: batch,
        next_cursor,
        limit: params.limit,
    }))
}
