import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import { DynamoDBDocumentClient, PutCommand } from "@aws-sdk/lib-dynamodb";

const dynamo = new DynamoDBClient({ region: process.env.AWS_REGION });
const ddb = DynamoDBDocumentClient.from(dynamo);

const TABLE = "LineMessages";

export const handler = async (event) => {
  console.log("Lambda triggered with event:", JSON.stringify(event, null, 2));
  console.log("Records count:", event.Records?.length || 0);

  try {
    for (const record of event.Records) {
      console.log("START PROCESS RECORD");
      console.log("SQS Raw Record:", JSON.stringify(record, null, 2));

      const msg = record.body;
      console.log("Step 1: Reading SQS message body:", msg);

      let data;
      try {
        console.log("Step 2: Parsing JSON...");
        data = JSON.parse(msg);
        console.log("JSON parsed successfully:", data);
      } catch (jsonErr) {
        console.error("JSON parse error:", jsonErr);
        throw new Error("JSON_PARSE_ERROR: " + jsonErr.message);
      }

      const item = {
        user_id: data.user_id,
        timestamp: Number(data.timestamp),
        text: data.text,
        message_id: record.messageId,
        speaker: data.speaker,
      };

      console.log("Step 3: Prepared DynamoDB item:", JSON.stringify(item, null, 2));

      // Save to DynamoDB
      try {
        console.log("Step 4: Saving item into DynamoDB table:", TABLE);
        await ddb.send(
          new PutCommand({
            TableName: TABLE,
            Item: item,
          })
        );
        console.log(`DynamoDB save success for user_id=${item.user_id}`);
      } catch (dynamoErr) {
        console.error("DYNAMODB ERROR while saving:", dynamoErr);
        throw new Error("DYNAMODB_SAVE_ERROR: " + dynamoErr.message);
      }

      // Send webhook
      try {
        console.log("Step 5: Sending webhook to:", process.env.WEBHOOK_URL);
        console.log("Webhook payload:", JSON.stringify(item, null, 2));

        const res = await fetch(process.env.WEBHOOK_URL, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(item),
        });

        console.log("Webhook response status:", res.status, res.statusText);

        if (!res.ok) {
          const responseText = await res.text().catch(() => "<no body>");
          console.error("Webhook failed with response body:", responseText);

          throw new Error(
            `WEBHOOK_FAILED: HTTP ${res.status} ${res.statusText} — Response: ${responseText}`
          );
        }

        console.log(`Webhook sent successfully for message_id=${item.message_id}`);
      } catch (webhookErr) {
        console.error("WEBHOOK ERROR:", webhookErr);
        throw new Error("WEBHOOK_SEND_ERROR: " + webhookErr.message);
      }

      console.log("END PROCESS RECORD");
    }

    console.log("All records processed successfully.");
    return { statusCode: 200 };
  } catch (err) {
    console.error("GLOBAL ERROR in Lambda:", err);
    console.error("SQS will retry this message due to thrown error.");
    throw err; // Required so SQS knows message failed
  }
};
