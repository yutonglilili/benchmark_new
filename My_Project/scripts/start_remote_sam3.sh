#!/usr/bin/env bash
set -Eeuo pipefail

# Run this script on the GPU host that owns SAM3.  The Isaac host never runs
# this script; it only calls the resulting HTTP service as `external`.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a
cd "${PROJECT_ROOT}"

PYTHON_BIN="${SAM3_PYTHON:-${PYTHON:-python}}"
HOST="${SAM3_BIND_HOST:-0.0.0.0}"
PORT="${SAM3_PORT:-8114}"
DEVICE="${SAM3_DEVICE:-cuda}"
REVISION="${SAM3_MODEL_REVISION:-sam3-default}"
export CUDA_VISIBLE_DEVICES="${SAM3_CUDA_VISIBLE_DEVICES:-0}"

command -v "${PYTHON_BIN}" >/dev/null || {
  echo "SAM3 Python not found: ${PYTHON_BIN}" >&2
  exit 2
}
echo "Starting remote SAM3 on ${HOST}:${PORT} using ${PYTHON_BIN} (device=${DEVICE})"
exec "${PYTHON_BIN}" -m robolab.services.servers.sam3_server \
  --host "${HOST}" --port "${PORT}" --device "${DEVICE}" \
  --model-revision "${REVISION}"
