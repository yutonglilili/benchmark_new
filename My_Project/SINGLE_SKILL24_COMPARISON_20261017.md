# 单 skill 24任务：Cap-X、Fix、ASPIRE 与 Ours 对比

记录日期：2026-10-17 03:44 CST。比较数据快照：2026-10-17T03:34:18.862862+08:00。项目根目录：`/home/lyt/benchmark_new/My_Project`。

本文件保存逐任务成功率、token与时间统计、原始结果位置，以及后续分析需要检查的证据。只读取已有结果，没有重新调用模型或启动仿真，也没有修改正式 Cap-X/ASPIRE 或本批 Ours 的实验数据。

**补充核验：这些成功率属于不同评测条件下的历史记录，不能作为同条件的方法排名。** 逐episode核对原生 `env_cfg.json` 后，确认相机分辨率发生了变化，而不仅是相同代码在相同环境下随机波动。此前只称为“Fix基线漂移”不够准确。

| heldout数据 | 原生头部相机分辨率及次数 |
|---|---|
| Cap-X | 640×480：192次 |
| ASPIRE原Fix | 640×480：191次；另1次缺少完整原生配置 |
| ASPIRE Evo | 640×480：88次；160×120：104次 |
| Ours配对Fix | 160×120：192次 |
| Ours最终策略 | 160×120：192次 |

粉碗seed9还存在明确的实际耗时决策差异：相同Fix前两段导航结束时的机器人位姿完全相同，但两段导航总耗时由约149.3秒变为162.4秒。代码用 `time.monotonic()` 测量导航速度，并据此决定是否访问第三观察点。按原生轨迹近似重建，原测剩余约109.95秒、所需约109.35–109.56秒，继续前往；复测剩余约112.91秒、所需约113.93–114.13秒，跳过并在第二观察点扫描。因此，负载和服务延迟可以通过策略的真实时间判断改变动作序列。这不证明整个6/8→0/8差异全由计时或分辨率导致，也没有测得固定环境下的随机波动幅度。

完整配置计数、计时重建及来源SHA256见 [evaluation_condition_drift_20261017.json](outputs/histroy/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/audit/evaluation_condition_drift_20261017.json)。表中原始成功率和成本保持原值；后续正式比较须统一运行版本、相机/服务/资产和预算口径，并检查同条件重复性。

## 1. 三种架构的结果目录

Fix 是 ASPIRE 的基础策略生成阶段，不是第四套独立架构。Ours 复用了这批 Fix 源码；24份复制源码与正式 ASPIRE 对应源码的 SHA256 已核对一致。

| 架构 | 实验根目录（相对项目根目录） | 实际任务数据目录 | 总结入口 |
|---|---|---|---|
| Cap-X | `outputs/capx_single_skill24_qwen8_20260924` | `run/capx/{task_id}/` | [FINAL_REPORT.md](outputs/capx_single_skill24_qwen8_20260924/FINAL_REPORT.md)、[SUCCESS_TABLE.md](outputs/capx_single_skill24_qwen8_20260924/SUCCESS_TABLE.md)、[capx-state.json](outputs/capx_single_skill24_qwen8_20260924/run/capx-state.json) |
| ASPIRE / Fix | `outputs/histroy/aspire24_single_skill_20261001_goal03` | `aspire/tasks/{task_id}/` | [report.json](outputs/histroy/aspire24_single_skill_20261001_goal03/aspire/report.json)、[state.json](outputs/histroy/aspire24_single_skill_20261001_goal03/aspire/state.json) |
| Ours | `outputs/histroy/ours_single_skill24_privileged_20261014_0058` | `revisions/033_package_target_admission/ours/tasks/{task_id}/` | [CURRENT_STATUS.md](outputs/histroy/ours_single_skill24_privileged_20261014_0058/CURRENT_STATUS.md)、[benchmark_summary.json](outputs/histroy/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/ours/benchmark_summary.json)、[state.json](outputs/histroy/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/ours/state.json) |

**本次 Ours 的有效实验根目录是 `/home/lyt/benchmark_new/My_Project/outputs/histroy/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission`，统计只使用033，不遍历其他revision。**

ASPIRE 使用2026-10-01完整24任务批次，与 Ours 的 Fix 来源一致。`outputs/histroy/aspire24_single_skill_20261007_160417_closeout40/` 是另一批有流程失败的实验，本表没有把其中20项完成结果拼进来。Cap-X 使用2026-09-24批次，Ours 使用2026-10-14启动、10-17完成的033调试续测。

### 保存的模型、并发和预算配置

以下抄自各批次保存的 `resolved.json`，仅代表该文件中的配置；这些实验存在修复续跑，不能据此推断整个历史始终使用同一并发设置。实际时段仍应结合原生日志和续跑记录核对。

| 项目 | Cap-X | ASPIRE | Ours |
|---|---|---|---|
| 主模型 | Qwen3.8-27B-FP8 / medium | 同左 | 同左 |
| 保存的模型端点数 | 8 | 6 | 6 |
| 保存的GPU配置 | GPU 0、1、2、7 | GPU组 `[3] [7] [4] [1] [2,0] [5,6]` | GPU组 `[1] [4] [2] [6] [7] [3]` |
| 保存的worker配置 | 每GPU 8 worker | 每任务8 worker | 每任务4 worker |
| 单skill执行预算配置 | 300秒 | 300秒 | 300秒 |
| 方法预算/阶段 | 每episode多轮在线生成与执行 | Fix最多3轮；Evo目标5代、每代8候选 | 已继承Fix；外循环最多5轮；实际候选与四seed记录见机制审计 |
| 是否为全程单一版本正式对照 | 不应据此假定；保留续跑历史 | 修复续跑批次 | 明确属于保留历史结果的混合版本调试批次 |

配置来源：[Cap-X resolved.json](outputs/capx_single_skill24_qwen8_20260924/run/resolved.json)、[ASPIRE resolved.json](outputs/histroy/aspire24_single_skill_20261001_goal03/resolved.json)、[Ours resolved.json](outputs/histroy/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/resolved.json)。同为“300秒”不等于计时起点和模型预加载范围一致；这些应作为Fix基线漂移分析的一部分，而不是自行假定已完全统一。

### 每个任务应去哪里取数

以下路径分别相对上表各自实验根目录；`{task_id}` 使用完整任务名，例如 `task_35_open_microwaveA`。

| 数据 | Cap-X | ASPIRE / Fix | Ours（相对033） |
|---|---|---|---|
| 任务与seed结果 | `run/capx/{task_id}/Qwen3.8-27B-FP8/seed_{9..16}/benchmark_results.json` | `aspire/tasks/{task_id}/report.json` 中 `heldout.fix/evo`、`selected_result` | `ours/tasks/{task_id}/report.json` 中 `heldout`、`selected`；`selected_result.json` |
| 原始执行证据 | 上述seed目录的 `tool_trace.jsonl`、`tool_trace/`、`bounded_rounds.json`、trial目录 | `fix-stage2/`、`evo-stage2/`、`validation/` 内seed/attempt目录；优先跟随trial的 `native_result` | `executions/heldout/`、`executions/validation/` 的seed/attempt目录；优先跟随trial的 `native_result` |
| 代码、候选与选择 | trial代码及 `bounded_rounds.json` 的轮次信息 | `development/fix_code.py`、`evo/evosearch_best_code.py`、`evo/selection.json`、`evo/iter_00..04/` | `bundles/{version}/bundle.json`、`rounds/001..005.json`、`sessions/`、`offline/` |
| 模型token与推理记录 | `run/capx/{task_id}/seed_{9..16}/harness-requests/*/response.json` 及 `response.events.jsonl` | `aspire/tasks/{task_id}/actors/{fix,evo}/turn_*/response.json`；另有 `aspire/actors/coordinator/` 的技能晋升 | `ours/tasks/{task_id}/actors/*/turn_*/response.json` 及事件日志；`model_stages/` 记录阶段状态 |
| 技能库 | 本表按在线episode运行统计，不虚构离线技能库训练成本 | `aspire/skill-library/`、`aspire/promotions/` | `ours/skill-library/working/`、任务的 `skill_library_update.json` |

## 2. 成功率与统计口径

- 每项任务均使用evaluation/heldout seed **9–16，共8次**；成功以 `task_completed` 为准。`execution_success` 只表示代码执行完成，不能当作任务成功。
- 开发seed为1–4，验证seed为5–8；不能混入本表测试成功率。24项均为8次，所以任务宏平均与全部192次的微平均相同。
- **Fix原测**：ASPIRE原批次的Fix测试结果。**Fix复测**：Ours同批对相同Fix代码重新测试。两列都保留，不能把重测产生的差异归因于Ours演化。
- **ASPIRE Evo**：独立Evo分支的测试成绩，不按测试集挑较高者。**Ours**：按本方法筛选后实际采用的最终策略，允许保留Fix。
- ASPIRE按验证集最终选回Fix的两个任务：任务15由Evo的7/8改为最终6/8，任务25由Evo的2/8改为最终3/8；最终总体仍为89/192。Excel同时保存Evo分支和最终选择两种口径。
- ASPIRE原Fix任务05的seed12只有正式控制器 `policy_timeout` 失败记录，没有完整原生结果文件。本表沿用原报告将其计为失败并保留在8次分母中，未冒称该条已原生核验。

## 3. 逐任务结果与token

成功率单位为%；token单位为 **M=1,000,000 token**，是累计输入加输出，输出包含思考。Fix token包含基础策略训练及技能晋升；ASPIRE/Ours token列是继承Fix后的**额外演化**开销，尚未加上共同Fix成本。token均为已测得的下界，完整整数与缺测数见CSV。

| 任务 | Cap-X成功率 | Fix原测 | ASPIRE Evo | Fix复测 | Ours | Cap-X token/M | Fix token/M | ASPIRE新增/M | Ours新增/M |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 01 香蕉→盘子 | 25% | 0% | 62.5% | 0% | 37.5% | 13.68 | 13.96 | 21.00 | 27.60 |
| 05 可乐→篮 | 12.5% | 37.5% | 75% | 75% | 87.5% | 11.98 | 0.85 | 22.61 | 6.29 |
| 07 杯子→开放柜 | 25% | 0% | 0% | 0% | 0% | 10.78 | 15.55 | 34.59 | 28.71 |
| 15 芬达→篮 | 0% | 75% | 87.5% | 87.5% | 62.5% | 17.63 | 7.88 | 37.59 | 29.24 |
| 16 碗→篮 | 25% | 0% | 25% | 0% | 12.5% | 12.48 | 4.67 | 27.81 | 13.22 |
| 19 杯子→抽屉 | 0% | 0% | 0% | 0% | 12.5% | 15.77 | 11.86 | 24.02 | 14.58 |
| 21 开抽屉A | 12.5% | 75% | 100% | 100% | 100% | 9.36 | 11.36 | 25.46 | 5.39 |
| 23 开抽屉B | 12.5% | 0% | 0% | 0% | 0% | 11.51 | 9.33 | 12.08 | 27.30 |
| 25 开空气炸锅 | 50% | 37.5% | 25% | 25% | 37.5% | 3.82 | 6.83 | 36.66 | 18.77 |
| 26 关抽屉A | 75% | 100% | 100% | 100% | 100% | 1.82 | 4.75 | 30.51 | 7.58 |
| 28 关抽屉B | 75% | 100% | 100% | 100% | 100% | 3.09 | 6.74 | 23.58 | 5.19 |
| 30 关空气炸锅 | 50% | 62.5% | 100% | 100% | 100% | 1.71 | 15.57 | 29.81 | 5.72 |
| 31 开门A | 0% | 0% | 0% | 0% | 0% | 7.90 | 9.00 | 35.27 | 65.37 |
| 33 开门B | 0% | 0% | 0% | 0% | 0% | 8.87 | 20.80 | 25.97 | 20.88 |
| 35 开微波炉 | 0% | 0% | 0% | 0% | 0% | 4.11 | 14.55 | 28.39 | 91.96 |
| 36 关门A | 62.5% | 12.5% | 12.5% | 12.5% | 37.5% | 4.13 | 13.60 | 27.14 | 53.16 |
| 38 关门B | 50% | 75% | 75% | 50% | 50% | 2.43 | 9.85 | 22.99 | 16.85 |
| 40 关微波炉 | 62.5% | 12.5% | 50% | 50% | 62.5% | 9.16 | 28.15 | 26.15 | 40.76 |
| 41 导航至微波炉 | 62.5% | 100% | 87.5% | 12.5% | 100% | 1.81 | 0.69 | 15.27 | 9.96 |
| 42 导航至苹果 | 87.5% | 87.5% | 100% | 12.5% | 37.5% | 1.03 | 1.66 | 14.52 | 13.14 |
| 43 导航至餐桌抽屉 | 25% | 0% | 0% | 0% | 50% | 2.58 | 5.62 | 11.06 | 15.23 |
| 44 导航至抽屉中苹果 | 62.5% | 100% | 12.5% | 12.5% | 87.5% | 2.78 | 6.44 | 43.03 | 16.14 |
| 47 导航至餐桌苹果 | 0% | 0% | 0% | 100% | 100% | 15.16 | 11.03 | 27.81 | 4.43 |
| 48 导航至粉碗 | 62.5% | 75% | 100% | 0% | 0% | 9.45 | 5.54 | 28.53 | 37.45 |
| **总体成功率／累计token** | **34.9%** | **39.6%** | **46.4%** | **34.9%** | **49.0%** | **183.06** | **236.29** | **631.84** | **574.91** |
| **成功次数** | **67/192** | **76/192** | **89/192** | **67/192** | **94/192** | — | — | — | — |

Ours相对ASPIRE Evo历史结果多5次成功，约增加2.6个百分点；相对本批配对Fix多27次成功，约增加14.1个百分点。这是两个不同基线，不能混为同一项增益。

## 4. token、请求次数与耗时

| 费用范围 | 输入token/M | 输出token/M | 合计token/M | 请求记录数 | 累计Agent小时 | 输入/输出缺测请求数 | 摘要请求数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cap-X在线评测 | 154.15 | 28.91 | 183.06 | 11,563 | 225.75 | 251 / 251 | 0 |
| Fix训练及技能晋升 | 230.84 | 5.44 | 236.29 | 3,433 | 52.08 | 24 / 24 | 95 |
| ASPIRE额外演化 | 618.61 | 13.22 | 631.84 | 8,829 | 127.60 | 43 / 43 | 280 |
| Ours额外演化 | 562.57 | 12.34 | 574.91 | 8,222 | 97.23 | 41 / 41 | 232 |

- 加共同Fix训练成本：**ASPIRE 868.13M token；Ours 811.20M token**。这是从共同起点计入Fix一次的核算口径，不表示本次Ours又重新支付了Fix训练费用。
- Cap-X费用发生在8个测试episode的在线推理中；Fix训练出可复用策略，ASPIRE/Ours额外费用主要发生在训练与演化阶段。最终冻结策略执行不再调用Qwen生成代码；仍可能调用感知服务。不能直接把这些不同阶段费用当作等价的在线推理成本。
- 输入token是各请求累计的prompt token，重复上下文也累计，不是单次上下文最大长度。只取供应端wire usage或已报告的SDK计数，不用字符数/估算token补缺。
- 输出token已经包含思考，不能再加一遍reasoning token。Cap-X没有可靠的思考token独立拆分，统计中的已知reasoning为0不代表没有思考开销。
- 请求数是保存的请求/接收记录数，包含错误、重试、中断及摘要请求，并非全部成功完成的调用。缺失usage的请求开销未知，不按零计算。
- 累计Agent小时是各次调用耗时之和，含工具、等待和准备；并行调用会重叠，不能作为整批墙钟时间或纯GPU推理时间。缺少最终响应的调用无法完整恢复耗时：Cap-X14次，Ours1次。
- SAM3、Contact-GraspNet、Molmo等感知服务的开销没有可比的统一token计数，未纳入上表。没有据此估算人民币/美元费用。

### 历史记录的覆盖边界

- ASPIRE的all-recorded成本包含任务44在注册归档中的废弃Evo分支；retained与all-recorded在 `per_task_token_details.csv` 中分开。原报告保留分支总计844.13M token，加入该归档后为868.13M，不能混用两种范围。
- Ours只统计当前033的内、外循环真实调用，包括现存失败/中断与最后强制结束的剩余会话；不包含此前已删除的废弃Ours阶段实验，也不包含独立接口探测、资产优化和维护脚本的其他模型开销。
- Cap-X已登记但当前缺失的3处重试历史路径如下，其费用无法从现存最终结果恢复：

  - `/home/lyt/benchmark_new/My_Project/outputs/capx_single_skill24_qwen8_20260924/run/history/resume_20260924-015950_d1e4eba6`
  - `/home/lyt/benchmark_new/My_Project/outputs/capx_single_skill24_qwen8_20260924/run/history/resume_20260924-060800_5bd32465`
  - `/home/lyt/benchmark_new/My_Project/outputs/capx_single_skill24_qwen8_20260924/run/history/resume_20260924-121925_4655918b`

因此183.06M、236.29M、631.84M、574.91M应理解为各自上述范围的**已记录消耗下界**，不能宣称是所有历史花费的精确完整总数。

## 5. 已有的Ours机制数据与证据

以下证据路径相对本次Ours的033根目录；表中数字来自已保存审计，不用“配置写了”替代“实际执行过”。

| 分析维度 | 已确认数据 | 主要证据 |
|---|---|---|
| 全部任务是否进入内外循环 | 24/24；包括5个初始Fix已4/4成功的任务 | `audit/actual_all_task_mandatory_search_entry.json` |
| 特权信息是否被Agent实际读取 | 24/24有读取证据；仅说明访问发生，不能直接说明有效 | `audit/actual_all_task_teacher_data_access.json`、`audit/actual_privileged_reader_markers.json` |
| 接口可用性与错误类型 | 7类接口有成功读取证据；`get_joint_position`没有成功样本，独立关节原生坐标明确不可用；其他不可用记录区分错误ID、未采集信息和原生限制 | `audit/privileged_unavailable_query_classification.json` |
| 候选离线测试是否完整 | 102个回放评价版本中98个通过结构检查，均有各自四seed原生配对；核对784份原生结果、7264份实际包文件；4个结构拒绝 | `audit/actual_candidate_native_completeness.json` |
| seed与外层筛选 | 472组完整开发队列都使用seed1–4；54轮已完成外层决策按总体排名，无逐seed否决问题 | `audit/actual_development_trial_seed_coverage.json`、`audit/actual_controller_fidelity.json` |
| 内循环目标与工具范围 | 35个多模块候选版本，31个完成原生四seed配对；并未强制“每个tool只能优化一个单独动作” | `audit/actual_tool_target_scopes.json` |
| 学到的工具是否实际被调用 | 10项最终策略有结构变化的工具，10项在测试中实际调用；9项存在调用变化工具的成功episode | `audit/taskwise_teacher_tool_use_and_outcome_evidence.json` |
| 严格闭环状态 | 9/24通过；15项保留边界失败、维护中断等不完整记录，不能宣称24项都完成有效优化 | 同上；任务 `report.json` 中 `mechanism_acceptance` |
| 最终结果与实际代码 | 核对444份不同原生结果、2676份实际包文件；选中策略最终288条记录（验证96+测试192） | `audit/completed_native_delivery_latest.json`、`audit/final_selected_public_api_and_tool_use.json` |
| 运行时特权访问边界 | 检查的最终执行包不携带特权接口或快照；外层工作区没有特权读取器；训练handoff/lineage仍可保留教师诊断文字，不等同于通用信息流隔离证明 | `audit/actual_controller_fidelity.json`、`audit/skill_library_delivery_and_information_scope.json` |
| 代码异常、执行失败与任务失败 | 选中策略6条执行失败均为300秒策略预算终止；其余正常执行也可能任务失败。最后开微波炉测试0/8，其中seed15执行超时 | `audit/final_selected_execution_failure_classification.json`、`audit/microwave_open_final_policy_timeout.json` |
| 模型阶段限时与长任务 | 307个完成阶段均交付，最长47.01分钟；单阶段限时30+20分钟，整任务没有等价50分钟总上限；开微波炉46个有耗时阶段累计约13.6小时 | `audit/latest_completed_model_duration_context.json`、`audit/task35_stage_time_breakdown.json` |
| 边界修复返回规则 | 有效boundary_repair立即结束本轮剩余工具会话；第5轮上限后保留最佳并做最终评测/技能库更新；93项回归及真实流程核查通过 | `audit/boundary_return_deployment.json`、`audit/boundary_return_regression.log` |
| 技能库是否落盘 | 24份更新回执、24份完成学习记录、16个验证后可复用包，库约3.9MiB；失败任务记录发现，不冒充成功技能 | `audit/skill_library_delivery_and_information_scope.json`、每任务 `skill_library_update.json` |

碗任务唯一成功episode没有调用变化工具，不能将该成功归功于内循环工具。Ours相对同批Fix的逐任务结果为11提升、1下降、12持平；这一统计与“相对历史ASPIRE Evo”是不同的比较。

## 6. 后续实验分析需要保留与检查的数据

以下是后续分析清单，不表示这些问题已完成根因归因，也没有自动启动新实验或改变方法。

| 优先级 | 要分析的问题 | 应收集或对齐的数据 | 目前边界 |
|---|---|---|---|
| P0 | 同一Fix代码为何原测与复测差异大 | 逐seed成功与执行状态、24份公共Fix哈希、原生执行代码/依赖哈希、资产/seed文件哈希、相机配置、感知服务版本、导航初始化/预加载、策略/进程超时口径、原始API轨迹 | 已确认原Fix为640×480、本次Fix为160×120；粉碗seed9还因实际耗时速度估计跨过预算门槛而改变行动。历史结果不是同条件重测。各因素对全部任务分差的贡献、固定条件下的重复性仍待单独验证。 |
| P0 | 方法提升能否与评测环境变化分开 | 同一代码版本/资产/服务/预算下的配对Fix、ASPIRE最终策略、Ours最终策略；不能用测试结果再选最高策略 | 当前三批日期和实现版本不同，属于历史对比；Ours还是保留旧结果的混合版本调试批次。 |
| P1 | 特权信息是否真的指导候选修改 | 内循环实际工具调用命令与返回、查询实体ID、时刻/坐标系/单位、原生快照、修改前后源码、输出差异、候选与baseline四seed的execution ID及轨迹 | 读取数据、算法正确、工具被调用、任务成功、因果增益需要分别验证；不能只数API调用次数。 |
| P1 | 目标封装边界是否覆盖失败步骤的控制量 | 外层计划的input/output/owned_decisions、caller代码、边界修复请求、工具未被调用或无法控制的动作 | 开微波炉已出现位置工具不能改变夹爪朝向的边界问题；这不等于缺少资产真值，也不应靠人为限制Agent必须拆成一个动作一个tool。 |
| P1 | 哪些局部优化没有转化成整任务成功 | 工具输出/回放诊断、实际调用次数、上游抓取与停靠成功率、最终成功/失败、夹爪接触及前后物体位姿 | 局部几何误差改善与整任务成功率必须分开；不能把“到达停靠点”当成“放置完成”。 |
| P1 | token和时间集中花在哪些任务/阶段 | 每次请求input/output、摘要、未知usage、调用时间、排队、工具时间、外/内循环轮数、候选数、仿真回放次数、阶段起止 | 开微波炉额外91.96M且0/8，开门A65.37M且0/8，是高成本失败样本。现有边界早返回减少无效会话，但没有同条件前后成本消融。 |
| P1 | 感知、策略动作、框架与资产故障如何区分 | 公开API的原始输入输出/异常、点云/深度质量、可达性与规划错误、关节/TCP状态、接触信息、无接触前后位姿、资产关节参数 | 不把滑落都归为资产问题；无接触回弹要有直接证据。资产疑点单独写SIM_ASSET_ISSUES，不篡改任务失败标签。 |
| P2 | 测试集与特权数据是否泄漏 | 真正执行包的文件/依赖/权限、是否包含特权读取器或快照、是否按seed查表、handoff与lineage文字、技能库学习记录字段 | 当前运行时访问边界已有检查；教师推导出的训练诊断文字能传播，不能扩大为全信息流零泄漏证明。 |
| P2 | 资产优化是否影响接触与容器内部空间 | 视觉与碰撞几何、PhysX真实shape、质量/COM/惯量、摩擦/接触偏移、把手接触区域、内部射线/有限尺寸球扫掠、关节参数 | 有限采样通过不等于全部接触状态无空气墙；更不能把视觉AABB中心当唯一正确抓点。 |
| P2 | 存储为何大、哪些可优化 | 每任务逻辑/实际分配字节、JSON/NPZ/视频占比、相同inode/哈希、累计archive重复、每次原生执行与每候选增量大小 | 主因应按记录和重复证据分析，不能为省存档空间随意降低资产物理精度或删除仍有用的正式记录。 |
| P2 | 结果是否稳定且值得推广 | 多seed下重复测量、任务类别拆分、paired Fix对照、工具是否到达、教师辅助与公开数据单独优化的对照、同预算比较 | 现有8个测试seed不能自动证明差异显著；教师消融/与特权参考控制器的效果接近程度尚未由本表证明。 |

## 7. 资产与存储的独立记录

- 独立优化资产：`assets/geometry_optimized_20261016_v7/`；原生对照与复核：[ASSET_REVIEW.md](outputs/histroy/ours_asset_optimization_20261015/v7/ASSET_REVIEW.md)、[final_asset_review.json](outputs/histroy/ours_asset_optimization_20261015/v7/final_asset_review.json)。这批候选没有替换默认资产或主评测资产。
- 已完成34个原版/优化版IsaacSim场景对照、544seed/1104实体检查，45条质量/质心/惯量记录、99条接触参数记录、11组碰撞探针；视觉面减少18.03%，碰撞输入减少3.71%，600个原始文件哈希保持一致。
- 有限射线/球扫掠未发现优化新增的命中缺失；凸包顶点均值最大约17.5微米的评测几何差异仍保留。没有宣称全部抓取接触、全部内部路径或所有谓词逐位等价。
- 仿真资产/参数疑点统一记录在 [SIM_ASSET_ISSUES.md](SIM_ASSET_ISSUES.md)，将策略姿态、规划失败与资产问题区分开。
- 存储测量：[final_task_storage_measurement.json](outputs/histroy/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/audit/final_task_storage_measurement.json)。开微波炉实际约16.8GiB，对应正式ASPIRE约5.2GiB；累计archive和重复证据是重要增量。后续可采用单份不可变证据加轮次/会话引用，当前未为收尾临时改存档格式。
- 清理历史：此前仅清理60个废弃Ours目录共57.24GiB，另有约9.06GiB精确去重；没有据本报告清理正式ASPIRE、Cap-X或manual记录。磁盘空余是动态值，应重新用df读取，不把文档中的历史读数当实时状态。

## 8. 汇总文件、字段和复算入口

本次派生比较文件目录：`/home/lyt/benchmark_new/My_Project/outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017`。

| 文件 | 内容与用法 |
|---|---|
| [comparison.xlsx](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/comparison.xlsx) | 五个sheet：成功率、逐任务全部指标、token分范围明细、开销汇总、口径说明。 |
| [per_task_comparison.csv](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/per_task_comparison.csv) | 24行完整任务ID；原测/复测/Evo/最终选择的成功次数与百分比，token整数、请求数及累计Agent小时。 |
| [per_task_token_details.csv](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/per_task_token_details.csv) | 按task、method、phase、scope分组；retained与all_recorded分开，包含缺测和摘要请求数。 |
| [cost_totals.csv](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/cost_totals.csv) | 四个成本组成项的输入、输出、reasoning子集、缺测数、请求数、时间汇总。 |
| [per_seed_results.csv](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/per_seed_results.csv) | 逐方法逐seed的task_completed、execution_success、原生文件路径；唯一控制器超时证据不足项单独标记。 |
| [measured_model_requests.csv](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/measured_model_requests.csv) | 逐请求的input/output/reasoning、purpose、status、source、record_index、是否archive/event_only；旧版没有request_id的记录不伪造ID。 |
| [comparison.json](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/comparison.json) | 来源路径、完整表、公共Fix哈希、原生核验缺口、缺失归档、源文件SHA及response来源索引。 |
| [verification.json](outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017/verification.json) | 比较表分项求和、源报告token、Excel/CSV格式、922份来源文件未改变、24份共同Fix哈希等核验结果。 |

分析时优先使用的字段：`task`、`seed`、`task_completed`、`execution_success`、`aspire_validation_choice`、`ours_selected_version`、`input_tokens_known`、`output_tokens_known`、`total_tokens_known`、`input_usage_missing_requests`、`output_usage_missing_requests`、`compaction_requests`、`agent_hours_known`、`scope`、`archived`、`source`。`known`表示测得的和；不表示缺测已补齐。

复算脚本：[compare_single_skill_methods.py](scripts/reporting/compare_single_skill_methods.py)。默认指向上述三批固定数据，只写派生输出目录。

```bash
PYTHONDONTWRITEBYTECODE=1 /home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/reporting/compare_single_skill_methods.py --output outputs/comparisons/single_skill24_capx_fix_aspire_ours_20261017
```

重新运行会覆盖该派生比较目录中的同名表格，不会重跑任务或修改三套原实验记录。若要比较其他批次，应显式指定来源、核对任务/seed覆盖与计费范围，并使用新的输出目录；不能自动混入不完整批次。

本文件中的结论以当前已保留记录为边界。后续若补齐缺失usage、重测统一版本或切换资产，应另存新快照，并注明与本表差异，不能直接覆盖后丢失历史口径。

## 9. 正式重测前的全面审计（2026-10-17）


**当前结论：尚不具备直接启动三方法正式重测的条件。** 本轮确认26项问题/风险/验收条件，其中P0有15项、P1有11项；这些不是26个已证明导致失败的代码bug。已复现的生命周期缺陷、历史条件差异、方法口径选择和待原生验证的风险分别记录，不能混为同一种原因。完整证据见 [audit.json](outputs/benchmark_rerun_audit_20261017/audit.json)。

本轮没有启动新Isaac或Agent推理，没有修改共享实现、方法代码、仿真资产或历史原生结果。完成源码审查、历史原生配置/日志对照、CPU复现、回归、只读服务健康检查。

### 检查范围和实测结果

| 检查 | 本轮结果 | 证据 |
|---|---|---|
| 共享与方法源码语法 | 指纹540个文件，其中Python源码编译检查0错误；不等于无逻辑缺陷 | [源码指纹](outputs/benchmark_rerun_audit_20261017/inspected_source_fingerprint.json) |
| 主回归组 | 1272通过、6失败、5跳过、35个manual相关项不纳入本组；旧fix_pilot文件另有收集错误 | [主日志](outputs/benchmark_rerun_audit_20261017/cpu_regression.log)、[分项汇总](outputs/benchmark_rerun_audit_20261017/test_results_summary.json) |
| 资产/Cap-X补充CPU组 | 76通过、1跳过；与主组有重叠，不能简单相加为唯一测试总数 | [补充日志](outputs/benchmark_rerun_audit_20261017/asset_cpu_scoped_regression.log) |
| 运动/架构CPU组 | 69通过 | [日志](outputs/benchmark_rerun_audit_20261017/motion_architecture_regression.log) |
| 单skill24+组合10资产 | 544个seed层哈希/基场景校验0错误；34个基场景依赖解析，853个本地依赖文件约379MB | [依赖清单](outputs/benchmark_rerun_audit_20261017/assets_dependency_check.json) |
| 物理配置历史对照 | 每任务抽取一个同seed原Fix与本次Fix，共24对；sim、机器人配置、actions、判定等所查字段一致 | [配置对照](outputs/benchmark_rerun_audit_20261017/native_physics_configuration_comparison.json) |
| 服务 | 6个Qwen别名和3个感知health可达；未核验远端权重内容一致性、未新增推理 | [健康检查](outputs/benchmark_rerun_audit_20261017/current_service_health.json) |

6项主回归失败的定位：1项MPS进程mock缺stdin/stdout/stderr字段；2项ASPIRE评估mock缺mean_progress_score；2项RGB测试仍用旧camera.data夹具，当前实现读rgba annotator；1项Cap-X测试依赖旧顶层import，在包含assets测试的补充组中通过。它们不能直接当作生产运行的6个故障；但验收入口和夹具必须修正，不能忽略红灯。旧fix_pilot引用已不存在的PilotRunner，收集阶段即失败。另一次资产组尝试导入需要Kit的success predicate测试时触发EULA输入错误，随后明确将该模块留给原生验收；CPU通过不覆盖该原生判定模块。

### 全部发现与处理方向

| 编号 | 优先级 | 发现 | 正式重测前需要做什么 |
|---|---|---|---|
| F01 | P0 | 正式续跑没有拒绝共享源码和资源配置变更 | 独立冻结完整运行版本；正式模式拒绝源码、共享配置、环境和服务指纹变化。调试修复使用新版本标识，禁止混入正式结果。 |
| F02 | P0 | 冻结清单覆盖范围不一致且缺依赖闭包 | 三方法共同使用一份共享依赖清单，另加各方法源码。覆盖任务公共判定、导航、机器人USD/URDF/碰撞模型、引用网格材质、服务配置、第三方源码与已安装依赖。 |
| F03 | P0 | 历史相机输入和Ours传感器通道不一致 | 在公共评测配置显式固定三相机尺寸、内参、通道、刷新频率、渲染模式。Ours教师采集作为开发侧观测能力，最终执行采用共同的公共环境配置。 |
| F04 | P0 | 原生软件/环境变量未完整冻结 | 分别锁定仿真环境与远端服务环境，保存包版本、GPU/驱动、运行命令、数值/物理环境变量及其生效值；不得读取未登记的物理覆盖配置。 |
| F05 | P0 | 物体旋转搜索缓存跨episode保留 | 在唯一的episode初始化入口清理全部观测/行为缓存，保留仅与固定机器人几何有关的缓存。加入同seed不同执行顺序的验收。 |
| F06 | P0 | CuRobo内部采样状态未在episode边界重置 | 每个新episode显式重置IK/TrajOpt独立采样器和必要的求解历史；同episode内部正常保留搜索进展。检验候选A→B与B→A顺序。 |
| F07 | P1 | 隔离策略的随机数与线程环境缺少共同定义 | 将策略进程的episode种子、hash seed和线程数纳入公共启动配置；审计Open3D/几何库随机源，记录未能控制的部分。 |
| F08 | P0 | 三方法策略执行进程与权限边界不同 | 共享公开策略执行器和权限边界，同时保留Cap-X同episode多轮变量与物理状态；不能通过迁移执行器改变原算法的连续场景协议。 |
| F09 | P0 | 预加载与教师采集改变公共执行成本 | 将固定机器人/规划器预加载放入共同episode生命周期并统一计时边界。教师采集仅限内循环，单独报告开销，最终公共执行环境使用同一配置。 |
| F10 | P0 | 实际时间影响策略分支和规划截止 | 正式实验先决定任务预算计量：仿真时间/步数加独立防卡死，或固定资源下保留实际时间。不得只给Ours改变时钟，也不能声称只改外层300秒就消除了策略内部monotonic判断。 |
| F11 | P0 | 预算口径存在隐藏差异 | 明确区分公共执行规则和算法研究预算，公开记录额外延长/队列计时/实际阶段数。若要求每阶段严格30+20，需统一取消或重新约定ASPIRE延长；保留Cap-X原协议须在表中写清每轮预算。 |
| F12 | P0 | 外部模型仅核验服务别名，未证明相同权重/运行版本 | 建立服务部署指纹：权重/配置/tokenizer/推理脚本与环境、采样参数及多副本一致性。固定图像重复SAM3/GraspNet/Molmo输出；固定采样源，实际复核远端部署，不只读取健康状态。 |
| F13 | P1 | 精确上下文预检只由Ours启用 | 共享传输层的容量预检、压缩与截止机制对三方法提供一致保障，保留各自原始消息、采样和交付内容。验收真实模型的超长工具输出、收尾切换与恢复。 |
| F14 | P0 | Cap-X机器人指导与实际公共能力矛盾 | 按真实公共契约纠正机器人事实指导，三方法共享同一份能力/坐标说明，不添加任务解法或修改方法推理范围。 |
| F15 | P1 | 公共姿态API仍有不同四元数约定 | 冻结一套经逐API实测的契约与转换入口，并在所有方法公开文档中明确。若改公共返回格式，必须重新生成所有方法的策略，不能沿用旧代码。 |
| F16 | P1 | 规划器YAML和实际生效值不同 | 形成一个生效参数来源或将未使用旧配置明确标记；原生manifest保存实际值。为整理配置而改变规划行为必须单独验证。 |
| F17 | P1 | 导航缓存只覆盖直接引用资产 | 缓存以完整已冻结资产依赖内容指纹和生效地图参数作键；统一预热或冷缓存规则，保留真正动态物体重叠层。 |
| F18 | P1 | 材质依赖存在SDK/网络解析边界 | 区分SDK内建MDL与实际缺失资产。在Isaac渲染环境验证MDL搜索路径、材质加载和外部资源缓存，将远端材质本地固定；不把纯USD未解析直接当已证明视觉损坏。 |
| F19 | P0 | 缺验证时可回退用heldout挑策略 | 正式协议缺有效validation就标记未完成/失败，保留预先选定策略；禁止用heldout结果更换赢家。 |
| F20 | P1 | 断点恢复和基础设施重试口径不同 | 在正式启动前声明可重试错误、物理执行后的恢复规则、完整分母及所有attempt成本；失败和未知分开，不按成功率选择重跑。保留全部账本及归档。 |
| F21 | P1 | 共同Fix、任务顺序与技能库版本需要明确 | 完整重测使用新共同条件生成的Fix，明确是否一次冻结供ASPIRE/Ours共享。预先固定任务/技能发布依赖或记录明确的顺序协议，每次模型调用绑定不可变技能版本；保留正常技能更新。 |
| F22 | P1 | 特权接口权限隔离不等于信息流完全隔离 | 明确允许流向外层/技能库的内容：接口缺口和一般诊断可以保留，实例真值坐标/seed答案不能成为公开候选常量或共享案例答案；在真实交付审查该边界。 |
| F23 | P1 | 读取教师资料尚未稳定形成候选诊断闭环 | 在保留Agent目标范围自由的前提下，让内循环提供与实际目标对应、可复核的小型事实对照；核对控制量覆盖、工具是否真正调用与实际动作效果。指标不是抓点/朝向标准答案。 |
| F24 | P1 | 当前测试入口并非全部可直接验收 | 修正过期测试与真实接口的对应关系，移除或显式归档旧critic/pilot路径；让正式验收入口独立可运行。修复已复现生产问题后增加对应回归并重跑相关组。 |
| F25 | P0 | 磁盘与证据存储未达到三方法正式重测的容量条件 | 先做每候选/任务的容量预算与预留，使用不可变证据文件加引用，所有模型账本和必要原生证据保留；空间不足在阶段边界停止，不能写半截JSON或临时删正式/受保护记录。 |
| F26 | P0 | 还缺修复后同版本的真实重复性与全流程小规模验收 | 修复并冻结候选版本后，进行三方法同条件初始化、固定输入感知重复、同seed同代码重复、候选顺序交换、冷/热resident、教师开关对照及完整交付/技能库更新小样本；通过后才启动24任务。 |

### 可以确认的根因与尚未证明的归因

- 搜索缓存跨episode保留：真实生命周期方法的CPU复现成立。四个导航任务263次已有执行的第一次公开搜索均未出现缓存命中，所以不能据此追认这263次失败由该bug导致。见 [复现](outputs/benchmark_rerun_audit_20261017/cross_episode_search_cache_reproduction.json)、[原生抽查](outputs/benchmark_rerun_audit_20261017/native_first_search_cache_hits.json)。
- CuRobo独立采样器：CPU实测全局Torch seed重设不能代替内部采样器reset。当前新episode未接入planner.reset_seed；同一resident中候选执行历史可改变后续IK采样。完整规划/任务成功率的影响尚待原生对照。见 [采样复现](outputs/benchmark_rerun_audit_20261017/curobo_sampler_history_reproduction.json)。
- 冻结和导航缓存闭包：合成三层USD改最内层几何后，现有seed顶层验证和导航cache key均不变；源码/worker变化也能通过恢复校验。该机制已复现，不表示当前已有错误地图或空气墙。见 [冻结与缓存复现](outputs/benchmark_rerun_audit_20261017/freeze_and_cache_gap_reproductions.json)。
- 材质：纯USD解析的24次未解析主要是SDK OmniPBR/Opacity，还包含combo33的远端Leather MDL。源引用是https://地址；工具报告中的规范化显示形式不能直接当作原文件URL拼写错误。SDK材质应在Kit搜索路径下验证，不将纯USD未解析直接写成资产已坏。
- 姿态/抓持：真实轴、资产原点、USD网格分别有明确含义，不是唯一正确抓姿或动作；grasp_object的接触后成功不保证后续运输不滑落。主结果必须保留任务成功、正常执行、局部工具指标三种口径。

### 集中修改方案，避免零散补丁

1. **共同评测定义**：一份明确的相机、机器人、资产、公开API、成功判定、环境和计时配置；记录实际生效参数，清理“joint4固定”等旧指导及未生效YAML。算法本身的候选数、连续场景/离线演化和特权内循环区别保留。
2. **共同episode生命周期**：统一策略进程/权限、固定模型预加载、RNG/缓存复位、相机预热、预算起止。Ours教师作为开发侧观测能力，最终候选运行公共环境；正常的episode内状态保留。
3. **独立只读发布版本**：完整源码、资产依赖、安装环境、远端部署指纹构成实验版本。正式运行从发布版启动，开发工作区变化不影响它；版本变化则停止并使用新实验标识，不能边改共享代码边拼接正式结果。
4. **统一验收入口**：CPU与协议检查通过后，用真实Isaac验证同seed重复、候选顺序交换、冷/热resident、教师开关、公共API和交付/技能晋升；容量预算通过后再启动三方法正式实验。

### 正式启动前仍须完成的真实验收

| 项目 | 必须检查的行为 | 当前状态 |
|---|---|---|
| 三方法环境一致性 | 相同task/seed的初始位姿、关节、RGB-D尺寸/帧、公共工具合同、实际物理参数和预加载范围 | 待修复冻结后原生验证 |
| 同代码重复性 | 同一seed至少多次重复，比较首次分叉的输入、动作、规划结果、终态和预算消耗 | 待原生验证；不把历史跨分辨率结果当重复试验 |
| resident历史隔离 | A→B与B→A、首次冷启动与后续复用；缓存/RNG不跨episode污染，固定机器人缓存正常复用 | 已CPU复现缺口，原生验收待做 |
| 教师观测影响 | 同一公开策略开/关采集时物理步序列、公开输出、耗时；禁止用旧时间戳标注后读状态 | 待原生验证；已有28份采集耗时样本 |
| 感知服务重复 | 完全相同图像/深度/内参/文本，多次与多副本对照；独立验证权重和服务代码指纹 | 本轮仅health/models通过 |
| 交付与恢复 | 阶段截止、保留最佳、4/4早停、原生结果完整写回、正常skill更新、失败账本和费用完整 | CPU部分通过，需同版本小规模全流程 |
| 空间与输出 | 每候选/任务增量、峰值空间、数组文件引用、长输出截断和上下文容量、不可变归档 | 当前56GiB不能当作足够完成三套全流程 |

本轮没有修改这些方法口径：相机/资产版本、实际时间或仿真步数预算、ASPIRE额外交付延长、共同Fix或独立冷启动、技能发布顺序、允许流向外层的教师诊断内容。它们需要先明确，再实施工程统一；不能通过“修bug”名义暗改算法。

参考依据：同硬件/软件/seed及运行期更新条件见 [IsaacLab2.2可重复性说明](https://isaac-sim.github.io/IsaacLab/v2.2.0/source/features/reproducibility.html)；全局随机种子与算子确定性的边界见 [PyTorch2.7说明](https://docs.pytorch.org/docs/2.7/notes/randomness.html)。这些文档提供验收依据，不是本项目已经通过原生重复性测试的证据。

## 10. 2026-10-17 公共条件与提示词修订（后续重测版本）

本节是第 9 节审计之后的修改记录，不更改前文三种方法的历史成绩、token 或结果目录，也不表示历史结果已经变成同条件对照。

| 范围 | 已落实的修改 |
|---|---|
| 初始化与执行 | Cap-X、ASPIRE、Ours 共用固定机器人导航模型预加载、Kit 设置与数值线程设置；预加载位于策略预算之外。普通资产/物理探针保留延迟加载，避免无关开销。 |
| episode 状态 | 清除上个 episode 的对象搜索缓存和诊断；重置 CuRobo 私有采样器；隔离策略进程的 Python/NumPy 随机状态统一初始化。 |
| 程序权限 | Cap-X Agent 接入与 ASPIRE/Ours 相同的公开 API RPC/隔离执行器，保留同一任务内多轮代码变量及连续场景。显式手写诊断模式保留原有行为。 |
| 特权观测 | Ours 附加特权传感器只用于开发；切到 validation/held-out 时重建普通配置。私有诊断原文留在任务记录，不进入技能库 lineage。 |
| 模型运行层 | 精确上下文检查在公共请求入口默认开启；ASPIRE 移除两次一小时延期，模型阶段仍为 30＋20 分钟。Cap-X 原有更短轮次限制保留。 |
| 提示词与数据边界 | 实际加载的 YAML 与代码提示词统一来源，修正升降关节、坐标系、四元数说明；ASPIRE 生成期不再提供 Fix held-out 汇总，缺 validation 不以 held-out 补选。Ours 保留广泛工具目标范围，明确私有数值不进入可复用代码/外层交付。 |
| ASPIRE 停止 | 开发集任一候选完整全成功即结束后续代，保留实际成功候选；实际代数贯穿诊断、报告、完成判定及恢复，后续评测和技能库更新继续执行。 |
| 溯源与恢复 | 三方法扩大共同实现指纹范围；正式入口拒绝源码/部署变更后的续跑，要求新目录。GPU/worker 调整仍记录，正式对照应固定同一并发配置。 |

验证结果、测试失败修订过程及源码指纹保存在 [本轮验证记录](outputs/benchmark_alignment_20261017/verification.json)。CPU 回归 1,223 项通过；真实 Harness 配合受控 HTTP/SSE 服务覆盖 146 项通过（含首次失败项更正后的复测），5 项真实模型可选测试未执行。未调用部署模型，未在本轮启动 Isaac Sim 或三方法全量重测。不能把 CPU/协议检查当作原生重复性验收。

第 9 节的完整资产依赖冻结、远端模型权重指纹、真实 Isaac 的同代码重复/顺序交换/教师开关/冷暖进程对照等仍属于正式发布前的验收项。视觉/碰撞资产、相机分辨率、物理参数和公开动作算法本轮未更改。
