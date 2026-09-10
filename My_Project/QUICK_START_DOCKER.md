# Docker 单机部署与评测 Quick Start

本机使用 rootful Docker 运行 Isaac Sim 5.0.0；只有 Isaac Sim/Isaac Lab 在容器内，GPT 在评测宿主机运行，SAM3、Molmo、Contact-GraspNet 在远端模型服务器的 `lyt_remote_models` Conda 环境中运行。评测容器通过 host network 访问这些外部服务。

## 首次部署（只需一次）

```bash
cd /home/lyt/benchmark_new/My_Project
unset DOCKER_HOST
docker context use default
docker image inspect lyt/isaacsim-project:5.0.0 >/dev/null || bash scripts/build_isaacsim_rootful_image.sh
```

镜像构建脚本会安装 Isaac Lab、CuRobo 及 Tool client 运行依赖（包括 `triton`、`httpcore`）。SAM3、Molmo 和 Contact-GraspNet 的模型文件保留在远端模型服务器，无需复制进 Isaac 镜像。

## 每次评测前启动宿主机服务

先在远端模型服务器执行一次：

```bash
cd /home/lyt/benchmark_new/My_Project
bash scripts/setup_remote_environment.sh lyt_remote_models
conda activate lyt_remote_models
export HF_HOME=/data/lyt/huggingface
bash scripts/download_models.sh --role remote
```

然后在远端服务器分别保持三个终端运行（若端口已有健康服务，不要重复启动）。本机四卡示例分配：GPU0=Molmo，GPU1=Contact-GraspNet，GPU3=SAM3；评测在另一台主机运行。

远端终端 A：
```bash
conda activate lyt_remote_models
MOLMO_CUDA_VISIBLE_DEVICES=0 bash scripts/start_molmo.sh
```

远端终端 B：`conda activate lyt_remote_models && CONTACT_CUDA_VISIBLE_DEVICES=1 bash scripts/start_contact_graspnet.sh`

远端终端 C：

```bash
conda activate lyt_remote_models
HF_HOME=/data/lyt/huggingface SAM3_CUDA_VISIBLE_DEVICES=3 bash scripts/start_remote_sam3.sh
```

评测主机终端 A：`conda activate lyt_isaac50 && bash scripts/start_gpt_proxy.sh`

## 健康检查

```bash
curl -fsS http://127.0.0.1:8110/health
curl -fsS "${SAM3_BASE_URL}/health"
curl -fsS "${CONTACT_GRASPNET_BASE_URL}/health"
curl -fsS "${MOLMO_BASE_URL}/models"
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
