#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES="6,7"
export PATH="/home/lyt/miniconda3/envs/qwen/bin:/usr/local/cuda/bin:$PATH"
export LD_LIBRARY_PATH="/home/lyt/miniconda3/envs/qwen/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="/home/lyt/.local/share/qwen-harness-node1-20260921/runtime/lib/python3.11/site-packages${PYTHONPATH:+:$PYTHONPATH}"
exec /home/lyt/miniconda3/envs/qwen/bin/python \
  /home/lyt/.local/share/qwen-harness-node4-20260922/serve_qwen_uniform_thinking_budget.py \
  --thinking-budget 16384 -- /data-training/lyt/models/Qwen3.8-27B-FP8 \
  --served-model-name Qwen3.8-27B-FP8 --host 0.0.0.0 --port 8106 \
  --tensor-parallel-size 2 --dtype auto --gpu-memory-utilization 0.25 \
  --max-model-len 4096 --max-num-batched-tokens 4096 --max-num-seqs 4 \
  --enable-prefix-caching --limit-mm-per-prompt '{"image":16,"video":0}' \
  --mm-processor-cache-gb 1 --reasoning-parser qwen3 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder \
  --override-generation-config '{"max_new_tokens":2048,"temperature":1.0,"top_p":0.95,"top_k":20,"min_p":0.0,"presence_penalty":0.0,"repetition_penalty":1.0}'
