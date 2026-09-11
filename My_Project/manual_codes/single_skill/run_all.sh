#!/usr/bin/env bash
# Run the manual single-skill programs one task at a time.
#
#   bash manual_codes/single_skill/run_all.sh task_01_banana_plate task_07_cup_opened_cabinet
#   bash manual_codes/single_skill/run_all.sh            # every task, in order
#
# External services (SAM3, Contact-GraspNet 8115, Molmo 8123) must be up.
set -uo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON="${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
SERVICE_CONFIG="${SERVICE_CONFIG:-configs/agent_tools/services_remote_models.yaml}"
LOG_DIR="${LOG_DIR:-outputs/manual_single_skill}"
mkdir -p "${LOG_DIR}"

if [[ $# -gt 0 ]]; then
    STEMS=("$@")
else
    mapfile -t STEMS < <(cd manual_codes/single_skill && ls task_*.py | sed 's/\.py$//')
fi

pass=0
fail=0
for stem in "${STEMS[@]}"; do
    printf '%-42s ' "${stem}"
    OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y \
    "${PYTHON}" policies/capx_family/evaluate_lift2.py \
        --task-file "robolab/tasks/single_skill_tasks/${stem}.py" \
        --code-file "manual_codes/single_skill/${stem}.py" \
        --service-config "${SERVICE_CONFIG}" \
        --total-trials 1 --headless --evaluation-mode fast \
        > "${LOG_DIR}/${stem}.log" 2>&1
    rc=$?
    if grep -q "'ok': True" "${LOG_DIR}/${stem}.log" && [[ ${rc} -eq 0 ]]; then
        echo "PASS"
        pass=$((pass + 1))
    else
        echo "FAIL (rc=${rc})  log: ${LOG_DIR}/${stem}.log"
        fail=$((fail + 1))
    fi
done

echo
echo "manual single-skill: pass=${pass} fail=${fail}"
