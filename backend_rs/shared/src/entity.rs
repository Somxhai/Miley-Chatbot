use chrono::NaiveDate;
use serde::{Deserialize, Serialize};

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct ProductCatalog {
    pub product_id: String,
    pub product_name: String,
    pub catagory: String,
    pub supplier_id: String,
    pub supplier_name: String,
    pub stock_quantity: u32,
    pub reorder_level: u32,
    pub reorder_quantity: u32,
    pub unit_price: f64,

    pub date_received: NaiveDate,
    pub last_order_date: NaiveDate,
    pub expiration_date: NaiveDate,

    pub warehouse_location: String,
    pub sales_volume: u32,
    pub inventory_turnover_rate: f64,
    pub status: String,
}
