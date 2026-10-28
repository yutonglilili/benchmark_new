#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
cd "${PROJECT_ROOT}"

if [[ "${ROBOLAB_ENV_LOADED:-0}" != "1" && -f "${PROJECT_ROOT}/.env" ]]; then
    set -a
    source "${PROJECT_ROOT}/.env"
    set +a
fi

if [[ "${CAPX_MODEL_PROVIDER:-qwen}" != "qwen" ]]; then
    echo "CAPX_MODEL_PROVIDER must be qwen for this pilot" >&2
    exit 2
fi
SERVICE_CONFIG="${SERVICE_CONFIG:-configs/agent_tools/services_local_models.yaml}"
PILOT_ROOT="${QWEN_PILOT_OUTPUT_ROOT:-/data-training/lyt/outputs/capx_qwen_5_tasks}"
MODELS=(Qwen3.8-27B-FP8)
if [[ -n "${QWEN_PILOT_MODELS:-}" ]]; then
    read -r -a MODELS <<< "${QWEN_PILOT_MODELS}"
fi

# Four independent one-GPU services, each configured for max_num_seqs=8.
# Override both lists together when the SSH tunnel or served names differ.
export CAPX_QWEN_ENDPOINTS="${CAPX_QWEN_ENDPOINTS:-http://127.0.0.1:8000/v1,http://127.0.0.1:8001/v1,http://127.0.0.1:8002/v1,http://127.0.0.1:8003/v1}"
export CAPX_QWEN_SERVED_MODELS="${CAPX_QWEN_SERVED_MODELS:-Qwen3.8-27B-FP8-gpu3,Qwen3.8-27B-FP8-gpu6-mm,Qwen3.8-27B-FP8-gpu7,Qwen3.8-27B-FP8-gpu5}"
export CAPX_WORKERS_PER_GPU="${CAPX_WORKERS_PER_GPU:-4}"
export CAPX_QWEN_ENABLE_THINKING="${CAPX_QWEN_ENABLE_THINKING:-false}"
export CAPX_QWEN_REASONING_EFFORT="${CAPX_QWEN_REASONING_EFFORT:-low}"
export QWEN_MAX_TOKENS="${QWEN_MAX_TOKENS:-20480}"

exec "${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}" \
    scripts/capx/run_capx_qwen_pilot_parallel.py \
    --models "${MODELS[@]}" \
    --output-root "${PILOT_ROOT}" \
    --service-config "${SERVICE_CONFIG}" \
    "$@"
