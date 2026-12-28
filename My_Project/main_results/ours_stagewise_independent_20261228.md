# Ours A1–A5 独立阶段测试报告

日期：2026-12-28（北京时间）  
测试方式：使用历史正式运行 `task_19 / outer_03 / p01` 的冻结输入，分别独立回放 A1、A2、A3、A4、A5；不把一个任务串成完整连续实验。测试没有启动机器人仿真，只检查阶段交付、Host 校验、恢复链、账本和工具池事务。

## 结论摘要

1. **阶段功能**：A1、A3、A5 在本次样本中正常完成；A2 的科学验证边界正确，但输出截断后的恢复链没有正常终止；A4 同样因 `max_output_tokens` 后恢复轮未形成终态而失败。A2/A4 不能判定为普通业务逻辑失败，主要是模型会话恢复与终态收敛问题。
2. **实现 bug/风险**：当前系统不会接受没有原始终态证明的响应，这一点是对的；但恢复轮可以持续占用阶段预算，最终只留下 `unknown`/人工中断，而不是在有限恢复次数后形成机器可判定的 `stage_recovery_unresolved` 或 `stage_time_exhausted`。这是高优先级工程问题。
3. **加权 token**：本次独立回放已知消耗为 **4,108,640.4**；其中 A2、A4 因未正常闭合，只能作为已知下界，不能称为成功阶段成本。A2+A4 占本次加权消耗约 78.1%。
4. **任务级成本**：历史完整 Ours 流程的 18 个有模型调用任务平均约 **27.776M weighted token/task**，`task_19` 为 **41.427M**。历史 ASPIRE 单 Evo 平均约 **7.212M/task**，`task_19` 为 **2.132M**，但这不是同范围比较，因为 Ours 数字包含 A1–A5，而该 ASPIRE 表只含 Evo。
5. **工具复用**：代码已经有 shortlist、`based_on`、依赖引用、A5 分组和“未验证不替换”约束；但是没有相似合约的硬去重门槛，也没有强制说明为什么不能复用已有工具。历史完整批次中 127 个新增版本、31 个从未调用、跨任务实际调用为 0，说明“有复用入口”已经成立，但“实际广泛复用和演化”尚未成立。

## 测试范围与复现材料

- 历史输入：`/data-training/lyt/outputs/ours24_scripted_o5_i3_b4_w4_20261213`
- 当前干净测试代码：`/data-training/lyt/ours_stage_test_current/My_Project`
- 测试 commit：`694e1417cc0372597b1b496a63b917f3f4ed356b`
- 独立回放清单：`/data-training/lyt/outputs/ours_stagewise_independent_20261228_manifest.json`
- 独立回放输出：`/data-training/lyt/outputs/ours_stagewise_independent_20261228`
- 阶段账本：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/runs.csv`
- 账本汇总：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/analysis/summary.json`
- CPU 回归：`scripts/ours/tests` 共 199 项，全部通过。

## A1–A5 阶段结果

| 阶段 | 交付状态 | 主要观察 | 判定 |
|---|---|---|---|
| A1 | accepted | 找到两个有证据的问题：measured-clearance stop 后没有搜索其他可达 stance；重复/部分点云导致 clearance 不稳定，却被当成稳定 stop。能区分 capability gap 与 integration gap。 | 功能符合要求；本样本未发现 A1 Host 验收 bug |
| A2 | 未正常闭合 | 1 次 design、3 次 critic；3 次 critic Host check 全失败，错误 critic 没有被接受。首轮触发 `max_output_tokens`，恢复轮有 token 收据但没有 `terminal_seen` 或 acceptance，最终手动中止。 | 科学验证边界正确；恢复/终态有高优先级 bug |
| A3 | accepted | 生成 3 个独立候选；每个候选覆盖 48/48 正式 case。候选 1 得分 1.0，候选 2 为 47/48，候选 3 得分 1.0；Host 正常接受并绑定候选。 | 功能符合要求；独立评分和候选隔离正常 |
| A4 | 未交付 | 首轮触发 `max_output_tokens`；恢复轮产生 usage，但没有形成可接受程序或正常 terminal。 | 不能归因于程序编译失败；恢复链无法收敛 |
| A5 | accepted | 原子事务成功，新增 `trial_w03_p01`、`trial_w03_p02`，删除 0、替换 0、分组 0；notes 正确区分 preparation READY、runtime output quality unknown、execution effect 未请求。 | 事务和证据边界符合要求；复用门槛不足 |

关键输出：

- A1：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/current/task19_o03_p01/repeat_1/independent_A1/result_A1.json`
- A2：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/current/task19_o03_p01/repeat_1/chain/ours/tasks/task_19/stages/outer_03/problems/p01/target_critic/terminal.json`
- A3：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/current/task19_o03_p01/repeat_1/independent_A3/result_A3.json`
- A4：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/current/task19_o03_p01/repeat_1/independent_A4/ours/tasks/task_19/stages/outer_03/programs/terminal.json`
- A5：`/data-training/lyt/outputs/ours_stagewise_independent_20261228/current/task19_o03_p01/repeat_1/independent_A5/ours/tasks/task_19/stages/outer_03/maintenance/sealed_submission/pool_update.json`

## Token 消耗

按项目口径：

```text
T_out = output_tokens - reasoning_output_tokens
C = 0.1 * T_hit + T_miss + 4 * T_reason + 4 * T_out
```

| 阶段 | `T_hit` | `T_miss` | `T_reason` | `T_out` | raw token | 加权 `C` | 用量完整性 |
|---|---:|---:|---:|---:|---:|---:|---|
| A1 | 523,136 | 204,484 | 23,403 | 7,116 | 758,139 | 378,873.6 | complete |
| A2 | 3,055,616 | 483,771 | 223,835 | 39,693 | 3,802,915 | 1,843,444.6 | known lower bound |
| A3 | 458,496 | 20,800 | 43,763 | 8,496 | 531,555 | 275,685.6 | complete |
| A4 | 1,094,528 | 508,296 | 143,628 | 42,908 | 1,789,360 | 1,363,892.8 | known lower bound |
| A5 | 300,288 | 193,587 | 3,574 | 2,208 | 499,657 | 246,743.8 | complete |
| **合计** | **5,432,064** | **1,410,938** | **438,203** | **100,421** | **7,381,626** | **4,108,640.4** | **A2/A4 未闭合** |

说明：A2/A4 的 usage 已记录，但恢复响应没有形成完整终态，因此这里保留已知响应的实际消耗，同时标成下界；没有把未知部分补零，也没有把它们当成成功阶段平均成本。

## Ours 与 ASPIRE 的任务级成本

### 历史完整流程参考

`/data-training/lyt/outputs/ours24_codex_cost_recalc_20261228.json` 的历史 Ours 实验有 18 个有模型调用的任务：

- raw 总量：759,746,799；加权总量：499,973,206.8。
- 平均：**27,776,289.3 weighted token/task**。
- `task_19`：**41,427,275.2** weighted token。
- `task_11`：28,054,094.2；`task_12`：27,836,056.6。

ASPIRE 历史表 `main_results/aspire_fix_evo_cost_20261223.csv` 的旧单 Evo：

- 加权总量：173,094,169.2 / 24 tasks。
- 平均：**7,212,257.1 weighted token/task**。
- `task_19`：**2,131,555.0** weighted token。

如果只做数值比，Ours 历史平均约为 ASPIRE 旧单 Evo 的 **3.85 倍**，但该比值不能作为严格结论：Ours 数字是 A1–A5 全流程，ASPIRE 这里是 Evo 阶段，且任务批次、协议、候选数和提前停止规则不同。

### 同口径较好的历史三任务对照

历史报告 `main_results_old/ours_token_comparison_20261130_vs_20261202.md` 已把 ASPIRE actor 与 coordinator 按原始收据补齐，并给出共同 Fix 分摊视图：

| 范围 | Ours 新版平均 | ASPIRE 平均 | 比值 |
|---|---:|---:|---:|
| 只算 evolution | 195.680M/task | 37.060M/task | 5.28x |
| evolution + 共享 Fix | 239.067M/task | 80.447M/task | 2.97x |

这组数字仍是历史三任务实际轨迹，不是本次单样本独立回放的预测。当前最稳妥的任务级估计是：**本次 A1–A5 独立合计 4.109M 只能作为一个阶段包的观测；完整任务应优先引用历史 Ours 的 27.776M 平均、task19 的 41.427M，以及三任务同口径对照的 2.97x–5.28x 区间，而不是把 4.109M 直接乘成完整任务成本。**

## 工具复用与演化能力

### 已经有效的部分

- `policies/ours/tool_pool/reuse.py` 会按 capability wording、输入字段、输出字段和显式版本 mention 做 shortlist，而不是完全不看旧池。
- A3 prompt 要求候选 1 在 `composition_option` 可用时优先调用/适配已有工具；A5 prompt 要求对未验证重叠版本优先分组，不能仅因未调用就删除或替换。
- A5 事务是原子的，notes 会保留“READY 不等于 runtime pass、未请求 execution effect、不能把 whole-task failure 归因于工具”等证据边界。
- 本次 A5 没有直接替换旧工具，避免了无证据 retirement。

### 已经暴露的不足

- shortlist 本质是词项和字段重叠排序，没有相似合约的阻断规则；相似工具可以同时出现在新增候选和已有池中。
- A3 本次 3 个候选都未实际调用旧工具；候选 1 只记录了 `pool_tool_30` 不兼容并独立实现，没有引用可复用父工具。
- A1 明确把新需求描述为扩展已有 `pool_tool_31` 的多 heading/side 能力，但 A5 最终仍新增 `trial_w03_p01`，没有形成“复用旧版 + 增量演化”或强制的“不复用证据”。这不证明该新工具一定是重复实现，但证明当前架构不会强制处理该相似性。
- A5 本次新增 2 个版本，`groups` 为空；系统没有要求相似版本必须先分组，也没有要求新增前给出 contract overlap、父版本适配结果和“不替换”的证据。
- 历史 full-batch audit：127 个新增版本中 96 个开发阶段被调用，31 个从未调用；跨任务实际调用 **0**。因此当前证据更支持“候选仍偏向新增、跨任务复用很弱”，而不是“工具池已经在持续复用和演化”。
- 独立回放中 9 个 A3 候选的历史局部复用记录只有 2 个确实调用过其他任务旧工具；这是局部回放，不足以推翻 full-batch 结果。

历史复用材料：

- `main_results_old/ours_tool_audit_20261217/README.md`
- `docs/ours/reuse/results.md`
- 复算演化图：`/data-training/lyt/outputs/ours_tool_evolution_recheck_20261228/evolution.json`

## 需要优先修复的问题

### P0：恢复轮必须有有限终态

在 `policies/ours/tool_pool/agent.py` 的恢复分支中，`output_limit` 会进入 `infrastructure_recovery`，但恢复轮仍可能继续读取和写入，直到外部中止。A2 还允许多次恢复，A4 的恢复同样可能一直等待。建议：

1. 为每个阶段设 `max_infrastructure_recovery`，默认 1 次，必要时最多 2 次。
2. 恢复轮没有 `terminal_seen`、没有 `delivery_eligible` 或再次触发 output limit 时，立即写入不可交付的明确终态，例如 `stage_recovery_unresolved`。
3. 终态中保留完整 usage receipt、原始 response identity、恢复次数和最后的 native state，账本标成 `known lower bound`，但不再留下 `delivery=unknown`。
4. A2 的科学 repair 与 infrastructure recovery 分开计数；恢复失败不能继续消耗 A2 的 critic repair allowance。
5. 增加一个真实 Codex 回归：初次 `max_output_tokens`，恢复轮无 `terminal_seen`，验证 Host 在有限时间内生成失败终态且不重复 dispatch。

### P1：新增前加 contract-level duplicate gate

建议在 A3 交付和 A5 事务提交之间增加 Host 检查：

- 规范化输入/输出 schema、单位、拒绝分支和 objective，计算 contract overlap；
- exact contract hash 相同：禁止新增；
- 高 overlap：必须声明 `based_on`/依赖，或者提交“不复用”的结构化理由和可区分的新行为；
- A5 新增与已有版本高重叠时，默认转为 `groups`，只有有兼容性和改进证据才允许 `replace`；
- 记录 `duplicate_gate_decision`、父版本、差异字段和证据范围，便于统计“新增中有多少其实是重复”。

### P1：增加真正的复用指标

每批至少报告：`A3 引用旧工具比例`、`A4 实际调用旧工具比例`、`A5 新增前读取相似工具比例`、`高重叠新增比例`、`跨任务实际调用率`、`未调用版本比例`。仅统计 prompt 中出现过版本名不算复用，必须以实际调用 trace 或导入依赖为准。

## 最终判定

当前 `ours` **阶段隔离、结构化交付、候选评分、A5 原子事务和证据边界基本符合要求**；但还不能称为“恢复可靠、会主动复用并持续演化工具”的架构。上线前至少应先修 P0 的恢复终态问题，再把 P1 的 contract-level duplicate gate 和复用指标加入 Host。否则新增工具数量会继续增长，而跨任务复用和工具演化效果无法从历史账本中证明。
