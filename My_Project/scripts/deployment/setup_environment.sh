#!/usr/bin/env bash
set -Eeuo pipefail

ENV_NAME="lyt_isaac50"
ACCEPT_EULA="false"

usage() {
    cat <<'EOF'
Usage: scripts/deployment/setup_environment.sh [ENV_NAME] --accept-eula

Creates/updates the local Python 3.11 Conda environment, installs Isaac Sim
5.0, Isaac Lab 2.2, project-local CuRobo and SAM3, and evaluation dependencies.
Passing --accept-eula confirms acceptance of NVIDIA Isaac Sim's EULA.
EOF
}

for argument in "$@"; do
    case "${argument}" in
        --accept-eula) ACCEPT_EULA="true" ;;
        -h|--help) usage; exit 0 ;;
        --*) echo "Unknown option: ${argument}" >&2; usage >&2; exit 2 ;;
        *) ENV_NAME="${argument}" ;;
    esac
done

die() {
    echo "Error: $*" >&2
    exit 1
}

[[ "${ACCEPT_EULA}" == "true" ]] || die "Re-run with --accept-eula after reviewing NVIDIA Isaac Sim's EULA."
command -v conda >/dev/null 2>&1 || die "conda is required. See README.md (native environment setup)."

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/pyproject.toml" ]] || die "Incomplete project at ${PROJECT_ROOT}."

if ! conda env list | awk 'NF && $1 !~ /^#/ { print $1 }' | grep -Fxq -- "${ENV_NAME}"; then
    conda env create --name "${ENV_NAME}" --file "${PROJECT_ROOT}/environment.yml"
else
    conda env update --name "${ENV_NAME}" --file "${PROJECT_ROOT}/environment.yml"
fi

ENV_PREFIX="$(conda run --no-capture-output --name "${ENV_NAME}" python -c 'import sys; print(sys.prefix)')"
ENV_PYTHON="${ENV_PREFIX}/bin/python"
"${ENV_PYTHON}" -m pip install --upgrade pip uv

# Install the locked Harness, including the versioned dependency revisions.
# Runtime startup never rewrites installed packages.
command -v npm >/dev/null 2>&1 || die "Node.js/npm is required for the Harness runtime."
npm ci --prefix "${PROJECT_ROOT}/configs/harness" --ignore-scripts --no-audit --no-fund

if command -v git-lfs >/dev/null 2>&1 && git -C "${PROJECT_ROOT}" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "${PROJECT_ROOT}" lfs install --local
    git -C "${PROJECT_ROOT}" lfs pull
fi

(
    cd "${PROJECT_ROOT}"
    UV_PROJECT_ENVIRONMENT="${ENV_PREFIX}" "${ENV_PREFIX}/bin/uv" sync \
        --locked \
        --inexact \
        --extra isaac50 \
        --extra evaluation
)

conda env config vars set --name "${ENV_NAME}" \
    OMNI_KIT_ACCEPT_EULA=YES \
    ACCEPT_EULA=Y \
    ROBOLAB_SERVICE_PYTHON="${ENV_PYTHON}" >/dev/null

"${ENV_PYTHON}" - <<'PY'
from importlib.metadata import version

import curobo
import robolab
import sam3
import torch

print(f"Project package: {version('lyt-isaac-project')}")
print(f"Isaac Lab:       {version('isaaclab')}")
print(f"Isaac Sim:       {version('isaacsim')}")
print(f"CuRobo:          {curobo.__version__}")
print(f"SAM3:            {sam3.__version__}")
print(f"PyTorch:         {torch.__version__}")
print(f"CUDA available:  {torch.cuda.is_available()}")
PY

echo
echo "Local environment ready."
echo "Activate it with: conda activate ${ENV_NAME}"
echo "Then download SAM3 with: scripts/deployment/download_models.sh --role local"
