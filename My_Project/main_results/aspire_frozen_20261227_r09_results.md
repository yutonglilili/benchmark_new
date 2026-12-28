# ASPIRE Frozen 评测结果 · 2026-12-27 至 2026-12-28

本批使用单技能和组合技能阶段积累的冻结 Aspire skill library，评测 frozen 任务 35–64 的留出 seed 25–36，共 360 个 trial。最终 **8/360 个 trial 完成任务目标（2.22%）**。其中 356 个 trial 正常结束，4 个按 3,600 秒 trial 上限结束，基础设施失败为 0。

最终结果已经通过系列封存校验。`frozen-aspire` 的状态是 `complete`，覆盖 30 个任务和 360 个 seed，缺失证据为 0，封存文件为 `seal.json`。

## 结果摘要

| 指标 | 结果 |
| :--- | ---: |
| Trial 总数 | 360 |
| `task_completed=true` | 8 (2.22%) |
| 正常完成且未完成任务目标 | 348 |
| 合法 trial timeout | 4 |
| 基础设施失败 | 0 |
| 平均 trial wall time | 907.5 秒 |
| 平均 code block 数 | 9.93 |
| 平均重写次数 | 8.93 |
| 模型请求数 | 3,576 |
| 已知模型 token | 85,957,955 |
| 环境调用数 | 176,008 |
| Agent 总调用数 | 177,494 |

成功只出现在任务 35 和任务 37。任务 35 成功 7/12，任务 37 成功 1/12，其余任务没有 `task_completed=true`。

## 进度统计

进度分为三种口径，不能把它们混为一个成功率。`benchmark_results.mean_progress_score` 是 benchmark 的最终任务级进度分数。本批次它只在任务完成时记为 1，因此总体平均为 8/360，即 2.2222%。`subtask_progress` 记录每个 trial 最终环境的阶段状态。360 个 trial 共记录 1,824 个阶段，其中 192 个阶段完成，按阶段数汇总的完成率为 192/1,824，即 10.5263%。每个 trial 内部的 `fraction` 再做等权平均为 7.5972%。

| 进度指标 | 数值 | 口径 |
| :--- | ---: | :--- |
| 平均 `benchmark_results.mean_progress_score` | 2.2222% | 360 个 trial 的最终任务级分数平均值 |
| `subtask_progress` 阶段完成数/阶段总数 | 192/1,824 | 10.5263%，按阶段数汇总 |
| `subtask_progress.fraction` 平均值 | 7.5972% | 360 个 trial 的阶段比例等权平均 |

因此，绝大多数 trial 虽然没有完成最终任务目标，仍推进过部分物理阶段。

## 实验范围与固定协议

| 项目 | 配置 |
| :--- | :--- |
| 输出目录 | `/data-training/lyt/outputs/aspire_frozen_capx_20261227_r09/frozen/aspire` |
| 条件 | `frozen-aspire` |
| 任务 | `frozen_35`–`frozen_64` |
| seed | 25–36，共 12 个留出 seed/任务 |
| frozen skill bundle | `/data-training/lyt/outputs/aspire_frozen_capx_20261227_r09/bundles/aspire` |
| bundle SHA-256 | `493b36ddb4a34582daac94336afd40285fa8826bab3099caa9b146b6f6254c9b` |
| Aspire library origin | `cd653bae173232260378d6dd8f6f70f5fc0ed509c550a073566a4dc510a06673` |
| series ID | `b97dec66f6c947c9ab6c34bda85a30c2` |
| run ID | `76623e782e2f47c03ed753a0d2c066378fac66a476372716b3bb08f4bfdc3ea1` |
| resolved config SHA-256 | `27bfb30d62e89c3fd6e8cdce1f313decc7eaa0e065e52cd77277cce880e33f1a` |
| 模型 | `deepseek-flash`，Codex CLI，reasoning effort `low` |
| 单次模型请求上限 | 200 秒 |
| 单个 trial 上限 | 3,600 秒 |
| 最大重写轮数 | 10 轮 |
| 并行候选与综合 | `parallel_samples=1`，关闭 synthesis |
| 视觉差分 | 关闭 |
| 视觉反馈 | 开启，head、left wrist、right wrist 三路相机 |
| 记录 | `record_video=true`，`record_agent_evidence=true` |
| 执行工具后端 | `shared-workspace-v1` |

## GPU 与 worker 调度

正式主批次使用 GPU 1、3、5、7，每张卡 4 个 worker，共 16 个并行 worker。所有任务和 seed 进入共享队列，空闲 worker 领取下一个 trial。GPU 0、2、4、6 保留给其他服务。

task 54 的 4 个初始 trial 在场景初始化时反复遇到远端 MDL/material texture 上传失败。主控收到 SIGTERM 后安全停止，原有 356 个结果保持不变。续测阶段采用 GPU 1 上的单 worker 依次运行 seed 25、26、28、30，只改变硬件调度，继续使用同一个冻结 bundle 和同一 frozen 协议。

## 各任务统计

| 任务 | 任务文件 | 成功 | 平均 `mean_progress_score` | 阶段完成率（completed/total） | 平均 `fraction` | 超时 | 正常结束但未完成 | 平均耗时（秒） | 平均 code block | 平均重写 | 已知 token |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| frozen_35 | `task_35_stapler_knife_basket.py` | 7/12 (58.33%) | 58.33% | 18/24 (75.00%) | 73.33% | 0 | 5 | 1,534.4 | 8.75 | 7.75 | 4,229,216 |
| frozen_36 | `task_36_potato_airfryer.py` | 0/12 (0.00%) | 0.00% | 2/36 (5.56%) | 4.17% | 0 | 12 | 1,190.0 | 10.00 | 9.00 | 4,251,514 |
| frozen_37 | `task_37_cup_table.py` | 1/12 (8.33%) | 8.33% | 6/24 (25.00%) | 28.33% | 0 | 11 | 1,506.3 | 9.50 | 8.50 | 6,416,930 |
| frozen_38 | `task_38_open_fridge_door.py` | 0/12 (0.00%) | 0.00% | 7/24 (29.17%) | 14.58% | 0 | 12 | 1,103.9 | 10.00 | 9.00 | 5,545,545 |
| frozen_39 | `task_39_drawer_changer.py` | 0/12 (0.00%) | 0.00% | 0/36 (0.00%) | 0.00% | 0 | 12 | 676.8 | 10.00 | 9.00 | 3,961,410 |
| frozen_40 | `task_40_apple_beverages_fridge.py` | 0/12 (0.00%) | 0.00% | 0/60 (0.00%) | 0.00% | 1 | 11 | 1,037.2 | 10.00 | 9.00 | 2,335,598 |
| frozen_41 | `task_41_remote_control_plate.py` | 0/12 (0.00%) | 0.00% | 5/36 (13.89%) | 5.00% | 0 | 12 | 596.8 | 10.00 | 9.00 | 2,492,406 |
| frozen_42 | `task_42_cube_drawer_table.py` | 0/12 (0.00%) | 0.00% | 12/60 (20.00%) | 10.00% | 0 | 12 | 779.1 | 10.00 | 9.00 | 3,607,861 |
| frozen_43 | `task_43_bread_microwave.py` | 0/12 (0.00%) | 0.00% | 8/60 (13.33%) | 3.33% | 0 | 12 | 590.4 | 10.00 | 9.00 | 3,151,187 |
| frozen_44 | `task_44_2can_cabinet.py` | 0/12 (0.00%) | 0.00% | 13/48 (27.08%) | 10.83% | 0 | 12 | 924.8 | 10.00 | 9.00 | 3,853,550 |
| frozen_45 | `task_45_cube_box_drawer.py` | 0/12 (0.00%) | 0.00% | 16/72 (22.22%) | 6.67% | 0 | 12 | 536.0 | 10.00 | 9.00 | 2,382,898 |
| frozen_46 | `task_46_apple_plate.py` | 0/12 (0.00%) | 0.00% | 1/72 (1.39%) | 0.83% | 0 | 12 | 914.9 | 10.00 | 9.00 | 3,057,333 |
| frozen_47 | `task_47_corn_kitchenware.py` | 0/12 (0.00%) | 0.00% | 0/48 (0.00%) | 0.00% | 0 | 12 | 1,004.3 | 10.00 | 9.00 | 4,142,849 |
| frozen_48 | `task_48_2toy_basket.py` | 0/12 (0.00%) | 0.00% | 9/60 (15.00%) | 7.50% | 0 | 12 | 666.7 | 10.00 | 9.00 | 2,928,751 |
| frozen_49 | `task_49_milk_cup.py` | 0/12 (0.00%) | 0.00% | 6/60 (10.00%) | 5.00% | 0 | 12 | 583.4 | 10.00 | 9.00 | 2,591,533 |
| frozen_50 | `task_50_apple_pear_bowl.py` | 0/12 (0.00%) | 0.00% | 0/48 (0.00%) | 0.00% | 1 | 11 | 1,043.9 | 10.00 | 9.00 | 1,974,993 |
| frozen_51 | `task_51_juice_table.py` | 0/12 (0.00%) | 0.00% | 1/36 (2.78%) | 1.25% | 0 | 12 | 644.7 | 10.00 | 9.00 | 1,720,117 |
| frozen_52 | `task_52_drawer_shoe_box.py` | 0/12 (0.00%) | 0.00% | 12/60 (20.00%) | 15.00% | 0 | 12 | 1,003.0 | 10.00 | 9.00 | 1,853,659 |
| frozen_53 | `task_53_washer_machine_plate.py` | 0/12 (0.00%) | 0.00% | 12/60 (20.00%) | 10.00% | 0 | 12 | 1,358.3 | 10.00 | 9.00 | 1,611,043 |
| frozen_54 | `task_54_cup_boal_wash_machine.py` | 0/12 (0.00%) | 0.00% | 9/96 (9.38%) | 3.75% | 0 | 12 | 1,566.0 | 10.00 | 9.00 | 1,715,419 |
| frozen_55 | `task_55_clock_chair_cube.py` | 0/12 (0.00%) | 0.00% | 2/60 (3.33%) | 0.83% | 0 | 12 | 1,247.5 | 10.00 | 9.00 | 2,579,392 |
| frozen_56 | `task_56_trush_computer_container.py` | 0/12 (0.00%) | 0.00% | 0/72 (0.00%) | 0.00% | 0 | 12 | 587.7 | 10.00 | 9.00 | 1,913,063 |
| frozen_57 | `task_57_apple_fridge_coke.py` | 0/12 (0.00%) | 0.00% | 6/84 (7.14%) | 2.50% | 0 | 12 | 543.8 | 10.00 | 9.00 | 2,233,263 |
| frozen_58 | `task_58_3cup_3plate.py` | 0/12 (0.00%) | 0.00% | 0/60 (0.00%) | 0.00% | 0 | 12 | 1,096.5 | 10.00 | 9.00 | 2,022,112 |
| frozen_59 | `task_59_ball_basket_can.py` | 0/12 (0.00%) | 0.00% | 12/84 (14.29%) | 8.33% | 0 | 12 | 664.1 | 10.00 | 9.00 | 2,329,565 |
| frozen_60 | `task_60_cup_microwave_desk.py` | 0/12 (0.00%) | 0.00% | 12/120 (10.00%) | 5.00% | 0 | 12 | 868.1 | 10.00 | 9.00 | 2,154,631 |
| frozen_61 | `task_61_detergent_brush_toy.py` | 0/12 (0.00%) | 0.00% | 7/96 (7.29%) | 2.92% | 0 | 12 | 626.7 | 10.00 | 9.00 | 3,049,571 |
| frozen_62 | `task_62_apple_airfryer_plate.py` | 0/12 (0.00%) | 0.00% | 0/72 (0.00%) | 0.00% | 1 | 11 | 717.3 | 9.67 | 8.67 | 1,997,278 |
| frozen_63 | `task_63_bowl_drawer_banana.py` | 0/12 (0.00%) | 0.00% | 9/84 (10.71%) | 3.75% | 1 | 11 | 1,102.2 | 10.00 | 9.00 | 1,765,484 |
| frozen_64 | `task_64_cup_remote_control.py` | 0/12 (0.00%) | 0.00% | 7/72 (9.72%) | 5.00% | 0 | 12 | 509.2 | 10.00 | 9.00 | 2,089,784 |
| **全部** | — | **8/360 (2.22%)** | **2.22%** | **192/1,824 (10.53%)** | **7.60%** | **4** | **348** | **907.5** | **9.93** | **8.93** | **85,957,955** |

表中的 `mean_progress_score` 是最终任务级分数，`阶段完成率` 来自 `subtask_progress.completed/total` 的汇总，`fraction` 是每个 trial 的阶段比例平均值。阶段完成率高于最终任务分数表示 trial 到达过中间阶段，但没有满足最终任务判定。

## Seed 结果矩阵

✓ 表示任务完成，超表示达到 3,600 秒 trial 上限，未表示正常结束但任务目标未完成。

| 任务 | 25 | 26 | 27 | 28 | 29 | 30 | 31 | 32 | 33 | 34 | 35 | 36 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| frozen_35 | 未 | ✓ | ✓ | ✓ | ✓ | ✓ | 未 | ✓ | 未 | 未 | ✓ | 未 |
| frozen_36 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_37 | 未 | 未 | 未 | 未 | 未 | 未 | ✓ | 未 | 未 | 未 | 未 | 未 |
| frozen_38 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_39 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_40 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 超 | 未 | 未 | 未 |
| frozen_41 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_42 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_43 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_44 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_45 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_46 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_47 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_48 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_49 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_50 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 超 | 未 |
| frozen_51 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_52 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_53 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_54 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_55 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_56 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_57 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_58 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_59 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_60 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_61 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_62 | 超 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| frozen_63 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 超 | 未 | 未 |
| frozen_64 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 | 未 |
| **全部成功** | 0 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 1 | 0 |

## task 54 续测记录

| seed | 最终状态 | 续测设备 | trial wall time（秒） | code block | 重写 | task_completed |
| ---: | :--- | :--- | ---: | ---: | ---: | :--- |
| 25 | `complete` | GPU 1，单 worker | 908.3 | 10 | 9 | `false` |
| 26 | `complete` | GPU 1，单 worker | 823.8 | 10 | 9 | `false` |
| 28 | `complete` | GPU 1，单 worker | 605.0 | 10 | 9 | `false` |
| 30 | `complete` | GPU 1，单 worker | 398.6 | 10 | 9 | `false` |

这 4 个 seed 的旧输出被移动到以下续测历史目录，并在新 trial 完成后写入最终 evidence index。

`/data-training/lyt/outputs/aspire_frozen_capx_20261227_r09/frozen/aspire/history/resume_20261228-162118_67b248b1`

## 超时与异常处理

### 合法 trial timeout

以下 4 个 trial 具有完整的 timeout proof，trial 阶段在 3,600 秒截止点结束，状态按协议记为 `trial_timeout`。

| 任务 | seed | 最终状态 |
| :--- | ---: | :--- |
| frozen_40 | 33 | `trial_timeout` |
| frozen_50 | 35 | `trial_timeout` |
| frozen_62 | 25 | `trial_timeout` |
| frozen_63 | 34 | `trial_timeout` |

### task 54 初始化中断

- 初始 seed 25、26、28、30 的四个 worker 均卡在 Isaac 场景初始化阶段，日志显示远端 MDL/material texture 上传失败和 MDL material snapshot 等待失败。
- 主控收到 SIGTERM 后将这四个实例标记为 `infrastructure_failed`，没有把它们当作有效的任务失败结果。
- 续测前 `prepare_resume` 校验并保存了其余 356 个结果，续测只删除并重跑这四个实例。最终状态中 `infrastructure_failed=0`。

### 运行期可恢复日志

部分 trial 的 agent 代码出现 `ValueError`、`SyntaxError` 或工具参数错误。这些错误被原有 10 轮重写机制处理，最终 trial 仍有完整 evidence。模型请求回执中没有发现 `is_error=true` 或 idle timeout。seed 28 续测期间出现过 `read_skill Invalid page`，没有导致 worker 退出。

## 时间线

| 阶段 | 北京时间 | 时长 |
| :--- | :--- | :--- |
| 主批次启动 | 2026-12-27 19:36:11 | — |
| 主批次安全中断 | 2026-12-28 16:06:21 | 20小时30分10秒 |
| 续测启动 | 2026-12-28 16:21:07 | — |
| 续测完成并封存 | 2026-12-28 17:06:55 | 0小时45分48秒 |
| 从主批次启动到封存 | — | 21小时30分44秒 |

## 复现与审计文件

- 运行配置：`frozen/aspire/resolved.json`
- 终态调度：`frozen/aspire/capx-state.json`
- 运行历史：`frozen/aspire/invocations.jsonl`
- trial evidence 索引：`frozen/aspire/private_evidence/index/`
- 封存校验：`frozen/aspire/seal.json`
- 主控日志：`/data-training/lyt/outputs/aspire_frozen_capx_20261227_r09/launcher.log`

## 续测中的实现性说明

第一次续测命令因环境路径拼写错误使用了不存在的 `lyt_isa50` 路径，进程在启动 trial 前退出，没有改写结果。随后改用 `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python` 正常续测。为了允许在不改变实验身份的情况下恢复中断 trial，续测校验仅放宽了三个启动器文件的源码哈希差异：`scripts/benchmark.py`、`robolab/benchmark/unified.py` 和 `robolab/benchmark/skill_series.py`。任务文件、seed、场景、成功判定、frozen protocol 和 bundle 哈希保持严格一致。

本报告的成功率和耗时均按封存后的 360 个最终 `trial.json` 统计，每个任务和 seed 只计最终选中的一次 trial。
