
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
