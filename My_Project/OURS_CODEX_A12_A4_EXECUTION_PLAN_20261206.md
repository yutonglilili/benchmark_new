# Ours：A12 / A4 工作流程、材料读取与 Token 优化执行任务书

日期：2026-12-06  
仓库：`https://github.com/yutonglilili/benchmark_new`  
核查基线：`2644e4821ba0702e33f2958be58591454d8b974a`（12.6 Ours 记录更新）  
执行目录：仓库内 `My_Project/`。下文源码路径均相对此目录。

## 0. 给执行 Codex 的指令

直接实施本任务书，完成源码、运行时提示词、回归测试和主文档同步。本文已经确定本轮改法，不再输出一份建议方案代替修改，不另行扩大架构范围。

先读取仓库现行 `AGENTS.md` 和 `OURS_IMPLEMENTATION_PLAN_new.md`，记录实际 HEAD 和工作区未提交改动。实际 HEAD 比上述基线更新时，在最新代码上定位同名功能并实施，保留已有修复和用户改动，不回退仓库。若发现真正互斥且本文未覆盖的方法决定，单列冲突；不把普通实现选择升级为待批准事项。

本文是交给 Codex 的外部执行工单，不作为仓库第二份架构规范。仓库内只更新 `OURS_IMPLEMENTATION_PLAN_new.md` 的对应章节、验收状态和变更记录；按现行规定保存被替换文档的完整归档与校验值。

### 本轮交付

1. A12 改为“轻量事实确定问题 → 定向批量取材 → 完整合同与 preparer → 正式 prepare 冻结 → critic 与 fixtures → self_test”。
2. 原生 `packet_read` 接入所有 Agent 后端，复用现有 reader；A12 可以在合同形成前读取授权的公开历史 context。
3. A4 初始输入提供完整当前程序、工具池接口目录、新候选完整合同及事实摘要；工作流程只有“设计候选 → 集中实现 → 合同检查并交付”。
4. 四阶段提示词统一明确目标、交付物、编号步骤、边界、结束条件；不要求输出长篇思考过程。
5. 材料读取、科学输入、正式评测、可信检查收据和恢复身份保持正确分离。
6. 完成本文验收矩阵、CPU 回归及性能对照；实际环境具备时执行既定配置的真实验收，并如实记录环境阻塞。

## 1. 本轮固定边界

| 项目 | 必须保持的行为 |
|---|---|
| 阶段 | 保留 A12、A3、A4、A5；不拆回独立 A1/A2，不新增 Agent 阶段 |
| 会话 | 每阶段新会话；各问题/方向不共享完整对话；同阶段恢复沿用原会话、原预算、原授权 |
| 问题数量 | A12 一次定义 1–3 个问题；不要求凑满 |
| 工具候选 | A3 每个内轮仍交付 3 个不同实现，沿用当前正式评分与 Top1 交付 |
| 程序候选 | A4 交付 1–5 个完整程序；5 是上限，不是配额；本条覆盖早期“至多 3 份 code”的口径 |
| 科学协议 | 不改 seed 集、case 采样规则、分类分母、READY、并列处理、赢家选择、冻结依赖、validation/held-out 边界 |
| 循环与预算 | 不改当前配置的内外轮数、3000 秒阶段预算、物理执行时限、启动时限、600 秒收尾与 2 次收尾重试语义 |
| A5 | 仍在每外轮真实开发执行后，由 Agent 做池维护；不改成全部外轮结束才维护，不引入自动入池阈值 |
| 优化手段 | 不添加模型响应次数上限、工具调用次数上限、强制 token 配额或新的审批状态机 |
| 自测 | 保留原生 `self_test` 和当前字节的可信收据；不通过取消验证降低消耗 |
| 实验记录 | 不修改、覆盖或续接已完成的历史实验以制造对照；所有新实验输出遵守 `/data-training/lyt/outputs/` 规则 |

候选程序不要求强制包含 baseline，也不要求为了“用了新工具”而加入无效调用。不同完整程序之间的胜负不自动解释成某个工具的独立因果贡献。

## 2. 修改依据：当前究竟发生了什么

依据目录：

`ours_task15_v6_grace600_retry2_i1_o1_2gpu3workers_complete_run_report_20261206/`

| 阶段 | 原生模型响应数 | 工具操作数 | 输入 + 输出 token |
|---|---:|---:|---:|
| A12 | 89 | 108 | 5,457,783 |
| A3 | 27 | 见原始记录 | 1,255,144 |
| A4 | 138 | 141 | 7,480,173 |
| A5 | 17 | 见原始记录 | 359,782 |
| 合计 | 271 | — | 14,552,882 |

A12 与 A4 合计 12,937,956 token，占总量约 88.9%。当前优化对象是两个阶段形成交付前的材料寻找、重复上下文和实现返工。

必须按以下事实理解问题，不把错误前提写入实现：

1. 当前没有注册名为 `packet_read` 的原生工具；已有的是 `inputs/packet_reader.py`。`StageTools` 当前注册 `prepare_cases` 和 `self_test`。A4 没调用 reader，不等于没看工作包。
2. A4 已收到约 32 KB 初始 brief，也通过 Bash 读取大量包内文件、公开接口、程序、观测和点云；141 次操作里有 136 次 Bash 和 5 次 self_test。问题是入口没有成为默认工作路径，且设计与实现未收敛。
3. A4 到第 70 个响应才首次写候选代码，前 69 个响应累计约 3.351M token；之后还经历压缩后重读、历史分析和逐个追加候选。
4. A12 初始得到全局材料，不是某个问题的方向工作包。当前 `analysis_packet()` 提前装载全局历史；方向 A3 包在 A12 确定问题后才构建。A12 前 56 个响应累计约 2.810M token，第 57 个响应才写问题清单。
5. 本次 A4 的 5 次 self_test 合计约 18.447 秒，返回文本合计 5,423 字节。程序数从 2、3、3、4 增到 5，其中一次修复语法错误。它们不是 5 轮 seed 物理执行。
6. A4 self_test 做目录/声明校验和隔离导入、签名检查，不调用 `run_task`，不启动模型、GPU 或机器人。触发检查的模型响应仍包含历史输入，不能把该响应的全部 token 当作检查器自身成本。
7. 12/04 的 A4 已经有自测；本轮不是首次引入。保留检查，消除重复发现材料、逐个凑候选和最终通过后继续探索。

全量累计输入 14,343,776，其中缓存命中 13,672,448、未命中 671,328；输出 209,106，其中 reasoning 121,603。reasoning 是输出子集，不再重复加一次。原生响应数与工具操作数分开统计。

历史数据仅定位问题。旧运行与本次 case 数、程序数、执行矩阵不同，不能据此宣称严格的优化收益；新实现的效果按第 10 节复测。

## 3. 文件与函数修改总表

| 文件 | 函数/位置 | 本轮动作 |
|---|---|---|
| `policies/ours/tool_pool/controller.py` | `_search_problems`、A4 构包调用处、`delivery_summaries` | A12 使用轻量摘要；保留独立正式 ContextIndex；给 A4 传事实摘要与完整当前程序材料 |
| `policies/ours/tool_pool/services.py` | `analysis_packet`、`packet`、程序材料装载 | A12 不再调用全局全量 `packet(q=None)` 装载原始附件；提取可复用的当前程序装载逻辑；A4 默认包去掉全局原始 trace/附件铺开 |
| `policies/ours/tool_pool/summaries.py` | `facts`，新增确定性事实投影函数 | 汇总公共调用、任务结果、可观测字段和缺失证据；提供来源；不做语义因果判断 |
| `policies/ours/tool_pool/context_index.py` | `ContextIndex`、`load` | 增加公开目录投影和受控选择读取；沿用 source digest、entry 与内容校验；不改正式 sampler |
| `policies/ours/tool_pool/search.py` | `Analysis.capability` | 复用已有 `source_index/source_identity` 供 A12 只读查询；不下放到 A3/A4/A5 |
| `robolab/benchmark/stage_tools.py` | `StageTools.__init__`、`execute` | 注册/分派原生 `packet_read`；只读分支不进入发布屏障，不取消工作进程 |
| `policies/ours/tool_pool/packet_reader.py` | 当前 reader 函数、`response`、`main` | 抽出显式 workspace/root 的统一读取实现；保留 CLI 兼容、完整分页和导出；增加整份源码读取 |
| `policies/ours/tool_pool/case_data.py` | `declared_path`、`read_reference`、`load_case`、`load_prepared_case` | 参数化根目录；原生读取不污染 Host 全局 `INPUTS/sys.path`，保留现有工作区调用兼容 |
| `policies/ours/tool_pool/views.py` | `task_packet`、`render_brief`、`stage_overview` | 新增轻量事实、真实可读目录、完整当前源码；示例统一原生 reader，按角色给有效 section |
| `policies/ours/tool_pool/agent.py` | `stage_runtime_revision`、`published_runtime_files`、`Stages.run` | brief 只注入一次；新增运行时源纳入身份；保持原签发与恢复逻辑，不重签 grants |
| `policies/ours/tool_pool/prompts/*.md` | common 与四角色模板 | 按第 7 节改写工作流，保留可执行协议细节 |
| `policies/ours/tool_pool/trusted_checks.py` | `binding`、`require_receipts` | 核验读材料不改变检查身份；本方案无动态 inputs，不增加粗粒度排除目录 |
| `policies/ours/tool_pool/self_test.py`、`validation.py`、`call_core.py` | A4 合同检查 | 保持语义，补边界测试；不扩成 seed 自测 |
| `robolab/benchmark/codex_runtime.py`、`deepseek_harness_agent.py` | StageTools 接线 | 验证两后端都公布并调用同一原生工具；不造第二套后端专用 reader |
| `scripts/ours/tests/` | 第 9 节列出的现有模块 | 增加有行为断言的回归用例 |
| `scripts/ours/benchmark_r2_cpu.py` | fixture、worker、结果记录 | 加入轻量包、原生读取、W0 无 effect 的确定性测量；沿用现有脚本 |
| `OURS_IMPLEMENTATION_PLAN_new.md` | 阶段边界、材料读取、验证、验收状态 | 同步最终实现和真实验证结果，不写尚未测得的节省比例 |

无需为了完成此表强行修改无缺陷的函数。必须实现表中行为并提供测试证据；例如 `trusted_checks.binding` 在采用 `outputs/reads` 后已满足条件，则保留实现并加回归，不做无效重构。

## 4. A12：先确定问题，再定向取材

### 4.1 初始输入改成轻量全局事实

修改 `TaskServices.analysis_packet()`，停止通过 `self.packet(waves, None, "A12", ...)` 预先挂载全量历史 trace、观测和附件。仍保留该阶段合法需要的参考能力定义、工具目录、当前程序读取入口及既有正式 prepare 所需信息。

完整保留 `Analysis.run()` 注入的 `reference_profiles`、`package_binding()` 生成的 `scene_entity_binding/scene_entity_names/scene_entity_validation`、`Stages.run()` 发布的 `reference_profiles_file`、任务资产及必要依赖图。这些正式依赖继续按原角色边界提供，不能被轻量字段白名单删掉，也不能仅用 brief 的 `reference_capabilities` 摘要替代完整定义。

初始 brief 必须包含以下字段组，全部由 Host 从已授权记录投影：

| 字段组 | 内容 | 不包含 |
|---|---|---|
| `objective` | 任务说明、本阶段目标 | 其他任务或 held-out 信息 |
| `program` | 当前程序身份、源入口、函数目录、继承别名；首外轮用 Fix，后续用 incumbent | 所有历史版本的完整代码 |
| `execution_summary` | 当前波与允许历史范围分别统计的成功/失败/unknown、seed、程序、公共 operation、调用状态、明确错误和记录中存在的检查点 | 脚本猜测的根因或把任务失败归因给某个工具 |
| `context_catalog` | 可用 operation、context 数、公开输入结构摘要、可查询 entry_id 及原始证据标识；明确摘要不是 JSON Schema 合同 | 点云/图像数组全文、宿主绝对路径、私有参考值 |
| `tools` | 可用工具精确 alias/version、用途、输入输出描述与完整合同入口 | 整池源码和全部调用历史 |
| `directions` | 现有 Q/effect 统计，并明确它统计什么 | 用 Q=0 推断“没有失败” |
| `reference_capabilities` | 可用参考类型、语义、坐标系、单位、适用对象 | 无关私有证据全文 |
| `critic` | 固定接口、交付格式和正式评测边界摘要 | 已经替 Agent 设计好的特定优化算法 |

`context_catalog` 的初始展示只给 operation 汇总和明确标为 example 的结构预览；完整 entry 目录经 `packet_read` 获取。预览必须标明总数、展示数量、完整目录入口，不能把前几条伪装成全部材料。

将 `controller._search_problems()` 现有 `bootstrap_summary` 调用改为上述轻量事实路径。不要在尚未选择问题时为了生成“示例”解码所有大数组或复制全量附件。保留用于正式 prepare 的完整 Host ContextIndex；轻量初始展示不是删除历史数据。

### 4.2 事实摘要必须覆盖 W0 和真实公共调用失败

在 `summaries.py` 复用 monitor/trace 现有绑定与解析，新增确定性公共执行摘要。输入为当前允许波次的真实记录，输出只投影已有事实：

- execution_id、program_id、seed、task_outcome，以及去重范围。
- operation、原始调用标识、returned/raised/unknown 等实际记录状态，已记录的错误类型与信息。
- 原记录已有的可见性、接近/抓取/放置相关状态或测量；缺失字段明确 unknown/未记录。
- 与 context 的已验证对应关系、capture_id/entry_id；没有对应 context 的失败调用仍保留在公共调用事实中。
- 每项汇总的 coverage、计数单位、来源引用。区分调用次数、执行次数和有证据的样本数。

不解析字符串来发明“抓取失败根因”；不把 API 正常返回解释成任务成功；不把任务失败解释成该次调用失败；不把输出质量通过解释成执行效果通过。

当前 Q 概览依赖生成工具 effect，W0 没有 effect 时可以全为 0。保留这套统计的原义，同时单列公共调用与任务结果事实。材料检索按实际 operation/entry_id 进行，不依赖 Q 是否非零。

公共调用事实与 context 目录使用原始身份绑定，不能靠文件名相似、列表顺序相同或 seed 相同猜测配对。公开事实摘要可以作为后续 A4/A5 的共享材料；不共享 A12 完整会话或未证实的分析。

### 4.3 A12 固定执行顺序

1. **确定问题意向。** 从初始摘要选择 1–3 个具体、可复用的能力问题；明确当前任务的哪个决策会消费它的输出。此时只需形成问题与大致 use_plan，不要求先写完整 I/O 或 preparer。
2. **批量取得对应材料。** 使用原生 `packet_read` 按已选 operation/entry_id 查询公开历史输入，同时读取相关公共接口、必要当前代码和参考能力定义。只有具体缺项才继续查。
3. **完成问题与合同。** 根据实际数据写 `problems.json`、`target.json`、`prepare_inputs.py`；明确正常/拒绝分支、字段、单位、坐标系、缺失语义及 A4 消费方式。
4. **正式 prepare。** 调用 `prepare_cases({"problem_id":"p01"})`，审查正式 case coverage 和排除原因。首次成功后按原规则冻结问题、use_plan、I/O、preparer 和案例。
5. **完成 critic 与独立 fixtures。** 按固定 case、参考与测量目标完成 `critic.json`、`critic.py`、`critic_fixtures.jsonl`。不重新设计已冻结的合同。
6. **检查完整最终交付。** 原生 self_test；仅修真实错误，最终字节通过后结束。

这里的“第 2 步取材”不是提前 prepare，也不是新阶段。问题意向可在正式 prepare 成功前调整。使用现有 `problems.json` 草稿即可，不增加 `intent.json`、`material_request.json`、`plan.json` 或阅读证明。

### 4.4 诊断取材与正式 case 必须分离

保留两条独立路径：

| 路径 | 输入 | 输出 | 是否冻结 |
|---|---|---|---|
| 诊断阅读 | 本阶段已签发 source index + operation/entry_id | 公开 context、事实摘要、导出文件 | 否 |
| 正式准备 | 同一完整授权 source index + 最终 `context_operations` + 原 `ordered_entries` + preparer | 正式 cases、coverage、prepared 身份 | 首次成功时按原语义冻结 |

禁止把阅读过的 entry_ids、阅读顺序、分页位置或诊断示例变成正式 prepare 的案例名单。`preparation.py` 继续在完整授权历史范围内执行现有筛选与采样，包括原有每 seed 额度、成功/失败平衡和程序轮转；本轮不扩大或缩小该方法。

只读查询不得调用 preparer，不创建 `prepared.json`、epoch 或检查通过收据。prepare 失败后的修改权限与首次成功后的冻结规则保持原样。

## 5. 原生 packet_read：同一个读取实现、明确的可用范围

### 5.1 原生接口

在 `StageTools.schemas` 为 A12/A3/A4/A5 注册 `packet_read`。参数沿用 reader 的语义，使用严格对象 schema，拒绝未声明字段。统一输入结构如下：

```json
{
  "sections": ["execution_summary", "context_catalog"],
  "fields": ["FIELD_NAME"],
  "tools": ["EXACT_ALIAS"],
  "source": "REGISTERED_SOURCE_ID",
  "functions": ["QUALIFIED_FUNCTION"],
  "cases": ["REGISTERED_CASE_ID"],
  "problem_id": "p01",
  "include_reference_diagnostics": false,
  "materials": {"operations": ["RECORDED_OPERATION"]},
  "view": "summary",
  "full": false,
  "offset": 0,
  "version": "EXPECTED_EXPORT_VERSION"
}
```

这是一份字段清单，不要求每次全部填写。约束固定为：

1. 至少有一种实际查询：sections/tools/source/cases/materials。彼此独立的查询允许同一次合并。
2. `fields` 只过滤 sections；`functions` 必须有 source。source 不带 functions 时读取完整注册源码；对 incumbent 返回完整业务源码集合与逐文件 source ID，包含 helpers 之外的业务模块。函数查询必须明确定位单个注册文件；为兼容已有接口，`source:"incumbent"` 搭配 functions 只定位主入口文件，绝不在多个模块间猜同名函数。其他模块使用目录列出的逐文件 source ID。
3. `materials` 只在 A12 schema 中开放。只接受 `operations` 或 `entry_ids` 中的一种非空列表，禁止两者同时填写，禁止任意路径、表达式、Python、shell 或动态查询代码。
4. operation/entry_id 从当前签发目录解析。`view:"summary"` 返回对应公开 context 的元数据、结构预览和证据标识；`view:"full"` 或 `full:true` 返回选中 context 的原始公开内容，通过统一分页/导出处理大值。
5. operations 查询覆盖该 operation 在当前授权索引中的匹配 context；不隐藏地截取一小部分。没有结果时返回匹配数 0 和查询范围；未知标识给出明确错误。
6. `problem_id` 保持现有 prepared/cases 读取含义。诊断 materials 查询不要求先有完整 problems/target/preparer，更不要求 prepare 成功。
7. A3 只读本问题冻结公开 case，`api is None`；A12 的 prepared 查询仅限本阶段合法已发布的问题；A4/A5 不获得 A12 source_index 权限。
8. view 默认 summary；full 只扩展数据内容，不扩大授权。合同/schema 不作为“数据预览”截短。
9. offset/version 是同一查询的续页参数，沿用现有完整 JSON 片段协议，不把分页当成多个新材料选择。
10. `include_reference_diagnostics` 仅在 A12 schema 中开放，默认 false，使用时必须同时指定 cases 和 problem_id。基础 prepared case 读取不依赖 critic.json；只有显式设为 true 才解析该问题固定位置的 critic 草稿及授权 reference 诊断，不能传任意配置路径。

给模型的描述使用下面的含义：读取当前阶段已授权事实、工具合同、源码和案例；A12 还可以在冻结前读取公开历史 context；读取不运行候选、不准备案例、不改变冻结状态。完整导出与已经展示完整是不同状态。

### 5.2 具体实现

1. 在 `packet_reader.py` 把读取逻辑收敛为显式绑定 `inputs_root/workspace` 的 Reader 实例或等价统一入口；本次统一采用实例绑定根目录。现有 `read_sections/read_tools/read_functions/read_case/response` 逻辑由实例承载。CLI `main()` 和现有公开函数保留兼容包装，调用同一实现，不复制另一份语义。
2. 在 `case_data.py` 将内部路径解析和加载函数显式接收根目录。保留当前不传参数时的工作区默认行为。原生 Host 路径不得修改模块全局 `INPUTS`，不得临时把另一个 workspace 插入共享进程 `sys.path`。
   同时处理 Host 导入边界：现有 `public_codec/dependency_core/ours_storage/snapshot` 等工作区裸模块导入，不能靠把 workspace 加入 Host sys.path 来运行。native 使用稳定的宿主包相对导入或显式依赖绑定，legacy 工作区包装保留；在未预先导入任何工作区模块的干净 Host 进程中验证入口。
3. 对 A12 prepared case，拆开“基础 case/合同加载”“按 critic 声明解析 reference 诊断”“构造可调用 critic API”。首次 prepare 后、critic.json 尚不存在时，native 基础读取必须已能返回公开 inputs/context、冻结合同与来源；不能沿用当前 loader 在基础读取前强制 normalize_critic 的依赖。显式请求 reference diagnostics 时才读取固定位置的 critic 草稿；不存在标为 `not_configured`，配置不合法标为 `invalid_configuration` 并返回错误详情，不阻塞已合法加载的基础 case，不把这两类状态伪装成证据 unknown 或 available。native 不构造 API、不执行 critic、不向 Host 全局 sys.path 注入资产目录。工作区内既有 `read_case` API 保留已配置 critic 下构造 API 的兼容行为，复用基础加载与校验。
   `not_configured/invalid_configuration` 只表示 critic 草稿缺失或配置错误。已发布 case/context/snapshot 的 SHA、身份、越界路径或 symlink 等完整性错误必须使读取失败，不能降级成一条诊断后继续使用损坏数据。
4. 在 `context_index.py` 增加只读公开目录/选择接口。每次 A12 materials 查询从 capability 的 `source_index` 读取索引，要求其 digest 等于已签发 `source_identity`，再解析 selection。
5. 完整 context 使用现有 `ContextIndex.load(row, source=False)`。保留内容 SHA、capture、operation、entry/filter 身份检查；不返回 Host 的 SealedEvidence 对象或私有 source。
6. 对外只暴露公开 entry/capture/execution 身份、公开元数据、内容 SHA 和 source_identity；过滤 `data_file`、`trace_ref`、offset、宿主绝对路径等内部定位信息。公开观测内部本来存在的路径字符串仍只是数据，不构成读授权。
7. 整份源码读取保留注册 SHA 校验；包含 imports、模块常量、装饰器及 helper，不能只拼接几个函数体冒充完整程序。函数片段查询继续支持限定名称，并明确它是片段。
8. 继续使用 `response()` 的内容寻址、`complete/source_version/export_version/next_offset` 和 `outputs/reads/packet_<hash>.json`。A12 原始材料响应另外携带 source_identity 和 entry 内容身份。
9. 未知 section 返回当前实际 `available_sections`；未知 source/alias 给出本阶段注册项或其受控目录入口；不引导模型递归扫目录找路径。

### 5.3 不新增动态 inputs 系统

采取固定实现：初始 inputs 保持不可变；诊断读取直接作为工具结果返回，超大结果导出到现有 `outputs/reads/`。不把诊断结果挂到 `inputs/materials/`，不追加 grants，不修改已签发 `capability.files`，不引入“动态材料发布清单”或新的快照状态机。

`prepare_cases` 仍按现有流程发布正式 prepared 材料，`self_test` 仍按现有流程发布检查详情。这两种现有行为不变。

`outputs/reads` 是可重建的显示副本，不是 prepare、评分或下一次授权的权威来源。导出被修改时按原内容身份拒绝冲突；导出不存在时可从同一已签发源重建。不得相信模型放进去的同名 JSON。

### 5.4 分派、预算与恢复

修改 `StageTools.execute()`：先执行当前 workspace、role、runtime revision 校验；随后明确分派 `packet_read`。只读分支在 `before_publish()` 和 `finish_workspace_jobs(cancel=True)` 之前返回，不取消正在运行的普通工作进程。

`prepare_cases/self_test` 继续使用原发布屏障。读取接受已有 cancel_event，处于本阶段原预算内，不启动新模型请求或新 Agent；参数错误返回可诊断的工具错误，不能掉进 self_test 默认分支。

保留 `Analysis.capability()` 现有 source_index/source_identity 绑定；不把该能力复制给 A3/A4/A5。保留 `Stages.run()` 的原 prompt/system_prompt/stage_context/grants/conversation/job/budget 身份和 host_tools 相等检查。

更改 reader 运行时后更新 `stage_runtime_revision` 覆盖的源集合。若拆出公共辅助文件，补齐发布列表；Host-only source index 能力不得随公共 reader 发布给候选。旧已签发阶段仍要求原运行时恢复，不能无声切到新规则续跑。

### 5.5 可读目录与提示示例

`task_packet()` 增加 `available_sections`、已注册 sources、按角色可用的 query 类型和真实原生示例。运行时每次查询根据合法已发布材料解析当前可用项，不重写初始 task_packet。

- A12 初始示例：`packet_read({"sections":["execution_summary","context_catalog"]})`；按已选问题取材：`packet_read({"materials":{"operations":["EXACT_OPERATION"]},"view":"summary"})`。
- A12 正式准备成功后：`packet_read({"sections":["prepared"],"problem_id":"p01"})`。未准备时明确返回“尚未准备”，不触发准备。
- A3：`packet_read({"sections":["contract","feedback"]})`，仅展示实际存在的项。
- A4：`packet_read({"tools":["EXACT_ALIAS"]})` 或 `packet_read({"source":"incumbent"})`，用于具体缺项；不要求把已注入源码再读一遍。
- A5：`packet_read({"sections":["maintenance_evidence"]})`，优先使用已注入统计，只有具体冲突才读取细节。

删除 reader docstring 和通用提示中把 `objective contract feedback` 当成所有阶段通用查询的写法。A12 尚未形成合同不能宣称存在 contract section。保留 CLI 作为兼容接口，运行时提示统一优先原生工具。

## 6. A4：准备好输入，直接设计和集中实现

### 6.1 Host 必须一次提供的输入

修改 `services.py` 的 A4 构包路径及 `views.task_packet/render_brief`，提供下列材料：

1. **完整当前程序。** 首外轮为 Fix，后续为 incumbent。从 Builder 已验证 bundle 的业务源清单注册主入口、`helpers/**/*.py` 和 helpers 之外被导入的业务模块，不能按两个目录名称猜测完整文件集。保留 imports、常量与模块上下文，附 program_id、逐文件 SHA/source ID、继承 alias 精确绑定。运行时与冻结工具依赖保留准确注册入口，不把整套工具依赖源码再次全部注入 brief。不能只给文件路径和函数名。
2. **正式工具池接口目录。** 精确 alias/version、用途、输入输出描述、只读/动作属性、依赖及完整合同入口。不要把池内所有源码和历史都塞入初始 prompt。
3. **本轮新候选完整合同。** 输入/输出 schema、output_handling、use_plan、精确 alias、依赖、正式质量评测覆盖与局限。工具卡描述属于 Agent 判断，Host 评分属于测量，二者分开标识。
4. **简洁执行事实。** 当前程序在允许开发记录中的结果、相关公共调用与已记录失败证据、已验证工具结果。包含 A12 问题与最终 use_plan 的现有交付摘要，不复制 A12/A3 对话。
5. **交付与调用约定。** 1–5 个完整程序的目录格式、tool_requirements、effect 集成方式、self_test 的真实范围与结束条件。

在 task_packet 中增加 `program_source` 事实，来源是 Builder 已验证的当前 bundle。所有程序源文件先通过同一注册映射发布，不能拼宿主目录路径。brief 中源码正文只出现一次；program 元数据不重复附整份源码。

普通规模的当前程序完整注入初始 brief。超出实际模型上下文或传输能力时，在同一次构包中生成完整源码集合与文件索引，初始 brief 明确标为“未全部展示”，给出一个原生 source 查询即可获得的完整导出，不静默截断。不能为此新增一个“先探索代码”的独立 Agent 步骤。

A4 不再预先装载全局原始 trace/点云/附件全集。保留已有授权的必要事实与精确来源；遇到具体接口缺项读取合同，遇到证据不足保留不确定性，不能借此重新做 A12 问题发现或全仓库调查。

### 6.2 A4 固定三步

1. **设计 1–5 个候选完整程序。** 直接基于已提供当前 code、正式池、新候选与事实，决定本波的程序集合。每增加一个程序必须对应材料支持的不同策略假设；不为凑满 5 个追加变体。规划可以在当前推理中完成，不强制写独立计划文件。
2. **集中实现已选程序。** 使用准确 alias 与冻结 I/O，处理正常/拒绝分支，完成实际控制流和必要 helper。选定工具的输入获取与输出消费必须进入程序，不能只插入不影响控制的调用。只有阻塞实现的具体缺项才定向读取。
3. **检查完整集合并交付。** 对完整 submission 调用原生 self_test；修复实际失败并复测受影响内容。最终字节通过后结束，不再追加候选或回头大量分析历史。

删除任何独立的“扫描目录/环境确认/通读材料/重新分析问题/列阅读计划”前置步骤。不得要求输出长篇优缺点报告、强制消融矩阵或每步思考记录。必要的选择理由体现在程序差异和现有交付说明中。

### 6.3 自测保留的精确范围

| 阶段 | self_test 做什么 | 不代表什么 |
|---|---|---|
| A12 | 合同、正式 case 计划、critic、参考绑定、独立 fixtures 与 gate 检查 | 没证明未覆盖的数学性质或真实物理成功 |
| A3 | 固定 Host smoke case 上执行候选，检查运行、依赖、codec、完整 I/O | 不进行正式质量排名，不允许自行刷 case 调参 |
| A4 | 程序布局、声明、AST/签名及隔离导入检查 | 不运行 run_task，不跑 seed，不模拟物理效果 |
| A5 | 池更新格式、别名和依赖有效性 | 不替 Agent 做维护判断或重新评测 |

A4 检查通常在完整候选集合写完后统一触发。不要把“通常一次”实现成硬性次数限制；真实错误必须允许修复与复测。修改后未检查的最后字节不能借用旧通过收据。

不要在程序顶层 import 阶段偷偷运行任务。继续使用现有隔离检查，不能退化成仅 `py_compile` 或仅字符串验证。不要额外增加 Agent 自建模拟器或 seed 试跑；真实任务评估仍由 Host 的正式开发矩阵完成。

## 7. 提示词改写：目标、交付物、编号步骤、约束、完成

运行时提示统一使用英文。下面的文本是必须落入模板的工作流程，不是给执行 Codex 自由选择的示例。

**保留协议细节的规则：** 重排现有提示，不删掉 schema 字段、critic 函数、fixture 格式、effect 前提、别名/版本、依赖和提交布局等可执行要求。将这些精确格式集中到各模板的 `Contract reference`，清除重复叙述；不得因换成短流程而丢掉机器协议。尤其 `target_critic.md` 当前的完整 JSON Schema、classification、metric/gate、独立 answer_source、事件 fixture 协议必须全部保留。

### 7.1 `prompts/common.md`

用以下共同规则替换开头的材料读取指导，并保留现有公开/私有边界、工作区路径、公共 codec、依赖加载和预算规定：

```text
The Host stage brief is injected exactly once from the same versioned facts as
inputs/task_packet.json. Use facts already present; do not reread the whole
packet or start a directory survey. Follow this role's numbered workflow.

Use native packet_read for a concrete missing fact. Batch independent questions
by sections, exact aliases, registered source IDs or authorized case IDs.
A12 may also select recorded public contexts by operation or entry_id before
preparation. Reading does not prepare cases, freeze a problem or change grants.
Inspect available_sections and the role-specific examples; do not guess paths.

Contracts and JSON Schema are complete specifications. Observation structures
and samples are previews. Follow continuation for an incomplete response.
An exported_complete file is not proof that all its values were displayed.

Host measurements and frozen contracts are authoritative facts. Agent notes
are judgments. Keep observed evidence, hypotheses and missing evidence distinct.

Use native self_test in the original stage budget and conversation. Final bytes
must have passed=true, state=complete and a real returncode=0. Repair actual
errors, then submit and stop; do not duplicate Host checks through another CLI.

After compaction preserve the current workflow step, selected problem/program
set, frozen contract versions, confirmed interfaces, evidence references,
changed files, latest trusted result and remaining work. Continue from that
state. Do not restart exploration or reconstruct a long reasoning transcript.
No separate plan, reading receipt or reasoning report is required.
```

不新增强制压缩 checkpoint 文件，不改 provider 压缩阈值，不新增用于压缩的模型阶段。这里约束恢复后应保留的任务状态，不声称可以控制模型内部推理。

### 7.2 `prompts/target_critic.md` — A12

```text
## Goal
Define 1–3 concrete reusable capability problems from measured task bottlenecks,
then freeze one complete evaluation contract per problem. Candidates for the
same problem receive the same public inputs and the same critic, references,
parameters and case plan.

## Deliverables
Write outputs/submission/problems.json with consecutive p01..p03 entries.
For each problems/pXX/, write target.json, prepare_inputs.py, critic.json,
critic.py and critic_fixtures.jsonl using the Contract reference below.
Optional direction_notes.json stays brief. Do not write a separate analysis plan.

## Workflow
1. Select concrete problems from the supplied lightweight execution facts.
   State what reusable capability is missing and which task decision consumes
   its output. A problem intent is editable and is not a frozen contract.
2. Batch-read materials relevant to those selected problems with packet_read.
   Inspect recorded public inputs, exact interfaces, necessary current code and
   reference definitions. Do not survey unrelated directions or require a full
   target/preparer before reading diagnostic contexts.
3. Complete problems.json, target.json and prepare_inputs.py together.
   Define normal/rejection behavior, fields, shapes, units, frames, pose order,
   missing values and output consumption. Distinguish exact computation of a
   specified function from quality optimization under shared output semantics;
   leave algorithm choice to A3 when the objective does not prescribe it.
4. Call prepare_cases for each complete declaration and inspect coverage and
   exclusions. The first successful preparation freezes the problem, use_plan,
   I/O, preparer and real cases. Diagnostic selections do not select formal cases.
5. Complete the critic and independent fixtures against those fixed cases.
   Implement classify_case, evaluate and check_effect with declared parameters,
   references and metrics. Cover same-case better/worse outputs, gate boundaries,
   missing evidence and applicable effect events. A diagnostic metric alone is
   not an enforced gate. A pass event needs its declared evidence prerequisites.
6. Run native self_test for each complete final problem. Repair the reported
   file, fixture, pointer or prerequisite. Do not redesign frozen inputs to
   work around an unrelated critic/fixture error. Submit when final bytes pass.

## Constraints
prepare_inputs extracts/converts one saved real public context. It does not
fabricate captures, implement the candidate algorithm or expose private refs.
InputUnavailable cannot remove difficult valid cases. Missing private evidence
is unscorable, not a rejection the candidate must infer.
Use the existing classification, fixture, scoring and freezing protocols.
Equal perfect scores on a fixed formula establish that computation only, not
physical success or causal task improvement. Keep unsupported claims explicit.
Do not implement tools, full task programs or Pool changes.

## Done
All planned final problems pass their required Host checks; submit and stop.
```

### 7.3 `prompts/inner_propose.md` — A3

```text
## Goal
Implement exactly three distinct candidate tools for the supplied frozen problem.

## Deliverables
Write outputs/submission/submit.json with the three candidate folder names.
Each folder contains tool.py defining run(inputs), and card.json describing
method, applicability, dependencies and limitations. Use the existing format.

## Workflow
1. Choose three distinct implementations from the supplied frozen contract,
   public case information and formal earlier-inner feedback. Resolve only
   concrete input/dependency gaps that block implementation.
2. Implement all three candidates and cards together. Preserve normal/rejection
   semantics, units, frames and numerical conventions. Use authorized immutable
   dependencies through their published interfaces.
3. Run native self_test({}) on the complete submission. This is the candidate
   execution entry here: fixed Host smoke cases and hard contract checks only.
4. Repair actual hard failures and rerun the affected check. Unchanged candidates
   may reuse trusted passes. Submit when all three final candidates pass.

## Constraints
Do not change the problem, preparer, I/O meanings, critic, denominator or READY.
Public cases may be inspected, but do not run local candidate comparisons,
parameter sweeps, reconstructed quality scoring or surrogate ranking tables.
An upstream public estimate is an observation, not an independent golden answer.
Only matching saved public reads replay; no live actions or private references.
Host performs formal scoring on the full fixed case set after submission.

## Done
Exactly three final candidates pass hard smoke checks. Submit and stop.
Report a contradictory frozen contract through the existing failure path.
```

### 7.4 `prompts/program_compose.md` — A4

```text
## Goal
Produce reliable complete task programs from the supplied current program,
formal tool pool and new candidate tools. Task success is the primary objective.

## Deliverables
Write 1–5 distinct program folders under outputs/submission/, each containing
policy.py with run_task(public, tools), tool_requirements.json with exact aliases,
and any required helpers. Use an explicit empty alias list when appropriate.
Five is a maximum, not a quota. No separate plan or ablation report is required.

## Workflow
1. Design a focused program set directly from the supplied complete code,
   interfaces, candidate contracts, use_plans and execution facts. Each added
   program addresses a distinct supported strategy uncertainty. Do not begin
   a separate exploration phase or fill unused slots without a purpose.
2. Implement the complete planned set together. Obtain declared public inputs,
   invoke exact frozen aliases and consume normal/rejection outputs in actual
   control. Capture context=tools.latest_observation() after the relevant public
   read; use tools.effect(context) and scope.call with the declared inputs.
   Consume the result in the effect scope for the associated public actions.
   Fetch only a concrete missing fact with packet_read when implementation is
   blocked. Do not restart repository, runtime or interface discovery.
3. Run native self_test({}) on the complete set, repair actual contract defects,
   and submit the valid final bytes. This check covers layout, signatures,
   declarations and isolated imports; it does not run run_task or any seed.
   Host performs official development execution and winner selection afterward.

## Constraints
Tool aliases, versions, I/O meanings and evaluation rules are frozen. Handle
rejection using output_schema/output_handling, never by parsing reason text.
Declare all conditional generated-tool uses and retain exact inherited bindings.
Use suitable candidates meaningfully; do not force harmful calls for usage.
There is no mandatory baseline, ablation matrix or usage bonus. Different full
program outcomes do not prove a tool's independent causal benefit.
Do not redesign tools/critics, repeat A12/A3, maintain the Pool or create a
substitute simulator. Do not duplicate Host checks through operational CLI calls.

## Done
The complete planned set's final bytes pass Host checks. Submit and stop; do
not add variants or resume analysis merely to increase confidence afterward.
```

保留模板中现有 `scope.call(alias)` 和 `scope.call(alias, inputs=...)` 的准确适用条件、完整 effect 示例与依赖规范；不得通过缩短文本改变调用语义。

### 7.5 `prompts/pool_maintain.md` — A5

```text
## Goal
Maintain the formal Pool using this outer round's real development evidence and
the deduplicated historical evidence supplied by Host.

## Deliverables
Write outputs/submission/pool_update.json with the existing add/remove/replace,
notes and groups schema. Do not create a separate statistics or audit report.

## Workflow
1. Use supplied maintenance_evidence and the current Pool. Distinguish runtime
   validity, output_quality, execution_effect and task_outcomes, including
   coverage, missing reasons and current-wave versus historical scope.
2. Decide additions, removals, replacements and annotations under existing Pool
   rules. Read detailed calls/code only for a concrete contradiction or gap.
3. Write the complete proposal with exact aliases/versions and evidence limits
   in existing notes fields. Do not replace Host counts with prose estimates.
4. Run native self_test({}) for format/dependencies, repair actual defects,
   submit the final proposal and stop.

## Constraints
Uncalled means untested; unknown/checker_error are not passes. not_requested is
valid when no execution-effect check is declared. Quality alone is not task
benefit; joint observations do not prove each component's independent benefit.
No new usage/pass-rate/success-rate threshold is introduced. Public APIs stay
locked. add/replace.new select only this round's offered immutable candidates.
Removed active versions remain resolvable for existing frozen programs.
Do not change frozen behavior, rerun critics or implement tools. Changed merged
or split semantics require a future immutable candidate and normal validation.

## Done
The final proposal passes Host format/dependency checks; submit and stop.
Pool maintenance judgment remains the Agent's responsibility.
```

## 8. 缓存、完整性和跨阶段材料

1. `outputs/reads` 不进入科学 inputs manifest，也不进入 submission。纯阅读、分页和诊断导出不能使已有 self_test 收据失效。
2. 保持 `trusted_checks.binding()` 对 A12 的初始稳定输入 + 当前问题 prepared material_files + bundle 的绑定；保持其他角色真实输入、源码、验证器、依赖、环境身份的绑定。
3. 不为提高命中率添加 `excluded=("materials/", "prepared/", ...)` 等大范围排除。实际提交代码、target/preparer、合同、critic、正式案例或依赖变化仍必须导致对应检查失效或按冻结规则拒绝。
4. A12 读取 p01 相关材料不改变 p02 的正式案例与科学身份。读过的示例不能进入评分缓存键。
5. A3 只得到自身冻结合同、公开案例、合法方向材料和正式前内轮反馈。不得复制 A12 workspace、读请求历史、outputs/reads 或私有 reference。
6. A4/A5 共享 Host 的确定性公共事实摘要与已有 problem/use_plan 交付，不共享模型隐藏推理或完整会话。来源不足就标明，不用一个 Agent 的假设冒充事实。
7. 不在本轮改造压缩算法、增加跨阶段记忆系统或复用前阶段会话。通过精简默认输入、集中取材、明确阶段步骤减少重复上下文。

## 9. 必须通过的行为验收

在现有 `scripts/ours/tests/` 中扩展对应模块，不建立第二套测试框架。每项使用输入与结果断言，不能只搜索提示词是否包含某句话。

| 编号 | 构造/操作 | 必须观察到的结果 | 扩展位置 |
|---|---|---|---|
| T01 | A12 只有轻量包，没有完整 target/preparer；查询 context 目录、operation、entry | 查询成功；不生成 prepared/epoch；不执行 preparer | `test_a12_demand_protocol.py`、`test_package_io.py` |
| T02 | W0 无生成工具/effect，但公共调用有 raised、无效返回、正常返回且最终任务失败 | Q 可为 0；公共事实与 context 仍可读；各种状态分开；缺证据 unknown | `test_package_io.py` |
| T03 | 同一源与最终 problem，分别不读/读部分/读全部/换阅读顺序后 prepare | preparation_version、正式 case 集、来源、coverage 和分类计划一致 | `test_a12_demand_protocol.py` |
| T04 | prepare 先失败再修复；首次成功后修改 problem/use_plan/target/preparer | 失败前可修；成功后按原冻结规则拒绝变更；critic/fixtures 仍可后置完成 | `test_a12_demand_protocol.py` |
| T05 | A3/A4/A5 尝试 materials；A3 读 A12 私有 refs；传路径、..、symlink 或伪造 entry | 权限拒绝；A3 合法公开 case 的 api 仍为 None；无宿主路径泄漏 | `test_data_boundaries.py`、`test_reference_boundaries.py` |
| T06 | 两个 workspace 使用相同 case_id/alias/entry_id 交错并发读取 | 数据各自正确；没有全局 INPUTS/sys.path 串包 | `test_v6_followup.py` |
| T07 | 大数组、长 schema/enum、单个超长源码字符串，分多页读取并重建 | 原值无损；完整导出与展示状态准确；版本冲突拒绝；无静默截断 | `test_v6_followup.py` |
| T08 | A4 incumbent 有 imports、常量、嵌套 helper、冻结旧依赖和动态 alias | 初始包/统一 source 导出覆盖完整当前程序；别名与 Builder 一致；未知依赖失败 | `test_codex_optimization.py`、`test_current_protocol.py` |
| T09 | 构建各角色 brief/packet；查询无效 section；prepare 前后查询 prepared | brief 只注入一次；示例均有效；未知项列真实可用项；不伪称未生成合同存在 | `test_stage_overview.py`、`test_v6_followup.py` |
| T10 | self_test 已通过后只读/分页/导出；再分别修改真实代码、合同、依赖或验证器 | 前者收据仍有效；后者失效或冻结拒绝；不能把诊断输出当科学依赖 | `test_codex_optimization.py`、`test_v6_followup.py` |
| T11 | 同阶段重连，相同查询；随后篡改 index/context/runtime/workspace | 正常恢复身份与结果不变，预算不重置；篡改被拒绝；不重跑已完成业务 | `test_stage_sessions.py`、`test_stage_overview.py` |
| T12 | spy before_publish/finish_workspace_jobs；查询 reader 后 prepare/self_test | reader 不触发取消/发布屏障；后两者仍按原发布行为执行 | `test_codex_optimization.py` |
| T13 | A4 run_task 内放执行即失败 sentinel；正常 import；另测缺 helper、错误签名/alias | 正常合同通过且 sentinel 未执行；错误合同失败；无 GPU/模型/seed 执行 | `test_current_protocol.py`、`test_codex_optimization.py` |
| T14 | 混合 quality/expected_rejection/unscorable、critic/candidate 异常、并列、无 quality | 分母、READY、Top1、固定 smoke 与正式全量评分语义保持 | `test_offline_scoring.py`、`test_final_flow.py` |
| T15 | Codex 与 DeepSeek harness 各自构建工具 schema 并派发相同请求 | 两者都看到 packet_read；相同角色得到相同权限与数据；不是提示里有工具但运行时没有 | 现有 native runtime 相关测试 |
| T16 | prepare 已成功但没有 critic.json，读取 prepared cases；再显式请求 reference diagnostics；随后写合法/非法 critic | 基础 case 始终可读；未配置/配置错误单列；合法声明才解析 refs；不执行 critic/API、不引入 prepare 与 critic 的循环依赖 | `test_a12_demand_protocol.py`、`test_v6_followup.py` |
| T17 | 轻量 A12 构包后正式 prepare、scene/reference 绑定、critic self_test 全链路 | 完整 reference_profiles、实体绑定、资产和依赖仍在；不是只有 brief 摘要；原参考验证正常 | `test_a12_critic_self_test.py`、`test_reference_boundaries.py` |
| T18 | 干净 Host 进程直接调用 StageTools.packet_read；程序含 helpers 外模块及不同模块同名函数 | 不依赖预先 sys.path 注入；完整业务源不遗漏；单文件函数查询无歧义 | `test_v6_followup.py`、`test_current_protocol.py` |

### 9.1 测试执行命令

在实际部署环境 `My_Project/` 下运行，使用配置中的解释器。当前测试 fixture 的子进程 Python 在 `test_tool_pool.py` 中有服务器路径；父子解释器必须一致，不用本地替身冒充生产验证。

```bash
OURS_CHECK_PYTHON="${ROBOLAB_EVAL_PYTHON:-/home/lyt/miniconda3/envs/lyt_isaac50/bin/python}"
export OURS_TEST_OUTPUT="/data-training/lyt/outputs/ours_packet_acceptance_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OURS_TEST_OUTPUT"

PYTHONPATH=".:scripts/ours/tests" "$OURS_CHECK_PYTHON" -B - <<'PY'
import sys
from pathlib import Path
import test_tool_pool
assert Path(test_tool_pool.PYTHON).resolve() == Path(sys.executable).resolve(), (
    "测试父子进程解释器不同，请先核实部署环境"
)
print("test_python:", sys.executable)
PY

PYTHONPATH=".:scripts/ours/tests" "$OURS_CHECK_PYTHON" -B -m unittest \
  test_package_io test_stage_overview test_a12_demand_protocol \
  test_v6_followup test_codex_optimization test_data_boundaries \
  test_reference_boundaries test_a12_critic_self_test test_stage_sessions test_current_protocol \
  test_offline_scoring test_final_flow

"$OURS_CHECK_PYTHON" -B -m unittest discover \
  -s scripts/ours/tests -p 'test_*.py'
```

相关测试通过后只跑一次完整回归；后续仅在新修改或失败需要时重跑。记录实际总数、skip、失败、解释器与源码身份。历史 346 项通过不能代替本轮验证，也不要求修改后仍正好 346 项。

环境缺依赖时完成可执行的测试，明确列出未执行项及真实错误；不删测试、不伪造服务器目录、不修改正式配置制造通过。

## 10. 性能与真实运行验收

### 10.1 确定性 CPU 对照

扩展现有 `scripts/ours/benchmark_r2_cpu.py`，保留同一 benchmark driver 和同一不可变 fixture 字节，对修改前后源码在独立进程中运行。新增 W0 无 effect、轻量 A12 构包、按 operation/entry 读取和完整 A4 源码覆盖场景。

旧版本没有原生 reader 时，读材料对照使用旧版本已经存在的等价公开加载路径；标注“native 不支持”，不能给旧版本调用不存在的新 API，也不能为兼容测试去修改旧科学实现。

```bash
# 先将以下变量设为实际绝对路径，两个 ROOT 均指向各版本的 My_Project。
# OURS_CPU_RUN 使用数据盘的新目录；不复用历史实验输出。
OURS_BENCH_DRIVER="$OURS_AFTER_ROOT/scripts/ours/benchmark_r2_cpu.py"

"$OURS_CHECK_PYTHON" -B "$OURS_BENCH_DRIVER" \
  --source-root "$OURS_AFTER_ROOT" --fixture "$OURS_CPU_RUN/fixture"
"$OURS_CHECK_PYTHON" -B "$OURS_BENCH_DRIVER" \
  --source-root "$OURS_BEFORE_ROOT" --fixture "$OURS_CPU_RUN/fixture" \
  --output "$OURS_CPU_RUN/before"
"$OURS_CHECK_PYTHON" -B "$OURS_BENCH_DRIVER" \
  --source-root "$OURS_AFTER_ROOT" --fixture "$OURS_CPU_RUN/fixture" \
  --output "$OURS_CPU_RUN/after"
```

沿用现有 5 次采样，报告中位数及范围，并记录冷热缓存。至少输出：构包耗时、实际读字节、原始 payload 解码/读取数、初始 inputs 字节、brief 字符数、只读往返数、prepare worker 数、正式 case 与来源身份、完整代码/接口/错误证据覆盖。

通过条件：A12 不再在问题选择前解码/挂载全量无关原始附件；诊断读取不触发 prepare；相同正式声明下科学案例身份不因阅读方式改变；A4 完整程序没有遗漏。不能单纯以包更小判定通过。

区分两种身份比较：T03 检查同一实现、同一签发阶段中，不同阅读行为不得改变 preparation_version 和案例；跨修改前后版本时，`preparation_revision()` 会绑定 `context_index.py` 等源码，版本 hash 因正确的运行时修订而变化是正常的。跨版本对照比较原始源条目、提取出的输入、采样/分类/评分语义和覆盖；记录新旧版本身份，不删除 revision 绑定来追求 hash 相等。

### 10.2 真实模型与 GPU 验收

从最新报告的 `evidence/launch/process.json`、实际配置和 manifest 获取原部署路径、模型、服务、Fix 源及资源。使用同一 task_15、1 内轮/1 外轮的已确认验收配置，保留原 seed、worker/GPU、超时和服务参数；不要借本轮修改跑成更大的实验或换一组容易成功的 seed。

在原环境具备解释器、模型入口、视觉服务和资源时执行现有正式入口：

```bash
bash scripts/benchmark.sh plan --architecture ours \
  --config "$OURS_ACCEPT_CONFIG" --tasks task_15 \
  --ours-fix-source "$OURS_FIX_SOURCE"

bash scripts/benchmark.sh check --architecture ours \
  --config "$OURS_ACCEPT_CONFIG" --tasks task_15 \
  --ours-fix-source "$OURS_FIX_SOURCE"

bash scripts/ours/start_ours_campaign.sh \
  --config "$OURS_ACCEPT_CONFIG" --tasks task_15 \
  --ours-fix-source "$OURS_FIX_SOURCE" \
  --output "$OURS_ACCEPT_RUN"
```

变量必须来自实际存在的配置与源；输出指向新的数据盘目录。现有 plan/check 不通过时修复本轮引入的问题；缺少外部环境时记录阻塞，不用 mock 代替正式运行结论。不要覆盖/续接旧完成实验，不自动发布、合并或推送代码。

复核 A12/A3/A4/A5、开发执行矩阵、池更新、冻结、validation、held-out 与清理的完整收据；候选数和实际正式 case 数可能因模型选择变化，必须报告，不能掩盖。

### 10.3 必须记录的运行指标

复用现有原生收据及报告构建流程，不让业务 Agent 写统计报告，不新增一套计费口径。按 response_id 去重，记录：

| 类别 | 指标 |
|---|---|
| 模型 | 各阶段响应数、输入总量、缓存命中/未命中、输出、输出中的 reasoning、压缩次数、完成状态 |
| 工具 | packet_read、Bash、prepare_cases、self_test 分别次数；有效材料查询与同一查询续页分开；读取/返回字节 |
| 工作节奏 | A12 首次问题声明、首次 prepare 的响应位置；A4 首次写程序、第一次完整集合检查、最终交付的位置 |
| 重复工作 | 已注入事实的重复全文读取、压缩后重新扫目录、首次完整检查后追加候选、自建替代检查 |
| 检查成本 | self_test 宿主墙钟时间、缓存命中、实际错误与修复；不把模型全历史输入归给 CPU 检查器 |
| 完整性 | 所有应交付文件、最终字节收据、正式 case 覆盖、真实执行完整性、阶段原预算是否保持 |
| 效果 | 开发/validation/held-out 成功率与样本数；工具实际调用、输出质量和执行效果分开 |

本轮不承诺固定 token 下降比例。完整代码提前进入上下文可能增大第一轮输入；验收目标是减少无效往返与返工，同时保持交付和科学边界。真实模型会生成不同策略，不能把不等价的 case 数/候选数/结果包装成严格因果节省。

## 11. 实施顺序与最终交付

按以下顺序推进，每一步完成对应小范围验证后进入下一步：

1. 记录基线、未提交改动、测试环境；核实当前函数与既有修复。
2. 实现公共事实摘要、context 公开目录和轻量 A12 包，保持正式 ContextIndex 与 sampler 不变。
3. 实现显式根目录 reader、case loader 分离、native packet_read 与两个后端接线；先通过身份/权限/并发/分页测试。
4. 将 A12 提示与材料顺序切到“问题意向后取材”；验证首次成功 prepare 冻结和科学 case 不受阅读影响。
5. 实现 A4 完整当前源码与候选合同输入；取消默认全局附件铺开；改成设计、集中实现、合同检查交付。
6. 同步 common、A3、A5 工作流与真实 reader 示例，保留原机器协议。
7. 验证 self_test 收据、恢复与预算；完成相关测试、一次完整 CPU 回归和确定性性能对照。
8. 在实际资源具备时完成既定真实验收；否则明确列出阻塞和未验证部分，不宣称效果已确认。
9. 更新唯一主文档对应章节和验收状态，检查 diff，交付文件/函数变更与验证结果。

最终给用户的完成说明必须包含：

- 实际修改的文件/函数及形成的 A12/A4 新链路。
- 原生 packet_read 的可运行参数示例及权限边界。
- 已通过、失败、跳过和未执行的验证项目；真实运行路径与源码身份。
- 原始正式采样、评分、冻结、预算、A5 维护等边界是否保持。
- 实测 token/调用/耗时变化与对应样本数；没有真实测量就明确“尚未测得”，不能填预估收益。

完成标准是代码、提示词、材料入口和验收一起落地。不能只改提示词；也不能只注册一个工具、留下初始全量材料和无效示例继续让 Agent 自行探索。
