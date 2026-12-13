# A1/A2/A3 脚本编排实验结果

本轮已修改生产代码并完成真实模型阶段回放，未启动完整机器人测试。费用预测进入目标范围；最新A3选中候选的正式评分和独立检查均通过。严格的全流程自主质量尚不能宣布完全达标：旧A2合同仍有原因优先级歧义，A2最后修复只有CPU/真实代码回放验证。发现的问题已做针对性修正与回放，修正副本不等于模型自主成功。归档根目录：

```text
/home/lyt/benchmark_new/My_Project/Ours_Scripted_Stages_Experiment_20261212/
```

## Token 与完整任务预算

所有数值均为 provider input+output，包含失败、修复、压缩；cache和reasoning是子项，不重复计费。下表单位为百万token，每个A3阶段含三个候选。

| 阶段/版本 | 各次阶段消耗 M | 均值 M | 已观察最大值 M |
|---|---:|---:|---:|
| A1（H4） | 0.668, 0.808 | 0.738 | 0.808 |
| A2（H7） | 2.008, 1.111 | 1.559 | 2.008 |
| A3（H9） | 0.299, 0.293 | 0.296 | 0.299 |

与同源历史记录的描述性比较：A1下降约89.4%，A2下降约76.7%。代码/提示有变，这不是同版本随机配对结果；A3合同不同，不计算严格配对降幅。旧H0原合同A3的9.47万token单独留档，不拿它冒充最新合同的消耗。所有版本开发阶段合计 25.811 M token，详见 combined_usage_summary.json（合并主目录和H8/H9子目录），包含失败与返修；不是只有最后表格中的运行费用。

以 Task12 ASPIRE完整任务70.790M为参考，双方共同计入历史Fix41.327M。A4/A5仅沿用历史单次3.392M/1.596M，不冒充新测。使用历史调用数与默认上限两种情景，分别给均值和已观察最大值投影：

| 调用情景/估计 | 完整任务预计token | 相对ASPIRE完整任务 | 加17.104M规划修复余量后 |
|---|---:|---:|---:|
| historical / mean | 83.24 M | 1.176× | 1.417× |
| historical / maximum | 86.75 M | 1.225× | 1.467× |
| default_ceiling / mean | 106.66 M | 1.507× | 1.748× |
| default_ceiling / maximum | 113.87 M | 1.609× | 1.850× |

目标为2–3倍，低于2倍同样符合降耗目标。上述是跨阶段工程预测，不能代替完整任务实测，也不能把单样本最大值当未来严格上界。完整计算及预算口径见 `budget_projection.json`。

## 质量与稳定性

| 最新验证 | 通过数 | 具体记录 |
|---|---:|---|
| H4 A1 r1 | 6/6 | independent_checks/A1/H4_r1_review.json |
| H4 A1 r2 | 6/6 | independent_checks/A1/H4_r2_review.json |
| H7 A2 r1 | 37/37 | independent_checks/H7_r1.json |
| H7 A2 r2 | 36/36 | independent_checks/H7_r2.json |
| H9 A3 r1 | 60/60 | independent_checks/H9_r1_candidates.json |
| H9 A3 r2 | 57/57 | independent_checks/H9_r2_candidates.json |

两条H7链各3个候选均通过48个正式case（score1/READY），但独立检查分别51/54和48/51：6个候选都漏做四元数归一化。另有H7 A2r1在返修时退回custom critic，比较容差和已保存设置略有差异；37个一般探针通过，补充的严格容差边界仅1/2。这些失败都计入质量结论。

修正副本/实际payload回放结果（不是新的接受epoch或自主模型成功）：

| 修正 | 通过数 | 记录 |
|---|---:|---|
| H6 A2 r2 | 32/32 | independent_checks/repairs/H6_r2/independent_check.json |
| H7 A2 r1 comparator | 39/39 | independent_checks/repairs/H7_r1_comparison/independent_check.json |
| H7 A3 r1 | 60/60 | independent_checks/repairs/H7_r1_candidates/independent_check.json |
| H7 A3 r2 | 57/57 | independent_checks/repairs/H7_r2_candidates/independent_check.json |
| H8 A3 r1 contract clarification | 21/21 | independent_checks/repairs/H8_r1_candidate_03/independent_check.json |
| H8 A3 r2 state table | 100/100 | independent_checks/repairs/H8_r2_candidate_03/independent_check.json |

最新H9的6候选独立检查共117/117，第二份合同另有81种起止状态组合×3候选=243/243。五个候选正式48/48；第一份第三候选正式29/48，属于旧合同原因优先级歧义，未被选中。两个最终选中候选均正式48/48且独立通过。读取调用从H8的16/9次降为3/2次，读取错误从各3次降为0，压缩从2/1次降为1/0次。

主代码已支持原比较参数自动复用并阻止悄悄切换比较实现，22项CPU回归通过；A3提示明确归一化与零范数处理。H8随后直接复用H7两份已接受A2合同，各做一次独立A3模型回放，完整输入与原critic保持冻结；新生成候选的定向检查并非全部通过；两个选中候选和四个READY候选均独立通过，两个第三候选被正式评分降级。具体见final_A3_verification/README.md。这两个A3来自不同的公开I/O合同，不冒充同一合同的重复。A2最后的Host参数复用小修以22项CPU和实际代码39/39回放验证，未再做新的完整A2模型阶段。 H9在同样两份冻结合同上复测读取指导及状态表示修改，选中候选独立检查通过，全部候选未全部通过；见final_A3_read_guide_verification/README.md。成本表使用H9，H8费用仍计入开发总账。

H8 A3的全部候选独立检查为60/60和42/57；最终选中候选分别20/20、19/19，正式均48/48。第一份第三候选的正式29/48源于未公开的原因优先级，属于合同说明不足；第二份第三候选正式37/48、独立4/19为状态映射错误。新合同澄清副本21/21、状态映射修正副本100/100均单独留档。

H8 A3费用明显回升，响应数20/12、压缩2/1；前轮H7为4/2响应且无压缩。每轮各3次无效读取请求，加上重复读取使成本上升；初始brief字节相同，不能仅归因于提示修改。当前已补充样本字段层级、历史ID用途、按需批量读取，以及A2原因优先级、A3从目标状态生成查表类别的指导。读取指导与状态表示的模型复测见H9；A2原因优先级说明未重跑完整A2模型阶段，合同澄清副本另行验证。

H8 A3均值约0.987M，超过2倍预算的阶段优选0.668M；最高1.178M略超3倍阶段分配1.140M。该轮整任务投影仍在2–3倍范围，但不能声称每个阶段所有观测均达标。最终预算使用上表最新版本。

H9两次完整A3均低于2倍预算的阶段分配；A1/A2均值也低于对应优选分配。A2最高2.008M略高于2倍优选2.005M，但仍低于3倍分配3.421M。按默认调用上限并加入规划余量，最终预计为ASPIRE完整任务的1.748–1.850倍。

本轮费用和针对性修复验证均有记录；原始H7失败继续保留，不能把本轮局部通过当成完整机器人成功率。

A1用脚本汇总实际已读样本并保留单位；抽查不把消费者收益假说当成已证明物理原因。A2由Host负责递归数值/null/枚举/结构比较，模型保留独立期望、适用范围和科学容差。A3沿真实A2合同交付三候选，正式48例评分与独立几何/边界探针分开记录。完整正式结果及所有候选见 `quality_summary.json` 和 `results/`。

H6第二次虽通过自测与接收，独立检查仅25/28，并遗漏每个量的原因字段、缺少物理半径可识别依据；没有接续这份原设计的A3。修正副本与H7新模型复验分开保留。

A2自测保留，由脚本自动运行1–5例并保存可信收据；A1只做结构/引用检查，A3使用正式执行评分，不新增Agent自测。实际自测拦住过直接输出解包错误和 `position_world`/`target_position_world` 混用；取消它会把可立即发现的错误推迟到A3。少量自测也确实漏过零位移、闭合空夹爪与半角导数问题，因此独立检查必不可少。失败和修复副本没有覆盖原交付。

工程恢复修复：展示用的stage_workflow不再造成科学准备能力错拒；load_state同时恢复原准备绑定，正式评分发现critic错误时可进入既有修复路径。源文件hash、输入身份、工作区/root绑定和冻结运行时检查继续保留。真实旧状态只读恢复48case验证见 `validation/resume_real_after_restore.json`。

## 文件夹内容

- `ANALYSIS.md`：公开调用、输入占比、自测取舍及ASPIRE/上下文解释。
- `DESIGN.md`：两个工具、Host落盘/准备/比较、自测保留范围及兼容模式。
- `REPRODUCE.md`、`manifest.json`、`checks/`：冻结版本、输入身份、运行命令和检查凭据。
- `deliveries/`、`stage_records/`、`self_test_receipts/`：接受交付、所有公开工具动作、失败尝试和可信自测。
- `independent_checks/`、`QUALITY.md`：独立期望、质量缺陷、修复副本及检查器纠错。
- `combined_usage_summary.json`、各目录的`usage_summary.json`/`cost_breakdown.json`、`context_comparison.csv`：完整费用、调用/压缩与公开动作关联。
- `source/`、`validation/`：源码patch及CPU/实际运行成功和失败日志。
- `file_audit.json`：文件大小和SHA256；单文件严格小于100MB。

本轮固定128K/104857验证编排收益。此前64K对照从150次调用/4次压缩变为312次/32次，总token反而增加25.63%；降低容量不等于总量下降。64K/32K后续应在这套流程上做配对，不能把本轮结果当成已验证的小上下文收益。

新流程配置为 `ours.stage_workflow=scripted_v1`，本轮所有模型臂已显式启用；生产defaults保留files兼容路径。最新主代码为 `3682be20f06243141e1cf33a3b9ff0aa2d5d3874`。全任务测试尚未启动。
