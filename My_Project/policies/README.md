# 模型推理

仿真与模型服务采用 server/client 架构。工程内的 client 负责观测预处理、协议传输、动作维度适配和动作块执行；模型服务负责加载权重并返回预测动作。

当前维护的入口是 `pi0_family/evaluate_lift2.py`，支持单臂兼容映射和 ALOHA 双臂兼容映射。MessagePack/WebSocket 传输代码已内置在 `robolab/inference/`，不要求安装或检出外部 client 源码仓库。

```bash
python policies/pi0_family/evaluate_lift2.py \
  --task-file robolab/tasks/bread_plate.py \
  --policy pi05 \
  --remote-host localhost \
  --remote-port 8000
```

服务端使用 API key 时设置 `POLICY_API_KEY`。也可用 `--remote-uri wss://...` 连接远端服务。

## CaP-X 使用 Qwen API

CaP-X 的 Lift2 评测入口是 `policies/capx_family/evaluate_lift2.py`。它支持
`--model-provider qwen`，通过 Qwen 的 OpenAI 兼容 Chat Completions 接口调用模型。
推荐把 Key 写入项目根目录的 `.env`（该文件已被 Git 忽略），而不是写进源码：

```dotenv
CAPX_MODEL_PROVIDER=qwen
QWEN_MODEL=qwen3.7-plus
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DASHSCOPE_API_KEY=sk-sp-替换为你的Key
```

随后运行统一评测入口即可：

```bash
bash scripts/run_evaluation.sh
```

脚本会把 `/v1` 基地址自动补成 `/chat/completions`。也可以不使用 `.env`，直接在当前
shell 输入 `export DASHSCOPE_API_KEY=...`，再向评测命令传
`--model-provider qwen --model qwen3.7-plus`；Key 也支持 `--api-key`，但命令行参数
可能出现在进程列表中，因此不推荐。Qwen 模式不改变 CaP-X 的工具、环境或成功判定逻辑，
只替换模型请求通道。
