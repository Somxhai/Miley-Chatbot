import express from "express";
import { middleware, Client } from "@line/bot-sdk";
import dotenv from "dotenv";
import { SQSClient, SendMessageCommand } from "@aws-sdk/client-sqs";

dotenv.config();

const PORT = process.env.PORT || 3000;

// LINE config
const config = {
  channelAccessToken: process.env.LINE_CHANNEL_ACCESS_TOKEN,
  channelSecret: process.env.LINE_CHANNEL_SECRET,
};
const lineClient = new Client(config);

// AWS SQS config
const sqs = new SQSClient({
  region: process.env.AWS_REGION,
});
const SQS_QUEUE_URL = process.env.SQS_QUEUE_URL;

// --- Express app
const app = express();

app.use(
  express.json({
    verify: (req, res, buf) => {
      req.rawBody = buf;
    },
  })
);

// Health check
app.get("/health", (req, res) => res.status(200).send("OK"));

// LINE Webhook endpoint
app.post("/webhook", middleware(config), async (req, res) => {
  res.sendStatus(200); // ตอบกลับ LINE ทันที
  const events = req.body.events || [];

  console.log(
    `[${new Date().toISOString()}]  LINE webhook received: ${
      events.length
    } event(s)`
  );

  for (const event of events) {
    if (event.type === "message" && event.message.type === "text") {
      const body = {
        user_id: event.source.userId,
        text: event.message.text,
        timestamp: event.timestamp,
        speaker: "Customer",
      };

      console.log(
        `[${new Date().toISOString()}]  Preparing to send message to SQS | user_id: ${
          body.user_id
        } | text: "${body.text}"`
      );

      const params = {
        QueueUrl: SQS_QUEUE_URL,
        MessageBody: JSON.stringify(body),
      };

      try {
        console.log(`[${new Date().toISOString()}]  Sending message to SQS...`);
        const result = await sqs.send(new SendMessageCommand(params));
        console.log(
          `[${new Date().toISOString()}]  Message sent to SQS successfully | MessageId: ${
            result.MessageId
          }`
        );
      } catch (err) {
        console.error(
          `[${new Date().toISOString()}]  Failed to send message to SQS | user_id: ${
            body.user_id
          } | error: ${err}`
        );
      }

      break; // รับแค่ข้อความแรกของ batch
    }
  }
});

// Root endpoint
app.get("/", (_req, res) => res.send("✅ Server is running!"));

// Start server
app.listen(PORT, () => console.log(`✅ Server running on port ${PORT}`));
