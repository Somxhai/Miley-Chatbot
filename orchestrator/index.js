// index.js
import "dotenv/config";
import express from "express";
import {
  middleware as lineMiddleware,
  Client as LineClient,
} from "@line/bot-sdk";

const {
  PORT = 3000,
  LINE_CHANNEL_ACCESS_TOKEN,
  LINE_CHANNEL_SECRET,
} = process.env;

// LINE config
const config = {
  channelAccessToken: process.env.LINE_CHANNEL_ACCESS_TOKEN,
  channelSecret: process.env.LINE_CHANNEL_SECRET,
};
const lineClient = new Client(config);

// --- Express app
const app = express();
app.use(express.json());

// Health check
app.get("/health", (req, res) => {
  res.status(200).json({ ok: true, uptime: process.uptime() });
});

// รับ webhook (ต้องใช้ LINE middleware)
app.post("/webhook", middleware(config), async (req, res) => {
  res.sendStatus(200);
  const events = req.body.events || [];

  console.log("📩 LINE webhook payload ทั้งหมด:");

  for (const event of events) {
    if (event.type === "message" && event.message.type === "text") {
      const body = {
        user_id: event.source.userId,
        text: event.message.text,
        timestamp: event.timestamp,
        speaker: "Customer",
      };

      const params = {
        QueueUrl: SQS_QUEUE_URL,
        MessageBody: JSON.stringify(body),
      };

      try {
        const result = await sqs.send(new SendMessageCommand(params));
        console.log("📦 ส่งเข้า SQS สำเร็จ:", result.MessageId);
        console.log(JSON.stringify(req.body, null, 2));
      } catch (err) {
        console.error("❌ ส่งเข้า SQS ไม่สำเร็จ:", err);
      }
      break;
    }
  }
});

async function handleLineEvent(event) {
  if (event.type !== "message" || event.message?.type !== "text") return;

  const userId = event.source?.userId;
  const text = event.message?.text ?? "";

  if (userId) {
    await lineClient.pushMessage(userId, {
      type: "text",
      text: `You said: ${text}`,
    });
  }
}

// Start server
app.listen(PORT, () => {
  console.log(`Server running on :${PORT}`);
});
