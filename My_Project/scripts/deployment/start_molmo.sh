#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

export CUDA_VISIBLE_DEVICES="${MOLMO_CUDA_VISIBLE_DEVICES:-0}"
MOLMO_MAX_LEN="${MOLMO_MAX_MODEL_LEN:-4096}"
MOLMO_BATCH_TOKENS="${MOLMO_MAX_NUM_BATCHED_TOKENS:-${MOLMO_MAX_LEN}}"
exec python -m vllm.entrypoints.openai.api_server \
    --model "${MOLMO_MODEL:-allenai/Molmo2-8B}" \
    --host "${MOLMO_HOST:-0.0.0.0}" \
    --port "${MOLMO_PORT:-8123}" \
    --dtype bfloat16 \
    --gpu-memory-utilization "${MOLMO_GPU_MEMORY_UTILIZATION:-0.70}" \
    --max-model-len "${MOLMO_MAX_LEN}" \
    --max-num-batched-tokens "${MOLMO_BATCH_TOKENS}" \
    --trust-remote-code
