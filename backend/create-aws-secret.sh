#!/bin/bash

# ตั้งค่า environment variables สำหรับแอปของคุณ
export SEVEN_ELEVEN_API_URL="http://localhost:8000"
export INGESTION_S3_BUCKET="data-ingestion-for-my-pookie-bear-sponsered-by-tsover.com"

# ชื่อ secret ที่ต้องการสร้าง
SECRET_NAME="my-ingestion-secret"

# สร้าง JSON จาก environment variables
SECRET_STRING=$(jq -n \
  --arg sevenEleven "$SEVEN_ELEVEN_API_URL" \
  --arg bucket "$INGESTION_S3_BUCKET" \
  '{SEVEN_ELEVEN_API_URL: $sevenEleven, INGESTION_S3_BUCKET: $bucket}')

# ตรวจสอบว่ามี secret นี้อยู่แล้วหรือไม่
# aws secretsmanager describe-secret --secret-id "$SECRET_NAME" >/dev/null 2>&1

if [ $? -eq 0 ]; then
  # อัปเดต secret
  aws secretsmanager update-secret \
    --secret-id "$SECRET_NAME" \
    --secret-string "$SECRET_STRING"
  echo "Updated secret: $SECRET_NAME"
else
  # สร้าง secret ใหม่
  aws secretsmanager create-secret \
    --name "$SECRET_NAME" \
    --secret-string "$SECRET_STRING"
  echo "Created secret: $SECRET_NAME"
fi
