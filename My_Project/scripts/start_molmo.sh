#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

export CUDA_VISIBLE_DEVICES="${MOLMO_CUDA_VISIBLE_DEVICES:-0}"
exec python -m vllm.entrypoints.openai.api_server \
    --model "${MOLMO_MODEL:-allenai/Molmo2-8B}" \
    --host "${MOLMO_HOST:-127.0.0.1}" \
    --port "${MOLMO_PORT:-8123}" \
    --dtype bfloat16 \
    --gpu-memory-utilization "${MOLMO_GPU_MEMORY_UTILIZATION:-0.90}" \
    --max-model-len "${MOLMO_MAX_MODEL_LEN:-16384}" \
    --trust-remote-code
