
---

# Qwen3 NLU + Composer + Monitor (RunPod Deploy)

## Overview

1. **NLU API (port 8000)**

   * รับข้อความจาก user
   * ยิงโมเดล Qwen NLU
   * คืน intent / entities / ฯลฯ
   * ยิง callback (webhook) กลับระบบภายนอก
   * เก็บ log ของทุกคำขอ (input, output, latency, callback status)

2. **Composer API (port 8002)**

   * รับ intent + entities + facts + context
   * เรียกโมเดลตอบกลับ (Qwen3Composer)
   * คืนข้อความตอบกลับที่จะส่งหาลูกค้า
   * เก็บ log ของทุกคำขอ (input, output, latency)

3. **Monitor App (port 8006)**

   * เว็บหน้าเดียวดูสถานะของ NLU / Composer แบบสด
   * โชว์ uptime, req/sec, error rate, avg latency, last error
   * โชว์ request log ล่าสุดของแต่ละ service พร้อม input/response JSON เต็ม ๆ
   * โชว์ callback status ของแต่ละคำขอฝั่ง NLU

> Ports ที่เปิดออกสาธารณะใน Pod:
> HTTP: 8888, 8000, 8002, 8004, 8006
> TCP: 22

---

## Pod setup (RunPod)

Hardware / template ที่ใช้:

```txt
GPU:                A40 48GB
Template:           Runpod Pytorch 2.4.0
Container Disk:     50 GB
Volume Disk:        5 GB
HTTP Ports exposed: 8888,8000,8002,8004,8006
TCP Ports exposed:  22
```

---

## 1. Prepare environment

อัพโหลดและติดตั้งไฟล์ผ่าน Jupyter Notebook แล้ว terminal cd เข้าโปรเจกต์

```bash
cd "workspace/V02 - InEnAnCp"
```

ลง dependencies

```bash
pip install -r requirements.txt
```

ตั้งค่า env ที่ต้องใช้

```bash
export HF_TOKEN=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
export CALLBACK_URL="https://dc01.phattharaphum.com/nlp-webhook"      
```

อธิบาย:

* `HF_TOKEN` = โทเคน HuggingFace สำหรับโหลดโมเดล Qwen
* `CALLBACK_URL` = endpoint ภายนอกที่ NLU จะยิงผล intent/entities กลับให้ (webhook)

---

## 2. Run services

### NLU API (port 8000)

```bash
uvicorn api:app --host 0.0.0.0 --port 8000
```

### Composer API (port 8002)

```bash
uvicorn composer_api:app --host 0.0.0.0 --port 8002
```

### Monitor App (port 8006)

```bash
python monitor_app.py
```

> บน RunPod คุณจะเข้าถึง service แต่ละอันผ่าน proxy URL ประมาณนี้:

* Monitor Dashboard
  `https://[Pod id]-8006.proxy.runpod.net/`

* NLU API
  `https://[Pod id]-8000.proxy.runpod.net/`

* Composer API
  `https://[Pod id]-8002.proxy.runpod.net/`

(แทน `[Pod id]` ด้วยค่า pod_id จริงจาก RunPod)

---

## 3. NLU API

### Endpoint

`POST /nlu/extract`

ตัวอย่าง cURL:

```bash
curl -X POST \
  -H "Content-Type: application/json" \
  https://[Pod id]-8000.proxy.runpod.net/nlu/extract \
  -d '{
    "message_id": "uuid-123",
    "user_id": "U123",
    "text": "อยากกิuขนมเลย์รสสาหร่ายขอข้อมูลหน่อย",
    "timestamp": 1731234567
  }'
```

### Request body

```json
{
  "message_id": "uuid",
  "user_id": "Uxxx",
  "text": "ข้อความ",
  "timestamp": 1731234567
}
```

### Response body

```json
{
  "intent": "product_info | promotion | smalltalk | unknown",
  "confidence": 0.0,
  "entities": [
    {
      "type": "product_name | product_category | brand | size | pack_size",
      "value": "string",
      "original_value": "string",
      "confidence": 0.0,
      "start_char": 0,
      "end_char": 0
    }
  ],
  "message_id": "string",
  "input_text": "string",
  "user_id": "string",
  "timestamp": 0,
  "details": null
}
```

### Intent (enum)

* `product_info`
  ถาม/พูดถึงสินค้าเอง เช่น มีไหม, ขนาดอะไร, ราคาเท่าไหร่ (ไม่โฟกัสโปรโมชั่น)
* `promotion`
  เน้นโปรโมชันโดยตรง เช่น โปรอะไรอยู่ ลดเท่าไหร่ ซื้อ1แถม1
* `smalltalk`
  คุยเล่น ทักทาย ไม่ได้ถามสินค้า/โปร
* `unknown`
  โมเดลยังไม่ฟันคำตอบได้

### Entity.type (enum)

* `product_name` — ชื่อสินค้าที่เฉพาะเจาะจง (“โค้ก”, “แลคตาซอยกล่องเขียว”)
* `product_category` — หมวด (“กาแฟเย็น”, “ขนมปัง”)
* `brand` — แบรนด์ (“Coke”, “แลคตาซอย”)
* `size` — ปริมาตร/ขนาด (“1 ลิตร”, “250 มล.”, “ขนาดใหญ่”)
* `pack_size` — จำนวนต่อแพ็ก / รูปแบบแพ็ก (“แพ็ก 6 กระป๋อง”, “ยกลัง”)

### Callback behavior

หลัง NLU ทำงานสำเร็จหรือ error มันจะยิงผล (เหมือน response ด้านบน) ไปหา `CALLBACK_URL` ด้วย `POST`
ข้อมูลการ callback (เช่น `sent`, `failed`, `error`, HTTP status code) ถูกเก็บต่อ request และโชว์ในหน้า Monitor

---

## 4. Composer API

### Endpoint

`POST /composer/generate`

ตัวอย่าง cURL:

```bash
curl -X POST \
  -H "Content-Type: application/json" \
  https://[Pod id]-8002.proxy.runpod.net/composer/generate \
  -d '{
    "user_id": "U123",
    "input": {
      "intent": "product_info",
      "input_text": "มีแลคตาซอยกล่องเขียวไหม",
      "confidence": 0.92,
      "entities": [
        {
          "type": "product_name",
          "value": "แลคตาซอย กล่องเขียว",
          "original_value": "แลคตาซอยกล่องเขียว",
          "confidence": 0.88,
          "start_char": 4,
          "end_char": 20
        }
      ],
      "timestamp": 1732134620,
      "details": null,
      "facts": {
        "source": "e5",
        "topk": 5,
        "results": [
          {
            "product_id": "SKU-001",
            "product_name": "แลคตาซอย กล่องเขียว 500ml",
            "category": "soy milk",
            "score": 0.15,
            "stock_quantity": 108,
            "unit_price": 34.0,
            "status": "active"
          }
        ]
      }
    },
    "context": {
      "messages": [
        {
          "speaker": "Customer",
          "text": "มีแลคตาซอยกล่องเขียวไหม",
          "timestamp": 1732134001
        },
        {
          "speaker": "Bot",
          "text": "รอสักครู่นะคะ กำลังเช็คสต็อกให้ค่ะ",
          "timestamp": 1732134010
        }
      ],
      "context_size": 10
    },
    "metadata": {
      "message_id": "msg-003",
      "received_at": 1761149999000,
      "e5_status": 200
    }
  }'
```

### Request body (schema)

```json
{
  "user_id": "string",
  "input": {
    "intent": "promotion | product_info | smalltalk | unknown",
    "input_text": "string",
    "confidence": 0.0,
    "entities": [
      {
        "type": "product_name | product_category | brand | size | pack_size",
        "value": "string",
        "original_value": "string",
        "confidence": 0.0,
        "start_char": 0,
        "end_char": 0
      }
    ],
    "timestamp": 1732134620,
    "details": null,
    "facts": {
      "source": "e5",
      "topk": 5,
      "results": [
        {
          "product_id": "string",
          "product_name": "string",
          "category": "string",
          "score": 0.15,
          "stock_quantity": 108,
          "unit_price": 34.0,
          "status": "active"
        }
      ]
    }
  },
  "context": {
    "messages": [
      {
        "speaker": "Customer | Bot",
        "text": "string",
        "timestamp": 1732134001
      }
    ],
    "context_size": 10
  },
  "metadata": {
    "message_id": "msg-003",
    "received_at": 1761149999000,
    "e5_status": 200
  }
}
```

### Response body

```json
{
  "user_id": "uuid-or-user-id",
  "answer_text": "ข้อความตอบกลับ (พร้อมส่งให้ลูกค้า)",
  "timestamp": 1732134620
}
```

ระบบนี้คือ layer ทำให้คำตอบเป็นภาษาคน / โทนที่เราคุมได้ โดยอาศัย intent+facts+context

---

## 5. Monitor App (Dashboard)

URL:

```txt
https://[Pod id]-8006.proxy.runpod.net/
```

สิ่งที่เห็นบนหน้าเว็บ:

* สถานะของ NLU API และ Composer API

  * OK / ERROR / DOWN
  * model name
  * uptime (sec)
  * total requests
  * total errors
  * latency (avg / min / max ms)
  * last_error (ล่าสุดถ้ามี)
* ตาราง Recent Requests (ของแต่ละ service)

  * เวลา
  * status (`ok` / `error`)
  * latency ของคำขอนั้น (ms)
  * **NLU เท่านั้น:** callback status ต่อ request

    * `pending` / `sent (200)` / `failed (4xx/5xx)` / `error` / `skipped`
  * ปุ่มเปิดดู JSON:

    * Input (request payload ที่รับเข้า)
    * Response (payload ที่ตอบออก)

หน้าเว็บ auto-refresh ทุก 5 วินาที แต่มีปุ่ม Stop Auto/Start Auto ด้วย

> สถิติทั้งหมดเก็บ in-memory ไม่ลงดิสก์
> ถ้าคุณรีสตาร์ท service ตัวเลขจะรีเซ็ต

---

## 6. Debug / Dev Notes

### Health check endpoints

ใช้เช็คสภาพ service ตรง ๆ (ไม่ผ่านหน้าเว็บก็ได้)

* NLU:
  `GET https://[Pod id]-8000.proxy.runpod.net/health`

* Composer:
  `GET https://[Pod id]-8002.proxy.runpod.net/health`

สิ่งที่จะได้ (ตัวอย่างโครงสร้าง):

```json
{
  "service": "nlu_api",
  "ok": true,
  "model_loaded": true,
  "model_name": "Qwen/Qwen3-4B",
  "callback_set": true,
  "uptime_sec": 180,
  "counters": {
    "requests": 5,
    "errors": 1
  },
  "latency_ms": {
    "avg": 45.12,
    "max": 88.33,
    "min": 30.77
  },
  "last_error": null
}
```

### Stats endpoints

ใช้ดู log request ล่าสุดเป็นรายการดิบ (สิ่งเดียวที่หน้าเว็บดึงไปแสดง)

* NLU:
  `GET https://[Pod id]-8000.proxy.runpod.net/stats`

* Composer:
  `GET https://[Pod id]-8002.proxy.runpod.net/stats`

ตัวอย่างโครงสร้าง:

```json
{
  "recent_requests": [
    {
      "req_id": 3,
      "start_ms": 1732135000123,
      "status": "ok",
      "latency_ms": 41.22,
      "callback": { "status": "sent", "status_code": 200 },
      "input": { ...original request JSON... },
      "response": { ...response JSON... }
    }
  ],
  "summary": {
    "requests": 5,
    "errors": 1,
    "avg_latency_ms": 45.12,
    "max_latency_ms": 88.33,
    "min_latency_ms": 30.77
  }
}
```

---

## 7. Cleaning up model cache (ถ้า storage เต็ม)

ฮาร์ดแวร์ RunPod disk มันไม่ได้เยอะมาก โดยเฉพาะถ้าคุณโหลดโมเดลหลายรอบ HuggingFace cache จะเยอะมาก
วิธีเคลียร์:

เช็คขนาด cache:

```bash
du -sh ~/.cache/huggingface
```

เคลียร์ pip cache:

```bash
pip cache purge
```

เคลียร์ huggingface hub cache (ระวัง: โหลดโมเดลใหม่ทีหลังจะช้าขึ้นรอบแรก):

```bash
rm -rf ~/.cache/huggingface/hub
```

---

