#!/usr/bin/env bash
set -Eeuo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
unset DOCKER_HOST
docker context use default >/dev/null
IMAGE="${ISAACSIM_IMAGE:-lyt/isaacsim-project:5.0.0}"
ISAAC_GPU_INDEX="${ISAAC_GPU_INDEX:-3}"
ROOTFUL_CACHE="${ROOTFUL_CACHE:-/data/lyt/isaac-sim/rootful-cache}"
docker image inspect "${IMAGE}" >/dev/null
mkdir -p "${ROOTFUL_CACHE}"/{kit,ov,pip,glcache,computecache} /data/lyt/isaac-sim/{logs,data,documents}
TTY=(-it); [[ -t 0 && -t 1 ]] || TTY=(-i)
ARGS=()
for var in ARCHITECTURE TASK_FILE SERVICE_CONFIG TOTAL_TRIALS INSTANCE_IDS ENSEMBLE_MODE EVALUATION_MODE ASPIRE_PROTOCOL OUTPUT_DIR GPT_MODEL GPT_SERVER_URL GPT_SERVER_API_KEY CAPX_MODEL_PROVIDER QWEN_MODEL QWEN_BASE_URL DASHSCOPE_BASE_URL DASHSCOPE_API_KEY QWEN_API_KEY MAX_TRIAL_ATTEMPTS; do
  [[ -n "${!var:-}" ]] && ARGS+=(--env "${var}=${!var}")
done
VOLUMES=(-v "${PROJECT_ROOT}:/workspace/My_Project:rw" -v /data/lyt:/data/lyt:rw)
if [[ -n "${SCENE_OVERRIDE:-}" ]]; then
  [[ -f "${SCENE_OVERRIDE}" ]] || { echo "SCENE_OVERRIDE not found: ${SCENE_OVERRIDE}" >&2; exit 2; }
  VOLUMES+=( -v "${SCENE_OVERRIDE}:/workspace/My_Project/assets/lyt_scenes/scene_1_task_2.usda:ro" )
fi
exec docker run --rm "${TTY[@]}" --name "${ISAACSIM_CONTAINER_NAME:-isaac-eval-rootful-lyt}" \
  --gpus "device=${ISAAC_GPU_INDEX}" --ipc=host --shm-size=8g --cap-add=SYS_NICE \
  --ulimit memlock=-1 --ulimit stack=67108864 \
  --entrypoint bash -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y \
  -e HF_HOME=/data/lyt/huggingface -e TRANSFORMERS_CACHE=/data/lyt/huggingface/hub \
  "${ARGS[@]}" --network=host \
  "${VOLUMES[@]}" \
  -v /data/lyt/isaac-sim/data:/root/.local/share/ov/data:rw \
  -v "${ROOTFUL_CACHE}/kit:/isaac-sim/kit/cache:rw" \
  -v "${ROOTFUL_CACHE}/ov:/root/.cache/ov:rw" \
  -v "${ROOTFUL_CACHE}/pip:/root/.cache/pip:rw" \
  -v "${ROOTFUL_CACHE}/glcache:/root/.cache/nvidia/GLCache:rw" \
  -v "${ROOTFUL_CACHE}/computecache:/root/.nv/ComputeCache:rw" \
  -v /data/lyt/isaac-sim/logs:/root/.nvidia-omniverse/logs:rw \
  -v /data/lyt/isaac-sim/documents:/root/Documents:rw "${IMAGE}" \
  -lc 'source /isaac-sim/setup_python_env.sh; cd /workspace/My_Project; ROBOLAB_EVAL_PYTHON="$(command -v python)" bash scripts/run_evaluation.sh "$@"' -- "$@"
