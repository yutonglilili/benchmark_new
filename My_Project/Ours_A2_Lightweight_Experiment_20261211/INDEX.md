# 测试记录入口

本文件夹位于：

```text
/home/lyt/benchmark_new/My_Project/Ours_A2_Lightweight_Experiment_20261211/
```

| 内容 | 本目录内路径 |
|---|---|
| 进度与结论 | README.md、screen_status.json |
| 逐臂对比与限制 | comparison.md、quality_review.json |
| 冻结代码、配置与调度 | manifest.json、manifests/、code_changes/ |
| 输入内容 SHA 清单 | source_inputs.json、source_inputs.json.gz |
| CPU 与实际生产装配日志 | validation/ |
| 每阶段 token、压缩、耗时 | runs.csv、summary.json |
| 每个响应的数值计量及公开动作元数据 | analysis/ |
| 实际模型配置摘要 | config_summaries/ |
| 生成并接受的源码与科学文件 | accepted/ |
| 原始准备结果（inputs/context、排除与绑定） | preparations/，complete.json.gz 可用 gzip 解压 |
| 接受、配置、预算和结果凭据 | receipts/、receipt_index.json |
| 独立反例、检查脚本和结果 | independent_checks/ |
| 零模型绑定检查 | checks/ |

实验仍在运行，后续记录继续写入本目录。每个文件不超过 100 MB。
完整执行目录另为 /data-training/lyt/outputs/ours_a2_lightweight_20261211；本归档保存可审阅的公开记录与数值计量，不复制模型私有思维正文。
