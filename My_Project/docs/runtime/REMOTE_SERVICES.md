# 感知服务与排队

[共同评测流程](../benchmark/BENCHMARK_WORKFLOW.md)按 `services.config` 选择[本地部署](../../configs/agent_tools/services_local_models.yaml)或[远端部署](../../configs/agent_tools/services_remote_models.yaml)。本地部署模板的三个服务均为 `external`，每个仿真槽只创建客户端并检查依赖。服务进程由部署方管理，不能按 worker 数重复启动或在单次试验结束时统一关闭。

| 服务 | 本地模板请求超时 | 并发检查 |
|---|---:|---|
| SAM3 | 30 s | [服务端](../../robolab/services/servers/sam3_server.py)的文本与点提示共用一个 GPU 信号量，同一进程同时处理一次 GPU 调用 |
| Contact-GraspNet | 120 s | [服务端](../../robolab/services/servers/contact_graspnet_server.py)的预测同样由容量 1 的信号量保护 |
| Molmo | 120 s | [网关](../../robolab/services/servers/molmo_gateway.py)转发到后端，容量取决于实际部署 |

[工具会话](../../robolab/eval/tool_session.py)根据任务允许的工具合集准备依赖。声明依赖与发出请求是两个统计口径。先核对每个实例的地址、模型版本、健康状态，再分别记录客户端编码时间、服务端排队时间、推理时间和响应大小。仅看到请求超时，不能推断是 GPU 推理慢。现场外部服务若用其他实现，先核实其并发模型。

并发增大后，若同一服务等待时间持续升高，应先控制同时到达的请求数或错开启动，再评估增加同版本副本。保持同一模型、输入、采样和失败计量。不要直接提高单模型进程的并发上限或取消超时。控制器与执行器的排查顺序见[性能分析](../architecture.md#performance)。
