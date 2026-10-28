#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHON="${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
CONFIG="${PROJECT_ROOT}/configs/benchmark/aspire24_single_skill_fix_node4.yaml"
OUTPUT="${OUTPUT_DIR:-/data-training/lyt/outputs/aspire_single_skill24_ordered_node4_qwen_node1_perception_20261025_025731}"
LOG="${OUTPUT}/launcher.log"
mkdir -p "${OUTPUT}"
exec 9>"${OUTPUT}/launcher.lock"
flock -n 9 || { echo "launcher already active" >&2; exit 2; }

echo "[$(date -Is)] waiting for four free GPUs and perception services" >>"${LOG}"
while :; do
  # GPU2/4/5 host the resident node1 perception services. Pick four other
  # cards with <8 GiB allocated and no active utilization.
  mapfile -t GPUS < <(nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits \
    | awk -F', *' '$1 != 2 && $1 != 4 && $1 != 5 && $2 < 8192 && $3 < 5 {print $1}' | head -4)
  MODELS_OK=1
  for port in 18020 18021 18022 18023; do
    curl -fsS --max-time 3 "http://127.0.0.1:${port}/v1/models" >/dev/null || MODELS_OK=0
  done
  if (( ${#GPUS[@]} == 4 )) \
    && curl -fsS --max-time 3 http://127.0.0.1:8114/health >/dev/null \
    && curl -fsS --max-time 3 http://127.0.0.1:8115/health >/dev/null \
    && curl -fsS --max-time 3 http://127.0.0.1:8122/health >/dev/null \
    && (( MODELS_OK )); then
    printf '[%s] launching on GPUs %s\n' "$(date -Is)" "${GPUS[*]}" >>"${LOG}"
    exec flock -n "/tmp/robolab-benchmark-$(id -u).lock" \
      "${PYTHON}" "${PROJECT_ROOT}/scripts/benchmark.py" run --architecture aspire \
      --config "${CONFIG}" --output "${OUTPUT}" --gpus "${GPUS[0]}" "${GPUS[1]}" "${GPUS[2]}" "${GPUS[3]}" \
      >>"${LOG}" 2>&1
  fi
  sleep 30
done
