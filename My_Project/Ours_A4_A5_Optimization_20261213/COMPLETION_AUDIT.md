# Goal 完成审计（实验与归档完成）

依据 Ours_Three_Task_Scripted_Experiment_20261212/FOLLOWUP_A4_A5_GOAL.md，不能用格式通过代替质量或用部分队列代替全部实验。

| 要求 | 当前证据 | 状态 |
|---|---|---|
| 前序三任务正常完成后再优化 | 前序 results/campaign_completion_audit.json；本目录 baseline_source_manifest.json | 前序已完成；历史结果独立冻结 |
| 复核取消续跑、异常反馈、兼容迁移及真实生成缺陷 | REVIEW.md；172项回归；前序 repairs/policy_feedback_runtime/；本目录 helper_repair_build_verification.json | 已复核并保留必要证明，没有无限重试或静默接受 |
| A4/A5脚本化、职责清晰，去掉机械交付负担 | scripted_workflow.py / scripted_stage.py；仅stage_read与stage_deliver；原Builder/Pool事务 | 已实现；分块仅保存内容，完整交付仍受原规则约束 |
| 避免复杂补丁兜底 | source_chunk_replay_audit.json；目录原子安装沿用单一实现；helper格式按Builder收紧；报告Fraction明确序列化 | 已复核；未增加备用评分或替代模拟器 |
| 固定来源、模型和同预算的独立对比 | 各版本manifest与check绑定、独立源码commit；两组相同上下文/模型/时间 | 已开展；改版和重复均追加，不覆盖旧尝试 |
| A5质量与交付稳定性 | 最终a5_effect_scope 3快照×2；A5_QUALITY_REVIEW.md；a5_effect_scope_contract_audit.json | 6份已复核；承认合理决策波动和有限样本边界 |
| A4质量/任务性能 | 全部生产构建通过；results/behavior_completion_audit.json核对真实执行 | 9组312次执行全量核验，任务12回退 |
| 实际token下降及性能优化分析 | COMPARISON_PROGRESS.md；paired_comparison.json；task15 A4中间版用量增加如实保留 | 见 FINAL_REPORT.md，A4耗时未下降 |
| 同口径、失败/恢复/压缩不遗漏 | 41阶段账本；42个terminal聚合与native对照；workload.py与优化前哈希一致 | 486条响应核验完成 |
| A1–A3效果对照、ASPIRE目标解释 | 本阶段固定快照对比已完成，但不能以A4/A5外推整任务倍率 | 最终报告已注明阶段收益与整任务目标的适用边界 |
| 记录位于My_Project，文件<100MB | collect_results.py按执行拆分证据；results/archive_size_audit.json | 已重扫 |
| 完整交付及完成声明 | 代码、manifest、回归、语义审查、用量和行为证据 | 已归档，结论限于开发集 |

可信失败均按失败保留，报告导出错误复用冻结 matrix/wave 恢复。
