use aws_sdk_s3::Client as S3Client;
use aws_sdk_s3::primitives::ByteStream;
use deltalake::arrow::datatypes::{DataType, Field, Schema, TimeUnit};
use eyre::Result;
use serde::{Deserialize, Serialize};
use std::{env, sync::Arc};

#[derive(Deserialize, Debug)]
#[serde(rename_all = "PascalCase")]
struct ApiEntry {
    api: String,
    description: String,
    auth: String,
    https: bool,
    link: String,
    category: String,
}

#[derive(Serialize, Debug)]
struct TransformedEntry {
    name: String,
    description: String,
    category: String,
    url: String,
    needs_auth: bool,
    supports_https: bool,
}

#[derive(Deserialize, Debug)]
struct RootResponse {
    count: i64,
    entries: Vec<ApiEntry>,
}

#[tokio::main]
async fn main() -> Result<()> {
    let bucket_name = env::var("S3_BUCKET_NAME").expect("Env var S3_BUCKET_NAME must be set");
    let s3_key = env::var("S3_KEY").expect("Env var S3_KEY must be set");
    let api_url = env::var("API_URL").expect("Env var API_URL must be set");

    let http_client = reqwest::Client::new();
    let aws_config = aws_config::load_from_env().await;
    let s3_client = S3Client::new(&aws_config);

    let resp = http_client
        .get(api_url)
        .send()
        .await?
        .json::<RootResponse>()
        .await?;

    let mut jsonl_buffer = String::new();

    for entry in resp.entries {
        let transformed = TransformedEntry {
            name: entry.api,
            description: entry.description,
            category: entry.category,
            url: entry.link,
            needs_auth: !entry.auth.is_empty(),
            supports_https: entry.https,
        };

        let json_line = serde_json::to_string(&transformed)?;
        jsonl_buffer.push_str(&json_line);
        jsonl_buffer.push('\n');
    }

    let body = ByteStream::from(jsonl_buffer.into_bytes());

    s3_client
        .put_object()
        .bucket(bucket_name)
        .key(s3_key)
        .body(body)
        .send()
        .await?;

    Ok(())
}

fn build_schema() -> Arc<Schema> {
    Arc::new(Schema::new(vec![
        Field::new("promotion_id", DataType::Utf8, false),
        Field::new("product_id", DataType::Utf8, false),
        Field::new("name", DataType::Utf8, true),
        Field::new("description", DataType::Utf8, true),
        Field::new("promo_type", DataType::Utf8, false),
        // ตรงกับ Option<f64>
        Field::new("value", DataType::Float64, true),
        // ตรงกับ Option<i64>
        Field::new("buy_qty", DataType::Int64, true),
        Field::new("get_qty", DataType::Int64, true),
        // Timestamp(Microsecond, Some("UTC")) เป็นมาตรฐานที่ดีสำหรับ Delta Lake
        Field::new(
            "start_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            true,
        ),
        Field::new(
            "end_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            true,
        ),
        Field::new("landing_url", DataType::Utf8, true),
        Field::new("is_active", DataType::Boolean, false),
        Field::new(
            "created_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            true,
        ),
    ]))
}
