#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

if [[ -z "${OPENAI_API_KEY:-}" ]]; then
    echo "Error: OPENAI_API_KEY is required in the environment or .env." >&2
    exit 1
fi

export PYTHONPATH="${PROJECT_ROOT}/policies/cap-x${PYTHONPATH:+:${PYTHONPATH}}"
exec python -m capx.serving.openrouter_server \
    --host 127.0.0.1 \
    --port "${GPT_PROXY_PORT:-8110}" \
    --base-url "${OPENAI_BASE_URL:-https://api.openai.com/v1}" \
    --api-key "${OPENAI_API_KEY}"
