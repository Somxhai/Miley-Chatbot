# Utility helpers for loading Qwen3 and safe JSON extraction
# - Comments in English for developers
# - Model outputs should be Thai (handled in prompts of caller scripts)

import os
import re
import time
import uuid
from typing import Any, Dict, Optional

import orjson
import torch
import yaml
from transformers import AutoTokenizer, AutoModelForCausalLM


def load_config(path: str = "config.yaml") -> Dict[str, Any]:
    """Load YAML config file into a Python dict."""
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def set_seed(seed: Optional[int] = None) -> None:
    """Set random seeds for reproducibility across Python, NumPy, and PyTorch."""
    if seed is None:
        return
    import random
    import numpy as np

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_qwen(model_name: str, hf_token: Optional[str] = None):
    """
    Load Qwen tokenizer and model.
    - Uses GPU if available (device_map='auto', dtype=float16), else CPU (float32).
    - Reads HF token from parameter or environment variable HF_TOKEN.
    """
    token = hf_token or os.environ.get("HF_TOKEN")

    # Build kwargs for from_pretrained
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


def generate_text(model, tokenizer, prompt: str, gen_cfg: Dict[str, Any]) -> str:
    """
    Basic generate wrapper with timing.
    Returns (text, elapsed_ms).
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


# Broad JSON object capture: first {...} block (single object expected)
JSON_BLOCK_RE = re.compile(r"\{.*\}", re.S)


def extract_json(text: str) -> Dict[str, Any]:
    """
    Extract the first JSON object from a model output string using a broad regex.
    - Raises ValueError if not found or if the top-level is not an object.
    - Uses orjson for speed and strictness.
    """
    m = JSON_BLOCK_RE.search(text)
    if not m:
        raise ValueError("No JSON object found in model output.")
    obj = orjson.loads(m.group(0))
    if not isinstance(obj, dict):
        raise ValueError("Top-level JSON is not an object.")
    return obj


def make_uuid() -> str:
    """Generate a random UUID string."""
    return str(uuid.uuid4())
