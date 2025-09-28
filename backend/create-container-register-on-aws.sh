
#!/bin/bash

# === 1. ตั้งค่า AWS credentials จาก Learner Lab ===
# export AWS_ACCESS_KEY_ID="ASIAZFDLISGTL4TELTMP"
# export AWS_SECRET_ACCESS_KEY="aQJ52nTQ6jcSAa9ZG54h25m7ybZQbDlgtG0q8SkG"
# export AWS_SESSION_TOKEN="IQoJb3JpZ2luX2VjEAoaCXVzLXdlc3QtMiJHMEUCIEQDfwLub9+8KrzrwEe9x0/XvEf99GO1np8yzWJIm//hAiEAhYEmiDg2tWhxqViXI/2VcMnL2sn8HKlCJR2Lp5isltcqwAIIg///////////ARABGgw2Mjk0Mzc2NjU3MDIiDAJmQwcxqi1q5tsr9SqUAvntMUBQCp3mO7nqaSCBpNeoE+qD08aIJ49i/vpR3ELVMqLuofzu/GPUH4BMz4nwCJApxhulLv4jfCkKL5IDRD/JTws7QDxxtCuuhHH73OpIF/sILDqQPNiFdsDZfDzUyOsnDV41rED4KKNAYemiwcygkbIKMkKvwVMA6wDuyc/7PhErRVFxXU+5Khpq2zYp41AT45fxyvnySP1mQlqFG9w2DS8UjEALASRrgfO/GX5bpfz7C86l73EEUoBpZve2/KyWZLNqZOnGbQOuLqTDrob6O7lO0XTfjoP3oG1GPutCj9L4fPA2ZK9w46TMKJTBmBf3ugEsjhVJnTE74z+W5t6//IOFhIOIDkUS1B41BcxlZ9gRdDDakKPGBjqdAX1zt+Wlasg9+q476xkzviWhoElydANLdi/S1H7Xqn68IPLm4GbBHh1zP1KY4LLpFnGTamYqnz4xGC/8o2YeGPGaK/8Kt91iGgG1jw9cXKLL3pZfmgBU6MBaiSELvOaliL/qppvBXonL70erMwS9g0BPtKd+8ySt3jQF2BZFcgiiykK4LjUJy6o/9fbkl32hyNBH0hOYVLtp+NW3Jkw="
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
