# Aspire 单 skill 长耗时复核（2026-09-29）

结论：用户观察到的低效多轮推理真实存在。主要是 Actor 内部工具回合过多、部分回合长时间重复规划，再叠加工具适配错误、累计上下文成本和逐件产物恢复。没有证据把主要成本归为网络重试、模型准入排队或控制器反复重启整个任务。也不能把原版 ASPIRE 理解为一次裸模型请求就生成全部结果。

本次只新增此审计目录，未修改运行代码、配置和历史评测产物，未启动模型或仿真。

## 范围与证据口径

- 最新相关运行：`outputs/aspire24_full_wave6_20260927_230239`，按已保存停止审计冻结于北京时间 2026-09-29 17:51:22。第一、二波完成，第三波中断。控制器 JSON 顶层仍为 `running`，不能把该旧状态字段当成进程仍在运行的证据。
- 第二波墙钟：09-28 20:51:44 至 09-29 09:17:36，约 **12.43 小时**，含波末技能库整理。第一波约 21.79 小时，存在更多修复/恢复，不作为纯性能基准。
- 独立重新读取第二波六个任务的 `agent-invocations/*/turn_*/invocation.json`、`response.json`、`response.events.jsonl`。不扫描重复的 session-history 副本、不累计 workspace 内证据副本、不纳入归档废弃尝试。
- 复算命令：`python audits/aspire_latency_20260929/recompute.py`。输出为本目录 `metrics.json`，逐次 invocation 保留相对证据路径。
- 阶段墙钟分解沿用并核对本次运行原有 `monitoring/stage-timing-audit-stopped-20260929.md`；API 次数、tokens、工具错误及下述样本来自本次直接复算。

## 1. 慢在哪里

|范围|API 请求|其中压缩|请求累计分钟|输出 tokens（含思考）|其中思考 tokens|
|---|---:|---:|---:|---:|---:|
|第二波六任务，所有 Agent 阶段|4072|155|2500.03|5,398,959|3,039,021|
|其中 EvoSearch 阶段|3185|126|1866.44|4,031,141|2,181,936|
|task_23 第一代候选生成，单次 Actor invocation|78|3|70.45|154,385|90,106|

这些分钟是跨并行任务累加，**不是整波墙钟**。输出 tokens 已包含思考，二者不能相加。

第二波最后完成任务 `task_11_open_drawerB1` 的 Agent 阶段约 592.57 分钟，仿真回放约 99.08 分钟。其 API 请求累计 587.48 分钟，与 Agent 阶段墙钟接近。故优化仿真不能解决这个任务的主要耗时。

第二波所有 task API 调用记录中的准入排队累计仅 22.60 秒；这是客户端记录的 admission 等待，不包括无法从日志进一步拆分的服务端排队/预填充。全部请求中 4050 次 completed、21 次 error、1 次 truncated。最慢生成样本 78 次全部 completed，因此其 70 分钟并非大量网络失败重试造成。

## 2. 单次调用内部确实反复规划、编辑

样本目录：
`outputs/aspire24_full_wave6_20260927_230239/aspire/waves/02_wave_02/campaign/children/task_11_open_drawerB1/tasks/task_11_open_drawerB1/development/agent-invocations/evosearch-generation/turn_002/`

- 本次 invocation 是同一 EvoSearch Actor 会话的延续：`resume=true`，不是每次工具返回就创建新 Actor。
- 第 1 次 API：246.81 秒，8189 思考 tokens，最后只发出检查输出目录和 baseline hash 的 Bash 调用。
- 第 2 次 API：235.82 秒，8190 思考 tokens，最后只发出创建 8 个目录并复制 baseline 的 Bash 调用。中间工具返回仅提供目录/hash 信息，模型却再次展开完整候选与几何规划。
- 共 8 次主请求达到至少 8000 思考 tokens，占 **35.88 分钟，即该 invocation 请求时间的约 51%**。
- 122 次工具操作：69 次 edit_file、34 次 Bash、11 次 write_file、8 次 read_file。`candidate_E/code.py` 被 edit_file 尝试编辑 24 次，D 被编辑 20 次；包含失败编辑，不能全部算成有效变更。
- 原始 assistant/message 显示 D/E 的接触方向、夹爪朝向、hook/夹持方案被多次重新推导和替换。模型确实在几何假设上反复推翻方案，而非已经完成后被同一个 HTTP 请求机械重放。

因此，“频繁读文件”是表象之一。此样本更显著的是**长思考后只执行小动作、缺少新仿真证据时仍反复重设计、修改粒度太碎**。8 次长请求的时间是已发生的成本，不能据此承诺简单降低 thinking budget 就能等量提速且保持质量。

## 3. 已确认的实现问题与放大机制

### A. unbounded 开关同时拆掉四层限制

当前调用链仍可直接核对：

- `scripts/aspire/run_aspire_campaign.py:266`：`agent_budget()` 在 unbounded 模式返回 `2**53-1`，忽略 YAML 中角色的 65536。
- 同文件 `:282`：`agent_timeout()` 返回 0。
- 同文件 `:1687`：`_agent_turn()` 设置 `DSH_REQUEST_TIMEOUT_SECONDS="0"`，并移除 report deadline。
- `robolab/benchmark/harness_runtime.mjs:103`：剩余累计预算变成 Infinity；`:105`：不再应用 64 次主请求保护；`:153` 附近 admission 回调在 unbounded 下直接返回 0，不安装正常请求时限。
- `robolab/benchmark/deepseek_harness_agent.py:245` 附近再次把 request_timeout_ms 置零。

日志并非只记录错误配置：样本 invocation 的真实 `timeout_seconds=0`、`max_output_tokens=9007199254740991`；样本出现 322、309、349 秒请求，第二波总共 29 次请求超过配置表中的 300 秒。

这不是无限单次输出：每次 completion 仍有 20480 上限，thinking 仍有 8192 上限。被取消的是单次 invocation 的累计约束和请求超时。诊断模式是显式选择，不能把“无时间限制”本身称为意外；工程问题在于它将多个独立限制绑在一起。它解释了为什么低效循环能一直持续，但不独自解释模型为什么进入循环。

### B. 工具参数与错误状态跨 Harness 适配不完整

第二波 EvoSearch 3947 次工具调用中，306 个工具正文返回 `ok:false`：

|原因|次数|
|---|---:|
|Bash 非零退出|160|
|KeyError: replace_all|91|
|old_text was not found|29|
|图片缺失或超限|14|
|其余路径/参数/大小等|12|

不能把所有 Bash 非零都叫框架 bug，例如 grep 无匹配也可能非零。但 `replace_all` 缺失是稳定的工具契约问题。

`openai_workspace_agent.py:563` 直接访问 `arguments["replace_all"]`；schema 将其列为 required，但生产轨迹证明缺失参数仍进入了执行器。`harness_runtime.mjs:56` 直接注册包装工具，未使用已安装 dsh 的 `defineTool()` 参数校验包装，不能指望原 OpenAI 工具上的 strict 标志自动生效。

更隐蔽的是：`execute_workspace_tool()` 在 `openai_workspace_agent.py:623` 捕获所有异常并转成 JSON 字符串；runtime `:67` 再无条件将字符串当正常文本返回。**这 306 个失败结果在 Harness 的 tool/result 中全部是 `isError:false`**。模型仍能从正文读到错误，但结构化错误信号丢失，后续恢复只能依赖模型自行判断。

离线用实际评测 Python、临时 workspace 复现：同一次 edit_file 缺少 replace_all 返回 `KeyError`；显式传 `false` 正常替换。没有调用模型或修改历史产物。

建议：在适配边界统一参数校验；对唯一匹配的 edit 缺省使用安全的 false，保留多匹配拒绝；把执行错误传播为真正的 Harness 工具错误，不仅是一段成功返回的文本。错误状态修复本身不会自动终止 Agent，也不等于能消除全部重复推理。

### C. 可批量修复的候选元数据错误被串行交给模型

`run_aspire_campaign.py:4712` 只报告 `invalid_existing[0]` 的错误，`:4726` 在后续恢复取 `missing[:1]`，并明确要求只修一个候选。可乐任务第 3 代有 8 次额外恢复 invocation，合计约 11.53 分钟，主要是 identity/iteration 等产物校验。

这里存在确定性的额外调用放大：同一批候选的完整校验列表本可一次给出。候选目录名/iteration 的明确身份字段还可由控制器写入并验证；hypothesis、primary_change 等研究内容仍由 Actor 负责。不能擅自修复候选策略或改变父代语义。

### D. 长思考保留、长分析文档和压缩形成额外循环成本

`harness_transport.mjs:26` 在 wire 上启用并保留 thinking；`deepseek_harness_agent.py:165` 配置 0.68 上下文压缩阈值、保留 16000 tokens、压缩输出上限 8192。样本前两次输入从 45846 增至 54220，与上一轮长输出进入历史一致，不支持“没有把上下文传回去”的猜测。

第二波 155 次 compaction 本身累计 274.25 分钟，约占请求累计耗时 11%。task_23 的每代初析快照从 35,183 → 61,635 → 94,823 → 126,867 字节，最终 task_analysis 达 140,918 字节/1959 行。

原版也要求读 task_analysis 和维护迭代日志，所以文档增长不是单独的 bug。当前要求每代完整 leaderboard、每候选 verdict、失败聚类、跨轮 top3 等（campaign `:4430`），再叠加历史思考和原始工具输出，增加重读、分页和压缩的成本。保留思考可能影响模型正确使用工具，不能未经同输入对照就直接关闭；它应被视为需要消融的放大项。

### E. 诊断工作太多交给模型现场写程序

可乐第 3 代回放后分析 `evosearch-analysis/turn_018` 用时 49.47 分钟/83 次 API，89 次工具中有 61 次 Bash 和 25 次 read_image。出现深度数组形状、矩阵维度、文件路径、索引等错误，Actor 正在开发并调试离线分析脚本。

当前并非完全缺少结构化证据：已有 compact trace、keyframes、catalog、fact index。问题是回放后 prompt 直接强调 operation manifests/camera observations（campaign `:4500`），缺少面向“本代失败机制”的稳定跨候选诊断入口。原版有 `analyze_evosearch_traces.py --summary-only`；环境适配后需要对应的 Lift2 信号汇总，而非让 Actor 每代重复学习和处理 RGB-D 文件格式。

## 4. 与原版到底差在哪

参考仓库内 `policies/ASPIRE/aspire/sim/.claude/libero/evosearch/subagent-prompt.md` 和 `skills/evosearch-iteration.md`：

|方面|原版文本|当前运行|判断|
|---|---|---|---|
|一次 Actor 调用|带 Bash/Read/Write/Edit/Glob/Grep 的多轮 Actor|Qwen 经 dsh workspace tools 多轮执行|原版本来就不是单次裸 completion|
|演化主体|8 候选、共同分析、评估、更新日志、再迭代|仍有这些阶段，且 Actor 会话被恢复|没有证据说演化主体完全被替换|
|模型与工具运行环境|Claude Code 工作流，提示要求高能力模型|Qwen3.8-27B + 自建 Python/JS 工具桥|工具契约和推理收敛不能由算法对齐自动保证|
|证据诊断|明确的 analyze_evosearch_traces 汇总入口|通用 evidence 文件和现场脚本较多|存在适配缺口|
|迭代停止|LIBERO 模板 ≥80% 或 5 代|本次配置精确 4 代，100% 也继续|明确实验协议差异，不应当作未知调用 bug 擅改|
|产物修复|没有本地这段 missing[:1] 恢复链|多个坏 manifest 逐候选发起恢复|适配层确定性额外往返|

原版模板也要求每轮读取分析、读失败关键帧、诊断全部候选、按需读技能。禁止读文件或强制所有阶段一次 HTTP 请求，都会改变原流程。正确目标是一次受控 Actor 阶段完成明确交付，只做有证据价值的必要工具往返。

来源限制：`audits/SOURCE_BASELINE.md` 中记录的外部 `/home/lyt/benchmark_new/ASPIRE` 当前为空目录，无法在该路径取得标注的 7ba73d3 原始 checkout。本次使用 vendored 原版协议文本，不把父目录 Git 的 HEAD 冒充外部 ASPIRE 版本，也没有原版同模型、同任务的耗时实测。不能据此断言“原版只要 1 次/10 次调用”或量化倍数差。

## 5. 建议修复顺序与验收

1. 先修工具契约和错误状态，批量反馈全部产物校验错误。这些不需要改变候选数、代数、seed 或成功标准。
2. 把每请求时限、每阶段时限、累计输出、工具回合、连续无进展次数独立配置。诊断模式可以放宽其中某项，但应记录各项有效值。限制是兜底，不能代替修复低效行为。
3. 控制器预先生成跨候选/seed 的紧凑失败摘要和规范化观察信息，附具体证据路径；Actor 按未解决的问题下钻。明确假设尚未验证时交给既定候选评估，避免在没有新证据的情况下反复改完整策略。
4. 保留一次完整种群规划，鼓励一次批量落盘和统一语法/产物校验；将当前结论与历史迭代日志分开，回放后只追加该回放解答的新事实。
5. 最后用冻结的阶段输入分别对照 thinking budget、历史 thinking 保留及上下文策略。不能用全场重跑同时改所有因素来归因。

最小验收覆盖两个真实阶段：task_23 G1 生成、task_05 G3 回放后分析。比较正确交付率、工具错误、重复读取/修改、API 次数、thinking/output tokens、压缩次数和总耗时；策略质量还需既定开发回放验证。严禁以漏掉候选、少读必要证据、减少固定代数或访问未见 seed 换取表面提速。

尚未做模型消融或重新评测，因此这里没有宣称某项修改已经带来具体加速或成功率改善。
