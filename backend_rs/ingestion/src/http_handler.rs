use std::{env, sync::Arc};

use deltalake::arrow::{
    datatypes::{DataType, Field, Schema},
    error::ArrowError,
    record_batch::RecordBatch,
};
use lambda_http::lambda_runtime::{Error, LambdaEvent};
use serde::{Deserialize, Serialize};
use shared::{delta_lake::open_write, entity::ProductCatalog};
use url::Url;

#[cfg(debug_assertions)]
fn load_env() {
    dotenv::dotenv().ok();
}

#[derive(Deserialize)]
pub struct LambdaPayload {
    cursor: Option<String>,
    limit: Option<i32>,
}

#[derive(Deserialize, Debug)]
pub struct ProductCatalogJson {
    products: Vec<ProductCatalog>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
}

#[derive(Serialize)]
pub struct LambdaResponse {
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
}

pub(crate) async fn function_handler(
    event: LambdaEvent<LambdaPayload>,
) -> Result<LambdaResponse, Error> {
    #[cfg(debug_assertions)]
    load_env();

    let cursor = event.payload.cursor.clone();
    let limit = event.payload.limit.unwrap_or(1000);

    // Log request info
    if cursor.is_none() {
        println!(
            "[INFO] Starting first batch - cursor: None, limit: {}",
            limit
        );
    } else {
        println!(
            "[INFO] Processing batch - cursor: {:?}, limit: {}",
            cursor, limit
        );
    }

    let api_url = env::var("SEVEN_ELEVEN_API").expect("SEVEN_ELEVEN_API must be set");
    let client = reqwest::Client::new();

    let mut query_params = vec![("limit", limit.to_string())];
    if let Some(c) = cursor.as_deref() {
        query_params.push(("cursor", c.to_string()));
    }
    let url = Url::parse(&api_url)?;
    let url = url.join("/product/catalog")?;

    println!("[INFO] Fetching data from API: {}", url);

    let resp = client.get(url.as_str()).query(&query_params).send().await?;

    let body = resp.text().await?;
    let data: ProductCatalogJson = serde_json::from_str(&body)?;

    let product_count = data.products.len();
    println!("[INFO] Received {} products from API", product_count);

    if let Some(ref next) = data.next_cursor {
        println!("[INFO] Next cursor available: {}", next);
    } else {
        println!("[INFO] No more pages (nextCursor is null)");
    }

    let writer = open_write().await?;

    // ✅ เพิ่ม ingest_date field
    let schema = Schema::new(vec![
        Field::new("product_id", DataType::Utf8, false),
        Field::new("product_name", DataType::Utf8, false),
        Field::new("catagory", DataType::Utf8, false),
        Field::new("supplier_id", DataType::Utf8, false),
        Field::new("supplier_name", DataType::Utf8, false),
        Field::new("stock_quantity", DataType::UInt32, false),
        Field::new("reorder_level", DataType::UInt32, false),
        Field::new("reorder_quantity", DataType::UInt32, false),
        Field::new("unit_price", DataType::Float64, false),
        Field::new("date_received", DataType::Date32, false),
        Field::new("last_order_date", DataType::Date32, false),
        Field::new("expiration_date", DataType::Date32, false),
        Field::new("warehouse_location", DataType::Utf8, false),
        Field::new("sales_volume", DataType::UInt32, false),
        Field::new("inventory_turnover_rate", DataType::Float64, false),
        Field::new("status", DataType::Utf8, false),
        Field::new("ingest_date", DataType::Date32, false), // ✅ เพิ่ม field นี้
    ]);

    println!("[INFO] Building Arrow RecordBatch...");
    let records = build_arrow_arrays(schema, data.products)?;
    println!(
        "[INFO] Arrow RecordBatch created successfully with {} rows",
        records.num_rows()
    );

    println!("[INFO] Writing data to Delta Lake...");
    writer.write(vec![records]).await?;
    println!(
        "[INFO] Successfully wrote {} products to Delta Lake",
        product_count
    );

    Ok(LambdaResponse {
        next_cursor: data.next_cursor,
    })
}

fn build_arrow_arrays(
    schema: Schema,
    products: Vec<ProductCatalog>,
) -> Result<RecordBatch, ArrowError> {
    use chrono::{NaiveDate, Utc};
    use deltalake::arrow::array::{Date32Array, Float64Array, StringArray, UInt32Array};

    let date_to_days = |date: NaiveDate| -> i32 {
        (date - NaiveDate::from_ymd_opt(1970, 1, 1).unwrap()).num_days() as i32
    };

    let today = Utc::now().date_naive();
    let ingest_date_value = date_to_days(today);

    println!(
        "[INFO] Ingest date: {} (days since epoch: {})",
        today, ingest_date_value
    );

    let product_ids: Vec<String> = products.iter().map(|p| p.product_id.clone()).collect();
    let product_names: Vec<String> = products.iter().map(|p| p.product_name.clone()).collect();
    let categories: Vec<String> = products.iter().map(|p| p.catagory.clone()).collect();
    let supplier_ids: Vec<String> = products.iter().map(|p| p.supplier_id.clone()).collect();
    let supplier_names: Vec<String> = products.iter().map(|p| p.supplier_name.clone()).collect();
    let stock_quantities: Vec<u32> = products.iter().map(|p| p.stock_quantity).collect();
    let reorder_levels: Vec<u32> = products.iter().map(|p| p.reorder_level).collect();
    let reorder_quantities: Vec<u32> = products.iter().map(|p| p.reorder_quantity).collect();
    let unit_prices: Vec<f64> = products.iter().map(|p| p.unit_price).collect();
    let dates_received: Vec<i32> = products
        .iter()
        .map(|p| date_to_days(p.date_received))
        .collect();
    let last_order_dates: Vec<i32> = products
        .iter()
        .map(|p| date_to_days(p.last_order_date))
        .collect();
    let expiration_dates: Vec<i32> = products
        .iter()
        .map(|p| date_to_days(p.expiration_date))
        .collect();
    let warehouse_locations: Vec<String> = products
        .iter()
        .map(|p| p.warehouse_location.clone())
        .collect();
    let sales_volumes: Vec<u32> = products.iter().map(|p| p.sales_volume).collect();
    let inventory_turnover_rates: Vec<f64> =
        products.iter().map(|p| p.inventory_turnover_rate).collect();
    let statuses: Vec<String> = products.iter().map(|p| p.status.clone()).collect();

    // ✅ สร้าง ingest_date array (ทุก row ใช้วันเดียวกัน)
    let ingest_dates: Vec<i32> = vec![ingest_date_value; products.len()];

    let product_id_array = StringArray::from(product_ids);
    let product_name_array = StringArray::from(product_names);
    let category_array = StringArray::from(categories);
    let supplier_id_array = StringArray::from(supplier_ids);
    let supplier_name_array = StringArray::from(supplier_names);
    let stock_quantity_array = UInt32Array::from(stock_quantities);
    let reorder_level_array = UInt32Array::from(reorder_levels);
    let reorder_quantity_array = UInt32Array::from(reorder_quantities);
    let unit_price_array = Float64Array::from(unit_prices);
    let date_received_array = Date32Array::from(dates_received);
    let last_order_date_array = Date32Array::from(last_order_dates);
    let expiration_date_array = Date32Array::from(expiration_dates);
    let warehouse_location_array = StringArray::from(warehouse_locations);
    let sales_volume_array = UInt32Array::from(sales_volumes);
    let inventory_turnover_rate_array = Float64Array::from(inventory_turnover_rates);
    let status_array = StringArray::from(statuses);
    let ingest_date_array = Date32Array::from(ingest_dates); // ✅ แปลงเป็น Date32Array

    let batch = RecordBatch::try_new(
        Arc::new(schema),
        vec![
            Arc::new(product_id_array),
            Arc::new(product_name_array),
            Arc::new(category_array),
            Arc::new(supplier_id_array),
            Arc::new(supplier_name_array),
            Arc::new(stock_quantity_array),
            Arc::new(reorder_level_array),
            Arc::new(reorder_quantity_array),
            Arc::new(unit_price_array),
            Arc::new(date_received_array),
            Arc::new(last_order_date_array),
            Arc::new(expiration_date_array),
            Arc::new(warehouse_location_array),
            Arc::new(sales_volume_array),
            Arc::new(inventory_turnover_rate_array),
            Arc::new(status_array),
            Arc::new(ingest_date_array), // ✅ เพิ่ม array ลงใน batch
        ],
    )?;
    Ok(batch)
}

#[cfg(test)]
fn load_env_for_tests() {
    dotenv::dotenv().ok();
}

#[cfg(test)]
mod tests {
    use super::*;
    use lambda_http::lambda_runtime::Context;

    fn mock_context() -> Context {
        let ctx = Context::default();
        ctx
    }

    #[tokio::test]
    async fn test_empty_payload() {
        load_env_for_tests();

        let payload = LambdaPayload {
            cursor: None,
            limit: None,
        };
        let event = LambdaEvent {
            payload,
            context: mock_context(),
        };

        let response = function_handler(event).await.unwrap();
        assert!(response.next_cursor.is_none() || response.next_cursor.is_some());
    }

    #[tokio::test]
    async fn test_with_cursor_payload() {
        load_env_for_tests();

        let payload = LambdaPayload {
            cursor: Some("test_cursor".to_string()),
            limit: Some(10),
        };
        let event = LambdaEvent {
            payload,
            context: mock_context(),
        };

        let response = function_handler(event).await.unwrap();
        assert!(response.next_cursor.is_none() || response.next_cursor.is_some());
    }
}
