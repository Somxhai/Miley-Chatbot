use std::collections::HashMap;

use deltalake::{DeltaOps, DeltaResult, DeltaTable};
use url::Url;

fn storage_option() -> HashMap<String, String> {
    // Only region is needed. IAM Role will supply credentials automatically.
    let region = std::env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".to_string());

    let mut storage_options = HashMap::new();
    storage_options.insert("AWS_REGION".to_string(), region);

    storage_options
}

pub async fn open_read() -> DeltaResult<DeltaTable> {
    deltalake::aws::register_handlers(None);

    let table_uri = std::env::var("S3_URI").expect("S3 URI MUST BE SET");
    let table_uri = Url::parse(&table_uri).expect("Cannot parse S3 URI");

    let storage_options = storage_option();

    let open = deltalake::open_table_with_storage_options(table_uri, storage_options).await?;
    Ok(open)
}

pub async fn open_write() -> DeltaResult<DeltaOps> {
    deltalake::aws::register_handlers(None);

    let table_uri = std::env::var("S3_URI").expect("S3 URI MUST BE SET");
    let table_uri = Url::parse(&table_uri).expect("Cannot parse S3 URI");

    let storage_options = storage_option();

    match DeltaOps::try_from_uri_with_storage_options(table_uri.clone(), storage_options).await {
        Ok(ops) => Ok(ops),
        Err(_) => {
            // If table doesn't exist yet, create it
            let ops = DeltaOps::try_from_uri(table_uri.clone()).await?;
            ops.create().with_table_name("raw_data").await?;
            DeltaOps::try_from_uri(table_uri).await
        }
    }
}
