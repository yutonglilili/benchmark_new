#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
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
if [[ -z "${DASHSCOPE_API_KEY:-${QWEN_API_KEY:-}}" ]]; then
    echo "Set DASHSCOPE_API_KEY or QWEN_API_KEY before starting the pilot" >&2
    exit 2
fi

SERVICE_CONFIG="${SERVICE_CONFIG:-configs/agent_tools/services_local_models.yaml}"
PILOT_ROOT="${QWEN_PILOT_OUTPUT_ROOT:-outputs/capx_qwen_pilot_5x3}"
MODELS=(qwen3.8-flash qwen3.8-27b)
if [[ -n "${QWEN_PILOT_MODELS:-}" ]]; then
    read -r -a MODELS <<< "${QWEN_PILOT_MODELS}"
fi

exec "${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}" \
    scripts/run_capx_qwen_pilot_parallel.py \
    --models "${MODELS[@]}" \
    --output-root "${PILOT_ROOT}" \
    --service-config "${SERVICE_CONFIG}" \
    "$@"
