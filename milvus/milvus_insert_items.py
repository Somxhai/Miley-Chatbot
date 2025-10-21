#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import json
import time
import math
import unicodedata
import requests
import logging
from typing import List, Dict, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, Result

from pymilvus import (
    connections, FieldSchema, CollectionSchema,
    DataType, Collection, utility
)

# ========= Config (via ENV) =========
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    # Examples:
    # "postgresql+psycopg2://user:pass@<endpoint>:5432/mydb"
    # "mysql+pymysql://user:pass@<endpoint>:3306/mydb"
    "postgresql+psycopg2://user:pass@<endpoint>:5432/mydb"
)
MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")

EMB_URL  = os.getenv("EMB_URL", "http://localhost:8080")
MODEL_ID = os.getenv("MODEL_ID", "intfloat/multilingual-e5-small")
EMBED_DIM = int(os.getenv("EMBED_DIM", "384"))

COLLECTION_NAME = os.getenv("COLLECTION_NAME", "products")
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "500"))  # ปรับตามขนาดงาน/หน่วยความจำ

INDEX_TYPE = os.getenv("INDEX_TYPE", "HNSW")      # หรือ IVF_FLAT
METRIC_TYPE = os.getenv("METRIC_TYPE", "COSINE")  # COSINE / IP / L2

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")


# ========= Helpers =========
def _sanitize_text(s: str) -> str:
    # remove surrogate code points (U+D800–U+DFFF), then NFC normalize
    s = "".join(ch for ch in s if not 0xD800 <= ord(ch) <= 0xDFFF)
    return unicodedata.normalize("NFC", s)


def _post_json_utf8(url: str, obj: dict, timeout=120):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return requests.post(
        url, data=data, timeout=timeout,
        headers={"content-type": "application/json; charset=utf-8"}
    )


def _parse_tei_response(data):
    # TEI /embed may return:
    #  A) {"embeddings":[...]}
    #  B) [[...], ...]
    if isinstance(data, dict) and "embeddings" in data:
        return data["embeddings"]
    if isinstance(data, list) and data and isinstance(data[0], list):
        return data
    raise RuntimeError(f"Unexpected TEI response: {data}")


def _parse_openai_embeddings(data):
    # OpenAI-compatible: { "data": [ {"embedding":[...]} , ...] }
    if not isinstance(data, dict) or "data" not in data:
        raise RuntimeError(f"Unexpected OpenAI-compatible response: {data}")
    return [item["embedding"] for item in data["data"]]


def embed_texts(texts: List[str], retries=2, backoff=2.0) -> List[List[float]]:
    texts = [_sanitize_text(t) for t in texts]

    # 1) Try TEI /embed
    for attempt in range(retries + 1):
        r = _post_json_utf8(f"{EMB_URL}/embed", {"inputs": texts, "truncate": "END"})
        if r.ok:
            vecs = _parse_tei_response(r.json())
            if not vecs or len(vecs[0]) != EMBED_DIM:
                raise RuntimeError(f"Bad vec shape from TEI: {len(vecs[0]) if vecs else 'NA'}")
            return vecs
        else:
            logging.warning("TEI /embed attempt %d failed %s: %s",
                            attempt + 1, r.status_code, r.text)
            time.sleep(backoff ** attempt)

    # 2) Fallback: OpenAI-compatible
    r2 = _post_json_utf8(
        f"{EMB_URL}/v1/embeddings",
        {"input": texts, "model": MODEL_ID}
    )
    if not r2.ok:
        try:
            err = r2.json()
        except Exception:
            err = r2.text
        raise RuntimeError(f"OpenAI-compatible /v1/embeddings failed {r2.status_code}: {err}")

    vecs = _parse_openai_embeddings(r2.json())
    if not vecs or len(vecs[0]) != EMBED_DIM:
        raise RuntimeError(f"Bad vec shape from OpenAI-compatible: {len(vecs[0]) if vecs else 'NA'}")
    return vecs


def build_embed_text(row: Dict) -> str:
    """
    รวม field ที่ต้องการฝังเวคเตอร์ (name, description, category)
    """
    name = row.get("name") or ""
    desc = row.get("description") or ""
    cat = row.get("category") or ""
    # ใช้ prompt pattern ของ e5 (passage:) เพื่อคุณภาพที่สม่ำเสมอ
    return _sanitize_text(
        f"passage: {name}. {desc}. Category: {cat}."
    )


# ========= RDS (SQLAlchemy) =========
def get_engine() -> Engine:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=1800,
    )
    return engine


def count_products(engine: Engine) -> int:
    # ปรับชื่อ table/column ให้ตรงกับของจริง
    sql = text("""
        SELECT COUNT(*) AS c
        FROM products
        WHERE COALESCE(active, TRUE) = TRUE
    """)
    with engine.connect() as conn:
        r: Result = conn.execute(sql)
        return int(r.scalar_one())


def fetch_products_batch(engine: Engine, offset: int, limit: int) -> List[Dict]:
    sql = text("""
        SELECT id, name, description, category
        FROM products
        WHERE COALESCE(active, TRUE) = TRUE
        ORDER BY id
        LIMIT :limit OFFSET :offset
    """)
    with engine.connect() as conn:
        rows = conn.execute(sql, {"limit": limit, "offset": offset}).mappings().all()
        return [dict(row) for row in rows]


# ========= Milvus =========
def ensure_collection() -> Collection:
    # Connect
    connections.connect("default", host=MILVUS_HOST, port=MILVUS_PORT)

    # Drop/create ได้ตามต้องการ; ที่นี่จะ "create-if-not-exists"
    if utility.has_collection(COLLECTION_NAME):
        col = Collection(COLLECTION_NAME)
        logging.info("Milvus: collection '%s' already exists", COLLECTION_NAME)
    else:
        fields = [
            FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=False),
            FieldSchema(name="name", dtype=DataType.VARCHAR, max_length=200),
            FieldSchema(name="description", dtype=DataType.VARCHAR, max_length=2000),
            FieldSchema(name="category", dtype=DataType.VARCHAR, max_length=100),
            FieldSchema(name="vec", dtype=DataType.FLOAT_VECTOR, dim=EMBED_DIM),
        ]
        schema = CollectionSchema(fields, description="Product collection")
        col = Collection(COLLECTION_NAME, schema=schema)
        logging.info("Milvus: collection '%s' created", COLLECTION_NAME)

        # Create index
        if INDEX_TYPE.upper() == "HNSW":
            index_params = {"index_type": "HNSW", "metric_type": METRIC_TYPE, "params": {"M": 16, "efConstruction": 200}}
        elif INDEX_TYPE.upper() == "IVF_FLAT":
            index_params = {"index_type": "IVF_FLAT", "metric_type": METRIC_TYPE, "params": {"nlist": 128}}
        else:
            # default fallback
            index_params = {"index_type": INDEX_TYPE, "metric_type": METRIC_TYPE, "params": {}}

        col.create_index("vec", index_params)
        logging.info("Milvus: index created (%s/%s)", INDEX_TYPE, METRIC_TYPE)

    col.load()
    return col


def upsert_batch(col: Collection, rows: List[Dict], embeddings: List[List[float]]):
    """
    Milvus ไม่มี upsert ตรงๆ: ทำแบบ delete-by-id ก่อน แล้ว insert
    """
    if not rows:
        return

    ids = [int(r["id"]) for r in rows]  # สมมติ id ใน RDS เป็น integer/bigint
    # delete current
    id_list = ",".join(map(str, ids))
    expr = f"id in [{id_list}]"
    col.delete(expr)
    # insert
    insert_data = [
        ids,
        [r.get("name", "") for r in rows],
        [r.get("description", "") for r in rows],
        [r.get("category", "") for r in rows],
        embeddings,
    ]
    col.insert(insert_data)
    col.flush()


# ========= Main job =========
def main():
    logging.info("DB: %s", DATABASE_URL)
    logging.info("Milvus: %s:%s", MILVUS_HOST, MILVUS_PORT)
    logging.info("Embeddings: %s (%s)", EMB_URL, MODEL_ID)

    engine = get_engine()
    col = ensure_collection()

    total = count_products(engine)
    logging.info("Total active products: %d", total)
    if total == 0:
        logging.info("No data; exit.")
        return

    num_batches = math.ceil(total / BATCH_SIZE)

    processed = 0
    for b in range(num_batches):
        offset = b * BATCH_SIZE
        rows = fetch_products_batch(engine, offset, BATCH_SIZE)
        if not rows:
            break

        # Build texts for embedding
        texts = [build_embed_text(r) for r in rows]
        vecs = embed_texts(texts)

        # Upsert to Milvus
        upsert_batch(col, rows, vecs)

        processed += len(rows)
        logging.info("Batch %d/%d done (processed=%d)", b + 1, num_batches, processed)

    logging.info("DONE. Inserted/updated %d products into Milvus.", processed)


if __name__ == "__main__":
    main()

# .env
# DATABASE_URL=postgresql+psycopg2://user:pass@<endpoint>:5432/mydb
# MILVUS_HOST=<milvus-host>
# MILVUS_PORT=19530
# EMB_URL=http://<tei-endpoint>:8080
# MODEL_ID=intfloat/multilingual-e5-small
# BATCH_SIZE=500
# INDEX_TYPE=HNSW
# METRIC_TYPE=COSINE
