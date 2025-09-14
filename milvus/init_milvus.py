from pymilvus import connections, FieldSchema, CollectionSchema, DataType, Collection, utility
import numpy as np

# ---------- CONFIG ----------
MILVUS_HOST = "127.0.0.1"
MILVUS_PORT = "19530"
DB_NAME = "default"
COLLECTION_NAME = "product_vectors"
DIM = 384
METRIC = "IP"
# ----------------------------

# 1) Connect
connections.connect(
    alias="default",
    host=MILVUS_HOST,
    port=MILVUS_PORT,
    db_name=DB_NAME,
    secure=False,
    timeout=5
)
print("Server version:", utility.get_server_version())

# 2) Define fields & schema
product_id = FieldSchema(
    name="product_id",
    dtype=DataType.VARCHAR,
    is_primary=True,
    auto_id=False,
    max_length=64
)
vector_field = FieldSchema(
    name="vector",
    dtype=DataType.FLOAT_VECTOR,
    dim=DIM
)
schema = CollectionSchema(
    fields=[product_id, vector_field],
    description="Collection for product embeddings"
)

# 3) Create collection if not exists
if utility.has_collection(COLLECTION_NAME):
    coll = Collection(name=COLLECTION_NAME)
    print(f"Collection '{COLLECTION_NAME}' already exists")
else:
    coll = Collection(name=COLLECTION_NAME, schema=schema)
    print(f"Collection '{COLLECTION_NAME}' created")

# 4) Create index (HNSW)
index_params = {
    "index_type": "HNSW",
    "metric_type": METRIC,
    "params": {"M": 16, "efConstruction": 200}
}
coll.create_index(field_name="vector", index_name="hnsw_ip", index_params=index_params)
print("Index created")

# 5)Insert one demo vector & search
def normalize_rows(x: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(x, axis=1, keepdims=True) + 1e-12
    return x / norms

demo_ids = ["SKU-CAF-CAN-001", "SKU-OIS-GREENTEA-500", "SKU-7S-SANDWICH-001"]
rng = np.random.default_rng(42)
vecs = rng.normal(size=(len(demo_ids), DIM)).astype("float32")
if METRIC == "IP":
    vecs = normalize_rows(vecs)

coll.insert([demo_ids, vecs])
coll.flush()
print(f"Inserted {len(demo_ids)} vectors")

# 6) Load & search
coll.load()
query_vec = vecs[0:1]
search_params = {"metric_type": METRIC, "params": {"ef": 64}}
res = coll.search(
    data=query_vec,
    anns_field="vector",
    param=search_params,
    limit=5,
    output_fields=["product_id"]
)
for hits in res:
    for h in hits:
        print(f"hit id={h.entity.get('product_id')}, distance={h.distance:.4f}")

# Delete demo data based on product_id
expr = "product_id in ['SKU-CAF-CAN-001', 'SKU-OIS-GREENTEA-500', 'SKU-7S-SANDWICH-001']"
coll.delete(expr)
coll.flush()
print("Demo data deleted")

print("Done.")
