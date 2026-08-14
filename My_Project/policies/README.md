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

