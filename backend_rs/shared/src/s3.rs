use object_store::ObjectStore;
use object_store::aws::AmazonS3Builder;
use std::sync::Arc;

pub fn s3_store() -> Arc<dyn deltalake::ObjectStore> {
    let bucket = std::env::var("S3_BUCKET").expect("S3_BUCKET must be set");
    let region = std::env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".to_string());

    let s3_store = AmazonS3Builder::new()
        .with_bucket_name(bucket)
        .with_region(region)
        .build()
        .expect("Failed to create S3 object store");

    let store = Arc::new(s3_store) as Arc<dyn ObjectStore>;
    store
}
