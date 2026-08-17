# Agent Tool Pool 架构说明

本文件原有内容已经被最终实施方案取代，不能继续作为代码修改依据。

当前唯一有效的架构和验收计划：

```text
CAPX_LIFT2_INTEGRATION_PLAN.md
```

当前 R1Pro 功能对齐参考：

```text
CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md
configs/agent_tools/contracts/r1pro_alignment_contract_v1.json
```

最终原则：机器人和 canonical tool identity 均为 Lift2；R1Pro 只提供冻结的功能合同参考；项目 Tool Session、工具实现、服务、CuRobo、资产和直接 Python 调用入口均不得依赖 `policies/`；`navigate_to_pose` 不在当前公开 Tool Pool 中。
