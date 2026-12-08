# Ours 三任务实验归档（2026-12-08）

本目录整理了本次 Ours 实验的结果、逐 agent 阶段 token、与历史 Ours / ASPIRE 的对比、失败分析和关键代码证据。所有结果来自已完成的实验；整理期间没有调用模型或重新运行仿真任务。

## 从哪里开始

1. [结果与分析](RESULTS_AND_ANALYSIS.md)：成功率、token、主要退化原因、证据边界和下一步建议。
2. [三任务 Token 对比 Excel](tokens/三任务Token对比_20261208.xlsx)：逐任务、逐角色、逐阶段及 ASPIRE 对照。
3. [成功率对比 CSV](results/success_rate_comparison.csv) 和 [四种方法逐 seed 结果](results/heldout_per_seed_all_methods.csv)：汇总表与计数依据。
4. [冻结策略索引](programs/inventory.json)：区分最终选中策略和用于分析的未选中进化候选。
5. [数据说明](DATA_DICTIONARY.md)：字段、统计口径、脚本使用方式及材料范围。

## 结果速览

每项为 heldout 成功次数 / 24；三任务 seed 均为 25–48。

| 版本 | task_15 放杯入已打开橱柜 | task_12 开门 | task_11 开抽屉 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 本次 Ours，12 月 8 日 | 4/24 | 11/24 | 0/24 | 15/72（20.83%） |
| 上次 Ours，12 月 7 日 | 1/24 | 4/24 | 1/24 | 6/72（8.33%） |
| 旧版 Ours，12 月 2 日 | 15/24 | 6/24 | 23/24 | 44/72（61.11%） |
| ASPIRE | 0/24 | 6/24 | 21/24 | 27/72（37.50%） |

本次已知 token 为 **≥263,326,621**。4 个阶段存在 usage 不完整，不能把它当作精确完整总量。成功率差距主要集中在抽屉任务；完整论证见[分析文档](RESULTS_AND_ANALYSIS.md)。

## 目录

| 目录 / 文件 | 内容 |
| --- | --- |
| `results/` | 本次原始汇总、792 条执行记录表、15 个外轮记录、验证选择、四方法逐 seed heldout |
| `tokens/` | CSV、JSON、Excel；三版 Ours 的原生 usage 摘要及 ASPIRE 阶段统计 |
| `analysis/` | 问题清单、抽屉判据审计、抓杯调用明细、机器可读结论；历史诊断单独标注 |
| `programs/` | 公共初始 Fix、本次及历史最终策略、相关生成工具与 preparer、注册表 |
| `contracts/` | 本次关键 target / critic / preparer、agent 提示词、抽屉成功定义 |
| `evidence/` | 完成与并行证据、6→4 workers 记录、GPU 采样、93 次超时摘录、batch 合并结果 |
| `configuration/` | 实际启动和恢复配置、命令元数据 |
| `method/` | 架构设计、实现计划、实现审计及实验前 CPU 检查记录 |
| `tools/` | 离线复算入口与原始分析提取脚本源文 |
| [SOURCES.json](SOURCES.json) | 原实验路径及复制文件的来源映射 |
| [FILES.csv](FILES.csv) | 每个文件的相对路径和字节大小，不含清单自身 |

## 实验设置与归档范围

本次为 `ours-tool-pool-v9-record-audit`，每任务最大 5 外轮、每问题最大 3 内轮，同外轮多问题内循环并行。实际每任务从 6 workers 调整为 4 workers；task_15 使用 GPU 6，task_12 使用 GPU 7 和 4，task_11 使用 GPU 3。原运行目录名称保留了 `w6`，后半程并发以 [4 workers 配置](configuration/benchmark_4workers.yaml) 和[调整记录](evidence/worker_reduction.json)为准。

共保留 792 条执行记录：648 次 development、72 次 validation、72 次 heldout。抽屉 development 中有 93 次策略运行达到 300 秒上限，均计失败。执行回执完整与任务成功是两个字段，不能互相代替；最后 validation 和 heldout 的 144 次执行均正常结束。

归档保留表格、轻量日志、策略源码与关键判据。视频、图片、点云/数组大附件、模型权重、完整执行缓存、模型原始对话和完整仿真环境没有复制。冻结代码用于审阅分析，运行依赖仍在原项目和原实验环境中。

`SOURCES.json` 及原始 JSON 内的绝对路径用于追溯来源；读取本目录表格和文档不依赖这些路径。部分原始元数据中的 `prepared`、`running_4workers` 是当时的历史状态；最终完成状态见 [completion_audit.json](evidence/completion_audit.json)。

## 离线复算

只需 Python 标准库，无 GPU、无需导入项目：

```bash
python Ours_Three_Task_Experiment_20261208/tools/recompute_tables.py
```

脚本从归档逐 seed / 逐阶段 CSV 重算成功率、token 汇总和执行次数，只输出结果，不修改归档。所有单文件均小于 100,000,000 字节；实际文件大小可查 [FILES.csv](FILES.csv)。
