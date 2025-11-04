use std::time::Instant;

use axum::extract::State;
use axum::routing::get;
use axum::{Json, Router};
use serde::{Deserialize, Serialize};
use shared::model::{product_catalog, product_promotion};

use crate::app::AppState;
use crate::error::AppError;
use crate::route::metrics::product::{ProductKPI, get_product_kpi};
use crate::route::metrics::promotion::{PromotionKPI, get_promotion_kpi};

mod product;
mod promotion;

pub fn dashboard_routes() -> Router<AppState> {
    Router::new()
        .route("/", get(get_dashboard))
        .route("/kpis", get(get_combined_kpis))
}

#[derive(Debug, Serialize)]
struct Dashboard {
    inventory_summary: InventorySummary,
    promotion_summary: PromotionSummary,
    data_quality: DataQualitySummary,
    alerts: AlertSummary,
    timestamp: String,
}

#[derive(Debug, Serialize)]
struct InventorySummary {
    total_products: u64,
    total_stock_value: String,
    low_stock_count: u64,
    out_of_stock_count: u64,
}

#[derive(Debug, Serialize)]
struct PromotionSummary {
    active_promotions: u64,
    promotion_coverage_percent: f64,
}

#[derive(Debug, Serialize)]
struct DataQualitySummary {
    completeness_score: f64,
    critical_issues: u64,
}

#[derive(Debug, Serialize)]
struct AlertSummary {
    reorder_needed: u64,
    expiring_soon: u64,
    expired_in_stock: u64,
}

async fn get_dashboard(State(state): State<AppState>) -> Result<Json<Dashboard>, AppError> {
    use sea_orm::EntityTrait;

    let products = product_catalog::Entity::find().all(&state.db).await?;
    let promotions = product_promotion::Entity::find().all(&state.db).await?;
    let now = chrono::Utc::now();

    // Inventory Summary
    let total_products = products.len() as u64;
    let total_stock_value: rust_decimal::Decimal = products
        .iter()
        .map(|p| {
            let qty = rust_decimal::Decimal::from(p.stock_quantity);
            qty * p.unit_price
        })
        .sum();

    let low_stock_count = products
        .iter()
        .filter(|p| p.stock_quantity > 0 && p.stock_quantity <= p.reorder_level)
        .count() as u64;

    let out_of_stock_count = products.iter().filter(|p| p.stock_quantity == 0).count() as u64;

    // Promotion Summary
    let active_promotions = promotions
        .iter()
        .filter(|p| p.is_active && p.start_at <= now && p.end_at >= now)
        .count() as u64;

    let mut products_with_promos = std::collections::HashSet::new();
    for promo in &promotions {
        if promo.is_active && promo.start_at <= now && promo.end_at >= now {
            products_with_promos.insert(&promo.product_id);
        }
    }

    let promotion_coverage_percent = if total_products > 0 {
        (products_with_promos.len() as f64 / total_products as f64) * 100.0
    } else {
        0.0
    };

    // Data Quality
    let complete_records = products
        .iter()
        .filter(|p| {
            !p.product_name.is_empty()
                && p.unit_price > rust_decimal::Decimal::ZERO
                && p.stock_quantity >= 0
                && p.category.is_some()
        })
        .count();

    let completeness_score = if total_products > 0 {
        (complete_records as f64 / total_products as f64) * 100.0
    } else {
        0.0
    };

    let negative_stock = products.iter().filter(|p| p.stock_quantity < 0).count();

    let today = chrono::Local::now().naive_local().date();
    let expired_in_stock = products
        .iter()
        .filter(|p| p.expiration_date < today && p.stock_quantity > 0)
        .count();

    let critical_issues = (negative_stock + expired_in_stock) as u64;

    // Alerts
    let reorder_needed = products
        .iter()
        .filter(|p| p.stock_quantity <= p.reorder_level)
        .count() as u64;

    let expiring_soon = products
        .iter()
        .filter(|p| {
            let days_until = (p.expiration_date - today).num_days();
            days_until <= 30 && days_until >= 0
        })
        .count() as u64;

    Ok(Json(Dashboard {
        inventory_summary: InventorySummary {
            total_products,
            total_stock_value: total_stock_value.to_string(),
            low_stock_count,
            out_of_stock_count,
        },
        promotion_summary: PromotionSummary {
            active_promotions,
            promotion_coverage_percent,
        },
        data_quality: DataQualitySummary {
            completeness_score,
            critical_issues,
        },
        alerts: AlertSummary {
            reorder_needed,
            expiring_soon,
            expired_in_stock: expired_in_stock as u64,
        },
        timestamp: chrono::Local::now().to_rfc3339(),
    }))
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CombinedKPIMetrics {
    pub product_kpis: ProductKPI,
    pub promotion_kpis: PromotionKPI,
    pub evaluation_timestamp: String,
    pub analysis_duration_ms: u128,
}

pub async fn get_combined_kpis(
    State(state): State<AppState>,
) -> Result<Json<CombinedKPIMetrics>, AppError> {
    let start_time = Instant::now(); // start timer

    let product_kpis = get_product_kpi(&state.db).await?;
    let promotion_kpis = get_promotion_kpi(&state.db).await?;

    let duration = start_time.elapsed().as_millis(); // measure elapsed time in milliseconds

    Ok(Json(CombinedKPIMetrics {
        product_kpis,
        promotion_kpis,
        evaluation_timestamp: chrono::Local::now().to_rfc3339(),
        analysis_duration_ms: duration, // include duration in response
    }))
}
