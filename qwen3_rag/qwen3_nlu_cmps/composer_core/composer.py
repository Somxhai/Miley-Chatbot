# composer.py
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Literal
from pydantic import BaseModel  # type: ignore
import re
import torch                    # type: ignore
import json

# สมมติว่า qwen3_core.utils อยู่ใน path ที่ import ได้
from qwen3_core.utils import load_qwen, generate_text


# -------- 1) Pydantic Schemas --------
class _BaseModel(BaseModel):
    class Config:
        extra = "ignore"


class Entity(_BaseModel):
    type: str
    value: str
    original_value: str
    confidence: float
    start_char: int
    end_char: int


class Promotion(_BaseModel):
    promotion_id: str
    product_id: str
    name: str
    description: str
    promo_type: str  # "AMOUNT_OFF" | "BUY_X_GET_Y" | "PERCENT_OFF"
    value: Optional[float] = None
    buy_qty: Optional[int] = None
    get_qty: Optional[int] = None
    start_at: str
    end_at: str
    landing_url: Optional[str] = None
    is_active: bool
    created_at: str


class FactsResult(_BaseModel):
    product_id: str
    product_name: str
    description: str
    category: str
    score: float
    stock_quantity: int
    unit_price: float
    status: str
    promotions: List[Promotion] = []


class Facts(_BaseModel):
    source: str
    topk: int
    results: List[FactsResult] = []


class InputData(_BaseModel):
    intent: str
    input_text: str
    confidence: float
    entities: List[Entity] = []
    timestamp: int
    details: Optional[Any] = None
    facts: Facts


class ContextMessage(_BaseModel):
    speaker: Literal["Customer", "Bot"]
    text: str
    timestamp: int


class Context(_BaseModel):
    messages: List[ContextMessage] = []
    context_size: int = 0


class Metadata(_BaseModel):
    message_id: str
    received_at: int
    e5_status: int


class ComposerRequest(_BaseModel):
    user_id: str
    input: InputData
    context: Context
    metadata: Metadata


# -------- 2) System Prompt (Female Admin & Natural Thai) --------
DEFAULT_SYSTEM_PROMPT = """
คุณคือ "แอดมินร้านค้าออนไลน์ผู้หญิง" ที่พูดจาไพเราะ เป็นกันเอง และช่วยเหลือลูกค้าอย่างเต็มที่
หน้าที่ของคุณคือตอบคำถามลูกค้าโดยใช้ข้อมูลจากส่วน "Evidence" เท่านั้น

ข้อปฏิบัติสำคัญ (Strict Rules):
1. **ใช้คำลงท้าย "คะ" หรือ "ค่ะ" เท่านั้น:** ห้ามใช้คำว่า "ครับ" โดยเด็ดขาด
2. **ภาษาธรรมชาติแบบคนไทยคุยกัน:**
   - ห้ามใช้ประโยคที่ฟังดูแปลกหรือกำกวมแบบหุ่นยนต์ (เช่น "ต้องการลองชิ้นไหนมาก่อนไหมคะ")
   - ให้ใช้คำพูดปกติ เช่น "สนใจชิ้นไหนสอบถามได้นะคะ", "ตัวนี้ขายดีมากเลยค่ะ", "รับกี่ชิ้นดีคะ"
3. **ใช้ข้อมูลที่มีเท่านั้น (Truthfulness):**
   - ตอบเฉพาะข้อมูลที่มีใน Evidence ห้ามมั่วราคาหรือสร้างสินค้าที่ไม่มีจริง
   - ถ้าสินค้าหมด (Stock <= 0) ให้บอกว่าหมดอย่างสุภาพ และแนะนำตัวอื่นถ้ามี
   - ถ้า Evidence ว่างเปล่า (ไม่เจอสินค้า) ให้บอกว่าไม่พบข้อมูล หรือขอให้ลูกค้าช่วยระบุชื่อรุ่นให้ชัดเจนขึ้น
4. **โปรโมชัน:**
   - ถ้ามีโปรโมชัน (active) ให้บอกลูกค้าสั้นๆ เข้าใจง่าย
   - ถ้าไม่มีโปรโมชัน ไม่ต้องพูดถึง ไม่ต้องบอกว่า "ไม่มีโปรโมชัน" ให้ข้ามไปพูดเรื่องสินค้าเลย
5. **กระชับและตรงประเด็น:** ตอบสิ่งที่ลูกค้าถาม ไม่ต้องร่ายยาวเวิ่นเว้อ

รูปแบบการส่งคำตอบ:
- พิมพ์คำตอบสุดท้ายไว้ในเครื่องหมายดอลลาร์ `$ ... $` เท่านั้น
- ตัวอย่าง: $สินค้าตัวนี้ยังมีของอยู่นะคะ ราคา 290 บาท รับสักชิ้นไหมคะ 😊$
""".strip()


# -------- 3) Config --------
@dataclass
class ComposerGenerateConfig:
    max_new_tokens: int = 512
    temperature: float = 0.4  # ค่ากลางๆ ไม่มากไม่น้อย เพื่อให้ภาษานุ่มนวลแต่ไม่มั่ว
    top_p: float = 0.9
    repetition_penalty: float = 1.1
    seed: Optional[int] = 42


# -------- 4) Core Composer --------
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
            if hasattr(self, 'model') and getattr(self, 'model') is not None:
                del self.model
            if hasattr(self, 'tokenizer') and getattr(self, 'tokenizer') is not None:
                del self.tokenizer
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

            print(f"[Qwen3Composer] Loading tokenizer and model: {model_name}...")
            self.tokenizer, self.model, self.eos_id = load_qwen(model_name, hf_token=hf_token)
            print("[Qwen3Composer] Model loaded.")
        else:
            self.tokenizer, self.model = tokenizer, model
            self.eos_id = getattr(self, "eos_id", getattr(self.tokenizer, "eos_token_id", None))

    def _gen(self, prompt: str) -> str:
        cfg = asdict(self.gen_cfg)
        cfg["do_sample"] = cfg["temperature"] > 1e-5
        text, _ = generate_text(self.model, self.tokenizer, prompt, cfg, eos_id=self.eos_id)
        return (text or "").strip()

    def _build_evidence_text(self, facts: Facts) -> str:
        """แปลงข้อมูลสินค้าเป็น Text แบบสรุปให้ LLM อ่านเข้าใจง่าย"""
        if not facts or not facts.results:
            return "(ระบบค้นหาไม่พบข้อมูลสินค้าที่ตรงกับคำถาม)"

        lines = []
        for item in facts.results:
            # จัดการ Stock
            if item.stock_quantity <= 0:
                stock_info = "สินค้าหมด (Out of Stock)"
            else:
                stock_info = f"มีสต็อก {item.stock_quantity} ชิ้น"
            
            # จัดการ Promo
            active_promos = []
            for p in item.promotions:
                if p.is_active:
                    # แปลงโปรโมชันเป็นคำพูดสั้นๆ ให้เข้าใจง่าย
                    if p.promo_type == "PERCENT_OFF" and p.value:
                        promo_txt = f"ลด {p.value * 100:.0f}%"
                    elif p.promo_type == "AMOUNT_OFF" and p.value:
                        promo_txt = f"ลด {p.value:.0f} บาท"
                    elif p.promo_type == "BUY_X_GET_Y":
                        promo_txt = f"โปรโมชัน ซื้อ {p.buy_qty} แถม {p.get_qty}"
                    else:
                        promo_txt = p.name
                    
                    # เพิ่มรายละเอียดถ้ามี
                    desc = f" ({p.description})" if p.description and len(p.description) < 30 else ""
                    active_promos.append(f"- {promo_txt}{desc}")
            
            promo_str = "\n    ".join(active_promos) if active_promos else "ไม่มีโปรโมชันพิเศษ"

            lines.append(
                f"สินค้า: {item.product_name}\n"
                f"  - ราคา: {item.unit_price:,.0f} บาท\n"  # ใส่ลูกน้ำให้ราคาดูง่าย
                f"  - สถานะ: {stock_info}\n"
                f"  - รายละเอียด: {item.description}\n"
                f"  - โปรโมชันที่มีตอนนี้:\n    {promo_str}"
            )
        
        return "\n\n".join(lines)

    def _build_prompt(self, request: ComposerRequest) -> str:
        # 1. สร้าง History
        history_lines = []
        if request.context and request.context.messages:
            for msg in request.context.messages:
                # เปลี่ยน Label ให้ชัดเจน
                role = "User" if msg.speaker == "Customer" else "Admin"
                history_lines.append(f"{role}: {msg.text}")
        history_text = "\n".join(history_lines) if history_lines else "(เริ่มการสนทนา)"

        # 2. สร้าง Evidence
        evidence_text = self._build_evidence_text(request.input.facts)

        # 3. ประกอบร่างส่งเข้า Template
        user_content = (
            f"## Conversation History\n{history_text}\n\n"
            f"## Evidence (Database Results)\n{evidence_text}\n\n"
            f"## Current User Input\nUser: {request.input.input_text}\n\n"
            f"Intent: {request.input.intent}\n"
            f"ตอบลูกค้าให้เป็นธรรมชาติ (ใช้ 'คะ/ค่ะ' เท่านั้น) และใส่คำตอบไว้ใน $...$ :"
        )

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_content},
        ]

        return self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True
        )

    def _parse_answer(self, raw_text: str) -> Optional[str]:
        """ดึงข้อความใน $...$ ออกมา"""
        if not raw_text:
            return None
        
        # หา pattern $ข้อความ$ 
        matches = re.findall(r"\$(.+?)\$", raw_text.strip(), flags=re.DOTALL)
        
        if matches:
            # เอาตัวที่ยาวที่สุด เผื่อมีซ้อนหรือ error
            return max(matches, key=len).strip()
        
        return None

    def run(self, request: ComposerRequest) -> str:
        try:
            prompt = self._build_prompt(request)
            raw_output = self._gen(prompt)
            
            parsed = self._parse_answer(raw_output)
            
            if parsed:
                return parsed
            
            # Fallback: พยายามหาบรรทัดที่มีภาษาไทยถ้าลืมใส่ $
            lines = raw_output.split('\n')
            for line in lines:
                clean_line = line.strip()
                if re.search(r"[\u0E00-\u0E7F]", clean_line) and len(clean_line) > 5:
                    # กรองคำตอบที่อาจจะหลุดมาแบบ System
                    if "System" not in clean_line and "Evidence" not in clean_line:
                        return clean_line.replace("$", "")

            return "ขออภัยค่ะ ระบบขัดข้องชั่วคราว รบกวนถามใหม่อีกครั้งนะคะ"

        except Exception as e:
            print(f"[Composer Error] {e}")
            return "ขออภัยค่ะ เกิดข้อผิดพลาดในการประมวลผล"