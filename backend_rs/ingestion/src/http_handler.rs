use std::{env, sync::Arc};

use deltalake::arrow::{
    datatypes::{DataType, Field, Schema},
    error::ArrowError,
    record_batch::RecordBatch,
};
use lambda_http::{Body, Error, Request, RequestPayloadExt, Response};
use serde::{Deserialize, Serialize};
use shared::{delta_lake::open_write, entity::ProductCatalog};
use url::Url;

#[cfg(debug_assertions)]
fn load_env() {
    dotenv::dotenv().ok();
}

#[derive(Deserialize)]
struct LambdaPayload {
    cursor: Option<String>,
    limit: Option<i32>,
}

#[derive(Deserialize, Debug)]
struct ProductCatalogJson {
    products: Vec<ProductCatalog>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
    // #[serde(default)]
    // limit: String,
}

#[derive(Serialize)]
struct LambdaResponse {
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
}

/// This is the main body for the function.
/// Write your code inside it.
/// There are some code example in the following URLs:
/// - https://github.com/awslabs/aws-lambda-rust-runtime/tree/main/examples
pub(crate) async fn function_handler(event: Request) -> Result<Response<Body>, Error> {
    #[cfg(debug_assertions)]
    load_env();

    let payload = event
        .payload::<LambdaPayload>()?
        .unwrap_or_else(|| LambdaPayload {
            cursor: None,
            limit: Some(1000),
        });

    let cursor = payload.cursor;
    let limit = payload.limit.unwrap_or(1000).to_string();

    let api_url = env::var("SEVEN_ELEVEN_API").expect("SEVEN_ELEVEN_API must be set");
    // Fetch data from API
    let client = reqwest::Client::new();

    let mut query_params = vec![("limit", limit.as_str())];
    if let Some(c) = cursor.as_deref() {
        // as_deref() -> Option<&str>
        query_params.push(("cursor", c));
    }
    let url = Url::parse(&api_url)?;
    let url = url.join("/product/catalog")?;

    let resp = client.get(url.as_str()).query(&query_params).send().await?;
    let body = resp.text().await?; // consumes resp

    // parse JSON from the raw string
    let data: ProductCatalogJson = serde_json::from_str(&body)?;

    // Extract some useful information from the request
    // let who = event
    //     .query_string_parameters_ref()
    //     .and_then(|params| params.first("name"))
    //     .unwrap_or("world");
    // let message = format!("Hello {who}, this is an AWS Lambda HTTP request");
    //
    // // Return something that implements IntoResponse.
    // // It will be serialized to the right response event automatically by the runtime
    let json = serde_json::to_string(&LambdaResponse {
        next_cursor: data.next_cursor,
    })
    .expect("Something went wrong with serde_json");

    let writer = open_write().await?;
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
        // Field::new(
        //     "timestamp",
        //     DataType::Timestamp(TimeUnit::Millisecond, Some("UTC".into())),
        //     false,
        // ),
    ]);
    let records = build_arrow_arrays(schema, data.products)?;

    writer.write(vec![records]).await?;

    let resp = Response::builder()
        .status(200)
        .header("content-type", "application/json")
        .body(Body::from(json))
        .map_err(Box::new)?;
    Ok(resp)
}

#[cfg(test)]
fn load_env_for_tests() {
    dotenv::dotenv().ok();
}

#[cfg(test)]
mod tests {
    use super::*;
    use lambda_http::{Body, Request};

    #[tokio::test]
    async fn test_empty_payload() {
        load_env_for_tests();

        let request = Request::default();
        let response = function_handler(request).await.unwrap();
        println!("{}", response.status());
        assert_eq!(response.status(), 200);

        let body = std::str::from_utf8(response.body()).unwrap();
        assert!(body.contains("nextCursor"));
    }

    #[tokio::test]
    async fn test_with_json_payload() {
        load_env_for_tests();

        let json_payload = r#"{"cursor": "test_cursor", "limit": 10}"#;
        let mut request = Request::default();
        *request.body_mut() = Body::from(json_payload);

        let response = function_handler(request).await.unwrap();
        assert_eq!(response.status(), 200);

        let body = std::str::from_utf8(response.body()).unwrap();
        println!("{}", body);
        assert!(body.contains("nextCursor"));
    }
}

fn build_arrow_arrays(
    schema: Schema,
    products: Vec<ProductCatalog>,
) -> Result<RecordBatch, ArrowError> {
    use chrono::NaiveDate;
    use deltalake::arrow::array::{Date32Array, Float64Array, StringArray, UInt32Array};
    let date_to_days = |date: NaiveDate| -> i32 {
        (date - NaiveDate::from_ymd_opt(1970, 1, 1).unwrap()).num_days() as i32
    };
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

    // let now = chrono::Utc::now().timestamp_millis();
    // let timestamps: Vec<i64> = vec![now; products.len()];
    // let timestamp_array: ArrayRef =
    //     Arc::new(PrimitiveArray::<TimestampMillisecondType>::from_iter_values(timestamps));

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
    // let timestamp_array = TimestampMillisecondArray::from(timestamps);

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
            // Arc::new(timestamp_array),
        ],
    )?;

    Ok(batch)
}
