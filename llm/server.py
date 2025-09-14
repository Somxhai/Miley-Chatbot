# server.py — Qwen3-8B API Server for RunPod
from fastapi import FastAPI
from pydantic import BaseModel
from transformers import AutoModelForCausalLM, AutoTokenizer
import logging
import torch
import uvicorn
import os

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Qwen3-8B API for Rasa",
    description="API to generate human-like text from structured data. Optimized for Rasa NLG.",
    version="1.0.0"
)

# โหลดโมเดล (รันครั้งเดียวตอนเริ่มเซิร์ฟเวอร์)
print("🚀 Loading Qwen3-8B-Instruct...")

model_name = "Qwen/Qwen3-8B-Instruct"

tokenizer = AutoTokenizer.from_pretrained(model_name)
model = AutoModelForCausalLM.from_pretrained(
    model_name,
    torch_dtype=torch.bfloat16,  # ใช้ bfloat16 เพื่อประหยัด VRAM + ความเร็ว
    device_map="auto",           # กระจายโหลดอัตโนมัติ
    trust_remote_code=True       # จำเป็นสำหรับ Qwen
)

print("✅ Model loaded successfully!")


class GenerateRequest(BaseModel):
    prompt: str
    max_tokens: int = 512
    # ตั้งเป็น 0.0 เพื่อให้คำตอบ deterministic (เหมาะกับ Rasa)
    temperature: float = 0.0


@app.post("/generate")
async def generate(request: GenerateRequest):
    logging.info(f'Prompt: {request.prompt[:100]}')

    try:
        messages = [
            {"role": "user", "content": request.prompt}
        ]
        text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True
        )

        # tokenize
        model_inputs = tokenizer(
            [text], return_tensors="pt", truncation=True, max_length=4096).to(model.device)

        # generate
        generated_ids = model.generate(
            **model_inputs,
            max_new_tokens=request.max_tokens,
            temperature=request.temperature,
            repetition_penalty=1.1,
            do_sample=False if request.temperature == 0.0 else True,
            pad_token_id=tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id,
        )

        # ตัด input ออก เหลือเฉพาะ output
        generated_ids = [
            output_ids[len(input_ids):] for input_ids, output_ids in zip(model_inputs.input_ids, generated_ids)
        ]

        # decode
        response = tokenizer.batch_decode(
            generated_ids, skip_special_tokens=True)[0]
        logging.info(f'Response: {response[:100]}')

        return {
            "response": response.strip(),
            "success": True
        }

    except Exception as e:
        return {
            "response": "ขออภัยค่ะ ระบบขัดข้องชั่วคราว",
            "success": False,
            "error": str(e)
        }

# เริ่มเซิร์ฟเวอร์ (RunPod จะรันอันนี้อัตโนมัติถ้าตั้ง Entrypoint ไว้)
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
