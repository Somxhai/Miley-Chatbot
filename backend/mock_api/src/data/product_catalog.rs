use crate::util::app_serializer::{de_float_or_string, de_null_float_string_to_string};
use chrono::NaiveDate;
use serde::{self, Deserialize, Serialize};
use uuid::Uuid;

#[derive(Debug, PartialEq, Deserialize, Serialize, Clone)]
pub struct ProductCatalog {
    #[serde(rename = "Product_ID", alias = "product_id")]
    pub product_id: Uuid,

    #[serde(rename = "Product_Name", alias = "product_name")]
    pub product_name: String,

    #[serde(rename = "Catagory", alias = "catagory")]
    pub catagory: String,

    #[serde(rename = "Supplier_ID", alias = "supplier_id")]
    pub supplier_id: String,

    #[serde(rename = "Supplier_Name", alias = "supplier_name")]
    pub supplier_name: String,

    #[serde(rename = "Stock_Quantity", alias = "stock_quantity")]
    pub stock_quantity: u32,

    #[serde(rename = "Reorder_Level", alias = "reorder_level")]
    pub reorder_level: u32,

    #[serde(rename = "Reorder_Quantity", alias = "reorder_quantity")]
    pub reorder_quantity: u32,

    #[serde(rename = "Unit_Price", alias = "unit_price")]
    #[serde(deserialize_with = "de_float_or_string")]
    pub unit_price: String,

    #[serde(rename = "Date_Received", alias = "date_received")]
    pub date_received: NaiveDate,

    #[serde(rename = "Last_Order_Date", alias = "last_order_date")]
    pub last_order_date: NaiveDate,

    #[serde(rename = "Expiration_Date", alias = "expiration_date")]
    pub expiration_date: NaiveDate,

    #[serde(rename = "Warehouse_Location", alias = "warehouse_location")]
    pub warehouse_location: String,

    #[serde(rename = "Sales_Volume", alias = "sales_volume")]
    pub sales_volume: u32,

    #[serde(rename = "Inventory_Turnover_Rate", alias = "inventory_turnover_rate")]
    pub inventory_turnover_rate: f64,

    #[serde(rename = "Status", alias = "status")]
    pub status: String,

    #[serde(rename = "Description", alias = "description")]
    pub description: Option<String>,
}
