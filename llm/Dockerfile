FROM nvidia/cuda:11.8.0-devel-ubuntu22.04

# ตั้ง environment
ENV HF_HOME=/workspace/cache
ENV PYTHONUNBUFFERED=1
ENV HF_DATASETS_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1

# ติดตั้ง Python และ dependencies
RUN apt-get update && \
    apt-get install -y python3 python3-pip git wget && \
    rm -rf /var/lib/apt/lists/*

# ติดตั้ง PyTorch + Transformers (ไม่ต้อง bitsandbytes ถ้าใช้ bfloat16)
RUN pip3 install --upgrade pip && \
    pip3 install torch --index-url https://download.pytorch.org/whl/cu118 && \
    pip3 install transformers accelerate huggingface_hub fastapi uvicorn

# ตั้ง working directory
WORKDIR /workspace

# สร้าง cache directory
RUN mkdir -p $HF_HOME

# คัดลอกโค้ด
COPY server.py .
COPY run_qwen3.py .

# โหลดโมเดลตอน run ครั้งแรก (ไม่ใช่ตอน build)
CMD ["python3", "run_qwen3.py"]
