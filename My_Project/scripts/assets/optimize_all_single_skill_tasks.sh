#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ISAAC_SIM_PYTHON="${ISAAC_SIM_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"

if [[ ! -x "$ISAAC_SIM_PYTHON" ]]; then
    echo "Isaac Sim Python is not executable: $ISAAC_SIM_PYTHON" >&2
    exit 2
fi

export OMNI_KIT_ACCEPT_EULA="${OMNI_KIT_ACCEPT_EULA:-YES}"
export PYTHONUNBUFFERED=1
set +e
"$ISAAC_SIM_PYTHON" \
    "$PROJECT_ROOT/scripts/assets/optimize_single_skill_tasks.py" \
    --manifest "$PROJECT_ROOT/configs/single_skill_scene_optimization_24.json" \
    "$@"
python_status=$?
set -e

summary="$PROJECT_ROOT/assets/optimized_single_skill_tasks/build_summary.json"
if [[ $python_status -ne 0 ]]; then
    exit "$python_status"
fi
if [[ ! -f "$summary" ]] || ! jq -e '.failures | length == 0' "$summary" >/dev/null; then
    exit 1
fi
