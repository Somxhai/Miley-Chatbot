use crate::{app::AppState, data::product_promotion::Promotion, error::AppError};
use axum::{Json, Router, extract::State, routing::post};
use chrono::NaiveDate;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;

pub fn promotion_route() -> Router<AppState> {
    Router::new().route("/product", post(get_promotions_by_product_id))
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
