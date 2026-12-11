# 测试记录入口

本文件夹位于：

```text
/home/lyt/benchmark_new/My_Project/Ours_A2_Lightweight_Experiment_20261211/
```

| 内容 | 本目录内路径 |
|---|---|
| 完成状态与结论 | README.md、screen_status.json、confirmation_status.json、chain_status.json |
| 逐臂对比与限制 | comparison.md、quality_review.json |
| 原始执行方案快照与身份 | plan_snapshot.md、plan_identity.json |
| 冻结代码、配置与调度 | manifest.json、manifests/、code_changes/、production_source.json |
| 输入内容 SHA 清单 | source_inputs.json、source_inputs.json.gz |
| CPU 与实际生产装配日志 | validation/ |
| 每阶段 token、压缩、耗时 | runs.csv、summary.json |
| 每个响应的数值计量及公开动作元数据 | analysis/ |
| 实际模型配置摘要 | config_summaries/ |
| 实际签发提示/首屏/packet，冻结代码重建的工具schema | issuance/、issuance_index.json |
| 生成并接受的源码与科学文件 | accepted/ |
| 原始准备结果（inputs/context、排除与绑定） | preparations/，complete.json.gz 可用 gzip 解压 |
| 接受、配置、预算和结果凭据 | receipts/、receipt_index.json |
| 独立反例、检查脚本和结果 | independent_checks/ |
| 新A2→A3逐内轮收据、全部正式分数与候选 | chains/、chain_index.json、formal_scores.csv |
| 联调候选的独立功能检查汇总 | candidate_quality_review.json |
| 初筛选择、联调边界与默认采用结论 | screen_decision.json、chain_decision.json、production_decision.json |
| 零模型绑定检查 | checks/ |
| 最终归档大小、完整性与冻结代码审核 | validation/final_archive_audit.json |

五次独立A2、两条联调与独立检查已完成。每个文件不超过 100 MB。
第13节上下文压缩/容量实验尚未完成；此前将其归因于跨任务扩展门槛的解释已在README.md、comparison.md和production_decision.json中更正。
完整执行目录另为 /data-training/lyt/outputs/ours_a2_lightweight_20261211；本归档保存可审阅的公开记录与数值计量，不复制模型私有思维正文。
