// index.js
import express from "express";
import { middleware, Client } from "@line/bot-sdk";
import dotenv from "dotenv";
import { SQSClient, SendMessageCommand } from "@aws-sdk/client-sqs";
import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import { DynamoDBDocumentClient, PutCommand } from "@aws-sdk/lib-dynamodb";
import { randomUUID } from "crypto";
import { QueryCommand, PutItemCommand } from "@aws-sdk/client-dynamodb";
import { unmarshall } from "@aws-sdk/util-dynamodb";

dotenv.config();

// LINE config
const config = {
	channelAccessToken: process.env.LINE_CHANNEL_ACCESS_TOKEN,
	channelSecret: process.env.LINE_CHANNEL_SECRET,
};

const lineClient = new Client(config);

// AWS config
const sqs = new SQSClient({
	region: process.env.AWS_REGION,
	credentials: {
		accessKeyId: process.env.AWS_ACCESS_KEY_ID,
		secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY,
		sessionToken: process.env.AWS_SESSION_TOKEN,
	},
});

const dynamo = new DynamoDBClient({
	region: process.env.AWS_REGION,
	credentials: {
		accessKeyId: process.env.AWS_ACCESS_KEY_ID,
		secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY,
		sessionToken: process.env.AWS_SESSION_TOKEN,
	},
});
const ddb = DynamoDBDocumentClient.from(dynamo);

const SQS_QUEUE_URL = process.env.SQS_QUEUE_URL;
const DYNAMO_TABLE = "LineMessages";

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

async function postJSON(url, data, apiKey, timeoutMs = 50000) {
	const ctrl = new AbortController();
	const t = setTimeout(() => ctrl.abort(), timeoutMs);
	try {
		const r = await fetch(url, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
			},
			body: JSON.stringify(data),
			signal: ctrl.signal,
		});
		const text = await r.text();
		clearTimeout(t);
		try {
			return { ok: r.ok, status: r.status, data: JSON.parse(text) };
		} catch {
			return { ok: r.ok, status: r.status, data: text };
		}
	} catch (e) {
		clearTimeout(t);
		return { ok: false, status: 502, data: { error: e.message } };
	}
}

async function saveBotMessage(user_id, text, timestamp) {
	try {
		await dynamo.send(
			new PutItemCommand({
				TableName: process.env.DYNAMO_TABLE,
				Item: {
					message_id: { S: randomUUID() },
					user_id: { S: user_id },
					speaker: { S: "Bot" },
					text: { S: text },
					timestamp: { N: String(timestamp) }, // <-- ใช้ ms ตรงๆ
				},
			})
		);
		console.log(`✅ Saved bot message for ${user_id}: ${text}`);
	} catch (err) {
		console.error("❌ Failed to save message:", err);
	}
}

async function getUserMessages(userId) {
	if (!userId) return [];
	try {
		const resp = await dynamo.send(
			new QueryCommand({
				TableName: process.env.DYNAMO_TABLE,
				KeyConditionExpression: "user_id = :u",
				ExpressionAttributeValues: { ":u": { S: userId } },
				ScanIndexForward: false,
			})
		);
		if (!resp.Items) return [];
		return resp.Items.map((x) => unmarshall(x))
			.map((m) => ({
				speaker: m.speaker || "Customer",
				text: m.text || "",
				timestamp: Number(m.timestamp ?? 0), // CHANGED: บังคับเป็น number (กันเป็นสตริง)
			}))
			.reverse();
	} catch (err) {
		console.error("❌ DynamoDB query error:", err);
		return [];
	}
}

// Start server
app.listen(PORT, () => {
	console.log(`Server running on :${PORT}`);
});
