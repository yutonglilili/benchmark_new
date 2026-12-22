# 结果与计量

[正式版说明](README.md) · [运行与排障](operations.md) · [跨方法评测流程](../benchmark/BENCHMARK_WORKFLOW.md)

## 选版与成功率

| 分区 | 当前标准任务表 | 用途和决胜规则 |
|---|---|---|
| development | 1–12 | 每个程序覆盖同一批 seed。[开发选优](../../policies/ours/tool_pool/records.py)先比任务成功率，再比平均官方进度。本轮合法交付之间同分取靠前的提交，本轮最佳与历史演化最佳同分取本轮。初始 Fix 用作基线，不自动作为历史演化最佳 |
| validation | 13–24 | [共享选版规则](../../robolab/benchmark/evaluation_selection.py)先比较冻结 Fix 与演化最佳的完整任务成功率，再比较全部验证 seed 的平均进度。两者均相同则取演化版。没有演化程序时只评初始版。|
| held-out | 25–48 | [共享评测器](../../robolab/benchmark/evaluation_selection.py)只执行验证赢家。验证不完整时不能选版，未选策略的留出结果保持未知 |

每任务最终成功率取 `final/report.json` 的 `evaluation.selected_result.success_count / trial_count`。核对 `trials` 的 seed 集合和每条 `task_completed`，另列缺失和执行异常。`execution_success` 只说明执行状态。按任务求和时使用成功次数之和除以试验次数之和。诊断回放、重试和候选开发成绩不能扩充最终分母。跨版本比较要保留原判据，注明种子范围、开发工作量和程序差异。

<a id="token-cost"></a>

## Token 与费用

计量单位为原生响应。依次核对实验、任务、逻辑阶段、调用与原生响应身份。使用 Codex 的逐响应 `token_usage_record.payload.usage`，在同一提供方和实验账本内按 response_id 去重。标识冲突、无法归属的用量和缺收据分别列出。只有汇总值时标明覆盖范围，不把同一次的原生子响应、turn 汇总和阶段终态相加。

```text
已知总 token = input_tokens + output_tokens
未命中输入 = input_tokens - cached_input_tokens
其他输出 = output_tokens - reasoning_output_tokens
```

- 缓存命中包含在输入中，推理包含在输出中。缺缓存或推理拆分时保留已知总量。缺失的输入或输出保持未知，报告已知下界及缺失记录数。
- 失败、拒收、重连、修正、恢复和压缩产生的响应一并统计。重用旧回执不产生新用量。同一 A3 提交三个候选只按实际调用计费。
- 进化比较用 Ours 全部 A1–A5 对 ASPIRE Evo actor 加可归属该任务的 coordinator。仅包含 actor 的历史表单独标注。全流程归属成本在双方各加一次共享 Fix 的 actor 和 coordinator。共享 Fix 没有在 Ours 重新生成，跨实验合并实际支出时只算一次。
- 模型用量与感知服务、监控会话分列。阶段时间、并行执行时间之和和实际墙钟时间单独报告。预算投影不能代替实测账单。
- 费用按模型、账户、有效日期、币种和价目来源匹配。命中输入、未命中输入、全部输出分别乘对应每百万单价再除以一百万。只汇总同币种，未定价记录单列，实付金额以账户账单为准。

在含 `runtime-storage/codex` 的实验根目录上运行[用量复算](../../scripts/reporting/codex_cost.py)。恢复任务若有其他模型目录，还须核对阶段引用的外部响应，避免漏算或重复归属。

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B scripts/reporting/codex_cost.py "$RUN"
```

有适用价目时追加 `--tariffs FILE`，按脚本的 `price_table` 格式提供费率和带时区的生效区间。阶段预算分析见 [token_budget.py](../../scripts/ours/experiments/token_budget.py)。
