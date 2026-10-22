#!/usr/bin/env bash
set -Eeuo pipefail

ROLE=""

usage() {
    cat <<'EOF'
Usage: scripts/deployment/download_models.sh --role local|remote|all

  local   Download gated facebook/sam3 and verify the repository asset.
          Use this only for the legacy/local SAM3 service layout.
  remote  Download facebook/sam3 and allenai/Molmo2-8B, then verify the
          repository asset. Run this on the model host serving all three.
  all     Download both SAM3 and Molmo, then verify the repository asset.

Models are stored in the Hugging Face cache (HF_HOME if set). Set HF_TOKEN or
run `hf auth login` first. Access to facebook/sam3 must be approved upstream.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --role) ROLE="${2:-}"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

case "${ROLE}" in
    local|remote|all) ;;
    *) usage >&2; exit 2 ;;
esac

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
if [[ -f "${PROJECT_ROOT}/.env" ]]; then
    set -a
    source "${PROJECT_ROOT}/.env"
    set +a
fi
CHECKPOINT="${PROJECT_ROOT}/third_party/contact_graspnet_pytorch/checkpoints/contact_graspnet/checkpoints/model.pt"

python -c 'import huggingface_hub' >/dev/null 2>&1 || {
    echo "Error: huggingface_hub is not installed. Activate the installed Conda environment." >&2
    exit 1
}

if [[ "${ROLE}" == "local" || "${ROLE}" == "remote" || "${ROLE}" == "all" ]]; then
    echo "Downloading SAM3 checkpoint (gated repository)..."
    python - <<'PY'
from huggingface_hub import hf_hub_download

for filename in ("config.json", "sam3.pt"):
    path = hf_hub_download(repo_id="facebook/sam3", filename=filename)
    print(f"Downloaded {filename}: {path}")
PY
fi

if [[ "${ROLE}" == "remote" || "${ROLE}" == "all" ]]; then
    echo "Downloading Molmo2-8B..."
    python - <<'PY'
from huggingface_hub import snapshot_download

path = snapshot_download(repo_id="allenai/Molmo2-8B")
print(f"Downloaded Molmo2-8B snapshot: {path}")
PY
fi

if [[ ! -f "${CHECKPOINT}" ]]; then
    echo "Error: Contact-GraspNet checkpoint is missing: ${CHECKPOINT}" >&2
    echo "Restore repository binary assets, or run git lfs pull if this repo uses LFS." >&2
    exit 1
fi

if head -n 1 "${CHECKPOINT}" | grep -Fq 'version https://git-lfs.github.com/spec/v1'; then
    echo "Contact-GraspNet checkpoint is still a Git LFS pointer; running git lfs pull."
    git -C "${PROJECT_ROOT}" lfs pull
fi

CHECKPOINT_BYTES="$(wc -c < "${CHECKPOINT}")"
if (( CHECKPOINT_BYTES < 1000000 )); then
    echo "Error: Contact-GraspNet checkpoint is unexpectedly small (${CHECKPOINT_BYTES} bytes)." >&2
    exit 1
fi

echo "Contact-GraspNet checkpoint verified: ${CHECKPOINT_BYTES} bytes"
echo "Model preparation complete for role: ${ROLE}"
