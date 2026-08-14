#!/usr/bin/env bash
set -Eeuo pipefail

ENV_NAME="${1:-lyt_isaac50}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

die() {
    echo "Error: $*" >&2
    exit 1
}

command -v conda >/dev/null 2>&1 || die "conda is required."
[[ -f "${PROJECT_ROOT}/pyproject.toml" ]] || die "Incomplete project at ${PROJECT_ROOT}."

if ! conda env list | awk 'NF && $1 !~ /^#/ { print $1 }' | grep -Fxq -- "${ENV_NAME}"; then
    conda create --yes --name "${ENV_NAME}" python=3.11 pip
fi

ENV_PREFIX="$(conda run --no-capture-output --name "${ENV_NAME}" python -c 'import sys; print(sys.prefix)')"
ENV_PYTHON="${ENV_PREFIX}/bin/python"
"${ENV_PYTHON}" -m pip install --upgrade uv

(
    cd "${PROJECT_ROOT}"
    UV_PROJECT_ENVIRONMENT="${ENV_PREFIX}" "${ENV_PREFIX}/bin/uv" sync --inexact --extra isaac50
)

conda env config vars set --name "${ENV_NAME}" \
    OMNI_KIT_ACCEPT_EULA=YES \
    ACCEPT_EULA=Y >/dev/null

"${ENV_PYTHON}" - <<'PY'
from importlib.metadata import version

import robolab
import torch

print(f"Project package: {version('lyt-isaac-project')}")
print(f"Isaac Lab:       {version('isaaclab')}")
print(f"Isaac Sim:       {version('isaacsim')}")
print(f"PyTorch:         {torch.__version__}")
print(f"CUDA available:  {torch.cuda.is_available()}")
PY

echo "Environment ready. Run: conda activate ${ENV_NAME}"

