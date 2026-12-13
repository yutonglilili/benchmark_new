# Ours 运行与排障

[返回正式版说明](README.md) · [结果与计量](accounting.md)

## 新实验

在 My_Project 根目录使用 Bash。脚本化阶段要求 `codex_cli`，不能直接将此配置切换到 Harness。先按[项目说明](../../README.md)准备 Isaac 环境、模型凭据、感知服务和已完成的 ASPIRE Fix。将下列路径换成对应机器上的实验根目录。Fix 来源应包含所选任务的冻结结果。输出用新目录，命令中的 GPU 编号仅为配置示例。

```bash
FIX=/data-training/lyt/outputs/shared_fix
RUN=/data-training/lyt/outputs/ours_evolution
ARGS=(--architecture ours --config configs/benchmark/ours_scripted.yaml
      --tasks task_11 task_12 task_15 --gpus 0 1 3 --ours-fix-source "$FIX")
scripts/benchmark.sh plan "${ARGS[@]}"
scripts/benchmark.sh check "${ARGS[@]}"
```

`plan` 展开配置，核对任务、工作流、服务与 GPU 分组。`check` 还检查部署依赖、凭据和服务。二者都不会执行任务，也无法代替实际导入 Fix 和运行策略。准备好后再执行以下命令。

```bash
scripts/benchmark.sh run "${ARGS[@]}" --output "$RUN"
```

| 配置 | 工作流 | 每批任务数 | 用途 |
|---|---|---:|---|
| [ours_scripted.yaml](../../configs/benchmark/ours_scripted.yaml) | scripted_v1 | 3 | 正式版，A1–A5 使用 Host 读写 |
| [ours_default.yaml](../../configs/benchmark/ours_default.yaml) | files | 1 | 省略 `--config` 时的兼容配置 |
| [ours24_single_skill_fix_node4.yaml](../../configs/benchmark/ours24_single_skill_fix_node4.yaml) | files | 1 | 旧 node4 资源配置，端口和保留卡不同 |

- 省略 `--tasks` 会选中配置任务表的全部任务。显式设置 `ours.development_task_order` 时，必须恰好覆盖所选任务各一次。Ours 不接受 `--phases`。
- 每批并行任务从同一工具池快照各自演化。全批完成后合并分支，下一批继承新快照。批宽会影响可见历史和工具，复现实验时一并记录。批内中断会阻止后续批次开始。
- 正式配置给每个任务 4 个 worker，默认三组 GPU 为 0、1、3，保留 2。需要双卡时可改为 `--gpus 0,4 1 3`，第一个任务每卡 2 个 worker。组间不能重叠，卡数要能整除每任务 worker 数。每批要有足够的独立分组。
- 外轮上限为 5，每个问题内轮上限为 3。每个模型阶段有效时间预算为 3000 秒。仿真策略时间由 `runtime.execution_seconds` 单独配置，启动、采证和收尾会影响墙钟时间。
- [Codex 配置](../../configs/models/codex_deepseek.yaml)使用 131072 上下文。压缩阈值为 null 时，客户端按容量的 80% 取整，得到 104857。该阈值与单阶段累计 token 是不同的量。

## 查看与恢复

```bash
scripts/benchmark.sh status --output "$RUN"
# 原控制器已退出且任务未完成时，在同一配置和输出目录续测
scripts/benchmark.sh run "${ARGS[@]}" --output "$RUN" --resume
```

新终端需恢复原 `FIX`、`RUN` 和参数数组。对旧实验使用原配置，保留原任务集合和顺序。控制器会核对运行身份、阶段签发材料及冻结结果。源代码变化只有满足显式兼容条件才能接续。遇到身份冲突时先核对旧版本和配置，避免直接修改哈希、删除失败记录或手填完成状态。

| 需要确认的事实 | 从运行根目录查看 |
|---|---|
| 启动身份、当前配置 | `run.json`、`resolved.json`、`invocations.jsonl`。恢复后跟随 `run.json` 的 `resolved_config` 查看本次配置 |
| 任务是否完成、工具池是否合并 | `ours/state.json`、`ours/library/batches/batch_*/merge.json`，并行批次另有 `conflicts.json` |
| 最终结果 | `ours/benchmark_summary.json`、`ours/tasks/<任务>/final/report.json` |

下表路径相对于 `ours/tasks/<任务>/`。如要定位 task11 第二外轮的第一个问题，用 `outer_02/problems/p01/`。

| 异常或疑问 | 查看位置与处理 |
|---|---|
| 问题未进入 A3 | 对照 `outer_*/analysis_summary.json`、`problem_preparation_summary.json` 及问题目录的 `problem_failure.json`。A2 验收前可在剩余预算内最多修正两次 |
| 高分却未 READY | 对照问题目录中的 `search_exit.json`、`inner_*/receipt.json`、`handoff.json`，检查可评分数、不可评分数、拒绝正确性、硬合同和 seed 覆盖 |
| A4 未生成可用程序 | 查看 `outer_*/invalid_program_set*.json`、`rejected_programs/` 和 `deployment_manifest.json`。初次失败后对可修正交付或满足停止条件的连接失败最多另开两次修正，仍无可用程序会中断 |
| A5 拒收 | 查 `outer_*/maintenance_receipt.json` 和 `maintenance_failed.json`。交付被拒时保留原池，记录 `MAINTENANCE_FAILED` |
| 中断或恢复 | 查 `interruption.json`、`interruptions/` 及 `stages/outer_*/` 下对应阶段。用 `acceptance.json` 的 job 匹配同阶段根目录或 `attempts/<job>/` 的终态，不能只看根目录的一次失败 |

## 维护与测试

在已部署 Python 环境和可写的数据盘上运行 CPU 回归。测试会使用隔离子进程及临时目录。

```bash
PY=/home/lyt/miniconda3/envs/lyt_isaac50/bin/python
PYTHONPATH="$PWD:$PWD/scripts/ours/tests" "$PY" -B -m unittest discover -s scripts/ours/tests -p 'test_*.py'
```

[回归套件](../../scripts/ours/tests/)覆盖阶段交付、旧回执兼容、评分、恢复和成本核对。`self_test.py`、`self_test_worker.py` 和 `test_report.py` 属于运行时。CPU 测试不能证明实际成功率。

[阶段实验入口](../../scripts/ours/experiments/stagewise_replay.py)使用独立 manifest 和输出目录。`context-check` 估算装配容量，`check` 检查配置和已冻结材料，`run` 按登记的 arm、sample 和 repeat 调用模型，`report` 汇总。回放须显式设置各 arm 的 `stage_workflow`，缺省仍为 `files`。阶段构建通过不代表完成留出集评价。
