# api.py
import os
import time
import uvicorn  # type: ignore
import httpx    # type: ignore
from collections import deque
from typing import Optional, Dict, Any, List

from fastapi import FastAPI, Response, status, BackgroundTasks, Header  # type: ignore
from fastapi.middleware.cors import CORSMiddleware                      # type: ignore
from pydantic import BaseModel, Field                                   # type: ignore

from qwen3_core.nlu import Qwen3NLU, NLUGenerateConfig, NLUResult

# ---------- Utils ----------
def now_ms() -> int:
    return int(time.time() * 1000)

def perf_ms() -> float:
    return time.perf_counter() * 1000

def ensure_ms(ts: int) -> int:
    """Return 13-digit ms; if 10-digit sec is passed, convert to ms."""
    try:
        ts_int = int(ts)
    except Exception:
        return now_ms()
    return ts_int * 1000 if ts_int < 1_000_000_000_000 else ts_int

# ---------- I/O Schemas ----------
class NLURequest(BaseModel):
    message_id: str = Field(..., description="Unique ID for the message.")
    user_id: str = Field(..., description="User identifier.")
    text: str = Field(..., description="Raw user text.")
    timestamp: int = Field(..., description="Unix epoch in milliseconds (13 digits).")

class EntityResponse(BaseModel):
    type: str
    value: str
    original_value: str
    confidence: float
    start_char: int
    end_char: int

class NLUResponse(BaseModel):
    intent: str
    confidence: float
    entities: List[EntityResponse]
    message_id: str
    input_text: str
    user_id: str
    timestamp: int  # 13-digit ms
    details: Optional[str] = None

# ---------- Config ----------
MODEL_NAME = os.environ.get("NLU_MODEL_NAME", "Qwen/Qwen3-4B-Instruct-2507")

# Deterministic by default for NLU
GEN_CONFIG = NLUGenerateConfig(
    temperature=0.0,
    max_new_tokens=768,
    seed=42
)

HF_TOKEN = os.environ.get("HF_TOKEN")
CALLBACK_URL = os.environ.get("CALLBACK_URL")
API_KEY = os.environ.get("API_KEY")

# ---------- In-memory metrics / logs ----------
START_TIME_MS = now_ms()
REQUEST_SEQ = 0

TOTAL_COUNT = 0
ERROR_COUNT = 0
TOTAL_LAT_MS = 0.0
MAX_LAT_MS = 0.0
MIN_LAT_MS = None

RECENT_REQUESTS = deque(maxlen=200)
REQ_IDX: Dict[int, Dict[str, Any]] = {}
LAST_ERROR: Optional[str] = None

# ---------- Load model ----------
nlu_engine: Optional[Qwen3NLU] = None
try:
    print(f"Loading NLU model: {MODEL_NAME} ...")
    nlu_engine = Qwen3NLU(model_name=MODEL_NAME, gen_cfg=GEN_CONFIG, hf_token=HF_TOKEN)
    print("NLU model loaded ✅")
    print("CALLBACK_URL =", CALLBACK_URL)
except Exception as e:
    LAST_ERROR = f"FATAL load model: {e}"
    print(f"🚨 {LAST_ERROR}")

# ---------- App ----------
app = FastAPI(title="Qwen3 NLU API", description="Intent & Entity extraction (timestamps in ms)")

# allow monitor at 8006
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8006", "http://127.0.0.1:8006"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- Helper ----------
async def _post_callback(req_id: int, data: Dict[str, Any]):
    """
    POST the result to CALLBACK_URL and update per-request callback status.
    Always attach X-API-Key if available (for orchestrator auth).
    """
    if not CALLBACK_URL:
        ent = REQ_IDX.get(req_id)
        if ent is not None:
            ent["callback"] = {"status": "skipped", "reason": "CALLBACK_URL not set"}
        return

    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(CALLBACK_URL, json=data, headers=headers)
            ent = REQ_IDX.get(req_id)
            if ent is not None:
                if resp.status_code < 400:
                    ent["callback"] = {"status": "sent", "status_code": resp.status_code}
                else:
                    ent["callback"] = {
                        "status": "failed",
                        "status_code": resp.status_code,
                        "body": resp.text[:300]
                    }
    except Exception as e:
        ent = REQ_IDX.get(req_id)
        if ent is not None:
            ent["callback"] = {"status": "error", "reason": str(e)[:300]}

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
@app.post("/nlu/extract", response_model=List[NLUResponse])
async def extract_nlu_data(
    request: NLURequest,
    response: Response,
    background_tasks: BackgroundTasks,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    global REQUEST_SEQ, LAST_ERROR

    # normalize timestamp to ms (accept legacy sec)
    req_ts_ms = ensure_ms(request.timestamp)

    # --- API Key check ---
    if API_KEY is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return [{
            "intent": "error",
            "confidence": 1.0,
            "entities": [],
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": req_ts_ms,
            "details": "Service misconfigured: API key is not set."
        }]

    if x_api_key != API_KEY:
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return [{
            "intent": "error",
            "confidence": 1.0,
            "entities": [],
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": req_ts_ms,
            "details": "Unauthorized: invalid API key."
        }]

    REQUEST_SEQ += 1
    req_id = REQUEST_SEQ
    t0 = perf_ms()

    # start log entry
    entry = {
        "req_id": req_id,
        "start_ms": now_ms(),
        "status": "processing",
        "latency_ms": None,
        "callback": {"status": "pending"},
        "input": {**request.dict(), "timestamp": req_ts_ms},
        "response": None,
    }
    REQ_IDX[req_id] = entry
    RECENT_REQUESTS.appendleft(entry)

    if nlu_engine is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        formatted = {
            "intent": "error",
            "confidence": 1.0,
            "entities": [],
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": req_ts_ms,
            "details": "NLU model is not available."
        }
        lat = perf_ms() - t0
        entry["status"] = "error"
        entry["latency_ms"] = round(lat, 2)
        entry["response"] = formatted
        LAST_ERROR = "NLU model unavailable"
        _record_metrics(entry["latency_ms"], is_error=True)
        background_tasks.add_task(_post_callback, req_id, formatted)
        return [formatted]

    try:
        result: NLUResult = nlu_engine.run(user_text=request.text)
        formatted = {
            "intent": result.get("intent", "unknown"),
            "confidence": result.get("confidence", 0.5),
            "entities": result.get("entities", []),
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": req_ts_ms,
            "details": None
        }
        lat = perf_ms() - t0
        entry["status"] = "ok"
        entry["latency_ms"] = round(lat, 2)
        entry["response"] = formatted
        _record_metrics(entry["latency_ms"], is_error=False)
        background_tasks.add_task(_post_callback, req_id, formatted)
        return [formatted]
    except Exception as e:
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        err_msg = f"Internal NLU processing error: {str(e)}"
        formatted = {
            "intent": "error",
            "confidence": 1.0,
            "entities": [],
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": req_ts_ms,
            "details": err_msg
        }
        lat = perf_ms() - t0
        entry["status"] = "error"
        entry["latency_ms"] = round(lat, 2)
        entry["response"] = formatted
        LAST_ERROR = err_msg
        _record_metrics(entry["latency_ms"], is_error=True)
        background_tasks.add_task(_post_callback, req_id, formatted)
        return [formatted]

@app.get("/health")
async def health():
    avg_ms = (TOTAL_LAT_MS / TOTAL_COUNT) if TOTAL_COUNT > 0 else 0.0
    return {
        "service": "nlu_api",
        "ok": nlu_engine is not None,
        "model_loaded": nlu_engine is not None,
        "model_name": MODEL_NAME,
        "callback_set": bool(CALLBACK_URL),
        "uptime_ms": now_ms() - START_TIME_MS,
        "counters": {
            "requests": TOTAL_COUNT,
            "errors": ERROR_COUNT,
        },
        "latency_ms": {
            "avg": round(avg_ms, 2),
            "max": round(MAX_LAT_MS, 2),
            "min": round(MIN_LAT_MS or 0.0, 2),
        },
        "last_error": LAST_ERROR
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
        }
    }

if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, log_level="info", reload=False)
