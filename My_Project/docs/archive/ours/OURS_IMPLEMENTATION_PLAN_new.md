> 历史方案，保留当时的设计、执行状态和相对路径。现行行为见 [Ours 正式版](../../ours/README.md)。

# Ours 实现规范：程序演化与三级执行记录包

2026-12-12 阶段实验执行：用户已授权在goal下运行A1–A5独立回放及必要连续实验，检查交付与token预算，修复后同输入复测。当前执行方案为 `Ours_Stage_Independent_Experiment_20261212/PLAN.md`；此前“只CPU、不启动实验”是上一轮准备阶段的范围。

2026-12-12 当前增量：稳定 A2/A3 交付、critic 核心功能和完整任务 token 预算优先，详见 §19 与 `Ours_Stage_Stability_Token_Budget_Plan_20261212.md`。本次只做代码、文档和 CPU 验证，不启动实验。前次 P2/W2 已冻结并测试，E2 两次总 token 比 E0 增加9.77%，整体作者流程未采用；保留 F+S 内容校验、配置绑定、完整计量和 accepted/attempted 统计。核心指导及教学例的局部修正不恢复未经验证的流程/工具。

更新：2026-12-12（交付稳定、核心 critic、任务 token 预算与64K/32K准备；保留 A2 五例实现自测和正式评价分离、真实工具效果与 trace 片段合同）。运行协议 `ours-tool-pool-v11-score-ready`。本文件为当前架构真源；历史实施方案不作为运行指导叠加。
本文件是仓库唯一长期实现规范；三级记录包实施计划与 `Ours_5886e76e_Implementation_Audit_20261207.md` 的修正内容已合并。仓库中的外部架构、实施计划和审计 Markdown 是历史输入，审计描述的是 5886e76e 的状态，当前实现和验收以本文件及本地测试为准。`Ours_A12_Progressive_Guidance_Plan_20261208.md` 的工程修改已并入本规范，方案文档保留为实施输入。

**维护入口：§2.10 是必须保留的工具功能判定与片段关联合同；§18 是已落实的阶段简化规则与当前验收入口。** 原全量自测、复杂 fixture 校准、非 A2 自测及其收据依赖已整体替换，不与新流程叠加。`Ours_A1_A2_A3_Simplification_Plan_20261211.md` 保留为讨论输入，长期规范以本文件为准。

当前公开内容 schema 为 `ours-public-execution-v4-public-context`，布局为 `ours-three-level-records-v3-audit`；抽样身份仍为 `ours-rebuffer-snapshot-scope-v1`，新视图 revision 为 `ours-rebuffer-anchor-view-v3`（保持原 global RNG 和选择规则）。
旧冻结包、旧阶段和旧收据保持原字节，使用匹配的原运行时查看；不原地改写。
实现验收先进行本地 CPU 工程回归；模型和真实任务实验按用户另行授权执行，已有记录包成本对照和历史实验保留其原有范围。

拆分基线曾完成专项 290 项、全量 CPU 597 项及单独复验 22 项；这是清理开发测试树之前的历史验收，三组有覆盖重叠，不相加。原材料见 [拆分基线验收](../../validation/a1_a2_split_20261210/README.md)。本次增量修复以 [审查修复验收](../../validation/a1_a2_review_fixes_20261210/README.md) 为准，不用旧数字替代新检查。这些数字属于当时基线；12/11 后续真实实验见归档，本次简化只做本地验收，没有新的模型 token 或任务成功率结论。

## 1. 本次确定的设计

**工作包保持三个清楚的内容层级：L1 看整体并定位，L2 看具体执行及常规数值，L3 按需读取大内容。每层都是实际材料，不是要求 Agent 逐层穿过的索引。**

| 层级 | 回答的问题 | 保存什么 | 默认展示方式 |
| --- | --- | --- | --- |
| L1 批次概况与定位 | 这批记录整体怎样，应该看哪条记录／哪个工具？ | 真实总体结果、统计范围、trace 简表、准确工具版本简表、直接查询 | 阶段初始直接给出紧凑事实和定位表 |
| L2 执行业务正文 | 这次执行或工具调用到底发生了什么？ | trace／fragment、普通输入输出、常规向量和矩阵、状态、错误、观察、消费操作、原评价 | Agent 选择记录后，一次返回相关正文；大值只显示描述和 L3 直达入口 |
| L3 完整大内容 | 我要核对的具体大数组、图像或长文本是什么？ | 完整点云、大数组、大对象、图像、长文本等原始公开值／附件 | 仅在明确选中资产时读取；不因读取父记录自动展开 |

需要同时遵守以下定义：

1. **读取 L2 不等于把 L2 全部塞进初始 prompt。**只有 L1 的紧凑内容初始展示，L2 在需要时读取。
2. **正常小数据在 L2 显示完整值。**三维位置、四元数、小矩阵、普通参数等不应只剩 shape、min/max 或 base64。
3. **大内容放 L3，但保留身份与上下文。**L2 必须说明它是什么、来自哪次调用、类型／大小及准确读法。
4. **trace 和 fragment 都属于 L2。**已知 fragment ID 可直接读，不必先读 trace、再读 fragment 目录。
5. **JSON 字段嵌套不是额外阅读层。**小型嵌套对象保持结构，不因字段深度而制造新的文件层级。
6. **分页不是材料层级。**记录过长可以运输分页，但不要求模型追踪对象存储的 manifest→payload→下一份索引。
7. **`full` 不隐式跨层。**读取某条 trace 的完整 L2，仍不展开其所有 L3 资产。只有明确选择 L3 资产才读取原值。

records 的 summary/full 可以返回相同的完整 L2；两者都不隐式跨到 L3。
正常小值完整可读，大值保留可执行的资产入口，不人为隐藏小值来制造视图差异。

## 2. 不改变的系统边界

### 2.1 执行记录包与阶段包继续分开

| 对象 | 内容归属 |
| --- | --- |
| 通用执行记录包 | 已完成真实执行、公开调用、输入输出、原真实执行评价、来源、统计、附件 |
| Agent 阶段包 | 阶段职责、提示、任务、当前参考程序、活动 Pool、候选合同、交付要求、问题定义、case／critic／少量实现自测样例、正式离线反馈及原授权资源 |

A1/A4/A5 使用 global 执行记录；每问题 A2 使用 A1 授权 anchors 加原 Q 选集的独立视图。A3 仅接收该视图的公共投影和已接受固定评测的公共 case。相同 Q、相同 anchors 可复用内容，问题状态、能力和收据独立。

当前候选→已有记录的关联属于阶段包；历史记录中的准确 tool version→执行片段的关系属于通用包。不能为了当前候选改写记录包正文。

### 2.2 已经正确的规则保持不变

- `evolution_best` 初始为空；非空参考 best，否则参考 Fix。
- 本轮从合法提交中按成功率、平均进度、候选序号选优；与历史 best 两项完全同分时换新。
- Fix 不参与演化 best 选拔；终局 validation 只比成功率，同率选演化 best，唯一胜者运行原 24 个 held-out seeds。
- 原最近三波、fresh 资格、36 trace／72 历史离线结果、Q 判定和采样算法不改。
- A1/A2 的 context 来源限于各自已签发执行集合；保留同 execution 的早期公开 context。A3 固定 case 和历史离线结果继续是阶段资源。
- 真实执行口径、私有参考权限、A4/A5 无离线 case 的限制不变。
- 本次仅将旧合并阶段拆成一次 A1 与每问题独立 A2，不另加评审 Agent、阅读回执、报告或模型响应硬预算；A2 最终交付与接受后的明确 critic 实现错误共用原会话、原预算及最多两次续接；A3 不能改评价。

### 2.3 程序状态与精确选择规则

长期程序身份只有冻结 `fix` 和初始为空的 `evolution_best`。参考程序是临时值：
存在 best 就参考 best，否则参考 Fix。W0 使用原完整开发 seed 集执行 Fix；
全成功早停时 best 仍为空，freeze 明确 `NOT_ENTERED`，不能给 Fix 伪造演化身份。

A4 使用 `program_01` 到 `program_05` 的目录名，Host 接收与构建共用
`delivery.program_folders`，先按原目录顺序编号，再过滤非法程序；不重编号。
合法清单保存在 deployment_manifest.program_order（index/name/program_id）；
缺少或损坏顺序时明确失败，不按程序 hash 重新排序。序号只属于提交元数据，
不进入冻结 bundle 或物理执行缓存身份。

开发比较只使用官方完整开发 cohort：先比较成功率，再用 Fraction 对已保存
十进制进度求精确平均，不使用 epsilon、显示舍入或 A3 的 quantize。
本轮同分取候选序号靠前者；本轮优胜与 best 同分时换用本轮新程序。
best 为空时首轮合法优胜成为 best，即使弱于 Fix。缓存命中仍可参选。
不完整 cohort、缺失或非法官方进度、UNKNOWN、无合法候选均按原失败路径退出；
空列表不能被 all([]) 当成全成功。

wave 与 outer_receipt 保存 round_best/best_before/best_after、选择规则版本和
部署清单身份。两个恢复入口核对并恢复 best_after。A1/A2/A3/A4 读取轮初 reference；
A5 读取执行后更新的 best，旧 reference 只作为本轮比较事实。

终局先对去重的 Fix/best 做完整 validation，仅比较成功率，同率取 best。
没有演化程序时也执行单 Fix validation。先持久化选择，再由唯一赢家运行 held-out。
当前开发 1–12、validation 13–24、held-out 25–48，配置仍是 seed 权威。
ASPIRE 继续使用原 progress-then-success 模式。冻结程序始终包含准确历史工具依赖，
Pool 删除或修改活动条目不会把旧 alias 重新解释成最新版本。

选择版本：`ours-dev-success-progress-new-on-tie-v1`；终局选择版本：
`ours-validation-success-only-tie-evolution-v1`。

### 2.4 A1 发现、A2 准备与并行问题链

A1 每外轮只运行一次，路径 `outer_XX/analysis`。初始使用 common + problem_discovery，只提交 problems.json；0–3 行含 id、Q、problem、use_plan、tool_goal、evidence_refs。tool_goal 的 function/inputs/outputs/functional_requirements/search_space 完整保留；inputs/outputs 是建议，A2 在保留能力和消费者需求的前提下确定最终 I/O。证据必须由当前 global Reader 解析为准确 execution、invocation、capture 和 fragment，不能引用路径、工具表达式或其他包。零问题必须有具体 integration_note，无科学自测、A2 或 A3。

Q 明确为单个方向字符串，枚举由 DIRECTIONS 同源生成在交付参考的 Q.enum 中；不能填问题句、解释或列表。问题正文写 problem，功能写 tool_goal；Host 保持原严格 parser，不自动猜测或替换无效方向。

每行独立运行 A2：`outer_XX/problems/pYY/target_critic`，绑定同一个 A1 问题、方向证据和消费者语义。原 ThreadPoolExecutor 并行处理各问题 A2→A3，最多三条；A4 等所有问题完成。A1 合法零问题仍进入 A4。已核验 A2PreparationFailed 记为问题失败，其他问题继续；部分合法工具仍进入 A4。提出问题但全部无有效工具时记录 PROBLEM_OPTIMIZATION_FAILED 外轮终态，保持 Pool 和历史演化最优，推进剩余外轮，不重跑 Fix、不伪造 wave、不运行 A5。取消、基础设施和完整性错误仍上抛。

A2 正常交付只有 `{"status":"prepared"}`，六个必需文件是 submit.json、target.json、prepare_inputs.py、critic.json、critic.py、self_test_cases.json，由 A2_PREPARED_FILES 同源定义。三步是明确工具、设计与实现评价、检查交付；首屏简短，三份指南与接口细节按需读取。self_test 只运行 1–5 例，不全量分类、不重复评分、不做配对／阈值校准，不执行候选。正式接受时 Host 独立分类完整 case 集，将一次构建的 case_plan 保存到 epoch/state，不能从小例收据取正式分类；正式候选评分仍用全部固定 case、冻结公式与阈值。

A2_CHECK_FILES 只包含 target.json、prepare_inputs.py、critic.json、critic.py 和 self_test_cases.json，绑定一次通过的实现检查。最后写 submit.json 或改普通 direction_notes 说明不触发无关重测。最终 seal 仍验证 prepared 格式和可选 notes；notes 四个既有字段由 normalize_direction_notes 规范化。封存、冻结与摘要只消费 seal 登记的 notes，源文件完整性仍核对，未登记草稿不参与冻结。

最终缺文件、非法 submit、缺匹配收据等纯验证缺陷使用 `A2RepairableError`。原 writer 与工具子进程确认停止、原 cleanup 完成后，Host 通过父 rejection.repair 授权最多两次短续聊。初始业务 job 的 repair_index=0，后继为1/2；purpose、parent_job、repair_index 记录在原 request/terminal。基础设施重连独立计数，不重置业务修复额度或预算。Codex thread/resume、Harness binding/session 都沿用原生记忆，不重复注入整个材料包。

`a2_job_chain` 从根预算及原授权解析有限单链，不按 mtime 猜测。拒绝且未授权、当前叶 eligible final、已接受均关闭 prepare/self_test；合法授权但尚未派发的叶可继续工作。多个旧失败 seal 可以保留，但分叉、循环、孤立 attempt、变更原 response/seal 或伪造 index 都是完整性错误。`final_stage_delivery`、accepted_submission、stage_status 和写操作共用这一判断。

已核验修复耗尽或原预算耗尽形成 A2PreparationFailed；取消、writer/cleanup 未确认、原生会话丢失和完整性故障仍停止，不另开会话掩盖。纯校验后 epoch/state 发布中断，对同一个原 seal 幂等补发布，不再叫模型。成功 A2 冻结的 scoring、公式、参考、正式 case_plan、实现样例身份与输入版本共同进入 epoch；A3 不能改动。

analysis_summary 来自接受的 A1 seal；problem_preparation_summary 从完整 A1 问题清单分别解析当前接受的评价或已核验的问题失败终态，保留各问题、版本、真实搜索退出、局限及交接。未完成不是 accepted blocked，也不创建成功计数。

### 2.5 effect 时间边界与只读草稿诊断

本节落实 `Ours_13f27a17_Codex_Repair_Spec_20261208.md` 的 A、B。旧实现将 scope 的全部操作用于每个检查点，会把晚返回的工具关联到早期动作，也会让早期 checker 看见未来动作。本次从真实 Monitor 边界修复，不让 checker 自行猜测顺序。

每个 Monitor 使用独立 Host 计数器，首个序号为 1，发布 `event_order_version=ours-monitor-order-v1`。call 的 started_seq/finished_seq、scope 的 opened_seq/closed_seq 来自同一计数器；call_no、invocation/capture ID 原义不变。公共 operation 与调用索引复用对应 call 边界，不重复分配。returned/raised 均记录真实完成；interrupted 不补造完成。函数返回与后续取证分开：取证失败不能回写成函数 raised，也不能登记没有成功 capture 的可评价 operation。scope 关闭边界在关闭终态写入，后续取证失败不抹去真实关闭事实。

`effects.checkpoint_views()` 是统一的下游消费投影。记 `lower=max(subject.finished_seq)`，仅纳入当前 scope 中 `lower < op.started_seq` 且 `op.finished_seq <= upper` 的已完成公共操作；同一 scope 的时间关联仍不是独立因果证明。

| 检查点 | 可评条件与准确身份 | checker 可见操作 |
| --- | --- | --- |
| after_X | subjects 必须在目标操作开始前成功返回；ref 为该操作 capture，seq 为其 finished_seq，operation_invocation_id 为真实公共调用 | 从输出完成后到该目标操作完成，必须包含目标操作 |
| consumer_completed | scope 正常关闭，且存在 subjects 完成后才开始的真实公共操作；ref 为 scope checkpoint，seq 为 closed_seq | 输出完成后、scope 关闭前的已完成操作；为空则 unknown |
| subject_output_available | 成功输出可独立评价；多角色要求精确匹配，以 finished_seq 最晚者的 invocation/seq 为准 | 空列表，不使用后续物理结果评价纯输出 |

多角色只从 event.uses 选择相同 scope、所需 roles、当时已经返回的调用；缺 role 或重复 role 仍 binding/unknown，不拿未来输出补组。父工具先开始、子工具先返回时，父工具可以是最后可用输出。工具内部在输出返回前发生的公共动作不算该输出的下游消费。无合法动作时每输出/精确组保留一次原维度的 unknown，不对每个被过滤的早期动作生成占位，也不调用 checker 或解析未来 reference。scope 后续异常不会抹去已经发生的 after_X，但 consumer_completed 仍 unknown。

公开 checkpoint 统一经过 normalize_effect_checkpoint：ref、seq、operation_invocation_id 默认 null，operations 默认独立空列表。真实 effect 与小例使用相同对象形状。authoring.effect_sample 从 checker、case/输出和少量 evidence 填充固定事件、观察点与角色；Agent 不手写包装协议。合成事件只能检查实现，不作为 Host 真实执行证据，不增加阶段或报告。

原 scope/call/operation 历史不裁剪。public_trace timeline、public_monitor 重建和方向包透传顺序版本与调用边界，L2/L3、选样和权限保持原规则。新解释器只在实际构造正式 effect 时要求本顺序协议；无注册工具或无适用 checker 的普通 Fix 仍保留调用与空 effects。旧版本缺标记时明确要求原 runtime；声称新版本却缺失、逆序或篡改边界是完整性错误，不退回 call_no/列表/墙钟猜测。现有 interpretation_revision 和 physical Monitor 源码身份已经覆盖本修改，沿用分类缓存隔离和旧 wave 拒绝规则，不改旧档或官方 scorer_version。

stage_status 先用同一个 final_stage_delivery 判断终态，返回 stage_closed；活动阶段保留 not_prepared、preparation_stale、publication_incomplete、prepared_no_valid_check、checked_current_bytes。关闭待接受为 finalizing，最终拒绝为 rejected；accepted_prepared 的 prepared/input_contract_frozen 均 true，版本只取原 seal 的固定通过收据。它不验收、不发布版本或修复草稿。首次 head/alias 都无为 preparation_required；仅活动发布不一致为 publication_incomplete；固定工件缺失、损坏及运行时变化保持完整性/基础设施错误。

A2 错误保留 reason_code、error_domain 和结构化位置；prepare/stale/提取绑定问题指向 a2_guide_prepare，critic/少量样例实现错误指向 a2_guide_critic，明确的目标语义错误指向 a2_guide_design。self_test 返回失败按首个阻断错误选择；未知、生命周期及基础设施错误不猜测 critic、不自动重试或成功退出。成功 prepare 仍指向 critic，零 case 指向 prepare；只给准确 query，不自动注入全部指南或增加模型回合。

unknown/checker_error 表示未完成有效判定，不等于工具成功或功能失败；原统计将 pass/fail/unknown 和真实调用次数交给 A5/下一 A1，不用旧分类冒充新反馈。本轮不改任务成功阈值、程序选优、0–3 路线、当前 A1/A2 分工和三指南、候选数、轮数、预算或私有权限。

13f27a17 规格中的历史 Fix 评测修订迁移条件项 C 当时未实现、未启用，现有严格导入保持原样。后续需要该路线时，必须另按该规格登记精确身份并在新实验身份下重新执行 baseline，不能复用旧成绩。这与 §2.6 中“未关闭 scope 封存”的 C 无关。

本轮修复前先运行真实生产函数回归，三个核心用例得到 2 个失败和 1 个错误；修复后完整发现路径的 508 项检查全部通过，用时 420.807 秒。实际命令、最终结果、修改文件和环境范围见 [13f27a17 验收记录](../../validation/repair_13f27a17_20261208/acceptance.json)。关键前后行为如下，调度 checker 的 pass 不代表物理工具有效：

| 生产回归 | 修复前实际结果 | 修复后实际结果 |
| --- | --- | --- |
| 晚返回的 B 与早动作 1 | B 同时关联 capture_2、capture_3 | B 只关联动作 2 的 capture_3 |
| A 的动作 1 检查 | operations 包含动作 1 和未来动作 2 | 只有动作 1；A 的动作 2 检查仍保留其合法的两次操作 |
| p01 已检查、p02 草稿 use_plan 为空 | stage_status 抛出全局格式错误，无法读取 p01 | p01 为 checked_current_bytes，顶层 manifest_valid=false；正式 require_receipts 仍拒绝 |

[实际 effect 请求与完整原 scope](../../validation/repair_13f27a17_20261208/effect_windows.json)、[草稿诊断/正式拒绝/字节变更 stale](../../validation/repair_13f27a17_20261208/draft_status.json)、[A1/A2/A4/A5 发行记录](../../validation/repair_13f27a17_20261208/issuance.json) 保留证据来源与测试替代边界。新的[首屏](../../validation/repair_13f27a17_20261208/issued_a12/brief.md)、[system prompt](../../validation/repair_13f27a17_20261208/issued_a12/system_prompt.md)和 [04 发行指南](../../validation/repair_13f27a17_20261208/issued_a12/04_critic_verify.md) 来自与前版同类的 scalar CPU 控制流夹具；首屏与 system prompt 合计增加 232 字节，完整逐文件测量见验收 JSON，不据此推算 token 收益。

固定 checker 调度、真实 OS 隔离 checker、真实 CPU policy/tool worker 与装配检查分开记录。本轮未运行模型或 GPU/机器人实验，C 的迁移身份和 fresh baseline 验收亦未运行；CPU/装配通过不代表真实成功率提升。

### 2.6 de4e92cd 四项最小修复

本节落实 `Ours_de4e92cd_Four_Fixes_Codex_Spec_20261208.md`，修复 Host 声明、调用栈及封存链路，不新增 Agent 会话、交付、状态机或恢复服务。

**A：kind/checkpoint 共用一个合同。** `delivery.effect_checkpoint()` 只做纯格式、配对及可选完整公开目录检查，所有配置和正式解释入口复用它。

| kind | 合法 checkpoint | 缺省行为 |
| --- | --- | --- |
| output_quality（kind 可省略） | subject_output_available | checkpoint 未提供时使用该值；显式 null 拒绝 |
| execution_effect | consumer_completed；after_<公开函数 name> | 必须显式提供实际下游检查点 |

空串、空白、consumer_complete、after_、路径/点号/version/alias 以及混搭配对均拒绝，不纠错。after_ 后缀按完整 ASCII 标识符语法并精确匹配公开目录，包含已授权的公开读取，不依据当前 trace 或 target.context_operations 推断。public_operations=None 表示未提供目录、仅做纯格式校验；已知空集合表示完整目录为空，不能降级为 None。critic.json 的 metrics 仍须显式列表；effects 必须显式为非空列表，不再从省略／空列表自动产生一个输出质量目标。显式条目仍按原 kind/checkpoint 合同规范化。

critic_config 在错误中标明 effects 序号、名称与 kind/checkpoint。A2 自测从只读 formal_tools_file 提取完整 locked 公共 name 集，再用同一 normalize_critic 校验配对与授权名；正式 accept_critic 使用 manifest.public_api 完整集合。单 case Loader 或无目录调用只做格式校验，不冒充完整授权名验证。不再维护重复的 fixture 静态预检和归一化流程。

Builder 在构建物理程序前只验证 tool_requirements 声明的版本，包含 references=[] 的 checker；未使用的旧/坏 Pool checker 不因此阻断程序。正式 classify 再用 registry.api.values() 验证实际调用对应的冻结 checker。非法声明在 checker/reference 调用前明确失败，不产出 tool-fail/unknown。checkpoint_views 入口也走共享合同，仅分派输出可用、正常消费完成及 after_ 三类合法分支，保留既有时间裁剪。missing_new_capture 的原快速返回只决定是否追加取证，不能绕过后续分类合同检查；不改原参数、capture schema 或缓存平台。

**B：active 按准确 frame 前缀恢复。** 顶层 dispatch 保存进入前前缀并 push 自己，finally 通过 _restore_active_frame 验证前缀和当前 frame 后只删除本次后缀。中断且无 terminal 回调的 child/grandchild 保持 interrupted、finished_seq=None，后续 fallback 不挂到已经结束的父调用。nested enter 的 before collect 失败在回调内部立即恢复本 frame，父函数可以继续；这不代表子函数已经执行并 raised。

nested return/raise 先校验真实 invocation、栈顶、dependency.<version>、准确父节点及双方未完成状态，再 pop 一条并写唯一终态/序号；错 key、错层、重复 terminal 和未知 op 在修改前拒绝。after collect 失败保留已经发生的真实终态。实际依赖 wrapper 对已抛出的 BaseException 发送原 nested raise 后裸 raise，父可捕获原异常类别继续；无回调的 worker abrupt exit 仍只是 interrupted，不能补写异常或 output。

**C：未关闭 scope 只在 seal 的序列化副本补 consumers。** 浅复制 call 与 consumers 列表，依据 scope.event.uses 精确关联对应 call，核对 scope 身份。同 checkpoint 内容完全一致时稳定去重，冲突立即拒绝。原 self.calls/self.scopes 不改，不 deep-copy 大输入/输出，不调用 close/collect/public API，不推进序号，也不补 scope_end capture。未 close 保留 completed=false、closed_seq=None；异常 close(false) 的真实 closed_seq 仍保留。没有 uses 的 scope 不建立额外根数据库或空 subject effect，原公共调用和 contexts 继续保存。

partial scope 的真实 after_X 可按自己的 capture/reference 与原窗口评价；consumer_completed 不可达，未返回/无 capture/早于输出的内部动作不能被提升为有效消费。全局/方向包及 public_monitor 沿原 consumers 结构传递完整 partial event，不在材料层另算效果。重复 seal 同状态/receipt 字节一致，改变状态或 receipt 向既有路径发布仍明确拒绝。

生产时机继续为 writer 停止确认后、原 FactRecorder.finalize 后 seal；writer 未停止则不封存。scope 未 close 不改变官方 S/F、execution/evidence 完整性、reusable 或 trusted_terminal：原合法失败样本仍可缓存，基础设施 UNKNOWN 不因出现 monitor.json 晋级；Host 没有进入 seal 的内存记录不承诺恢复。原 resident/native/finalization/cache 判定保持原样。

**D：operations 先验类型再复制。** normalize_effect_checkpoint 要求字典列表；缺失时提供独立空列表，显式错误类型直接拒绝，不过滤或纠错。真实执行沿原时间边界；小例通过 authoring.effect_sample 填充固定包装，不再要求手写事件、旧 FixtureError 或穷举探针。

本轮沿用 event_order_version、record layout、已有 interpretation/physical/program 字节身份。delivery/effects/monitor/runtime_public/validation/critic API 已处于原依赖范围，未新增模块、全局禁用缓存或迁移旧档。stage_status、integration_note、0–3 路由、正式接受后不可变、程序选优、任务阈值、科学权限及模型/执行预算不变。

本轮另存 [de4e92cd 四项修复验收](../../validation/four_fixes_de4e92cd_20261208/acceptance.json)，包含实际修改函数、测试命令、修复前/后结果和环境范围。修复前先跑 6 个生产行为回归，共复现 7 个失败断言（含两个 operations 子用例）；修复后同组通过。最终完整发现路径的 535 项检查全部通过，用时 425.388 秒。新增证据分别为：[checkpoint 合同及错误冻结声明拒绝](../../validation/four_fixes_de4e92cd_20261208/checkpoint_contract.json)、[两种嵌套恢复的 active/parent 与未完成行](../../validation/four_fixes_de4e92cd_20261208/nested_recovery.json)、[partial scope、实际检查点及全局/方向片段](../../validation/four_fixes_de4e92cd_20261208/partial_scope.json)、[helper 与直接 JSON 的 operations 拒绝](../../validation/four_fixes_de4e92cd_20261208/operations_types.json)。调度替身 verdict 与真实隔离 checker/CPU worker 测试在验收记录中分开标明，不把前者当物理效果。

同类 scalar CPU 控制流夹具的[实际首屏](../../validation/four_fixes_de4e92cd_20261208/issued_a12/brief.md)为 12,901 字节，[system prompt](../../validation/four_fixes_de4e92cd_20261208/issued_a12/system_prompt.md)为 7,887 字节，与前版样例一致。契约短规则位于按需读取的[04 指南与同源机器附录](../../validation/four_fixes_de4e92cd_20261208/issued_a12/04_critic_verify.md)，不额外注入四指南全集；逐文件字节见验收 JSON。本轮未运行模型、GPU/机器人实验，不声明 token 收益或真实成功率改善。

### 2.7 12/09 证据对齐与可选组合输入

本节落实 `Ours_20261209_Codex_Optimization_Spec.md`。该历史优化的原有采样、选优、缓存和私有评价边界继续保留；当前阶段拆分与受限来源以 §2.4 为准。不新增问题配额、成功率触发器、诊断 Agent、科学审批、自动解冻或额外报告。

**执行事实与源码。** 通用记录的 `sampled_program_statistics` 按实际 `source_program_hash` 和准确工具版本统计，只覆盖已选样本。调用按 execution/invocation 去重，保留嵌套调用，生成工具由原 `scope` 事实识别，原 runtime/output_quality/execution_effect 计数和 not_requested 语义保持。每条正式 cohort 保留完整分母，另列 fresh_execution_n 与 reused_execution_n；最近三波历史按物理 execution 去重。trace 的 latest_cohort_membership 区分 fresh/reused/not_in_latest_cohort，不能把旧样本一律视为本轮复用。selected_execution_set_id 标明本次样本执行集合，incumbent 不在样本中时显示 outside_sample，不填零调用。

阶段装配只从已发布 summary.traces 取得源码身份，不再为 A1/A2/A4 二次采样。Builder 验证实际执行 bundle 后，`sampled_programs` 关联 record/execution/view-program 与物理 source-program，Reader 使用 `sample:<hash>` 组和 `sample:<hash>:<业务文件名>` 成员；组本身也注册 sources。当前 `program:policy.py` 等入口不被样本覆盖，未选任意历史源码仍不可读。组读取包含完整业务文件，函数过滤只能选准确成员。丢失或篡改源码明确失败，源码可见不扩大工具调用权限。通用 rebuffer 不携带这些阶段源码和提示。

`SUMMARY_REVISION=program-usage-cohort-provenance-v1` 独立进入发布 key、summary 和 manifest。仅展示升级会产生新 packet_id，snapshot/SAMPLING/RNG 及 T 编号不变；旧目录与已发行 capability 的阶段输入不改。前轮 accepted seal 的分析继续标记 agent_judgment/source_stage，不由 Host 改写旧结论。

**组合公开输入。** target 可选声明非空 `context_bindings`，每个 role 为 1–64 字符普通 ASCII 标识符，值仅含 operation、可选 target_entity、required、max_public_calls、invalidated_by。共享 `context_binding_contract()` 严格校验字段和类型；操作名来自 manifest 的完整公共目录，合法但未记录的操作为 missing，别名/version/表达式不被接受。ProblemSearch.evaluation_capability 将完整排序 public_operations 传入 prepare 并进入 request 身份；静态无目录检查只检查格式，正式组合准备必须有目录。

ContextIndex 在新 `ordered-v3/index.json` 派生每 execution 的公开调用顺序，读取并验真原 monitor 小型 calls 和 sealed context index，复用原 offset/SHA 读取所选值；不改 Monitor、原 stream 或旧 merged index。仅已知顺序、唯一原始 capture_1 开场观察可派生 reset 0；旧无序数据保持旧单 capture 可读，组合模式为 order_unavailable。

对每个 anchor，只在同 execution 中选严格更早、已 returned、operation/可选 entity 精确匹配的最近 capture，不跨 seed/执行、不用未来值、不回退更旧值。public_call_gap 计入 anchor；失效操作包括 returned/raised/interrupted 以及与区间重叠的未完成动作。状态固定 available/missing/too_old/invalidated/order_unavailable。required 非 available 按原 InputUnavailable 排除且不占接受配额，optional 非 available 传 context=None 和准确状态；缺证据不能用来排除有效难例。

prepare_inputs(context) 的签名不变；默认 context 原样，组合时在 anchor 顶层追加 public_bindings，每项含 status/context/public_call_gap/invalidating_operations/order_kind/order_seq。原字段冲突明确报错，业务 inputs 仍由 preparer直接返回，不能注入 seed、任务结果或私有参考。每 anchor 一次组装，Host binding_manifest 绑定 anchor、各来源、上下文摘要与顺序/有效性；progress 恢复核对该 manifest，组合 case_id 包含它。正式准备、冻结读取与恢复复用原 identity/revision，不就地修写旧工件。预览仅增加按 role 状态计数，不展开数组。

binding_manifest 在正式 critic public_case 和发布 case_data.public_case 两处隐藏，不作为候选业务输入；公开绑定 context 仍按原授权可读。私有 reference/snapshot 继续只取 anchor 原时刻，新增公开来源不授权该绑定时刻的私有真值。freeze_state 的 source_contexts 包含 anchor 和 available 绑定，保持原 pair 格式；candidate_associations 在既有工作包中给出准确片段，未选来源仍 outside_sample，不扩大抽样或开放 A4 离线 case。

**在线消费。** Host 为组合工具派生 `input_delivery='explicit'`，禁止 Agent 在 target 重复声明。io_contract 在字段存在时严格验证并保留 explicit/context_preparer，缺省时保持旧形状。该字段经过 prepared contract、ProblemSearch、immutable implementation、handoff/Pool、Builder registry 和下一 A1/A2/A4 接口，不能被重建裁掉。explicit 工具必须 scope.call(alias, inputs=真实公开业务字段)；缺省调用明确报错，旧合同继续单 context preparer，也仍可显式传 inputs。不新增在线历史采集器或 API，offline_bindings/recorded_read 仍只允许 anchor 的既定精确公开读取。

**数学与阶段引导。** critic_math.rotate_vector_xyzw(quaternion, vector) 为主动右手 XYZW 旋转，先按最大绝对值缩放再归一化有限非零四元数，返回独立 float64 (3,)；非法形状/非有限值/不可用范数或非有限结果报错，零向量合法。每个 API 继续原公开顺序和坐标定义，调用前显式转换。helper 字节沿用原 self_test 与正式 worker 发行及 semantic_identity，不新增权限。

A1 发现与 A2 三指南按消费者能力和独立证据诊断，零问题理由仍只写 integration_note，不由 Host 解析自然语言。A2 用少量独立例子检查评分方向、必要测量和事件入口，不以配对格式、穷举探针和全量复跑验收科学质量；不加科学评审阶段。A3 不为匹配分数改公共坐标，冲突写现有 card 局限；无法合法交付沿用原失败路径，下一外轮 A1/A2 接收问题，A3 自身不得回修 critic；Host 只对明确实现错误授权原 A2 有界技术返修，评价设计争议留给下一外轮。A4 在已有槽位内做有用的工具对照或策略变化，A5 用已有 notes 保存矛盾和覆盖，不新增报告或使用奖励。

工程验收与实际命令记录于 [12/09 CPU 验收](../../validation/codex_optimization_20261209/acceptance.json)。不改历史归档、冻结 critic 或成绩；本次未进行新模型/物理实验，不能据 CPU 接线检查宣称成功率提高。

### 2.8 12/10 内循环有效性与跨阶段一致性

本节落实 `Ours_Inner_Loop_Correctness_Codex_Spec_20261210.md`。历史运行和冻结工件不重判、不改写；新运行使用新的 helper/runtime/preparation 身份。

**唯一业务投影。** `ours_public_api.public_context` 只移除上下文运输层的 capture_stamp、input_frame、_reference_entity，逐个投影 public_bindings 的 context；不递归删除 observation/args/kwargs 内同名业务字段，不改变 ndarray、tuple、None 和 codec 语义，也不复制大数组叶子。Monitor 原始 context、collector 调用、stamp/frame 及 context-index 仍完整保留。observation 返回、Scope preparer、正式 prepare worker、A2/A3 公开 case/context_ref、bootstrap 示例、global/direction 记录包及 Reader materials 使用同一投影。公开数据在落盘时就已净化，不依赖 Reader 临时隐藏。

Scope 可自构业务 context：无 capture_id 的纯工具照常工作，缺来源的参考不能猜测；有 ID 时必须属于当前 Monitor，保留字段冲突明确失败，合法业务扩展允许。seal 仍通过公开 call.context.capture_id 关联原 context-index；effects 重载后找回同一 anchor，不能用当前消费者 checkpoint 替代它。checker 的 public_context 是业务投影，subjects 的 inputs/output 不补 Host 字段。参考仍使用原 checkpoint/subject/角色/缺证据 unknown 规则。

A2 preview 与正式参考共用 reference_core 的保留帧选择器绑定：只针对 context.input_frame，从已验真的原 anchor after.camera_frames 恢复对应 camera_state subject 或 visible_geometry/mask camera_binding 的帧；已有冲突不覆盖，任意自定义时间选择器不自动补帧。原授权 snapshot 的 execution/capture/stamp/相机/unit 和引用完整性检查保留，A3/A4/A5 不获得这些 Host 资源。validation/heldout 仍不初始化 FactRecorder。

**内容身份与来源身份分开。** 新公开 schema 为 ours-public-execution-v4-public-context。当前新问题包的 anchors、来源和视图 revision 均进入身份；global 选集规则不变；新内容发行到新缓存身份，旧包字节不变。既有 runtime/semantic_identity/preparation_revision 覆盖新 helper；旧冻结阶段拒绝不匹配的新运行时，不静默重解释。

**READY 的唯一质量条件。** `critic.json.scoring` 必需且仅含 direction=higher_is_better、aggregation=seed_balanced_mean、有限正 ready_threshold=τ、非空有界 description。没有默认阈值和自动归一化，不强制0～1尺度。evaluate 仅返回有限非负 score 和 measurements；旧 ready 返回、旧 helper 参数明确拒绝。quality metrics 只能 ranking/diagnostic，不允许 gate。在线 effect 的 gate 与 pass/fail/unknown 独立保留。

每 seed 先平均 quality score，再对 seed 等权平均得到精确 Fraction Q；排名和 `Q ≥ τ` 使用同一个精确值。score_q 只作百万倍量化展示，不参与同分或退出。精确同分保留冠军优先，再按稳定版本 ID 排序；逐 case 比较也不先量化。

`candidate_summary(rows,case_plan,scoring)` 验证固定 ID 集、无重复/额外/缺失、quality 非空且全部正式 scored、无候选错误、拒绝正确后才能 eligible。score_exact、score_q、score_threshold_met、evidence_complete、覆盖和合同通过率分别记录；合同通过只表示格式合法。候选级 ready 由 Host 推导为 eligible && evidence_complete && Q≥τ，允许个别 case 低分，不增设逐 case 门槛。高分缺证据为 INSUFFICIENT_EVIDENCE；低分即便缺证据仍继续至原 cap。首轮高分可退出；cap 用尽仍可交付最佳 eligible Top1，但保留未达标状态。共用 critic 实现错误停止该 epoch 比较，不记成工具零分；Host 可沿原 A2 链共用两次额度技术返修，新 epoch 全候选重评。低分、同分、候选错误及科学性争议不触发返修。

**小例与正式分类分开。** self_test_cases.json 是 1–5 例 JSON 列表，优先真实 case_ref，也可用独立 synthetic case/参考。同一 prepared case_ref 的 classifier 只调用一次，各 quality 示例输出评分一次；prepared/synthetic 自测均不重跑 preparer。真实提取与 schema/来源校验由 prepare_cases 执行，case loader 与可信收据仍绑定当前 target/preparer 和运行时。保留有限评分、必要指标和短错误定位。没有 pair ID／角色、完整诊断答案、全量分类、确定性复跑、optional-reference 变体或 Q_bad/τ/Q_good 校准。合成例子不进入正式 case 集。

**功能两个入口。** evaluate 独立评分，同一功能的 output_quality 复用纯测量。execution_effect 显式声明真实动作观察点与功能规则；Host 用固定事件骨架做少量实现检查，缺证据保留 unknown/not_tested。小例通过不产生 READY，不证明物理效果。正式 case_plan 由接受阶段完整分类，candidate_summary 和完整评分规则不变；详见 §2.10／§18。

**反馈与消费。** prepared 首屏顺序为 version、summary、preview、preparation_contract、target，直接展示原 attempted/case_count/exclusion_counts/seed_counts/binding_counts/errors_path，不额外扫描。U_ref 保留原定义：本问题新候选中的诊断参照；improve/regress/tie 不表示相对原工具、当前程序或真实任务成功率的改进。不增加自动 baseline 抽取平台；有价值时用 A4 原候选名额做可解释的同构旧/新决策对照。A4 核对真实公开输入和 normal/rejection 的实际控制流，A5 在原 notes 区分 output_quality、execution_effect、实际采用、fallback 与任务结果，不增加入池成功率门槛或自动因果结论。

实施与 CPU 验收记录见 [12/10 内循环验收](../../validation/inner_loop_correctness_20261210/README.md)。CPU 验收与后续模型/真实任务收益分开报告；按用户新授权，仅在 CPU 验收通过后启动新三任务实验。

### 2.9 12/11 A2 稳定性与 critic 功能区分度

本节落实 `Ours_A2_Stability_Critic_Quality_Review_20261211.md`。READY、精确聚合、候选数量和最大内轮数保持原规则；不强制跑满三轮，不增加统一阈值、任意样本数/seed 数门槛或新的科学评审 Agent。

**功能指导与测量。** A2 从消费者功能、独立证据、现实好坏例和最低有用质量定义评分，不让格式、常数、自报 confidence/probe/residual 掩盖缺陷。选定测量按独立预期和合理容差检查，不要求所有诊断精确答案；必要指标不能缺失、补 0 或靠吞异常完成。output_pointer 只核对字段相等，applicability 说明不能暗改分母。

**覆盖语义。** 小例报告只给 sample_count、执行与错误／未测项，不冒充完整 case_coverage 或阈值校准。正式 feedback 仍基于完整 case_plan 给出 quality/rejection/unscorable、seed 与 evidence_complete；困难或历史失败仍可为 quality，缺必要参考是 unscorable，evidence_complete 不证明科学覆盖充分。

**有界运行期返修。** 新签发 A2 capability 标记 `a2_evaluation_repair_version=1`。合法正式评分调用中 critic 异常、非法 assessment 或必需指标缺失形成 CriticInvalidEvaluation；取消、隔离/依赖故障和身份矛盾保持停止。原两次最终交付修复和运行期返修共用一条 attempts 授权链、repair_index、原 native session/工作区/预算。已接受 attempt 的 evaluation_repair.json 记录前驱 epoch、准确失败证据、只读 repair 附件身份及唯一后继 job；不改原 capability.files，也不开放任意路径。缺少追加回归仍是可修复交付缺陷，只能用剩余额度；改变冻结设计则结束该问题。

运行期只允许改 critic.py 和 self_test_cases.json：在最多 5 例中纳入准确失败的 case_ref/合法 output 与独立期望，可替换其他实现例子，保留例子的独立期望不能偷改。critic.json 全字段、target、preparer、正式 cases/分类及完整 contract 保持冻结；正式 case_plan 直接沿用，不因实现返修重分类。新收据绑定当前代码、小例和授权失败附件；新 epoch 全候选统一重评，未变工具调用缓存复用。旧 state、acceptance、seal、epoch 和内轮回执保留，原最多两次续接及预算不重置。

**候选与恢复。** 内轮先保存候选版本/封存交付绑定及生成诊断；恢复直接重建已有候选，不重新调用 A3。修复不增加内轮。工具 code/完整 contract/preparer/输入/依赖未变则工具 version 不变，复用既有原始调用缓存；新 critic 必须对全部已有候选统一重评。旧 epoch 的分数、READY、冠军和反馈不进入新排名，当前 epoch 的完成 receipt 可用于恢复同分冠军与确定性诊断。新反馈/receipt/search_exit 均有 epoch 作用域；下游 handoff、C_t、registry/effect 使用新评价。

历史 A3 stage_context 继续保留当时 epoch，只允许同一问题授权祖先 epoch，且完整 contract、preparer、case 身份和分类均一致。当前状态读取统一通过 current_evaluation，不把根初版 state 冒充当前版本。

**失败外轮。** controller 只降级已由原 A2 链核验的 A2PreparationFailed，failed 行不读取不存在的 state、无假 handoff。全部无工具的失败外轮终态绑定 outer、A1 清单、失败摘要、before=after Pool 和未变演化最优；恢复先验真此终态，不走正常排名/A5/wave 分支，不增加 waves/seen，不把 success 改 true。下一 A1 通过已有 previous_preparation 看见失败原因。五外轮耗尽沿原无演化分支评测，不无限续轮。

**旧实验边界。** 不删除或放松 stage_runtime_revision、隔离、输入/SHA/收据/epoch 校验。旧格式只保留原接受交付的读取，不给旧 capability 授权新运行期返修；旧实验采用新流程续跑需原目录与原运行时的专项验收。本轮保持实验停止，不拼接两个 run、不自动重跑或恢复真实任务。

验证范围与限制见 [12/11 验收记录](../../validation/a2_stability_critic_quality_20261211/README.md)。模型调用边界用受控 stub 验证会话/额度/恢复，工具/critic 缓存验证使用真实隔离子进程；不将这些检查表述为真实模型或机器人成功率提高。

### 2.10 必须保留：真实工具功能判定与执行片段打包

本节将原来分散的机制串成长期合同。历史实现、当前实现和后续提示词／自测／交付重构都必须保留这条链路；不为此增加在线评审 Agent、报告或通用校验框架。已有框架存在，不代表每次 A2 都写出了足够有效的功能判据；当前交付指导与小例实现检查见 §18。

#### 2.10.1 三种评价分别回答什么

| 对象 | 依据与结果 | 不能替代什么 |
| --- | --- | --- |
| 正式离线工具评价 | A2 冻结的 case、独立参考及评分公式；Host 对正式分数聚合，并按冻结阈值判断 READY | 不是一次实际执行片段的成功标签 |
| 真实调用的局部功能判定 | A2 的 `check_effect` 对该调用的输出或关联执行证据判 `pass / fail / unknown` | 不是整任务成功率，也不自动证明因果贡献 |
| 官方整任务评价 | 任务 evaluator 的 `task_outcome` 与 `progress` | 不能将本任务中的所有工具一律标为成功或失败 |

离线 READY 必须由正式离线分数达到冻结要求产生；自测通过、输出格式合法、局部 effect 为 pass、所谓硬约束全通过，都不能代替足够高的功能分数。内轮上限是最多可进行的轮数，不要求跑满；是否 READY 和为什么退出必须从正式分数及已有合法终态解释。

#### 2.10.2 A2 的两个入口与功能规则

同一个冻结 `critic.py` 必须保留 `evaluate(output, case, api)` 和 `check_effect(event, api)`。当前协议下 evaluate 返回 score 与 measurements，Host 负责聚合和 READY；check_effect 返回 `{"status":"pass"|"fail"|"unknown","measurements":{...},"reason":"..."}`。历史 12.2 evaluate 曾返回 ready，不将该旧字段恢复到当前协议。`classify_case` 继续服务正式 case 分类，不替代这两个入口。

A2 的最终工具定义、评价代码及配置应说明：

- 评价什么功能、供哪个消费者使用，以及有用结果的标准。
- 真实调用的哪个输出／角色属于本目标；多个输出共同评价时声明 subject_roles。
- 在输出可用时评价，还是在后续哪个实际操作完成后评价。
- 需要哪些独立参考、执行前后观测、测量量、单位／坐标与判定阈值。
- 满足、违反该功能标准以及无法判断的条件；不能只写一个未落实的函数名。

这些内容沿用 target、contract、`critic.json` 的 effects/references/parameters 等现有定义与 `check_effect` 实现；不新增一份人工报告。effects 中声明 kind、checkpoint、subject 角色和参考名，Host 规范化并关联实际调用。A2 负责选择功能标准，不能把工具自报的 success/source/probe/residual 当作独立真实性证据。

| 判定维度 | 合法观察点 | 需要的证据 |
| --- | --- | --- |
| `output_quality` | `subject_output_available` | 当前输入、真实输出与独立参考；例如位置误差、估计精度、决策正确性 |
| `execution_effect` | `consumer_completed` 或 `after_<公开操作名>` | 该输出返回后，关联消费者实际执行的操作及对应观测／参考 |

纯计算工具可以只评价有独立依据的输出功能，不强迫所有工具具备物理效果。需要实际动作才能验证的目标必须明确执行效果规则；输出存在、schema 正确、API 返回、预测可行或候选自报成功，都不能单独证明动作效果。同一功能的离线 evaluate 与在线 output_quality 应复用纯测量逻辑；在线观察缺失时不能用离线样例或预测补成成功。

#### 2.10.3 三态、未覆盖与实现错误

| 情况 | 保存及解释方式 |
| --- | --- |
| 证据足够，满足该功能标准 | `pass`，记录测量与原因 |
| 证据足够，违反该功能标准 | `fail`，记录测量与原因；不据此宣称该工具独自导致整任务失败 |
| 必要观察点未达到、观测／参考缺失或功能结论无法成立 | `unknown`，保留准确原因；不能补成 pass 或 fail |
| 工具没有被实际调用 | 未调用／未覆盖；不伪造一次 unknown 调用 |
| 工具调用 raised/interrupted | 保存真实 runtime 状态；没有足够功能证据时不伪造功能结论 |
| critic 异常、非法返回或必需测量缺失 | 保留 `checker_error`、`error_domain=checker`、`evaluation_complete=false`；不是普通证据缺失，也不是工具功能失败 |

缺 role／绑定失败与正常参考不可用要保留各自 reason_code/error_domain；声明非法、版本矛盾和完整性错误沿原明确失败路径处理，不能统一吞成 unknown。当前 checker 错误的记录也可能保留 unknown 状态，消费者必须同时看错误与完成标记，不得只看 status 将其当成正常完成的功能评价。在线错误不得自动套用仅针对正式离线错误的返修路径；返修范围仍以既有授权合同为准。

#### 2.10.4 从真实调用到可读工作包

1. **A4 集成。** 用 `tools.effect(context)` 包住 `scope.call(...)`、消费该输出的决策和相关公共动作，直到声明的观察点结束；显式输入仍遵守原 input_delivery。Host 记录 invocation、scope、消费者 uses、操作和观测，不靠 Agent 事后自由猜测片段归属。
2. **Monitor 采集。** 保存真实调用、返回／异常、输入输出、subject_role、consumer operations 和 capture；沿 §2.5 保留实际顺序边界。输出返回前的操作、另一 scope 或未来调用的观测不能验证当前输出的后续效果。
3. **效果解释。** `effects.classify` 查到实际工具版本对应的冻结评价，按声明 checkpoint 装配 event 与同观察点参考，再调用 `check_effect`。event 中 public_context、subjects、checkpoint 与 api.resolve 沿现有固定接口提供；缺所需 checkpoint／角色／参考时由 Host 保留 unknown，不冒充已经执行 checker。
4. **effect 保存。** 保留 effect_id、goal_id、epoch_id、准确合同绑定、Q、goal_kind、subjects、scope_id、checkpoint_ref、consumer_event_ids、状态、测量、原因及错误／完成标记。subjects 是真实 invocation ID；联合目标保留多个 subjects，不拆成各工具独立因果收益。
5. **片段组织。** `rebuffer.public_trace` 按真实 scope 组织 calls、operations、consumer_events、public_observations；未分 scope 的公开调用仍保留。`trace_body` 按 subjects 将已有 effect 关联到包含相应调用的 fragment，不重新发明评价。
6. **方向视图与附件。** `views.direction_trace` 保留目标相关的 subjects、消费事件、操作、capture 和必要调用关系；Rebuffer 沿 §6、§10、§13 保留准确版本／调用／effect 到片段的索引及可达附件。L1 给定位和统计，L2 给局部结果与证据正文，L3 按需给大值；不能因压缩首屏删掉三态、原因或证据入口。
7. **后续消费。** A1 用于区分集成缺陷与能力缺口，A2 用于设计下一评价，A4 查看真实采用与动作，A5 结合完整官方统计维护 Pool。局部标签、是否实际使用、fallback 和整任务结果保持可区分。

原始公开 trace 可以在没有效果标签时形成片段，但不能将“已打包”写成“已完成有效功能评价”。记录包只公开既定权限内的评价结果与业务证据，不泄漏私有参考原值；不为补在线标签开放新观测、实时 solver 或跨阶段私有权限。

#### 2.10.5 unknown 的索引与统计不能丢失

`services.wave` 的 `success_records`、`failure_records` 分别是 pass/fail 快捷列表；完整 effects 才包含全部三态。没有单独的 unknown_records 字段不等于不存在 unknown；下游不能只读取两个快捷列表再声称拿到了全部效果记录。

`records.history` 的方向历史抽样保留 fail、unknown、pass 三类。现有 trace 级 `fail > unknown > pass` 只服务混合记录的抽样分组，不覆盖每条 effect，也不等于某工具或整任务的唯一结论。Rebuffer 的 trace/fragment、effect/condition 查询和统计均保留三态与原关联。

runtime 调用统计、output_quality、execution_effect 与 task_outcomes 分开。没有声明／没有观测相应维度时保留 not_requested 或相应未覆盖语义，不能填成 100% 成功。单调用目标的已知覆盖率使用 `(pass+fail)/(pass+fail+unknown)`，已观测通过率使用 `pass/(pass+fail)`，分母为零时不报 100%；联合目标单列。checker_error 属于无有效功能判定，必须保留错误数与完成标记解释覆盖，不把其 unknown 当功能失败或纳入 pass/fail 分母。

#### 2.10.6 历史依据、已知缺口与修改验收

已直接从 GitHub 核对：12.2 的 [target_critic.md](https://github.com/yutonglilili/benchmark_new/blob/06eabc01/My_Project/policies/ours/tool_pool/prompts/target_critic.md) 与 [effects.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc01/My_Project/policies/ours/tool_pool/effects.py) 已有双入口、真实 checkpoint 与三态；12.7 的 [rebuffer.py](https://github.com/yutonglilili/benchmark_new/blob/5886e76e/My_Project/policies/ours/tool_pool/rebuffer.py) 与 [records.py](https://github.com/yutonglilili/benchmark_new/blob/5886e76e/My_Project/policies/ours/tool_pool/records.py) 已有按 scope/subjects 关联片段及三类历史抽样。历史源码用于证明机制来源，不替代当前 §2.5／§2.6 的更严格时间边界和合法 checkpoint 合同。

12/11 完成实验的 critic 定义归档（历史路径 `Ours_Three_Task_Experiment_20261211/analysis/critic_sources.zip`） 共 23 份：15 份省略 effects 而使用默认 output_quality，8 份只显式声明 output_quality，0 份显式声明 execution_effect。这个事实说明后续实际动作效果规则没有明确交付，不代表框架已删除，也不能仅凭 kind 断言每个输出判据都无效。完整结果见 实验汇总（历史路径 `Ours_Three_Task_Experiment_20261211/README.md`）。

后续改动阶段提示、self_test、交付、冻结评价、Monitor、分类、统计或记录包时，保留本节对应的实际行为，不以改名或删检查为由静默删除机制。相关修改用少量局部回放核对：有效成功／失败、缺证据 unknown、checker_error、未调用、联合 subjects，以及整任务失败但局部工具成功；验证每条结果仍能读到正确调用、片段、观测与附件。采用现有生产入口，按改动范围选例，不要求每次全量机器人实验，不新增一套运行时门禁、哈希或兼容补丁。

## 3. 已落实的模块职责

| 模块 | 当前职责 |
| --- | --- |
| `evaluation_repair.py` | 原 A2 链的受限技术返修授权、附件/冻结设计与明确业务终态核验；不负责通用迁移或科学评分 |
| effects.py / records.py | 冻结 critic 的真实调用三态判定、调用／checkpoint 关联、三类历史抽样与分维度统计；长期合同见 §2.10 |
| record_content.py | 统一阈值与纯投影；常规数值可读，累计字节规划大值，只发布最终可达资产 |
| native.py / monitor.py | 同次复用 monitor 字节与解析内容；轻 timeline 和公开片段在原可信终态后封存 |
| rebuffer.py | 同快照、原采样选集；L1/L2/L3、准确版本/调用/capture/effect/condition、按程序实际调用和 fresh/reused 与资产登记 |
| packet_reader.py / StageTools | 统一记录、字段、资产查询；当前阶段的纯冻结查询复用导出，动态混合查询重建 |
| services.py / views.py | 阶段资源与候选来源关联；原授权历史组与准确样本源码组；事实优先首屏；A4 合同去重 |
| context_index.py / preparation.py | 原来源验真、公开顺序投影、可选历史公开绑定、原采样、版本准备与接受冻结恢复；私有参考仍只绑定 anchor |
| search.py / validation.py | 正式 metric 统计和完整反馈资源；首屏最近内轮与冠军，score-only 正式评分、精确聚合排名与阈值 READY |
| controller.py / pool.py | 短交接、成功事务 delta、原编号拒绝收据；保持选优和恢复规则 |

执行内容 schema：`ours-public-execution-v4-public-context`；布局：
`ours-three-level-records-v3-audit`。统一 CONTENT_POLICY 保存工程阈值并进入包身份；
record_content 源码进入 stage runtime，独立发布到工作区与 checker runtime。
采样命名空间仍为 `ours-rebuffer-snapshot-scope-v1`。

## 4. 工作包的实体结构

继续使用现有对象存储和只读挂载，不新增数据库或搜索服务。

| 包内文件 | 层级 | 实际内容 |
| --- | --- | --- |
| `manifest.json` | Host 身份与登记 | packet／snapshot／schema、冻结选集、内容 SHA、记录／资产登记；不要求模型先读 |
| `summary.json` | L1 | 批次事实、范围、trace／工具简表、结构与准确查询 |
| `statistics.json` | L2 | 原完整执行统计、按程序／seed 事实、工具 goal／condition 等详细统计；只含记录事实 |
| `traces/T01.json` 等 | L2 | 执行头、轻 timeline、实际 fragment 正文、普通数值、原 effects、L3 资产描述 |
| `assets/<content-sha>.<suffix>` | L3 | 原完整公开大值或附件；不再引用另一层资产索引 |

global 与 direction 使用相同结构。物理路径可复用现有 execution 前缀，但模型使用登记 ID，无须拼路径。

`statistics.json` 是完整统计正文，不是导航文件。它与 trace 同属 L2，可直接查到；不要求 Agent 先打开它才能读 trace。

```mermaid
flowchart TD
    L1["L1 批次事实与定位"] --> T["L2 trace 或工具片段"]
    L1 --> S["L2 详细执行统计"]
    T --> A["L3 明确选中的大值"]
    K["已知准确 ID 或工具版本"] --> T
    K --> A
```

L1→L2→L3 是内容粒度关系，不是固定阅读流程。Host 可以一次解析多条准确引用，模型不需要按目录逐层查询。

## 5. L1：有事实的概况，并能直接定位

### 5.1 summary.json 的固定内容

保留以下紧凑字段：

1. packet_id、snapshot_id、scope、schema、来源波次和采样覆盖说明。
2. 官方完整 cohort 的程序级结果与 fresh/reused、最近三波去重历史结果、包内样本结果；三种范围分开，明确分母。
3. trace 简表：Txx、execution／program 身份、seed、任务结果、进度、调用／错误／效果计数、直接 records 查询。
4. 准确工具版本简表与按实际执行程序的样本小表：实际调用数、有调用执行数、运行状态、原质量／效果状态计数和覆盖；给出直接工具证据查询。
5. 三层结构的一句说明、直接读取示例和详细统计入口。

从 L1 移出：逐 seed `recorded_progress` 列表、完整 goal conditions、长错误文本、所有 measurement 值、全部 fragment ID 展开、大附件列表。它们进入 L2 的相关正文或统计，不能删除。

首屏可以直接看到“哪些 trace 失败、哪个准确工具版本有异常及去哪里读”。不要求再读一个纯索引才能回答这些问题。

### 5.2 阶段首屏如何使用 L1

`render_brief()` 依次展示目标/参考身份、完整 cohort 与 fresh/reused 和按程序样本工具小表、当前 A1 判断/交接和上轮 Agent 判断及 notes、必要合同/指南、A4 当前完整业务源码、精确记录/样本源码入口。完整 trace 简表仍可直接读取 record_summary，首屏给 trace_sources 直接映射，不把全部样本源码一次内联；不注入 L2/L3 业务正文或长统计。

这些字段直接来自保存的 `summary.json`，不能由另一套计算逻辑重算。需要更完整来源信息时，原 `sections:["record_summary"]` 仍返回这份 L1。

不要另建 overview 文件。不要把几十个 trace 压成一个没有具体记录入口的总分。不能为达到固定字符数而静默丢弃 trace、工具或候选；内容异常多时保留完整导出／明确分页，记录实际首屏大小，再调整展示冗余。

### 5.3 工具定位不是按别名猜版本

L1 的工具表每行保留准确 version 和一个可执行请求，例如：

```json
{"records":["global:tool:EXACT_VERSION"]}
```

Host 内部按 manifest 中的准确版本→record/fragment 映射解开；返回实际统计及相关 L2 正文，不先返回“请再读索引”。完整映射不在首屏展开成几百个 ID。

全局包中没有某版本片段，只能说明本包覆盖情况。阶段包再结合原授权历史统计，区分未调用与未抽中。

## 6. L2：以一次判断需要的业务片段组织正文

### 6.1 trace 与 fragment 的内容

工具效果的三态、错误标记及调用归属遵守 §2.10；以下“原 effect”包括 unknown，不能只保留成功／失败快捷列表。

一个完整 fragment 请求同时返回：

- 执行身份、seed、任务结果、program 来源与合法视图身份。
- 准确工具版本、invocation_id、原调用顺序和 scope。
- 普通 inputs、output、状态、错误及记录到的公开 observation。
- 同 scope 的消费操作、checkpoint、原 effect 及完整 subjects。
- 已有 measurements 和明确的质量／效果状态；共同 effect 不拆成独立工具收益。
- 大值描述、包内资产 ID、来源字段和可直接执行的 L3 查询。

附件先按完整公开操作日志对齐 invocation/capture，再从每个操作的 manifest 独立计算闭包。fragment 只挂自身操作的闭包；共同引用的文件可在多个闭包中出现，共用原文件内容。`attachment_operations` 直接给出原 manifest 名称、manifest 资产描述，以及每个 `source_file`／`original_reference` 对应的资产描述；其中已有准确 ID、包内路径、SHA 和读取查询，不要求再反查另一份索引。

公开 manifest 原字节保持不变。原文件含私有 `full_prompt` 时继续沿用公开投影边界，明确 `public_projection=true` 并保存 `source_sha256`；不能为保持原字节而发布私有内容。

不要把 input、output、measurement、consumer 分成四个必须逐个追踪的文件。源码、冻结接口和 case 仍由阶段资源提供，不放入执行包。

### 6.2 timeline 只保存轻量顺序事实

timeline 与 fragments 的职责分别为：

- timeline 保留 call_no／invocation_id／准确 version／status、原时序信息、所属 fragment ID。
- producer 同时保存公开 context 原顺序和每次调用的有界错误摘要，供方向包复用；不把投影后的错误描述重新当成原错误计算身份。
- 完整调用正文保留在 fragment。
- 无 scope 的调用仍有自身完整 fragment；一个操作因共同 scope 在多处出现时保留关系，不改写物理调用身份。
- 统计继续按 execution＋invocation、effect_id 去重。

统计输入继续来自原完整 calls／effects，不能改为对轻 timeline 重新统计。record_statistics 使用明确的原完整 calls/effects 输入，不从轻 timeline 推算统计。

整个 trace 文件仍有完整 L2 内容：timeline 与 fragments 在同一个材料对象中。模型不必为 timeline 中一个调用再追一层文件。

### 6.3 常规数值完整展示

三维位置、四元数、3×3／4×4 矩阵、小范围列表、参数字典和已记录指标，满足下节规则时直接显示全部数值。

可读 ndarray 形式复用现有 `data_value()` 语义，例如：

```json
{
  "__ours_array__": true,
  "dtype": "float32",
  "shape": [3],
  "items": [0.125, -0.5, 1.75]
}
```

这是示意格式，不是某次真实实验值。保留原 dtype、shape 和数值精度，不四舍五入替代原数据。tuple、复数、非有限值、空数组、0、false、null 和缺失继续可区分。

producer 和 Reader 共用 `record_content.lossless_text()`。常见数值类型继续完整内联；longdouble/clongdouble 等扩展精度类型、structured dtype 和时间类型保留原 codec 文件进入 L3，不能用 float64 或字符串预览冒充无损数值。L3 full 仍使用同一判定，明确交付完整文件。

不能直接将普通小数组交给当前 `compact(full=False)`：它会变成 sample／min／max，而本方案要求正常小数组完整可读。复用 `data_value` 的小值转换逻辑，不复用它对大值的无条件递归展开。

frame、单位和四元数顺序仅来自原合同／原记录；未记录就标未记录，不添加任务特定坐标假设。

## 7. 大小判断：按实际内容，而不是只看列表长度

### 7.1 单一实现和明确初始参数

新增一个内部纯函数模块 `record_content.py`，集中维护投影、字节计数和阈值；producer、组包和 Reader 共用，不能各自写不同规则。它不依赖 controller、阶段角色或私有 reference。

本轮采用以下**工程初始值**，以后只能通过带版本的统一配置修改：

| 参数 | 初始值 | 含义 |
| --- | ---: | --- |
| `L2_VALUE_MAX_BYTES` | 8192 UTF-8 bytes | 单个可读业务值／剩余业务对象的正文上限 |
| `L2_ARRAY_MAX_ITEMS` | 256 元素 | ndarray 可在 L2 完整展示的元素数上限，同时还必须满足字节条件 |
| `L3_TEXT_MAX_BYTES` | 65536 UTF-8 bytes | 显式读取 L3 时，允许转为分页文本的原编码及可读表示大小上限；超出则返回完整验真文件 |
| `DESCRIPTION_PREVIEW_MAX_CHARS` | 160 字符 | 已有文本的短预览长度；不是原值截断或科学筛选 |

这些数值是展示载体的确定规则，不是 Agent 响应预算，不改变采样、评价、数据值或权限。没有声称 8 KiB／256 是实验最优阈值；实施后用真实冻结记录测量，再决定是否调整版本。

### 7.2 判断顺序

1. **先分清记录关系结构与业务 payload。**调用表、fragment 表、subjects、顺序、operation 关联和 provenance 不能整体消失成一个不透明 L3 附件。
2. 对 inputs／output／observation／context 的业务值、measurements 和错误正文，计算实际 UTF-8 编码大小。字典、list、tuple-codec、混合对象和深层对象均计算累计大小。
3. 对 ndarray 先检查原编码大小、dtype／shape 和元素数。只有原编码也不超过 8 KiB、元素数不超过 256，才允许恢复数组生成可读值；可读值展开后仍需不超过 8 KiB。
4. 明确的大子值先在内存中规划为 L3 描述，保留其他正常小字段。若剩余普通业务值累计仍超过 8 KiB，再将这个业务对象作为一个完整 L3 资产；不把每个普通标量拆成文件。若体积主要来自众多已登记资产描述或关系外壳，则保留 L2 结构并分页，不能仅因描述数量多就把全部大数组重新合成一个巨型原值附件。
5. 所有外置决策完成后，只发布最终引用可达的资产。父对象整体外置后，不发布仅由被替换子投影引用的孤立资产；同一 SHA 仍被其他位置引用的必须保留。
6. L3 保存**完整原公开 codec 值**，不是包含其他 asset marker 的投影。不能出现 L3→另一个 L3 索引→payload。
7. 小型深树只要总量不大就保留原树。不能只因为嵌套超过几层就强行外置。
8. 若体积主要来自大量真实调用／操作，而非某个业务值，则保留 L2 业务结构并按 fragment 运输分页，不把整个 trace 扔进 L3。

context 的关系外壳也属于结构：capture_id、operation、来源和原坐标绑定保持在 L2；对 observation、args、kwargs 等业务子值应用大小规则，不能把整个 context 连同关联身份一起外置。长 source 名称等数据性字段可以有短描述，但准确身份映射仍由 manifest 保留。

字节计数／投影采用一次遍历的大小信息，避免对每个祖先节点反复完整 encode。不能为了判断大值先 `numpy.load` 整批点云。已有 `value_schema()` 的 npy 头解析可复用。

图像、原始二进制和大点云默认作为 L3 资产。已有便宜描述可以保留；不为了生成预览新增像素扫描、全点云 min/max、模拟器查询或科学评价。

### 7.3 错误摘要不能把全文作为 key

`public_trace()` 的错误摘要遵循以下规则：

- 有原 error type／reason_code／error_domain 时用原记录字段分类。
- 没有类别时，用完整错误文本的准确 SHA 标识不同错误，并附最多 160 字符预览；不自行推断错误类别。
- 完整错误仍在对应调用的 L2 或 L3，短预览标明不完整。
- 摘要键不能含整段 traceback、SQL、长输入或其他大文本。

验收必须覆盖大字典、2048 项边界、tuple-codec、中文、深树和长错误 key，不能只测一个大 ndarray。

## 8. L3：完整大值及明确可用的入口

每个 L2 大值描述至少包含：

| 字段 | 要求 |
| --- | --- |
| `asset_id` | 当前包内稳定 ID，如 `global:A07` 或 `direction:perception:A07` |
| `type`、`encoding` | 原数据类型和现有 public codec／文件格式 |
| `encoded_nbytes` | 已保存资产的准确字节数 |
| `dtype`、`shape`／`length` | 有依据时提供；拿不到则明确 unavailable，不猜测 |
| `sha256` | 原完整资产身份 |
| `file` | 已授权材料包内的直接文件位置，不是 Host 任意路径 |
| `source` | execution／invocation／capture／原字段关系 |
| `full_query` | 直接可执行的资产请求，无需再读资产索引 |

示意：

```json
{
  "__ours_record_asset__": true,
  "asset_id": "global:A07",
  "type": "ndarray",
  "encoding": "public_codec_json",
  "dtype": "float32",
  "shape": [500000, 3],
  "encoded_nbytes": 8000208,
  "sha256": "EXACT_CONTENT_SHA",
  "file": "inputs/rebuffer/global/assets/EXACT_CONTENT_SHA.json",
  "source": {"record": "global:T01:F03", "field": "public_observations/point_cloud"},
  "value_inlined": false,
  "full_query": {"record_assets": ["global:A07"], "view": "full"}
}
```

这里的路径和字段只是格式示意，正式输出全部由 Host 按真实登记生成。坐标／单位不是每个 ndarray 都强行附加的字段。

资产描述本身也必须保持短小：只描述根类型、大小、shape/dtype、长度及必要来源，不对大字典再次展开完整递归 `fields`，不把大字段名或全部子对象 schema 塞回描述。dtype 超过 160 字符时改用准确的 dtype_kind、itemsize、field_count、短预览及 `dtype_complete=false`，明确完整 dtype 位于原 npy 文件头；原资产不变。

资产登记在 manifest 内；同一内容多处引用复用一个对象。资产 ID 根据包内最终可达的 `(SHA, encoding)` 集合稳定生成，恢复不重新随遍历顺序编号。不同 scope 的授权登记独立，不能凭同 SHA 自动获得另一个包的资产。

资产绑定是纯转换：保留原相对路径，每次出现创建独立描述，只加一次 workspace 前缀，并将当前 record／field／execution／invocation／capture 写入该次来源。注册表聚合所有来源，不原地改写共享描述；L2 直接路径与按 ID 取得的文件内容一致。

大对象原值完整保存，但模型不必把全部像素或点坐标都读进上下文。`record_assets + full` 的返回由类型和统一阈值决定，不新增第三个模式参数：图片、二进制和原编码超过64 KiB的对象返回验真的完整文件及格式；其他可文本化对象只有在原编码与可读展开都不超过64 KiB时才返回完整可读值并分页。若小编码展开后超限，也返回完整文件，不截断值。文件型响应明确 `delivery=file`、原值可完整取得、未在文本中展开；文本型明确 `delivery=text` 和分页状态。full表示取得所选资产的完整内容，不承诺所有内容都转成模型文本。

需要处理文件型内容时，复用当前阶段已有文件／Python／图像查看能力；不假设某个阶段拥有未提供的视觉工具。该64 KiB规则是读取呈现规则，不改变L3原资产、授权或科学数据，也不是模型硬预算。

本轮不新增数组切片语言、通用搜索表达式或专门文件服务。若后续真实调用证明某种切片频繁且确有收益，再单独增加有边界的结构化选择；不要预先增加推理负担。

## 9. Reader：一个工具，直接选择明确内容

继续使用 `packet_read`。保留旧 records 字符串数组，增加两类参数 `record_fields` 和 `record_assets`；不增加新的模型工具。

### 9.1 records 的选择语法

| 选择项 | 返回的实际内容 |
| --- | --- |
| `global:T01` | T01 的完整 L2 正文；大值仍为 L3 描述 |
| `global:T01:F03` | 自包含 fragment 正文和必要执行头 |
| `global:tool:EXACT_VERSION` | 该准确版本的包内完整统计及关联 fragment 正文，去重后分页 |
| `global:statistics` | 包内详细执行统计正文 |
| `direction:EXACT_Q:T01:F03` | 对应方向的准确片段 |
| `direction:EXACT_Q:tool:EXACT_VERSION` | 对应方向、准确版本的统计与片段 |
| `direction:EXACT_Q:statistics` | 对应方向包的详细记录统计，明确所用方向及分母 |

Host 解析版本选择时只匹配 manifest 已登记的完整 version 字符串，不按 alias 查“最新工具”，不扫描磁盘找相似名称。没有匹配时返回匹配数 0、准确 scope 和覆盖说明，不能扩大到其他包。

工具版本选择只在当前已冻结选集内检索，不产生新的采样或新的诊断证据。若多个选择命中相同 fragment，正文只返回一次，保留各选择到结果的关联。

工具选择的逻辑 `value` 固定为 `statistics`、`fragments`、`selection_matches`、`coverage` 四部分：statistics是该版本在当前包内的完整统计，fragments是带record_id/execution/fragment的正文，selection_matches说明选择项匹配了什么，coverage明确样本范围。`statistics`入口的各子集合分别注明官方完整cohort、授权历史或本包样本，不把“完整输出”写成“全历史统计”。

混合请求trace、其fragment和工具版本时，先按各选择的逻辑对象解释record_fields，再按准确fragment身份合并重叠正文；selection_matches可用同一响应内的JSON Pointer指向已返回内容。所有被引用正文必须在同一响应的完整导出中，无须模型再调用工具。保持旧单一选择的返回兼容，不用这种内部去重制造新的文件索引层。

### 9.2 调用示例

```python
# 一次获取两个与当前判断相关的 L2 片段。
packet_read({"records": ["global:T01:F03", "global:T02:F01"]})

# 只知道准确工具版本，也可一次直接获得统计及关联正文。
packet_read({"records": ["global:tool:EXACT_VERSION"]})

# 已知字段，只看这一部分。路径相对该 record 返回的 value。
packet_read({
    "records": ["global:T01:F03"],
    "record_fields": ["/fragment/calls/0/inputs", "/fragment/calls/0/output", "/fragment/effects"]
})

# 仅检查具体 L3 资产描述；不加载像素或整个数组。
packet_read({"record_assets": ["global:A07"]})

# 明确读取这个 L3 资产；只处理它，不展开相邻资产。
packet_read({"record_assets": ["global:A07"], "view": "full"})

# 可以将彼此独立的记录需求和阶段接口需求合并为一次调用。
packet_read({"records": ["global:T01:F03"], "tools": ["EXACT_ALIAS"]})
```

`record_fields` 使用已有分页采用的 JSON Pointer 规则，支持精确键和数组索引，正确处理 `/` 与 `~` 转义。禁止通配符、递归表达式和文件路径。只有存在 records 时可用；批量选择的返回结构不同、字段并非共同存在时，拆为准确记录请求，不猜测或静默跳过。

字段不存在时返回该父节点的可用键和具体记录身份，不返回全目录。投影响应标明原 pointer 和 `projection_complete`，不能伪装成看完了整个 trace。大量字段名只分页展示，不变成一条超长错误消息。

### 9.3 视图语义必须写死

| 查询类型 | 默认／summary | full |
| --- | --- | --- |
| records | 完整所选 L2 正文，常规小值完整，大值引用 | 同样不跨到 L3；保证所选 L2 内容可完整导出 |
| record_assets | 已选资产的描述与直接读取入口 | 读取且验证明确选中的原资产；按内容类型返回可读值或已授权完整文件 |
| cases/materials | 保留当前阶段资源的原语义 | 保留当前语义，不因本次改 records 暗改 |
| sections/tools/source | 保留原语义及权限 | 不扩大授权 |

同时选择 records 和 record_assets 并使用 full 时，只展开显式 record_assets 指定的资产。没有显式选择的 L3 都保持描述。

这里允许 records 的 summary/full 在内容上相同。关键是文案、格式和完整性准确，不要求人为制造差别。

字段投影先相对各自选择对象解释 JSON Pointer，再按原 fragment 身份合并重叠正文。工具 `/fragments`、trace `/fragments`、直接 fragment、根和部分字段采用同一规则；`selection_ref` 只指向该次完整导出中实际请求并返回的内容，分页不改变引用目标。字段错误返回父 JSON Pointer、可执行的父节点查询，以及 `available_complete`，不把前 12 个键冒充完整集合。

### 9.4 完整性与分页

保留原 `source_version`、`export_version`、`next_query`、`exported_complete`、`displayed_complete`，新增或明确记录以下含义：

- 包选集完整，不代表包含全部历史执行。
- L2 完整，不代表其 L3 已展开。
- L3 描述完整，不代表原值已展示。
- 完整导出已生成，不代表模型已看完全部页。

默认页按完整请求对象／fragment／字段分块，尽量保留一次判断的上下文。同一个超大片段必须拆页时，每页带 record、fragment、invocation／pointer 身份；不能只返回一段脱离来源的数组。

`next_query` 原样携带所有选择、投影和视图；改选择就开始新查询。保持原运输容量，不通过提高上下文预算解决布局问题。

当前 response 的冻结查询续页方式为：首次生成绑定当前 stage/source/query 的导出与分块信息；同一查询续页复用它。复用只限当前阶段及该冻结查询，不缓存 prepare 后会改变的动态状态。

使用现有导出机制，在 StageTools 对象中保留很小的查询→导出身份映射，传给新建 Reader；不建立跨阶段数据库。CLI 没有 Host 内存状态时允许按原路径重新计算，不信任模型可写的 receipt。导出文件被修改、源绑定改变、请求参数不一致时拒绝或从权威来源重建；不能只因为某个 export 文件存在就跳过验证。

本轮只对纯immutable records／record_assets查询复用导出；混合sections、prepared、stage_status、materials、cases、tools或source等阶段资源时整体按原路径重新计算，避免初始source_version不能反映prepare动态变化的问题。Host映射只保存查询身份、源绑定、导出校验身份和分块位置，不另存一份完整业务数据。

## 10. 工具片段与当前候选的关联

### 10.1 通用记录包建立准确映射

真实调用、判定和片段的完整链路见 §2.10.4；这里的映射必须同时支持 pass、fail、unknown，联合目标保留全部 subjects。

组包时根据已有 invocation/version/scope/context 生成：

- accurate version → 当前包内 record／fragment。
- 原统计 condition／effect → 对应 fragment。
- execution／capture／invocation → 当前包内记录位置。

manifest 可以保存完整机器映射；L1 给能直接执行的工具选择请求，L2 含实际正文。模型不先读取 manifest。不能把原 `execution_stats/<version>/<goal>/<condition>` 逻辑标签继续伪装成可打开的文件路径。

### 10.2 阶段包关联当前候选

每个当前候选的阶段信息补充：准确 version、problem/epoch、已有 use_plan、问题来源记录入口、同版本历史真实调用入口、覆盖状态。

Host 从现有 `source_contexts`、冻结候选和记录映射生成，不让 Agent 写新来源报告。必须区分：

| 状态 | 意义 |
| --- | --- |
| `in_packet` | 当前包内有准确关联，可直接读取 |
| `outside_sample` | 原授权历史有来源／调用，本包未抽中 |
| `no_recorded_calls` | 在明确的完整授权历史范围内无调用记录 |
| `not_recorded` | 原始关联未记录，不能据此判断是否调用 |

问题来源不在本包时，保留原合法阶段资源入口或明确缺口，不为了“补链接”改变采样范围。多个工具共同产生一个 effect 时，链接指向共同片段，不能生成各工具独立因果结论。

## 11. 各阶段按什么顺序看材料

以下是现有阶段步骤内的普适引导，不增加新阶段或强制阅读次数。

| 阶段 | 初始已提供 | 需要补材料时 | L3 何时读 |
| --- | --- | --- | --- |
| A1 | 当前参考/官方结果、global L1、完整紧凑工具目录、公开来源概况、前轮判断及准备反馈 | 确定功能目标、消费者与证据引用 | 所选公开大内容确有必要时 |
| A2 | 完整本问题、direction queries、受限 context 概况、紧凑工具/参考能力目录、design 指南 | 确定最终合同、准备真实 case、实现双入口并做少量自测 | 本问题大输入确有必要时 |
| A3 | 完整冻结合同、评价说明、case 概况、上轮三个正式候选及必要冠军、短诊断 | 直接取相关 case、诊断、实现或方向片段，不每个内轮重读整个方向包 | 具体 case 的大输入或某次真实记录的附件确有必要时 |
| A4 | 完整当前业务源码、必要接口、候选完整合同／use_plan、短交接、候选证据关联 | 围绕具体集成／输入／消费／失败问题读片段；已有事实足够就直接设计程序 | 需要核对某个具体大值时；不要求每候选都读附件 |
| A5 | 原官方维护统计、当前波／历史范围、活动 Pool／候选、程序选择、已有 notes 和 L1 | 针对矛盾、共同 effect、缺证据查具体调用／实现 | 确有具体争议而正文不足时 |

A4 全业务源码、A3 完整冻结合同直接提供；不因字符预算截断当前业务源码。样本源码按组读取，不把全部历史业务源码塞进首屏。

A1/A2 共用 facts.tools 的完整紧凑目录：alias、精确 version、signature、简短 purpose、locked/side_effect、依赖、必要 input_delivery/坐标单位字段和准确 contract_query。不截断条目数，完整大 schema、说明和源码按需读；A3/A4 原接口需求不缩短。A2 reference_capabilities 原样投影各 profile 的 selectors 定义，缺省不伪造；参数说明不代表每个 case 都有参考，实际可用性仍查询原 inventory/授权 reference，不注入私有数值。

A5 计数依据仍是原完整去重维护统计，不用抽样记录包重新估算。A1 按证据发现问题，A2 按 §2.4 读取本活动指南，并可合批相关证据。任何阶段都不要求为了证明“看过包”而强制调用 packet_read，Host 不以阅读记录验收科学质量。

## 12. 一并补齐已有反馈与交接缺口

### 12.1 Top1 短交接

`controller.delivery_summaries()`：从已有 problem_state 和 search_exit 取 `known_issues`、`stop_reason`，和已有 version、use_plan、coverage 一起传给 A4/A5。已有判断标明来源，不能冒充正式测量。缺值明确未记录，不让 Agent 新写报告。

### 12.2 A3 指标与首屏

1. 在正式评分出口，从原完整 scored-quality 集合保存各 metric 的 present_n、missing_n 和已有有效数值统计。
2. 保留合法 0，缺失不补 0；不从抽样 diagnostics 推总体，不根据自然语言 applicability 缩分母。
3. 完整正式反馈保留在阶段资源。
4. 首屏只展示上一内轮三个已经正式评分的候选，以及需要比较的当前冠军；相同版本去重。失败提交单列，不能填成 0 分候选。初轮没有正式结果就明确没有。
5. 整组回滚时同时撤销该组展示统计，正式 score_q、READY、冠军选择不变。
6. 首屏保留准确 `U_ref` 和存在状态；固定说明 U_ref 是本问题新候选的诊断参照，improve/regress/tie 只相对它，不代表相对原工具、当前程序或真实任务成功率；champion 是正式选优结果。参照可以不在上一内轮候选中，不因此重新展示全部历史。
7. 展示 metric 均值用精确有理数求和后再转换，并检查最终有限性，避免有限大数先相加溢出；count、missing、scope 和正式评分不变。

### 12.3 历史源码

`services.packet()` 保留 `mount_current_program()` 的返回元数据；`views.task_packet()` 为原已授权 A3/A5 历史程序注册准确 program_id 对应 source ID。A1/A2/A4 仅增加已发布选中 trace 对应的实际物理源码 sample 组授权，不开放任意 historical_programs；详见 §2.7。不因同名 policy.py 覆盖当前源码。

### 12.4 Pool 变化与拒绝候选

- 在原 maintenance_receipt 中追加 Host 从成功事务产生的简短 add/remove/replace 版本变化；下一 A1 直接收到。notes 现有传递继续保留，失败发布不能生成成功 delta。
- 被拒候选收据保存 candidate_index、candidate_name、error；合法 program_order 与物理 hash 不变。

### 12.5 A4 接口去重

首屏候选完整合同只展示一次。工具能力目录保留 alias/version、用途、签名和准确合同入口，不再重复整份候选输入输出。共同坐标定义统一显示一次；接口声明与完整合同依然可直接读取，不能靠删除必要接口节省 token。

完整 `use_plan` 只在 `candidate_contracts` 显示；问题摘要和候选关联使用同一首屏的 `candidate_contracts/<index>/use_plan` 引用。阶段完整事实仍保留原计划，首屏无需额外读取才能看到它。

## 13. 生产、存储、转移与验真的完整链

### 13.1 producer 出口

1. 可信终态成立后读取 monitor／context 一次，供 call_index 与公开内容生成共用。
2. 构造执行头、轻 timeline、原 scope/capture 关系和 L2 公开片段。
3. 通过统一 `record_content` 规划小值可读投影和 L3 资产；不运行新 checker，不作任务因果推断。
4. 最终可达资产按内容身份保存一次，public_trace 绑定 monitor SHA。
5. public_trace、资产和原证据纳入最终 trace 文件清单及 SHA。public_trace 不内嵌包含自己的最终 trace SHA。

producer 此时只登记与消费scope无关的原资产SHA、encoding、大小和物理来源。`global:Axx`、包内T/F映射、workspace路径在Rebuffer确定选集与scope后生成，不能让这些展示身份反向进入原资产SHA。

### 13.2 原评价出口

双入口职责、真实 checkpoint、三态／checker_error 与打包关联以 §2.10 为长期合同。提示词或自测重构不能只保留离线 evaluate 而删除 check_effect，也不能只保留函数名却丢掉实际调用和片段索引。

继续由原 effects.classify 产生准确 registry/epoch/contract/interpretation 绑定的公开效果；物理数据和评价解释分开。包只挂接已有评价，不新增科学测量。私有参考仍留受限存储。

评价阶段后来附加的 measurements、reason／error 和公开诊断值，同样经过统一大小规则；不能因为它们产生在 producer 之后就绕过分层。effect 身份、subjects、状态与来源关系仍留在 L2，大的业务测量值进入 L3。

A3 离线评分出口保存正式比较、metric 小统计与原诊断，进入阶段资源；不混入通用执行包。

### 13.3 Rebuffer 组包

1. 按原快照、scope 和稳定 RNG 选集。
2. global 优先使用已封存的公开内容和必要的小附件关系，不重新完整重建 monitor。
3. direction 从当前 schema 的 producer 内容恢复原公开调用／context 顺序，复用原 `direction_trace` closure 选择调用、parent、consumer、operation、capture 和 effects，不恢复 L3 原值。五个方向已用原 monitor 路径逐字段对照，包括嵌套调用、长错误、effects 和附件集合。旧 producer schema 或没有 public_trace 的记录仍读取原封存 monitor 派生新包；旧冻结包本身不重写。
4. 生成固定 T/F 身份、工具映射和最终可达资产登记；生成 L1、L2 统计和正文。
5. 内容先发布，manifest 最后发布。所有消费者共用相同文件字节。
6. trace 选择与历史离线结果加载分开调用，避免只需要执行包时仍解码之后会丢弃的 offline results；保持原 RNG 选择语义。

history 先抽 trace，再用同一个 RNG 抽历史离线结果。纯执行包使用 include_results=False 停在 trace 选择后；阶段需要离线结果时以相同 RNG 输入运行原完整选择顺序；不能重新seed后直接抽results，否则72条离线结果集合会发生非预期变化。

### 13.4 I/O 优化的明确边界

checksums.py 只允许一次 publication 内去重，不提供跨阶段可信缓存。新发布内容复用本次验真字节与对象摘要；已有包重新挂载保持流式完整性校验，不凭 mtime/size 跳过。

本轮实施这些确定且简单的优化：

- 一次处理内按原资产身份去重 native.read、store_object、哈希及重复编码。
- 对同一个已验真字节缓冲直接计算并沿用本次操作的摘要，避免同一操作重新读同文件。
- 需要读取文件哈希时使用流式 hashing，避免 `read_bytes()` 将整附件再复制到内存。
- producer 已有公共内容时不重建全部 monitor；默认 records 不恢复任何 L3 数组。
- 保留跨阶段挂载／恢复的原可信验证边界。进入 L3 读取时仍按现有可信规则验证所选资产。

“默认 records 不读 L3”指 Reader 的业务加载／解码；阶段挂载的完整性验证可能仍读取 L3 原始字节。性能报告必须把两者分开，不能写成整个系统零附件 I/O。

本轮不承诺消除跨阶段全部 SHA 读取。先消除已证实的重复构造、重复解码与同一次处理重复资产；后续只有实测表明挂载验证是主要瓶颈时，才单独设计有明确可信保证的延迟验证。不能用弱化科学证据完整性换速度。

### 13.5 版本与恢复

- 记录内容 schema／layout revision 升级，阈值与投影实现进入身份。
- L1 展示独立 SUMMARY_REVISION 进入发布身份，不能借升级展示改变采样 namespace 或随机种子。
- 采样规则本身不变，不为排版升级再改 sampling RNG 命名空间。
- 同快照新版包与旧包可有不同 packet_id，但冻结选集应在相同采样身份下保持一致。
- 更新运行协议和 stage runtime 源码身份；旧冻结包、旧阶段和旧收据不原地改写，也不静默续跑成新格式。
- 保留原 Reader 编码类型与权限；公共 RPC codec 本身不改语义。

## 14. 阶段与读取合同

common 与四角色模板直接注入；brief 初始只显示保存的 L1 固定字段、必要阶段任务
及合法专属资源。A4 当前完整业务源码与候选完整合同、A3 冻结合同直接提供。
已显示的提示和 L1 不要求重复读取；没有阅读回执或新增报告。

records 的 default/full 均返回完整所选 L2，保留 L3 描述。
record_assets 的 summary 只描述，full 只读取明确选中的原值：有界文本分页，
图片、二进制和超限原值返回验真的完整文件。cases/materials 等阶段资源保留原语义。
CLI 与 Codex/DeepSeek 由同一个 Reader 和 StageTools 实现。

A4 的 `policy.py` 和业务 helper 按普通 Python 模块导入，公共 API 仅通过
`run_task(public, tools)` 的 `public` 参数提供。迁移旧 Fix 脚本时，必须给 helper
显式传入公共对象或绑定所需方法；旧脚本的注入式 API 全局名不会自动出现在新模块中。
A4 无 Agent self_test；Host 构建仅检查必要布局、入口／声明和隔离导入，不执行 run_task，不能证明这些调用已实际绑定。

历史 source 以 `history:<program_id>` 为业务源码组、
`history:<program_id>:<file>` 为准确成员注册，只对原有 A3/A5 授权发布；
相同 policy.py 名称不会覆盖其他程序或当前参考程序。
已选物理源码以 sample:<hash> 组与准确业务文件成员向 A1/A2/A4 开放，组查询导出
完整业务文件集，跨 helper 用组；函数过滤必须用具体成员，不跨组搜索函数。

完整正式反馈写入每个 inner 的 feedback.json，并作为下一内轮阶段资源。
初始比较只显示上一内轮正式候选与所需冠军，失败提交另列；metric 统计只从完整
scored-quality 行生成 present_n/missing_n 和已有有效数值，保留 0，不按自然语言
applicability 改分母。完整反馈不因首屏收紧删除。

## 15. 历史验收范围与保留入口

2026-12-10 按用户要求清理历次修改新增的开发测试脚本，包括 Ours 回归套件、
合成 CPU 成本对照、Resident/privileged/deferred facts 一次性验收、关节标准 CPU
夹具和本版验收材料生成器。相关脚本及缓存已移除，历史日志、JSON 和实验归档继续保留；
其中记录的旧命令、方法名和源码路径仅表示当时的验收依据，不作为当前运行入口。

历史 CPU 回归覆盖三级记录类型与阈值、L1/L2/L3 边界、投影与分页、权限、
上下文来源及时间顺序、准备与接受恢复、A3 READY、程序选择、Pool 维护和执行收尾。
当时的链路验证实际执行 Monitor/sealed source→merged index→prepare_cases→
native critic self_test→A3→Pool/Builder→Scope.call→stage packet/Reader；
仅以 CPU 数据替代模型传输和公共观测，不运行物理任务。

历史布局与装配成本对照使用冻结合成选集，分别记录完整性校验 I/O 与 Reader 业务加载、
响应体积、CPU、墙钟及 Python heap peak。没有真实模型调用时不从字符或文件字节推算 token，
这些工程测量不作为真实任务成绩或策略提升证据。

正式实验继续使用 `scripts/benchmark.py` 和 `scripts/ours/start_ours_campaign.sh`；
A2 的五例以内原生 self_test、正式准备／评分和必要接受检查属于运行链路；非 A2 自测与收据要求已删除。

历史实施声明：5886e76e 对应的上一轮实现曾报告完整 CPU 回归 **459 项通过**，最后调整后另有相关 **41 项复验通过**；这是原声明，不计入本次结果。其原环境日志位于
`/data-training/lyt/outputs/ours_three_level_verified_169c3709f6/validation/` 和
`/data-training/lyt/outputs/ours_three_level_verified_169c3709f6/final_comparison/`。
本次修复的独立验收摘要见 [docs/validation/ours_record_audit_20261207.json](../../validation/ours_record_audit_20261207.json)，记载被测基线提交、未提交修改范围、解释器／NumPy／平台、命令和实际结果；不与审计环境的 50 项通过合并计数。

当时的记录审计补充 F1–F6／G1–G5 的生产组包和 Reader 回归，覆盖独立来源、各操作附件闭包、原引用映射、U_ref、投影去重及分页、特殊 dtype、有限大数均值、短元数据、错误父节点查询和 A4 use_plan。direction 对照旧闭包后验证 producer 路径不再调用 load_monitor，旧公开 schema 单独验证原 monitor 兼容路径。
本次未运行真实模型或任务，不报告真实模型 token 或策略成功率提升；同输入 CPU 对照的返回字节和 Host I/O 只作为工程测量。

## 16. 保留的项目统计与模型边界

### 16.1 项目唯一的 token 与费用统计口径

本节适用于项目内 Ours、ASPIRE、CAP-X 的新增用量报告及比较。历史表保留原数值，并注明是否已按本节复核。金额同时标明计量范围和凭据。

| 账目 | 统计规则 |
|---|---|
| 计数单位 | 分列逻辑阶段、控制器发起的 turn、提供方模型响应。修订、重连或压缩产生的新模型响应按实际收据归属原任务和阶段；一次读文件或一次 HTTP 事件本身没有可入账的 token 数。 |
| 去重与归属 | 先对整个统计范围的原生响应去重，再按模型、任务、阶段、turn 汇总。在同一提供方的同一实验账本里，每个 response_id 只取一次单响应 usage。跨目录、拷贝、恢复记录或跨报告合并前先核对是否共享原收据。同号不同用量隔离核查。读取 Codex 的 token_usage_record.payload.usage；turn/thread 累计值、阶段和作业封装仅用于归属与对账。其他运行时优先使用等价的逐请求提供方收据；只有累计数时单列其覆盖范围。 |
| 输入 | 已知总输入中，命中输入 = cached_input_tokens，未命中输入 = input_tokens 减命中输入。缺少命中明细则保留输入总量、单列未拆分量。另有缓存写入收费的提供方须按其账单划分对应桶。 |
| 输出 | 已知总输出包含 reasoning_output_tokens；其他输出 = output_tokens 减推理部分。缺少明细单列未拆分输出。含工具调用参数的生成内容也可能在其他输出中。总 token 只加 input_tokens 和 output_tokens。 |
| 金额 | 对 DeepSeek 三档费率，分别用命中输入、未命中输入、全部输出乘对应的每百万 token 单价，再除以一百万。按提供方、实际模型或部署别名、账户适用费率、币种和响应发生时的有效期匹配。附价目来源。只合计同币种金额；已计量费用、小计覆盖的响应数和未定价响应分列，未知单价留空。实付金额单列提供方账单，反映折扣、赠额等账户结算。 |
| 缺口与比较 | 中断、缺收据、冲突、未归属、缺费率或提供方账单有差额时，给出已知部分和缺口，避免用零代替未知。报告清楚标明任务、种子、是否包含 Fix、演化、评估与协调器开销，及是否跑完。共享作业只分摊一次，无法可靠归属的保留在“未归属”。 |

项目的 Codex 复算入口为 `python scripts/reporting/codex_cost.py RUN`，其中 RUN 包含 `runtime-storage/codex`。可传 `--tariffs FILE`；每条价目含 `model`、带时区的 `from`/ `until`（左闭右开）、`currency`、`source` 和每百万的 `cache_hit`、`cache_miss`、`output`。统一使用本次部署的费率。工具返回实验、任务、阶段及 turn 的已知用量，以及有依据的费用小计。 本版在同一去重账本增加 ours_preparation.by_role、per_a2_stage 和 a1_plus_all_a2；沿用实际 issued role，历史 A12 不改标签，压缩与恢复的原生响应继续计入。ASPIRE 共用协调器的 turn 需用其任务收据另行归属；缺乏证据时保留为未归属。

Codex Host 工具计时记录所有已进入回调的尝试，包括抛出异常及取消，单列 is_error/error_type；开始前已经取消而未准入的调用不算执行。工具错误不是新增模型响应或第二份 token 账单。旧日志没有记录的工具耗时保持未知，不从当前修复补造历史值。


当前 A1 为 `outer_XX/analysis`，每个 A2 为 `outer_XX/problems/pYY/target_critic`，A3 为 `outer_XX/problems/pYY/inner_0N`；准备和 self_test 的工具时间归入各自 A2，计量收据仍按 response_id 去重。准备子任务的资源期限不另计一份逻辑阶段或 3000 秒预算；连接恢复只消耗原剩余预算。物理时间分开保留首次 resident 启动、每 trial 程序准备/reset/活动策略/采证收尾与服务退役；常驻服务总寿命不能重复摊入每 trial，也不能把并行工作时间之和称作任务墙钟。native-response.json 的 resident_metrics 记录请求边界和 prepare_program 耗时，既有原生事件及 facts.collection 仍保留。历史 v5 开门实验的 token、耗时和缓存用量应从对应实验收据独立复算，本规范不再引用已删除章节；本次 CPU 验收不包含真实调用或适用费率，不给出费用金额或新版节省收益结论。


### 16.2 当前模型入口与依赖边界

本次选定 Codex CLI + DeepSeek API。模型参数唯一默认来源为 configs/models/codex_deepseek.yaml：deepseek-flash、https://api.deepseek.com、DEEPSEEK_API_KEY、Codex 0.170.0；上下文、推理、预算及工具期限维持现值。优先级仍为 profile 默认 < 该 profile overrides < model 直接字段。Ours 无 --config 时选择普通静态 configs/benchmark/ours_default.yaml，任务/GPU/workers/视觉服务/导航缓存/部署资源与通用 default.yaml 相同；其他方法仍用通用默认，显式 --config 优先，status 不解析配置。node4 preset 仅改为 codex_deepseek 并移除 Qwen 模型覆盖，不改变其资源。start_ours_campaign.sh 只转发 run --architecture ours，不再叠加模型默认或新参数。

实际链路是 ModelCalls → model_job → model_runtime → run_codex_task → Codex app-server → 所选 DeepSeek endpoint；无 Harness 包装或自动回退。prepare_cases/self_test 保留 Codex 动态工具返回格式。model_runtime 集中维护选中后端的源码/环境分支；递归收集后再过滤未选后端文件。Codex 的解析、plan、环境、preflight 和退出不读取 DSH/npm/Qwen 安装，不导入未选 Harness；共享 harness_model_pool 和端点租约/排队/亲和变量保留，感知/机器人/预算仍共享。选中后端必要文件缺失直接报错。两后端隔离命令统一复用现有 configs/harness/native/coreutils/ls 及其 manifest；这是共享的静态 GNU 工具，均进入源码、阶段与物理指纹，不要求 Harness JS/npm/Qwen 安装，不依赖本机异常的 /usr/bin/ls。退出只清理当前已导入且选中的模型运行时。resolved.json 保存实际模型/源码配置，run.json、invocations 和模型响应保留不含密钥的 model_route（profile/provider/name/endpoints/版本）。Harness 旧实验不能自动续接 Codex。

新运行的根 resolved.json 记录初始生效配置；恢复保留该历史原件，将本次生效的源码/资源配置另存 invocations/<本次身份>/resolved.json，并由 run.json 和 invocations.jsonl 的 resolved_config 指向它。两者均是运行收据，不是第二个默认配置来源。资源占用统一由 benchmark.read_effective_run_config 跟随 run.resolved_config，在 run 状态和 flock owner 验证后读取。仅字段缺失的 legacy run 使用根配置并应用原 GPU 覆盖；显式空值、越界、丢失、结构错误或 allocation 矛盾均报错，不回退 frozen 配置。历史实验身份消费者仍读原文件，不重算其 config_sha256。

当前 Ours Codex requested/effective：context_window=131072、自动压缩阈值 104857 确实写入私有 Codex 配置；远端实际容量尚未实测。max_tokens=20480、temperature=1.0 和 request_seconds=300 保留配置声明，但本路径 enforce_output_budget=False，既无适配器软提示也无原生 output cap，temperature/thinking cap 未应用，300 秒不是新 RPC 硬截止。三个 applied/enforced 标记仍为 false，阶段 3000 秒和现行工具期限不变。native/stage/job envelope 仍是不同层级，每个最终 response 路径只有一个发布者；RPC、usage baseline/checkpoint、原始 rollout 和逐响应收据保留。异常结算与正常结算共用当前 call/thread/turn 去重，保留已知增量与未知窗口，不补造执行结束时间，不叠加 checkpoint/wrapper 账单。

当前拆分实现与 CPU 验收记录统一保存在 [A1/A2 验收目录](../../validation/a1_a2_split_20261210/)。最终通过范围和未验证项以该目录验收记录为准；历史 535/575 测试记录不能替代本版结果。本次不启动模型或机器人实验，目标质量、A1+ΣA2 token、候选实际使用及任务成功率仍待真实实验。

## 17. 新协议验证与迁移

运行协议、runtime revision、epoch、Pool snapshot/artifact 与 current-byte receipt 区分新旧评分语义。缺 scoring 的旧 critic、旧 Pool 和旧 issued runtime 明确不兼容；新实验须使用新 campaign/Pool，历史实验与封存材料不改写。阈值/critic/实现样例变化使 A2 旧收据 stale，但复用未变输入；target/preparer 变化沿原规则重 prepare。物理执行身份和开发/validation/held-out 选优口径不变。

数学原子不内置任务真值。同文件稳定归一化与范数处理极大/极小有限输入；不可表示差值或距离明确报错，不当作零分。AABB 距离先做几何投影，允许无关远侧差值的溢出被消除，再检查最终内/外距离；其他数学函数的差值检查不放宽。

活跃回归入口为 scripts/ours/tests，覆盖正式评分／内轮、A2 交付与有界技术返修、小例实现检查和效果片段链路。当前验收见[阶段简化验收](../../validation/a1_a2_a3_simplification_20261211/README.md)。历史测试日志不替代本版检查；本次没有真实模型或机器人实验，不据 CPU 检查宣称 token／成功率改善。

## 18. 12/11 阶段简化与实现检查（已落实）

本章是当前运行规则，已同步修改提示、工具暴露、Host 接收、正式分类和技术返修。旧全量自测、fixture 校准、A3 smoke 及非 A2 收据依赖已删除；局部验收使用真实隔离子进程和 Host 自测调度，不涉及真实模型或机器人任务。

### 18.1 A1：看记录、找问题、建议能力

交付 `outputs/submission/problems.json` 的顶层必须是对象 `{"problems":[...]}`，不能是裸数组；零问题为 `{"problems":[],"integration_note":"具体原因"}`。同一 `problem_manifest_reference()` 提供完整有问题／零问题例子并注入 brief，Host 继续使用唯一的对象解析规则，不自动包裹错误交付或增加重试层。

1. 看实际记录、程序、工具调用、参数、返回值是否被使用以及可观察结果。
2. 区分程序未接好与缺少能力。漏传函数、未使用返回值、调用顺序错误等写入已有 integration_note；可复用的估计、选择、规划、测量、恢复能力缺口才形成工具问题。
3. 提出有建设性的工具能力、消费者和使用后改变的决策／动作，给出建议输入、建议输出和已有证据。

A1 的 I/O 是建议，不是冻结合同；A2 可调整组织和字段，但保持能力目标与消费者需求，不能为了容易评分缩减目标。A1 原建议留作来源，A2 最终 target/contract 才是 A3 权威 I/O。已有 API 不等于已经有完整能力，没调用工具也不等于能力差；避免重复布尔包装或机械新增工具，无合理能力问题时允许零问题。

### 18.2 A2：定义工具、实现评价、检查交付

1. 读 A1 的能力与建议 I/O、记录和消费者，确定最终功能与 I/O，说明可行方向，保留 A3 的算法选择空间。
2. 先分析用什么独立证据证明功能，再确定测量参数、case 构造、评分公式与 READY 阈值，编写提取器和 critic；同时按 §2.10 明确真实调用的功能判定及缺证据行为。
3. 核对必要交付和固定接口，用最多 5 例做实现自测，有具体错误就在原会话修正复测，无误后交付。

首屏保留上述三步和简短交付清单；提供固定、完整、可复制的接口例子。Host 提供 event/参考装配与既有解码骨架，Agent 负责功能定义、独立测量和判断。详细说明按需读取，不为每个步骤新增 Agent、报告、审批、状态机或重复提示。

critic 聚焦消费者必需的结果；可评分的正常/关键错误例检查最终 score，已有且同义的 output_quality 同时检查状态。共享一个纯测量函数，必要功能不能由无关正确分项补偿。仅在功能需要实际后态时声明 execution_effect，不为所有工具额外创建物理检查。通用双结果教学示例分别覆盖任一必要结果错误，阈值与尺度只服务示例；不复制为任务默认，也不扩展生产自测上限。

### 18.3 自测只服务 A2 的实现检查

保留固定 `self_test({})`，最多 5 例；不让 Agent 通过选项扩大为全量检查矩阵。当前唯一文件是 self_test_cases.json；旧 critic_fixtures.jsonl 和相关生产／返修分支已删除，不并行维护两套当前格式。

例子优先取已准备真实记录，包含必要输入／参考、示例输出以及需要时的执行观测。按实际语义选正常、现实坏输出、合法拒绝／空结果、缺证据、边界／历史失败等例子，不强制所有工具具有相同分支。同输入上的好坏输出各计一例；check_effect 复用这些例子的观测，不展开第二批事件组合。Host 用固定模板装配 event，Agent 不手写一套 subject/checkpoint 包装协议。

自测检查导入、固定接口、preparer 静态入口和所选样例的 classify/evaluate/check_effect 调用、合法返回、有限分数、必要测量和缺证据行为；不反复运行同一例检查确定性、不遍历全部正式 case、不制造大量变体。只覆盖实际适用的入口与分支，不靠强制“全通过”样例证明功能优秀。取消复杂 pair 角色／命名、每个诊断量的精确答案、精确分差／聚合阈值包围、强制合成提取链等自测门禁。

预期值来自独立数学、参考或可验证定义；浮点按量纲与预期精度给合理容差，离散值严格比较。技术返修必须保留既有样例有效 atol/rtol，省略与显式默认1e-6等价，不能扩大容差弱化旧预期。不能反抄 critic 的实际答案、补 0、吞异常或将缺证据改为正确拒绝。缺少评价依据要明确报告，不为通过自测编造成功。

样例字段为 case_ref（或 case:{inputs,context}）、output，可选 expected、effects、references（仅 synthetic）、atol、rtol。expected 可选 evaluation_status、score_min、score_max、measurements；effects 以声明 checker 名为键，其值只含 reached、operations、references、subjects、expected。单 subject 自动从本例填充；联合 subjects 按声明顺序提供 inputs/output，不手写角色和包装。默认 atol=rtol=1e-6，可按单位／精度调整；非数值离散值严格比较。authoring.reference_for_step('critic') 提供可运行接口例子及唯一格式，示例数字不作为任务阈值默认。

正常路径一次自测；有实际错误时返回短根因、位置、必要实际／预期差异和详情入口，修正后复测。沿用原阶段预算与已有有界修复规则，不新增重试层、不要求大量成功收据。自测通过只表示少量例子的实现可用，不代表科学质量充分，也不产生候选 READY。

正式离线评估继续使用完整正式 case 集、冻结公式和阈值；case plan 在最终评价包内一次构建并复用，不作为另一套隐藏全量自测。quality、expected_rejection、unscorable 的科学含义保持；实际困难不能成为排除质量输入的理由。

### 18.4 A3 只实现候选，Host 正式评分

A3 读取 A2 最终工具定义／I/O、依赖、工作包和已有正式反馈，写候选及简短方法说明后提交。保留现有候选数量，不调用 self_test，不做本地小样例功能调试，不编写测试 driver，不自行重建 critic。

交付前对刚写出的代码做静态核对：辅助函数返回与解包数量、缺值分支和必需输出字段。候选执行错误由正式 Host 评分如实记失败、不合格和未知分数，不新增 Agent 主动执行权限，也不改历史候选掩盖生成代码错误。

Host 接收时仅做必要文件、语法、入口和依赖声明等基本检查，然后正式离线执行评分并提供真实反馈。删除 A3 自测工具暴露、提示、收据要求和隐式等量预验收。按“自测仅服务 critic 编写”的统一语义，A4/A5 也不再向 Agent 暴露主动 self_test，保留必要 Host 交付检查；不重设计其余业务流程。

### 18.5 整体改动范围与局部验收

已同步修改 A1 parser／problem_discovery，A2 evaluation_prepare／三份指南／authoring reference，A3 inner_propose／views，StageTools 工具暴露，self_test／validation／test_report，trusted_checks／agent／delivery 收据条件，preparation／search 的正式 case plan 来源，以及 evaluation_repair 的自测文件与修复回归。不能只改提示词，或只改一个入口而被旧分支覆盖。

保留关键的隔离／授权、准确调用和证据关联、已接受输入／评价对应关系、完整性边界及正式评分。普通标题／方法说明变化不应要求未变实现反复自测；目标、单位、坐标、评分定义即使表现为文字，仍是执行语义，不能随意忽略。复用现有版本与固定字段，不新建通用哈希／迁移框架、兜底和补丁层。

本地验收覆盖：建议 I/O 能由 A2 合理定稿；自测仅 A2 可见且最多 5 例；A3 无自测收据可进入完整正式评分；旧校准／全量自测要求未从正式接收或返修重新引入；§2.10 的三态、错误标记和片段链路保留；内轮最多 3 轮的配置不会被历史单轮设置覆盖。按变更范围执行必要验收，不新增大量临时测试脚本，不自动启动完整三任务实验。

工程检查通过后按受控实验逐步回放 A1/A2/A3，比较原生 token、交互、自测次数和独立功能质量。少量实现自测不能代替质量评价；最新已执行模型实验状态见 Ours_A2_Lightweight_Experiment_20261211/README.md，新一轮代码准备见§19，不从未验收的结果推断成功率。


## 2026-12-11 集成修复与受控离线实验

六文件权威示例由 `tool_pool/authoring.py::example_files` 定义，按步骤投影；无拒绝分支的 schema/handling 均为 null。effect operation 的业务结构固定为 name/inputs/output/status，status 使用 returned/raised/interrupted，公开 context.observation 不是 operation.output。合成例子不伪造 invocation/capture/order。

W 冻结实验版本实现了 A2 `write_files`、独立静态错误汇总与完整指南分页；V 实现了首屏投影。Task12 首轮没有选出独立质量合格的组合，因此这两项以及 P 的提示重写未进入生产默认。实验实现与验收记录保留在报告列出的 worktree/提交，不在运行中的 stage 热改。

生产代码保持共同 F 正确性修复；P/W/V 不合格的生成 critic 反例留档，不通过修改已冻结的科学阈值、case 分母或额外技术返修掩盖。必要功能应进入最终 score/verdict，科学设计仍由 A2 决定。

默认容量131072下，`auto_compact_token_limit: null` 解析为104857。使用原生线程与固定 CLI 0.170.0，不自行重组请求历史。此前未运行C64/C48；不能将P2/W2未获收益或跨任务扩展门槛作为跳过上下文实验的理由。后续对照按§19固定同一代码与材料，分开改变容量和压缩阈值。

轻量入口为 `scripts/ours/experiments/stagewise_replay.py check|run|report --manifest ...`。独立 A2 与 chain-from-a2 使用同一个问题根，后者恢复原接受结果调用生产 ProblemSearch；独立 A1 和固定旧合同 A3 的根独立。上述历史实验只运行了离线模型阶段；当前新增工作按§19仅做CPU验证。计量只读取公开工具动作和 numeric usage，不导出私有思维。

## 19. 交付稳定、任务预算与上下文准备（2026-12-12）

当前只修改代码、文档并做CPU验证，不启动模型或机器人实验。完整执行顺序见 `Ours_Stage_Stability_Token_Budget_Plan_20261212.md`；记录位于 `Ours_Stage_Stability_Budget_20261211/`，每文件不超过100 MB。无稳定收益的流程、材料和诊断扩展暂不采用；隔离、当前字节收据、冻结case/阈值、正式READY和真实effect关联保留。

完整任务目标为ASPIRE的2–3倍provider input+output，2倍优选、3倍上界；同时报告Evo-only。主口径在两边各加相同历史Fix，演化允许预算为 `k*(Fix+ASPIRE_Evo)-Fix`。用显式的A1–A5预计调用数分摊，不能把3个候选算成3次A3；默认最大5外轮×3问题×3内轮对应A2最多15、A3最多45次。历史工作量与配置上限均展示，失败/修复/压缩全部计入，未知不补零。

离线工具 `scripts/ours/experiments/token_budget.py` 校验ASPIRE来源和用量分区，报告角色均值、最大已观察值、总任务投影与修复缓冲。初始分配A1/A2/A3/A4/A5为10/30/30/15/5%，另留10%缓冲，不是模型硬限流或最优分配结论。至少两次具有显式run_id/repeat_id的独立同版本观察、必要功能/技术交付和完整计量均满足才能初步判断阶段稳定；同次运行的不同问题/内轮不是独立重复。其他角色缺测或版本不兼容时不能宣告完整任务预算达标。达标后进入完整任务测试，不继续扩展无明显收益的机制。

上下文候选为R128(131072/104857)、C64(131072/65536)、C48(131072/49152)、L64(65536/49152)、C24(131072/24576)、L32(32768/24576)。C48/L64及C24/L32分别隔离64K/32K容量影响；配置仍保持默认128K，尚无新的模型实验结果。

`stagewise_replay.py context-check --manifest ... --arm ... --output ...` 是零模型CPU真实组装，保存完整system/brief/native schema、材料哈希、规划/封装余量和估算状态。完整输入不裁剪。字节代理超过容量只能表示尚需匹配tokenizer验证；即使本地tokenizer可用也不宣称native读回。压缩阈值只标早压缩风险，不作为容量边界。明确登记的上下文实验可启用context_admission身份绑定，旧manifest行为不受影响；未确认估算不能冒充已通过正式check。新配置必须新冻结、新check，旧已签发阶段沿原运行时恢复。
