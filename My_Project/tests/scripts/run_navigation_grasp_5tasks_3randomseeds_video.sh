#!/usr/bin/env bash
set -euo pipefail

ROOT="/home/lyt/benchmark_new/My_Project"
OUTPUT_ROOT="${1:-${ROOT}/outputs/navigation_grasp_5tasks_3randomseeds_video_20260913-1612}"
RUNNER="${ROOT}/policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py"
PYTHON="/home/lyt/miniconda3/envs/lyt_isaac50/bin/python"
SERVICE_CONFIG="${ROOT}/configs/agent_tools/services_remote_models.yaml"
REFERENCE_ROOT="${ROOT}/outputs/navigation_grasp_ik_multistart_5tasks_4seeds_20260913-032700/oracle"

mkdir -p "${OUTPUT_ROOT}/logs"
set -a
source "${ROOT}/.env"
set +a
export OMNI_KIT_ACCEPT_EULA=YES
export ACCEPT_EULA=Y
export PRIVACY_CONSENT=Y

declare -a PIDS=()

launch_task() {
    local label="$1"
    local gpu="$2"
    local task_file="$3"
    local task_assets="$4"
    local seed_a="$5"
    local seed_b="$6"
    local seed_c="$7"
    local replay_code="${REFERENCE_ROOT}/${label}/oracle_code.py"
    local task_output="${OUTPUT_ROOT}/${label}"
    local log_file="${OUTPUT_ROOT}/logs/${label}.log"

    (
        export CUDA_VISIBLE_DEVICES="${gpu}"
        "${PYTHON}" -u "${RUNNER}" \
            --task-file "${ROOT}/${task_file}" \
            --replay-code "${replay_code}" \
            --instance-ids "${seed_a}" "${seed_b}" "${seed_c}" \
            --output-dir "${task_output}" \
            --service-config "${SERVICE_CONFIG}" \
            --seed-file "${ROOT}/${task_assets}/seeds/manifest.json" \
            --evaluation-mode diagnostic \
            --seed-timeout-seconds 600 \
            --headless \
            --device cuda:0 \
            --record-video
    ) >"${log_file}" 2>&1
    printf '%s\t%s\n' "${label}" "$?" >"${OUTPUT_ROOT}/logs/${label}.status"
}

launch_task task01 0 \
    robolab/tasks/single_skill_tasks/task_01_banana_plate.py \
    assets/optimized_sinle_skill_tasks_small/Task_01_banana_plate \
    20 23 29 &
PIDS+=("$!")

launch_task task02 1 \
    robolab/tasks/single_skill_tasks/task_02_apple_plate.py \
    assets/optimized_sinle_skill_tasks_small/Task_02_apple_plate \
    1 23 25 &
PIDS+=("$!")

launch_task task05 2 \
    robolab/tasks/single_skill_tasks/task_05_coke_opened_basket.py \
    assets/optimized_sinle_skill_tasks_small/Task_05_coke_opened_basket \
    1 6 11 &
PIDS+=("$!")

launch_task task07 3 \
    robolab/tasks/single_skill_tasks/task_07_cup_opened_cabinet.py \
    assets/optimized_sinle_skill_tasks_small/Task_07_cup_opened_cabinet \
    5 21 30 &
PIDS+=("$!")

launch_task task09 4 \
    robolab/tasks/single_skill_tasks/task_09_redbull_opened_drawer.py \
    assets/optimized_sinle_skill_tasks_small/Task_09_redbull_opened_drawer \
    6 12 14 &
PIDS+=("$!")

exit_code=0
for pid in "${PIDS[@]}"; do
    if ! wait "${pid}"; then
        exit_code=1
    fi
done
printf '%s\n' "${exit_code}" >"${OUTPUT_ROOT}/logs/suite.status"
exit "${exit_code}"
