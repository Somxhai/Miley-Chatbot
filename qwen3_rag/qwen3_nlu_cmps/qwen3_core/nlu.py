# qwen3_core/nlu.py
"""
Pure-Python NLU module for Qwen3 (intent + entities → JSON).
- Qwen3NLU uses Instruct chat template and a strict output contract.
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, TypedDict

import torch    # type: ignore
from .utils import load_qwen, generate_text, extract_json

# -------- Prompts (tight/strict) --------

DEFAULT_SYSTEM_PROMPT = """You are the NLU engine. Your sole purpose is to classify intent and extract entities as a single, valid JSON object, which you must output inside a function call.
Rules:
- PRIORITY 1: Classify the correct intent from the allowed list.
- Output must be EXACTLY: extract_nlu(<STRICT JSON OBJECT>) and nothing else.
- JSON must be RFC 8259 strict: no trailing commas, double quotes only, no comments.
- Do NOT include any explanation or prose.
- If the user text is unclear, set intent to "unknown" and return "entities": [].
- Be robust to Thai/English mix, typos, slang.
- confidence must be between 0.0 and 1.0.
"""

DEFAULT_DEVELOPER_PROMPT = """
# Task: Classify intent and extract entities based on the rules.
# Output: A single JSON object matching the schema inside extract_nlu(...).

# 1. Allowed Intents (Closed Set)
# product_info: asking about products/brands/sizes (e.g., "มีนมถั่วเหลืองไหม", "โค้ก 1 ลิตร")
# promotion: asking about promos/discounts/coupons (e.g., "มีโปรอะไรบ้าง", "โปรโค้ก 1 แถม 1", "น้ำมันพืชลดราคา")
# smalltalk: greetings/thanks only (e.g., "สวัสดี", "ขอบคุณครับ", "🙌")
# unknown: ambiguous or out of scope (e.g., "เอาแบบเดิมนั่นแหละ")

# 2. Allowed Entity Types
# product_name | product_category | brand | size | price | promotion
#
# - product_name: ชื่อผลิตภัณฑ์เฉพาะเจาะจง เช่น "โค้ก", "เลย์", "แลคตาซอย กล่องเขียว", "น้ำมันพืช"
# - product_category: หมวดสินค้า เช่น "กาแฟเย็น", "ขนมปัง", "เครื่องดื่มชูกำลัง"
# - brand: แบรนด์/ยี่ห้อสินค้า เช่น "Coke", "แลคตาซอย"
# - size: ขนาด/ปริมาตร/ปริมาณ เช่น "1 ลิตร", "250 มล.", "ขนาดใหญ่"
# - price: ราคาที่ผู้ใช้ระบุ เช่น "20 บาท", "ไม่เกิน 50", "ประมาณ 30"
#   * value ต้อง normalize เป็นหนึ่งในรูปแบบ: "=20", "<50", ">30"
#     - "20 บาท"          -> "=20"
#     - "ไม่เกิน 50"      -> "<50"
#     - "ไม่เกินห้าสิบ"   -> "<50" (ถ้ารู้ว่าเป็น 50)
#     - "ประมาณ 30"       -> ">30"
#     - "ราวๆ 30", "สัก 30", "อย่างน้อย 40" -> ">40"
# - promotion: ข้อความที่สื่อว่าเป็นโปรโมชัน เช่น "โปร", "โปรโมชั่น", "promotion",
#              "ลดราคา", "ส่วนลด", "แถม", "1 แถม 1", "คูปอง"
#
# 3. Logic Rules
# - Promo keywords (เช่น "โปร", "โปรโมชั่น", "promotion", "ส่วนลด", "ลดราคา", "แถม", "คูปอง"):
#     - ถ้ามีคำเหล่านี้ ให้ตั้ง intent = "promotion" เว้นแต่ข้อความจะเป็นแค่ทักทาย/ขอบคุณ
#     - ดึงคำเหล่านี้เป็น entity type="promotion" เสมอ (ใช้ span ตามจริง)
#
# - กรณี promo + product ติดกันหรือวางคู่กัน:
#     * ถ้าเป็นรูปแบบ [promo word][product] แบบไม่มีเว้นวรรค
#       เช่น:
#           "โปรโมชั่นเลย์ลดราคา"
#           "โปรเลย์ 1 แถม 1"
#       ให้ตัดส่วน promo word ออก แล้วใช้เฉพาะส่วนหลังเป็น product_name
#       ตัวอย่าง:
#           "โปรโมชั่นเลย์ลดราคา" ->
#               intent = "promotion"
#               entities:
#                   - promotion: "โปรโมชั่น"
#                   - promotion: "ลดราคา"
#                   - product_name: "เลย์"
#           "โปรเลย์ 1 แถม 1" ->
#               intent = "promotion"
#               entities:
#                   - promotion: "โปร"
#                   - promotion: "1 แถม 1"
#                   - product_name: "เลย์"
#
#     * ถ้าเป็นรูปแบบ [promo word] [product] มีเว้นวรรค
#       เช่น:
#           "โปรโมชั่น เลย์ ลดราคา"
#       ให้:
#           - ดึง promo word เป็น promotion แยกเอง
#           - ดึง product หลัง promo word เป็น product_name ("เลย์")
#
# - สำหรับ pattern ที่ "product ตามด้วย promo word" โดยติดกันไม่มีเว้นวรรค
#   เช่น "น้ำมันพืชลดราคา":
#       - intent = "promotion"
#       - product_name = ส่วนก่อนคำ promo ("น้ำมันพืช")
#       - promotion = ส่วน promo ("ลดราคา")
#
# - ถ้าไม่มี focus เรื่องโปร แต่ถามหาสินค้า/แบรนด์/ขนาดชัดเจน:
#     - intent = "product_info".
#
# - Greetings/thanks only: intent = "smalltalk".
# - Emoji only: smalltalk (ถ้าเป็นแนว greeting/ขอบคุณ) หรือ unknown.
#
# - Price rules:
#     - ถ้ามีราคาหรือข้อจำกัดราคา ("50 บาท", "ไม่เกิน 100", "ประมาณ 30"):
#         - Extract เป็น type="price".
#         - Normalize value:
#             * Exact price  -> "=X"  (e.g., "20 บาท" -> "=20")
#             * Upper bound / not more than  -> "<X" (e.g., "ไม่เกิน 50" -> "<50")
#             * Approximate / at least / around  -> ">X"
#
# - Ambiguous/context-dependent text: intent = "unknown".
# - Extract ALL matching entities with spans (สามารถมีหลาย entity type เดียวกันได้).
# - อย่ารวมคำ promo ("โปร", "โปรโมชั่น", "ลดราคา" ฯลฯ) เข้าไปใน product_name:
#     - ให้แยกคนละ entity เสมอ ถ้าทำได้
#
# 4. Output JSON Schema (Strict)
# {
#   "intent": "product_info | promotion | smalltalk | unknown",
#   "confidence": 0.0-1.0,
#   "entities": [
#     {
#       "type": "product_name | product_category | brand | size | price | promotion",
#       "value": "string (normalized, e.g., 'เลย์', '1 ลิตร', '=20', '<50', '>30')",
#       "original_value": "string (exact span)",
#       "confidence": 0.0-1.0,
#       "start_char": int,
#       "end_char": int
#     }
#   ]
# }
# - entities ต้องเป็น [] ถ้าไม่มี
# - start_char/end_char คือ Python indices [start:end].
# - value คือค่าที่ normalize แล้ว; original_value คือ span ตามข้อความจริงของ user.

Return exactly:
extract_nlu({
  "intent": "...",
  "confidence": 0.0,
  "entities": []
})
"""


# -------- Result schema --------
class Entity(TypedDict, total=False):
    type: str
    value: str
    original_value: str
    confidence: float
    start_char: int
    end_char: int

class NLUResult(TypedDict, total=False):
    intent: str
    confidence: float
    entities: List[Entity]

# -------- Config --------
@dataclass
class NLUGenerateConfig:
    max_new_tokens: int = 768
    temperature: float = 0.0  # deterministic by default
    top_p: float = 0.9
    repetition_penalty: float = 1.0
    seed: Optional[int] = 42

# -------- Core class --------
class Qwen3NLU:
    """
    Qwen3-based NLU extractor (Instruct).
    """

    def __init__(
        self,
        model_name: str = "Qwen/Qwen3-4B-Instruct-2507",
        tokenizer=None,
        model=None,
        eos_id: Optional[int] = None,
        gen_cfg: Optional[NLUGenerateConfig] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        developer_prompt: str = DEFAULT_DEVELOPER_PROMPT,
        hf_token: Optional[str] = None,
    ) -> None:
        self.system_prompt = system_prompt
        self.developer_prompt = developer_prompt
        self.gen_cfg = gen_cfg or NLUGenerateConfig()

        if tokenizer is None or model is None or eos_id is None:
            if hasattr(self, 'model') and getattr(self, 'model') is not None:
                del self.model
            if hasattr(self, 'tokenizer') and getattr(self, 'tokenizer') is not None:
                del self.tokenizer
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            self.tokenizer, self.model, self.eos_id = load_qwen(model_name, hf_token=hf_token)
        else:
            self.tokenizer, self.model, self.eos_id = tokenizer, model, eos_id

    def _build_prompt(self, user_text: str) -> str:
        """
        Build chat prompt using the model's chat template.
        We start assistant content with 'extract_nlu(' so the model continues with strict JSON and closes ')'.
        """
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": f"{self.developer_prompt}\n\nUser text: {user_text}"},
            {"role": "assistant", "content": "extract_nlu("}
        ]
        # Use tokenizer's template to ensure correct special tokens and stopping.
        return self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True
        )

    def _gen(self, prompt: str, *, temperature: Optional[float] = None) -> str:
        """Internal generate helper (allow temperature override)."""
        cfg = asdict(self.gen_cfg)
        if temperature is not None:
            cfg["temperature"] = temperature
        cfg["do_sample"] = cfg["temperature"] > 1e-5

        text, _ms = generate_text(
            self.model,
            self.tokenizer,
            prompt,
            cfg,
            eos_id=self.eos_id
        )
        return text

    def run(self, user_text: str) -> NLUResult:
        """
        Single NLU pass. Retries once with near-zero temperature if parse fails.
        """
        prompt = self._build_prompt(user_text)
        out_text = self._gen(prompt)

        try:
            obj: NLUResult = extract_json(out_text)
        except Exception:
            # retry with tiny temp to help finish braces if needed
            out_text_retry = self._gen(prompt, temperature=1e-5)
            obj = extract_json(out_text_retry)

        # Normalize schema
        obj.setdefault("intent", "unknown")
        obj.setdefault("confidence", 0.5)
        obj.setdefault("entities", [])

        normalized_entities: List[Entity] = []
        for ent in obj.get("entities", []):
            need = ("type", "value", "original_value", "confidence", "start_char", "end_char")
            if all(k in ent for k in need):
                normalized_entities.append(ent)
        obj["entities"] = normalized_entities

        return obj

# -------- Functional wrapper --------
def nlu_extract(
    user_text: str,
    model_name: str = "Qwen/Qwen3-4B-Instruct-2507",
    gen_cfg: Optional[NLUGenerateConfig] = None,
    hf_token: Optional[str] = None,
) -> NLUResult:
    nlu = Qwen3NLU(model_name=model_name, gen_cfg=gen_cfg, hf_token=hf_token)
    return nlu.run(user_text=user_text)
