# Lift2 Tool Pool 多架构评测完整部署指南

本文档面向一台全新的 Linux 机器，从 `git clone` 开始完成项目安装、模型下载、远端服务配置和 Lift2 评测。项目源码、Lift2 资产、CuRobo、SAM3、Contact-GraspNet 和 Tool Pool 都位于 `My_Project` 内，不读取相邻项目目录。

推荐部署为两台 GPU 机器：

```text
本机 GPU
  Isaac Sim 5.0 + Isaac Lab 2.2
  Lift2 仿真与项目 Tool Pool
  CuRobo（评测进程内）
  SAM3（Tool Session 自动管理，127.0.0.1:8114）
  Molmo gateway（Tool Session 自动管理，127.0.0.1:8122）
  GPT/OpenAI-compatible server（127.0.0.1:8110）

远端 GPU
  Contact-GraspNet（127.0.0.1:8115）
  Molmo2-8B vLLM（127.0.0.1:8123）

本机 SSH tunnel
  localhost:8115 -> 远端:8115
  localhost:8123 -> 远端:8123
```

这里的“本机”与“远端”职责是固定的：本机只运行 SAM3、Isaac Sim/Lift2 和评测；远端模型机运行 Contact-GraspNet 与 Molmo。`download_models.sh --role local` 在本机检查 Contact-GraspNet checkpoint，只是确认仓库资产存在，不会在本机启动 Contact-GraspNet 服务。只有在远端模型机执行 `start_contact_graspnet.sh` 才会启动 GraspNet。

如果只有一台机器，也可以全部本地运行，见“单机部署”。

## 1. 系统要求

本机建议配置：

- Linux x86_64；
- NVIDIA GPU，建议至少 24 GB 显存；
- NVIDIA 驱动满足 Isaac Sim 5.0、CUDA 12 和当前 PyTorch 的兼容要求；
- 至少 100 GB 可用磁盘空间，用于 Isaac Sim、Python 包、模型和缓存；
- Conda/Miniforge、Git、Git LFS、SSH client；
- 可以访问 PyPI、NVIDIA Python index、GitHub 和 Hugging Face。

远端建议为一张大显存 GPU，或分别给 Molmo 与 Contact-GraspNet 各一张 GPU。Contact-GraspNet 通常至少需要约 8 GB 显存；Molmo2-8B 的实际需求受 vLLM、上下文长度和 dtype 影响。项目默认使用 4096 token 上下文；需要更长上下文时，`MOLMO_MAX_NUM_BATCHED_TOKENS` 必须不小于 `MOLMO_MAX_MODEL_LEN`。

先确认驱动可见：

```bash
nvidia-smi
```

如果没有 Conda，Linux x86_64 可以安装 Miniforge：

```bash
curl -L -o Miniforge3.sh \
  https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash Miniforge3.sh
```

安装完成后重新打开 shell，确认：

```bash
conda --version
```

## 2. Clone 项目

将此文件夹作为独立 Git 仓库发布后，执行：

```bash
git clone <YOUR_REPOSITORY_URL> My_Project
cd My_Project
git lfs install
git lfs pull
```

当前 Contact-GraspNet 主权重约 26.6 MB。无论仓库使用普通 Git 还是 Git LFS，安装前都必须存在：

```text
third_party/contact_graspnet_pytorch/checkpoints/contact_graspnet/checkpoints/model.pt
```

项目中的主要第三方内容如下：

| 组件 | 源码位置 | 权重位置 |
|---|---|---|
| CuRobo | `third_party/curobo` | 不需要独立模型权重 |
| SAM3 | `third_party/sam3` | Hugging Face `facebook/sam3` cache |
| Contact-GraspNet | `third_party/contact_graspnet_pytorch` | 项目内 `model.pt` |
| Molmo2-8B | 由 vLLM 加载 | Hugging Face `allenai/Molmo2-8B` cache |
| Isaac Sim / Isaac Lab | NVIDIA Python packages | 安装到 Conda 环境与用户 cache |

## 3. 配置本地参数

创建本机私有配置：

```bash
cp .env.example .env
```

`.env` 已被 Git 忽略。至少填写：

```dotenv
REMOTE_HOST=<远端机器 IP 或域名>
REMOTE_USER=<SSH 用户名>
REMOTE_SSH_PORT=22

GPT_MODEL=gpt-5.4
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions
GPT_SERVER_API_KEY=

OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=<仅在使用项目 GPT proxy 时填写>

HF_TOKEN=<有 facebook/sam3 访问权限的 Hugging Face token>
```

不要提交 `.env`、API key、Hugging Face token 或 SSH 私钥。

## 4. 一键安装本机环境与 Isaac Sim

本机使用 Python 3.11、Isaac Sim 5.0 和 Isaac Lab 2.2。安装脚本会创建 Conda 环境，安装项目内 CuRobo/SAM3、Isaac、Tool Pool 服务依赖和 CaP-X Lift2 evaluator 的轻量依赖。

运行脚本前应阅读并接受 NVIDIA Isaac Sim EULA。`--accept-eula` 表示你确认接受该许可：

```bash
bash scripts/setup_environment.sh lyt_isaac50 --accept-eula
conda activate lyt_isaac50
```

脚本内部完成的核心操作等价于：

```bash
conda env create -n lyt_isaac50 -f environment.yml
UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX" uv sync \
  --locked --inexact --extra isaac50 --extra evaluation
```

Isaac Sim 通过 `isaacsim[all,extscache]==5.0.0` 安装，不需要再手动下载独立安装包。第一次安装和第一次启动会下载较多 NVIDIA 包与扩展缓存，耗时明显长于普通 Python 项目。

检查安装：

```bash
bash tests/scripts/check_installation.sh --role local
```

预期至少显示：

```text
Python 3.11
isaacsim 5.0.0.0
isaaclab 2.2.0
nvidia-curobo
sam3 0.1.0
CUDA available: True
Project-local CuRobo, SAM3, and Lift2 assets: OK
```

## 5. 下载本机 SAM3 模型

SAM3 checkpoint 位于 gated Hugging Face repository。必须先在 `facebook/sam3` 页面申请访问权限，然后登录：

```bash
conda activate lyt_isaac50
hf auth login
```

也可以只在当前 shell 设置 `HF_TOKEN`，不要把 token 写进仓库。

下载 SAM3 并检查 Contact-GraspNet 权重：

```bash
bash scripts/download_models.sh --role local
```

脚本下载：

```text
facebook/sam3/config.json
facebook/sam3/sam3.pt
```

文件默认进入 Hugging Face cache。可以用 `HF_HOME` 改变缓存根目录：

```bash
export HF_HOME=/data/huggingface
bash scripts/download_models.sh --role local
```

## 6. 准备远端模型机器

在远端 clone 相同 commit：

```bash
git clone <YOUR_REPOSITORY_URL> My_Project
cd My_Project
git lfs install
git lfs pull
```

一键创建远端环境：

```bash
bash scripts/setup_remote_environment.sh lyt_remote_models
conda activate lyt_remote_models
```

该环境不会安装 Isaac Sim、Isaac Lab、SAM3 或 CuRobo。它只安装：

- vLLM `0.15.0`；
- Contact-GraspNet 推理依赖；
- 项目的 Contact-GraspNet HTTP server；
- Hugging Face 下载工具。

下载 Molmo 并检查 Contact-GraspNet 权重：

```bash
hf auth login
bash scripts/download_models.sh --role remote
bash tests/scripts/check_installation.sh --role remote
```

远端模型机使用独立的 `torch 2.9.1+cu128 + vLLM 0.15.0` 运行时。不要在该环境执行本机的 `uv sync --extra isaac50` 或其他会按照根项目 `uv.lock` 重装 PyTorch 的命令；更新代码后只需重新运行 `setup_remote_environment.sh`，它会重新校验 vLLM/PyTorch ABI。

`allenai/Molmo2-8B` 会进入 Hugging Face cache。远端也可以设置共享的 `HF_HOME=/data/huggingface`。

## 7. 启动远端组件

远端打开两个终端，并激活相同环境。

终端 A，启动 Molmo vLLM：

```bash
cd /path/to/My_Project
conda activate lyt_remote_models
MOLMO_CUDA_VISIBLE_DEVICES=0 bash scripts/start_molmo.sh
```

验证：

```bash
curl http://127.0.0.1:8123/v1/models
```

终端 B，启动 Contact-GraspNet：

```bash
cd /path/to/My_Project
conda activate lyt_remote_models
CONTACT_CUDA_VISIBLE_DEVICES=1 bash scripts/start_contact_graspnet.sh
```

验证：

```bash
curl http://127.0.0.1:8115/health
```

预期 health 包含：

```json
{
  "status": "ok",
  "protocol_version": "1",
  "model_revision": "contact-graspnet-pytorch"
}
```

两个服务默认只监听 `127.0.0.1`。不要为了省略 SSH tunnel 将它们直接监听公网地址。

如果远端只有一张 GPU，在 `.env` 中将两个 `*_CUDA_VISIBLE_DEVICES` 都设为 `0`，并使用共享显存配置：

```dotenv
MOLMO_GPU_MEMORY_UTILIZATION=0.70
```

同卡部署是否可行取决于 GPU 显存。

## 8. 本机建立 SSH tunnel

确认本机 `.env` 已填写 `REMOTE_HOST` 和 `REMOTE_USER`，然后运行：

```bash
cd /path/to/My_Project
bash scripts/start_ssh_tunnels.sh
```

该终端在评测期间必须保持运行。另开终端验证：

```bash
curl http://127.0.0.1:8115/health
curl http://127.0.0.1:8123/v1/models
```

不要转发 `8122`。`8122` 是本机由 Tool Session 启动的 Molmo gateway。

## 9. 启动 GPT server

评测需要一个支持图像输入和 OpenAI-compatible chat completions 的服务：

```text
POST http://127.0.0.1:8110/chat/completions
```

### 使用已有 GPT/RightCode server

按该服务自己的方式启动，并在 `.env` 中填写：

```dotenv
GPT_MODEL=gpt-5.4
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions
GPT_SERVER_API_KEY=<服务要求认证时填写>
```

### 使用项目内 OpenAI proxy

项目可以将本地 `8110` 转发到 OpenAI-compatible provider：

```bash
conda activate lyt_isaac50
export OPENAI_API_KEY=<YOUR_API_KEY>
export OPENAI_BASE_URL=https://api.openai.com/v1
bash scripts/start_gpt_proxy.sh
```

验证：

```bash
curl http://127.0.0.1:8110/health
```

proxy 不保存 key，但 shell 环境和 `.env` 仍属于敏感信息。

## 10. 启动评测

正常的远端模型部署使用：

```text
configs/agent_tools/services_remote_models.yaml
```

这个配置的生命周期是：

- SAM3：`managed`，Tool Session 自动启动和关闭；
- Contact-GraspNet：`external`，通过本机 `8115` SSH tunnel；
- Molmo gateway：`managed`，Tool Session 自动启动和关闭；
- CuRobo：不运行独立 server，由 Lift2 Tool Session 在评测进程内创建；
- GPT server：外部服务，评测不会管理它。

确认以下三个请求正常：

```bash
curl http://127.0.0.1:8110/health
curl http://127.0.0.1:8115/health
curl http://127.0.0.1:8123/v1/models
```

启动统一评测入口。用户只使用 `scripts/run_evaluation.sh`，通过 `ARCHITECTURE` 选择 agent 架构；默认仍为 cap-x，以兼容原有调用：

```bash
cd /home/lyt/benchmark_new/My_Project
conda activate lyt_isaac50
bash scripts/run_evaluation.sh
```

`scripts/run_evaluation.sh` 已经内置默认任务、`gpt-5.4`、`single` ensemble、headless 和 `fast` 输出模式，因此日常评测不需要重复填写任务路径。当前每个 trial 的最大运行时间为 1000 秒；评测过程中不要因为暂时没有终端输出就直接关闭进程。

推荐把长时间评测放在独立的 `tmux` 会话中，避免 Cursor 窗口或 SSH 连接断开时连带结束评测：

```bash
cd /home/lyt/benchmark_new/My_Project
conda activate lyt_isaac50
tmux new -s capx_eval
bash scripts/run_evaluation.sh --total-trials 3
```

按 `Ctrl-B` 后再按 `D` 可以退出 tmux 但保持评测继续运行；之后用下面的命令重新接回：

```bash
tmux attach -t capx_eval
```

评测期间建议在另一个终端监控内存和显存。Isaac Sim、相机缓存、SAM3/CuRobo 和视频记录可能使 Python 进程逐渐占用大量内存；如果系统发生 OOM，Linux 可能直接杀掉 Python 进程，终端看起来就像“Cursor 自己退出”：

```bash
watch -n 2 'free -h; nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader'
```

连续运行 3 次 fast 评测的完整命令是：

```bash
cd /home/lyt/benchmark_new/My_Project
conda activate lyt_isaac50
tmux new -s capx_eval
bash scripts/run_evaluation.sh --total-trials 3
```

`fast` 是默认的评测输出模式；如果要显式写出模式，可以追加 `--evaluation-mode fast`。该选项只控制保存哪些视频和诊断文件，不改变 agent 能看到的观测、prompt、tool 或动作行为。

脚本默认等价于：

```bash
ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/apple_plate.py \
EVALUATION_MODE=fast TOTAL_TRIALS=1 \
bash scripts/run_evaluation.sh
```

统一入口内部再转发到对应 family evaluator；cap-x 默认使用 `configs/agent_tools/services_remote_models.yaml`、`single` ensemble 和 headless 模式。

选择 ASPIRE：

```bash
ARCHITECTURE=aspire \
TASK_FILE=/home/lyt/benchmark_new/My_Project/robolab/tasks/apple_plate.py \
EVALUATION_MODE=fast TOTAL_TRIALS=1 \
OUTPUT_DIR=/home/lyt/benchmark_new/My_Project/outputs/aspire_apple_plate \
bash scripts/run_evaluation.sh
```

选择 cap-x：

```bash
ARCHITECTURE=capx \
TASK_FILE=/home/lyt/benchmark_new/My_Project/robolab/tasks/apple_plate.py \
EVALUATION_MODE=fast TOTAL_TRIALS=1 \
bash scripts/run_evaluation.sh
```

选择 Pi0：

```bash
ARCHITECTURE=pi0 \
TASK_FILE=/home/lyt/benchmark_new/My_Project/robolab/tasks/apple_plate.py \
TOTAL_TRIALS=1 POLICY=pi05 \
REMOTE_HOST=localhost REMOTE_PORT=8000 \
bash scripts/run_evaluation.sh
```

统一脚本只负责选择架构和转发参数；cap-x、ASPIRE、Pi0 的 agent、observation、Tool API 和底层 evaluator 仍由各自 family 实现。`EVALUATION_MODE` 支持 `fast`、`diagnostic`、`full`，默认 `fast`；`TOTAL_TRIALS` 默认 `1`。ASPIRE 的通用 runner config 是 `policies/aspire_family/aspire_lift2.yaml`，任务内容仍来自 `TASK_FILE`，工具集合仍来自 task 中声明的 `agent_tools`。

可以通过环境变量改变默认值：

```bash
TASK_FILE=robolab/tasks/apple_plate.py \
TOTAL_TRIALS=3 \
ENSEMBLE_MODE=single \
bash scripts/run_evaluation.sh
```

也可以在脚本后追加 evaluator 参数：

```bash
bash scripts/run_evaluation.sh --total-trials 3 --evaluation-mode fast --renderer realtime
```

ASPIRE 如需积累 skill，必须显式开启：

```bash
ARCHITECTURE=aspire \
EVOLVE_SKILL_LIBRARY=1 \
SKILL_LIBRARY_PATH=/home/lyt/benchmark_new/My_Project/outputs/shared/aspire_skills.json \
bash scripts/run_evaluation.sh
```

评测输出默认位于：

```text
outputs/capx_<task>/gpt-5.4/run_<timestamp>/
```

其中包括运行日志、视频、生成代码、Tool manifest 和自动服务日志：

```text
<run>/services/sam3.log
<run>/services/molmo.log
<run>/agent_tool_manifest.json
```

正式 benchmark 汇总结果位于：

```text
<run>/benchmark_results.json
<run>/summaries.txt
```

其中记录 trial 数量、每个 trial 的 reward/task completion/sandbox 状态，以及总体成功率。每次启动都会创建新的 `run_<timestamp>` 目录，不会覆盖之前的评测结果。

## 11. 手动启动本机 SAM3

正常评测不需要手动启动 SAM3。只有单独调试 server 时运行：

```bash
conda activate lyt_isaac50
SAM3_CUDA_VISIBLE_DEVICES=0 bash scripts/start_sam3.sh
```

验证：

```bash
curl http://127.0.0.1:8114/health
```

手动启动后，不要同时使用 `services_remote_models.yaml` 中的 SAM3 `managed` 配置，否则会发生 `8114` 端口冲突。调试结束后先关闭手动服务，再启动评测。

## 12. 单机部署

单机需要同时承载 Isaac Sim、CuRobo、SAM3、Molmo 和 Contact-GraspNet，显存压力很大。安装本机环境后，还需要在单独 Conda 环境安装 vLLM：

```bash
bash scripts/setup_remote_environment.sh lyt_remote_models
conda activate lyt_remote_models
bash scripts/download_models.sh --role remote
```

在模型环境中启动 Molmo：

```bash
MOLMO_CUDA_VISIBLE_DEVICES=1 bash scripts/start_molmo.sh
```

评测时使用默认本地服务配置，它会自动启动 Contact-GraspNet、SAM3 和 Molmo gateway：

```bash
conda activate lyt_isaac50
SERVICE_CONFIG=configs/agent_tools/services.yaml \
bash scripts/run_evaluation.sh
```

因为 Contact-GraspNet 子进程使用当前评测 Python，单机模式要求 `lyt_isaac50` 中具备它的推理依赖；根项目已经提供其运行所需的 Torch、NumPy、SciPy 和 OpenCV。Molmo 仍建议保留在独立 `lyt_remote_models` 环境，避免 vLLM 改写 Isaac 环境中的 Torch 版本。

## 13. 不启动 Isaac 的代码检查

执行项目完整性检查和测试：

```bash
conda activate lyt_isaac50
python tools/validate_project.py
pytest -q
```

直接查看项目独立 Tool Pool 的入口：

```bash
python examples/lift2_tool_pool_direct.py --help
```

Tool Pool、SAM3/Contact-GraspNet/Molmo client、CuRobo 配置和 Lift2 runtime 属于项目自身；`policies/` 只是 agent/evaluator 适配层，不是 Tool API 的实现来源。

## 14. 常见问题

### `No module named sam3`

确认使用安装脚本创建的环境，并检查 SAM3 来自项目目录：

```bash
python -c 'import sam3; print(sam3.__file__)'
```

路径应位于 `My_Project/third_party/sam3`。

### SAM3 返回 401/403

尚未获批访问 `facebook/sam3`，或 Hugging Face token 无效。先在模型页面申请权限，再执行 `hf auth login`。

### `model.pt` 只有几百字节

这是 Git LFS pointer，不是权重。执行：

```bash
git lfs install
git lfs pull
```

### `8115` 端口冲突

远端模式下 `8115` 由 SSH tunnel 占用，本机配置必须使用 `services_remote_models.yaml`，其中 Contact-GraspNet 是 `external`。

### `8122` health 返回 503

Molmo gateway 无法通过本机 `8123` 访问远端 vLLM。检查远端 Molmo 和 SSH tunnel：

```bash
curl http://127.0.0.1:8123/v1/models
```

### CuRobo import 指向项目外

运行：

```bash
python -c 'import curobo; print(curobo.__file__)'
```

正确路径应位于 `My_Project/third_party/curobo`。重新执行本机安装脚本可以修复 editable source。

### Isaac 首次启动很慢

第一次运行需要初始化 Kit/extension/shader cache。等待初始化完成，不要在无输出时立即终止。后续启动会明显加快。

### GPU 显存不足

优先采用两机部署；降低 Molmo 的 `MOLMO_GPU_MEMORY_UTILIZATION` 和 `MOLMO_MAX_MODEL_LEN`；避免手动 SAM3 与评测自动 SAM3 同时运行；确认没有残留 Isaac/vLLM 进程占用 GPU。

## 15. 停止顺序

正常退出评测后，Tool Session 会自动关闭本机 SAM3 和 Molmo gateway。然后按顺序停止：

1. 本机 SSH tunnel；
2. 远端 Contact-GraspNet；
3. 远端 Molmo vLLM；
4. 本机 GPT proxy/server。

评测仍在执行 Tool API 时不要关闭 tunnel 或远端模型服务。

