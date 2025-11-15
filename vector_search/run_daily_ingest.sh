#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/opt/vector_search"
VENV_DIR="$PROJECT_DIR/vector_env"
SCRIPT="$PROJECT_DIR/milvus_insert.py"

export MILVUS_HOST="localhost"
export MILVUS_PORT="19530"
export MILVUS_DB="default"

export CATALOG_COLL="product_catalog"
export PROMOTION_COLL="product_promotion"
export INDEX_NAME="hnsw_ip"
export EMB_URL="http://localhost:8080"
export MODEL_ID="intfloat/multilingual-e5-small"
export EMBED_DIM="384"

export PG_HOST="miley-primary-database.cpmeykwcu28o.ap-southeast-2.rds.amazonaws.com"
export PG_PORT="5432"
export PG_DB="main"
export PG_USER="somchai"
export PG_PASS="9dxspFePPHPeI=%t"

# Activate venv
source "$VENV_DIR/bin/activate"

cd "$PROJECT_DIR"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Start daily ingest" >&2
python "$SCRIPT"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] End daily ingest" >&2


# --- RUN ---
# crontab -e
# 0 6 * * * /opt/miley/scripts/run_daily_ingest.sh >> /var/log/miley_ingest.log 2>&1
