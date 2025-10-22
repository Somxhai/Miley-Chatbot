# api.py
import os
import uvicorn
import httpx # <--- 1. เพิ่ม Library สำหรับ Async HTTP requests
from fastapi import FastAPI, Response, status, BackgroundTasks # <--- 2. เพิ่ม BackgroundTasks
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List

# สมมติว่า qwen3_core อยู่ใน path ที่ import ได้
from qwen3_core.nlu import Qwen3NLU, NLUGenerateConfig, NLUResult

### 1. Schema สำหรับ Input (เหมือนเดิม) ###
class NLURequest(BaseModel):
    """Schema สำหรับ Input JSON ที่รับเข้ามา"""
    message_id: str = Field(..., description="Unique ID for the message.", example="a-b-c-d-1234")
    user_id: str = Field(..., description="User identifier.", example="U12345678")
    text: str = Field(..., description="The user's raw text input.", example="สั่งรุ่น A หน่อยครับ")
    timestamp: int = Field(..., description="Unix timestamp of the message.", example=1678886400)

### 2. Schema สำหรับ Output (เหมือนเดิม) ###
# Schema นี้ตรงกับ "Body" ที่คุณต้องการ POST พอดี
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
    details: Optional[str] = None

# --- 3. การตั้งค่าและโหลดโมเดล ---
MODEL_NAME = "Qwen/Qwen3-4B"
GEN_CONFIG = NLUGenerateConfig(temperature=0.01, max_new_tokens=768, seed=42)
HF_TOKEN = os.environ.get("HF_TOKEN")

# --- 4. เพิ่มการตั้งค่า Callback URL ---
CALLBACK_URL = os.environ.get("CALLBACK_URL")
if CALLBACK_URL:
    print(f"✅ Callback URL: POST results to {CALLBACK_URL}")
else:
    print("⚠️ Callback URL not set. (Set CALLBACK_URL env var to enable)")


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


# --- 5. เพิ่ม Helper Function สำหรับ POST Callback ---
async def post_result_to_callback(data: Dict[str, Any]):
    """
    (Fire-and-forget) POSTs the NLU result to the configured CALLBACK_URL.
    """
    if not CALLBACK_URL:
        return # ไม่ต้องทำอะไร ถ้าไม่ได้ตั้งค่า URL

    try:
        # ใช้ timeout สั้นๆ เพื่อไม่ให้ background task ค้างนาน
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                CALLBACK_URL,
                json=data, # data คือ dict ที่มี schema ตรงกับ NLUResponse
                headers={"Content-Type": "application/json"}
            )
            
            # (Optional) Log ถ้า callback ล้มเหลว
            if response.status_code >= 400:
                print(f"🚨 Callback POST failed to {CALLBACK_URL}: {response.status_code}")
                
    except httpx.RequestError as e:
        print(f"🚨 Callback POST error to {CALLBACK_URL}: {e}")
    except Exception as e:
        print(f"🚨 An unexpected error occurred in post_result_to_callback: {e}")


# --- 6. แก้ไข Endpoint Definition ---
@app.post("/nlu/extract", response_model=List[NLUResponse])
async def extract_nlu_data(
    request: NLURequest, 
    response: Response,
    background_tasks: BackgroundTasks # <--- 6.1 เพิ่ม BackgroundTasks
):
    """
    Accepts user message, returns NLU result, 
    and POSTs the result to the callback URL in the background.
    """
    
    if nlu_engine is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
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
        # 6.2 สั่งให้ POST error_response ไปข้างหลัง
        background_tasks.add_task(post_result_to_callback, error_response)
        return [error_response]

    try:
        # เรียกใช้ NLU core logic
        result: NLUResult = nlu_engine.run(user_text=request.text)
        
        formatted_result = {
            "intent": result.get("intent", "unknown"), 
            "confidence": result.get("confidence", 0.5),
            "entities": result.get("entities", []),
            "message_id": request.message_id,
            "input_text": request.text, 
            "user_id": request.user_id, 
            "timestamp": request.timestamp,
            "details": None 
        }
        
        # 6.3 สั่งให้ POST formatted_result ไปข้างหลัง
        background_tasks.add_task(post_result_to_callback, formatted_result)
        return [formatted_result]
        
    except Exception as e:
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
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
        # 6.4 สั่งให้ POST error_response ไปข้างหลัง
        background_tasks.add_task(post_result_to_callback, error_response)
        return [error_response]

# --- 7. Main Entry Point (เหมือนเดิม) ---
if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, log_level="info", reload=True)