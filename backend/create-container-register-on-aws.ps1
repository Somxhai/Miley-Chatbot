# === 1. ตั้งค่า AWS credentials จาก Learner Lab ===
$env:AWS_ACCESS_KEY_ID     = "ASIAZQ3DR7YYN2V6BNUD"
$env:AWS_SECRET_ACCESS_KEY = "7PLMnH1T4Q+YVAQlVepYhFLE7LyFoV133XVadhSP"
$env:AWS_SESSION_TOKEN     = "IQoJb3JpZ2luX2VjEPv//////////wEaCXVzLXdlc3QtMiJGMEQCIHZpIpt4umX4d+Byo8rk91XbghYpHUawRCAd/2bzf4XTAiBNOZSa0UUUdHkhKpw+Cbue5y0AP7Ux8l+R6mS8UJ/wTiq7Agh0EAAaDDY1NDY1NDQzODk2MCIMF7yaUSzaQNfIbP6pKpgC5nGBtw9LvJkSbq1CIpykIVC53TYo/kTnBTEUIZbUqaYty/CrYAfhksg/LgpTFiUEoH0+1wXlR+xCaECpIfY8Un7cDBiAIKLHDPyySM5pASdBllXQsSw8+eyJ1RkMdjUJVmDsS3/uqfIPPocE4L1z2ZBvINlrV7uR0YHvs6bHe0LSIouud2c6EjeO8vwAGfNq6dE2xq4vonfL28ivrbibnJvuNnnDkKLbfJj4PLZVSjH5fE27aQRlLPrgsDYIRVVJZXKnl9BPxmQOQQTA7K9BudTR2XTZ1yxNHaDZ2DPXhfSOQFFlddq413n6eyXV74eVHU1DPsdJEfcp44QEgcjt/GSe5sWobXvBcp32vJnPx1oAa4IHgU0CRzDh1Z/GBjqeAV5B6eK1dNM+qHHxUPw/oTIeNVKhn3CAHaPRpCSH6RF1Ng81rTgIsEkyuI1qPwEpuBwGiWztFGEzeBgdUvZXeNjPvX+xWatljFHG5ct7FdseTzJuH6HdTg80NMAx0ygf0YUNxgx77hD/fWFIUx11zauhDejFoSWwKYrzwvSRrR/HLeQfqiJVW5aUEzXnZSYZNO0HdWK/nZsdT1lhdxXJ"
$env:AWS_DEFAULT_REGION    = "us-east-1"

# === 2. ไปที่โฟลเดอร์ backend ===
Set-Location . 

# === 3. Build Docker image ===
docker build -t ingestion . -f Dockerfile.lambda

# === 4. สร้าง ECR repository (ถ้ายังไม่มี) และดึง repository URI ===
try {
    $REPO_URI = aws ecr create-repository --repository-name ingestion --region $env:AWS_DEFAULT_REGION --query "repository.repositoryUri" --output text 2>$null
} catch {
    $REPO_URI = aws ecr describe-repositories --repository-names ingestion --query "repositories[0].repositoryUri" --output text
}

Write-Output "Repository URI: $REPO_URI"

# === 5. Login Docker กับ ECR ===
aws ecr get-login-password --region $env:AWS_DEFAULT_REGION | docker login --username AWS --password-stdin $REPO_URI

# === 6. Tag Docker image ===
docker tag ingestion:latest "$REPO_URI`:latest"

# === 7. Push Docker image ไป ECR ===
docker push "$REPO_URI`:latest"

Write-Output "Docker image pushed successfully to $REPO_URI"

# === 8. แจ้งให้ user สร้าง Lambda function ต่อ ===
Write-Output "Next step: Create an AWS Lambda function using this image."
Write-Output "Set LabRole when creating the Lambda function."
