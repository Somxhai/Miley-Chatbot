# qwen3_core/nlu.py

"""
Pure-Python NLU module for Qwen3 (intent + entities → JSON).
- Provides Qwen3NLU class and nlu_extract() function.
- Strictly returns a single JSON object per your schema.
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from .utils import load_qwen, generate_text, extract_json, make_uuid
import torch

# -------- Prompts (ปรับให้เข้มงวด) --------

DEFAULT_SYSTEM_PROMPT = """You are the NLU engine. Your sole purpose is to classify intent and extract entities as a single, valid JSON object, which you must output inside a function call.
Rules:
- **PRIORITY 1: Classify the correct intent from the allowed list.**
- Output must be a single JSON object (with a starting '{') inside extract_nlu(...).
- DO NOT include any explanation, commentary, or prose.
- If the user text is unclear, set intent to 'unknown' and do not extract entities.
- Be robust to Thai/English mix, typos, and slang.
- Keep confidence between 0.0 and 1.0.
"""

### ปรับปรุง: 1. ปรับปรุง Prompt ตามข้อกำหนดใหม่ (Intents, Entities, Rules, Schema) ###
DEFAULT_DEVELOPER_PROMPT = """
# Task: Classify intent and extract entities based on the rules.
# Output: A single JSON object matching the schema.

# 1. Allowed Intents (Closed Set)
# product_info: Asking about products, brands, sizes (e.g., "มีนมถั่วเหลืองไหม", "โค้ก 1 ลิตร")
# promotion: Asking about promos, discounts, coupons (e.g., "มีโปรอะไรบ้าง", "โปรโค้ก 1 แถม 1")
# smalltalk: General conversation, greetings, thanks (e.g., "สวัสดี", "ขอบคุณครับ", "🙌")
# unknown: Ambiguous, insufficient info, or out of scope (e.g., "เอาแบบเดิมนั่นแหละ")

# 2. Allowed Entity Types
# product_name: Specific product name (e.g., "นมถั่วเหลือง", "โค้ก")
# product_category: General category (e.g., "กาแฟเย็น", "ขนมปัง")
# brand: Brand name (e.g., "แลคตาซอย", "Coke")
# size: Product size, volume, or price (e.g., "1 ลิตร", "250 มล.", "ขนาดใหญ่", "50 บาท", "ไม่เกิน 100")
# pack_size: Pack count (e.g., "แพ็ก 6 กระป๋อง", "ยกลัง")

# 3. Logic Rules
# - PRIORITY: If text contains "โปร", "โปรโมชั่น", "ส่วนลด", "คูปอง", "ลดราคา", "แถม" -> intent is "promotion". Extract product entities if mentioned.
# - If no promo words, but asks about a product -> intent is "product_info".
# - Greetings or thanks only -> intent is "smalltalk".
# - If a price or price limit is mentioned ("50 บาท", "ไม่เกิน 100"), extract it as "size".
# - Ambiguous or context-dependent text ("เอาแบบเดิม") -> intent is "unknown".
# - Emoji/sticker only -> "smalltalk" (if greeting) or "unknown".
# - Extract *all* matching entities.

# 4. Output JSON Schema (Strict)
# {
#  "intent": "product_info | promotion | smalltalk | unknown",
#  "confidence": 0.0-1.0,
#  "entities": [
#   {
#    "type": "product_name | product_category | brand | size | pack_size",
#    "value": "string (normalized value, e.g., '1 ลิตร', '50 THB')",
#    "original_value": "string (exact text span, e.g., '๑ ลิตร', '50 บาท')",
#    "confidence": 0.0-1.0,
#    "start_char": int,
#    "end_char": int
#   }
#  ]
# }
# - "entities" must be [] if none are found.
# - "start_char" and "end_char" are Python string indices [start:end].
# - "value" should be normalized (e.g., Thai numbers to Arabic). "original_value" must be the exact text.

Function to call: extract_nlu
"""


# -------- Result schema --------
### ปรับปรุง: 2. อัปเดต Entity schema ให้ตรงกับข้อกำหนด ###
class Entity(TypedDict, total=False):
    type: str
    value: str
    original_value: str  # เพิ่ม original_value
    confidence: float
    start_char: int      # เพิ่ม start_char
    end_char: int        # เพิ่ม end_char

class NLUResult(TypedDict, total=False):
    intent: str
    confidence: float
    entities: List[Entity]
    # message_id, user_id, timestamp, input_text จะถูกเพิ่มในชั้น API
    # NLU core จะส่งคืนเฉพาะ intent, confidence, entities


# -------- Prompt builder --------
def build_nlu_prompt(
    user_text: str,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    developer_prompt: str = DEFAULT_DEVELOPER_PROMPT,
) -> str:
    """Build a strict instruction to return a single JSON object only."""
    
    return f"""{system_prompt}

{developer_prompt}

User text: {user_text}

extract_nlu(
"""

# -------- Config --------
@dataclass
class NLUGenerateConfig:
    """Lightweight generation config (subset of HF generate kwargs)."""
    max_new_tokens: int = 768 # เพิ่ม max_new_tokens เผื่อ entities เยอะ
    temperature: float = 0.01 # ลด temp เพื่อความแม่นยำ (0.1 ก็ยังโอเค)
    top_p: float = 0.9
    repetition_penalty: float = 1.0
    seed: Optional[int] = 42

# -------- Core class --------
class Qwen3NLU:
    """
    Qwen3-based NLU extractor.
    - Loads model lazily.
    - Returns a validated dict; retries once with temp=1e-5 if JSON parse fails.
    """

    def __init__(
        self,
        model_name: str = "Qwen/Qwen3-4B",
        tokenizer=None,
        model=None,
        gen_cfg: Optional[NLUGenerateConfig] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        developer_prompt: str = DEFAULT_DEVELOPER_PROMPT,
        hf_token: Optional[str] = None,
    ) -> None:
        self.system_prompt = system_prompt
        self.developer_prompt = developer_prompt
        self.gen_cfg = gen_cfg or NLUGenerateConfig()

        if tokenizer is None or model is None:
            if hasattr(self, 'model') and self.model is not None: del self.model
            if hasattr(self, 'tokenizer') and self.tokenizer is not None: del self.tokenizer
            if torch.cuda.is_available(): torch.cuda.empty_cache()
            self.tokenizer, self.model = load_qwen(model_name, hf_token=hf_token)
        else:
            self.tokenizer, self.model = tokenizer, model

    def _gen(self, prompt: str, *, temperature: Optional[float] = None) -> str:
        """Internal generate helper, allows one-off temperature override for retry."""
        cfg = asdict(self.gen_cfg)
        if temperature is not None:
            cfg["temperature"] = temperature
        
        cfg["do_sample"] = cfg["temperature"] > 1e-5
        
        text, _ms = generate_text(self.model, self.tokenizer, prompt, cfg)
        
        if text.startswith(prompt):
            text = text[len(prompt):].strip()
        
        return text

    def run(self, user_text: str) -> NLUResult:
        """
        Run one NLU pass:
         1) Generate with configured temperature.
         2) Parse first JSON object using robust extraction.
         3) If parsing fails, retry once with near-zero temperature.
         4) Normalize schema to ensure required fields exist.
        """
        prompt = build_nlu_prompt(user_text, self.system_prompt, self.developer_prompt)
        
        # ✅ NOTE: This will use temperature=0.0 first (from api.py)
        # This should be deterministic and not fail.
        out_text = self._gen(prompt)
        
        try:
            # Attempt 1: Default temperature (which is 0.0)
            obj: NLUResult = extract_json(out_text)
        except Exception as e:
            # Attempt 2: Retry with near-zero temperature (fallback)
            out_text_retry = self._gen(prompt, temperature=1e-5)
            try:
                obj = extract_json(out_text_retry)
            except Exception:
                raise e # If retry also fails, raise the original exception

        # Normalize schema
        obj.setdefault("intent", "unknown") # เปลี่ยน default เป็น unknown
        obj.setdefault("confidence", 0.5)
        obj.setdefault("entities", [])
        
        # (Optional) ตรวจสอบ schema ของ entities ที่ได้จาก model
        normalized_entities = []
        for ent in obj.get("entities", []):
            if all(k in ent for k in ("type", "value", "original_value", "confidence", "start_char", "end_char")):
                normalized_entities.append(ent)
        obj["entities"] = normalized_entities
        
        return obj

# -------- Functional wrapper (for quick tests) --------
def nlu_extract(
    user_text: str,
    model_name: str = "Qwen/Qwen3-4B",
    gen_cfg: Optional[NLUGenerateConfig] = None,
    hf_token: Optional[str] = None,
) -> NLUResult:
    """One-shot functional API for quick testing."""
    nlu = Qwen3NLU(model_name=model_name, gen_cfg=gen_cfg, hf_token=hf_token)
    return nlu.run(user_text=user_text)