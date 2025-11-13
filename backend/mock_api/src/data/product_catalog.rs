use serde::{self, Deserialize, Serialize};

#[derive(Debug, PartialEq, Deserialize, Serialize, Clone)]
pub struct ProductCatalog {
    #[serde(rename = "Product_ID")]
    pub product_id: String,
    #[serde(rename = "Product_Name")]
    pub product_name: String,
    #[serde(rename = "Catagory")]
    pub catagory: String,
    #[serde(rename = "Supplier_ID")]
    pub supplier_id: String,
    #[serde(rename = "Supplier_Name")]
    pub supplier_name: String,
    #[serde(rename = "Stock_Quantity")]
    pub stock_quantity: u32,
    #[serde(rename = "Reorder_Level")]
    pub reorder_level: u32,
    #[serde(rename = "Reorder_Quantity")]
    pub reorder_quantity: u32,
    #[serde(rename = "Unit_Price")]
    pub unit_price: String,
    #[serde(rename = "Date_Received")]
    pub date_received: String,
    #[serde(rename = "Last_Order_Date")]
    pub last_order_date: String,
    #[serde(rename = "Expiration_Date")]
    pub expiration_date: String,
    #[serde(rename = "Warehouse_Location")]
    pub warehouse_location: String,
    #[serde(rename = "Sales_Volume")]
    pub sales_volume: u32,
    #[serde(rename = "Inventory_Turnover_Rate")]
    pub inventory_turnover_rate: f64,
    #[serde(rename = "Status")]
    pub status: String,
    #[serde(rename = "Description")]
    pub description: Option<String>,
}
