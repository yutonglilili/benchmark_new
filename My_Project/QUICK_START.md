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
GPT_SERVER_URL=https://api.openai.com/v1/chat/completions
GPT_SERVER_API_KEY= # only needed for CaP-X/aspire_native API-key runs

# 可选：直接用 Qwen/DashScope 评测 CaP-X。Key 只放在本机 .env，不要提交。
CAPX_MODEL_PROVIDER=qwen
QWEN_MODEL=qwen3.7-plus
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DASHSCOPE_API_KEY=

OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=<可选：Platform API key；ChatGPT access token 不填这里>

# 推荐：把 ChatGPT OAuth auth.json 中 tokens 下的字段逐项填入项目 .env。
# Controller 会在 /tmp 下生成临时 auth.json，任务结束后不依赖项目或用户 home。
CODEX_OAUTH_ACCESS_TOKEN=<auth.json 的 tokens.access_token>
CODEX_OAUTH_REFRESH_TOKEN=<auth.json 的 tokens.refresh_token>
CODEX_OAUTH_ACCOUNT_ID=<auth.json 的 tokens.account_id>
CODEX_OAUTH_ID_TOKEN=<auth.json 的 tokens.id_token，可选>
CODEX_OAUTH_LAST_REFRESH=<auth.json 的 last_refresh，可选>

# 替代方案：Enterprise 页面生成的 Codex automation token。浏览器 OAuth 的
# tokens.access_token 不能填在这里。使用 OAuth 字段时保持 CODEX_HOME 为空。
CODEX_ACCESS_TOKEN=
CODEX_HOME=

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

### 10.1 当前场景与 seed 评测语义

`apple_plate` 和 `open_airfryer` 已各自具备优化场景和 18 个离线
`seed_v1` 实例，当前可用于真实分区 smoke：

- `apple_plate`：`assets/optimized_tasks/scene_1_apple_plate/scene.usda` 与
  `configs/benchmark/seeds/scene_1_apple_plate.json`；
- `open_airfryer`：`assets/optimized_tasks/scene_1_opne_airfryer/scene.usda` 与
  `configs/benchmark/seeds/scene_1_opne_airfryer.json`；
- `opne_airfryer` 是现有 scene/seed 资产 ID 的保留拼写，任务 ID 和 Python
  文件仍使用 `open_airfryer`，不得临时重命名或混用其他 USD；
- 其他尚未同时具备 task、优化 scene、success predicate 和 seed manifest
  的任务仍按固定场景处理，不能报告 held-out 泛化结果。

当前 24 个 single-skill 任务使用 schema-v2 固定 seed pipeline。每个任务包含
development 4、validation 4、evaluation 8，共 16 个固定 USD seed，保存在
`assets/optimized_sinle_skill_tasks_small/<Task_Name>/seeds/`，并由同目录的
`manifest.json` 描述。seed 不是运行时重新采样；需要复现时直接加载对应的
`seed_XXXX.usda`，不要在 reset 中再次随机化。

生成和验收入口为：

```bash
scripts/build_all_single_skill_seeds.sh
scripts/validate_all_single_skill_seeds.sh --skip-play
```

随机范围包括普通物体和抽屉/门根节点 XY 各轴 `+-0.05 m`、根朝向 `+-10 deg`、
导航起点 XY `+-0.10 m` 和 yaw `+-30 deg`，光照强度和色温也写入每个 seed。
验证器会检查 USD 组成、hash、分区数量、随机范围、桌面支撑、随机实体碰撞、
关节初态和物理稳定性。当前这些场景只包含 Lift2 mount marker，不包含完整控制器，
因此验证结果表示场景可加载且 Play 稳定，不等同于机器人已经完成任务。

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
- GPT server：仅供显式选择 `CAPX_MODEL_PROVIDER=chat_completions` 的兼容运行和
  `aspire_native` baseline；正式 CaP-X 使用 `/home/lyt/.codex` 的 ChatGPT OAuth
  官方直连，ASPIRE Fix/Evo/transfer 保持其独立配置；二者都通过本机
  `codex app-server`，不访问 `8110`。配置 Codex 登录后，policy
  生成 Actor、findings、EvoSearch 分析和 Skill Curator 使用本机
  `codex app-server`。任务内 Fix、任务内 Evo 和 campaign Skill Curator 分别保持由
  Controller 驱动的长期 session，并读取隔离 `CODEX_HOME` 的 provider/auth 配置；
  final report 不调用模型。本机禁用了
  bubblewrap 所需的 unprivileged user namespace，因此 Codex 内层使用
`danger-full-access`；实际文件系统边界仍由 app-server 启动前安装、且由 command
tool 子进程继承的 Landlock policy 强制执行。

用户负责先启动外部服务。正式 CaP-X 和 Fix/Evo/transfer 确认后三项；只有
`chat_completions` 兼容运行或 `aspire_native` 才需要确认第一项：

```bash
curl http://127.0.0.1:8110/health
curl "${SAM3_BASE_URL}/health"
curl http://127.0.0.1:8115/health
curl http://127.0.0.1:8123/v1/models
```

### 10.3 共同 Tool API 预检

CaP-X 和 ASPIRE 都必须使用当前任务 `task.agent_tools` 选择的项目 Tool API。正式 evaluator 会自动检查一次；首次 smoke 或修改任务工具后，先单独运行：

完整且唯一的人工维护 Tool API 说明见根目录 `AGENT_TOOL_API.md`；运行时会从
同一注册表生成 task-scoped API reference 和 manifest，不要另建 Tool 清单。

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
GPT_MODEL=gpt-5.5 \
CAPX_MODEL_PROVIDER=codex_cli \
CAPX_CODEX_HOME=/home/lyt/.codex \
REASONING_EFFORT=medium \
MAX_TOKENS=20480 \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_apple_plate_smoke \
bash scripts/run_evaluation.sh
```

`ENSEMBLE_MODE=single` 进入 CaP-X 原生 CaP-Agent0 单模型 ensemble 路径：并发生成
9 个候选，再由同一模型综合一次，只有综合后的代码进入环境执行。Codex 渠道不提供
temperature 控制，因此 0.1–0.9 仅作为原生候选槽位标签保存在请求 provenance 中，
不会伪装成已经应用的采样温度。`ENSEMBLE_MODE=multi` 仅用于兼容的三模型分支，
不属于本次最终协议。CaP-X 在本项目中固定关闭技能积累；RL 和 Web UI 不属于评测范围。
代码生成、多轮、图像差分、ensemble、trial、trace、视频和 summary 路径仍然保留。

若要比较 Qwen，可复用完全相同的 CaP-X 单场景入口，只替换模型通道：

```bash
CAPX_MODEL_PROVIDER=qwen \
QWEN_MODEL=qwen3.7-plus \
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1 \
DASHSCOPE_API_KEY=<你的Key> \
ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/apple_plate.py \
INSTANCE_IDS=1 \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_apple_plate_qwen_smoke \
bash scripts/run_evaluation.sh
```

API Key 更推荐写入项目根目录 `.env` 的 `DASHSCOPE_API_KEY`，这样命令行不会显示
完整密钥。Qwen 的 `/v1` 基地址会由入口自动补成 `/chat/completions`。上面的 24 任务
最终评测控制器仍然是冻结的 Codex 协议；Qwen 对比应使用本入口逐任务运行并用相同的
seed/成功判定汇总，不能直接对 Codex final campaign 的协议结果混合统计。

当前代码的 Qwen 默认值就是本机 power3 转发后的单卡 FP8 服务：模型
`Qwen3.8-27B-FP8-gpu3`、地址 `http://127.0.0.1:8000/v1`，不需要 API key。显式运行 smoke
时可以这样写：

```bash
CAPX_MODEL_PROVIDER=qwen \
QWEN_MODEL=Qwen3.8-27B-FP8-gpu3 \
QWEN_BASE_URL=http://power3:8000/v1 \
ARCHITECTURE=capx \
TASK_FILE=robolab/tasks/apple_plate.py \
INSTANCE_IDS=1 \
SERVICE_CONFIG=configs/agent_tools/services_remote_models.yaml \
ENSEMBLE_MODE=single \
EVALUATION_MODE=fast \
OUTPUT_DIR=outputs/capx_apple_plate_qwen_power3_smoke \
bash scripts/run_evaluation.sh
```

入口会自动访问 `http://power3:8000/v1/chat/completions`。本地 vLLM 路径默认发送
`max_tokens`；若服务要求 DashScope 风格字段，可设置
`CAPX_QWEN_TOKEN_FIELD=max_completion_tokens`。如果 power3 只能通过 SSH 到达，先做
端口转发（例如 `ssh -L 8000:127.0.0.1:8000 <power3>`），然后将 `QWEN_BASE_URL` 改为
`http://127.0.0.1:8000/v1`。

当前容量配置使用本地转发端口 8000–8003 对应四个单卡实例，每个实例
`max_num_seqs=8`。五任务、evaluation seed 9–16、4 GPU × 每 GPU 8 worker 的
CaP-X 入口为：

```bash
bash scripts/run_capx_qwen_pilot.sh
```

该入口默认关闭 Qwen thinking、每个综合结果限制 8192 token，并把四个 GPU slot
分别路由到四个端口。四个实例均启用视觉编码器（每个请求最多累计 16 张证据图）；
ASPIRE 清单会把每个持久任务 Agent 固定路由到其中一个端点，并自动关闭 Qwen
内联 thinking。对应清单是
`campaigns/aspire_qwen_low_5tasks_4gpu_8workers.yaml`，启动前可先执行：

```bash
ASPIRE_OPENAI_BASE_URL=http://127.0.0.1:8001/v1 \
ASPIRE_OPENAI_API_KEY=local \
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  scripts/run_aspire_parallel_campaign.py \
  campaigns/aspire_qwen_low_5tasks_4gpu_8workers.yaml \
  --service-config configs/agent_tools/services_local_models.yaml \
  --preflight-only
```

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

### 10.4.2 CaP-X 24 任务最终评测

最终协议由 `campaigns/capx_single_skill_24_final.yaml` 冻结：24 个 single-skill
任务、evaluation seed 9–16、GPU 4/5、`gpt-5.5` medium、单模型 9 候选加一次
综合、10 个多轮代码块上限、最多 3 次 timeout trial 尝试、关闭 skill evolution，
并使用 ASPIRE 开发/重放采用的 `fast + no-record-video` 仿真设置。头部和左右腕部
公开观察仍供运行中的 CaP-X 使用，且同步 RGB-D、相机标定和工具阶段信息继续保存为
可供后续 agent 使用的 `agent_evidence`。正式产物保存头部、左腕和右腕三路公开观察
视频，不保存两路第三人称视频，也不保存 SAM3、物体位姿和导航诊断图。生成代码、
模型响应、provider token usage、成功判定、紧凑工具 trace、seed 与协议哈希仍完整
保留。每张 GPU
同时启动当前任务的 8 个独立 seed 进程；必须等这
8 个进程全部终止后，该 GPU 才从共享队列获取下一个任务。没有固定分波。

先做不会启动 Isaac 或模型请求的严格预检：

```bash
cd /home/lyt/benchmark_new/My_Project
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  scripts/run_capx_final_campaign.py --preflight-only
```

预检通过后启动；中断后必须指定相同目录并使用 `--resume`：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  scripts/run_capx_final_campaign.py \
  --campaign-root outputs/capx_single_skill_24_final_gpt55_run1

/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  scripts/run_capx_final_campaign.py \
  --campaign-root outputs/capx_single_skill_24_final_gpt55_run1 \
  --resume
```

Controller 只把写出完整 `benchmark_results.json` 和 completion flag、且通过模型、
provider、seed USD、instance ID、ensemble、attempt 等全部协议校验的进程计为完成。
任务本身失败是有效评测结果；进程异常或结果缺失属于基础设施失败，不会被自动重跑。
正式 CaP-X 不继承 `ASPIRE_AGENT_MAX_CONCURRENCY`；只有显式设置独立的
`CAPX_CODEX_MAX_CONCURRENCY` 才会限制模型请求并发。

本机正式配置使用 `CAPX_CODEX_HOME=/home/lyt/.codex`。该目录必须通过
`CODEX_HOME=/home/lyt/.codex codex login --device-auth` 登录 ChatGPT，且
`config.toml` 不得设置自定义 `model_provider` 或中转 `base_url`。CaP-X 会移除继承的
OpenAI API key、中转 URL、automation token 和项目 OAuth 变量，只使用该目录的
ChatGPT OAuth 登录态；这一覆盖不会改变 ASPIRE 的 `CODEX_HOME`。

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

完整 Fix Loop 由 Python Campaign Controller 按固定阶段调度，并在需要推理时调用 ASPIRE Actor/reviewer。规范入口为：

```text
scripts/start_aspire_campaign.sh
scripts/run_aspire_campaign.py
```

先验证只包含任务和实例分区数据的 manifest：

```bash
cd /home/lyt/benchmark_new/My_Project

/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/validate_manifest.py \
  campaigns/aspire_apple_plate.yaml
```

正式 manifest 要求每个任务具有互不重叠且非空的 `development`、`validation` 和 `evaluation` 分区，并完整声明 execution、model 和 budget 配置。

完成 preflight 后，通过唯一 campaign 入口启动：

```bash
cd /home/lyt/benchmark_new/My_Project
bash scripts/start_aspire_campaign.sh campaigns/aspire_apple_plate.yaml
```

正式运行前建议把 Isaac 主机 CPU governor 切到 `performance`（需要 sudo）：

```bash
bash scripts/set_cpu_performance.sh
```

该脚本只修改当前主机的频率策略，不会由 Controller 在运行中隐式修改系统设置。

Controller 负责阶段切换、native replay、artifact gate、freeze 和恢复。每个任务的
Fix development、失败诊断、修复、综合和 findings 复用同一个长期 Fix Actor 会话；
每个任务的 EvoSearch 分析、整代候选生成、逐代诊断和 findings 复用同一个长期 Evo
Actor 会话。细分 role 名仅用于预算和 provenance，不会创建新的对话记忆。
wave 内的任务只提交 Fix/Evo findings 和完整 development 证据，不各自修改共享 skill；
每个 wave 结束后，由跨 wave 保持同一会话的 campaign-long Skill Curator 统一审阅、去重、
去除 task/seed 常量并更新分类 skill 文件。下一波只读取这个经过审计并冻结的累计
snapshot，不直接机械合并并行任务对同一文件的修改。最终 Markdown 报告由 Controller
从已审计的 JSON 确定性渲染，不额外调用 Agent。

Fix/Evo/transfer 的 `protocol.model` 固定为 `gpt-5.5`。Preflight 在 API-key 路径执行
一次不含任务信息的最小 Responses 请求；在 token 路径执行 `codex login status` 认证
检查，并记录 provider/auth 元数据（不记录凭证）。Controller 提供受控的
read/image/write/edit/glob/grep function tools；policy Actor 通过 app-server dynamic
tools 只能读取任务 workspace，且只能写入其中的 `outputs/`，没有 shell、网络、MCP
或项目目录访问能力。所有 Codex role 都只使用 Controller 提供的 dynamic workspace
tools（read/write/edit/glob/grep/image），不启用 Codex 内置 shell；这样每个 role 只能
访问 Controller 放入的 workspace 文件，且不继承 CODEX_HOME、服务 URL 或 campaign 凭据。
不要用
`8110` 的 chat-completions 服务替换 ASPIRE Controller Agent 路径。

`protocol.max_tokens` 是旧 manifest 的兼容默认值；正式 campaign 应使用
`protocol.agent_budgets` 和 `protocol.agent_timeouts` 为 `fix-development`、
`evosearch-generation`、分析和 `skill-curator` 角色分别设限。Controller 从
Responses/Codex usage 记录实际 input/output/cache/reasoning tokens；正式运行中
实际 output 超限仍会将 invocation 和 campaign 标为 blocked。smoke 运行遇到可恢复的
timeout/budget stop 时，会保留已写 artifact，从同一 Actor session 续写有限次数，
并在 `deviations` 中记录放宽；无法续写才阻断。API 不返回金额时
`total_cost_usd` 明确为 `null`，不会把未知成本记作 0。最终以
`invocation.json` 的实测 usage 和 gate 为准。

语义 Codex CLI 的认证默认由本项目 `.env` 中的 OAuth 字段提供：
`CODEX_OAUTH_ACCESS_TOKEN`、`CODEX_OAUTH_REFRESH_TOKEN` 和
`CODEX_OAUTH_ACCOUNT_ID` 必须同时存在。Controller 会为每个 task 创建临时 runtime
home，只在其中生成 Codex 所需的 `auth.json`；凭证不写入 task workspace、campaign
manifest 或 final report，也不会写入 `/home/lyt/.codex-aspire/auth.json`。Codex 可用
refresh token 自动刷新。也可以改用 Enterprise 生成的 `CODEX_ACCESS_TOKEN`，但它不
支持浏览器 OAuth 的 tokens.access_token。provider、模型和 endpoint 使用 Codex 内置
OpenAI 配置。启动前可用以下命令检查配置：

```bash
codex --version
codex login status
```

`policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py` 只是 Fix Loop Actor 在单个允许实例上调用原生 runner、执行当前 `policy.py` 和保存证据的原语，不是完整 Fix Loop 的启动入口。

### 10.9 ASPIRE 完整 EvoSearch

同一 Controller 入口读取 `evolutionary_search: true` 的完整 manifest。EvoSearch Agent 规范为：

```text
policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/SKILL.md
policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/INSTRUCTIONS.md
```

EvoSearch 要求完整保留 K=8 候选、同一 development 集合评测、紧凑 trace feedback、
top-survivor evolution、validation winner selection、freeze 和 held-out evaluation。
正式 wave campaign 的每个任务必须执行 manifest 固定的完整代数，success threshold
只作为报告指标，不能跳过或提前结束搜索。每个 trial 都生成模式无关的
`trial-summary.json`、`trace.json` 和有限关键帧；长期 Evo Actor 只有在这些材料无法
解释问题时才申请或下钻完整三相机 RGB-D operation evidence。最终 evaluation 仍保存
人类查看的完整视频。`evaluate_candidates.py` 和 `run_frozen_program.py` 只是 Controller
调用的 native 执行原语。

candidate evaluator 对每个 native replay 执行 manifest 中的单 trial hard timeout；
EvoSearch 和 validation wrapper 按 `execution.retries` 重试，并分别写入
`evaluation-attempt.json` 和 `validation-attempt.json`。这些重试通过 evaluator 的
`--resume` 继续未完成 candidate，已经完成且输入 hash 一致的 candidate 不会重复执行。

当前两个 seed-ready 任务可用于真实分区流程验收；在完整正式任务库存及其分区验收
完成前，不据此报告最终 benchmark 的 validation/held-out 泛化结果。

当前两项完整真实资产的顺序交接 smoke 使用：

```bash
cd /home/lyt/benchmark_new/My_Project
bash scripts/start_aspire_campaign.sh \
  campaigns/aspire_two_task_evo_smoke.yaml \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --preflight-only

bash scripts/start_aspire_campaign.sh \
  campaigns/aspire_two_task_evo_smoke.yaml \
  --service-config configs/agent_tools/services_remote_models.yaml
```

该 manifest 按 `apple_plate -> open_airfryer` 运行，每个任务使用 development
seed 1、validation seed 2、evaluation seed 3，并固定 K=8、1 次 smoke
iteration。正常完成约产生 14 次 native replay/任务、28 次 replay/campaign（含一次
代表性候选 diagnostic replay），
同时验证 Task 1 snapshot 到 Task 2 的 parent/handoff/hash 链。它用于真实流程
验收，不替代最终 30 single-skill、6 composite、9 held-out 的正式实验。

### 10.10 ASPIRE Frozen Zero-Shot Transfer

Zero-shot transfer 不是 Fix/Evo campaign 内的第三个阶段，而是读取已冻结
skill snapshot 的独立协议。每个 held-out task 只调用一次代码生成 Agent，
之后同一份 policy 原样执行全部 evaluation seeds；不允许 development、
validation、findings、promotion 或 library 写回。规范入口为：

```text
scripts/start_aspire_transfer.sh
scripts/run_aspire_transfer.py
```

先执行 preflight，再使用全新 campaign root 启动：

```bash
bash scripts/start_aspire_transfer.sh <transfer-manifest.yaml> --preflight-only
bash scripts/start_aspire_transfer.sh <transfer-manifest.yaml>
```

manifest 必须锁定 source snapshot path、snapshot manifest SHA256 和内容树
SHA256；每个任务只能声明 `instances.evaluation`，并必须提供经过 hash 校验的
`scene_usd` 和 `seed_file`。完整 schema 见
`docs/aspire_three_batch_protocol.md`。

### 10.11 Single-Skill → Multi-Skill → Zero-Shot

三批固定顺序由实验级 Controller 执行。它只负责启动子 campaign、验证状态、
把上一批的最终 snapshot 精确注入下一批，以及记录跨批 provenance；不会参与
policy、findings、promotion 或 skill 内容推理。

```bash
bash scripts/start_aspire_experiment.sh <experiment-manifest.yaml> --preflight-only
bash scripts/start_aspire_experiment.sh <experiment-manifest.yaml>
```

当前协议代码已具备 fake E2E、故障恢复和单任务 transfer smoke 覆盖，但完整
source/composite/held-out 任务及 seed 资产尚未齐全，因此现在不能创建或启动正式
三批 manifest。

### 10.12 运行管理、输出和解释

长时间评测建议放入独立 `tmux` 会话：

```bash
cd /home/lyt/benchmark_new/My_Project
tmux new -s capx_eval
```

在 tmux 内执行本节的完整 CaP-X 或 ASPIRE 命令。按 `Ctrl-B` 后再按 `D` 可离开会话，使用 `tmux attach -t capx_eval` 重新接入。ASPIRE 的 native trial、Agent turn 和候选 subprocess 超时均读取当前 manifest 的 `execution.timeout_seconds`（两任务 smoke 当前为 1800 秒硬上限）；Evo/validation 的 wrapper 总预算按候选数和 seed 数累加。评测过程中不要因为暂时没有终端输出就关闭进程。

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
每个 Agent turn 的 prompt.txt、response.json 和 invocation.json
final-report.json 中的 agent_usage 实际 token/cost 汇总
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
