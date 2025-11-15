use chrono::{DateTime, NaiveDateTime, Utc};
use rust_decimal::Decimal;
use serde::{Deserialize, Deserializer, Serialize};
use uuid::Uuid;
use validator::Validate;

#[derive(Debug, Clone, Serialize, Deserialize, Validate)]
#[validate(schema(function = "validate_date_range"))]
pub struct Promotion {
    #[serde(rename = "promotion_id")]
    #[validate(custom(function = "validate_uuid"))]
    pub promotion_id: Uuid,

    #[serde(rename = "product_id")]
    #[validate(custom(function = "validate_uuid"))]
    pub product_id: Uuid,

    #[serde(rename = "name")]
    #[validate(length(min = 1, message = "name must not be empty"))]
    pub name: String,

    #[serde(rename = "description")]
    #[validate(length(min = 1, message = "description must not be empty"))]
    pub description: String,

    #[serde(rename = "promo_type")]
    #[validate(length(min = 1, message = "promo_type must not be empty"))]
    pub promo_type: String,

    #[serde(rename = "value")]
    #[validate(custom(function = "validate_positive_decimal"))]
    pub value: Option<Decimal>,

    #[serde(rename = "buy_qty")]
    #[validate(range(min = 1, message = "buy_qty must be positive"))]
    pub buy_qty: Option<i32>,

    #[serde(rename = "get_qty")]
    #[validate(range(min = 1, message = "get_qty must be positive"))]
    pub get_qty: Option<i32>,

    #[serde(rename = "start_at")]
    #[serde(deserialize_with = "parse_datetime_required")]
    pub start_at: NaiveDateTime,

    #[serde(rename = "end_at")]
    #[serde(deserialize_with = "parse_datetime_required")]
    pub end_at: NaiveDateTime,

    #[serde(rename = "landing_url")]
    #[validate(url(message = "landing_url must be a valid URL"))]
    pub landing_url: Option<String>,

    #[serde(rename = "is_active")]
    pub is_active: bool,

    #[serde(rename = "created_at")]
    #[serde(deserialize_with = "parse_datetime_required")]
    pub created_at: NaiveDateTime,
}

// Custom validator for UUID (ensures it's not nil)
fn validate_uuid(uuid: &Uuid) -> Result<(), validator::ValidationError> {
    if uuid.is_nil() {
        return Err(validator::ValidationError::new("uuid_nil"));
    }
    Ok(())
}

// Custom validator for positive decimal values
fn validate_positive_decimal(value: &Decimal) -> Result<(), validator::ValidationError> {
    if *value < Decimal::ZERO {
        let mut error = validator::ValidationError::new("value_negative");
        error.message = Some("value must be non-negative".into());
        return Err(error);
    }
    Ok(())
}

// Custom validator to ensure end_at is after start_at (struct-level validation)
fn validate_date_range(promo: &Promotion) -> Result<(), validator::ValidationError> {
    if promo.end_at <= promo.start_at {
        let mut error = validator::ValidationError::new("end_before_start");
        error.message = Some("end_at must be after start_at".into());
        return Err(error);
    }
    Ok(())
}

// Deserializer for required datetime fields
fn parse_datetime_required<'de, D>(deserializer: D) -> Result<NaiveDateTime, D::Error>
where
    D: Deserializer<'de>,
{
    let s = String::deserialize(deserializer)?;

    // Try parsing with timezone first
    if let Ok(dt_with_tz) = DateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S%#z") {
        return Ok(dt_with_tz.with_timezone(&Utc).naive_utc());
    }

    // Try parsing without timezone
    if let Ok(naive_dt) = NaiveDateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S") {
        return Ok(naive_dt);
    }

    // Try ISO 8601 format
    if let Ok(dt) = DateTime::parse_from_rfc3339(&s) {
        return Ok(dt.with_timezone(&Utc).naive_utc());
    }

    // Try date-only format (YYYY-MM-DD) - set time to 00:00:00
    if let Ok(date) = chrono::NaiveDate::parse_from_str(&s, "%Y-%m-%d") {
        return Ok(date.and_hms_opt(0, 0, 0).unwrap());
    }

    Err(serde::de::Error::custom(format!(
        "Failed to parse datetime: {}",
        s
    )))
}

// Optional: Deserializer for optional datetime fields if needed
#[allow(dead_code)]
fn parse_datetime_optional<'de, D>(deserializer: D) -> Result<Option<NaiveDateTime>, D::Error>
where
    D: Deserializer<'de>,
{
    let s: Option<String> = Option::deserialize(deserializer)?;

    if let Some(s) = s {
        if s.trim().is_empty() {
            return Ok(None);
        }

        // Try parsing with timezone first
        if let Ok(dt_with_tz) = DateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S%#z") {
            return Ok(Some(dt_with_tz.with_timezone(&Utc).naive_utc()));
        }

        // Try parsing without timezone
        if let Ok(naive_dt) = NaiveDateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S") {
            return Ok(Some(naive_dt));
        }

        // Try ISO 8601 format
        if let Ok(dt) = DateTime::parse_from_rfc3339(&s) {
            return Ok(Some(dt.with_timezone(&Utc).naive_utc()));
        }

        Err(serde::de::Error::custom(format!(
            "Failed to parse datetime: {}",
            s
        )))
    } else {
        Ok(None)
    }
}
