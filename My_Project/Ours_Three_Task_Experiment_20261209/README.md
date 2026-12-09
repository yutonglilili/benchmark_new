# Ours 三任务实验归档（2026-12-09）

本目录仿照 `Ours_Three_Task_Experiment_20261208` 整理，记录 **12 月 8 日晚启动、12 月 9 日凌晨完成**的最新 Ours 三任务实验。旧归档中的“本次”是 12 月 8 日早先的另一轮实验；本目录用 `ours_20261208_latest` 标识晚间实验，用 `ours_20261208_early` 标识早先实验。

## 阅读入口

1. [结果与分析](RESULTS_AND_ANALYSIS.md)：实验设置、成功率、token 对比、失败依据和后续改进建议。
2. [三任务 Token 对比 Excel](tokens/三任务Token对比_20261209.xlsx)：四版 Ours、ASPIRE、逐 agent、逐外轮和全部阶段明细。
3. [成功率对比](results/success_rate_comparison.csv)与[五组实验逐 seed 结果](results/heldout_per_seed_all_methods.csv)：360 条 heldout 结果。
4. [策略索引](programs/inventory.json)：本轮 Fix、最佳进化策略、最终选择和历史代码位置。
5. [数据说明](DATA_DICTIONARY.md)：表格字段、统计口径、材料范围和离线复算方法。

## 结果速览

每项为 heldout 成功次数 / 24，seed 均为 25–48。历史结果保留各自原评测结果，未使用新标准重跑。

| 版本 | task_15 放杯入已打开橱柜 | task_12 开门 | task_11 开抽屉 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 本轮 Ours，12/08 晚间 | 2/24 | 4/24 | 22/24 | **28/72（38.89%）** |
| Ours，12/08 早先 | 4/24 | 11/24 | 0/24 | 15/72（20.83%） |
| Ours，12/07 | 1/24 | 4/24 | 1/24 | 6/72（8.33%） |
| Ours，12/02 | 15/24 | 6/24 | 23/24 | 44/72（61.11%） |
| ASPIRE | 0/24 | 6/24 | 21/24 | 27/72（37.50%） |

本轮 token 为 **114,643,281**，37 个阶段均有原生 usage 回执。主对比排除历史共享 Fix 的生成费用；ASPIRE Evo 按 actor + 可归属 coordinator 统计，为 111,180,716 token。本轮高出约 3.11%。12/08 早先实验的 4 个阶段 usage 不完整，其总量只能记为 ≥263,326,621。

**task_15 最终选中的是初始 Fix。** 进化候选 development 为 4/12、validation 为 0/12，未进入正式 heldout；2/24 是 Fix 的成绩。

## 实验与资源

运行时间为北京时间 **2026-12-08 19:46:39 至 2026-12-09 02:24:47**，约 6 小时 38 分。代码版本 `cd600aa8edacc9b9fbefde8ef04137974d704743`，协议 `ours-tool-pool-v9-record-audit`。每任务始终为 4 workers，最多 5 外轮、每问题最多 3 内轮。

- task_11 实际 1 外轮，development 达到 12/12 后提前完成；task_12、task_15 各完成 5 外轮。
- 672 次正式执行：development 528、validation 72、heldout 72。全部 `execution_success=True`；这表示执行框架正常结束，与任务是否成功分开统计。
- task_15 从 GPU 6 调整为 6、5；task_12 从 GPU 3 调整为 3、1；task_11 使用 GPU 7。迁移后的双卡任务每卡 2 workers，总数仍为 4。
- 迁移取消了 8 个未完成 attempt，均已按原 execution key 重试并完成。取消项不额外计入成功率，也不混入 672 次正式执行。
- 保存 787 次 GPU / 主机采样。真实任务每外轮最多声明 1 个工具问题，因此本轮没有真实的多问题并行情形；双问题并行由独立 CPU 控制器 fixture 验证。

最终状态以 [final_audit.json](evidence/final_audit.json)为准。[双卡配置](configuration/launch/benchmark_two_gpu_standby.yaml)虽然文件名带 `standby`，后来确实通过正式恢复流程生效，见[迁移记录](evidence/gpu_migration.json)。原始文件中的 `not_applied` 等文字是历史事件状态。

## 目录

| 路径 | 内容 |
| --- | --- |
| `results/` | 本轮汇总、672 次正式执行表、11 外轮汇总、候选评分、验证选择、五组实验 heldout 对比与原始最终报告 |
| `tokens/` | Excel、322 条 Ours 阶段记录、ASPIRE 阶段记录、逐任务 / 角色 / 外轮汇总、原生 usage 摘要 |
| `analysis/` | token 与成功率诊断、抓取调用、旋转判据复算、门执行摘录、缓存证据及末轮实际 agent 输入 |
| `programs/` | 本轮最佳进化策略完整代码包、41 个新程序的业务源码、初始 Fix、历史策略及生成工具 |
| `contracts/` | 冻结 target / critic / preparer、A3 候选、问题状态、提示词、执行坐标和评测源码快照 |
| `evidence/` | 完成与并行证据、迁移和重试记录、资源事件、GPU / 主机采样 |
| `configuration/` | 初始及实际恢复配置、运行与命令元数据 |
| `method/` | 架构、实现计划、审计、三份 12/08 修改规范和已有 CPU 验收记录 |
| `tools/` | 独立离线复算脚本、依赖原运行路径的材料导出及诊断提取脚本 |
| [SOURCES.json](SOURCES.json) | 文件来源和派生关系；保留原始路径用于追溯 |
| [FILES.csv](FILES.csv) | 单文件相对路径与实际字节数，不含清单自身 |

## 使用与材料范围

仅用 Python 标准库即可在其他机器离线复算，无需 GPU、模型服务或原项目：

```bash
python Ours_Three_Task_Experiment_20261209/tools/recompute_tables.py
```

整理期间没有新调用模型或运行真实任务，也没有修改生产代码和历史冻结策略。保留了分析所需表格、源码和轻量日志；视频、图片、点云附件、权重、完整执行缓存、模型原始对话及仿真环境不在归档中。代码快照用于审阅，仍依赖原项目才能运行真实任务。

所有单文件小于 **100,000,000 字节**，包括根目录提供的 `.tar.gz` 压缩包。文件大小见清单；压缩包解压后就是本目录。
