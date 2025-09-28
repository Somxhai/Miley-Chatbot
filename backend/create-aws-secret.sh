#!/bin/bash

# export AWS_ACCESS_KEY_ID="ASIAZFDLISGTL4TELTMP"
# export AWS_SECRET_ACCESS_KEY="aQJ52nTQ6jcSAa9ZG54h25m7ybZQbDlgtG0q8SkG"
# export AWS_SESSION_TOKEN="IQoJb3JpZ2luX2VjEAoaCXVzLXdlc3QtMiJHMEUCIEQDfwLub9+8KrzrwEe9x0/XvEf99GO1np8yzWJIm//hAiEAhYEmiDg2tWhxqViXI/2VcMnL2sn8HKlCJR2Lp5isltcqwAIIg///////////ARABGgw2Mjk0Mzc2NjU3MDIiDAJmQwcxqi1q5tsr9SqUAvntMUBQCp3mO7nqaSCBpNeoE+qD08aIJ49i/vpR3ELVMqLuofzu/GPUH4BMz4nwCJApxhulLv4jfCkKL5IDRD/JTws7QDxxtCuuhHH73OpIF/sILDqQPNiFdsDZfDzUyOsnDV41rED4KKNAYemiwcygkbIKMkKvwVMA6wDuyc/7PhErRVFxXU+5Khpq2zYp41AT45fxyvnySP1mQlqFG9w2DS8UjEALASRrgfO/GX5bpfz7C86l73EEUoBpZve2/KyWZLNqZOnGbQOuLqTDrob6O7lO0XTfjoP3oG1GPutCj9L4fPA2ZK9w46TMKJTBmBf3ugEsjhVJnTE74z+W5t6//IOFhIOIDkUS1B41BcxlZ9gRdDDakKPGBjqdAX1zt+Wlasg9+q476xkzviWhoElydANLdi/S1H7Xqn68IPLm4GbBHh1zP1KY4LLpFnGTamYqnz4xGC/8o2YeGPGaK/8Kt91iGgG1jw9cXKLL3pZfmgBU6MBaiSELvOaliL/qppvBXonL70erMwS9g0BPtKd+8ySt3jQF2BZFcgiiykK4LjUJy6o/9fbkl32hyNBH0hOYVLtp+NW3Jkw="
# export AWS_DEFAULT_REGION="us-east-1"

# ตั้งค่า environment variables สำหรับแอปของคุณ
export SEVEN_ELEVEN_API_UR="http://44.223.216.88:8000"
export INGESTION_S3_BUCKET="data-ingestion-for-my-pookie-bear-sponsered-by-tsover.com"
export PRODUCT_CATALOG_SQS_QUEUE_URL='https://sqs.us-east-1.amazonaws.com/629437665702/product-catalog-ingestion-queue'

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
