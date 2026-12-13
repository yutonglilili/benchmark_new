> 历史方案，保留当时的设计、执行状态和相对路径。现行行为见 [Ours 正式版](../../ours/README.md)。

# Ours：A2 稳定性与 critic 功能区分度审查及修改方案

日期：2026-12-11（北京时间）。审查基线：`f4f10a90a1bbb32c1b5613354881a0b9e36d9f01`，提交名 `12.11Ours更新1`。本文是供 Codex 实施的方案；本轮未修改、推送运行代码，也未重新启动实验。

仓库根目录下的相关路径均以 `My_Project/` 为前缀。下文简写 `T/` 为 `My_Project/policies/ours/tool_pool/`。

## 1. 结论与证据边界

当前最值得改的是两个环节：

1. **让 A2 的自测更接近正式评分实际会遇到的输入、输出组合，提前暴露实现错误。** 目前自测通过不代表 critic 对所有重要合法输出分支都可运行。
2. **让 critic 的对照样例和分数刻度围绕消费者真正受影响的功能缺陷。** 当前好坏样例校准可以通过，但仍可能只区分“完美输出”和“明显荒谬输出”，无法检验那些看起来合理、实际不能用的输出。

READY 目前已经按冻结的离线聚合分数与阈值判断。无需再重写一套 READY 系统，也不能用强制跑满三轮来替代有效评价。

### 1.1 本次可以确认的事实

来源：[停实验总结](https://github.com/yutonglilili/benchmark_new/blob/f4f10a90a1bbb32c1b5613354881a0b9e36d9f01/My_Project/Ours_Inner_Loop_Issues_And_Experiment_Stop_Summary_20261211.md)及当前源码。

| 事实 | 含义 |
| --- | --- |
| task_15 旧尝试在 A2 接受后报 `missing declared metric/output field: enclosure_agreement` | critic 的合法调用路径存在未被自测发现的契约缺陷；目前错误会中断任务 |
| task_12 外轮 2/p02 为 3 个 quality、29 个 expected_rejection，quality 来自 2 个 seed | 0.999910 只描述极窄质量子集，不能解释成 32 个案例上的近乎完美功能 |
| 已完成问题均首内轮 READY，阈值为各 A2 自定的 0.60～0.80 | 当前规则允许提前退出；不能据此认定循环上限失效 |
| A2 最终验收最多两次原会话修复已实现 | 该额度没有覆盖 A2 已接受后的 critic 运行错误 |
| 当前并行问题任一异常可以向任务层上传 | 单问题交付失败会阻断其他合法结果的集成 |

### 1.2 目前不能确认的事项

最新提交没有归档这次 `score_ready_repaired`、`critic_retry` 两组运行的完整 critic、case_plan、所有候选分数和 A2 自测/续接记录。旧的 12/08、12/09、12/10 实验目录不能冒充本次记录。

因此：

- 总结只列每问题的最终入选工具分数，**不能据此计算三个候选之间的分差**。
- 可以确认出现了接受后漏指标，但不能断言 `enclosure_agreement` 一定是在拒绝分支或空输出分支漏掉。
- 不能统计“频繁重试”中接口误用、数据不足、critic 编码错误分别占多少。
- 35 项测试、14 项修复相关测试是测试数量，不是运行时重试次数。

后文对源码缺口给出确定修改；对当前具体 critic 的科学缺陷给出可执行的检查与设计要求，不伪造逐个 critic 的结论。

## 2. 保留已经正确的机制

以下不要重做或撤销：

- A1 定义问题、工具目标、消费者和输入输出；每问题独立 A2 准备评价；A3 提交候选工具。
- `score_result(score, measurements)` 的 score-only 接口。
- quality 分数按 seed 平衡精确聚合；expected_rejection 不混入质量均值。
- A3 无权改 critic、case 集、参数或阈值。
- 候选错误、评价错误、不可评分、预期拒绝的语义分开。
- 封存内容、来源、SHA、协议、case 身份及原生会话一致性校验。
- 工作包仅包含执行记录，阶段指引单独提供。
- 原阶段总预算、原会话修复、最多两次 Host 修复、未变数据复用。
- 不向 Agent 提供 benchmark 的私有成功判定阈值。
- 不增加强制内轮数、统一 0.9/0.95 阈值、候选必须分出胜负等规则。

上一轮修复已进入本提交：`paired_output_quality_fixtures` 的 effect probe 路由、`direction_notes` 共享规范化、`boundary_distance` 极值计算；`search.load_state` 也已经改为解析封存原始 `critic.json`，不再把内部规范化对象送回外部 parser。这些不是本轮的新待修问题。

## 3. 修改一：补齐 A2 自测与正式评分的交集

### 3.1 当前缺口

文件、函数：

- `T/self_test.py::run_critic_self_test`：对全部正式 case 执行输入校验和 `classify_case`；`evaluate` 只在 Agent 提交的 output fixtures 上运行。
- `T/validation.py::fixture_preflight`：要求 normal better/worse pair，但 pair 可以完全使用 synthetic 数据，也不要求已有 `case_ref` 对应正式 plan 中的 quality。
- `T/search.py::ProblemSearch.score_all`：对于 quality 输入，合法 normal 和合法 rejection 输出都会进入 critic。
- `T/validation.py::validate_metrics`：`missing="error"` 的适用指标必须存在；`applicability` 自然语言说明不会让 Host 自动跳过检查。

因此存在两种明确缺口：

1. 自测的分数校准可以完全脱离正式质量输入分布。
2. critic 自测没有要求覆盖“quality 输入 + 合法 rejection 输出”这一真实调用组合。

纯函数复现已确认：现有 preflight 接受只有 normal output fixtures 的交付，即使目标声明 rejection；随后合法 rejection 输出触发 `score=0, measurements={}` 时，必需质量指标检查失败。另一个复现确认 3 quality / 29 rejection 的 case plan 可以产生 `evidence_complete=True, ready=True`。

### 3.2 将现有 pair 绑定到真实质量输入

在 `run_critic_self_test` 完成全部 case 分类、执行 `validate_plan` 之后，增加一段纯内存检查：

1. 用 `loaded_cases[case_ref].case.case_id` 与已有 `case_plan` 建立 `case_ref → evaluation_status` 映射。不得靠文件序号猜测对应关系。
2. 所有使用 `case_ref` 的 better/worse pair，其 case 必须在正式 plan 中为 `quality`。
3. 至少有一对 better/worse 使用上述正式 quality `case_ref`。synthetic pair 仍可用于独立数学检查和边界测试，不能独自承担全部功能校准。
4. 不新增 prepare、模型调用、全量 classify 或新数据副本。复用已经计算出来的映射。
5. 报错落入现有 TestReport，指明 pair_id、case_ref、实际分类和位置；使用明确 reason_code，例如 `calibration_case_not_quality`、`real_quality_pair_required`。

伪代码：

```python
status_by_id = {row['case_id']: row['evaluation_status'] for row in case_plan}
status_by_ref = {
    ref: status_by_id[loaded.case.case_id]
    for ref, loaded in loaded_cases.items()
}
anchored_pairs = []
for pair_id, members in pairs.items():
    ref = members[0].get('case_ref')  # preflight 已保证 pair 的绑定一致
    if ref is not None:
        require_fixture(status_by_ref[ref] == 'quality', pair_id, ref)
        anchored_pairs.append(pair_id)
require_fixture(bool(anchored_pairs), 'real_quality_pair_required')
```

当前返回类型是 `CaseRead(case, api, diagnostics)`；这里表达数据依赖，不允许写第二份 case loader。

该检查只证明对照使用正式质量输入，不证明期望答案科学正确；独立答案仍由 A2 根据合法参考、数学关系或可验证定义构造。

### 3.3 对合法拒绝分支补一个必要的评分回归

目标声明 rejection schema 时，在原 `critic_fixtures.jsonl` 中要求至少一个：

- 使用正式 quality `case_ref`；
- 输出经 `validate_output` 确认为 `rejection`；
- `role="example"`；
- 有独立低功能分期望：提供 `expected.score_max`，且它严格低于冻结的 `ready_threshold`，不能只有 measurement 期望而不约束功能分；
- 经真实 `evaluate → assessment → validate_metrics → check_fixture` 路径执行。

不要拿 expected_rejection 输入上的正确拒绝代替它。前者是“本来应该提供功能却拒绝”，后者是“输入本来就应该拒绝”，语义不同。上述分数约束只用于这个明确的功能失败回归，不新增正式所有 case 必须各自超过阈值的 READY gate。

覆盖检查放在 self_test 已持有分类映射的位置；结构验证仍复用 `fixture_preflight`。不要让静态 preflight 重新加载/分类全部 case。

### 3.4 合法但无用的 normal 输出也必须被测到

通过指南要求 A2 在既有 fixtures 中覆盖自身代码真正存在的重要分支，例如 schema 允许时的空结果、无可用方案、合法退化几何、缺可选字段。优先把其中一个作为已有 worse，避免重复造大量样例。

Host 不尝试自动从任意 JSON Schema 猜造所有语义输出，也不引入通用 fuzz 平台。对于语义上不能由 schema 判断的分支，机械检查不能承诺完全覆盖。

### 3.5 明确 measurements 的返回义务

修改 `T/authoring.py::reference` 发布的 metric 说明及 `03_critic_verify.md`：

- `missing=error`：每次进入对应 scope 的合法调用均须返回该指标。
- `applicability` 是说明文字，不是执行条件表达式。
- `output_pointer` 只验证某字段与 measurement 相同，不验证该字段真实正确。
- `missing=unknown` 仅用于确实可缺失的诊断，不会自动扣分，也不能替必要功能证据兜底。

critic 实现使用一个明确的测量/评分出口，或让每条合法分支完整构造结果；不要在 early return 中漏掉必需指标。

**禁止 Host 自动把缺失指标补成 0。** 对误差、距离等指标，0 可能代表完美，自动补 0 会把错误制造成高分。也不要用“捕获全部异常后 score=0”遮住 critic 自己的错误。

对拒绝时没有数学定义的辅助指标，不编造数值；把辅助指标明确为可缺失诊断，另用可独立定义的功能结果量表达拒绝造成的低分。必要测量的缺失依然报错。

## 4. 修改二：把 critic 从“能运行”提升为“能识别功能缺陷”

这一部分主要替换现有 A2 指引和样例选择要求，不增加 Agent 阶段、报告或另一套科学校准系统。

### 4.1 A2 的设计顺序

替换 `T/prompts/a2_guides/01_design_evaluation.md` 中过于抽象的评分设计段落，固定为：

1. **消费者到底用什么。** 明确工具输出会怎样影响下一步决策或调用；从 A1 的 use_plan 和方向记录找出已经观察到的功能缺陷。
2. **什么可独立测量。** 确定输入、授权参考和输出之间能验证的关系；不把历史失败输出当金标准。
3. **先构造合理的坏例，再确定分数刻度。** 坏例保持格式合法、数值合理，但保留本次工具目标要解决的缺陷；不能只用巨大误差、随机向量或乱码。
4. **定义功能分。** 主要分值来自独立功能测量；明确什么错误会造成多大扣分。结构合法、非空、低成本、自报置信度不能占据足以掩盖功能失败的奖励。
5. **确定最低可用质量与阈值。** 阈值从工具对消费者的最低可用功能要求推出；写入原 `scoring.description`，再用独立好坏样例检查。不能先随意选 0.6，再制造包住 0.6 的样例。
6. **提取数据并验证。** 执行 prepare，核实实际参考和 case 分布；数据不支持原测量时，在同一目标内修正测量设计，不伪造可用性。

这些是工作步骤和简短设计理由要求，不要求 Agent 输出长篇思维过程。

### 4.2 同一条输入上的有效对照

复用原 better/worse pair：

- better：达到消费者最低可用要求或具有明确良好功能的输出；不必是现实中不可达到的完美值。
- worse：表面合理、契约合法，但保留一个与 A1 问题相关的实质功能缺陷。
- 两者输入、context、参考一致；只改变要验证的输出功能。
- 数值期望来自独立数学计算、独立参考或可信定义，不从被测 critic 回填。

若该目标存在多个本质不同的必要功能，利用原有 pair/example 覆盖这些不同缺陷；不要对同一缺陷简单复制十个样本充数。

对于接近可用边界的行为，可以在原 `example`/`boundary` 中增加一个合理退化输出，检查误差的小变化仍反映到分数中。不是所有工具都必须拥有连续分数：离散判定工具可以用正确率或其他真正对应功能的评分。

不恢复旧 `calibration_roles`、额外功能门槛布尔字段、单独校准报告或统一打分 DSL。

### 4.3 必须检查的三种虚高模式

| 虚高模式 | 具体改法 |
| --- | --- |
| 大量常数奖励、格式奖励、非空奖励，使真正功能失败仍拿到高分 | 从功能分中移除这类基础奖励；契约检查保留在 Host 原位置，成本等移至诊断或仅作小权重次要项 |
| 宽饱和区，例如误差在一大段范围内全算近满分 | 根据消费者的有效误差尺度设计连续惩罚或有意义的分段评分；用合理退化样例证明不是只有极端错误才扣分 |
| 用候选自己报告的残差、可达性、置信度证明候选正确 | 从实际输出与独立输入/参考重新计算；自报字段可以保留作诊断，不能单独作为真实性证据 |

数学原子只负责正确计算，不负责替 A2 定义“好工具”。例如 `distance3` 计算准确，若比较的两个点都来自候选自报，仍然不能证明预测正确。

### 4.4 通用示例，不是任务补丁

| 工具功能 | 应比较的量 | 不足以证明功能的量 |
| --- | --- | --- |
| 输出位置/方向/姿态 | 与独立参考之间的位置、角度或几何关系误差 | 字段存在、四元数归一、自报 residual 很小 |
| 判断是否满足某条件 | 对合法独立标签/约束的判断质量，并检查误接受与误拒绝 | 总是拒绝、只检查返回值为 bool |
| 生成几何/运动方案 | 方案对原目标的实际满足程度及独立可验证的约束 | 路径非空、点数合规、候选声明 reachable=true |
| 选择下一步动作参数 | 参数对消费者目标的可验证作用或明确的预测质量 | 参数在取值范围内、调用次数少 |

无法离线验证真实接触、抓持或运动完成时，评价声明只能是实际测到的局部功能。不能把几何自洽命名成真实物理成功。若独立依赖提供 IK，就按其真实合同验证，不能把几何近似当作 IK 结论。

### 4.5 离线与在线一致性

修改 `03_critic_verify.md`：当 `evaluate` 与 `output_quality` checker 衡量相同功能时，在 critic 内复用一个纯测量函数，分别适配输入证据与返回格式。

- 相同输入、输出与参考，应得到相同功能测量。
- 在线没有必要证据时返回 unknown，不换成候选自报。
- `execution_effect` 仍看实际动作与关联测量；不能由离线预测分数替代。
- 不把在线 pass/fail 写成全局聚合 READY 阈值比较；二者的观察对象不同。

当前权威文档已有“复用纯 assessment”表述，但实际 A2 guide 没有明确写出；本次应补齐实际提示词，消除文档与实现脱节。

## 5. 修改三：case 分类与覆盖要正确解释，不能靠增加拒绝样本获得 READY

### 5.1 三种分类的唯一语义

在 `02_prepare_cases.md`、`03_critic_verify.md` 和 `authoring.reference` 中使用同一份简短定义：

- `quality`：输入在工具声明职责内，具有评价该功能的必要证据。输入困难、旧方法失败、候选可能失败，都不改变这一分类。
- `expected_rejection`：根据公开输入及已声明适用条件，这种输入确实应该拒绝。不是因为工具当前做不好，也不是因为 evaluator 缺参考。
- `unscorable`：属于待评价功能，但缺少必要评价证据，无法得出可信质量分。

schema 的 rejection 分支只定义拒绝输出长什么样，不自动证明某个输入应被拒绝。

### 5.2 扩充已有摘要，避免新报告

`T/trusted_checks.py::run` 已返回 `case_coverage` 与 `scoring_calibration`，不要再新增一个覆盖工具。

把现有 self_test 摘要扩为：

- 总 case 数及 quality / expected_rejection / unscorable 数；
- quality 的独立 seed 数、各 seed 的三类数量；
- 各类 reason 的简短计数及准确详情入口；
- 现有 Q_bad、threshold、Q_good 和已有 pair 分数差；
- 哪些 pair 使用正式 quality case。

统计直接使用已完成的 `case_plan` 与 `fixture_results`；不重新读整批 trace，不重新运行 classifier，不调用模型生成摘要。

A2 必须在最终提交前检查这个摘要：大量拒绝时逐组核对公开适用条件；若把困难输入或缺参考误划为拒绝，修 classifier，再跑 final self_test。仅改 critic/fixtures/阈值时不重跑 prepare。

`candidate_summary.evidence_complete` 目前只近似表示没有 unscorable，展示层必须明确解释为“所选 plan 中没有不可评分项”，不能显示成“功能覆盖充分”。保留现有字段也可，不为改名增加协议迁移。

### 5.3 不加入任意数量门槛

这次 3 个 quality / 2 个 seed 是明显的审查信号，但不能从这一次实验直接推导“所有工具至少 10 个 case / 5 个 seed”的通用科学标准。

本轮先修分类与真实输入对照，公开覆盖分布。若数据真实只覆盖很窄职责，A2 在既有目标/评分说明中明确可验证范围，不把窄结论表述为广泛可用。A2 应在原会话中修正不能支持目标的评价设计；缺必需数据、零 quality、无有效对照或无有效自测收据等机械可判定缺陷进入有界验收修复，耗尽后按问题失败处理。仅有“样本较少”但全部现行检查通过时，Host 没有新的科学裁判能力，不能声称本方案会自动阻止 READY。不能制造参考，也不能拿拒绝数量替代质量证据。

不能用“再跑两轮 A3”解决 frozen case 集缺少质量证据的问题：同一份过窄评价上产生更多候选不会补充证据。

## 6. 修改四：闭合接受后 critic 实现错误的有界修复

这是稳定性修复，不是允许 A3 看过分数后任意修改评价。只要实现本节，就必须完成整个版本与恢复链；不能只在 `score_all` 加一个 retry。

### 6.1 哪些事件触发修复

可触发：正式评分调用合法候选输出后，critic 抛异常、返回非法 assessment、缺少声明必需指标等明确评价实现缺陷。

不触发：候选低分、三个候选同分、候选代码错误、case 覆盖科学性争议、看到分数太高、模型取消、隔离器/依赖基础设施失败、SHA 或 epoch 不一致。

高分或评价科学性不足反馈给下一外轮 A1/A2；不能在当前比较中反复调到想要的分布。

### 6.2 共用原两次额度

`agent.py` 增加精确错误类型，例如：

- `CriticInvalidEvaluation`：合法评分调用中评价失效，携带 epoch、version、case_id、失败详情引用。
- `A2PreparationFailed`：已确认没有剩余修复机会或原阶段预算耗尽的业务终态，携带 final_reason 和可核验终态记录。

最终交付拒绝和接受后的评价返修共用同一个 A2 根 job 的 repair_index，合计最多 2；不是各给 2 次。继续原 native session、原工作区、原阶段预算，不新开整段 A2，不重新注入完整材料包。

如果剩余预算不足，记录问题失败，不偷增预算。第一次发现问题时不消耗一个空修复名额后又立刻申请第二个；授权、派发和终态沿现有 durable job 记录恢复。

### 6.3 限定运行期修复范围

Host 发给 A2：错误类型、指标/位置、准确 case_ref、合法失败输出、原 epoch，以及允许修复范围。大输出继续用现有可直达记录入口，不全部内联。

未来 A3 输出不在最初 A2 的授权清单内，不能假定旧 packet_read 已有该入口。短输出可放在修复反馈；大输出由 Host 作为精确的不可变 repair 附件发布，continuation 记录其身份和附加授权。只授予该错误所需对象，不开放任意路径，不改写原 `capability.files`。自测收据绑定本次使用的新 fixture 和 repair 附件；内容未获授权或 SHA 改变仍报完整性错误。

允许：修 `critic.py` 的实现错误；向现有 fixtures 添加该失败组合的独立回归。原独立对照及其期望保留，不能把旧期望改成新实现的输出；如果必须修改原答案或评分规则才能通过，按评价设计缺陷交给后续外轮重设计。

冻结不变：A1 问题与目标、target、prepare_inputs、正式 case 集、分类结果，以及**整个原始 `critic.json`**，包括 metrics、effect_checkers、references、parameters 和 scoring。完整 tool contract（包括 `local_goals`、`primary_goal_ids`）也必须相同，不能只核对输入输出 schema。原有独立对照不能为了通过而被删除或放宽。

如果修复需要改变这些评价设计内容，就不作为本轮技术返修接受；保留证据，结束该问题并交给后续外轮重新设计。这样避免把候选比较变成评价标准反复调参。

### 6.4 封存与新 epoch

相关文件：`agent.py::a2_job_chain/final_stage_delivery/require_active_stage/Stages.run`，`search.py::prepare_evaluation/accept_prepared/load_state/run/score_all`，`trusted_checks.py`。

实施要求：

1. 原 A2 acceptance、delivery、seal、problem_state、epoch、内轮 receipt 永久保留。不能把曾经接受的交付改写为“从未接受”。
2. 在现有 attempts 结构中增加 Host 授权的评价修复 continuation，记录前驱 job、旧 epoch、失败记录引用、全局 repair_index。它与最终拒绝后的 continuation 共用一条授权链，不另建无限 revision 流程。
3. 只有授权中的活动 repair leaf 才能调用 prepare/self_test 的必要入口；其他已接受/已关闭阶段仍禁止写入。此类修复固定 target/preparer，正常不会重新 prepare。
4. 新评价形成新 epoch，冻结状态按 epoch 保存，例如 `evaluations/<epoch_id>/problem_state.json`；原根目录 state 保留为初版。当前有效评价由授权链中已接受的新版本确定，不靠修改旧收据冒充原评价。
5. 新 repair 接受记录保存在对应 attempt，引用新 epoch 和前驱。恢复解析只认完整授权链；禁止孤立 attempt、分叉、预算重置、第三次修复。
6. 所有已生成并参与比较的候选在新 epoch 下统一重评。旧 epoch 的 score、READY、冠军和 feedback 不再参与新的排名。
7. tool 源码、输入、上下文和依赖身份全部未变时，复用 `IsolatedCalls` 既有调用缓存里的原始工具输出。评价代码变了必须重新调用 critic。不能仅重评触发报错的那个候选。
8. 修复不算新 A3 内轮；保留已生成候选，不让 A3 为相同候选再推理一次。新 epoch 的结果/feedback/receipt 使用 epoch 作用域，不能覆盖旧文件。
9. 后续 A3 看到新 epoch 的完整比较摘要，且继续无权修改评价。

补充绑定要求：工具 artifact 的 identity 来自原 code、contract、prepare 和依赖；在这些全部未变时保留原 tool version。新 handoff、`C_t` 与程序 registry 的 evaluation/epoch 引用必须指向新评价；在线 effect 取新 epoch 的 critic 代码，不能沿用失效旧 evaluation。

`preparation_summary` 当前还会要求历史 A3 的 `stage_context.evaluation_version` 等于当前 state.epoch；这一检查必须同步改为：已生成候选可以来自同一问题授权修复链中的祖先 epoch，但其完整 contract、prepare、case 绑定必须与新版本一致。原 A3 输入与收据不改写，保留“当时看到哪个评价版本”的事实；当前分数、冠军和反馈只取新 epoch。所有直接读取根目录 `problem_state.json` 的调用点统一通过当前有效评价解析函数，避免一部分取新版、一部分仍取初版。

这是异常时所需的局部评价版本处理，不建立数据库、通用迁移平台或新的 Agent 阶段。

### 6.5 必须同步的旧文本

替换以下位置“绝不返回 A2”或“只有最终交付可修复”的旧表述：

- `prompts/evaluation_prepare.md`；
- `prompts/inner_propose.md`；
- `prompts/a2_guides/03_critic_verify.md`；
- `views.py` 发布给 A3 的 `stop_condition`；
- `authoring.py::reference` 的生命周期说明；
- `OURS_IMPLEMENTATION_PLAN_new.md` 中 A2 修复、A3 冻结、恢复章节。

统一规则：**A3 不能改评价；Host 只因明确实现错误授权原 A2 的有界技术返修；共用两次额度，新 epoch 全候选统一重评；低分和同分不触发返修。**

## 7. 修改五：明确问题失败，不让一个问题拖停整任务

### 7.1 不能用宽泛捕获

`T/search.py::require` 也把部分 frozen identity、source hash、epoch 不一致抛成 `DeliveryError`。因此禁止在 controller 写：

```python
except DeliveryError:
    continue
```

只处理经过验证的 `A2PreparationFailed` 等业务终态。取消、完整性问题、基础设施错误原样上抛。正式 `IsolatedCalls.execute` 已会把 `infrastructure_error` 提升成 RuntimeError，不需要为一个不存在的“基础设施被计零”问题再加机制。

### 7.2 controller 与摘要一起改

文件：`T/controller.py::_search_problems/delivery_summaries`，`T/search.py::preparation_summary`。

- 并行问题各自返回成功结果或已核验的 failed 结果，保留其他问题的合法 Top1。
- 一个问题 failed 不伪装 prepared，不生成假 handoff，不进入工具候选集。
- 删除“只要有 prepared 但无 candidates 就整任务抛错”的一般化处理；改为清楚记录实际无候选原因。
- `preparation_summary` 从 A1 问题清单出发，分别处理有有效评价状态与明确 failed 终态；不能要求每个问题都有 acceptance 和 problem_state。
- `delivery_summaries` 对 failed 只使用问题目标和失败原因，不能读取不存在的 state。
- 通过已有 `previous_preparation` 通道把短失败原因交给下一 A1，不增加另一个分析 Agent。

### 7.3 零工具、全部失败与外轮推进

保持三种情况区分：

| 情况 | 处理 |
| --- | --- |
| A1 合法提出零个新工具问题 | 按原规则进入 A4，用现有工具优化程序 |
| 部分问题失败，其他问题有合法工具 | A4 接收合法工具与简短失败事实，正常真实执行 |
| A1 提出问题但所有问题最终失败、没有有效工具交付 | 按停实验总结要求结束本外轮的问题优化尝试，推进剩余外轮；保留当前演化历史最优和 Pool，不重跑 Fix，不伪造执行 wave |

最后一项采用明确的 `PROBLEM_OPTIMIZATION_FAILED` 外轮终态，而不是伪造正常完成 receipt。`run_task` 恢复时先识别这一终态：它没有 wave、没有新的程序排名、没有 A5 发布，不应调用 `restore_selection`。下一外轮仍使用既有演化最优（没有则 Fix）作为参考，且看到失败原因。

终态必须绑定 outer 序号、A1 清单身份、失败汇总身份、`before == after` 的 Pool 和未变的演化最优。恢复时验证这些内容，不能只看到 reason 字符串就跳过。该分支不向 waves/seen 添加记录，不把 success 改为 true，不运行 A5。当前 campaign 与 `interpretation.check_waves` 枚举实际存在的 wave 文件，可以保留其行为，不补造空 wave。

五个外轮都失败仍按上限结束，不无限重开外轮。如果没有演化程序，最终评测沿原有“无演化结果”分支处理 Fix，并如实标注，不创造历史最优。

“全部失败推进外轮”与“A1 正常选择只改 code”不能混为一谈；不要因为新增失败出口而破坏原来的零新工具路线。

## 8. 恢复与版本：本轮不要顺手放松全部检查

当前 `stage_runtime_revision` 将 controller/search、提示词、验证器、执行器统一绑定。它确实会使控制流修复影响旧阶段恢复，但简单删掉哈希校验会引入更严重的混用。

本轮处理：

1. 新流程先在独立验证目录验收，不能直接把新源码覆盖正在运行的 Python 进程并宣称生效。
2. 已完成阶段通过原 seal/receipt/epoch 恢复，不能重新派发模型、重跑基线。
3. 未完成的已签发模型阶段继续使用其原冻结运行时；如确需采用新协议续跑，显式创建后继 attempt 并保留前驱，不改旧版本号。
4. 不为修 A2/critic 顺手实现跨 campaign、跨 run 的任意拼接恢复。task_15 的独立重试与主目录必须保持不同 attempt 口径。
5. 若后续拆分“科学执行语义版本”和“编排版本”，单独验证输入、评分、隔离、prompt 及工具授权是否不变，再实施；不能只从哈希列表移除 controller/search。

本方案中新增的运行期修复链适用于按新协议签发的运行。旧实验是否能安全采用它续跑，需要原目录与原运行时的专门恢复验收；不能用单元测试代替这一步。

## 9. 给 Agent 的提示词修改文本

保持三份渐进 guide，不把所有细节塞回首屏。下面是关键英文段落；合并时替换旧重复段落，不做追加式堆砌。

### 9.1 Design guide

```text
Start from the consumer's required function and an observed failure in the issued
direction records. Identify what can be measured independently from the tool's
claims. Historical outputs are observations, not automatically correct labels.

Use a plausible, schema-valid output that retains the functional defect as a
negative control. An absurd output alone is not enough. Define a score whose useful
range covers realistic candidate behavior: substantive errors must lower the score,
while formatting, confidence and claimed residuals must not establish correctness.

Set ready_threshold from the minimum useful functional quality of this tool. Explain
the formula, scale and threshold in the existing scoring description. Then verify
independent good/bad examples; do not pick a convenient threshold just to pass them.
At least one paired comparison must use a real prepared quality case.
```

### 9.2 Prepare guide

```text
Keep difficult in-domain inputs as quality cases when evaluation evidence exists.
expected_rejection means the public input truly requires refusal under the declared
tool contract. Missing evaluator evidence is unscorable, not correct rejection.

After classification, inspect quality counts and seeds separately from rejection
counts. Check the reasons for large rejection groups. Use the existing coverage
summary and direct case reads; do not create another dataset or report.
```

### 9.3 Critic guide

```text
Test realistic legal outputs, including important empty/degenerate/no-result paths
allowed by your schema. If rejection is declared, include an example where a real
quality input receives a legal rejection output and verify its low functional score.
Every evaluated branch must satisfy its declared measurement contract. Never fill
missing measurements with zero merely to pass validation.

For the same functional property, evaluate and output_quality should share a pure
measurement function. Missing online evidence yields unknown, not a claim copied
from the candidate. Physical execution effects require associated execution evidence.

Fix the reported defect and reuse unchanged preparation. Host may authorize a short
technical repair in this same conversation after a formal critic error. Final-delivery
repairs and runtime repairs share two continuations and the original stage budget.
Such a repair cannot change the issued goal, tool I/O, frozen cases or READY threshold.
```

运行期返修部分必须在第 6 节代码实际实现之后才注入；文档不得先宣称已支持。

## 10. 验收用例

现有测试目录：`My_Project/scripts/ours/tests/`。扩展现有 `test_a2_authoring.py`、`test_a2_repair.py`、`test_score_ready.py`，必要时增加一个 focused runtime-repair 测试文件。不恢复大量已废弃机制的测试。

| 编号 | 输入或触发条件 | 必须得到的结果 |
| --- | --- | --- |
| A01 | pair 全 synthetic | 明确要求至少一对正式 quality case；不启动额外模型 |
| A02 | pair 引用正式 expected_rejection case | 校准拒绝，指向 pair/case，而不是当 quality 校准 |
| A03 | pair 引用正式 quality case，独立期望正确 | 正常通过；无额外 prepare/classify |
| A04 | schema 允许 rejection，但没有 quality×rejection fixture | 自测明确失败 |
| A05 | quality×rejection fixture 的 critic early return 漏必需指标 | A2 自测失败并定位指标，不等 A3 |
| A06 | 同分支返回有定义的低分与合法测量 | 自测通过；不自动补 0 |
| A07 | schema 允许空 normal 输出，critic 漏字段 | fixture 运行捕获错误；schema 禁止空值时仍属 contract error |
| A08 | metric.applicability 写“仅非空适用”，missing=error | 文本不能绕过真实检查 |
| Q01 | 合法输出保留已知关键缺陷，自报 confidence=1 | 独立功能分低于有用输出，不能靠自报抬分 |
| Q02 | 只改自报 residual，真实功能输出不变 | 功能分不提高 |
| Q03 | 合理范围内功能误差逐渐变大 | 按声明刻度反映恶化；不只极端坏例才扣分 |
| Q04 | 两个输出功能等价或均精确正确 | 允许同分，不强行制造候选差异 |
| Q05 | 当前方法仍有缺陷，但旧常数/格式奖励可使其高分 | 新功能评分不被基础奖励掩盖；校准明确识别该缺陷 |
| C01 | 3 quality / 29 rejection / 2 quality seeds | 摘要如实显示；拒绝不进入质量均值，不称全场景近满分 |
| C02 | 输入困难但在域内且参考可用 | A2 的独立分类 fixture 期望 quality |
| C03 | 必要评价参考缺失 | 不伪装成成功或正确拒绝；按真实分类与证据处理 |
| O01 | 离线与 output_quality 同证据同输出 | 共享功能测量一致 |
| O02 | 在线缺证据或只有预测而无实际效果 | unknown 或仅报告预测，不冒充物理成功 |
| R01 | 已接受后 critic 对合法输出缺字段 | Host 授权原 A2 技术返修，A3 无法改 critic |
| R02 | 已用一次最终修复，之后运行期再修一次 | 总 repair_index=2；不能再获第三次 |
| R03 | A2 原预算耗尽 | 不新增预算，形成问题失败终态 |
| R04 | 修复时试图改 τ、case、分类、参考或 I/O | 拒绝该修复，不悄悄改变当前比较 |
| R05 | 技术修复通过 | 新 epoch 全部候选重评；工具输出身份未变时复用 |
| R06 | 修复授权后、派发前崩溃 | 恢复原 job；不双派发、不重置额度 |
| R07 | 新评价已接受、尚未重评完时崩溃 | 继续同一新 epoch，旧结果不混入、不再返修一次 |
| R08 | 某问题耗尽，两问题合法 | 两个合法结果仍进入 A4；失败摘要不读取不存在的 state |
| R09 | 全问题明确失败 | 按终态推进外轮；不重跑 Fix，不生成假 wave/READY |
| R10 | A1 正常零问题 | A4 原有仅优化 code 路径仍有效 |
| R11 | seal/epoch/SHA 不一致、取消或基础设施失败 | 保持停止；不得被问题级降级吞掉 |
| R12 | 已完成阶段恢复 | 模型调用数、物理执行数不增加，已有结果保持 |

Q/C/O 类测试需要可信的独立期望，不得用被测 critic 生成自己的答案。A01～A08 验证的是机械链路，不足以替代真实 critic 的科学审查。

再加入三个组合恢复用例：失败外轮→成功外轮→进程恢复；连续五外轮失败后仅沿原无演化分支评测 Fix；失败外轮后下一 A1 能正确装配 previous_preparation。Q01～Q05 使用受控功能示例验证评分原则和新提示词装配，不能自动证明任意 Agent 新写的 critic 都科学有效。

## 11. 实施顺序与实验验证

1. 先完成正式 quality pair 绑定、合法输出分支自测、metric 说明；以明确复现验证错误能在 A2 暴露。
2. 同步重写三份 A2 guide，扩充已有 case_coverage，核对实际装配给 Agent 的文本与工具参考。不要只改根目录 MD。
3. 完成受限运行期返修、共用额度、新 epoch 重评及问题失败摘要；必须整体测试，不能只接上部分 try/except。
4. 验证恢复和全部失败外轮终态；保持原输入、权限、缓存、物理执行身份及历史最优选择规则。
5. 先运行小规模真实 A2→A3 流程，确认准备成功率、每次自测错误类型、评分函数异常数和功能对照结果，再开展完整多任务实验。

后续归档直接导出已有记录，不新增 Agent 报告：

- A2 自测次数、失败 reason_code、Host repair_index、是否重复 prepare；
- 每个候选的正式分数、关键功能测量、quality 数与独立 seed 数、阈值、退出原因；
- 独立对照分数和是否使用真实 quality case；
- Top1 的实际使用次数、在线可观察效果与任务结果，明确 unknown；
- 本轮有效 attempt 与旧失败 attempt 分开统计。

评价是否改善，不以“终于跑了三轮”为标准：

- 若首轮工具已经达到真实功能要求，首轮 READY 正常。
- 若工具仍有合理可测的缺陷，critic 应能扣分，并让 A3 得到可用于改进的反馈。
- 功能等价工具允许同分；不同源码不必有不同分数。
- 提高离线分数有效性不等于保证任务成功；还要确认 A4 实际使用工具且使用方式符合合同。

## 12. 本轮检查结果与限制

已读取本次停实验总结，并比对 `1289fa50 → f4f10a90` 源码修改；未改运行源码。

本地运行当前 35 项测试：首次 26 项通过，5 项因测试依赖的 `/data-training/lyt/outputs` 目录不存在报错；建立测试目录后单独重跑这 5 项，全部通过。其余 4 项涉及隔离执行，在本环境出现 worker 无结果或 `old worker tree not isolated`，不能计为通过，也不能直接认定为仓库逻辑错误。未关闭隔离来强行通过测试。

因此本轮得到的是 **31 项现有测试通过、4 项受本环境隔离执行条件限制**，以及独立的纯函数缺口复现。本文提出的新修复尚未实施，不能把现有测试数字表述为新方案已验收；没有运行真实模型或机器人复验。

本轮最小有效改动的核心是：让少量自测样例更接近真正功能失败，明确每条合法返回路径的评分义务，让既有分类与分数摘要帮助 A2 修正设计，并把不可避免的实现错误放进严格有界、可恢复的局部修复链。无需再增加一套庞大的评价机制。
