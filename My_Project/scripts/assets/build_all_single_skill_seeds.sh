#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
ISAAC_SIM_PYTHON="${ISAAC_SIM_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"

exec "${ISAAC_SIM_PYTHON}" "${SCRIPT_DIR}/build_single_skill_seeds.py" --clean "$@"
