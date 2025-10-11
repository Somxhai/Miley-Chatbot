"""
Utilities for Qwen3 projects:
- load_qwen: load tokenizer/model with GPU support.
- generate_text: run HF generate with timing.
- extract_json: robustly parse a JSON object from model outputs (if needed).
- make_uuid: convenience UUID generator.
"""

from __future__ import annotations
import os
import re
import time
import uuid
from typing import Any, Dict, Optional, Tuple

import orjson
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM


# ---------- Reproducibility ----------

def set_seed(seed: Optional[int] = None) -> None:
    """Set seeds across Python/NumPy/PyTorch for reproducibility."""
    if seed is None:
        return
    import random
    import numpy as np
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


# ---------- Model loading ----------

def load_qwen(model_name: str, hf_token: Optional[str] = None):
    """
    Load Qwen tokenizer and model.
    - Uses GPU automatically if available (device_map='auto', dtype=float16), else CPU (float32).
    - Injects HF token when provided or found in HF_TOKEN env var.
    """
    token = hf_token or os.environ.get("HF_TOKEN")
    common_kwargs = {"trust_remote_code": True}
    if token:
        common_kwargs["token"] = token

    tokenizer = AutoTokenizer.from_pretrained(model_name, **common_kwargs)
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        device_map="auto" if torch.cuda.is_available() else None,
        torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
        **common_kwargs,
    )
    return tokenizer, model


# ---------- Text generation ----------

def generate_text(model, tokenizer, prompt: str, gen_cfg: Dict[str, Any]) -> Tuple[str, int]:
    """
    Run a single generate() call and return (decoded_text, latency_ms).
    gen_cfg keys (optional): max_new_tokens, temperature, top_p, repetition_penalty, seed
    """
    set_seed(gen_cfg.get("seed"))

    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
    gen_kwargs = dict(
        max_new_tokens=gen_cfg.get("max_new_tokens", 256),
        temperature=gen_cfg.get("temperature", 0.7),
        top_p=gen_cfg.get("top_p", 0.9),
        do_sample=True,
        repetition_penalty=gen_cfg.get("repetition_penalty", 1.0),
        pad_token_id=tokenizer.eos_token_id,
        eos_token_id=tokenizer.eos_token_id,
    )

    t0 = time.time()
    outputs = model.generate(**inputs, **gen_kwargs)
    text = tokenizer.decode(outputs[0], skip_special_tokens=True)
    ms = int((time.time() - t0) * 1000)
    return text, ms


# ---------- JSON parsing helper ----------

# Capture the first {...} block (single JSON object expected)
JSON_BLOCK_RE = re.compile(r"\{.*\}", re.S)

def extract_json(text: str) -> Dict[str, Any]:
    """
    Extract the first JSON object from text using a broad regex and parse with orjson.
    Raises:
        ValueError if no JSON object is found or the top-level is not a dict.
    """
    m = JSON_BLOCK_RE.search(text)
    if not m:
        raise ValueError("No JSON object found in model output.")
    obj = orjson.loads(m.group(0))
    if not isinstance(obj, dict):
        raise ValueError("Top-level JSON is not an object.")
    return obj


# ---------- Misc ----------

def make_uuid() -> str:
    """Return a random UUID string."""
    return str(uuid.uuid4())
