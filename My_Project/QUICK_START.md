# Lift2 Tool Pool 多架构评测完整部署指南

本文档面向一台全新的 Linux 机器，从 `git clone` 开始完成项目安装、模型下载、远端服务配置和 Lift2 评测。项目源码、Lift2 资产、CuRobo、SAM3、Contact-GraspNet 和 Tool Pool 都位于 `My_Project` 内，不读取相邻项目目录。

推荐部署为两台 GPU 机器：

```text
本机 GPU
  Isaac Sim 5.0 + Isaac Lab 2.2
  Lift2 仿真与项目 Tool Pool
  CuRobo（评测进程内）
  GPT/OpenAI-compatible server（127.0.0.1:8110）

远端 GPU
  SAM3（0.0.0.0:8114，仅允许评测主机访问）
  Contact-GraspNet（127.0.0.1:8115）
  Molmo2-8B vLLM（127.0.0.1:8123）

本机 SSH tunnel
  localhost:8115 -> 远端:8115
  localhost:8123 -> 远端:8123
```

这里的“本机”与“远端”职责是固定的：本机运行 Isaac Sim/Lift2、CuRobo 和评测；远端模型机在 `lyt_remote_models` 中运行 SAM3、Contact-GraspNet 与 Molmo。`download_models.sh --role remote` 会在模型机下载 SAM3 和 Molmo，并检查仓库中的 Contact-GraspNet checkpoint。

如果只有一台机器，也可以全部本地运行，见“单机部署”。

## 1. 系统要求

本机建议配置：

- Linux x86_64；
- NVIDIA GPU，建议至少 24 GB 显存；
- NVIDIA 驱动满足 Isaac Sim 5.0、CUDA 12 和当前 PyTorch 的兼容要求；
- 至少 100 GB 可用磁盘空间，用于 Isaac Sim、Python 包、模型和缓存；
- Conda/Miniforge、Git、Git LFS、SSH client；
- 可以访问 PyPI、NVIDIA Python index、GitHub 和 Hugging Face。

远端建议为一张大显存 GPU，或分别给 Molmo、Contact-GraspNet 与 SAM3 分配 GPU。SAM3 当前约占 4 GB 显存，Contact-GraspNet 通常至少需要约 8 GB；Molmo2-8B 的实际需求受 vLLM、上下文长度和 dtype 影响。项目默认使用 4096 token 上下文；需要更长上下文时，`MOLMO_MAX_NUM_BATCHED_TOKENS` 必须不小于 `MOLMO_MAX_MODEL_LEN`。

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

该环境不会安装 Isaac Sim、Isaac Lab 或 CuRobo。它安装：

- vLLM `0.15.0`；
- 项目内 SAM3 及其推理依赖；
- Contact-GraspNet 推理依赖；
- 项目的 SAM3/Contact-GraspNet HTTP server；
- Hugging Face 下载工具。

下载 SAM3、Molmo 并检查 Contact-GraspNet 权重：

```bash
hf auth login
bash scripts/download_models.sh --role remote
bash tests/scripts/check_installation.sh --role remote
```

远端模型机使用独立的 `torch 2.9.1+cu128 + vLLM 0.15.0` 运行时。不要在该环境执行本机的 `uv sync --extra isaac50` 或其他会按照根项目 `uv.lock` 重装 PyTorch 的命令；更新代码后只需重新运行 `setup_remote_environment.sh`，它会重新校验 vLLM/PyTorch ABI。

`facebook/sam3` 和 `allenai/Molmo2-8B` 会进入 Hugging Face cache。远端建议设置共享的 `HF_HOME=/data/lyt/huggingface`，启动服务时必须使用相同值。

## 7. 启动远端组件

远端打开三个终端，并激活相同环境。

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

终端 C，启动 SAM3：

```bash
cd /path/to/My_Project
conda activate lyt_remote_models
HF_HOME=/data/lyt/huggingface \
SAM3_CUDA_VISIBLE_DEVICES=2 \
bash scripts/start_remote_sam3.sh
```

验证：

```bash
curl http://127.0.0.1:8114/health
```

SAM3 默认监听 `0.0.0.0:8114`，只应在防火墙中允许评测主机访问。Molmo 和 Contact-GraspNet 默认监听 `127.0.0.1`，通过 SSH tunnel 访问。

两个服务默认只监听 `127.0.0.1`。不要为了省略 SSH tunnel 将它们直接监听公网地址。

如果远端只有一张 GPU，在 `.env` 中将三个 `*_CUDA_VISIBLE_DEVICES` 都设为 `0`，并使用共享显存配置：

```dotenv
SAM3_CUDA_VISIBLE_DEVICES=0
CONTACT_CUDA_VISIBLE_DEVICES=0
MOLMO_CUDA_VISIBLE_DEVICES=0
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

使用 `services_remote_models.yaml` 时不启动本机 Molmo gateway；`MOLMO_BASE_URL` 应指向这里转发后的 `http://127.0.0.1:8123/v1`。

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

## 10. 启动评测（当前唯一有效指令）

本节是 CaP-X 和 ASPIRE 的规范启动入口。仓库内其他文档或历史记录若与本节冲突，以本节为准。不要恢复或使用已经删除的旧 campaign 环境变量、兼容 coordinator 模块或其他兼容入口。

### 10.1 当前固定场景阶段的评测语义

当前任务直接加载固定 USD 场景，尚未实现由 reset seed 控制的任务物体位置和朝向变化。因此：

- `INSTANCE_IDS=1` 可以用于标记一个固定场景 smoke test；
- `INSTANCE_IDS=7,42,105` 在代码上可以运行，但目前不会可靠地产生三套不同物体布局，不能报告为三个独立场景实例；
- `TOTAL_TRIALS=N` 可以用于同一固定初始场景上的 N 次 Agent 重复运行，但不能报告为 N 个场景的泛化成功率；
- 在场景 seed 化完成前，不得把 development、validation、evaluation 的不同整数 ID 当成真正隔离的场景分区；
- ASPIRE Fix Loop/EvoSearch 可以检查协议执行链，但当前不能据此形成有效的 held-out 场景泛化结论。

当任务完成 seed 化后，只有同时满足“同一 seed 可复现、不同 seed 确实改变合法布局、CaP-X 与 ASPIRE 对同一 seed 得到相同初始状态、实际初始 pose 被保存到 artifact”时，才启用多 `INSTANCE_IDS` 正式评测。

### 10.2 服务和 Python 环境

正式宿主机评测固定使用：

```text
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python
```

`scripts/run_evaluation.sh` 会检查该 Python 是否存在且为 Python 3.11。不要使用裸 `python` 启动正式评测。若项目位于另一台机器的不同路径，显式设置 `ROBOLAB_EVAL_PYTHON` 指向该机的 `lyt_isaac50` Python。

正常的远端模型部署使用：

```text
configs/agent_tools/services_remote_models.yaml
```

服务生命周期如下：

- SAM3：`external`，直接访问远端 `SAM3_BASE_URL`；
- Contact-GraspNet：`external`，通过本机 `8115` SSH tunnel；
- Molmo：`external`，通过本机 `8123` SSH tunnel；
- CuRobo：在 Lift2 Tool Session 评测进程内创建，不运行独立 server；
- GPT server：外部服务，评测入口不会启动或关闭它。

用户负责先启动外部服务。运行前确认：

```bash
curl http://127.0.0.1:8110/health
curl "${SAM3_BASE_URL}/health"
curl http://127.0.0.1:8115/health
curl http://127.0.0.1:8123/v1/models
```

### 10.3 共同 Tool API 预检

CaP-X 和 ASPIRE 都必须使用当前任务 `task.agent_tools` 选择的项目 Tool API。正式 evaluator 会自动检查一次；首次 smoke 或修改任务工具后，先单独运行：

```bash
cd /home/lyt/benchmark_new/My_Project

/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  scripts/preflight_agent_architectures.py \
  --task-file robolab/tasks/apple_plate.py \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --model gpt-5.4 \
  --evaluation-mode fast \
  --instance-ids 1 \
  --output outputs/preflight_apple_plate.json
```

只有 `status` 为 `passed`，且报告确认 CaP-X 与 ASPIRE 的 Tool ID 列表和 Tool schema hash 相同，才能开始对比评测。

### 10.4 CaP-X 单场景完整 Agent smoke

```bash
cd /home/lyt/benchmark_new/My_Project

ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/apple_plate.py \
INSTANCE_IDS=1 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_apple_plate_smoke \
bash scripts/run_evaluation.sh
```

`ENSEMBLE_MODE=single` 进入 CaP-X 原生 CaP-Agent0 单模型 ensemble 路径。`ENSEMBLE_MODE=multi` 进入其原生三模型分支，并需要提供该分支要求的其他模型参数。CaP-X 在本项目中固定关闭技能积累；RL 和 Web UI 不属于评测范围。代码生成、多轮、视觉/图像/视频反馈、ensemble、trial、trace、视频和 summary 路径仍然保留。

### 10.4.1 使用指定 benchmark seed 做单次评测

沿用同一个 `scripts/run_evaluation.sh` 启动入口时，通过环境变量选择一个离线 seed。指定 seed 后只允许运行一次 trial：

```bash
cd /home/lyt/benchmark_new/My_Project

ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/open_airfryer.py \
SEED_FILE=configs/benchmark/seeds/scene_1_opne_airfryer.json \
SEED_ID=6 \
TOTAL_TRIALS=1 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_airfryer_seed6 \
bash scripts/run_evaluation.sh
```

`SEED_FILE` 与 `SEED_ID` 必须同时设置；seed replay 当前只接入 CaP-X 单环境单次评测，不改变 agent 或 tool 配置。

### 10.5 ASPIRE native 单场景完整 Agent smoke

```bash
cd /home/lyt/benchmark_new/My_Project

ARCHITECTURE=aspire \
ASPIRE_PROTOCOL=aspire_native \
TASK_FILE=robolab/tasks/apple_plate.py \
INSTANCE_IDS=1 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/aspire_native_apple_plate_smoke \
bash scripts/run_evaluation.sh
```

`aspire_native` 进入 ASPIRE 原生 launch/runner/trial/multi-turn 路径，用于 native baseline 和完整 Agent 启动检查。它不是 Coordinator/Actor Fix Loop，也不是 EvoSearch。ASPIRE 的规范 Lift2 runner config 是：

```text
policies/ASPIRE/aspire/sim/env_configs/lift2/lift2_agent.yaml
```

### 10.6 固定场景重复测试

需要测试 Agent 在同一固定初始场景上的多次生成和执行稳定性时，不传 `INSTANCE_IDS`，只设置 `TOTAL_TRIALS`。CaP-X 示例：

```bash
cd /home/lyt/benchmark_new/My_Project

ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/apple_plate.py \
TOTAL_TRIALS=3 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_apple_plate_repeat3 \
bash scripts/run_evaluation.sh
```

ASPIRE native 示例：

```bash
cd /home/lyt/benchmark_new/My_Project

ARCHITECTURE=aspire \
ASPIRE_PROTOCOL=aspire_native \
TASK_FILE=robolab/tasks/apple_plate.py \
TOTAL_TRIALS=3 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/aspire_native_apple_plate_repeat3 \
bash scripts/run_evaluation.sh
```

这两组结果必须标记为“固定场景重复运行”，不能标记为三个独立实例。若显式传入 `INSTANCE_IDS`，trial 数量由 ID 数量决定；同时传入 `TOTAL_TRIALS` 时，两者数量必须完全相等，且 ID 不允许重复。

### 10.7 场景 seed 化后的正式对比命令

本小节只在 10.1 的 seed 化验收条件全部满足后启用。两种 Agent 必须传入相同的有序实例 ID、任务、模型、服务配置和评测模式。

CaP-X：

```bash
ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/apple_plate.py \
INSTANCE_IDS=7,42,105 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_apple_plate_seeded \
bash scripts/run_evaluation.sh
```

ASPIRE native：

```bash
ARCHITECTURE=aspire \
ASPIRE_PROTOCOL=aspire_native \
TASK_FILE=robolab/tasks/apple_plate.py \
INSTANCE_IDS=7,42,105 \
GPT_MODEL=gpt-5.4 \
GPT_SERVER_URL=http://127.0.0.1:8110/chat/completions \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/aspire_native_apple_plate_seeded \
bash scripts/run_evaluation.sh
```

Shell wrapper 中的 `INSTANCE_IDS` 使用逗号分隔。直接调用 Python evaluator 时，`--instance-ids` 使用空格分隔。

### 10.8 ASPIRE 完整 Fix Loop

完整 Fix Loop 是 ASPIRE 原版的多阶段 coding-agent Coordinator/Actor 协议，不是一条 `run_evaluation.sh` 命令。规范入口为：

```text
policies/ASPIRE/aspire/sim/.claude/lift2/CLAUDE.md
policies/ASPIRE/aspire/sim/.claude/lift2/fix-loop/SKILL.md
policies/ASPIRE/aspire/sim/.claude/lift2/fix-loop/INSTRUCTIONS.md
```

先验证只包含任务和实例分区数据的 manifest：

```bash
cd /home/lyt/benchmark_new/My_Project

/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/validate_manifest.py \
  campaigns/aspire_lift2_3tasks.yaml
```

当前 `campaigns/aspire_lift2_3tasks.yaml` 是结构示例，不是正式完整实验清单。完整 Fix Loop 要求选中任务具有互不重叠且非空的 `development` 和 `evaluation` 分区；在场景 seed 化前，这些分区只能用于检查协议流程，不能视为有效 held-out 场景。

在项目根目录启动支持子 Agent 的 coding-agent，让主 Agent 作为 Coordinator。当前机器可使用：

```bash
cd /home/lyt/benchmark_new/My_Project
codex
```

给 Coordinator 的启动要求必须明确包括：严格读取并执行上述三个 runbook 文件；使用用户指定的 manifest、模型、service config、固定预算和全新 campaign root；先做 preflight 并等待用户批准；不得用 `aspire_native`、单次 frozen replay 或项目 Python state machine 替代 Coordinator/Actor Fix Loop。

`policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py` 只是 Fix Loop Actor 在单个允许实例上调用原生 runner、执行当前 `policy.py` 和保存证据的原语，不是完整 Fix Loop 的启动入口。

### 10.9 ASPIRE 完整 EvoSearch

规范入口为：

```text
policies/ASPIRE/aspire/sim/.claude/lift2/CLAUDE.md
policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/SKILL.md
policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/INSTRUCTIONS.md
```

EvoSearch 开始前必须已有冻结的 Fix Loop candidate，并为每个选中任务提供互不重叠且非空的 `development`、`validation`、`evaluation` 分区。通过同样的 coding-agent Coordinator 启动，并要求完整保留 K=8 候选、同一 development 集合评测、trace feedback、top-survivor evolution、validation winner selection、freeze 和 held-out evaluation。不得把 `evaluate_candidates.py` 或 `run_frozen_program.py` 的一次调用描述为完整 EvoSearch。

在场景 seed 化和分区验收完成前，只允许做 EvoSearch 协议链检查，不报告正式 validation/held-out 泛化结果。

### 10.10 运行管理、输出和解释

长时间评测建议放入独立 `tmux` 会话：

```bash
cd /home/lyt/benchmark_new/My_Project
tmux new -s capx_eval
```

在 tmux 内执行本节的完整 CaP-X 或 ASPIRE 命令。按 `Ctrl-B` 后再按 `D` 可离开会话，使用 `tmux attach -t capx_eval` 重新接入。当前每个 trial 的最大运行时间为 1000 秒；评测过程中不要因为暂时没有终端输出就关闭进程。

另一个终端中监控资源：

```bash
watch -n 2 'free -h; nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader'
```

`EVALUATION_MODE` 支持 `fast`、`diagnostic`、`full`，只控制保存的视频和诊断 artifact，不改变 Agent 可见的 prompt、observation、Tool API 或动作行为。每个正式运行都使用新的 `OUTPUT_DIR`；Fix Loop/EvoSearch 必须使用全新的 campaign root，不能覆盖或混用旧实验。

每次运行至少保留：

```text
preflight_report.json
agent_tool_manifest.json
tool_contract_validation.json
instance_map.json
benchmark_results.json
原生 trial、代码、response、trace、summary 和请求的视频
```

结构化结果按 `architecture -> protocol -> task` 隔离。CaP-X、ASPIRE native、Fix Loop development/evaluation、EvoSearch development/validation/held-out 的结果不能合并成一个扁平成功率。

Pi0 使用不同推理协议，不属于本节的 CaP-X/ASPIRE Agent 架构对比；其入口参数仍可通过 `ARCHITECTURE=pi0 bash scripts/run_evaluation.sh` 查看和传递。

## 11. 启动远端 SAM3

在远端模型服务器运行：

```bash
conda activate lyt_remote_models
HF_HOME=/data/lyt/huggingface \
SAM3_CUDA_VISIBLE_DEVICES=2 \
bash scripts/start_remote_sam3.sh
```

验证：

```bash
curl http://127.0.0.1:8114/health
```

评测主机需要设置 `SAM3_BASE_URL=http://<模型服务器IP>:8114`。不要在同一模型机重复启动服务，否则会发生 `8114` 端口冲突。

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

优先采用两机部署；降低 Molmo 的 `MOLMO_GPU_MEMORY_UTILIZATION` 和 `MOLMO_MAX_MODEL_LEN`；为 SAM3 指定独立空闲 GPU；确认没有残留 Isaac/vLLM 进程占用 GPU。

## 15. 停止顺序

正常退出评测不会关闭三个远端 external 服务。按顺序停止：

1. 本机 SSH tunnel；
2. 远端 SAM3；
3. 远端 Contact-GraspNet；
4. 远端 Molmo vLLM；
5. 本机 GPT proxy/server。

评测仍在执行 Tool API 时不要关闭 tunnel 或远端模型服务。
