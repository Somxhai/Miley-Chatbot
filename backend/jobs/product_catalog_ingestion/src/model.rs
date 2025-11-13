use chrono::{DateTime, NaiveDate};
use serde::{Deserialize, Deserializer, Serialize};
use validator::Validate;

#[derive(Debug, Clone, Serialize, Deserialize, Validate)]
pub struct ProductCatalog {
    #[validate(length(min = 1, message = "product_id must not be empty"))]
    #[serde(rename = "Product_ID")]
    pub product_id: String,

    #[validate(length(min = 1, message = "product_name must not be empty"))]
    #[serde(rename = "Product_Name")]
    pub product_name: String,

    #[serde(rename = "Catagory")]
    pub catagory: Option<String>,

    #[serde(rename = "Supplier_ID")]
    pub supplier_id: Option<String>,

    #[serde(rename = "Supplier_Name")]
    pub supplier_name: Option<String>,

    #[validate(range(min = 0, message = "stock_quantity must be non-negative"))]
    #[serde(rename = "Stock_Quantity", deserialize_with = "parse_i64_direct")]
    pub stock_quantity: i64,

    #[validate(range(min = 0, message = "reorder_level must be non-negative"))]
    #[serde(rename = "Reorder_Level", deserialize_with = "parse_i64_direct")]
    pub reorder_level: i64,

    #[validate(range(min = 0, message = "reorder_quantity must be non-negative"))]
    #[serde(rename = "Reorder_Quantity", deserialize_with = "parse_i64_direct")]
    pub reorder_quantity: i64,

    #[validate(range(min = 0.0, message = "unit_price must be non-negative"))]
    #[serde(rename = "Unit_Price", deserialize_with = "parse_price")]
    pub unit_price: f64,

    #[serde(rename = "Date_Received", deserialize_with = "parse_date")]
    pub date_received: Option<NaiveDate>,

    #[serde(rename = "Last_Order_Date", deserialize_with = "parse_date")]
    pub last_order_date: Option<NaiveDate>,

    #[serde(rename = "Expiration_Date", deserialize_with = "parse_date")]
    pub expiration_date: Option<NaiveDate>,

    #[serde(rename = "Warehouse_Location")]
    pub warehouse_location: Option<String>,

    #[validate(range(min = 0, message = "sales_volume must be non-negative"))]
    #[serde(rename = "Sales_Volume", deserialize_with = "parse_i64_direct")]
    pub sales_volume: i64,

    #[validate(range(min = 0.0, message = "inventory_turnover_rate must be non-negative"))]
    #[serde(
        rename = "Inventory_Turnover_Rate",
        deserialize_with = "parse_f64_direct"
    )]
    pub inventory_turnover_rate: f64,

    #[serde(rename = "Status")]
    pub status: Option<String>,

    #[serde(rename = "Description", default)]
    pub description: Option<String>,
}

// Parse integers directly (no string conversion needed)
fn parse_i64_direct<'de, D>(deserializer: D) -> Result<i64, D::Error>
where
    D: Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum IntOrString {
        Int(i64),
        String(String),
    }

    match IntOrString::deserialize(deserializer)? {
        IntOrString::Int(i) => Ok(i),
        IntOrString::String(s) => {
            if s.trim().is_empty() {
                Ok(0)
            } else {
                s.trim().parse::<i64>().map_err(serde::de::Error::custom)
            }
        }
    }
}

// Parse floats directly (no string conversion needed)
fn parse_f64_direct<'de, D>(deserializer: D) -> Result<f64, D::Error>
where
    D: Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum FloatOrString {
        Float(f64),
        Int(i64),
        String(String),
    }

    match FloatOrString::deserialize(deserializer)? {
        FloatOrString::Float(f) => Ok(f),
        FloatOrString::Int(i) => Ok(i as f64),
        FloatOrString::String(s) => {
            if s.trim().is_empty() {
                Ok(0.0)
            } else {
                s.trim().parse::<f64>().map_err(serde::de::Error::custom)
            }
        }
    }
}

// Parse price strings like "$20.00"
fn parse_price<'de, D>(deserializer: D) -> Result<f64, D::Error>
where
    D: Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum PriceValue {
        Float(f64),
        Int(i64),
        String(String),
    }

    match PriceValue::deserialize(deserializer)? {
        PriceValue::Float(f) => Ok(f),
        PriceValue::Int(i) => Ok(i as f64),
        PriceValue::String(s) => {
            let cleaned = s.trim().replace("$", "").replace(",", "");
            if cleaned.is_empty() {
                Ok(0.0)
            } else {
                cleaned.parse::<f64>().map_err(serde::de::Error::custom)
            }
        }
    }
}

fn parse_date<'de, D>(deserializer: D) -> Result<Option<NaiveDate>, D::Error>
where
    D: Deserializer<'de>,
{
    let s: Option<String> = Option::deserialize(deserializer)?;
    if let Some(s) = s {
        if s.trim().is_empty() {
            return Ok(None);
        }

        // Try multiple date formats
        // Format 1: YYYY-MM-DD
        if let Ok(date) = NaiveDate::parse_from_str(&s, "%Y-%m-%d") {
            return Ok(Some(date));
        }

        // Format 2: DD/MM/YYYY
        if let Ok(date) = NaiveDate::parse_from_str(&s, "%d/%m/%Y") {
            return Ok(Some(date));
        }

        // Format 3: MM/DD/YYYY
        if let Ok(date) = NaiveDate::parse_from_str(&s, "%m/%d/%Y") {
            return Ok(Some(date));
        }

        // Format 4: ISO 8601 with timezone (extract date part)
        if let Ok(dt) = DateTime::parse_from_rfc3339(&s) {
            return Ok(Some(dt.date_naive()));
        }

        Err(serde::de::Error::custom(format!(
            "Invalid date format: {}",
            s
        )))
    } else {
        Ok(None)
    }
}
