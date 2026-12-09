# Ours 12/09 实验后优化实施规范：交给 Codex 执行

## 0. 基线、目标和执行范围

基线仓库：`yutonglilili/benchmark_new`，审查提交 `e9e7dc3214e84009b440dd3c5a99658860ab4a1f`。实验运行源码为其父提交 `cd600aa8edacc9b9fbefde8ef04137974d704743`。下文文件路径均相对 `My_Project/`；后续工作树若有新变更，按函数职责合并，不覆盖用户已有修改。

本次实施目标：让持续低成功率能够引发准确的能力诊断，使真正需要的工具问题具备可用输入和可靠评价，而不是强行增加内循环次数。

执行五组改动：

1. 对齐选中执行记录、实际工具调用、物理执行程序源码和缓存复用事实。
2. 重写 A12 的问题分类依据，保留单会话、四个子指南和零问题出口。
3. 为离线准备增加有界、可选的多公开观测输入，沿用现有索引、存储、准备和运行接口。
4. 补齐通用数学原语与独立 critic fixture，不增加科学评审阶段。
5. 让 A3 遵守公开语义、A4 产生有辨识度的候选、A5 用现有 notes 保存必要反馈。

本规范中的新增字段和函数属于目标设计，并非声称当前已存在。实现时统一接入现有生产路径、身份计算、读取和测试；不得只改提示词后宣称支持新能力。

以下保持不变：

- A12/A3/A4/A5阶段数、每阶段新会话规则、原时间限制和模型配置。
- A12选择0–3个问题，A3每内轮3个候选及原内轮上限，A4提交1–5个完整程序。
- 全局记录包用于A12/A4/A5、方向记录包用于A3；阶段提示与通用执行记录包分离。
- L1摘要、L2记录/片段及正常小值、L3大数组和附件；候选工具相关片段保留。
- 原开发程序选择、同分规则、缓存复用、Fix使用范围、validation和heldout规则。
- benchmark任务成功判定和私有评价边界；不把官方私有阈值或评分源码交给Agent。
- 冻结后的case、工具、critic和历史结果不可原地修改。

不新增：问题配额、成功率触发器、第二个诊断Agent、科学审批器、状态机、额外A4报告、通用事件融合平台或新读取工具。

## 1. 先修事实入口和源码对应关系

### 1.1 修改文件和职责

| 文件/函数 | 实施内容 |
|---|---|
| `policies/ours/tool_pool/rebuffer.py::record_statistics` | 在已有事实遍历中生成按执行程序的工具使用摘要、cohort的新执行/复用计数；不解码L3数值 |
| `rebuffer.py::record_summary` | 保留简洁的小表和准确详情入口，区分完整cohort与抽样 |
| `rebuffer.py::get_packet` | 将摘要结构版本纳入发布身份，保持原采样身份不变 |
| `services.py::TaskServices.packet` | 从已经发布的记录包取得所选trace身份，挂载它们实际执行的业务源码 |
| `views.py::task_packet` | 将样本源码注册到现有source/source_groups，并生成trace到源码的直接查询 |
| `views.py::render_brief` | 调整首屏顺序、压缩重复表述，保留完整当前A4业务源码 |
| `packet_reader.py::Reader.source` | 优先复用现有group能力；仅在实际接口不支持时作局部兼容修改，不增加新query类型 |

### 1.2 样本源码必须按实际执行身份挂载

当前 `services.packet()` 的 `if q or role == 'A5'` 只提供原角色授权的历史源码，不能简单把条件扩成所有角色。那会重新走另一套history选择，可能与已经发布的记录包不一致。

按以下逻辑实施：

```python
binding, summary, material = self.record_packet(waves, q)
# 以已发布summary中的traces为准，不再次调用history/select采样。
selected = summary['traces']
source_ids = sorted({row['source_program_hash'] for row in selected})
if role in ('A12', 'A4'):
    for source_id in source_ids:
        bundle = self.program(source_id)  # 原Builder.verify路径
        mount_verified_business_sources(bundle, material)
```

`mount_verified_business_sources` 表示复用现有 `mount_current_program()` 或抽出其中的共享逻辑，不要求另建一套文件发布器。仅向新source group注册业务文件；不要顺带给A12/A4开放历史私有评价、快照或critic源码。

阶段包新增 `sampled_programs`，按source hash去重保存已挂载源码描述和其关联的record_ids、execution_ids、view_program_ids。首屏映射的每条至少包括：

```json
{
  "record_id": "global:T01",
  "execution_id": "原执行ID",
  "view_program_id": "该选中trace所绑定的view ID",
  "source_program_hash": "实际执行程序身份",
  "source_query": {"source": "sample:实际执行程序身份"}
}
```

复用现有source group机制，新增阶段来源ID `sample:<hash>`，成员为 `sample:<hash>:<business_filename>`。group本身也必须在 `sources` 注册到入口文件，因为Reader会先检查group ID是否注册，再展开成员。`program:policy.py`等现有ID仍专属incumbent，不得被样本覆盖。当前incumbent与某样本相同时可复用已挂载内容，但查询仍必须返回准确的完整业务文件集。

现有任意 `historical_programs` 对A12/A4不可读的边界保持；仅 `sampled_programs` 开放准确选中来源。Available materials仅列sample组ID，避免所有成员重复占首屏。跨多个helper读取用group；函数过滤只能用于准确单文件成员，不能暗示reader会跨组自动查找函数。

源码缺失或身份验证失败必须明确报错，不能偷偷返回incumbent源码。样本程序无权扩展工具allow-list；源码可见不等于工具可调用。

**通用rebuffer正文不加入源码或阶段说明。** 通用包只保留执行身份；上述源码映射属于阶段装配层。

### 1.3 按程序显示真实使用，不能根据源码flag推断调用

在 `record_statistics()` 增加 `sampled_program_statistics`，先按source_program_hash分组，再按tool_version分组；调用身份为 `execution_id + invocation_id`。这个字段属于通用记录事实；阶段 `sampled_programs` 仅负责源码授权，二者不混用。

每条至少包括：

- source_program_hash、关联view_program_ids；
- 当前样本中该程序的执行数；
- 该工具的实际调用数、有调用的执行数；
- 原runtime、output_quality和execution_effect统计及其覆盖范围；
- 对应L2工具片段/记录查询。

从现有 `complete_calls()`、事实rows和 `records.statistics()` 复用计数定义，不另写一套把拒绝、未知、错误混为失败的分类器。生成工具身份沿用有scope字段的原生产者语义，不看alias或当前是否在Pool。重复出现在多个fragment的调用只计一次，嵌套调用按各自invocation独立保留。没有effect checker时保持原 `not_requested`，不能填成pass或0次失败。没有现成可靠拒绝计数时不猜测新增reject_count，更不能解析reason文本统计。

只展示实际存在的程序/工具组合，不生成所有程序乘所有工具的空表。对没有生成工具调用的样本程序，提供一个程序级 `generated_tool_calls=0` 即可。

incumbent如果没有进入当前样本，标注未覆盖/outside_sample，不能将“未采样到”显示为0调用。选中旧波trace的view身份也不等于最新wave的程序身份。

`official_cohorts`仍是完整正式执行结果，`sampled_program_statistics`明确标注只覆盖选中样本。不能将样本工具计数冒充全波统计，也不能用样本成功率替代正式cohort分数。现有 `history_records`标注范围为最近三波去重，不称为完整开发史。

### 1.4 正确显示fresh与reused

每个wave先建立：

```python
fresh_ids = {r['execution_id'] for r in wave['fresh']}
```

在该wave各program的完整cohort行里，按实际execution_id分别统计：

- `fresh_execution_n`：本wave首次纳入已提交波的物理执行记录数；
- `reused_execution_n`：本wave复用的可信执行数；
- 两者之和必须等于该program的正式执行分母。

全局独立执行数按execution_id去重。多个view引用同一物理记录时，各cohort仍保留完整正式结果，但不能把它们相加描述成多次独立验证。

不要拿fresh筛选本轮A4候选清单；本轮提交身份继续来自deployment manifest。不要改变缓存命中或同分晋级逻辑。

保留原fresh登记语义：崩溃前已物理执行、但尚未纳入已提交wave的记录，恢复时仍可为fresh；不能用“本进程是否新跑GPU”重新分类。

摘要给出当前所选execution集合的稳定身份和每程序样本覆盖。每条选中trace增加 `latest_cohort_membership`，取值为fresh/reused/not_in_latest_cohort；来自前两波且不在当前cohort的旧样本不能一概写成reused。空waves和空sample也要合法处理。不新增跨包比较状态或扫描全历史附件。

`previous_analysis`保留原accepted seal验证、kind='agent_judgment'、source_stage等字段；不要根据当前数字改写旧说明。首屏明确当前事实与前轮判断的来源阶段，Host不自动宣称某个代码修复已经实施或已证伪。

### 1.5 缓存与首屏

在 `get_packet()` 的发布key中新增独立 `summary_revision`，并把它写入summary/manifest。**不要改SAMPLING或snapshot随机种子来刷新摘要**，否则展示修复会意外改变所选trace。旧不可变包保留，新格式发布到新身份目录。

已有capability.json的阶段恢复继续使用原发的stage_context/task_packet/brief，保持 `agent.py::Stages.run()` 当前恢复语义，不能以summary升级为由就地改写冻结阶段输入。新summary只用于新发行的材料包/阶段。

`render_brief()` 的顺序固定为：

1. 任务目标和当前参考程序身份；
2. 最近正式cohort、fresh/reused、当前样本按程序的工具调用小表；
3. 当前A12结论/新工具交接（适用于A4）、上一轮分析与Pool notes，并标明其是Agent判断；
4. 当前阶段必要合同与接口；
5. A4当前完整业务源码；
6. 精确的记录、样本源码、case/材料入口。

A12的诊断指南仍初始直接提供，其余指南仍按阶段读取。A3完整冻结合同和正式比较仍直接提供。不得因首屏整理隐藏这些既有必要内容。

可减少重复JSON缩进与重复列，但不新增阅读硬预算、不截断关键身份、不把全部样本程序源码一次内联。旧记录详情仍可按原reader读取。

## 2. 重写A12问题分类：判能力，不按代码形式分类

### 2.1 文件改动

- `prompts/target_critic.md`：保留完整路线、交付和权限，只同步新的诊断目标与输入模式说明。
- `prompts/a12_guides/01_diagnose_route.md`：用下文全文替换正文。
- `02_contract_evaluation.md`：保持设计先于准备，落实消费者变化、方法空间和独立指标。
- `03_prepare_cases.md`：组合输入实现完成后同步真实协议，不提前宣称可用。
- `04_critic_verify.md`：落实独立数学和单变量反例，继续使用原self_test。
- `authoring.reference()/reference_for_step()`：新字段与签名说明从同一份机械定义生成，不维护第二套schema文档。

以下提示词使用英文，避免把门、杯子、打开角度或具体抓取方向写进系统。

### 2.2 `01_diagnose_route.md`替换正文

```markdown
# a12_guide_diagnose

Goal: identify the most useful capability or integration change from actual
execution evidence. Low task success requires renewed diagnosis, not a tool quota.

1. Locate the earliest unmet condition that prevents the intended task. Separate
   task outcome, API return status, tool rejection, missing evidence, measured
   current state, predicted state, and historical best state.
2. Match each inspected trace to its executed source program and exact tool
   versions. Use the supplied actual-call counts. A flag in the current reference
   program does not describe every sampled program. Cached executions are old
   evidence, not independent retests. Batch-read only the relevant source,
   contract and fragments using their direct entries.
3. Check the previous integration hypothesis against newly executed evidence:
   was the proposed change actually implemented, and did the same bottleneck
   remain? Do not repeat an old diagnosis as a newly measured fact.
4. Distinguish a local integration defect from an inadequate reusable decision
   capability. A wrong argument, omitted return check or isolated call-order bug
   belongs in A4. Repeated state estimation, ranking, target selection, planning
   or recovery decisions may justify a tool revision or a new tool, even when
   all underlying APIs exist or similar code is already inside the policy.
   Honest API failure signals do not establish sufficient decision capability.
5. Inspect the existing capability's actual use and limits. Local READY is not
   proof of task sufficiency. Repeated consumer overrides, corrections, rejection
   or poor associated outcomes require reassessment; they do not alone prove
   that the tool caused the task failure.
6. For a plausible capability change, identify the consumer decision it changes,
   the public inputs available at that decision, and a feasible independent
   evaluation. Then select zero to three useful problems. Prefer one well-grounded
   bottleneck over several weak proxies; reuse an already-correct exact function.

Use the existing problem/use_plan fields for selected problems. Reuse an old tool
as the revision target when appropriate; a different name is not a new capability.

For zero problems, use integration_note to distinguish: a supported integration
repair with sufficient existing capability; a capability gap blocked by specified
input/evaluation evidence; or insufficient evidence for a useful problem. Include
the relevant previous change and fresh result when available. The latter two
reasons do not establish that the tool pool is sufficient. No new report is needed.

Submit a zero-problem manifest directly for Host acceptance. Do not load later
guides, create dummy artifacts or invoke per-problem self_test without a problem.
Never remove an already-prepared problem to bypass a later defect.
Next: a12_guide_design for each selected problem.
```

### 2.3 不新增状态字段或Host科学门槛

零问题三类理由只写入现有 `integration_note` 文本，保留当前长度限制。`delivery.problem_manifest()`和controller不解析这些自然语言，也不因成功率低或连续零问题拒绝提交。

有问题时，在原 `problem/use_plan` 写清：失败证据、消费者函数、缺失能力、所需公开输入、新输出将改变的决策。不给Agent增加单独计划文件、阅读回执或完整思考过程交付。

“需要工具”不等于必须修改锁定底层API。工具可在既有接口之上做估计、排序、规划和恢复决策；A4负责真实动作执行。只有能被现有离线证据支持的功能才进入评价，不把动作计划的几何合法性包装为物理必然成功。

## 3. 可选多公开观测输入：具体协议

### 3.1 target新增一个可选声明，默认不改变

在原 `target.json` 增加可选 `context_bindings`。原 `context_operations`继续只选择anchor操作，抽样算法、每seed配额和原授权完整准备来源保持不变。

格式示例（操作名是占位，实施时必须取真实公开目录，不能照抄成新API）：

```json
{
  "context_operations": ["EXACT_ANCHOR_OPERATION"],
  "context_bindings": {
    "object_observation": {
      "operation": "EXACT_PUBLIC_READ",
      "target_entity": "EXACT_RECORDED_ENTITY",
      "required": true,
      "max_public_calls": 8,
      "invalidated_by": ["EXACT_INVALIDATING_OPERATION"]
    }
  }
}
```

固定规则：

- 缺省 `context_bindings`沿用原单capture语义；存在时必须是非空对象。
- role只接受普通标识符，长度1–64；不接受路径。只允许operation、target_entity、required、max_public_calls、invalidated_by这五个字段，target_entity唯一可选。
- operation必须是完整授权公共目录中的准确名字，或受控的initial_observation。合法操作在当前来源集没有记录时记missing，不将其误当拼写错误；非法名字直接报格式错。不接受版本、alias、表达式、正则或任意路径。
- target_entity只精确匹配已有公开metadata，没有对应metadata就不匹配。不增加通用args查询语言；对象/坐标语义还由preparer核实。
- required为严格bool；max_public_calls为严格非负整数，不接受bool。数字由该问题的输入有效性设计给出，不作为benchmark统一经验阈值。
- invalidated_by必须明确给出，列表内名称用完整授权API目录验证，不能用本批trace的操作子集验证。空列表只表示未配置动作失效检查，不证明数据永远有效。
- 不自动扩大窗口、不放宽失效条件、不补默认值、不到别的seed寻找替代值。

共享校验写在 `validation.py::context_binding_contract()`，供 `preparation.draft()`、`a12_static_diagnostics()`、正式准备/验收和authoring说明使用。错误定位到 `/context_bindings/<role>/<field>`；静态检查缺完整目录时只检查格式，正式prepare必须携带完整目录验证。目录复用现有stage_context/manifest的公共操作目录，不能再维护一份白名单。

具体接线：在 `search.py::Analysis.capability()` 从 `self.s.manifest['public_api']` 派生排序后的完整 `public_operations`，随原capability传入 `problem_capability()`和prepare；`draft()`可接可选目录参数，正式prepare传完整目录。self_test沿用已有从stage_context取得完整公共目录的路径。绑定校验不使用operation_aliases推断目录，也不以当前ContextIndex出现的操作集合代替完整授权目录。排序目录进入原request身份，以防授权变更却重用准备缓存。

### 3.2 选择规则固定，不能让Agent随意追文件

在 `ContextIndex` 增加 `resolve_bindings(anchor, declarations)`：

1. 只搜索与anchor相同execution_id、同一验真原trace中的公开capture。不得跨执行，即使seed或program相同也不允许。
2. 通过原monitor的public invocation建立capture与operation、finished_seq的关系，调用原 `validate_event_order()` 验真。普通绑定只接受returned的公共调用；tool.inputs和Agent的scope.context不是可信传感capture。
3. 候选必须严格早于anchor，排除anchor自身。按operation及可选target_entity过滤，取finished_seq最大的一条。禁止按capture字符串、文件列表位置或墙钟时间排序。
4. 只选择一次。最近匹配值失效或过旧时，不回退更旧值绕过限制。
5. 间隔统计满足 `bound.finished_seq < call.started_seq <= anchor.finished_seq` 的公共调用，因此包含anchor本身。generated tool、scope、Agent文件读取均不计入。
6. invalidated_by命中的动作无论returned、raised或interrupted都使绑定失效；失败动作也可能已经改变环境。与区间重叠、无法证明已结束的相关动作同样不能当安全历史处理。
7. 状态固定为available/missing/too_old/invalidated/order_unavailable。正常序列身份冲突、文件哈希错误属于硬错误，不能降级成missing。
8. required非available走现有InputUnavailable排除，继续原sampler且不占成功接受case配额。optional非available将明确空状态传给preparer，不伪造观测。

`max_public_calls`和动作窗口只是机械限制，不能证明物体没有自行移动或观测足够准确。工具合同、preparer与评价必须解释输入能支持的范围；无法支持就拒绝该case或在冻结前改设计，不把历史状态包装为同步状态。

initial_observation没有正常public invocation。只有原Host记录和对应runtime能证明它是本执行唯一的开场观察时，新索引可派生 `order_kind='reset', order_seq=0`。不修改原monitor，不给正常调用伪造seq=0。缺少可信顺序的旧记录仍可按旧单capture模式读取；组合模式返回order_unavailable。reset anchor没有更早绑定。

### 3.3 preparer输入保持原形状，增加明确的public_bindings

旧模式仍传原始已解码context。新模式保留原anchor顶层字段，增加：

```python
context['public_bindings'] = {
    'object_observation': {
        'status': 'available',
        'context': original_decoded_public_context,
        'public_call_gap': 3,
        'invalidating_operations': [],
        'order_kind': 'public_return',
        'order_seq': 26,
    },
    # 不可用optional项：context=None，并附准确status/间隔原因。
}
```

原context若已占用public_bindings字段则明确报错，不覆盖原数据。preparer签名仍为 `prepare_inputs(context)`，直接返回input_schema对应字典。不能在preparer中实现候选排序算法；这里只做解析、验证、必要单位转换与结构整理。

最终业务inputs不自动包含execution_id、seed、任务成败、来源SHA、私有参考。新增调用序号只说明过去可见顺序，不是任务质量标签。缺失、难例、不适用要按原规则区分，不能借required binding筛掉困难但有效的样本。

### 3.4 冻结、来源与恢复都必须覆盖组合输入

修改 `preparation.py::draft/prepare/load_prepared`：

- draft先校验并保留binding声明，再计算target/request身份，不能计算ID后追加声明。
- 每个anchor在调用preparer前只组装一次，保存Host生成的binding_manifest：原anchor和各绑定的entry/capture、context SHA、同execution证明、顺序依据、最终状态。
- progress记录anchor、binding_manifest、响应。恢复时校验所选来源一致，不能仅因anchor没变就复用旧响应。
- 新模式case_id包含 `[version, anchor_entry_id, binding_manifest, prepared_inputs]`；无bindings的原构造路径保持不变。
- case.capture_id/source_context_ref仍是anchor；case.context保存同一份带public_bindings的公共context，供classifier/critic理解输入；Host binding_manifest单独保存并进入来源验真。
- manifest放入 `ours_critic_api.py::public_case()` 和 `case_data.py::public_case()` 两处隐藏传输字段；两者分别影响正式评价与发布case loader/authoring，必须都覆盖。若另存内部source_context_refs，也同步隐藏其中的内部传输字段。不把内部路径/文件权限自动传给候选；A12/A3需要的公共context仍按原reader授权提供。
- snapshot和private reference仍只绑定anchor原始快照。补充公共binding不授权读取该binding时刻的私有事实，不修改reference resolver的时间语义。
- 预览只增加按role的available/missing/too_old/invalidated/order_unavailable计数和case入口，不展开大数组。
- 保留preparation_revision及IsolatedCalls.semantic_identity的保护。新代码用于新run；不能承诺新runtime无条件续用旧冻结缓存，更不能改旧receipt绕过校验。

### 3.5 索引与存储只扩现有路径

修改 `context_index.py::merge_contexts/ContextIndex`：

- 每条验真执行一次读取monitor的小型calls信息，与原seekable context index建立顺序投影；不为每个anchor重新解码整条trace。
- 内存按execution_id和operation分组，复用到本次prepare完成；真正被选的payload仍由原offset+SHA读取。
- 验证原contexts_index引用和sealed source文件身份，不把目录旁同名文件当可信来源。
- 新merged index版本包含顺序及来源证明，ContextIndex显式支持旧版单capture读取；禁止原地改写旧merged index、原monitor或原context stream。
- 大数组沿用既有codec、evidence_ref和内容对象存储。来源只新增小manifest，不另建数据库、不复制整个episode。

当前monitor生产者已经保存了calls顺序及capture关系，本轮不修改 `Monitor.save_context()`、scope关闭逻辑或中断回收规则。组合索引从现有原始事实派生，避免碰坏刚修过的scope记录链。

### 3.6 input_delivery必须贯穿在线消费

Host在组合模式的冻结contract派生 `input_delivery='explicit'`；旧contract缺省解释为context_preparer，不回写旧工件。context_preparer仍允许现有显式inputs调用，只表示可以默认运行单context preparer。input_delivery是Host派生contract字段，Agent的target不再另行重复声明它；重复/冲突声明必须明确报错，不能静默覆盖。

逐段检查传播：

```text
preparation.draft contract
→ prepared preparation_contract
→ ProblemSearch.accept_prepared / freeze_state / new_tool
→ immutable tool implementation.contract
→ candidate handoff与正式Pool描述
→ builder冻结registry
→ runtime_public.Scope.call
```

`services.describe()`与 `views.task_packet()` 的A12接口和A4候选合同过滤必须保留input_delivery。入池后下一A12、A4也必须能看见；不能只写在A12的target里。

**明确修改 `validation.py::io_contract()`。** `builder.py` 当前通过 `io_contract(impl['contract'])` 重建registry合同，现有函数只返回IO_FIELDS，会裁掉input_delivery。新增逻辑是：字段缺省时返回形状不变；存在时严格验证只允许explicit/context_preparer，并把该字段保留在返回合同。不要把它塞进所有旧target的必填IO_FIELDS。`preparation.draft()`另行拒绝Agent在target重复声明该Host字段，并按bindings派生最终contract值。

`runtime_public.Scope.call()`只加一个小防错分支：当inputs缺省且contract.input_delivery为explicit，立即返回明确调用错误要求显式传inputs；旧contract继续原preparer路径。显式inputs仍走原schema检查、dispatch和monitor，不新增自动历史采集器。

input_delivery仅允许已声明值，未知值报合同错，不能静默当legacy模式。原执行API不新增方法。

**不扩展** `dependency_core.offline_bindings()`、call_core的recorded_read权限：仍只能重放anchor原本允许的精确公共读调用；多输入候选直接使用已提供inputs，不能把public_bindings变成离线模拟器或任意历史API查询。

### 3.7 组合输入的来源片段不能在交接时丢失

`ProblemSearch.freeze_state()` 当前source_contexts只收集anchor。新模式改为从Host binding_manifest收集anchor及available绑定的 `(execution_id, capture_id)`，稳定去重；不要改变原格式。

`services.candidate_associations()`沿用这些pair在当前record manifest里查找具体片段。查得到就给准确records query；未选入当前工作包则保持outside_sample。**不得为了补来源而扩大原全局/方向采样，也不能给A4开放A3离线case。** 这样候选工具相关片段仍完整可定位。

### 3.8 同步指南和authoring参考

`authoring.reference()`与 `reference_for_step('prepare')`从共享校验定义发布context_bindings字段、public_bindings形状、input_delivery规则及状态含义。

03指南第1步用以下正文替换原“只接收一个context”的绝对限制：

```markdown
The default preparer receives one decoded anchor public context. A target with
context_bindings additionally receives public_bindings selected by Host from
earlier public captures in the same execution. Each binding has an explicit
availability status and ordering evidence. Earlier availability does not prove
current physical validity. Do not invent captures, use future results, cross
executions or replace missing values with fabricated defaults.

Return the input_schema dictionary directly. Use the declared binding validity
conditions and report unusable evidence through InputUnavailable. The online
consumer of an explicit-input tool must obtain the same business fields and call
scope.call(alias, inputs=...). Automatic single-context preparation does not
assemble these historical bindings at runtime.
```

其余冻结、完整授权准备来源和成功prepare后读case预览的步骤保留。02指南先确认在线输入和失效条件，再决定单capture或bindings，不为凑case临时放宽条件。

## 4. Critic：用小型通用支持保证评价语义

### 4.1 新增一个数学原语，复用既有helper发行

在 `policies/ours/tool_pool/critic_math.py` 增加：

```python
def rotate_vector_xyzw(quaternion, vector):
    """Active right-handed rotation of a (3,) vector by an XYZW quaternion.
    Normalize a finite nonzero quaternion; return a new float64 (3,) array.
    Invalid shape, nonfinite values or an unusable norm raise ValueError.
    """
```

要求：使用现有 `finite_array`，不修改传入数组；明确active变换；不将local轴、world轴、上下方向或任务目标硬编码进函数。生产实现仅需NumPy，独立测试可使用SciPy作为交叉参照。q与−q得到同结果，非单位但有限可归一化q按同一语义处理。

归一化先除以四元数绝对值最大值，再求norm，防止极大/极小有限值溢出或下溢；最大值为0时报错。可用 `u=q[:3]; w=q[3]; t=2*cross(u,v); result=v+w*t+cross(u,t)` 实现，结果非有限时明确报错。零vector允许得到零vector，因为这个函数负责一般向量旋转；“方向必须非零”仍由critic必要条件检查，不能混在旋转函数里。

已有 `direction_error()`、`orientation_error_xyzw()`等继续复用。不得把所有API的四元数强行统一成XYZW：各API仍遵守各自公开合同，调用这个helper前显式按对应API顺序转换。

`sandbox.IsolatedCalls.semantic_identity()`已覆盖critic_math；保持覆盖。核对 `self_test.isolated_call()`与正式critic worker发行相同helper字节。不要新增工具、网络依赖或给予A3额外私有critic权限。

在 `authoring.reference_for_step('critic')` 对应说明和04指南中给出此函数签名及精确语义，避免Agent为查一个数学原语重新探索Host实现。

### 4.2 不新增fixture schema，使用现有机制

沿用 `authoring.output_fixture()`、`classification_fixture()`、`event_fixture()`及当前64条上限。保留当前gate覆盖，不额外要求每个问题都增加一套固定大测试矩阵。

根据该问题实际指标，现有fixture必须覆盖：

| 指标性质 | 具体fixture |
|---|---|
| 比较质量 | 同case、相同references、不同合法输出的一对better/worse；score排序来自独立依据 |
| 必要可用条件 | 满足、边界、失败、缺失；零向量不能靠角度默认值获得高分 |
| 坐标/旋转 | 至少一个可直接判断的基向量例和一个非平凡混合旋转例；期望由独立向量变换给出 |
| 候选自报confidence | 若该字段不是独立校准指标，两条仅confidence不同的example fixture应给相同功能成绩 |
| 拒绝/未知 | 沿用既有classification与event fixture，不能将缺证据变成pass |

同分验证不需要新增pair类型：用两个 `role='example'` 的fixture，分别设置同一 `score_min == score_max`。better/worse继续原pair_id协议。旋转期望不得通过被测critic或候选函数计算；`answer_source.explanation`必须说明独立依据，不能只填“按公式算”。

硬schema非法输出沿用 `expected.contract_error`。schema合法但不满足功能必要条件的输出由critic显式返回低分/READY=false及准确诊断；helper抛ValueError不能被笼统捕获后替换成“0角度误差”。参考缺失和critic编程错误仍沿用原错误分类，禁止统一吞异常返回0分。

失败结果也必须满足原measurements合同。声明missing='error'的指标不能一律省略或返回空字典；在critic冻结前把必要条件失败时的指标含义、missing策略和返回逻辑写一致。不要为了让退化fixture通过而把共同评价改成无效结果。

自报confidence如果确实是需要校准的功能输出，评价必须来自独立结果/参考，不能简单把其数值越大视为越好。

### 4.3 修改02/04指南的具体内容

在02指南中用以下段落替换泛泛的“设计指标”表述，保留原权限、冻结及后续阶段指向：

```markdown
For each metric, state what candidate output it measures, which independent
public input or authorized reference supports it, and why a better value changes
the declared consumer decision. Separate exact mathematical correctness from
quality optimization. A unique specified formula does not create three different
functional methods merely by using three implementations.

Do not turn a strategy observed in a few successful executions into a universal
necessary condition without supporting evidence. Historical outcomes label only
the actions actually executed. Narrow unsupported claims before preparation;
do not claim that a geometric proxy proves physical task completion.
```

在04指南现有fixture步骤中替换为：

```markdown
Use the existing fixture format to verify the applicable functional properties:
same-case better/worse legal outputs, each necessary gate, valid rejection and
missing evidence. For coordinate metrics, use independent vector expectations
and the published numerical helpers; never generate expected answers through
the critic being tested. Reject degenerate directions before angle scoring.
If confidence is merely candidate-reported, changing only that value must not
improve the functional score; calibration needs independent evidence.

rotate_vector_xyzw(q, v) in critic_math applies an active XYZW rotation to a
3-vector and normalizes a finite nonzero quaternion. Respect each public API's
own quaternion order and frame before calling it. These checks establish the
declared mathematics and local functionality, not complete physical success.
```

保留原 `self_test`、当前字节校验、reference可用性、gate覆盖和冻结规则。修改公共数学支持和提示后，重新训练/实验时生成新的问题与critic；不修写旧归档中的critic来冒充旧实验已通过。

## 5. A3、A4、A5的配套改动

### 5.1 A3遵守语义，不为匹配分数改坐标含义

在 `prompts/inner_propose.md` 工作流第1–2步后加入：

```markdown
For quality optimization, use genuinely different supported decision methods;
algebraic rewrites of one formula are not distinct functional strategies. For an
exact computation, preserve its specified semantics and describe any numerical
or coverage differences honestly.

Formal feedback does not authorize changing a public frame, quaternion order,
axis meaning or the frozen functional contract. If a score appears inconsistent,
keep the correct public semantics and record the exact conflict and evidence in
the existing card limitations. Do not transpose a rotation or reinterpret an axis
solely to fit a score. Do not reconstruct the private scorer or run a local proxy.
```

同步修改 `views.py::task_packet()` 中A3的stop_condition，去掉含糊的自动科学冲突处理暗示，不把这段仅改在一个提示文件里。

不增加自动“scientific_conflict”状态，不自动回A12，不解冻critic。当前失败路径只会按原规则记录交付失败、继续/结束内轮；全部问题无有效Top1仍可能使外轮失败。不能在提示或文档里宣称已有“报告后自动修复并继续”的能力。

如果公开合同仍可实现，提交遵守语义的合法候选并在现有card写局限；合同确实自相矛盾而无法交付时，如实结束并接受原失败语义。发现冻结critic问题后的修订属于新的外轮/实验版本。此次优先通过A12独立fixture预防，不扩展异常状态机。

### 5.2 A4在原候选预算中增加可辨认的比较

在 `prompts/program_compose.md` 工作流第1步后加入：

```markdown
When the value of a new or existing generated tool is unresolved, use existing
candidate slots for a focused comparison when useful: keep the main action chain
comparable while replacing or disabling that tool. If repeated fresh failures
challenge the main strategy assumption, include a supported alternative to that
assumption instead of varying only local parameters. Do not add candidates merely
to fill slots, require a baseline for every task, or build an ablation matrix.
```

在原状态处理约束处补充：

```markdown
Keep current measurements, predictions and historical best values distinct.
Historical maximum progress cannot establish the current state. An API failure
may still have changed the scene; use an available fresh public observation to
decide recovery instead of assuming either full completion or zero movement.
```

组合输入实现后补充：`input_delivery='explicit'` 的工具必须通过 `scope.call(alias, inputs=...)` 提供冻结input_schema规定的真实公开值。默认 `scope.call(alias)` 不会自动访问历史上下文，不能假装会。

保持 `tool_requirements.json` 只有 `{"aliases":[...]}`；不新增ablation文件、工具使用奖励或强制工具调用。A4自测仍只做导入/格式/合同检查，不跑run_task、seed或自建模拟环境。

### 5.3 A5仅改现有notes的内容

在 `prompts/pool_maintain.md` 第3步后加入：

```markdown
Use existing notes to preserve relevant contradictions between local evaluation
and actual use: observed consumer corrections/overrides, repeated rejection,
missing inputs, and the exact evaluation coverage. Separate observations from
hypotheses and retain the cited version and evidence scope. Do not treat call
count or local READY as task benefit, or infer causation from unmatched programs.
```

不新增报告字段或自动入池/退池门槛。`maintenance_evidence`已有card和源码入口；让已有Pool notes随下一A12阶段包可见。未调用仍是未测试，unknown仍不是功能失败。

## 6. 实施顺序与验收

### 6.1 按五组依赖实施，完成后才开展模型实验

| 顺序 | 实施内容 | 通过条件 |
|---|---|---|
| 1 | 源码对应关系、分程序事实、fresh/reused、SUMMARY_REVISION | 实际装配A12/A4包和Reader读取正确；抽样不变 |
| 2 | 数学原语、authoring参考、critic独立fixture回归 | 错误transpose、自报加分、退化方向的通用反例能被现有self_test抓住 |
| 3 | context_bindings格式、顺序索引、prepare/冻结/恢复 | 正向组合成功，未来/跨执行/失效来源拒绝，旧单capture路径保留 |
| 4 | input_delivery全链、候选来源片段、阶段提示同步 | A3→A4→Pool元数据不丢，线上显式输入正确，误用默认调用明确失败 |
| 5 | A12/A3/A4/A5指南最终对齐和完整CPU回归 | 真实装配使用的提示与参考一致，没有新阶段、新输出报告或控制门槛 |

指南按最终接口一次收敛，同义旧句直接替换，不能在末尾持续追加相互冲突的新要求。组合输入代码未完成前，不发布宣称支持它的正式实验配置。

### 6.2 定向验收用例

扩展现有测试文件，必要时只新增一个 `test_context_bindings.py` 集中组合输入用例。下面是必须验证的行为，不要求照搬为重复的实现镜像测试。

| 编号 | 场景 | 预期 | 主要测试文件 |
|---|---|---|---|
| E01 | A、B都在样本，incumbent A没调用工具、B实际调用2次 | 首屏A0/B2；B源码准确；未选C不可读；A不入样本的另例显示未覆盖而非0 | test_execution_packages.py |
| E02 | 原source=A、当前view=B，复用同execution | 物理统计及源码属于A，正式cohort仍属于B，两个身份可见 | test_record_audit.py |
| E03 | 同调用跨fragment重复、嵌套工具、多trace同source | invocation只计一次，各嵌套调用保留，一套source group | test_three_level_records.py |
| E04 | 改样本源码或来源SHA | Builder/Reader明确失败，不退回incumbent | test_execution_packages.py |
| E05 | fresh、reused、不在当前cohort的旧样本并存 | 三类不混淆；正式成绩分母不缩水；物理统计去重 | test_record_audit.py |
| E06 | 崩溃前执行完成但wave未提交，随后恢复 | 原seen/fresh登记语义保持，不按“缓存存在”改判reused | 原执行缓存/恢复测试 |
| E07 | 仅升级SUMMARY_REVISION | 新发行packet_id更新且所选execution/T编号不变；旧包及已发行阶段恢复输入不改 | test_three_level_records.py |
| E08 | A12/A4/A5读取同snapshot的通用包 | record_binding内容一致；stage源码/提示不混进rebuffer | test_execution_packages.py |
| E09 | 前轮说明称没调用，本轮有明确调用 | 前轮仍标Agent判断，本轮显示正确事实；不覆盖accepted seal | test_stage_overview.py |
| E10 | 空waves、空sample、无generated调用 | 正常给空/0事实，不索引[-1]、不伪造pass | test_record_audit.py |
| C01 | 不声明bindings的旧目标 | 原input/context形状、采样、错误和线上preparer语义保持 | test_a12_demand_protocol.py |
| C02 | 同execution两个公开历史读值加anchor | 取准确最近匹配，dtype/shape/tuple无损，preparer一次执行 | test_context_bindings.py |
| C03 | 同seed另一execution有匹配，或匹配发生在anchor后 | 不可用，不能串接或泄漏未来 | test_context_bindings.py |
| C04 | 最近匹配值过旧/失效，但更早值存在 | too_old/invalidated，不向更旧值回退 | test_context_bindings.py |
| C05 | 中间或anchor是失效动作，动作returned/raised/interrupted | 全部按声明失效；重叠未完成动作不能误认为安全 | test_context_bindings.py |
| C06 | initial_observation或旧无序数据 | 仅有Host证明的reset可派生0；旧无序组合不可用，单capture不变 | test_context_bindings.py |
| C07 | required缺失、optional缺失、有效困难case | 前两者按规则处理；有效难例不因质量差被丢弃 | test_context_bindings.py |
| C08 | 非法名字/类型/额外字段；合法操作本批没有capture | 前者结构错，后者missing；精确错误位置，无静默更正 | test_public_authoring.py |
| C09 | 原trace/index/bound payload改变，或冻结后改声明 | SHA/身份失败，不能借旧progress或自动解冻继续 | test_a12_demand_protocol.py |
| C10 | 同字节中断恢复 | case_id、binding_manifest、输入与一次跑完一致 | test_context_bindings.py |
| C11 | 组合case被classifier/critic/候选读取 | 公共值正确；私有参考仅anchor；内部传输manifest不进入候选 | test_reference_boundaries.py |
| C12 | 组合工具进入A3、候选A4、Pool和下一A12 | explicit模式一直可见；原tool版本身份包含contract | test_interface_review.py |
| C13 | 组合工具线上缺省/显式inputs调用 | 缺省明确失败；显式按原schema运行；旧工具缺省正常 | test_runtime_ownership.py |
| C14 | 候选试图重放另一个binding的public API | 不新增权限；从既定inputs计算允许 | test_data_boundaries.py |
| C15 | 候选来源包括anchor和其他绑定capture | 现有candidate_associations正确指向所有在包片段；包外保持outside_sample | test_reader_tool_feedback.py |
| C16 | 大数组多角色绑定，多anchor准备 | 不反复全trace解码、不内联大附件，原对象复用有效 | test_context_bindings.py |
| M01 | identity、正负90°各轴、混合旋转、q/-q、尺度极端值 | 与独立向量期望一致；输入不变；非法值错误；零vector可旋转 | test_public_authoring.py |
| M02 | 通用正确critic与transpose错误critic | 同一独立fixture经真实native self_test，前者过后者不过 | test_a12_critic_self_test.py |
| M03 | schema合法的退化方向 | 正确critic明确失败；错误默认角度抬分被fixture抓住 | test_a12_critic_self_test.py |
| M04 | 功能输出相同，仅自报confidence变化 | 两个example验证同分；错误自报加分被抓住，不改变pair协议 | test_a12_critic_self_test.py |
| P01 | 零问题、非零问题、冻结后删问题 | 原合法分支保持；不能用零问题绕过已冻结交付 | test_problem_evolution.py |
| P02 | A3提交失败、无Top1、正式critic运行错误 | 原失败规则保持；不出现未经实现的自动回A12 | test_offline_scoring.py |
| P03 | 实际stage装配、guide读取、helper及字段投影 | 四指南按原节奏，input_delivery与新说明可见，权限不扩大 | test_stage_overview.py / test_interface_review.py |

E08保留的是通用 `rebuffer/` 子集相同，不再错误要求角色特有的所有material相同。A12/A4任意历史源码访问仍拒绝，新增sample授权需单独正向测试，不能直接放开旧权限测试。

### 6.3 最少一条真实CPU链路，不能只测手工字典

使用项目现有CPU假传输/小型公开记录fixture，跑通：

```text
可信monitor与sealed source
→ 原context index + 新merged order index
→ prepare_cases
→ frozen prepared case和独立critic self_test
→ A3工具输入
→ 冻结contract/registry
→ 显式Scope.call
→ stage packet/Reader读取及来源片段
```

这里“真实CPU链路”是使用实际生产函数和原封装，不是物理机器人试验。不要为此让A4模型执行mock run_task；测试代码在仓库CPU测试层运行。

修改后从My_Project运行：

```bash
python -B -m unittest discover -s scripts/ours/tests -p 'test_execution_packages.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_three_level_records.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_record_audit.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_context_bindings.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_a12_demand_protocol.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_public_authoring.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_a12_critic_self_test.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_stage_overview.py'
python -B -m unittest discover -s scripts/ours/tests -p 'test_interface_review.py'
python -B -m unittest discover -s scripts/ours/tests
```

若组合输入用例并入已有文件，就不保留一个空的新测试文件，并相应更新定向命令。对依赖缺失如实记录环境阻塞，不能写成通过。完整CPU回归通过后，无新变化或未解决风险不反复重复运行。

### 6.4 模型和物理实验验收

后续按原模型、种子分区、外内轮上限、候选上限与时间限制运行门/杯两个低成功任务；抽屉用于确认合理零问题能力未被破坏。测试中不增加额外A12探测、不增物理seed、不放宽任务成功标准。

结果评估同时看：

- A12有无再次将已调用说成未调用、缓存说成独立重试；
- 是否能在原产物明确消费者决策、能力缺口、输入及评价；
- 多输入是否实际解除原来的准备限制，而不是仅新增一个从未使用的字段；
- A3有没有实质方法差别、是否保持公开语义，局部评价是否与真实使用相符；
- A4是否真的消费工具输出，或者持续在外面纠正它；
- development、validation和独立heldout成功率，以及总token和阶段分布。

低成功任务出现更多有根据的问题是过程信号，不是最终成功标准。不要为了A3进入率达标而强迫非零；也不能只报“工具调用更多”而不看任务结果。

总token可能随有价值的A3增加而变化，本方案不保证精确维持1.146亿；保持原资源上限，优先用准确材料、少量集中问题、现有候选中的有效比较减少重复推理，不另设响应截断或工具次数硬限制。

已经用于事后诊断的heldout摘录不直接注入Agent训练/开发包；若据此调整方法，下一次确认泛化需要独立评价边界。不要把同一已分析heldout反复调优后的成绩描述为完全未见验证。

## 7. 提交要求

完成代码、对应提示、机械reference和CPU测试后，交付：修改文件清单、关键行为变化、实际运行的测试命令与结果、尚未进行的模型/物理验证。不要用旧版测试数量证明新版通过。

不改旧实验归档、旧冻结工件和历史成绩；不要自动执行模型/GPU实验或推送仓库。本轮任务是落实这份代码修改规范，真实实验按第6节在代码验收后另行执行。

原分析证据固定于 [12/09实验归档](https://github.com/yutonglilili/benchmark_new/tree/e9e7dc3214e84009b440dd3c5a99658860ab4a1f/My_Project/Ours_Three_Task_Experiment_20261209)。本文是待实施规范，不是声称优化已经完成或成功率已经提高。
