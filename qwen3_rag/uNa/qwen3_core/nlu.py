"""
Pure-Python NLU module for Qwen3.
- Provides a class Qwen3NLU and a light functional wrapper.
- Returns a single JSON object (NLUResult) as specified by the project schema.

Notes:
- Comments are in English (dev-friendly).
- The model output itself should be JSON only (enforced by prompt).
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, TypedDict, Union

# Reuse project utilities that live at repo root (utils.py).
# If you move utils.py under this package, change imports accordingly.
from utils import load_qwen, generate_text, extract_json, make_uuid


# ---------- Prompts (from your spec) ----------

DEFAULT_SYSTEM_PROMPT = """You are the NLU engine. Classify intent and extract entities as JSON via the function call only.
Rules:
- Output only through function "extract_nlu".
- If message is ambiguous, set need_clarification=true and list clarify_fields.
- Be robust to Thai/English mix, typos, slang. Do not guess product models.
- Keep confidence 0..1. No prose.
"""

DEFAULT_DEVELOPER_PROMPT = """Allowed intents: check_stock, price_query, order_status, faq, greeting, handoff_agent, other.
Entity types: product_model, sku, color, order_id, phone.
Return a single JSON object with keys:
{ "message_id": "uuid", "intent": "...", "confidence": float, "entities": [{"type":"...","value":"...","confidence":float}], "need_clarification": bool, "clarify_fields": [] }
Function to call: extract_nlu
"""


# ---------- Result schema ----------

class Entity(TypedDict, total=False):
    type: str
    value: str
    confidence: float

class NLUResult(TypedDict, total=False):
    message_id: str
    intent: str
    confidence: float
    entities: List[Entity]
    need_clarification: bool
    clarify_fields: List[str]


# ---------- Prompt builder ----------

def build_nlu_prompt(
    user_text: str,
    history_tail: str = "",
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    developer_prompt: str = DEFAULT_DEVELOPER_PROMPT,
) -> str:
    """
    Build a strict instruction to return a single JSON object only.
    We simulate 'function calling' by explicitly requiring JSON under function name extract_nlu.
    """
    return f"""{system_prompt}

{developer_prompt}

User text: {user_text}
History tail: {history_tail}
Return ONLY JSON for extract_nlu.
"""


# ---------- Core class ----------

@dataclass
class NLUGenerateConfig:
    """Lightweight generation config (subset of HF generate kwargs)."""
    max_new_tokens: int = 192
    temperature: float = 0.1
    top_p: float = 0.9
    repetition_penalty: float = 1.0
    seed: Optional[int] = 42


class Qwen3NLU:
    """
    Qwen3-based NLU extractor.
    - You can pass an already-initialized (tokenizer, model) pair, or a model_name to load.
    - Returns a validated dict conforming to NLUResult, with a fallback retry if JSON parse fails.
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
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
            if not model_name:
                # Sensible default if not provided
                model_name = "Qwen/Qwen3-1.8B"
            self.tokenizer, self.model = load_qwen(model_name, hf_token=hf_token)
        else:
            self.tokenizer, self.model = tokenizer, model

    def _gen(
        self,
        prompt: str,
        *,
        temperature: Optional[float] = None
    ) -> str:
        """Internal generate helper, allows temporary override of temperature for retry."""
        cfg = asdict(self.gen_cfg)
        if temperature is not None:
            cfg["temperature"] = temperature
        text, _ms = generate_text(self.model, self.tokenizer, prompt, cfg)
        return text

    def run(
        self,
        user_text: str,
        history_tail: str = ""
    ) -> NLUResult:
        """
        Run one NLU pass.
        Strategy:
          1) Generate with configured temperature (e.g., 0.1).
          2) Try to parse first JSON object.
          3) If parsing fails, retry once with temperature=0.0 for determinism.
          4) Ensure message_id exists.
        """
        prompt = build_nlu_prompt(user_text, history_tail, self.system_prompt, self.developer_prompt)

        # First attempt
        out_text = self._gen(prompt)
        try:
            obj: NLUResult = extract_json(out_text)  # type: ignore
        except Exception:
            # Retry with temperature=0.0 (stricter/less creative)
            out_text_retry = self._gen(prompt, temperature=0.0)
            obj = extract_json(out_text_retry)  # may still raise; let it bubble up

        # Ensure message_id always exists
        if "message_id" not in obj or not obj.get("message_id"):
            obj["message_id"] = make_uuid()

        # Optional: light schema normalization
        obj.setdefault("entities", [])
        obj.setdefault("clarify_fields", [])
        if "need_clarification" not in obj:
            obj["need_clarification"] = False

        return obj


# ---------- Functional wrapper ----------

def nlu_extract(
    user_text: str,
    history_tail: str = "",
    model_name: Optional[str] = None,
    gen_cfg: Optional[NLUGenerateConfig] = None,
    hf_token: Optional[str] = None,
) -> NLUResult:
    """
    One-shot functional API for quick use in scripts or unit tests.
    Example:
        from qwen3_core.nlu import nlu_extract
        out = nlu_extract("เช็คสต็อก เลย์ รสคลาสสิก")
    """
    nlu = Qwen3NLU(model_name=model_name, gen_cfg=gen_cfg, hf_token=hf_token)
    return nlu.run(user_text=user_text, history_tail=history_tail)
