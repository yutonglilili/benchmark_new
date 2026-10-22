#!/usr/bin/env bash
set -Eeuo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
unset DOCKER_HOST
docker context use default >/dev/null
cd "${PROJECT_ROOT}"
docker build --network=host \
  --build-arg "BUILD_PROXY=${BUILD_PROXY:-http://172.21.93.185:7897}" \
  --file docker/isaacsim.Dockerfile \
  --tag "${ISAACSIM_IMAGE:-lyt/isaacsim-project:5.0.0}" .
echo "Built ${ISAACSIM_IMAGE:-lyt/isaacsim-project:5.0.0} using rootful Docker."
