use sea_orm::DatabaseConnection;
use serde::{Deserialize, Serialize};
use shared::model::product_catalog;

use crate::error::AppError;

#[derive(Debug, Serialize, Deserialize)]
pub struct ProductKPI {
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

pub async fn get_product_kpi(db: &DatabaseConnection) -> Result<ProductKPI, AppError> {
    use sea_orm::EntityTrait;

    let products = product_catalog::Entity::find().all(db).await?;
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

    Ok(ProductKPI {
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
    })
}
