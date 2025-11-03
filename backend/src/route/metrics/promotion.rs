use sea_orm::{DatabaseConnection, EntityTrait};
use serde::{Deserialize, Serialize};
use shared::model::{product_catalog, product_promotion};

use crate::error::AppError;

#[derive(Debug, Serialize, Deserialize)]
pub struct PromotionKPI {
    pub total_promotions: u64,
    pub active_promotions: u64,
    pub expired_promotions: u64,
    pub upcoming_promotions: u64,
    pub data_completeness_percent: f64,
    pub promotions_with_invalid_dates: u64,
    pub promotions_missing_products: u64,
    pub avg_promotion_duration_days: f64,
    pub active_promotion_coverage_percent: f64, // % of products with active promos
}

pub async fn get_promotion_kpi(db: &DatabaseConnection) -> Result<PromotionKPI, AppError> {
    use chrono::Utc;

    let promotions = product_promotion::Entity::find().all(db).await?;
    let products = product_catalog::Entity::find().all(db).await?;

    let total_promotions = promotions.len() as u64;
    let now = Utc::now();

    // Active promotions (current time between start_at and end_at, is_active = true)
    let active_promotions = promotions
        .iter()
        .filter(|p| p.is_active && p.start_at <= now && p.end_at >= now)
        .count() as u64;

    // Expired promotions
    let expired_promotions = promotions.iter().filter(|p| p.end_at < now).count() as u64;

    // Upcoming promotions
    let upcoming_promotions = promotions
        .iter()
        .filter(|p| p.start_at > now && p.is_active)
        .count() as u64;

    // Data completeness
    let complete_promotions = promotions
        .iter()
        .filter(|p| {
            !p.name.is_empty()
                && !p.product_id.is_empty()
                && !p.promo_type.is_empty()
                && p.start_at < p.end_at
        })
        .count();

    let data_completeness_percent = if total_promotions > 0 {
        (complete_promotions as f64 / total_promotions as f64) * 100.0
    } else {
        0.0
    };

    // Invalid date ranges
    let promotions_with_invalid_dates =
        promotions.iter().filter(|p| p.start_at >= p.end_at).count() as u64;

    // Promotions referencing non-existent products
    let product_ids: std::collections::HashSet<_> =
        products.iter().map(|p| &p.product_id).collect();

    let promotions_missing_products = promotions
        .iter()
        .filter(|p| !product_ids.contains(&p.product_id))
        .count() as u64;

    // Average promotion duration
    let avg_promotion_duration_days = if !promotions.is_empty() {
        let total_duration: i64 = promotions
            .iter()
            .map(|p| (p.end_at - p.start_at).num_days())
            .sum();
        total_duration as f64 / promotions.len() as f64
    } else {
        0.0
    };

    // Active promotion coverage (% of products with active promotions)
    let products_with_active_promos: std::collections::HashSet<_> = promotions
        .iter()
        .filter(|p| p.is_active && p.start_at <= now && p.end_at >= now)
        .map(|p| &p.product_id)
        .collect();

    let active_promotion_coverage_percent = if !products.is_empty() {
        (products_with_active_promos.len() as f64 / products.len() as f64) * 100.0
    } else {
        0.0
    };

    Ok(PromotionKPI {
        total_promotions,
        active_promotions,
        expired_promotions,
        upcoming_promotions,
        data_completeness_percent,
        promotions_with_invalid_dates,
        promotions_missing_products,
        avg_promotion_duration_days,
        active_promotion_coverage_percent,
    })
}
