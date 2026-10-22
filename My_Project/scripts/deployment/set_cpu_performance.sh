#!/usr/bin/env bash
set -Eeuo pipefail

# Isaac/Omniverse trial latency is sensitive to CPU frequency transitions.
# This is an explicit host preparation step; the campaign controller does not
# silently change system-wide governor state.
if ! command -v cpupower >/dev/null 2>&1; then
  echo "cpupower is required (install linux-tools for this host)." >&2
  exit 2
fi

sudo cpupower frequency-set -g performance
governors="$(cpupower frequency-info -p 2>/dev/null || true)"
echo "${governors}"
if ! cpupower frequency-info -p 2>/dev/null | grep -q 'performance'; then
  echo "CPU governor was not set to performance." >&2
  exit 1
fi
