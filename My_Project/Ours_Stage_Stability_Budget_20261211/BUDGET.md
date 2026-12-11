# Token 预算与离线估算

本次只修改代码、准备配置并离线复核既有记录；没有启动模型、GPU 或机器人实验。新代码的真实交付稳定性和 token 消耗仍待测试，当前没有任何任务被判为可直接完整测试。

## 比较口径

主口径按用户完整任务目标计算：两边分摊同一份历史 Fix，比较 `(共享 Fix + Ours 本次演化) / (共享 Fix + ASPIRE Evo)`。因此 Ours 演化可用预算为 `目标倍数 × (Fix + ASPIRE Evo) − Fix`。2 倍是期望水平，3 倍是上限；低于 2 倍也合格。历史 Fix 不是新启动任务产生的调用。

同时保留 Evo-only 诊断列，比较 Ours 演化与 ASPIRE 的 Evo actor + 归属任务 coordinator。这两种比值不能混称同一结果。机器人感知/VLM、当前分析会话和金额不在现有原生 usage 账内。

| 任务 | ASPIRE Fix M | ASPIRE Evo M | Fix+Evo M | 主口径 Ours 演化 2–3倍预算 M | Evo-only 2–3倍预算 M |
|---|---:|---:|---:|---:|---:|
| task_11 | 43.347 | 37.753 | 81.100 | 118.854–199.954 | 75.506–113.260 |
| task_12 | 41.327 | 29.463 | 70.790 | 100.253–171.043 | 58.926–88.389 |
| task_15 | 45.487 | 43.965 | 89.451 | 133.416–222.867 | 87.929–131.894 |

## 可审阅的阶段分摊

`budget_config.json` 使用工程初值：A1 10%、A2 30%、A3 30%、A4 15%、A5 5%、额外修复余量 10%。这是预算规划，不是已经验证的最优比例。各阶段单次预算 = 演化预算 × 该角色份额 ÷ 预期逻辑阶段调用数。

一次逻辑阶段的实际 token 必须包含原始调用、失败尝试、技术修复、恢复和压缩。修复余量是投影时额外保留的风险缓冲，不作为已测修复开销再次记账。

| 场景 | A1 | A2 | A3 | A4 | A5 |
|---|---:|---:|---:|---:|---:|
| 任务11历史工作量 | 5 | 8 | 14 | 5 | 5 |
| 任务12历史工作量 | 5 | 7 | 8 | 5 | 5 |
| 任务15历史工作量 | 5 | 8 | 9 | 5 | 5 |
| 当前配置工作量上限（各任务） | 5 | 15 | 45 | 5 | 5 |

当前默认最多 5 外轮、每外轮 0–3 个问题、每问题最多 3 次内轮。A2 每问题一次，A3 每内轮一次；一次 A3 交付 3 个候选不增加 agent 阶段调用数。A1/A4/A5 各外轮最多一次。历史工作量只是场景，不保证未来也只用这些调用。上限场景是容量压力检查，不强制实际执行满轮数。

## 任务12的既有测量参考

只引用已冻结 E0 F+S：A2 两次 4,773,187 和 8,247,502 token，均值 6,510,344.5；A3 只有一次 2,305,780 token。A2 独立检查有必要功能误判，A3 有一个候选执行失败；正式交付 accepted 不能代替独立质量通过。新稳定性代码尚未运行，`compatible_with_evaluated_code=false`。

| 场景/口径 | A2 单次 2–3倍预算 M | A3 单次 2–3倍预算 M | 既有测量判断 |
|---|---:|---:|---|
| 历史工作量/主口径 | 4.297–7.330 | 3.759–6.414 | A2均值在上限内，最大值超额；A3仅一次 |
| 历史工作量/Evo诊断 | 2.525–3.788 | 2.210–3.315 | A2超额；A3仅一次、数值在上限内 |
| 默认上限/主口径 | 2.005–3.421 | 0.668–1.140 | A2、A3均超额 |
| 默认上限/Evo诊断 | 1.179–1.768 | 0.393–0.589 | A2、A3均超额 |

A1/A4/A5 对该版本缺测，完整任务投影保持 unknown，不用旧版本角色成本替代，不把分配预算当成已测成本。默认上限场景中，仅已测 A2/A3 均值外推加共享 Fix 就达 242.743M，超过任务12完整口径 3 倍上限 212.371M；这是指定工作量下的已知部分投影，不是一次真实完整运行。

报告同时展示均值和“观察到的最大单次”外推；后者用于暴露长尾，不能称统计置信上界。新代码只有在同版本 A1–A5 计量完整、分别达到配置最少阶段观察数和最少独立重复数、交付及独立质量通过、观察到的最大阶段预算与完整投影均满足上限时，才会返回 `qualified_for_full_test=true`。单个场景合格也不代表其他场景或机器人成功。

`enough_observations` 只判断逻辑阶段记录数；`enough_repeats` 另要求同一已冻结代码/配置/输入 cohort 下，每个相关角色至少两次独立运行。每条阶段记录必须带显式 `run_id` 和 `repeat_id`；两个身份必须一一对应。同一 run 的多个问题、内轮、恢复或修复不能充当重复实验。缺失身份或一对多冲突时不合格。当前历史数值记录没有独立运行身份字段，保持缺失，不根据文件名或样本数补造；所以 A2 即使有两条测量也不能凭此通过重复证据门槛。身份仍须由实验执行记录支持，离线工具不从标签本身证明统计独立性。

## 来源与复现

ASPIRE 数值从 12/11 任务/角色 CSV 对照 12/08 的 42 条阶段来源核验，并读取仍存在的原始 wrapper、native response 和 canonical native turn usage。42 个 native 控制 turn、4,022 条已报告 usage 响应完整；input+output、角色/任务合计、缓存分区逐项一致。旧 `provider_response_ids` 包含本地通知 ID，因此不能跨会话直接当全局响应身份；按 canonical native turn 核对归属。仅保留数值账及 SHA256，不复制模型私有正文。

`total = input + output`；cached input 已含在 input、reasoning 已含在 output、压缩也在全部响应账内，都不重复相加。缺失 source/usage/压缩计量保持 unknown；原生 `attempts` 缺失、空列表或缺少 turn 身份也保持 unknown。wrapper 与 native 文件路径规范化后去重，同一 native 文件被多个 wrapper 或路径别名重复引用会拒绝计算，防止放大 ASPIRE 分母。原生 turn 与 canonical ledger 继续逐项核对。矛盾或重复逻辑阶段拒绝计算。

在项目目录执行以下命令仅重新生成离线预算报告：

```bash
python -m scripts.ours.experiments.token_budget \
  --config Ours_Stage_Stability_Budget_20261211/budget_config.json \
  --observations Ours_Stage_Stability_Budget_20261211/historical_observations.json \
  --output Ours_Stage_Stability_Budget_20261211/budget_report.json
```

输入记录是一个逻辑阶段一行，需提供唯一 id、run_id、repeat_id、task、role、input/output、usage_complete、all_attempts_included、compaction_metering_complete、delivery、independent_quality_passed。`current_version` 和 `observed_version` 必须在代码、配置、输入 cohort 三项完全一致，且显式确认兼容，才允许资格判断。当前配置标记未冻结/未测；后续实验前换成冻结 SHA 身份。不同版本或不同上下文配置不得合并冒充同一版本重复实验。`target_multiples` 只接受两个有限数值，拒绝 Infinity、NaN 和布尔值。部分 input/output 缺失时保留已知部分的下界，但正式均值和总投影仍是 unknown。Evo-only 超额必须在并列表如实保留，不能被共享 Fix 分摊掩盖。A2/A3 后续小规模验证、64K/32K 上下文对照与完整测试的顺序见主计划。
