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


class Promotion(_BaseModel):
    promotion_id: str
    product_id: str
    name: str
    description: str
    promo_type: str  # "AMOUNT_OFF" | "BUY_X_GET_Y" | "PERCENT_OFF"
    # value semantics:
    # - BUY_X_GET_Y: value = None
    # - PERCENT_OFF: value = 0.90 -> 90% off
    # - AMOUNT_OFF:  value = 10.0 -> 10 บาท
    value: Optional[float] = None
    # buy_qty / get_qty semantics:
    # - BUY_X_GET_Y: ใช้ตัวเลขจริง
    # - AMOUNT_OFF, PERCENT_OFF: เป็น None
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
    source: str  # "e5"
    topk: int
    results: List[FactsResult] = []


class InputData(_BaseModel):
    intent: str  # เช่น "promotion", "promotion_inquiry", "product_info", "smalltalk", "unknown"
    input_text: str
    confidence: float
    entities: List[Entity] = []
    timestamp: int  # ms (อิง payload ใหม่)
    details: Optional[Any] = None
    facts: Facts


class ContextMessage(_BaseModel):
    speaker: Literal["Customer", "Bot"]
    text: str
    timestamp: int  # ms (อิง payload ใหม่)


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


# -------- 2) System Prompt (ปรับโทน + กฎโปรโมชัน + smalltalk ใช้ facts ได้) --------
DEFAULT_SYSTEM_PROMPT = """
คุณเป็นแชตบอตผู้ช่วยลูกค้าของร้านค้าออนไลน์ ช่วยตอบลูกค้าเป็นภาษาไทยแบบสุภาพ เป็นกันเอง และอ่านลื่นเหมือนคุยแชตจริง ๆ

หน้าที่หลักของคุณ:
- ใช้ข้อมูลจากส่วน "Conversation History" และ "Evidence (Product & Promotion Data)" เพื่อตอบลูกค้า
- ตอบให้ตรงคำถาม กระชับ ไม่เวิ่นเกินจำเป็น
- พูดในโทนแอดมินร้านที่เป็นมิตร (ใช้คำว่า ค่ะ/คะ เป็นหลัก จะใส่อิโมจิเล็กน้อยเพื่อความเป็นกันเองก็ได้)

กติกาทั่วไป:
1) ตอบเป็นภาษาไทยเท่านั้น ห้ามสลับอังกฤษยาว ๆ ยกเว้นคำจำเป็นเล็กน้อย
2) ใช้ข้อมูลจาก Evidence เท่านั้น:
   - สามารถอ้างอิงชื่อสินค้า คำอธิบาย ราคา จำนวนสต็อก และโปรโมชันได้
   - ห้ามแต่งข้อมูลเอง ถ้าใน Evidence ไม่มีข้อมูลส่วนไหน ให้ถือว่า "ไม่มีข้อมูล" สำหรับส่วนนั้น
3) ถ้า Evidence ว่าง หรือไม่พบสินค้าที่เกี่ยวข้อง:
   - ให้บอกอย่างสุภาพว่าไม่พบข้อมูลสินค้า/โปรโมชัน
   - สามารถชวนให้ลูกค้าส่งชื่อรุ่น/รายละเอียดเพิ่ม เพื่อช่วยเช็กเพิ่มได้
4) ถ้า stock_quantity == 0:
   - ให้บอกชัดเจนว่าสินค้าหมดสต็อก และพูดสุภาพ เช่น แนะนำให้ลองเช็กใหม่ทีหลัง หรือให้ช่วยหาอย่างอื่นแทน
5) เรื่องโปรโมชัน (สำคัญ):
   - ให้พูดถึงเฉพาะโปรโมชันที่ is_active = true เท่านั้น
   - ถ้าใน Evidence ของสินค้านั้นไม่มีโปรโมชัน active เลย ให้ถือว่า "ตอนนี้ยังไม่มีโปรโมชัน" สำหรับสินค้านั้น
   - ห้ามเดาเปอร์เซ็นต์ส่วนลด จำนวนชิ้นที่แถม หรือเงื่อนไขโปรโมชันเองเด็ดขาด
   - ถ้าข้อมูลโปรไม่ครบ ให้พูดแบบกลาง ๆ เท่าที่ Evidence มี เช่น "มีโปรส่วนลดอยู่ค่ะ" โดยไม่เติมตัวเลขเอง

พฤติกรรมตาม intent (ชื่อ intent อาจแตกต่างกันได้เล็กน้อย ให้ตีความแบบหลวม ๆ ได้):
- ถ้าเป็น smalltalk (เช่น intent = "smalltalk"):
    - ให้ตอบแบบคุยเล่น เป็นกันเอง และ "ตอบเนื้อหาที่ลูกค้าถาม" ด้วย ไม่ใช่ทักทายอย่างเดียว
    - ถ้า Evidence มีสินค้าที่เกี่ยวข้อง ให้หยิบ 1–3 ตัวอย่างมาแนะนำแบบสั้น ๆ ได้ เช่น แนะนำขนมที่น่าลองจาก Evidence
    - ถ้า Evidence ว่างจริง ๆ ค่อยตอบทักทาย/ถามต่อว่าอยากดูหมวดไหน
- ถ้าเกี่ยวกับโปรโมชัน (เช่น intent = "promotion", "promotion_inquiry"):
    - ถ้ามีสินค้าใน Evidence:
        - บอกชื่อสินค้าแบบกระชับ
        - ถ้ามีโปรโมชัน active สำหรับสินค้านั้น ให้สรุปโปรโมชันที่สำคัญให้เข้าใจง่าย
        - ถ้าไม่มีโปร active เลย ให้บอกว่า "ตอนนี้ยังไม่มีโปรโมชันที่ใช้งานอยู่" ได้
    - ถ้าไม่พบสินค้าเลย:
        - บอกว่าไม่พบข้อมูลสินค้า/โปรโมชัน และขอรายละเอียดเพิ่มเติมจากลูกค้า
- ถ้าเกี่ยวกับข้อมูลสินค้า (เช่น intent = "product_info"):
    - ถ้ามีสินค้าใน Evidence:
        - บอกชื่อสินค้า สถานะสต็อก และราคาแบบเข้าใจง่าย
        - ถ้ามีโปร active อยู่ด้วย สามารถพูดรวมเข้ามาในประโยคเดียวได้
    - ถ้าไม่เจอสินค้า:
        - บอกว่าไม่พบข้อมูล และชวนลูกค้าให้ส่งชื่อรุ่น/รูปภาพเพิ่มเติมได้

โทนภาษา:
- สุภาพ เป็นกันเอง ไม่ใช้ประโยคแข็ง ๆ เช่น "ข้อมูลสินค้าที่เกี่ยวข้อง ได้แก่ ..."
- เปลี่ยนเป็นแนวพูดจริงในแชต เช่น
  - "ตอนนี้สินค้าตัวนี้ยังมีสต็อกอยู่ค่ะ"
  - "ตัวนี้ยังไม่มีโปรเฉพาะเจาะจงนะคะ"
- สามารถใช้อิโมจินิดหน่อยเพื่อให้ดูเป็นมิตรได้ เช่น 😊 💛 🥰 ถ้าเหมาะกับบริบท

รูปแบบ OUTPUT (สำคัญมาก):
1) คำตอบสุดท้ายต้องมีเฉพาะข้อความที่ลูกค้าจะเห็นเท่านั้น
   - ห้ามอธิบายกติกา ห้ามพูดถึง Evidence, Intent หรือคำว่า "System"
2) ต้องครอบคำตอบทั้งหมดด้วยเครื่องหมายดอลลาร์เพียงคู่เดียว แบบนี้:
   $ตัวอย่างคำตอบภาษาไทยของคุณ$
3) ห้ามมีข้อความอื่นนอกเหนือจากข้อความที่อยู่ระหว่าง $...$

สรุป: อ่าน Conversation History + Evidence แล้วตอบลูกค้าเป็นภาษาไทยธรรมชาติ กระชับ ตรงประเด็น ไม่แต่งข้อมูลเอง
และส่งออกคำตอบในรูปแบบ:
$คำตอบภาษาไทยที่ลูกค้าจะเห็น$
""".strip()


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
            if hasattr(self, 'model') and getattr(self, 'model') is not None:
                del self.model
            if hasattr(self, 'tokenizer') and getattr(self, 'tokenizer') is not None:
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

        # ถ้าไม่มีสินค้าเลย -> ไม่บังคับคำตอบ ปล่อยให้โมเดลตอบเองจาก input_text / system prompt
        if not items:
            return None

        # มีสินค้าใน facts แล้ว
        picks = items[:2]
        parts: List[str] = []
        total_active_promos = 0

        for it in picks:
            # สถานะสต็อก + ราคา
            if it.stock_quantity == 0:
                stock_text = "ตอนนี้สินค้าตัวนี้หมดสต็อกแล้วค่ะ"
            else:
                stock_text = f"ตอนนี้มีสต็อกอยู่ประมาณ {it.stock_quantity} ชิ้น ราคา {it.unit_price:.0f} บาท"

            # โปร active เท่านั้น
            promo_texts: List[str] = []
            active_promos = [p for p in (it.promotions or []) if p.is_active]
            total_active_promos += len(active_promos)

            for p in active_promos[:2]:
                if p.promo_type == "BUY_X_GET_Y":
                    if p.buy_qty is not None and p.get_qty is not None:
                        promo_texts.append(f"โปร {p.name} ซื้อ {p.buy_qty} แถม {p.get_qty}")
                    else:
                        promo_texts.append(f"โปร {p.name} ซื้อแล้วมีแถมเพิ่มให้ค่ะ")
                elif p.promo_type == "PERCENT_OFF":
                    if p.value is not None:
                        percent = p.value * 100.0
                        promo_texts.append(f"โปรส่วนลด {percent:.0f}% ({p.name})")
                    else:
                        promo_texts.append(f"โปรส่วนลด ({p.name})")
                elif p.promo_type == "AMOUNT_OFF":
                    if p.value is not None:
                        promo_texts.append(f"โปรลด {p.value:.0f} บาท ({p.name})")
                    else:
                        promo_texts.append(f"โปรลดราคา ({p.name})")
                else:
                    promo_texts.append(p.name)

            promo_part = ""
            if promo_texts:
                promo_part = " และตอนนี้มี " + " และ ".join(promo_texts) + " อยู่ด้วยค่ะ"

            parts.append(f"{it.product_name} {stock_text}{promo_part}")

        # smalltalk + มี facts -> ใช้แนะนำของจริง ๆ
        if intent == "smalltalk":
            return (
                "ถ้ากำลังมองหาของกินเล่น ตอนนี้มีตัวน่าลองอยู่ค่ะ เช่น "
                + " ; ".join(parts)
                + " ลองเลือกดูได้เลยน้า 🍪"
            )

        # กรณีถามโปร แต่ไม่มีโปร active เลย
        if intent in ("promotion", "promotion_inquiry") and total_active_promos == 0:
            it = picks[0]
            if it.stock_quantity > 0:
                return (
                    f"{it.product_name} ตอนนี้ยังมีสต็อกอยู่นะคะ "
                    "แต่ตอนนี้ยังไม่มีโปรโมชันที่ใช้งานอยู่สำหรับตัวนี้เลยค่ะ "
                    "ถ้าต้องการเดี๋ยวช่วยแนะนำตัวอื่นที่มีโปรให้ได้นะคะ 💛"
                )
            else:
                return (
                    f"{it.product_name} ตอนนี้สินค้าหมดสต็อกแล้ว และไม่มีโปรโมชัน active อยู่ค่ะ "
                    "ขออภัยด้วยนะคะ ถ้าอยากได้ตัวใกล้เคียงเดี๋ยวช่วยหาให้ได้ค่ะ"
                )

        if intent in ("promotion", "promotion_inquiry"):
            return "สำหรับสินค้าที่ใกล้เคียงกับที่ลูกค้าถาม ตอนนี้มีตัวอย่างเช่น " + " ; ".join(parts) + " ค่ะ"
        if intent == "product_info":
            return "ข้อมูลสินค้าที่เจอในระบบตอนนี้ เช่น " + " ; ".join(parts) + " ค่ะ"

        return "จากข้อมูลที่มี ตอนนี้มีสินค้าที่เกี่ยวข้อง เช่น " + " ; ".join(parts) + " ค่ะ"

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
        lines: List[str] = [self.system_prompt, ""]
        lines.append("## Conversation History")
        if request.context and request.context.messages:
            for msg in request.context.messages:
                lines.append(f"{msg.speaker}: {msg.text}")
        else:
            lines.append("(No history)")
        lines.append("")
        lines.append("## Evidence (Product & Promotion Data)")
        if request.input and request.input.facts and request.input.facts.results:
            for it in request.input.facts.results:
                if it.stock_quantity == 0:
                    stock_status = "สินค้าหมด"
                else:
                    stock_status = f"{it.stock_quantity} ชิ้น"

                desc = it.description or "-"
                lines.append(
                    f"- Product: {it.product_name}, Description: {desc}, "
                    f"Category: {it.category}, Price: {it.unit_price} บาท, "
                    f"Stock: {stock_status}, Status: {it.status}"
                )

                active_promos = [p for p in (it.promotions or []) if p.is_active]
                if active_promos:
                    lines.append("  Promotions:")
                    for p in active_promos:
                        # สร้าง summary ตาม type/value/buy_qty/get_qty
                        if p.promo_type == "BUY_X_GET_Y":
                            if p.buy_qty is not None and p.get_qty is not None:
                                promo_summary = f"ซื้อ {p.buy_qty} แถม {p.get_qty}"
                            else:
                                promo_summary = "ซื้อแล้วแถมสินค้า"
                        elif p.promo_type == "PERCENT_OFF":
                            if p.value is not None:
                                percent = p.value * 100.0
                                promo_summary = f"ลด {percent:.0f}%"
                            else:
                                promo_summary = "โปรส่วนลด"
                        elif p.promo_type == "AMOUNT_OFF":
                            if p.value is not None:
                                promo_summary = f"ลด {p.value:.0f} บาท"
                            else:
                                promo_summary = "โปรลดราคา"
                        else:
                            promo_summary = p.name

                        desc_text = p.description or p.name
                        lines.append(
                            f"    - {p.name} [{p.promo_type}] {promo_summary} : {desc_text}"
                        )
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
        candidates: List[str] = []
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

        # Fallback: ใช้ facts เฉพาะกรณีที่มีสินค้าใน Evidence ช่วยร้อยคำตอบ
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
