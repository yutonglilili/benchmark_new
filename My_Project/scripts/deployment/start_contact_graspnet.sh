#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export CUDA_VISIBLE_DEVICES="${CONTACT_CUDA_VISIBLE_DEVICES:-0}"
exec python -m robolab.services.servers.contact_graspnet_server \
    --host "${CONTACT_GRASPNET_HOST:-0.0.0.0}" \
    --port "${CONTACT_GRASPNET_PORT:-8115}" \
    --device cuda:0 \
    --vendor-root "${PROJECT_ROOT}/third_party/contact_graspnet_pytorch" \
    --model-revision contact-graspnet-pytorch
