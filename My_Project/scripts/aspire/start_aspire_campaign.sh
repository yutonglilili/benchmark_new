#!/usr/bin/env bash
set -Eeuo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
exec "${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}" "${PROJECT_ROOT}/scripts/benchmark.py" run --architecture aspire "$@"
