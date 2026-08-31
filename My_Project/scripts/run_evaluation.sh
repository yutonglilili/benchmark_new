#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

cd "${PROJECT_ROOT}"

# Campaign mode is the ASPIRE paper-level coordinator.  It is intentionally
# selected before constructing the single-trial command; CaP-X keeps its
# existing path below unchanged.
if [[ "${ARCHITECTURE:-capx}" == "aspire" && -n "${ASPIRE_CAMPAIGN_FILE:-}" ]]; then
    CAMPAIGN_ARGS=(
        python -m policies.aspire_family.coordinator
        --campaign-file "${ASPIRE_CAMPAIGN_FILE}"
        --model "${GPT_MODEL:-gpt-5.4}"
    )
    [[ "${ASPIRE_NO_RESUME:-0}" == "1" ]] && CAMPAIGN_ARGS+=(--no-resume)
    exec "${CAMPAIGN_ARGS[@]}" "$@"
fi

COMMAND=(
    python scripts/evaluate.py
    --architecture "${ARCHITECTURE:-capx}"
    --task-file "${TASK_FILE:-robolab/tasks/apple_plate.py}"
    --model "${GPT_MODEL:-gpt-5.4}"
    --server-url "${GPT_SERVER_URL:-http://127.0.0.1:8110/chat/completions}"
    --total-trials "${TOTAL_TRIALS:-1}"
)

if [[ -n "${GPT_SERVER_API_KEY:-}" ]]; then
    COMMAND+=(--api-key "${GPT_SERVER_API_KEY}")
fi

case "${ARCHITECTURE:-capx}" in
    capx)
        COMMAND+=(
            --service-config "${SERVICE_CONFIG:-configs/agent_tools/services_remote_models.yaml}"
            --ensemble-mode "${ENSEMBLE_MODE:-single}"
            --evaluation-mode "${EVALUATION_MODE:-fast}"
            --headless
        )
        ;;
    aspire)
        COMMAND+=(
            --evaluation-mode "${EVALUATION_MODE:-fast}"
            --headless
        )
        # With no explicit OUTPUT_DIR, ASPIRE creates the cap-x-style
        # outputs/aspire_<task>/run_<timestamp>/<model>/ directory.  Preserve
        # an explicitly supplied path exactly as requested by the caller.
        [[ -n "${OUTPUT_DIR:-}" ]] && COMMAND+=(--output-dir "${OUTPUT_DIR}")
        [[ "${EVOLVE_SKILL_LIBRARY:-0}" == "1" ]] && COMMAND+=(--evolve-skill-library)
        [[ -n "${SKILL_LIBRARY_PATH:-}" ]] && COMMAND+=(--skill-library-path "${SKILL_LIBRARY_PATH}")
        ;;
    pi0)
        # Pi0 has a different inference protocol; map the common trial/output
        # settings to its native flags and do not pass LLM-only options.
        COMMAND=(
            python scripts/evaluate.py
            --architecture pi0
            --task-file "${TASK_FILE:-robolab/tasks/apple_plate.py}"
            --num-runs "${TOTAL_TRIALS:-1}"
            --output-folder-name "${OUTPUT_DIR:-outputs/pi0_apple_plate}"
            --policy "${POLICY:-pi05}"
            --remote-host "${REMOTE_HOST:-localhost}"
            --remote-port "${REMOTE_PORT:-8000}"
        )
        ;;
    *)
        echo "Unsupported ARCHITECTURE=${ARCHITECTURE}; expected capx, aspire, or pi0" >&2
        exit 2
        ;;
esac

exec "${COMMAND[@]}" "$@"
