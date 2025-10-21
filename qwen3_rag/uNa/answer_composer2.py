#!/usr/bin/env python3
"""
answer_composer.py — CLI entrypoint for Qwen3 Answer Composer

Usage examples:
  python answer_composer.py \
    --intent check_stock \
    --entities '[{"type":"product_model","value":"เลย์ รสคลาสสิก"}]' \
    --evidence '[{"id":"SKU-123","in_stock":true,"qty":12,"price":12900}]' \
    --history_summary "ผู้ใช้ถามเรื่องเลย์" \
    --last_turns '["มีเลย์ไหม?"]'

Notes:
- Comments are in English for developers.
- Output is a single JSON object with fields: message_id, answer_text, citations, safety, latency_ms.
"""

import argparse
import json
import os
from typing import Any, Dict, List

from qwen3_core.utils import load_config
from qwen3_core.composer import Qwen3Composer, ComposerGenerateConfig


def _parse_json_arg(raw: str, default):
    """Parse a JSON string; fall back to default on empty string."""
    if raw is None or raw.strip() == "":
        return default
    return json.loads(raw)


def main():
    # ---------- CLI args ----------
    ap = argparse.ArgumentParser(description="Qwen3 Answer Composer (CLI)")
    ap.add_argument("--intent", required=True, help="e.g., check_stock, price_query, order_status, faq")
    ap.add_argument("--entities", default="[]", help="JSON list of entities")
    ap.add_argument("--evidence", default="[]", help="JSON list of evidence objects (id/in_stock/qty/price/...)")
    ap.add_argument("--history_summary", default="", help="Short conversation summary (3–5 lines)")
    ap.add_argument("--last_turns", default="[]", help="JSON list of latest 1–2 user/assistant turns")
    ap.add_argument("--config", default="config.yaml", help="Path to YAML config")
    ap.add_argument("--model", default=None, help="Override model name (else take from config)")
    ap.add_argument("--hf-token", default=None, help="Optional Hugging Face token (else env HF_TOKEN)")
    # Optional overrides for generation config
    ap.add_argument("--temperature", type=float, default=None, help="Override temperature for Composer")
    ap.add_argument("--max-new-tokens", type=int, default=None, help="Override max_new_tokens for Composer")
    ap.add_argument("--top-p", type=float, default=None, help="Override top_p for Composer")
    ap.add_argument("--repetition-penalty", type=float, default=None, help="Override repetition_penalty for Composer")
    ap.add_argument("--seed", type=int, default=None, help="Override seed for Composer")
    args = ap.parse_args()

    # ---------- Load config ----------
    cfg: Dict[str, Any] = load_config(args.config)
    model_name = args.model or cfg.get("model_name", "Qwen/Qwen3-1.8B")

    # Build generation config from YAML + CLI overrides
    comp_cfg_dict: Dict[str, Any] = dict(cfg.get("composer_generation", {}))
    if args.temperature is not None:
        comp_cfg_dict["temperature"] = args.temperature
    if args.max_new_tokens is not None:
        comp_cfg_dict["max_new_tokens"] = args.max_new_tokens
    if args.top_p is not None:
        comp_cfg_dict["top_p"] = args.top_p
    if args.repetition_penalty is not None:
        comp_cfg_dict["repetition_penalty"] = args.repetition_penalty
    if args.seed is not None:
        comp_cfg_dict["seed"] = args.seed

    gen_cfg = ComposerGenerateConfig(
        max_new_tokens=int(comp_cfg_dict.get("max_new_tokens", 320)),
        temperature=float(comp_cfg_dict.get("temperature", 0.4)),
        top_p=float(comp_cfg_dict.get("top_p", 0.9)),
        repetition_penalty=float(comp_cfg_dict.get("repetition_penalty", 1.02)),
        seed=comp_cfg_dict.get("seed", 42),
    )

    # ---------- Parse JSON inputs ----------
    entities: List[Dict[str, Any]] = _parse_json_arg(args.entities, [])
    evidence: List[Dict[str, Any]] = _parse_json_arg(args.evidence, [])
    last_turns: List[str] = _parse_json_arg(args.last_turns, [])

    # ---------- Init composer ----------
    comp = Qwen3Composer(
        model_name=model_name,
        gen_cfg=gen_cfg,
        hf_token=args.hf_token or os.environ.get("HF_TOKEN"),
    )

    # ---------- Compose & print ----------
    out = comp.compose(
        intent=args.intent,
        entities=entities,
        evidence=evidence,
        history_summary=args.history_summary,
        last_turns=last_turns,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
