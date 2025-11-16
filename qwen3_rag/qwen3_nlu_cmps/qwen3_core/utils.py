# qwen3_core/utils.py
"""
Utilities for Qwen3 NLU:
- load_qwen: load tokenizer/model (GPU if available) and resolve EOS.
- generate_text: run text generation with timing and deterministic seed.
- extract_json: robustly extract the first *complete* JSON object from model output.
- make_uuid: helper for unique IDs.
"""

from __future__ import annotations
import os
import re
import time
import uuid
from typing import Any, Dict, Optional, Tuple, List

import orjson   # type: ignore
import torch    # type: ignore
from transformers import AutoTokenizer, AutoModelForCausalLM    # type: ignore

# ---------------- Basics ----------------

def set_seed(seed: Optional[int] = None) -> None:
    """Set seeds across Python/NumPy/PyTorch for reproducibility."""
    if seed is None:
        return
    import random
    import numpy as np  # type: ignore

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_qwen(model_name: str, hf_token: Optional[str] = None):
    """
    Load Qwen *Instruct* model & tokenizer with correct dtype / attention,
    return (tokenizer, model, eos_token_id).
    """
    token = hf_token or os.environ.get("HF_TOKEN")
    common_kwargs = {"trust_remote_code": True}
    if token:
        common_kwargs["token"] = token

    # ---- Device / dtype / attn impl
    dtype = torch.float32
    device = "cpu"
    attn_impl = "eager"

    if torch.cuda.is_available():
        device = "cuda:0"
        if torch.cuda.is_bf16_supported():
            dtype = torch.bfloat16
            attn_impl = "sdpa"
        else:
            dtype = torch.float16
            attn_impl = "sdpa"
    else:
        print("⚠️ No CUDA device found. Running on CPU.")

    print(f"[load_qwen] tokenizer = {model_name}")
    tokenizer = AutoTokenizer.from_pretrained(model_name, **common_kwargs)

    print(f"[load_qwen] model (dtype={dtype}, attn_impl={attn_impl})")
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        device_map=None,
        torch_dtype=dtype,
        attn_implementation=attn_impl,
        **common_kwargs,
    )

    if device != "cpu":
        print(f"[load_qwen] moving model to {device} ...")
        model.to(device)

    # Resolve EOS: prefer <|im_end|> if present (Instruct)
    im_end_id = tokenizer.convert_tokens_to_ids("<|im_end|>")
    eos_id = im_end_id if im_end_id is not None else tokenizer.eos_token_id

    return tokenizer, model, eos_id


def generate_text(
    model,
    tokenizer,
    prompt: str,
    gen_cfg: Dict[str, Any],
    *,
    eos_id: Optional[int] = None
) -> Tuple[str, int]:
    """
    Run generate() and return (decoded_new_text, latency_ms).
    gen_cfg keys (optional): max_new_tokens, temperature, top_p, repetition_penalty, seed, do_sample
    """
    set_seed(gen_cfg.get("seed"))

    inputs = tokenizer(prompt, return_tensors="pt")
    inputs = {k: v.to(model.device) for k, v in inputs.items()}

    do_sample = gen_cfg.get("do_sample", gen_cfg.get("temperature", 0.0) > 1e-5)

    gen_kwargs = dict(
        max_new_tokens=gen_cfg.get("max_new_tokens", 768),
        do_sample=do_sample,
        repetition_penalty=gen_cfg.get("repetition_penalty", 1.0),
        pad_token_id=tokenizer.eos_token_id,
        eos_token_id=eos_id if eos_id is not None else tokenizer.eos_token_id,
    )
    if do_sample:
        gen_kwargs["temperature"] = gen_cfg.get("temperature", 0.1)
        gen_kwargs["top_p"] = gen_cfg.get("top_p", 0.9)

    t0 = time.time()
    with torch.inference_mode():
        outputs = model.generate(**inputs, **gen_kwargs)

    # Only decode newly generated tokens
    output_tokens = outputs[0][inputs["input_ids"].shape[1]:]
    text = tokenizer.decode(output_tokens, skip_special_tokens=True)

    ms = int((time.time() - t0) * 1000)
    return text, ms

# ---------------- Robust JSON Extraction ----------------

JSON_FUNCTION_CALL_RE = re.compile(r"extract_nlu\s*\((.*)\)\s*$", re.S)
JSON_CODE_BLOCK_RE = re.compile(r"```json\s*(\{.*)\s*```", re.S)

def _first_balanced_brace_block(s: str) -> Optional[str]:
    """
    Find the first complete JSON object `{ ... }` with balanced braces,
    aware of strings/escapes. Returns None if not found.
    """
    start = s.find("{")
    if start == -1:
        return None

    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return s[start:i+1]
    return None


def extract_json(text: str) -> Dict[str, Any]:
    """
    Robustly extract the first complete JSON object, trying:
    1) extract_nlu({...})
    2) ```json ... ```
    3) raw {...}
    """
    # 1) extract_nlu({...})
    m = JSON_FUNCTION_CALL_RE.search(text)
    if m:
        block = _first_balanced_brace_block(m.group(1))
        if block:
            return orjson.loads(block)

    # 2) fenced
    m = JSON_CODE_BLOCK_RE.search(text)
    if m:
        block = _first_balanced_brace_block(m.group(1))
        if block:
            return orjson.loads(block)

    # 3) raw
    block = _first_balanced_brace_block(text)
    if block:
        return orjson.loads(block)

    raise ValueError(f"No complete JSON object found. Raw output: '{text[:200]}'")


def make_uuid() -> str:
    """Return a random UUID string."""
    return str(uuid.uuid4())
