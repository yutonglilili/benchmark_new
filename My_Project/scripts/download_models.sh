#!/usr/bin/env bash
set -Eeuo pipefail

ROLE=""

usage() {
    cat <<'EOF'
Usage: scripts/download_models.sh --role local|remote|all

  local   Download gated facebook/sam3 and verify Contact-GraspNet weights.
  remote  Download allenai/Molmo2-8B and verify Contact-GraspNet weights.
  all     Download both SAM3 and Molmo, then verify Contact-GraspNet weights.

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
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
if [[ -f "${PROJECT_ROOT}/.env" ]]; then
    set -a
    source "${PROJECT_ROOT}/.env"
    set +a
fi
CHECKPOINT="${PROJECT_ROOT}/third_party/contact_graspnet_pytorch/checkpoints/contact_graspnet/checkpoints/model.pt"

command -v hf >/dev/null 2>&1 || {
    echo "Error: Hugging Face CLI not found. Activate the installed Conda environment." >&2
    exit 1
}

if [[ "${ROLE}" == "local" || "${ROLE}" == "all" ]]; then
    echo "Downloading SAM3 checkpoint (gated repository)..."
    hf download facebook/sam3 config.json sam3.pt
fi

if [[ "${ROLE}" == "remote" || "${ROLE}" == "all" ]]; then
    echo "Downloading Molmo2-8B..."
    hf download allenai/Molmo2-8B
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
