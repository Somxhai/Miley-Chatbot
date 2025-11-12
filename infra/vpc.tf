data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_vpc" "main_vpc" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "App-VPC"
  }
}

resource "aws_subnet" "vpc_public_subnet" {
  vpc_id            = aws_vpc.main_vpc.id
  count             = length(var.public_subnet_cidrs)
  cidr_block        = var.public_subnet_cidrs[count.index]
  availability_zone = data.aws_availability_zones.available.names[count.index]

  map_public_ip_on_launch = true

  tags = {
    Name = "Public-Subnet-${count.index + 1}"
  }
}

resource "aws_subnet" "vpc_private_subnet" {
  count                   = length(var.private_subnet_cidrs)
  vpc_id                  = aws_vpc.main_vpc.id
  cidr_block              = var.private_subnet_cidrs[count.index]
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = false

  tags = {
    Name = "Private-Subnet-${count.index + 1}"
  }
}

resource "aws_internet_gateway" "main" {
  # แก้ไข: ชี้ไปที่ main_vpc
  vpc_id = aws_vpc.main_vpc.id
  tags = {
    Name = "App-IGW"
  }
}

resource "aws_eip" "nat" {
  # แก้ไข: ชี้ไปที่ vpc_public_subnet
  count  = length(aws_subnet.vpc_public_subnet)
  domain = "vpc"
  tags = {
    Name = "NAT-EIP-${count.index + 1}"
  }
}

resource "aws_nat_gateway" "main" {
  # แก้ไข: ชี้ไปที่ vpc_public_subnet
  count         = length(aws_subnet.vpc_public_subnet)
  allocation_id = aws_eip.nat[count.index].id
  # แก้ไข: ชี้ไปที่ vpc_public_subnet
  subnet_id = aws_subnet.vpc_public_subnet[count.index].id

  tags = {
    Name = "App-NAT-GW-${count.index + 1}"
  }
  # รอให้ IGW ถูกสร้างก่อน
  depends_on = [aws_internet_gateway.main]
}


# Public Route table -> IGW
resource "aws_route_table" "public" {
  # แก้ไข: ชี้ไปที่ main_vpc
  vpc_id = aws_vpc.main_vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name = "Public-Route-Table"
  }
}

# Private Route table -> NAT
resource "aws_route_table" "private" {
  # แก้ไข: ชี้ไปที่ vpc_private_subnet
  count = length(aws_subnet.vpc_private_subnet)
  # แก้ไข: ชี้ไปที่ main_vpc
  vpc_id = aws_vpc.main_vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    # ชี้ไป NAT Gateway ที่อยู่ใน AZ เดียวกัน
    nat_gateway_id = aws_nat_gateway.main[count.index].id
  }

  tags = {
    Name = "Private-Route-Table-${count.index + 1}"
  }
}

# Route table association (Public)
resource "aws_route_table_association" "public" {
  # แก้ไข: ชี้ไปที่ vpc_public_subnet
  count = length(aws_subnet.vpc_public_subnet)
  # แก้ไข: ชี้ไปที่ vpc_public_subnet
  subnet_id      = aws_subnet.vpc_public_subnet[count.index].id
  route_table_id = aws_route_table.public.id
}

# Route table association (Private)
resource "aws_route_table_association" "private" {
  # แก้ไข: ชี้ไปที่ vpc_private_subnet
  count = length(aws_subnet.vpc_private_subnet)
  # แก้ไข: ชี้ไปที่ vpc_private_subnet
  subnet_id      = aws_subnet.vpc_private_subnet[count.index].id
  route_table_id = aws_route_table.private[count.index].id
}
