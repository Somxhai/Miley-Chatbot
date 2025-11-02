use crate::{app::AppState, data::product_promotion::Promotion, error::AppError};
use axum::{
    Json, Router,
    extract::{Query, State},
    routing::{get, post},
};
use chrono::NaiveDate;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;

pub fn promotion_route() -> Router<AppState> {
    Router::new()
        .route("/product", post(get_promotions_by_product_id))
        .route("/product", get(get_promotions))
}

#[derive(Debug, Deserialize)]
pub struct PromotionParams {
    product_ids: Vec<String>,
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

    let product_id_set: HashSet<String> = params.product_ids.into_iter().collect();

    let matching_promotions: Vec<Promotion> = all_promotions
        .into_iter()
        .filter(|p| {
            let contain_id = product_id_set.contains(&p.product_id);
            let within_date = params.until_date.map_or(true, |until_date| {
                NaiveDate::parse_from_str(&p.end_at, "%Y-%m-%d %H:%M:%S%#z")
                    .map_or(false, |end_at| end_at <= until_date)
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
    product_ids: Option<Vec<String>>, // optional filter by product_ids
    until_date: Option<NaiveDate>,    // optional date filter
    #[serde(default = "default_limit")]
    limit: usize,
    cursor: Option<String>, // for pagination
}
#[derive(Debug, Serialize)]
struct PromotionPaginationResponse {
    promotions: Vec<Promotion>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
    limit: usize,
}

async fn get_promotions(
    State(state): State<AppState>,
    Query(params): Query<PromotionQueryParams>,
) -> Result<Json<PromotionPaginationResponse>, AppError> {
    let mut promotions = state.data.promotions.clone();

    // Optional filter by product_ids
    if let Some(product_ids) = &params.product_ids {
        let product_id_set: HashSet<String> = product_ids.iter().cloned().collect();
        promotions.retain(|p| product_id_set.contains(&p.product_id));
    }

    // Optional filter by until_date
    if let Some(until_date) = params.until_date {
        promotions.retain(|p| {
            NaiveDate::parse_from_str(&p.end_at, "%Y-%m-%d %H:%M:%S%#z")
                .map_or(false, |end_at| end_at <= until_date)
        });
    }

    // Sort by promotion_id for consistent ordering
    promotions.sort_by(|a, b| a.promotion_id.cmp(&b.promotion_id));

    // Use Box<dyn Iterator> to handle skip_while without type errors
    let mut iter: Box<dyn Iterator<Item = Promotion>> = if let Some(cursor) = &params.cursor {
        Box::new(
            promotions
                .into_iter()
                .skip_while(move |p| &p.promotion_id <= cursor),
        )
    } else {
        Box::new(promotions.into_iter())
    };

    // Take the batch
    let batch: Vec<Promotion> = iter.by_ref().take(params.limit).collect();

    // Only set next_cursor if there are more items remaining
    let next_cursor = if iter.next().is_some() {
        batch.last().map(|p| p.promotion_id.clone())
    } else {
        None
    };

    Ok(Json(PromotionPaginationResponse {
        promotions: batch,
        next_cursor,
        limit: params.limit,
    }))
}
