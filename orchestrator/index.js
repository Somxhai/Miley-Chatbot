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

// --- LINE config
const lineConfig = {
	channelAccessToken: LINE_CHANNEL_ACCESS_TOKEN,
	channelSecret: LINE_CHANNEL_SECRET,
};
const lineClient = new LineClient(lineConfig);

// --- Express app
const app = express();
app.use(express.json());

// Health check
app.get("/health", (req, res) => {
	res.status(200).json({ ok: true, uptime: process.uptime() });
});

// รับ webhook (ต้องใช้ LINE middleware)
app.post("/webhook", lineMiddleware(lineConfig), async (req, res) => {
	try {
		const events = req.body?.events ?? [];
		await Promise.all(events.map(handleLineEvent));
		res.sendStatus(200);
	} catch (err) {
		console.error("Webhook error:", err);
		res.sendStatus(500);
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
