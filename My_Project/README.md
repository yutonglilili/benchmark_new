# RoboLab Benchmark

CAP-X、ASPIRE 和 Ours 在同一 Benchmark 上评测，共用任务、公开 Tool API、Isaac 执行器、感知服务和模型基础设施。三种方法分别运行、保存独立实验结果。

**Ours 正式版**使用 `scripted_v1`。新实验请显式指定 [ours_scripted.yaml](configs/benchmark/ours_scripted.yaml)。省略 `--config` 时仍按兼容配置运行 `files` 工作流。

[统一文档目录与维护分工](docs/README.md) · [任务清单](docs/benchmark/TASK_CATALOG.md) · [评测规则](docs/benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md) · [Ours 方法](docs/ours/README.md) · [启动与恢复](docs/ours/operations.md) · [成功率和 token](docs/ours/accounting.md)

[Frozen 35–64](docs/benchmark/FROZEN_TASKS.md) 使用 [独立评测配置](configs/benchmark/frozen_eval.yaml)，共 30 个任务，每项仅有 25–48 这 24 个评测 seed。

单技能与组合技能任务表是 `configs/benchmark/single_skill_tasks.yaml`（24 项）和 `configs/benchmark/combo_tasks.yaml`（10 项）；均使用 48 个 seed：development 1–12、validation 13–24、evaluation／held-out 25–48。任务 ID 直接取任务表。默认配置只选择单技能任务；组合任务须选择引用组合任务表的配置，不能把两个表当成默认同时运行。

[环境部署](docs/README.md#原生环境与部署) · [模型选择](docs/README.md#选择模型后端) · [运行命令](docs/README.md#实验入口) · [并发与性能排查](docs/architecture.md#performance) · [公开工具](docs/runtime/AGENT_TOOL_API.md)

项目说明统一维护在 [docs/](docs/README.md)。修改功能时直接更新对应页面，首页只保留入口。
