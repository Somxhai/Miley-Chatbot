# composer_api.py
import os
import uvicorn
from fastapi import FastAPI, Response, status
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List

# สมมติว่า qwen3_core และ composer_core อยู่ใน path ที่ import ได้
from qwen3_core.utils import load_qwen, generate_text # ใช้ utils ร่วมกับ NLU
from composer_core.composer import Qwen3Composer, ComposerGenerateConfig, ComposerRequest

# --- 1. การตั้งค่าและโหลดโมเดล (Global Scope) ---

# 💡 แนะนำอย่างยิ่งให้ใช้ 7B-Instruct สำหรับงาน Composer
MODEL_NAME = os.environ.get("COMPOSER_MODEL_NAME", "Qwen/Qwen3-8B") 
HF_TOKEN = os.environ.get("HF_TOKEN")

# Config สำหรับ Composer (เน้นสร้างสรรค์ มากกว่า NLU ที่เน้นแม่นยำ)
GEN_CONFIG = ComposerGenerateConfig(
    temperature=0.3, # เพิ่ม temp เล็กน้อยเพื่อให้ภาษาธรรมชาติ
    max_new_tokens=384, # เผื่อคำตอบยาว
    top_p=0.9,
    seed=42
)

composer_engine = None
try:
    print(f"Loading Composer model: {MODEL_NAME}...")
    # ใช้ Qwen3Composer class ใหม่
    composer_engine = Qwen3Composer(
        model_name=MODEL_NAME, 
        gen_cfg=GEN_CONFIG, 
        hf_token=HF_TOKEN
    )
    print("Composer model loaded successfully. ✅")
except Exception as e:
    print(f"🚨 FATAL ERROR loading Composer model: {e}")
    
app = FastAPI(
    title="Qwen3 Answer Composer API", 
    description="Endpoint for composing answers based on NLU, Facts, and Context."
)

# --- 2. Pydantic Schema สำหรับ Output ---
# (Input Schema อยู่ใน composer_core/composer.py แล้ว)
class ComposerResponse(BaseModel):
    user_id: str
    answer_text: str
    timestamp: int

# --- 3. Endpoint Definition ---
@app.post("/composer/generate", response_model=ComposerResponse)
async def generate_answer(request: ComposerRequest, response: Response):
    """
    Accepts NLU, Facts, and Context, and returns a composed answer.
    """
    if composer_engine is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        # สร้างคำตอบ error มาตรฐาน
        return ComposerResponse(
            user_id=request.user_id,
            answer_text="ขออภัยค่ะ ขณะนี้ระบบขัดข้อง โปรดลองใหม่อีกครั้ง",
            timestamp=request.input.timestamp
        )

    try:
        # 1. เรียกใช้ Composer core logic
        # ส่ง request ทั้งก้อนเข้าไป
        answer_text = composer_engine.run(request)
        
        # 2. สร้าง Response ตามรูปแบบ
        formatted_result = ComposerResponse(
            user_id=request.user_id,
            answer_text=answer_text,
            timestamp=request.input.timestamp # ใช้ timestamp ของ input ล่าสุด
        )
        
        return formatted_result
        
    except Exception as e:
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        # สร้างคำตอบ error เมื่อ generation ล้มเหลว
        return ComposerResponse(
            user_id=request.user_id,
            answer_text=f"ขออภัยค่ะ เกิดข้อผิดพลาดภายใน: {str(e)}",
            timestamp=request.input.timestamp
        )

# --- 4. Main Entry Point ---
if __name__ == "__main__":
    # รันคนละ port กับ NLU API (เช่น 8001)
    uvicorn.run("composer_api:app", host="0.0.0.0", port=8001, log_level="info", reload=True)