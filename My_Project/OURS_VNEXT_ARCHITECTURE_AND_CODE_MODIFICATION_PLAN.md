# Ours v5 精简修订：完整架构、Agent 提示词与代码修改计划

> **适用范围**：交给 Codex 直接实施的完整规格，不是只读建议。基于 `yutonglilili/benchmark_new` 的 `main@3178d28d1aa3fe4480c784c89bc65f7ab0138789`（2026-12-03，`12.3新架构修改`）；所有代码路径相对于 `My_Project/`。先检查实际工作树及后来提交的修复，**不回滚不冲突的代码**。本文替代仓库中同名旧 vNext 实施文档的过时规范；更新仓库 `OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN.md` 和 `OURS_IMPLEMENTATION_PLAN_new.md` 的**现行方法章节**，历史实验、历史实现说明仍保留为历史，不能将新旧规范混为一谈。
>
> **目标**：保持任务驱动的 Tool/Skill 自进化主链和可信评测，取消不产生学习收益的强制程序消融、脚本质量准入门槛和过多的包装/离线准备工作。严格遵循“**从根因精简旧逻辑，不叠加平行机制，不添加 Agent 阶段，不用复杂兜底掩盖接口错误**”。
>
> **本次只提供规格和修改计划**：不声称已完成下面的代码改动或 v5 GPU 验证。

---

## 0. 明确结论：当前 v5 的哪些机制必须修改

### 0.1 对程序消融和“奖励”的准确判断

当前 `trial_report.py` 计算的是 **同 seed 的 gained/lost、progress 差、实际候选调用和准入资格**；`pool.py` 用这些数据或 `independent primary pass` 判断某候选是否可添加。这**不是**用于更新策略的标量强化学习 reward：

- A3 用冻结 case/critic 做离线演化选择；不是从该 `trial_report` 的 reward 训练或调整生成策略。
- A4 仍用正式开发任务成绩选择完整程序；没有拿 `trial_report` 计算的信号来优化下一份代码的确定性策略。
- A5 原本是 Agent 自主综合真实证据维护池；v5 又加入写死的 `eligible` 质量门槛，逻辑重复且可能错误排除真正有价值的工具。

因此**本次不引入新的 reward model、权重公式、contextual bandit 或因果归因系统**。也不因“想研究工具效果”就强制产生一个 B 与若干指定变体。只有在 Agent 认为具有实际比较价值时，才设计并解释相应的对照程序。论文中应诚实表述为：**离线 critic 引导的工具候选进化 + 真实任务反馈驱动的 Agent 工具库维护**；不声称已经实现可归因的工具级强化学习奖励或严格的工具算法消融。

### 0.2 本次最终决策清单

1. **Tool Pool = Skill Library**：原始公开工具 locked；生成工具可增删改合并拆分；本轮新候选可以在同外轮由 A4 使用。工具卡描述可复用功能，不按具体程序行号定义。
2. 继续 **每外轮一次 A12、分析 1–3 个问题**；Q 为 `perception/navigation/manipulation/motion/recovery`，可同 Q 多问题。保留当前全局工作包、五方向工作包和历史 trace 选择方法。
3. **选中问题每个最多 3 轮 A3、每轮恰好 3 个新候选**，在冻结 case/critic 上正式评分，保留历史 Top1、READY 允许提前交付。每问题最终最多一个 Top1，本外轮最多三个候选工具。
4. **任何问题都按“产生新工具候选”处理**。认为旧生成工具不好时，旧工具可供参考，但不必与它保持输入输出兼容，也不必在 A3 离线比较它。旧工具不被覆盖；A5 根据真实证据决定新旧保留、替换或共同保留。
5. **A4 以任务成功为目标，主动优先考虑新候选工具并尽量实际使用其输出**，允许修改完整控制程序。最多五个有明确目标的程序；可以有对照，但**没有强制 B、程序角色、`program_plan.json`、必选消融组**。工具未调用不是程序失败，使用次数不奖励。
6. **A5 由 Agent 结合真实任务结果、实际工具调用与已知局部效果自主决定**。移除代码设定的 `eligible / primary_pass / positive_task_comparisons` 质量门槛；宿主仍做候选身份、锁定 API、不可变版本、依赖等**结构完整性检查**。Agent 必须如实区分“已调用、未调用、效果未知、观察到的局部改善”，不能凭离线分数声称真实有效。
7. **Rebuffer 机制不重构**：`records.history` 全局和五方向包来自近期 `fresh` trace；离线 cases 仍由 `context_index.merge_contexts` 从近期允许真实 `wave.rows` 收集 context，沿用 `context_operations → prepare_inputs → ordered_entries → 冻结`。不新建语义索引、功能位置库或策略经验池。
8. 优化脚本耗时与材料**只做必要的简单改动**：减少六包中重复工具源码/统计和重复加载；对真正读取的证据做摘要校验，避免索引阶段反复校验所有无关附件；收窄 prepare 的 operation 来源和默认加载的 A3 材料；保留每次独立隔离执行、采样、可信 provenance、恢复语义。
9. **删除实际不可达的 A1/A2 生产角色兼容**及失效提示词、错误命令和角色假设，同时迁移**有价值的** critic 绑定／隔离回归测试到 A12，不是为了“代码干净”删掉安全测试。
10. 不更改 12 开发 seeds、固定评分、validation/held-out 规则、每阶段 3000 秒、离线工具隔离 300 秒、Codex/DeepSeek 路由、Native/resident/MPS、清理与可信恢复。

---

## 1. 最终 Ours 主循环与阶段职责

```text
正式工具池 P_t（locked 原始工具 + 已发布生成工具）
           + 真实开发执行记录 W0, W1 ...（现有 trace/monitor/effects）
                            │
                  原全局包 + 五 Q 方向包
                  原 context index（独立于工作包）
                            │
   A12：一次任务级分析，选 1–3 个具体可优化问题
        每问题：Q / 功能目标 / 使用设想 / preparer / 固定 case / critic
                            │
   A3：每问题独立最多 3 内轮，每轮 3 个新候选
       统一 case/critic 比较 → Top1 保留 → READY 可提前退出
                            │
                C_t = 每问题至多 1 个 Top1（总 ≤3）
                            │
   A4：以完成任务为目标，基于 P_t ∪ C_t 设计 ≤5 个完整程序
       优先主动考虑并有效接入新候选，必要时设计有用对照；不强制 B
                            │
   正式开发执行：同一 cohort 任务成绩、真实调用、已有 checker 效果
                            │
   A5：Agent 审阅这些事实，选择库中生成工具的增删、替换、合并、拆分
       宿主仅校验所请求的版本操作是否合法，提交原子池快照 P_(t+1)
                            │
                          下一外轮
```

| 阶段 | Agent 决策（仅其职责） | 宿主/脚本（仅其职责） | 输出 |
|---|---|---|---|
| A12 | 基于当前任务、现有程序和执行证据选问题；定义每问题功能、Q、preparer、critic、READY、建议使用方案 | 准备已授权历史包与 context index；执行真实 context preparer；冻结 target/cases/critic；保存问题身份 | 1–3 个冻结问题 |
| A3 | 按本问题写三个不同候选；分析上一轮冠军和失败，下一轮继续演化 | 每候选每 case 隔离运行、统一评分、保留 Top1、判断 READY、冻结候选版本 | 每问题一个 Top1 |
| A4 | 为当前任务写更好的完整代码；优先使用合适的新候选并消费输出；选择有比较价值的最多五份程序 | 验收/封存程序与工具依赖；按完整开发 cohort 真实执行；记录实际调用；按原规则选程序冠军 | 当前程序赢家与真实 wave |
| A5 | 阅读最新一轮的完整任务成绩、工具调用及效应统计；审慎自主维护工具池 | 校验操作身份、locked 限制、当前候选存在、原子事务；保存快照 | 下轮正式池 |

### 对工具与程序的约束

- 工具卡以功能、输入输出、适用条件、实现方法和限制为中心，不要求写“在哪个旧程序第几步用到”。
- A12 的 `use_plan` 是**当前任务的试用设想**，不是工具唯一使用位置。A4 可根据控制策略调整实际接入方法。
- 原始 API 和正式生成工具都可被 A4 调用；生成工具可嵌套调用已允许的其他工具。原始 API locked；新候选的确切版本在正式 A5 前不改写。
- A5 可以保留旧生成工具并同时接纳功能相近的新工具，也可替换；不要求一个新工具与旧工具具有相同 I/O 或 `critic`。
- 即使赢家程序引用的生成候选最终未入池，其冻结程序依赖和旧别名仍保留，以便下一外轮继续执行；不将这个继承自动视为正式入池。
- Q 由 A12 在 `problems.json` 定义，宿主传至 target/contract/critic/A3/候选/真实效果。Q 是粗功能分类，不是固定五条内循环或跨 Q 调用禁令。

---

## 2. A12：任务驱动问题选择，统一新工具候选语义

### 2.1 输入和推理顺序

1. 先读**当前程序**及全局工作包的最新任务表现、代表成功/失败、已知工具真实使用结果。
2. 结合任务瓶颈按需查阅相关 Q 工作包、工具卡和适用的原始公开 API；**不需要把六个包全部全文读完**。
3. 选 1–3 个足以解释当前瓶颈、且具有可设计的计算功能与离线评价方法的问题。没有强制“五 Q 分摊”，同方向可有两个问题；不足三个不凑数。
4. 每问题写功能目标、I/O、当前使用设想以及独立的 `prepare_inputs.py / critic.py / critic.json`；在一个 A12 会话预算内完成准备与验收。
5. 当前任务尚未全成功时不走“正常零问题”。如果证据或历史输入无法支持**任何**可验证工具问题，明确报出这次分析失败，**不编造 case**，也不额外启动自动诊断 Agent。

### 2.2 精简 `problems.json` 合同

移除 `kind:new_tool|improve_existing` 和强制 `source_tool` 两个字段及其特殊代码分支。它们不影响 A3 的接口、准备或正式评分；历史工具是否值得替换只在 A5 决策。新的结构为：

```json
{
  "problems": [
    {
      "id": "p01",
      "Q": "manipulation",
      "problem": "Observed task bottleneck, its evidence and the intended improvement",
      "use_plan": "Where real inputs come from, how the output may be consumed, and what to observe"
    }
  ]
}
```

如果问题来自某个旧生成工具，可以在 `problem` 中引用它的**当前合法版本别名**，作为背景；宿主不要求新候选继承该工具的 I/O，也不因此覆盖旧版。这不是新增一个强制字段。

### 2.3 冻结与数据来源

- 继续调用 `prepare_cases({"problem_id":"p01"})`，每个问题独立根目录，成功后冻结对应 target/preparer/cases。
- **case 仍来自完整允许历史的 `context_index.merge_contexts(waves)`，不来自工作包抽中的36条trace。** `context_operations` 指明可接受的真实公开 operation；preparer 在单条 context 上检查适用性。
- critic 继续统一产出 `score/READY` 和真实效果 checker；不把任务成功当作所有工具的因果奖励。
- 为避免每个问题反复遍历不相关的全部 observation，新增要求：**`target.json.context_operations` 必须为非空、明确存在的 operation 名称列表**。允许列多个确实需要的来源，不增加复杂条件语言；A12 从现有公开 operation 概览选择。不得通过省略该字段触发无界全库扫描。
- 每 seed 最多四个有效 case，保持当前 `ordered_entries` 成功/失败及程序均衡、确定性、冻结身份和失败排除语义，不另造采样策略。

---

## 3. A3：现有演化机制不再扩大

- 各问题独立 A3 会话与冻结 case/critic/epoch，同 Q 问题也不能共用搜索状态。
- 三个新候选/内轮；原冠军缓存并参与后续排名；全部新候选退化时保留原冠军；最多三内轮，**当前 Top1 全部 case READY 时直接提前结束**。
- 每个新候选可参考任一允许的库内工具或上一轮冠军；不强制修改/继承“源工具”。上一版正式生成工具不会被 A3 覆盖。
- 不跨不同问题比较 critic 数值，也不把最早有效候选 `U_ref` 声称为原正式工具的性能基线。
- A3 默认挂载：冻结目标、输入例、critic、当前 Top1、最新一轮三候选的简短成绩与少量错误证据、必要依赖；方向代表材料作为可按需查看的辅助。**不默认重复封装每个 case 的整份 snapshot/facts 或历史九个候选的全部源码**，除非真实测试/来源绑定器确有消费者。
- A3 只能更改 tool.py/card.json，不能更改 A12 target/preparer/case/critic、程序策略或池快照；正式排名仍由宿主执行。

---

## 4. A4：任务优先，主动使用工具，不强制消融

### 4.1 核心语义

A4 是**完整程序策略优化阶段**，不是“给 A12 的候选找调用位置”的 Agent。它可以修改动作顺序、控制参数、感知使用、接近方式、抓取/放置/恢复流程，优先以完成任务为目标。

**但**这外轮已经为 1–3 个工具花费了离线演化成本，A4 必须认真审阅这些新候选，**优先探索它们如何真实参与下一份代码**。优先创造“输出真的影响后续动作或判断”的程序，而不是仅把工具注册到 registry 或无效调用一次。若候选与更优控制策略确实不兼容，允许不使用，不能为了使用率牺牲任务完成率。最终成绩不增加工具使用奖励。

### 4.2 完全撤销强制程序计划

**删除**：`program_plan.json` 强制交付、`delivery.program_plan()`、必选 `baseline B`、`shared_control/tool_ablation/joint_test` 等枚举、`not_tested` 强制说明表、按程序计划生成严格组合的 `trial_report.py`。A4 可以根据实际需要提交 **1–5 个有效且不同的程序目录**，不必凑数。

推荐的、有信息价值的程序选择（**提示词建议，不是宿主校验**）：

- 一份针对当前任务瓶颈的主要完整程序，尽可能合理使用合适的新候选工具。
- 如果一个候选存在两种实质不同的接入方法，可以给出一个替代策略；或比较同一关键决策采用已有工具与新候选的差异。
- 当候选可能互补，可尝试组合；当有明显的程序级策略改善，可以提交一份不依赖新工具的完整控制流程作为比较。
- 不应为了“消融”机械生成 B、B+T1、B+T2、B+T3，更不强制代码结构完全相同。Agent 自行判断是否值得对照；不得在统计中把不同程序的成功差说成工具的独立因果收益。

### 4.3 与真实结果的衔接

- A4 的正式交付回到 **原有程序目录**：`<name>/policy.py`、可选 `helpers/*.py`，不增加新的强制 JSON 协议。
- 保留 `Builder.build/verify`、冻结 registry、公开 API、候选别名、当前 incumbent 的已封存工具依赖、真实调用 monitor、开发 cohort 和官方 `records.winner()`。
- 对 `<=5` 的目录作明确数量校验。**超过五个应报提交不符合要求，不要像旧代码一样按目录排序悄悄截断**；相同程序 identity 去重或按现有不合法规则拒绝，避免额外执行相同版本。
- `programs()` 在封存后的结果中只发布实际接受的程序集合；不要生成一个不存在的“B identity”，不再创建 `program_plan.json`。
- 新候选未进入程序调用、实际调用为零、调用 raised 或有效输出被使用这几个事实应从现有记录如实区分；**不构造奖励或硬性准入门槛**。

### 4.4 面向 A4 的英文主提示（建议替换 `prompts/program_compose.md`）

> **This complete prompt is implementation text. Keep it role-specific; append it after a concise shared `common.md`.**

```markdown
## A4 — Compose and improve task programs

Your primary objective is to produce the most reliable complete control programs
for the current task, within the existing official execution contract. You may
improve any part of the program: perception use, motion and manipulation logic,
control flow, recovery, parameters, and use of available tools.

This outer round has already invested in up to three newly evolved candidate
skills. Treat these candidates as first-class tools, not merely as reading
material. Start by reading each candidate's **reusable functionality** and the
A12 `use_plan`; identify what public observations it needs, what it returns,
and how that return could change a meaningful decision or physical action in
this task. Prefer genuinely integrating suitable new candidates when doing so
can help accomplish the task. The candidates are available now even though
they have not been promoted into the formal skill pool.

For a proposed use, obtain the required real public input, call the exact
published tool alias, and consume the returned value in subsequent control.
When an effect checker applies, use the existing tools.effect scope to relate
the tool output to the actual public actions. Merely importing a tool, having
it in the registry, or calling it and ignoring its output is not useful
integration. A candidate may be inapplicable; do not force a meaningless call
or weaken a better task strategy to increase usage counts.

Submit **one to five** distinct, runnable, full programs in separate folders:
  <proposal_name>/policy.py
  <proposal_name>/helpers/*.py       (optional)
Each policy.py defines run_task(public, tools).

Use your program slots deliberately. Prefer a small set of substantive,
task-relevant hypotheses; you may compare alternative ways to use a candidate,
a meaningful program-level control change, use of an existing tool, or a
candidate combination. A shared baseline and formal tool ablations are
**optional**, never mandatory. Do not generate unrelated variants just to
reach five programs. If different programs change both the skill and the
control strategy, do not describe their score difference as proof of a tool's
independent causal contribution.

Use the frozen tool aliases and signatures in the authorized catalog. Previous
incumbent bindings remain fixed. Public APIs may be called directly and
ordinary local helpers remain program code, not registered pool tools.

Inspect relevant evidence and code once, implement the chosen programs, and
run concise import/signature/control-flow checks. A local stub is not a
physics simulation; do not build a substitute simulator or reinterpret
local checks as task success. The official development execution and
scoring are performed by the host after submission.

Deliver only the complete program folders, then stop. Do not redo A12 problem
selection, revise A3 candidates/critics, maintain the pool, or perform
another stage's work. No new policy-reward or tool-usage bonus exists.
```

---

## 5. A5：真实结果交给 Agent 判断，去掉脚本效果门槛

### 5.1 当前门槛的实际位置

`Pool.transaction(...,eligibility=...)` 在 `add()` 内强制 `actual_calls`，且必须有 `primary_effects.pass` 或 `positive_task_comparisons`；`trial_report.py` 生成资格判定。这不是仅写在提示词中的约束，而是**宿主硬编码的质量判定**。本次按要求撤销。

### 5.2 新的 A5 决策流程

A5 拿到真实开发 wave、每程序 12 seed 任务成绩和进度、已允许及新候选的功能卡、实际调用及状态、已有 checker 的 pass/fail/unknown 与联合效果、程序源码/相关证据。独立阅读后选择：

- 新增某候选到正式池；
- 保留旧工具、让相近工具共存；
- 用新候选替换旧生成工具；
- 移除价值不足的旧生成工具；
- 针对已实现并试用的新候选，决定与若干旧条目的合并/拆分关系；
- 更新简短经验说明（观察到的有效条件、不确定性和限制）。

不存在脚本定义的“一个 pass 就一定能入池”或“必须净增一个 seed 才有资格”。同样，A5 必须**谨慎区分可信观察与推测**：没有实际调用的候选没有真实使用证据；全部 unknown 的候选不能声称局部有效；结合程序成功不等于该工具带来独立增益。通常应优先保留真正观察到有用的版本，但正式选择由 A5 综合判断。

**宿主只检查结构和权限**：`add` 指向本轮合法候选；`remove/replace.old` 指向当前正式生成工具；locked 原始 API 不可删改；不可变版本、依赖、事务、原子提交不被破坏；不允许直接在 A5 写新代码伪装成已验证版本。A5 提出合并/拆分而形成的新实现，需要走之后的 A3 候选和真实执行，不可继承旧版本的效果。

本轮取消对所有实际使用数据的质量门槛，意味着宿主不再自动保证 A5 的主观决策一定正确；这属于研究方法选择，必须用后续真实实验评价，不宣称有规则可证明全部入池条目有效。

### 5.3 接口和删除项

- `Pool.transaction(base,candidates,proposal,wave,stats_ref,*,selections)` 恢复只处理事务；删除 `eligibility` 参数及其 pass / 正比较门槛，**不要保留两个重叠的准入分支**。
- `controller.run_task()` 不再生成 `trial_report.json` / `eligibility`；不向 A5 注入 `trial_report`，也不再依赖 B 进行后续池更新。
- 删除 `services.TaskServices.trial_report()` 和新增的 `tool_pool/trial_report.py`；删除或改写仅为强制消融/eligibility 服务的测试。
- 保留已经存在的 `services.stats(waves,candidates)`、`records.statistics()`、`tool_usage` 和 `matrix_scores`。A5 直接读这些真正来自正式执行的数据，不引入替代性的 `reward.json` 或第二套统计表。

### 5.4 面向 A5 的英文主提示（建议替换 `prompts/pool_maintain.md`）

```markdown
## A5 — Maintain the formal skill pool

Review the latest **real development wave**, the accepted program outcomes,
actual tool calls and return statuses, known local effect checks, and the
current formal and candidate skill catalogs. Decide which immutable generated
skill versions should be added, retained, replaced, grouped, or removed.
Original public APIs are locked and must remain unchanged.

This is an Agent decision based on the observed evidence, not a scripted
pass-count threshold. Distinguish an offered skill from one actually called;
distinguish a normally returned call, an observed local effect, and full task
success. A candidate with no real calls is untested, not a demonstrated
success or a demonstrated failure. `unknown` is not `pass`, and joint effects
are not independent proof for every component. Do not invent improvements
from offline rank or a program result without supporting evidence.

You may keep several skills with similar functions if their conditions or
methods differ. A new candidate does not have to preserve the old skill's
input/output interface to be considered for replacement; judge usefulness,
compatibility and existing program dependencies. Removing an active catalog
entry must not remove immutable versions needed by frozen programs.

Submit outputs/submission/pool_update.json with the existing schema:
  {"add":[],"remove":[],"replace":[],"notes":{},"groups":{}}
Use the exact aliases in the current catalog. `replace` supports old/new lists;
notes and groups are optional text annotations, not new functions. The host
validates identities, locked APIs and atomic publication; it does not decide
algorithmic quality for you.

Do not write or modify tool source code, re-run A3, redesign a critic, or
start another round. A newly merged or split implementation must be proposed
and evaluated in a future candidate search, not silently published here.
Submit the decision and stop.
```

---

## 6. A12 与 A3 提示词精简与职责检查

### 6.1 A12 英文提示核心（替换 `prompts/target_critic.md` 的角色目标、流程段；技术契约保留精确规则）

```markdown
## A12 — Select task bottlenecks and define evaluable skill goals

In this **one** outer-round analysis, inspect the current control program,
the task-level results, the global history packet, and only the direction
packets that help explain relevant failures. Select one to three concrete,
non-duplicate skill problems that could improve this task. Assign each
problem exactly one of the existing five Q labels. Multiple problems may
share Q. A Q label selects relevant experience; it does not force a search
for every direction or restrict access to otherwise allowed tools.

For each problem, describe the observed bottleneck and its evidence, the
**reusable functionality** sought, and a concise task-specific `use_plan`
(real public input source, when it may be called, how its output would be
used, and what may be observed). A problem may be motivated by a weak
existing generated skill. Treat the new implementation as an independent
candidate; do not require matching the old input/output or overwrite it.

Write problems.json and, per problem, target.json, prepare_inputs.py,
critic.json, critic.py. Specify nonempty, exact `context_operations` from
the published observation examples. Each preparer consumes ONE real saved
public context; do not combine captures or invent simulator states. Call
prepare_cases(problem_id) for each problem, inspect valid-case coverage and
exclusions, and freeze that problem's target, inputs and cases before
writing the critic. Define an executable fixed offline score/READY and
well-scoped actual-effect checker; missing physical observations remain
unknown. Use the existing critic/reference catalog and templates, not an
invented test engine.

Do not generate candidate tool code, write full task programs, change the
formal pool, or run another Agent role. Three A3 rounds are a maximum;
READY is checked later by the host, not predicted here. Keep the number of
problems small enough for the current stage time and actual input evidence.
```

保留 A12 必须的 `evaluate/check_effect` 签名、reference selectors、`subject_roles`、CHECKPOINT、`prepare_cases`、`self_test --problem-id` 等技术细节；删去重复的通用例子、过长的角色外背景。将已有 `critic_template.py`、`critic_math.py` 和正式参考目录作为详细契约的唯一来源；如技术细节只有提示词里有，必须先移到这些现有权威文件，不能删除后让 Agent 猜字段。

### 6.2 A3 英文提示核心（替换 `prompts/inner_propose.md`）

```markdown
## A3 — Evolve tools for one frozen problem

Your scope is exactly the frozen problem in this packet. Read its target,
input/output contract, fixed critic, case examples and relevant prior results.
Propose **exactly three distinct new implementations** and concise reusable
function cards. Improve the current best using observed errors, numerical
measurements and case-specific regressions; do not merely rename a candidate.

An existing skill may be used as a reference or dependency, but you are
creating **new immutable candidates**, not editing the current formal pool.
You do not need to preserve the prior skill's interface unless required by
this frozen problem's own contract. The host compares all new candidates on
the same fixed cases and critic, retains the overall Top1, and exits early
only when that Top1 is READY on all fixed cases. There are at most three
inner rounds; do not attempt to alter the target, cases, critic or READY
threshold.

Submit submit.json naming three folders, each containing tool.py with
run(inputs) and card.json describing function, method and applicability.
You may perform relevant local tests with the supplied self_test interface;
these tests are not separate formal scores or live simulation. Refer only
to available frozen tool aliases and authorized public APIs. Deliver the
implementations and stop. No program generation, pool update or new
sampling stage belongs here.
```

### 6.3 公共提示与其他角色

- `prompts/common.md` 只保留所有角色共享的文件读写边界、模型会话隔离、安全和简洁探索原则；**删去**只属于某一任务的 API 特例（如 `sample_grasp_pose` 参数备注，可依赖原始 API contract）以及错误的全角色 A12 自测命令。
- 不把 `A12` 的 `prepare_cases`、critic 准备和 A3 的 `self_test` 命令塞进 A4/A5；不要求 A5 回看所有历史 case。
- `prompts/program_compose.md` 只要求程序交付，`prompts/pool_maintain.md` 只要求池决策。任何“必须生成 B/必须附 program_plan/必须满足 eligibility”的文字全部移除。
- 统一说明：`current_program` 是 incumbent；`candidate` 指本外轮离线 Top1 的真实可调用版本；`formal_tool` 是当前锁定池成员。工具已经被描述、注册或依赖，不代表实际使用。
- 所有 `role-specific` 提示统一使用真实的 `inputs/overview.json` 与 packet 文件路径，不引用旧 `direction_id`、A1/A2 或不存在的 A12 自测路径。
- 提示词不再要求在完成交付之后继续扩展探索、搭建临时物理模拟器或执行超出本阶段边界的工作；不增加模型响应预算。

---

## 7. 工作包装配优化：只做一次公共工作，保持 Rebuffer 筛选

### 7.1 当前能确定的重复工作

`controller._search_problems()` 先运行 `s.contexts(waves)`，然后 `s.packet` 生成**一次全局包、五次方向包**。而 `services.packet()` 每次都：

1. `history(waves,q,...)` 选中代表 trace（这部分**保留**）；
2. `offered_tools()` 查询所有正式工具和依赖；
3. `stats(waves,{})` 重算全部允许历史统计；
4. `describe()` 输出相同工具代码、preparer 和 dependency graph；
5. 读取筛中的原 trace、monitor 和部分附件，并反复装配相同程序文件；
6. 再经 `_route_packet` 对所有 `.json` 做 decode/recursive rewrite/re-encode，使嵌套路径都重写一遍。

这导致共享 A12 的六份材料在构造层面比必要成本大；“数据经过 hardlink 去重”只能避免最终物理复制，并不能消除前面的解析、哈希和构建。

### 7.2 简单替换方案

**不改变 `records.history()`、`effects_for()`、36 条筛选配额、按 Q 统计或原始 trace 集。** 只改变工作包**投影和装配**：

- 每外轮先计算**一次**正式工具目录、工具描述、依赖闭包、`stats`、程序基本信息；把它们只放在 A12 的**全局共享入口**。五方向包主要存各自 `history` 选择结果、所选 trace/效果和必需附件，不重复提供同一个工具全目录/代码/全部统计。A3 独立方向工作包仍能按需拿到必要工具目录和依赖。
- 在**生成文件名时**确定全局和方向的目录前缀，而不是先做六个完整材料包、再通过 `_route_packet` 遍历所有 JSON 字符串改路径。只处理确实会指向另一文件的已知引用字段（例如当前程序和 `program_file`），共用 `payloads/` 和 `dependencies/` 一份；严禁字符串模糊替换。
- 同一次 A12 装配过程可在内存短期重用已验真的 `load_trace` 结果和已读取的 monitor，避免全局与多方向重复打开相同文件；不引入持久化缓存，也不跨外轮复用过期内存。
- 不再默认把每条 selected trace 的全部程序、整个依赖树和全量 `agent_evidence` 再复制到每份方向材料。全局已有当前 incumbent 完整源码；历史程序只保留有分析价值的直接引用/需要的入口源码，必要附件按原可授权引用定位，不把未证实无用的资料删掉。**这一步先审计真实消费者**，不能删除 critic/source 验真所需文件。
- `bootstrap_summary` 应准确表述为“最近已完成 wave 的公开观测示例”，它目前调用的是 `waves[-1]`，不是每次都 W0。避免重复编写完整示例材料；在 A12 简报不足时提供简短示例即可。

**简单性要求**：不要新建一个 `PacketService`、语义缓存平台或第二套经验数据库；优先在现有 `services.py` 的私有 helpers 与 `controller._search_problems` 内完成复用和职责分离。保留六个工作包在 Agent 视角的可用性，只改变其中重复的通用材料如何引用。

### 7.3 可验证的不变性

同一历史输入和随机种子下，优化前后：

- 六种 `history` 筛中的 `execution_id` 与 `results` 集合应相同；
- 各条 trace 所支持的事实/效果和需要的附件仍有授权且可读取；
- Q 标签、源文件身份、依赖版本和 A12/A3 能查到的必要证据不变；
- 工作包总文件数、装配时长与字节数应下降，不把“减少默认展开”误报成“减少存盘 trace”；
- A12 不会因为一个方向包没有默认重复拷贝工具目录，就失去对全部正式工具的合法可见性。

---

## 8. 离线 case 准备优化：保留采样语义、减少无用 I/O

### 8.1 首先修复 `merge_contexts` 的过度验真

当前 `context_index.merge_contexts` 对每个历史原执行调用 `load_trace(row)`，默认 `verify_files=True`，即为索引少量 context 而**遍历摘要校验该 trace 声明的全部文件**，包含许多当前问题根本不会读取的图片/资产。`services.packet` 已采用 `load_trace(...,verify_files=False)` 并通过 `source.read()` 验真实际需要的 monitor/附件。索引阶段应采用相同原则：

- **仅在构建 context index 时**改成 `load_trace(row,verify_files=False)`；它依旧校验原始 trace manifest 的 SHA、执行身份和工具索引一致性。
- 对使用到的原始 `monitor_ref`、原始 `context-index/index.json` 和 context bytes，继续通过 `TrustedTrace.read()` 或索引 `sha256` 校验；不取消实际访问资产的摘要验证。
- Native/wave 真实执行已有的 `verify_trace` 严格验真保持不变；**不能**把上述改动扩散到正式采证或最终执行验证。
- 补测试：未使用的附件被污染不会令 context index 重建反复读取；被访问的 monitor、context index、context bytes 一旦篡改必须立即拒绝；原 execution manifest 错误必须拒绝。

这是一次纯 I/O 路径优化，不改变 context 来源、采样、case 或 critic 的科学含义。

### 8.2 收窄 `prepare_inputs` 的尝试范围

当前 `preparation.prepare` 如果 `target.context_operations` 为空，会把全部 index entries 送给 `ordered_entries()`，之后对每个候选 context 使用 `IsolatedCalls.execute("prepare",...)`。**每次 `IsolatedCalls` 都是独立的新 Python 隔离进程**，这是可信边界，不应直接改成共享常驻进程。以往大量 `InputUnavailable` 很可能消耗了多余的隔离启动和 I/O。

本次按第 2 节要求：A12 必须列出非空、确切的 operation 来源；宿主仅保留这些操作的 context 进入现有采样器。遇到缺字段，由同一个 preparer 报明确不可用，保持原排除计数。**不添加第二套标签筛选器，不合并不同时间的快照，不缩小到只用 Q 包里抽中的 trace。**

保持：每 seed 最多 4 个有效 case；固定 seed/程序/成功失败轮换；`prepare_inputs` 每 context 单次独立执行、每调用 300 秒限制；失败后按现有进度收据恢复；成功准备即冻结。开发目标与准备绑定不能在三轮内被改写。

### 8.3 减少准备完成后对同一证据的重复物化

- `prepare()` 对已冻结 `complete.json` 与 `prepared.json` 不再重新做正式隔离准备（现有能力保留），只恢复并提供必要只读视图。
- `ProblemSearch.stage_call(role="A3")` 保留每个 case 的 `inputs_ref/context_ref/references_ref` 和准确的冻结依赖。A3 已拿到固定 critic，且它的正式评分由宿主执行，不必每次重复为所有 case 再建历史 `snapshot/facts`；除非 self_test/代码明确依赖原快照文件。先核对消费者再删，确保参考绑定仍可用。
- 工具离线评分本身的逐 case 隔离、结果 identity、缓存、READY 与错误域区分不变；不借优化重新开发另一套批量仿真器。
- 同一目标使用的 reference 资源及大对象优先通过现有对象存储/引用挂载，不重复复制完整 bytes。

### 8.4 不立即引入新任务队列或 worker 池

先用实际 1/2/3 问题测量：`context-index` 构建耗时、A12 工作包装配耗时、`prepare` 尝试数／有效 case 数／总耗时、单调用父进程等待与 worker 建立耗时。优先验证 **operation 预筛与避免全附件校验** 是否已经足以使单次 A12 在 3000 秒内完成。

只有在真实计时表明确显示，即使进行上述改动仍然主要卡在每 context 独立进程的固定开销时，才另行研究**跨 seed 独立并发、保持固定顺序与单阶段预算的有界执行**。这不属于本次必须修改项，不要顺手造常驻不可信进程/新队列/复杂重试框架。

---

## 9. 旧 A1/A2 角色和无用兼容：彻底收敛到 A12/A3/A4/A5

当前仍存在的过时生产路径：

- `agent.py::PROMPTS` 中 A1→`target_define`、A2→`critic_prepare`，以及 `Stages.run` 的旧角色编号分支；
- `views.stage_overview` 的旧角色交付要求、A2 preview 分支；
- `self_test.py` 的 `A1/A2` CLI choices、`check(A1)/check(A2)`、`run_a2_tests`、`load_a2_case`、全局 `PROBLEM_ID` 与 A2 示例用法；
- `prompts/target_define.md`、`prompts/critic_prepare.md` 已不属于 v5 主链；旧文件中重复描述了 A12 已负责的工作；
- `search.ProblemSearch.stage_call` 留有 `if role in ("A2", "A3")` 和额外的 `preview` 逻辑，但 v5 没有单独 A2；
- `tests/test_a2_self_test.py` 等旧测试使用过时角色造 fixture，但其中的**绑定、隔离、资料一致性**验证仍有价值。

**实施原则**：

1. 先用全仓搜索确认这些角色不被其他正式入口调用（测试与历史文档不算生产入口）。若不被调用，删除旧 `PROMPTS`、角色映射、角色提示文件和所有只为旧角色服务的分支。
2. 将必须的 critic-preview 自测函数改为**A12 专用、显式 `problem_id` 参数**，例如 `load_prepared_case(problem_id,case_ref,critic_path)` / `run_critic_self_test`，不依赖 `PROBLEM_ID` 可变全局，也不需要继续暴露 A2 作为 CLI role；严格保持已有参考绑定/隔离/错误性质。
3. `self_test.py` CLI 仅支持 A12/A3/A4/A5；A12 已用 `--problem-id` 选定对应目录。旧 `A1/A2` 结构检查合并入 A12 的一次校验，不用互相递归冒充旧角色。
4. 把旧 A2 测试重命名或迁移成 A12 critic 测试，仍应覆盖历史数据绑定、缺参考、单位/坐标、fixtures、隔离 worker、子进程清理、暂停恢复等已有安全特性。
5. 代码库历史实验报告可以保留 A1/A2 的历史名称和证据，但**当前方法指引**只说明 A12 统一阶段；不为了“清洁”删除历史实验数据。
6. 清理失效函数后同步更新 `stage_runtime_revision` 的代码名单与测试输入；不要为兼容旧已发阶段建立平行 parser。历史在途阶段要使用原 runtime 完成或明确无法在新协议中恢复，不能声称跨协议无损 resume。

---

## 10. 当前 HEAD 逐文件修改清单（按依赖顺序实施）

> **注意**：以下是从 `3178d28` 的真实实现出发的 delta，不是重新实施 `06eabc0 → v5`。已经正确的 A12、多问题准备、三候选、READY、跨轮冻结别名和 Q 工作包筛选都应保留。

| 次序 | 文件／函数 | 必须修改 | 必须删除或不再产生 |
|---|---|---|---|
| 1 | `delivery.py::problem_manifest` | 只验 `id/Q/problem/use_plan`；去掉旧工具特殊分类，旧工具当作目标背景而非契约继承 | `kind`, `source_tool` 的条件分支与输出 |
| 2 | `search.py::ProblemSearch.final`，A12 各提示 | 删除 `source_tool` 交付；保留 Q、Top1 版本、use_plan/epoch/case/critic | A3 与旧工具同接口或同 critic 的隐式假设 |
| 3 | `delivery.py::program_plan`，`services.py::_build_programs` | **删除强制 program_plan**；按提交文件夹生成 1–5 份候选程序，全部封存；校验数量/去重/权限和继承别名 | `baseline`、`variants`、`relation`、`not_tested` 的强制合同及 `program_plan.json` |
| 4 | `controller.py::run_task` | 维持 A4→正式 wave→按官方规则 winner→A5；A5 使用现有任务结果/调用/效果统计 | `trial_report.json` 和其对照/eligibility 分支 |
| 5 | `services.py::trial_report`；`tool_pool/trial_report.py` | 删除无下游消费者的扩展报告；沿用 `stats/matrix_scores/tool_usage` | `trial_report.py` 文件及代码引用 |
| 6 | `pool.py::Pool.transaction` | A5 根据 Agent 的 `pool_update.json` 决策，宿主保留版本/locked/依赖/原子事务校验 | `eligibility` 参数、primary pass/positive comparisons/actual_calls 条件 |
| 7 | `prompts/program_compose.md` / `pool_maintain.md` | 用本文第 4/5 节角色提示更新，恢复 Agent 决策、提升真实候选使用动机 | 强制 B、消融、资格门槛、reward 归因误导 |
| 8 | `prompts/target_critic.md` / `inner_propose.md` / `common.md` | 统一新工具语义、功能卡、准确使用方案、非空 context ops、短工作范围 | 改进旧工具必须兼容/比较、旧角色/不属于该阶段的命令 |
| 9 | `services.py::packet/describe` / `controller.py::_search_problems/_route_packet` | 六包中公共内容只装一次、历史数据筛选不变、路径在材料生成处确定、短期重用同一原 trace/monitor | 六次完整工具/统计重算及所有 JSON 后处理重写 |
| 10 | `context_index.py::merge_contexts` | 索引仅按需验证访问到的 monitor/index/context，减少无关全文件校验 | 不变更 `execution.verify_trace`／正式原生验证 |
| 11 | `preparation.py::draft/prepare` | 强制具体 `context_operations`；保留现有采样/冻结/隔离；仅在有证据可删除时去掉重复物化 | 空 operation 导致全 history 尝试的默认慢路径 |
| 12 | `search.py::stage_call` | A3 只打包其评分/自测实际需要的 case 及引用，去掉无效旧 A2 组装 | A3 反复物化 snapshot/facts（核对消费者后） |
| 13 | `agent.py` / `views.py` / `self_test.py` / `stage_tools.py` / `prompts/target_define.md` / `prompts/critic_prepare.md` | 只有 A12/A3/A4/A5，A12 self-test 直接以 problem_id 作显式输入，保留合法参考检查 | 旧 A1/A2 role、旧提示文件、旧全局 PROBLEM_ID |
| 14 | `tests/`、`defaults.json`、`config.py`、benchmark YAML | 根据方法变化更新测试和协议 ID；不能只删除原测试断言 | 旧强制 B、quality eligibility、旧角色假设 |
| 15 | `OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN.md`、`OURS_IMPLEMENTATION_PLAN_new.md` | 同步本文现行方法、源代码接口与实际验收；保留历史记录 | 新旧当前方法的互相矛盾表述 |

### 10.1 不得顺手修改的模块

`records.history/statistics/winner`、`context_index.ordered_entries`、`effects.py`、`monitor.py`、`execution.py`、`native.py`、`resident_slots.py`、`scoring_core.py`、`reference_bindings.py`、`agent.ModelCalls` 的原生 CLI/DeepSeek、可信缓存、阶段收尾与恢复逻辑。仅 `context_index.merge_contexts` 的按需验真、`services` 装配和 `self_test` 角色清理在本次范围内。

### 10.2 不能采取的实现方式

- 不另写一套 `RewardEngine`、`AgentReward`、`ProgramPlanV2` 或 `TrialEligible`；要删掉原无用强制关系，而不是多封装一层。
- 不因为取消强制 B 又加入复杂 AST 检测器、强制插入 tool 调用器或自定义实验调度器；保留真实调用准确记录即可。
- 不把 A5 的 Agent 决策改成 `pass>=1` 或 `net_gained>=1`；不添加默认放行和例外白名单。
- 不把所有 A12 operation 预筛替换成嵌入检索、语义标签或按程序代码位置重构经验池；保留原 Rebuffer。
- 不把 `prepare_inputs` 合并成不可信的常驻 Python worker；不为了速度牺牲原独立隔离、时间预算和来源验真。
- 不为本次代码清理添加大量退化兼容分支。旧协议与 v5 新协议应有清楚的身份，不声称已经运行中的 v5 会话无损迁移。

---

## 11. 测试与验收：先证明流程和数据不变，再测耗时

### 11.1 必须更新/新增的 CPU 测试

| 编号 | 验收内容 |
|---|---|
| T01 | 一个 A12 定义 1/2/3 个不同问题、同 Q 多问题独立冻结/输入，问题 ID 和 Q 不串 |
| T02 | 每问题每轮恰好三新候选、固定 case/critic，冠军缓存、READY 提前停，三轮封顶 |
| T03 | 新问题不需要 kind/source_tool；旧生成工具仅为灵感来源，候选 I/O 可不同；旧版本保留 |
| T04 | A4 **一个程序**无 `program_plan.json` 可验收和正式物化；最多五个；六个报错不悄悄截断 |
| T05 | A4 提交多个任意任务相关程序，无 B、无指定关系、无新 tool 调用也不会因程序计划报错；真实调用仍计零 |
| T06 | A4 使用新候选真实返回并进入控制流程时，原 monitor 能按确切版本记录；不因注册就计入实际调用 |
| T07 | A5 能自主添加一个合法但局部效果 unknown/未出现已知 pass 的候选；宿主只做结构校验，保留真实统计以备解释 |
| T08 | A5 不能修改/删 locked API，不能添加不存在的候选或把新源码伪装为已测候选，事务原子提交 |
| T09 | 全局+五方向 `records.history` 选中集合与原 v5 逐项一致，材料可读取且无目录冲突；case 来源仍来自完整允许 context index |
| T10 | `merge_contexts` 对未使用大附件不做全文件读取；原 trace/index/monitor/context 被篡改仍拒绝；正式执行 `verify_trace` 不变 |
| T11 | 非空 `context_operations` 精确过滤，缺少/空值失败明确，`InputUnavailable` 不被算有效 case；每 seed 最多四条 |
| T12 | A3 自测不再依赖旧 A1/A2 角色或非必要 snapshots；A12 critic/reference 绑定、缺参考和 worker 资源清理继续通过 |
| T13 | 当前部署别名冻结、未入正式库的旧赢家依赖跨轮保留，无静默换版本 |
| T14 | Agent 四阶段独立会话/预算、旧可信缓存与物理执行接口、validation/held-out 边界、资源退出测试保持 |

### 11.2 必须做性能对比

在相同输入固定数据与 stage 条件下测量并记录（报告真实值，不预设必然提升）：

- `context_index.merge_contexts` 壁钟、实际读取文件个数/总字节，改动前后应显著减少无关附件读取；
- 共享 A12 的六包装配时间、文件数、逻辑字节数、重复工具源码/统计次数；
- `prepare_cases` 在同一 input target 下的尝试数、有效 case 数、排除分类、总时长与每调用启动/执行时间；
- 固定开发 seed 下的 `case_id`、`inputs_ref`、评分值一致性；若原 `source_id` 因源码 revision 变化导致新 hash，应比较源字段、真实输入和评分的实质一致性，不把 hash 不同当作行为不同；
- 正式阶段 A12/A3/A4/A5 模型响应数、输入/输出 token、A4 候选实际调用覆盖与官方任务成绩。

**性能改动的成功标准**不是“代码路径变少”而是：相同实际输入正确生成同样的有效 case、所有来源和隔离检查保留，同时包装/准备耗时显著下降。若数字未改善，报告原因，不通过硬编码跳过 case 或关校验伪造加速。

### 11.3 真实运行验证（不属于纯 CPU 回归）

先用一个任务的**一个完整外轮**小实验，确认：

1. A12 能在自身 3000 秒阶段内分析和准备选中的问题；
2. 每个问题 A3 有正式分数、Top1、READY/轮数回执；
3. A4 的自由程序集确实有效封存和真实运行，合适的候选能被真正调用并消费；
4. A5 看真实开发 wave 做出完整池决策，不再被旧 `eligible` 阈值拒绝；
5. 下一外轮还能沿用赢家程序及冻结工具绑定；
6. 正式任务、token、时间统计均由原收据计算。

**未运行 GPU/模型不得写“实验证实降低 token/提高成功率”。**

---

## 12. Codex 实施顺序和交付契约

1. 固定基线并列出当前差异；确认本次范围不是回退 v5 核心架构。先读本规格、`controller/search/services/preparation/pool/builder/agent/self_test`、五个提示词、相关旧 role 代码与回归测试。
2. 先改**方法上的减法**：简化问题合同、删除强制 `program_plan/trial_report/eligibility`，恢复 A4 的 1–5 程序和 A5 Agent 自主质量决策；补针对性 CPU 测试。
3. 再改**提示词**：A12/A3 保留评价职责，A4 主动使用候选，A5 只处理池；不增加工具或阶段。以本文第4–6节为准。
4. 然后做**纯数据/I/O 优化**：六包公共材料复用与路径生成阶段前缀、context index 按需验真、preparer operation 预筛、A3 已冻结材料去重；对照已有一致性测试，不改采样、证据和 worker 语义。
5. 最后**清理旧角色**：移除 A1/A2 不可达生产代码与提示文件，迁移有用的 self-test 功能和测试；统一当前方法文档及协议身份；跑完整 CPU 回归、Python 编译、`git diff --check`。
6. 输出逐文件真实修改、删除的旧链路、测试明细、性能对照和未完成项；没有可运行的 GPU 环境时明确注明未完成，不宣称已经实现方法收益。

**明确拒绝以下“完成方式”**：只改提示词、保留旧代码另外再加一套新路径；删除旧 tests 以求全绿；对没有验证的工具捏造正向奖励；通过强制注册或无效调用改善工具使用率；牺牲真实来源验证换速度；为了兼容旧 protocol 添加难以维护的复杂兜底。

### 给 Codex 的直接执行文本

> 请以仓库当前工作树为准阅读 `OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN_R2.md`，按第0–12节执行完整重构，最后将本文内容更新到仓库的 `OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN.md`，并同步 `OURS_IMPLEMENTATION_PLAN_new.md` 当前方法章节。删除原来与新规则矛盾的强制程序计划、`trial_report`、脚本 quality eligibility、`kind/source_tool` 特殊处理与旧 A1/A2 角色残留；不要叠加兼容层。保留 v5 一次 A12、1–3 问题、每轮三候选、Top1/READY、Q/Rebuffer 原筛选、完整 context→case 采样、可信真机执行及冻结绑定。优化六包装配与 prepare 的无效 I/O，但不改变固定 case/critic 科学语义。实施并验收所有 CPU 测试，记录耗时对照，明确真实 GPU/模型仍未验收的部分。若代码实际状态较本文基线更新，以满足这些业务不变量和简单性为准，勿回滚后续有效修复。

---

## 附录：本版核对的当前源码入口（`3178d28`）

- `policies/ours/tool_pool/controller.py`：`_search_problems`、`run_task`（一次 A12／A4／A5）
- `policies/ours/tool_pool/search.py`：`Analysis`、`ProblemSearch`、`stage_call/score_all/run/final`
- `policies/ours/tool_pool/delivery.py`：`problem_manifest`、`candidate_names`、`program_plan`
- `policies/ours/tool_pool/services.py`：`packet/describe/program_tools/_build_programs/wave/stats/trial_report`
- `policies/ours/tool_pool/trial_report.py`：`gained/lost/progress_delta`、`eligibility`
- `policies/ours/tool_pool/pool.py`：`transaction/add/remove/replace`、locked
- `policies/ours/tool_pool/context_index.py`：`merge_contexts/ordered_entries`；`execution.py::load_trace`；`preparation.py::prepare`
- `policies/ours/tool_pool/sandbox.py`：`IsolatedCalls`，每调用一个隔离新 worker；`worker.py` 和 `call_core.py`
- `policies/ours/tool_pool/agent.py`、`self_test.py`、`views.py`、`robolab/benchmark/stage_tools.py`
- `policies/ours/tool_pool/prompts/{common,target_critic,inner_propose,program_compose,pool_maintain}.md`
- 旧角色：`prompts/{target_define,critic_prepare}.md`、`tests/test_a2_self_test.py`
- 当前新测试：`scripts/ours/tests/test_problem_evolution.py`，原相关回归 `tests/test_current_protocol.py`、`tests/test_a12_demand_protocol.py`

**本文件描述将要做的修改，不等于这些更改已经提交。**
