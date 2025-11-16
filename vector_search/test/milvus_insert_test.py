# -*- coding: utf-8 -*-

import os, json, hashlib, requests, time
from typing import List, Dict, Any, Optional
import numpy as np
from pymilvus import connections, FieldSchema, CollectionSchema, DataType, Collection, utility
import sys

# Set the standard output encoding to UTF-8
sys.stdout.reconfigure(encoding='utf-8')

# ---------- CONFIG ----------
MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")
DB_NAME     = os.getenv("MILVUS_DB", "default")

CATALOG_COLL      = os.getenv("CATALOG_COLL", "product_catalog")
PROMOTION_COLL    = os.getenv("PROMOTION_COLL", "product_promotion")
INDEX_NAME        = os.getenv("INDEX_NAME", "hnsw_ip")

DIM    = int(os.getenv("EMBED_DIM", "384"))
METRIC = os.getenv("METRIC", "IP").upper()  # "IP" (dot product)

# OpenAI-compatible / TEI endpoint
EMB_URL  = os.getenv("EMB_URL", "http://localhost:8080")
EMB_MODEL= os.getenv("MODEL_ID", "intfloat/multilingual-e5-small")

BATCH = int(os.getenv("BATCH", "128"))

# Input files in the same directory as this script
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCT_CATALOG_JSON   = os.path.join(BASE_DIR, "product_catalog.json")
PRODUCT_PROMOTION_JSON = os.path.join(BASE_DIR, "product_promotion.json")
# ----------------------------

def normalize_rows(x: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(x, axis=1, keepdims=True) + 1e-12
    return x / norms

def _hash_seed(s: str) -> int:
    return int(hashlib.sha256(s.encode("utf-8")).hexdigest()[:16], 16) & 0xFFFFFFFF

def fallback_embed(texts: List[str], dim: int = DIM) -> np.ndarray:
    """Deterministic fallback embeddings (for demo or when EMB_URL is unavailable)."""
    vecs = np.empty((len(texts), dim), dtype="float32")
    for i, t in enumerate(texts):
        rng = np.random.default_rng(_hash_seed(t))
        vecs[i] = rng.normal(size=(dim,)).astype("float32")
    return vecs

def embed_texts(texts: List[str]) -> np.ndarray:
    """
    Try /v1/embeddings (OpenAI-compatible). On any failure, use deterministic fallback.
    """
    try:
        url = EMB_URL.rstrip("/") + "/v1/embeddings"
        headers = {"Content-Type": "application/json"}
        vecs: List[np.ndarray] = []
        chunk_size = 5  # small chunks to avoid payload too large issues
        for i in range(0, len(texts), chunk_size):
            chunk = texts[i:i+chunk_size]
            payload = {"model": EMB_MODEL, "input": chunk}
            retries = 3
            last_err: Optional[Exception] = None
            for attempt in range(retries):
                try:
                    r = requests.post(url, headers=headers, data=json.dumps(payload), timeout=300)
                    r.raise_for_status()
                    data = r.json()
                    embs = [np.array(item["embedding"], dtype="float32") for item in data["data"]]
                    vecs.append(np.vstack(embs))
                    last_err = None
                    break
                except Exception as e:
                    last_err = e
                    if attempt < retries - 1:
                        backoff = 2 ** attempt
                        print(f"[WARN] Embed retry {attempt+1}/{retries} in {backoff}s: {repr(e)}")
                        time.sleep(backoff)
            if last_err is not None:
                raise last_err
        out = np.vstack(vecs)
    except Exception as e:
        print("[WARN] Embedding API failed, using fallback. Err:", repr(e))
        out = fallback_embed(texts, DIM)

    if METRIC == "IP":
        out = normalize_rows(out)
    return out.astype("float32")

# ---------- Connect ----------
connections.connect(
    alias="default",
    host=MILVUS_HOST,
    port=MILVUS_PORT,
    db_name=DB_NAME,
    secure=False,
    timeout=10
)
print("Server version:", utility.get_server_version())

# ---------- Schemas ----------
# product_catalog: keep only product_id (PK) + vector
catalog_product_id = FieldSchema(
    name="product_id", dtype=DataType.VARCHAR,
    is_primary=True, auto_id=False, max_length=64
)
catalog_vector = FieldSchema(
    name="vector", dtype=DataType.FLOAT_VECTOR, dim=DIM
)
catalog_schema = CollectionSchema(
    fields=[catalog_product_id, catalog_vector],
    description="Embeddings for active products; text = name, category, unit_price, description"
)

# product_promotion: keep promotion_id (PK), product_id (non-PK), vector
promo_promotion_id = FieldSchema(
    name="promotion_id", dtype=DataType.VARCHAR,
    is_primary=True, auto_id=False, max_length=64
)
promo_product_id = FieldSchema(
    name="product_id", dtype=DataType.VARCHAR,
    is_primary=False, auto_id=False, max_length=64
)
promo_vector = FieldSchema(
    name="vector", dtype=DataType.FLOAT_VECTOR, dim=DIM
)
promo_schema = CollectionSchema(
    fields=[promo_promotion_id, promo_product_id, promo_vector],
    description="Embeddings for active promotions; text = name, description, promo_type, value, buy_qty, get_qty"
)

def recreate_collection(name: str, schema: CollectionSchema):
    if utility.has_collection(name):
        print(f"[INFO] Dropping existing collection '{name}'...")
        utility.drop_collection(name)
    coll = Collection(name=name, schema=schema)
    print(f"[OK] Created collection '{name}'")
    index_params = {
        "index_type": "HNSW",
        "metric_type": METRIC,
        "params": {"M": 16, "efConstruction": 200}
    }
    coll.create_index(field_name="vector", index_name=INDEX_NAME, index_params=index_params)
    print(f"[OK] Created index '{INDEX_NAME}' on '{name}'")
    return coll

catalog_coll  = recreate_collection(CATALOG_COLL, catalog_schema)
promotion_coll= recreate_collection(PROMOTION_COLL, promo_schema)

# ---------- Load JSON ----------
def load_json(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

products   = load_json(PRODUCT_CATALOG_JSON)
promotions = load_json(PRODUCT_PROMOTION_JSON)

# ---------- Prepare & Insert ----------
def stringify(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        # keep numeric but as text for embedding context
        return f"{val}"
    return str(val)

def build_product_text(p: Dict[str, Any]) -> str:
    # embed: product_name, category, unit_price, description
    parts = [
        f"name {stringify(p.get('product_name'))}",
        f"category {stringify(p.get('category'))}",
        f"price {stringify(p.get('unit_price'))}",
        f"description {stringify(p.get('description'))}",
    ]
    return " | ".join([s for s in parts if s])

def build_promotion_text(pr: Dict[str, Any]) -> str:
    # embed: name, description, promo_type, value, buy_qty, get_qty
    parts = [
        f"name {stringify(pr.get('name'))}",
        f"description {stringify(pr.get('description'))}",
        f"type {stringify(pr.get('promo_type'))}",
        f"value {stringify(pr.get('value'))}",
        f"buy {stringify(pr.get('buy_qty'))}",
        f"get {stringify(pr.get('get_qty'))}",
    ]
    return " | ".join([s for s in parts if s])

def insert_products(records: List[Dict[str, Any]], batch: int = BATCH):
    # filter active status only
    active = [p for p in records if str(p.get("status", "")).lower() == "active"]
    if not active:
        print("[INFO] No active products to insert.")
        return

    total = 0
    for i in range(0, len(active), batch):
        chunk = active[i:i+batch]
        ids   = [str(p["product_id"]) for p in chunk]
        texts = [build_product_text(p) for p in chunk]
        vecs  = embed_texts(texts)
        # order must match schema fields
        catalog_coll.insert([ids, vecs])
        total += len(chunk)
        print(f"[CATALOG] Inserted {len(chunk)} (total {total})")
    catalog_coll.flush()
    print(f"[CATALOG] Done. Total inserted: {total}")

def insert_promotions(records: List[Dict[str, Any]], batch: int = BATCH):
    # filter is_active == true only
    active = [r for r in records if bool(r.get("is_active", False)) is True]
    if not active:
        print("[INFO] No active promotions to insert.")
        return

    total = 0
    for i in range(0, len(active), batch):
        chunk = active[i:i+batch]
        promo_ids = [str(r["promotion_id"]) for r in chunk]
        prod_ids  = [str(r.get("product_id", "")) for r in chunk]
        texts     = [build_promotion_text(r) for r in chunk]
        vecs      = embed_texts(texts)
        promotion_coll.insert([promo_ids, prod_ids, vecs])
        total += len(chunk)
        print(f"[PROMO] Inserted {len(chunk)} (total {total})")
    promotion_coll.flush()
    print(f"[PROMO] Done. Total inserted: {total}")

insert_products(products)
insert_promotions(promotions)

print("All set. Two collections are ready with active items only.")

# ---------- Simple search helpers (one collection at a time) ----------
def search_catalog(query: str, topk: int = 5):
    catalog_coll.load()
    qvec = embed_texts([query])
    search_params = {"metric_type": METRIC, "params": {"ef": 64}}
    res = catalog_coll.search(
        data=qvec,
        anns_field="vector",
        param=search_params,
        limit=topk,
        output_fields=["product_id"]
    )
    print(f"\n[SEARCH CATALOG] {query}")
    for hits in res:
        for h in hits:
            pid = h.entity.get("product_id")
            print(f"product_id={pid} | score={h.distance:.4f}")

def search_promotions(query: str, topk: int = 5):
    promotion_coll.load()
    qvec = embed_texts([query])
    search_params = {"metric_type": METRIC, "params": {"ef": 64}}
    res = promotion_coll.search(
        data=qvec,
        anns_field="vector",
        param=search_params,
        limit=topk,
        output_fields=["promotion_id", "product_id"]
    )
    print(f"\n[SEARCH PROMO] {query}")
    for hits in res:
        for h in hits:
            prid = h.entity.get("promotion_id")
            pid  = h.entity.get("product_id")
            print(f"promotion_id={prid} | product_id={pid} | score={h.distance:.4f}")

# Example:
search_catalog("ชาเขียว 500 มล.")
search_promotions("ซื้อ 2 แถม 1 เลย์ โนริ")
