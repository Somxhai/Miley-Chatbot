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

app.post("/qwen", async (req, res) => {
	const t0 = Date.now();
	const body = Array.isArray(req.body) ? req.body[0] : req.body;

	const {
		intent = "unknown",
		confidence = 0,
		entities = [],
		message_id = `qwen-${Date.now()}`,
		input_text = "",
		user_id,
		timestamp = 0,
		details = null,
	} = body || {};

	if (!user_id || !message_id)
		return res.status(400).json({ error: "missing user_id or message_id" });

	console.log("📨 Received from QWEN:", JSON.stringify(body, null, 2));

	try {
		// 1️⃣ เรียก E5 → ได้ผลลัพธ์สินค้า
		const e5 = await postJSON(
			process.env.E5_URL,
			[body],
			process.env.E5_API_KEY // CHANGED: ส่ง API Key ให้ E5
		);
		console.log("➡️ E5 responded:", e5.status);

		const e5Item = e5?.data?.items?.[0] || {};
		const e5Results = Array.isArray(e5Item.results) ? e5Item.results : [];

		// 2️⃣ ดึง context จาก DynamoDB
		const msgs = await getUserMessages(user_id);
		const context = { messages: msgs, context_size: msgs.length };
		const qwenPayload = {
			user_id,
			input: {
				intent: intent?.trim() || "unknown",
				input_text: input_text?.trim() || "",
				confidence: Number(confidence) || 0,
				entities: Array.isArray(entities) ? entities : [],
				timestamp: Number(timestamp) || Date.now(), // ✅ ใช้ milliseconds เหมือน LINE
				details: details ?? null,
				facts: {
					source: "e5", // ✅ fix space
					topk: e5Item.topk ?? e5Results.length,
					results: e5Results.map((r) => ({
						product_id: r.product_id ?? null,
						product_name: r.product_name ?? r.name ?? null,
						category:
							r.catagory ??
							r.category ??
							(typeof r.description === "object"
								? r.description?.category
								: null) ??
							null,
						score: Number(r.score ?? 0),
						stock_quantity: r.stock_quantity ?? null,
						unit_price: r.unit_price ?? null,
						status: r.status ?? null,
					})),
				},
			},
			context: {
				// ✅ normalize context messages ทั้งหมดให้ timestamp เป็น ms เช่นเดียวกัน
				messages: Array.isArray(context?.messages)
					? context.messages.map((m) => ({
							...m,
							timestamp:
								m.timestamp < 1e12
									? m.timestamp * 1000 // convert วินาที → มิลลิวินาที
									: m.timestamp,
					  }))
					: [],
				context_size: Array.isArray(context?.messages)
					? context.messages.length
					: 0,
			},
			metadata: {
				message_id,
				received_at: Date.now(),
				e5_status: typeof e5?.status === "number" ? e5.status : 502,
			},
		};

		console.log(JSON.stringify(qwenPayload, null, 2));

		// 4️⃣ ส่ง reasoning ไป QWEN แล้ว “รอ QWEN ตอบกลับ”
		const qwenRes = await postJSON(
			process.env.QWEN_URL,
			qwenPayload,
			process.env.QWEN_API_KEY // CHANGED: ส่ง API Key ให้ QWEN
		);
		console.log("🤖 QWEN responded:", qwenRes.status);

		const d = qwenRes?.data ?? {};
		const replyText =
			d.answer_text ||
			d.reply_text ||
			d.reply ||
			(typeof d === "string" ? d : null) ||
			"ขอโทษค่ะ ระบบไม่เข้าใจคำถามนี้ 😅";

		// 5️⃣ ส่งข้อความตอบกลับไป LINE
		const lineRes = await fetch("https://api.line.me/v2/bot/message/push", {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Authorization: `Bearer ${process.env.LINE_CHANNEL_ACCESS_TOKEN}`,
			},
			body: JSON.stringify({
				to: user_id,
				messages: [{ type: "text", text: replyText }],
			}),
		});

		if (!lineRes.ok) {
			const errText = await lineRes.text();
			throw new Error(`LINE push failed: ${errText}`);
		}

		console.log(`💬 Sent LINE reply to ${user_id}: ${replyText}`);

		// 6️⃣ บันทึกข้อความ Bot ลง DynamoDB
		await saveBotMessage(user_id, replyText, Date.now());

		const e5Status = typeof e5?.status === "number" ? e5.status : 502; // CHANGED: default สถานะ
		const qwenStatus =
			typeof qwenRes?.status === "number" ? qwenRes.status : 502; // CHANGED: default สถานะ

		return res.status(200).json({
			status: "ok",
			user_id,
			message_id,
			reply_text: replyText,
			e5_status: e5Status, // CHANGED
			qwen_status: qwenStatus, // CHANGED
			processing_ms: Date.now() - t0,
		});
	} catch (err) {
		console.error("❌ /qwen error:", err);
		return res.status(500).json({ error: err.message });
	}
});

// Start server
app.listen(PORT, () => {
	console.log(`Server running on :${PORT}`);
});
