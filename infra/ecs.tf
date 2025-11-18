resource "aws_ecs_cluster" "app_cluster" {
  name = "miley-cluster"
}


resource "aws_ecs_task_definition" "backend_task" {
  family                   = "backend"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = jsonencode([
    {
      name  = "backend"
      image = "${aws_ecr_repository.backend_ecr.repository_url}:latest"
      secrets = [
        { name = "DATABASE_URL", valueFrom = aws_ssm_parameter.database_url.arn }
      ]
      portMappings = [{
        containerPort = 3000
        protocol      = "tcp"
      }]
    }
  ])
}


resource "aws_ecs_task_definition" "mock_api_task" {
  family                   = "mock-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = jsonencode([
    {
      name  = "mock-api"
      image = "${aws_ecr_repository.mock_api_ecr.repository_url}:latest"
      secrets = [
        { name = "DATABASE_URL", valueFrom = aws_ssm_parameter.database_url.arn }
      ]

      portMappings = [{
        containerPort = 3300
        protocol      = "tcp"
      }]
    }
  ])
}


resource "aws_ecs_service" "backend_service" {
  name            = "backend-service"
  cluster         = aws_ecs_cluster.app_cluster.id
  task_definition = aws_ecs_task_definition.backend_task.arn
  launch_type     = "FARGATE"
  desired_count   = 1

  network_configuration {
    subnets          = aws_subnet.vpc_private_subnet.*.id
    security_groups  = [aws_security_group.ecs_tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.backend_tg.arn
    container_name   = "backend"
    container_port   = 3000
  }
  depends_on = [aws_lb_listener.http]
}


resource "aws_ecs_service" "mock_api_service" {
  name            = "mock-api-service"
  cluster         = aws_ecs_cluster.app_cluster.id
  task_definition = aws_ecs_task_definition.mock_api_task.arn
  launch_type     = "FARGATE"
  desired_count   = 1

  network_configuration {
    subnets          = aws_subnet.vpc_private_subnet.*.id
    security_groups  = [aws_security_group.ecs_tasks.id]
    assign_public_ip = false
  }
}
## Jobs
# Product Promotion Ingestion Task
resource "aws_ecs_task_definition" "product_promotion_ingestion_task" {
  family                   = "product-promotion-ingestion"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = jsonencode([
    {
      name      = "product-promotion-ingestion"
      image     = "${aws_ecr_repository.product_promotion_ingestion_job_ecr.repository_url}:latest"
      essential = true
      environment = [
        {
          name  = "S3_URI"
          value = "s3://${aws_s3_bucket.app_data_lake.bucket}/product_promotion"
        },
        {
          name  = "MOCK_API_URL"
          value = "http://${aws_lb.main.dns_name}"
        }
      ]

    }
  ])
}

# Product Promotion Transformer Task
resource "aws_ecs_task_definition" "product_promotion_transformer_task" {
  family                   = "product-promotion-transformer"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = jsonencode([
    {
      name      = "product-promotion-transformer"
      image     = "${aws_ecr_repository.product_promotion_transformer_job_ecr.repository_url}:latest"
      essential = true
      environment = [
        {
          name  = "S3_URI"
          value = "s3://${aws_s3_bucket.app_data_lake.bucket}/product_promotion"
        },
        {
          name  = "MOCK_API_URL"
          value = "http://${aws_lb.main.dns_name}"
        }
      ]

    }
  ])
}


resource "aws_ecs_task_definition" "product_catalog_ingestion_task" {
  family                   = "product-catalog-ingestion"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = jsonencode([
    {
      name      = "product-catalog-ingestion"
      image     = "${aws_ecr_repository.product_catalog_ingestion_job_ecr.repository_url}:latest"
      essential = true
      environment = [
        {
          name  = "S3_URI"
          value = "s3://${aws_s3_bucket.app_data_lake.bucket}/product_catalog"
        },
        {
          name  = "MOCK_API_URL"
          value = "http://${aws_lb.main.dns_name}"
        }
      ]
    }
  ])
}

resource "aws_ecs_task_definition" "product_catalog_transformer_task" {
  family                   = "product-catalog-transformer"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = jsonencode([
    {
      name      = "product-catalog-transformer"
      image     = "${aws_ecr_repository.product_catalog_transformer_job_ecr.repository_url}:latest"
      essential = true
      environment = [
        {
          name  = "S3_URI"
          value = "s3://${aws_s3_bucket.app_data_lake.bucket}/product_catalog"
        },
        {
          name  = "MOCK_API_URL"
          value = "http://${aws_lb.main.dns_name}"
        }
      ]
    }
  ])
}
