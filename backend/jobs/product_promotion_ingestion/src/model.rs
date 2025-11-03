use chrono::{DateTime, NaiveDateTime, Utc};
use serde::{Deserialize, Deserializer, Serialize};
use validator::Validate;

#[derive(Debug, Clone, Serialize, Deserialize, Validate)]
pub struct Promotion {
    #[validate(length(min = 1, message = "promotion_id must not be empty"))]
    pub promotion_id: String,

    #[validate(length(min = 1, message = "product_id must not be empty"))]
    pub product_id: String,

    #[validate(range(min = 0.0, message = "value must be non-negative"))]
    #[serde(deserialize_with = "parse_value")]
    pub value: f64,

    #[validate(length(min = 1, message = "name must not be empty"))]
    pub name: String,

    pub description: Option<String>,
    pub promo_type: Option<String>,

    #[serde(deserialize_with = "parse_datetime")]
    pub start_at: Option<NaiveDateTime>,

    #[serde(deserialize_with = "parse_datetime")]
    pub end_at: Option<NaiveDateTime>,

    pub is_active: Option<bool>,
}

fn parse_value<'de, D>(deserializer: D) -> Result<f64, D::Error>
where
    D: serde::Deserializer<'de>,
{
    let s = String::deserialize(deserializer)?;
    if s.trim().is_empty() {
        Ok(0.0)
    } else {
        s.parse::<f64>().map_err(serde::de::Error::custom)
    }
}

fn parse_datetime<'de, D>(deserializer: D) -> Result<Option<NaiveDateTime>, D::Error>
where
    D: Deserializer<'de>,
{
    let s: Option<String> = Option::deserialize(deserializer)?;
    if let Some(s) = s {
        // First parse as timezone-aware DateTime
        let dt_with_tz = DateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S%#z")
            .map_err(serde::de::Error::custom)?;
        // Convert to UTC and strip timezone → NaiveDateTime
        Ok(Some(dt_with_tz.with_timezone(&Utc).naive_utc()))
    } else {
        Ok(None)
    }
}
