# api.py
import os
import time
import json
import uvicorn
import httpx
from collections import deque
from typing import Optional, Dict, Any, List

from fastapi import FastAPI, Response, status, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ---- Qwen NLU core (assumed importable) ----
from qwen3_core.nlu import Qwen3NLU, NLUGenerateConfig, NLUResult


# ---------- I/O Schemas ----------
class NLURequest(BaseModel):
    message_id: str = Field(..., description="Unique ID for the message.")
    user_id: str = Field(..., description="User identifier.")
    text: str = Field(..., description="Raw user text.")
    timestamp: int = Field(..., description="Unix timestamp.")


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
    timestamp: int
    details: Optional[str] = None


# ---------- Config ----------
MODEL_NAME = os.environ.get("NLU_MODEL_NAME", "Qwen/Qwen3-4B")
GEN_CONFIG = NLUGenerateConfig(temperature=0.01, max_new_tokens=768, seed=42)
HF_TOKEN = os.environ.get("HF_TOKEN")

CALLBACK_URL = os.environ.get("CALLBACK_URL")

# ---------- In-memory metrics / logs ----------
START_TIME = time.time()
REQUEST_SEQ = 0

TOTAL_COUNT = 0
ERROR_COUNT = 0
TOTAL_LAT_MS = 0.0
MAX_LAT_MS = 0.0
MIN_LAT_MS = None

# keep detailed request logs (most recent 200)
RECENT_REQUESTS = deque(maxlen=200)
# index by local req_id for callback update
REQ_IDX: Dict[int, Dict[str, Any]] = {}

def now_ms():
    return int(time.time() * 1000)

def perf_ms():
    return time.perf_counter() * 1000


# ---------- Load model ----------
nlu_engine = None
LAST_ERROR: Optional[str] = None
try:
    print(f"Loading NLU model: {MODEL_NAME} ...")
    nlu_engine = Qwen3NLU(model_name=MODEL_NAME, gen_cfg=GEN_CONFIG, hf_token=HF_TOKEN)
    print("NLU model loaded ✅")
except Exception as e:
    LAST_ERROR = f"FATAL load model: {e}"
    print(f"🚨 {LAST_ERROR}")


# ---------- App ----------
app = FastAPI(title="Qwen3 NLU API", description="Intent & Entity extraction")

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
    """
    if not CALLBACK_URL:
        # mark as "skipped (no url)"
        ent = REQ_IDX.get(req_id)
        if ent is not None:
            ent["callback"] = {"status": "skipped", "reason": "CALLBACK_URL not set"}
        return

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(CALLBACK_URL, json=data, headers={"Content-Type": "application/json"})
            ent = REQ_IDX.get(req_id)
            if ent is not None:
                if resp.status_code < 400:
                    ent["callback"] = {"status": "sent", "status_code": resp.status_code}
                else:
                    ent["callback"] = {"status": "failed", "status_code": resp.status_code, "body": resp.text[:300]}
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
async def extract_nlu_data(request: NLURequest, response: Response, background_tasks: BackgroundTasks):
    global REQUEST_SEQ, LAST_ERROR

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
        "input": request.dict(),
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
            "timestamp": request.timestamp,
            "details": "NLU model is not available."
        }
        # finalize
        lat = perf_ms() - t0
        entry["status"] = "error"
        entry["latency_ms"] = round(lat, 2)
        entry["response"] = formatted
        LAST_ERROR = "NLU model unavailable"
        _record_metrics(entry["latency_ms"], is_error=True)
        # callback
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
            "timestamp": request.timestamp,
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
            "timestamp": request.timestamp,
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
        "uptime_sec": int(time.time() - START_TIME),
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
    """
    Detailed stats + recent requests (full input/response and per-request status).
    """
    avg_ms = (TOTAL_LAT_MS / TOTAL_COUNT) if TOTAL_COUNT > 0 else 0.0
    return {
        "recent_requests": list(RECENT_REQUESTS),  # already small
        "summary": {
            "requests": TOTAL_COUNT,
            "errors": ERROR_COUNT,
            "avg_latency_ms": round(avg_ms, 2),
            "max_latency_ms": round(MAX_LAT_MS, 2),
            "min_latency_ms": round(MIN_LAT_MS or 0.0, 2),
        }
    }


if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, log_level="info", reload=True)
