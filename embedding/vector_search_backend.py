#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import json
import logging
from typing import List, Dict, Any, Optional, Tuple

from fastapi import FastAPI, Body, HTTPException
from pydantic import BaseModel, Field
import requests

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

# ===================== CONFIG (ENV) =====================
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://user:pass@<endpoint>:5432/mydb"
)
DOWNSTREAM_ENDPOINT = os.getenv("DOWNSTREAM_ENDPOINT", "https://<downstream-endpoint>/ingest")
DOWNSTREAM_TOKEN = os.getenv("DOWNSTREAM_TOKEN", "<token-or-empty>")

DEFAULT_LIMIT = int(os.getenv("DEFAULT_LIMIT", "10"))

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")

# ================ DB ================
def get_engine() -> Engine:
    return create_engine(DATABASE_URL, pool_pre_ping=True, pool_recycle=1800)

engine = get_engine()

def fetch_products_by_ids(ids: List[int]) -> List[Dict[str, Any]]:
    if not ids:
        return []
    sql = text("""
        SELECT id, name, description, category, price
        FROM products
        WHERE id = ANY(:ids)
    """)
    with engine.connect() as conn:
        rows = conn.execute(sql, {"ids": ids}).mappings().all()
        return [dict(r) for r in rows]

# ================ PRICE PARSER ================
_num_cleaner = re.compile(r"[^\d\.]")

def _to_number(s: str) -> Optional[float]:
    """ รองรับ '1,399', '฿1.4k', '1.4k', '1399 บาท' """
    s = s.strip().lower()
    # 'xk' suffix
    mk = re.match(r"^\s*([\d\.]+)\s*k\s*$", s)
    if mk:
        return float(mk.group(1)) * 1000.0
    # general clean
    s2 = _num_cleaner.sub("", s)
    if not s2:
        return None
    try:
        return float(s2)
    except ValueError:
        return None

class PriceConstraints(BaseModel):
    min_price: Optional[float] = None
    max_price: Optional[float] = None

def parse_price_constraints(text: str, entities: Dict[str, Any]) -> PriceConstraints:
    """
    1) ถ้า NLU/Entity ให้มาอยู่แล้ว เช่น {'price_max': 1000, 'price_min': 500} ให้ใช้ก่อน
    2) ถ้าไม่มีก็พยายาม parse จากประโยค เช่น 'ราคาไม่เกิน 1000', 'มากกว่า 1380', 'ระหว่าง 500 ถึง 1500'
    """
    # 1) จาก entities (เชื่อ NLU)
    if "price_max" in entities and entities["price_max"] is not None:
        max_p = float(entities["price_max"])
    else:
        max_p = None
    if "price_min" in entities and entities["price_min"] is not None:
        min_p = float(entities["price_min"])
    else:
        min_p = None

    if min_p is not None or max_p is not None:
        return PriceConstraints(min_price=min_p, max_price=max_p)

    # 2) พยายาม parse จากข้อความ
    t = text

    # ระหว่าง a ถึง b
    m = re.search(r"(?:ระหว่าง|between)\s*([\d,\.kK]+)\s*(?:ถึง|and|-|—)\s*([\d,\.kK]+)", t, flags=re.IGNORECASE)
    if m:
        a = _to_number(m.group(1))
        b = _to_number(m.group(2))
        if a is not None and b is not None:
            lo, hi = (a, b) if a <= b else (b, a)
            return PriceConstraints(min_price=lo, max_price=hi)

    rules = [
        (r"(?:ไม่เกิน|<=|≤)\s*([\d,\.kK]+)", "max"),
        (r"(?:น้อยกว่า|ต่ำกว่า|<)\s*([\d,\.kK]+)", "max_exclusive"),
        (r"(?:อย่างน้อย|ขั้นต่ำ|อย่างต่ำ|>=|≥)\s*([\d,\.kK]+)", "min"),
        (r"(?:มากกว่า|เกิน|over|above|>)\s*([\d,\.kK]+)", "min_exclusive"),
        (r"(?:ราคา|price)\s*([\d,\.kK]+)", "eq"),
    ]
    min_price = None
    max_price = None
    for pat, kind in rules:
        m = re.search(pat, t, flags=re.IGNORECASE)
        if m:
            v = _to_number(m.group(1))
            if v is None:
                continue
            if kind == "max":
                max_price = v if max_price is None else min(max_price, v)
            elif kind == "max_exclusive":
                # เผื่อไว้: exclusive → ลดนิดหน่อย
                max_price = (v - 1e-6) if max_price is None else min(max_price, v - 1e-6)
            elif kind == "min":
                min_price = v if min_price is None else max(min_price, v)
            elif kind == "min_exclusive":
                min_price = (v + 1e-6) if min_price is None else max(min_price, v + 1e-6)
            elif kind == "eq":
                min_price = v
                max_price = v
                break

    return PriceConstraints(min_price=min_price, max_price=max_price)

def price_pass(price: float, cons: PriceConstraints) -> bool:
    if cons.min_price is not None and price < cons.min_price:
        return False
    if cons.max_price is not None and price > cons.max_price:
        return False
    return True

# ================ REQUEST/RESPONSE MODELS ================
class InPayload(BaseModel):
    text: str = Field(..., description="ข้อความต้นฉบับของผู้ใช้ เช่น 'เครื่องวัดหัวใจราคาไม่เกิน 1500'")
    entities: Dict[str, Any] = Field(default_factory=dict, description="entity slots ที่ NLU ดึงได้")
    candidate_ids: List[int] = Field(default_factory=list, description="รายการ id ที่โมเดล ranking/semantic ส่งมาแล้ว")
    limit: int = Field(default=DEFAULT_LIMIT, description="จำกัดจำนวนผลลัพธ์หลังกรอง")

class OutItem(BaseModel):
    id: int
    name: str
    description: str
    category: str
    price: float

class OutForward(BaseModel):
    success: bool
    forwarded_count: int
    detail: Optional[str] = None

# ================ FORWARD ================
def forward_to_downstream(user_text: str, entities: Dict[str, Any], items: List[OutItem]) -> Tuple[bool, str]:
    headers = {"content-type": "application/json"}
    if DOWNSTREAM_TOKEN and DOWNSTREAM_TOKEN != "<token-or-empty>":
        headers["authorization"] = f"Bearer {DOWNSTREAM_TOKEN}"

    body = {
        "text": user_text,
        "entities": entities,
        "results": [i.dict() for i in items]
    }
    try:
        r = requests.post(DOWNSTREAM_ENDPOINT, headers=headers, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=15)
        if r.ok:
            return True, r.text
        return False, f"{r.status_code}: {r.text}"
    except Exception as e:
        return False, str(e)

# ================ FASTAPI APP ================
app = FastAPI(title="Miley Backend Filter & Forwarder", version="1.0.0")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/recommend", response_model=OutForward)
def recommend(payload: InPayload = Body(...)):
    # 1) สกัดเงื่อนไขราคา (จาก entities ก่อน, ไม่งั้น parse จาก text)
    cons = parse_price_constraints(payload.text, payload.entities)
    logging.info("price constraints: min=%s, max=%s", cons.min_price, cons.max_price)

    if not payload.candidate_ids:
        raise HTTPException(status_code=400, detail="candidate_ids is empty")

    # 2) ดึงของจริงจาก RDS
    raw_items = fetch_products_by_ids(payload.candidate_ids)
    if not raw_items:
        raise HTTPException(status_code=404, detail="no items found for candidate_ids")

    # 3) กรองตามราคา/หมวด/อื่นๆ ที่อยากเพิ่ม
    #    - category filter (ถ้ามีใน entities): entities.get('category') เช่น 'Sports'
    cat_need = payload.entities.get("category")
    filtered: List[OutItem] = []
    for r in raw_items:
        # ราคา
        p = float(r.get("price") or 0.0)
        if cons.min_price is not None or cons.max_price is not None:
            if not price_pass(p, cons):
                continue
        # หมวด (optional)
        if cat_need:
            if str(r.get("category") or "").strip().lower() != str(cat_need).strip().lower():
                continue
        filtered.append(OutItem(
            id=int(r["id"]),
            name=r.get("name") or "",
            description=r.get("description") or "",
            category=r.get("category") or "",
            price=p
        ))

    # 4) จำกัดจำนวน
    filtered = filtered[: max(1, payload.limit)]

    # 5) ส่งต่อไปปลายทาง
    ok, detail = forward_to_downstream(payload.text, payload.entities, filtered)
    return OutForward(success=ok, forwarded_count=len(filtered), detail=detail if not ok else None)

# ===== Run (for local dev) =====
# uvicorn main:app --host 0.0.0.0 --port 8000

# .env
# DATABASE_URL=postgresql+psycopg2://user:pass@<endpoint>:5432/mydb
# DOWNSTREAM_ENDPOINT=https://<downstream-endpoint>/ingest
# DOWNSTREAM_TOKEN=<optional-bearer-token>
