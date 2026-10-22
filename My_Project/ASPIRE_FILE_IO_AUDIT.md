# ASPIRE 全流程文件、文档与存储审计

日期：2026-09-30。14:15 启动的评测已停止，记录保留。以下 A/B/C/D 编号保留定位事实和原始修改要求；当前实施结果以本段及指导文件第 9.7–9.10 节为准，不能把表内修复前描述继续当作当前代码行为。

当前实现以指导文件第 9.7–9.10 节为准。持续复查新增的实际问题已纳入修复：

- 正式保存与临时诊断分开处理：正式程序保留 inputs/outputs/evidence 和父代上下文；临时 `/tmp` 回放使用普通文件语义，不再生成不完整的假冻结版本。
- 原生回放的实际工作目录进入结果记录；同一 Bash 可以读取新生成文件。只读版本数据复用，可写程序文件每 seed 独立。
- Bash 生命周期覆盖 Shell 派生和 setsid 子进程；原生结果采用固定路径读取。
- 证据更新按内容判断；不再把相同大小和时间戳等同于相同内容。
- 外部相机从 API 视频、原生录像、终态 trace 图像三条路径隔离。
- Fix 的新代码回放按用户最新决定全部计入三轮四 seed 修订；Actor 可读已有证据并作离线计算，不再开放独立 replay/REPL。Evo 保留现场诊断；回放命令文档随 Evo 服务提供，公共 trace 指南只描述证据读取。
- Lift2 诊断使用真实物理字段；恢复使用该会话保存的阶段指导，不读当前仓库的新 prompt 覆盖旧会话输入。
- 修正阶段 prompt 的实际内容与绑定：Fix 初始只作短分析并写初始程序；诊断详情按阶段读取；补齐 findings 要求及输入路径。Transfer 模板纳入真实会话快照。
- Bash 大输出不再完整灌入模型上下文：完整两路输出落盘，大于 30,000 字符返回预览与可读取路径；真实 Harness 已验证取回。此窗口参考公开 Claude 工具文档，不代表 ASPIRE 的历史精确运行时参数。
- 每会话绑定普通 `/tmp` 下不同的 scratch_directory，Bash TMPDIR 与文件工具使用的绝对路径一致，恢复后稳定；没有虚拟化全局 `/tmp` 或改 HOME。
- 感知/IK/视频文档同步实际返回值、异常与公开相机范围；不以增加重试脚本掩盖调用契约错误。

检查记录分别保存在 `outputs/refactor_verification_20260930/goal_review_20260930/` 与 `outputs/refactor_verification_20260930/prompt_and_tools_review/`。后者包含本轮 GitHub 原文、阶段对照所用来源和真实 Harness 受控联调记录。这些验证不调用部署 Qwen 或 Isaac；期间曾按用户要求启动真实 24 任务运行，其初始阶段暴露的问题已用于本轮修复，修复后没有重启。下文 A/B/C/D 表保留原始问题与要求，不是未修复问题清单。

## 1. 问题定位依据与检查范围

本轮修改依据的问题分布在三层：Agent 工具限制、机器人程序/REPL 限制、控制器复制/发布/恢复文件的方式。单修 Read 或 Bash 不够。

原版依据固定为 NVIDIA ASPIRE commit `f4c8939aab0af9b97690c561bd80e282940f7886`。本次直接读取 GitHub 指定提交的 Actor/Coordinator 文档、执行环境和 evaluator 源码；已有 `/tmp/aspire-upstream-20260929-c_50ddm8` 只是选取文件的快照，不是完整 Git checkout，缺失的执行环境文件已从 GitHub 原始地址补查。Claude 工具文档只作为公开工具契约参考，不能冒充原版实验当时完整、精确的宿主实现。

实际检查的调用链：

|环节|本地入口或实现|写入和后续读取者|
|---|---|---|
|启动、配置、来源记录|`scripts/benchmark.py`、`unified.py`、`scripts/aspire/` 入口|resolved/run/source-repair 记录 → 恢复、报告|
|当前阶段指导|`TaskActor.run`、Lift2 阶段 prompts、agent-rules、skills/research|prompt.md、inputs 下的任务/API/源码 → Fix/Evo/Coordinator|
|工具与会话|`workspace_tools.py`、`landlock_exec.py`、`readonly_evidence.py`、`agent_session.py`、`deepseek_harness_agent.py`、`harness_runtime.mjs`|Actor 文件、工具结果、附件、原生会话、response/events → 后续模型请求及恢复|
|Fix/Evo 阶段交接|`aspire.py`|initial/修订/候选/冻结代码、分析、findings、结果引用 → evaluator 与下一阶段|
|执行与 REPL|`aspire_execution.py`、`persistent_evaluate.py`、`cap/envs/tasks/base.py`、Lift2 两个执行 CLI|实际执行代码、stdout/stderr、seed 结果、诊断片段 → 证据发布和结果统计|
|观测与媒体|`agent_evidence.py`、`evidence_profiles.py`、`trace_logger.py`、`aspire_workspace.py`|RGB-D、数组、图片、trace、summary、公开副本 → Actor|
|技能晋升与冻结|`AspireCampaign.promote/run`、`record_skill_promotion.py`、`freeze_snapshot.py`|工作技能、编辑副本、晋升记录、冻结库 → 后续任务和迁移|
|最终统计与迁移|`aspire_reports.py`、`AspireTransfer`、三批实验入口|validation/held-out、report、frozen skills → 最终结果和下一批|

上述正式链路已进行逐层源码检查、直接实现修正和指定文件行为复现；检查覆盖范围以指导文件的执行记录为准，不代表已经完成整轮真实评测并证明不存在其他问题。

## 2. 原版要求，以及仍然有效的用户例外

原版 Fix Actor 在仿真仓库工作目录使用 Bash/Read/Write/Edit/Glob/Grep，读任务指导、技能、代码、trace、summary、关键帧，在任务输出位置保存正式程序和 findings，也使用 `/tmp` 写临时代码和诊断结果。Fix Actor 不改共享技能、不跑 held-out 开发。Evo 在开发结束冻结程序后完成 Stage 2 和 findings；本地由程序执行这些机械步骤是已经确认的改造。[Fix Actor][fix]、[Evo Actor][evo]、[Coordinator][coordinator]

仍保留用户已确认的例外：四 seed 共享 Fix、最多三轮、每轮四 seed 回放；历史最佳作下一轮父代、末次修订定稿；Evo 五代；4/4/8 分区；Fix/Evo 各一个持续会话；阶段化 prompt；指定公开源码只读副本；原生 Harness 重试/压缩；原版晋升记录及 findings/validation fallback。

这些例外不授权以下推导：禁 `/tmp`、改 HOME、禁全部正常文件 I/O、悄悄删文档、改写执行代码、只晋升某一种后缀文件。

## 3. Actor 与机器人代码的文件操作

“无技术阻碍”表示可直接修所属实现，不表示无需联调。以下为定位时的问题和修改要求，修复状态以开头说明及指导文件实施记录为准；原版宿主细节未知的部分单独标注。

|编号|定位时的事实与影响|修改位置和目标|障碍或边界|
|---|---|---|---|
|A01|文件工具 `_safe_path`、Bash Landlock、replay 的代码解析都不允许正常 `/tmp`；TMPDIR 被改到 outputs/.tmp。|同时修改 `workspace_tools.py`、`landlock_exec.py`、`ReplayService` 路径使用及 agent-rules，使同一 `/tmp` 文件可被 Bash/Read/Write/Edit/搜索/replay 使用。|无已知技术阻碍。不能只改环境变量；并发任务不能用同名临时文件互相覆盖，原版也用任务名区分临时产物。|
|A02|全部写入强制限于 outputs；这是本地目录白名单，不是原版“正式产物保存位置”的同义表述。|保留正式产物路径约定，撤掉无依据的辅助文件禁令；共享技能、私有真值和角色所有权另按原版要求处理。|指定源码只读副本属于用户例外，不能借本项开放整个原仓库。|
|A03|工作区内绝对路径已支持，但任何 `..` 都拒绝，即使归一化后仍在允许目录；外部注册技能的真实路径和别名也不是同样可用。|统一依据真实目标的读写权限处理正常路径、别名和符号链接；不能按字符串形式制造错误。|实际越界仍应按权限拒绝；不是删除所有检查。|
|A04|Bash 把 HOME 设成 outputs，改变 `~` 与缓存路径；同时 Bash 能读运行库等系统目录，文件工具只能读 workspace，所以“二者范围完全相同”的文档不实。|明确正常运行环境与 Agent 文件范围，取消无来源的 HOME 重定义，修正文档。|角色专属 `DSH_HOME` 是保存独立会话的存储位置，不等于 Bash HOME，不能一起删除。|
|A05|本地机器人程序和 REPL 在 `cap/envs/tasks/base.py` 禁 `open`、`pathlib`、`os`、`tempfile`、`glob` 等。GitHub 原版 `_init_exec_globals` 未替换 builtins，`exec` 使用正常 Python。|在实际执行环境恢复正常任务文件读写和辅助模块使用；与 Actor 路径贯通，不能只放开外层 Bash。|原版禁止私有模拟器 API 的协议仍保留。去掉文件黑名单不等于把私有 env/APIS 状态暴露给 Lift2 Actor。|
|A06|Read 自定义 start_line/end_line 和 65,536 字符分页，没有参考 Read 的 offset/limit/行号语义。|在工具层统一明确分页接口和返回信息，正常文档可完整读到。|分页本身不是错误；无法从 ASPIRE 仓库得知其历史 Claude 运行时每个精确容量参数，不应随意挑新数字。|
|A07|Glob 缺独立搜索目录参数；Grep 的 schema 要求 path/file_glob 必填，执行器对 file_glob 却允许省略；缺参考工具的部分搜索选项。|对齐 schema、缺省值和执行器；提供目录、过滤、上下文/结果形式等真实需要的搜索能力。|无技术阻碍。不能把 schema 不一致说成模型不守格式。|
|A08|Glob 最多 500 项；Grep 最多 300 项，每行 2,000 字符；没有直接续读参数。Bash 可另行搜索，但会迫使 Actor 换工具绕过限制。|完整结果应能按正常工具契约取得，截断清楚可续读。|原生工具也可能限制输出，不应误改为所有结果无限塞进上下文。|
|A09|Bash stdout/stderr 只保留末尾 65,536 字符，未提示截断、未给完整输出文件。|在同一工具执行层保留完整输出读取途径和准确截断信息。|已复现开头信息丢失。无需新 Agent、新评测脚本或重试。|
|A10|Edit/Write 的临时文件替换会丢文件权限；copy_file 只拷贝字节。|正常编辑保留已有文件属性；拷贝明确按其契约保留必要属性。|已复现 Edit 将可执行脚本 0755 改成 0664；不应要求 Agent 每次补 chmod。|
|A11|图片 12 MiB、数组文件 256 MiB、数组返回 2,048 值是本地常量；自定义 read_array 切片不是 ASPIRE 原生工具。|消除没有真实接口依据的限制；保留 NumPy/Bash 正常处理能力。辅助数组工具的格式错误直接回到原会话。|Provider 的真实图像/上下文容量不能取消，但本地常量目前未证明来自这些容量。|
|A12|Bash 只有同步接口，默认 120 秒、上限 3,600 秒；没有原版参考工具的后台调用形式。|恢复研究所需的正常执行/取回输出能力，同时保留程序负责批量评估的既定职责。|不能因原版 Actor 用后台 Bash 调 evaluator，就把已经程序化的 Stage 2 再交回 Actor；工具执行时限也不是模型推理时限。|
|A13|Harness 内置工具被拒绝，实际整套文件工具是本地注册的 schema/执行器。|逐项对齐上面列出的工具契约；优先核实已有运行时是否有适用实现，避免重复缩减能力。|ASPIRE 不包含闭源 Claude Code 工具源码，不能承诺复制完全相同的内部实现；可核实并实现可见行为。|

## 4. 文档、公开源码与证据

|编号|定位时的事实与影响|修改位置和目标|障碍或边界|
|---|---|---|---|
|B01|公开源码复制选中工具模块和四个指定实现文件，但某些调用继续转发到未提供的 runtime；如 get_room_context。模块引用的本地辅助实现也不完整。|`prepare_task_agent_workspace` 按选中 API 补足公开实现或完整返回值说明，连通依赖引用；无需暴露整个 Isaac runtime。|真实实现混有私有仿真状态时不能整文件照搬；应在原模块职责处抽清公开接口/文档，这是实际整理工作，不是无法对齐的理由。|
|B02|任务指导、阶段模板、通用规则和工具 schema 对 cwd、tmp、输出目录有多处重复；旧文档还声称读写已完全对齐。|系统提示、agent-rules、阶段模板、架构文档同步写实际统一契约；阶段模板只管当前研究任务。|用户已确认按阶段给 prompt，不能恢复整份多阶段主控指南来消除重复维护。|
|B03|存在 native trace 与 agent_evidence 下另一个 compact trace。后者用 tool/arguments 字段，原生 trace 用 function/args 等；compact 还截列表 16 项、限深度、删状态字段。|原始公开 trace 保持其内容；摘要明确命名为索引并指向完整证据，给 Actor 明确哪份是实际调用记录。|详细 manifest 仍保留，不能把所有 compact 截断都说成数据永久丢失；问题是语义与读取入口混杂。|
|B04|发布层把 `.py` 与日志一起做路径正则替换，代码字符串被实际改变。|`publish_development_evidence` 保留提交/执行代码原文，公开文件引用由所属接口正常返回。|已复现 `/tmp/fix.py` 被改成 `<controller-path>`。这是内容错误，不是必要脱敏。|
|B05|JSON/文本按绝对路径或泛化键名删内容；合法临时路径也可能变占位符。上一轮修复的映射仅覆盖被 recorder 登记的公开图片。|按文件/字段的实际来源区分公开产物与私有状态，不能靠“字符串以 / 开头”判断是否删除。|确实私有的配置/资产不应提供；需要明确生产者的公开契约，不能用空字符串掩盖接口缺口。|
|B06|`_externalize` 只把外部图片文件路径转成公开副本；其他绝对文件路径变占位符。发布白名单又排除一般 `.md/.csv/.log` 和 MP4。|公开辅助文档、数组、日志和按需回放媒体有明确可读位置；发布层覆盖公开生产者实际产物。|并非开放 evaluator 私有文件。视频可按正常文件工具提取帧，不必假设模型支持直接视频输入。|
|B07|Evo prompt 说 targeted replay 可提供图片/video，但发布层不发布 MP4；实际说明与工具能力不一致。|同步实际媒体能力和 prompt，保留原版按需检查真实媒体的用途。|不能为了对齐媒体而给每次批量评估强制保存所有视频。原版 bulk evaluator 会清理媒体缓存。|
|B08|发布目录只覆盖/添加文件，不删除已经不属于当前源视图的文件。|当前证据视图应准确反映对应版本；历史产物留在明确历史位置，不混在当前视图。|已复现源 summary 删除后公开目录仍有旧 summary；不应删除原始历史运行记录。|
|B09|每次 REPL 保存累积 trace，并重新遍历、复制整个累积 evidence；compact 还重新读 manifest、算图片 hash 和复制 keyframes。|在现有保存/发布函数内只处理新增或改变的产物；保留原有历史证据可读。|是重复 I/O 的源码事实，尚未测出其占整轮总时间的比例，不能承诺提速倍数。|
|B10|scene、诊断 replay、REPL、candidate eval 的目录深度和 trace 入口不同，同一信息还可能在 summary/manifest/compact 中重复。|结果返回直接给对应代码、seed、trace、summary、媒体的明确位置；需要详细数据时再沿链接读取。|目录名不必逐字复制 LIBERO；角色与信息可达性必须等价，不要新增一层转换文书。|

已核实原版也会缩减输出：`evosearch_eval.py` 的 bulk stdout/stderr 各取前 4,000 字符，并清空 keyframe/array 缓存后保存 trace。因此目标不是“所有东西无限长”，而是保持原版的诊断能力、按需回放和原始证据可达性；不能用本地所有截断都必错的假设指导修改。

## 5. 阶段交接、技能晋升与冻结

|编号|定位时的事实与影响|修改位置和目标|障碍或边界|
|---|---|---|---|
|C01|Actor 工作目录与机器人执行器 cwd 不同；控制器只复制 code.py，机器人用 exec 字符串，未同步辅助文件或设置脚本目录语义。|定义并实际传递本次程序使用的合法文件位置；正常 `/tmp`、辅助模块、数据文件在执行端也应可访问。|不能仅允许 Actor 写 helper.py，却让 replay 找不到它。原版运行根目录与本地 workspace 不同，需要统一路径契约而非复制无限仓库。|
|C02|Evo 历史 top-3 仅传三个复制后代码路径，没有一并传原 generation/candidate/分数；这些信息虽在历史结果中可恢复，Agent 要自行反查。|传递现成父代身份与结果引用，保持原算法，不让模型通过额外读文件重建控制器已知信息。|属于信息交接缺口，不是已证实选错父代。|
|C03|Evo findings 提供 selection 和成绩，但未给工作区内的最终冻结代码副本；研究目录中的候选仍可写。|像 Fix 的 final_fix 一样，让 findings 明确读取实际被评估的最终代码。|不加内容门禁或重新综合程序；避免把可修改研究稿和实际选中版本混为一谈。|
|C04|Coordinator 改 outputs/skills 副本，提交时仅同步 `*.md`；记录器却记录共享库全部文件。|晋升真实完整技能内容，包含其合法附件，或让唯一 Coordinator 直接编辑唯一工作库；保留原版 begin/finish/verify。|已复现文档引用 helper.py、晋升记录生成、helper.py 却没进入共享库。实际原版指南主要编辑 Markdown，但没有依据允许本地记录与真实产物不一致。|
|C05|副本只在首次创建；长期保留“Coordinator 编辑副本 + working 库 + frozen 库”。前两者依靠逐文件复制同步，不是同一个对象。|唯一可变技能来源应明确；没有必要的二次同步应删除。冻结快照是独立不可变用途，继续保留。|正在运行的 Actor 应看到符合原版时点的共享更新，不能改成每任务永远静态的旧技能副本。|
|C06|findings 缺失时虽然标明 actor_return_summary，却把摘要写成 inputs/<task>/findings.md。|用真实摘要文件名和来源字段传递，保留原版 fallback，不制造看似存在的 findings 文件。|这是本地表示不清，不是 fallback 算法错误；不要取消用户确认的分支。|
|C07|完成晋升记录存在就直接 return；若中断发生在 record 写好、ledger/verify 尚未完成之间，恢复绕过原版收尾。|按现有晋升记录完成未完成的原版步骤，不让模型再次编辑，也不增加另一套晋升门禁。|源码确认的中断窗口，未在真实运行中观察到该次序中断。不能因此对所有历史晋升重新要求当前库等于旧库。|
|C08|冻结代码 `freeze()` 直接写目标后 chmod；冻结技能先发布目录后写 manifest，而 campaign 只以目录存在决定跳过。|完成标志与实际产物发布一致；代码采用完整文件发布，技能冻结必须收尾同一份 manifest。|存在中断留下半文件/目录无 manifest 的窗口。修正常写入流程，不新增恢复 Agent 或事后补报告脚本。|
|C09|最终 skill snapshot 的 contract_inputs 实际传 `[]`。|接上已有配置、来源及实验输入记录，明确快照来源；只补记录，不改变技能内容。|原版不存在完全相同的 Lift2 snapshot schema，不能把本地空字段当成原版设计；这是可追溯性缺口。|

## 6. 恢复、结果与历史记录

|编号|定位时的事实与影响|修改位置和目标|障碍或边界|
|---|---|---|---|
|D01|源码指纹是手列文件清单，漏了 agent_evidence、evidence_profiles、landlock、readonly_evidence、任务 base、晋升和冻结实现等实际生效代码。|`unified.resolve` 记录真实生效来源；恢复记录准确关联本次使用版本。|已直接读取 resolved 结果确认七类文件缺失。不是新增实验门禁，只是不再把来源记录写成完整。|
|D02|恢复会刷新静态 API/源码副本并重建 research/public-source，原有 prompt/模型历史仍指向同名路径。原版本副本内容未在这次刷新中逐份保留。|当前视图更新时保留足够的旧输入来源/版本，使旧调用所读内容可追溯；不混淆“历史会话”和“当前文件”。|用户已要求修复生效，不能停止刷新；应直接完善现有输入归档和来源记录，不增加兼容版本运行模式。|
|D03|AgentSession 用 response completed 判断某阶段完成，随后控制器读取实际产物；若文件被改/删，会在后续步骤失败。未完成 turn 的模型会话与研究文件也可能处于不同保存点。|分别记录“Agent 回合结束”和“实际已保存产物”，按原版缺文件分支处理；恢复继续同一会话、保留未完成现场。|不能自动编造文件、添加格式修复回合。完整中断时序还需受控故障验证，现有正常返回测试不能证明所有窗口。|
|D04|seed resume 正常会比较 manifest 并复用已完成结果，但若结果存在而 manifest 不存在，当前代码可直接 return 结果。|结果复用应关联真实代码/seed 身份，沿现有 manifest 流程收尾，避免接受失去归属的缓存。|原版 Stage 2 也保留 matching manifest，不应把基本身份记录当成额外研究门禁。|
|D05|多 seed 汇总、候选 summary、阶段 summary、最终 report 分层保存；最终 phase complete 主要看 Stage 2，report 没有完整列出所有开发代缺失情况。|报告明确各层实际完成/缺失情况和路径，不能让“Stage 2 完成”被误读为所有研究评估完整。|不增加恰好八候选门禁，不因缺 telemetry 要求模型重做；用户确认的 held-out fallback 仍需明确标记。|
|D06|部分文件原子写，部分直接 write_text；技能冻结 manifest、run/resolved 等文件中断语义不同。|在现有写入点统一完整发布语义，终态记录与实际文件一致。|这是正常持久化实现，不是另加守护脚本；没有证据称本轮已发生所有可能的中断损坏。|

## 7. 已核实可保留的部分，避免再反向改坏

- 阶段 prompts 由 `TaskActor.run` 组合当前模板并保存 prompt.md；不是把完整 Fix/Evo 主控文档全部塞给 Actor。Fix/Evo 会话分别持续，Harness 原生保存消息与图片附件。
- `initial` 明确程序负责 smoke/四 seed 基线；共享修订有指定父代码与该版本四 seed 结果，最后一次修订冻结。父结果中的 evidence 引用由先前公开结果保留，并非本次查到缺失。
- Fix findings 只用于开发知识；Coordinator 不读 held-out 轨迹；Evo 有基线成绩和最后阶段汇总，开发服务拒绝 held-out seed。这些是既定职责，不应为“读写自由”取消。
- Read 已能传图片到模型；工作区内绝对路径已能读取；公开地图路径已能映射到可读副本。上一轮验证只证明这些场景，不证明其他文件类型和所有角色路径都一致。
- Write 没有先前的 32K 文件大小强制限制；Edit 的 replace_all 默认 false；普通工具报错交回同一会话，不存在为数组参数新加的评测端修复 Agent。
- 原生结果 writer/reader 的层级已接通；按 seed/代码保存结果，按实际分母报告，正常恢复不重复已完成 seed。问题集中在上述异常交接窗口，不能误报为所有结果读写都失效。
- 缺 findings 使用 Actor 摘要、缺 validation 采用已确认 held-out 分支并标记，原版晋升 begin/finish/verify，均继续保留。
- `scripts/aspire/` 的正式包装入口调用同一个 benchmark/campaign；不是另有一套旧控制器在后台覆盖这些文件。

## 8. 哪些能直接改，哪些不能逐字照搬

**可以直接修、没有发现不可克服障碍：** `/tmp` 全链路、正常路径解析、文件属性、工具参数与输出、代码原文、公开产物可达性、过期副本、技能附件、真实输入/来源记录、原有写入流程的完整提交。不能再用“宿主不同”作为保留这些问题的理由。

**需要处理但不应自行改变用户实验要求的边界：**

1. 原版 LIBERO 的相机、API 和 trace 信号与 Lift2 不同；必须提供语义对应的实际观测和说明，不能复制 Franka 数值、资产或私有对象真值。
2. Q12 明确指定源码副本，仍然生效；应补足公开语义，不能擅自打开整个仓库。
3. 原版 Claude Code 内部实现不在 ASPIRE 仓库。可核对公开行为，无法从源码查到其完整历史沙箱、工具容量与版本；这些未知项不能以本地常量冒充“原版参数”。
4. 串行原版 Actor 与本地并行程序执行器的物理路径不同。应保证允许的文件能被生产者和消费者正常共享，不能以“目录不同”为由省掉辅助文件或强迫模型修路径。
5. 真正 provider 容量与操作系统文件权限仍存在。处理真实限制时用所属运行时机制，不新加算法模式、外层重试、回归门禁或兜底脚本。

以上边界中，已确认用户例外不重问；源码能决定的问题直接改。尚无需要用户重新决定 Fix 轮数、seed、会话或 fallback 的理由。

## 9. 修改顺序和能够证明什么的验证

1. 先统一文件访问契约：Actor 工具、Bash、机器人 Python/REPL、replay 文件入口同时对齐。验证同一临时文件在各入口读写、正常相对/绝对路径、可执行文件编辑、合法辅助代码/数据随执行可达。
2. 再修内容传递：实际代码保持原文，公开图片/数组/日志/辅助文档能沿返回路径读取；详细 trace 与摘要区分，当前视图不残留旧文件。以生产 recorder/publisher/reader 验证，而非自行造一套“正确结果”格式。
3. 修技能与阶段交接：唯一可变技能来源、完整附件、真实 fallback 来源、最终冻结代码引用、晋升收尾。验证新增/修改/删除文件都实际到达后续任务可读位置。
4. 修持久化与来源：在写文件/写结果/写 manifest/记录完成各边界做受控中断，检查恢复究竟读取哪一份文件；不在正式评测中加入回归流程。
5. 最后同步文档和 prompt，使用真实 Harness 加受控响应确认工具结果确实进入后续模型消息。用户未重新授权前不启动 Qwen/Isaac/24 任务评测。

**本次复现证据：** 使用临时目录和生产函数，复现路径归一化误拒绝、Edit 丢执行位、Bash 长输出静默截断、代码发布改写、辅助 Markdown 不发布、源文件删除后旧副本残留、技能 Markdown 晋升而 Python 附件丢失。读取正式 resolve 确认来源指纹漏项。没有把这些复现写成新的常驻修复脚本。

停止运行中六个 Actor 的已发布证据为 143–419 个文件、15.5–55.3 MiB/任务。这证明实际读取对象不只有几份 Markdown；不等于这些字节全部进入模型上下文，也不能单凭文件量断定模型耗时原因。

这些结果证明当前需要修改的具体事实，不证明所有未覆盖的故障时序已经通过，也不证明重构后的耗时或任务成功率。

[fix]: https://github.com/NVlabs/ASPIRE/blob/f4c8939aab0af9b97690c561bd80e282940f7886/aspire/sim/.claude/libero/fix-loop/subagent-prompt.md
[evo]: https://github.com/NVlabs/ASPIRE/blob/f4c8939aab0af9b97690c561bd80e282940f7886/aspire/sim/.claude/libero/evosearch/subagent-prompt.md
[coordinator]: https://github.com/NVlabs/ASPIRE/blob/f4c8939aab0af9b97690c561bd80e282940f7886/aspire/sim/.claude/libero/fix-loop/main-agent-prompt.md

原始执行和 evaluator 依据：[TaskEnv](https://github.com/NVlabs/ASPIRE/blob/f4c8939aab0af9b97690c561bd80e282940f7886/aspire/sim/cap/envs/tasks/base.py)、[bulk evaluator](https://github.com/NVlabs/ASPIRE/blob/f4c8939aab0af9b97690c561bd80e282940f7886/aspire/sim/scripts/libero/evosearch_eval.py)、[Stage 2 manifest](https://github.com/NVlabs/ASPIRE/blob/f4c8939aab0af9b97690c561bd80e282940f7886/aspire/sim/scripts/libero/run_fix_loop_validation.py)。工具契约依据：[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/python)。
