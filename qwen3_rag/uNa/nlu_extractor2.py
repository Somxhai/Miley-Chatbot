#!/usr/bin/env python3
"""
nlu_extractor.py — CLI entrypoint for Qwen3 NLU (intent + entities → JSON)

Usage examples:
  python nlu_extractor.py --text "เช็คสต็อก เลย์ รสคลาสสิก"
  python nlu_extractor.py --text "ราคาโออิชิเท่าไหร่" --history "ถามเรื่องเครื่องดื่ม"
  python nlu_extractor.py --text "สวัสดี" --config ./config.yaml

Notes:
- Comments are in English for developers.
- Output is a single JSON object per your schema.
"""

import argparse
import json
import os
from typing import Any, Dict

# Load config + NLU from the package
from qwen3_core.utils import load_config
from qwen3_core.nlu import Qwen3NLU, NLUGenerateConfig


def main():
    # ---------- CLI args ----------
    ap = argparse.ArgumentParser(description="Qwen3 NLU Extractor (CLI)")
    ap.add_argument("--text", required=True, help="User text (e.g., from LINE)")
    ap.add_argument("--history", default="", help="Optional short tail history (1–2 turns)")
    ap.add_argument("--config", default="config.yaml", help="Path to YAML config file")
    ap.add_argument("--model", default=None, help="Override model name (else take from config)")
    ap.add_argument("--hf-token", default=None, help="Optional Hugging Face token (else env HF_TOKEN)")
    # Optional overrides for generation config
    ap.add_argument("--temperature", type=float, default=None, help="Override temperature for NLU")
    ap.add_argument("--max-new-tokens", type=int, default=None, help="Override max_new_tokens for NLU")
    ap.add_argument("--top-p", type=float, default=None, help="Override top_p for NLU")
    ap.add_argument("--repetition-penalty", type=float, default=None, help="Override repetition_penalty for NLU")
    ap.add_argument("--seed", type=int, default=None, help="Override seed for NLU")
    args = ap.parse_args()

    # ---------- Load config ----------
    cfg: Dict[str, Any] = load_config(args.config)
    model_name = args.model or cfg.get("model_name", "Qwen/Qwen3-1.8B")

    # Build generation config from YAML + CLI overrides
    nlu_cfg_dict: Dict[str, Any] = dict(cfg.get("nlu_generation", {}))
    if args.temperature is not None:
        nlu_cfg_dict["temperature"] = args.temperature
    if args.max_new_tokens is not None:
        nlu_cfg_dict["max_new_tokens"] = args.max_new_tokens
    if args.top_p is not None:
        nlu_cfg_dict["top_p"] = args.top_p
    if args.repetition_penalty is not None:
        nlu_cfg_dict["repetition_penalty"] = args.repetition_penalty
    if args.seed is not None:
        nlu_cfg_dict["seed"] = args.seed

    gen_cfg = NLUGenerateConfig(
        max_new_tokens=int(nlu_cfg_dict.get("max_new_tokens", 192)),
        temperature=float(nlu_cfg_dict.get("temperature", 0.1)),
        top_p=float(nlu_cfg_dict.get("top_p", 0.9)),
        repetition_penalty=float(nlu_cfg_dict.get("repetition_penalty", 1.0)),
        seed=nlu_cfg_dict.get("seed", 42),
    )

    # ---------- Initialize NLU engine ----------
    nlu = Qwen3NLU(
        model_name=model_name,
        gen_cfg=gen_cfg,
        hf_token=args.hf_token or os.environ.get("HF_TOKEN"),
    )

    # ---------- Run once & print JSON ----------
    result = nlu.run(user_text=args.text, history_tail=args.history)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
