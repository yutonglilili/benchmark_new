#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

cd "${PROJECT_ROOT}"

EVAL_PYTHON="${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
if [[ ! -x "${EVAL_PYTHON}" ]]; then
    echo "ROBOLAB_EVAL_PYTHON is not executable: ${EVAL_PYTHON}" >&2
    echo "Formal host evaluation requires the lyt_isaac50 Python environment." >&2
    exit 2
fi
if ! "${EVAL_PYTHON}" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 11) else 1)'; then
    echo "Evaluation Python must be Python 3.11: ${EVAL_PYTHON}" >&2
    exit 2
fi

COMMAND=(
    "${EVAL_PYTHON}" scripts/evaluate.py
    --architecture "${ARCHITECTURE:-capx}"
    --task-file "${TASK_FILE:-robolab/tasks/apple_plate.py}"
    --model "${GPT_MODEL:-gpt-5.5}"
    --server-url "${GPT_SERVER_URL:-https://api.openai.com/v1/chat/completions}"
)

if [[ -n "${GPT_SERVER_API_KEY:-}" ]]; then
    COMMAND+=(--api-key "${GPT_SERVER_API_KEY}")
fi

case "${ARCHITECTURE:-capx}" in
    capx)
        COMMAND+=(
            --service-config "${SERVICE_CONFIG:-configs/agent_tools/services_remote_models.yaml}"
            --ensemble-mode "${ENSEMBLE_MODE:-single}"
            --model-provider "${CAPX_MODEL_PROVIDER:-codex_cli}"
            --reasoning-effort "${REASONING_EFFORT:-medium}"
            --max-tokens "${MAX_TOKENS:-20480}"
            --evaluation-mode "${EVALUATION_MODE:-fast}"
            --headless
        )
        [[ -n "${CAPX_CODEX_HOME:-}" ]] && export CAPX_CODEX_HOME
        [[ -n "${CAPX_ACCOUNT_CHANNEL:-}" ]] && export CAPX_ACCOUNT_CHANNEL
        if [[ -n "${SEED_FILE:-}" || -n "${SEED_ID:-}" ]]; then
            if [[ -z "${SEED_FILE:-}" || -z "${SEED_ID:-}" ]]; then
                echo "SEED_FILE and SEED_ID must be set together" >&2
                exit 2
            fi
            COMMAND+=(--seed-file "${SEED_FILE}" --seed-id "${SEED_ID}")
            if [[ -n "${TOTAL_TRIALS:-}" && "${TOTAL_TRIALS}" != "1" ]]; then
                echo "Seed replay supports one trial only; set TOTAL_TRIALS=1" >&2
                exit 2
            fi
        fi
        [[ -n "${OUTPUT_DIR:-}" ]] && COMMAND+=(--output-dir "${OUTPUT_DIR}")
        if [[ -n "${INSTANCE_IDS:-}" ]]; then
            IFS=',' read -r -a CAPX_INSTANCE_ARGS <<< "${INSTANCE_IDS}"
            COMMAND+=(--instance-ids "${CAPX_INSTANCE_ARGS[@]}")
            [[ -n "${TOTAL_TRIALS:-}" ]] && COMMAND+=(--total-trials "${TOTAL_TRIALS}")
        else
            COMMAND+=(--total-trials "${TOTAL_TRIALS:-1}")
        fi
        ;;
    aspire)
        if [[ -n "${SEED_ID:-}" ]]; then
            echo "ARCHITECTURE=aspire accepts an ordered INSTANCE_IDS list; SEED_ID is only valid for capx" >&2
            exit 2
        fi
        COMMAND+=(
            --service-config "${SERVICE_CONFIG:-configs/agent_tools/services_remote_models.yaml}"
            --evaluation-mode "${EVALUATION_MODE:-fast}"
            --protocol "${ASPIRE_PROTOCOL:-aspire_native}"
            --headless
        )
        [[ -n "${SEED_FILE:-}" ]] && COMMAND+=(--seed-file "${SEED_FILE}")
        # With no explicit OUTPUT_DIR, ASPIRE creates the cap-x-style
        # outputs/aspire_<task>/run_<timestamp>/<model>/ directory.  Preserve
        # an explicitly supplied path exactly as requested by the caller.
        [[ -n "${OUTPUT_DIR:-}" ]] && COMMAND+=(--output-dir "${OUTPUT_DIR}")
        [[ -n "${SKILL_LIBRARY_PATH:-}" ]] && COMMAND+=(--skill-library-path "${SKILL_LIBRARY_PATH}")
        if [[ -n "${INSTANCE_IDS:-}" ]]; then
            IFS=',' read -r -a ASPIRE_INSTANCE_ARGS <<< "${INSTANCE_IDS}"
            COMMAND+=(--instance-ids "${ASPIRE_INSTANCE_ARGS[@]}")
            [[ -n "${TOTAL_TRIALS:-}" ]] && COMMAND+=(--total-trials "${TOTAL_TRIALS}")
        else
            COMMAND+=(--total-trials "${TOTAL_TRIALS:-1}")
        fi
        ;;
    pi0)
        if [[ -n "${SEED_FILE:-}" || -n "${SEED_ID:-}" ]]; then
            echo "SEED_FILE/SEED_ID replay is currently supported by ARCHITECTURE=capx only" >&2
            exit 2
        fi
        # Pi0 has a different inference protocol; map the common trial/output
        # settings to its native flags and do not pass LLM-only options.
        COMMAND=(
            "${EVAL_PYTHON}" scripts/evaluate.py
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
