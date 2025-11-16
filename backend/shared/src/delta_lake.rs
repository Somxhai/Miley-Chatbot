use std::collections::HashMap;

use deltalake::{DeltaOps, DeltaResult, DeltaTable};
use url::Url;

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

pub async fn open_read() -> DeltaResult<DeltaTable> {
    let table_uri = std::env::var("S3_URI").expect("S3 URI MUST BE SET");
    let table_uri = Url::parse(&table_uri).expect("Can not parse S3 URI to url");
    let storage_option = storage_option();
    let open = deltalake::open_table_with_storage_options(table_uri, storage_option).await?;
    Ok(open)
}

pub async fn open_write() -> DeltaResult<DeltaOps> {
    deltalake::aws::register_handlers(None);
    let table_uri = std::env::var("S3_URI").expect("S3 URI MUST BE SET");
    let table_uri = Url::parse(&table_uri).expect("Can not parse S3 URI to url");
    let storage_options = storage_option();
    match DeltaOps::try_from_uri_with_storage_options(table_uri.clone(), storage_options).await {
        Ok(ops) => Ok(ops),
        Err(_) => {
            // If table doesn’t exist, create one with empty schema
            let ops = DeltaOps::try_from_uri(table_uri.clone()).await?;
            ops.create().with_table_name("raw_data").await?;
            DeltaOps::try_from_uri(table_uri).await.map_err(Into::into)
        }
    }
}
