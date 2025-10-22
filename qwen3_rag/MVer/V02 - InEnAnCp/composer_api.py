# composer_api.py
import os
import uvicorn
from fastapi import FastAPI, Response, status
from pydantic import BaseModel
from typing import Optional

# สมมติว่า qwen3_core และ composer_core อยู่ใน path ที่ import ได้
from composer_core.composer import Qwen3Composer, ComposerGenerateConfig, ComposerRequest

# --- 1. การตั้งค่าและโหลดโมเดล (Global Scope) ---

MODEL_NAME = os.environ.get("COMPOSER_MODEL_NAME", "Qwen/Qwen3-4B-Instruct-2507")
HF_TOKEN = os.environ.get("HF_TOKEN")

# Config สำหรับ Composer (โทนธรรมชาติ แต่ยังคุมได้)
GEN_CONFIG = ComposerGenerateConfig(
    temperature=0.3,
    max_new_tokens=384,
    top_p=0.9,
    seed=42,
)

composer_engine: Optional[Qwen3Composer] = None
try:
    print(f"Loading Composer model: {MODEL_NAME}...")
    composer_engine = Qwen3Composer(
        model_name=MODEL_NAME,
        gen_cfg=GEN_CONFIG,
        hf_token=HF_TOKEN,
    )
    print("Composer model loaded successfully. ✅")
except Exception as e:
    print(f"🚨 FATAL ERROR loading Composer model: {e}")

app = FastAPI(
    title="Qwen3 Answer Composer API",
    description="Endpoint for composing answers based on NLU, Facts, and Context."
)

# --- 2. Pydantic Schema สำหรับ Output ---
class ComposerResponse(BaseModel):
    user_id: str
    answer_text: str
    timestamp: int

# --- 3. Endpoint Definition ---
@app.post("/composer/generate", response_model=ComposerResponse)
async def generate_answer(request: ComposerRequest, response: Response):
    # Accepts NLU, Facts, and Context, and returns a composed answer.
    if composer_engine is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ComposerResponse(
            user_id=request.user_id,
            answer_text="ขออภัยค่ะ ขณะนี้ระบบขัดข้อง โปรดลองใหม่อีกครั้ง",
            timestamp=request.input.timestamp,
        )

    try:
        answer_text = composer_engine.run(request)

        # กัน null/ว่าง แบบกันตาย
        if not answer_text or not answer_text.strip():
            response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
            return ComposerResponse(
                user_id=request.user_id,
                answer_text="ขออภัยค่ะ เกิดข้อผิดพลาดในการประมวลผลคำตอบ (code: P1-empty)",
                timestamp=request.input.timestamp,
            )

        return ComposerResponse(
            user_id=request.user_id,
            answer_text=answer_text.strip(),
            timestamp=request.input.timestamp,  # ยึด timestamp จาก input
        )
    except Exception as e:
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        return ComposerResponse(
            user_id=request.user_id,
            answer_text=f"ขออภัยค่ะ เกิดข้อผิดพลาดภายใน: {str(e)}",
            timestamp=request.input.timestamp,
        )

# --- 4. Main Entry Point ---
if __name__ == "__main__":
    uvicorn.run("composer_api:app", host="0.0.0.0", port=8002, log_level="info", reload=True)
