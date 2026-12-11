# 阶段稳定性与 Token 预算准备

本次只修改代码、文档并做离线 CPU 验证，**模型实验 0、机器人实验 0**。目录沿用原方案日期，实际整理于 2026-12-12。当前默认继续128K上下文；64K/32K只是后续成对对照配置，不是已验证结果。

代码聚焦三项：A2技术返修保留有效自测容差；critic共享必要测量并用双必要结果教学例验证最终score；A3提示增加返回/解包、缺值分支和必需输出的静态核对。保留既有三指南、六文件、正式case/阈值、Host READY、两次同会话修复和真实effect证据边界，不恢复P2/W2整体流程。

完整任务token目标为ASPIRE的2–3倍，同时报告演化口径。预算工具包含A1–A5、实际问题/内轮工作量和配置上限，计入失败/修复/压缩，不把A3三个候选算成三次阶段。当前只有历史E0的A2/A3局部计量，新代码未测、其他角色缺测且历史必要功能检查有失败，因此没有“已达标可直接完整测试”的结论。

| 文件 | 用途 |
|---|---|
| `../Ours_Stage_Stability_Token_Budget_Plan_20261212.md` | 当前范围、核心机制、达标条件、后续顺序 |
| `BUDGET.md` | ASPIRE参考、完整/Evo两种口径、单阶段预算 |
| `budget_config.json` | 可审阅预算份额、调用数情景和版本声明 |
| `historical_observations.json` | 已有E0的完整阶段用量与质量限制 |
| `aspire_native_turn_ledger.json` | 既有ASPIRE数值计量归属，不含私有正文 |
| `budget_report.json` | 离线核对和投影，缺测/不兼容不判合格 |
| `CONTEXT.md`、`context_matrix.json` | 128K/64K/32K容量与压缩阈值单因素设计 |
| `context_readiness.json` | 当前源码真实Stages.run零模型装配、材料身份、估算限制 |
| `validation/` | CPU回归、组装、最终范围/文件大小审核 |

当前全部准备工作只读取已有公开输入、公开动作和数值usage。完整初始材料包括system、workspace说明、brief和工具schema；没有匹配DeepSeek的本地tokenizer时保留估算未知边界，不能把字节代理当真实token或宣布32K不可容纳。

最终全套 CPU 检查 **102 项通过（20.867 秒）**；完整上下文实际装配 27 次、展开 54 行，跨容量材料一致。预算参考核对覆盖 42 个 ASPIRE 控制 turn、4,022 条 usage 响应；12 个预算情景/口径组合均未获得完整测试资格。

具体检查数量、命令及限制见`validation/summary.json`，源码内容身份见`validation/source_manifest.json`，归档大小与哈希见`validation/file_size_audit.json`。所有记录位于项目目录，单文件小于100 MB；历史实验、冻结worktree和原方案快照未改写。
