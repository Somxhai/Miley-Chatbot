
# 1. Create a Secret in AWS Secrets Manager to store the RDS master password
resource "aws_secretsmanager_secret" "db_password" {
  name_prefix             = "rds-db-password-"
  description             = "RDS master password for PostgreSQL instance."
  recovery_window_in_days = 7
}

# 2. Store the password value in the Secret
resource "aws_secretsmanager_secret_version" "db_password_version" {
  secret_id = aws_secretsmanager_secret.db_password.id
  # Use a random password generator for security, or input from a protected source
  secret_string = random_password.db_master_password.result
}

# Use the random provider to generate a secure master password (recommended)
resource "random_password" "db_master_password" {
  length           = 16
  special          = true
  override_special = "!#$%&*()_+-="
  upper            = true
  lower            = true
}
