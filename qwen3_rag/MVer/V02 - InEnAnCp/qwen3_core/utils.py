# qwen3_core/utils.py
"""
Utilities for Qwen3 NLU:
- load_qwen: load tokenizer/model (GPU if available).
- generate_text: run text generation with timing and deterministic seed.
- extract_json: robustly extract the first JSON object from model output.
- make_uuid: helper for unique IDs.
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


def load_qwen(model_name: str, hf_token: Optional[str] = None):
    """
    ✅ CHANGED: Optimized for A40 (bfloat16 + Flash Attention 2)
    Load Qwen tokenizer and model.
    - Uses GPU automatically if available (device_map='auto', dtype=float16/bfloat16), else CPU (float32).
    - Injects HF token when provided or found in HF_TOKEN env var.
    """
    token = hf_token or os.environ.get("HF_TOKEN")
    common_kwargs = {"trust_remote_code": True}
    if token:
        common_kwargs["token"] = token
    
    # ✅ --- START: Optimized device and dtype setup ---
    dtype = torch.float32
    device = "cpu"
    attn_impl = "eager" # Default fallback
    
    if torch.cuda.is_available():
        device = "cuda:0" # Explicitly use the first GPU
        if torch.cuda.is_bf16_supported():
            # A40 supports bfloat16 and Flash Attention 2
            dtype = torch.bfloat16 
            attn_impl = "flash_attention_2"
        else:
            # Fallback for older GPUs
            dtype = torch.float16
            attn_impl = "sdpa" # Scaled Dot Product Attention (PyTorch 2.x default)
    
    print(f"Loading tokenizer: {model_name}")
    tokenizer = AutoTokenizer.from_pretrained(model_name, **common_kwargs)
    
    print(f"Loading model to {device} with dtype={dtype} and attn_impl={attn_impl}...")
    
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        device_map=device, # Pin model to the chosen device
        torch_dtype=dtype,
        attn_implementation=attn_impl, # Use Flash Attention 2
        **common_kwargs,
    )
    
    # ✅ (Optional but Recommended) Use torch.compile for massive speedup
    try:
        print("Compiling model with torch.compile (this may take a minute)...")
        # mode="reduce-overhead" is great for LLMs (faster than default)
        model = torch.compile(model, mode="reduce-overhead", fullgraph=True)
        print("Model compiled successfully. Ready for inference.")
    except Exception as e:
        print(f"Warning: torch.compile failed (will run slower): {e}")
        print("Continuing with uncompiled model.")
    # ✅ --- END: Optimized device and dtype setup ---
        
    return tokenizer, model


def generate_text(model, tokenizer, prompt: str, gen_cfg: Dict[str, Any]) -> Tuple[str, int]:
    """
    Run a single generate() call and return (decoded_text, latency_ms).
    gen_cfg keys (optional): max_new_tokens, temperature, top_p, repetition_penalty, seed
    """
    set_seed(gen_cfg.get("seed"))
    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
    
    # ✅ --- START: โค้ดที่แก้ไข ---
    # This logic correctly handles temperature=0.0 by setting do_sample=False
    do_sample = gen_cfg.get("do_sample", gen_cfg.get("temperature", 0.1) > 1e-5)

    # 1. สร้าง kwargs พื้นฐาน
    gen_kwargs = dict(
        max_new_tokens=gen_cfg.get("max_new_tokens", 192),
        do_sample=do_sample,
        repetition_penalty=gen_cfg.get("repetition_penalty", 1.0),
        pad_token_id=tokenizer.eos_token_id,
        eos_token_id=tokenizer.eos_token_id,
    )

    # 2. เพิ่มพารามิเตอร์สำหรับ Sampling (ถ้าจำเป็นเท่านั้น)
    # When temperature=0.0, do_sample=False, and this block is skipped.
    if do_sample:
        gen_kwargs["temperature"] = gen_cfg.get("temperature", 0.1)
        gen_kwargs["top_p"] = gen_cfg.get("top_p", 0.9)
    # ✅ --- END: โค้ดที่แก้ไข ---

    t0 = time.time()
    
    # Use torch.inference_mode() for max speed and less memory
    with torch.inference_mode():
        outputs = model.generate(**inputs, **gen_kwargs)
        
    text = tokenizer.decode(outputs[0], skip_special_tokens=True)
    ms = int((time.time() - t0) * 1000)
    return text, ms

# --- Robust JSON Extraction ---
JSON_FUNCTION_CALL_RE = re.compile(r"extract_nlu\s*\((.*?)\)", re.S)
JSON_CODE_BLOCK_RE = re.compile(r"```json\s*(\{.*?\}\s*)```", re.S)
JSON_OBJECT_RE = re.compile(r"(\{.*?\})", re.S)


def extract_json(text: str) -> Dict[str, Any]:
    """
    Robustly extract the first valid JSON object by checking multiple formats.
    """
    json_text = None
    
    # 1. Try Function Call
    match = JSON_FUNCTION_CALL_RE.search(text)
    if match:
        json_text = match.group(1).strip()

    # 2. Try JSON Code Block (if 1 failed)
    if json_text is None:
        match = JSON_CODE_BLOCK_RE.search(text)
        if match:
            json_text = match.group(1).strip()
            
    # 3. Try Standalone JSON Object (if 1 and 2 failed)
    if json_text is None:
        match = JSON_OBJECT_RE.search(text)
        if match:
            json_text = match.group(1).strip()

    if json_text is None:
        raise ValueError("No JSON object or function call found in model output.")
        
    try:
        return orjson.loads(json_text)
    except orjson.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON from model: {e}")


def make_uuid() -> str:
    """Return a random UUID string."""
    return str(uuid.uuid4())