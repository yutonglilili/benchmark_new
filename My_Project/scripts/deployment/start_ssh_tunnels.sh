#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
[[ -f "${PROJECT_ROOT}/.env" ]] && set -a && source "${PROJECT_ROOT}/.env" && set +a

if [[ -z "${REMOTE_HOST:-}" || -z "${REMOTE_USER:-}" ]]; then
    echo "Error: set REMOTE_HOST and REMOTE_USER in .env." >&2
    exit 1
fi

CONTACT_PORT="${CONTACT_GRASPNET_PORT:-8115}"
MOLMO_FORWARD_PORT="${MOLMO_PORT:-8123}"

exec ssh -N -T \
    -p "${REMOTE_SSH_PORT:-22}" \
    -o ExitOnForwardFailure=yes \
    -o ServerAliveInterval=30 \
    -o ServerAliveCountMax=3 \
    -L "${CONTACT_PORT}:127.0.0.1:${CONTACT_PORT}" \
    -L "${MOLMO_FORWARD_PORT}:127.0.0.1:${MOLMO_FORWARD_PORT}" \
    "${REMOTE_USER}@${REMOTE_HOST}"
