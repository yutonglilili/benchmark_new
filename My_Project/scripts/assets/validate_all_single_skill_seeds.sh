#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
ISAAC_SIM_PYTHON="${ISAAC_SIM_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
export OMNI_KIT_ACCEPT_EULA="${OMNI_KIT_ACCEPT_EULA:-YES}"
export PYTHONUNBUFFERED=1

direct=false
for argument in "$@"; do
    if [[ "$argument" == "--skip-play" || "$argument" == "--task" || "$argument" == --task=* ]]; then
        direct=true
        break
    fi
done

if [[ "$direct" == true ]]; then
    exec "${ISAAC_SIM_PYTHON}" "${SCRIPT_DIR}/validate_single_skill_seeds.py" "$@"
fi

# Isaac Sim 5.0's RTX/Hydra state can become unstable after repeatedly replacing
# large stages in one process. Keep each worker below that limit and aggregate the
# reports so this remains the single full-suite validation entry point.
batch_dir="${PROJECT_ROOT}/assets/optimized_single_skill_tasks/.seed_validation_batches"
summary="${PROJECT_ROOT}/assets/optimized_single_skill_tasks/seed_validation_summary.json"
rm -rf -- "$batch_dir"
mkdir -p -- "$batch_dir"

worker_failure=0
for first in $(seq 1 5 50); do
    last=$((first + 4))
    output="${batch_dir}/tasks_$(printf '%02d' "$first")_$(printf '%02d' "$last").json"
    task_args=()
    for number in $(seq "$first" "$last"); do
        task_args+=(--task "Task_$(printf '%02d' "$number")")
    done
    echo "[seed-batch] validating Task_$(printf '%02d' "$first")..Task_$(printf '%02d' "$last")"
    set +e
    "${ISAAC_SIM_PYTHON}" "${SCRIPT_DIR}/validate_single_skill_seeds.py" \
        "$@" "${task_args[@]}" --output "$output"
    status=$?
    set -e
    if [[ ! -s "$output" ]]; then
        echo "seed validation worker failed without a report: tasks ${first}-${last} (exit ${status})" >&2
        exit "${status:-1}"
    fi
    if [[ $status -ne 0 ]]; then
        worker_failure=1
    fi
done

tmp_summary="${summary}.tmp"
jq -s '{
    schema_version: 2,
    config: .[0].config,
    tasks_validated: (map(.tasks_validated) | add),
    seeds_statically_validated: (map(.seeds_statically_validated) | add),
    static_passed: (map(.static_passed) | add),
    static_failed: (map(.static_failed) | add),
    physics_samples: (map(.physics_samples) | add),
    physics_passed: (map(.physics_passed) | add),
    physics_failed: (map(.physics_failed) | add),
    elapsed_seconds: (map(.elapsed_seconds) | add),
    task_results: [.[].task_results[]],
    physics_results: [.[].physics_results[]],
    limitations: .[0].limitations
}' "${batch_dir}"/*.json > "$tmp_summary"
mv -- "$tmp_summary" "$summary"
jq 'del(.task_results, .physics_results)' "$summary"

if [[ $worker_failure -ne 0 ]] || ! jq -e \
    '.static_failed == 0 and .physics_failed == 0' "$summary" >/dev/null; then
    exit 1
fi
