# A1–A5 阶段与上下文实验（2026-12-12）

本轮实验已完成，先读FINAL_RESULTS.md。24条模型阶段计量、22条完整；另2条小上下文探索停止。没有启动机器人完整测试。

64K未降耗，32K反复压缩且未完成；继续保留128K。S5 A2两次平均降耗33.84%，但3.398M/9.999M波动明显，第二次23/24独立检查通过。A3一次内轮READY，选中候选通过现有探针；另一个候选的单位和缺失原因错误已在新副本修复。A5主要统计和引用通过复核。

S6等价费用估计：历史阶段次数下2.642倍ASPIRE，配置跑满约5.629倍。质量、峰值和重复不足，尚不能判为稳定达标。最后提示修订与CPU修复不能冒充新的成功模型重复。

| 内容 | 位置 |
|---|---|
| 完整结论与费用解释 | FINAL_RESULTS.md、conclusion.json |
| 上下文对照 | CONTEXT_RESULTS.md、context_comparison.csv |
| 可复用工作、开销定位 | WORKLOAD_FINDINGS.md、cost_breakdown.json、public_protocol_calls.json |
| 实验设计、冻结版本与输入SHA | PLAN.md、manifest.json、checks/ |
| 所有阶段计量与状态 | usage_summary.json、runs.csv、status.json |
| 正式交付与Host评价 | deliveries/、results/、formal_evaluation/、self_test_receipts/ |
| 独立事实/几何检查 | independent_checks/ |
| 不改写历史的修复及CPU复验 | code_repairs/、code_changes/、validation/ |
| 逐版本和S6角色等价预算 | budget/ |
| 严格每文件小于100MB的审计 | file_audit.json |

普通目录路径：

```text
/home/lyt/benchmark_new/My_Project/Ours_Stage_Independent_Experiment_20261212/
```

归档不含模型私有推理。原始执行保留在独立outputs目录；冻结结果不改写。具体覆盖与未验证范围写在每份review中。
