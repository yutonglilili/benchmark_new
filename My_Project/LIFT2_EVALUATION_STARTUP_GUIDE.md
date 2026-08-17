# Lift2 CaP-X 评测启动指南

## 1. 推荐部署拓扑

当前 `apple_plate` CaP-X 评测会使用以下组件：

| 组件 | 推荐位置 | 端口 | 启动方式 |
|---|---|---:|---|
| RoboLab / IsaacSim / Lift2 | 本机 | 无 | 评测脚本启动 |
| Lift2 CuRobo | 本机 GPU | 无 | Tool Session 进程内创建 |
| GPT Agent Server | 本机 | `8110` | 手动预先启动 |
| SAM3 | 本机 GPU | `8114` | 评测脚本自动启动 |
| Contact-GraspNet | 远端 GPU | 远端 `8115`，隧道到本机 `8115` | 远端手动启动 |
| Molmo2-8B vLLM | 远端 GPU | 远端 `8123`，隧道到本机 `8123` | 远端手动启动 |
| Molmo gateway | 本机 CPU | `8122` | 评测脚本自动启动 |

完整调用链：

```text
CaP-X -> 本机 GPT server :8110
Tool Pool -> 本机 SAM3 :8114
Tool Pool -> SSH localhost:8115 -> 远端 Contact-GraspNet :8115
Tool Pool -> 本机 Molmo gateway :8122
                         -> SSH localhost:8123
                         -> 远端 Molmo vLLM :8123
Tool Pool -> 本机进程内 CuRobo -> IsaacSim Lift2
```

`apple_plate.py` 当前会请求 SAM3、Contact-GraspNet、Molmo 和 CuRobo。Tool Session 只会启动 task allowlist 中工具实际需要的服务。

## 2. 远端准备

远端应保留与本机一致版本的项目代码，至少需要：

```text
robolab/
third_party/contact_graspnet_pytorch/
pyproject.toml
```

推荐在远端保留完整的 `My_Project`，避免 Contact-GraspNet server 与上游模型代码版本不一致。

远端还需要：

- 支持多模态模型的较新 vLLM；
- PyTorch、CUDA、FastAPI、Uvicorn；
- Contact-GraspNet 所需的 NumPy、SciPy、OpenCV、Trimesh 等依赖；
- 已下载的 `allenai/Molmo2-8B`，或允许启动时从模型仓库下载；
- 项目中的 Contact-GraspNet checkpoint：

```text
third_party/contact_graspnet_pytorch/checkpoints/contact_graspnet/checkpoints/model.pt
```

## 3. 远端启动 Molmo

在远端启动 OpenAI-compatible vLLM server。建议只监听 `127.0.0.1`，不直接暴露到公网：

```bash
CUDA_VISIBLE_DEVICES=0 python -m vllm.entrypoints.openai.api_server \
  --model allenai/Molmo2-8B \
  --host 127.0.0.1 \
  --port 8123 \
  --dtype bfloat16 \
  --gpu-memory-utilization 0.90 \
  --max-model-len 16384
```

如果当前 vLLM 版本要求加载远程模型代码，增加：

```bash
--trust-remote-code
```

远端验证：

```bash
curl http://127.0.0.1:8123/v1/models
```

返回模型列表并包含 `allenai/Molmo2-8B` 才算正常。

## 4. 远端启动 Contact-GraspNet

在远端项目目录执行：

```bash
cd /path/to/My_Project

CUDA_VISIBLE_DEVICES=1 \
/path/to/robolab50/bin/python \
  -m robolab.services.servers.contact_graspnet_server \
  --host 127.0.0.1 \
  --port 8115 \
  --device cuda:0 \
  --vendor-root /path/to/My_Project/third_party/contact_graspnet_pytorch \
  --model-revision contact-graspnet-pytorch
```

如果远端只有一张 GPU，Molmo 和 Contact-GraspNet 会共享显存。Molmo 通常占用更多显存，应降低 vLLM 的 `--gpu-memory-utilization`，或者为两个服务分配不同 GPU。

远端验证：

```bash
curl http://127.0.0.1:8115/health
```

预期返回：

```json
{
  "status": "ok",
  "protocol_version": "1",
  "model_revision": "contact-graspnet-pytorch"
}
```

## 5. 本机建立 SSH 隧道

在本机单独打开一个终端，并保持 SSH 会话在整个评测期间运行：

```bash
ssh -N -T \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 8115:127.0.0.1:8115 \
  -L 8123:127.0.0.1:8123 \
  USER@REMOTE_HOST
```

本机验证隧道：

```bash
curl http://127.0.0.1:8115/health
curl http://127.0.0.1:8123/v1/models
```

不要转发 `8122`。`8122` 是本机项目拥有的 Molmo gateway，它会把请求转发到 SSH 隧道后的本机 `8123`。

## 6. 创建远端模型服务配置

项目已经提供远端模型配置，直接使用：

```bash
cd /path/to/My_Project
```

评测时将 `--service-config` 指向
`configs/agent_tools/services_remote_models.yaml`。

该配置将 Contact-GraspNet 声明为 `external`，不包含本机启动命令；它将通过
SSH tunnel 访问本机 `8115`。如需自定义端口，请同时修改该配置和
`scripts/start_ssh_tunnels.sh` 使用的环境变量。

SAM3 段保持 `managed`：

```yaml
  - service_id: sam3
    mode: managed
    base_url: http://127.0.0.1:8114
```

Molmo 段也保持 `managed`。这里启动的是本机轻量 gateway，不是 Molmo 模型：

```text
本机 gateway :8122 -> 本机 SSH 入口 :8123 -> 远端 Molmo :8123
```

## 7. 本机启动 GPT Server

GPT Server 不属于 Tool Session，评测脚本不会自动启动。它必须提供：

```text
POST http://127.0.0.1:8110/chat/completions
```

GPT Server 必须支持图像输入，因为 CaP-X 会把环境图像发送给模型。

### 7.1 使用现有 RightCode/OpenAI-compatible server

使用该 server 自己的启动命令，使其监听：

```text
127.0.0.1:8110
```

当前 Lift2 evaluator 对 RightCode 的推荐模型参数是：

```text
--model gpt-5.4
--server-url http://127.0.0.1:8110/chat/completions
```

项目仓库不包含 RightCode server 本身，只负责向这个 endpoint 发请求。

### 7.2 使用 CaP-X 的 OpenAI/OpenRouter proxy

CaP-X 包含一个 OpenAI-compatible proxy，但运行它的 Python 环境需要安装 `openai`。当前 `robolab50` 环境默认没有该包，建议使用单独的轻量服务环境。

示例：

```bash
cd /path/to/My_Project

PYTHONPATH=policies/cap-x \
python -m capx.serving.openrouter_server \
  --host 127.0.0.1 \
  --port 8110 \
  --base-url https://api.openai.com/v1 \
  --api-key "$OPENAI_API_KEY"
```

如果 GPT server 自己要求认证，正式评测时通过 `--api-key` 传入。

## 8. 本机 SAM3

推荐不要手动启动 SAM3。保持配置中的 SAM3 为 `managed`，评测创建 Tool Session 时会自动执行等价于以下命令的进程：

```bash
/home/sim/miniconda3/envs/robolab50/bin/python \
  -m robolab.services.servers.sam3_server \
  --host 127.0.0.1 \
  --port 8114 \
  --device cuda \
  --model-revision sam3-default
```

评测结束后，Service Supervisor 会自动关闭 SAM3。

如果选择手动启动 SAM3，必须同时把 SAM3 的 service mode 改为 `external`。否则评测会再次启动同端口进程并产生端口冲突。

## 9. 正式启动评测

启动顺序：

1. 远端启动 Molmo vLLM；
2. 远端启动 Contact-GraspNet；
3. 本机建立 SSH 隧道；
4. 本机启动 GPT server；
5. 本机运行 Lift2 CaP-X 评测脚本。

正式评测命令：

```bash
cd /path/to/My_Project

/home/sim/miniconda3/envs/robolab50/bin/python \
  policies/capx_family/evaluate_lift2.py \
  --task-file robolab/tasks/apple_plate.py \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --model gpt-5.4 \
  --server-url http://127.0.0.1:8110/chat/completions \
  --ensemble-mode single \
  --total-trials 1 \
  --headless
```

如果 GPT server 需要 key，增加：

```bash
--api-key "$GPT_SERVER_API_KEY"
```

`--ensemble-mode single` 仍会并行产生多组候选，GPT server 需要能够处理并发请求。第一次联调建议保持 `--total-trials 1`。

## 10. 启动前健康检查

评测启动前检查远端服务隧道和 GPT server：

```bash
curl http://127.0.0.1:8115/health
curl http://127.0.0.1:8123/v1/models
curl http://127.0.0.1:8110/health
```

如果 GPT server 没有 `/health`，发送一个最小 `/chat/completions` 请求：

```bash
curl -X POST http://127.0.0.1:8110/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gpt-5.4",
    "messages": [{"role": "user", "content": "Reply with OK"}],
    "max_tokens": 16
  }'
```

评测启动后，本机自动服务应通过：

```bash
curl http://127.0.0.1:8114/health
curl http://127.0.0.1:8122/v1/health
```

SAM3 预期 health 中包含：

```json
{
  "status": "ok",
  "protocol_version": "1",
  "model_revision": "sam3-default"
}
```

Molmo gateway 预期 health 中包含：

```json
{
  "status": "ok",
  "protocol_version": "1",
  "model_revision": "allenai/Molmo2-8B"
}
```

## 11. 日志和常见问题

本机自动服务日志位于本次 run 输出目录：

```text
<run_output>/services/sam3.log
<run_output>/services/molmo.log
```

Contact-GraspNet 和 Molmo 推理日志在远端对应启动终端或远端日志文件中。

### `8115` 端口冲突

原因通常是 SSH tunnel 已占用本机 `8115`，但 service config 仍将 Contact-GraspNet 设置为 `managed`。远端部署时必须使用 `mode: external`。

### `8122` health 返回 503

本机 Molmo gateway 无法访问 `http://127.0.0.1:8123/v1/models`。检查 SSH 隧道和远端 vLLM。

### SAM3 重复启动

手动启动 SAM3 后又使用 `mode: managed` 会产生 `8114` 端口冲突。推荐只让评测脚本自动管理。

### GPU 显存不足

本机同时运行 IsaacSim、CuRobo 和 SAM3。远端同时运行 Molmo 和 Contact-GraspNet。优先让 Molmo 与 Contact-GraspNet 使用不同 GPU；本机 SAM3 如需指定 GPU，可修改 service config 中的 `--device`。

### GPT 请求长时间无返回

CaP-X 单模型 ensemble 会并行发出多次请求。确认 GPT server 支持并发，并检查服务端限流、超时和 API quota。

## 12. 关闭顺序

1. 等评测脚本正常退出，Tool Session 会关闭本机 SAM3 和 Molmo gateway；
2. 关闭本机 SSH 隧道；
3. 关闭远端 Contact-GraspNet；
4. 关闭远端 Molmo vLLM；
5. 关闭本机 GPT server。

不要在评测仍运行时关闭 SSH 隧道，否则 Contact-GraspNet 或 Molmo 调用会在工具执行中失败。
