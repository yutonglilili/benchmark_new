#!/usr/bin/env bash
set -Eeuo pipefail

# Convenience wrapper run on the Isaac host.  It starts SAM3 on the configured
# remote host; all model loading and GPU allocation happen there.
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a
[[ -n "${REMOTE_HOST:-}" && -n "${REMOTE_USER:-}" ]] || {
  echo "Set REMOTE_HOST and REMOTE_USER in .env" >&2; exit 2;
}
REMOTE_ROOT="${REMOTE_PROJECT_ROOT:-~/benchmark_new/My_Project}"
ssh -p "${REMOTE_SSH_PORT:-22}" \
  "${REMOTE_USER}@${REMOTE_HOST}" \
  "cd ${REMOTE_ROOT} && bash scripts/deployment/start_remote_sam3.sh"
