#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

export CUDA_VISIBLE_DEVICES="${SAM3_CUDA_VISIBLE_DEVICES:-0}"
exec python -m robolab.services.servers.sam3_server \
    --host "${SAM3_BIND_HOST:-0.0.0.0}" \
    --port "${SAM3_PORT:-8114}" \
    --device cuda \
    --model-revision sam3-default
