#!/usr/bin/env bash
set -Eeuo pipefail

# Start the original ASPIRE Coordinator workflow in Claude Code.  This
# launcher only selects the project task/runbook and model; Coordinator/Actor
# orchestration remains Claude Code + the ASPIRE runbook.

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ASPIRE_ROOT="${PROJECT_ROOT}/policies/ASPIRE/aspire/sim"
MANIFEST="${1:-${PROJECT_ROOT}/campaigns/aspire_apple_plate.yaml}"
MODEL="${CLAUDE_MODEL:-haiku}"
SERVICE_CONFIG="${ASPIRE_SERVICE_CONFIG:-${PROJECT_ROOT}/configs/agent_tools/services_remote_models.yaml}"
PERMISSION_MODE="${CLAUDE_PERMISSION_MODE:-acceptEdits}"
MANIFEST_LABEL="$(basename -- "${MANIFEST}" .yaml)"
# The scheduler, not Claude, owns the campaign output location.  Keep every
# campaign in the project output tree.  Set ASPIRE_CAMPAIGN_ROOT to resume a
# specifically approved campaign; otherwise create a fresh timestamped root.
CAMPAIGN_ROOT="${ASPIRE_CAMPAIGN_ROOT:-${PROJECT_ROOT}/outputs/${MANIFEST_LABEL}_${MODEL}_$(date +%Y%m%d-%H%M%S)}"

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

COORDINATOR_SYSTEM_PROMPT+=" After the single approval, initialize or resume the tree by running ${PROJECT_ROOT}/scripts/prepare_aspire_campaign.py ${MANIFEST} ${CAMPAIGN_ROOT} --service-config ${SERVICE_CONFIG} --model ${MODEL} --resume; do not hand-write initialization heredocs. Before each phase barrier, run ${PROJECT_ROOT}/scripts/check_aspire_campaign.py ${MANIFEST} ${CAMPAIGN_ROOT} <partition> and inspect its nonzero result; this is a read-only manifest-driven artifact gate. If a development assignment is incomplete, dispatch a fresh native Actor context for the remaining manifest IDs; never freeze or advance on empty summaries."
# Make the import rule explicit in the immutable coordinator contract.  The
# shell export above is inherited by Claude's Bash tool and by approved native
# launchers.
COORDINATOR_SYSTEM_PROMPT+=" The vendored Python package root is ${PROJECT_ROOT}/policies/ASPIRE (not ${ASPIRE_ROOT}); use PYTHONPATH=${PROJECT_ROOT}/policies/ASPIRE:${PROJECT_ROOT} when checking or launching Python."
COORDINATOR_SYSTEM_PROMPT+=" Use SHA256 (sha256sum), never MD5, for all provenance hashes; record model exactly as haiku; derive service health URLs from the manifest (the configured Molmo base_url plus health_path resolves to http://127.0.0.1:8122/v1/health). Do not start services."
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
