resource "aws_security_group" "rds" {
  name        = "rds-sg"
  description = "Allow inbound traffic to RDS from ECS Tasks"
  vpc_id      = aws_vpc.main_vpc.id

  ingress {
    description = "Allow PostgreSQL access from Private Subnets"
    from_port   = 5432 
    to_port     = 5432
    protocol    = "tcp"
    # อนุญาตจากช่วง IP ของ Private Subnet ทั้งหมดใน VPC (10.0.0.0/16)
    cidr_blocks = [var.vpc_cidr] 
  }
  
  # Rule สำหรับ Egress (อนุญาตให้ RDS ออกไปไหนก็ได้ - ซึ่งโดยปกติไม่จำเป็น)
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "rds-security-group"
  }
}
