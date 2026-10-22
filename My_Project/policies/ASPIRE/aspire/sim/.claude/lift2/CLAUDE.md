# Lift2 ASPIRE

正式入口为项目根 `scripts/benchmark.sh`；方法实现为 `robolab/benchmark/aspire.py`。
共享运行规则见 `agent-rules.md`，选中 API 与只读公开源码在每任务 workspace 的 inputs 下。

Fix 与 Evo 的实际 Agent 指令分别来自 `fix-loop/prompts/` 和 `evosearch/prompts/`。
程序只组合当前阶段指导，不把完整多阶段指南交给任务 Actor。
技术技能在 `skills/`，Evo companion 在 `evosearch/skills/`；技能不负责调度、代数或验收。

开发 1–4、比较 5–8、held-out 9–16；具体任务目录由配置给出。共享四 seed Fix 最多三轮，末次修订定稿；Evo 最多五代；任一已完成评测的候选在开发 seed 1–4 全成功后结束演化，继续冻结、技能库更新和独立评测。完整规则以项目根 `ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md` 的用户确认决定为准，实际流程见 `BENCHMARK_WORKFLOW.md`。
