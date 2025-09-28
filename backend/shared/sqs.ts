import { SendMessageBatchCommand, SQSClient } from "npm:@aws-sdk/client-sqs";
const sqs = new SQSClient({ region: "us-east-1" });

export async function sendToSQS<T extends Record<string, unknown>>(
  messages: T[],
  queueUrl: string,
) {
  // Batch size ของ SQS = สูงสุด 10 ต่อ request
  for (let i = 0; i < messages.length; i += 10) {
    const batch = messages.slice(i, i + 10).map((msg, index) => ({
      Id: `${Date.now()}-${i + index}`,
      MessageBody: JSON.stringify(msg),
    }));

    const res = await fetch(queueUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-amz-json-1.0",
        "X-Amz-Target": "AmazonSQS.SendMessageBatch",
        "X-Amz-Date": new Date().toISOString(),
        Authorization: "", // ต้องใช้ AWS SigV4 signing
      },
      body: JSON.stringify({
        QueueUrl: queueUrl,
        Entries: batch,
      }),
    });

    if (!res.ok) {
      throw new Error(`Failed to send batch to SQS: ${res.status}`);
    }
  }
}

export async function sendBatchToSQS<T extends Record<string, unknown>>(
  messages: T[],
  queueUrl: string,
  batchSize = 10,
) {
  for (let i = 0; i < messages.length; i += batchSize) {
    const batch = messages.slice(i, i + batchSize).map((msg, index) => ({
      Id: `${Date.now()}-${i + index}`,
      MessageBody: JSON.stringify(msg),
    }));

    await sqs.send(
      new SendMessageBatchCommand({
        QueueUrl: queueUrl,
        Entries: batch,
      }),
    );
  }
}
