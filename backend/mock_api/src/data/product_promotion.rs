use crate::util::app_serializer::{
    de_any_to_string, de_float_or_string, de_null_float_string_to_string,
};
use chrono::NaiveDate;
use rust_decimal::Decimal;
use serde::{self, Deserialize, Serialize};
use uuid::Uuid;

#[derive(Debug, PartialEq, Deserialize, Serialize, Clone)]
pub struct Promotion {
    #[serde(rename = "promotion_id")]
    pub promotion_id: Uuid,
    #[serde(rename = "product_id")]
    pub product_id: Uuid,
    #[serde(rename = "name")]
    pub name: String,
    #[serde(rename = "description")]
    pub description: String,
    #[serde(rename = "promo_type")]
    pub promo_type: String,
    #[serde(rename = "value")]
    pub value: Option<Decimal>,
    #[serde(rename = "buy_qty")]
    pub buy_qty: Option<i32>,
    #[serde(rename = "get_qty")]
    pub get_qty: Option<i32>,
    #[serde(rename = "start_at")]
    pub start_at: NaiveDate,
    #[serde(rename = "end_at")]
    pub end_at: NaiveDate,
    #[serde(rename = "landing_url")]
    pub landing_url: Option<String>,
    #[serde(rename = "is_active")]
    pub is_active: bool,
    #[serde(rename = "created_at")]
    pub created_at: NaiveDate,
}
