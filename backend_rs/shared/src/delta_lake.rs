use std::{collections::HashMap, error::Error};

use deltalake::{DeltaOps, DeltaTableError, open_table};

fn storage_option() -> HashMap<String, String> {
    let region = std::env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".to_string());
    let aws_access_key_id =
        std::env::var("AWS_ACCESS_KEY_ID").expect("AWS_ACCESS_KEY_ID must be set");
    let aws_secret_access_key =
        std::env::var("AWS_SECRET_ACCESS_KEY").expect("AWS_SECRET_ACCESS_KEY must be set");

    let mut storage_options = HashMap::new();
    storage_options.insert("AWS_REGION".to_string(), region);
    storage_options.insert("AWS_ACCESS_KEY_ID".to_string(), aws_access_key_id);
    storage_options.insert("AWS_SECRET_ACCESS_KEY".to_string(), aws_secret_access_key);

    storage_options
}

pub async fn open_read() {
    let table_uri = std::env::var("S3_URI").expect("S3 URI MUST BE SET");
    let storage_option = storage_option();

    deltalake::open_table_with_storage_options(table_uri, storage_option)
        .await
        .unwrap();
}

pub async fn open_write() -> Result<DeltaOps, Box<dyn Error>> {
    let table_uri = std::env::var("S3_URI").expect("S3 URI MUST BE SET");
    let storage_options = storage_option();
    let ops = DeltaOps::try_from_uri_with_storage_options(table_uri, storage_options).await?;
    Ok(ops)
}
