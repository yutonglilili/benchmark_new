#!/usr/bin/env bash
set -euo pipefail
export PATH="/home/lyt/miniconda3/envs/qwen38/bin:/usr/local/cuda/bin:$PATH"
# Run on power3 after explicitly stopping the selected old instance.
export CUDA_VISIBLE_DEVICES="${1:?GPU index required}"
port="${2:?port required}"
model_name="${3:?served name required}"
max_sequences="${4:-8}"
generation_args=()
if [[ -n "${5:-}" ]]; then
  generation_args=(--override-generation-config "$5")
fi
launcher=(/home/lyt/miniconda3/envs/qwen38/bin/vllm serve)
if [[ -n "${6:-}" ]]; then
  launcher=(/home/lyt/miniconda3/envs/qwen38/bin/python "${7:?budget launcher path required}" --thinking-budget "$6" --)
fi
exec "${launcher[@]}" \
  /data-training/lyt/models/Qwen3.8-27B-FP8 \
  --served-model-name "$model_name" --host 0.0.0.0 --port "$port" \
  --tensor-parallel-size 1 --dtype auto --gpu-memory-utilization 0.90 \
  --max-model-len 131072 --max-num-batched-tokens 8192 --max-num-seqs "$max_sequences" \
  --enable-prefix-caching --limit-mm-per-prompt '{"image":16,"video":0}' \
  --mm-processor-cache-gb 1 --reasoning-parser qwen3 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder "${generation_args[@]}"
