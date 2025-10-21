"""
Pure-Python Answer Composer for Qwen3.
- Compose concise Thai answers grounded in provided evidence.
- No evidence -> ask one concise follow-up (as instructed by prompt).

Notes:
- Comments are in English for developers.
- The model's natural-language output is Thai (enforced by prompts).
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from .utils import load_qwen, generate_text, make_uuid


# ---------------- Prompts ----------------

DEFAULT_SYSTEM_PROMPT = """You are a retail chat orchestrator. Write concise Thai answers (<=3 short sentences).
Rules:
- Ground every factual claim in evidence. If no evidence -> ask one concise question or say you don't know.
- Cite evidence IDs when possible. No speculation or hallucination.
- Tone: friendly, clear, helpful.
"""

def build_composer_prompt(
    intent: str,
    entities: List[Dict[str, Any]],
    evidence: List[Dict[str, Any]],
    history_summary: str,
    last_turns: List[str],
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
) -> str:
    """Build a grounded prompt; instruct Thai-only output and short style."""
    import json
    return f"""{system_prompt}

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


# ---------------- Configs ----------------

@dataclass
class ComposerGenerateConfig:
    """Lightweight generation config for the composer."""
    max_new_tokens: int = 320
    temperature: float = 0.4
    top_p: float = 0.9
    repetition_penalty: float = 1.02
    seed: Optional[int] = 42


# ---------------- Class API ----------------

class Qwen3Composer:
    """
    Qwen3-based Answer Composer.
    - Accepts intent/entities/evidence/history and returns a structured dict with Thai answer_text.
    - Loads model lazily if tokenizer/model are not provided.
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        tokenizer=None,
        model=None,
        gen_cfg: Optional[ComposerGenerateConfig] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        hf_token: Optional[str] = None,
    ) -> None:
        self.system_prompt = system_prompt
        self.gen_cfg = gen_cfg or ComposerGenerateConfig()

        if tokenizer is None or model is None:
            if not model_name:
                model_name = "Qwen/Qwen3-1.8B"
            self.tokenizer, self.model = load_qwen(model_name, hf_token=hf_token)
        else:
            self.tokenizer, self.model = tokenizer, model

    def compose(
        self,
        intent: str,
        entities: List[Dict[str, Any]],
        evidence: List[Dict[str, Any]],
        history_summary: str = "",
        last_turns: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Compose a Thai answer grounded in evidence.
        Returns:
            {
              "message_id": str,
              "answer_text": str,
              "citations": [ids...],
              "safety": "clean",
              "latency_ms": int
            }
        """
        last_turns = last_turns or []
        prompt = build_composer_prompt(
            intent=intent,
            entities=entities,
            evidence=evidence,
            history_summary=history_summary,
            last_turns=last_turns,
            system_prompt=self.system_prompt,
        )

        cfg = asdict(self.gen_cfg)
        text, ms = generate_text(self.model, self.tokenizer, prompt, cfg)

        # Simple citations: collect IDs from evidence objects if present
        citations = [e.get("id") for e in evidence if isinstance(e, dict) and e.get("id")]

        return {
            "message_id": make_uuid(),
            "answer_text": text.strip(),
            "citations": citations,
            "safety": "clean",
            "latency_ms": ms,
        }


# ---------------- Functional wrapper ----------------

def compose_answer(
    intent: str,
    entities: List[Dict[str, Any]],
    evidence: List[Dict[str, Any]],
    history_summary: str = "",
    last_turns: Optional[List[str]] = None,
    model_name: Optional[str] = None,
    gen_cfg: Optional[ComposerGenerateConfig] = None,
    hf_token: Optional[str] = None,
) -> Dict[str, Any]:
    """
    One-shot functional API for quick use:
        from qwen3_core.composer import compose_answer
        out = compose_answer("check_stock", [{"type":"product_model","value":"เลย์"}], [{"id":"SKU-1","in_stock":True,"qty":5,"price":2000}])
    """
    comp = Qwen3Composer(model_name=model_name, gen_cfg=gen_cfg, hf_token=hf_token)
    return comp.compose(intent, entities, evidence, history_summary, last_turns or [])
