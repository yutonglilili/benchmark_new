#!/usr/bin/env bash
set -Eeuo pipefail

# Start the original ASPIRE Coordinator workflow in Claude Code.  This
# launcher only selects the project task/runbook and model; Coordinator/Actor
# orchestration remains Claude Code + the ASPIRE runbook.

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a
ASPIRE_ROOT="${PROJECT_ROOT}/policies/ASPIRE/aspire/sim"
MANIFEST="${1:-${PROJECT_ROOT}/campaigns/aspire_apple_plate.yaml}"
MODEL="${CLAUDE_MODEL:-haiku}"
SERVICE_CONFIG="${ASPIRE_SERVICE_CONFIG:-${PROJECT_ROOT}/configs/agent_tools/services_remote_models.yaml}"
# Make the resolved config visible to every native Python entry point.  This
# prevents a nested evaluator/tool session that omits --service-config from
# reverting to the legacy local managed-services file.
export ASPIRE_SERVICE_CONFIG="${SERVICE_CONFIG}"
# A campaign-approved coordinator must be able to run its native launchers,
# health checks, and phase barriers without a per-command confirmation.  Keep
# an explicit environment override for users who want interactive review.
PERMISSION_MODE="${CLAUDE_PERMISSION_MODE:-bypassPermissions}"
MANIFEST_LABEL="$(basename -- "${MANIFEST}" .yaml)"
# The scheduler, not Claude, owns the campaign output location.  Keep every
# campaign in the project output tree.  Set ASPIRE_CAMPAIGN_ROOT to resume a
# specifically approved campaign; otherwise create a fresh timestamped root.
CAMPAIGN_ROOT="${ASPIRE_CAMPAIGN_ROOT:-${PROJECT_ROOT}/outputs/${MANIFEST_LABEL}_${MODEL}_$(date +%Y%m%d-%H%M%S)}"

# For the standard remote service config, derive endpoints from the existing
# REMOTE_HOST settings without baking an address into the repository. Explicit
# *_BASE_URL variables always win and custom service configs are untouched.
if [[ "${SERVICE_CONFIG}" == *"services_remote_models.yaml" && -n "${REMOTE_HOST:-}" ]]; then
  export SAM3_BASE_URL="${SAM3_BASE_URL:-http://${REMOTE_HOST}:${SAM3_PORT:-8114}}"
  export MOLMO_BASE_URL="${MOLMO_BASE_URL:-http://${REMOTE_HOST}:${MOLMO_PORT:-8123}/v1}"
  export CONTACT_GRASPNET_BASE_URL="${CONTACT_GRASPNET_BASE_URL:-http://${REMOTE_HOST}:${CONTACT_GRASPNET_PORT:-8115}}"
fi

[[ -f "${MANIFEST}" ]] || { echo "manifest not found: ${MANIFEST}" >&2; exit 2; }
[[ -f "${ASPIRE_ROOT}/.claude/lift2/CLAUDE.md" ]] || {
  echo "Lift2 suite guide not found under vendored ASPIRE" >&2
  exit 2
}
[[ -f "${SERVICE_CONFIG}" ]] || {
  echo "service config not found: ${SERVICE_CONFIG}" >&2
  exit 2
}
case "${PERMISSION_MODE}" in
  acceptEdits|bypassPermissions|default|plan)
    ;;
  *)
    echo "invalid CLAUDE_PERMISSION_MODE: ${PERMISSION_MODE} (expected acceptEdits, bypassPermissions, default, or plan)" >&2
    exit 2
    ;;
esac

if command -v claude >/dev/null 2>&1; then
  CLAUDE=(claude)
else
  # Keep the launcher usable on machines where Claude Code was installed via
  # npm but not placed in a global bin directory.
  CLAUDE=(npx --yes --package "@anthropic-ai/claude-code@2.1.236" claude)
fi

cd "${PROJECT_ROOT}"
# The vendored Python distribution is rooted at policies/ASPIRE (the parent
# containing the importable `aspire` package). `aspire/sim` is only the
# protocol working tree and must not be used as the package root.
export PYTHONPATH="${PROJECT_ROOT}/policies/ASPIRE:${PROJECT_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
echo "Starting Claude Code ASPIRE Coordinator (model: ${MODEL})"
echo "Project root: ${PROJECT_ROOT}"
echo "ASPIRE root:  ${ASPIRE_ROOT}"
echo "Manifest:     ${MANIFEST}"
echo "Service cfg:  ${SERVICE_CONFIG}"
echo "Permissions:  ${PERMISSION_MODE}"
echo "Campaign root: ${CAMPAIGN_ROOT}"
echo "Remote service endpoints: SAM3=${SAM3_BASE_URL:-unset} Molmo=${MOLMO_BASE_URL:-unset} ContactGraspNet=${CONTACT_GRASPNET_BASE_URL:-unset}"

# Report host limits before Claude starts.  This is diagnostic only: changing
# sysctl values is an administrator decision and is never done by the runner.
if ! "${PROJECT_ROOT}/scripts/check_aspire_host_resources.py" 2>&1; then
  echo "Host resource preflight is below the recommended Isaac Sim limits; do not start a trial until the administrator resolves it." >&2
fi

COORDINATOR_SYSTEM_PROMPT+=" After the single approval, initialize or resume the tree by running ${PROJECT_ROOT}/scripts/prepare_aspire_campaign.py ${MANIFEST} ${CAMPAIGN_ROOT} --service-config ${SERVICE_CONFIG} --model ${MODEL} --resume; do not hand-write initialization heredocs. Before any Isaac launch, run ${PROJECT_ROOT}/scripts/check_aspire_host_resources.py and stop for a RESOURCE_BLOCK instead of retrying repeatedly. Before each phase barrier, run ${PROJECT_ROOT}/scripts/check_aspire_campaign.py ${MANIFEST} ${CAMPAIGN_ROOT} <partition> and inspect its nonzero result; this is a read-only manifest-driven artifact gate. If a development assignment is incomplete, dispatch a fresh native Actor context for the remaining manifest IDs; never freeze or advance on empty summaries."
# Make the import rule explicit in the immutable coordinator contract.  The
# shell export above is inherited by Claude's Bash tool and by approved native
# launchers.
COORDINATOR_SYSTEM_PROMPT+=" The vendored Python package root is ${PROJECT_ROOT}/policies/ASPIRE (not ${ASPIRE_ROOT}); use PYTHONPATH=${PROJECT_ROOT}/policies/ASPIRE:${PROJECT_ROOT} when checking or launching Python."
COORDINATOR_SYSTEM_PROMPT+=" Use SHA256 (sha256sum), never MD5, for all provenance hashes; record model exactly as haiku; derive every service health URL from the selected service config's base_url plus health_path. All perception services in the remote config are external; do not start services."
# Never truncate a native evaluator's stdout with head/tail: closing the pipe
# early causes Python/Isaac to raise BrokenPipeError and leaves the GPU process
# hanging while the coordinator believes a trial is still running.
COORDINATOR_SYSTEM_PROMPT+=" Run native evaluation commands with stdout/stderr connected directly to the terminal or a complete log file; never pipe evaluator output through head, tail, grep, or similar truncating filters."
# A campaign approval is deliberately a single barrier.  Do not turn the
# interactive Claude session into a prompt-per-trial workflow: after the
# Coordinator reports preflight and the user approves the campaign, continue
# autonomously through all fixed phases.  Stop only for a real failure or an
# explicit request to stop.
COORDINATOR_SYSTEM_PROMPT+=" Treat the user's approval after the Coordinator preflight as approval for the complete campaign. Do not ask for routine approval again before initialization, Actor dispatch, Isaac launch, native trials, promotion, freeze, validation, winner freeze, or held-out evaluation. Continue autonomously through all manifest-fixed phases and pause only for an invariant violation, missing external dependency, unrecoverable infrastructure failure, or explicit user stop."

# Keep the initial user turn short and put the long, immutable campaign
# contract in Claude's system append.  Claude Code's interactive frontend can
# otherwise leave a long positional prompt in the editor without submitting
# it when launched from a non-standard terminal/PTY.
exec "${CLAUDE[@]}" \
  --model "${MODEL}" \
  --permission-mode "${PERMISSION_MODE}" \
  --add-dir "${ASPIRE_ROOT}" \
  --add-dir "${PROJECT_ROOT}" \
  --append-system-prompt "${COORDINATOR_SYSTEM_PROMPT}" \
  "Begin the campaign coordinator preflight now. Read the listed runbooks and manifest first; use campaign root ${CAMPAIGN_ROOT}; do not start any operational action until you report preflight and receive approval."
