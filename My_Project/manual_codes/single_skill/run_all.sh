#!/usr/bin/env bash
# Formal public-API tests: 300s, frozen scenes, real perception, <=4 workers/GPU.
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON="${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
LOG_DIR="${LOG_DIR:-/data-training/lyt/outputs/manual24_formal_300s_$(date +%Y%m%d_%H%M%S)}"
read -ra GPUS <<< "${GPU_IDS:-0 6 7}"
read -ra SEEDS <<< "${SEED_IDS:-1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16}"
TASK_ARGS=()
if (( $# )); then TASK_ARGS=(--tasks "$@"); fi
exec flock -n "/tmp/robolab-benchmark-$(id -u).lock" \
    "${PYTHON}" scripts/manual/run_formal_single_skill_suite.py \
    --output-dir "${LOG_DIR}" --gpus "${GPUS[@]}" \
    --workers-per-gpu 4 --seeds "${SEEDS[@]}" "${TASK_ARGS[@]}"
