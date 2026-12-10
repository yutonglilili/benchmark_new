# Ours 1289fa50 审查问题修复指南

日期：2026-12-10。代码基线：[`1289fa50a1419e388c1241a1793fff28ef70c7dd`](https://github.com/yutonglilili/benchmark_new/commit/1289fa50a1419e388c1241a1793fff28ef70c7dd)，提交名“12.10 Ours 修改4”。

**交给执行 Codex：按照本文修复三个已确认问题，补齐针对性测试。本文是实施指南，尚未修改生产代码。**

此版已经实现分数 READY 和大部分 A2 修复链，不重新执行上一份完整迁移方案。保留当前协议 `ours-tool-pool-v11-score-ready`、分数/阈值规则、固定 case、原会话最多两次修复及原预算。不要扩大问题数、增加 Agent 阶段、强制跑满内轮，或恢复已经删除的 quality gate、功能身份标签、blocked 成功旁路。

下文路径相对仓库 `My_Project/`。行号用于定位此基线，实施以函数名为准。

## 1. 修复范围和优先级

| 编号 | 问题 | 影响 | 修改范围 |
|---|---|---|---|
| F1 | 官方 paired fixture helper 把 effect gate 探针传给离线 output | 合法官方用法被新 validator 拒绝，增加 A2 无效修复 | authoring.py、其格式说明和测试；必要时收紧 fixture 的字段位置检查 |
| F2 | direction_notes.json 格式错误在最终 freeze 才发现，绕过两次修复 | 当前任务直接失败，重启继续卡在同一份 seal | 共享 notes 纯校验、静态自测、最终 seal 校验、freeze/summary 消费和测试 |
| F3 | boundary_distance 过早拒绝无关远侧差值溢出 | 极端有限输入本应有有限距离，却报错；普通任务影响未证实 | 仅 boundary_distance 函数与数值测试 |

F1、F2 优先完成。F3 是局部数值正确性修复，不用于解释当前任务成功率或内循环轮数。三个问题都不需要增加架构机制。

## 2. F1：effect gate 探针只能放到 event fixture

### 2.1 已确认的冲突

`policies/ours/tool_pool/authoring.py::paired_output_quality_fixtures()` 当前在约 122–127 行：

- 把 `gate_cases` 传给 `output_fixture()`；
- 没有把它传给 `event_fixture()`。

而 `validation.py::fixture_preflight()` 约 595–597 行已限制：带有效 gate probe 的必须是 `event`。因此调用官方 helper 时传 `gate_cases={"distance":"satisfied"}`，得到离线行有探针、在线行没有探针，preflight 报 `/gate_cases` 错误。

### 2.2 精确修改

**文件：`policies/ours/tool_pool/authoring.py`。**

1. `paired_output_quality_fixtures()` 保留其 `gate_cases` 参数；它专用于生成的在线 event。
2. 移除调用 `output_fixture()` 时的 `gate_cases=gate_cases`。
3. 在调用 `event_fixture()` 时增加 `gate_cases=gate_cases`。

修改后的构造部分为：

```python
offline = output_fixture(
    case=case, output=output, role=role, pair_id=pair_id,
    expected=output_expected, answer_source=answer_source,
    references=references,
)
online = event_fixture(
    checker=checker, public_context=case["context"],
    subjects=[dict(
        inputs=case["inputs"], output=output,
        subject_role=roles[0],
    )],
    reached=True,
    references={key: references[key] for key in checker["reference_ids"]},
    expected=event_expected, answer_source=answer_source,
    gate_cases=gate_cases,
)
return offline, online
```

4. 从 `output_fixture()` 签名和内部字段构造中删除 `gate_cases`。它已经不支持 quality gate，没有继续接受该参数的合理用途。直接以此参数调用离线构造器时应明确失败，不能静默丢弃。
5. `event_fixture()` 保留现有参数与实现，不改 checker、subjects、checkpoint、reference_ids 的约束。
6. `reference()` 中的 `fixtures.paired_output_quality`、`fixtures.event` 和 gate_probes 说明明确一句：`gate_cases applies only to event fixtures; paired helper forwards it only to the event.` 继续由 `reference_for_step('critic')` 投影，不额外创建指南或长教程。
7. 更新实际代码、活跃测试和示例中的 `output_fixture(..., gate_cases=...)` 调用。冻结实验快照不批量改写。

**文件：`policies/ours/tool_pool/validation.py`。**

保留 event-only 语义，不通过放开离线 probe 修复冲突。使字段位置检查清楚一致：若非 event 行显式出现 `gate_cases`，直接拒绝并定位 `/gate_cases`，包括空对象；event 行则沿用原已声明 gate、探针枚举及覆盖检查。不要改其他未知字段策略。

这一局部检查避免“helper 已不接受，但手写空字段仍被默许”的接口歧义；它不增加新的科学条件。

### 2.3 不得改变的行为

- 离线 evaluate 仍只返回 score/measurements。
- 在线 check_effect 仍独立返回 pass/fail/unknown，不用 READY 阈值自动生成 verdict。
- 不把 effect 探针转换成质量分数门槛。
- 离线完整 references 与在线 `checker.reference_ids` 子集的隔离保持。
- `paired_output_quality_fixtures()` 仍只适用于现有单 subject、subject_output_available；动作 checkpoint 和多 subject 继续用 event_fixture。

### 2.4 验收用例

扩展 `scripts/ours/tests/test_a2_authoring.py`，复用 `score_ready_helpers.py`：

| 用例 | 必须结果 |
|---|---|
| paired helper 不传 gate_cases | 原正常行为保持；不生成多余 probe 字段 |
| paired helper 传合法 effect probe | output 行没有 gate_cases，event 行内容准确 |
| 构造完整合法探针集合后调用 fixture_preflight | 通过，不能再报 output `/gate_cases` 错误 |
| output_fixture 直接传 gate_cases | 明确参数错误，不静默接受 |
| 手写 output/classification 行包含 gate_cases | 明确定位 `/gate_cases`，event-only 规则保持 |
| event 引用未声明 gate、非法 probe 名称 | 仍失败 |
| 在线 references 只允许 checker.reference_ids | 不泄漏其他 reference；离线绑定不减少 |

正例必须完整：保留原合法 better/worse、独立输入抽取和必需事件；为声明的 effect gate 提供 satisfied/boundary/failed/missing 四类样本。不要只给一个 satisfied 样本，然后把“缺少其余覆盖”的预期失败误判为本修复没完成。

测试中用 paired helper 生成一组样本，其余必要探针可以直接用 event_fixture；不为了四类在线覆盖机械复制四组离线输出。

在支持隔离运行的原测试环境中，再走一次完整 A2 self_test，确认 event 的 checker 真正执行，probe 验证不是仅通过静态结构。

## 3. F2：notes 先校验，交付错误接入现有 A2 修复

### 3.1 已确认的触发路径

`direction_notes.json` 是可选交付。当前 self_test 将它纳入 sources 字节绑定，但没有检查其内容。以下提交会在 `search.py::freeze_state()` 才失败：

```json
{"known_issues": 42}
```

该函数要求四个已知字段是字符串或列表，抛普通 DeliveryError。`agent.py::Stages.run()` 对 A2 的普通 ValueError/DeliveryError 直接上抛，只有 A2RepairableError 才能进入 repair。

已复现的 Host 行为：初次及重启都报同一错误，模型只有一次 business 调用，没有 rejection.repair。这里的复现模拟了模型和收据获取，证明控制流缺口；不将它当作完整隔离自测已经通过的证据。

### 3.2 在 delivery.py 建立一个共用纯函数

**文件：`policies/ours/tool_pool/delivery.py`。**

新增 `normalize_direction_notes(value)`，只处理数据，不读文件、不签发 receipt、不导入 agent、不调模型。

保持现有语义，避免顺手收紧不相关规则：

- 顶层必须是 JSON object。
- 识别 `rationale`、`verified_conventions`、`known_issues`、`hypotheses`。
- 已知字段只接受 str 或 list。
- str 截到 1600 个字符；list 截到 8 项。
- 未知字段继续忽略；不新增列表元素类型限制。
- 返回新字典，不修改输入。
- 格式错误使用 ValueError 并附 `location.json_pointer`；顶层错误为 `""`，字段错误如 `/known_issues`。

实现骨架：

```python
def normalize_direction_notes(value):
    def fail(message, pointer):
        error = ValueError(message)
        error.location = {"json_pointer": pointer}
        raise error

    if not isinstance(value, dict):
        fail("direction_notes.json must contain an object", "")
    result = {}
    for key in ("rationale", "verified_conventions", "known_issues", "hypotheses"):
        if key not in value:
            continue
        item = value[key]
        if not isinstance(item, (str, list)):
            fail(key + " must be text or a list", "/" + key)
        result[key] = item[:1600] if isinstance(item, str) else item[:8]
    return result
```

文件缺失由调用方当作可选内容不存在，传 `{}` 或直接使用 `{}`；不要让函数把显式 JSON null 当成文件缺失。

### 3.3 自测静态检查调用同一函数

**文件：`policies/ours/tool_pool/validation.py::critic_static_diagnostics()`。**

1. 在已有 package/standalone 导入分支分别从 `.delivery` / `ours_delivery` 导入 normalizer，不能顶层引入 Host `agent.py`。
2. 可选 notes 文件存在时，用已有严格 `load_json` 读取，再调用 normalizer。
3. 复用本函数的 `attempt(file, operation, ...)` 批量错误路径，定位文件 `direction_notes.json` 与具体 JSON pointer。JSON 语法错误定位文件/解析位置，顶层类型错误定位根。
4. 文件不存在时无错误，不把可选文件变成必交。
5. 错误在任何隔离 critic/preparer worker 启动前返回。用户改正或移除该可选文件后，正常再次 self_test。

`self_test.py::run_critic_self_test()` 已调用 critic_static_diagnostics，不再为 notes 新建一条平行检查流程。若保留 `self_test.py::check('A2', ...)` 这个独立检查入口，在其中也调用同一 normalizer，避免一个入口接受而另一个拒绝；不要复制规则。

`delivery.py` 已发布为 `ours_delivery.py`，validation 也已发布，所以无需新增运行时文件、挂载权限或 helper 工具。

### 3.4 最终 seal 检查准确触发 repair

**文件：`policies/ours/tool_pool/agent.py::validate_a2_seal()`。**

检查顺序固定为：

1. 保留当前对 delivery.json 已登记文件的路径、存在性和 SHA 校验。
2. 保留 A2_PREPARED_FILES 缺项检查与 submit.json 格式检查。
3. **若 seal manifest 的 files 登记了 direction_notes.json，读取这份已封存文件，调用 normalizer。**
4. 仅将 notes 的 JSON 解析/顶层类型/字段类型错误转换成 A2RepairableError。
5. 最后执行原 require_receipts，再进入原 accept_prepared。

转换后的错误使用：

```python
A2RepairableError(
    str(exc),
    reason_code="direction_notes_invalid",
    error_domain="delivery",
    location={
        "file": "outputs/submission/direction_notes.json",
        "json_pointer": pointer,
        # 存在解析行号时沿用现有 location 格式保留
    },
)
```

具体实现时，在解析用的 try **外**先取得经过 `regular_file` 检查的封存路径；try 内仅执行已有严格 JSON loader 和 normalizer。只捕获这些调用产生的 ValueError/JSON 解析错误。不要把 regular_file、SHA 验证、delivery.json、Host receipt 或 epoch 发布包进这个 try。

该位置必须早于 receipt 检查：有旧 passing receipt 或没有 receipt 时，非法 notes 都应准确提示 notes 错误，而不是被其他错误掩盖。

随后复用既有 Stages.run 对 A2RepairableError 的处理：原 session、原工作区、原预算，最多两次修复。**不增加第三次、不重置预算、不新开会话、不把所有 A2 异常改成重试。**

notes 被修改或删除后，原 sources 绑定变化，需要重新 self_test；target/preparer 没变则不重新 prepare。Agent 不需要这份可选说明时可以删除它，再按现有交付检查提交。

### 3.5 freeze 与摘要复用相同规范化结果

**文件：`policies/ours/tool_pool/search.py`。**

- `freeze_state()`：从该 seal 的 delivery.json.files 判断是否交付 notes；只读取已登记文件，然后调用 normalizer。替换当前手写的字段过滤、类型检查与截断循环。
- 同函数后面的 `source_files` 构造目前也用 `Path.exists()` 决定是否包含 notes（基线约 352 行），必须同步改用同一个 manifest 登记判断。不能只修改 judgments 读取，否则未登记旁文件仍会进入 source_files，随后与原 delivery 的 hash 集冲突。
- `preparation_summary()`：使用它已取得的原 delivery manifest 和同一 normalizer 计算 expected_notes，再与 state.judgments 比较。移除该函数里重复的过滤/截断表达式。
- 未登记的额外文件不作为正式交付消费；不要用当前工作区草稿或单纯 `Path.exists()` 替代原 seal manifest。
- 不自动删除、改写或“纠正”已封存 notes；修复只修改原工作区，由下一 job 生成新 seal。

最终接受前已校验 notes，因此 freeze 阶段不再承担首次发现这类交付错误的职责。仍保留纯验证与不可变发布的边界：发布中断继续恢复原 seal，不触发新的科学修复。

### 3.6 提示与格式说明只补一处

在 `delivery.py::a2_submission_reference()` 的可选文件说明中补足 notes 的四字段、str/list 和截断规则，由现有 authoring 引用。保持文件可选，不要求 Agent 每次额外写说明，不在三份指南重复这一规则。

修复反馈沿用已有短模板；准确文件和 pointer 已足够，不新增 notes 专属报告或人工审批。

### 3.7 验收用例

扩展 `test_a2_authoring.py` 与 `test_a2_repair.py`：

| 用例 | 必须结果 |
|---|---|
| 文件缺失、空 object、合法 str/list | 正常接受；文件仍可选 |
| 超长字符串、超过 8 项的 list、未知字段 | 与原截断/忽略行为一致；输入对象不被修改 |
| 顶层 array/null/number、JSON 语法错误、known_issues=42 | 静态自测报准确文件/字段，不启动隔离评分 worker |
| 最终 seal 有非法 notes，其他必需文件齐全 | validate_a2_seal 抛 direction_notes_invalid 的 A2RepairableError |
| 上述 seal 无匹配 receipt；或有模拟旧 passing receipt | 两者均先报 notes 错误，不能跳过格式检查 |
| 初次非法 notes → repair1 改正 | 原会话继续，新的 seal 被接受，之后启动 A3；旧 seal 保留 |
| 初次非法 → repair1仍非法 → repair2改正 | 恰好 0/1/2 三次交付，无新增预算 |
| 三次均非法，再重启 | 明确耗尽，不派发 repair3，不进入 A3/A4 |
| 非法 notes 在封存后被替换、已登记文件消失或 SHA 不符 | 保持完整性失败，不转成 direction_notes_invalid，不启动修复 |
| manifest 未登记 notes，旁边存在额外文件 | freeze/summary 不消费该文件，不产生额外 judgments |
| accepted seal 与后续 summary | 都使用相同规范化结果；工作区草稿变化不影响接受状态 |
| 仅改 notes | 旧 self_test receipt 失效，输入 preparation 不重建 |

控制流测试可以 mock 模型传输和收据获取，但必须调用真实 validate_a2_seal、normalizer 和 Stages.run，不把新加的 notes 校验本身 mock 掉。在原运行环境补完整自测，明确区分这两种测试证据。

## 4. F3：只在 boundary_distance 中容许被消除的中间溢出

### 4.1 根因

当前 `critic_math.py::boundary_distance()` 在约 101 行对 `lo - p`、`p - hi` 都调用 `_difference()`，只要某个中间分量不是有限值就报错。

但 AABB 距离只需要越界方向上的正距离，或内部点到最近面的距离。无关远侧的负无穷可以被后面的裁剪/取最小值消除，不意味着最终距离不可表示。

已确认示例：

```python
bounds = [[-1e308, -1, -1], [1e308, 1, 1]]
boundary_distance([1e308, 0, 0], bounds)  # 应为 0
boundary_distance([1e308, 2, 0], bounds)  # 应为 1
```

两者当前均抛 `ValueError("unrepresentable difference")`。

### 4.2 直接替换函数主体

**文件：`policies/ours/tool_pool/critic_math.py`。**

仅将 boundary_distance 改为：

```python
def boundary_distance(point, bounds):
    """Signed distance to (2,3) AABB surface: positive outside, negative inside."""
    p, bounds = finite_array(point, (3,)), finite_array(bounds, (2, 3))
    lo, hi = bounds
    if (lo > hi).any():
        raise ValueError("reversed bounds")

    # Inputs are finite. An irrelevant far-side difference may overflow;
    # discard it through the geometric projection before checking the result.
    with np.errstate(over="ignore", invalid="ignore"):
        lower = lo - p
        upper = p - hi

    outside = np.maximum(np.maximum(lower, upper), 0.)
    if outside.any():
        return _norm(outside)

    result = -float(np.min(np.minimum(-lower, -upper)))
    if not math.isfinite(result):
        raise ValueError("unrepresentable distance")
    return result
```

保持 finite_array 的形状/有限输入检查和倒置 bounds 拒绝。输入已经有限，因此这些相减只可能出现有限数或溢出的正负无穷，不会产生 inf-inf 的 NaN。

**不要修改 `_difference()`、不要让其他函数接受非有限中间值、不要用 nan_to_num 把错误截成一个大数、不要返回 0/unknown 掩盖真正无法表示的距离。** `_norm` 继续拒绝实际外距超过 float64 表示范围；内部距离也检查最终结果。

### 4.3 验收矩阵

扩展 `scripts/ours/tests/test_score_ready.py` 的数学用例。表面距离只要求数值等于 0，不限定正负零。

| 场景 | point | bounds | 预期 |
|---|---|---|---|
| 普通内部 | `[0,0,0]` | `[[-1,-2,-3],[1,2,3]]` | `-1` |
| 普通偏心内部 | `[.25,0,0]` | 同上 | `-.75` |
| 普通外部 | `[3,6,0]` | 同上 | `sqrt(20)` |
| 普通表面 | `[1,0,0]` | 同上 | `0` |
| 极值表面 | `[1e308,0,0]` | `[[-1e308,-1,-1],[1e308,1,1]]` | `0` |
| 无关远侧溢出 | `[1e308,2,0]` | 同上 | `1` |
| 多轴外距 | `[1e308,4,5]` | 同上 | `5` |
| 巨大盒内部 | `[0,0,0]` | `[[-1e308,-1e308,-1e308],[1e308,1e308,1e308]]` | `-1e308` |
| 退化点盒 | `[0,0,0]` / `[3,4,0]` | `[[0,0,0],[0,0,0]]` | `0` / `5` |
| 退化平面 | `[0,.5,.5]` | `[[0,0,0],[0,1,1]]` | `0` |
| 次正规小数 | `[5e-324,0,0]` | 全零点盒 | `5e-324`，不能被默认绝对容差误判成 0 |
| 单轴真实距离溢出 | `[1e308,0,0]` | `[[-1e308,-1,-1],[-1e308,1,1]]` | ValueError |
| 分量有限但范数溢出 | `[1.3e308,1.3e308,0]` | 全零点盒 | ValueError |

另保留 NaN、Inf、错误形状、倒置 bounds 的失败测试，检查 point/bounds 输入数组不被修改，并保留已有方向/姿态/轴向稳定性测试。此替代算法已在独立临时函数上通过确定值及高精度数值对照；仍需执行 Codex 把它接入生产函数后重跑活跃测试。

## 5. 文件清单与实施顺序

| 文件 | 具体修改 |
|---|---|
| `policies/ours/tool_pool/authoring.py` | F1 参数路由、output_fixture 签名、对应短说明 |
| `policies/ours/tool_pool/validation.py` | event-only 字段位置检查；可选 notes 静态诊断；正确的双模式导入 |
| `policies/ours/tool_pool/delivery.py` | notes 共用 normalizer 和可选文件格式说明 |
| `policies/ours/tool_pool/agent.py` | 仅在 validate_a2_seal 新增 notes 可修复错误转换，不重写 Stages 修复状态机 |
| `policies/ours/tool_pool/search.py` | freeze_state/preparation_summary 按原 seal manifest 消费并规范化 notes |
| `policies/ours/tool_pool/self_test.py` | 若独立 check('A2') 入口继续保留，同步调用 normalizer；主自测沿原 static diagnostics，无第二套规则 |
| `policies/ours/tool_pool/critic_math.py` | 仅替换 boundary_distance 局部算法 |
| `scripts/ours/tests/test_a2_authoring.py` | paired helper 完整路径、notes 静态和发布导入回归 |
| `scripts/ours/tests/test_a2_repair.py` | notes 错误实际进入 0/1/2 修复及完整性失败不重试 |
| `scripts/ours/tests/test_score_ready.py` | AABB 正常/极端/拒绝矩阵，保留现有分数 READY 测试 |

顺序：先 F1 并跑纯函数/静态测试；再 F2 并跑修复与恢复测试；最后 F3 数值测试；三项合并后跑完整活跃测试和实际发布目录 import。

无需新增独立服务、工作包层、状态文件、Agent 报告或新的 READY 协议版本。当前 stage_runtime_revision 已覆盖这些源码与提示文件，继续使用其真实摘要；不要手工改摘要以强行恢复旧签发阶段。新验证使用新的工作区，旧冻结实验与正在运行阶段沿原 runtime。

## 6. 回归执行与最终交付

在 My_Project 目录，用实际安装了所需依赖且支持隔离运行的 Python 执行：

```bash
PYTHONPATH="$PWD:$PWD/scripts/ours/tests" python -B -m unittest discover \
  -s scripts/ours/tests -p 'test_*.py' -v
```

若 `python` 不是实验解释器，直接替换为当前项目使用的解释器绝对路径，不在测试代码里写死另一台机器的路径。

必须额外确认：

- 真实 `published_runtime_files('A2')` 生成的独立目录可导入 authoring、validation、ours_delivery；normalizer 的 standalone 导入没有缺文件或循环引用。
- F1 的测试从官方 helper 开始，不直接手写正确 event 绕过 helper。
- F2 的测试调用真实 seal 校验，不把它 mock 成成功；仅 mock 模型/传输的测试明确标注范围。
- 无模型调用或真实机器人任务的 CPU 测试，不写成已证明成功率提高。
- 27/29 是此前审查环境的结果，另外两项遇到 Landlock 不可用和 worker 隔离错误。本轮应在支持原隔离机制的环境完整重跑，不能关闭隔离来宣称全通过，也不能把环境阻断混成 F1/F2/F3 的业务失败。

在原验收目录新增一份简短 follow-up 记录，列出修复 SHA、解释器、实际测试结果、隔离测试是否真实运行、未验证项。日志使用可随仓库保留的文本文件并核对链接，不再给出指向未提交 `.log` 的链接。

同步 `OURS_IMPLEMENTATION_PLAN_new.md` 中受这三项影响的接口/交付说明即可；无需扩写架构章节或复制本指南到 Agent 提示词。历史实验与上一轮验收结论保持原样。

完成标准：官方 helper 与 validator 一致；notes 的可修复交付错误能使用原两次修复机会，完整性错误仍停止；AABB 的可表示距离正确返回、不可表示距离明确失败；原分数 READY、输入边界、冻结和总预算行为保持。
