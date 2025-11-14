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


resource "aws_ecr_repository" "backend_ecr" {
  name = "backend"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_repository" "mock_api_ecr" {
  name = "mock-api"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_repository" "product_promotion_ingestion_job_ecr" {
  name = "product-promotion-ingestion"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_repository" "product_catalog_ingestion_job_ecr" {
  name = "product-catalog-ingestion"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_repository" "product_promotion_transformer_job_ecr" {
  name = "product-promotion-transformer"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_repository" "product_catalog_transformer_job_ecr" {
  name = "product-catalog-transformer"
  image_scanning_configuration {
    scan_on_push = true
  }
}
