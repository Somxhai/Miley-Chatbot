use crate::{
    app::AppState, data::product_promotion::Promotion, error::AppError, util::file::read_csv,
};
use axum::{Json, Router, routing::post};
use chrono::NaiveDate;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use tracing::error;

pub fn promotion_route() -> Router<AppState> {
    Router::new().route("/product", post(get_promotions_by_product_id))
}

// Struct to deserialize the incoming JSON body
// e.g., { "product_ids": ["prod_1", "prod_2"] }
#[derive(Debug, Deserialize)]
pub struct PromotionParams {
    product_ids: Vec<String>,
    until_date: Option<NaiveDate>,
}

// Struct to serialize the JSON response
// e.g., { "promotions": [ ... ] }
#[derive(Debug, Serialize)]
struct PromotionResponse {
    promotions: Vec<Promotion>,
}

/// Axum handler to get promotions for a specific list of product IDs
async fn get_promotions_by_product_id(
    Json(params): Json<PromotionParams>,
) -> Result<Json<PromotionResponse>, AppError> {
    // Note: Assuming "data/promotions.csv" is the correct path.
    // Adjust this path if your file is located elsewhere.
    let all_promotions = read_csv::<Promotion, _>("data/promotion.csv")
        .inspect_err(|e| error!("Error reading promotions CSV: {:?}", e))?;

    // For efficient lookup, convert the input list of product IDs into a HashSet
    let product_id_set: HashSet<String> = params.product_ids.into_iter().collect();

    // Filter all promotions down to only the ones whose product_id is in the set
    let matching_promotions: Vec<Promotion> = all_promotions
        .into_iter()
        .filter(|p| {
            // We assume the `Promotion` struct has a `product_id: String` field
            let contain_id = product_id_set.contains(&p.product_id);
            let within_date = params.until_date.map_or(true, |until_date| {
                NaiveDate::parse_from_str(&p.end_at, "%Y-%m-%d %H:%M:%S%#z")
                    .map_or(false, |end_at| end_at <= until_date)
            });

            contain_id && within_date
        })
        .collect();

    // Return the matching promotions
    Ok(Json(PromotionResponse {
        promotions: matching_promotions,
    }))
}
