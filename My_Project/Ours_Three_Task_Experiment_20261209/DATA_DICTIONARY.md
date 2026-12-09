# 数据口径、字段与复算

## 实验标识

| 标识 | 含义 |
| --- | --- |
| `ours_20261208_latest` | 本轮，12/08 19:46:39 至 12/09 02:24:47，北京时间；按完成日期命名归档 |
| `ours_20261208_early` | 上一个 12/08 归档中的实验，非本轮 |
| `ours_20261207` | 历史 12/07 Ours 完成运行 |
| `ours_20261202` | 历史 12/02 Ours 完成运行 |
| `aspire` / `ASPIRE_evolution` | 历史 ASPIRE 成功率 / Evo token 视图 |

历史原始 JSON 是原文快照，其中的 `current`、`previous`、`older`、`ours_20261208` 保留原有含义。仅在原 12/08 归档中，current=12/08 早先，previous=12/07，older=12/02。本归档新生成 CSV 均使用上表明确标识。`analysis/token_comparison.json` 使用简写 `12-08_latest` 等，含义相同。

## 结果文件

### `results/current_trials.csv`

672 行，每行一次已完成的真实执行，不是每条 trace 或每次程序在 wave 中出现。含 528 development、72 validation、72 heldout。8 次迁移取消项不在此表，原 key 的完成重试在表中。

| 字段 | 含义 |
| --- | --- |
| `task`, `phase`, `seed` | 任务、development / validation / heldout、seed |
| `program` | 实际执行的冻结程序标识，沿用原实验 ID |
| `execution_id`, `execution_key`, `attempt_sequence` | 原执行与重试标识，用来核对去重和复用 |
| `terminal_label`, `trusted_terminal` | 正式 S / F 终态及回执可信标志 |
| `success` | 官方任务完成结果，对应原 `task_completed` |
| `execution_success` | 执行框架是否正常结束，不代表任务成功 |
| `progress` | 本次记录的进展量，不代替官方成功率 |
| `execution_wall_seconds` | 原始执行 wall time，可包含收尾与证据采集 |
| `worker_gpu_id` | 该执行 worker 的 GPU |
| `started_at`, `finished_at` | Unix 秒时间戳，显示为北京时间时加 UTC+8 |
| `source_manifest_sha256` | 原实验已有源码身份字段，仅复制，不新增校验机制 |
| `source_native_response`, `source_summary` | 原机器上的完整回执与摘要路径，用于追溯；不要求离线机器存在 |

`results/summary.json` 是本轮原始总汇总。`results/tasks/<task>/final/` 保存原 report、selection 和 validation / heldout summary；这些文件包含原绝对路径和原字段。

### 外轮与选择

- `current_rounds.csv`：11 行，含新程序数量、wave 行数、真正 fresh 执行数、最佳程序和正式工具问题数。三任务 baseline 共 36 次没有单独外轮行；`36 + sum(fresh_physical_trials) = 528`。
- `current_program_scores.csv`：每外轮每程序一行。`trials_in_wave` 含复用旧执行，不能跨轮相加当作执行总量；`fresh_trials_in_wave=0` 表示当轮没有重新执行该程序。
- `current_validation_selection.csv`：6 行，三任务的 Fix 与 Evo 各一行，含 validation 成功数和 selected 标志。按成功率选择、打平优先 Evo。
- `success_rate_comparison.csv`：5 组实验 × 3 任务，共 15 行，全部来自逐 seed 表。
- `heldout_per_seed_all_methods.csv`：360 行，5 组实验 × 3 任务 × 24 seed，布尔列 `success`，程序列 `program`。各组 seed 均为 25–48。

成功率表保留各版本原评测结果，未统一重跑历史任务。门、抽屉标准和可比性限制见[结果分析](RESULTS_AND_ANALYSIS.md)。

## Token 文件

`tokens/ours_agent_stages.csv` 共 322 行：本轮 37、12/08 早先 81、12/07 76、12/02 128。列 `version, task, outer, role, stage, problem, inner` 标明阶段；problem / inner 不适用时留空。`usage_incomplete=True` 表示该阶段已有 token 只能当作下界。

| 数量字段 | 口径 |
| --- | --- |
| `input_tokens`, `output_tokens`, `total_tokens` | 原生 response 汇总，total=input+output |
| `responses` | 去重后的原生 response 数，不等于任务执行数或 agent 阶段数 |
| `cache_hit_input_tokens`, `cache_miss_input_tokens` | 输入命中与未命中，二者之和为 input |
| `reasoning_output_tokens`, `other_output_tokens` | 输出子项，二者之和为 output，reasoning 不再次加进 total |
| `stages`, `incomplete_stages`, `usage_is_lower_bound` | 各层汇总所含阶段数、不完整阶段数和下界标志 |

角色：A12=分析与工具问题定义；A3=工具搜索内循环；A4=完整程序生成；A5=工具池维护。A3 缺行代表没发生该阶段，不代表缺失 usage。抽屉本轮无 A3，token 为 0。

`ours_task_totals.csv`、`ours_role_totals.csv`、`ours_outer_rounds.csv`、`ours_version_totals.csv` 均从阶段表求和。`native_usage_latest.json` 是本轮最终原生 usage 总账；`history/` 是三版历史总账。仅 12/08 早先有 4 个 usage 不完整阶段，不能把其已知总量视为完整值。本轮 37 个 job 全部 reported；`unpriced_responses` 仅指缺少价格映射，不表示 token 缺失。

`aspire_agent_stages.csv` 共 42 行，含历史 Fix 与 Evo。主对比只取 `phase=evo`，包括 actor 和可归属 coordinator；ASPIRE 角色与 Ours 不做一一对应。`aspire_task_totals.csv` 另列 fix、evo actor、evo coordinator、evo total 和 full total。

`task_comparison.csv` 为三任务跨版本对比。历史共享 Fix 的 130,161,143 token 排除在主表 Ours / ASPIRE Evo 之外；`latest_plus_shared_fix` 和 `aspire_fix_plus_evo` 是另一种全链路核算视图。

Excel 的 10 个工作表来自上述 CSV 和结果表，保存静态数值，无外部链接或公式依赖。`scope.csv` 说明统计边界。

## 策略、判据与诊断证据

- `programs/inventory.json` 提供当前归档有效路径和是否选中 heldout。`historical_inventory_20261208.json` 是上一归档索引原文，其路径属于旧归档；新索引的 `history` 已将这些路径改为本目录有效位置。
- `programs/common_fix/` 为三个任务原始 Fix 业务源码，与旧归档对应文件逐字节一致。
- `programs/latest_best_evolution/<task>/package/` 保留最佳进化程序完整 Python / JSON 代码包；业务逻辑在 `policy.py`，不要只看 `code.py` 包装器。
- `programs/latest_candidates/` 保留 41 个新程序的 `policy.py`、helpers、生成工具 / preparer 与 `identity.json`。为减少重复，不复制每个候选的公共 runtime 和包装器；完整最佳包另存。这里不是独立可运行发行包。
- `programs/history/` 保存上个归档已有历史策略和依赖，用于对照；`selected=False` 的候选不能视为产生历史 heldout 成绩的策略。
- `contracts/task_12/`、`contracts/task_15/` 保存第一外轮冻结 target / critic / preparer / fixture、问题状态和 A3 sealed submission。历史错误原样保留。
- `contracts/prompts/`、`contracts/runtime_and_scoring/` 是实验代码版本对应的提示词、材料挂载、坐标和评测实现快照。评测源码属于事后审阅材料，不表示 agent 当时获得私有评测信息。
- `analysis/actual_agent_inputs/` 保存两个低成功任务 outer_05 的 A12 / A4 `task_packet.json`、`stage_context.json`、`brief.md` 原文，用于核对证据、可读源码和输入顺序。内部外部路径无需在离线机器上解析。
- `analysis/quaternion_metric_audit.csv` 有 227 个真实保存候选的独立旋转复算；它没有执行策略或重跑物理任务。
- `analysis/execution_measurements.json` / `execution_aggregates.json` 为特定比较 cohort 的 96 次执行及聚合，**不是**本轮 672 次执行的全量。
- `analysis/generated_tool_development_usage.json` 为本轮门和杯子共 480 次 development；`analysis_sample_measurements.json` 是二者 10 个 A12 阶段的诊断样本统计。
- `analysis/door_episode_diagnostics.json` 为本轮和 12/02 门 heldout 各 24 个 episode 摘录；内部估计角不是官方真实角。

## 资源与完成证据

`evidence/final_audit.json` 为最终状态。`gpu_samples.jsonl` 为 787 条监控采样；迁移、双卡 worker 分配、8 次取消后的同 key 重试分别单列。原始资源事件中的 `not_applied` 是准备阶段状态，双卡最终实际生效。部分较慢执行的 finalization 包含证据序列化，不能把整个 wall time 当作动作或模型计算时间。

真实外轮从未同时声明多个工具问题。`problem_parallelism_cpu.json` 是真实控制器与离线 worker 的双问题并行 fixture，输入是合成标量；不能描述成真实任务上已观测双问题并行。

## 离线复算与导出脚本

```bash
python Ours_Three_Task_Experiment_20261209/tools/recompute_tables.py
```

该脚本仅读取归档内 CSV / JSON，通过 Python 标准库重算成功率、token 和正式执行数，核对本轮最终汇总；不写文件，不加载冻结策略，不调用服务或运行仿真。

`tools/export_archive_from_original_runs.py` 与 `tools/extract_diagnosis_from_original_runs.py` 是材料提取源程序，含原机器绝对路径；后者还依赖原项目和科学计算环境。它们用于记录提取方法，不是离线复算入口。

`SOURCES.json` 记录来源和派生关系，`FILES.csv` 仅记录字节大小，没有新增哈希流程。媒体、点云附件、权重、完整缓存、原模型对话和完整环境均未复制。所有单文件严格小于 100,000,000 字节。
