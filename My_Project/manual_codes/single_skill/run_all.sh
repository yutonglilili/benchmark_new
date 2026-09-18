#!/usr/bin/env bash
# Real Isaac tests of the active 24-task set. Optional arguments select tasks.
# GPU_IDS="0 1" SEED_IDS="1 2" bash manual_codes/single_skill/run_all.sh task_01_banana_plate
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON="${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
LOG_DIR="${LOG_DIR:-outputs/manual24_$(date +%Y%m%d_%H%M%S)}"
read -ra GPUS <<< "${GPU_IDS:-0 1 2 3 4 5}"
read -ra SEEDS <<< "${SEED_IDS:-1}"
exec "${PYTHON}" scripts/run_manual_single_skill_suite.py \
    --oracle --output-dir "${LOG_DIR}" --gpus "${GPUS[@]}" --seeds "${SEEDS[@]}" --tasks "$@"
