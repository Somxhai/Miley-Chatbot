"""
Qwen3 – Answer Composer
- Input: intent, entities, evidence[], history_summary, last_turns
- Output: LLMOutput JSON with Thai answer_text and citations
- Comments in English; Thai answer is produced by the model per prompt.
"""
import argparse
import json
from typing import Any, Dict, List

from utils import load_config, load_qwen, generate_text, make_uuid

SYSTEM_PROMPT = """You are a retail chat orchestrator. Write concise Thai answers (<=3 short sentences).
Rules:
- Ground every factual claim in evidence. If no evidence -> ask one concise question or say you don't know.
- Cite evidence IDs when possible. No speculation or hallucination.
- Tone: friendly, clear, helpful.
"""

def build_prompt(intent: str,
                 entities: List[Dict[str, Any]],
                 evidence: List[Dict[str, Any]],
                 history_summary: str,
                 last_turns: List[str]) -> str:
    """Compose a grounded prompt; instruct Thai output only."""
    return f"""{SYSTEM_PROMPT}

[Context summary]
{history_summary}

[Intent & Entities]
Intent: {intent}
Entities: {json.dumps(entities, ensure_ascii=False)}

[Evidence JSON list]
{json.dumps(evidence, ensure_ascii=False)}

[Last turns]
{json.dumps(last_turns, ensure_ascii=False)}

[Instructions]
- Respond in Thai, natural and concise (<=3 short sentences).
- Ground all facts in evidence above. If evidence is empty/insufficient, ask 1 concise follow-up only.
- If possible, mention evidence IDs in brackets once (e.g., [SKU-123]).
- Do NOT reveal internal JSON or the word 'evidence'.
"""

def compose_once(intent: str,
                 entities_json: str,
                 evidence_json: str,
                 history_summary: str,
                 last_turns_json: str,
                 model_name: str,
                 gen_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Compose an answer and return a structured LLMOutput dict."""
    tokenizer, model = load_qwen(model_name)

    # Parse JSON strings safely
    entities = json.loads(entities_json) if entities_json else []
    evidence = json.loads(evidence_json) if evidence_json else []
    last_turns = json.loads(last_turns_json) if last_turns_json else []

    prompt = build_prompt(intent, entities, evidence, history_summary, last_turns)
    text, ms = generate_text(model, tokenizer, prompt, gen_cfg)

    # Simple citation extraction from evidence IDs
    citations = [e.get("id") for e in evidence if isinstance(e, dict) and e.get("id")]

    out = {
        "message_id": make_uuid(),
        "answer_text": text.strip(),
        "citations": citations,
        "safety": "clean",
        "latency_ms": ms
    }
    return out

def main():
    cfg = load_config("config.yaml")
    p = argparse.ArgumentParser()
    p.add_argument("--intent", required=True, help="e.g., check_stock, price_query")
    p.add_argument("--entities", default="[]", help="JSON list of entities")
    p.add_argument("--evidence", default="[]", help="JSON list of evidence objects (with id/in_stock/qty/price etc.)")
    p.add_argument("--history_summary", default="", help="Short summary of the conversation")
    p.add_argument("--last_turns", default="[]", help="JSON list of recent messages")
    p.add_argument("--model", default=cfg.get("model_name", "Qwen/Qwen3-1.8B"))
    args = p.parse_args()

    out = compose_once(
        args.intent,
        args.entities,
        args.evidence,
        args.history_summary,
        args.last_turns,
        args.model,
        cfg["composer_generation"],
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
