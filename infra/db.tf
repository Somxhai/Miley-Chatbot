
resource "aws_db_subnet_group" "rds_subnet_group" {
  name        = "rds-subnet-group"
  description = "DB Subnet Group for PostgreSQL in Private Subnets"

  subnet_ids = aws_subnet.vpc_private_subnet.*.id

  tags = {
    Name = "App-RDS-Subnet-Group"
  }
}

resource "aws_db_instance" "app_db" {
  allocated_storage = 20
  engine            = "postgres"
  engine_version    = "17.6"
  instance_class    = "db.t4g.micro"
  db_name           = "main"

  # Credentials (Use variables for production)
  username = var.db_username
  password = random_password.db_master_password.result

  db_subnet_group_name   = aws_db_subnet_group.rds_subnet_group.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false

  # High Availability and Configuration
  multi_az                = false
  skip_final_snapshot     = true
  backup_retention_period = 0
  storage_encrypted       = true
  identifier              = "miley-primary-database"

  tags = {
    Name = "Miley-database"
  }
}
