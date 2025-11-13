use aws_sdk_s3::primitives::ByteStream;
use chrono::Utc;
use eyre::Result;
use reqwest::Url;
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, env};
use tracing::info;
use validator::Validate;

use crate::{
    model::ProductCatalog,
    s3_manager::{build_arrow_from_products, build_schema},
};

mod model;
mod s3_manager;

#[derive(Deserialize, Debug)]
struct RootResponse {
    products: Vec<ProductCatalog>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt().init();

    #[cfg(debug_assertions)]
    {
        match dotenv::dotenv() {
            Ok(path) => tracing::info!("Loaded .env from: {:?}", path),
            Err(_) => tracing::warn!(".env file not found, using system environment variables"),
        }
    }

    let s3_uri = env::var("S3_URI").expect("Env var S3_URI must be set");

    let products = get_all_products().await?;

    let result = validate_products(products);

    log_raw_data(&result);

    // Upload to delta lake
    let schema = build_schema();
    let batch = build_arrow_from_products(schema.clone(), &result.data)?;

    let writer = shared::delta_lake::open_write().await?;
    info!(
        "Writing {} data to delta lake located at {}",
        batch.num_rows(),
        s3_uri
    );
    writer.write(vec![batch]).await?;
    info!("Successfully wrote {} products", result.valid_count);

    write_report(&result, s3_uri).await?;
    Ok(())
}

#[derive(Debug)]
pub struct ValidateResult {
    pub valid_count: usize,
    pub invalid_count: usize,
    pub field_errors: HashMap<String, usize>, // field name -> number of failures
    pub data: Vec<ProductCatalog>,
}

fn validate_products(products: Vec<ProductCatalog>) -> ValidateResult {
    let mut valid_products = Vec::new();
    let mut field_errors: HashMap<String, usize> = HashMap::new();
    let mut invalid_count = 0;

    for product in products {
        match product.validate() {
            Ok(_) => valid_products.push(product),
            Err(errors) => {
                invalid_count += 1;

                for (field, field_errors_list) in errors.field_errors().iter() {
                    let counter = field_errors.entry(field.to_string()).or_insert(0);
                    *counter += field_errors_list.len();
                }

                eprintln!(
                    "⚠️ Validation failed for product {}: {:#?}",
                    product.product_id, errors
                );
            }
        }
    }

    ValidateResult {
        valid_count: valid_products.len(),
        invalid_count,
        field_errors,
        data: valid_products,
    }
}

async fn get_all_products() -> Result<Vec<ProductCatalog>> {
    let api_url = env::var("MOCK_API_URL").expect("Env var MOCK_API_URL must be set");
    let mut url = Url::parse(&api_url)?;

    let mut products = Vec::new();

    let http_client = reqwest::Client::new();

    url.path_segments_mut()
        .expect("Cannot modify url")
        .push("product")
        .push("catalog");

    url.set_query(Some("limit=100"));

    loop {
        let resp = http_client
            .get(url.clone())
            .send()
            .await?
            .json::<RootResponse>()
            .await?;

        let next_cursor = resp.next_cursor;

        products.extend(resp.products);

        if let Some(cursor) = next_cursor {
            let format_cursor = format!("cursor={}", cursor);
            url.set_query(Some(&format_cursor));
        } else {
            break;
        }
    }

    Ok(products)
}

#[derive(Serialize)]
struct S3Report {
    valid_count: usize,
    invalid_count: usize,
    field_errors: HashMap<String, usize>,
}

fn log_raw_data(result: &ValidateResult) {
    info!(
        valid_count = result.valid_count,
        invalid_count = result.invalid_count,
        field_error = ?result.field_errors,
        "Product catalog validation finished"
    );
}

async fn write_report(result: &ValidateResult, s3_uri: String) -> Result<()> {
    let now = Utc::now();
    let timestamp = now.format("%Y-%m-%d_%H%M%S").to_string();
    info!("Start writing report for product catalog {}", timestamp);

    let report = S3Report {
        valid_count: result.valid_count,
        invalid_count: result.invalid_count,
        field_errors: result.field_errors.clone(),
    };
    let json = serde_json::to_vec_pretty(&report)?;

    // let region = env::var("AWS_REGION").unwrap_or_else(|_| "ap-southeast-2".to_string());
    // let config = aws_config::from_env()
    //     .region(aws_sdk_s3::config::Region::new(region))
    //     .load()
    //     .await;
    // Load AWS config
    let config = aws_config::load_from_env().await;
    let client = aws_sdk_s3::Client::new(&config);
    let bucket: String = s3_uri
        .trim_start_matches("s3://")
        .split('/')
        .next()
        .expect("Invalid S3 URI")
        .to_string();
    info!(bucket);

    let key = format!("report/product_catalog/{}.json", timestamp);

    // Upload to S3
    client
        .put_object()
        .bucket(bucket)
        .key(&key)
        .body(ByteStream::from(json))
        .send()
        .await?;

    info!("Successfully wrote report");

    Ok(())
}
