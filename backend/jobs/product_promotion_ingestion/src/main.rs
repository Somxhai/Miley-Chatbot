use aws_sdk_s3::primitives::ByteStream;
use chrono::Utc;
use eyre::Result;
use reqwest::Url;
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, env};
use tracing::info;
use validator::Validate;

use crate::{
    model::Promotion,
    s3_mananager::{build_arrow_from_promos, build_schema},
};
mod model;
mod s3_mananager;
#[derive(Deserialize, Debug)]
struct RootResponse {
    promotions: Vec<Promotion>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
    // limit: i32,
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt().init();
    dotenv::dotenv().ok();

    let s3_uri = env::var("S3_URI").expect("Env var S3_URI must be set");

    let promotions = get_all_promos().await?;

    let result = validate_promos(promotions);

    log_raw_data(&result);

    // Upload to delta lake
    let schema = build_schema();
    let batch = build_arrow_from_promos(schema.clone(), &result.data)?;

    let writer = shared::delta_lake::open_write().await?;
    info!(
        "Writing {} data to delta lake located at {}",
        batch.num_rows(),
        s3_uri
    );
    writer
        .write(vec![batch])
        .with_save_mode(deltalake::protocol::SaveMode::Append)
        .with_schema_mode(deltalake::operations::write::SchemaMode::Merge)
        .with_partition_columns(vec!["ingest_date".to_string()])
        .await?;
    info!("Successfully wrote {} promotions", result.valid_count);

    write_report(&result, s3_uri).await?;
    Ok(())
}

#[derive(Debug)]
pub struct ValidateResult {
    pub valid_count: usize,
    pub invalid_count: usize,
    pub field_errors: HashMap<String, usize>, // field name -> number of failures
    pub data: Vec<Promotion>,
}

fn validate_promos(promos: Vec<Promotion>) -> ValidateResult {
    info!("Validating promotions");
    let mut valid_promos = Vec::new();
    let mut field_errors: HashMap<String, usize> = HashMap::new();
    let mut invalid_count = 0;

    for promo in promos {
        match promo.validate() {
            Ok(_) => valid_promos.push(promo),
            Err(errors) => {
                invalid_count += 1;

                for (field, field_errors_list) in errors.field_errors().iter() {
                    let counter = field_errors.entry(field.to_string()).or_insert(0);
                    *counter += field_errors_list.len();
                }

                eprintln!(
                    "⚠️ Validation failed for promotion {}: {:#?}",
                    promo.promotion_id, errors
                );
            }
        }
    }

    ValidateResult {
        valid_count: valid_promos.len(),
        invalid_count,
        field_errors,
        data: valid_promos,
    }
}

async fn get_all_promos() -> Result<Vec<Promotion>> {
    info!("Fetching promotions");
    let api_url = env::var("MOCK_API_URL").expect("Env var API_URL must be set");
    let mut url = Url::parse(&api_url)?;

    let mut promos = Vec::new();

    let http_client = reqwest::Client::new();

    url.path_segments_mut()
        .expect("Can not modify url")
        .push("promotion")
        .push("product");

    url.set_query(Some("limit=100"));

    loop {
        let resp = http_client
            .get(url.clone())
            .send()
            .await?
            .json::<RootResponse>()
            .await?;

        let next_cursor = resp.next_cursor;
        info!("{}", next_cursor.as_deref().unwrap_or("None"));

        promos.extend(resp.promotions);

        if let Some(cursor) = next_cursor {
            let format_cursor = format!("cursor={}", cursor);
            url.set_query(Some(&format_cursor));
        } else {
            break;
        }
    }

    Ok(promos)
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
        field_error= ?result.field_errors,
        "Promotion validation finished"
    );
}

async fn write_report(result: &ValidateResult, s3_uri: String) -> Result<()> {
    let now = Utc::now();
    let timestamp = now.format("%Y-%m-%d_%H%M%S").to_string();
    info!("Start writing report for promotion {}", timestamp);

    let report = S3Report {
        valid_count: result.valid_count,
        invalid_count: result.invalid_count,
        field_errors: result.field_errors.clone(),
    };
    let json = serde_json::to_vec_pretty(&report)?;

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

    let key = format!("report/product_promotion/{}.json", timestamp);

    // Upload to S3
    client
        .put_object()
        .bucket(bucket)
        .key(&key)
        .body(ByteStream::from(json))
        .send()
        .await?;

    info!("Success fully wrote report");

    Ok(())
}
