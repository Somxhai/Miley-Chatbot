import { PutObjectCommand, S3Client } from "npm:@aws-sdk/client-s3";

const isLambda = Deno.env.get("AWS_LAMBDA_FUNCTION_NAME");
// สร้าง client S3
const s3 = new S3Client({
  region: Deno.env.get("AWS_REGION") ?? "us-east-1",
  credentials: isLambda ? undefined : {
    accessKeyId: Deno.env.get("AWS_ACCESS_KEY_ID")!,
    secretAccessKey: Deno.env.get("AWS_SECRET_ACCESS_KEY")!,
    sessionToken: Deno.env.get("AWS_SESSION_TOKEN") ?? undefined,
  },
});

export async function uploadToS3(
  data: string | Uint8Array,
  bucket: string,
  key: string,
  contentType: string = "application/json",
) {
  const command = new PutObjectCommand({
    Bucket: bucket,
    Key: key,
    Body: data,
    ContentType: contentType,
  });

  await s3.send(command);
  console.log(`Uploaded ${key} to S3 bucket ${bucket}`);
}
