# -*- coding: utf-8 -*-

import os, sys, json, unicodedata, requests, re, time, logging
from typing import List, Optional, Union, Dict, Any, Tuple
from fastapi import FastAPI, Body, HTTPException, Request
from pydantic import BaseModel, Field
import numpy as np
from pymilvus import connections, Collection, utility
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
import boto3

# ===== LOGGING CONFIG =====
# Load environment variables from .env file
load_dotenv()

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("/var/log/miley_product_search.log", encoding="utf-8")
    ],
)

logger = logging.getLogger("miley_product_search")

# ===== CLOUDWATCH METRICS CONFIG =====
AWS_REGION = os.getenv("AWS_REGION") or "ap-southeast-2"

_cloudwatch_client = boto3.client("cloudwatch", region_name=AWS_REGION)
METRIC_NAMESPACE = "Miley/VectorSearch"

# ===== CONFIG =====
MILVUS_HOST = os.getenv("MILVUS_HOST")
MILVUS_PORT = os.getenv("MILVUS_PORT")
DB_NAME     = os.getenv("MILVUS_DB")

# Milvus collection สำหรับสินค้า
CATALOG_COLLECTION_NAME = os.getenv("CATALOG_COLL")

# Milvus collection สำหรับโปรโมชัน
PROMO_COLLECTION_NAME = os.getenv("PROMOTION_COLL")

EMBED_DIM   = int(os.getenv("EMBED_DIM"))
METRIC      = os.getenv("METRIC")
TOPK        = int(os.getenv("TOPK"))

EMB_URL     = os.getenv("EMB_URL")
MODEL_ID    = os.getenv("MODEL_ID")
EMB_TIMEOUT = int(os.getenv("EMB_TIMEOUT"))

# ===== RDS CONFIG (PostgreSQL) =====
PG_HOST = os.getenv("PG_HOST")
PG_PORT = int(os.getenv("PG_PORT"))
PG_DB   = os.getenv("PG_DB")
PG_USER = os.getenv("PG_USER")
PG_PASS = os.getenv("PG_PASS")

# ===== Fields in Milvus (สินค้า) =====
ID_FIELD   = "product_id"
VEC_FIELD  = "vector"

# ===== Fields in Milvus (โปรโมชัน) =====
PROMO_ID_FIELD  = "promotion_id"
PROMO_VEC_FIELD = "vector"

# Metadata fields (from DB, not Milvus)
NAME_FIELD        = "product_name"
DESCRIPTION_FIELD = "description"
CATEGORY_FIELD    = "category"
STOCK_FIELD       = "stock_quantity"
PRICE_FIELD       = "unit_price"
STATUS_FIELD      = "status"

# ===== entity -> field mapping สำหรับ query text =====
ENTITY_TO_FIELD_FOR_PRODUCT: Dict[str, str] = {
    "product_name": "name",
    "product_category": "category",
    "brand": "brand",
    "size": "size",
    "price": "price",
}

ENTITY_TO_FIELD_FOR_PROMO: Dict[str, str] = {
    "product_name": "name",
    "product_category": "category",
    "brand": "brand",
    "promotion": "type",
    "promotion_percent_off": "type",
    "promotion_amount_off": "value",
    "promotion_buy_x_get_y": "type",
    "price": "price",
}

# ===== RDS helpers =====
def get_pg_connection():
    return psycopg2.connect(
        host=PG_HOST,
        port=PG_PORT,
        dbname=PG_DB,
        user=PG_USER,
        password=PG_PASS,
    )

def fetch_products_from_db() -> List[Dict[str, Any]]:
    """
    ดึงข้อมูล product catalog จาก RDS
    column ที่ใช้ให้ schema ใกล้เคียง JSON เดิม:
      product_id, product_name, category, stock_quantity, unit_price, status, description (optional)
    """
    sql = """
        SELECT
            product_id,
            product_name,
            category,
            stock_quantity,
            unit_price,
            status,
            description
        FROM product_catalog;
    """
    with get_pg_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            rows = cur.fetchall()
    logger.info("[RDS] Fetched %d products from DB", len(rows))
    return rows

def fetch_promotions_from_db() -> List[Dict[str, Any]]:
    """
    ดึงข้อมูล promotions จาก RDS
    column ที่ใช้ให้ schema ใกล้เคียง JSON เดิม:
      promotion_id, product_id, name, description, promo_type, value,
      buy_qty, get_qty, is_active, start_at, end_at, landing_url ฯลฯ (ตามที่มี)
    """
    sql = """
        SELECT
            promotion_id,
            product_id,
            name,
            description,
            promo_type,
            value,
            buy_qty,
            get_qty,
            is_active,
            start_at,
            end_at,
            landing_url,
            created_at
        FROM product_promotion;
    """
    with get_pg_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            rows = cur.fetchall()
    logger.info("[RDS] Fetched %d promotions from DB", len(rows))
    return rows

# ===== Load metadata from RDS (แทน JSON) =====
PRODUCT_MAP: Dict[str, Dict[str, Any]] = {}
PROMOTIONS_BY_PRODUCT: Dict[str, List[Dict[str, Any]]] = {}
PROMO_MAP: Dict[str, Dict[str, Any]] = {}

# --- Products: fatal ถ้าโหลดไม่ได้ ---
try:
    _products_raw: List[Dict[str, Any]] = fetch_products_from_db()
except Exception as e:
    logger.exception("[ERROR] Failed to load product_catalog from RDS")
    sys.exit(1)

for p in _products_raw:
    pid = str(p.get("product_id", "")).strip()
    if not pid:
        continue
    status = str(p.get("status", "")).lower()
    if status != "active":
        continue
    PRODUCT_MAP[pid] = p

logger.info("[INFO] Loaded %d active products from RDS", len(PRODUCT_MAP))

# --- Promotions: ถ้า fail ให้ warning แล้ว disable promo ---
try:
    _promos_raw: List[Dict[str, Any]] = fetch_promotions_from_db()
    active_count = 0
    for promo in _promos_raw:
        promo_id = str(promo.get("promotion_id", "")).strip()
        pid      = str(promo.get("product_id", "")).strip()
        if not promo_id or not pid:
            continue

        is_active = promo.get("is_active")
        if is_active is not None and not bool(is_active):
            continue

        PROMO_MAP[promo_id] = promo
        PROMOTIONS_BY_PRODUCT.setdefault(pid, []).append(promo)
        active_count += 1

    logger.info("[INFO] Loaded %d active promotions from RDS", active_count)
except Exception:
    PROMOTIONS_BY_PRODUCT = {}
    PROMO_MAP = {}
    logger.warning(
        "[WARN] Failed to load promotions from RDS; promotion features disabled",
        exc_info=True,
    )

def record_search_latency(latency_ms: float, intent: Optional[str], success: bool = True) -> None:
    """
    ส่ง metric SearchLatencyMs เข้า CloudWatch เพื่อเอาไปทำ Dashboard
    - Dimension: Service / Intent / Status
    """
    try:
        _cloudwatch_client.put_metric_data(
            Namespace=METRIC_NAMESPACE,
            MetricData=[
                {
                    "MetricName": "SearchLatencyMs",
                    "Dimensions": [
                        {"Name": "Service", "Value": "miley_product_search"},
                        {"Name": "Intent", "Value": (intent or "unknown")},
                        {"Name": "Status", "Value": "success" if success else "error"},
                    ],
                    "Unit": "Milliseconds",
                    "Value": float(latency_ms),
                }
            ],
        )
    except Exception:
        # ไม่ให้การส่ง metric ทำให้ request ล่ม
        logger.warning(
            "Failed to push SearchLatencyMs metric to CloudWatch",
            exc_info=True,
        )

# ===== Utils =====
def _sanitize_text(s: str) -> str:
    if not isinstance(s, str):
        s = str(s)
    s = "".join(ch for ch in s if not 0xD800 <= ord(ch) <= 0xDFFF)
    return unicodedata.normalize("NFC", s).strip()

def _post_json_utf8(url: str, obj: dict, timeout=EMB_TIMEOUT):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return requests.post(url, data=data, timeout=timeout,
                         headers={"content-type":"application/json; charset=utf-8"})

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

    # log input texts แบบสั้น ๆ ไม่เก็บ embedding
    logger.info(
        json.dumps(
            {
                "event": "embedding_request",
                "count": len(texts),
                "samples": texts[:3],
            },
            ensure_ascii=False,
        )
    )

    try:
        r = _post_json_utf8(f"{EMB_URL.rstrip('/')}/embed", {"inputs": texts, "truncate":True})
        if r.ok:
            vecs = _parse_tei_response(r.json())
            if not vecs or len(vecs[0]) != EMBED_DIM:
                raise RuntimeError(f"Bad vec shape from TEI: {len(vecs[0]) if vecs else 'NA'}")
            return _norm_ip(vecs)
        else:
            logger.warning(
                "TEI /embed returned non-OK status %s: %s",
                r.status_code,
                r.text[:500],
            )
    except Exception:
        logger.warning("TEI /embed failed, falling back to /v1/embeddings", exc_info=True)

    r2 = _post_json_utf8(
        f"{EMB_URL.rstrip('/')}/v1/embeddings",
        {"input": texts, "model": MODEL_ID},
    )
    if not r2.ok:
        try:
            err = r2.json()
        except Exception:
            err = r2.text
        logger.error(
            "OpenAI-compatible /v1/embeddings failed %s: %s",
            r2.status_code,
            str(err)[:500],
        )
        raise RuntimeError(f"/v1/embeddings failed {r2.status_code}: {err}")
    vecs = _parse_openai_embeddings(r2.json())
    if not vecs or len(vecs[0]) != EMBED_DIM:
        raise RuntimeError(f"Bad vec shape from /v1/embeddings: {len(vecs[0]) if vecs else 'NA'}")
    return _norm_ip(vecs)

def build_hints_from_all_entities(entities: List[Dict[str, Any]]) -> Tuple[str, List[str]]:
    vals: List[str] = []
    for ent in entities or []:
        v = ent.get("value") or ent.get("original_value") or ""
        v = _sanitize_text(v)
        if v:
            vals.append(v)
    hints_str = " | ".join(vals) if vals else ""
    return hints_str, vals

_token_splitter = re.compile(r"[|/\s,;()【】\[\]{}]+")

def _match_bonus(name: str, cat: str, hints: List[str], extra: Dict[str, Any] = None) -> float:
    name = (name or "").lower()
    cat  = (cat or "").lower()
    extra_text = ""
    if extra:
        try:
            extra_text = " ".join(
                str(v) for v in extra.values()
                if isinstance(v, (str, int, float))
            ).lower()
        except Exception:
            extra_text = ""
    bonus = 0.0
    for h in hints:
        for token in _token_splitter.split(h.lower()):
            token = token.strip()
            if len(token) < 2:
                continue
            if token in name:
                bonus += 1.0
            if token in cat:
                bonus += 0.5
            if token in extra_text:
                bonus += 0.5
    return min(bonus, 3.0)

def _extract_primary_tokens(entities: List["Entity"]) -> List[str]:
    toks: List[str] = []
    for e in entities or []:
        t = (e.type or "").lower()
        if t not in ("product_name", "product_category", "brand"):
            continue
        v = e.value or e.original_value or ""
        v = _sanitize_text(v).lower()
        if not v:
            continue
        for token in _token_splitter.split(v):
            token = token.strip()
            if len(token) < 2:
                continue
            toks.append(token)
    seen = set()
    out: List[str] = []
    for tok in toks:
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out

def _extract_category_tokens(entities: List["Entity"]) -> List[str]:
    """
    ใช้เฉพาะสำหรับ promotion search:
    ดึง token จาก entity type=product_category (ทั้ง value และ original_value)
    """
    toks: List[str] = []
    for e in entities or []:
        if (e.type or "").lower() != "product_category":
            continue
        values = []
        if e.value:
            values.append(e.value)
        if e.original_value and e.original_value != e.value:
            values.append(e.original_value)
        for v in values:
            v = _sanitize_text(v).lower()
            if not v:
                continue
            for token in _token_splitter.split(v):
                token = token.strip()
                if len(token) < 2:
                    continue
                toks.append(token)
    seen = set()
    out: List[str] = []
    for tok in toks:
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out

def _name_cat_matches_primary(name: str, cat: str, primary_tokens: List[str], extra: Dict[str, Any] = None) -> bool:
    if not primary_tokens:
        return True
    name_l = (name or "").lower()
    cat_l  = (cat or "").lower()
    extra_text = ""
    if extra:
        try:
            extra_text = " ".join(
                str(v) for v in extra.values()
                if isinstance(v, (str, int, float))
            ).lower()
        except Exception:
            extra_text = ""
    for tok in primary_tokens:
        if tok in name_l or tok in cat_l or tok in extra_text:
            return True
    return False

def _category_matches_tokens(cat: str, category_tokens: List[str]) -> bool:
    if not category_tokens:
        return True
    cat_l = (cat or "").lower()
    for tok in category_tokens:
        if tok in cat_l:
            return True
    return False

def _has_promotion_entity(item: "OrchestratorItem") -> bool:
    for e in item.entities or []:
        t = (e.type or "").lower()
        if t == "promotion" or t.startswith("promotion_"):
            return True
    return False

def _has_product_category_entity(item: "OrchestratorItem") -> bool:
    for e in item.entities or []:
        if (e.type or "").lower() == "product_category":
            return True
    return False

def _get_promotions_for_product(product_id: str) -> List[Dict[str, Any]]:
    return PROMOTIONS_BY_PRODUCT.get(product_id, [])

# ===== Models =====
class Entity(BaseModel):
    type: Optional[str] = None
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
    description: Optional[str] = None
    category: Optional[str] = None
    stock_quantity: Optional[int] = None
    unit_price: Optional[float] = None
    status: Optional[str] = None
    promotions: List[Dict[str, Any]] = Field(default_factory=list)

class SearchResponse(BaseModel):
    intent: str
    message_id: Optional[str] = None
    input_text: str
    user_id: Optional[str] = None
    results: List[SearchHit]

# ===== query text builders =====
def build_product_query_text(item: OrchestratorItem) -> str:
    parts: List[str] = []
    for e in item.entities or []:
        t = (e.type or "").lower()
        v = e.value or e.original_value or ""
        v = _sanitize_text(v)
        if not v:
            continue
        field = ENTITY_TO_FIELD_FOR_PRODUCT.get(t)
        if not field:
            continue
        parts.append(f"{field} {v}")

    if not parts:
        qtext = _sanitize_text(item.input_text)
        if qtext:
            parts.append(f"name {qtext}")

    return " | ".join(parts)

def build_promotion_query_text(item: OrchestratorItem) -> str:
    parts: List[str] = []
    for e in item.entities or []:
        t = (e.type or "").lower()
        v = e.value or e.original_value or ""
        v = _sanitize_text(v)
        if not v:
            continue
        field = ENTITY_TO_FIELD_FOR_PROMO.get(t)
        if not field:
            continue
        parts.append(f"{field} {v}")

    if not parts:
        qtext = _sanitize_text(item.input_text)
        if qtext:
            parts.append(f"description {qtext}")

    return " | ".join(parts)

# ===== Milvus connect =====
try:
    connections.connect("default", host=MILVUS_HOST, port=MILVUS_PORT,
                       db_name=DB_NAME, secure=False, timeout=5)
    logger.info("Connected to Milvus at %s:%s db=%s", MILVUS_HOST, MILVUS_PORT, DB_NAME)
except Exception:
    logger.exception("Failed to connect to Milvus")
    raise

try:
    logger.info("Milvus server version: %s", utility.get_server_version())
except Exception:
    logger.warning("Cannot read Milvus version (non-fatal)", exc_info=True)

if not utility.has_collection(CATALOG_COLLECTION_NAME):
    logger.error("Collection '%s' not found in Milvus", CATALOG_COLLECTION_NAME)
    raise RuntimeError(f"Collection '{CATALOG_COLLECTION_NAME}' not found.")
CATALOG_COL = Collection(CATALOG_COLLECTION_NAME)
CATALOG_COL.load()
logger.info("Catalog collection '%s' loaded", CATALOG_COLLECTION_NAME)

PROMO_COL = None
if utility.has_collection(PROMO_COLLECTION_NAME) and PROMO_MAP:
    PROMO_COL = Collection(PROMO_COLLECTION_NAME)
    PROMO_COL.load()
    logger.info("Promotion collection '%s' loaded", PROMO_COLLECTION_NAME)
else:
    logger.warning(
        "Promotion collection '%s' not found or no promo metadata; promotion vector search disabled",
        PROMO_COLLECTION_NAME,
    )

app = FastAPI(title="Miley Product Search API", version="2.6.0")

# ===== HTTP access logging middleware =====
@app.middleware("http")
async def log_http_requests(request: Request, call_next):
    start = time.perf_counter()
    response = None
    try:
        response = await call_next(request)
        return response
    finally:
        duration_ms = (time.perf_counter() - start) * 1000.0
        log_obj = {
            "event": "http_access",
            "method": request.method,
            "path": request.url.path,
            "query": str(request.query_params),
            "status_code": getattr(response, "status_code", None),
            "latency_ms": round(duration_ms, 2),
            "client_host": request.client.host if request.client else None,
        }
        logger.info(json.dumps(log_obj, ensure_ascii=False))

@app.get("/healthz")
def health():
    try:
        resp = {
            "ok": True,
            "catalog_collection": CATALOG_COLLECTION_NAME,
            "catalog_entities": int(CATALOG_COL.num_entities),
            "products_in_db": len(PRODUCT_MAP),
            "promotions_in_db": sum(len(v) for v in PROMOTIONS_BY_PRODUCT.values()),
            "promo_collection": PROMO_COLLECTION_NAME if PROMO_COL else None,
        }
        if PROMO_COL:
            resp["promo_entities"] = int(PROMO_COL.num_entities)
        return resp
    except Exception as e:
        logger.exception("Health check failed")
        return {"ok": False, "error": repr(e)}

def _milvus_search_catalog(qvec: List[float], limit: int):
    return CATALOG_COL.search(
        data=[qvec],
        anns_field=VEC_FIELD,
        param={"metric_type": METRIC, "params": {"ef": 96}},
        limit=limit,
        output_fields=[ID_FIELD],
    )

def _milvus_search_promotions(qvec: List[float], limit: int):
    if PROMO_COL is None:
        raise RuntimeError("Promotion collection not available")
    return PROMO_COL.search(
        data=[qvec],
        anns_field=PROMO_VEC_FIELD,
        param={"metric_type": METRIC, "params": {"ef": 96}},
        limit=limit,
        output_fields=[PROMO_ID_FIELD],
    )

# ===== Search flows =====
def _search_products(item: OrchestratorItem) -> SearchResponse:
    bonus_entities = [
        e for e in item.entities
        if (e.type or "").lower() in ("product_name", "product_category", "brand")
    ]

    text_for_embed = build_product_query_text(item)

    primary_tokens = _extract_primary_tokens(bonus_entities)
    _, bonus_hint_values = build_hints_from_all_entities(
        [e.model_dump() for e in bonus_entities]
    )

    qvec = embed_texts([text_for_embed])[0]

    pre_k = max(TOPK * 10, 50)
    results = _milvus_search_catalog(qvec, limit=pre_k)

    preferred: List[Tuple[float, Any]] = []
    fallback:  List[Tuple[float, Any]] = []

    for h in results[0]:
        ent = h.entity
        pid = ent.get(ID_FIELD)
        meta = PRODUCT_MAP.get(str(pid), {})

        name = meta.get(NAME_FIELD, "")
        cat  = meta.get(CATEGORY_FIELD, "")

        bonus   = _match_bonus(name, cat, bonus_hint_values, extra=meta)
        vec_sim = float(h.distance)
        final   = vec_sim + 0.2 * bonus

        matches_primary = _name_cat_matches_primary(name, cat, primary_tokens, extra=meta)

        if matches_primary:
            preferred.append((final, h))
        else:
            fallback.append((final, h))

    preferred.sort(key=lambda x: x[0], reverse=True)
    fallback.sort(key=lambda x: x[0], reverse=True)

    merged: List[Tuple[float, Any]] = []
    merged.extend(preferred)
    if len(merged) < TOPK:
        merged.extend(fallback)

    top_hits = [h for _, h in merged[:TOPK]]

    hits: List[SearchHit] = []
    for h in top_hits:
        ent  = h.entity
        pid  = str(ent.get(ID_FIELD))
        meta = PRODUCT_MAP.get(pid, {})

        promotions = _get_promotions_for_product(pid)

        hits.append(
            SearchHit(
                product_id=pid,
                score=float(h.distance),
                product_name=meta.get(NAME_FIELD),
                description=meta.get(DESCRIPTION_FIELD),
                category=meta.get(CATEGORY_FIELD),
                stock_quantity=meta.get(STOCK_FIELD),
                unit_price=meta.get(PRICE_FIELD),
                status=meta.get(STATUS_FIELD),
                promotions=promotions,
            )
        )

    return SearchResponse(
        intent=item.intent,
        message_id=item.message_id,
        input_text=item.input_text,
        user_id=item.user_id,
        results=hits,
    )

def _search_promotions_flow(item: OrchestratorItem) -> SearchResponse:
    if PROMO_COL is None:
        raise HTTPException(status_code=500, detail="Promotion search collection not available")

    all_entities = item.entities or []
    bonus_entities = [
        e for e in all_entities
        if (e.type or "").lower() in ("product_name", "product_category", "brand")
    ]
    category_entities = [e for e in all_entities if (e.type or "").lower() == "product_category"]

    has_category_entity = bool(category_entities)
    category_tokens = _extract_category_tokens(category_entities)

    text_for_embed = build_promotion_query_text(item)

    primary_tokens = _extract_primary_tokens(bonus_entities)
    _, bonus_hint_values = build_hints_from_all_entities(
        [e.model_dump() for e in bonus_entities]
    )

    qvec = embed_texts([text_for_embed])[0]

    pre_k = max(TOPK * 10, 50)
    results = _milvus_search_promotions(qvec, limit=pre_k)

    per_product: Dict[str, Dict[str, Any]] = {}

    for h in results[0]:
        ent = h.entity
        promo_id = str(ent.get(PROMO_ID_FIELD))
        promo_meta = PROMO_MAP.get(promo_id)
        if not promo_meta:
            continue

        pid = str(promo_meta.get("product_id", "")).strip()
        if not pid:
            continue

        product_meta = PRODUCT_MAP.get(pid)
        if not product_meta:
            continue

        vec_sim = float(h.distance)

        if pid not in per_product:
            per_product[pid] = {
                "best_score": vec_sim,
                "product_meta": product_meta,
                "promotions": [promo_meta],
            }
        else:
            if vec_sim > per_product[pid]["best_score"]:
                per_product[pid]["best_score"] = vec_sim
            per_product[pid]["promotions"].append(promo_meta)

    preferred: List[Tuple[float, str, Dict[str, Any]]] = []
    fallback:  List[Tuple[float, str, Dict[str, Any]]] = []

    for pid, info in per_product.items():
        product_meta = info["product_meta"]
        name = product_meta.get(NAME_FIELD, "")
        cat  = product_meta.get(CATEGORY_FIELD, "")

        base_score = info["best_score"]
        bonus = _match_bonus(name, cat, bonus_hint_values, extra=product_meta)
        final = base_score + 0.2 * bonus

        if has_category_entity and category_tokens:
            matches = _category_matches_tokens(cat, category_tokens)
        else:
            matches = _name_cat_matches_primary(name, cat, primary_tokens, extra=product_meta)

        if matches:
            preferred.append((final, pid, info))
        else:
            fallback.append((final, pid, info))

    preferred.sort(key=lambda x: x[0], reverse=True)
    fallback.sort(key=lambda x: x[0], reverse=True)

    merged: List[Tuple[float, str, Dict[str, Any]]] = []
    merged.extend(preferred)

    if len(merged) < TOPK:
        if not has_category_entity or not category_tokens:
            merged.extend(fallback)
        else:
            existing_pids = {pid for _, pid, _ in merged}
            for pid, promos in PROMOTIONS_BY_PRODUCT.items():
                if len(merged) >= TOPK:
                    break
                if pid in existing_pids:
                    continue
                product_meta = PRODUCT_MAP.get(pid)
                if not product_meta:
                    continue
                cat = product_meta.get(CATEGORY_FIELD, "")
                if not _category_matches_tokens(cat, category_tokens):
                    continue
                merged.append(
                    (
                        0.0,
                        pid,
                        {
                            "best_score": 0.0,
                            "product_meta": product_meta,
                            "promotions": promos,
                        },
                    )
                )

            if len(merged) < TOPK:
                merged.extend(fallback)

    merged = merged[:TOPK]

    hits: List[SearchHit] = []
    for final_score, pid, info in merged:
        product_meta = info["product_meta"]
        promotions   = info["promotions"]

        hits.append(
            SearchHit(
                product_id=pid,
                score=final_score,
                product_name=product_meta.get(NAME_FIELD),
                description=product_meta.get(DESCRIPTION_FIELD),
                category=product_meta.get(CATEGORY_FIELD),
                stock_quantity=product_meta.get(STOCK_FIELD),
                unit_price=product_meta.get(PRICE_FIELD),
                status=product_meta.get(STATUS_FIELD),
                promotions=promotions,
            )
        )

    return SearchResponse(
        intent=item.intent,
        message_id=item.message_id,
        input_text=item.input_text,
        user_id=item.user_id,
        results=hits,
    )

def _search_dispatch(item: OrchestratorItem) -> SearchResponse:
    # ถ้าเป็น smalltalk หรือ unknown -> ไม่ต้องค้นหาอะไร คืน results ว่าง ๆ
    intent_lower = (item.intent or "").lower()
    if intent_lower in ("smalltalk", "unknown"):
        return SearchResponse(
            intent=item.intent,
            message_id=item.message_id,
            input_text=item.input_text,
            user_id=item.user_id,
            results=[],
        )

    if _has_promotion_entity(item):
        return _search_promotions_flow(item)
    else:
        return _search_products(item)

@app.post("/search", response_model=SearchResponse)
def search_endpoint(payload: OrchestratorItem = Body(...)):
    start = time.perf_counter()
    success = False
    try:
        resp = _search_dispatch(payload)
        success = True
    except Exception as e:
        duration_ms = (time.perf_counter() - start) * 1000.0

        # ส่ง metric ฝั่ง error ด้วย
        record_search_latency(duration_ms, payload.intent, success=False)

        log_obj = {
            "event": "search_error",
            "intent": payload.intent,
            "user_id": payload.user_id,
            "message_id": payload.message_id,
            "input_text": payload.input_text,
            "latency_ms": round(duration_ms, 2),
            "error": repr(e),
        }
        logger.exception(json.dumps(log_obj, ensure_ascii=False))
        raise

    # success case
    duration_ms = (time.perf_counter() - start) * 1000.0

    # ส่ง metric ฝั่ง success
    record_search_latency(duration_ms, payload.intent, success=True)

    try:
        product_ids = [str(hit.product_id) for hit in resp.results]
    except Exception:
        product_ids = []

    log_obj = {
        "event": "search",
        "intent": payload.intent,
        "user_id": payload.user_id,
        "message_id": payload.message_id,
        "input_text": payload.input_text,
        "latency_ms": round(duration_ms, 2),
        "result_count": len(resp.results),
        "product_ids": product_ids,
    }
    logger.info(json.dumps(log_obj, ensure_ascii=False))

    return resp

@app.get("/")
def root():
    return {
        "service": "Miley Product Search API",
        "catalog_collection": CATALOG_COLLECTION_NAME,
        "promo_collection": PROMO_COLLECTION_NAME if PROMO_COL else None,
        "endpoints": ["/healthz", "/search"],
    }
