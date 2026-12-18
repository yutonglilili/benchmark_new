# Ours 运行与排障

[返回正式版说明](README.md) · [结果与计量](accounting.md)

## 新实验

在 My_Project 根目录使用 Bash。脚本化阶段要求 `codex_cli`，不能直接将此配置切换到 Harness。先按[项目说明](../README.md#选择模型后端)准备 Isaac 环境、模型凭据、感知服务和已完成的 ASPIRE Fix。将下列路径换成对应机器上的实验根目录。Fix 来源应包含所选任务的冻结结果。输出用新目录，命令中的 GPU 编号仅为配置示例。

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
| [ours24_scripted_4x4.yaml](../../configs/benchmark/ours24_scripted_4x4.yaml) | scripted_v1 | 4 | 单技能 24 任务，使用本机 8114、8115、8122 服务和固定版本 CLI |
| [ours_scripted.yaml](../../configs/benchmark/ours_scripted.yaml) | scripted_v1 | 3 | 正式版，A1–A5 使用 Host 读写 |
| [ours_default.yaml](../../configs/benchmark/ours_default.yaml) | files | 1 | 省略 `--config` 时的兼容配置 |
| [ours24_single_skill_fix_node4.yaml](../../configs/benchmark/ours24_single_skill_fix_node4.yaml) | files | 1 | 旧 node4 资源配置，端口和保留卡不同 |

- 省略 `--tasks` 会选中配置任务表的全部任务。显式设置 `ours.development_task_order` 时，必须恰好覆盖所选任务各一次。Ours 不接受 `--phases`。
- 每批并行任务从同一工具池快照各自演化。全批完成后合并分支，下一批继承新快照。批宽会影响可见历史和工具，复现实验时一并记录。批内中断会阻止后续批次开始。
- 正式配置给每个任务 4 个 worker，默认三组 GPU 为 0、1、3，保留 2。需要双卡时可改为 `--gpus 0,4 1 3`，第一个任务每卡 2 个 worker。组间不能重叠，卡数要能整除每任务 worker 数。每批要有足够的独立分组。
- 外轮上限为 5，每个问题内轮上限为 3。每个模型阶段有效时间预算为 3000 秒。仿真策略时间由 `runtime.execution_seconds` 单独配置，启动、采证和收尾会影响墙钟时间。
- [Codex 配置](../../configs/models/codex_deepseek.yaml)使用 131072 上下文。压缩阈值为 null 时，客户端按容量的 80% 取整，得到 104857。该阈值与单阶段累计 token 是不同的量。

新环境先核验[同卡并发和缓存](../architecture.md#performance)。配置中的 worker 数是排程上限，不能据此推算实际吞吐。

## 单技能 24 任务的并行实验

从一个新的实验目录启动一个控制器，省略 `--tasks`，按任务表顺序分成六批。每批四个任务各用四个仿真 worker，最多五个外轮，每个问题最多三个内轮。四个默认 GPU 组为 1、4、6、7。若第三组需要双卡且 5 号卡可用，在 ARGS 中增加 `--gpus 1 4 6,5 7`，第三组每卡两个 worker。运行前确认卡的剩余显存。配置引用已有实验目录内的 Codex 0.170.0，路径变化时可用环境变量 `ROBOLAB_CODEX_EXECUTABLE` 指定同版本程序。

```bash
FIX=/data-training/lyt/outputs/aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full
RUN=/data-training/lyt/outputs/ours24_scripted_o5_i3_b4_w4
ARGS=(--architecture ours --config configs/benchmark/ours24_scripted_4x4.yaml --ours-fix-source "$FIX")
scripts/benchmark.sh plan "${ARGS[@]}"
scripts/benchmark.sh check "${ARGS[@]}"
# 资源就绪后执行
scripts/benchmark.sh run "${ARGS[@]}" --output "$RUN"
```

并行实验将合并规则 `unanimous-retirement-v1` 写入 `ours/library/campaign.json`。旧实验请使用原版本恢复。新规则下，四个分支共用同一批初快照和此前各批的开发历史。每轮 A5 更新只在本任务的下一外轮生效。早停任务保留最终分支，其他任务继续开发。全批完成最终评测后，控制器用分支终态合并工具，仅用开发执行重算去重统计。任一任务中断时不发布本批快照，不安排下一批。

| 批末情况 | 下一批可见的结果 |
|---|---|
| 多分支新增相同实现 | 按实现哈希去重，任务 ID 字典序最小的贡献者提供主评价，保留各任务的说明卡、发布波次和评价引用 |
| 有任务保留旧工具，或替换目标不同 | 旧版继续在池中，各分支仍活跃的新版本也入池，分歧记入 `conflicts.json` |
| 全批删除，或全批替换到相同的最终版本集合 | 旧版退出活跃池，已冻结程序仍能解析其实现。连续替换按本批最终活跃目标判断 |
| 多个任务修改经验或分组 | 相同经验去重，不同经验标注任务来源。分组冲突沿用原分组，新工具沿用主卡片分组，记录冲突 |

核对 `ours/library/batches/batch_*/merge.json` 的 `before`、`branches` 和 `after`，分别对应各任务的 `pool_start.json`、`pool_end.json` 与下一批 `start.json` 的池引用。快照的 `contributions` 按工具版本和任务 ID 记录贡献。A5 首屏列出可操作版本及本轮候选和已调用工具的汇总。用 `stage_read` 的 `sections=["maintenance_evidence"]` 和 `fields=[版本哈希]` 读取单个版本的完整证据。相同方式可查询 `pool_contributions`、`pool_notes` 以及含已退役版本统计的 `execution_stats`。

## 查看与恢复

对原输出目录执行 `run --resume` 时，已完成任务直接复用 `final/report.json` 中的结果和池引用，已合并批次复用 `merge.json`。未完成任务保留原 GPU 分组位置，从已有的外轮、候选集或执行缓存继续。历史开发 wave 只提供工具统计所用的数据，启动时不逐条读取历史轨迹附件。当前任务实际使用的轨迹文件在读取时验证。

模型返回 `max_output_tokens` 后，如果原请求已停止并且会话可续接，当前阶段会立即在剩余时间预算内续接。续接不消耗新的问题内轮，也不等同批任务结束。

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
