"""
Qwen3 – NLU Extractor
- Input: user_text, history_tail
- Output: JSON (intent, entities, confidence, need_clarification, clarify_fields)
- Comments in English; Thai output is enforced by prompts in caller scripts if needed.
"""
import argparse
import json
from typing import Any, Dict

from utils import load_config, load_qwen, generate_text, extract_json, make_uuid

# System / Developer prompts derived from your spec
SYSTEM_PROMPT = """You are the NLU engine. Classify intent and extract entities as JSON via the function call only.
Rules:
- Output only through function "extract_nlu".
- If message is ambiguous, set need_clarification=true and list clarify_fields.
- Be robust to Thai/English mix, typos, slang. Do not guess product models.
- Keep confidence 0..1. No prose.
"""

DEVELOPER_PROMPT = """Allowed intents: check_stock, price_query, order_status, faq, greeting, handoff_agent, other.
Entity types: product_model, sku, color, order_id, phone.
Return a single JSON object with keys:
{ "message_id": "uuid", "intent": "...", "confidence": float, "entities": [{"type":"...","value":"...","confidence":float}], "need_clarification": bool, "clarify_fields": [] }
Function to call: extract_nlu
"""

def build_prompt(user_text: str, history_tail: str) -> str:
    """Build a strict instruction to return a single JSON object only."""
    return f"""{SYSTEM_PROMPT}

{DEVELOPER_PROMPT}

User text: {user_text}
History tail: {history_tail}
Return ONLY JSON for extract_nlu.
"""

def run_once(user_text: str, history_tail: str, model_name: str, gen_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Run one NLU pass and return a validated JSON dict (with a retry if needed)."""
    tokenizer, model = load_qwen(model_name)
    prompt = build_prompt(user_text, history_tail)

    # First try with configured temperature
    text, _ms = generate_text(model, tokenizer, prompt, gen_cfg)
    try:
        obj = extract_json(text)
    except Exception:
        # Retry once with temperature forced to 0.0 for determinism
        gen_cfg_retry = {**gen_cfg, "temperature": 0.0}
        text, _ = generate_text(model, tokenizer, prompt, gen_cfg_retry)
        obj = extract_json(text)

    # Ensure message_id always exists
    obj.setdefault("message_id", make_uuid())
    return obj

def main():
    cfg = load_config("config.yaml")
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", required=True, help="User text (e.g., from LINE)")
    parser.add_argument("--history", default="", help="Optional short tail history (1–2 turns)")
    parser.add_argument("--model", default=cfg.get("model_name", "Qwen/Qwen3-1.8B"))
    args = parser.parse_args()

    out = run_once(args.text, args.history, args.model, cfg["nlu_generation"])
    print(json.dumps(out, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
