# composer_api.py
import os
import time
import uvicorn  # type: ignore
from collections import deque
from typing import Optional, Dict, Any

from fastapi import FastAPI, Response, status, Header   # type: ignore
from fastapi.middleware.cors import CORSMiddleware  # type: ignore
from pydantic import BaseModel  # type: ignore

# ใช้ Composer / Schemas จากไฟล์ composer.py (ตามสเปกใหม่)
from composer_core.composer import Qwen3Composer, ComposerGenerateConfig, ComposerRequest


# ---------- Utils ----------
def now_ms() -> int:
    return int(time.time() * 1000)


def perf_ms() -> float:
    return time.perf_counter() * 1000


def ensure_ms(ts: int) -> int:
    """
    รับ seconds หรือ ms ก็ได้; คืนค่าเป็น ms 13 หลักเสมอ
    - ถ้า ts < 1_000_000_000_000 จะถือว่าเป็น seconds แล้วแปลงเป็น ms
    - ถ้า ts >= 1_000_000_000_000 จะถือว่าเป็น ms แล้วคืนค่าเดิม
    """
    try:
        ts_int = int(ts)
    except Exception:
        return now_ms()
    return ts_int * 1000 if ts_int < 1_000_000_000_000 else ts_int


def ensure_s(ts: int) -> int:
    """
    รับ seconds หรือ ms; คืนค่าเป็น seconds 10 หลัก
    - ถ้า ts >= 1_000_000_000_000 จะถือว่าเป็น ms แล้วหาร 1000
    - ถ้า ts < 1_000_000_000_000 จะถือว่าเป็น seconds แล้วคืนค่าเดิม
    """
    try:
        ts_int = int(ts)
    except Exception:
        return int(time.time())
    return ts_int // 1000 if ts_int >= 1_000_000_000_000 else ts_int


def normalize_timestamps_in_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    แปลง timestamp ให้ปลอดภัย (normalize เป็น ms สำหรับ logging/tracing):
    - input.timestamp: ms (ยอมรับ seconds หรือ ms แล้วแปลงให้เป็น ms)
    - context.messages[].timestamp: ms (ยอมรับ seconds หรือ ms แล้วแปลงให้เป็น ms)
    - metadata.received_at: ms (ยอมรับ seconds หรือ ms แล้วแปลงให้เป็น ms)
    """
    p = dict(payload)  # shallow copy

    # input.timestamp => ms
    if isinstance(p.get("input"), dict):
        if "timestamp" in p["input"]:
            p["input"]["timestamp"] = ensure_ms(p["input"]["timestamp"])

    # context.messages[].timestamp => ms
    if isinstance(p.get("context"), dict):
        msgs = p["context"].get("messages", [])
        if isinstance(msgs, list):
            for m in msgs:
                if isinstance(m, dict) and "timestamp" in m:
                    m["timestamp"] = ensure_ms(m["timestamp"])

    # metadata.received_at => ms
    if isinstance(p.get("metadata"), dict) and "received_at" in p["metadata"]:
        p["metadata"]["received_at"] = ensure_ms(p["metadata"]["received_at"])

    return p


# ---------- Config ----------
MODEL_NAME = os.environ.get("COMPOSER_MODEL_NAME", "Qwen/Qwen3-4B-Instruct-2507")
HF_TOKEN = os.environ.get("HF_TOKEN")
GEN_CONFIG = ComposerGenerateConfig(temperature=0.3, max_new_tokens=384, top_p=0.9, seed=42)

# API key สำหรับ auth
API_KEY = os.environ.get("API_KEY")

# ---------- In-memory metrics / logs ----------
START_TIME_MS = now_ms()
REQUEST_SEQ = 0

TOTAL_COUNT = 0
ERROR_COUNT = 0
TOTAL_LAT_MS = 0.0
MAX_LAT_MS = 0.0
MIN_LAT_MS: Optional[float] = None

RECENT_REQUESTS = deque(maxlen=200)


# ---------- Load model ----------
composer_engine: Optional[Qwen3Composer] = None
LAST_ERROR: Optional[str] = None
try:
    print(f"Loading Composer model: {MODEL_NAME} ...")
    composer_engine = Qwen3Composer(model_name=MODEL_NAME, gen_cfg=GEN_CONFIG, hf_token=HF_TOKEN)
    print("Composer model loaded ✅")
except Exception as e:
    LAST_ERROR = f"FATAL load model: {e}"
    print(f"🚨 {LAST_ERROR}")


# ---------- App ----------
app = FastAPI(
    title="Qwen3 Answer Composer API",
    description="Timestamps: input/context/metadata.received_at in ms; response.timestamp in seconds",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8006", "http://127.0.0.1:8006"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Output schema ----------
class ComposerResponse(BaseModel):
    user_id: str
    answer_text: str
    timestamp: int  # seconds (unix epoch)


def _record_metrics(lat_ms: float, is_error: bool):
    global TOTAL_COUNT, ERROR_COUNT, TOTAL_LAT_MS, MAX_LAT_MS, MIN_LAT_MS
    TOTAL_COUNT += 1
    if is_error:
        ERROR_COUNT += 1
    TOTAL_LAT_MS += lat_ms
    if lat_ms > MAX_LAT_MS:
        MAX_LAT_MS = lat_ms
    if MIN_LAT_MS is None or lat_ms < MIN_LAT_MS:
        MIN_LAT_MS = lat_ms


# ---------- Endpoints ----------
@app.post("/composer/generate", response_model=ComposerResponse)
async def generate_answer(
    request: ComposerRequest,
    response: Response,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    global REQUEST_SEQ, LAST_ERROR
    REQUEST_SEQ += 1
    req_id = REQUEST_SEQ
    t0 = perf_ms()

    # ----- API Key Check -----
    if API_KEY is None:
        # ถ้าไม่ได้ตั้ง API_KEY ใน env ถือว่า config ผิด
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ComposerResponse(
            user_id=getattr(request, "user_id", ""),
            answer_text="Service misconfigured: API key is not set.",
            timestamp=ensure_s(now_ms()),
        )

    if x_api_key != API_KEY:
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return ComposerResponse(
            user_id=getattr(request, "user_id", ""),
            answer_text="Unauthorized: invalid API key.",
            timestamp=ensure_s(now_ms()),
        )

    # normalize สำเนา payload เพื่อ log/trace ให้เป็นไปตามสเปก (ms)
    try:
        input_payload = request.dict()
    except Exception:
        input_payload = {"_repr": str(request)}
    normalized_payload = normalize_timestamps_in_payload(input_payload)

    # reply_ts ใช้ "seconds" ตามสเปก output ใหม่
    # แหล่งที่ใช้: input.timestamp (ms หรือ seconds ก็ได้), ถ้าไม่มีให้ fallback เป็น now_ms()
    raw_ts = input_payload.get("input", {}).get("timestamp") or now_ms()
    reply_ts_s = ensure_s(raw_ts)

    log_entry: Dict[str, Any] = {
        "req_id": req_id,
        "start_ms": now_ms(),
        "status": "processing",
        "latency_ms": None,
        "input": normalized_payload,
        "response": None,
    }
    RECENT_REQUESTS.appendleft(log_entry)

    if composer_engine is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        out = ComposerResponse(
            user_id=input_payload.get("user_id", ""),
            answer_text="Service is temporarily unavailable.",
            timestamp=reply_ts_s,
        )
        lat = perf_ms() - t0
        log_entry["status"] = "error"
        log_entry["latency_ms"] = round(lat, 2)
        log_entry["response"] = out.dict()
        LAST_ERROR = "Composer model unavailable"
        _record_metrics(log_entry["latency_ms"], is_error=True)
        return out

    try:
        answer_text = composer_engine.run(request)
        if not answer_text or not answer_text.strip():
            response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
            out = ComposerResponse(
                user_id=input_payload.get("user_id", ""),
                answer_text="Internal error (empty generation).",
                timestamp=reply_ts_s,
            )
            lat = perf_ms() - t0
            log_entry["status"] = "error"
            log_entry["latency_ms"] = round(lat, 2)
            log_entry["response"] = out.dict()
            LAST_ERROR = "Empty answer"
            _record_metrics(log_entry["latency_ms"], is_error=True)
            return out

        out = ComposerResponse(
            user_id=input_payload.get("user_id", ""),
            answer_text=answer_text.strip(),
            timestamp=reply_ts_s,
        )
        lat = perf_ms() - t0
        log_entry["status"] = "ok"
        log_entry["latency_ms"] = round(lat, 2)
        log_entry["response"] = out.dict()
        _record_metrics(log_entry["latency_ms"], is_error=False)
        return out

    except Exception as e:
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        out = ComposerResponse(
            user_id=input_payload.get("user_id", ""),
            answer_text=f"Internal error: {str(e)}",
            timestamp=reply_ts_s,
        )
        lat = perf_ms() - t0
        log_entry["status"] = "error"
        log_entry["latency_ms"] = round(lat, 2)
        log_entry["response"] = out.dict()
        LAST_ERROR = str(e)
        _record_metrics(log_entry["latency_ms"], is_error=True)
        return out


@app.get("/health")
async def health():
    avg_ms = (TOTAL_LAT_MS / TOTAL_COUNT) if TOTAL_COUNT > 0 else 0.0
    return {
        "service": "composer_api",
        "ok": composer_engine is not None,
        "model_loaded": composer_engine is not None,
        "model_name": MODEL_NAME,
        "uptime_ms": now_ms() - START_TIME_MS,
        "counters": {"requests": TOTAL_COUNT, "errors": ERROR_COUNT},
        "latency_ms": {
            "avg": round(avg_ms, 2),
            "max": round(MAX_LAT_MS, 2),
            "min": round(MIN_LAT_MS or 0.0, 2),
        },
        "last_error": LAST_ERROR,
    }


@app.get("/stats")
async def stats():
    avg_ms = (TOTAL_LAT_MS / TOTAL_COUNT) if TOTAL_COUNT > 0 else 0.0
    return {
        "recent_requests": list(RECENT_REQUESTS),
        "summary": {
            "requests": TOTAL_COUNT,
            "errors": ERROR_COUNT,
            "avg_latency_ms": round(avg_ms, 2),
            "max_latency_ms": round(MAX_LAT_MS, 2),
            "min_latency_ms": round(MIN_LAT_MS or 0.0, 2),
        },
    }


if __name__ == "__main__":
    uvicorn.run("composer_api:app", host="0.0.0.0", port=8002, log_level="info", reload=False)
