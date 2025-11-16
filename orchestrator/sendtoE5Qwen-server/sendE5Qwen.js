// sendE5Qwen.js
import express from "express";
import dotenv from "dotenv";
import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import DynamoLib from "@aws-sdk/lib-dynamodb"; // CommonJS compatible
import { randomUUID } from "crypto";
import { unmarshall } from "@aws-sdk/util-dynamodb";
import { middleware, Client } from "@line/bot-sdk";
import {
	CloudWatchClient,
	PutMetricDataCommand,
} from "@aws-sdk/client-cloudwatch";

dotenv.config();

const { PutCommand, QueryCommand, DynamoDBDocumentClient } = DynamoLib;

const PORT = process.env.PORT || 3000;
const DYNAMO_TABLE = process.env.DYNAMO_TABLE || "LineMessages";
const { LINE_CHANNEL_ACCESS_TOKEN, LINE_CHANNEL_SECRET } = process.env;

// LINE config
const config = {
	channelAccessToken: process.env.LINE_CHANNEL_ACCESS_TOKEN,
	channelSecret: process.env.LINE_CHANNEL_SECRET,
};

const lineClient = new Client(config);

// CloudWatch client
const cloudwatch = new CloudWatchClient({
	region: process.env.AWS_REGION,
});

const METRIC_NAMESPACE = "SendE5QwenServer";

// AWS config
const dynamo = new DynamoDBClient({
	region: process.env.AWS_REGION,
});
const ddb = DynamoDBDocumentClient.from(dynamo);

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
app.get("/health", (_req, res) => {
	console.log("Health check requested");
	res.status(200).json({ ok: true, uptime: process.uptime() });
});

// Helper: ส่ง latency metric ไป CloudWatch
async function putLatencyMetric(metricName, valueMs, dimensions = []) {
	if (!Number.isFinite(valueMs)) return;

	try {
		await cloudwatch.send(
			new PutMetricDataCommand({
				Namespace: METRIC_NAMESPACE,
				MetricData: [
					{
						MetricName: metricName,
						Dimensions: dimensions, // [{ Name, Value }, ...]
						Timestamp: new Date(),
						Unit: "Milliseconds",
						Value: valueMs,
					},
				],
			})
		);
	} catch (err) {
		console.error("[CloudWatch] ❌ Failed to put metric", {
			metricName,
			valueMs,
			error: err?.message,
		});
	}
}

// Function to post JSON (HTTP request)
async function postJSON(url, data, timeoutMs = 50000, extraHeaders = {}) {
	console.log("Preparing POST request:", { url, data });
	const ctrl = new AbortController();
	const t = setTimeout(() => ctrl.abort(), timeoutMs);
	try {
		const r = await fetch(url, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				...extraHeaders,
			},
			body: JSON.stringify(data),
			signal: ctrl.signal,
		});
		const text = await r.text();
		clearTimeout(t);
		try {
			const jsonData = JSON.parse(text);
			console.log("POST request response parsed JSON:", jsonData);
			return { ok: r.ok, status: r.status, data: jsonData };
		} catch {
			console.log("POST request response not JSON:", text);
			return { ok: r.ok, status: r.status, data: text };
		}
	} catch (e) {
		clearTimeout(t);
		console.error("POST request error:", e.message);
		return { ok: false, status: 502, data: { error: e.message } };
	}
}

// Save Bot message into DynamoDB
async function saveBotMessage(user_id, text, timestamp) {
	console.log("Saving bot message:", { user_id, text, timestamp });
	try {
		await ddb.send(
			new PutCommand({
				TableName: DYNAMO_TABLE,
				Item: {
					message_id: randomUUID(),
					user_id,
					speaker: "Bot",
					text,
					timestamp,
				},
			})
		);
		console.log("Bot message saved successfully");
	} catch (err) {
		console.error("Failed to save bot message:", err);
	}
}

// Get user messages from DynamoDB
async function getUserMessages(userId) {
	if (!userId) return [];
	try {
		const resp = await ddb.send(
			// ✅ ใช้ ddb (DocumentClient)
			new QueryCommand({
				TableName: DYNAMO_TABLE,
				KeyConditionExpression: "user_id = :u",
				ExpressionAttributeValues: { ":u": userId }, // ✅ ส่งเป็น string ตรง ๆ
				ScanIndexForward: false,
			})
		);

		if (!resp.Items) return [];

		return resp.Items.map((m) => ({
			speaker: m.speaker || "Customer",
			text: m.text || "",
			timestamp: Number(m.timestamp ?? 0),
		})).reverse();
	} catch (err) {
		console.error("❌ DynamoDB query error:", err);
		return [];
	}
}

// โหลด API Key จาก environment
const API_KEY = process.env.X_API_KEY;

// Middleware สำหรับเช็ค Content-Type และ X-API-Key
function apiKeyGuard(req, res, next) {
	const contentType = req.headers["content-type"] || "";

	// 1) ต้องเป็น application/json เท่านั้น
	if (!contentType.includes("application/json")) {
		console.warn("[AUTH] ❌ Invalid Content-Type:", contentType);
		return res.status(415).json({
			error: "Content-Type must be application/json",
		});
	}

	// 2) อ่านค่า X-API-Key จาก header
	const headerKey = req.headers["x-api-key"];

	if (!headerKey) {
		console.warn("[AUTH] ❌ Missing X-API-Key header");
		return res.status(401).json({
			error: "Missing X-API-Key header",
		});
	}

	if (headerKey !== API_KEY) {
		console.warn("[AUTH] ❌ Invalid X-API-Key from", req.ip);
		return res.status(403).json({
			error: "Forbidden: invalid X-API-Key",
		});
	}

	return next();
}

app.post("/qwen", apiKeyGuard, async (req, res) => {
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

	if (!user_id || !message_id) {
		console.warn(`[QWEN] ❌ Missing required fields: user_id or message_id`);
		return res.status(400).json({ error: "missing user_id or message_id" });
	}

	console.info(
		`[QWEN] 📥 Incoming request`,
		JSON.stringify({ user_id, message_id, body }, null, 2)
	);

	try {
		// ----------------------------------
		// 1) CALL E5
		// ----------------------------------
		console.info(`[E5] 🚀 Calling E5 server at: ${process.env.E5_URL}`);
		console.info(`[E5] 🔼 Payload sent to E5:`, JSON.stringify(body, null, 2));

		const e5Start = Date.now();
		const e5 = await postJSON(process.env.E5_URL, body);
		const e5Duration = Date.now() - e5Start;

		console.info(`[METRIC] E5 latency: ${e5Duration} ms`);

		putLatencyMetric("ExternalCallLatency", e5Duration, [
			{ Name: "Target", Value: "E5" },
			{ Name: "Route", Value: "/qwen" },
		]);

		const raw = e5?.data;

		// log shape ไว้เผื่อ debug เพิ่มเติม
		console.info("[E5] raw data shape:", {
			isArray: Array.isArray(raw),
			hasResults: raw && Array.isArray(raw.results),
		});

		let e5Results = [];
		if (Array.isArray(raw)) {
			const e5Item =
				raw.find(
					(item) =>
						item.user_id === user_id &&
						item.message_id === message_id &&
						item.intent === intent
				) || raw[0];

			e5Results = Array.isArray(e5Item?.results) ? e5Item.results : [];
		} else if (raw && Array.isArray(raw.results)) {
			// กรณีปัจจุบัน: object เดี่ยวที่มี field results
			e5Results = raw.results;
		} else {
			e5Results = [];
		}

		console.info(
			`[E5] 🔽 Response received from E5`,
			JSON.stringify(
				{
					status: e5?.status,
					ok: e5?.ok,
					total_results: e5Results.length,
				},
				null,
				2
			)
		);

		// ----------------------------------
		// 2) GET CONTEXT from DDB
		// ----------------------------------
		console.info(`[DynamoDB] 📄 Fetching user message history for: ${user_id}`);

		const msgs = await getUserMessages(user_id);

		console.info(
			`[DynamoDB] 📄 Retrieved ${msgs.length} messages for user ${user_id}`
		);

		const qwenPayload = {
			user_id,
			input: {
				intent: intent?.trim() || "unknown",
				input_text: input_text?.trim() || "",
				confidence: Number(confidence) || 0,
				entities: Array.isArray(entities) ? entities : [],
				timestamp: Number(timestamp) || Date.now(),
				details: details ?? null,
				facts: {
					source: "e5",
					topk: e5Results.length,
					results: e5Results.map((r) => ({
						product_id: r.product_id ?? null,
						product_name: r.product_name ?? null,
						category: r.category ?? null,
						score: Number(r.score ?? 0),
						stock_quantity: r.stock_quantity ?? null,
						unit_price: r.unit_price ?? null,
						status: r.status ?? null,
						promotions: Array.isArray(r.promotions) ? r.promotions : [],
					})),
				},
			},
			context: {
				messages: msgs.map((m) => ({
					...m,
					timestamp: m.timestamp < 1e12 ? m.timestamp * 1000 : m.timestamp,
				})),
				context_size: msgs.length,
			},
			metadata: {
				message_id,
				received_at: Date.now(),
				e5_status: typeof e5?.status === "number" ? e5.status : 502,
			},
		};

		console.info(
			`[QWEN] 🚀 Sending reasoning request to QWEN (${process.env.QWEN_URL})`
		);
		console.info(
			`[QWEN] 🔼 Payload sent to QWEN:`,
			JSON.stringify(qwenPayload, null, 2)
		);

		// ----------------------------------
		// 3) CALL QWEN
		// ----------------------------------
		const qwenStart = Date.now();
		const qwenRes = await postJSON(
			process.env.QWEN_URL,
			qwenPayload,
			50000,
			API_KEY ? { "X-API-Key": API_KEY } : {}
		);
		const qwenDuration = Date.now() - qwenStart;

		console.info(`[METRIC] QWEN latency: ${qwenDuration} ms`);

		putLatencyMetric("ExternalCallLatency", qwenDuration, [
			{ Name: "Target", Value: "QWEN" },
			{ Name: "Route", Value: "/qwen" },
		]);

		console.info(
			`[QWEN] 🔽 Response received from QWEN`,
			JSON.stringify(
				{
					status: qwenRes?.status,
					ok: qwenRes?.ok,
					answer_preview:
						typeof qwenRes?.data === "object"
							? qwenRes.data?.reply_text || qwenRes.data?.answer_text
							: "(string)",
				},
				null,
				2
			)
		);

		const d = qwenRes?.data ?? {};
		const replyText =
			d.answer_text ||
			d.reply_text ||
			d.reply ||
			(typeof d === "string" ? d : null) ||
			"ขอโทษค่ะ ระบบไม่เข้าใจคำถามนี้ 😅";

		// ----------------------------------
		// 4) SEND TO LINE
		// ----------------------------------
		console.info(
			`[LINE] 💬 Sending reply to LINE user: ${user_id}`,
			JSON.stringify({ replyText }, null, 2)
		);

		const lineStart = Date.now();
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
		const lineDuration = Date.now() - lineStart;

		console.info(`[METRIC] LINE push latency: ${lineDuration} ms`);

		putLatencyMetric("ExternalCallLatency", lineDuration, [
			{ Name: "Target", Value: "LINE" },
			{ Name: "Route", Value: "/qwen" },
		]);

		if (!lineRes.ok) {
			const errText = await lineRes.text();
			console.error(`[LINE] ❌ Line push failed for user ${user_id}`, errText);
			throw new Error(`LINE push failed: ${errText}`);
		}

		console.info(`[LINE] ✔ Reply successfully delivered to LINE user.`);

		// ----------------------------------
		// 5) SAVE BOT MESSAGE TO DDB
		// ----------------------------------
		console.info(`[DynamoDB] 💾 Saving bot reply to DynamoDB...`);

		await saveBotMessage(user_id, replyText, Date.now());

		console.info(`[DynamoDB] ✔ Bot message saved.`);

		// ----------------------------------
		// DONE
		// ----------------------------------
		const totalTime = Date.now() - t0;

		putLatencyMetric("RequestProcessingTime", totalTime, [
			{ Name: "Route", Value: "/qwen" },
		]);

		console.info(
			`[QWEN] ✅ Successfully processed request`,
			JSON.stringify(
				{
					user_id,
					message_id,
					processing_ms: totalTime,
					e5_status: e5?.status,
					qwen_status: qwenRes?.status,
				},
				null,
				2
			)
		);

		return res.status(200).json({
			status: "ok",
			user_id,
			message_id,
			reply_text: replyText,
			e5_status: e5?.status ?? 502,
			qwen_status: qwenRes?.status ?? 502,
			processing_ms: totalTime,
		});
	} catch (err) {
		console.error(`[QWEN] ❌ ERROR processing request`, {
			user_id,
			message_id,
			error: err?.message,
			stack: err?.stack,
		});

		return res.status(500).json({ error: err.message });
	}
});

app.get("/", (_req, res) => res.status(200).send("Server is running!"));

// Start server
app.listen(PORT, () => console.log(`Server running on port ${PORT}`));
