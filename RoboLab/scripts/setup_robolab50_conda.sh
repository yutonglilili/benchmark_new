#!/usr/bin/env bash
# Create a Conda environment for RoboLab with Isaac Lab 2.2 / Isaac Sim 5.0.
# cuRobo is intentionally not installed by this script.

set -Eeuo pipefail

ENV_NAME="${1:-robolab50}"
UV_VERSION="${UV_VERSION:-0.11.21}"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

die() {
    echo "Error: $*" >&2
    exit 1
}

command -v conda >/dev/null 2>&1 || die \
    "conda was not found. Install Miniconda/Anaconda and make conda available in PATH."

[[ -f "${REPO_ROOT}/pyproject.toml" ]] || die \
    "pyproject.toml was not found at ${REPO_ROOT}. Run this script from a complete RoboLab checkout."
[[ -f "${REPO_ROOT}/uv.lock" ]] || die \
    "uv.lock was not found at ${REPO_ROOT}."

echo "RoboLab repository: ${REPO_ROOT}"
echo "Conda environment:   ${ENV_NAME}"
echo "Dependency stack:    Isaac Lab 2.2.0 / Isaac Sim 5.0.0"
echo

if conda env list | awk 'NF && $1 !~ /^#/ { print $1 }' | grep -Fxq -- "${ENV_NAME}"; then
    echo "Conda environment '${ENV_NAME}' already exists; it will be synchronized."
else
    echo "Creating Conda environment '${ENV_NAME}' with Python 3.11..."
    conda create --yes --name "${ENV_NAME}" python=3.11 pip
fi

ENV_PREFIX="$(conda run --no-capture-output --name "${ENV_NAME}" \
    python -c 'import sys; print(sys.prefix)')"
ENV_PYTHON="${ENV_PREFIX}/bin/python"
ENV_UV="${ENV_PREFIX}/bin/uv"

PYTHON_MINOR="$("${ENV_PYTHON}" -c \
    'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
[[ "${PYTHON_MINOR}" == "3.11" ]] || die \
    "environment '${ENV_NAME}' uses Python ${PYTHON_MINOR}; RoboLab requires Python 3.11."

echo "Installing uv ${UV_VERSION} into the Conda environment..."
"${ENV_PYTHON}" -m pip install --upgrade "uv==${UV_VERSION}"

echo "Synchronizing the locked RoboLab/Isaac Sim dependencies..."
(
    cd "${REPO_ROOT}"
    # An absolute UV_PROJECT_ENVIRONMENT makes uv install into this Conda
    # prefix instead of creating the default project-local .venv.
    UV_PROJECT_ENVIRONMENT="${ENV_PREFIX}" \
        "${ENV_UV}" sync \
        --locked \
        --inexact \
        --extra isaac50
)

# Persist Isaac Sim's documented EULA acceptance variables in this Conda env.
# Running this installer and using Isaac Sim is subject to NVIDIA's license.
conda env config vars set --name "${ENV_NAME}" \
    OMNI_KIT_ACCEPT_EULA=YES \
    ACCEPT_EULA=Y >/dev/null

echo "Checking installed package consistency..."
"${ENV_UV}" pip check --python "${ENV_PYTHON}"

echo "Verifying RoboLab, Isaac Lab, Isaac Sim, and PyTorch..."
"${ENV_PYTHON}" - <<'PY'
from importlib.metadata import version

import robolab
import torch

assert version("isaaclab") == "2.2.0", version("isaaclab")
assert version("isaacsim") == "5.0.0.0", version("isaacsim")

print(f"RoboLab:   {version('robolab')}")
print(f"Isaac Lab: {version('isaaclab')}")
print(f"Isaac Sim: {version('isaacsim')}")
print(f"PyTorch:   {torch.__version__}")
print(f"Torch CUDA runtime: {torch.version.cuda}")
if torch.cuda.is_available():
    print(f"GPU: {torch.cuda.get_device_name(0)}")
else:
    print("WARNING: PyTorch cannot access an NVIDIA GPU. Check the host NVIDIA driver.")
PY

cat <<EOF

Installation completed successfully.

Activate it with:
  conda activate ${ENV_NAME}

Then run RoboLab commands from:
  ${REPO_ROOT}

Note: cuRobo was intentionally not installed.
EOF
