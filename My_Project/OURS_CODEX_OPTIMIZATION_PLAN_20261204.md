# Ours 通用架构优化与单阶段 Agent 降耗：Codex 修改任务书

日期：2026-12-04（北京时间）  
审计基线：`yutonglilili/benchmark_new@7b47db7c9196740e370f7931bd1e3abc09b83ed1`  
适用范围：`My_Project` 中 Ours 的材料装配、阶段提示词、自测、critic、正式评分和效果摘要。  
文档性质：一次性实施任务书；下列内容是待实施要求，不是已经完成的修改或验收结论。

## 0. 给执行 Codex 的任务

请基于当前实际仓库实现本任务书，完成相关代码、运行提示词、必要回归测试及唯一规范文档的同步更新。先核对工作区、AGENTS.md、实际 HEAD 和当前实现；若 HEAD 已前进，应将本方案落实到最新对应函数，不能回退用户修改，也不能照抄过期行号。函数名和路径是审计基线上的定位线索；下文标注为“新增”的接口目前尚不存在。

目标有两个：

1. 减少单个 Agent 阶段为找材料、摸索接口、重建数据摘要、重复自测和修错误测试而产生的模型往返。优化每次交互完成的工作，不以模型调用次数上限控制节奏。
2. 建立通用的评价契约和失败处理：合规交付通过统一执行链运行；不合规交付得到具体诊断；缺证据、工具错误、critic 错误和基础设施错误不再混成质量分数。

critic 改造必须面向任意任务和合法工具输出。task12 日志只用于证明漏洞、构造脱离任务的回归用例。禁止在框架中写 task ID、物体名称、固定关节索引、开门阈值、平面算法等专用分支；不要编辑历史报告内的生成 critic/tool 来冒充架构修复。

“通用稳定”不等于保证任意生成的算法、科学判断都正确，也不等于保证任务成功。系统应保证接口、状态、证据、执行、评分和恢复的一致性，并用有效性检查拦截可检测的问题。独立 fixture 通过不能被宣传为任意 critic 的数学正确性证明。

本任务书由用户明确要求单独交付。实施时将现行方法、接口、修改和验收合并到 `My_Project/OURS_IMPLEMENTATION_PLAN_new.md`，不要把本文件再复制为仓库第二份长期规范。

## 1. 已确认且不得擅自改变的边界

| 项目 | 本次要求 |
|---|---|
| 阶段 | 保持 A12、A3、A4、A5；不新增 Agent 阶段 |
| A5 | 每个外轮真实开发执行后运行，保持 Agent 自主维护池 |
| A3 自测 | 每候选固定 5 个真实 frozen case，只检查可执行性和硬性接口要求 |
| 正式效果评测 | A3 提交后由 Host 对完整 frozen case 集运行，不缩成 5 个 |
| A3 候选 | 保持每内轮恰好 3 个不同新候选，冠军及正式评价缓存保持 |
| A4 候选 | 保持当前合法数量范围和完整程序交付；不强行凑满，不新增强制消融 |
| 模型 | 保持当前选定模型、提供方、上下文和压缩阈值；不以提高 thinking 或缩短上下文作为本次改法 |
| 预算 | 保持现有阶段原始预算、工具时限和取消规则；测试、修复均消耗原阶段预算 |
| 响应次数 | 不新增 request budget、最多 N 次模型调用或按调用次数强退 |
| 会话 | 每阶段独立；不恢复跨外轮完整历史共享；阶段内压缩后的状态只属于本阶段 |
| 阶段结束 | 不恢复交付验收失败后的自动 Agent 修订重试；连接恢复沿现有规则 |
| 方法与数据 | 不改变正式开发/validation/held-out 划分、任务判定、程序 winner 规则、经验抽样或方向授权 |
| 工具池 | locked API、immutable versions、冻结依赖与原子发布保持；不新增按 pass 数或成功率自动入池门槛 |
| 实施方式 | 优先修改现有模块、共享同一校验实现；不新建经验平台、评价服务、调度器、第二套状态机 |

当前代码默认内轮上限为 3，验收配置允许 1–3；本次不借机重做内外轮数量策略。历史关于其他轮数方案的讨论不能覆盖当前配置与本任务范围。

`自测→修复→再自测` 必须发生在仍活跃的同一原阶段会话中。模型结束、submission 封存后，Host 验收失败只走原有失败处理，不能从 `accept()`、`propose()` 或池事务后再次 dispatch repair prompt。不得通过更名为“恢复”来增加业务推理回合。

## 2. 审计证据与对应的通用缺口

基线数据位于 `My_Project/ours_task12_v5_run_report_20261204/`，新增记录在 `codex_tool_forensics/`。事实仅用于定位，不能把它们变成固定调参目标。

| 已观察事实 | 应解决的通用问题 |
|---|---|
| 9 个逻辑阶段共 744 次模型响应、39.826M Token；累计输入占 98.32% | 减少低信息增量的往返；不能只压缩输出文字 |
| overview→stage_context→details→case→payload；Agent 多次先探 type/keys 再读值 | 缺少直接支持阶段决策的材料视图和稳定数据访问接口 |
| A12 为一个 case 的返回类型/解包连续试错 | 同类 reader 返回约定不统一、示例不能直接执行 |
| 6 次 A3 自测都是 3 候选×48 case，共 864 次 case 评价，之后还正式评分 | 硬约束自测与效果评测混用，提示词明确诱导全量评测 |
| A4 自建 stub 的假设错误，测试异常被管道退出码掩盖 | 提示词要求与标准检查器能力不一致；检查结果缺少权威状态 |
| 同源码快照重复 self-test；压缩后完整重读材料 | 缺少版本绑定的检查状态和明确交付停止条件 |
| 生成 critic 的数值内部状态不一致，候选复制这一错误仍高分 | 验收只看返回结构，缺少独立 fixture、通用不变量和评价器错误状态 |
| 正确拒绝、可用测量、必要参考缺失混进 score/READY | 适用性、可评性和候选表现没有独立定义 |
| 原始记录有 goal_kind，部分摘要丢弃并统一称 success_rate | 不同证据层级在汇总后被混淆 |

详细数值和命令证据参考：`response_operations.csv`、`tool_calls.csv`、`tool_outputs.jsonl`、`identical_self_test_groups.csv`、`candidates.csv`、`effect_observations.csv`。这些文件保持只读。不能把“首次写代码前的所有响应”“含 traceback 的所有返回”全部认定为无效。

## 3. 修改后的职责与执行顺序

| 阶段 | Agent 工作 | Host 工作 | 阶段结束条件 |
|---|---|---|---|
| A12 | 定义问题、I/O、preparer、critic、独立测试样例；修复有效性检查指出的问题 | 授权材料投影、真实 case 准备、共同可评性冻结、critic 验证与 epoch 冻结 | 完整交付且对应版本的必要检查通过 |
| A3 | 根据冻结目标和已有正式反馈生成 3 候选；仅修硬性自测失败 | 固定 5 case 自测；提交后完整正式效果评测与选优 | 三候选完成并通过当前版本的硬性检查 |
| A4 | 基于 incumbent 与现成工具设计少量完整程序，正确消费工具输出 | 同一套程序契约校验、原 Builder 封存、真实执行与任务选优 | 完整程序包通过标准检查 |
| A5 | 根据准备好的证据表自主维护池 | 确定性证据汇总、身份/依赖/原子事务校验 | pool_update 合法并提交 |

不新增“分析 Agent”“验证 Agent”或模型评审器。新增检查都是现有阶段内可调用的普通 Host/隔离脚本。

## 4. 工作包与数据访问：一次得到足以决策的事实

### 4.1 保留存储分层，统一 Agent 主入口

将 `views.stage_overview()` 升级成内容主工作包生成器，或由它生成唯一的 `inputs/task_packet.json`。若使用新文件名，所有 prompt 同步改为该唯一主入口；旧 overview 可以保留为底层索引，但不再要求先读两三份导航文件。

生成工作包只做确定性投影、统计和已授权内容的引用，不调用模型生成摘要。`Stages.run()` 在签发阶段时生成并冻结，resume 使用原版本，不根据当前仓库热更新。

主工作包必须直接回答：

- 本阶段要交什么，怎样检查，什么情况下可以停止。
- 当前任务、目标、已有程序或工具的确切版本及可用 alias。
- 当前已确认的关键事实、错误分布、缺失证据与不可推断的内容。
- 必需的输入输出结构、API 签名、返回结构和可直接执行的小示例。
- 为下一项决策所需的主要文件/字段，精确到可直接读取的来源。

不要把“不知道有什么数据”的问题留给 Agent 通过 `type→keys→value→aggregate` 四轮解决。也不能把所有原始 trace、全量 point cloud 和完整框架代码串成巨大初始 prompt。

### 4.2 分阶段内容

| 阶段 | 必须内嵌的短内容 | 按需引用的大内容 |
|---|---|---|
| A12 | 任务目标、程序结果表、失败类别统计、代表调用片段、公开输入形态、reference 可用性、物理单位/坐标/关节约定、critic 交付示例 | 完整程序、原始 trace、图像/点云、完整参考目录 |
| A3 | 当前问题目标与硬契约、可评性摘要、相关 critic 接口及必要定义、上一内轮正式反馈、5 个 smoke case ID/形态、候选格式 | 完整必要源码、正式 case 原始数据、代表回归详情 |
| A4 | incumbent 入口与函数定位、候选功能/输入/输出/use_plan/alias、可靠接入示例、程序成绩和少量关键失败事实 | incumbent 全文、工具全文、授权真实 trace |
| A5 | 按工具版本汇总的证据、功能差异、适用边界、active 状态、依赖、合法池操作示例 | 少量代表调用和原始效果详情 |

小型契约与关键 API 示例应直接可读，不再把重要事实仅表示成下一层路径。长源码只放入口/函数定位和引用，不擅自截断成无法理解的半个函数。

### 4.3 统一 reader

新增一个轻量无状态的 reader，或整理现有 `load_case/load_prepared_case` 为同一公开入口。新增文件名可为 `packet_reader.py`，优先复用现有读取、校验及 codec 代码。

要求：

1. Python 返回带名字的对象，字段至少为 `case`、`api`、`diagnostics`；不再让相似接口分别返回 2 元组和 3 元组。
2. CLI 支持一次读取多个本阶段登记 ID/section/field，返回紧凑、带来源的结构化结果。
3. 数组解码沿用 `public_codec.restore_public`，路径解析和 hash 验证沿现有实现。
4. 可直接获取 case 输入形态、缺失字段、参考可用性及小样本；大数组默认返回 shape/dtype/范围等摘要，显式请求才返回完整数据。
5. 不引入新的检索服务；通过现有 Bash 或 Python 调用即可。
6. 只读取本阶段授权材料；不能任意打开 Host 路径、扫描其他任务、扩大 Q 范围或访问 held-out。
7. 必需字段缺失时返回具体诊断，不能用空字典、None 或零值伪造成功读取。
8. 主工作包附上真实运行过的调用示例和返回结构，使用者不必阅读 reader 内部实现。

### 4.4 事实、假设与来源

工作包中的每项事实保留原记录引用、统计范围和版本。保留 unknown、未测试和缺失原因。Agent 的历史判断如果被携带，明确标为判断，不混成 Host 测量事实。

不改 rebuffer 容量、原 trace 抽样、case 准备来源和 case 数量；不丢弃暂未证明无用的原始证据。A3 只包含当前问题已获授权材料，A4/A5 不因工作包合并获得之前未授权的离线数据。

## 5. 单阶段交互协议与结束条件

### 5.1 替换公共 prompt 的探路式指令

将 `prompts/common.md` 与各角色中重复的阅读指令统一，推荐以下英文文本作为行为要求，结合现有权限与角色约束使用：

```text
Read the stage packet first. It contains the current objective, contracts,
known evidence, exact interfaces, deliverables, and required checks.

Before requesting additional material, identify the concrete missing facts
needed for the next implementation decision. Collect independent facts in
one batch and return compact structured results. Use the collected facts
to complete that decision and its implementation before collecting more.

Use the supplied readers, integration examples, and contract checks.
Inspect framework internals only to resolve a concrete interface failure
or contradiction that the supplied interfaces do not explain.

Reopen unchanged evidence or rerun unchanged checks only when a new failure,
contradiction, or source change requires it. Keep observations separate
from hypotheses. When the deliverables are complete and their current
versions pass the required checks, submit and stop.
```

不要求输出完整思维过程、不规定每次必须思考多少 token、不要求填“已读回执”或额外阅读计划。批量动作应有共同决策目的，不能把互有依赖的修改/检查盲目并行。

### 5.2 压缩后的阶段状态

不改上下文窗口和压缩阈值。优先复用现有 pending context/交付状态机制，保留：已确认事实及引用、已选方案、未决问题、交付版本、检查结果、下一项具体动作。

Host 能准确生成的文件清单、源码 hash、检查通过状态由 Host 生成；算法判断可由 Agent 留一份简短当前阶段备注。不得再用一次 LLM 调用专门生成摘要，不新建跨阶段记忆服务，不把完整历史重新塞回上下文。备注不作为强制交付新文件，不承担安全或正式验收责任。

### 5.3 标准错误反馈

检查结果必须直接说明：哪个文件/候选、哪个 case、哪个步骤失败、错误类别、必要错误片段、详情位置以及当前检查的源版本。成功结果直接给 `passed`、覆盖数量和版本。

过程结束与检查通过分开：`state=complete` 只说明检查流程收束，不能单独表示全部通过。`timeout/cancelled/incomplete` 均不得变成 pass。

检查器直接获取子进程 returncode/stdout/stderr 和结构化结果，不以 `... | tail` 最后一个进程的返回码作为判断。输出详情写文件，工具返回紧凑摘要；必要错误不能被截断丢失。

## 6. A3：固定 5 case 的硬性自测

### 6.1 固定选择

在 Host 的 frozen problem 状态中生成 `smoke_case_ids`，并在 A3 packet 发布。选择规则为确定性、与候选输出无关：先覆盖已有不同输入结构、公开操作和缺失形态，再按稳定 case 顺序补足，必要时兼顾 seed 多样性。不能根据候选分数选容易通过的 case。

- 有至少 5 个合法 case 时必须选 5 个不同 case。
- 少于 5 个时测全部真实 case，返回实际数量与 `insufficient_case_count` 提示；不复制凑数，不伪造新 case。
- 所有候选、当前问题各内轮使用同一已冻结集合，不随代码修改重抽。
- 这只是 smoke 集合，不改变正式 case 集、正式参考或经验抽样。

### 6.2 检查内容

三候选在一次 `self_test` 调用中完成；每候选最多执行这 5 个 case。检查：

1. 交付目录、入口 `run(inputs)`、模块和依赖声明合法。
2. 在既有隔离 worker、真实 codec、原资源限制下加载并运行。
3. 无未捕获异常、无超时，输出可按正式 codec 编码。
4. 输出满足当前 frozen contract 的可机器检查部分：字段/类型/形状/允许缺失形式，以及合同要求的数值有限性。
5. 合法拒绝或 None 是否允许由该工具合同决定，不能为所有工具统一规定 accepted 字段或非空输出。

输出约定使用一份共享的标准 schema 校验实现，明确正常和拒绝分支。`value_schema` 只是抽样、截深的展示摘要，**不能作为契约验证器**。验证器检查完整输出，不截取前几项；固定以正式 codec 的规范表示校验，并保留 ndarray 的 dtype/shape、tuple、None 等类型语义，smoke 和正式路径采用同一规范化函数，不各自转换。

若现有描述不足，在 A12 target/contract 中补充必要 `output_schema`。优先使用已有 schema 能力，缺少时采用一份标准验证器。不要引入面向任务的表达式语言、任意动态字段公式或多套手写验证器。合同必须显式沿 `preparation.draft → accept_prepared → freeze_state/load_state → new_tool(implementation.contract) → pool artifact → formal evaluator` 传播，不能只在 target 或 prompt 中出现。对于 plan 中要求拒绝的 smoke case，使用同一已声明拒绝分支校验，这是硬性行为合同，不是质量评分。

**A3 smoke 不调用质量 evaluate/check_effect，不计算质量分数、READY 或排名。** 输出格式是否满足合同由共享 validator 判断。critic 的运行与数学有效性由 A12 检查负责，效果由正式评分负责。不要以“兼容性检查”为名重新加入整套效果计算。

### 6.3 失败、修改与缓存

- 候选代码失败：当前仍活跃的 A3 可以修复，并对修改后的候选重跑同样 5 case。
- 未变候选的匹配版本结果可复用；不要因为只改了一个候选就重新执行另外两个。
- 修改后的候选仍跑完整 5 个，不只跑上次失败 case，避免漏掉回归。
- 固定输入损坏、依赖包错误、测试框架错误单独报告；A3 无权修改 frozen critic、目标和历史数据来“修复”。
- 低质量、READY=false 不属于 smoke 失败；摘要中不出现这些效果字段。
- A3 已结束后，没有新增修复 turn。缺合格交付沿原失败路径处理。

### 6.4 接口与提示词

修改 `StageTools` 的 A3 默认行为：直接读取 Host 固定集合。删除 `cases=["all"]` 默认及 Agent 入口的任意全量选择。CLI 也不能保留一个被 prompt 或帮助文本轻易引导使用的 A3 效果评测模式；明确拒绝旧的 `--cases all`，不要静默解释为 5 个。

Host 正式 `ProblemSearch.score_all()` 保持内部全量入口；Agent 的 smoke 与正式 scorer 分离命名和权限。A3 仍可读允许的目标、critic 和正式历史反馈，不靠掩盖接口来改变研究方法。

替换 `inner_propose.md` 的自测段：

```text
Implement exactly three distinct candidates using the frozen objective,
contracts, and available feedback from previous formal evaluations.

Run the mandatory contract smoke test on the five host-selected cases.
It checks executable validity and hard output requirements only.
Do not recreate an evaluator, sweep the full case set, rank candidates,
or tune against self-test scores within this stage.

Fix reported candidate contract/runtime failures and rerun changed
candidates on the same five cases. Do not modify frozen targets, critics,
or cases. When all candidates pass and their code is unchanged, submit
and stop. The host performs the full formal quality evaluation afterward.
```

## 7. 通用 critic 契约：把可评性与候选质量分开

### 7.1 不再让一个数值承担所有含义

保留已有 `evaluate(output, case, api)`、`check_effect(event, api)` 的职责。新增或整理一个纯输入适用性入口，建议命名 `classify_case(case, api)`。该函数只接收冻结输入和参考可用性，不接收候选源码、输出、候选 ID 或排名。

Host 在 A12 验证、epoch 冻结之前对完整 fixed case 集执行一次适用性判定，得到共同的 case plan。可以扫描全量元数据和必要输入，但由脚本批量完成并返回摘要，不让 A12 逐个打开 case 分析检查输出。

建议共同 plan 的最小语义：

| mode | 意义 | 候选应该做什么 | 正式记录 |
|---|---|---|---|
| `quality` | 输入适用，评价所需依据具备 | 给出合同内输出 | 质量分数和质量 READY |
| `expected_rejection` | 工具可见的输入本身不足或明确超出声明范围，合同要求拒绝 | 按已声明结构拒绝 | 拒绝行为是否正确，质量分数 N/A |
| `unscorable` | 工具可见输入可能正常，但评价所需私有参考等证据不足 | 正常遵守工具合同，不能要求它猜测私有参考是否存在 | 不可评价原因与覆盖率，质量分数 N/A |

负样本不必是 `expected_rejection`。例如一个分类工具对正常输入输出 false，仍然是可评价的 `quality` case；只有合同定义的无法提供有效结果才属于拒绝分支。

**输入不足和私有参考缺失必须区分。私有参考缺失不能要求部署工具拒绝，因为它根本看不到这些参考。**

### 7.2 共同 plan 的控制权

- case plan 在任何本轮候选生成之前冻结，并进入 epoch 身份；所有候选使用同一份。
- A12 声明所有影响 score/READY 的 required references；optional reference 只用于诊断，不得在缺失时悄悄改变分母、权重或判据。
- Host 负责校验 reference 的声明和真实可用性。引用不存在、单位/帧要求矛盾等可静态证明的问题是交付错误；真实未观测到的数据是不可用。
- 不让 `evaluate()` 根据当前候选的坏输出把 quality case 改成 unscorable。
- 候选输出违反合同或运行失败不得被剔除；不能通过返回 unknown、None 或拒绝获得更有利分母。
- `classify_case()` 是可检查的、冻结的评价部分，不是万能可信 oracle。它必须给具体理由和输入依据，并参加 A12 fixtures/确定性检查。禁止读取当前候选、跨 case 扫描、Host 任意路径或活跃仿真状态。
- 无任何可评质量 case 的问题明确为 `insufficient_evaluation_evidence`，不生成满分 Top1 或在空列表上 all=True。若任务本身是拒绝/有效性分类，应把具有可信标签的分类样例建模为 quality，不能靠纯 N/A 建立排名。

### 7.3 正式结果状态

统一评价状态由 Host 规范化，不能让生成代码自行宣布“我是基础设施错误”来免罚。worker 外层已有的执行/传输 `status=ok/import_error/...` 保持独立；新评价状态放在 `assessment.status` 或正式结果行的 `evaluation_status`，不得覆盖外层状态。下例是正式结果行：

```json
{
  "case_id": "host-assigned",
  "candidate_version": "immutable-version",
  "mode": "quality",
  "evaluation_status": "scored",
  "score": 0.75,
  "ready": false,
  "rejection_ok": null,
  "measurements": {},
  "error_domain": null,
  "reason_code": null
}
```

字段语义：

- quality 成功评价：`evaluation_status=scored`，score 为有限非负数且不是 bool，ready 为严格 bool。
- 拒绝行为检查：`evaluation_status=checked`，score/ready=null，`rejection_ok` 为 bool。正确拒绝不填质量满分；未遵守明确的拒绝合同则候选不具备入选资格，记录 `rejection_contract_violation`，不能用高质量均分掩盖。
- 共同 plan 中不可评价：`evaluation_status=unscorable`，score/ready=null，明确 reason。
- 候选运行或硬合同错误：`evaluation_status=error,error_domain=candidate`，记录错误；该候选 `eligible=false`，整体 aggregate/score_q=null。保留已测逐 case 质量作为诊断，不用剩余成功 case 算一个可排名均值；ranked/final/A5 不得误用诊断均值。
- critic 对符合输出合同的输入抛错/返回不合法值：`error_domain=critic`；该次比较无效，不能填 0 后继续宣布 winner。
- 正式基础设施/完整性错误：保留现有异常语义，不吞掉或降级为候选失败。

具体 JSON 字段可以与现有 `assessment/score_result` 合并，但只能有一套规范化实现，CLI、自测、正式 scorer 和恢复不能各有默认补值规则。quality 评价严格拒绝 NaN/Inf、bool 分数、缺少 READY、错类型 measurements；checked/unscorable/error 则按上述明确的 null 语义校验，不能把合法 null 误判为坏数值。不要用 `get('score',0)` 同时处理所有缺失。

quality case 上工具若返回合同允许的 unknown/拒绝值，仍按冻结质量规则评价为低质量或不达标，不得把该 case 移出分母；它不自动等于运行错误。只有违反硬合同或运行失败才直接取消入选资格。

### 7.4 聚合与 READY

保持现有 seed-balanced Fraction 运算及百万分之一量化，不跨问题/epoch 比较分数。

1. 合格候选的质量均值只使用 Host 冻结的 quality case 集；各候选分母一致。质量 case 上候选失败不能排除或缩小分母后再排名。
2. 另列 `quality_case_count`、`rejection_case_count`、`unscorable_case_count`、对应 seed 覆盖、拒绝正确率和可用输出率，保留总 case 数。
3. 候选在正式执行中出现硬合同/运行错误，或未遵守 expected_rejection 的明确行为合同时，不作为合规候选 Top1，整体 aggregate/score_q=null；保留逐 case 失败与已测分数供原有下一内轮诊断。这里明确采用“硬错误取消入选资格”，不同时实现“错误补0仍可竞争”的另一套策略。不能只因“至少一个 score”就视为有效候选。
4. 共同 plan 中 unknown 不因候选表现而消失，也不计作成功。全无质量证据时由 A12 拒收该问题，不产生该 epoch Top1，不据此否定已有正式工具。正式阶段仍应对 unscorable case 执行工具并检查输出硬合同，只跳过缺乏依据的质量评价；不能把“不可评分”变成“没执行却声称全量检查”。
5. READY 的条件为：至少一个 quality case，全部 quality case 达到冻结质量要求，所有 expected_rejection 行为正确，没有候选/评价器错误，且没有阻断完整评价的 unscorable case。正确拒绝只满足相应行为合同，不被描述为成功产生测量；若目标要求所有输入必须产生有效结果，A12 不得用拒绝分支绕开该目标。
6. 同时报告 `evaluable_cases_ready`、`all_fixed_cases_verified` 和覆盖数据。可评部分全达标不等于整体 READY；有 unscorable 时，后者及整体 ready 必为 false。
7. 若可改进的质量与拒绝行为全部达标，只剩冻结数据的缺证据阻塞，停止无意义的后续内轮，记录 `stop_reason=INSUFFICIENT_EVIDENCE, ready=false`。有可评质量且候选合规时，可以保留带完整覆盖说明的离线 Top1 供现有 A4 真实试用，不能称其已被完整验证。零 quality 仍是不可建立排名的问题，不进入此分支。
8. 有 unknown 但可评部分仍未达标时，原内轮可继续优化可评部分，直到原上限；不得让 A3 去“修复”它不可访问的缺失证据。READY 与这一终止原因同步到原退出回执、恢复、报告及规范；只是现有搜索循环的明确退出条件，不新增 Agent 或回退流程。
9. READY 不直接等于任务成功或物理效果。A5 读取覆盖与证据层级后自主判断用途。
10. 真实同分保持同分，沿现有冠军优先及确定性 tie-break；不增加工具使用奖励、任意 confidence 奖励或为了拉开差距的随机项。

如发现固定评价器错误，应标记当前问题/epoch 评价无效并沿现有失败路径处理，保留记录。不得让 A3 修改 critic，不得在看过候选表现后修改同一 epoch 再接着比较，不新增 A3→A12 自动回退。其他任务/问题的继续与停止沿既有控制器规则，不为该错误新增调度系统。

## 8. A12 有效性检查：通用防线，不是任务专用修补

### 8.1 交付内容

沿原 `problems.json` 和每问题 `target.json/prepare_inputs.py/critic.json/critic.py`。必要新增内容只包括：

- 可机器检查的输出 schema，以及合法拒绝的表示。
- case 适用性和 required/optional references 的明确声明。
- 有限的 `critic_fixtures.jsonl` 或等价数据文件，描述独立输出样例及应满足的关系。
- 采用通用测量算子时，引用已验证的量纲/坐标/定义，而非复制任务常量。

禁止让每个任务重新发明测试执行器、fixture loader、评分协议或机器人状态格式。Host 提供同一模板和少量可复制范例。

### 8.2 统一检查顺序

在仍活跃的 A12 中通过同一 `self_test`/验证入口运行以下检查；失败返回可修复的具体信息，不额外开 Agent。

| 层 | 检查 | 能保证什么 |
|---|---|---|
| 结构 | 文件、入口、签名、输出 schema、reference 和 effect 声明 | 交付遵守执行协议 |
| 输入/绑定 | 完整 case plan、required refs 可用性、entity/frame/unit/capture/camera 一致性 | 评价使用的证据来源明确 |
| 数值返回 | 有限数、严格类型、结果字段、异常域 | 不将坏返回伪装成分数 |
| 独立 fixture | 正确/错误/边界输出及预期顺序、允许拒绝、缺证据行为 | 评价器至少满足明确的判定关系 |
| 通用不变量 | 已有可信几何/量纲/范围/变换算子自己的性质 | 发现可检测的自相矛盾 |
| 确定性 | 同输入、参考、参数和固定执行语义重复检查 | 不同候选的比较口径一致 |

fixture 的“正确答案”不能全部通过调用待测 critic 的私有估计器生成，否则会同源自证。允许手工给定可验证答案、独立可信测量结果和数学构造；合成 fixture 明确标记为单元测试，不进入真实经验池、正式 case 或物理证据。

对于每种已声明但未被 fixture 覆盖的重要分支，返回 `not_tested`，不能仅因函数存在就记录 pass。effect 仅声明 output_quality 时无需构造假的物理动作；声明 execution_effect 时必须验证缺时点/缺参考不会 pass，并提供有依据的事件接口样例。

正反 fixture 数量由覆盖所需语义决定，不要求 A12 遍历全部 case 输出，也不新增一个反复调参的测试搜索阶段。全量 case plan/reference 覆盖由 Host 一次批量检查，结果紧凑返回。

### 8.3 可扩展的通用测量能力

优先复用 `critic_math.py` 和既有 L2 参考/物理元数据。将公共的向量、姿态、角度/距离、范围、计数、比例等运算维护为一份可信实现和测试，不让各任务复制多份近似版本。

这里不要求构建能够证明任意 Python critic 正确的系统，也不写一个覆盖五 Q 所有算法的巨大指标引擎。A12 仍能组合普通数值算法；使用已支持标准指标时，复用其单位、坐标和不变量检查。自定义指标必须说明可观测量、依赖和解释边界，并交独立 fixture。

机器人事实从真实机器人定义/资产/已验证参考目录提取：名称、索引、单位、坐标、限位及已有校准。不是从 task12 日志硬编码；缺失校准保持 unavailable。不能仅凭字段名推断其物理含义。

### 8.4 冻结顺序与失败边界

保留第一次成功 `prepare_cases` 冻结 problem/target/preparer/cases 的机制。必须在该冻结前完成输出合同、输入约定及可静态检查的物理语义声明；不允许准备成功后为通过测试偷偷修改这些字段。

critic 和 fixtures 在原 A12 内完善；其验证通过后，Host 才接受并冻结 epoch。新的 schema/case plan/required refs/validator 版本必须进入相应身份。当前 `freeze_state.source_files` 只覆盖原四文件，新增 fixtures 必须加入冻结清单、回执与恢复校验，不能成为可以事后修改的测试旁路。

若准备前检查失败，返回当前 A12 修复。若已经冻结的 target/preparer 被证明错误，明确记录 invalid contract，沿当前问题失败路径处理；不解冻历史、不新开修复 Agent、不让 A4 长期加补偿逻辑掩盖问题。

最终 `accept_critic()` 必须调用/核验与 live 检查相同的规则及当前版本，不能另有一套宽松验收。已终结阶段验收失败不触发模型重试。

### 8.5 A12 prompt 补充

```text
Define a reusable objective with observable quantities, exact input/output
contracts, and verified units and frames. Separate insufficient public input
from missing private evaluation references; the deployed tool cannot observe
private reference availability.

Define output quality, correct rejection behavior, and execution effects
separately. Freeze candidate-independent case applicability and the required
references before candidate generation. Missing required evidence is not a
quality failure or success, and candidate errors must not change the case mask.

Validate the critic with independently specified better/worse and boundary
fixtures and supported mathematical invariants. Do not generate its only
positive fixture using its own private estimator. Inspect the host-produced
coverage and validation summary instead of rebuilding a test engine.

An execution-effect claim requires an observable checkpoint and references
available there. A tool's own success label is not independent evidence of
physical success. Fix concrete validation failures within this stage, then
submit the validated files and stop.
```

## 9. A4：共享程序契约检查，取消自造全程序 stub 的默认负担

从 `delivery.py/Builder.build` 提取共享的 `validate_program_submission()`（新增建议名），由标准自测与 Builder 使用。不要在 AST 中推断任意数据流或所有动态调用；原显式 `tool_requirements.json` 仍是依赖声明来源。

检查范围：

- policy、helpers 的语法、合法文件布局、必需文件；
- `run_task(public, tools)` 存在且调用签名满足正式入口；
- helper/module 和冻结依赖可解析；
- tool_requirements 格式、exact aliases、继承版本不可重绑；
- 必要的无副作用结构检查与原封存验证一致。

若进行导入检查，只在现有隔离执行器中，禁止实际机器人动作，不启动替代仿真。不得用 AST 或一个 fake public 宣称所有控制流/运行路径正确。公开 API 名称和返回约定由主工作包直接给出；同一示例必须能在实际接口条件下成立。

一次检查全部候选程序；只有确切错误才修改重查。删除 prompt 中没有定义的“control-flow checks”，明确标准检查的覆盖边界。Agent 可做少量与改动直接相关的局部计算测试，但不要求它搭建完整机器人 mock。

推荐 prompt：

```text
Use the current program, supplied candidate cards, exact aliases, and tested
integration examples. Implement a small set of substantive program variants
as one coherent pass; do not create variants merely to fill all slots.

Run the provided batch program-contract check. Repair concrete failures and
recheck changed bundles. Do not build a substitute simulator or a full-program
mock environment. Passing local checks does not establish physical success.

When a declared execution-effect checker applies, keep the tool call and the
public actions consuming its output in the same narrow effect scope. Do not
close the scope inside a helper that only returns the tool value. A perception
tool or a valid rejection need not cause an action; never add dummy actions.

Submit the complete validated bundles and stop. The host performs real
development execution and task scoring after this stage.
```

## 10. 检查回执与缓存：减少重复，但不能伪造通过

### 10.1 权威来源

`outputs/self_test` 在 Agent 可写区域；其中的 JSON 不是可信验收凭证。不得因为存在 `passed=true` 或文件名匹配就放行。

优先复用 `StageTools` 的 Host 控制入口执行检查，检查器使用冻结的当前源码字节，在现有 stage 根目录的 Agent 不可写位置保存回执，通过工具结果或只读展示返回摘要。`self_test` 按角色扩展到 A4/A5，仍是原阶段工具，不是新 Agent。必须同步 `controller.run_task()` 的 A4/A5 capability 装配，或由 `Stages.run()` 统一生成角色绑定的 capability；当前这两阶段未传对应 host_tools，只扩展工具 schema 不会使其真正可用。

CLI 与原生工具共用校验实现，但 Agent 自行运行 CLI 得到的本地报告只能用于调试；Host 最终验收不信任其可写回执。主 prompt 统一推荐权威入口，避免用户需要了解两套流程。

### 10.2 回执键和失效规则

使用现有 `identity/publish/locked`，不新增签名服务或数据库。key 至少覆盖：

- stage 身份、角色、检查模式及校验器执行版本；
- 候选/程序的全部相关源码字节与 helper；
- 冻结依赖闭包、alias 及必要环境/依赖锁身份；
- preparer、输出合同、case IDs/输入身份；A12 还包括 critic、reference 声明、fixtures 与共同 case plan；
- 已有随机/隔离执行语义和相关 runtime 版本。

源码或依赖变化立即失效；不能只按 mtime、文件名、候选名或主文件 hash 命中。card/notes 文案变化只失效对应格式检查，不导致相同工具重新跑 5 case。

只在原 stage/冻结上下文内复用完整成功的检查，不跨任务或 changed runtime 擅自复用。timeout、取消、未完成及基础设施错误不得缓存成 pass。检查运行的字节必须和回执绑定的字节相同，最终验收再次核对当前交付摘要，防止检查后修改。

回执不包含正式质量分数，不写工具池/正式 evaluation/物理执行账本，也不替代真实执行缓存。

### 10.3 最终交付

活跃 Agent 收到当前文件检查通过后结束。阶段终结后，Host 核验封存文件与可信回执匹配，并继续原必要验收；缺失或过期回执明确拒收，不启动 repair turn、不刷新预算。

框架给出当前交付完成状态用于停止，不要求 Agent 不断调用“确认是否完成”。已有通过回执且相关内容未变，重复 `self_test` 直接返回匹配结果。

## 11. 真实效果与 A5：保留证据类型，修补最小关联

### 11.1 证据分层

保留 `tools.effect → Monitor → effects.classify → records/summaries → A5`。不新建物理归因系统。

| 类别 | 应表达的事实 | 禁止的误读 |
|---|---|---|
| runtime | 工具是否实际调用、返回或抛错 | 正常返回不等于输出正确 |
| output_quality | 真实输入上的输出是否满足局部测量目标 | 不自动代表发生了正确物理动作 |
| execution_effect | 对应动作/检查点的物理目标观测 | 不自动证明整个任务成功 |
| task_outcomes | 环境对程序/seed 的官方任务结果 | 不自动证明某个工具的独立因果贡献 |

`records.statistics`、`summaries.tool_usage` 保留 `goal_kind/checker_id/checkpoint/reference` 与缺失原因。不同类别分组计数、覆盖率、pass/fail/unknown；去掉或重命名含混的跨类型 `display_success_rate`，同步所有消费者，不保留一个悄悄混算的旧字段。

无 execution_effect 声明标记为 `not_requested`，不人为制造一条失败或 unknown observation。纯感知工具合法，A5 可根据可靠输出质量判断其测量用途。

### 11.2 Scope 与按需采集

当前已有工具调用 before/after、公开操作 after 和 scope after；**没有完整 scope before**。不要在文档或测试中假定它已经存在。

- A4 的示例与规范将 scope 放在有意义的一小段消费区间外层，而不是只包 `scope.call` 的 helper。
- `event.operations` 增加已存在的 public invocation ID，连接真实调用参数、capture 与返回；不能仅凭名称猜关联。
- 复用 Builder 已冻结的 `capture_requirements`。仅当某程序声明 consumer checkpoint 的 before reference 时，在相应 scope 开始按需采集同 checkpoint 的 before；关闭时使用其 after。
- 不为所有纯感知工具无条件采两份完整快照；不尝试静态预测全部动态调用。
- scope 外动作不关联到已关闭 scope；完成的公开操作与完整 consumer scope 的完成状态仍是不同检查点。
- 历史缺少 before 就 unavailable，不用 reset 或其他调用的状态替代。
- 保留开发与 validation/held-out 的采证权限边界，不能因新 scope 采集让评测阶段获得额外特权输入。

区间内有动作首先证明运行关联，不是完整 Python 数据依赖证明。不得为本次实现污点追踪、自动因果归因或强制全量消融。

### 11.3 效果诊断

保留 pass/fail/unknown 主结果，增加稳定的 `reason_code/error_domain`：

- 实际观测满足/不满足判据：pass/fail；
- 真实所需参考未采到：unknown + reference_unavailable；
- 有证据证明实体/帧/单位绑定错：unknown + binding_error；
- 未到达声明检查点：unknown + checkpoint_unreached；
- checker 抛错或非法返回：unknown + checker_error，同时明确评价不完整；
- checksum/不可变版本/trace 完整性损坏：保留严格完整性异常，不吞成普通 unknown。

不能因为“目标暂时不可见”就判绑定错误，也不能通过从分母剔除 checker_error 抬高覆盖率。错误原因由结构化来源传播，不用搜索报错字符串猜类型。

### 11.4 A5 输入与决策

Host 按版本生成一张 `maintenance_evidence` 事实表，至少包含功能/边界/alias/version、本轮与历史分开的调用计数、四类证据、unknown 原因、关联程序成绩、active 状态、依赖与来源引用。同 execution/effect 被多个 wave 复用时正确去重，联合效果不自动拆成每工具独立成功。

A5 继续每外轮运行并自主判断。`Pool.transaction` 不加 actual_calls/pass 数/成功率算法质量门槛，原 locked/身份/依赖/原子事务校验保持。合同或评价本身已无效的工件不能被包装为已验证 C_t，这属于交付有效性，不是新增效果阈值。

推荐 prompt：

```text
Use the supplied per-tool evidence table to make this outer round's pool
decision. Inspect raw records only for a specific unresolved contradiction.

Distinguish runtime validity, output quality, observed execution effects,
and task outcomes. Unknown is not pass or fail. A perception-only capability
does not require a physical action, and correlated task results do not prove
an independent causal contribution of a tool.

Choose add/remove/replace using the existing pool rules and exact aliases.
Do not rebuild the statistics, rerun tool evaluation, or modify tool code.
Check pool_update.json with the supplied contract checker, submit, and stop.
```

## 12. 具体代码落点

路径均相对 `My_Project/`；表中的 `tool_pool/` 是 `policies/ours/tool_pool/` 的简写。以实际函数为准，不依赖审计行号。

| 文件/函数 | 必须实施的修改 |
|---|---|
| `policies/ours/tool_pool/views.py:stage_overview,value_schema` | 唯一主工作包、直接可用内容与类型摘要、来源引用；保持授权边界 |
| `tool_pool/agent.py:Stages.run,stage_runtime_revision` | 挂载统一材料/reader/checker、冻结恢复、版本绑定；不加终结后业务重试 |
| `tool_pool/services.py:analysis_packet,packet,stats` | 预计算角色所需事实、覆盖及工具证据表，避免 Agent 自己 join |
| `tool_pool/summaries.py:facts,tool_usage` | 事实与假设分开；goal_kind/checkpoint/unknown 原因不丢失 |
| `tool_pool/preparation.py:draft,prepare,load_prepared` | 输出契约与输入结构的早期校验、正确冻结边界，不重复准备/热改历史 |
| `tool_pool/search.py:stage_call,accept_critic,freeze_state,load_state` | 固定 smoke IDs；共同 case plan；critic 验证与身份/恢复 |
| `tool_pool/search.py:score_all,ranked,run,final` | 正式全量评价；错误不补零混算；共同分母；有效候选；READY 范围/覆盖与退出记录 |
| `tool_pool/ours_critic_api.py,critic_math.py,critic_template.py` | 统一返回契约、适用性/拒绝/不可评价接口；可信算子与直接可用模板 |
| `tool_pool/delivery.py:critic_config,normalize_critic,python_entries` | 声明与 schema 校验；与实际入口一致的签名检查；共享程序校验 |
| `tool_pool/scoring_core.py:aggregate` | 明确状态/共同可评分母；保留 Fraction 和量化，不依赖缺省 score=0 |
| `tool_pool/self_test.py,self_test_worker.py,call_core.py` | A3 hard-only 分支、A12 validator、共享隔离执行；无 A3 质量评分 |
| `tool_pool/test_report.py` | complete 与 passed 分开、精简摘要、检查来源与必要失败详情 |
| `robolab/benchmark/stage_tools.py:StageTools` | 角色绑定的权威检查入口、A3固定5、不默认all、原预算内运行 |
| `tool_pool/controller.py:run_task` 或 `Stages.run` 的统一 capability 装配 | A4/A5 真正取得本角色的 self_test，保持原工作区身份和预算；不能只有工具定义没有授权装配 |
| `tool_pool/builder.py:build,verify` | 与 A4 自测共用硬校验；保留封存身份/显式声明/原物理缓存边界 |
| `tool_pool/monitor.py:bind,invoke` | public invocation 关联、按声明补 scope before、时序状态保持 |
| `tool_pool/effects.py:classify`、参考解析模块 | 类型与诊断传播、无证据不伪造pass/fail、完整性异常不吞 |
| `tool_pool/records.py:statistics` | 分层效果汇总、正确去重，保留任务结果独立口径 |
| `tool_pool/prompts/*.md` | 同步本任务书所有角色职责、接口、停止条件，删除矛盾旧指令 |
| `tool_pool/config.py/defaults.json` 等协议消费者 | 明确新协议版本；只改受影响语义，模型和资源配置不改 |
| `OURS_IMPLEMENTATION_PLAN_new.md` | 更新现行方法、接口、变更和已完成/未完成验收；保留历史事实 |

如新增模块，优先只新增一个 reader 和一个被各入口共用的验证模块。具体拆分按现有代码职责选择，不以“文件越少越好”合并无关业务，也不要为每种错误创建一层包装。

## 13. 必要验收：验证行为，不堆镜像实现测试

优先扩展 `scripts/ours/tests/` 现有相关测试。新增用例必须覆盖以下实际边界，不把一百个字段赋值各写成一个测试。

| 编号 | 场景 | 必须观察到的行为 |
|---|---|---|
| T01 | 不同阶段工作包/reader | 已授权事实可一次读取，来源准确，未授权方向和held-out不可见 |
| T02 | stage resume | 原材料、原预算、原版本被复用；不热换当前模板 |
| T03 | A3 三候选、48或其他数量的正式case | smoke每候选同5个；不调用critic；正式评价仍覆盖完整case |
| T04 | A3只有一个候选代码改变 | 只重测该候选原5case，旧代码/依赖回执不误命中 |
| T05 | 合法但效果差的候选 | hard smoke通过；正式评价可低分/不READY |
| T06 | 合法拒绝、None、非字典等不同输出合同 | 按各自schema判断，不强制统一accepted结构 |
| T07 | 实际case不足5 | 测全部并如实报告；不复制case，不夸称测满5 |
| T08 | 伪造本地通过文件/检查后修改代码 | 无法绕过Host；依赖/contract变化也使回执失效 |
| T09 | 超时、取消、不完整和shell管道异常 | 不记pass、不续期；输出中有错误不能只看尾命令rc |
| T10 | A4 helper语法、入口签名、alias错误 | 自测与Builder一致；不对合法动态工具调用做AST误判 |
| T11 | quality case上失败或返回unknown | 合同允许的unknown按固定质量规则计分/不达标，不改变mask；硬合同/运行错误则eligible=false且无aggregate |
| T12 | required reference缺失 | 共同plan不可评价；不要求工具根据私有参考拒绝，不给0/1伪分 |
| T13 | 正常负样本与真正拒绝输入 | 前者仍可质量计分，后者单列拒绝；不把所有false归N/A |
| T14 | 完全没有quality证据 | A12拒收该问题，不产生该epoch Top1；无空集READY，不据此否定已有正式工具 |
| T15 | 合同内输出使critic抛错/非法返回 | 标记评价器错误，当前比较无效，不偷偷给该候选0分 |
| T16 | 候选相关mask/修改冻结case plan | 拒绝；所有候选共享同epoch计划和相同分母 |
| T17 | 通用数值不变量与独立fixture | 能抓住不自洽几何/错单位/假排序；不依赖task12名称或专用阈值 |
| T18 | 同分候选 | 如实同分，冠军/确定性规则稳定，无随机分和使用奖励 |
| T19 | 可评部分已达标但有不可补证据 | ready=false、all_fixed_cases_verified=false；明确INSUFFICIENT_EVIDENCE退出和覆盖，不伪称全量成功 |
| T20 | 纯感知无动作 | output_quality正常；execution_effect未声明显示not_requested，不算物理失败 |
| T21 | scope内外动作及公开操作完成后异常 | 内外关联正确；完成操作和完成consumer是不同checkpoint |
| T22 | 声明before/after与旧记录缺before | 新记录按需采集，旧记录仍unavailable；不拿别的时点补齐 |
| T23 | 缺参考/绑定错/checker错/校验和损坏 | 原因清楚，前三者不误当物理失败，完整性损坏仍严格报错 |
| T24 | 多wave复用、联合效果、A5汇总 | 不重复计数；不把联合效果拆成独立贡献；分层指标与原始证据一致 |
| T25 | A5合法自主维护 | 无新增pass数/成功率门槛；locked与immutable依赖、原子事务不变 |
| T26 | 阶段终结后验收失败 | 不产生第二次business/repair模型turn；原连接恢复测试仍成立 |
| T27 | 新旧协议/恢复/缓存 | 旧在途阶段不被新语义静默解析；新键正确绑定版本与材料 |
| T28 | A4/A5真实阶段装配 | 各自实际收到并能调用角色绑定的self_test；越角色参数被拒绝 |
| T29 | 输出schema或fixtures变化 | 当前合同完整传播到正式tool artifact；旧回执/冻结状态不能继续通过；展示摘要不替代完整输出校验 |

跨类型覆盖至少选择几类脱离特定任务的样例：标量回归/排序、几何向量或位姿、离散分类含负样本、含缺失/拒绝的输入、只读感知与需要执行检查点的工具。不要求都进行昂贵仿真；这些先验证框架一般性。

物理或数学样例使用可以独立判断的答案。不得仅把实现输出复制成expected值，也不能只证明三候选给出不同分就宣布critic有效。

## 14. 实施顺序与实际验证

### 第一步：先统一契约和检查边界

梳理实际 schema/调用接口，更新共享返回规范、case plan与A12有效性检查；拆出A3 hard-only smoke。同步提示词，避免代码和prompt短期自相矛盾。

这一批必须通过 T03–T09、T11–T19、T26 的相关行为验收。不要先删除大量旧接口后留一个不能运行的半成品；在同一提交范围内更新生产者、消费者、模板、测试和协议版本。

### 第二步：材料视图、reader和A4标准检查

重做唯一工作包，提供命名字段reader及真实示例，预计算阶段事实；统一A4检查并修复测试状态/错误反馈。通过T01/T02/T10。

### 第三步：检查回执与停止条件

接入同一Host检查器的可信回执、内容失效和原阶段完成状态。通过伪造、修改、取消、恢复测试。不得增加新阶段、预算或终结后修复turn。

### 第四步：证据摘要及最小scope补强

保留goal_kind、错误原因、联合效果和去重；按需补before；生成A5统一证据表。通过T20–T25及现有数据边界测试。

### 第五步：回归与实测

本次涉及评价与交付语义变化，应采用单一新 protocol_id，并同步 `stage_runtime_revision`、受影响的 `preparation_revision`/`interpretation_revision` 及新增模块的依赖指纹。旧在途阶段继续使用原 runtime 或明确拒绝，不能给旧工件默认补字段、新回执或scope before。阶段/离线评价缓存与物理执行缓存仍按现有职责分离：评价器或展示文件变化不能无依据改变物理执行身份，真实执行合同变化也不能复用不匹配的旧执行。

先运行与修改相关的现有测试及新增行为测试，再运行受影响的完整 Ours 回归。没有环境依赖时不要用mock结果冒充GPU/机器人真实验收。能运行的检查执行到底；缺资源或凭据明确记录未验证项。

真实对照采用新实验目录，保留旧实验和旧协议原件，不覆盖历史结果、不续接到旧在途任务。按现有授权/资源选择短程配置，至少覆盖一种不同于用于审计的任务结构；正式完整benchmark仍按既有方案进行。不得为了展示省token悄悄减少正式case、候选数、任务seed或检验范围。

实际实验输出、会话、缓存、测试scratch遵守项目 `/data-training/lyt/outputs/` 规则；不要写入仓库outputs，不改其他方法的目录或运行协议。

## 15. 降耗与实验严谨性的报告口径

沿规范 §1.4 按真实 response_id 去重统计，分开逻辑阶段、模型响应和工具调用。不能把turn累计usage与单响应usage重复相加。

| 应报告 | 目的 |
|---|---|
| 每角色/每阶段模型响应数，含压缩的独立分项 | 确认减少的是模型往返 |
| 输入、命中/未命中、输出及推理输出 | 区分总token、缓存和输出变化 |
| 工具返回体积、接口探路、重复读取/自测次数 | 验证已修的消耗路径是否减少 |
| 交付完成率、硬错误、critic错误、证据不足 | 防止靠漏检和吞错制造“更稳定” |
| 正式case覆盖、质量/拒绝/unknown、READY范围 | 防止缩分母或修改语义后误比旧数 |
| 真实程序结果及validation/held-out | 确认降耗没有被错误地当作效果提升 |
| 时间 | 区分阶段墙钟、并行工具时间、真实执行时间；不混算 |

不同critic版本的原始分数不能直接宣称提升；可比较的是同一有效评价下的候选表现，以及官方任务结果。缓存命中率高不等于token低；减少token也不自动等于费用同比减少，金额按实际费率独立计算。

不预先承诺节省百分比。验收时说明哪些结果已经实测、哪些只有静态检查或小样本证据。重复检查减少、错误分类和相同输入合同的行为可以给确定结论；泛化成功率必须靠真实评测。

## 16. Codex 最终交付清单

- 完整代码改动及同步的A12/A3/A4/A5英文运行提示词。
- 主工作包与reader的可运行示例，真实接口一致。
- A3固定5 hard smoke与正式全量评分分离的证据。
- 通用critic契约、共同case plan、错误分类、聚合/READY范围及有效性检查。
- A4统一程序检查、检查回执版本绑定、无终结后Agent修复重试。
- A5分层证据表、goal_kind保留、必要scope关联，不新增脚本质量门槛。
- 必要回归测试结果；未运行的GPU/模型/物理验证明确标记。
- 更新唯一规范 `OURS_IMPLEMENTATION_PLAN_new.md` 的现行章节、变更与验收状态，历史记录不改写。
- 简明改动报告：解决什么、修改哪些模块、怎样验证、残余限制；不将尚未实测的token或成功率收益写成事实。

执行过程中自行解决已有授权范围内的常规实现细节，不因文件命名、函数拆分或测试组织反复请求确认。只有出现本任务书无法覆盖、且会改变已确认研究方法的真实冲突时，明确指出冲突；不要用新增参数、隐式fallback或任务专用分支绕过。

## 17. 源码与审计定位

- 仓库基线：https://github.com/yutonglilili/benchmark_new/tree/7b47db7c9196740e370f7931bd1e3abc09b83ed1/My_Project
- 当前规范：`My_Project/OURS_IMPLEMENTATION_PLAN_new.md`，实施前读当前全文，特别是现行方法、冻结、预算、无修订重试和数据边界。
- 提示词：`My_Project/policies/ours/tool_pool/prompts/`。
- 生产链：`agent.py → search.py/preparation.py → self_test/call_core → builder/services → monitor/effects → records/summaries`。
- 原运行统计：`My_Project/ours_task12_v5_run_report_20261204/agent_stages.csv`。
- 逐次工具证据：同目录 `codex_tool_forensics/`；证据只读，不是待修改生产源码。
- 关键既有测试：`test_current_protocol.py`、`test_a12_critic_self_test.py`、`test_offline_scoring.py`、`test_problem_evolution.py`、`test_stage_overview.py`、`test_stage_sessions.py`、`test_package_io.py`、`test_data_boundaries.py`、`test_effect_intervals.py`、`test_reference_boundaries.py`。

本文所有新增接口和状态均为实施要求或建议名称；Codex 必须在代码、模板、调用方、恢复和测试间一次性对齐，不能只把文档或提示词改成新口径而保留旧行为。
