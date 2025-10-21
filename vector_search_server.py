#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os, sys, json, unicodedata, requests
from typing import List, Optional, Union, Dict, Any
from fastapi import FastAPI, Body, HTTPException
from pydantic import BaseModel, Field
import numpy as np
from pymilvus import connections, Collection, utility

# ----- UTF-8 stdout (Windows safe) -----
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")

# ===== CONFIG =====
MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")
DB_NAME     = os.getenv("MILVUS_DB", "default")

COLLECTION_NAME = os.getenv("COLLECTION_NAME", "products")
EMBED_DIM   = int(os.getenv("EMBED_DIM", "384"))
METRIC      = "IP"    # fixed to your index metric
TOPK        = int(os.getenv("TOPK", "5"))

EMB_URL     = os.getenv("EMB_URL", "http://localhost:8080")
MODEL_ID    = os.getenv("MODEL_ID", "intfloat/multilingual-e5-small")
EMB_TIMEOUT = int(os.getenv("EMB_TIMEOUT", "30"))

# ===== Field names (match new schema) =====
ID_FIELD        = "product_id"       # VarChar(64)
NAME_FIELD      = "product_name"     # VarChar(256)
CATEGORY_FIELD  = "catagory"         # VarChar(128)  (ตามสะกดในสคีมา)
STOCK_FIELD     = "stock_quantity"   # Int64
PRICE_FIELD     = "unit_price"       # Double
STATUS_FIELD    = "status"           # VarChar(64)
VEC_FIELD       = "vector"           # FloatVector(384)

print(f"[INFO] Milvus: {MILVUS_HOST}:{MILVUS_PORT} (db={DB_NAME})")
print(f"[INFO] Collection: {COLLECTION_NAME}, Metric={METRIC}, TopK={TOPK}")
print(f"[INFO] Embeddings: {EMB_URL} model={MODEL_ID}")
print("[INFO] Fields ->",
      f"id:{ID_FIELD}, name:{NAME_FIELD}, category:{CATEGORY_FIELD},",
      f"stock:{STOCK_FIELD}, price:{PRICE_FIELD}, status:{STATUS_FIELD}, vec:{VEC_FIELD}")

# ===== Utils =====
def _sanitize_text(s: str) -> str:
    if not isinstance(s, str):
        s = str(s)
    s = "".join(ch for ch in s if not 0xD800 <= ord(ch) <= 0xDFFF)
    return unicodedata.normalize("NFC", s).strip()

def _post_json_utf8(url: str, obj: dict, timeout=EMB_TIMEOUT):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return requests.post(
        url, data=data, timeout=timeout,
        headers={"content-type": "application/json; charset=utf-8"}
    )

def _parse_tei_response(data):
    if isinstance(data, dict) and "embeddings" in data:
        return data["embeddings"]
    if isinstance(data, list) and data and isinstance(data[0], list):
        return data
    raise RuntimeError(f"Unexpected TEI response: {data}")

def _parse_openai_embeddings(data):
    if not isinstance(data, dict) or "data" not in data:
        raise RuntimeError(f"Unexpected OpenAI-compatible response: {data}")
    return [item["embedding"] for item in data["data"]]

def _norm_ip(vecs: List[List[float]]) -> List[List[float]]:
    x = np.array(vecs, dtype="float32")
    n = np.linalg.norm(x, axis=1, keepdims=True) + 1e-12
    return (x / n).tolist()

def embed_texts(texts: List[str]) -> List[List[float]]:
    texts = [_sanitize_text(t) for t in texts if t and t.strip()]
    if not texts:
        raise RuntimeError("No texts to embed")

    # TEI /embed first
    try:
        r = _post_json_utf8(f"{EMB_URL.rstrip('/')}/embed", {"inputs": texts, "truncate": "END"})
        if r.ok:
            vecs = _parse_tei_response(r.json())
            if not vecs or len(vecs[0]) != EMBED_DIM:
                raise RuntimeError(f"Bad vec shape from TEI: {len(vecs[0]) if vecs else 'NA'}")
            return _norm_ip(vecs)  # IP metric -> normalize
    except Exception:
        pass

    # Fallback OpenAI-compatible
    r2 = _post_json_utf8(f"{EMB_URL.rstrip('/')}/v1/embeddings",
                         {"input": texts, "model": MODEL_ID})
    if not r2.ok:
        try: err = r2.json()
        except Exception: err = r2.text
        raise RuntimeError(f"/v1/embeddings failed {r2.status_code}: {err}")
    vecs = _parse_openai_embeddings(r2.json())
    if not vecs or len(vecs[0]) != EMBED_DIM:
        raise RuntimeError(f"Bad vec shape from /v1/embeddings: {len(vecs[0]) if vecs else 'NA'}")
    return _norm_ip(vecs)  # IP metric -> normalize

def build_hint_text(entities: List[Dict[str, Any]]) -> str:
    """Build hints using ONLY product_name & product_category (mapped to columns: product_name, catagory)."""
    parts = []
    for ent in entities or []:
        t = (ent.get("type") or "").strip()
        v = (ent.get("value") or ent.get("original_value") or "").strip()
        if not v:
            continue
        if t in ("product_name", "product_category"):
            parts.append(v)
    return " | ".join(parts) if parts else ""

def build_expr_filter(entities: List[Dict[str, Any]]) -> Optional[str]:
    """
    Filter only on product_name / catagory.
    Maps product_category entities to column `catagory` (ตามสะกดในสคีมา).
    """
    name_likes = []
    cat_likes  = []
    for ent in entities or []:
        t = (ent.get("type") or "").strip()
        v = (ent.get("value") or ent.get("original_value") or "").strip()
        if not v:
            continue
        v = v.replace("'", "''")
        if t == "product_name":
            name_likes.append(v)
        elif t == "product_category":
            cat_likes.append(v)

    clauses = []
    for v in name_likes:
        clauses.append(f"{NAME_FIELD} like '%{v}%'")
    for v in cat_likes:
        clauses.append(f"{CATEGORY_FIELD} like '%{v}%'")

    if not clauses:
        return None
    # require all hints (AND). If you prefer looser matching, change to " or ".
    return " and ".join(f"({c})" for c in clauses)

# ===== Models =====
class Entity(BaseModel):
    type: str
    value: Optional[str] = None
    original_value: Optional[str] = None
    confidence: Optional[float] = None
    start_char: Optional[int] = None
    end_char: Optional[int] = None

class OrchestratorItem(BaseModel):
    intent: str
    confidence: Optional[float] = None
    entities: List[Entity] = Field(default_factory=list)
    message_id: Optional[str] = None
    input_text: str
    user_id: Optional[str] = None
    timestamp: Optional[int] = None
    details: Optional[dict] = None

class SearchHit(BaseModel):
    product_id: Union[int, str]
    score: float
    product_name: Optional[str] = None
    catagory: Optional[str] = None
    stock_quantity: Optional[int] = None
    unit_price: Optional[float] = None
    status: Optional[str] = None

class SearchResponseItem(BaseModel):
    message_id: Optional[str] = None
    input_text: str
    intent: str
    topk: int
    results: List[SearchHit]

class SearchResponse(BaseModel):
    items: List[SearchResponseItem]

# ===== Milvus connect =====
connections.connect("default", host=MILVUS_HOST, port=MILVUS_PORT, db_name=DB_NAME, secure=False, timeout=5)
try:
    print("[INFO] Milvus version:", utility.get_server_version())
except Exception:
    print("[WARN] Cannot read Milvus version (non-fatal)")

if not utility.has_collection(COLLECTION_NAME):
    raise RuntimeError(f"Collection '{COLLECTION_NAME}' not found.")
COL = Collection(COLLECTION_NAME)
COL.load()

app = FastAPI(title="Miley Product Search API", version="1.0.3")

@app.get("/healthz")
def health():
    try:
        return {"ok": True, "collection": COLLECTION_NAME, "entities": int(COL.num_entities)}
    except Exception as e:
        return {"ok": False, "error": repr(e)}

def _search_one(item: OrchestratorItem) -> SearchResponseItem:
    # Build query string with limited hints (name/category only)
    hints = build_hint_text([e.model_dump() for e in item.entities])
    qtext = _sanitize_text(item.input_text)
    text_for_embed = f"query: {qtext}" + (f" | hints: {hints}" if hints else "")

    # Optional strict filter over product_name / catagory
    expr = build_expr_filter([e.model_dump() for e in item.entities])  # None if empty

    qvec = embed_texts([text_for_embed])[0]

    try:
        res = COL.search(
            data=[qvec],
            anns_field=VEC_FIELD,
            # Example search params for HNSW: adjust to match your index
            param={"metric_type": METRIC, "params": {"ef": 64}},
            limit=TOPK,
            expr=expr,
            output_fields=[ID_FIELD, NAME_FIELD, CATEGORY_FIELD, STOCK_FIELD, PRICE_FIELD, STATUS_FIELD],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Milvus search error: {repr(e)}")

    hits: List[SearchHit] = []
    for h in res[0]:
        ent = h.entity
        hits.append(
            SearchHit(
                product_id=ent.get(ID_FIELD),
                score=float(h.distance),
                product_name=ent.get(NAME_FIELD),
                catagory=ent.get(CATEGORY_FIELD),
                stock_quantity=ent.get(STOCK_FIELD),
                unit_price=ent.get(PRICE_FIELD),
                status=ent.get(STATUS_FIELD),
            )
        )

    return SearchResponseItem(
        message_id=item.message_id,
        input_text=item.input_text,
        intent=item.intent,
        topk=TOPK,
        results=hits,
    )

@app.post("/search", response_model=SearchResponse)
def search_endpoint(payload: Union[OrchestratorItem, List[OrchestratorItem]] = Body(...)):
    items = payload if isinstance(payload, list) else [payload]
    out = [_search_one(it) for it in items]
    return SearchResponse(items=out)

@app.get("/")
def root():
    return {"service": "Miley Product Search API", "endpoints": ["/healthz", "/search"]}
