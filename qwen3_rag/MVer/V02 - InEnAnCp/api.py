# api.py
import os
import uvicorn
from fastapi import FastAPI, Response, status
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List

# สมมติว่า qwen3_core อยู่ใน path ที่ import ได้
from qwen3_core.nlu import Qwen3NLU, NLUGenerateConfig, NLUResult

### ปรับปรุง: 1. Schema สำหรับ Input (ตรงกับที่กำหนดแล้ว) ###
class NLURequest(BaseModel):
    """Schema สำหรับ Input JSON ที่รับเข้ามา"""
    message_id: str = Field(..., description="Unique ID for the message.", example="a-b-c-d-1234")
    user_id: str = Field(..., description="User identifier.", example="U12345678")
    text: str = Field(..., description="The user's raw text input.", example="สั่งรุ่น A หน่อยครับ")
    timestamp: int = Field(..., description="Unix timestamp of the message.", example=1678886400)

### ปรับปรุง: 2. Schema สำหรับ Output ให้ตรงกับข้อกำหนดใหม่ ###
class EntityResponse(BaseModel):
    type: str
    value: str
    original_value: str
    confidence: float
    start_char: int
    end_char: int

class NLUResponse(BaseModel):
    intent: str
    confidence: float
    entities: List[EntityResponse]
    message_id: str
    input_text: str
    user_id: str
    timestamp: int
    details: Optional[str] = None # <--- ✅ เพิ่ม field นี้เข้าไป

# --- 3. การตั้งค่าและโหลดโมเดล (Global Scope) ---
MODEL_NAME = "Qwen/Qwen3-4B" # ใช้ 4B ตามที่กำหนด
# ปรับ config ให้ตรงกับใน nlu.py เพื่อความสอดคล้อง
GEN_CONFIG = NLUGenerateConfig(temperature=0.01, max_new_tokens=768, seed=42)
HF_TOKEN = os.environ.get("HF_TOKEN")

nlu_engine = None
try:
    print(f"Loading NLU model: {MODEL_NAME}...")
    nlu_engine = Qwen3NLU(
        model_name=MODEL_NAME, 
        gen_cfg=GEN_CONFIG, 
        hf_token=HF_TOKEN
    )
    print("NLU model loaded successfully. ✅")
except Exception as e:
    print(f"🚨 FATAL ERROR loading NLU model: {e}")
    
app = FastAPI(
    title="Qwen3 NLU API", 
    description="Endpoint for Intent and Entity Extraction using Qwen3."
)

# --- 4. Endpoint Definition ---
@app.post("/nlu/extract", response_model=List[NLUResponse])
async def extract_nlu_data(request: NLURequest, response: Response):
    """
    Accepts user message and returns the NLU extraction result in a list.
    """
    if nlu_engine is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        # ตอนนี้ error_response จะตรงกับ NLUResponse model แล้ว
        error_response = {
            "intent": "error",
            "confidence": 1.0,
            "entities": [],
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": request.timestamp,
            "details": "NLU model is not available."
        }
        return [error_response]

    try:
        # เรียกใช้ NLU core logic
        result: NLUResult = nlu_engine.run(user_text=request.text)
        
        ### ปรับปรุง: 5. สร้าง Response ตามรูปแบบที่ต้องการ (เพิ่ม user_id, timestamp) ###
        formatted_result = {
            "intent": result.get("intent", "unknown"), 
            "confidence": result.get("confidence", 0.5),
            "entities": result.get("entities", []),
            "message_id": request.message_id,
            "input_text": request.text, 
            "user_id": request.user_id, 
            "timestamp": request.timestamp,
            "details": None # ใส่เป็น None ในกรณีที่สำเร็จ
        }
        
        return [formatted_result]
        
    except Exception as e:
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        # ตอนนี้ error_response จะตรงกับ NLUResponse model แล้ว
        error_response = {
            "intent": "error",
            "confidence": 1.0,
            "entities": [],
            "message_id": request.message_id,
            "input_text": request.text,
            "user_id": request.user_id,
            "timestamp": request.timestamp,
            "details": f"Internal NLU processing error: {str(e)}"
        }
        return [error_response]

# --- 5. Main Entry Point ---
if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, log_level="info", reload=True)