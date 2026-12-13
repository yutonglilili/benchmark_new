# RoboLab 文档导航

从[项目首页](../README.md)了解环境与模型配置。运行前按方法选择配置，使用 `plan` 查看实际任务集合和资源。历史验收数字仅适用于对应的代码与输入。

## 运行和评价

| 需要做的事 | 入口 |
|---|---|
| 运行 Ours 正式版 | [方法与 A1–A5](ours/README.md) · [启动、并行与恢复](ours/operations.md) · [结果与计量](ours/accounting.md) |
| 运行其他方法 | [ASPIRE 适配](../policies/aspire_family/README.md) · [CAP-X 上游说明](../policies/cap-x/README.md) · [手写程序](../manual_codes/README.md) |
| 选择任务、核对公平性 | [共同评测流程](../BENCHMARK_WORKFLOW.md) · [任务、成功判定与资产](../TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md) |
| 配置服务和模型 | [感知服务](../configs/agent_tools/REMOTE_SERVICES.md) · [Codex 配置](../configs/models/codex_deepseek.yaml) · [Harness 部署](../configs/harness/README.md) |
| 诊断执行失败或修改框架 | [架构与路径](architecture.md) · [执行与 Agent 职责](execution_and_agent_architecture.md) · [公共 Tool API](../AGENT_TOOL_API.md) |
| 添加任务或资产 | [新增场景与任务](adding_tasks_and_scenes.md) · [场景优化方案](../USD_SCENE_OPTIMIZATION_PLAN.md) |

## 版本与记录

- [Ours 设计归档与实验索引](archive/ours/README.md)记录版本变化、旧方案和可追溯的实验位置。
- [历史结果](../main_results/)和[验证存档](validation/)按生成时的任务表、协议和计量范围解读。其中的提示词副本只用于追溯。
- [ASPIRE 重构记录](../ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md)、[仿真资产问题](../SIM_ASSET_ISSUES.md)和[导航与手写程序验收](archive/navigation_and_manual_202610.md)保留历史背景。

修改方法行为时更新对应方法说明，变更公共判据时更新任务索引和评测流程。运行记录单独按日期归档，首页不维护临时执行状态或实验授权。
