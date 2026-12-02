# 三任务 token 对比：Ours 2026-11-30／2026-12-02 与 ASPIRE

这是用户指定的结果统计，不变更方法规范。所有数值单位为 **M token（百万）**，总量＝输入＋输出，命中输入计入，reasoning已经包含在输出中，不重复加。计量遵循[唯一规范 §1.4](../OURS_IMPLEMENTATION_PLAN_new.md#token-cost)。

旧版为2026-11-30三任务实验，新版为2026-12-02三任务实验。`*`表示受旧版task_15第1外轮motion/A1的一处usage缺口影响，是已知下界；未知用量没有补零。新版无已知用量缺口。

**表1：每任务、每阶段累计 token 与任务总量**

为对齐阶段，旧版A12列＝同任务内全部A1＋A2，新版为实际合并A12。A3/A4/A5各自按实际阶段求和；包含实际消耗但被拒收的阶段，不含历史共用Fix生成。

| 任务 | 版本 | A12（旧=A1+A2） | A3 | A4 | A5 | 任务总量 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 15 抓取放置 | 旧版 11-30 | 262.701* | 93.865 | 30.097 | 15.179 | 401.842* |
| 15 抓取放置 | 新版 12-02 | 90.498 | 74.624 | 41.089 | 15.268 | 221.478 |
| 12 开门 | 旧版 11-30 | 267.279 | 109.768 | 20.591 | 17.653 | 415.291 |
| 12 开门 | 新版 12-02 | 116.163 | 96.426 | 28.191 | 14.895 | 255.675 |
| 11 开抽屉 | 旧版 11-30 | 252.573 | 113.417 | 21.270 | 15.531 | 402.791 |
| 11 开抽屉 | 新版 12-02 | 48.466 | 36.892 | 17.353 | 7.177 | 109.888 |
| **三任务合计** | 旧版 11-30 | 782.552* | 317.050 | 71.958 | 48.363 | 1,219.924* |
| **三任务合计** | 新版 12-02 | 255.128 | 207.941 | 86.633 | 37.339 | 587.041 |

旧版A1／A2拆分（M）：task_15：66.810*／195.891；task_12：59.840／207.439；task_11：57.930／194.643。

**表2：按阶段统计单次消耗的平均值、最小值、最大值**

汇总三个任务全部实际调用，按样本数加权。旧版A12的一个样本＝同任务、同外轮、同方向的A1+A2配对和；先配对，再求平均／最小／最大，不把A1、A2视作两次A12，也不把两个独立最小值相加。跳过方向不作为零样本。

| 阶段 | 版本 | 实际样本数 | 平均 M | 最小 M | 最大 M |
| --- | --- | ---: | ---: | ---: | ---: |
| A12 | 旧版 11-30 | 73 | 10.720* | 4.021 | 20.827* |
| A12 | 新版 12-02 | 53 | 4.814 | 2.900 | 8.261 |
| A3 | 旧版 11-30 | 73 | 4.343 | 0.748 | 11.483 |
| A3 | 新版 12-02 | 51 | 4.077 | 1.128 | 7.087 |
| A4 | 旧版 11-30 | 15 | 4.797 | 1.887 | 8.107 |
| A4 | 新版 12-02 | 12 | 7.219 | 3.597 | 12.874 |
| A5 | 旧版 11-30 | 15 | 3.224 | 2.223 | 4.268 |
| A5 | 新版 12-02 | 12 | 3.112 | 1.969 | 5.028 |

旧版A12平均值与最大值仅能给出已知下界；最小值4.021M来自完整记录（task_12／外轮1／navigation），有缺口样本的已知部分高于它，因此该最小值不受此缺口影响。新版53份A12包含2份后来交付拒收的实际调用，51次A3不包含未启动项。

**表3：旧版 Ours、新版 Ours、ASPIRE 的每任务消耗**

“不含Fix”比较各自演化新增消耗；ASPIRE此处包含actor与可按原收据归属本任务的演化coordinator。“加计共用Fix”则为三个方法各加同一份历史Fix的actor＋Fix coordinator，仅作为相同启动成本的分摊视图，不表示Ours重新调用过Fix。

| 任务 | 统计范围 | 旧版 Ours | 新版 Ours | ASPIRE |
| --- | --- | ---: | ---: | ---: |
| 15 抓取放置 | 不含Fix | 401.842* | 221.478 | 43.965 |
| 15 抓取放置 | 加计共用Fix | 447.328* | 266.965 | 89.451 |
| 12 开门 | 不含Fix | 415.291 | 255.675 | 29.463 |
| 12 开门 | 加计共用Fix | 456.618 | 297.002 | 70.790 |
| 11 开抽屉 | 不含Fix | 402.791 | 109.888 | 37.753 |
| 11 开抽屉 | 加计共用Fix | 446.138 | 153.235 | 81.100 |
| **三任务合计** | 不含Fix | 1,219.924* | 587.041 | 111.181 |
| **三任务合计** | 加计共用Fix | 1,350.085* | 717.202 | 241.342 |

ASPIRE与旧历史表的差异仅是此处补齐原已存在的协调器用量：

- task_15：演化actor 39.707＋演化coordinator 4.258＝43.965M；共用Fix 45.487M（actor 42.524＋coordinator 2.963）。
- task_12：演化actor 24.050＋演化coordinator 5.413＝29.463M；共用Fix 41.327M（actor 36.153＋coordinator 5.174）。
- task_11：演化actor 34.008＋演化coordinator 3.745＝37.753M；共用Fix 43.347M（actor 39.670＋coordinator 3.678）。

ASPIRE原历史表只列actor；本次复用现有scripts/reporting/codex_cost.py对原实验49份session日志全局逐response_id去重，再用原session阶段→wrapper→native turn收据归属所选三任务36个actor turn和6个coordinator turn。42个turn均有完整已知用量、wrapper与原生收据合计一致；actor值与历史表一致。旧历史表和原始收据未改写。ASPIRE本实验无held-out模型推理；本表不含其他任务的actor／协调器，也不将其他任务计入本三任务。

比较边界：新旧Ours协议、实际程序和调用轨迹不同，旧版三任务各5个外轮，新版task15／12各5轮、task11两轮提前结束；A12／采样／Top1／五程序及并发也不同。以上是实际实验用量对比，不是固定工作包条件下某一项修改的因果节省。ASPIRE为2026-11-10批次，其旧场景成功判定与本次Ours不能直接当相同效果对照。token不等于金额，本报告没有账户适用费率或实付账单。

原报告与机器可读数据：

- [旧版Ours结果](ours_single_skill3_independent_stage_inner1_20261130_results.md) · [新版Ours结果](ours_single_skill3_independent_stage_inner1_20261202_results.md) · [ASPIRE历史actor表](aspire_single_skill24_results.md)。
- [精确整数、统计样本与ASPIRE归属](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/comparison.json) · [逐阶段统计CSV](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/stage_statistics.csv) · [任务合计CSV](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/task_totals.csv) · [ASPIRE分账CSV](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/aspire_task_totals.csv)。
- [ASPIRE全局原生账本](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/aspire_native_ledger.json) · [原统计输入摘要](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/source_sha256.json) · [只读提取脚本](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/extract_comparison.py) · [渲染脚本](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/render_comparison.py) · [校验结果](/data-training/lyt/outputs/ours_token_comparison_20261202_184326/validation.json)。
