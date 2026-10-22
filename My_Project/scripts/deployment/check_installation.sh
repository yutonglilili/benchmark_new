#!/usr/bin/env bash
set -Eeuo pipefail

ROLE="${2:-}"
if [[ "${1:-}" != "--role" || ( "${ROLE}" != "local" && "${ROLE}" != "remote" ) ]]; then
    echo "Usage: scripts/deployment/check_installation.sh --role local|remote" >&2
    exit 2
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
CHECKPOINT="${PROJECT_ROOT}/third_party/contact_graspnet_pytorch/checkpoints/contact_graspnet/checkpoints/model.pt"

python - <<PY
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys

role = "${ROLE}"
required = (
    ("torch", "fastapi", "uvicorn", "vllm", "sam3", "lyt-isaac-project")
    if role == "remote"
    else ("torch", "isaacsim", "isaaclab", "nvidia-curobo", "sam3", "lyt-isaac-project", "open3d", "decord", "pycocotools")
)
failed = False
print(f"Python: {sys.version.split()[0]} ({sys.executable})")
for package in required:
    try:
        print(f"{package}: {version(package)}")
    except PackageNotFoundError:
        print(f"MISSING: {package}")
        failed = True

import torch
for module in (("open3d", "decord", "pycocotools") if role == "local" else ()):
    try:
        __import__(module)
        print(f"{module} import: OK")
    except Exception as error:
        print(f"MISSING/UNUSABLE: {module}: {error}")
        failed = True
print(f"CUDA available: {torch.cuda.is_available()}")
if torch.cuda.is_available():
    print(f"CUDA device: {torch.cuda.get_device_name(0)}")
else:
    failed = True

if role == "remote":
    import importlib.metadata as metadata
    if not torch.__version__.startswith("2.9.1"):
        print(f"WRONG: remote vLLM requires torch 2.9.1, got {torch.__version__}")
        failed = True
    if metadata.version("vllm") != "0.15.0":
        print(f"WRONG: remote stack requires vllm 0.15.0, got {metadata.version('vllm')}")
        failed = True
    try:
        import vllm
        print(f"vLLM import: OK ({vllm.__version__})")
    except Exception as error:
        print(f"vLLM import failed: {error}")
        failed = True
    try:
        import sam3
        from sam3.model_builder import build_sam3_image_model
        root = Path("${PROJECT_ROOT}").resolve()
        assert Path(sam3.__file__).resolve().is_relative_to(root / "third_party/sam3")
        print(f"Project-local SAM3 import: OK ({sam3.__file__})")
    except Exception as error:
        print(f"SAM3 import failed: {error}")
        failed = True

if role == "local":
    import curobo
    import curobo._src.geom.data
    import sam3
    root = Path("${PROJECT_ROOT}").resolve()
    assert Path(curobo.__file__).resolve().is_relative_to(root / "third_party/curobo")
    assert Path(sam3.__file__).resolve().is_relative_to(root / "third_party/sam3")
    assert (root / "assets/robots/ARX-lift2/urdf/lift2.urdf").is_file()
    assert (root / "third_party/sam3/sam3/assets/bpe_simple_vocab_16e6.txt.gz").is_file()
    print("Project-local CuRobo, SAM3, tokenizer, and Lift2 assets: OK")

if failed:
    raise SystemExit(1)
PY

if [[ ! -s "${CHECKPOINT}" ]]; then
    echo "MISSING: ${CHECKPOINT}" >&2
    exit 1
fi

echo "Contact-GraspNet checkpoint: $(wc -c < "${CHECKPOINT}") bytes"
echo "Installation check passed for role: ${ROLE}"
