#!/usr/bin/env bash
set -Eeuo pipefail

# Canonical campaign entry point. The Python controller owns fixed phase
# transitions; phase-specific ASPIRE agents own reasoning and authored files.
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a
if [[ -n "${REMOTE_HOST:-}" ]]; then
  export NO_PROXY="${NO_PROXY:+${NO_PROXY},}${REMOTE_HOST}"
  export no_proxy="${no_proxy:+${no_proxy},}${REMOTE_HOST}"
fi
MANIFEST="${1:?usage: $0 <campaign-manifest.yaml> [controller args...]}"
shift
PYTHON_BIN="${ROBOLAB_EVAL_PYTHON:-${PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}}"
if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "Campaign Python is not executable: ${PYTHON_BIN}" >&2
  echo "Set ROBOLAB_EVAL_PYTHON to the lyt_isaac50 Python interpreter." >&2
  exit 2
fi
if ! "${PYTHON_BIN}" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 11) else 1)'; then
  echo "Campaign Python must be Python 3.11: ${PYTHON_BIN}" >&2
  exit 2
fi
exec "${PYTHON_BIN}" "${PROJECT_ROOT}/scripts/run_aspire_campaign.py" \
  "${MANIFEST}" "$@"
