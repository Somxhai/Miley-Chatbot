# Configure AWS provider
provider "aws" {
  region = var.region
}

# Create an S3 bucket
resource "aws_s3_bucket" "app_data_lake" {
  bucket = "miley-data-lake"
  tags   = { name = "miley datalake" }
}

resource "aws_s3_bucket_ownership_controls" "app_data_lake_oc" {
  bucket = aws_s3_bucket.app_data_lake.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}



