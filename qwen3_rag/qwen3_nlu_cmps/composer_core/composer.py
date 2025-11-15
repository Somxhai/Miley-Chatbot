# composer.py
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Literal
from pydantic import BaseModel  # type: ignore
import re
import torch                    # type: ignore

# สมมติว่า qwen3_core.utils อยู่ใน path ที่ import ได้
from qwen3_core.utils import load_qwen, generate_text


# -------- 1) Pydantic Schemas (ตามสเปกใหม่, ผ่อนกฎ, ยอมรับค่าเกิน) --------
class _BaseModel(BaseModel):
    class Config:
        extra = "ignore"  # มีฟิลด์เกินมาก็ไม่พัง


class Entity(_BaseModel):
    type: str
    value: str
    original_value: str
    confidence: float
    start_char: int
    end_char: int


class FactsResult(_BaseModel):
    product_id: str
    product_name: str
    category: str
    score: float
    stock_quantity: int
    unit_price: float
    status: str


class Facts(_BaseModel):
    source: str  # "e5"
    topk: int
    results: List[FactsResult] = []


class InputData(_BaseModel):
    intent: str  # "promotion" | "product_info" | "smalltalk" | "unknown"
    input_text: str
    confidence: float
    entities: List[Entity] = []
    timestamp: int
    details: Optional[Any] = None
    facts: Facts


class ContextMessage(_BaseModel):
    speaker: Literal["Customer", "Bot"]
    text: str
    timestamp: int  # seconds


class Context(_BaseModel):
    messages: List[ContextMessage] = []
    context_size: int = 0


class Metadata(_BaseModel):
    message_id: str
    received_at: int  # ms
    e5_status: int


class ComposerRequest(_BaseModel):
    user_id: str
    input: InputData
    context: Context
    metadata: Metadata


# -------- 2) System Prompt --------
DEFAULT_SYSTEM_PROMPT = '''
You are a helpful, polite, and natural-sounding AI assistant for a retail store.
Your ONLY task is to compose ONE concise answer in **Thai** based strictly on the "Evidence" and "Conversation History".
OUTPUT RULES (read carefully):
1) ALWAYS answer in Thai, conversational, not robotic.
2) Use the Evidence (product name, price, stock). If Evidence is empty => politely say you can't find the item or promotion.
3) If Intent == 'smalltalk' => respond naturally (e.g., "สวัสดีค่ะ").
4) If Intent == 'promotion' and Evidence has items => mention items as part of the promotion.
5) If Intent == 'product_info' and Evidence has items => confirm stock/price.
6) If stock_quantity == 0 => say "สินค้าหมด".
7) DO NOT make up info. Only use provided data.
8) OUTPUT MUST be wrapped in a single pair of dollar signs like: $คำตอบภาษาไทย$
9) OUTPUT MUST NOT include anything else before or after the $...$ line. No extra explanations, no English, no meta text.

Return exactly one Thai sentence/paragraph inside $...$ and nothing else.
'''.strip()


# -------- 3) Config --------
@dataclass
class ComposerGenerateConfig:
    max_new_tokens: int = 384
    temperature: float = 0.3
    top_p: float = 0.9
    repetition_penalty: float = 1.05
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
            if hasattr(self, 'model') and self.model is not None:
                del self.model
            if hasattr(self, 'tokenizer') and self.tokenizer is not None:
                del self.tokenizer
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

            print(f"[Qwen3Composer] Loading tokenizer and model: {model_name}...")
            # รับ eos_id ให้สอดคล้องกับ utils.load_qwen
            self.tokenizer, self.model, self.eos_id = load_qwen(model_name, hf_token=hf_token)
            print("[Qwen3Composer] Model loaded.")
        else:
            # หากผู้ใช้ส่ง tokenizer/model มาเอง ต้องส่ง eos_id มาด้วยผ่าน self.eos_id ภายนอก
            self.tokenizer, self.model = tokenizer, model
            # กันพลาด: ถ้าไม่มี eos_id ภายนอก ให้ fallback ใช้ tokenizer.eos_token_id
            self.eos_id = getattr(self, "eos_id", getattr(self.tokenizer, "eos_token_id", None))

    # ---------- Fallback จาก facts ----------
    def _compose_from_facts(self, intent: str, facts: Facts) -> Optional[str]:
        items = facts.results if facts and facts.results else []
        if intent == "smalltalk":
            return "สวัสดีค่ะ"
        if not items:
            if intent in ("promotion", "product_info"):
                return "ขออภัยค่ะ ตอนนี้ยังไม่พบโปรโมชันหรือรายการสินค้าที่เกี่ยวข้อง"
            return None

        picks = items[:2]
        parts = []
        for it in picks:
            stock_status = "สินค้าหมด" if it.stock_quantity == 0 else f"ราคา {it.unit_price:.0f} บาท"
            parts.append(f"{it.product_name} {stock_status}")

        if intent == "promotion":
            return "รายการสินค้าที่เกี่ยวข้อง ได้แก่ " + " และ ".join(parts) + " ค่ะ"
        if intent == "product_info":
            return "ข้อมูลสินค้าตามที่ค้นหา ได้แก่ " + " และ ".join(parts) + " ค่ะ"
        return "ข้อมูลสินค้าที่เกี่ยวข้อง ได้แก่ " + " และ ".join(parts) + " ค่ะ"

    # ---------- Generation ----------
    def _gen(self, prompt: str) -> str:
        cfg = asdict(self.gen_cfg)
        cfg["do_sample"] = cfg["temperature"] > 1e-5

        # ส่ง eos_id ลงไปให้ generate_text เพื่อหยุดตรงรุ่น
        text, _ms = generate_text(self.model, self.tokenizer, prompt, cfg, eos_id=self.eos_id)

        # generate_text จะ decode เฉพาะ new tokens และ skip_special_tokens อยู่แล้ว
        return (text or "").strip()

    # ---------- Prompt ----------
    def _build_prompt_text(self, request: ComposerRequest) -> str:
        lines = [self.system_prompt, ""]
        lines.append("## Conversation History")
        if request.context and request.context.messages:
            for msg in request.context.messages:
                lines.append(f"{msg.speaker}: {msg.text}")
        else:
            lines.append("(No history)")
        lines.append("")
        lines.append("## Evidence (Product Data)")
        if request.input and request.input.facts and request.input.facts.results:
            for it in request.input.facts.results:
                stock_status = "สินค้าหมด" if it.stock_quantity == 0 else f"{it.stock_quantity} ชิ้น"
                lines.append(f"- Product: {it.product_name}, Price: {it.unit_price} บาท, Stock: {stock_status}")
        else:
            lines.append("(No products found)")
        lines.append("")
        lines.append("## Task")
        lines.append(f"Intent: {request.input.intent}")
        lines.append(f"Latest User Question: {request.input.input_text}")
        lines.append("")
        lines.append("Your single-line Thai answer wrapped in $...$ (no extra text):")
        return "\n".join(lines)

    def _build_prompt(self, request: ComposerRequest) -> str:
        """
        ใช้ chat template ของรุ่น Instruct โดยตรงให้สอดคล้องกับ utils.py
        """
        user_block = self._build_prompt_text(request)
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_block},
        ]
        # ให้โมเดลเริ่มส่วน assistant ตาม template เอง
        return self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True
        )

    # ---------- Robust $...$ parser ----------
    def _parse_answer(self, raw_text: str) -> Optional[str]:
        if not raw_text:
            return None
        cleaned = raw_text.strip()
        matches = re.findall(r"\$(.+?)\$", cleaned, flags=re.DOTALL)
        if not matches:
            return None

        thai_re = re.compile(r"[\u0E00-\u0E7F]")
        candidates = []
        for m in matches:
            txt = m.strip()
            if not txt:
                continue
            if thai_re.search(txt) is None:
                continue
            if "Your Answer" in txt or "rules" in txt.lower():
                continue
            candidates.append(txt)

        if not candidates:
            return None
        return max(candidates, key=len).strip()

    def run(self, request: ComposerRequest) -> str:
        prompt = self._build_prompt(request)
        answer_text = self._gen(prompt)

        parsed = self._parse_answer(answer_text)
        if parsed:
            return parsed

        # Fallback
        try:
            fact_based = self._compose_from_facts(
                request.input.intent if request and request.input else "",
                request.input.facts if request and request.input else Facts(source="", topk=0, results=[]),
            )
        except Exception:
            fact_based = None

        if fact_based and fact_based.strip() and fact_based.strip() != "$":
            return fact_based.strip()

        # Last resort: บรรทัดไทยแรก
        for line in (answer_text or "").splitlines():
            line = line.strip()
            if re.search(r"[\u0E00-\u0E7F]", line) and line not in ("$",):
                return line.strip("$ ").strip()

        return "ขออภัยค่ะ เกิดข้อผิดพลาดในการประมวลผลคำตอบ (code: P1)"
