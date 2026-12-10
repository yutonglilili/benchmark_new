# 数据口径与离线复算

## 标识与来源

本轮 `ours_20261210_inner_correctness` 对应 12/10 有效 R2。上一版 `ours_20261209_optimized` 是参考文件夹记录的实验，其余历史标识保留。`SOURCES.json` 列出每份材料的复制来源或派生表；原始 JSON 的绝对路径仅用于本机追溯，离线统计不读取它们。代码是基线 HEAD 加启动工作树补丁，不能只看 HEAD；实现源码、回归测试与 575 项验收日志均在 method。

## 结果与执行

- `results/current_trials.csv`：816 行，每行一条完成的真实执行，execution_id 唯一；development 672、validation 72、heldout 72。success 是 task_completed；execution_success 是执行状态；terminal_label 为可信 S/F。progress 不是成功指标。5 次执行失败均为开发策略时限失败。
- `results/current_rounds.csv`：15 行。A4_submitted_programs 合计 54；new_program_count 合计 53，按程序身份首次出现在提交清单计算。fresh_physical_trials 为这批首次引入程序的实际执行数，合计 636，加 bootstrap 36 等于 672。wave_rows_including_cached 与 wave_fresh_rows 是原 wave 数量，不直接当真实新执行数。
- 抽屉 outer_03 提交 4 个程序但仅新增 3 个。`current_program_scores.csv` 分列 submitted_by_A4 与 first_introduced_this_outer，避免把再次提交旧 incumbent 当新程序。
- `current_validation_selection.csv`：6 行，Fix/Best 各任务各 12 个验证种子；selected 为最终留出选择。
- `generated_tool_versions.csv`：6 行，仅指 A3 回执接受的候选版本，不计草稿编辑、初始工具或 A5 后续版本；A5 本轮加入 2、移除/替换 0。
- `heldout_per_seed_all_methods.csv`：504 行，7 组×3任务×24种子。`success_rate_comparison.csv` 由它汇总；历史结果不重跑、不按当前判据重判。
- `results/tasks/` 保存原始冻结、选择、最终 report 与 validation/heldout summary；`results/summary.json` 是本轮验收总表。

## Token

`tokens/ours_agent_stages.csv` 有 429 行：历史 382、本轮 47。本轮 A12=15、A3=2、A4=15、A5=15；A12 是分析与问题定义的合并阶段，不能拆出并未独立计量的 A1/A2。没有 A3 的外轮不是缺失阶段。

计量按唯一原生 provider response 去重：total=input+output，cache_hit+cache_miss=input，reasoning+other_output=output；不能再次加缓存和推理。本轮 1946 条响应、123,683,504 token，全部阶段完整。历史 partial 标记保留，对应汇总仍为下界。unpriced_responses 表示未提供价格表，不等于缺失 token。

`ours_task_totals`、`ours_role_totals`、`ours_outer_rounds`、`ours_version_totals` 均由阶段表汇总。task_comparison 单列共享历史 Fix，Ours 主比较不再次计入 Fix 生成费；ASPIRE Evo 为 actor 加可归属 coordinator，不能强行映射到 Ours 的四类角色。Excel 只是所含 CSV 的数值视图，无外部公式。

`tokens/interrupted_attempt/` 仅前置中断尝试的已知收据与阶段表，至少 39,716,163 token；有一个无终态 wrapper 的 job。这部分不混入本轮主表或成功率方法，合并已知费用至少 163,399,667。感知服务未知用量和价格未估算。

## 工具、程序与证据

`analysis/selected_program_tool_usage.csv` 按最终选中程序、任务/阶段/seed 记录本轮新增 A3 版本的调用，不把初始池版本或 lift2.* 算进去。returned 仅表示函数正常返回，不等于 output_quality 通过、动作成功或任务成功。findings.json 保存冻结目标局限及最终采用统计；public_context_examples.json 只保留字段名等小体积证据，不复制原点云数据。

`contracts/` 包含两个问题的 target、critic、真实 preparer、自测夹具、A3 源码/卡片/receipt、A5 提交与阶段预算。末轮 A12/A4 的实际输入摘录在 analysis/actual_agent_inputs，不是整棵输入缓存。reader 中展示顺序、独立 prepare→classify 与输出质量回归材料在 method/source 和 implementation_checks。

`programs/latest_best_evolution` 为本轮完整 Best 包，入口 policy.py；initial_fix_packages 为本轮完整 Fix 包，入口 code.py；common_fix 是导入的业务源码。latest_candidates 保存 54 次提交的业务 Python 代码，identity.json 标出首次引入与最终采用；不含重复运行时辅助文件。inventory.json 列出本轮和历史路径，previous_common_fix 保留上一归档原始 Fix 文件，不能将历史 runtime 身份和本轮身份混同。阅读源码和复算不等于能脱离项目启动仿真。

execution_samples 包含每任务留出 S/F 各一例及全部 5 个策略时限失败；它不是全体失败分布。主机/GPU 采样含其他用户和共享服务，不能都归因本实验。interrupted_attempt 仅保留已修正的最终取消诊断，不采用已撤回的初步 bug 判断。

## 复算、体积与范围

在任意目录运行 `python /path/to/archive/tools/recompute_tables.py`，仅需标准库，不写文件、不请求服务、不跑仿真。核对逐次记录、种子、成功数、新增程序与缓存区分、轮次/工具、token 汇总及源码路径。export_archive_from_original_runs.py 是需要原本机运行及参考归档的导出工具，不是可移植统计入口；阅读说明与 FILES/SOURCES 索引可在数据导出后维护。

本次整理没有调用模型、没有重跑仿真或补做消融。归档排除图片、视频、模型权重、完整事实缓存和原生完整会话。FILES.csv 记录所有其他文件的相对路径与实际字节数，不含自身；保留已有身份字段，不额外建立文件哈希清单。所有文件及外部同名 tar.gz 都必须严格小于 100,000,000 字节。
