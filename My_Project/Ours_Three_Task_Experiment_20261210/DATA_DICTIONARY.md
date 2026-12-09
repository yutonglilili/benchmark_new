# 数据口径与离线复算

## 标识与运行

`ours_20261209_optimized` 为本轮，12/09 17:19:54 至 12/10 01:30:59（北京时间），代码 8434fd0a。`ours_20261208_latest` 为上一文件夹中的本轮；其他历史标识保持原意。原始 JSON 里的绝对路径用于原机器溯源，归档表格和复算不依赖这些路径。

## 结果表

- `results/current_trials.csv`：804 行，660 development、72 validation、72 heldout，每行一条完成的实际执行。`success` 对应 task_completed；`execution_success` 对应 sandbox 执行状态，和任务成功分开。`execution_id` 唯一；`terminal_label` 为 S/F；`trusted_terminal` 表示可信终态。`progress` 不是替代成功指标。
- `results/current_rounds.csv`：15 行。`problem_count` 为本外轮新工具问题数，`inner_rounds` 为各问题实际内轮之和，`generated_tool_versions` 是 A3 回执中去重的新版本数；`A4_candidate_tools` 是交给 A4 的候选数；A5 add/remove/replacement 沿用维护回执。`recorded_total_tokens` 是该轮所有 Agent 阶段用量之和。
- `new_program_count` 合计 52，指完整新任务程序；与 tool 候选数不同。baseline 有 3×12=36 条，`36 + sum(fresh_physical_trials)=660`。wave 行数包含缓存复用，不能跨轮直接求和当真实执行次数。
- `results/current_program_scores.csv`：每外轮每程序的开发集分数，含 incumbent 和 fresh 标志；`best_after` 是进化策略选择，不表示最终验证选择。
- `results/current_validation_selection.csv`：6 行，每任务 Fix/Best 各 12 条，selected 指最终留出程序。
- `results/generated_tool_versions.csv`：45 行，每行一个 A3 正式候选版本，记录任务/外轮/问题/内轮及原 receipt。此表不统计草稿编辑次数、公共工具或 A5 后续维护版本。
- `results/heldout_per_seed_all_methods.csv`：432 行，6 组实验×3任务×24 seed。`success_rate_comparison.csv` 由它汇总，历史保留各自原结果，没有重跑。
- `results/tasks/`：原始 freeze、manifest、selection、最终 report 和 validation/heldout summary。`results/summary.json` 为本轮完成验收总表。

## Token

`tokens/ours_agent_stages.csv` 共 382 行：历史 322，本轮 60。本轮 A12=15、A3=15、A4=15、A5=15。A12 是分析与问题定义，A3 是工具内循环，A4 是完整程序生成，A5 是工具维护。

`total_tokens=input_tokens+output_tokens`；缓存命中与未命中之和为 input；reasoning_output 与 other_output 之和为 output。不能再次把缓存或 reasoning 加入 total。response 数指唯一原生 provider response，不等于 Agent 阶段数或真实执行数。

`usage_incomplete=True` 表示该阶段回执不完整，现有用量是下界；汇总表的 `incomplete_stages`、`usage_is_lower_bound` 沿用该标志。本轮仅 task_11 outer_03/problems/p01/inner_01 不完整；历史 12/08 早先另有四项。未发生 A3 的外轮不属于缺失记录。

`ours_task_totals`、`ours_role_totals`、`ours_outer_rounds`、`ours_version_totals` 都由阶段表求和。原生总账在 `native_usage_latest.json`，其中 jobs/stages 可定位 partial 来源，duplicates_ignored=0，未隔离 response ID。`unpriced_responses` 表示未提供价格表，不等于缺失 token。

主比较 Ours 不含历史 Fix 生成费用，ASPIRE Evo 包括 actor 与可归属 coordinator。`task_comparison.csv` 单列共享历史 Fix，未把它再次计入本轮。Excel 是 CSV 的数值视图，无外部引用和计算公式。

## 工具与材料

A3 共 45 个候选版本，14 个问题各选 1 个交给 A4。A5 累计加入 14 版并移除 7 版，任务分支最终相对初始 30 项分别净增 4/1/2 项。版本数、功能类别数、当前池规模、实际被 Best 调用的工具数是不同统计。

`analysis/generated_tool_execution_usage.json` 按 task/phase/program 汇总实际调用，只计版本字段为 64 位十六进制 ID 的生成工具，公共 lift2.* 不计入；`returned` 表示函数返回，不能代替语义或任务成功。

`contracts/` 保留全部问题的 target、critic、输入准备器、fixtures、A3 候选源码/卡片/receipt 与 A5 提交；不复制巨大的原执行事实数据。`analysis/actual_agent_inputs/` 仅保留末轮 A12/A4 brief、packet、context 和直接 reference_core，不包含整棵 inputs 材料目录。

`programs/latest_best_evolution/` 是完整 Best 包，`latest_candidates/` 是52个候选的业务 Python 源码，省略生成运行时辅助文件；`common_fix/` 为导入 Fix。历史程序目录用于审阅，路径关系见 inventory 与 SOURCES；不承诺脱离项目独立执行仿真。

`evidence/execution_samples/` 每任务保留一条留出 S 和一条 F，以及已确认错误程序的样本；不是全体失败分布。完整结果以804行执行表为准。资源采样的 GPU 占用含同机其他进程。备用配置未应用，历史事件文件中间状态不代替最终完成状态。

本次没有运行真实的单任务多问题内循环并行案例；已有 CPU 测试验收和并行实现源码保留在 method，不能把 CPU fixture 描述成真实多问题实验。

## 复算与文件大小

在任意目录运行 `python /path/to/archive/tools/recompute_tables.py`，仅需标准库，不写表格、不请求服务、不跑仿真。它核对 seed 覆盖、成功数、执行次数、轮次/tool 数和 token 汇总。`export_archive_from_original_runs.py` 需要原始本机路径，重新导出数据后可保留本目录阅读文档；不是离线复算入口。

`SOURCES.json` 保留复制来源或派生关系；`FILES.csv` 是归档所有其他文件的路径与字节数，不含自身。未新增文件内容哈希。归档不含图片、视频、点云、模型权重、全部执行缓存、原始模型会话和仿真环境；所有单文件严格小于100,000,000字节。
