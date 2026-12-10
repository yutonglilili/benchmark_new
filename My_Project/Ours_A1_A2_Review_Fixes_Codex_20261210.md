# Ours A1/A2 拆分版审查问题修复指令

> 历史实施方案：READY、A2 校准和交付语义已由 Ours_READY_A2_Cleanup_Codex_Plan_20261210.md 取代；当前架构见 OURS_IMPLEMENTATION_PLAN_new.md。

> 交付对象：负责修改本仓库的 Codex。
> 审查基线：`yutonglilili/benchmark_new`，提交 `6ddcca46a24e747d6e32ca36a94a142411b79cca`，对照提交 `d72b6d1dc316a2eef6bd145b2683f8c21422c37b`。
> 日期：2026-12-10。
> 本文是增量实施指令。保留已经落地的 A1→每问题独立 A2→A3 架构，修复下面列出的系统缺陷。正文中的路径均相对于仓库 `My_Project/`；不要修改实验归档中的 `method/source/` 副本。

## 0. 执行范围与不变量

先核对当前工作树相对上述基线的变化。如果某项已经修复，按本文验收用例验证后保留，不重复实现；其他问题继续修改。不得仅因提交号变化而跳过验收，也不得把旧归档源代码当成活动运行代码。

本轮完成以下八项：

| 编号 | 问题 | 主要文件/函数 | 优先级 |
|---|---|---|---|
| F1 | A1 anchor 进入 A2 时丢失方向效果，或重复发布同一 scope | `policies/ours/tool_pool/rebuffer.py::get_packet` | 首先修复 |
| F2 | 合法 current_method 校准样例被错误拒绝 | `self_test.py::run_critic_self_test`、`validation.py::fixture_preflight` | 首先修复 |
| F3 | 校准短表提前显示 passed，延后检查定位混乱 | `self_test.py::run_critic_self_test`、`test_report.py::TestReport` | 与 F2 一起修 |
| F4 | A1 首屏没有完整紧凑工具目录 | `views.py::task_packet/render_brief` | 首先修复 |
| F5 | 最终交付后 prepare 仍能改变草稿 head | `preparation.py::prepare`、`agent.py::Stages.run`、`stage_tools.py::StageTools` | 本轮修复 |
| F6 | A2 blocked 交付参考混合枚举与实例，并写死方向 | `delivery.py::a2_submission_reference`、`views.py::stage_overview`、`authoring.py::reference` | 本轮修复 |
| F7 | A2 首屏参考能力目录遗漏 selectors | `views.py::task_packet` | 本轮修复 |
| F8 | 错误短反馈不按错误类别指向正确指南 | `stage_tools.py::StageTools.error_response/execute`、必要的错误生产点 | 本轮修复 |

必须保留：

1. A1 每外轮提出 0–3 个问题；零问题仍是合法结果。A1 只定义功能、语义 I/O、方向、消费者和证据，不承担 critic 或正式 case 准备。
2. 每个问题独立 A2；问题身份、来源范围、准备版本、收据和会话相互隔离。A2 在正式提交之前可以回修 target/preparer/critic/fixtures。
3. A3 使用被接受的固定评价版本，不能在内轮中改 critic。真实满足 READY 的候选可以第一内轮结束；不增加最低内轮数，不强制跑满三轮。
4. 不新增 Agent、科学审批、自动修复循环、报告交付、统一分数门槛或响应次数限制。
5. 不提供私有任务成功阈值或隐藏任务评分实现。不把整体任务成功与单个工具的功能完成混为一谈。
6. 工作包仍只承载授权执行记录。阶段提示、指南、交付格式继续放在阶段输入中，不写入可跨阶段复用的 rebuffer 材料包。
7. 不改变原始 trace 选择策略、36 条方向包上限、合法 case 分母、数据权限、codec、坐标约定、工具池准入、程序选优以及 validation/held-out 规则。
8. 不通过删除难 case、把合法功能坏例改成非法输入、降低 READY 条件或删除 current_method 样例来让测试通过。

审查结论的边界：F1/F2/F4 及交付参考问题已经用当前生产函数做过最小复现；这些是工程缺陷。当前提交的验收归档是 CPU 验收，没有证明拆分后的模型目标质量、内循环价值或真实成功率已经提高。本文不把“修复这些缺陷”表述为“保证成功率上升”。

## 1. F1：统一 anchor trace 发布，保留真实方向效果

### 1.1 根因与修改位置

文件：`policies/ours/tool_pool/rebuffer.py`。

函数：`get_packet()`，基线约 386–409 行。

当前先通过 `trace_body(..., q, ...)` 得到正确方向投影，却又根据 `eid in original_ids` 决定效果是否保留：

- 命中原方向样本：把 `background['fragments']` 整批追加到方向片段，重复同一 scope；重新编号后 Reader 不能识别这些副本。
- 未命中原方向样本：使用 background 后，把 trace、fragment、fact 的 effects 全清空，误删真实属于当前 Q 的效果。

`original_ids` 只能说明原方向随机样本是否选中了这条执行，不能决定这条执行包含哪些科学事实。

### 1.2 直接替换 anchor 分支

保留以下现有行为：

- `select/history` 的采样与随机状态不变。
- anchor 执行优先，执行 ID 去重，再用原 Q 样本补足上限。
- 非 anchor trace 保持现有方向投影。
- `trace_body`、`complete_calls`、`record_statistics`、`bind_assets` 和后续 manifest 发布继续复用。

anchor 分支改为以下逻辑。伪代码中的变量映射到当前函数，不新增另一套材料系统：

```python
direction_body, direction_fact = trace_body(
    row, native, None, q, files, shared / "objects"
)

if eid not in anchor_ids:
    body, fact = direction_body, direction_fact
else:
    background, _ = trace_body(
        row, native, None, None, files, shared / "objects"
    )
    allowed_effect_ids = {
        effect["effect_id"] for effect in direction_fact["effects"]
    }

    # 使用一份完整的公共背景结构；只过滤其已经编码好的效果记录。
    background["effects"] = [
        effect for effect in background["effects"]
        if effect["effect_id"] in allowed_effect_ids
    ]
    for fragment in background["fragments"]:
        fragment["effects"] = [
            effect for effect in fragment["effects"]
            if effect["effect_id"] in allowed_effect_ids
        ]

    body = background
    selected_calls = {
        call["invocation_id"] for call in complete_calls(body)
    }
    fact = dict(
        row,
        calls=[call for call in row["calls"]
               if call["invocation_id"] in selected_calls],
        effects=direction_fact["effects"],
    )

body["selection_provenance"] = {
    "q_selected": eid in original_ids,
    "evidence_anchor": eid in anchor_ids,
}
```

删除旧分支的整批 `extend`、anchor 专用重复编号以及用两份结构重新拼接 timeline 的代码。canonical background 自己的 fragment ID、timeline、context_order、source_binding、附件和消费者关系已经配套，直接保留。

关键约束：

- **不能把 `direction_fact['effects']` 的原始对象直接塞回 `body`。**`body` 的大测量值已经 externalize；直接塞原始事实会把大数值重新内联到第二层，并破坏资产索引。body/fragment 只过滤已有编码对象；统计 fact 继续使用原始事实。
- effect_id、goal、condition、checker、status、measurements 的语义和内容不重写。
- 不按“同一个工具 version”合并片段。同一工具在两个不同 scope 使用，应保留两个 scope。
- 不全局去重公共动作：同一动作确实被两个不同消费者使用时，两个关联都要保留。
- anchor 只有其他 Q 的效果时，公共背景保留，当前 Q effects 为空；不能把其他方向效果纳入当前方向统计。
- 不扩大参考数据读取权限；补齐的是已经授权的公共背景和当前 Q 效果。

### 1.3 索引、统计和来源映射

在最终 `body` 确定后，继续由原有代码生成 tool/invocation/capture/effect/condition 索引。不要从旧方向片段索引追加数据，也不要在 Reader 中加第二套“猜测去重”。

`record_statistics()` 的输入 facts 要使用上面的方向 effects，保证一个真实 effect 在该 trace 的统计事实中只计一次。保留 `complete_calls` 现有调用去重规则；不要把“相同公共调用可以出现在不同合法消费者片段”误当成重复执行。

同时验证 `services.py::problem_packet()` 的 A1→A2 evidence_mapping：映射继续根据 execution/invocation/capture 等真实身份解析，不能假设全局 `F01` 永远等于方向 `F01`。本轮原则上不改该映射算法；只有回归发现它依赖旧重复编号时才修正该依赖。

### 1.4 缓存版本

把 `rebuffer.py` 的 `VIEW_REVISION` 从 `ours-rebuffer-anchor-view-v2` 更新为新的唯一版本，例如 `ours-rebuffer-anchor-view-v3`。继续使用既有 key/hash 缓存机制，不加第二套缓存键。

- 修复后的新材料不能命中旧错误 anchor 包。
- 同一修复版输入再次请求仍应命中同一缓存。
- 不改写历史冻结包、不删除历史对象、不让旧 stage 静默换用新包。
- `bind_assets()` 继续裁掉过滤后不可达的资产；不要为整理索引解码大附件。

### 1.5 F1 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| M01 | 40 条执行，实际全局和 Q 采样各 36 条，选一个全局命中但 Q 未命中的合法 anchor | A2 保留该 anchor 的真实 Q effect；条数不超上限；不 mock 掉这条关键采样路径 |
| M02 | 同一执行既是原 Q 样本又是 anchor | 执行只一份；查询该工具时同一 scope 不再出现两份 |
| M03 | anchor 同时含多个 Q 的效果 | body、fragment、manifest 与统计只含当前 Q 效果 |
| M04 | anchor 完全不含当前 Q 效果 | 公共背景可读，当前 Q effect 为空；不伪造 pass/fail/unknown |
| M05 | 同一 version 在两个不同 scope 被调用 | 两个 scope 均保留；不按 version 或相同输入输出误合并 |
| M06 | 公共动作被两个真实消费者引用，另有独立无 scope 调用 | 真实多消费者关联及独立调用均保留 |
| M07 | effect 中有大数组/大测量值与小标量 | 大值仍由 L3 asset 引用；小值精确保留；哈希、codec 与来源一致 |
| M08 | 通过真实 Reader 的 trace、tool、invocation、effect 查询及批量查询读取 | 返回内容、匹配片段数、索引与最终 body 一致，不只是 JSON 文件看起来正确 |
| M09 | A1 原始 trace/fragment 引用映射到 A2 | 映射能直达原调用/观察/当前 Q 效果；消费者、时序和附件无丢失 |
| M10 | 旧缓存已存在，再用修复版发布；随后重复发布 | 不复用旧错误包；修复版重复请求稳定复用；历史字节不改 |
| M11 | 非 anchor 方向包和普通全局包 | 原采样及合法可见范围不变 |

## 2. F2：current_method 按声明校验，功能正反例继续严格检查

### 2.1 修改文件与正确语义

主修改：`policies/ours/tool_pool/self_test.py::run_critic_self_test()`，基线约 406–435 行。

对照：`validation.py::fixture_preflight()`，基线约 522–538 行；`authoring.py` 的 fixture 帮助说明。

保留 preflight 当前语义：

| 标签 | READY 要求 | 其他预期项 |
|---|---|---|
| 无校准标签 | 按原 fixture 契约 | 原样检查 |
| 只有 current_method | 可以不声明 expected.ready；声明则检查 | score_min/max、measurements 等所有已声明项必须检查 |
| functional_failure | 必须独立声明 expected.ready=false，实际结果必须 false | 原样检查，并参加功能对严格排序 |
| functional_success | 必须独立声明 expected.ready=true，实际结果必须 true | 原样检查，并参加功能对严格排序 |
| current_method 与一个 functional_* 同时存在 | 遵守对应 functional_* 的严格规则 | current_method 标签不豁免任何检查 |

仍禁止同一个 fixture 同时标为 functional_failure 和 functional_success，仍要求功能样例是正常合法输出。

这里的“current_method 可不声明 READY”只撤销标签造成的额外要求，不覆盖其他既有角色约束。例如原 `role=boundary` 要求声明 READY 时仍必须声明；不能借 current_method 标签豁免 boundary、pair 或 fixture 原有规则。

### 2.2 具体改法

把“只要 tags 非空就强制比较 READY”改为区分 `is_functional`：

```python
roles = set(fixture.get("calibration_roles", []))
is_functional = bool(
    roles & {"functional_failure", "functional_success"}
)

if is_functional:
    # preflight 已验证它是独立、合法的布尔预期。
    if result.get("ready") is not fixture["expected"]["ready"]:
        raise functional_ready_mismatch_for_this_fixture(...)

    # 保留原来先检查功能排序、再核验分数界限的次序。
    immediate_fixture = dict(
        fixture,
        expected={k: v for k, v in fixture["expected"].items()
                  if k not in ("score_min", "score_max")},
    )
    check_fixture(immediate_fixture, result)
else:
    # 包括 current_method-only；不能删除它仅有的 score 预期。
    check_fixture(fixture, result)
```

上面的异常名字是伪代码说明，实际继续使用现有 `FixtureError`，设置既有 `functional_ready_mismatch` 和 `error_domain='critic'`，不增加一套异常体系。

**不能只加 `if 'ready' in expected` 就结束。**当前基线还会对所有带标签的样例删掉 score_min/score_max；current_method 若只有分数预期，会因此变成空 expected，再次被误拒。只对 functional_* 样例延后分数界限检查，current_method-only 当场完整校验。

保留 pair 的原严格顺序检查 `min(better_scores) > max(worse_scores)`。排序完成后，对 functional_* 样例执行原始完整 `check_fixture(fixture, result)`，确保分数界限等最终全部得到检查。current_method-only 不需要在末尾重复跑一遍同样的断言。

保留 metrics、output legality、gate probes、case plan、完整性与正式评分的现有检查。此次修改不重新运行 critic，不重复调用模型，不改 READY 聚合。

### 2.3 F2 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| C01 | current_method 只有合法 score_min/max，无 expected.ready | preflight 与实际 self_test 都通过 |
| C02 | 上一用例的实际分数越界 | 失败，不能因标签修复而跳过分数断言 |
| C03 | current_method 显式 expected.ready=false/true | 正确值通过，错误值失败 |
| C04 | current_method 只有合法 measurement 预期 | 不强制添加 READY，measurement 错误仍失败 |
| C05 | 正常合法功能坏例实际 READY=true | 仍报 functional_ready_mismatch |
| C06 | 正常合法功能好例实际 READY=false | 仍报 functional_ready_mismatch |
| C07 | 正反 READY 正确，但分数同分或反序 | 仍报 functional_ordering_mismatch |
| C08 | 排序正确，但功能样例 score bounds 不满足 | 最终完整断言失败，不得漏检 |
| C09 | current_method 与 functional_failure/success 混合标签 | 对应功能规则全部生效 |
| C10 | 非 tagged fixture、非法输出、拒绝分支与普通 better/worse 对 | 原通过/失败行为保持 |

测试必须经过当前生产 preflight 与 `run_critic_self_test`，不能只测新条件表达式。若为本地复现替换了隔离运输，明确标注；至少再用项目实际支持的隔离运行环境验证一次关键正反例。

## 3. F3：校准短表必须反映全部检查，并准确定位失败项

### 3.1 修复目标

文件：`self_test.py::run_critic_self_test()`；使用原 `test_report.py::TestReport` 的输出能力。

当前在 READY 一致时立即记 `result='passed'`，但 pair 排序和完整分数断言在后面执行。因此“自测失败，两个功能样例都 passed”可以同时出现。延后检查又沿用最后一个 event 的 `report.active`，导致错误的 fixture_line、fixture_id、行号不一致。

### 3.2 修改逻辑

1. 为每个有校准标签的 fixture 在现有 `calibration` 表中保留一条记录，继续记录实际 score、ready、expected_ready 和原 pair_id/fixture_id。不要新增独立报告文件。
2. functional_* 在单例通过但 pair/最终分数尚未检查时，不能标成 passed。使用明确的 `incomplete`；只在它参与的所有必要断言完成后变成 passed。
3. current_method-only 在其完整 `check_fixture` 与原 gate probes 通过、且相关既有 pair 约束通过后，才标 passed。没有 pair 时不新增 pair 要求。
4. READY 错误、measurement/score 断言错误、gate 错误和排序错误，都要更新相关校准行。pair 失败标记该 pair 的受影响行失败，附同一个 reason_code，不改实际 score/ready。
5. 未执行 fixture 标 `not_run`；已经执行但后续必要校验未完成的行保留 incomplete。不能把“未完成校准”表述成候选工具功能失败，也不能表述为 passed。
6. summary 的最终 passed 仍由原整体执行状态和错误记录决定，不从校准短表反推、不改变正式评价。
7. 不为更新显示重新执行任何 fixture、critic 或 preparer；只修正现有结果的投影和状态。

实现时在当前函数内保留两个完成集合即可：`fixture_assertions_done` 和 `pair_ordering_done`。前者只在该 fixture 的完整断言及原 gate probes 通过后登记，后者只在原 pair 严格排序通过后登记。最后从这些已有执行事实确定校准行结果；不执行第二套检查。tagged fixture 开始执行就建立 incomplete 行，获得 assessment 后马上保存真实数值；中断/timeout 保留 incomplete，未开始才是 not_run。不得把取消当作工具的科学失败。

是否参与 pair，以 `fixture_preflight` 返回的真实 `pairs` 成员关系为准，不能仅凭是否存在 pair_id 字段决定。合法的独立 boundary/example 不因带 functional_* 或 current_method 标签而被强制配对；未参加 pair 的样例不等待不存在的排序步骤。

### 3.3 错误位置

每次进入 pair 排序或最终延后断言前，显式设置该检查对应的 `report.active`，不要保留最后一个 event 的 active。

- 单 fixture 的错误定位到该 fixture 原始 ID、JSONL 行号和真实字段指针。
- pair 错误选取一个确定的原始成员作为主定位，例如源文件顺序的第一个成员，并在详细错误中列出 pair_id、better/worse 成员和实际分数。
- `fixture_line`、`fixture_id`、`line`、`file` 必须来自同一真实对象；保留当前 fixture_line 的既有含义，不在本轮悄悄改成另一种类型。
- 如需局部 helper，只在该自测函数附近共用“设置 fixture active/更新校准行”逻辑。不要增加新的检查调度器或重写 TestReport。
- fixture 的 `completed` 只表示实际调用完成；校准是否通过由校准结果表达。不得为了美化表格篡改执行记录。

`TestReport.add()` 已支持 expected/actual 和定位字段。pair 的 expected 写严格关系，actual 放该 pair 的成员 fixture_id、源行号和原始 score；不必为此扩展一套报告 schema。切换 active 时替换完整定位字典，不在最后一个 event 的字典上补部分键。延后检查不能再追加一条包含相同 score/ready 的 completed 记录，以免统计重复。若原 `check_fixture()` 的 ValueError 缺少字段定位，只把相应分数/measurement 失败改为现有 FixtureError 并补真实字段指针；不改比较表达式、容差或有限数检查。

### 3.4 F3 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| R01 | 功能对 READY 正确但分数同分，最后执行项是 event | 整体失败；失败 pair 的所有 tagged 成员均为 failed；错误不指向最后 event |
| R02 | 功能对排序正确，但某一分数界限/measurement 错误 | 对应行 failed，真实 score/ready 保留，定位精确 |
| R03 | 前一个无关 fixture 出错，后续功能对未完整验证 | 未运行项 not_run；已运行但未完成校准项 incomplete；无虚假 passed |
| R04 | 多个 pair，其中一个失败 | 未失败且已完整验证的 pair 保留正确结果；不能全部一律改失败或通过 |
| R05 | current_method-only 完整预期通过/失败 | 短表与其真实断言结果一致 |
| R06 | 全部通过 | 校准行均得到最终结果；短摘要、完整详情和整体 passed 一致；无新增调用 |
| R07 | tagged fixture 执行中 timeout/interrupted | 当前行 incomplete，后续未运行项 not_run；整体不通过，不能生成 passing receipt |
| R08 | 不属于 pair 的合法 tagged boundary/example | 只遵守自身既有角色和功能断言；不强制新建 pair，不永久停在 incomplete |

## 4. F4：恢复 A1 首屏的完整紧凑工具目录

### 4.1 修改位置和字段

文件：`policies/ours/tool_pool/views.py`。

- `task_packet()`：基线约 455–471 行的工具目录构造。
- `render_brief()`：基线约 639 行的 A1 selected。

在 A1 的初始 selected 中加入 `tools`。把目前仅 A2 使用的紧凑 interface 投影扩展到 A1/A2 共用，不把 A3/A4 的完整接口需求一并缩短。

紧凑目录必须完整覆盖当前阶段授权 registry 的合法条目，保留：

- alias、精确 version、signature、purpose；
- locked、side_effect、必要依赖标识；
- 现有紧凑接口中的 input_delivery、frame/units/quaternion/reference_point/coordinate_ref 等必要字段；
- 可直接读取完整合同的 `contract_query`。

目录完整不等于完整合同内联。input_schema/output_schema、大说明、源码和大型数据保持按需读取。不能靠截断工具条目数量节省 token，也不能按 alias 名称误去掉不同合法版本。

`facts.tools`、Reader 的 tools section 与首屏应使用同一个目录事实；不要维护三份独立表。A1 初始仍不注入完整大源码，不增加私有 reference 或 case 权限。

### 4.2 A1 提示小改，不重写阶段职责

在 `prompts/problem_discovery.md` 的 Workflow 第 1 步补入以下英文指引，与现有句子整合，避免重复段落：

```text
Use the injected compact tool catalog to distinguish available capabilities,
integration defects and useful tool revisions. The catalog covers the authorized
registry; detailed contracts and implementations are available through its exact
queries. Read only the details needed for the suspected gap. An existing tool name
does not prove that its function is sufficient, and an uninspected detail is not
evidence that the capability is missing.
```

不新增“必须逐个读取全部合同”的要求，不新增 A1 自测，不要求 Agent 交付目录分析报告。

### 4.3 F4 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| T01 | 非空 registry，多个 alias/version、公共基础工具与已有生成工具 | A1 首屏每个合法目录条目出现一次，身份和查询正确 |
| T02 | 大合同包含大 schema、长描述或源码 | 首屏只展示紧凑目录，不整份展开 |
| T03 | Reader tools section 与初始 brief 对照 | 同一目录事实；详情查询能定位准确合同 |
| T04 | 空 Pool/只有基础工具；A2/A3/A4 发行 | 正常装配；不删基础能力，不改变其他角色需要的接口信息 |
| T05 | 权限与调用数 | A1 仍仅有原公共阅读权限；查看目录不需要额外模型往返 |

## 5. F5：关闭最终交付后的 prepare 写入口

### 5.1 边界

主修改：`preparation.py::prepare()`、`robolab/benchmark/stage_tools.py::StageTools.execute()`；复用 `agent.py::Stages.run/seal_submission` 与 `search.py::accepted_submission` 已有的可信交付记录语义。

这是生命周期保护缺口。正常控制器已经停止 writer，已接受的 A3 也绑定原 preparation_version；不要把本次缺口夸大成正常 A3 已自动换用错误版本。修复不得破坏现有固定版本恢复。

最终交付的可信依据来自 Host stage 目录里的 terminal/delivery/acceptance/rejection 记录，不来自 Agent 写的 submit.json、notes、输出日志或布尔声明。

### 5.2 必须实现的规则

在 `prepare.lock` 内、读取并发布新 request/版本之前检查阶段是否已经关闭。守卫必须放进 `prepare()` 本身，不能只放在 Native 工具外层，因为直接调用与缓存命中也必须受限。

| 状态 | prepare 是否允许 | 说明 |
|---|---|---|
| 活跃 A2；尚无准备结果 | 允许 | 正常准备 |
| 活跃 A2；已有准备或已有通过的 self_test 收据 | 允许 | 正式交付前仍可改 target/preparer 并重测 |
| 活跃 A2；prepare/self_test 失败 | 允许 | 不能把可修复错误变成永久冻结 |
| 仅有 interrupted 或不 eligible 的历史 seal | 不能仅凭它冻结 | 继续遵循现有续接/暂停协议，不新授予恢复权限 |
| 可信 eligible 最终交付已形成，正式接受尚未完成 | 禁止 | 包括 epoch 只发布了一部分的恢复窗口 |
| 已接受 prepared | 禁止 | 读取固定已接受版本 |
| 已接受 blocked | 禁止 | 没有冻结评价合同，但这个 A2 阶段已结束 |
| 已被原控制器最终拒绝 | 禁止重开本阶段工具 | 不在本轮新增 final rejection 后的模型返工机制 |

“有 prepared.json”“有 passing receipt”“有任意 delivery.json”均不能单独作为最终冻结依据。

### 5.3 实施细节

在 `agent.py` 抽取一个小的 Host 只读判定 helper，例如 `final_stage_delivery(stage_directory, *, accepted_only=False)`。`search.py::accepted_submission()` 保留原公开接口，复用 helper 的 accepted-only 分支，避免复制两套 eligibility 判断。helper 读取当前 stage 与其既有 attempts，按原 job 身份匹配 terminal 和 delivery：

- terminal 与 delivery 的 job 相同；
- writer_stopped=true；
- interrupted 明确为 false；缺少必要可信字段不能自动当成合格终态；
- delivery_eligible=true；
- delivery 对应当前 stage 的原 sealed_submission，而不是任意外部路径；
- acceptance 若存在，必须能解析到唯一原交付；完整性冲突继续报错，不能退回“未冻结”。

没有 acceptance 时，还要检查可信 eligible terminal 已写而 seal/delivery 尚未完成的窗口：此时已经关闭准备，标记为 finalizing，由原同 job 的 `seal_submission()` 幂等补齐。不能因为缺 seal 就放回 draft。rejection 必须属于这个最终 attempt；不能看到任意旧 rejection 文件就关闭其他活跃 attempt。多个矛盾的 eligible final jobs，或 acceptance 与同 job rejection 冲突，报完整性错误，不挑最新 mtime 猜测。

helper 不新建状态数据库、freeze 文件或全仓扫描。禁止把 `accepted_submission()` 原样作为唯一守卫，因为它要求 acceptance 已存在，覆盖不了最终交付到接受完成之间的窗口。只返回从现有工件派生的小型内存结果。

将拒绝错误结构化为 `reason_code='stage_finalized'`、`error_domain='lifecycle'`，由工具层返回短信息：本 A2 已结束，prepare 不再允许。不要提示 Agent 去修改 critic 或重新准备。

守卫必须覆盖缓存复用分支：即使目标版本已经缓存、没有新 worker，也不能在结束后切换 alias/head。拒绝时不创建 request、version、offline job，不替换任何 alias/head。Native A2 prepare/self_test 入口还要在 `before_publish()`、`finish_workspace_jobs()` 前做同一轻量关闭检查，避免已关闭请求先产生进程清理等副作用；prepare 锁内检查仍是权威防线。

现有 controller 的正常 writer-stop/工具结束顺序继续保留。为消除“prepare 通过检查后，Host 恰好封存，prepare 随后又发布”的时间窗口，A2 最终 eligible 且非 interrupted 的 terminal 发布与 `seal_submission()` 必须共用现有 prepare.lock：锁内只发布/核对终态与 seal，释放后再调用 require_receipts/accept/acceptance。恢复时 terminal 已有、seal 未完成，也在同一短临界区补齐原 seal。普通 interrupted seal 保持原流程。不得持锁跨模型调用、完整自测或 accept_prepared，避免递归获取与长时间阻塞。不为这个边界引入新重试线程或独立锁服务。

**不能把关闭守卫放入 `verify_prepared_request()`、`load_prepared()` 或 `receipt_for()`。**这些只读验真入口仍须在最终接受与恢复时使用。关闭的是新 prepare/self_test 的业务写入口，不是读取和验证原 sealed 交付。

### 5.4 恢复路径

- final prepared 的恢复继续从原 sealed_submission、原 passing receipt 和固定 preparation_version 读取。
- partial epoch 发布的恢复只补完原交付对应的接受发布，不重新调用 prepare，不读取可变 head 选择新版本。
- 不改变 `search.py::load_state()` 与 `trusted_checks.py::delivery_capability()` 的固定版本要求。
- 不为“修复冻结”重写已经签发的 inputs、seal、旧 receipt 或旧版本。
- `trusted_checks.py::stage_status()` 用同一个 helper 先判断终态，再判断活动草稿；增加一个简单的 `stage_closed` 展示字段即可。活跃阶段保留原 status；已关闭待接受用 finalizing；最终拒绝用 rejected；accepted blocked 用 accepted_blocked、prepared=false、input_contract_frozen=false；accepted prepared 用 accepted_prepared、prepared=true、input_contract_frozen=true，版本从原 seal/固定 receipt 读取。已有成功草稿不能让最终 blocked 被误显示成 prepared。这只是只读派生信息，不增加持久化状态机。

### 5.5 F5 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| L01 | 活跃 A2：V1 自测通过，改 target/preparer 后 prepare V2 | 允许；V1 收据不适用于 V2；重新检查后可提交 |
| L02 | 活跃 A2：prepare 或 critic 检查失败后修正 | 可正常回修；不是 final freeze |
| L03 | interrupted seal 存在，现有续接协议允许继续 | 守卫不把它误判为最终交付 |
| L04 | eligible final seal 已形成，但 acceptance 尚未写入 | 新 prepare 被拒；不产生任何发布副作用 |
| L05 | epoch 已发布而 problem_state/acceptance 未完成 | 从原 seal/版本恢复接受，不重新准备，不切 head |
| L06 | 已 accepted prepared，改成已缓存旧版本再次调用 | 仍拒绝；worker 次数为零不能绕过 guard |
| L07 | 已 accepted blocked 或已有最终 rejection | prepare 拒绝；不伪称其拥有已冻结科学合同 |
| L08 | 兄弟问题一个结束、另一个活跃 | 只关闭对应问题；另一个 A2 正常回修 |
| L09 | acceptance 与 job/seal 冲突、文件不完整 | 保留完整性错误；不能默认为 draft 放行 |
| L10 | prepare/封存边界交错与正常 fixed-version A3 恢复 | 无封存后发布；A3 仍读原版本；无死锁、无新重试 |
| L11 | eligible terminal 已写，seal/delivery 尚未写完 | 新 prepare 拒绝；恢复只封存同一 job，不调用新模型、不误称 accepted |
| L12 | 仅草稿 submit.status=blocked，尚未最终提交，随后改回 prepared | 仍允许正常 prepare/self_test；草稿布尔值不能关闭阶段 |
| L13 | closed 请求从 Native 工具入口进入 | before_publish、finish_workspace_jobs、worker、对象发布调用数均为零；错误不诱导重试 |

## 6. F6：把 A2 交付规则与提交对象分开

### 6.1 选择最简单的确定实现

改 `delivery.py::a2_submission_reference()` 为纯格式说明，不再把 blocked 的枚举列表放在看起来可直接提交的 `reason_code` 字段里，也不再生成任何假 trace ID。

本轮采用“规则元数据 + prepared 合法示例”的形式，不再为 blocked 硬造可复制的完整科学判断。返回结构按以下形状实现，说明字符串使用简短英文：

```json
{
  "file": "outputs/submission/submit.json",
  "prepared": {
    "example": {"status": "prepared"},
    "required_files": [
      "submit.json", "target.json", "prepare_inputs.py",
      "critic.json", "critic.py", "critic_fixtures.jsonl"
    ],
    "receipt_required": true
  },
  "blocked": {
    "required_fields": ["status", "reason_code", "detail", "evidence_refs"],
    "status_value": "blocked",
    "reason_code_enum": [
      "public_input_unavailable",
      "evaluation_evidence_unavailable",
      "goal_contract_conflict"
    ],
    "reason_code_type": "one enum string, not an array",
    "detail_rule": "Concrete nonempty unresolved limitation within the shared text limit.",
    "evidence_refs_rule": "Use exact authorized IDs from this problem's issued evidence or validated original A1 references; do not copy an example ID.",
    "required_files": ["submit.json"],
    "receipt_required": false
  },
  "optional_files": ["direction_notes.json"]
}
```

枚举、文本限制、证据数量等已有规则从同一常量/定义产生，不能在提示词中再维护一份可能漂移的数字。可在规则对象补上现有 max_characters/min/max 元数据，但不引入新的提交字段。

`optional_files` 不改变原 optional 文件的校验及收据绑定；没有 notes 时不要求创建。实际 `submit.json` 的 parser 格式保持原样：prepared 仅为 `{"status":"prepared"}`，不得添加其他字段；blocked 仍为既有四字段。

### 6.2 调用方同步

- `views.py::stage_overview()`、`task_packet()` 继续使用同一规则函数，按新结构展示。
- `authoring.py::reference()` 复用同一输出；自动生成的指南附录不能保留旧对象。
- `conditional_deliverables` 保留 prepared 才需要五个科学文件的含义；尽量复用同一文件清单，避免两处硬编码漂移。
- 搜索活动源码与活动提示中的旧 `direction:motion:T01:F01` 及“reason_code 数组实例”，全部纠正。历史实验归档不改。
- 不增加 Agent 可选的问题 ID/Q/path 参数；不绕过 `accept_evaluation()` 的证据可见范围检查。

### 6.3 提示修订

在 `prompts/evaluation_prepare.md` 的交付说明中加入：

```text
The submission contract describes fields and allowed values. Metadata such as
reason_code_enum is not part of submit.json. For blocked, choose one allowed reason
string and cite exact evidence IDs authorized for this problem. Do not invent IDs
or copy a direction from an example. Blocked does not require scientific files or
a passing critic receipt; fixable implementation errors are not blocked outcomes.
```

整合已有同义句，不追加重复说明，不把此说明写入 rebuffer。

### 6.4 F6 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| D01 | 规则中的 prepared.example | 直接通过 `a2_submission()` |
| D02 | 对每个枚举，用真实授权证据构造 blocked | parser 与该问题的接受校验通过；数组 reason_code 仍拒绝 |
| D03 | perception/navigation/manipulation/motion/recovery 阶段发行 | 不出现其他方向的假定 evidence ID；格式规则一致 |
| D04 | blocked 仅提交 submit.json；prepared 缺科学文件/收据 | 前者按原流程可接受；后者仍拒绝 |
| D05 | 原始合法 A1 引用、映射后方向引用、兄弟问题越权引用 | 前两者按既有授权规则处理；越权仍拒绝 |
| D06 | authoring、首屏、指南附录、parser 对照 | 相同枚举/文件要求，无旧混合模板 |

## 7. F7：A2 紧凑参考目录包含准确 selectors

修改 `views.py::task_packet()` 的 `reference_capabilities` 投影。除现有 profile/semantic/frame/unit/subject_kind 外，按原 catalog 定义带上 `selectors`。

- 直接使用已有 profile 的 selector 描述，不自行推断键名、别名或默认值。
- selector 是读取参数说明，不是实际 private reference 值；不得把参考数值、完整 snapshot 或 evidence payload 放进能力目录。
- 原 profile 没有 selectors 时按原结构表达缺省，不伪造参数；不把“支持这种参考类型”说成“这个 case 的参考一定存在”。
- 完整 `references` section 保留，实际可用性仍由当前 reference inventory/查询判断。
- 不改现有原生参数名 `reference_inventory`，不为了和旧草案拼写一致再增加一个 alias。

在 `prompts/a2_guides/01_design_evaluation.md` 中将 supplied selectors 的说明补全为：

```text
The injected reference-capability catalog includes selector definitions. These
describe how to request an allowed reference, not whether that reference exists
for every case. Inspect availability through the existing reference inventory or
an exact authorized query before relying on it.
```

验收：

| ID | 用例 | 必须满足 |
|---|---|---|
| S01 | 非空多 profile catalog | 每项 selectors 与原注册定义一致；不增加一次获取参数说明的必要读取 |
| S02 | 支持 profile 但某 case 缺参考 | 仍返回原 unavailable/unknown，不因目录存在而当成可用 |
| S03 | 含大参考值、无 selector 或不同 selector 形式 | 首屏只有准确小型定义，不泄露值、不改类型、不伪造字段 |

## 8. F8：错误反馈按实际原因指向指南

### 8.1 修改范围

主文件：`robolab/benchmark/stage_tools.py`。

函数：`StageTools.error_response()`、`execute()`、已有 `workflow_hint()`。

必要生产点：`preparation.py::verify_prepared_request()`、`trusted_checks.py::binding/stage_status()`、`self_test.py` 现有错误结构。

不新增任务规划器。只把现有错误信息正确透传，并用一个小的确定性选择函数生成指南入口。

### 8.2 错误信息与选择规则

`error_response()` 透传异常已有的 `reason_code`、`error_domain` 和结构化位置，不只返回 error_type 和字符串。对准备版本过期、发布不完整、阶段结束这几个明确的 Host 分支，在产生异常时补上对应属性；不要依靠模糊中文/英文字符串包含关系猜测。

| 实际错误 | 指南/行为 |
|---|---|
| preparation_stale、publication_incomplete、preparer_filtered_declared_case，或明确的 preparer/input-binding 错误 | `a2_guide_prepare`；说明修复提取/绑定后显式 prepare，再 self_test |
| functional_ready_mismatch、functional_ordering_mismatch、fixture_expectation_invalid、critic/fixture 指标断言错误 | `a2_guide_critic` |
| 当前问题目标/语义合同本身需要澄清，且错误明确定位到这一层 | `a2_guide_design`；不自动判定 blocked |
| stage_finalized/lifecycle | 返回阶段结束原因；不提示重新 prepare/self_test |
| 固定材料损坏、runtime 身份变化、依赖或隔离故障 | 保留 infrastructure/完整性错误；不提示修改科学预期使其通过，不自动重试 |
| 无法可靠分类 | 保留精确错误和详情入口；不武断地把它归为 critic |

同时覆盖两种入口：工具调用抛出的异常，以及 self_test 正常返回 `passed=false`、`failures=[...]` 的结果。后者按原有执行顺序中的首个阻断错误选择主指南；其余错误仍保留在摘要/详情中，不为多个错误新增 Agent 回合。

prepare 的成功结果继续指向 critic；prepare 的零 case/提取失败结果继续指向 prepare，但保留原 ok/passed/state 的真实含义。读取指南只给准确 query，不自动内联全部指南；已经读过可以复用。

对于 alias 已存在但 head 不存在等发布中断状态，在 `verify_prepared_request/stage_status` 中用一致的 publication_incomplete 表达，不让一条路径叫 stale、另一条路径把原始 FileNotFoundError 当成 critic 错误。读操作保持只读，修复必须显式调用 prepare。

这里严格区分三类：首次尚未准备且 head/alias 均不存在，用 not_prepared/preparation_required；活动草稿的 head/alias 发布不一致，用 publication_incomplete；已经绑定 `preparation_version` 的固定工件缺失或损坏，属于完整性错误，不能提示通过重新 prepare 恢复另一个版本。不能为了生成 workflow_hint 扩大 catch，把原 RuntimeError/运行时身份/隔离/固定工件错误降格成一般科学失败；保留既有停止与异常传播语义。

### 8.3 F8 验收

| ID | 用例 | 必须满足 |
|---|---|---|
| H01 | 修改 target/preparer 后直接 self_test | 提示准备版本过期并指向 prepare；不误指 critic |
| H02 | alias/head 中断不一致，包括 alias 有而 head 无 | publication_incomplete；查询不修改文件；显式 prepare 才恢复 |
| H03 | preparer 过滤本应保留的合法 case | 原错误和 case 定位保留；指向 prepare |
| H04 | READY/排序/fixture 分数失败 | 指向 critic；详细错误和短表一致 |
| H05 | final A2 再 prepare | stage_finalized；不建议回修已经关闭的阶段 |
| H06 | runtime/隔离/固定材料完整性错误 | 不误判科学不足，不自动 blocked，不触发自动重试 |
| H07 | 多错误与未知错误 | 确定的主入口，保留全部原错误详情；不新增模型调用 |

## 9. 联动、版本与实施顺序

按以下顺序完成，不把未验证局部改动直接用于昂贵实验：

1. 修 F1，并完成实际 Reader 查询回归与新 view revision。
2. 同时修 F2/F3，验证正反校准、current_method、pair 顺序、短反馈和完整详情。
3. 同时修 F4/F6/F7，重新装配非空 registry、非空 reference catalog 的 A1/A2 输入，验证真实注入内容。
4. 修 F5，重点验证活跃草稿回修、最终 seal 到接受的窗口、缓存切换和固定版本恢复。
5. 修 F8，检查异常抛出和 self_test 返回失败两条路径。
6. 同步局部提示、生成附录和唯一实现规范，然后运行集成验收。

具体联动要求：

- `agent.py::stage_runtime_revision()` 已覆盖上述多数运行文件及递归 prompts。确认全部新增/改动 helper 都被现有 revision 纳入，尤其共享 Host 文件；不要为恢复旧工作区放宽 runtime 身份检查。
- 只有材料缓存语义变化需要更新对应 view revision；不要无理由重定义 scientific epoch 或所有历史对象身份。
- 校准代码变化后的旧通过收据不得在新 runtime 下复用；继续依靠现有 binding/revision 身份。
- 保留准备版本不可变、alias/head 原子发布、同一内容复用对象和显式准备恢复逻辑。
- 不给只读 Reader 增加隐式 prepare、自动修复或文件写入。
- `OURS_IMPLEMENTATION_PLAN_new.md` 的相关条款同步为最终实现；基线的设计文档可以保留审计历史，不产生多个相互竞争的活动规范。
- 已按用户要求删除的整套旧开发测试树不要全部恢复。按项目当前测试文件管理要求运行必要验证；验收命令必须是真实执行过的命令，不能列不存在的脚本为当前入口。

## 10. 集成验收与交付

### 10.1 必须覆盖的完整链路

| ID | 路径 | 验收结果 |
|---|---|---|
| I01 | 非空工具池→A1 引用 Q 未抽中的真实 anchor→A2 材料→prepare→功能校准→正式接受→A3 | A1 工具目录完整；效果未丢；合法 current_method 不误拒；A3 使用同一固定评价版本 |
| I02 | 两个同 Q 不同问题，并行 A2，其中一个结束而另一个回修 | 材料、capability、receipt、head、冻结状态不串问题 |
| I03 | 部分问题 blocked，其他问题 prepared；全部 blocked；A1 零问题 | 保留原 A4 路线，不制造空 epoch/假候选，不要求 blocked 自测 |
| I04 | 初次准备/最终封存/epoch 发布边界中断，再恢复 | 该继续的草稿可继续；已最终交付不重准备；固定版本不变 |
| I05 | 一个真实满足功能条件的 A3 首轮候选 | 保留首轮 READY；不因本次修复强制多轮 |
| I06 | 功能坏例 READY=true、同分、反序；另检查合法困难 case | 前述错误校准应拒绝；困难 case 本身不因此被拒，保留原 quality/expected_rejection/unscorable 分类与分母；不得靠删 case、无依据改为不可评、复制实际答案到 expected 通过 |
| I07 | A1/A2 实际发行材料和一次批量 Reader 查询 | 没有假路径、重复 scope、额外导航层；阶段提示没有混入 rebuffer |

集成验证可以使用确定性模型运输替身来验证控制流程，但必须明确标注。这不能代替实际模型发现目标与设计 critic 的效果评测。

### 10.2 成本验收

不设新的模型硬预算。对固定 fixture 修复前后记录以下少量可核验量：

- A1 首屏字节数与授权工具条目数：增加应来自必须提供的紧凑目录，不应来自完整大合同。
- A2 首屏字节数与 selector 条目数：只增加参数定义，不增加参考大数据。
- 同一工具查询的返回字节、scope 数、invocation 唯一数：消除的是重复发布，不是真实上下文。
- 一次校准的 critic/preparer 实际调用次数：F2/F3 显示修复不得增加调用。
- 关闭阶段再 prepare 的副作用计数：新 worker、新 version、head/alias 变化均为零。
- 新增指南反馈不自动读取或追加所有指南，不产生额外模型回合。

若随后运行真实模型实验，比较整个 `A1 + ΣA2` 的原生 token 与响应次数，不只比较 A1。此次代码修复验收不能把字节数直接换算成实际模型 token，也不能声称 token/成功率已改善。

### 10.3 Codex 最终交付格式

最终回复提供以下信息即可，不要求 Agent 阶段新增任何报告：

1. 基于哪个 commit 实施，实际修改的文件和对应 F1–F8。
2. 本文各验收 ID 的通过/失败/未执行状态；未执行写明具体限制，不能用历史 597 项日志替代新验收。
3. 关键可复现证据：anchor 效果前后、Reader 去重前后、current_method 正反例、pair 短表一致性、final guard 缓存命中拒绝、非空 A1/A2 发行样本。
4. 是否进行了真实模型/仿真实验；如果没有，明确只完成工程验证。
5. 尚存问题与风险。不能以“代码能跑完”替代材料一致性、科学校验和恢复正确性。

本轮完成标准：八项缺陷得到修复，必要回归通过，原有有效功能和权限边界保留；不新增复杂流程，也不以延长内循环作为通过标准。
