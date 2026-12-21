# Lift2 ASPIRE

正式入口为项目根 `scripts/benchmark.sh`；方法实现为 `robolab/benchmark/aspire.py`。
共享运行规则见 `agent-rules.md`，选中 API 与只读公开源码在每任务 workspace 的 inputs 下。

Fix 与 Evo 的实际 Agent 指令分别来自 `fix-loop/prompts/` 和 `evosearch/prompts/`。
程序只组合当前阶段指导，不把完整多阶段指南交给任务 Actor。
技术技能在 `skills/`，Evo companion 在 `evosearch/skills/`；技能不负责调度、代数或验收。

seed 分区与任务目录由本次运行配置给出，不在模板中固定数量或编号。当前正式配置为开发 1–12、比较 13–24、held-out 25–48；自定义运行以其实际绑定为准。ASPIRE 比较候选时先比完整任务成功率，再比平均进度。独立 Fix 使用同一份初始技能库，所有任务完成 Fix 后才开始 Evo。Fix 在初版之后最多修订两轮，每轮执行完整开发 cohort，末次修订定稿；Evo 最多五代；任一已完成评测的候选在完整开发 cohort 全成功后结束演化，继续冻结、技能库更新和独立评测。完整规则以项目根 `ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md` 的用户确认决定为准，实际流程见 `BENCHMARK_WORKFLOW.md`。
