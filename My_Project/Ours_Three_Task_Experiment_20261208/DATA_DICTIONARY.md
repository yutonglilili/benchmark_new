# 数据说明

## 版本与来源

| 标识 | 含义 |
| --- | --- |
| `current` / `ours_20261208` | 12/08 已完成 v9 API 实验，启动 6 workers，随后以 4 workers 恢复 |
| `previous` / `ours_20261207` | 12/07 已完成 clean restart02 实验 |
| `older` / `ours_20261202` | 12/02 已完成 0724 实验 |
| `aspire` | 历史 ASPIRE 整批实验中 task_15、task_12、task_11 的完成结果 |

准确原路径与复制文件映射见 [SOURCES.json](SOURCES.json)。CSV 使用 UTF-8；部分含 BOM，Python 读取时使用 `encoding='utf-8-sig'`。

## 结果文件

| 文件 | 行数 / 用途 |
| --- | --- |
| [success_rate_comparison.csv](results/success_rate_comparison.csv) | 12 行，4 方法 × 3 任务；`successes / trials` 为任务成功率 |
| [heldout_per_seed_all_methods.csv](results/heldout_per_seed_all_methods.csv) | 288 行，方法、任务、seed、成功标志、选中程序；各组 seed 25–48 |
| [current_trials.csv](results/current_trials.csv) | 792 行；648 development、72 validation、72 heldout |
| [current_rounds.csv](results/current_rounds.csv) | 15 行，3 任务 × 5 外轮；best development 分母为 12 |
| [current_program_scores.csv](results/current_program_scores.csv) | 每外轮候选及保留参考策略的开发成绩；跨轮可重复出现同一策略 |
| [current_validation_selection.csv](results/current_validation_selection.csv) | 6 行，3 任务 × 初始/最终进化策略；各验证 12 个 seed |
| `results/current/task_*/` | 从原实验复制的 validation / heldout summary、selection、task report |

`current_trials.csv` 字段含义：

| 字段 | 含义 |
| --- | --- |
| `task`, `phase`, `program`, `seed` | 执行所属任务、阶段、冻结策略标识和环境 seed |
| `task_success` | 正式任务评分是否成功；成功率用此字段 |
| `execution_success` | 策略执行是否正常结束；正常执行可以任务失败 |
| `sandbox_rc` | 原执行沙箱返回码 |
| `policy_timeout_300s` | 原 summary 显示达到 300 秒策略上限；本次共 93 条 |
| `execution_wall_seconds` | 该次执行记录中的墙钟耗时 |
| `worker_gpu` | 该次 worker 使用的 GPU |
| `receipt_complete`, `process_tree_stopped`, `evidence_complete` | 完成回执、进程停止和证据完整状态；不表示任务成功 |

`new_programs` 指该外轮新部署的完整策略；各任务还各有一个初始策略，所以 development 分别有 19、17、18 个策略各跑 12 次，总计 648 次。不要将跨轮重复参考成绩重复算作新的执行。

## Token 文件

| 文件 | 用途 |
| --- | --- |
| [ours_agent_stages.csv](tokens/ours_agent_stages.csv) | 285 行：本次 81、上次 76、12/02 为 128；每个 agent 阶段的原生 usage |
| [ours_outer_rounds.csv](tokens/ours_outer_rounds.csv) | 各外轮、角色的汇总 |
| [ours_role_totals.csv](tokens/ours_role_totals.csv) | 各版本、任务、角色汇总 |
| [role_comparison.csv](tokens/role_comparison.csv) | 三版 Ours 逐角色对比 |
| [ours_task_totals.csv](tokens/ours_task_totals.csv) | 三版 Ours 逐任务汇总 |
| [task_comparison.csv](tokens/task_comparison.csv) | Ours 与 ASPIRE Evo / Fix 的任务口径对照 |
| [aspire_agent_stages.csv](tokens/aspire_agent_stages.csv) | 42 行，包含三任务 Fix 和 Evo、coordinator 及收尾阶段 |
| [comparison.json](tokens/comparison.json) | 汇总、缺失阶段、来源和对账结果 |
| `native_usage_{current,previous,older}.json` | 原生 usage 提取摘要，不含原始模型对话 |
| [三任务Token对比_20261208.xlsx](tokens/三任务Token对比_20261208.xlsx) | 9 个工作表，便于直接查阅 |

`input_tokens` 包含 `cache_hit_input_tokens` 与 `cache_miss_input_tokens`；`output_tokens` 包含 `reasoning_output_tokens` 与其他输出；`total_tokens = input_tokens + output_tokens`。`responses` 为已计量的原生响应数。`usage_incomplete=True` 表示该阶段或汇总只有已知下界。

本次缺失项不能按零消耗处理。ASPIRE 主对比使用 Evo，Fix 单列；跨方法角色没有一一对应关系，范围见 [scope.csv](tokens/scope.csv)。

## 分析与证据

| 文件 | 用途与边界 |
| --- | --- |
| [problems.csv](analysis/problems.csv) | 31 个局部问题的目标、内轮状态和摘要；READY 属于局部状态 |
| [drawer_pinch_guard.csv](analysis/drawer_pinch_guard.csv) | 24 组已记录候选的消费者几何 guard 审计，不是新物理实验 |
| [drawer_trials.csv](analysis/drawer_trials.csv) | 本次与 12/02 各 24 个抽屉 heldout 的动作/失败统计 |
| [cup_evolution_grasp_calls.csv](analysis/cup_evolution_grasp_calls.csv) | 本次未选中抓杯进化策略的 58 次调用，27 development + 31 validation；位置、姿态及 API 结果 |
| [cup_evolution_grasp_summary.json](analysis/cup_evolution_grasp_summary.json) | 同一批抓取调用的汇总；调用数不是 trial 数 |
| [findings.json](analysis/findings.json)、[evidence.json](analysis/evidence.json) | 已确认事实、尚不能确认的因果关系及后续建议 |
| [completion_audit.json](evidence/completion_audit.json) | 最终完成状态；完整回执与 93 次策略超时分别记录 |
| [rounds_and_parallelism_audit.json](evidence/rounds_and_parallelism_audit.json) | 外轮、内轮上限与同轮多问题实际时间重叠 |
| `parallel_execution_evidence*.json` | 6 workers / 4 workers 阶段的并发证据 |
| [worker_reduction.json](evidence/worker_reduction.json) | 降并发、停止及恢复命令、当时资源诊断；不是最终状态文件 |
| [gpu_samples.jsonl](evidence/gpu_samples.jsonl) | 实验监控采样；允许包含同机其他用户的 GPU 进程信息 |
| [task11_development_timeouts.csv](evidence/task11_development_timeouts.csv) | 93 条抽屉 development 超时记录 |
| [task11_timeout_summary_excerpts.json](evidence/task11_timeout_summary_excerpts.json) | 对应原 summary 的终止文本摘录 |

`programs/inventory.json` 的 `selected=true` 表示该版本最终选中进入 heldout。本次 task_15 的 `ours_20261208/task_15/policy.py` 是未选中的进化候选；真正选中的是 `common_fix/task_15.py`。12/07 task_12、task_11 和 ASPIRE task_12 的选中策略也指向公共 Fix。相关生成工具、preparer 和注册表用于理解消费者链路，未包含完整运行依赖。

`contracts/task_11_success_definition.py` 是任务评分定义的事后快照，用来解释差距；不是本次 agent 的训练材料。`method/` 记录设计和实验前实现检查，不能代替本次真实实验结果。

## 脚本

[recompute_tables.py](tools/recompute_tables.py) 是可直接使用的离线入口，仅用本目录 CSV 和 Python 标准库，输出四方法成功率、三版 Ours token、ASPIRE Evo token 和本次执行计数，不写文件。

`extract_tokens_from_original_runs.py` 与 `extract_diagnosis_from_original_runs.py` 保留原提取脚本源文，用于审阅统计方法。原脚本依赖原机器的绝对路径、项目模块或同目录中间文件，**不是本归档的独立运行入口**；本目录也不包含供几何重算使用的完整点云附件。它们无需在 GitHub 阅读者的机器上执行。

本目录的大小清单见 [FILES.csv](FILES.csv)，单位为字节；不生成额外哈希或打包完整实验目录。
