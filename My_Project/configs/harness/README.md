# Harness 部署与请求契约

本文的 Qwen 参数、依赖修复和 tokenize 行为仅适用于 harness_qwen profile。Ours 当前默认 codex_deepseek，Harness 是可选后端；统一选择、密钥及参数差异见根目录 README。两个后端由 model_runtime.py 分派，共用 model_policy.py 的阶段预算与交付检查。Codex 不加载 Harness 插件或 Qwen 请求字段。

当前 Harness 文件、图片、搜索、Bash 和后台任务均由官方 0.1.5-rc.2 工具包执行，入口为 `harness_native_tools.py/.mjs`。模型与 API 会话留在外侧；每个工作区复用一个无密钥、无主机网络的隔离执行器。只读根、只读输入/公开引用、可写 outputs/（Coordinator 为 working/）、独立任务 /tmp、私有 PID/network/IPC 命名空间和能力清零共同限制权限。原生工具 `read/read_image/write/edit/glob/grep/bash/job_output/job_list/job_kill` 取代 Harness 原先的自建八工具；Codex 当前仍用原共享工具。阶段预算和机器人 API 白名单不因此改变。

外层根目录及未发布路径均不可写，避免仅 chroot 后路径骨架仍可写；不叠加会阻止原生原子写入的 Landlock ABI1。新增或撤回公开引用、替换单文件引用 inode 时刷新工作区挂载；有运行中的后台命令时先通过 job_output/job_kill 处理它，job 控制仍可用。阶段结束取消所有作业并回收执行器。无隔离机制失败时的裸跑回退。旧 Harness 历史不会静默改换工具。用户明确要求原生工具续跑已中断的 ASPIRE Evo 时，可先执行 `scripts/maintenance/migrate_harness_workspace_tools.py` 的审查／应用流程，保留同任务 SDK 历史、原响应、已用及剩余预算；冻结配置仅在完整迁移审计记录匹配时允许该工具后端变化，其他方法／seed变化仍拒绝。迁移后的首个恢复 turn 明确说明新工具名称，历史记录不改写；其他模型／身份切换仍需新实验。

显式选择 Harness 时使用 `configs/models/harness_qwen.yaml`（通用 `configs/benchmark/default.yaml` 仍选择它）：`delivery_mode: progressive`、Qwen low、thinking 4096、temperature 1、普通请求总输出 20480、上下文 131072。这些 Qwen 参数仅适用于 Harness；Ours Codex 的实际 applied/enforced 状态见唯一 Ours 规范 §1.5。原总硬截止 50 分钟不变；progressive 取消 30 分钟工具与工作方式切换，只在开始及剩余 15% 时提醒，压缩后恢复任务要求，声明了交付修订的方法可在原剩余预算内反馈错误；Ours 不启用交付修订。原八工具、任务沙箱和验证能力保留到硬截止，legacy 只保留为历史解释，不再允许新运行选择。Ours 的方法与验收以[唯一目标文档](../../OURS_IMPLEMENTATION_PLAN_new.md)为准。以下旧实现的历史验收索引为 `/data-training/lyt/outputs/qwen_shared_delivery_20261022/acceptance.json`；阶段交付与数学检查不等于完整任务成功率。下文历史 30＋20 限制与收尾 4096 描述只适用于 legacy。

共享environment固定保留思考、system工作区规则及实际tokenizer reasoning normalization，避免旧实验shell配置污染。progressive不加载头尾工具结果裁剪插件；原始结果能进入摘要，自动压缩仍存在且可能遗漏信息。分页读取及大输出文件仍有效。摘要沿用low／4096／14336。显式`DSH_QWEN_THINKING_BUDGET=0`仅省略独立思考上限，仍开启thinking；不是当前共享默认。真实模型诊断与受控测试分开记录，不承诺任意复杂任务固定时间内正确完成。

当前本地默认模型端口18020..18023通过SSH映射node4的8010..8013，分别使用GPU0/3/4/5，至少为其他用户留出三张卡（本实验不占用）。SSH连接需存活。四实例使用同一权重、131072上下文，移除enforce-eager以启用torch.compile/CUDA Graph；当前未启用MTP。当前启动记录与缓存路径见`configs/qwen/deployment.json`的`current_node4_deployment`；原优化对照记录在node4的`/data-training/lyt/outputs/qwen_graph_optimization_20261029/`。后文六实例、ecloud与MTP描述属于历史部署，不代表当前node4服务。

正式入口从 benchmark 配置构造 `benchmark` 请求池。当前默认四副本、每副本四个在途请求，会话亲和性开启；端点以配置为准。不自动探测、更换或部署模型。

模型调用共用 `model_policy.model_request_policy`：默认 `model.time_budget.stage_seconds=3000`，整阶段连续运行，不再划分分析／收尾或按时间收紧工具权限；普通请求 thinking 4096，总输出容量仍为 20480、上下文声明 131072。ASPIRE 阶段会话、Ours 阶段调用和 CAP-X 独立 completion 均经过这个入口。各方法只声明任务指导、文件范围与交付物，不决定另一套模型预算。CAP-X 原有较短的请求和轮次限制继续生效，公共 50 分钟只是最大上限。简单调用可以立即返回，不增加为了收尾而进行的模型调用，也不改变其原始系统/文本/图片输入和输出格式。旧 40 次计数控制、预留请求、最后一次 report-only 执行分支已删除。2026-11-03 起两段预算配置拒收，旧实验不得通过修改配置重置余额；公共 `BudgetHandle` 保存业务调用与局部修复共用余额及原 job 身份，已预留 job 在 resume 时查询／接回，不重复派发。该接口已接入 Ours 新控制器；Ours 实现验收及正式实验边界见其[唯一规范](../../OURS_IMPLEMENTATION_PLAN_new.md)。请求次数仅作为 request_usage 统计；显式旧计数配置会报配置错误，不会启用第二套链路。

Qwen 原生请求使用 chat-template 的 enable_thinking/preserve_thinking/reasoning_effort 和顶层 thinking_token_budget；传输层不在 fetch 中改写 JSON。`reasoning_effort` 由原生 `thinking.effort` 变量映射，并在 thinking 关闭时省略。当前运行不按阶段时间切换thinking，旧legacy切换仅为历史行为，新运行拒收两段配置。阶段结束或下个阶段开始不会继承旧的低 thinking 覆盖。

连接失败由 Harness 原生 normal 策略处理，最多五次重试。压缩保留原生 80% 阈值、最近 16% 原文。按 2026-10-03 用户批准的后续修复方案，摘要明确使用 `reasoningEffort=low`、单次 `thinkingTokenBudget=4096`、总输出 `maxTokens=14336`；总输出包含思考和正文，预算预留的正文容量为 10240，实际是否用尽需看响应。普通 Agent 现在也使用标准 low/4096；普通请求总输出仍为 20480，摘要不增加独立的阶段时间额度。收尾时摘要 thinking 也受 4096 上限约束，原有 low effort、输出容量、触发阈值和保留比例不变。

摘要参数由 compaction 的原生策略传给原生 LLM/provider。`thinkingTokenBudget` 是本次请求的预算，覆盖 provider 的 effort 预算表；没有另建摘要 provider，也不在 fetch 中改写请求。provider 未指定 effort 的辅助请求仍默认关闭 thinking；摘要已显式指定 low，不再走这个默认值。摘要禁止工具调用，私有思考文本不作为 checkpoint 回注。原生摘要指令和超限选区继续保留已批准的修复，预算计算使用这次的总输出容量，不追加外围重试。

缺 usage 记为未知；工具执行失败进入原生错误结果，不能标成成功。精确编辑零匹配或多匹配时返回目标路径、匹配数、`changed=false`，并附带当前文件开头最多 4096 字符的原文、截断标记和总字符数。短文件可直接据此纠正，不必另花一次请求重读；长文件的相关内容不在预览中时仍需读取相应段落。预览在原有路径和写权限检查之后产生，保持文件不变，不模糊匹配、不自动改写。摘要指令要求保留最近成功修改与未解决的失败操作，避免用历史计划推测当前原文；运行层恢复真实预算和当前权限，文件原文仍以直接读取为准。

公共运行层按有效阶段墙钟计入模型、摘要及工具执行；模型准入排队和恢复期间行政停机由持久化时钟扣除，同阶段恢复沿用原余额和job身份，不重置预算；下一业务阶段才新建预算。`AgentSession` 读取模型配置；独立 completion 经规范环境变量 `HARNESS_MODEL_POLICY` 传入同一配置，没有方法专属默认。仅 legacy 的限制收尾只允许 Read/Write/Edit/Move/Copy，读当前方法声明的指导、结果和交付物，写当前交付物；Bash、搜索、原始 trace、图片、数组和 scratch 查询被禁止，已有后台 Bash 作业会停止。多个独立文件操作可以在同一次模型请求中提交，依赖前次结果的操作仍须等待确认。

legacy 首次、切换及压缩后提供完整预算、文件范围和阶段指导；正常阶段明确预告收尾时 scratch/Bash 等会停用，草稿应提前保存在交付目录。其余请求只补充剩余时间，避免反复累积同一长提示。输入超限恢复即使没有请求次数上限，也按压缩事件恢复当前指导，不依赖剩余次数变化。方法可以把其阶段指导明确要求更新的复用交付物声明为 `required_updates`；运行层在阶段开始时记录这些文件的内容指纹，收尾时把仍与阶段开始相同的文件列为未更新，但不执行代码或判断策略质量。ASPIRE 对每轮都要求更新的 `outputs/task_analysis.md` 使用这项声明；未声明的通用调用、CAP-X 或 ours 文件不会被强迫改写。声明了 required_files 等交付约束的方法可在模型提前结束时，在同一会话及剩余预算内修正文件缺失、未更新和语法问题；Ours 阶段调用不声明该自动修订通道，交付后直接由方法控制器验收并推进。不执行策略质量门禁。独立 completion 不进入文件修补循环。到期取消生成并记录 `stage_time_exhausted`，不自动延长时间；只有本阶段实际发布且通过原结构检查的交付物可走既定文件兜底，不能把旧文件或占位稿冒充完成。公共截止在 CAP-X 包装器中仍映射为 TimeoutError，不误当成新的致命异常；其更短准入后计时器及原轮次控制继续生效；公共阶段时钟排除模型准入排队时间。

历史 30＋20 分钟、8192→2048 切换的实测记录见 `outputs/model_budget_30_20_20261009/comparison.json`。切换、截止、会话隔离和简单调用格式已验证，但不能保证按时完整交付：杯子入柜两种预算都在 20 分钟收尾压力测试中超时；一次连续 30＋20 测试的 2048 组也耗尽 50 分钟。该连续测试早于最终提示、摘要上限和编辑反馈修订，不能当作最终版本的完整阶段验证。导航候选回放有成功样本，也有符合其预期失败条件的失败假设；不能据此证明降低 thinking 一定损害实现质量，或完全不影响质量。下方 20＋25 和 30＋15 为历史测试，不能当作当前 30＋20 的质量证明。无论语法检查还是按时交齐文件，都不等于候选策略正确。

当前 progressive 顺序：公共模型配置 → 持久化阶段截止 → 全程 low/4096 与完整工具 → 完成或截止取消；不存在第 30 分钟的限制收尾切换。普通请求保留 20480 总输出容量，避免思考预算下降时挤占代码交付空间。ASPIRE/Ours 提供阶段材料和文件范围，CAP-X 保留简单回答格式和更短限制；不在 ASPIRE 方法内另设计数或时间策略。

## 当前安装依赖的源码修复

正式部署目录：项目内 `configs/harness/node_modules`。在项目根目录执行 `npm ci --prefix configs/harness --ignore-scripts --no-audit --no-fund`，现有 `scripts/deployment/setup_environment.sh` 也执行同一安装。

`native/coreutils/ls` 是 Ubuntu 官方 `coreutils 8.32-4.1ubuntu1.4` 包中未经修改的 Linux x86_64 GNU 可执行文件，来源、包哈希、文件哈希和许可证同目录保存。任务隔离层将它只读挂载到子进程命名空间的 `/usr/bin/ls`（`/bin` 别名也指向它），解决本机 `ls` 异常导致的 Bash 失败。主机二进制与系统安装均不修改；没有自制命令包装或运行时下载。部署时须携带这个项目内依赖，不能仅复制 Python 源码。原有任务文件权限保持不变。

`package-lock.json` 固定完整依赖树；`packages/` 保存六个修订后的 npm 构建包，包含上游许可证。`packages/manifest.json` 记录每个包的上游版本、归档 SHA-256 和所含文件 SHA-256。通过标准 npm 依赖及 overrides 安装，不在启动时覆盖文件；其他依赖沿用原安装锁定版本。

|包|版本|直接修改|
|---|---|---|
|`@deepseek-ai/dsh-agent-loop`|0.1.5-rc.2|输入超限等原生恢复重试前重新装配当前 prompt 和工具列表，再生成实际请求 header，避免跨过收尾边界后仍沿用旧工具快照。|
|`@deepseek-ai/dsh`|0.1.5-rc.2|运行时版本不变。|
|`@deepseek-ai/dsh-compaction-basic`|0.1.5-rc.2|`lib/index.js` 原生摘要指令明确 `config.maxTokens` 输出预算和完整收尾要求，按路径引用已有文件，保留继续任务必需信息；保留当前文件路径及最近成功/失败操作，明确失败编辑未改变文件、不猜测剩余请求数；区分用户指令、助手计划和观察，不将计划改写为用户要求，保留条件及阶段适用范围，不推演阶段或重算成绩；checkpoint 明确为可能有误的历史摘要，原指令和原始记录优先；按用户批准修复原生 overflow 选区，以模型窗口扣除摘要输出和指令预算，按原生 token-meter 选择完整且工具配对的历史前缀，未选后缀保留；新增显式摘要 reasoningEffort/thinkingTokenBudget 策略并传入原生 LLM；压缩阈值、保留比例和重试次数不变。|
|`@deepseek-ai/dsh-llm-pi-ai`|0.1.5-rc.2|传递调用配置的 `toolChoice`，`none` 时移除线上工具 schema；`lib/index.js` 的 streamIdleTimeoutMs 接受 0；0 时直接等待流迭代器，不创建 idle watchdog。`purpose=compaction` 时向 pi-ai 传 `toolChoice: "none"`，使实际请求明确禁止摘要生成工具调用；支持请求级 thinkingTokenBudget；普通 Agent 请求不变。|
|`@deepseek-ai/dsh-llm`|0.1.5-rc.2|原生调用配置增加 `toolChoice`，配置比较及持久化 header 识别其变化；`GenerateOptions` 类型声明新增请求级 thinkingTokenBudget；原生流接口不变。|
|`@earendil-works/pi-ai`|0.85.1|`toolChoice=none` 时不因历史工具消息补发非法的 `tools: []`；`dist/api/simple-options.js` 保留显式 options.maxTokens；只有未指定值时才应用默认容量推导，避免再次夹取用户配置。|
|`openai`|6.40.0|`client.js` 与 `client.mjs` 的 fetchWithTimeout 在 ms=0 时不创建 setTimeout；取消信号照常生效。|
|`undici`|8.10.2|未改源码；Harness 驱动使用原生 Agent 的 headersTimeout=0、bodyTimeout=0。|

源码修复落在依赖所属模块，再打包为可安装构建产物。已从这些包进行一次全新 `npm ci`，六个修订包全部文件与 manifest 一致；该临时安装验证记录已按用户 2026-10-04 的清理要求删除。后续修改依赖时必须重新生成对应包和 manifest，并验证全新安装，不能只改活动 node_modules。这项检查证明包内容可复现，不证明模型质量。

验证使用已安装真实 Harness 与本地受控 HTTP/SSE 服务，检查实际请求、工具错误、会话、压缩、重试和取消。它不调用部署模型，不能据此断言部署模型的任务质量或完整评测耗时。

## 部署端修复及历史预算验收

下列有日期的验证属于当时版本；20＋25、30＋15、限制收尾和四开发 seed 的记录均不是当前实验配置。progressive 当前不会限制收尾工具或切换 thinking。

2026-10-02 直接修订远端 `/root/data/lyt/conda_envs/qwen38/lib/python3.11/site-packages/vllm/entrypoints/openai/chat_completion/serving.py`：流式和非流式均只在底层正常 `stop` 时改报 `tool_calls`，不得覆盖 `length`。SHA-256 为 `5fb36dd827f4d25e4910eea07de201a147c9980d300d316c20ff1f6e8171555f`。六副本按原 argv、环境、GPU 和模型配置重启；没有在本地 provider 猜测结束原因。

2026-10-02 的实际部署验证覆盖六端口各四种请求（流式/非流式 × 截断/完整工具调用），24 项通过。修前同一 128 token 截断请求错误返回 `tool_calls`，修后返回 `length`，完整调用仍返回 `tool_calls`。该临时请求验证记录已按用户 2026-10-04 的清理要求删除。2026-10-04 起，这份修订源码及 thinking budget 的原生修订一起保存到 `configs/qwen/vllm/`，对应版本、来源和校验值见 `configs/qwen/manifest.json`。

远端 Qwen 的完整依赖闭包固定在 `requirements/qwen-runtime.txt`，包括传递依赖所请求的 extras，共 195 个已部署版本、210 个匹配 Python 3.11/Linux x86_64 的发布 wheel 哈希。pip 原生 `--require-hashes` 和 `--only-binary` 固定安装产物。发布源可用性及实际平台匹配已核查，远端真实 pip 的离线 dry-run 确认当前环境满足整个闭包；这不等于已做一次全新完整环境安装。

`scripts/deployment/setup_remote_environment.sh [感知环境名] [Qwen环境名]` 分别安装感知环境和 Qwen 环境，默认后者为 `qwen38`，在安装阶段将四份修订源码放回 vLLM 原模块。评测启动不覆盖依赖。`configs/qwen/deployment.json` 保留旧ecloud六实例部署记录，其MTP默认要求与本次node4实际未启用MTP的处理仍待用户确认。当前node4部署以本节开头及实验启动记录为准，不从历史记录自动重启服务。

历史ecloud六副本使用 V2 Model Runner。修订让 GPU 的冷扫描、增量扫描、推测解码以及旧 CPU 预算路径都识别 Qwen 的 `<tool_call>` 隐式思考结束；工具参数不再继续消耗 thinking budget。强制结束仍输出原来的 `</think>`，没有改普通推理预算、采样或 MTP 参数。前后验证的临时产物已按用户 2026-10-04 的清理要求删除；此处保留历史说明，不能由源码存在直接推定活动副本已更新。

Actor 的 Bash、文本及图片工具共用任务文件边界，Shell 另有独立进程、网络及 IPC 命名空间，仿真只经任务专属开发回放 socket 请求。作业私有 `/dev/shm` 支持 Python 多进程队列、信号量与共享内存，既不暴露主机共享内存，也不让普通多进程因缺少运行时目录而失败。后台任务通过现有 Bash 工具的 `stop_pid` 停止；运行层只接受本工作区已登记的任务，不接受任意主机 PID。任务结束或取消仍会清理其子进程和临时挂载目录。

共享文件工具 `move_file` 可在当前可写交付路径之间移动文件，保持内容不变，不覆盖已有目标，不移动目录或只读输入。仅 legacy 限制收尾禁止 Bash、搜索、原始证据和 scratch。若文件误占了交付目录名，Agent 可先把它移动到另一允许的交付文件路径，再移动到正确的嵌套文件名；每一步仍消耗原有工具请求预算，不由评测端自动修正产物。

仅 legacy 的收尾限制同时作用于实际模型工具 schema：通过原生 prompt 装配入口只公开 read/write/edit，执行层继续限制到该阶段声明的文件路径。原生恢复跨入收尾时重发当前预算与阶段指导；下一阶段恢复完整工具，不改历史工具消息。

以下是旧共享工具（现用于 Codex 与历史 Harness 运行）的行为，不是当前 Harness 原生工具：`copy_file` 从当前允许读取的普通文件复制到新的可写交付文件，不覆盖已有目标，最终文件独立于源文件；收尾仍使用同一读写边界。可选 `edits` 由模型明确提供，沿用 `edit_file` 的精确匹配规则，按顺序在内存中应用；全部成功后才发布目标文件。任意编辑失败均不创建目标，返回失败位置、匹配数量和未修改源文件的有限预览，模型自行纠正。省略 `edits` 或提供空列表保留原样复制，不强迫原版基线发生修改。工具只报告已应用的文件操作，不判断策略质量，也不代替 Agent 选择父代或生成修改。

2026-10-09 的 30＋15 分钟验证尚未达到正式启用条件：三个真实首代生成分别用时约 22.8、29.4、31.6 分钟并交齐文件，但独立 15 分钟收尾复测出现仅复制父代而未落实逻辑修改，以及到期未正常结束的情况。当时未启用候选时间预算；该轮结果见 `outputs/aspire_time_budget_validation_20261009/144316/summary.json`。收尾边界会限制工具和后续请求，不在第 30 分钟重启已在进行的模型请求；第 45 分钟截止会取消尚未完成的请求。文件机械检查通过不代表候选语义要求完成。

收尾提示要求在阶段全过程落实并保存当前任务要求，避免最后才开始写文件；不把文件存在或注释变化当作实现完成。允许一次请求提交多个独立文件操作，不规定候选必须逐个生成，不改变原版阶段、父代、候选数量或回放规则。代码差异审查仅用于离线验证，没有加入自动语义门禁、评审模型、自动补候选或额外预算。

输出达到单次 token 上限后的原生续写仍使用同一会话、原预算和原权限。续写提示明确截断调用未执行，要求缩小提交、避免重复已完成分析，通过精确编辑复用已有文本，不原样重发相同的超长响应；没有新增重试层或扩大模型输出容量。

原子复制编辑修订的验证见 `outputs/aspire_time_budget_validation_20261009/144316/atomic_copy_summary.json`：文件工具、原计数/收尾机制和实际 Qwen 的编辑错误、截断恢复短场景通过；两次独立 15 分钟收尾仍超时，一次仅完成两份有逻辑变化的候选，另一次仍为八份父代副本。长测试启动早于最后的截断续写提示修订，因此不能算作该提示的长阶段验证。该轮之后仍未启用正式时间预算；后续选择依据见下文，始终不承诺固定时间完整交付。

共享 `model.closeout_thinking_token_budget` 仅保留为旧配置兼容字段，当前单阶段运行不使用限制收尾策略。普通请求与摘要沿用各自已配置的thinking／输出预算，均消耗原阶段余额。ASPIRE 的 Fix、Evo、findings、晋升及 Ours 均使用公共时间策略，CAP-X 独立调用也有公共最大上限；原有更短限制优先。

Python 文件的 write/edit/copy 操作成功保存后，在原工具结果中附带 `python_syntax` 编译诊断，不执行代码；语法不合法仍报告保存成功并给出行列和错误，由模型在原预算内纠正，不自动回滚或修改。阶段末的文件检查沿用相同的 Python 编译检查。编译通过不表示运行成功或候选质量合格。

2026-10-09 较早的对照曾选择 **20 分钟正常推理＋25 分钟限制收尾，收尾 thinking 2048**，总截止仍为 45 分钟。正常阶段可以提前完成；跨过 20 分钟时不打断进行中的请求，下一请求进入收尾，因此实际收尾时间可能少于 25 分钟。六次独立 15 分钟收尾只有一次正常交付，不能采用仅提醒并保留 15 分钟的方案。改为 25 分钟收尾并加入即时语法反馈后，困难任务的 8192、4096 两组均超时；2048 在开微波炉、杯子入柜、导航三项收尾测试分别用时 17.4、17.9、9.9 分钟并正常交付。后两轮测试同时调整了历史素材说明，跨轮不能解释为单一参数的因果对照。

两个实际首代连续生成测试分别用时 43.4、19.9 分钟，八份候选完整、可编译、冻结成功，首代 A 与 Fix 完全一致；43.4 分钟的一项经过真实收尾切换及原生压缩，19.9 分钟的一项提前完成，未触发收尾。困难样本仅剩约 98 秒余量。这些结果是当时 20＋25 配置的选择依据，不证明当前 30＋20 配置，也不证明六任务持续并发、全部五代或任意任务都能按时交付。超时仍如实失败，不自动采用残留文件。

实际开发回放另外覆盖两个任务各两份候选及一份同次基线，每份四 seed，共 24 次，执行均正常；关微波炉的两个候选各 3/4、基线 2/4，开微波炉均为 0/4。没有测试全部候选或 held-out，不能据此宣称成功率提高或没有质量损失。原生 HTTP 请求验证覆盖 thinking 实际传参、下一阶段恢复、压缩不继承覆盖、截止取消与权限；真实 Qwen 的语法错误恢复也已测试。汇总及每项原始记录见 `outputs/aspire_closeout_thinking_20261009/comparison.json`，未启动完整 24 任务评测。

历史共享工具 copy_file 的编辑字段错误分别返回 failed_edit_index、missing_fields、unexpected_fields，明确源文件未变、目标未创建，不再把多余字段笼统说成缺少 old_text/new_text。不丢弃未知字段、不自动修复模型参数；真实 Qwen 已验证收到此反馈后自行纠正。

独立 completion 不带文件工具，也不发送 `tool_choice=auto`。统一策略接入后曾在真实 Qwen 返回 400，已在原生请求构造处修正；六个真实实例上的 JSON、纯代码和图片回答（各覆盖正常及收尾预算）复测通过。受控 HTTP 测试同时检查实际请求字段，避免仅凭模拟输出判断兼容性。

本轮最后一组同会话加速切换对照（正常阶段 15 秒，仅用于触发切换，不是完整 30 分钟）中，2048、4096 收尾分别用时 16.3、18.0 分钟；各取候选 B/H、每份四个开发 seed，两组均 8/8 成功，同次父代 4/4。4096 仅为实验对照，该轮测试时默认是 2048；后续用户已指定改为 4096。另一次导航独立收尾测试中，2048 和 8192 均完成八份候选、各 32/32 开发回放成功；这些样本不能覆盖困难任务的交付风险。

2026-10-17 对齐：精确最终请求上下文检查（project_pending_context）在公共 model_request_policy 中默认开启，ASPIRE、Ours、CAP-X 都经过同一容量检查。ASPIRE 的阶段专用两次一小时交付延期已移除，仍可在原 30＋20 分钟内修正交付；到期后按既有失败/恢复流程处理，不自动补时间。
