use object_store::ObjectStore;
use object_store::aws::AmazonS3Builder;
use std::sync::Arc;

pub fn s3_store() -> Arc<dyn deltalake::ObjectStore> {
    let bucket = std::env::var("S3_BUCKET").expect("S3_BUCKET must be set");
    let region = std::env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".to_string());
    let access_key_id = std::env::var("AWS_ACCESS_KEY_ID").expect("AWS_ACCESS_KEY_ID must be set");
    let secret_access_key =
        std::env::var("AWS_SECRET_ACCESS_KEY").expect("AWS_SECRET_ACCESS_KEY must be set");

    let s3_store = AmazonS3Builder::new()
        .with_bucket_name(bucket)
        .with_region(region)
        .with_access_key_id(access_key_id)
        .with_secret_access_key(secret_access_key)
        .build()
        .expect("Failed to create S3 object store");

    let store = Arc::new(s3_store) as Arc<dyn ObjectStore>;
    store
}
