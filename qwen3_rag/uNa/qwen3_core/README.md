**README.md (ฉบับใหม่)**

---

# Qwen3 RAG — NLU Extractor & Answer Composer


* **Qwen3 – NLU Extractor** → จับ intent + entities เป็น **JSON เดียว** เพื่อส่งต่อให้ retrieval
* **Qwen3 – Answer Composer** → ประกอบคำตอบภาษาไทยจาก **intent/entities + evidence** (มาจาก retrieval)


---

## โครงสร้างโปรเจกต์

```
qwen3_rag_mvp/
  README.md
  requirements.txt
  config.yaml
  nlu_extractor.py          ← CLI/entrypoint เรียก qwen3_core.nlu
  answer_composer.py        ← CLI/entrypoint เรียก qwen3_core.composer
  sample_data.py            ← ข้อมูล mock สำหรับทดสอบเร็ว
  qwen3_core/
    __init__.py
    utils.py                ← โหลดโมเดล, generate, parse JSON (แพ็กเกจ)
    nlu.py                  ← ฟังก์ชัน/คลาส NLU (pure Python)
    composer.py             ← ฟังก์ชัน/คลาส Answer Composer
  notebooks/
    nlu_extractor.ipynb     ← เดโม NLU (เรียกโค้ดจากโมดูล)
    answer_composer.ipynb   ← เดโม Answer Composer (เรียกโค้ดจากโมดูล)
```

---

## ข้อกำหนดระบบ

* Python 3.10+
* (แนะนำ) GPU พร้อม CUDA เช่น **NVIDIA A40/A10/L4/A100**
* อินเทอร์เน็ตเพื่อดาวน์โหลดโมเดลจาก Hugging Face
* (บางรุ่น) ต้องยอมรับ license และตั้งค่า **`HF_TOKEN`**

---

## ติดตั้ง

```bash
pip install -r requirements.txt
```

> ถ้าต้องใช้โทเค็น HF:
>
> ```bash
> export HF_TOKEN=hf_xxx
> ```

---

## การตั้งค่า (`config.yaml`)

```yaml
model_name: "Qwen/Qwen3-1.8B"   # เปลี่ยนได้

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

* **NLU**: ตั้ง `temperature` ต่ำ (0.0–0.2) เพื่อความเสถียรของ JSON
* **Composer**: `temperature` กลาง (0.3–0.5) เพื่อภาษาเป็นธรรมชาติ

---

## ใช้งานเร็ว (CLI)

### 1) NLU Extractor

จับ intent + entities → คืน JSON เดียว

```bash
python nlu_extractor.py --text "เช็คสต็อก เลย์ รสคลาสสิก" --history ""
```

**ตัวอย่างผลลัพธ์**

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

**ออปชันที่รองรับ**: `--config`, `--model`, `--hf-token`, `--temperature`, `--max-new-tokens`, `--top-p`, `--repetition-penalty`, `--seed`

---

### 2) Answer Composer

ประกอบคำตอบจาก evidence (No evidence, no claim)

```bash
python answer_composer.py \
  --intent check_stock \
  --entities '[{"type":"product_model","value":"เลย์ รสคลาสสิก"}]' \
  --evidence '[{"id":"SKU-123","in_stock":true,"qty":12,"price":12900}]' \
  --history_summary "ผู้ใช้ถามเรื่องเลย์" \
  --last_turns '["มีเลย์ไหม?"]'
```

**ตัวอย่างผลลัพธ์**

```json
{
  "message_id": "a1b2...-....",
  "answer_text": "เลย์ รสคลาสสิก มีของ 12 ชิ้น ราคา 12,900 บาท ต้องการเพิ่มลงตะกร้าไหม?",
  "citations": ["SKU-123"],
  "safety": "clean",
  "latency_ms": 900
}
```

**ออปชันที่รองรับ**: เหมือน NLU (override gen params ได้ทาง CLI)

---

## ใช้งานผ่านโน้ตบุ๊ก

* เปิด `notebooks/nlu_extractor.ipynb` → รันทดสอบ NLU (คืน JSON เดียว)
* เปิด `notebooks/answer_composer.ipynb` → รันทดสอบ composer หลายกรณี (มี/ไม่มี evidence)

> โน้ตบุ๊กเรียกใช้ฟังก์ชันจาก **แพ็กเกจ `qwen3_core`** (ไม่เขียนตรรกะซ้ำ)

---

## พร็อมต์ & สคีมา

### NLU Extractor

* **SYSTEM (ย่อ):**
  “You are the NLU engine… Output only through function `extract_nlu`… robust Thai/English mix… keep confidence 0..1… no prose.”
* **DEVELOPER (ย่อ):**
  Allowed intents: `check_stock, price_query, order_status, faq, greeting, handoff_agent, other`
  Entity types: `product_model, sku, color, order_id, phone`
  **คืน JSON เดียว:**

  ```json
  {
    "message_id": "uuid",
    "intent": "...",
    "confidence": 0.0,
    "entities": [{"type":"...","value":"...","confidence":0.0}],
    "need_clarification": false,
    "clarify_fields": []
  }
  ```
* **Retry policy:** หาก parse JSON fail → ลด `temperature=0.0` แล้วเรียกซ้ำ 1 ครั้ง

### Answer Composer

* **SYSTEM (ย่อ):**
  “Retail chat orchestrator… concise Thai (≤3 short sentences)… No evidence, no claim… cite evidence IDs…”
* **DEVELOPER (ย่อ):**
  ส่ง `history_summary`, `intent`, `entities`, `evidence[]`, `last_turns` และกติกา
* **ผลลัพธ์ (LLMOutput):**

  ```json
  {
    "message_id": "uuid",
    "answer_text": "ข้อความภาษาไทย",
    "citations": ["SKU-123"],
    "safety": "clean",
    "latency_ms": 0
  }
  ```

---

## ตัวอย่าง Evidence (mock)

ดูไฟล์ `sample_data.py`:

```python
SAMPLE_EVIDENCE = [
  {"id": "SKU-123", "product_model": "เลย์ รสคลาสสิก 50g", "in_stock": True, "qty": 12, "price": 2000, "currency": "THB"},
  {"id": "SKU-456", "product_model": "โออิชิ ฮันนี่เลมอน 500ml", "in_stock": True, "qty": 20, "price": 2500, "currency": "THB"},
]
```

> เมื่อเชื่อม Vector DB จริง ให้ส่ง `evidence[]` ตามฟิลด์ที่ระบบ retrieval คืนมา (อย่างน้อยควรมี `id`)

---

## แนวปฏิบัติแนะนำ

* **Production/CI** → ใช้ `.py` (entrypoint + package)
* **Experiment/Prompt tuning** → ใช้ `.ipynb` (เรียกฟังก์ชันจากแพ็กเกจ)
* **NLU**: ใช้ `temperature` ต่ำ, ตั้ง `seed`, เพิ่มตัวอย่างจริง 3–5 ข้อความถ้าต้องการความแม่นยำขึ้น
* **Composer**: ใช้ guardrail “No evidence, no claim”; จำกัด ≤3 ประโยค; มี fallback เมื่อ evidence ว่าง (ถามกลับ 1 บรรทัด)

---

## การแก้ปัญหาเบื้องต้น

* **โหลดโมเดลไม่สำเร็จ**: ตรวจสิทธิ์บน Hugging Face + ตั้ง `HF_TOKEN`
* **CUDA ไม่ถูกใช้**: ตรวจ `torch.cuda.is_available()` + เวอร์ชัน PyTorch/CUDA
* **ผลลัพธ์ NLU ไม่ใช่ JSON เดียว**: ลด `temperature` เป็น 0.0 (ระบบมี retry 1 ครั้ง)
* **หน่วยความจำไม่พอ**: ใช้รุ่นเล็กกว่า (`Qwen3-1.8B`) หรือ quantization (ขั้นถัดไป)

---

## ใบอนุญาต

* โค้ดในโปรเจกต์นี้: MIT
* โมเดล Qwen3: ปฏิบัติตามสัญญาอนุญาตของผู้พัฒนา (ดูหน้าโมเดลบน Hugging Face)

---

## เครดิต

* โมเดลภาษา: **Qwen3**
* ไลบรารี: **Transformers**, **PyTorch**, **Accelerate**

---

