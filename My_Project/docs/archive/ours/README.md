# Ours 历史设计与实验索引

[现行方法与阶段说明](../../ours/README.md) · [运行手册](../../ours/operations.md) · [计量规则](../../ours/accounting.md)

这里保存原方案、历史约束和阶段性结论。文中的“当前”“待实施”和“本轮”均相对于原日期。旧的 A12 合并阶段、实验分组名、临时授权及文件交付步骤不适用于现行脚本化操作。

## 历史方案

| 记录 | 查阅用途 |
|---|---|
| [旧版综合实现规范](OURS_IMPLEMENTATION_PLAN_new.md) | 三级记录、调用与效果关联、版本迁移和历次修复 |
| [A2 稳定性与 critic 质量审查](Ours_A2_Stability_Critic_Quality_Review_20261211.md) | 早期评分和交付问题 |
| [A1–A3 简化方案](Ours_A1_A2_A3_Simplification_Plan_20261211.md) | 问题、评价与候选实现的职责拆分 |
| [集成修复与提示词实验](Ours_Integrated_Repair_Prompts_Token_Experiments_Codex_20261211.md) | 对照实验及评测设计 |
| [A2 轻量化方案](Ours_A2_Lightweight_Codex_Plan_20261211.md) | 历史备选方案，不能据此推断默认工作流 |
| [阶段稳定性与预算方案](Ours_Stage_Stability_Token_Budget_Plan_20261212.md) | 预算投影、上下文试验和当时的目标 |

[验收存档](../../validation/)按当时版本解释。部分早期实验材料已从工作树移出，可在 Git 版本 `223b24477` 的 `My_Project/` 下查找当时已提交的目录。旧 S5 样例专用的 `scripts/ours/experiments/scripted_stage_replay.py` 也保留在该版本中。现行通用回放入口见[运行手册](../../ours/operations.md)。

## 最近两次完整三任务实验

以下为原始 `execution/ours/tasks/<任务>/final/report.json` 中的留出结果。两次均选用任务 11、12、15，每任务 4 个 worker，最多 5 外轮，每问题最多 3 内轮。相同的工作流标识在两个版本中覆盖的阶段不同。

| 启动日期 | 脚本化范围 | task11 | task12 | task15 | 总计 |
|---|---|---:|---:|---:|---:|
| 2026-12-12 | A1–A3 | 6/24 | 3/24 | 3/24 | 12/72 |
| 2026-12-13 | A1–A5，线性 A2 | 14/24 | 3/24 | 1/24 | 18/72 |

原始执行目录按上表顺序列出。这些是历史证据，恢复已有任务需要匹配原配置和源码身份。新配置不复刻当时的 GPU、工具池身份或外部服务状态。

```text
/data-training/lyt/outputs/ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution
/data-training/lyt/outputs/ours_linear_three_tasks_20261213_144758/execution
```

两次分数来自各自选中的程序。12 月 13 日 task15 的成功数下降，数据不足以分离程序差异与执行随机性。两次用量报告分别有 5 条和 3 条缺失，保留已知下界。比较 ASPIRE 时应注明是否计入可归属任务的 coordinator。
