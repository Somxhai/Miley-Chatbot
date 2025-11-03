use axum::extract::{Query, State};
use axum::routing::{get, post};
use axum::{Json, Router};
use sea_orm::prelude::Uuid;
use sea_orm::{ColumnTrait, EntityTrait, PaginatorTrait, QueryFilter, QueryOrder};
use serde::{Deserialize, Serialize};

// สมมติว่าไฟล์เหล่านี้อยู่ที่ crate root หรือใน mod.rs ที่เหมาะสม
use crate::app::AppState;
use crate::error::AppError;
use shared::model::product_promotion;

// --- Router ---

pub fn promotion_routes() -> Router<AppState> {
    Router::new()
        .route("/", get(get_all_promotions))
        .route("/", post(filter_promotions))
        .route("/lookup", get(get_promotion_by_id))
}

// --- Structs ---

#[derive(Deserialize)]
struct PromotionQuery {
    id: Uuid,
}

#[derive(Debug, Deserialize)]
pub enum SortOrder {
    #[serde(rename = "asc")]
    Asc,
    #[serde(rename = "desc")]
    Desc,
}

#[derive(Debug, Deserialize)]
pub struct PromotionFilter {
    // Exact match filters
    pub product_id: Option<String>,
    pub promo_type: Option<String>,

    // Boolean-style filter
    pub is_active: Option<bool>,

    // Sorting
    pub sort_by: Option<String>, // e.g., "start_at", "created_at"
    pub sort_order: Option<SortOrder>,

    // Pagination
    pub page: Option<u64>,
    pub page_size: Option<u64>,
}

#[derive(Debug, Serialize)]
pub struct PaginatedResult<T> {
    pub items: Vec<T>,
    pub total_items: u64,
    pub total_pages: u64,
    pub current_page: u64,
}

// --- Handlers ---

#[axum::debug_handler]
async fn get_promotion_by_id(
    Query(query): Query<PromotionQuery>,
    State(state): State<AppState>,
) -> Result<Json<product_promotion::Model>, AppError> {
    let promo = product_promotion::Entity::find_by_id(query.id)
        .one(&state.db)
        .await
        .map_err(AppError::DbError)?;

    let promo = promo.ok_or(AppError::NotFound)?;
    Ok(Json(promo))
}

#[axum::debug_handler]
async fn get_all_promotions(
    State(state): State<AppState>,
    Query(filter): Query<PromotionFilter>,
) -> Result<Json<PaginatedResult<product_promotion::Model>>, AppError> {
    filter_logic(state, filter).await
}

#[axum::debug_handler]
async fn filter_promotions(
    State(state): State<AppState>,
    Json(filter): Json<PromotionFilter>,
) -> Result<Json<PaginatedResult<product_promotion::Model>>, AppError> {
    filter_logic(state, filter).await
}

// --- Core Logic ---

async fn filter_logic(
    state: AppState,
    filter: PromotionFilter,
) -> Result<Json<PaginatedResult<product_promotion::Model>>, AppError> {
    let mut query = product_promotion::Entity::find();

    // 1. Filtering Logic
    if let Some(product_id) = filter.product_id {
        query = query.filter(product_promotion::Column::ProductId.eq(product_id));
    }

    if let Some(promo_type) = filter.promo_type {
        query = query.filter(product_promotion::Column::PromoType.eq(promo_type));
    }

    if let Some(is_active) = filter.is_active {
        query = query.filter(product_promotion::Column::IsActive.eq(is_active));
    }

    // 2. Sorting Logic
    let sort_order = match filter.sort_order {
        Some(SortOrder::Desc) => sea_orm::Order::Desc,
        _ => sea_orm::Order::Asc,
    };

    if let Some(sort_by_field) = filter.sort_by {
        query = match sort_by_field.as_str() {
            "start_at" => query.order_by(product_promotion::Column::StartAt, sort_order),
            "end_at" => query.order_by(product_promotion::Column::EndAt, sort_order),
            "created_at" => query.order_by(product_promotion::Column::CreatedAt, sort_order),
            _ => query.order_by(product_promotion::Column::PromotionId, sea_orm::Order::Asc),
        };
    } else {
        query = query.order_by(product_promotion::Column::PromotionId, sea_orm::Order::Asc);
    }

    // 3. Pagination Logic
    let page = filter.page.unwrap_or(1);
    let page_size = filter.page_size.unwrap_or(25);

    if page == 0 {
        return Err(AppError::BadRequest(
            "Page number must be 1 or greater.".to_string(),
        ));
    }

    let paginator = query.paginate(&state.db, page_size);
    let total_items = paginator.num_items().await?;
    let total_pages = paginator.num_pages().await?;

    let items = paginator.fetch_page(page - 1).await?;

    let response = PaginatedResult {
        items,
        total_items,
        total_pages,
        current_page: page,
    };

    Ok(Json(response))
}
