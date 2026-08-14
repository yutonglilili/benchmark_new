# pi0-family Lift2 adapter

`evaluate_lift2.py` 注册项目内的完整 Lift2 场景，并连接 OpenPI 协议兼容的 WebSocket 服务。客户端实现统一的 `robolab.eval.agent.Agent` 接口，因此 episode、视频、HDF5 和评测统计不依赖具体模型。

- `droid_adapter.py`：DROID 8D 动作到 Lift2 15D joint-position 动作；
- `aloha_adapter.py`：ALOHA 14D 双臂动作到 Lift2 15D 动作，并从 50Hz 重采样到 15Hz；
- `evaluate_lift2.py`：任务注册、评测、成功率和视频/结果落盘。

模型服务是一个网络运行时边界。它可以由任意仓库或容器实现，只要遵循相同 MessagePack 协议；本工程不会导入其源码。

pi0.5 使用 DROID 7 臂关节 + 1 夹爪协议。Lift2 左臂状态会显式补成 7D，返回动作只采用前 6 个对应关节；升降轴和右臂保持当前状态。完整动作契约及新模型接入方式见 [执行层与 Agent 接口](../../docs/execution_and_agent_architecture.md)。
