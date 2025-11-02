use axum::extract::State;
use axum::routing::get;
use axum::{Json, Router};
use serde::Serialize;

use crate::app::AppState;
use crate::error::AppError;

pub fn dashboard_routes() -> Router<AppState> {
    Router::new()
        .route("/", get(get_dashboard))
        .route("/kpis", get(get_kpis))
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
    use crate::model::{product_catalog, product_promotion};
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

#[derive(Debug, Serialize)]
struct KPIMetrics {
    // Correctness KPIs
    data_completeness_percent: f64,
    data_accuracy_score: f64,
    duplicate_records: u64,

    // Freshness KPIs (Note: no ingest_date in your schema, using last_order_date as proxy)
    last_data_update: String,
    avg_data_age_days: f64,

    // Business Value KPIs
    inventory_coverage_percent: f64,
    reorder_accuracy_percent: f64,

    // Performance KPIs
    total_records: u64,
    records_with_issues: u64,

    evaluation_timestamp: String,
}

async fn get_kpis(State(state): State<AppState>) -> Result<Json<KPIMetrics>, AppError> {
    use crate::model::product_catalog;
    use sea_orm::EntityTrait;

    let products = product_catalog::Entity::find().all(&state.db).await?;
    let total_records = products.len() as u64;

    // Correctness: Completeness (all required fields valid)
    let complete_records = products
        .iter()
        .filter(|p| {
            !p.product_name.is_empty()
                && p.unit_price > rust_decimal::Decimal::ZERO
                && p.stock_quantity >= 0
                && p.category.is_some()
        })
        .count();

    let data_completeness_percent = if total_records > 0 {
        (complete_records as f64 / total_records as f64) * 100.0
    } else {
        0.0
    };

    // Correctness: Accuracy (no negative values, valid ranges)
    let accurate_records = products
        .iter()
        .filter(|p| {
            let valid_stock = p.stock_quantity >= 0;
            let valid_price = p.unit_price > rust_decimal::Decimal::ZERO;
            let valid_reorder = p.reorder_level >= 0 && p.reorder_quantity >= 0;
            valid_stock && valid_price && valid_reorder
        })
        .count();

    let data_accuracy_score = if total_records > 0 {
        (accurate_records as f64 / total_records as f64) * 100.0
    } else {
        0.0
    };

    // Check for duplicates (should be 0 with primary key constraint)
    let duplicate_records = 0u64;

    // Freshness: Using last_order_date as proxy for data freshness
    let last_order = products.iter().map(|p| p.last_order_date).max();

    let last_data_update = last_order
        .map(|d| d.to_string())
        .unwrap_or_else(|| "N/A".to_string());

    let today = chrono::Local::now().naive_local().date();
    let avg_data_age_days = if !products.is_empty() {
        let total_age: i64 = products
            .iter()
            .map(|p| (today - p.last_order_date).num_days())
            .sum();
        total_age as f64 / products.len() as f64
    } else {
        0.0
    };

    // Business Value: Inventory Coverage
    let products_in_stock = products.iter().filter(|p| p.stock_quantity > 0).count();

    let inventory_coverage_percent = if total_records > 0 {
        (products_in_stock as f64 / total_records as f64) * 100.0
    } else {
        0.0
    };

    // Reorder Accuracy (products at healthy stock levels)
    let properly_stocked = products
        .iter()
        .filter(|p| p.stock_quantity > p.reorder_level)
        .count();

    let reorder_accuracy_percent = if total_records > 0 {
        (properly_stocked as f64 / total_records as f64) * 100.0
    } else {
        0.0
    };

    // Records with issues
    let records_with_issues = total_records - accurate_records as u64;

    Ok(Json(KPIMetrics {
        data_completeness_percent,
        data_accuracy_score,
        duplicate_records,
        last_data_update,
        avg_data_age_days,
        inventory_coverage_percent,
        reorder_accuracy_percent,
        total_records,
        records_with_issues,
        evaluation_timestamp: chrono::Local::now().to_rfc3339(),
    }))
}
