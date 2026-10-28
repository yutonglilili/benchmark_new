#!/usr/bin/env bash
set -Eeuo pipefail

ENV_NAME="${1:-lyt_remote_models}"
QWEN_ENV_NAME="${2:-qwen38}"

die() {
    echo "Error: $*" >&2
    exit 1
}

[[ "${ENV_NAME}" != "${QWEN_ENV_NAME}" ]] || die "Qwen and perception require separate environments (different PyTorch/vLLM versions)."

command -v conda >/dev/null 2>&1 || die "conda is required. See README.md (native environment setup)."
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"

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

# Qwen uses a newer vLLM/PyTorch stack than the perception services above.
# Install it in its own environment; the benchmark never edits dependencies
# at startup or changes a running server's inference parameters.
if ! conda env list | awk 'NF && $1 !~ /^#/ { print $1 }' | grep -Fxq -- "${QWEN_ENV_NAME}"; then
    conda create --yes --name "${QWEN_ENV_NAME}" python=3.11.16 pip
else
    conda install --yes --name "${QWEN_ENV_NAME}" python=3.11.16 pip
fi
QWEN_PREFIX="$(conda run --no-capture-output --name "${QWEN_ENV_NAME}" python -c 'import sys; print(sys.prefix)')"
"${QWEN_PREFIX}/bin/python" -m pip install -r "${PROJECT_ROOT}/requirements/qwen-runtime.txt"
"${QWEN_PREFIX}/bin/python" - "${PROJECT_ROOT}/configs/qwen" <<'PY'
from importlib.metadata import distribution
from pathlib import Path
import hashlib
import json
import shutil
import sys

source = Path(sys.argv[1])
manifest = json.loads((source / 'manifest.json').read_text())
installed = distribution('vllm')
if installed.version != manifest['vllm_version']:
    raise RuntimeError(f"Expected vLLM {manifest['vllm_version']}, got {installed.version}")
for name, digest in manifest['revised_source_sha256'].items():
    original = source / name
    if hashlib.sha256(original.read_bytes()).hexdigest() != digest:
        raise RuntimeError(f'Qwen source checksum mismatch: {name}')
    shutil.copyfile(original, installed.locate_file(name))
print(f"Qwen: vLLM {installed.version}; {len(manifest['revised_source_sha256'])} revised native source files installed")
PY

echo
echo "Remote model environment ready."
echo "Activate it with: conda activate ${ENV_NAME}"
echo "Qwen environment: conda activate ${QWEN_ENV_NAME}"
echo "Then download SAM3 and Molmo with: scripts/deployment/download_models.sh --role remote"
