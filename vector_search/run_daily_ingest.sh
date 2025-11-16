#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/opt/vector_search"
VENV_DIR="$PROJECT_DIR/vector_env"
SCRIPT="$PROJECT_DIR/milvus_insert.py"

# Load environment from .env (prefer $PROJECT_DIR/.env, fallback to script dir .env)
ENV_FILE="$PROJECT_DIR/.env"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -f "$ENV_FILE" ]; then
    set -o allexport
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +o allexport
elif [ -f "$SCRIPT_DIR/.env" ]; then
    set -o allexport
    # shellcheck disable=SC1090
    source "$SCRIPT_DIR/.env"
    set +o allexport
else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR: .env file not found in $ENV_FILE or $SCRIPT_DIR/.env" >&2
    exit 1
fi

# Activate venv
source "$VENV_DIR/bin/activate"

cd "$PROJECT_DIR"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Start daily ingest" >&2
python "$SCRIPT"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] End daily ingest" >&2


# --- RUN ---
# crontab -e
# 0 6 * * * /opt/miley/scripts/run_daily_ingest.sh >> /var/log/miley_ingest.log 2>&1
