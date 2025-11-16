# ตั้งค่า environment variables
$env:SEVEN_ELEVEN_API_URL = "http://44.216.215.179:8000"
$env:INGESTION_S3_BUCKET = "test7-11mockapi"

# ชื่อ secret
$SECRET_NAME = "my-ingestion-secret"

# สร้าง JSON string จาก environment variables
$SECRET_STRING = @{
    SEVEN_ELEVEN_API_URL = $env:SEVEN_ELEVEN_API_URL
    INGESTION_S3_BUCKET  = $env:INGESTION_S3_BUCKET
} | ConvertTo-Json -Compress

# ตรวจสอบว่ามี secret อยู่แล้วหรือไม่
try {
    aws secretsmanager describe-secret --secret-id $SECRET_NAME | Out-Null
    $exists = $true
} catch {
    $exists = $false
}

if ($exists) {
    # Update secret
    aws secretsmanager update-secret `
        --secret-id $SECRET_NAME `
        --secret-string $SECRET_STRING
    Write-Output "Updated secret: $SECRET_NAME"
}
else {
    # Create new secret
    aws secretsmanager create-secret `
        --name $SECRET_NAME `
        --secret-string $SECRET_STRING
    Write-Output "Created secret: $SECRET_NAME"
}
