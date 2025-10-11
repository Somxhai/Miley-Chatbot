---

# Qwen3 RAG MVP — NLU Extractor & Answer Composer

โครงงาน MVP แบบ **แยกส่วน (decoupled)** สำหรับระบบแชทที่ใช้ **Qwen3** ประกอบด้วย 2 โมดูลหลัก:

1. **Qwen3 – NLU Extractor**
   ทำหน้าที่จับ intent + entities เป็น **JSON เดียว** (สำหรับส่งต่อไปชั้น retrieval)

2. **Qwen3 – Answer Composer**
   ทำหน้าที่เรียบเรียงคำตอบภาษาไทยจาก **intent/entities + evidence** (มาจาก retrieval) พร้อมออปชันอ้างอิงแหล่งข้อมูล (citations)

> โครงการนี้ออกแบบให้ใช้เดี่ยว ๆ ได้ (ยังไม่เชื่อม Vector DB/LINE OA/Rasa) เพื่อพิสูจน์ I/O contract ของแต่ละชั้นก่อน

---

## โครงสร้างไฟล์

```
qwen3_rag_mvp/
  README.md                 ← คู่มือการตั้งค่าและใช้งาน
  requirements.txt          ← ไลบรารีที่ต้องติดตั้ง
  config.yaml               ← ชื่อโมเดล + พารามิเตอร์ generate
  utils.py                  ← โหลดโมเดล/ตั้ง seed/เรียก generate/ดึง JSON
  nlu_extractor.py          ← สคริปต์ NLU (intent + entities → JSON)
  answer_composer.py        ← สคริปต์ประกอบคำตอบจาก evidence
  sample_data.py            ← ข้อมูล mock สำหรับทดสอบเร็ว
  notebooks/
    nlu_extractor.ipynb     ← เดโม NLU ใน Notebook
    answer_composer.ipynb   ← เดโม Answer Composer ใน Notebook
```

---

## ข้อกำหนดระบบ

* Python 3.10+
* GPU แนะนำ (เช่น NVIDIA A40 / A10 / L4 / A100) — แต่สคริปต์รันบน CPU ได้
* อินเทอร์เน็ตสำหรับดาวน์โหลดโมเดลจาก Hugging Face
* (ถ้าจำเป็น) โทเค็น Hugging Face: `HF_TOKEN`

---

## ติดตั้งไลบรารี

```bash
pip install -r requirements.txt
```

`requirements.txt` ประกอบด้วย:

* `torch`, `transformers`, `accelerate`
* `orjson`, `pydantic`, `PyYAML`, `rich`

> หากต้องการใช้ GPU ให้ติดตั้ง PyTorch เวอร์ชันที่รองรับ CUDA ของเครื่อง

---

## การตั้งค่า (`config.yaml`)

```yaml
model_name: "Qwen/Qwen3-1.8B"   # เปลี่ยนเป็นได้

nlu_generation:
  temperature: 0.1
  top_p: 0.9
  max_new_tokens: 192
  repetition_penalty: 1.0
  seed: 42

composer_generation:
  temperature: 0.4
  top_p: 0.9
  max_new_tokens: 320
  repetition_penalty: 1.02
  seed: 42
```

* **model_name**: เลือกรุ่น Qwen3 ให้เหมาะกับ GPU (เช่น 1.8B/7B)
* **seed**: กำหนดเพื่อให้ผลลัพธ์เสถียรขึ้นระหว่างทดสอบ/ดีพลอย

> บางรุ่นอาจต้องยอมรับ License บน Hugging Face และตั้งค่า `HF_TOKEN`:
>
> ```bash
> export HF_TOKEN=hf_xxx
> ```

---

## ใช้งานเร็ว (Quick Start)

### 1) รัน NLU Extractor

```bash
python nlu_extractor.py --text "เช็คสต็อก เลย์ รสคลาสสิก" --history ""
```

**ผลลัพธ์ตัวอย่าง**

```json
{
  "message_id": "0c9a...-....",
  "intent": "check_stock",
  "confidence": 0.86,
  "entities": [
    {"type": "product_model", "value": "เลย์ รสคลาสสิก", "confidence": 0.82}
  ],
  "need_clarification": false,
  "clarify_fields": []
}
```

### 2) รัน Answer Composer

```bash
python answer_composer.py \
  --intent check_stock \
  --entities '[{"type":"product_model","value":"เลย์ รสคลาสสิก"}]' \
  --evidence '[{"id":"SKU-123","in_stock":true,"qty":12,"price":12900}]' \
  --history_summary "ผู้ใช้ถามเรื่องเลย์" \
  --last_turns '["มีเลย์ไหม?"]'
```

**ผลลัพธ์ตัวอย่าง**

```json
{
  "message_id": "a1b2...-....",
  "answer_text": "เลย์ รสคลาสสิก มีของ 12 ชิ้น ราคา 12,900 บาท ต้องการเพิ่มลงตะกร้าไหม?",
  "citations": ["SKU-123"],
  "safety": "clean",
  "latency_ms": 900
}
```

---

## รายละเอียดโมดูล

### (1) Qwen3 – NLU Extractor

**หน้าที่**: แปลง `user_text` (+ `history_tail` ถ้ามี) ให้เป็น JSON สะอาดสำหรับ retrieval

**อินพุต**

* `user_text`: ข้อความล่าสุดจาก LINE/ผู้ใช้
* `history_tail`: (ออปชัน) ประวัติ 1–2 turn เพื่อช่วย disambiguate

**เอาต์พุต (สคีมา)**

```json
{
  "message_id": "uuid",
  "intent": "check_stock | price_query | order_status | faq | greeting | handoff_agent | other",
  "confidence": 0..1,
  "entities": [
    {"type": "product_model | sku | color | order_id | phone", "value": "string", "confidence": 0..1}
  ],
  "need_clarification": true|false,
  "clarify_fields": ["field_a", "field_b"]
}
```

**พร็อมต์ (ย่อ)**

* SYSTEM: “You are the NLU engine … Output only through function `extract_nlu` …”
* DEVELOPER: ระบุ allowed intents / entity types + ฟอร์แมต JSON เดียว

**พารามิเตอร์แนะนำ**

* `temperature: 0.0–0.2` เพื่อลดความเพ้อ/เดา
* `max_new_tokens: 128–256` พอสำหรับ JSON เดียว
* **Retry**: ถ้า parse JSON ไม่สำเร็จ → ลด `temperature=0.0` แล้วลองอีกครั้ง

**คำสั่ง CLI**

```bash
python nlu_extractor.py --text "..." --history ""
```

**โน้ต**

* โค้ดคอมเมนต์ภาษาอังกฤษ ผลลัพธ์เป็นภาษาไทยตามบริบทข้อความ
* ไม่คืน evidence ในขั้นนี้

---

### (2) Qwen3 – Answer Composer

**หน้าที่**: ประกอบคำตอบจาก `intent/entities + evidence[] + history_summary + last_turns`

**อินพุต**

* `intent`: จาก NLU
* `entities`: JSON list ของเอนทิตีที่ตรวจพบ
* `evidence[]`: JSON list จาก retrieval (เช่น `{id, in_stock, qty, price, ...}`)
* `history_summary`: สรุปบริบทการสนทนา 3–5 บรรทัด
* `last_turns`: list ของข้อความ 1–2 turn ล่าสุด

**เอาต์พุต (LLMOutput)**

```json
{
  "message_id": "uuid",
  "answer_text": "ข้อความภาษาไทย (<= 3 ประโยค)",
  "citations": ["SKU-123", "..."],
  "safety": "clean",
  "latency_ms": 0
}
```

**พร็อมต์ (ย่อ)**

* SYSTEM: “Retail chat orchestrator … concise Thai answers … No evidence, no claim.”
* DEVELOPER: ส่ง context summary / intent / entities / evidence / last_turns พร้อมกติกา:

  * ถ้าไม่มี evidence → ถามกลับ 1 ประโยค หรือบอกไม่ทราบอย่างสุภาพ
  * ถ้าพอมีข้อมูล → อธิบายสั้น ๆ และปิดท้ายด้วย action choice เดียว เช่น “ต้องการเพิ่มลงตะกร้าไหม?”

**พารามิเตอร์แนะนำ**

* `temperature: 0.3–0.5` เพื่อความเป็นธรรมชาติ + คุมความเสี่ยง
* `top_p: 0.8–0.9`
* `max_new_tokens: 256–512`
* **Guardrail**: “No evidence, no claim” + ถ้า evidence ว่าง → ถามกลับ 1 บรรทัด
* **Latency fallback**: ถ้าเกินงบเวลา ให้ส่ง quick-reply ชั่วคราว แล้วค่อยส่งคำตอบเต็ม (สำหรับงานโปรดักชัน)

**คำสั่ง CLI**

```bash
python answer_composer.py \
  --intent check_stock \
  --entities '[{"type":"product_model","value":"เลย์ รสคลาสสิก"}]' \
  --evidence '[{"id":"SKU-123","in_stock":true,"qty":12,"price":12900}]' \
  --history_summary "ผู้ใช้ถามเรื่องเลย์" \
  --last_turns '["มีเลย์ไหม?"]'
```

---

## Notebook เดโม

* `notebooks/nlu_extractor.ipynb` — เรียกใช้ `run_once()` แล้วดู JSON ที่ได้
* `notebooks/answer_composer.ipynb` — ส่ง intent/entities/evidence ตัวอย่าง แล้วดูคำตอบภาษาไทย

> เหมาะกับการปรับ prompt / พารามิเตอร์อย่างรวดเร็วก่อนเชื่อมจริง

---


## การเลือกโมเดล Qwen3

* **Qwen/Qwen3-1.8B**: เบากว่า โหลดเร็ว เหมาะกับเครื่องทรัพยากรจำกัด
* **Qwen/Qwen3-7B**: คุณภาพสูง เหมาะกับ A40/A100 ใช้งานจริงได้ดีขึ้น

> ตั้ง `torch_dtype` เป็น FP16/BF16 บน GPU และ `device_map="auto"` เพื่อประสิทธิภาพ

---

## การตั้งค่าความปลอดภัย/เสถียรภาพ

* **NLU**: `temperature` ต่ำ (0.0–0.2) + Retry ถ้า JSON ผิดฟอร์แมต
* **Answer**: “No evidence, no claim” + จำกัด ≤3 ประโยค
* ตั้ง `seed` เพื่อผลลัพธ์สม่ำเสมอในการทดสอบ

---

## การแก้ปัญหาเบื้องต้น (Troubleshooting)

* **ดาวน์โหลดโมเดลไม่สำเร็จ**: ตรวจสิทธิ์โมเดลบน Hugging Face และตั้ง `HF_TOKEN`
* **CUDA ไม่ถูกใช้**: ตรวจ `torch.cuda.is_available()` และเวอร์ชัน PyTorch/CUDA
* **ผลลัพธ์ไม่ใช่ JSON เดียว (NLU)**: ลด `temperature=0.0` (ระบบมี retry ให้ 1 ครั้งแล้ว)
* **Out of Memory (OOM)**: ลดรุ่นโมเดล, เพิ่ม quantization, ลด `max_new_tokens`

---

## ใบอนุญาต

* โค้ดในโครงการนี้: MIT 
* โมเดล Qwen3: ปฏิบัติตามสัญญาอนุญาตของผู้พัฒนา (ดูหน้ารายการโมเดลบน Hugging Face)

---

## เครดิต

* โมเดลภาษา: **Qwen3** (Hugging Face)
* ไลบรารี: **Transformers**, **PyTorch**, **Accelerate**

---
