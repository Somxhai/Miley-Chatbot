
---

# เลือก `model_name` สำหรับ Qwen3

ไฟล์นี้ช่วยตัดสินใจว่าจะตั้งค่า `model_name` เป็นรุ่นใดใน `config.yaml` ให้เหมาะกับงานและทรัพยากร (เช่น NVIDIA A40 48GB)

---

## สรุปสั้น (แนะนำเริ่มต้น)

* **MVP / เบา เร็ว ทดสอบ:** `Qwen/Qwen3-1.8B`
* **โปรดักชันเบา-กลาง (แชทสินค้าไทย):** `Qwen/Qwen3-4B-Instruct-2507`
* **คุณภาพสูงขึ้น (มี VRAM พอ):** `Qwen/Qwen3-8B` *(หรือ `Qwen/Qwen3-8B-FP8` เพื่อลด VRAM)*
* **ต้อง reasoning เพิ่ม:** `Qwen/Qwen3-4B-Thinking-2507` (หรือขยับไป 8B)
* **ฝั่ง RAG/ฝังเวกเตอร์:** แยกใช้ *embedding model* (เช่น E5 / Qwen3-Embedding) สำหรับ retrieval

> สำหรับ A40 48GB: รุ่น **4B** และ **8B** ใช้งานสบายมากใน FP16/BF16

---

## รายการรุ่นที่แนะนำ

### กลุ่ม Text (ทั่วไป/สำหรับแชท)

* `Qwen/Qwen3-0.6B` – เบามาก เหมาะ demo/CI
* `Qwen/Qwen3-1.8B` – เบา + คุณภาพขึ้นจาก 0.6B
* `Qwen/Qwen3-4B` – กลาง ๆ
* `Qwen/Qwen3-4B-Instruct-2507` – **จูนสำหรับคำสั่ง/แชท** (แนะนำ)
* `Qwen/Qwen3-4B-Thinking-2507` – โฟกัส reasoning มากขึ้น
* `Qwen/Qwen3-8B` – คุณภาพสูงขึ้น เหมาะแชทจริงจัง
* `Qwen/Qwen3-8B-FP8` – ความละเอียดต่ำลงเพื่อประหยัด VRAM/เพิ่มความเร็ว (คุณภาพอาจดรอปเล็กน้อย)

### กลุ่มขนาดใหญ่ (ต้องทรัพยากรมาก)

* `Qwen/Qwen3-30B-A3B-Instruct-2507`
* `Qwen/Qwen3-Next-80B-A3B-Instruct`

> โดยทั่วไปไม่แนะนำถ้าใช้การ์ดเดี่ยว เช่น A40 ใบเดียว

### กลุ่ม Multimodal (ภาพ/ข้อความ)

* `Qwen/Qwen3-VL-30B-A3B-Instruct`
* `Qwen/Qwen3-Omni-30B-A3B-Instruct`

### กลุ่ม Embedding (ใช้กับ Vector DB)

* `intfloat/multilingual-e5-small` (ที่คุณใช้อยู่ฝั่ง retrieval)
* `Qwen/Qwen3-Embedding-0.6B` / `Qwen/Qwen3-Embedding-8B` (หากอยากอยู่ในตระกูลเดียว)

> หมายเหตุ: **โมเดล LLM สำหรับตอบ (Composer/NLU)** ควรแยกจาก **โมเดล Embedding** เสมอ

---

## ประมาณการ VRAM (คร่าว ๆ)

| รุ่น | FP16/BF16 (เดี่ยว) | FP8 / 8-bit |
| ---- | -----------------: | ----------: |
| 1.8B |            ~4–6 GB |     ~3–4 GB |
| 4B   |          ~10–12 GB |     ~6–8 GB |
| 8B   |          ~18–22 GB |   ~10–14 GB |

> ตัวเลขเป็นแนวทางคร่าว ๆ ขึ้นกับ batch size, `max_new_tokens`, และสแตกของไลบรารี

---

## ตัวอย่างตั้งค่าใน `config.yaml`

### เริ่มต้นแบบเบา

```yaml
model_name: "Qwen/Qwen3-1.8B"
```

### สำหรับแชทสินค้า (Instruct, ภาษาไทยดี)

```yaml
model_name: "Qwen/Qwen3-4B-Instruct-2507"
```

### ต้องการคุณภาพสูงขึ้น (A40 ไหว)

```yaml
model_name: "Qwen/Qwen3-8B"
```

### เน้นเร็ว/ประหยัด VRAM (คุณภาพลดเล็กน้อย)

```yaml
model_name: "Qwen/Qwen3-8B-FP8"
```

> หากรุ่นใด *require* การยอมรับ license ใน Hugging Face ให้ตั้ง `HF_TOKEN` ใน environment

---

## คำแนะนำการใช้งานร่วมกับโค้ด

* ในโค้ดโหลดโมเดล เราตั้งค่า:

  * `device_map="auto"`
  * `torch_dtype=torch.float16` *(หรือ `bfloat16` หากรองรับ)*
* ปรับพารามิเตอร์ใน `config.yaml`:

  * **NLU** → `temperature` ต่ำ (`0.0–0.2`) เพื่อให้ JSON คงเส้นคงวา
  * **Composer** → `temperature` กลาง (`0.3–0.5`) เพื่อภาษาเป็นธรรมชาติ
  * จำกัด `max_new_tokens` ให้เหมาะกับ latency ของงานจริง (LINE ควร <2–3 วินาที)

---

## วิธีสลับรุ่น (Workflow)

1. แก้ `config.yaml` → `model_name: "<รุ่นที่ต้องการ>"`
2. (ถ้าต้อง) เซ็ต `HF_TOKEN` และยอมรับ license ใน Hugging Face
3. อุ่นโมเดลครั้งแรก (จะช้ากว่า) – แนะนำตั้งค่าแคช:

   * `HF_HOME=/runpod-volume/.cache/huggingface`
   * `TRANSFORMERS_CACHE=/runpod-volume/.cache/huggingface/hub`
4. ทดสอบผ่าน:

   * `python nlu_extractor.py --text "..."`
   * `python answer_composer.py --intent ... --entities ... --evidence ...`
5. ตรวจ latency/หน่วยความจำ แล้วจูน `max_new_tokens`, `temperature`, หรือสลับรุ่น

---


## ปัญหาที่พบบ่อย

* **โหลดโมเดลช้า/ดาวน์โหลดซ้ำ:** ยังไม่ได้ชี้แคชไปที่ volume ถาวร → ตั้ง `HF_HOME` / `TRANSFORMERS_CACHE`
* **OOM (หน่วยความจำไม่พอ):** ลดรุ่น/ใช้ FP8/8-bit, ลด `max_new_tokens`
* **โมเดลไม่โหลด (403):** ยังไม่ยอมรับ license หรือไม่ได้ตั้ง `HF_TOKEN`

---

