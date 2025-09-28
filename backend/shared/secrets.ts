import {
  GetSecretValueCommand,
  SecretsManagerClient,
} from "npm:@aws-sdk/client-secrets-manager";

// helper detect Lambda vs local
const isLambda = Deno.env.get("AWS_LAMBDA_FUNCTION_NAME");

const region = Deno.env.get("AWS_REGION") ?? "us-east-1";

const client = new SecretsManagerClient({
  region,
  credentials: isLambda ? undefined : {
    accessKeyId: Deno.env.get("AWS_ACCESS_KEY_ID")!,
    secretAccessKey: Deno.env.get("AWS_SECRET_ACCESS_KEY")!,
    sessionToken: Deno.env.get("AWS_SESSION_TOKEN") ?? undefined,
  },
});

async function fetchSecret(secretName: string) {
  const command = new GetSecretValueCommand({ SecretId: secretName });
  const response = await client.send(command);

  if (!response.SecretString) {
    throw new Error(`Secret ${secretName} has no value`);
  }

  // แปลง JSON เป็น object
  return JSON.parse(response.SecretString);
}

export async function getSecrets() {
  const secrets = await fetchSecret("my-ingestion-secret"); // <-- ชื่อ secret
  return {
    SEVEN_ELEVEN_API_URL: secrets.SEVEN_ELEVEN_API_URL,
    INGESTION_S3_BUCKET: secrets.INGESTION_S3_BUCKET,
    PRODUCT_CATALOG_SQS_QUEUE_URL: secrets.PRODUCT_CATALOG_SQS_QUEUE_URL,
  };
}
