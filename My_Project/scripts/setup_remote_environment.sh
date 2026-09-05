#!/usr/bin/env bash
set -Eeuo pipefail

ENV_NAME="${1:-lyt_remote_models}"

die() {
    echo "Error: $*" >&2
    exit 1
}

command -v conda >/dev/null 2>&1 || die "conda is required. See QUICK_START.md."
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

if ! conda env list | awk 'NF && $1 !~ /^#/ { print $1 }' | grep -Fxq -- "${ENV_NAME}"; then
    conda env create --name "${ENV_NAME}" --file "${PROJECT_ROOT}/environment.remote.yml"
else
    conda env update --name "${ENV_NAME}" --file "${PROJECT_ROOT}/environment.remote.yml"
fi

ENV_PREFIX="$(conda run --no-capture-output --name "${ENV_NAME}" python -c 'import sys; print(sys.prefix)')"
ENV_PYTHON="${ENV_PREFIX}/bin/python"
"${ENV_PYTHON}" -m pip install --upgrade pip "setuptools<81" wheel
# Keep the remote inference stack independent from the local Isaac/CuRobo lock.
# vLLM 0.15.0 must load against the matching PyTorch CUDA ABI.
"${ENV_PYTHON}" -m pip install \
    --index-url https://download.pytorch.org/whl/cu128 \
    "torch==2.9.1+cu128" "torchvision==0.24.1+cu128"
"${ENV_PYTHON}" -m pip install -r "${PROJECT_ROOT}/requirements/remote-models.txt"
"${ENV_PYTHON}" -m pip install --no-deps --editable "${PROJECT_ROOT}"
"${ENV_PYTHON}" -m pip install --editable "${PROJECT_ROOT}/third_party/sam3"
"${ENV_PYTHON}" -m pip install --no-build-isolation --editable \
    "${PROJECT_ROOT}/third_party/contact_graspnet_pytorch"

"${ENV_PYTHON}" - <<'PY'
from importlib.metadata import version

import torch
import vllm
import sam3
from sam3.model_builder import build_sam3_image_model
from contact_graspnet_pytorch.contact_grasp_estimator import GraspEstimator
from robolab.services.servers import contact_graspnet_server

print(f"vLLM:             {version('vllm')}")
print(f"PyTorch:          {torch.__version__}")
if not torch.__version__.startswith("2.9.1"):
    raise RuntimeError(f"Remote vLLM stack requires PyTorch 2.9.1, got {torch.__version__}")
if version('vllm') != "0.15.0":
    raise RuntimeError(f"Remote stack requires vLLM 0.15.0, got {version('vllm')}")
print(f"CUDA available:   {torch.cuda.is_available()}")
print(f"SAM3:             {version('sam3')} ({sam3.__file__})")
print("Contact-GraspNet: import OK")
print("RoboLab server:   import OK")
PY

echo
echo "Remote model environment ready."
echo "Activate it with: conda activate ${ENV_NAME}"
echo "Then download SAM3 and Molmo with: scripts/download_models.sh --role remote"
