use crate::{app::AppState, data::product_promotion::Promotion, error::AppError};
use axum::{
    Json, Router,
    extract::{Query, State},
    routing::{get, post},
};
use chrono::NaiveDate;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use uuid::Uuid;

pub fn promotion_route() -> Router<AppState> {
    Router::new()
        .route("/product", post(get_promotions_by_product_id))
        .route("/product", get(get_promotions))
}

#[derive(Debug, Deserialize)]
pub struct PromotionParams {
    product_ids: Vec<Uuid>,
    until_date: Option<NaiveDate>,
}

#[derive(Debug, Serialize)]
struct PromotionResponse {
    promotions: Vec<Promotion>,
}

async fn get_promotions_by_product_id(
    State(state): State<AppState>,
    Json(params): Json<PromotionParams>,
) -> Result<Json<PromotionResponse>, AppError> {
    let all_promotions = state.data.promotions.clone();
    let product_id_set: HashSet<Uuid> = params.product_ids.into_iter().collect();

    let matching_promotions: Vec<Promotion> = all_promotions
        .into_iter()
        .filter(|p| {
            let contain_id = product_id_set.contains(&p.product_id);
            let within_date = params.until_date.map_or(true, |until_date| {
                // end_at is now NaiveDateTime, extract just the date part
                p.end_at <= until_date
            });
            contain_id && within_date
        })
        .collect();

    Ok(Json(PromotionResponse {
        promotions: matching_promotions,
    }))
}

fn default_limit() -> usize {
    30
}

#[derive(Debug, Deserialize)]
pub struct PromotionQueryParams {
    product_ids: Option<Vec<Uuid>>, // optional filter by product_ids
    until_date: Option<NaiveDate>,  // optional date filter
    #[serde(default = "default_limit")]
    limit: usize,
    cursor: Option<Uuid>, // for pagination
}

#[derive(Debug, Serialize)]
struct PromotionPaginationResponse {
    promotions: Vec<Promotion>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<Uuid>,
    limit: usize,
}

async fn get_promotions(
    State(state): State<AppState>,
    Query(params): Query<PromotionQueryParams>,
) -> Result<Json<PromotionPaginationResponse>, AppError> {
    let mut promotions = state.data.promotions.clone();

    // Optional filter by product_ids
    if let Some(product_ids) = &params.product_ids {
        let product_id_set: HashSet<Uuid> = product_ids.iter().cloned().collect();
        promotions.retain(|p| product_id_set.contains(&p.product_id));
    }

    // Optional filter by until_date
    if let Some(until_date) = params.until_date {
        promotions.retain(|p| {
            // end_at is now NaiveDateTime, extract just the date part
            p.end_at <= until_date
        });
    }

    // Sort by promotion_id for consistent ordering
    promotions.sort_by(|a, b| a.promotion_id.cmp(&b.promotion_id));

    // Skip to cursor position if provided
    let start_index = if let Some(cursor) = &params.cursor {
        promotions
            .iter()
            .position(|p| &p.promotion_id == cursor)
            .map(|idx| idx + 1)
            .unwrap_or(0)
    } else {
        0
    };

    // Take the batch
    let end_index = (start_index + params.limit).min(promotions.len());
    let batch: Vec<Promotion> = promotions[start_index..end_index].to_vec();

    // Only set next_cursor if there are more items remaining
    let next_cursor = if end_index < promotions.len() {
        batch.last().map(|p| p.promotion_id)
    } else {
        None
    };

    Ok(Json(PromotionPaginationResponse {
        promotions: batch,
        next_cursor,
        limit: params.limit,
    }))
}
