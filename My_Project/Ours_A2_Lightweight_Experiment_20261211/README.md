# A2 轻量化实验（2026-12-11）

已完成：S/P2/W2 实现与冻结，五次独立A2、两条新A2→A3生产联调、独立科学检查和最终默认CPU回归。五次A2均正式接收；接收不等于必要功能充分。

范围更正：本目录完成的是A2重构首批与联调，第13节上下文压缩/容量实验尚未完成。此前误把跨任务扩展门槛用作不运行上下文实验的理由；P2/W2未取得收益不阻止在固定F+S上做上下文对照。

采用结论：保留S共同正确性修复，P2/W2不进入生产默认，恢复原F作者流程。E0两次总计13,020,689 token，E2两次14,292,729 token，变化+9.77%；仍有首轮必要功能缺陷/输入能力缩减，未满足同质量、持续净下降的采用条件。E2复测的12项独立几何检查通过；全部结果与限制见comparison.md。

最终默认70项CPU回归通过。两条联调各生成3候选、评估48例，共288条正式逐case结果；E0因证据不足停止（其中1候选执行错误），E2首内轮正式READY。候选独立合成边界检查为E0 8/12、E2 12/12；不代表真实机器人任务成功。

记录实际位置：

```text
/home/lyt/benchmark_new/My_Project/Ours_A2_Lightweight_Experiment_20261211/
```

先看INDEX.md和comparison.md；逐次数据在runs.csv、summary.json；源码在accepted/和chains/；独立反例在independent_checks/；CPU与启动日志在validation/。manifest.json保存实际源、模型、CLI、工作区及调度，manifests/保存不可变版本。source_inputs.json.gz保存708928项内容SHA，单个归档文件不超过100 MB。

冻结E0：4218ecbf243fde7f14acc463408bf7b083bdc44c；E1：b5141175112c7ef1848ea6acdc63770a9b4f07b8；E2：62870842d262e2f8a6c9a199f0a450f0b5b4f27d。code_changes/保留三臂补丁、扩展测试和最终默认差异，未推送远端。

完整执行目录另在/data-training/lyt/outputs/ours_a2_lightweight_20261211。本归档保存公开动作及数值计量，不复制模型私有思维正文。跨任务、材料、压缩、容量和完整机器人实验均未运行；上下文实验缺测原因和下一步对照见comparison.md。
