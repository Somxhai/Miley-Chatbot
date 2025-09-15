
#!/bin/bash

# === 1. ตั้งค่า AWS credentials จาก Learner Lab ===
export AWS_ACCESS_KEY_ID="<paste_AWS_ACCESS_KEY_ID_here>"
export AWS_SECRET_ACCESS_KEY="<paste_AWS_SECRET_ACCESS_KEY_here>"
export AWS_SESSION_TOKEN="<paste_AWS_SESSION_TOKEN_here>"
export AWS_DEFAULT_REGION="us-east-1"

# === 2. ไปที่โฟลเดอร์ backend ===
cd . || exit 1

# === 3. Build Docker image ===
docker build -t ingestion . -f Dockerfile.lambda

# === 4. สร้าง ECR repository (ถ้ายังไม่มี) และดึง repository URI ===
REPO_URI=$(aws ecr create-repository --repository-name ingestion --region $AWS_DEFAULT_REGION --query "repository.repositoryUri" --output text 2>/dev/null || \
           aws ecr describe-repositories --repository-names ingestion --query "repositories[0].repositoryUri" --output text)

echo "Repository URI: $REPO_URI"

# === 5. Login Docker กับ ECR ===
aws ecr get-login-password --region $AWS_DEFAULT_REGION | docker login --username AWS --password-stdin $REPO_URI

# === 6. Tag Docker image ===
docker tag ingestion:latest $REPO_URI:latest

# === 7. Push Docker image ไป ECR ===
docker push $REPO_URI:latest

echo "Docker image pushed successfully to $REPO_URI"

# === 8. แจ้งให้ user สร้าง Lambda function ต่อ ===
echo "Next step: Create an AWS Lambda function using this image."
echo "Set LabRole when creating the Lambda function."
