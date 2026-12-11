# 测试记录入口

本目录保存本轮实验报告和可核查记录。建议先读 [实验结论](README.md)，再按下表查看数据与证据。

| 想看什么 | 文件或目录 | 内容 |
|---|---|---|
| 最终结论与测试范围 | [README.md](README.md) | 采用 F 的理由、已完成测试、未开展实验及复现命令 |
| 四个实验版本的对比 | [comparison.md](comparison.md) | token 成本、正式覆盖、独立质量问题及 A2→A3 联调 |
| 每次运行的成本 | [runs.csv](runs.csv)、[summary.json](summary.json) | 6 个模型阶段的 token、缓存、压缩次数、耗时和质量标签 |
| 生成并接受的代码 | [accepted/](accepted/) | 四组 A2 合同、critic、输入准备和自测文件，以及两轮 A3 的 6 个候选源码 |
| 独立质量检查 | [independent_checks/](independent_checks/) | E0–E3 检查脚本、反例输入与实际响应、候选检查、正式覆盖统计 |
| 逐条正式评分 | [formal_measurements.json](chain/E0_task12_repeat1/formal_measurements.json) | 两轮 × 3 个候选 × 48 个 case，共 288 条正式记录 |
| 联调反馈与退出状态 | [chain/E0_task12_repeat1/](chain/E0_task12_repeat1/) | 两轮反馈、候选绑定、收据、READY 结果与 epoch/合同核验 |
| 自动化测试日志 | [validation/](validation/) | 最终默认版本 64 项通过、完整实验版本 72 项通过、生产装配与恢复检查；历史不兼容错误也保留 |
| 实际运行配置与接受记录 | [receipts/](receipts/)、[receipt_index.json](receipt_index.json) | resolved 配置、版本身份、接受结果、预算和退出记录 |
| 模型响应统计明细 | [analysis/](analysis/) | 每次响应的去重 usage、公开动作元数据、阶段成本和原生日志路径 |
| 实验版本与部署配置 | [manifest.json](manifest.json)、[config_summaries/](config_summaries/)、[checks/](checks/) | 冻结提交、运行环境、配置摘要与装配检查 |
| 启动日志 | [screen_launch.log](screen_launch.log)、[baseline_chain_launch.log](baseline_chain_launch.log) | 筛查与基线联调的启动记录 |

完整执行输出另存于 [/data-training/lyt/outputs/ours_integrated_repair_20261211](/data-training/lyt/outputs/ours_integrated_repair_20261211)。本目录归档了便于审阅的记录；大型输入和完整 worker 输出保留在执行目录，原生日志路径见 `analysis/`。

阅读结果时注意：四组 A2 均被流程接受，但均未完整通过独立科学质量检查。E0 联调达到冻结 critic 的 READY，不能据此认定 critic 缺陷已消失或机器人任务成功。
