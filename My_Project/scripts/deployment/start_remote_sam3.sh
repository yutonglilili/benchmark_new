#!/usr/bin/env bash
set -Eeuo pipefail

# Run this script on the GPU host that owns SAM3.  The Isaac host never runs
# this script; it only calls the resulting HTTP service as `external`.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a
cd "${PROJECT_ROOT}"

if [[ -n "${SAM3_PYTHON:-}" ]]; then
  PYTHON_BIN="${SAM3_PYTHON}"
elif [[ -n "${CONDA_PREFIX:-}" && -x "${CONDA_PREFIX}/bin/python" ]]; then
  # Respect the explicitly activated environment before looking for project
  # venvs. The supported remote deployment uses lyt_remote_models.
  PYTHON_BIN="${CONDA_PREFIX}/bin/python"
else
  PYTHON_BIN="${PYTHON:-}"
  if [[ -z "${PYTHON_BIN}" ]]; then
    for candidate in "${PROJECT_ROOT}/.venv/bin/python" \
      "${PROJECT_ROOT}/.venv-libero/bin/python" \
      "${PROJECT_ROOT}/.venv-perception/bin/python"; do
      if [[ -x "${candidate}" ]]; then PYTHON_BIN="${candidate}"; break; fi
    done
  fi
  PYTHON_BIN="${PYTHON_BIN:-python}"
fi
# SAM3 is carried as an editable source tree; make it importable even when
# the selected remote environment was not installed with `pip install -e`.
export PYTHONPATH="${PROJECT_ROOT}/third_party/sam3:${PROJECT_ROOT}:${PYTHONPATH:-}"
HOST="${SAM3_BIND_HOST:-0.0.0.0}"
PORT="${SAM3_PORT:-8114}"
DEVICE="${SAM3_DEVICE:-cuda}"
REVISION="${SAM3_MODEL_REVISION:-sam3-default}"
export CUDA_VISIBLE_DEVICES="${SAM3_CUDA_VISIBLE_DEVICES:-0}"

command -v "${PYTHON_BIN}" >/dev/null || {
  echo "SAM3 Python not found: ${PYTHON_BIN}" >&2
  exit 2
}
"${PYTHON_BIN}" -c 'from sam3.model_builder import build_sam3_image_model; from robolab.services.servers import sam3_server' >/dev/null 2>&1 || {
  echo "SAM3 or its server dependencies are unavailable to ${PYTHON_BIN}." >&2
  echo "Run: bash scripts/deployment/setup_remote_environment.sh lyt_remote_models" >&2
  echo "Then activate lyt_remote_models and retry." >&2
  exit 2
}
echo "Starting remote SAM3 on ${HOST}:${PORT} using ${PYTHON_BIN} (device=${DEVICE})"
exec "${PYTHON_BIN}" -m robolab.services.servers.sam3_server \
  --host "${HOST}" --port "${PORT}" --device "${DEVICE}" \
  --model-revision "${REVISION}"
