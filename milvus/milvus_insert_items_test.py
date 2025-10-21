

from pymilvus import connections, FieldSchema, CollectionSchema, DataType, Collection, utility
import numpy as np
import json, os, hashlib, requests

# ---------- CONFIG ----------
MILVUS_HOST = "127.0.0.1"
MILVUS_PORT = "19530"
DB_NAME = "default"
COLLECTION_NAME = "product_vectors"
DIM = 384
METRIC = "IP"  # ใช้ IP พร้อม normalize ล่วงหน้า
INDEX_NAME = "hnsw_ip"

EMB_URL = os.getenv("EMB_URL", "http://localhost:8080")  # OpenAI-compatible / TEI
EMB_MODEL = os.getenv("MODEL_ID", "intfloat/multilingual-e5-small")
BATCH = 128
# ----------------------------

def normalize_rows(x: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(x, axis=1, keepdims=True) + 1e-12
    return x / norms

def _hash_seed(s: str) -> int:
    return int(hashlib.sha256(s.encode("utf-8")).hexdigest()[:16], 16) & 0xFFFFFFFF

def fallback_embed(texts, dim=DIM):
    # เวกเตอร์แบบ deterministic (เดโม่/กรณีไม่มีบริการ embeddings)
    vecs = np.empty((len(texts), dim), dtype="float32")
    for i, t in enumerate(texts):
        rng = np.random.default_rng(_hash_seed(t))
        vecs[i] = rng.normal(size=(dim,)).astype("float32")
    return vecs

def embed_texts(texts):
    """
    เรียก /v1/embeddings (OpenAI-compatible) ก่อน
    ถ้าล้มเหลว ใช้ fallback deterministic
    """
    try:
        url = EMB_URL.rstrip("/") + "/v1/embeddings"
        headers = {"Content-Type": "application/json"}
        payload = {"model": EMB_MODEL, "input": texts}
        vecs = []
        chunk_size = 10  # Reduced chunk size to avoid payload too large error
        for i in range(0, len(texts), chunk_size):
            chunk = texts[i:i+chunk_size]
            payload["input"] = chunk
            r = requests.post(url, headers=headers, data=json.dumps(payload), timeout=30)
            r.raise_for_status()
            data = r.json()
            embs = [np.array(item["embedding"], dtype="float32") for item in data["data"]]
            vecs.append(np.vstack(embs))
        vecs = np.vstack(vecs)
    except Exception as e:
        print("[WARN] Embedding API failed, using fallback. Err:", repr(e))
        vecs = fallback_embed(texts, DIM)
    if METRIC.upper() == "IP":
        vecs = normalize_rows(vecs)
    return vecs.astype("float32")

# ---------- Connect ----------
connections.connect(
    alias="default",
    host=MILVUS_HOST,
    port=MILVUS_PORT,
    db_name=DB_NAME,
    secure=False,
    timeout=5
)
print("Server version:", utility.get_server_version())

# ---------- Schema (ตาม SeaORM Model) ----------
# SeaORM:
# pub struct Model {
#     #[sea_orm(primary_key, auto_increment = false)]
#     pub product_id: String,
#     pub product_name: String,
#     pub catagory: String,
#     pub stock_quantity: i32,
#     #[sea_orm(column_type = "Double")]
#     pub unit_price: f64,
#     pub status: String,
# }

product_id = FieldSchema(
    name="product_id",
    dtype=DataType.VARCHAR,
    is_primary=True,
    auto_id=False,
    max_length=64
)
product_name = FieldSchema(
    name="product_name",
    dtype=DataType.VARCHAR,
    max_length=256
)
catagory = FieldSchema(  # สะกดตามที่ให้มา
    name="catagory",
    dtype=DataType.VARCHAR,
    max_length=128
)
# ใช้ INT64 เพื่อความเข้ากันได้กับ Milvus (แม้ฝั่งแอปจะเป็น i32)
stock_quantity = FieldSchema(
    name="stock_quantity",
    dtype=DataType.INT64
)
unit_price = FieldSchema(
    name="unit_price",
    dtype=DataType.DOUBLE
)
status = FieldSchema(
    name="status",
    dtype=DataType.VARCHAR,
    max_length=64
)
vector_field = FieldSchema(
    name="vector",
    dtype=DataType.FLOAT_VECTOR,
    dim=DIM
)

schema = CollectionSchema(
    fields=[product_id, product_name, catagory, stock_quantity, unit_price, status, vector_field],
    description="Product vectors: embeds product_name + catagory only"
)

# ---------- Create (drop if exists to match schema) ----------
if utility.has_collection(COLLECTION_NAME):
    print(f"[INFO] Dropping existing collection '{COLLECTION_NAME}' to apply new schema...")
    utility.drop_collection(COLLECTION_NAME)

coll = Collection(name=COLLECTION_NAME, schema=schema)
print(f"Collection '{COLLECTION_NAME}' created")

# ---------- Index ----------
index_params = {
    "index_type": "HNSW",
    "metric_type": METRIC,
    "params": {"M": 16, "efConstruction": 200}
}
coll.create_index(field_name="vector", index_name=INDEX_NAME, index_params=index_params)
print("Index created")

# ---------- Upsert (คุณจะป้อนข้อมูลเองภายหลัง) ----------
# รูปแบบอินพุตที่รองรับ:
records = [
  {
    "product_id": "p0000001-0000-0000-0000-000000000000",
    "product_name": "น้ำดื่มสิงห์ 1000 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 91,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000002-0000-0000-0000-000000000000",
    "product_name": "โค้ก 330 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 161,
    "unit_price": 13.2,
    "status": "active"
  },
  {
    "product_id": "p0000003-0000-0000-0000-000000000000",
    "product_name": "น้ำดื่มสิงห์ 500 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 148,
    "unit_price": 20.0,
    "status": "active"
  },
  {
    "product_id": "p0000004-0000-0000-0000-000000000000",
    "product_name": "น้ำดื่มสิงห์ 330 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 219,
    "unit_price": 13.2,
    "status": "active"
  },
  {
    "product_id": "p0000005-0000-0000-0000-000000000000",
    "product_name": "โออิชิ กรีนที 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 192,
    "unit_price": 12.0,
    "status": "active"
  },
  {
    "product_id": "p0000006-0000-0000-0000-000000000000",
    "product_name": "โค้ก 1000 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 64,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000008-0000-0000-0000-000000000000",
    "product_name": "โออิชิ กรีนที 1000 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 190,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000009-0000-0000-0000-000000000000",
    "product_name": "โออิชิ กรีนที 500 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 98,
    "unit_price": 20.0,
    "status": "active"
  },
  {
    "product_id": "p0000011-0000-0000-0000-000000000000",
    "product_name": "โค้ก 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 86,
    "unit_price": 12.0,
    "status": "active"
  },
  {
    "product_id": "p0000012-0000-0000-0000-000000000000",
    "product_name": "7-SELECT น้ำผลไม้รวม 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 42,
    "unit_price": 12.0,
    "status": "active"
  },
  {
    "product_id": "p0000014-0000-0000-0000-000000000000",
    "product_name": "7-SELECT น้ำผลไม้รวม 500 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 70,
    "unit_price": 20.0,
    "status": "active"
  },
  {
    "product_id": "p0000015-0000-0000-0000-000000000000",
    "product_name": "7-SELECT น้ำผลไม้รวม 600 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 57,
    "unit_price": 24.0,
    "status": "active"
  },
  {
    "product_id": "p0000018-0000-0000-0000-000000000000",
    "product_name": "7-SELECT น้ำผลไม้รวม 250 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 130,
    "unit_price": 12.0,
    "status": "active"
  },
  {
    "product_id": "p0000019-0000-0000-0000-000000000000",
    "product_name": "กาแฟกระป๋อง 1000 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 121,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000020-0000-0000-0000-000000000000",
    "product_name": "โค้ก 500 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 29,
    "unit_price": 20.0,
    "status": "active"
  },
  {
    "product_id": "p0000021-0000-0000-0000-000000000000",
    "product_name": "ข้าวกล่องหมูทอด 7-SELECT 200 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 160,
    "unit_price": 30.0,
    "status": "inactive"
  },
  {
    "product_id": "p0000022-0000-0000-0000-000000000000",
    "product_name": "แซนด์วิช แฮมชีส",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 216,
    "unit_price": 30.0,
    "status": "active"
  },
  {
    "product_id": "p0000023-0000-0000-0000-000000000000",
    "product_name": "ข้าวผัดไก่ CP 200 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 98,
    "unit_price": 30.0,
    "status": "active"
  },
  {
    "product_id": "p0000024-0000-0000-0000-000000000000",
    "product_name": "มาม่า คัพ ต้มยำกุ้ง 100 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 190,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000026-0000-0000-0000-000000000000",
    "product_name": "ฟาร์มเฮ้าส์ แซนด์วิช ขาว 2 แผ่น",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 124,
    "unit_price": 30.0,
    "status": "active"
  },
  {
    "product_id": "p0000029-0000-0000-0000-000000000000",
    "product_name": "มาม่า คัพ ต้มยำกุ้ง 200 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 143,
    "unit_price": 30.0,
    "status": "active"
  },
  {
    "product_id": "p0000030-0000-0000-0000-000000000000",
    "product_name": "ข้าวกล่องหมูทอด 7-SELECT 250 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 121,
    "unit_price": 37.5,
    "status": "active"
  },
  {
    "product_id": "p0000036-0000-0000-0000-000000000000",
    "product_name": "ข้าวกล่องหมูทอด 7-SELECT 100 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 22,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000038-0000-0000-0000-000000000000",
    "product_name": "ข้าวผัดไก่ CP 250 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 108,
    "unit_price": 37.5,
    "status": "active"
  },
  {
    "product_id": "p0000039-0000-0000-0000-000000000000",
    "product_name": "มาม่า คัพ ต้มยำกุ้ง 250 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 74,
    "unit_price": 37.5,
    "status": "active"
  },
  {
    "product_id": "p0000041-0000-0000-0000-000000000000",
    "product_name": "เลย์ รส Original 70 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 112,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000042-0000-0000-0000-000000000000",
    "product_name": "เลย์ รสโนริสาหร่าย 100 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 34,
    "unit_price": 50.0,
    "status": "active"
  },
  {
    "product_id": "p0000043-0000-0000-0000-000000000000",
    "product_name": "เลย์ รส Original 250 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 206,
    "unit_price": 60.0,
    "status": "active"
  },
  {
    "product_id": "p0000044-0000-0000-0000-000000000000",
    "product_name": "7-SELECT มันฝรั่งแท่ง 70 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 86,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000045-0000-0000-0000-000000000000",
    "product_name": "7-SELECT ป๊อปคอร์นรสเนย 250 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 30,
    "unit_price": 60.0,
    "status": "active"
  },
  {
    "product_id": "p0000046-0000-0000-0000-000000000000",
    "product_name": "เลย์ รส Original 40 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 68,
    "unit_price": 20.0,
    "status": "active"
  },
  {
    "product_id": "p0000047-0000-0000-0000-000000000000",
    "product_name": "7-SELECT ป๊อปคอร์นรสเนย 70 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 216,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000049-0000-0000-0000-000000000000",
    "product_name": "เลย์ รสโนริสาหร่าย 200 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 46,
    "unit_price": 60.0,
    "status": "active"
  },
  {
    "product_id": "p0000050-0000-0000-0000-000000000000",
    "product_name": "7-SELECT ป๊อปคอร์นรสเนย 100 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 162,
    "unit_price": 50.0,
    "status": "active"
  },
  {
    "product_id": "p0000051-0000-0000-0000-000000000000",
    "product_name": "เลย์ รส Original 50 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 111,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000052-0000-0000-0000-000000000000",
    "product_name": "7-SELECT มันฝรั่งแท่ง 250 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 146,
    "unit_price": 60.0,
    "status": "inactive"
  },
  {
    "product_id": "p0000053-0000-0000-0000-000000000000",
    "product_name": "7-SELECT มันฝรั่งแท่ง 50 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 187,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000055-0000-0000-0000-000000000000",
    "product_name": "7-SELECT ป๊อปคอร์นรสเนย 50 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 164,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000057-0000-0000-0000-000000000000",
    "product_name": "เลย์ รสโนริสาหร่าย 70 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 91,
    "unit_price": 35.0,
    "status": "inactive"
  },
  {
    "product_id": "p0000058-0000-0000-0000-000000000000",
    "product_name": "เลย์ รสโนริสาหร่าย 50 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 209,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000061-0000-0000-0000-000000000000",
    "product_name": "นีเวีย โรลออน 600 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 122,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000062-0000-0000-0000-000000000000",
    "product_name": "คอลเกต แปรงสีฟัน รุ่น Soft",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 58,
    "unit_price": 79.0,
    "status": "active"
  },
  {
    "product_id": "p0000063-0000-0000-0000-000000000000",
    "product_name": "นีเวีย โรลออน 1000 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 123,
    "unit_price": 42.58,
    "status": "active"
  },
  {
    "product_id": "p0000064-0000-0000-0000-000000000000",
    "product_name": "นีเวีย ครีมบำรุงผิว 600 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 53,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000065-0000-0000-0000-000000000000",
    "product_name": "นีเวีย ครีมบำรุงผิว 500 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 171,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000066-0000-0000-0000-000000000000",
    "product_name": "นีเวีย โรลออน 330 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 85,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000067-0000-0000-0000-000000000000",
    "product_name": "นีเวีย ครีมบำรุงผิว 180 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 141,
    "unit_price": 39.0,
    "status": "inactive"
  },
  {
    "product_id": "p0000070-0000-0000-0000-000000000000",
    "product_name": "นีเวีย ครีมบำรุงผิว 330 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 42,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000071-0000-0000-0000-000000000000",
    "product_name": "นีเวีย โรลออน 500 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 178,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000072-0000-0000-0000-000000000000",
    "product_name": "นีเวีย โรลออน 180 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 30,
    "unit_price": 39.0,
    "status": "active"
  },
  {
    "product_id": "p0000074-0000-0000-0000-000000000000",
    "product_name": "นีเวีย ครีมบำรุงผิว 1000 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 145,
    "unit_price": 42.58,
    "status": "active"
  },
  {
    "product_id": "p0000076-0000-0000-0000-000000000000",
    "product_name": "คอลเกต ยาสีฟัน 200 ก.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 33,
    "unit_price": 79.0,
    "status": "active"
  },
  {
    "product_id": "p0000077-0000-0000-0000-000000000000",
    "product_name": "คอลเกต ยาสีฟัน 100 ก.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 160,
    "unit_price": 79.0,
    "status": "active"
  },
  {
    "product_id": "p0000080-0000-0000-0000-000000000000",
    "product_name": "คอลเกต ยาสีฟัน 250 ก.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 137,
    "unit_price": 79.0,
    "status": "active"
  },
  {
    "product_id": "p0000081-0000-0000-0000-000000000000",
    "product_name": "ข้าวผัดกุ้ง CP 40 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 36,
    "unit_price": 29.0,
    "status": "inactive"
  },
  {
    "product_id": "p0000082-0000-0000-0000-000000000000",
    "product_name": "ขนมจีบหมู CP 40 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 19,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000083-0000-0000-0000-000000000000",
    "product_name": "แฮมเบอร์เกอร์ 7-SELECT 200 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 25,
    "unit_price": 50.0,
    "status": "active"
  },
  {
    "product_id": "p0000084-0000-0000-0000-000000000000",
    "product_name": "ซิโอไม 7-SELECT 200 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 184,
    "unit_price": 50.0,
    "status": "active"
  },
  {
    "product_id": "p0000086-0000-0000-0000-000000000000",
    "product_name": "ขนมจีบหมู CP 100 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 174,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000087-0000-0000-0000-000000000000",
    "product_name": "ขนมจีบหมู CP 200 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 76,
    "unit_price": 50.0,
    "status": "active"
  },
  {
    "product_id": "p0000088-0000-0000-0000-000000000000",
    "product_name": "ข้าวผัดกุ้ง CP 200 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 135,
    "unit_price": 50.0,
    "status": "active"
  },
  {
    "product_id": "p0000089-0000-0000-0000-000000000000",
    "product_name": "ซิโอไม 7-SELECT 50 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 143,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000090-0000-0000-0000-000000000000",
    "product_name": "ข้าวผัดกุ้ง CP 100 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 26,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000091-0000-0000-0000-000000000000",
    "product_name": "ไก่ทอด 7-SELECT 100 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 92,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000094-0000-0000-0000-000000000000",
    "product_name": "แฮมเบอร์เกอร์ 7-SELECT 70 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 47,
    "unit_price": 29.0,
    "status": "inactive"
  },
  {
    "product_id": "p0000095-0000-0000-0000-000000000000",
    "product_name": "แฮมเบอร์เกอร์ 7-SELECT 100 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 31,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000096-0000-0000-0000-000000000000",
    "product_name": "แฮมเบอร์เกอร์ 7-SELECT 40 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 44,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000097-0000-0000-0000-000000000000",
    "product_name": "ไก่ทอด 7-SELECT 70 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 82,
    "unit_price": 29.0,
    "status": "active"
  },
  {
    "product_id": "p0000101-0000-0000-0000-000000000000",
    "product_name": "สปาเก็ตตี้ซอสมะเขือเทศ 100 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 24,
    "unit_price": 51.5,
    "status": "active"
  },
  {
    "product_id": "p0000102-0000-0000-0000-000000000000",
    "product_name": "พาสต้าอบชีส 200 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 131,
    "unit_price": 50.5,
    "status": "active"
  },
  {
    "product_id": "p0000103-0000-0000-0000-000000000000",
    "product_name": "แฟนต้า ส้ม 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 22,
    "unit_price": 36.5,
    "status": "active"
  },
  {
    "product_id": "p0000104-0000-0000-0000-000000000000",
    "product_name": "น้ำแร่เพอร์ร่า 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 93,
    "unit_price": 28.0,
    "status": "active"
  },
  {
    "product_id": "p0000105-0000-0000-0000-000000000000",
    "product_name": "พิซซ่ามินิ 40 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 135,
    "unit_price": 35.0,
    "status": "active"
  },
  {
    "product_id": "p0000106-0000-0000-0000-000000000000",
    "product_name": "น้ำแร่เพอร์ร่า 250 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 153,
    "unit_price": 22.0,
    "status": "active"
  },
  {
    "product_id": "p0000107-0000-0000-0000-000000000000",
    "product_name": "โจ๊กคัพ หมู 100 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 123,
    "unit_price": 52.5,
    "status": "active"
  },
  {
    "product_id": "p0000108-0000-0000-0000-000000000000",
    "product_name": "พิซซ่ามินิ 70 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 165,
    "unit_price": 55.5,
    "status": "active"
  },
  {
    "product_id": "p0000109-0000-0000-0000-000000000000",
    "product_name": "สปาเก็ตตี้ซอสมะเขือเทศ 200 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 194,
    "unit_price": 45.5,
    "status": "active"
  },
  {
    "product_id": "p0000110-0000-0000-0000-000000000000",
    "product_name": "คุ้กกี้เนย 200 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 61,
    "unit_price": 36.0,
    "status": "active"
  },
  {
    "product_id": "p0000111-0000-0000-0000-000000000000",
    "product_name": "สปาเก็ตตี้ซอสมะเขือเทศ 300 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 103,
    "unit_price": 52.0,
    "status": "active"
  },
  {
    "product_id": "p0000112-0000-0000-0000-000000000000",
    "product_name": "เกี๊ยวซ่า 70 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 138,
    "unit_price": 49.5,
    "status": "active"
  },
  {
    "product_id": "p0000113-0000-0000-0000-000000000000",
    "product_name": "สไปร์ท 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 127,
    "unit_price": 14.0,
    "status": "active"
  },
  {
    "product_id": "p0000114-0000-0000-0000-000000000000",
    "product_name": "ชาเขียวเจแปน 600 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 200,
    "unit_price": 37.5,
    "status": "active"
  },
  {
    "product_id": "p0000115-0000-0000-0000-000000000000",
    "product_name": "ข้าวกล่องผัดกะเพรา 250 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 148,
    "unit_price": 47.5,
    "status": "active"
  },
  {
    "product_id": "p0000116-0000-0000-0000-000000000000",
    "product_name": "คอร์นสแน็ค 200 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 60,
    "unit_price": 63.5,
    "status": "active"
  },
  {
    "product_id": "p0000117-0000-0000-0000-000000000000",
    "product_name": "แซนด์วิช ไข่ 200 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 148,
    "unit_price": 25.0,
    "status": "active"
  },
  {
    "product_id": "p0000118-0000-0000-0000-000000000000",
    "product_name": "แฟนต้า องุ่น 180 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 103,
    "unit_price": 19.5,
    "status": "active"
  },
  {
    "product_id": "p0000119-0000-0000-0000-000000000000",
    "product_name": "ขนมปังกรอบกระเทียม 70 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 183,
    "unit_price": 62.5,
    "status": "active"
  },
  {
    "product_id": "p0000120-0000-0000-0000-000000000000",
    "product_name": "ข้าวกล่องผัดกะเพรา 300 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 144,
    "unit_price": 31.0,
    "status": "active"
  },
  {
    "product_id": "p0000121-0000-0000-0000-000000000000",
    "product_name": "ปลาเส้นอบกรอบ 200 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 97,
    "unit_price": 40.5,
    "status": "active"
  },
  {
    "product_id": "p0000122-0000-0000-0000-000000000000",
    "product_name": "พิซซ่ามินิ 200 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 36,
    "unit_price": 35.5,
    "status": "active"
  },
  {
    "product_id": "p0000123-0000-0000-0000-000000000000",
    "product_name": "นักเก็ตไก่ 40 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 134,
    "unit_price": 53.5,
    "status": "active"
  },
  {
    "product_id": "p0000124-0000-0000-0000-000000000000",
    "product_name": "เก๊กฮวย 600 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 130,
    "unit_price": 19.5,
    "status": "active"
  },
  {
    "product_id": "p0000125-0000-0000-0000-000000000000",
    "product_name": "ข้าวต้มคัพ 250 ก.",
    "catagory": "ของพร้อมทาน",
    "stock_quantity": 22,
    "unit_price": 38.0,
    "status": "active"
  },
  {
    "product_id": "p0000126-0000-0000-0000-000000000000",
    "product_name": "สบู่เหลว สูตรอ่อนโยน 600 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 78,
    "unit_price": 50.5,
    "status": "active"
  },
  {
    "product_id": "p0000127-0000-0000-0000-000000000000",
    "product_name": "สไปร์ท 500 มล.",
    "catagory": "เครื่องดื่ม",
    "stock_quantity": 176,
    "unit_price": 19.0,
    "status": "active"
  },
  {
    "product_id": "p0000128-0000-0000-0000-000000000000",
    "product_name": "พาสต้าอบชีส 100 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 118,
    "unit_price": 37.5,
    "status": "active"
  },
  {
    "product_id": "p0000129-0000-0000-0000-000000000000",
    "product_name": "เวเฟอร์ช็อกโกแลต 70 ก.",
    "catagory": "ขนมขบเคี้ยว",
    "stock_quantity": 108,
    "unit_price": 34.0,
    "status": "active"
  },
  {
    "product_id": "p0000130-0000-0000-0000-000000000000",
    "product_name": "เกี๊ยวซ่า 250 ก.",
    "catagory": "อาหารแช่แข็ง",
    "stock_quantity": 176,
    "unit_price": 55.0,
    "status": "active"
  },
  {
    "product_id": "p0000131-0000-0000-0000-000000000000",
    "product_name": "ผ้าอนามัยแบบมีปีก 180 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 102,
    "unit_price": 47.0,
    "status": "active"
  },
  {
    "product_id": "p0000132-0000-0000-0000-000000000000",
    "product_name": "แชมพู สูตรเย็น 500 มล.",
    "catagory": "ของใช้ส่วนตัว",
    "stock_quantity": 132,
    "unit_price": 79.5,
    "status": "active"
  }
]

def upsert_rows(records, batch=BATCH):
    """
    แบ่ง batch, ฝังเวกเตอร์จาก (product_name + ' ' + catagory) แล้ว insert
    ถ้ามี product_id ซ้ำ แนะนำให้ลบก่อนหรือใช้พาร์ทช์ของคุณเอง (Milvus ไม่มี native UPSERT)
    """
    if not records:
        print("[INFO] No records to upsert.")
        return

    total = 0
    for i in range(0, len(records), batch):
        chunk = records[i:i+batch]

        ids      = [str(r["product_id"]) for r in chunk]
        names    = [str(r["product_name"]) for r in chunk]
        cats     = [str(r["catagory"]) for r in chunk]
        stocks   = [int(r["stock_quantity"]) for r in chunk]
        prices   = [float(r["unit_price"]) for r in chunk]
        statuses = [str(r["status"]) for r in chunk]

        to_embed = [f"{n} {c}" for n, c in zip(names, cats)]
        vecs = embed_texts(to_embed)
        if vecs.shape[1] != DIM:
            raise RuntimeError(f"Embedding dimension mismatch: {vecs.shape[1]} != {DIM}")

        # ลำดับฟิลด์ต้องตรงกับ schema
        coll.insert([ids, names, cats, stocks, prices, statuses, vecs])

        total += len(chunk)
        print(f"[BATCH] Inserted {len(chunk)} (total {total})")

    coll.flush()
    print(f"[DONE] Inserted total {total} rows.")

# ตัวอย่างการใช้งาน (เมื่อคุณมี records แล้วค่อยเรียก):
# records = [...]  # สร้างเองภายหลัง
upsert_rows(records)

# ---------- Search Example (รันหลังจากมีข้อมูลแล้ว) ----------
def search_products(query: str, topk: int = 5):
    coll.load()
    qvec = embed_texts([query])
    search_params = {"metric_type": METRIC, "params": {"ef": 64}}
    res = coll.search(
        data=qvec,
        anns_field="vector",
        param=search_params,
        limit=topk,
        output_fields=["product_id", "product_name", "catagory", "stock_quantity", "unit_price", "status"]
    )
    print(f"\n[SEARCH] {query}")
    for hits in res:
        for h in hits:
            pid  = h.entity.get("product_id")
            name = h.entity.get("product_name")
            cat  = h.entity.get("catagory")
            qty  = h.entity.get("stock_quantity")
            price= h.entity.get("unit_price")
            st   = h.entity.get("status")
            dist = h.distance
            print(f"id={pid} | name={name} | cat={cat} | qty={qty} | price={price:.2f} | status={st} | score={dist:.4f}")

# ใช้งานเมื่อพร้อมข้อมูล:
# search_products("ชาเขียว โออิชิ 500 มล.", topk=5)

print("All set (schema updated, ready for your data).")
