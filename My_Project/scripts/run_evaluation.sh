#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

cd "${PROJECT_ROOT}"

COMMAND=(
    python policies/capx_family/evaluate_lift2.py
    --task-file "${TASK_FILE:-robolab/tasks/apple_plate.py}"
    --service-config "${SERVICE_CONFIG:-configs/agent_tools/services_remote_models.yaml}"
    --model "${GPT_MODEL:-gpt-5.4}"
    --server-url "${GPT_SERVER_URL:-http://127.0.0.1:8110/chat/completions}"
    --ensemble-mode "${ENSEMBLE_MODE:-single}"
    --total-trials "${TOTAL_TRIALS:-1}"
    --headless
)

if [[ -n "${GPT_SERVER_API_KEY:-}" ]]; then
    COMMAND+=(--api-key "${GPT_SERVER_API_KEY}")
fi

exec "${COMMAND[@]}" "$@"
