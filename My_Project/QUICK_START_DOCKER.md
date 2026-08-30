# Docker 单机部署与评测 Quick Start

本机使用 rootful Docker 运行 Isaac Sim 5.0.0；只有 Isaac Sim/Isaac Lab 在容器内，GPT、Molmo、Contact-GraspNet 在宿主机 Conda 服务中，通过 host network 互访。不会修改系统 Docker 配置、驱动或其他用户环境。

## 首次部署（只需一次）

```bash
cd /home/lyt/benchmark_new/My_Project
unset DOCKER_HOST
docker context use default
docker image inspect lyt/isaacsim-project:5.0.0 >/dev/null || bash scripts/build_isaacsim_rootful_image.sh
```

镜像构建脚本会安装 Isaac Lab、CuRobo、SAM3、Contact-GraspNet 及运行依赖（包括 `triton`、`httpcore`）。模型文件放在 `/data/lyt`，无需复制进镜像。

## 每次评测前启动宿主机服务

确认根目录 `.env` 已写入 GPT 配置。分别在三个终端保持服务运行（若端口已有健康服务，不要重复启动）。推荐 GPU 分配：GPU2=Molmo，GPU1=Contact-GraspNet，GPU3=Isaac Sim。

终端 A：`conda activate lyt_isaac50 && bash scripts/start_gpt_proxy.sh`

终端 B：
```bash
conda activate lyt_remote_models
CUDA_VISIBLE_DEVICES=2 python -m vllm.entrypoints.openai.api_server --model allenai/Molmo2-8B --host 127.0.0.1 --port 8123 --dtype bfloat16 --gpu-memory-utilization 0.70 --max-model-len 4096 --max-num-batched-tokens 4096 --trust-remote-code
```

终端 C：`conda activate lyt_remote_models && CONTACT_CUDA_VISIBLE_DEVICES=1 bash scripts/start_contact_graspnet.sh`

## 健康检查

```bash
curl -fsS http://127.0.0.1:8110/health
curl -fsS http://127.0.0.1:8115/health
curl -fsS http://127.0.0.1:8123/v1/models
nvidia-smi
```

## 启动评测

终端 D 执行。脚本默认将 Isaac Sim 限定到 GPU3（容器内显示为 `cuda:0`），避免与模型服务争用显存：

```bash
cd /home/lyt/benchmark_new/My_Project
unset DOCKER_HOST; docker context use default
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml TOTAL_TRIALS=1 ISAAC_GPU_INDEX=3 bash scripts/run_evaluation_rootful.sh
```

完整评测可去掉 `TOTAL_TRIALS=1`。输出实时写入 `outputs/capx_apple_plate/gpt-5.4/run_<timestamp>/`；查看日志：`docker logs -f isaac-eval-rootful-lyt`。成功结束后应出现 `all_responses.json`、`summaries.txt` 和 `aaa_done_flag/aaa_done_flag.txt`。

## 可选场景覆盖诊断

```bash
SCENE_OVERRIDE=/data/lyt/scene_1_task_2_no_board_lamp.usda SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml TOTAL_TRIALS=1 ISAAC_GPU_INDEX=3 bash scripts/run_evaluation_rootful.sh
```

## 停止

前台服务按 `Ctrl-C` 停止；只清理自己的容器：`docker rm -f isaac-eval-rootful-lyt 2>/dev/null || true`。不要执行 `docker system prune` 或修改系统 Docker/NVIDIA 配置。
