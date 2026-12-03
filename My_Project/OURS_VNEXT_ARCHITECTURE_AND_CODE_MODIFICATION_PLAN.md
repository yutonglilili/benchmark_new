# Ours vNext：任务驱动的工具池自进化架构与代码修改实施方案

> **实施输入 / 交给 Codex 执行。** 本文是当前确认方案的唯一实施说明。请先通读，核查实际工作树，再修改代码、测试和仓库的主规范文档；不能仅修改提示词，也不能只输出新一份设计建议。
>
> **核查基线**：GitHub `yutonglilili/benchmark_new`，分支 `main`，提交 `06eabc019bcd6f8ced8683bc71aba80dc5130f92`（`Ours12.2_2`）。源码路径以下均相对于 `My_Project/`。如果执行时 HEAD 已变化，应逐项核对新代码并保留不冲突的修复，**禁止为套用本文而回滚代码**。
>
> **范围锁定**：本次主要修改**外循环的问题选择和调度、A12/A3 内循环、A4 候选使用与对照、A5 的正式池更新衔接，以及相关提示词、配置和测试**。**现有 Rebuffer 的一份全局工作包、五份方向工作包、完整 trace 筛选逻辑、context-index→preparer→case 准备链路继续保留。** 不做 Rebuffer 大重构、不另建经验数据库、不重写真实采证或原生进程生命周期。

---

## 0. 实施目标与不可违反的决定

本次修改的根本目标是将当前“按五个方向分别生成工具，但 A4 很少真正使用”的流程，改为：**根据当前任务的问题选择少量工具演化目标，在相同外轮将候选工具用于程序试验，由真实执行提供证据，最后才更新正式 skill 库**。

必须同时满足以下决定：

1. **Tool Pool = Skill Library。** 原始公开 API 是锁定工具；已有生成工具是可演化的正式工具；本轮离线 Top1 是尚未转正但可试用的候选工具。原始 API 与生成工具在库中都是可调用的技能资源；锁定规则不同，但不应把原始 API 从“工具”的概念中排除。
2. **五方向永久保留为标签**：`perception / navigation / manipulation / motion / recovery`；保留当前基于 Q、实际工具效果和 trace 的方向工作包生成规则。**五方向不再等于每轮五个内循环**。
3. 当前开发程序尚未全成功、且未达到外轮上限时，**每外轮一次 A12**，分析任务并提出 **1–3 个具体工具优化问题**。不设置正常的“零问题／零内轮直通 A4”路径。可以同方向选两个不同问题。
4. 对每一个选中的问题，**最多三个 A3 内轮**；每轮 **提出三个新候选工具实现**，宿主使用冻结 case/critic 正式离线执行、评分并选当前 Top1。保留上一轮冠军且不重复评分。**READY 机制保留**：当前排名 Top1 对全部固定 case 均返回 `ready=true` 时，立即提前结束该问题的内循环并交付 Top1；否则最多三轮。
5. 每问题最终**最多一个候选工具**，全外轮最多三个。若针对已入池的生成工具改进，新实现是**独立不可变候选版本**，内循环不得覆盖正式池旧版本。原始 API 永不修改；必要时可基于原始 API 的能力开发新工具。
6. **A4 以完成任务为最高目标**：可以改整个控制程序，不仅限于工具接入；同时应针对可用候选写出明确使用方案与少量有意义的对照程序。**最多五个新程序，不强制凑满**，不奖励工具调用次数，不为“统计使用”插入无效调用。
7. **A5 才修改正式工具池**：依据真实执行的实际工具调用、现有 checker 的 pass/fail/unknown、任务成绩与对照信息，执行添加、删除、替换、合并、拆分及说明更新。未经真实验证的候选不因离线 Top1 而自动转正；新代码不能继承旧版本的有效性声明。
8. **Rebuffer 本次不改机制**。全局/五方向包继续由现有 `records.history()` 从近期正式 trace 中筛选；**离线 case 来源仍为 `context_index.merge_contexts()` 从允许的历史真实执行观测汇总的 context**，而非从工作包中二次挑选。继续使用 `context_operations`、`prepare_inputs(context)` 和按 seed 的固定采样。
9. 工具卡以**可复用功能、输入输出、适用条件、限制**为主；当前任务为什么需要它、A4 准备如何调用是**本轮问题与使用方案**。不要再以“某个程序的代码位置”定义工具功能，不新建全局位置分类系统。
10. 保留每个 Agent 阶段独立会话、原有阶段预算、原生 CLI/DeepSeek 路由、执行隔离、工件不可变、恢复与收尾逻辑；**不新增 Agent 阶段，不设模型响应次数硬限制，不做大规模 Harness/Codex、MPS、GPU 及 trace 存储重构**。

**评价现实性**：内循环每轮三个新候选、最多三个内轮意味着每问题最多九个离线新版本；三个问题最多九个 A3 阶段、27 个离线新版本。省 token 不来自“3 比 5 一定省”，而来自**一次任务分析、少选问题、READY 早停、减少重复分析/读取及 A4 程序变体聚焦**。任何降耗和成功率提升均需要后续实测验证。

---

## 1. 代码基线：现有行为、可复用部分和必须改的部分

| 组件/函数 | 当前实际行为（06eabc0） | 本次处理 |
|---|---|---|
| `tool_pool/controller.py::_search_directions` | 枚举固定五 Q，每个活动方向启动一个 `Direction.run()`，每条方向线自己跑 A12 和 A3 | **替换调度主链**：共享 A12 选问题，按问题执行 A3；删除无用的零预算方向占位和五份空 handoff |
| `controller.py::run_task` | `records.allocate()` 根据上一轮按 Q 工具效果给 0/1 内轮，生成 `direction_budget.json` | **删除旧 0/1 预算主链**，以 A12 冻结的 1–3 个问题为搜索入口；沿用现有物理执行、wave、winner、A5、freeze |
| `search.py::Direction.run` | 单方向 A12，最多 cap 个 A3；目前**已有**“当前 Top1 的全部 case ready → 早退”逻辑 | **复用 READY 原语义**，将搜索器改为消费已冻结问题，不再自己开启 A12；每内轮从最多五候选改三候选 |
| `search.py::score_all/ranked/final` | 单 epoch、固定 case、离线 IsolatedCalls+critic、seed-balanced 排名、结果缓存、最终 Top1 | **尽量保留**；只处理跨内轮精英平局、短反馈及每问题独立身份，不重新造 scorer |
| `preparation.py::draft/prepare/load_prepared` | 单方向单根目录，A12 用 `prepare_cases`，`context_operations` 预筛，preparer 每 context 一次，固定采样 | **只扩展为一个 A12 内按问题隔离运行**；**不改变来源、采样、冻结、reference 绑定和异常语义** |
| `records.py::history`、`services.py::packet` | 全局包和五 Q 包从最近三轮的 `fresh` trace 筛选，方向包依赖已有 Q 效果 | **不改筛选规则、配额与标签解释**，只改变哪些 Agent 读取这些包 |
| `context_index.py::merge_contexts/ordered_entries` | 从最近三轮 `rows`（含历史已选程序的原执行引用）提取真实 monitor contexts，索引去重并验真；每 seed 最多四条有效 case | **保留原行为**；不能把 case 来源改成仅方向包已选的 trace |
| `services.py::packet` | Q 非空时，除锁定 API 外对正式生成工具再按 Q 筛选 | **仅修改工具可见/可调用权限**：Q 用于经验分类，不禁止跨方向合法工具组合；经验包筛选不变 |
| `services.py::_build_programs`、`builder.py::build` | A4 遍历目录，接受最多五份不同程序；提供全部可选 aliases 的 registry；实际调用由 monitor 记录 | 保留 Builder、封存、真机执行，**增加最小程序对照说明与正确别名绑定**；不因注册在 registry 就断言“已使用” |
| `effects.py`、`monitor.py`、`records.statistics` | 根据真实调用、绑定 epoch/checker 产生效果和统计；原始工具的通用调用也在 monitor 中记录 | **保持现有 trace 与效果分类实现**，用现有实测证据支持 A5；本次不扩充独立 scope 或重造原始 API 的 checker |
| `pool.py::Pool.transaction` | 原始 API `locked=True` 不可删除；候选由 `add/remove/replace` 等变更正式池；添加主要确认属于当轮候选 | 保留原子事务和 locked/lineage，增加**仅针对当轮新增/替换的简明真实试用证据校验**，不引入奖励模型 |
| `agent.py::Stages.run`、`stage_tools.py` | 各阶段独立会话、一个阶段预算、A12 host `prepare_cases`（无参数）+ `self_test`、工件验收 | 复用同阶段会话/工具发布与恢复能力；A12 host 工具只增加**安全 problem_id 选择**，不加额外 Agent |
| `prompts/common.md` | 通用提示混有 A12 自测命令，已造成 A4 错误尝试 | 分角色修正，避免错误命令、冗余材料探索与临时模拟器 |
| `config.py/defaults.json` | `protocol_id=ours-tool-pool-v4-a12-demand`；`direction_round_allocation` 有 0/1 规则 | 新协议移除无用分配，集中定义 1–3、3 内轮、每轮 3 候选和最多 5 程序 |

**必须保留已有修复**：正式试验的可信执行身份、resident/MPS 退出、进程树清理、预算与断线恢复、native 证据验真、固定 seed 集与 development/validation/held-out 隔离、独立 stage 对话、评分核心与资产引用。不要借这次流程改动重新发明这些机制。

---

## 2. 方法结构：一份正式工具库，两个循环，四类 Agent 工作

### 2.1 工具与版本

- **正式工具池 `P_t`**：原始公开 API（永久 locked）＋之前真实执行验证后获准入库的生成工具。正式生成工具可被维护，但具体已封存版本永不原地改写。
- **候选 `C_t`**：本外轮每个选中问题经 A3 离线搜索交付的 Top1，最多三个。它们可以参与 A4 真实试用，**暂未进入 `P_t`**。
- **A4 可调用视图**：本轮冻结的 `P_t ∪ C_t`，加当前 incumbent 程序已经封存的依赖。新增候选对 A4 可见不是永久入库，不得靠更改正式池实现试用。
- **实现引用**：沿用 `Pool.store_tool` 的不可变版本 hash、依赖闭包和 Builder 的冻结 registry。原正式生成版本保留；A5 变更只改变下轮活动目录快照。
- **工具功能卡**：`name/purpose/method`、输入输出/适用范围、局限与依赖。**不以程序函数名、行号或调用位置作为工具的功能分类**。

### 2.2 外循环闭环

```text
W0：Fix/初始程序在12个开发seed真实执行（现有规则）
    ↓
历史 waves → 原有全局工作包 + 五方向工作包（Rebuffer筛选机制不变）
          → 原有真实 context index（独立于工作包，供 prepare_cases）
    ↓
A12：本轮一次，读全局事实；按需看方向包；确定1~3个问题及Q
     每问题完成目标、preparer、固定cases、critic、READY条件和使用方案
    ↓
A3：按问题并行；每问题最多3内轮×每轮3新候选
     同一冻结case/critic评分 → 保留Top1 → READY可提前结束
    ↓
C_t：本轮至多3个Top1候选，正式P_t不变
    ↓
A4：完整程序改进；对适用候选设计B及工具变体（≤5个新程序）
    ↓
真实开发执行：保存原有trace/monitor/effects/wave；脚本计算任务成绩和实际调用
    ↓
A5：依据真实执行与程序对照，原子维护正式skill库
    ↓
P_(t+1) + 新wave → 下一外轮
```

`C_t` 即使没被 A5 批准，已经选中的程序仍保留其**不可变依赖与绑定**，不因为工具没有成为活动池成员而无法复现或在下一轮被继承。

### 2.3 阶段职责边界

| 阶段 | Agent 真正负责 | 宿主脚本真正负责 | 阶段之间只传什么 |
|---|---|---|---|
| A12 | 看任务与证据、选 1–3 个问题、赋 Q、定义功能目标/使用方案/输入准备/critic | 构建现有工作包和全量允许 context index、运行 preparer、准备冻结 cases、结构验收 | 已冻结的逐问题目标、Q、case/critic、使用方案和源引用 |
| A3 | 围绕指定问题提出 3 个**不同的实现**、结合前一轮反馈改进 | 每候选在冻结 case 上正式离线执行、统一 critic 评分、选择 Top1、判断 READY | 每问题 1 个不可变 Top1、离线成绩与功能卡 |
| A4 | 以完成当前任务为目标修改完整 code；针对候选设计合理使用、对照与必要组合 | 验收程序/绑定、执行开发 seed、保留旧程序、准确记录调用与结果 | 完整 wave、各程序的真实成绩、实际工具调用与已知效果 |
| A5 | 在已知真实证据上选择工具库的增删改合并拆分和经验说明 | 严格验证可操作版本、locked/依赖/证据资格、提交原子快照 | 下轮正式池版本及原有执行统计 |

没有额外“问题诊断 Agent”“工具价值 Agent”“经验解释 Agent”或“模型响应预算 Agent”。

---

## 3. 五方向与问题：保留 Q 分类，但停止固定方向搜索

### 3.1 为什么问题是主调度单位

五个方向为数据分类和功能领域，不能简单等同于当前要修的五个瓶颈。例如开门任务可能同时存在“夹取前可达性”和“拉动中丢失夹持”两个操控问题，而 navigation 可能无需优化。五方向保留，**实际内循环只按 A12 明确提出的问题启动**。

- 只有当开发 cohort 尚未全成功且尚有外轮预算，才启动本轮 A12。
- A12 必须选 **1–3 个**值得通过工具优化解决的问题，不为凑数量选无关项。
- 同方向允许多个问题，问题有不同冻结目标、case、critic、epoch 和 A3 会话，**不能共用搜索状态**。
- 新问题可以创建全新工具；已有生成工具有不足时，新候选可采用原工具的 API/算法思想并形成其他不可变实现；**不能直接在正式池覆盖旧工具**。
- 原始公开 API 若功能不足，仍不得编辑原 API；可以开发使用其能力的新辅助/组合工具。
- 不能因为新问题尚未存在生成工具标签，就将它排除；原始 API 调用和全局任务失败材料可用于 A12 找问题。
- A12 优先考虑“可用历史 context 准备出有效离线 case、critic 有明确可执行目标”的问题；不能让 A3 在没有评价基础时空转。

### 3.2 Q 标签只定义一次

A12 为每个问题指定一个 `Q`，值严格属于五个现有方向。宿主将该 Q 冻结并复制到：

`problem → target/contract.primary_Q及Q → critic effect_checkers.Q → A3候选 implementation.contract.Q → C_t → A4实际工具版本 → 真实效果 effects.Q → 原有五方向工作包/统计`。

这里的“复制”是由**已有标准化入口或宿主生成**，而不是要求 A3、A4、A5 分别填一份 Q。工具依赖保留自己原来的 Q，不因被其他方向的工具调用而改标签。原始工具没有生成工具 critic 所定义的 Q 效果时，不编造 pass/fail；全局包仍能看到其真实调用与任务结果。

### 3.3 不是所有程序故障都能自动证明来自工具

A12 可以识别程序结构问题，A4 仍可直接修复完整代码；但 A12 在该轮选择的**工具优化问题**必须是可以定义输入输出和离线评测的计算能力。如果实测程序问题远超当前工具目标，应记录边界，不能把 A4 的整体成功倒算成某个新工具的收益。

---

## 4. Rebuffer 与离线 case：本次保持当前机制

**本节为不变契约，而非重构要求。执行 Codex 不应重新设计存储或分类。**

### 4.1 全局和五方向工作包是什么

当前 `records.history(waves, q, ...)`：

- `q=None`：从最近三轮的 `wave.fresh` 中按完整任务 success/failure 和程序均衡抽选代表执行，当前配额最多 **36 条 trace**，构成全局材料。
- `q∈DIRECTIONS`：从相同近期 `fresh` 中，根据已有 `effects_for(trace,q)` 和 pass/fail/unknown 进行抽选，最多 **36 条 trace**，并在适用时关联已有离线评测结果，构成方向材料。
- `services.packet(waves,q,role,P)` 根据这些 `execution_id` 取出相关真实 trace 摘要、工具调用与附件，生成 Agent 只读工作包。方向材料通常还包含必要的调用上下文和对应程序文件。

**本次不改变**选择准则、Q 效果判定、`fresh` 概念、采证字段、最近三轮窗口、工作包结构与内容完整性检查。可以改变**挂载给哪个阶段、放在哪个目录**，但不能悄悄改 `history()` 的业务规则。

### 4.2 离线 case 的原始来源是什么

当前 `services.contexts(waves)` 调 `context_index.merge_contexts(waves,outer_context_index)`：

- 从最近三轮的 `wave.rows` 中按**真实 execution_id 去重**；`rows` 包括本轮评测矩阵对旧 incumbent 原执行的可信引用，不仅仅是新执行的 `fresh`。
- 从各真实 trace 的 monitor contexts 或已有 sidecar 中取**实际保存的公开观测**；在索引中写来源身份、capture、operation、seed、程序、结果及文件位置。
- A12 `prepare_cases` 先按 `target.context_operations` 选择合适 operation，再对候选 context 逐条运行 `prepare_inputs(context)`；不兼容的如实排除。
- 沿用 `ordered_entries()` 的确定性按 seed／程序和成功失败均衡采样，**每 seed 最多 4 个有效 case**；成功准备后冻结 `prepared`、目标、preparer 和 case 绑定。

**结论：离线 case 不是从全局/方向工作包已挑中的 36 条 trace 里再挑出来；两个视图都源自真实 trace，但服务不同目的。不得为了“统一 Rebuffer”把它们合并。**

### 4.3 各阶段怎么用这些现有材料

| 阶段 | 必须看到的材料 | 可按需看的材料 | 不应重新执行的工作 |
|---|---|---|---|
| A12 | 全局工作包入口、当前程序、任务真实成绩、现有工具目录 | 对应五方向工作包、选定 trace 的详情、真实 context 示例 | 不能自己复制筛选器，不必全文阅读五方向所有 trace |
| A3/p01 | 该问题冻结 target/critic/cases、一个对应 Q 的既有方向工作包、Top1/当前轮短反馈 | 授权的正式工具/其他 Q 的接口与源码、必要历史原始证据 | 不重选 cases、不重新定义 critic、不重复任务级诊断 |
| A4 | 当前程序、工具目录、全部实际 Top1、每问题使用方案、任务简报 | 按需查全局/相关方向的代表 trace | 不重新跑 A12/A3 离线评价，不得把简化模拟器当正式物理证据 |
| A5 | 正式池与候选目录、当轮 wave、实际调用/效果/任务成绩和对照 | 必要原始 trace 详情 | 不重新选问题、不重写 candidate tool、不再次离线评分 |

A12 只分析一次全局任务。它必须可以定位并按需阅读五个已有 Q 包；这属于**工作包路由**，不是重建 Rebuffer。为避免同名文件冲突，A12 workspace 把六种来源挂在独立前缀下（如 `history/global/...`、`history/directions/manipulation/...`），其内容仍调用当前 `s.packet()` 生成；主机只提供目录/计数，Agent 选择性读。**不要求一次性向模型提示注入六包的全文**。A3 则挂该问题 Q 的当前方向包及自己的冻结 case；工具依赖仍可跨 Q 查阅。

### 4.4 本次不改的数据边界

- 不把离线 A3 candidate 的执行记录当真实 trace；不把 validation/held-out 数据加入开发 Rebuffer。
- 缓存命中、incumbent 原执行复用、去重、原始数据验真规则保持现有协议。
- 不改采证粒度、不另建“功能位置索引”“场景语义数据库”“统一经验权重神经网络”。
- 不扩充 Rebuffer 的 Q 标签解释为“每一条原始 API 都有方向级 critic 成功率”；现有方向效果基于已有工具版本及其冻结 checker，未知就保留未知。
- 如果 A12 的新目标所需输入在既有 context 中不存在，按当前 `InputUnavailable`/无兼容案例机制明确报告；**不猜测历史动作的新物理结果，不伪造参考或新采样来源**。

---

## 5. A12：每外轮一次分析，产生 1–3 份独立冻结问题

### 5.1 执行目标和工作顺序

A12 应在一个会话、原有单阶段预算内完成：

1. 读当前任务目标、incumbent 完整控制程序、全局工作包索引及上一轮实际成绩，必要时查看方向包中的代表 trace。
2. 识别**最影响目前任务成绩、且可以通过改进/新增工具承担的具体能力问题**，选择 1–3 个，确定所属 Q。
3. 对每个问题写功能目标和输入输出契约、本轮真实使用方案、case 所需 operation、preparer。
4. 使用原 `prepare_cases` 能力为各问题准备并冻结真实离线输入；成功后依据固定 case 和合法参考实现 critic／READY 标准。必要的修正仅限在此 A12 已有会话与预算内，不另开 A2。
5. A12 完成全部目标后提交；宿主验证每问题 case/critic/契约/Q 的一致性，生成不可变的每问题状态，再把这些状态分发给对应 A3。

### 5.2 最小交付格式（新增的只是多问题外层结构）

建议 A12 在 `outputs/submission/` 输出：

```text
problems.json                     # 只列本轮问题与唯一Q/来源/简短证据
problems/p01/target.json
problems/p01/prepare_inputs.py
problems/p01/critic.json
problems/p01/critic.py
problems/p01/direction_notes.json  # 可选；沿用现有允许字段类型
problems/p02/...                  # 如果选了p02
problems/p03/...                  # 如果选了p03
```

`problems.json` 仅给一份结构化目录（示例）：

```json
{
  "problems": [
    {
      "id": "p01",
      "Q": "manipulation",
      "kind": "improve_existing",
      "source_tool": "<当前正式生成工具的精确版本或当前目录可解析别名>",
      "problem": "当前任务中的可观察瓶颈，附简短证据解释",
      "use_plan": "当前任务可能如何使用新工具输出、应观察什么效果"
    },
    {
      "id": "p02",
      "Q": "navigation",
      "kind": "new_tool",
      "source_tool": null,
      "problem": "缺少某个具体能力",
      "use_plan": "本轮应用方案"
    }
  ]
}
```

说明：上述 JSON 中 `<...>` 是说明文字而非实际固定字段值；程序读取时应使用已解析的真实版本号。问题 ID 固定为按顺序的 `p01/p02/p03`，无需让模型发明 UUID、hash 或平行的 problem_key。**Q 在清单里定义一次**；由宿主写入 `target/contract/critic` 的规范 Q，A3 与 A4 不再手工重填。`source_tool` 仅记录被改进的正式生成工具；若需要使用锁定原始 API 作为依赖，而不是“修改它”，则在工具依赖/使用方案里表达，不把锁定 API 当可替换父版本。

每个 `target.json` 继续沿用当前 `objective/input_description/output_description/context_operations` 等契约；`prepare_inputs.py` 仍只接收**一条真实保存的 context**，不能跨不同捕获拼出假状态。`critic.py` 继续实现 `evaluate` 和 `check_effect`；`critic.json` 继续沿用参考和效果检查器 schema；READY 来自 critic，而不是 A12 自写一个独立结论。

工具功能卡的描述应可在其他任务复用；`problems.json.problem/use_plan` 才讨论当前程序、失败 seed 和接入方式。切勿将当轮程序调用位置作为工具功能的不可变身份。

### 5.3 多问题准备：**一个 A12 Agent，不等于一个共用准备目录**

现有 `StageTools` 中 A12 host `prepare_cases` 无参数，只能服务旧单方向 root。本次最小扩展：允许在 A12 阶段调用 `prepare_cases({"problem_id":"p01"})`，其根目录和 Q 只能由宿主从 `problems.json` 的白名单解析，**不接收 Agent 指定的绝对路径、脚本命令或任意文件名**。

- 每问题拥有独立 `prepared.json`、`versions/`、`frozen_cases.json`、`direction_state`（改名 `problem_state` 可一次性迁移）和离线 epoch。名称中含旧方向字样时不要盲改仍在被复用的 API；但绝不能让两个相同 Q 的问题写在同一目录。
- 输入 `source_index` 对三个问题**相同**，均为本外轮已验真的 `s.contexts(waves)`；**不从 Q 方向包替换 case 来源**。
- 首次成功 prepare 冻结该问题的目标、preparer、input contract 和 cases；随后改这些字节应被明确拒绝，不能用另一问题的准备结果覆盖或悄悄复用。
- 每个 `pXX` 的准备结果发布到 A12 workspace 的独立路径，例如 `inputs/prepared/p01/...`。继续调用现有“宿主发布完成后刷新挂载”的机制，Agent 在同一会话查看结果并实现 critic。
- 若有两个/三个问题，为避免多次历史扫描串行耗尽 A12 的 3000 秒预算，**允许同一个 prepare_cases 接口接收有限的 `problem_ids` 白名单并在宿主内部按问题并行准备**；共享源索引是只读的，输出锁与状态按问题隔离，执行时间仍受同一个 A12 预算和原有单工具时限约束。不是新增 Agent、额外 budget，也不改变 sampler。若没有实际并行必要，不为了它另建任务队列服务。
- 部分问题准备失败时返回明确问题级错误；A12 在原会话中修正尚未成功冻结的问题。A12 最终接受时，每个提交问题都应有有效 prepared/cases/critic；不能把失败问题静默丢弃而把“零问题”当成功。

**性能约束**：重用原 `preparation.prepare()` 的进度缓存、单项隔离执行、确定性 sampler；不要复制一份 `prepare_v5()`，也不要改成遍历所有 context 再要求 Agent 自己挑数据。存在高频 InputUnavailable 的任务，原来的预筛/采样策略原样保留，本次不额外推进 Rebuffer 优化。

### 5.4 接受与冻结时的校验

宿主只需要一处总校验：

- 当轮问题数 `1 <= n <= 3`，ID 唯一、连续、Q 为现有五类；没有正常空问题提交。
- `kind` 只接受 `new_tool / improve_existing`；后一种必须绑定当前正式池中**未锁定生成工具**的精确版本，不允许修改/替换原始 API。
- 每个问题有合法 target、preparer、非空有效 case、critic 及实际 reference 绑定；同一问题不能在 prepare 冻结后改变评测目标。
- 每问题 Q 与由宿主规范化的 contract、checker 一致，case 和 epoch 身份独立；相同 Q 的两个问题绝不冲突。
- 每问题 `use_plan` 说明本轮使用条件、输入来源、输出消费方式与预期可观察现象，不能为空泛描述；不让 A12 预先规定完整程序的实现结构。
- 结构化错误如实返回到**当前 A12 交付验收**；现有 CLI 提交后拒收规则和恢复身份沿用，不新加一套“拒绝后无限重开会话”的兜底编排。

目标冻结后即便后续 A4 发现更好的程序策略，也不能直接改该工具的离线 critic，否则不同内轮成绩失去可比性。A4 可以不采用不再适用的候选，但必须说明未完成实际试用的原因。

---

## 6. A3：每问题最多三轮，每轮三个新候选，READY 提前交付

### 6.1 搜索器从 Direction 改为 ProblemSearch

当前 `Direction.run()` 同时启动 A12 和 A3。应抽出**一次共享 A12**，让搜索器构造时只消费本问题已冻结的 `problem_state`，不再调用 A12。

每个问题拥有独立搜索根，例如：

```text
outer_01/
  analysis/                         # A12 共享规划和整体接受记录
  problems/
    p01/
      problem_state.json
      target_critic/                # 当前准备器/critic固定工件
      inner_01/receipt.json
      inner_02/receipt.json         # 若READY早退则不存在
      inner_03/receipt.json
      search_exit.json
      handoff.json
    p02/...
  C_t.json
```

所有 Q 标签从 pXX 的冻结状态继承。A3 阶段使用独立会话 `outer_01/problems/p01/inner_01`、`.../inner_02` 等，同问题不同内轮也不开历史会话接力；只通过冻结状态与上一内轮 Top1/反馈传材料。

### 6.2 三候选演化的精确语义

| 内轮 | 新生成数 | 被正式评价的集合 | 选择结果 |
|---|---:|---|---|
| 第1轮 | 3 | 当前三个候选 | 选当前 Top1 |
| 第2轮（未 READY） | 3 | 三新候选＋上一轮已评 Top1 | 更新或保留 Top1 |
| 第3轮（仍未 READY） | 3 | 三新候选＋上一轮已评 Top1 | 选最终 Top1，达到上限退出 |

- `submit.json.candidates` 规定 **3 个不同的候选文件夹**。必须在接收器、自测和 A3 提示词里使用同一个上限/数量常量。格式不符即拒收；提交的三个文件夹中具体某实现无效，由现有 per-candidate 异常记录报告，不能自动生成“补足候选”或无限重试。
- 一个候选实现可以参考当前正式池内任意合法工具，也可以基于上一轮 Top1 再修改；**A3 不得修改 frozen target/preparer/case/critic**。
- 正式执行中 `score_all()` 只评价新版本；上一轮**完全相同版本**的有效结果直接复用。评分保留现有 `scoring_core.aggregate()` 的 seed-balanced 量化与覆盖判定，分数跨**不同问题的 critic**不可直接排序。
- 同一问题全局排名前一名（精英）进入下一轮；新实现全部退化时保留旧冠军。平局明确**优先旧冠军**，其余遵循固定身份规则，避免无收益时无谓切换。
- **READY 规则严格沿用现有代码含义**：取当前排名第一的 version，只有当该 Top1 的有效结果覆盖全部冻结 case，且每条 `ready is True`，才 `stop_reason=READY`，立即跳出该问题后续内轮。不能由单个 case READY、某个非 Top1 READY、Agent 文字说明触发。
- 第三轮仍没 READY：若存在合法 Top1，`stop_reason=MAX_ROUNDS`，交付它并保留明确离线未达标状态；没有有效候选则本问题无交付，并如实呈现执行错误（不是正常零内轮）。
- 最终每问题交付至多一个不可变版本；原池旧版本不动。候选正式评价记录与生成工具卡仍写入现有 Pool artifact/evaluations/epochs 的同一套持久工件。

### 6.3 有效减少 A3 的重复工作

每个 A3 只默认看到：本问题冻结目标、当前 Q 方向工作包入口、必要的 case/schema/critic、当前 Top1 的源码与依赖、三候选的短分数表和最具区分力的异常/退化 case。允许按需读原有其他文件，但**不要**把历轮所有落选源码、全部评分回显或 A12 整段推理复制进新会话。

`search.stage_call()` 目前会把 `self.versions` 的**所有历史候选**装为 `previous_tools`。修改为：默认只发布上轮 Top1（及它真实依赖的闭包），其余版本通过不重复的只读归档保留复核入口；不要把“隐藏传递依赖”变成可直接选择的通用工具。

离线评分 `U_ref` 在当前代码中是首个有效**生成候选**，不是原始 API 或正式池 incumbent。文档和反馈不应再将这种相对改善标为“相对正式工具提升”。若能在同目标、同接口上评价旧工具，可增加清晰的对照；不能时保持原评分口径并明确局限，**不要为此改写 scoring_core**。

---

## 7. A4：完整程序优化与工具消融相结合

### 7.1 两个目标的优先级

**第一目标：写出更可能完成当前任务的完整控制程序。** 可以像已观察到的 task15、task12 一样修改接近方向、动作顺序、重试策略、操作参数、时间分配等。禁止把 A4 限制为“只允许对旧程序做替换工具调用”。

**第二目标：在不牺牲任务策略的前提下，让选中候选工具在本轮获得明确、可解释的试用。** 优先设计共同程序 B 与候选变体，而不是五份互不相干的代码。

建议的程序（示例，取决于候选适用性）：

| 本轮最终候选数 | 新程序数量与最小推荐试验 |
|---:|---|
| 1 | `B`、`B+T1`（2份） |
| 2 | `B`、`B+T1`、`B+T2`，必要时增加 `B+T1+T2`（3–4份） |
| 3 | `B`、`B+T1`、`B+T2`、`B+T3`，必要时增加有意义的组合（最多5份） |

`B` 是本外轮 A4 改进后的**共同控制程序基线**，允许用全部正式工具和自身普通 helper，但不用本轮新候选。`B+Ti` 与 `B` 应尽量只在候选工具的计算/输入适配和对应结果消费方式上不同，其余控制骨架相同。这样任务级差异更容易解释。

旧 incumbent/Fix 与 B 不同：`B` 可以有新的公共算法改进；因此要分开看**旧 incumbent → B 的程序改进**与**B → B+Ti 的工具接入差异**。不应把 B 本身的算法收益全部归因给 Ti。

如果候选不适用、没有可合法取得的输入或其使用方案已被更好的任务策略淘汰，可以不造无意义变体，注明原因。不能只为了计数调用它并丢弃输出。也不能将一份程序的五项不同控制改动包装成“某个工具的独立消融”。

### 7.2 轻量交付：在现有 Builder 上补计划，不开发程序生成 DSL

保留当前 A4 程序目录：`<folder>/policy.py`、可选 `<folder>/helpers/*.py`，`policy.run_task(public, tools)` 接口不变。只在 `outputs/submission/program_plan.json` 增加**非常小的对照关系表**，例如：

```json
{
  "baseline": "baseline",
  "variants": [
    {"folder":"baseline", "candidates":[], "relation":"shared_control"},
    {"folder":"trial_p01", "candidates":["p01"], "relation":"tool_ablation"},
    {"folder":"trial_p02", "candidates":["p02"], "relation":"tool_ablation"},
    {"folder":"trial_combo", "candidates":["p01","p02"], "relation":"joint_test"}
  ]
}
```

`p01/p02` 通过本轮已冻结问题→候选版本表在宿主解析，Agent 不填写 hash。上面是说明实例，不要求 1 个工具时也写 4 份。`variants` 按提交的实际目录一一对应，数量≤5，不能隐含空候选充数。对于明确不试用的候选，在计划中写简短、可核对的 `not_tested` 原因（不新增多层状态机）。

**实现应优先在现有 `_build_programs()`/`Builder.build()` 里做一次确定性校验和组装**，不要另造 AST 修改器、自动补丁引擎、模板解释器或全新编译管线。A4 可把共同控制逻辑抽成普通 helper，variant 的入口只绑定不同工具；同一 helper 可以由脚本以当前文件字节复制到不同 program 目录，**不要求模型重复生成五份逻辑**。复制后仍用已有 Builder 封存为完整自包含程序，身份由完整实际字节决定。

### 7.3 候选必须有明确实际使用方案

A4 读取每问题 A12 `use_plan`，针对每个计划试用的候选给出：真实输入如何取得、候选输出如何参与下游决策/公共动作、哪些条件下调用、不会执行时的原因。A4 可以选择实际调用入口与 helper 组织，但不能把候选描述错误当作程序目标。

`tools.effect(context)`/`scope.call()` 沿用已有 Runtime/Monitor。若候选输出实际没有被消费、执行根本没有到达分支，则当前记录不能声称工具产生了正收益。不要为追求“被调用”制造无效依赖。

### 7.4 程序权限、真实调用与别名

**当前 Builder 将提供的全部 aliases 装进每个程序 registry；这意味着“registry 含候选”≠“程序选用了候选”≠“运行时调用候选”≠“候选有效”。**

只改与外轮试用相关的最小行为：

1. 每个新程序只列其准许直接调用的候选 aliases 和所需的正式工具 aliases，依赖闭包仍由 Builder 计算；B 不应默认声明本轮全部候选。
2. 继承 incumbent 源码时，**先保留它自身 registry 中既有别名→确切版本绑定**。当前外轮新候选使用不会与旧别名冲突的新名称（如 `trial_w04_p01`；由宿主决定和发布）；若存在冲突直接报明确错误，不重新绑定旧别名。A4 看到正确的当前别名目录。
3. `program_plan.json` 仅记录**计划/声明**；执行后的“实际调用”仍取 native monitor/wave 中的真实 invocation 记录，不以计划或 registry.sites 推断。
4. 原始 API 正常由 `public.<name>` 调用；现有正式工具可跨 Q 直接引用。不能因工具所属 Q 与当前问题 Q 不一致就隐藏合法能力。
5. 所有程序独立封存、身份验真、运行和结果缓存沿用当前实现。未入正式池但被赢家依赖的候选版本必须作为冻结程序依赖保留，不能在 A5 未添加时删除。

**不必本次修改原始 API 的调用记录、事件结构和完整 trace 格式**；现有 `effects.classify()` 继续按已绑定生成工具及 checker 进行统计，原始 API 的真实调用仍在现有 monitor 中。真正需要修的是计划与别名/候选使用之间的错误推断。

### 7.5 开发 cohort 与赢家

保持当前正式开发 seed、任务成功/进度及 `records.winner()` 排序和平局语义。建议首轮也将已执行过的 Fix 作为 incumbent/reference 参与新程序选优（以 W0 的同身份可信结果复用，不重新执行），避免新程序全部变差时仍强行放弃 Fix。此项是**明确的外循环方法变更**，须同步协议与测试；不改变 validation/held-out 选择规则。

若 A4 某些程序无效，继续使用既有单程序验收/拒收和可信执行规则。**不得**把失败的 Agent 交付偷偷转化为“自动生成一份保底代码”；全部程序不可用属于显式失败，不是正常的零问题、零候选路径。

---

## 8. 真实执行与工具有效性的证据：使用现有数据而非重造奖励系统

### 8.1 本次实际可得的数据

现有系统已经能够得到：

- 每个程序在开发 seeds 上的任务 success/failure、progress，以及完整独立执行身份；
- 实际发生的工具调用：version、status、invocation、调用次数和程序绑定关系；
- 已绑定 checker 产生的局部 `pass/fail/unknown`、measurements、独立/联合 subjects；
- 相同程序缓存结果与原始 trace 的可验证引用。

**本次不自动制造“每个工具贡献了成功率多少”的因果奖励。** 多工具一起使用时，任务收益可能由公共程序、工具、消费逻辑和物理随机性共同产生。开发 cohort 规模较小，表述只能是“本轮同 seed 对照中观测到的差异”，不是证明某一个工具因果必然有效。

### 8.2 宿主自动形成简单的对照表

以 `B`、`B+T1` 为例，脚本对同一完整开发 seed 集计算：

- B 成功而工具版失败的 seed；
- B 失败而工具版成功的 seed；
- 两者相同的 seed、进度变化；
- `T1` 在哪些 seed 实际调用，哪些 seed 根本没有到达调用分支；
- `T1` 有哪些适用的已知 `pass/fail/unknown` 局部 effect；
- 组合版必须注明联合评价，不把组合收益平均分给每个工具。

**任务级比较必须用完整同 cohort**，不能只挑候选实际被调用的 seed 计算成功提升；工具调用覆盖率是单独的统计。若 B/变体并非同公共控制骨架，报告为“程序方案比较”，不要包装为纯工具消融。

用于对照的脚本可从当前 `s.wave()`、`s.stats()`、`execution_cache` 和 `program_plan.json` 产生一次 compact report；不新增独立学习器，不再扫描完整 trace 重新计算所有已存统计。对于不同目标的离线 critic 得分禁止横向比较。

### 8.3 当前 A5 的最小真实验证约束

不修改旧 monitor/effects 产生信息的流程，A5 只消费当前可信 wave、实际调用与既有 checker 结果。新增/替换为新生成工具时：

- 必须是本外轮某问题正式 A3 Top1 的**精确版本**，不能添加内轮落选版本或 A5 临时写出的新版本；
- 必须在本轮可信真实执行中**实际被调用**。仅被提供给程序或出现在 registry/plan 中不足以算验证；
- 有有效可核实的效果证据：已知局部 primary goal `pass`，或者在可信 B 与单工具变体对照中观察到正向的任务结果差异；未满足时标记为证据不足，不自动转正；
- `unknown` 不算 fail，也不算 pass；只有联合效果而没有独立试验时，不能宣称每个成员独立有效；允许保留联合证据和明确适用限制，但不能凭联合结果给不相干工具加分；
- A5 能选择保留旧正式生成工具、拒绝候选、只更新说明；**已入正式池的工具不因本轮零调用而自动被删除**。

实现上由宿主从现有 `s.stats()` 和正式开发配对报告形成每候选一行真实资格，并在**唯一** `Pool.transaction()` 新增/替换新版本处验证；`remove/notes/groups` 使用现有规则。不要让 A5 手填 `verified=true`，也不要为此设计复杂加权 reward 或第三套验证状态机。局部效果目标来自 A12 现有 critic：离线 READY 不替代真实验证。

### 8.4 工具池更新与版本谱系

- 新工具：A3 交付候选 → 本轮 A4 真实试用 → A5 原子 add。
- 优化旧生成工具：A12 标明来源版本 → A3 生成独立新候选（可依赖或参考旧实现）→ A4 对照 → A5 可 replace；**绝不在 A3 覆盖旧版本**。
- 合并/拆分：通过 A3 的新候选版本完成并真实验证后，A5 使用现有 `replace[{old:[...],new:[...]}]` 表达；父工具与子工具的历史实现保持可追溯。
- `locked=True` 的原始工具禁止修改或删除；它们仍可以在代码中调用，不能被 A5 替换为同名条目。
- A5 只提交池目录事务及有限经验备注，不在维护后再生成未验证的新 tool 源码。

---

## 9. 段落之间的信息传递：语义一次写，后续按冻结引用消费

这次不新增“位置身份”系统，也不改已有 trace 标签体系。只围绕**本轮问题 ID、原有 Q、现有不可变工具 version、epoch、program ID 和 execution ID**进行传递。

| 信息 | 唯一定义者 | 使用者 | 规则 |
|---|---|---|---|
| 本轮问题ID/顺序 | A12 problems manifest，经宿主验收 | A3、A4、A5 | `p01..p03`，同 Q 不共享目录 |
| Q | A12 manifest | contract/checker、候选、真实方向统计 | 由宿主传递，后阶段不重新分类 |
| 工具功能描述、输入输出 | A12 target + A3 tool card | A3/A4/A5 | target 冻结；卡片只描述具体版本的方法/限制 |
| 本轮使用计划 | A12 use_plan，A4补当前程序实现 | A4、真实对照 | 使用计划不成为工具永久身份 |
| case/preparer/critic | A12 经宿主冻结 | 同问题各 A3 内轮 | 一个 problem 一个 epoch，不跨 problem 比分数 |
| Tool Version/闭包 | Pool/Builder | A3、A4、A5 | 代码字节改变即新版本；旧冠军与 incumbent 引用不改写 |
| 真实调用/效果/任务结果 | Native/Monitor/Classifier/评分脚本 | A5、下一外轮 Rebuffer | 事实不可由 Agent 改写，未知不补值 |

**不要让同一个 `Q`、tool version 或任务事实在几个文件里由 Agent 独立填写。** 宿主通过已有解析/验收入口统一生成；若已有字段表达相同含义，不再新增 `problem_key/site_id/functional_location/credit_trace_id` 等并行标识。

---

## 10. 阶段上下文与模型调用开销：从工作任务根因减负

本次不设置 30/40 次响应的硬阈值，也不要求修改模型上下文长度或 DeepSeek/Codex 配置。

**A12**：任务级诊断只做一次；提供全局索引、真实任务结果、工具目录和五方向包目录；先选问题，随后各自准备/冻结，不在各 Q 开重复 A12。A12 使用当前 GitHub 真实 API 及合法采证数据，不重复创造查看同类文件的临时工具。

**A3**：每轮收到短反馈、当前冠军和少数关键 case；默认只读本问题冻结工件和相关方向工作包，其他工具契约按需读取。不要先阅读完整 27 个版本或大量日志再开始编码。

**A4**：先看当前 incumbent、候选功能卡和每问题 `use_plan`；一次性确认控制策略和合理对照，再写共同程序与少量变体。不要求 Agent 构建临时物理模拟器来替代官方真实运行；本地测试只验证接口、导入、基本数据流。

**A5**：宿主先算真实调用、已知局部效果、任务对照；Agent 只选择合法事务并说明理由。原本 A5 需要反复查阅的常规统计应在输入包中有固定路径。

**公共提示修复**：`prompts/common.md` 中 A12 专属自测命令不能继续作为全角色通用命令；给 A12/A3/A4/A5 各自正确的测试入口和输出格式。避免 A4 因缺少 `target.json` 尝试无效 A12 测试。

**不增加响应预算控制器、历史总结 Agent、自动重试环或独立模拟器平台**。阶段完成的定义是合法工件与必要验证已满足；没有新错误或明确交付修改时停止无目的重复探索。可保留原统一阶段时限和进程清理。

---

## 11. 当前代码逐文件修改计划（Codex 必须逐项落实）

执行顺序建议按照下面的依赖安排，而不是按字母顺序一次性搜索替换。每项都应同步生产代码、对应消费端和测试；**旧主链删除，不能把新旧两套逻辑并行保留**。

### FLOW-01：统一协议与阶段数量（最先改）

**位置**：`policies/ours/tool_pool/config.py`、`defaults.json`、仓库当前 Ours 配置文件、`OURS_IMPLEMENTATION_PLAN_new.md`。

- 将新方法正式标记为新协议（建议唯一 ID：`ours-tool-pool-v5-problem-evolution`），避免新旧实验结果在协议名上混用。执行时如现有规范已提出同义命名，最终只选一处定义，不保留两个别名。
- 删除 `direction_round_allocation` 及其无效/零预算配置、解析、预算文件写入。固定方法约束集中在 `config.py` 或同一处已有常量：问题数 1–3、每问题最大内轮 3、每内轮新候选数 3、每外轮新程序上限 5，READY 控制早退。
- 保留 `max_outer_rounds=5`、开发 seed=12、原 `agent_stage_seconds=3000`、单工具执行 300s 及既有设备/资源设置。不随意扩展配置维度。
- 旧 protocol ID 在新运行的配置中明确拒绝，不静默用新逻辑运行旧配置；历史报告与运行记录不改写。

### FLOW-02：将固定五方向调度替换为一次 A12＋按问题搜索

**位置**：`controller.py::_search_directions/delivery_summaries/run_task`、`search.py::Direction`。

- 只启动一次 `outer_XX/analysis` 的 A12；由它返回冻结的问题列表。
- 为 `p01..p03` 各建立独立 `ProblemSearch` 对象（可由原 `Direction` 收敛重命名），构造函数获得冻结 problem 状态、Q、packet/material、contexts、全部允许工具，不再在 `run()` 内调用 A12。
- 每个有效问题独立启动 A3；可使用当前 `ThreadPoolExecutor`，最大并发不超过所选问题数（≤3）；同一问题 1–3 内轮串行。
- `delivery_summaries` 改为遍历实际问题，不遍历固定五 Q 的 `direction_state.json`。新 `C_t.json` 只包含本轮每问题交付的一个 Top1。
- `run_task` 原 wave/统计/A5/最终 freeze 主干保留，删除由 `allocate()` 导出的固定五 Q budget 主链与零预算 handoff。注意历史 `direction_budget.json` 只属于旧协议，不能作为新协议有效状态继续读取。
- 未完全成功必定有一次 A12；无有效问题/无有效 case 等属于显式 A12/搜索错误，不冒充正常“跳过工具进 A4”。若某个问题 A3 无有效候选，按失败报告明确区分；不能静默用旧正式工具冒充本轮 Top1。

### FLOW-03：一次 A12 中支持多个独立准备目标

**位置**：`search.py::accept_a12/accept_critic/freeze_state/stage_capability`、`preparation.py::draft/prepare/load_prepared`、`robolab/benchmark/stage_tools.py`、`agent.py::Stages.run`、`views.py::stage_overview`。

- 按 §5 增加 `problems.json` 小清单及 `problems/pXX/` 输出目录；解析/校验在一处，控制长度、Q、source_tool 和是否冻结。A12 每个问题先准备，再写 critic；同一会话覆盖全部问题。
- host `prepare_cases` 由当前无参数改为选宿主白名单中的 `problem_id`；可支持一批 problem_ids，内部准备独立输出与锁；不要接受路径/脚本命令。
- `preparation.py` 的现有单问题准备函数尽可能保留，通过传入**问题专用 root、Q、stage、draft 文件根**进行多次调用；每个问题产物独立。不复制一份新的 sampler、reference binder 或 scorer。
- 生成 `problem_state.json` 时写入已冻 epoch、Q、源正式生成版本、用法说明、case IDs 与 critic/checker；A3 不要求重新读 A12 原聊天记录。
- 更新阶段路径与角色 overview、A12 交付检查、自测入口；保留 `Stages.run` 的已发阶段身份、同会话恢复和原阶段预算。新增会影响阶段调用行为的源码必须进入 `stage_runtime_revision()` 等现有指纹。
- 验收同方向 p01/p02 独立 prepare 后，p01 读取的 frozen cases/critic 不变；已成功准备的 p01 不因 p02 同名文件覆盖。

### INNER-01：三候选及 READY 保留

**位置**：`search.py::run/propose/new_tool/score_all/ranked/final/stage_call`、`prompts/inner_propose.md`、A3 self-test。

- `submit.json` 三个候选槽；保留现有 per-candidate 隔离执行与正式批量 critic。
- 当前 Top1 精英携带至下一内轮，三新候选正式评分后与精英比较；结果无提升/平局保留前冠军；避免重算同一版本。
- 使用**当前 search.py 已实现的**全部 case READY 判定提前结束，并写 `stop_reason=READY` 与实际 `inner_used`；上限退出使用 `MAX_ROUNDS`。
- `previous_tools` 默认只提供当前冠军及其必要闭包，不把所有历史实现默认列在下一轮工作包。
- 单问题 final 仍只产出一份 Top1 工具；工具卡以可复用功能与局限为主，当前问题和使用计划从冻结 problem 引用。
- 不改评分器的 seed 权重、输出/思考 token 统计或 critic 公式；不同问题不能直接比离线分数高低。

### PACKET-01：原有全局/五方向包只改路由、不改筛选和 case 来源

**位置**：`services.py::packet/contexts`、`records.py::history`、`views.py`、`context_index.py`、`preparation.py`。

- 继续调用现有 `history(waves,None)` 和 `history(waves,q)`，保持 `fresh/rows` 口径、配额与证据投影不变。**不要**新建经验池、语义索引、Q 标签推断器或把 `prepare_cases` 的输入改成方向包的某 36 条 trace。
- A12 workspace 在全局包和方向包上使用独立路径前缀，解决文件名碰撞。初始 overview 列出材料入口；Agent 可以按需读相应方向包。
- 每问题 A3 获取该问题的 Q 方向工作包；相同 Q 的不同问题可引用同一方向材料，但各自的 cases/critic/搜索目录独立。
- 代码里解除 “Q 非空就只能选择该 Q 生成工具” 的工具权限过滤；**只解除工具访问限制，不修改 Q 方向 trace 筛选**。原始 API 仍 locked；隐藏传递依赖不变成任意可调用工具。
- 保留 context 原始 monitor、内容 hash、source identity、固定采样和 `InputUnavailable` 处理。此项改完用旧测试验证相同输入得到相同全局包/Q包和同 case 索引。

### PROG-01：A4 共同程序与候选变体的最小计划

**位置**：`prompts/program_compose.md`、`services.py::programs/_build_programs`、`builder.py::build/verify`、`delivery.py`（必要的轻量 JSON 校验）。

- 在现有最多五程序目录协议上增加 `program_plan.json`；校验 baseline、variant 目录、试用的 problem/candidate 列表和有效的 relation。**不做代码 patch DSL、任意 AST 自动修改和新编译系统**。
- A4 可以改完整程序 B；计划试用的每个候选优先有一个单候选变体；必要时一个组合。全部程序用现有 Builder 验真封存。
- 保留原有 A4 函数签名/工具 Runtime；允许把公共控制骨架放普通 helper 减少重复；脚本可复制共同 helper，但不要同时维护两套函数实现。
- 每程序 registry 的可用 alias 按真实计划与继承绑定生成，B 不默认挂全部候选；只列入 registry 仍不算实际调用。实际调用继续从 wave/monitor 统计。
- **跨外轮别名不串版**：先继承 incumbent 冻结的原别名→version 映射，再为当前候选分配新、不会撞名的别名；不因为正式池新增成员而按排序重新解释旧程序的 `candidate_01`。验收 copied-code、未入库赢家依赖、同名别名碰撞、非直接工具依赖。
- A4 提供明确试用计划但不因未调用扣成功率；任务成绩仍由原正式评测决定。

### PROG-02：正式程序对照、基线和精简真实报告

**位置**：`controller.py::run_task`、`services.py::wave/stats`、`records.py::winner`、`execution.py::execute_wave`。

- 首轮 Fix 参与 incumbent 对照；以后旧赢家仍按原可信执行身份复用。所有新程序依原 dev seed 正式执行；上一轮 incumbent 比较不重复生成新执行记录。
- 从已保存的 wave 和 `program_plan` 生成简短 B vs B+Ti vs 旧 incumbent 报告（胜/败 seed、实际调用覆盖、已知局部效果、进度）。程序版本不同的效果归属不能靠标签直接拼接。
- 不改变原始任务评分、量化、held-out/validation 或 MPS/NativeTrial 的物理执行协议。若 baseline 和工具版不共享真正相同的公共控制算法，则显式标记“程序方案比较”，不声称纯工具消融。
- 完整程序赢家可没有新候选调用；这不反向将全部候选判失败。

### POOL-01：A5 候选确实真实验证之后才可进池

**位置**：`pool.py::Pool.transaction`、`delivery.py::pool_proposal`、`controller.py` A5 packet、`prompts/pool_maintain.md`。

- 沿用 `add/remove/replace/notes/groups`、原始 locked、atomic snapshots、lineage 等全部正式池事务。
- 从当轮可信真实 wave 形成小的候选资格表：精确候选版本、实际调用次数、覆盖 seed、`pass/fail/unknown`、独立/联合来源、若有 B 对照则列结果。A5 不自行统计或声明 `verified=true`。
- 添加 `add` 和 `replace[].new` 时在唯一 `Pool.transaction` 准入处检查：候选属于当前 `C_t`，真实执行被调用，且有已知有效局部 pass 或正向同 seed 的任务对照（注意区分联合/独立证据）。没有有效证据则拒绝新增/替换，但保留候选实现和报告。
- 删除/说明更新仍使用原规则；已入池生成工具未在本轮被调用，不自动删除。联合证据不可伪造独立收益。
- A5 要合并拆分并改变实现时，产出的是下一轮需要经过 A3/真实执行验证的新候选，不能在 A5 末尾悄悄生成新未验证源码后宣布入池。

### PROMPT-01：各角色只负责自己的决策与验证

**位置**：`prompts/common.md`、`target_critic.md`、`inner_propose.md`、`program_compose.md`、`pool_maintain.md`、`views.stage_overview`、`self_test.py`。

- A12：一次分析当前任务，1–3问题、一次赋 Q，按问题准备及固定 critic；使用目录和已知公共返回，不能在工具卡里把工具描述成代码行位置。
- A3：每轮恰好三个新候选，参考当前冠军与短反馈，固定 case/critic，不重做 A12 工作。
- A4：完整程序成功优先，合理候选对照、复用公共控制骨架，正式真实执行以前只能做接口和控制流检查；不要求写临时物理模拟器。
- A5：只根据 script-computed 真实证据选合法池更新，不重算 critic。
- `common.md` 删除角色特定的 A12 `python inputs/self_test.py A12 ...` 默认命令，分角色提供正确自测。A12 host 自测按安全 problem_id 绑定；A3 保留现有批量 case 自测入口。若已有函数可以复用，不另写镜像 self-test 脚本。

### DOC/TEST-01：唯一规范与配置、测试同时改

**位置**：`OURS_IMPLEMENTATION_PLAN_new.md`、`scripts/ours/tests/test_current_protocol.py`、`test_a12_demand_protocol.py`、`test_stage_sessions.py`、`test_stage_overview.py`、`test_tool_pool.py`、`test_final_flow.py`、`test_data_boundaries.py` 等受影响测试。

- 更新唯一长期规范里“当前协议和阶段”部分；**旧实验事实与历史版本验收记录继续作为历史保留**，明确当时 protocol，不得删除或改写历史结果。
- 把测试中的“五方向各起 A12/A3、0/1 allocation、每轮五候选、首轮排除 Fix”等旧规范断言替换为新规范；同时保留不冲突的生命周期/身份/安全/分数回归。
- 更新所有受影响的 stage path、host capability、阶段概要、角色目录、内容指纹和 resume 规则；不得留下测试与实际 schema 不一致的死分支。

---

## 12. 异常与边界：明确报错，拒绝杂乱兜底

| 场景 | 唯一允许的语义 | 不允许做的事 |
|---|---|---|
| W0 或某外轮赢家已在全部开发 seed 成功 | 按现有外轮提前停止 | 为了填满 1–3问题再启动 A12 |
| 未全成功，A12 没提交合法问题 | A12 交付失败，保留原状态与错误、按原阶段恢复机制处理 | 悄悄改成 0 问题直通 A4，或自动代写问题 |
| A12 部分问题无有效 context | 按原准备错误说明；在该 A12 会话中改合法目标或显式失败 | 混进无关方向包、制造空 case 或新增无限重试阶段 |
| p01 与 p02 同属 Q | 两份独立冻结准备与 epoch，A3 各自并行 | 共享一个 `direction_state` 或互相覆盖 |
| A3 候选格式/代码坏了 | 用原交付拒收和 per-candidate 失败收据；剩余内轮按固定预算进行 | 生成伪候选或追加无限轮补救 |
| READY 在第一轮达成 | 立刻交付 Top1，`inner_used=1` | 为凑满3轮继续跑 |
| 到第3轮仍未 READY | 交付合法 Top1，标明 `MAX_ROUNDS` | 宣称 READY 或直接改 critic 阈值 |
| 所有问题都没有合法候选 | 报明确搜索失败并终止该轮，不标为成功外轮 | 用旧池冒充新交付形成虚假闭环 |
| A4 实际没调用候选 | `actual_calls=0`、未验证，程序可以按成绩选优 | 因为 registry 包含版本就记为已使用或自动晋升 |
| 某候选只有 unknown/联合效果 | 保留未知与联合来源，由 A5 审慎判断；不足资格不转正 | unknown 补零、联合收益平均分配、默认把工具判坏 |
| A5 想修改原始 API | 明确拒绝；可下轮生成新工具而非篡改 API | 解除 locked 或覆盖原 API 名称 |
| 中断/恢复/清理未知 | 使用现有冻结凭据、进程停止证明和相同阶段剩余预算 | 新增第二套恢复状态机、多阶段隐式续跑、静默吞异常 |

本次所有“证据不足/不适用/尚未到达”都要与“实际执行失败”分开。**这些区别在已有 monitor/statistics 中已有表达，不需要发明十几种新 status 枚举**。

---

## 13. 测试与验收标准（必须可自动检查）

### 13.1 流程与冻结测试

1. **W0 全成功**：不调用 A12/A3/A4/A5，按现有 freeze/evaluation 完成。
2. **W0 不全成功**：每外轮恰好一条 A12 逻辑会话；A12 选 1/2/3 问题均能运行；0 个问题不能被正常接受。
3. **同 Q 多问题**：`p01=manipulation`、`p02=manipulation` 各自 target/preparer/case/critic/epoch 不串；准备 p02 后重新读取 p01 完全相同。
4. **准备来源不变**：用同一组 waves 验证全局包/Q 包选中 ID 与旧版本一致；`merge_contexts()` 仍从最近三轮 `rows` 取真实 context；`prepare_cases` 不是从包内 36 条记录取 case；seed 均衡、每 seed 4 有效 case 的规则不变。
5. **准备冻结和恢复**：同一个已冻结问题重复 `prepare_cases` 直接返回同一结果；尝试改目标/preparer 被拒绝；已发阶段连接恢复不多派发、不重置阶段预算。
6. **Q 继承**：A12 问题 Q 到 target/contract/critic/checker/候选卡/实际 Q effects 一致，依赖工具原 Q 不被重写；原始 API locked。

### 13.2 内循环测试

7. **三新候选**：每 A3 轮要求三个不同提交目录；三候选全可评分时生成三份结果；有一份执行失败不新增第四份、不吞错误。
8. **精英缓存**：第二轮提交三个新版本，上一轮 Top1 参与同一排名，不因失败/平局被退化覆盖；完全不变的旧结果不重新执行。
9. **READY**：第1轮全 case ready → 只运行一轮；第2轮全 ready → 只两轮；三轮都不 ready → 合法 Top1 和 `MAX_ROUNDS`。非 Top1 READY 不触发早停。
10. **独立性**：三个问题最多九个不同 A3 阶段；仅实际发生内轮产生模型账单；不同 critic 的离线分数不被拿来跨问题“全局选第一”。

### 13.3 A4、真实调用与 A5 测试

11. **程序数量/格式**：1、2、3候选时分别可提交合理的 2–5 程序，目录/计划一一对应；不用凑满五个；不复制新 runtime，现有 Builder 验真仍有效。
12. **程序目标自由**：B 可以包含新的完整任务控制改进；工具变体的有效比较与 B 共同骨架关系清楚；没有候选使用 bonus。
13. **候选实际调用**：registry/plan 列入但未调用 → 实际调用为0；真实调用版本与冻结别名一致；不把引用了工具文件当作成功执行。
14. **跨轮绑定**：老程序使用 `candidate_01` 冻结的旧版本，新轮产生另一个新工具时，旧程序仍引用旧版本；新程序若继承旧源码也不被静默重新绑定。所有传递依赖可重放。
15. **真结果比较**：B vs B+Ti 在相同完整开发 cohort 下计算成功 seed 的得失，未调用 seed 仍参与任务成绩；联合版本不自动拆成每工具独立正贡献。
16. **入池资格**：未调用、全 unknown、离线分高但真实无正证据 → A5 不能 add/replace.new；真实调用且满足合法证据条件才可转正；删除旧生成工具与注记操作不误受新增门槛影响。
17. **原始工具保护**：原始 API 不可删除、替换或改写；生成工具不同版本可共存和取舍；活动目录删除不删除冻结程序依赖。

### 13.4 回归、安全、任务结果

18. 运行并更新相关 Ours 单元/集成测试；旧 0/1／固定五方向的断言按新方法改写，恢复/进程清理/可信缓存/参考隔离相关测试必须继续通过。
19. A4 不再误用 A12 `target.json` 自测命令；A12 多问题自测只允许宿主授权的 problem_id 和固定预览，不能越权读其他任务或 held-out。
20. 新运行写出独立新协议运行目录和 stage receipt；阶段重启、取消、异常清理后不得出现重复候选入池或新旧目录互相污染。
21. **至少做一次小规模真实开发验证**（先单任务、单问题、一次完整外轮；再增加同 Q 双问题）。记录：每内轮候选数、READY 退出轮数、每阶段模型响应/总输入+输出 token、候选实际调用覆盖、B/工具版同 seed 结果、A5 最终事务。**没有运行 GPU 实验前，不能声称已证实省 token 或提升成功率**。

### 13.5 完成定义与 Codex 最终交付

Codex 应完成：

- [ ] 当前源码 HEAD 与本文基线差异审查，并记录冲突或已存在修复。
- [ ] 新主链的 controller→A12→逐问题 A3→C_t→A4→真实执行→A5 完整接通。
- [ ] 删除已无消费者的旧 0/1 五方向调度分支与失效配置/提示/测试，不保留两套模式共同运行。
- [ ] 全局＋五方向工作包和 case 来源的旧行为经回归验证，**未进行 Rebuffer 数据模型重构**。
- [ ] 所有新字段由唯一上游定义，消费端完整接通，不因目录名碰巧相同而隐式关联。
- [ ] 原始 API locked、生成工具不可变版本和候选独立身份成立；跨轮别名不会静默换版。
- [ ] 每问题三候选离线演化和 READY 早停可测；A4 形成合理的任务程序和工具试验；A5 只能针对真实证据维护正式池。
- [ ] 所有新增数据结构、角色提示、配置、stage overview、测试、规范 `OURS_IMPLEMENTATION_PLAN_new.md` 同步更新。
- [ ] 对每个修改任务报告具体文件/函数、删除的旧路径、单测与集成测试结果、未通过项以及未开展的真实实验。不要只给“设计已完成”之类总结。

---

## 附录 A. 源码检索与关键依据（固定 06eabc0）

- [controller.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/controller.py)：固定五方向 `_search_directions`；`run_task` 原 `allocate`、A4、wave、A5 及 freeze。
- [search.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/search.py)：单方向 A12＋A3；Top1全 case READY；每轮最多五候选；正式离线评分。
- [records.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/records.py)：`history` 全局/方向筛选；`allocate` 旧 0/1；winner、statistics、Q效果。
- [services.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/services.py)：`packet` 组包、Q工具过滤、`contexts`、`_build_programs`、`wave/stats`。
- [context_index.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/context_index.py)：从可信 `waves[-3:].rows` 合并真实 contexts；去重和确定性按seed/程序采样。
- [preparation.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/preparation.py)：`target.context_operations`、每条 context `prepare_inputs`、冻结、预览与参考绑定。
- [stage_tools.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/robolab/benchmark/stage_tools.py)：当前 A12 无参数 `prepare_cases`、A12/A3 self_test。
- [agent.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/agent.py)：每阶段独立会话、冻结输入与预算、工作包发布、恢复。
- [delivery.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/delivery.py)：critic schema、原子池 proposal 格式。
- [builder.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/builder.py)：程序自包含构建、registry aliases/sites、工具依赖封存、代码身份。
- [runtime_public.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/runtime_public.py)：`tools.effect()`/`scope.call()`，工具及依赖调用边界。
- [monitor.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/monitor.py)：原始/生成实际调用与消费者 interval 记录。
- [effects.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/effects.py)：以实际调用绑定冻结 checker 生成局部效果。
- [pool.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/policies/ours/tool_pool/pool.py)：正式池原子事务、原始工具 locked、新候选加入与 lineage。
- [现行唯一主规范](https://github.com/yutonglilili/benchmark_new/blob/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/OURS_IMPLEMENTATION_PLAN_new.md)：包含历史方法和验收记录，实施后必须同步“当前方法”章节，保留历史事实。
- [现行测试目录](https://github.com/yutonglilili/benchmark_new/tree/06eabc019bcd6f8ced8683bc71aba80dc5130f92/My_Project/scripts/ours/tests)：`test_current_protocol.py`、`test_a12_demand_protocol.py`、`test_final_flow.py`、`test_stage_sessions.py`、`test_tool_pool.py` 等。

## 附录 B. 给 Codex 的简短执行说明

> 请完整阅读本文件并对照当前工作树逐条实现。先盘点现有实现和测试，再按第11节的依赖顺序修改 `My_Project`；删除被取代的旧主链，优先复用已有 scorer、preparer、context index、Rebuffer、Builder、Pool、恢复与真实执行机制。严格保留第0节的决议，尤其“全局＋五方向工作包与 case 来源不变”“每外轮一 A12、1–3 问题”“每内轮 3 新候选、最多 3 轮、READY 早停”“每问题 Top1”“A4 完整程序任务成功优先”“A5 真实验证后才入池”。不增加 Agent 阶段、不建立全新 Rebuffer/奖励数据库、不加入复杂重试兜底。同步提示词、配置、唯一规范和测试，运行所有相关本地回归并交付具体代码差异及验证报告。没有实际运行的 GPU 实验不得宣称已通过。
