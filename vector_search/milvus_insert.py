# -*- coding: utf-8 -*-

import os, json, hashlib, requests, time, sys
from typing import List, Dict, Any, Optional
import numpy as np
from pymilvus import connections, FieldSchema, CollectionSchema, DataType, Collection, utility
import psycopg2
from psycopg2.extras import RealDictCursor

# ให้ print ภาษาไทยได้สบาย
sys.stdout.reconfigure(encoding='utf-8')

# ---------- MILVUS CONFIG ----------
MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")
DB_NAME     = os.getenv("MILVUS_DB", "default")

CATALOG_COLL      = os.getenv("CATALOG_COLL", "product_catalog")
PROMOTION_COLL    = os.getenv("PROMOTION_COLL", "product_promotion")
INDEX_NAME        = os.getenv("INDEX_NAME", "hnsw_ip")

DIM    = int(os.getenv("EMBED_DIM", "384"))
METRIC = os.getenv("METRIC", "IP").upper()  # "IP" (dot product)

# ---------- EMBEDDING CONFIG ----------
EMB_URL   = os.getenv("EMB_URL", "http://localhost:8080")
EMB_MODEL = os.getenv("MODEL_ID", "intfloat/multilingual-e5-small")
BATCH     = int(os.getenv("BATCH", "128"))

# ---------- RDS CONFIG (POSTGRES) ----------
PG_HOST = os.getenv("PG_HOST", "miley-primary-database.cpmeykwcu28o.ap-southeast-2.rds.amazonaws.com")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_DB   = os.getenv("PG_DB", "main")
PG_USER = os.getenv("PG_USER", "somchai")
PG_PASS = os.getenv("PG_PASS", "9dxspFePPHPeI=%t")

# ---------- EMBED HELPER ----------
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

# ---------- MILVUS CONNECT ----------
connections.connect(
    alias="default",
    host=MILVUS_HOST,
    port=MILVUS_PORT,
    db_name=DB_NAME,
    secure=False,
    timeout=10
)
print("Server version:", utility.get_server_version())

# ---------- SCHEMAS ----------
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

catalog_coll   = recreate_collection(CATALOG_COLL, catalog_schema)
promotion_coll = recreate_collection(PROMOTION_COLL, promo_schema)

# ---------- RDS FETCH ----------
def get_pg_connection():
    conn = psycopg2.connect(
        host=PG_HOST,
        port=PG_PORT,
        dbname=PG_DB,
        user=PG_USER,
        password=PG_PASS
    )
    return conn

def fetch_products(conn) -> List[Dict[str, Any]]:
    """
    ดึงข้อมูล product_catalog จาก RDS
    โครงสร้าง column ให้เหมือนที่เคยใช้ใน JSON:
    product_id, product_name, category, unit_price, status, description
    """
    sql = """
        SELECT
            product_id,
            product_name,
            category,
            unit_price,
            status,
            description
        FROM product_catalog;
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    print(f"[RDS] Fetched {len(rows)} products")
    return rows

def fetch_promotions(conn) -> List[Dict[str, Any]]:
    """
    ดึงข้อมูล promotions จาก RDS
    ให้ column เหมือนใน JSON:
    promotion_id, product_id, name, description,
    promo_type, value, buy_qty, get_qty, is_active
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
            is_active
        FROM product_promotion;
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    print(f"[RDS] Fetched {len(rows)} promotions")
    return rows

# ---------- BUILD TEXT ----------
def stringify(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        return f"{val}"
    return str(val)

def build_product_text(p: Dict[str, Any]) -> str:
    parts = [
        f"name {stringify(p.get('product_name'))}",
        f"category {stringify(p.get('category'))}",
        f"price {stringify(p.get('unit_price'))}",
        f"description {stringify(p.get('description'))}",
    ]
    return " | ".join([s for s in parts if s])

def build_promotion_text(pr: Dict[str, Any]) -> str:
    parts = [
        f"name {stringify(pr.get('name'))}",
        f"description {stringify(pr.get('description'))}",
        f"type {stringify(pr.get('promo_type'))}",
        f"value {stringify(pr.get('value'))}",
        f"buy {stringify(pr.get('buy_qty'))}",
        f"get {stringify(pr.get('get_qty'))}",
    ]
    return " | ".join([s for s in parts if s])

# ---------- INSERT ----------
def insert_products(records: List[Dict[str, Any]], batch: int = BATCH):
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
        catalog_coll.insert([ids, vecs])
        total += len(chunk)
        print(f"[CATALOG] Inserted {len(chunk)} (total {total})")
    catalog_coll.flush()
    print(f"[CATALOG] Done. Total inserted: {total}")

def insert_promotions(records: List[Dict[str, Any]], batch: int = BATCH):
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

# ---------- MAIN ----------
def main():
    print("[START] Daily RDS → Milvus ingestion")
    conn = get_pg_connection()
    try:
        products   = fetch_products(conn)
        promotions = fetch_promotions(conn)

        insert_products(products)
        insert_promotions(promotions)

        print("[DONE] All set. Two collections are ready with active items only.")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
