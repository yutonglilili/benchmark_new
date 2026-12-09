# Ours：A12 分步指导与评价设计完整修改方案

日期：2026-12-08。核验基线：`yutonglilili/benchmark_new`，提交 `494fe6470894d14861e09ae1ccdae9ad618034d5`（12.8Ours更新）。本文所有源码路径均相对 `My_Project/`。

**本文是交给项目 Codex 执行的修改规格。本次只核验代码并编写方案，没有修改或上传运行代码，也没有运行新方案实验。** 若实施时 HEAD 已变化，先对应本文列出的函数核对差异，再修改；不要覆盖后来已正确实现的逻辑。

## 1. 最终要形成的架构

A12 保持一个 Agent 会话、一个原阶段预算。入口给完整任务概览、稳定约束、四步路线和第一步详细说明；进入后续工作环节时，读取对应的详细指南，并同时获取该环节需要的证据。四份指南平铺，使用固定 ID 直达，不再增加“目录→子目录→格式说明”的文件链。

| 环节 | Agent 要解决的问题 | 指导什么时候出现 | 既有交付或结果 |
|---|---|---|---|
| 01 诊断与选择路线 | 是程序使用问题、旧工具能力不足，还是缺少新能力？ | 随入口直接完整提供 | `problems.json`；必要的短 `integration_note` |
| 02 能力与评价设计 | 工具服务谁，输入输出是什么，凭什么比较不同方法？ | 首次进入设计时读取 | 原 `problem/use_plan/target` 和 critic 草案中的设计 |
| 03 准备真实 case | 如何从授权记录形成合法、固定、可比较的输入？ | 首次编写 preparer、正式 prepare 前读取 | `target.json`、`prepare_inputs.py`、Host 冻结 case |
| 04 critic、fixtures、自测与提交 | 评价是否真正测量所需能力，最终文件是否正确？ | 首次落实冻结 case 上的 critic 时读取 | `critic.json`、`critic.py`、`critic_fixtures.jsonl`、原 Host 自测收据 |

这里的“固定思维链”落实为**固定工作顺序、证据要求和交付检查**。不要求 Agent 写内部推理全文、逐条打卡、另交计划或阶段总结。Host 不根据是否读过某个文件判断科学质量。

```mermaid
flowchart TD
  A["A12：概览＋01 诊断"] --> B{"本轮有工具能力问题？"}
  B -->|无| C["0 问题＋短集成说明"]
  B -->|有| D["02 能力与评价设计"]
  D --> E["03 准备并冻结真实 case"]
  E --> F["04 critic、fixtures 与自测"]
  C --> G["Host 最终验收"]
  F --> G
  G -->|有问题| H["原 A3 内循环"]
  G -->|0 问题| I["原 A4 程序演化"]
  H --> I
```

不把自测单独拆成第五份指南：它与 critic 修复紧密相连，单独拆开只会在提交前多一次读取。多个问题复用已经读过的指南，不按 p01/p02/p03 重复加载。允许先完成一个问题，也允许批处理共享输入的问题，不强制所有问题同步推进。

## 2. 三种内容必须继续分开

| 内容 | 放在哪里 | 包含什么 | 不得混入什么 |
|---|---|---|---|
| 执行记录材料包 | 现有 rebuffer 全局包、方向包 | trace、工具调用、返回、关联动作、公开观测、真实结果及详情 | A12 操作说明、某阶段提示词、阅读流程 |
| 阶段指令包 | 本阶段只读 `inputs/stage/` | 阶段概览、四份指南、对应 authoring 格式 | 私有任务评分阈值、未授权状态 |
| 阶段上下文与交接 | 原 stage packet/brief | 当前程序、已有合同、合法摘要、上一阶段的短判断 | 把 Agent 判断冒充 Host 验证事实 |

A12/A4/A5 继续使用全局执行记录包；A3 继续使用对应方向包。候选工具片段、调用记录和作用域信息继续保留在原执行记录结构中。本次不重写材料层级、不改变原选样规则。

`packet_read` 是统一读取接口，因此可以一次读到阶段指南和授权记录；共用读取工具不意味着把阶段说明存进 rebuffer。`inputs/task_packet.json` 是当前阶段的读取清单，也不等同于通用执行记录包。

**不实施此前提过的 `completion_spec` 私有任务阈值方案。** 不把任务成功判定角度、位移、隐藏状态条件或评测器源码发布给 Agent。Agent 根据自然语言任务、公开接口、公开观测和原有授权结果充分完成动作。合法公开工具参数、A12 有独立依据的工具级评价阈值，与私有任务终局阈值区分处理。

## 3. 当前代码具体缺在哪里

| 当前位置 | 核验到的行为 | 本次修改 |
|---|---|---|
| `prompts/target_critic.md` | 工作顺序、所有格式/fixture/self-test 细则集中在一份入口提示 | 改为概览＋稳定约束；详细步骤移入四份指南 |
| `views.render_brief()` | A12 首屏 selected 包含完整 `authoring` | 从首屏移除全量 authoring，保留完整 Reader 入口；分步提供相关规范 |
| `packet_reader.Reader.read_sections()` | `file_ref` 内容无条件按 JSON 解码 | 增加明确的 Markdown 解码分支，复用授权及 SHA 验证 |
| `delivery.problem_manifest()` | 强制 1–3 个问题 | 改为 0–3；0 问题必须有短集成判断 |
| `controller._search_problems()` | 无条件创建 `max_workers=len(states)` 线程池 | 0 问题在构建方向包和线程池之前返回空候选 |
| `trusted_checks.run()` | A12 自测要求合法 `problem_id` | 保持此语义；0 问题不调用虚构的无参数 critic 自测 |
| `prompts/common.md`、`views.task_packet().stop_condition` | 无条件要求最终 self_test 通过 | 改成按角色/是否有问题适用；0问题走 manifest 验收，其余要求不变 |
| `preparation.prepare()` | 全部输入不可用时可能返回 `ok=True`，但没有 `prepared.json` | 导航提示依实际冻结状态，不能凭 ok 判断进入 critic |
| `Analysis.accept()` | 只遍历最终 manifest 中的问题 | 检查已经成功冻结的问题不能在最终提交中被删除 |
| `delivery_summaries()` | 交接依赖实际 problem_state | 0 问题增加 manifest 顶层短 note 的接线，不创建假问题 |

这说明只新增四个 Markdown 文件不够：必须同时调整首屏装配、读取入口、冻结状态提示与零问题分支，否则详细说明仍然被重复注入，或者提示词给出的路线根本跑不通。

## 4. 文件组织与唯一来源

新增源文件：

```text
policies/ours/tool_pool/prompts/a12_guides/01_diagnose_route.md
policies/ours/tool_pool/prompts/a12_guides/02_contract_evaluation.md
policies/ours/tool_pool/prompts/a12_guides/03_prepare_cases.md
policies/ours/tool_pool/prompts/a12_guides/04_critic_verify.md
```

首次发行 A12 时，把模板正文与对应的机器规范合成最终文件，发布到：

```text
inputs/stage/a12_guides/01_diagnose_route.md
inputs/stage/a12_guides/02_contract_evaluation.md
inputs/stage/a12_guides/03_prepare_cases.md
inputs/stage/a12_guides/04_critic_verify.md
```

在 `views.py` 使用一个固定注册表统一维护下表；首屏目录、发行路径、Reader section、后续工具提示均从同一表生成，不分散手写四套映射。

| section ID | 模板/发布文件名 | 生成附录的内容 |
|---|---|---|
| `a12_guide_diagnose` | `01_diagnose_route.md` | manifest 格式、0–3 数量、ID/Q 规则、integration_note 规则 |
| `a12_guide_design` | `02_contract_evaluation.md` | target 字段、I/O schema 约束、reference 能力与 metric 语义相关规范 |
| `a12_guide_prepare` | `03_prepare_cases.md` | prepare_inputs 签名/返回、加载与 codec、prepared 字段、冻结规则 |
| `a12_guide_critic` | `04_critic_verify.md` | critic 函数、metric/gate/参数/ref、fixture 规范、检查与当前字节规则 |

`authoring.py` 保留 `reference()` 完整参考，新增 `reference_for_step(step)`，仅对现有权威 metadata 做固定投影。manifest 新规则也在这里引用 delivery 的共享定义。模板只写目标、步骤、判断依据；字段名、枚举、最大数量、函数签名从共享 validator/authoring 生成，不再手抄一份。

每份最终指南必须是**读取一次即可使用的完整正文**，不能又要求先打开另一个格式索引。完整 `sections=["authoring"]` 和 `inputs/authoring.py` 仍保留，供具体问题查询；默认不再全量读取。

## 5. 入口到底给什么、移走什么

入口 system prompt 保留 `common.md + target_critic.md` 的原组合方式。`target_critic.md` 改写为本文附录的概览。初始 brief 保留当前轻量任务事实和第一指南的完整发行正文。

初始必须直接可见：

1. A12 职责、最终文件、0 问题分支、完整四步路线。
2. 当前任务自然语言、当前程序身份、主要执行结果、已有工具接口与现有轻量材料目录。
3. 所有阶段一直有效的权限、公开/私有边界、首次成功 prepare 的冻结约束。
4. 01 诊断指南及其 manifest 格式附录。
5. 四个固定 section ID、准确文件路径、直接查询示例。
6. 已有上一轮短判断和维护事实；准确区分事实与判断。

从首屏移走：完整 authoring、02–04 正文、全部 fixture 细则、尚未进入环节的大段示例。不改成把这些内容复制到概览中；否则分步读取名存实亡。

**第一指南只从已发行的同一份字节展开一次。** Reader 后续读到的第一指南与首屏对应内容完全一致，不分别渲染两个版本。A4 原来直接得到的当前完整业务源码、A3 原冻结合同等已有首屏能力保持原样。

## 6. 四步具体如何工作

### 6.1 01：先判断应该改哪里

诊断顺序固定为：定位任务中尚未满足的条件 → 查看实际相关调用和当前消费代码 → 核对确切版本的能力 → 选择程序修复、工具改版或新工具。

| 判断 | 证据要求 | 路线 |
|---|---|---|
| 工具已经能提供所需结果，但程序忽略失败/返回、状态未更新或分支不正确 | 当前合同、当前调用/消费点、对应执行记录 | 程序修复；没有其他能力问题时可为 0 问题 |
| 工具具备该功能，但合法输入上的准确性/鲁棒性/覆盖不足 | 具体失效输入、现有版本、可比较的功能目标 | 为旧工具提出改版问题 |
| 缺少实际消费者需要的可复用能力 | 输入来源、消费者、能力缺口和可评估性质 | 提出新工具问题 |
| 材料不足以确认原因 | 缺失的证据及现有可验证判断 | 有针对性地读取；仍不足则如实保留疑点，不伪造结论 |

不能因为 A4 能把任何算法写在 policy 中，就判定工具池总是足够；也不能把一次常量调整、重命名或没有消费者的简单包装当作必须演化的工具问题。

允许连续五轮都为 0。如果证据支持，这就是合法路线；不设置“连续两轮 0 后强制造工具”等配额。平衡来自每轮读取新的真实执行事实，并检查上轮集成修改是否实施、是否有效、原能力判断是否仍成立。没有实际内循环时，实验分析不得把收益归为工具演化。

### 6.2 02：先设计可比较的能力，再大量准备材料

按照以下顺序形成设计，写入已有字段，不新增设计报告：

1. 明确消费点：哪个程序决策将使用输出，输出变化会如何改变行为。
2. 定义输入和输出：在线真实可获得的公共输入、单位/坐标系、正常返回、拒绝与未知语义。
3. 区分精确计算与质量优化：精确函数可定义唯一结果；质量优化固定语义和必要约束，保留 A3 的方法空间。
4. 定义评价原理：哪些性质是必要可用条件，哪些性质能比较两个合法结果的好坏。
5. 为每个性质找到独立依据：公开输入或已授权 evaluator reference；小范围检查这些证据确实存在。
6. 预想能够区分方法的同 case 好/差输出与边界，再决定正式 preparer 需要哪些材料。

这里“先设计 critic”指先明确功能与评价原理，允许起草 critic 配置，不要求在看到真实字段前一次写完全部数学实现。接下来仍走原 prepare，之后完成 critic。不能为了提示顺序增加一次预准备会话、一个科学审批环节或新的冻结点。

评价需要覆盖以下根本问题：

| 必须区分 | 错误方式 | 正确落实 |
|---|---|---|
| 必要条件与质量 | 字段合法就满分 | 必要条件决定可用性；有依据的质量指标比较合法输出 |
| 精确函数与算法偏好 | 把某个未经证明的启发式写成唯一正确答案 | 固定能力目标，允许不同实现方法；精确计算只声称精确计算能力 |
| 真实输出与金标准 | 历史工具返回什么，候选就必须返回什么 | 只有独立依据支持时才作为标准 |
| 历史结果与反事实 | 一个历史动作成功，就给所有新动作记成功 | 历史结果只属于实际执行过的动作；新输出按可用证据评价 |
| 离线分数与物理成功 | 静态几何分数高就宣称任务能完成 | 明确实际验证的局部能力；未测物理效果保持未知 |
| critic 与消费者 | 满分输出被当前消费者固定规则必然拒绝 | 对齐合法语义和静态消费约束；新观测引发的运行时拒绝另行判断 |

### 6.3 03：prepare 成功才产生冻结事实

完成 `problems.json`、`target.json`、`prepare_inputs.py` 后调用原 `prepare_cases({"problem_id":"p01"})`。

preparer 接收一个已解码的真实公共 context，直接返回 input_schema 所要求的字典。它只提取/转换材料，不执行候选算法、不制造记录、不混入私有参考。`InputUnavailable` 表示所需证据确实不可用，不能用来删除困难但合法的输入。

诊断用的抽样记录材料包，不替代原正式准备来源。保持完整授权 ContextIndex、原抽样器和冻结机制，不拿 Agent 手选的几条容易样例替代正式 case plan。

首次实际成功准备后，problem/use_plan、target/I/O、preparer 和真实 case 按原规则冻结。Agent 查看覆盖和排除摘要、相关 case 的结构及必要具体值；覆盖不等于质量或 READY。

当前 `prepare()` 的无兼容输入路径必须准确展示：

- 没有 `prepared.json`：没有成功冻结，不能提示进入 critic；指出无兼容输入或具体提取错误。
- 存在并验证匹配的 `prepared.json`：才展示 `input_contract_frozen=true` 与 preparation version。
- 已冻结后设计无法成立：走现有明确失败路径，不删除问题、暗改合同、重采样来掩盖。

### 6.4 04：让 critic 能识别“可用但差”和“确实好”

在冻结 case 上完成 `classify_case`、`evaluate`、`check_effect`、参数/ref 配置和独立 fixtures。沿用当前协议，不创建另一套评分引擎。

具体要求：

1. 每个必要 gate 必须实际参与判定。仅返回 diagnostic measurement 不等于 enforce。
2. 同 case 的 better/worse 使用相同输入/参考、不同合法输出，排序来自独立功能依据，不由被测 critic 自己生成答案。
3. 保留原 boundary、gate satisfied/failed/missing、合理拒绝、缺证据等覆盖。未知不是通过，也不能让候选推断自己拿不到的私有信息。
4. 输出若需消费者采用，检查静态接口兼容性；不能为了让某算法通过而随便删掉消费者合理约束。
5. 有效事件必须关联实际消费动作和观测；调用了工具不等于使用了它，关联记录不等于因果证明。
6. 精确公式都满分可以合理，但只证明该公式；质量优化问题必须有真实可比较的输出空间。保持既有 READY/评分规则，本次不另设提前结束门槛。
7. 运行每个实际问题的原生 `self_test({"problem_id":"pXX"})`，只修复相关缺陷并复测最终字节。通过后再改文件会使收据过期，必须重测。

self_test 验证的是当前合同、case、fixture 与实现要求，不是完整真实 seed 成功证明，也不能保证任意 critic 数学都正确。

## 7. 读取与提示：最多四份，不做阅读打卡

每份指南第一次进入对应活动时读取；多个问题共享。发生上下文压缩、内容已不可用或有具体规则疑问时可直接回读，不强制永不重复。无需发送“我已读完”的模型回复。

固定直接查询：

```json
{"sections":["a12_guide_design"]}
```

若当前需要确切工具和程序，可合批（把占位 alias 替换为已登记 alias）：

```json
{"sections":["a12_guide_design"],"tools":["EXACT_ALIAS"],"source":"incumbent"}
```

准备前指南与确切公共记录输入合批：

```json
{"sections":["a12_guide_prepare"],"materials":{"operations":["EXACT_OPERATION"]},"view":"summary"}
```

实际 case ID 已可见后，critic 指南与 case 合批：

```json
{"sections":["a12_guide_critic"],"problem_id":"p01","cases":["case_01"],"case_fields":["inputs","context"],"view":"summary"}
```

这些都是现有 `packet_read` 的组合能力，只有 guide section 是本次新增注册值。具体操作名、alias、case ID 必须从当前发行输入取得，不猜写路径。

注意当前 `fields` 对此次所有 sections 统一投影。**不要把 guide 和 prepared 放在同一请求，却使用仅 prepared 存在的 fields。** 需要精确 prepared 字段时使用已有查询：

```json
{"sections":["prepared"],"fields":["version","preview","preparation_contract","summary"],"problem_id":"p01"}
```

不为解决这件事新增 per-section 查询语言。指南与 records/tools/source/cases/materials 合批保持现有投影语义。长数值继续由记录包/case Reader 的摘要与 full_query 提供，不因指南读取自动展开大数组。

## 8. 工程接线：具体改哪些函数

### 8.1 `views.py`、`authoring.py`：注册和装配

- `views.py` 增加固定四项 guide 注册表和轻量渲染函数，合成模板正文、`reference_for_step` 附录及直接下一指南查询。
- `views.task_packet()` 只给 A12 注册四个 section，使用已发行 Markdown 的 `file_ref`、SHA、来源和明确 `content_type="text/markdown"`。
- `views.render_brief()` 的 A12 selected 删除完整 authoring，加入同一已发行 01 正文和精简指南目录；不提前加入 02–04。
- 将 `render_brief()` 末尾“只为缺失事实读 packet_read”的句子改为“读取当前活动需要的阶段指南或具体材料”；避免与进入新活动读指南的要求冲突。
- `views.stage_overview()` 同步 0–3 和条件交付：空问题不要求每问题文件与 critic 自测。
- `views.task_packet()` 的 `stop_condition`、`read_examples.self_test` 和 `render_brief()` 的 Deliver and check 同步条件语义：A12仅实际问题调用 self_test；0问题直接提交结构验收。不要一处写允许0、另一处仍要求无条件自测。
- `authoring.reference_for_step()` 从现有 reference/共享常量投影；`reference()` 完整入口继续保留。

`authoring.reference()` 的 files/lifecycle 也要同步0问题和条件自测语义，不能只更新新投影、留下旧全量参考冲突。`authoring.py` 同时以仓库包模块和已发布独立模块运行；新增共享常量/函数导入沿用现有 `__package__` 双分支：仓库侧 `.delivery`，发行侧 `ours_delivery`。不要写一个在Agent workspace不存在的 `delivery` 导入。两个运行方式都做实际导入和reference调用检查。

### 8.2 `agent.py`：跟原只读材料一起发行

- 在 `Stages.run()` 首次发行材料时生成指南字节，进入原 materials/assets/runtime 合并与冲突校验，然后走原对象发布、只读 grants。
- 在生成 task_packet 前完成指南发布与 SHA 绑定；首屏从相同内容展开。
- 不从 Agent 的 workspace 临时写一份未授权指南；不在运行时直接读 repo 最新模板绕过已发行版本。
- 恢复分支继续使用原 prompt/system_prompt/task_packet/inputs。旧 stage 不现场升级；当前 runtime 不兼容时沿用现有明确拒绝及原 runtime 恢复规则。
- 尽量在现有模块实现；若另增 Python helper，把它加入 `stage_runtime_revision()` 及必要发布清单。Markdown 内容由发行文件 SHA、task_packet、capability 和既有输入绑定保护；不因为提示文字调整去改科学 sampler/preparation 的身份。
- `trusted_checks.binding()` 已绑定发行的稳定 inputs，指南自然进入原收据身份，无需另造指南验收收据或阅读状态。

### 8.3 `packet_reader.py`：受限 Markdown 支持

在 `Reader.read_sections()` 的 `file_ref` 分支：

1. 继续通过 `authorized_path()` 读取，验证发行 SHA。
2. 未声明 content_type 的旧条目保持 JSON 行为。
3. 明确 `text/markdown` 的指南按 UTF-8 解码，`value` 返回正文字符串；不猜类型，不解析其中任意路径。
4. 未知类型显式报错。外层保留 section 来源、文件引用与版本元数据。
5. 原分页、响应 version、缓存、路径授权和错误返回保持同一线路。

指南正文完整返回是目标；若组合请求触及原响应分页，继续使用已有续读机制，不能静默截断或误称完整。发布时检查单独一份指南能在正常响应规模内读完，避免人为写成超长手册。

无需新增 `stage_guides` 顶层 selector、专属工具或 provider 适配。原 Python CLI 的 `--sections` 自动进入同一路径。

### 8.4 `robolab/benchmark/stage_tools.py`：短导航提示

在 `StageTools.execute()` 返回组装层，为 A12 的 prepare/self_test 增加很短的 `workflow_hint`；不把阶段导航写入科学 preparation 工件或 critic 结果。

- prepare 后依据已有冻结记录及版本显示 `input_contract_frozen`。实际冻结成功才给 `a12_guide_critic` 查询。
- 无兼容输入/未冻结时指向 prepare 指南，说明先处理当前问题；不能凭 `ok=True` 宣布成功。
- 自测失败保留准确错误、details 入口，指向04修复说明；不自动再开一个模型回合。
- 自测通过只表示该问题当前字节通过。其他问题未完成时，不能宣布整阶段完成。
- 重复 prepare、缓存自测返回同样语义的导航。不要仅在首次路径加提示。
- 导航只给短句和准确 query，不每次返回整份指南；Agent 已读过时无需再读。

Codex 与 DeepSeek/Qwen harness 均已使用同一 StageTools；核对两条 transport 和 CLI，不能只改一个后端。保持 A12 self_test 的现有 `problem_id` schema，不增加 0 问题专用工具。

同步修改工具描述：`packet_read` 明确可读已发行阶段指南，`sections` 的说明明确 A12 指南只对 A12 注册；`self_test` 明确 A12无问题时不适用。枚举仍从实际 available_sections生成，不手写另一份 guide ID 列表。

`prompts/common.md` 当前无条件要求 native self_test 通过，必须替换为：按本角色适用的要求自测；A12每个实际问题都要取得当前字节收据，合法0问题提交由Host验收manifest、短note和冻结一致性，无需critic自测；A3/A4/A5原自测要求不变。公共提示“Use native packet_read for a concrete missing fact”也改成允许相关阶段指南：A12按当前活动读取对应已发行指南，可以与证据合批。不要在common中复制四指南正文。

## 9. 0 问题如何完整落地

### 9.1 manifest

`delivery.py`：将 `MIN_PROBLEMS` 改为 0，保留 `MAX_PROBLEMS=3`。非空 ID、Q、problem/use_plan 原校验不变。增加共享的顶层 `integration_note` 校验：字符串；0 问题必填且非空；非空问题可省略；长度上限沿用现有短文字的 4000 字符。此为提交格式校验，不是模型响应预算。

```json
{
  "problems": [],
  "integration_note": "引用具体执行事实与当前工具能力，说明本轮应修复哪个程序消费点、为什么暂不需要工具改造，以及仍有何不确定性。"
}
```

这是格式示例，不把示例文字作为有效科学判断。实际 note 通常写几句话，使用已有记录 ID，不要求新增表格或评分。

`problem_manifest()` 继续返回列表。让完整 manifest 校验调用共享 note 校验；`problem_entry()` 的单问题路径保持独立验证，不把顶层 note 加进每个已冻结 problem 身份。修改 note 不应让其他问题的科学自测收据无故失效。

### 9.2 acceptance 和防绕过

`search.Analysis.accept()` 从 sealed submission 读取一次 manifest：

1. 校验问题列表与顶层 note。
2. 从本 stage 原目录中收集已经成功生成 `prepared.json` 的问题 ID；要求它们全部仍在最终 manifest 中。
3. 空列表且无已冻结问题：通过最终结构验收，不要求空 target/preparer/critic/fixture，不宣称 READY 或 self_test 通过。
4. 非空：原 prepare、当前字节收据、accept_prepared/accept_critic 全部保留。

不能在 prepare 成功后因为 critic 难写而删掉问题、改成0绕过冻结。准备之前的草稿可以修改；无兼容 case 且未实际冻结时允许重新判断。不得把“非空问题失败”自动降级成“程序修复路线”。

`trusted_checks.require_receipts()` 对0问题自然无 per-problem 收据可查，但仍使用同一完整 manifest 校验。**0 问题直接提交，由原 Host acceptance 检查；不调用 `self_test({})`。** 当前 A12 自测只用于真实问题，本次保持这一语义。

### 9.3 controller 与短交接

`Analysis.run()` 的内部结果改成 `{states, summary}`；`summary` 来自已封存 manifest，包含 problem_count、IDs、integration_note、manifest identity 和来源 stage，标记为 Agent judgment。

`controller._search_problems()`：

1. 验收返回后用原不可变 `publish()` 保存 `outer_XX/analysis_summary.json`。
2. `states` 为空时，在方向包构建和线程池之前直接 `return {}`。
3. 非空保持原 A3 路线；全部 A3 失败仍报原错误。

`run_task()` 对空 candidates 仍继续 A4、真实执行、原历史最优选择和 A5；下一外轮仍运行 A12。不能因为没有新工具跳过整个外轮，也不把 Fix 重新放进开发晋级。

A4 的 stage packet 首屏显示当前 `analysis_summary`；`TaskServices.analysis_packet()` 下一外轮带 `previous_analysis`，与现有 `previous_maintenance` 同级。A5若使用同一短判断，复用同一个来源。`delivery_summaries()` 继续服务实际工具问题，不生成 p00。

这是一份 Host 从既有提交派生的小对象，不是要求 Agent 再写报告。只进阶段交接，不进 rebuffer。恢复时必须匹配 sealed manifest identity，不从可变 workspace 草稿重新取 note。旧冻结实验保持原样，不就地迁移。

`trusted_checks.stage_status()` 对空声明显示 `problem_count=0` 和实际冻结情况，明确最终结构验收尚未发生；不能把空循环显示成“所有 critic 已通过”。有问题时继续派生原冻结/收据状态，不新增 `current_step.json`。

## 10. 与 A3/A4/A5 的最小衔接

A3 仍读取冻结合同和对应方向执行记录包，原候选数、case、评分、READY、Top1 和内轮规则不变。A12 的详细操作指南不发给 A3；A3需要的是已经完成的科学交付。

A4 首屏接收当前短集成说明与已有工具交接。A4 提示只补充通用要求：检查结果必须影响对应控制分支；前提失败不继续依赖它；fallback 保持原约束；命令目标/预测与对象实际测量区分；恢复后重新获取必要状态并清理已失效的错误标记。不能写成某个任务的固定参数或私有完成阈值。

原 effect scope 的使用说明必须表达清楚：作用域包含“候选工具输出→消费决策→对应实际动作/检查点”，相关动作执行结束后再退出。工具输出被拒绝、没有动作或没有观测时如实记录；没有证据不能自动记 effect pass。保留原事件及 checkpoint 协议，不新增因果归因平台。

A5 和下一 A12 继续看到原有调用、采用/拒绝、作用域内真实动作与任务结果；区分观察与判断。此次不再扩张成新的维护评分系统。若实际 runtime scope 生命周期另有 bug，必须以具体调用链复现后修复，不能仅凭一句通用提示宣称该 bug 已修好。

## 11. 精确文件修改清单

| 文件/目录 | 必须完成的改动 |
|---|---|
| `policies/ours/tool_pool/prompts/target_critic.md` | 替换为入口概览；0–3；条件交付；四指南直达；删除全量 authoring 已注入的旧说法 |
| `policies/ours/tool_pool/prompts/common.md` | 自测要求按适用路径表达；A12合法0问题由Host结构验收；保留其他角色要求 |
| `policies/ours/tool_pool/prompts/a12_guides/*.md` | 新增本文附录四指南；不写任务专用参数/隐藏阈值 |
| `policies/ours/tool_pool/authoring.py` | 共享 metadata 的分步投影、manifest/note 新规则；保留全量参考 |
| `policies/ours/tool_pool/views.py` | 四项注册表、生成指南、A12 section、首屏01、移走全 authoring、交接摘要、准确查询 |
| `policies/ours/tool_pool/agent.py` | 指南加入原只读发布、冲突检查、SHA/grants；恢复用发行版；新增 helper 才补 runtime 清单 |
| `policies/ours/tool_pool/packet_reader.py` | 明确 Markdown file_ref 解码；保留 JSON、权限、SHA、分页、投影语义 |
| `robolab/benchmark/stage_tools.py` | prepare/self_test 外层短 workflow_hint；实际冻结判断；缓存路径一致 |
| `policies/ours/tool_pool/delivery.py` | 0–3 及短 note 共享校验；保留单问题、非空与候选规则 |
| `policies/ours/tool_pool/search.py` | Analysis 接收 sealed manifest、检查冻结ID不可删除、返回 states+短summary |
| `policies/ours/tool_pool/controller.py` | 空状态提前返回；发布 summary；A4/A5接线；非空失败继续报错 |
| `policies/ours/tool_pool/services.py` | 下一 A12首屏 previous_analysis 来源绑定 |
| `policies/ours/tool_pool/trusted_checks.py` | 全 manifest 校验一致、0状态准确；保留实际问题收据，不新增空 critic 检查 |
| `policies/ours/tool_pool/prompts/program_compose.md` | 接收短集成判断；只补通用消费/失败/fallback/状态/effect scope 指导 |
| `scripts/ours/tests/` 相关现有测试 | 按下节补行为回归，不写仅匹配固定句子的表面测试 |
| 当前唯一规范文档 | 更新入口/分步指南、0问题、冻结与交接；移除冲突表述，不新增另一份并行规范 |

`preparation.py` 的科学生成与冻结逻辑本次保持原样：在返回展示层按实际冻结事实提供导航，避免为了新提示全面改缓存工件。`self_test.py` 的非空问题检查保持原样，文档不得再暗示0问题调用它；若测试发现注入入口与共享manifest定义不一致，修正共享接线，不复制第二套校验。

## 12. 实施顺序与验收

按依赖执行，不能先改提示词允许0却留下Host拒绝：

1. 修改 manifest/零问题 acceptance/冻结ID完整性/controller 分支与短交接，完成对应 CPU 回归。
2. 建立四指南注册表和 authoring 投影，接入只读发行、Reader Markdown、首屏迁移与版本校验。
3. 加入基于实际状态的工具短导航，同步入口和四指南正文。
4. 对照 Codex、DeepSeek/Qwen、CLI 的真实工具入口跑装配及查询回归。
5. 运行受影响的原协议测试；通过后再开展相同实验配置下的模型与真实执行验证。

### 必须覆盖的验收行为

| 范围 | 具体判据 | 可扩展的现有测试 |
|---|---|---|
| 初始装配 | 概览＋01出现一次；02–04和全authoring未提前注入；实际内容可直达 | `test_stage_overview.py`、`test_interface_review.py` |
| 权限与版本 | A12可读；其他角色未获指南；SHA错、路径越权、丢失模板明确失败 | `test_reader_tool_feedback.py`、`test_interface_review.py` |
| 查询一致 | native/CLI正文一致；guide+tools/source/cases/materials合批有效；分页不丢内容 | `test_codex_optimization.py`、`test_reader_tool_feedback.py` |
| 规范唯一 | 四指南格式附录与权威validator/reference一致，无手抄枚举漂移 | `test_public_authoring.py` |
| 准备状态 | 成功、重复、无兼容输入、中断恢复；导航与真实冻结一致 | `test_interface_review.py` |
| 自测状态 | 失败、缓存通过、修改后过期准确；单问题通过不宣称全阶段完成 | `test_public_authoring.py` |
| 0问题路线 | 合法空manifest+note通过；缺note失败；不建0worker；A4执行/A5/下轮A12继续 | `test_problem_evolution.py`、`test_final_flow.py` |
| 非空科学边界 | 缺prepare拒绝；删已冻结问题拒绝；A3全失败仍失败；原refs/gates/fixtures约束保留 | `test_problem_evolution.py` 与现有critic/reference测试 |
| 交接与恢复 | summary来自sealed manifest且可重复恢复；note不冒充Host事实、不进rebuffer | `test_execution_packages.py`、`test_stage_sessions.py` |
| 私有边界 | 用可识别的测试哨兵标记私有成功阈值，确认没有新增发布路径泄漏；合法公开参数正常可见 | 现有公开/私有边界与装配测试 |

CPU 测试只能证明接线和既定协议。模型实验还要检查：是否在正确环节读到需要的指导；是否重复跨问题读同一指南；问题是否对应真实缺口；critic是否有独立区分能力；A4是否实际消费工具。不能用“测试数全过”代替这些判断。

记录已有日志中可直接得到的首屏字节/token、指南返回体积、读取次数、A12总请求/token、格式错误重试和各类路线结果。不新增监控平台或硬响应预算。非空路线后续首次需要02/03/04三次指导读取，可和材料查询合批；这是设计上的读取次数，不是模型总调用硬上界，也不保证 token 必然下降。目标是保持目前可接受的消耗，把判断质量提高。

真实执行比较保持原任务标准、seed划分、候选数、模型配置、外/内轮规则，避免同时降低任务判定标准而无法判断优化来源。不保证这次提示组织单独产生成功率质变；其价值在于使正确工作顺序和评价要求在关键时点可见，最终效果仍以真实运行验证。

## 13. 实施中明确不增加的机制

- 不增加 A12 子Agent、独立会话、子阶段预算、科学审批或额外模型评审。
- 不增加读文件打卡、current_step 状态机、自动重试调度、计划报告、长交接报告。
- 不强制造工具配额，不把非空失败静默改成0问题。
- 不增加新 Reader 工具、六套专题工具或复杂查询表达式。
- 不改任务私有成功标准、不暴露阈值、不改 Fix/演化历史最优/validation/held-out 选择规则。
- 不把阶段指导写进执行记录包，不删除候选工具相关记录。
- 不改当前科学冻结、case采样、A3候选数、READY及正式评分协议。

下面附录是具体英文提示正文。实施时直接按本稿落入对应模板，再由代码追加共享规范及准确查询。不要只把本方案概括成一句“请分步骤思考”。

## 附录 A：入口与四份指南正文


### 入口：`prompts/target_critic.md`

```text
# A12 — Diagnose capability needs and define trustworthy offline evaluations

You are responsible for one outer-round analysis in this conversation. Determine
whether the current task program needs integration changes, improved existing
tools, or new reusable capabilities. Submit zero to three justified problems.
For each selected problem, prepare the real fixed cases and complete its frozen
evaluation contract. Do not implement candidate tools, task programs, or Pool edits.

## Your complete route
1. a12_guide_diagnose: identify the failure and choose program-only, tool revision,
   or new capability. This guide is provided below.
2. a12_guide_design: define the consumer, public I/O, necessary conditions,
   comparative metrics, and the evidence required to evaluate them.
3. a12_guide_prepare: implement the extraction and formally prepare the real cases.
4. a12_guide_critic: implement the evaluation and independent fixtures against
   the prepared contract, run native checks, fix actual defects, and submit.

Use the direct guide entries provided with this stage. Read a guide when you
first enter that activity, together with the relevant evidence or authoring
reference when possible. Reuse it for other problems in this conversation;
reload only when it is unavailable or a concrete rule needs clarification.
These activities do not create new sessions or additional required reports.

If no new capability problem is justified, submit problems=[] with a short
integration_note and follow a12_guide_diagnose's direct-submit path. Host validates
the empty manifest and the short note; no scientific self-test is applicable. Do not create
dummy cases or critics. Reassess this decision in each outer round.

## Final deliverables
outputs/submission/problems.json, with consecutive p01..p03 when nonempty.
For every selected problems/pXX/: target.json, prepare_inputs.py, critic.json,
critic.py, and critic_fixtures.jsonl. Use existing optional notes only when useful.

## Boundaries that always apply
Reason from the natural-language task, public observations, exact authorized
interfaces, and permitted feedback. Do not request private benchmark success thresholds or hidden scorer
state, or use private task-scoring implementation as authoring input.
The record package contains evidence; this stage's guides contain instructions.
The first successful preparation freezes problem/use_plan, public I/O, preparer,
and real cases. Never alter them to hide a later evaluation defect.
Private references remain in the authorized evaluator path, never in candidate
inputs. Missing evidence is not evidence of a successful candidate.
Local READY establishes the declared capability only, not complete task success.
Deliver concise decisions and executable artifacts, not private reasoning text,
reading receipts, or a separate plan. Submit after the checks applicable to your
chosen path; program-only submissions receive Host manifest validation.
```

### 01：`prompts/a12_guides/01_diagnose_route.md`

```text
# a12_guide_diagnose

Goal: choose the smallest useful change at the actual failure boundary.

1. Identify the earliest unmet condition in the complete task execution using
   the current program, execution facts, and public observations. Separate task
   failure, API execution failure, unavailable evidence, and tool rejection.
2. Check the exact current consumer and tool version before asserting that a
   field, behavior, or capability is absent. Batch-read only the relevant code,
   contract, and record fragments; do not repeat a broad repository survey.
3. Ask whether existing outputs already support the required decision. If the
   error is in invocation, branching, state refresh, stopping, or fallback,
   route it to program integration. If the capability exists but its output
   quality or coverage is inadequate, revise that tool. Create a new capability
   only when an actual consumer needs something existing tools cannot provide.
4. A4 being able to reimplement an algorithm does not prove the tool pool is
   sufficient. A substantial reusable estimator/planner belongs in the tool
   decision; a small control-flow repair does not need a new tool.
5. Select zero to three problems by expected relevance to the measured failure.
   Reuse a correct deterministic capability. Do not fill a quota or use READY
   as proof of physical task sufficiency.

For each selected problem, retain the observed failure, exact consumer, missing
capability, and expected decision change in the existing problem/use_plan fields.
For zero problems, record the known evidence, a supported integration change
if any, why no tool problem is currently justified, and unresolved uncertainty
in integration_note. Do not claim capability sufficiency without evidence.
Then submit directly for Host manifest validation. Do not invoke a per-problem
scientific self-test without a problem, create dummy artifacts, or load the
remaining capability-design guides. Do not erase an already-prepared problem
to bypass a later critic defect; frozen-problem consistency still applies.

If the previous round chose integration-only but the same failure remains,
recheck whether the change was correctly applied and whether capability
sufficiency was supported. This is a reassessment, not an automatic tool quota.
Next: a12_guide_design for each selected problem.
```

### 02：`prompts/a12_guides/02_contract_evaluation.md`

```text
# a12_guide_design

Goal: align the capability, its actual consumer, and an evidence-supported
evaluation before formally freezing inputs.

1. State the functional outcome and which consumer decision will change. Define
   public inputs available both in replay and real use, output semantics,
   units/frames, normal/rejection behavior, and evidence-unavailable behavior.
2. Distinguish exact computation from quality optimization. Exact computation
   may have a specified function. For quality optimization, fix shared semantics
   and necessary constraints while leaving meaningful method choices to A3.
   Do not convert an unsupported strategy preference into the only valid answer.
3. Separate necessary usability conditions from comparative quality metrics.
   A candidate passing the former must be interpretable by the declared consumer;
   the latter must explain why one legal output is more useful than another.
   Reconcile static consumer guards with the declared contract. A runtime guard
   based on new observations remains legitimate and is a different condition.
4. For every proposed metric, identify the required public input or authorized
   evaluator reference and why it supports the claimed functionality. Inspect
   a small relevant sample now to confirm availability. Do not bulk-prepare
   unrelated material or freeze an evaluation that the records cannot support.
5. A recorded output is not automatically the unique correct answer. Historical
   success/failure belongs to the action actually executed; it does not label
   unexecuted candidate actions. Use only evidence that evaluates the candidate
   output being scored, and state the capability's unverified physical limits.
6. Plan discriminating fixtures: useful versus poorer legal outputs, necessary
   condition failures, missing evidence, and valid rejection. The ordering must
   follow independent functional evidence, not resemblance to one preferred
   implementation. Keep synthetic fixtures separate from real formal cases.

Put these decisions in existing target/use_plan and critic drafts. No separate
design report is required. If a metric is unsupported, revise the unfrozen
design, narrow the honest capability, or choose a different justified problem;
do not manufacture evidence or rename a weak proxy as physical success.
Next: a12_guide_prepare once the input and evaluation design are mutually feasible.
```

### 03：`prompts/a12_guides/03_prepare_cases.md`

```text
# a12_guide_prepare

Goal: prepare the real cases from the authorized source set without changing
the scientific question to fit convenient data.

1. Complete problems.json, target.json, and prepare_inputs.py consistently.
   The preparer receives one already-decoded real public context and returns
   the declared input-schema dictionary directly. Do not create an inputs/context
   wrapper, candidate algorithm, private-reference leak, or fabricated capture.
2. Use the complete originally authorized preparation sources. The sampled
   execution-record package is for diagnosis, not a replacement formal case set.
   InputUnavailable means required evidence is genuinely absent or unusable;
   it must not discard difficult but valid cases.
3. Before invoking preparation, check that the declared inputs can support the
   planned output semantics and evaluation evidence. This is the last editable
   contract check, not a new approval or report.
4. Call native prepare_cases for the completed problem. Inspect coverage,
   exclusions, and the actual frozen status. An ok flag alone does not establish
   a freeze. Only after a verified freeze, read a relevant frozen case preview
   through its issued query. Coverage is neither a quality score nor READY.
5. After the first successful preparation, keep the problem/use_plan, public I/O,
   preparer, and case identity unchanged. Use the frozen case loader/codec;
   do not reconstruct private storage references or silently invent defaults.

If preparation fails before freezing, inspect the actual extraction/contract
defect or missing evidence. Repair a supported defect and retry, or revisit
diagnosis/design while still unfrozen. Do not query nonexistent frozen cases.
If a frozen design later proves
scientifically unsupported, report the limitation through the existing failure
path instead of silently changing inputs or filtering cases.
Next: a12_guide_critic only after this problem has a verified freeze. Reuse this guide for later
problems; do not reread it merely because the problem ID changes.
```

### 04：`prompts/a12_guides/04_critic_verify.md`

```text
# a12_guide_critic

Goal: implement the planned capability evaluation against the prepared fixed
cases, with independent checks that expose weak or unusable outputs.

1. Load the prepared contract and cases through the existing readers. Implement
   classify_case, evaluate, and check_effect with the declared references,
   parameters, metrics, and output handling. Do not alter frozen public inputs.
2. Enforce every necessary gate explicitly. A diagnostic metric that is only
   returned does not reject a candidate. Keep usability and comparative quality
   distinct; passing necessary gates alone is not sufficient evidence of quality.
3. Ensure legal high-scoring outputs meet the declared consumer's static
   acceptance conditions. Do not remove a justified consumer check merely to
   make a preferred method pass. Unknown evidence cannot be promoted to pass.
4. Use the existing fixture mechanisms for independent same-case better/worse
   outputs, boundaries, rejection, missing evidence, and applicable effect events.
   Specify expected answers, independent sources, parameters, reached flags,
   and reference availability explicitly. Helpers format fixtures; they do not
   choose scientific answers or prove causal benefit.
5. For execution-effect checks, identify the actual associated public action
   and required observation/checkpoint. An absent action or missing evidence is
   not a successful effect. Exact mathematical correctness proves that function
   only, not grasp retention, target identity, or overall task completion.
6. Check that the evaluation can distinguish genuinely different legal outputs
   when the objective is quality optimization. If all outputs tie because the
   target specifies a unique formula, do not claim the tie demonstrates improved
   task capability. Keep the original scoring/READY rules and their scope clear.

Complete critic.json, critic.py, and critic_fixtures.jsonl. Use only the relevant
authoring reference; do not rediscover Host implementation or add a new report.
For each complete final problem, run the existing native self_test. Repair the
specific reported format, fixture, binding, source, or mathematical defect, then
recheck changed final bytes. Do not alter frozen inputs to hide another defect.
Continue another selected problem with the already-read guides when needed.
Once every listed problem is complete and its final checks pass, submit and stop.
Do not add variants, new reports, or unrelated exploration to fill available time.
```

## 附录 B：实施后 Codex 必须回报什么

完成代码后，只需回报：修改的模块、实际跑过的检查及结果、仍未验证的部分、实际发行首屏和四指南的样例、0问题与非空问题各一次端到端控制流程证据。提供真实数据，不用“已优化推理链”代替验收。

如果没有开展模型实验，要明确“工程回归通过，模型决策质量与真实成功率尚未验证”；不把旧版本测试结果或旧实验成绩当作本次结果。不得自行上传分支、修改评测阈值或启动额外大规模实验，除非项目用户另外授权。

核验源码入口：

- [A12 当前提示](https://github.com/yutonglilili/benchmark_new/blob/494fe6470894d14861e09ae1ccdae9ad618034d5/My_Project/policies/ours/tool_pool/prompts/target_critic.md)
- [阶段发行与恢复](https://github.com/yutonglilili/benchmark_new/blob/494fe6470894d14861e09ae1ccdae9ad618034d5/My_Project/policies/ours/tool_pool/agent.py)
- [首屏与 Reader section 装配](https://github.com/yutonglilili/benchmark_new/blob/494fe6470894d14861e09ae1ccdae9ad618034d5/My_Project/policies/ours/tool_pool/views.py)
- [问题验收与内循环](https://github.com/yutonglilili/benchmark_new/blob/494fe6470894d14861e09ae1ccdae9ad618034d5/My_Project/policies/ours/tool_pool/search.py)
- [prepare 与冻结](https://github.com/yutonglilili/benchmark_new/blob/494fe6470894d14861e09ae1ccdae9ad618034d5/My_Project/policies/ours/tool_pool/preparation.py)
- [阶段工具接口](https://github.com/yutonglilili/benchmark_new/blob/494fe6470894d14861e09ae1ccdae9ad618034d5/My_Project/robolab/benchmark/stage_tools.py)
