use serde::{self, Deserialize, Serialize};

#[derive(Debug, PartialEq, Deserialize, Serialize, Clone)]
pub struct Promotion {
    #[serde(rename = "promotion_id")]
    pub promotion_id: String,
    #[serde(rename = "product_id")]
    pub product_id: String,
    #[serde(rename = "name")]
    pub name: String,
    #[serde(rename = "description")]
    pub description: String,
    #[serde(rename = "promo_type")]
    pub promo_type: String,
    #[serde(rename = "value")]
    pub value: String,
    #[serde(rename = "buy_qty")]
    pub buy_qty: String,
    #[serde(rename = "get_qty")]
    pub get_qty: String,
    #[serde(rename = "start_at")]
    pub start_at: String,
    #[serde(rename = "end_at")]
    pub end_at: String,
    #[serde(rename = "landing_url")]
    pub landing_url: String,
    #[serde(rename = "is_active")]
    pub is_active: String,
    #[serde(rename = "created_at")]
    pub created_at: String,
}
