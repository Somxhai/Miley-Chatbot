output "vpc_id" {
  description = "The ID of the VPC"
  value       = aws_vpc.main_vpc.id
}

output "public_subnet_ids" {
  description = "List of public subnet IDs"
  value       = aws_subnet.vpc_public_subnet.*.id
}

output "private_subnet_ids" {
  description = "List of private subnet IDs"
  value       = aws_subnet.vpc_private_subnet.*.id
}

output "rds_endpoint" {
  description = "The DNS endpoint of the RDS instance."
  value       = aws_db_instance.app_db.address
}

output "rds_secret_arn" {
  description = "The ARN of the Secrets Manager containing the DB password."
  value       = aws_secretsmanager_secret.db_password.arn
}

output "repository_url" {
  description = "The URL of the Backend ECR Repository"
  value       = aws_ecr_repository.backend_ecr.repository_url
}
