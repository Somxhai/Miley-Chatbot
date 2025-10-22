# composer_core/composer.py

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Literal
from pydantic import BaseModel, Field

import torch
# สมมติว่า qwen3_core.utils อยู่ใน path ที่ import ได้
from qwen3_core.utils import load_qwen, generate_text

# -------- 1. Pydantic Schemas (Input) --------
# สร้าง Schema ที่ซับซ้อนตามที่คุณกำหนดมา

class Entity(BaseModel):
    type: str
    value: str
    original_value: str
    confidence: float
    start_char: int
    end_char: int

class FactsResult(BaseModel):
    product_id: str
    product_name: str
    category: str
    score: float
    stock_quantity: int
    unit_price: float
    status: str

class Facts(BaseModel):
    source: str
    topk: int
    results: List[FactsResult]

class InputData(BaseModel):
    intent: str
    input_text: str
    confidence: float
    entities: List[Entity]
    timestamp: int
    details: Optional[Any] = None
    facts: Facts # <--- ข้อมูลจาก E5 retriever

class ContextMessage(BaseModel):
    speaker: Literal["Customer", "Bot"]
    text: str
    timestamp: int

class Context(BaseModel):
    messages: List[ContextMessage]
    context_size: int

class Metadata(BaseModel):
    message_id: str
    received_at: int
    e5_status: int

class ComposerRequest(BaseModel):
    """
    Schema สำหรับ Input JSON ทั้งหมดที่ Composer รับเข้ามา
    """
    user_id: str
    input: InputData
    context: Context
    metadata: Metadata


# -------- 2. System Prompt --------

# Prompt นี้เป็นภาษาอังกฤษ (ตามที่คุณระบุ) แต่บังคับให้ตอบเป็นภาษาไทย
DEFAULT_SYSTEM_PROMPT = """You are a helpful, polite, and natural-sounding AI assistant for a retail store.
Your ONLY task is to compose a single, concise answer in **Thai**.

You must answer the "Latest User Question" based on the provided "Evidence" and "Conversation History".

RULES:
1.  **ALWAYS answer in Thai.**
2.  Be natural and conversational, not robotic.
3.  Use the "Evidence" data (product name, price, stock) to answer.
4.  If "Evidence" is empty (No products found), politely state that you cannot find the item or promotion.
5.  If the "Intent" is 'smalltalk', just respond naturally (e.g., "สวัสดีค่ะ").
6.  If the "Intent" is 'promotion' and "Evidence" has items, mention the items as part of the promotion.
7.  If the "Intent" is 'product_info' and "Evidence" has items, confirm stock/price.
8.  If stock_quantity is 0, state that the item is "สินค้าหมด".
9.  **DO NOT** make up information. Only use the provided data.
10. **Output ONLY the Thai answer text.** No preamble, no explanation, no `Your Answer:` prefix.
"""

# -------- 3. Config --------
@dataclass
class ComposerGenerateConfig:
    """Config สำหรับ Composer (เน้นการสร้างข้อความ)"""
    max_new_tokens: int = 384
    temperature: float = 0.3 # สูงกว่า NLU (0.01) เพื่อภาษาที่ธรรมชาติ
    top_p: float = 0.9
    repetition_penalty: float = 1.05
    seed: Optional[int] = 42

# -------- 4. Core Composer Class --------
class Qwen3Composer:
    
    def __init__(
        self,
        model_name: str,
        tokenizer=None,
        model=None,
        gen_cfg: Optional[ComposerGenerateConfig] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        hf_token: Optional[str] = None,
    ) -> None:
        self.system_prompt = system_prompt
        self.gen_cfg = gen_cfg or ComposerGenerateConfig()

        if tokenizer is None or model is None:
            if hasattr(self, 'model') and self.model is not None: del self.model
            if hasattr(self, 'tokenizer') and self.tokenizer is not None: del self.tokenizer
            if torch.cuda.is_available(): torch.cuda.empty_cache()
            
            print(f"[Qwen3Composer] Loading tokenizer and model: {model_name}...")
            self.tokenizer, self.model = load_qwen(model_name, hf_token=hf_token)
            print(f"[Qwen3Composer] Model loaded.")
        else:
            self.tokenizer, self.model = tokenizer, model

    def _gen(self, prompt: str) -> str:
        """Internal generate helper"""
        cfg = asdict(self.gen_cfg)
        cfg["do_sample"] = cfg["temperature"] > 1e-5
        
        # ใช้ generate_text จาก qwen3_core.utils
        text, _ms = generate_text(self.model, self.tokenizer, prompt, cfg)
        
        # ทำความสะอาด output - ลบ prompt ที่ model อาจจะทวนออกมา
        if text.startswith(prompt):
            text = text[len(prompt):]
        
        # Qwen-Instruct มักจะจบด้วย <|im_end|>
        text = text.split("<|im_end|>")[0].strip()
        
        return text

    def _build_prompt(self, request: ComposerRequest) -> str:
        """
        หัวใจสำคัญ: แปลง JSON Request ที่ซับซ้อนให้เป็น Prompt ที่ LLM อ่านง่าย
        """
        prompt_parts = [self.system_prompt, "\n"]

        # --- 1. Conversation History ---
        prompt_parts.append("## Conversation History")
        if request.context.messages:
            for msg in request.context.messages:
                prompt_parts.append(f"{msg.speaker}: {msg.text}")
        else:
            prompt_parts.append("(No history)")
        prompt_parts.append("\n")

        # --- 2. Evidence (Product Data) ---
        prompt_parts.append("## Evidence (Product Data from E5 Retriever)")
        if request.input.facts.results:
            for item in request.input.facts.results:
                stock_status = "สินค้าหมด" if item.stock_quantity == 0 else f"{item.stock_quantity} ชิ้น"
                prompt_parts.append(
                    f"- Product: {item.product_name}, Price: {item.unit_price} บาท, Stock: {stock_status}"
                )
        else:
            prompt_parts.append("(No products found)")
        prompt_parts.append("\n")

        # --- 3. Task ---
        prompt_parts.append("## Task")
        prompt_parts.append(f"Intent: {request.input.intent}")
        # คำถามล่าสุด (จาก context หรือ input ก็ได้ แต่ input_text คือตัวเดียวกับ context สุดท้าย)
        prompt_parts.append(f"Latest User Question: {request.input.input_text}")
        
        # --- 4. GO! ---
        # นี่คือ "magic word" ที่บอกให้โมเดลเริ่มตอบ
        prompt_parts.append("\nYour Answer (in Thai):")
        
        return "\n".join(prompt_parts)

    def run(self, request: ComposerRequest) -> str:
        """
        Run one Composer pass:
         1) Build the complex prompt from the request object.
         2) Generate text.
         3) Clean and return the text.
        """
        
        # 1. สร้าง Prompt
        prompt = self._build_prompt(request)
        
        # (สำหรับ Debug)
        # print("------- COMPOSER PROMPT -------")
        # print(prompt)
        # print("-------------------------------")
        
        # 2. เรียก Model
        answer_text = self._gen(prompt)
        
        # 3. ทำความสะอาดขั้นสุดท้าย (เผื่อโมเดลแถมอะไรมา)
        if not answer_text:
            return "ขออภัยค่ะ ฉันไม่เข้าใจคำถาม"
            
        return answer_text.strip()