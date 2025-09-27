import os
import json
import unicodedata
import requests
from pymilvus import (
    connections, FieldSchema, CollectionSchema,
    DataType, Collection, utility
)

# -------- Config --------
MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")
EMB_URL     = os.getenv("EMB_URL", "http://localhost:8080")
MODEL_ID    = os.getenv("MODEL_ID", "intfloat/multilingual-e5-small")

print(f"[INFO] Using Milvus at {MILVUS_HOST}:{MILVUS_PORT}")
print(f"[INFO] Using Embeddings at {EMB_URL}")
print(f"[INFO] Model: {MODEL_ID}")

COLLECTION_NAME = "products"
EMBED_DIM = 384

# ---------- Helpers (Unicode-safe + parsers) ----------
def _sanitize_text(s: str) -> str:
    # remove any surrogate code points (U+D800–U+DFFF), then NFC normalize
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

def embed_texts(texts):
    texts = [_sanitize_text(t) for t in texts]

    # 1) Try TEI /embed (UTF-8 body)
    r = _post_json_utf8(f"{EMB_URL}/embed", {"inputs": texts, "truncate": "END"})
    if r.ok:
        vecs = _parse_tei_response(r.json())
        if not vecs or len(vecs[0]) != EMBED_DIM:
            raise RuntimeError(f"Bad vec shape from TEI: {len(vecs[0]) if vecs else 'NA'}")
        return vecs
    else:
        try:
            err = r.json()
        except Exception:
            err = r.text
        print(f"[WARN] TEI /embed returned {r.status_code}: {err}")

    # 2) Fallback: OpenAI-compatible /v1/embeddings (UTF-8 body)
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

# 1) Connect
connections.connect("default", host=MILVUS_HOST, port=MILVUS_PORT)

# 2) Recreate collection (drop + create)
if utility.has_collection(COLLECTION_NAME):
    utility.drop_collection(COLLECTION_NAME)

fields = [
    FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=False),
    FieldSchema(name="name", dtype=DataType.VARCHAR, max_length=200),
    FieldSchema(name="description", dtype=DataType.VARCHAR, max_length=1000),
    FieldSchema(name="category", dtype=DataType.VARCHAR, max_length=100),
    FieldSchema(name="vec", dtype=DataType.FLOAT_VECTOR, dim=EMBED_DIM),
]
schema = CollectionSchema(fields, description="Product collection")
col = Collection(COLLECTION_NAME, schema=schema)

# 3) Index
index_params = {"index_type": "IVF_FLAT", "metric_type": "COSINE", "params": {"nlist": 128}}
col.create_index("vec", index_params)
col.load()

# 4) Sample data
products = [
    {"id": 1, "name": "Wireless Mouse", "description": "Compact wireless mouse with ergonomic design", "category": "Electronics"},
    {"id": 2, "name": "Mechanical Keyboard", "description": "RGB backlit keyboard with blue switches", "category": "Electronics"},
    {"id": 3, "name": "Running Shoes", "description": "Lightweight shoes designed for long distance running", "category": "Sports"},
    {"id": 4, "name": "Smartphone Case", "description": "Slim protective case made from durable TPU", "category": "Accessories"},
    {"id": 5, "name": "Noise Cancelling Headphones", "description": "Over-ear headphones with active noise cancellation", "category": "Electronics"},
    {"id": 6, "name": "Coffee Maker", "description": "Automatic drip coffee maker with timer", "category": "Home Appliances"},
    {"id": 7, "name": "Water Bottle", "description": "Insulated stainless steel bottle keeps drinks cold 24h", "category": "Sports"},
    {"id": 8, "name": "Backpack", "description": "Durable travel backpack with multiple compartments", "category": "Fashion"},
    {"id": 9, "name": "LED Desk Lamp", "description": "Adjustable LED lamp with touch control and USB charging", "category": "Home Appliances"},
    {"id": 10,"name": "Fitness Tracker", "description": "Smart wristband tracks steps, heart rate, and sleep", "category": "Sports"},
]

texts = [f"passage: {p['name']}. {p['description']}. Category: {p['category']}" for p in products]
embeddings = embed_texts(texts)

insert_data = [
    [p["id"] for p in products],
    [p["name"] for p in products],
    [p["description"] for p in products],
    [p["category"] for p in products],
    embeddings,
]
col.insert(insert_data)
col.flush()
print(f"[INFO] Inserted {len(products)} products.")

# 5) Interactive search
while True:
    try:
        query_text = input("\nType your search (or 'exit' to quit): ").strip()
    except EOFError:
        break
    if not query_text or query_text.lower() == "exit":
        break

    qvec = embed_texts([f"query: {query_text}"])[0]
    res = col.search(
        [qvec],
        anns_field="vec",
        param={"metric_type": "COSINE", "params": {"nprobe": 10}},
        limit=5,
        output_fields=["id", "name", "description", "category"],
    )

    print(f"[INFO] Results for: {query_text}")
    for hit in res[0]:
        print(f"- id={hit.entity.get('id')}, "
              f"name={hit.entity.get('name')}, "
              f"category={hit.entity.get('category')}, "
              f"score={hit.distance:.3f}")


# # Optional but recommended for Thai input in this session:
# chcp 65001 | Out-Null

# docker run --rm -it `
#   --network milvus `
#   -e MILVUS_HOST=standalone `
#   -e MILVUS_PORT=19530 `
#   -e EMB_URL=http://embeddings `
#   -e MODEL_ID=intfloat/multilingual-e5-small `
#   -e PYTHONUTF8=1 `
#   -v ${PWD}:/app `
#   -w /app `
#   python:3.11-slim bash -lc "pip install -q 'pymilvus>=2.4,<2.7' requests && python milvus_insert_test.py"
