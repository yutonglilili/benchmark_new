# Ours 13f27a17：交给 Codex 执行的修复规格

日期：2026-12-08。仓库：`yutonglilili/benchmark_new`。

审查基线：`13f27a178ac6888e048a891d3426c17ff581fc30`（12.8Ours更新2）；父版本：`494fe6470894d14861e09ae1ccdae9ad618034d5`。

**这是一份实施指令，运行代码尚未按本文修改。** 路径除特别说明外，均相对于仓库的 `My_Project/`。定位以函数名为准，不能只按旧行号替换。若实施时 HEAD 又变化，先核对相关函数的差异，保留已经完成的正确修复。

## 一、这轮到底改什么

| 项目 | 已确认的问题 | 实施范围 | 不要误解成 |
|---|---|---|---|
| A．effect 时间边界 | scope 的全部工具/动作被用于每一个检查点，可能把未来输出和未来动作送给较早的 checker | 在现有 Monitor 中记录调用完成顺序，修正解释器投影，同步公开对象及 fixtures | 重新建立因果归因平台，或者直接修官方任务成功评分 |
| B．stage_status 草稿诊断 | 查询合法 p01 被未完成的 p02 草稿阻断 | 全局格式错误作为诊断返回，单问题继续独立检查 | 允许未完成 manifest 正式提交 |
| C．历史 Fix 迁移 | 新任务可执行定义变化，ASPIRE 原 doc-only 导入校验拒绝旧 Fix | 默认严格规则保留；提供明确、受约束的评测修订入口，重新执行 baseline | 删除源码身份检查，或者复用历史成绩 |
| D．验收与实验口径 | 本次评测含义已变化，CPU 接线通过不能证明模型成功率提升 | 记录评测身份，先 CPU 行为验收，再由现有实验流程做同标准对照 | 为了提高数字再修改任务门槛，或把旧成绩重命名成新成绩 |

A、B 是本轮必须修复的代码问题。C 只在继续复用历史 Fix、按新标准做 ASPIRE/Ours 同起点对照时启用；新建共同 Fix 的实验保持原路线。C 的配置默认关闭，不能改变其他导入行为。

effect 时间错误在父版本已经存在；stage_status 是这次新增回归；Fix 问题是本次任务定义变更触发的特定集成缺口。不要把三者都写成“新版本导致全部实验失败”。

## 二、必须保持的现有设定

1. A12 仍为一个模型会话、一个原有预算。入口给概览和 01，02–04 在相应活动中读取；不增加 Agent 阶段、阅读打卡、计划文件、科学审批或提示词全集重复注入。
2. A12 可交付 0–3 个问题。零问题必须有原 `integration_note`，只跳过 A3，继续 A4、真实执行、A5 和后续外轮。不能设置“连续几轮零问题后强制造工具”的配额。
3. 第一次成功 prepare 的问题仍冻结。不能通过删问题、改为空列表、改声明或宽松自测收据绕过冻结。
4. 阶段指南、状态诊断和通用执行记录包保持分离。全局/方向材料包继续保存执行事实；大数据 L3、普通数据 L2 的既有分层、抽样数量与权限不改。
5. 任务的私有成功阈值、评分源码、Host 迁移身份表不发给阶段 Agent。提示仍要求依据自然语言任务完成动作，不告诉它评测分界值。
6. 不修改程序选择：演化历史最优为空时参考 Fix；非空时参考历史最优。本轮候选先比成功率、再比平均进度，完全相同取候选序号靠前者；与历史最优比较时两指标完全相同取本轮新程序。Fix 不加入开发阶段历史最优竞争。最终 validation 比成功率，相同取演化最优，再执行既定 24 seed 测试。
7. 不改 A3 轮数、候选数量、READY/Top1 原规则、科学参考权限、真实执行预算、tool allow-list 或独立 validation/held-out 划分。
8. 本轮不再调整任务判定数值。当前 token 水平已经可接受，不新增模型调用或额外报告来实现这些 Host 修复。

## 三、按文件落地的修改清单

| 文件 / 函数 | 必须做的事 | 边界 |
|---|---|---|
| `policies/ours/tool_pool/monitor.py`：`Monitor.begin/bind/invoke/seal`、`call_index` | 为调用和 scope 写入统一 Host 单调顺序及版本 | 保留调用 ID、capture ID、call_no 原含义；不用墙钟推顺序 |
| `policies/ours/tool_pool/effects.py::classify` | 按真实完成顺序选 subjects/checkpoint；裁剪 checker 的 operations；明确当前检查点 | 不修改封存原记录，不扩大参考权限 |
| `policies/ours/tool_pool/ours_critic_api.py::effect_event` | 给真实与合成 event 补齐同一组可选默认字段 | 不把合成 seq 当 Host 证据 |
| `policies/ours/tool_pool/authoring.py::event_fixture/reference/reference_for_step` | 支持可选 checkpoint details，更新机器附录 | 保持旧 fixture 可用；仓库/独立发布两种导入都通过 |
| `policies/ours/tool_pool/validation.py::fixture_preflight` | 验证新可选字段，不强迫旧 fixture 写机械信息 | 正式 target/critic/fixture 科学校验不放宽 |
| `policies/ours/tool_pool/rebuffer.py::public_trace/public_monitor`、`views.py::direction_trace` | 顺序字段与版本完整透传 | 原始 scope 片段完整保留，只裁剪 checker 输入 |
| `policies/ours/tool_pool/interpretation.py`、`manifest.py` 的版本/缓存路径 | 验证现有哈希隔离覆盖新语义；只在新增依赖时补清单 | 不升级旧封存 wave、不重写旧分数、不全局禁用缓存 |
| `policies/ours/tool_pool/trusted_checks.py::stage_status` | 分离全局草稿诊断与单问题冻结/收据诊断 | 最终 `Analysis.accept`、`require_receipts` 保持严格 |
| `policies/ours/tool_pool/packet_reader.py` | 验证新状态随当前事实更新、旧 version 不误用 | 保留原动态查询，不新增状态缓存 |
| `robolab/benchmark/fix_import.py` | 实现 C 的显式修订验证及导入身份封存 | 默认 doc-only 规则不变 |
| `configs/benchmark/fix_evaluation_revisions.json`（C 启用时新增） | Host 维护精确旧/新评分源码身份 | 不做任意变更开关，不运行时联网查 git |
| `robolab/benchmark/unified.py` | 把实际使用的迁移表纳入源身份 | 不把它挂到 Agent 输入 |
| `scripts/aspire/run_fix_continuation.py`、Ours `manifest.py::import_fix` | 两方法显式迁移共用验证；保持 fresh baseline | 不复制旧成绩、旧 best 状态 |
| `scripts/ours/tests/` | 新增真实生产路径回归，覆盖下文矩阵 | 断言行为和传给 checker 的内容，不能只搜索字符串 |

表中“验证”不等于必须改文件。已有逻辑满足要求时，增加行为回归并保持实现即可。不要为了凑修改清单重写已经正确的部分。

下文 A、B、C 分别给出精确实现要求；最后列出集成验收与提交要求。


## A．effect 时间边界修复

### A.1 必须固定的语义

本次修复的是“工具输出的下游消费效果”，不是工具内部动作的因果归因。对 `after_X`，工具输出必须在目标公共操作**开始之前已经成功返回**：`subject.finished_seq < operation.started_seq`。只要求早于动作结束/checkpoint不够。

生成工具内部调用公共动作，之后才返回自己的输出：这个内部动作不能被计作该输出的下游消费。其公共动作仍完整记录；没有合法下游消费时保留unknown，不调用effect checker。既有协议没有独立定义“尚未返回的工具输出对内部动作负责”这一种subject，不在本修复中创造这种新语义。

`output_quality / subject_output_available`保持可在无动作时评价；它证明输出性质，不等于物理效果。`consumer_completed`需scope正常完成，且存在所有subjects返回之后才开始、已完成的scope公共操作；只有scope关闭、没有实际下游操作不能冒充消费完成。

时间正确只是必要条件。同scope的顺序关联不是独立因果证明，不自动推断一对一消费、不新增归因平台。

### A.2 Monitor增加一个单调顺序，不用墙钟、不重用call_no

`monitor.py`增加常量 `EVENT_ORDER_VERSION = "ours-monitor-order-v1"`。每个Monitor实例持有初值为0的Host整数计数器；单一 `_next_seq()` 每次先加1再返回，首个序号为1；Agent不能传入序号。原`call_no`和invocation/capture ID全部保留，语义不改。

| 对象 | 字段 | 设置点 |
|---|---|---|
| call row | `started_seq` | `begin()`创建调用记录时 |
| call row | `finished_seq` | 当前调用真实返回或抛错、Host记录完成时；未结束/被中断为null或缺省 |
| public operation记录 | `started_seq`、`finished_seq` | 引用该公共调用的原始边界，不再单独猜顺序 |
| scope event | `opened_seq` | `invoke("scope")`开启时 |
| scope event | `closed_seq` | `invoke("close")`写入关闭终态时，与completed同步记录；不等待取证成功 |
| monitor根对象 | `event_order_version` | `seal()`发布 |

`after_X`的checkpoint_seq直接使用目标operation.finished_seq；`subject_output_available`使用工具成功返回的finished_seq；`consumer_completed`使用scope.closed_seq。无需另建一个全量事件日志，也不用给每个capture再维护一套重复时间线。

具体生产点全部覆盖：

1. `Monitor.begin()`：API、顶层生成工具、嵌套依赖共用started_seq。
2. `Monitor.bind().wrap().call()`：公共函数返回后，在写入returned终态及output的同一处、只分配一次finished_seq，然后按原路径保存capture、采集reference；只有capture成功登记后，才把带两端序号的operation追加到当前open scopes。若函数抛错，在写入raised终态的同一处记录finished_seq，保持原行为：没有正常capture/after_X检查点。不要因返回字典内`success:false`把真实returned调用当raised，功能成败仍交给原critic判定。
3. `Monitor.bind().nested()`：enter使用begin；return/raise按实际完成分配finished_seq；保留parent_invocation和before/after采集。
4. `Monitor.invoke("tool")`：成功返回时，与returned终态及output同处记录finished_seq，再完成原after采集；异常路径与raised终态同处记录finished_seq；interrupted不伪造成功完成。nested return/raise使用相同终态原则，采集异常不能覆盖或重复分配完成序号。
5. `Monitor.invoke("scope")/close`：记录opened/closed。异常退出仍可有closed_seq，但`completed=false`，不得得到consumer_completed。
6. `call_index()`保留两端序号，让正式调用索引与原monitor能对照。

正常成功公共操作要保证`started_seq < finished_seq`。成功生成工具同样如此。嵌套情形必须自然出现父started < 子started < 子finished < 父finished，不能把父调用的开始序号当作输出可用顺序。

不同原始事件由同一个计数器分配不同序号；同一调用边界被operation、call_index和多个scope引用时，必须复用相同序号。不能把这种正常引用重复误判成“全局序号重复”。未关闭scope允许没有closed_seq；interrupted调用允许没有finished_seq，不能为了满足校验在seal时补造完成。

调用终态和取证状态必须分开：函数真实返回即保留returned及finished_seq，后续collect失败不能让已返回调用缺finished_seq、不能倒改为函数raised。当前同步路径中，fn返回→collect→wrapper返回之间没有新policy消费事件，因此在终态处记录边界可满足输出先于后续动作的判断。若capture采集在调用之后失败，不能先把一个没有成功登记capture的操作登记成可评价checkpoint；该异常继续走原真实取证失败/缺证据路径，不编造capture。不扩大异常捕获，也不为“修时序”改变原缺reference处理。scope的closed_seq同样在关闭终态产生，后续scope取证缺失由原reference规则处理。

### A.3 effects.py只做一次统一的时间投影

保留 `monitor.checkpoints(event,name)` 的返回ID列表接口，现有`ExecutionCache.missing_new_capture`仍使用它。不要悄悄把返回值改成字典，导致物理缓存检查的reference resolver拿到错误类型。

为effect解释增加一个小的纯函数，统一从event、实际calls和当前goal构造checkpoint view；不要在多处分散写不同过滤规则。

#### A.3.1 after_X

对scope中的每个真实匹配操作：

1. 按operation.invocation_id找到真实call，核对name/capture、returned状态、started/finished序号和scope成员关系。不能只有一个任意capture字符串就当合法动作。
2. 单subject保持原`c`，但`c.status`必须为returned，且`c.finished_seq < operation.started_seq`。
3. 多subject：只从原event.uses中选择指定roles、作用域匹配且在动作开始前已返回的调用。当前循环origin若不在这组可用subjects内，不可用它制造另一个更早的关联。
4. 仍要求每个required role恰好一个对应subject。重复role不能偷偷“取最后一个”，缺role不能拉未来输出补齐；不满足时保留原binding/unknown语义，不调用checker。
5. `lower = max(subject.finished_seq)`；`upper = operation.finished_seq`。
6. 传给checker的operations仅为当前scope内满足`op.started_seq > lower`且`op.finished_seq <= upper`的已完成公共操作。这样既不能看到未来动作，也不会把工具返回前已完成的动作作为它的消费动作。
7. 保留顺序，并确保这次目标operation在裁剪结果里。

不合法的较早checkpoint不生成可通过的工具关联。若某个工具/goal完全没有合法下游操作，保留一条可解释的unknown（复用原“checkpoint未到达”的统计语义，补明确reason），不要静默把未执行工具从事实中删掉，也不要为每个不可能的历史动作膨胀出大量unknown。

实现占位时，先收集全部合法points，再决定是否需要fallback；不要在每个被过滤的operation上立即append unknown。单subject复用原 `(event=None, checkpoint=c.invocation_id)` 一次，其effect_id仍由原维度生成，reason_code保留`checkpoint_unreached`、reason明确“未观察到输出返回后开始的下游操作”，不会调用checker或resolve未来reference。同scope/epoch/checker若已形成一个精确多role组，使用该组排序后的subject IDs与最后完成输出的invocation作为无动作占位身份，沿用effects字典去重，不能因遍历各成员重复增加同一组unknown。根本无法组成精确组时报告原binding/unknown，不使用未来成员凑组。

#### A.3.2 consumer_completed

必须 `event.completed is True` 且有真实closed_seq。选定subjects都已成功返回；`lower=max(finished_seq)`、`upper=closed_seq`，对operations使用同一个双边过滤。

裁剪后为空就unknown，不调用checker；有操作才按原consumer_completed语义评价。公共操作在scope结束前完成但scope因后续异常退出：after_X仍可单独评价，consumer_completed保持unknown，不能统一清空这段已发生的事实。

#### A.3.3 subject_output_available

单输出：checkpoint为自身invocation ID，seq为自身finished_seq，operations为[]；不要求消费动作。

多role输出：保持原共同输出语义，roles精确匹配；以`max(finished_seq)`确定最后真正完成返回的工具及checkpoint，不用`max(call_no)`。比如父工具开始较早、子工具先返回，最后输出仍是父工具。operations为[]，避免用后续物理结果评价纯输出性质。

#### A.3.4 不改变的机制

- 原goal/checkpoint枚举、reference sample_phase和same-checkpoint解析保持不变。
- `resolve()`继续收到真实checkpoint_ref，不能为了方便全改成scope_end。
- 引用不可用、输出失败、role缺失等继续unknown/原error_domain，不能降成pass。
- 原effect_id的执行、epoch、subjects、scope、checker、checkpoint成分保持；新interpretation_revision负责代码语义版本隔离。
- 不在原event或封存call对象上原地删除operations；只构造投影副本。

#### A.3.5 固定示例与核心谓词

同一scope：开启=1；A开始=2、返回=3；动作1开始=4、结束=5；B开始=6、返回=7；动作2开始=8、结束=9；关闭=10。

| 检查 | 是否可评 | checker.operations |
|---|---|---|
| A / 动作1 | 可评 | 仅动作1 |
| A / 动作2 | 可评 | 动作1、动作2 |
| B / 动作1 | 不生成该消费关联 | 不调用checker |
| B / 动作2 | 可评 | 仅动作2 |
| A+B共同输出 / 动作1 | 缺少当时可用的B | 不调用checker，不用未来B补组 |
| A+B共同输出 / 动作2 | roles精确匹配时可评 | 仅动作2 |

“可评”表示可以调用critic，不表示自动pass。核心时间谓词固定为：

```python
# subjects已经通过原role、scope、版本和成功返回检查
lower = max(subject["finished_seq"] for subject in subjects)
if checkpoint_kind.startswith("after_"):
    eligible = lower < target_operation["started_seq"]
    upper = target_operation["finished_seq"]
elif checkpoint_kind == "consumer_completed":
    eligible = event["completed"] is True
    upper = event["closed_seq"]

operations = [
    op for op in scope_operations
    if valid_completed_operation(op)
    and lower < op["started_seq"]
    and op["finished_seq"] <= upper
]
```

这只是时间投影的核心，不能替代前文身份、checkpoint可达、role精确匹配、reference解析和去重校验。`consumer_completed`还要求operations非空；`subject_output_available`走单独的输出路径，不套这个动作条件。

### A.4 Critic公开对象与fixtures同步

增加checkpoint metadata：`ref`、`seq`、`operation_invocation_id`。它们分别表示本次准确checkpoint身份、Host顺序、after_X所对应公共调用（其他类型为null）。原`reached`、`event`、`operations`保留。

`ours_critic_api.effect_event()`使用同一规范化入口补齐可选字段默认值：`ref=None, seq=None, operation_invocation_id=None, operations=[]`，再转SimpleNamespace。原已冻结critic只读取老字段时保持兼容；不能强迫所有原fixtures增加机械字段。

`authoring.event_fixture()`增加可选 `checkpoint_details=None`。仅允许明确提供ref/seq/operation_invocation_id/operations，不允许覆盖checker绑定的event或显式reached。未提供则共享默认；提供则如实传递，helper不替用户生成科学答案。

`validation.fixture_preflight()`只对提供的新字段验证类型、shape与明确关系，不把默认None当作真实运行的有效时序证明。真实Host轨迹必须完整；合成fixture可以只测原字段，不能凭一个手写seq成为Host证据。authoring.reference与04指南机器附录同步新可选字段，不增加Agent必须提交的报告。

可选字段类型固定：ref和operation_invocation_id为null或非空字符串；seq为null或正整数且拒绝bool；operations保持字典列表，不递归转换成SimpleNamespace。操作条目若提供started_seq/finished_seq，必须是正整数且started_seq<finished_seq；若同时提供checkpoint seq，操作finished_seq不能晚于它。只验证实际提供的信息，不要求旧fixture补上Host时序身份；输入details不能覆盖event、reached、checker_id或goal_kind。默认值使用新列表副本，避免多个fixture共用可变operations。

需要至少一个真实effect输入→共享对象转换和等价手写fixture→同一对象转换对照，确保新增critic读取operations/ref时不会在自测里缺属性。

共享默认处理放在现有`ours_critic_api.py`的一个纯函数中，命名`normalize_effect_checkpoint()`；只使用标准库，不引入Host reader。`authoring.py`按现有`if __package__`模式分别使用包内相对导入和独立`ours_critic_api`导入。**不要在validation.py顶层新增对ours_critic_api的依赖**：生成程序的runtime发布validation.py，但不一定发布critic API。fixture_preflight直接检查可选字段的类型即可；保持普通工具runtime独立导入通过，不为此把critic能力扩展到程序执行包。

### A.5 记录、缓存与历史边界

`rebuffer.public_trace()`的timeline白名单增加started_seq/finished_seq，顶层保留event_order_version；原fragments、consumer_events仍保留完整真实历史。只有checker输入是时间投影，通用材料包不能被裁剪成某次评分视角。

`rebuffer.public_monitor()`及`views.direction_trace()`重建/筛选时透传event_order_version。方向片段的完整调用仍是原记录，不在这里再次重算effect。`record_content`大值分层、原抽样规则保持不变。

版本规则明确采用最简单严格边界：

1. 新Monitor发布明确event_order_version，并自检其实际生成的调用边界。新正式classifier仅在实际需要构造/解释正式effect时要求此版本及该effect所需的完整时间字段；缺失/矛盾要明确报协议或证据错误，不能退回call_no、列表顺序、invocation编号或墙钟猜测。没有注册生成工具、没有适用effect checker的Fix/普通执行继续返回原calls和空effects，不因本来没有effect时序协议而拒绝整个baseline；不要在classifier入口无条件拒绝所有旧形状monitor。
2. `load_monitor()`仍能读取旧档用于旧runtime/原始记录展示；读取不等于可用新解释器重新评分。
3. 旧sealed waves继续由现有interpretation_revision拒绝跨版恢复，旧档用原runtime；不就地改旧分数或旧JSON。
4. `interpretation.DEPENDENCIES`已包括effects/monitor/ours_critic_api等；若新增独立helper，必须补进该清单。现有classification缓存key已带revision，不能删除这个维度。
5. monitor已包含在physical source hash，因此新实验会得到新执行身份，不应该命中没有新顺序字段的旧物理结果。验证这一点即可，不新增cache服务或迁移器。
6. 真有历史重解读需求以后单独设计；本次不增加一条缺seq自动unknown并混入新正式反馈的半迁移路线。

不要把旧trace不兼容改成任务失败。旧运行身份明确拒绝/用原runtime，新运行按新记录协议执行；官方任务结果与effect解释仍分别保存。

校验新记录时明确区分：`interrupted`允许没有finished_seq；`returned`和`raised`都必须各有一次合法finished_seq且started_seq<finished_seq。严格检查正整数而非bool、序号与引用身份一致、操作的序号等于其真实call边界。声称新版本却缺这些字段是**完整性错误**，不能降成普通“工具效果未知”后继续接纳正式wave；没有版本标记的旧档是**版本不兼容**，只允许原runtime读取/评分。两者错误文字分别说明，不能让Codex写一个`row.get('finished_seq', row['call_no'])`掩盖问题。

### A.6 验收矩阵：必须用真实生产路径验证

| 用例 | 必须观察到的结果 |
|---|---|
| A返回→动作1→B返回→动作2 | B无动作1关联；B动作2payload不含动作1；A可以关联后续scope操作但不声称独立因果 |
| A返回→动作1失败返回→动作2成功返回 | 动作1checker看不到动作2；按原public返回语义两个after操作都可存在 |
| 只有一个工具，无后续公共操作，正常退出scope | output_quality可评；execution_effect未知，不伪造消费 |
| 生成工具内部公共动作，然后工具返回 | 该内部动作不作尚未返回输出的下游effect；工具后续外部动作仍正常可评 |
| Fix/普通执行没有注册生成工具或适用effect checker | 无需effect解释时不要求旧记录补seq；保留原调用事实和空effects，baseline不被错误拒绝 |
| 工具输出在目标动作开始后才出现 | 即使动作结束前输出已出现，也不能认作该动作消费 |
| 父工具先开始、子工具先结束、父工具最后结束 | group output checkpoint用父finished_seq，不用子call_no |
| 多roles之一在较早checkpoint尚未返回 | 不借未来输出补组，不调用checker |
| required role重复 | 明确binding/unknown，不偷偷取最近版本 |
| 动作完成后scope因异常退出 | after_X仍可评；consumer_completed未知 |
| 公共调用raise或被中断 | 没有伪造after_X；状态与错误事实保留 |
| 嵌套scope或多scope共用操作 | 按原显式scope绑定筛选，不能跨scope拉无关subjects |
| 同名操作执行两次 | ref/operation_invocation_id不同；两个公开payload准确反映各自时间窗口 |
| 缺seq旧记录 | 新正式解释明确拒绝，不猜序号；旧记录只读和原runtime路径仍可用 |
| 新时序字段被篡改/逆序 | 明确证据错误，不能输出pass |
| 真实checker输入与event_fixture | 同一字段形状，旧简单fixture仍可用，新可选metadata可明确提供 |
| record包发布/重建 | 完整历史、顺序版本和调用两端序号不丢失，L3/权限/选样不变 |
| 缓存/恢复 | 新interpretation无法读旧分类当新结果；旧wave不能静默升级 |

至少覆盖 `test_effect_intervals.py`、`test_public_authoring.py`、`test_execution_packages.py`、原monitor/record完整性及interpretation/cache测试。前两个时间回归必须运行真正的Monitor生产记录，再走正式classify；可以用确定性checker观察payload，另补原隔离执行环境中的完整checker回归。仅拼一份人工event证明filter不能替代验证monitor确实在所有完成路径写入序号。

本规格不运行GPU/模型，不承诺这次修复能直接提高任务成功率；它保证正式反馈不包含时间上不可能的消费关系。


## B．stage_status 草稿诊断修复

### B.1 只改只读诊断，不放宽最终验收

修改 `policies/ours/tool_pool/trusted_checks.py::stage_status()`。基线中的全量 `problem_manifest(declared)` 在处理指定p01之前抛异常，使无关p02草稿阻断p01状态读取。

最终语义是：**整份manifest是否合法、某个问题当前处于什么状态，是两个分开的诊断结果。** 合法p01可以返回当前字节自测通过，同时顶层明确manifest仍不合法；这不代表整个A12可提交。

以下行为保持不变：

- `delivery.problem_manifest()` 对正式交付的0–3、连续ID、Q、文字、integration_note验证。
- `delivery.problem_entry()` 对单问题的独立验证。
- `require_receipts()` 的最终完整manifest与逐问题收据要求。
- `Analysis.accept()` 的已冻结ID不可删除、prepared/accept_critic要求。
- `binding()`、`receipt_for()`及所有自测收据身份，不加入整份manifest或顶层integration_note。
- `stage_status` 不写状态文件、不创建收据、不prepare、不自动修复草稿，不决定进入哪一Agent阶段。

### B.2 返回契约

保留当前 `status`、`problems`、`problem_count`、`frozen_problem_ids`、`final_manifest_acceptance`、`zero_problem_route`、`scope`。新增三个很小的诊断字段：

| 字段 | 类型 | 精确含义 |
|---|---|---|
| `manifest_valid` | `true / false / null` | 当前整份manifest通过共享格式校验为true；可解析对象但格式未完成为false；文件尚不存在为null |
| `manifest_error` | `null`或`{error_type,error}` | 共享manifest校验的短错误，不复制整份草稿、Host路径或traceback |
| `unlisted_frozen_problem_ids` | ID列表或null | 当前problems是列表时，已冻结却不在声明ID集合中的ID；无法获得列表则为null |

`problem_count`：当前problems确为列表时返回原始条目数；字段缺失/类型错误/文件不存在时为null。它表示草稿条目数，**不能单独用来判合法0问题**。

`zero_problem_route`只在以下三个条件同时成立时非空：

1. `manifest_valid is True`；
2. problems确为空列表；
3. 当前stage没有已成功冻结的problem。

因此：空列表但缺integration_note、坏列表、缺manifest、删除已冻结问题后改空，均不得显示“合法0问题可提交”。`final_manifest_acceptance`一直为现有字符串 `not_performed_by_stage_status`，这个查询永远不称最终验收已完成。

问题级新增状态只用于不完整草稿：

- `declaration_missing`：指定合法ID没有声明，或者已冻结ID被从草稿删除。
- `declaration_invalid`：这个ID重复、该条Q/文字/字段不合法。

对这两类行，`prepared`仍按Host真实冻结文件是否存在填写，不能因声明坏了就说没有冻结；没有冻结时 `receipt_status=not_checked`，已经冻结但当前声明无法验证时 `receipt_status=invalid`，绝不标passed。可附短 `declaration_error`。

其他合法问题继续使用所有现有状态：`not_prepared`、`prepared_no_valid_check`、`checked_current_bytes`、`changed_after_pass`、`frozen_declaration_changed`、`check_failed`、`check_incomplete`。不要重命名这些状态。

### B.3 具体执行顺序

1. 保留A12角色检查；显式 `problem_id` 只能是现有白名单p01/p02/p03。非法query参数仍是工具错误，不能当草稿容错。
2. 从当前capability绑定的Host root收集原成功prepared文件的ID，使用当前已有固定pattern。只能读这个stage的Host事实，不能接受Agent传入路径。
3. manifest确实不存在：返回 `status=not_declared`、`manifest_valid=null`、`problem_count=null`，仍带真实frozen IDs；有已冻结ID时指出声明缺失。不能默认为合法零问题。先识别间接文件/符号链接，再处理文件缺失；断链符号链接也不能当成合法的“尚未声明”。
4. manifest存在：继续通过 `submission_json()` 做原路径安全、严格JSON、对象形状检查。**坏JSON、非对象、间接文件或越权路径继续明确报工具错误。** 此时无法可靠定位任何声明，不新增JSON修复器，也不返回伪造的空列表。
5. 对已读对象调用原 `problem_manifest()`，只在这个调用附近捕获 `ValueError`：成功则 `manifest_valid=true`；失败则 `manifest_valid=false`，保留短manifest_error，但继续诊断可以明确定位的问题。
6. 原始 `problems` 不是列表时，不进行任意迭代或下标猜测：返回顶层格式诊断、真实frozen IDs；若指定合法ID，可以返回一条 `declaration_missing`，表明无法在当前声明中定位，而非声称没有Host冻结。`unlisted_frozen_problem_ids=null`。
7. 原始problems是列表时，构造已声明的白名单ID集合。全量查询使用“白名单声明ID ∪ 已冻结ID”的有序去重集合；指定ID查询仅检查该ID。非法/缺失ID的原始条目由manifest_error报告，不将其变成文件路径。
8. 对每个选定ID调用原 `problem_entry(declared,pid)`，仅在这一小步捕获声明 `ValueError`，返回 `declaration_missing` 或 `declaration_invalid`。重复ID必须报告invalid，不能默认选第一条，也不能把两条合并成一个正常声明。读取这些错误行的冻结是否存在/版本时，使用已验证白名单ID拼接固定Host位置 `capability.root/problems/pXX/target_critic/prepared.json`；不能调用要求合法声明的 `problem_capability()` 再次触发同一个错误，也不读取/发布完整冻结request。
9. 单问题合法时，运行当前原有 `problem_capability`、prepared匹配、binding、receipt查询逻辑。无关p02草稿与顶层integration_note错误不参与p01身份，因此p01有效收据仍然有效。
10. 原有Host文件损坏、runtime不匹配、发行输入完整性错误等 `RuntimeError` 继续明确失败。不要包住整个函数 `except Exception` 后返回“not_checked”，更不能把真正Host损坏伪装成正常草稿。
11. 顶层同时返回manifest诊断、frozen IDs、缺失冻结声明的IDs及问题状态。每次从当前实际文件派生，不新增缓存或current_step文件。

实现保持很小：一个仅供stage_status使用的“构造声明错误行”辅助函数可以接受；不抽象成通用状态机/校验框架。原收据扫描分支应尽量原样保留。

### B.4 关键结果示例

p01当前字节已通过，p02的use_plan为空时，指定查询p01应返回类似：

```json
{
  "status": "derived_from_existing_bindings",
  "manifest_valid": false,
  "manifest_error": {
    "error_type": "ValueError",
    "error": "problem and use_plan require concrete nonempty text (max 4000 characters)"
  },
  "problem_count": 2,
  "frozen_problem_ids": ["p01"],
  "unlisted_frozen_problem_ids": [],
  "problems": [
    {
      "problem_id": "p01",
      "prepared": true,
      "status": "checked_current_bytes",
      "receipt_status": "passed"
    }
  ],
  "final_manifest_acceptance": "not_performed_by_stage_status",
  "zero_problem_route": null
}
```

上例仅展示关键字段；实际返回保留原版本、query、details等已有信息。全量查询再加p02的 `declaration_invalid` 行。

当manifest为合法 `problems=[]` 且integration_note非空，但Host已有p01冻结时：

- `manifest_valid=true` 仅表示格式合法；
- `unlisted_frozen_problem_ids=["p01"]`；
- p01返回prepared=true且declaration_missing；
- `zero_problem_route=null`；
- 最终 `Analysis.accept()` 继续拒绝已冻结问题被删除。

不要把manifest_valid解释成最终可接受；字段说明与测试都要覆盖这一区别。

### B.5 Reader与动态版本

`packet_reader.Reader.read_sections()` 已动态调用stage_status，并用返回内容hash生成section version。`immutable_query_key()` 对任何含sections的请求已经返回None，因此不会命中只读执行记录的immutable cache。本次保持这些行为，不把stage_status加入静态facts缓存。

新增诊断字段自动参与当前返回hash：草稿修复、冻结状态或收据变化后，fresh query的export_version应改变；携带旧version续读新状态应沿现有规则明确报版本不匹配。不要为减少调用而复用旧状态，也不要修改发行task_packet字节。

角色仍限A12，仍要求native Host访问；CLI不能凭这个修复获得Host收据目录权限。

### B.6 必须验收的用例

扩展 `scripts/ours/tests/test_public_authoring.py` 现有stage_status组与 `test_problem_evolution.py` 的最终验收组。以下是行为验收，不只匹配一句提示文本：

| 场景 | stage_status预期 | 正式验收预期 |
|---|---|---|
| p01合法未prepare，p02空use_plan | p01正常not_prepared；顶层manifest错误 | 仍拒绝 |
| p01已freeze，p02空use_plan | p01真实冻结版本可见 | 仍拒绝 |
| p01已有当前有效收据，p02空use_plan | p01仍checked_current_bytes；全局不合法 | 仍拒绝 |
| p01改critic后旧收据存在，p02不完整 | p01changed_after_pass/stale | 仍拒绝 |
| p01的target/use_plan冻结后改变 | p01frozen_declaration_changed，不受其他草稿掩盖 | 仍拒绝 |
| p02重复，p01合法 | p01可查；全量p02invalid，不选第一条 | 仍拒绝 |
| p01本身重复 | p01declaration_invalid，不能查到pass | 仍拒绝 |
| 查询白名单内但未声明p03 | declaration_missing；若有冻结如实显示 | 不因查询而改变任何验收结果 |
| 非白名单problem_id、其他角色或CLI | 保留原工具错误/权限拒绝 | 不涉及 |
| 完全无manifest | not_declared、count=null、无0路线；已有冻结ID仍可见 | 仍拒绝 |
| 坏JSON/非对象/间接文件 | 明确工具错误，不合成problems=[] | 仍拒绝 |
| problems不是列表 | manifest_valid=false、count=null、无0路线 | 仍拒绝 |
| 空problems、缺/空integration_note | manifest_valid=false、无0路线 | 仍拒绝 |
| 合法空problems+integration_note，无冻结 | 显示可走0问题提交，但未最终验收 | 原零分支可接受 |
| 合法空problems+integration_note，p01已冻结 | missing frozen ID可见、无0路线 | 仍拒绝 |
| p01合法但ID列表有gap/非法其他条目 | p01独立状态可读，顶层manifest错误 | 仍拒绝 |
| 顶层integration_note变化，p01字节不变 | p01原收据身份不变 | 依最终manifest规则 |
| 动态查询后修正p02 | section/export版本改变；旧version不误用 | 发行包不变 |
| Host收据/发行输入坏了 | 保留明确完整性错误，不能伪装为草稿问题 | 仍拒绝 |

只对读取侧增加容错，不修改 `delivery` 的正式判定，不新增宽松自测收据，不把草稿诊断写进通用执行记录包。


## C．历史 Fix 在新评测标准下的受控迁移

### C.1 目标与边界

导入的是历史程序字节、它所需的原冻结依赖和现有允许的历史findings/skills。任务、场景、seed、公开接口必须通过相容性检查；**所有baseline/候选成绩由本次当前评测重新执行产生**。迁移不是恢复旧实验，不允许把原output目录改成新标准继续跑。

当前 `AspireFixContinuation.evo()` 已在 `scripts/aspire/run_fix_continuation.py:66–75` 执行当前development baseline，必须保留。当前阻塞发生在此前 `prepare_fix()` → `_task_source_revisions()` → `verify_fix_task()`，后者只接受docstring变化。

不要删除原AST检查，不增加 `ignore_task_hash` / `allow_any_task_change`，也不要造通用“AST语义等价”平台。采用**明确配置＋仓库维护的确切旧/新源码身份表**，实现一次很小的例外入口。

### C.2 配置与受控身份表

新增可选配置：

```yaml
backend_trial:
  fix_evaluation_revision: joint-standard-20261208
  task_source_revisions:
    task_11:
      source_file: /ABS/VERIFIED_OLD_TASK_SOURCE.py
      source_sha256: ACTUAL_OLD_TASK_SHA256
      current_sha256: ACTUAL_CURRENT_TASK_SHA256
      reason: Re-execute the unchanged historical Fix under joint-standard-20261208.
```

`task_source_revisions`沿用现有结构，仍按实际所选且task_file字节变化的任务填写。上面是schema示例；实现和运行配置必须填实际可校验值，不能把占位符写进生产配置。

配置缺省时不启用迁移；显式给出时必须为已登记的非空revision ID。空值、错误类型或未知ID明确报配置错误，不能静默落回普通导入或自动放宽校验。

新增一个Host专用JSON：`configs/benchmark/fix_evaluation_revisions.json`。只保存已审阅修订的身份：

```json
{
  "schema": "fix-evaluation-revisions-v1",
  "revisions": {
    "joint-standard-20261208": {
      "target_scorer_files": {
        "robolab/tasks/single_skill_tasks/joint_opening.py": "ACTUAL_TARGET_SHA"
      },
      "source_profiles": [
        {
          "profile_id": "source_494fe647",
          "source_scorer_files": {
            "robolab/tasks/single_skill_tasks/joint_opening.py": "ACTUAL_SOURCE_SHA"
          },
          "task_pairs": {
            "robolab/tasks/single_skill_tasks/task_11_open_drawerB1.py": {
              "source_sha256": "ACTUAL_SOURCE_TASK_SHA",
              "current_sha256": "ACTUAL_TARGET_TASK_SHA"
            }
          }
        }
      ]
    }
  }
}
```

上面只展示一个文件/任务以说明唯一结构，**生产表必须保存完整文件映射**。固定迁移范围是现有正式34任务的公共评分代码：递归收集 `robolab/tasks/single_skill_tasks/` 与 `robolab/tasks/combo_skill_tasks/` 下的全部 `.py`（包括common、joint_opening、evaluation、各任务和包文件），不只记录这次改动文件。`target_scorer_files`是当前版本这一完整映射；每个source profile的 `source_scorer_files` 是该历史版本同两个目录的完整映射。

历史ASPIRE的resolved本来包含上述两个目录，但未必包含独立任务 `robolab/tasks/open_*.py`。本入口不强求历史ASPIRE提供它原本没有运行/登记的standalone源码，不将Ours额外收集的整个 `robolab/tasks/` 集合冒充两者共用集合。其他既有运行源码和当前执行完整scorer身份仍由各方法原manifest记录与验证，本迁移表不替代、缩小或更改现有执行cache身份。

每个profile的 `task_pairs` 保存实际允许的旧新任务源码对；初始已核验profile覆盖这次12个single＋5个combo正式修订任务。准确hash由实施时已核验的历史/当前字节计算，不手写猜测。

选择这张固定表是为了避免把“用户提供了一段reason文字”当成任意代码修改授权。只认确切旧新SHA对；未登记旧版失败并说明缺少哪个身份。父版本494fe647可作为第一组已核验源。如果实际历史Fix来自更早版本且task/scorer SHA不同，需要先从该真实source_run对应历史源码核验后登记另一组身份，不能自动接受所有旧源码或只比较任务文件名。源commit可作说明，但真正比较文件字节身份；运行时不依赖git/network。

运行时从 `old.source_sha256` 提取上述两个目录的完整map，必须恰好匹配唯一一个 `source_profiles[].source_scorer_files`；缺项、额外未知文件或任意hash不同均拒绝。随后仅使用该profile的task_pairs，不能从其他profile拼接task/scorer身份。当前resolved的同范围完整map必须等于 `target_scorer_files`。profile ID仅用于报告，不是调用者可以绕过匹配的选择器。不要为了支持未知历史版本增加推断规则。

此处复用旧resolved已记录的源码SHA和本次正常配置装配已经计算、验真的当前源码SHA，只比较小字典；不增加一轮源码全扫描，更不触碰大USD。只有用于公开instruction/API静态检查的所选历史task源码需要按原revision流程读取验真。

**此表、历史task源码及私有判定标准都仅供Host验真，不加入Agent inputs、material packet或提示词。**

### C.3 校验流程与具体函数

在 `robolab/benchmark/fix_import.py` 增加小的 `load_evaluation_revision(config)` / `verify_evaluation_revision(...)` 辅助函数。默认缺省返回None，不改变现有逻辑。

`verify_fix_task(task, old, revision=None, *, evaluation_revision=None)`按序执行：

1. 保留task/source_task映射、task_file/seed_file/scene_usd路径一致校验。
2. 保留历史 `resolved.task_assets` 中task/seed SHA校验；source_file必须普通文件、实际SHA匹配历史task_file SHA，不使用当前任务文件冒充历史源码。
3. 当前task源码SHA未变化时沿用原None路径，不需要虚构task_source_revision；但显式评测迁移的全局scorer校验仍执行，不能因为某任务文件没改就跳过共享判定身份。
4. task源码变化且未开启新迁移选项时，原doc-only AST一致规则保持不变。
5. 开启迁移且确切旧新SHA对在所选revision中时，仅对这一对源码免除“整个AST相同”的要求；其他身份检查仍执行。
6. 用现有 `read_literal_task_instruction`、`read_literal_agent_tools` 对经过SHA验证的旧源码和当前源码做静态提取，比较本次配置使用的instruction variant及选定公开tool IDs。不得import任务模块来执行其代码。文本或tool IDs改变则拒绝。
7. 比较公共工具合同身份：`old.source_sha256['configs/agent_tools/contracts/lift2_tool_contract.json']` 与当前resolved中的该项必须存在并相同。本次只允许评测变更，不顺带批准接口合同迁移；缺少历史合同身份则明确拒绝，不能默认为兼容。
8. 核对seed manifest仍为原字节；解析它的base_scene_sha256和各seed scene_sha256并校验实际当前场景。资产校验只做一遍：Ours复用本次 `make_task_manifest()` 已验证的 `task_inputs` / `asset_checksums` / `assets_hash`；校验器接受Host内部已验证结果，不再扫描相同大USD。ASPIRE没有该结果时，调用从同一逻辑抽出的资产验真helper一次并传递结果。不能接受Agent或调用者任意传入的自称verified字典，不新增持久cache/服务。实际资产缺失、LFS指针、旧manifest缺必要身份均失败，不从路径相同推定资产相同。
9. 按第2节唯一算法匹配完整source profile和target map，核对所需identity与old/current resolved及原运行时源码验证。文件集合只限正式两目录的公共迁移范围；当前完整物理/scorer身份另按原manifest保留。登记所需字段缺失、profile不唯一或任意SHA不匹配均拒绝。
10. 返回可封存的迁移证据：revision ID、匹配的source_profile_id、注册表所选entry的内容identity、task旧新SHA、迁移范围的scorer旧新identity、instruction/tool IDs/公共合同身份、seed/asset identity和 `requires_fresh_baseline=true`。返回值不包含任务评分代码给Agent。

上述检查必须在封存导入成功manifest、创建Agent会话或启动物理执行之前完成。Ours如为构建本次task manifest先暂存同字节Fix副本，不表示导入成功；兼容校验失败仍停止，不能发布成功收据或进入wave_00。返回的descriptor使用原有 `task_source_revisions` 位置扩充，并在 `import_manifest.json` 增加一个全局 `evaluation_revision` 摘要；不增加Agent报告。

`_task_source_revisions()`读取一次profile，对所选任务传递同一冻结身份。`prepare_fix()`的新建和已有import_manifest恢复分支都重新验证、比较同一descriptor。恢复时换profile、改profile文件、换source_run、改历史源或目标scorer都明确拒绝。

注册表文件加入 `robolab/benchmark/unified.py` source_sha256清单，供ASPIRE和Ours共同冻结。新运行拷贝所使用的Host迁移descriptor与原source_resolved供审计；不把live registry当成已发行事实。

### C.4 Fix本体与ASPIRE/Ours同起点

迁移不能只验任务、放过Fix本体：

- 历史source state须为fix complete，code为普通文件。
- 校验历史 `development/fix-development.json` 的最终唯一候选code_sha256等于实际fix_code.py。把Ours `_selected_fix_program()`现有校验抽到 `robolab.benchmark.fix_import.selected_fix_program(source, source_id)`，原私有入口只转调共享函数；ASPIRE显式迁移分支调用同一共享函数。保留原错误语义及普通Ours校验，不复制无身份的字符串路径。
- 保留原allowed imports、文件依赖校验、skills promotion hash验证，不因为迁移而放宽。
- 当前这项修订不新增本地helper依赖适配；ASPIRE原路径不能加载的Fix仍明确报错，不能删掉依赖或改写程序让其勉强通过。
- 两种方法记录相同source task、Fix code SHA及原依赖身份。两边不因模型再次生成Fix而形成不同初始代码。
- Ours `policies/ours/tool_pool/manifest.import_fix()`在显式配置了新迁移模式时，也调用同一任务/评测兼容验证并把descriptor放进fix_source。未配置该模式时保持原Ours路径；本次不是全面重写Ours历史导入器。

### C.5 fresh baseline与新output的强约束

首次迁移必须写入新实验目录。不要提供 `--resume` 旧评测output作为迁移方法。

“新实验目录”是新的实验身份，不是要求目录物理上不存在：统一launcher可能已创建本次resolved、日志和空目录。不得简单用`output.exists()`拒绝正常启动。首次无import_manifest时，拒绝已有旧方法状态/评分/候选历史的目录；允许本次launcher的初始化文件。已有迁移import_manifest时按冻结descriptor验证后恢复。同身份失败重试可以验证并复用同字节导入工件，不能删除或覆盖其他实验数据。

ASPIRE原 `AspireFixContinuation.evo()`已经执行 `executor.evaluate({'fix': fix}, current_development_seeds, .../fix-baseline, ...)`：

- 保留调用，未完整执行完不得进入super().evo。
- baseline代码hash、seed集合、当前执行/任务/scorer身份都应与迁移descriptor和当前config匹配。
- 当前产生的baseline必须成为evo输入；不能让同output内旧fix-development.json优先被 `AspireCampaign.evo()`选中。首次新目录不会有旧记录，恢复仍须验证对应当前迁移身份。
- 不能复制旧run的baseline/candidate iter_summary、validation/held-out结果或best-program状态到新目录。现有findings可以保留其历史知识身份，不改写为“当前标准验证通过”；当前正式分数只取fresh baseline。
- 同一新目录resume只能继续同一迁移身份。当前源码运行允许一般source repair的机制不能用来偷偷换这份迁移的scorer；`prepare_fix`每次复核descriptor会先拒绝。

Ours继续原wave_00当前Fix真实执行，不借用source run里的成绩。当前cache key的scorer_version边界保留，不改缓存键以提高命中。

### C.6 测试必须覆盖的输入组合

新增CPU测试模块 `scripts/ours/tests/test_fix_evaluation_migration.py`，纳入项目现有测试发现路径，避免需要Isaac才能验证身份逻辑。测试使用真实静态提取函数和实际小源文件；物理执行可用捕获调用的stub验证调度，但不能称已验证真实baseline。

| 输入 | 结果 |
|---|---|
| 不开模式、相同任务 | 原路径通过 |
| 不开模式、docstring-only修改且声明完整revision | 原路径通过 |
| 不开模式、可执行源码变化 | 仍拒绝 |
| 开模式、准确登记旧新task/scorer身份、相同公开合同/场景/seed | 通过并记录descriptor |
| 开模式、未知revision或task pair不在表中 | 拒绝 |
| reason/source/current SHA由调用者随便填写但不匹配表或历史resolved | 拒绝 |
| 同task文件但共享scorer变成未登记版本 | 拒绝 |
| 历史ASPIRE拥有完整正式两目录map，但没有standalone task SHA | 正常匹配，不因非必要缺项拒绝 |
| 必要公共map缺项、多出未知文件，或将两个合法source profile拼成一个 | 拒绝，不跨profile拼接 |
| 修改task instruction或tool IDs或公共合同文件 | 拒绝 |
| 修改seed、base scene或任一seed scene字节 | 拒绝 |
| 历史源码文件缺失、为symlink、与old SHA不符 | 拒绝 |
| fix_code被改，和最后Fix replay hash不一致 | 拒绝 |
| 存在旧import_manifest但profile/source/targetscorer任意一项改变 | 拒绝 |
| ASPIRE通过导入、fresh baseline不完整 | 不创建evo模型调用 |
| ASPIRE通过且baseline完整 | 确认先执行当前baseline，再进入evo，evo收到新结果 |
| 试图迁移到已有旧标准output | 拒绝，不重写历史记录 |
| ASPIRE和Ours启用相同迁移配置 | 相同Fix/seed/scorer及descriptor身份；都重新执行baseline |
| Ours已由make_task_manifest完成资产验真 | 迁移校验复用结果；计数断言同一大USD没有新增重复hash |

还要用这次17个正式任务的真实父版本源码与当前源码做静态校验验收。若实际source_run是更早版本，以其真实身份补测试，不只测手工toy pair。没有部署环境时只报CPU身份/调度通过，不报真实baseline已经完成。

### C.7 给Codex的明确禁令

不要删 `_without_docstrings`，不要把revision reason当豁免，不能把task当前SHA反填旧resolved；不更新历史run、原任务资产或原Fix字节；不导入历史成绩；不把新旧score混在同一evo history；不把私有评测源码/阈值或注册表发给Agent；不新增模型审批回合。

如果此次实验不需要历史Fix迁移，只实现/运行前两处代码修复即可，保留这个入口为明确后续项；不能为了让一个不使用的路径通过而触碰现有科学身份边界。


## D．提示词、集成验收与交付要求

### D.1 只同步必要的提示说明

本次不再改 A12 的思考路线。只同步与真实 API 有关的简短事实：

- `program_compose.md` 的原 effect 段明确：scope 覆盖工具输出、后续消费动作和检查；重复调用不同输出不能混写成一个输出已被验证；检查未通过时要改变后续控制。不要教 Agent 处理 Host 的 seq 计数器。
- `authoring.reference()` / `reference_for_step("critic")` 的机器附录列出可选 checkpoint details。`04_critic_verify.md` 只说明 fixture 应描述本次检查能看到的内容，不可借用后续操作结果；不复制整份 Host 实现。
- `stage_status` 的字段说明明确：`manifest_valid` 只表示当前格式是否合法，某个问题 `checked_current_bytes` 不代表整个 A12 已验收；无需增加第五份指南。
- A5 和下一 A12 继续从原 statistics/summary 收到 pass/fail/unknown。unknown 表示未能完成该项有效判定，不能写成工具已通过或已失败。不要新增归因报告。

更新唯一规范中与这些实现对应的段落。旧设计文档可保留历史身份，不要同时维护另一套冲突的执行规范。

### D.2 最容易被“修坏”的边界

| 容易做错的处理 | 必须采用的处理 |
|---|---|
| 用 `call_no` 证明输出已存在 | 用真实 `finished_seq`；父调用开始早，不代表比内部子调用先返回 |
| 仅删掉 checkpoint 之后的动作 | 同时按工具输出返回时间裁掉之前的动作；这是下游消费视图 |
| 直接删原 event 的 operations | 构造独立投影；原始执行记录仍保存完整历史 |
| 给无下游动作的工具判 fail | execution_effect 保留 unknown；output_quality 可独立评价 |
| 给每个不可能的历史 checkpoint 都新增 unknown | 每工具/goal 无有效消费时保留原去重语义的一条不可评价结果 |
| 新顺序校验拦住普通 Fix | 仅在构造需要时序的正式 effect 时要求该协议；无注册生成工具/无 effect 的执行保留原空效果结果 |
| 用旧调用列表顺序补造 seq | 旧档只读/原 runtime；新解释器不猜旧证据，不重写历史 wave |
| 捕获所有异常，让 stage_status 永远“成功” | 只容忍声明内容未完成；JSON、路径、Host 完整性与权限错误仍明确失败 |
| p01 查询成功就放行整份 manifest | 正式 accept 继续全量严格校验 |
| 空列表一律解释为合法零问题 | 必须合法 integration_note、合法 manifest、没有被删除的已冻结问题 |
| 只关掉 Fix AST 检查 | 明确修订 ID、精确身份匹配、当前 baseline 重执行 |
| 拷贝旧 `fix-development.json` 到新 output | 只复制原代码及允许的依赖/知识；分数由当前实验重新产生 |
| CPU 通过便宣布成功率改善 | 分开报告 CPU 行为验证与模型/物理实验结果 |

### D.3 实施顺序

1. 记录实施基线与工作区已有修改。先加入能复现旧问题的行为测试：较晚工具关联较早动作、较早 checker 看见未来动作、p02 草稿阻断 p01。先确认失败点确实来自生产函数。
2. 改 Monitor 顺序生产、effect 时间投影与对象/fixture 形状；随后验证 record 包透传及版本隔离。不要先改 checker，让它猜 Host 的错误输入。
3. 改 stage_status 诊断；同时跑同一份坏草稿在正式提交仍失败的反向验收。
4. 如果本轮要复用历史 Fix 对照，实施 C；新标准新建 Fix 则保持 C 关闭。不得为了让对照启动而临时删除身份检查。
5. 同步机器附录、必要提示短句与唯一规范。按实际发行方式装配一个 A12/A4/A5 workspace，核对公开内容、权限及输入 hash。
6. 跑下列 CPU 验收，整理实际运行结果、失败原因和未运行项。代码层完成后再由现有实验入口做部署环境验收。

### D.4 CPU 与装配验收

以下使用该项目部署 Python 和现有测试发现方式；不要另造跳过隔离的测试入口。可在 `My_Project/` 用项目环境执行对应模块，例如：

```bash
PYTHONPATH="$PWD:$PWD/scripts/ours/tests" python -m unittest \
  test_effect_intervals \
  test_public_authoring \
  test_problem_evolution \
  test_execution_packages \
  test_record_audit \
  test_reference_boundaries \
  test_data_boundaries
```

若启用 C，再运行新增 `test_fix_evaluation_migration` 及原 Fix 导入/最终流程测试。使用项目原测试环境配置，不把测试中的部署路径故障改成生产业务分支。环境缺少 Torch、pxr、Landlock 或真实资产时明确记录受阻范围；不能用空实现替代后报告全部通过。

必须再核对这些集成行为：

1. **输入形状**：一个真实 Monitor 生产的 effect 与对应 event_fixture，都经过真实 `effect_event` 转换；读取新增字段不会只在自测里缺属性。测试包括发布到独立 workspace 后的 authoring 导入。
2. **原始记录**：同一 trace 的完整 scope 操作仍存在；checker 只得到允许时间窗口。全局包与方向包都保存候选工具片段、原实际调用身份和序号。L3 引用与 Reader 精确查询仍能定位。
3. **统计反馈**：B 不再得到先于 B 的动作效果；无有效下游动作仍能看到 unknown。原实际调用次数、官方任务结果和调用异常数不因重算效果而改变。A5/下一 A12 读取的就是新 effects 派生统计，不能仍引用旧缓存统计。
4. **草稿恢复**：已通过 p01 与未完成 p02 同时存在时，p01 的冻结版本/当前收据可读；修改 p01 critic 后旧收据成为 stale；删冻结问题后无法走零问题路线；修复 p02 后 section 版本随当前事实更新。
5. **流程不变**：零问题跳过 A3 后，仍生成候选程序、真实执行并维护 pool；有问题时原 A3 正常进行。无需新增 Agent 状态文件。
6. **身份不混用**：旧 wave 不在新解释器下静默恢复；新 Monitor 改动确实进入 physical runtime identity，旧无 seq 物理结果不会误命中新执行；官方 scorer_version 原边界保留。
7. **隐私边界**：A12/A3/A4/A5 实际发行输入里没有任务评分源码、私有阈值或迁移表。检查真实装配结果，不只检查 prompt 模板。
8. **首屏与成本**：01–04 引导的发行方式保持原状；没有把四指南全集、完整工具轨迹或 Host 身份表加入首屏。只报告实际字节变化，不承诺未经模型运行的 token 结果。

### D.5 后续真实实验怎么比较

这轮代码修复首先保证工具反馈准确、状态诊断可靠，并不能单凭静态测试保证成功率发生质变。真实验证沿用现有实验，不新增一套评估平台：

1. 固定同一任务定义、scorer、场景、seed、工具合同、模型配置、预算和共同 Fix 字节；各方法的架构本身可以不同，公共机器人接口必须一致。
2. 若复用历史 Fix，用 C 的新 output 重新跑 baseline。旧版冻结程序也在同一当前 scorer 下执行；原归档成绩保持原身份。
3. 对比实际 A12 是否合理选择零问题/新问题、critic 是否能区分好坏输出、A4 是否在应使用时消费候选工具，以及新的 effects 是否正确进入 A5/下一轮材料。只用现有记录可证明的内容，不推测未归档的模型内部思考。
4. token 只检查没有明显回退，重点看同标准任务成功率和工具反馈的有效性。不要同时更改任务判定阈值、候选数量、轮数和模型配置，否则无法判断修复效果。
5. 无模型/物理实验时，交付只写“CPU/装配验收通过，真实效果未验证”。不将 checker stub 的 pass 当作物理工具有效证据。

### D.6 Codex 完成后必须交付什么

在现有变更说明/唯一规范中给出一份简短验收记录，不要求 Agent 新交报告：

- 实际修改文件、每处修复对应的旧问题与新行为。
- 三个核心回归的修复前/后结果；effect 请求中 subjects、checkpoint、operations 的关键差异。
- 草稿诊断与正式验收的正反结果；顺序元数据与原始材料包的透传结果。
- C 是否实现、是否启用；如启用，记录实际 source profile、旧/新 scorer 身份与 fresh baseline 调度证明。
- 实际执行的测试命令、通过/失败/未运行项和环境限制；分清固定 checker 调度测试、真实隔离 checker 测试和物理实验。
- 明确说明未改程序选优、0–3 路由、A12 单会话四指南、任务成功阈值与模型预算。

不要把“写了测试”写成“测试通过”，不要把“测试通过”写成“真实成功率提升”。没有实际运行的环节必须标未运行。

## 可直接附在文档前交给 Codex 的执行要求

> 以当前工作区为准，按本文 A、B 修复确定代码问题；需要复用历史 Fix 做新标准对照时实施并启用 C，其他实验保持 C 默认关闭。先确认相关函数是否已被后续提交修复，再修改。保持本文件第二节的架构和科学边界。effect 修复必须从 Monitor 的真实顺序生产一直贯通到 classifier、fixture、自测、record 包和统计；stage_status 仅放宽只读草稿诊断，最终验收不能放宽。不要新增 Agent 阶段、报告、阅读门槛、重试平台或响应预算。完成实际回归与装配检查后报告具体证据；未运行的模型和物理实验明确标注。不要自动提交或推送到 GitHub。

参考审查差异：[494fe647…13f27a17](https://github.com/yutonglilili/benchmark_new/compare/494fe6470894d14861e09ae1ccdae9ad618034d5...13f27a178ac6888e048a891d3426c17ff581fc30)。
