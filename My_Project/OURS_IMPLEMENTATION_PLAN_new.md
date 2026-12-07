# Ours 实现方案与验收记录

运行代码当前协议 `ours-tool-pool-v6-frozen-io-metric-pairs`。2026-12-07用户新确认“每外轮选本轮生成程序继续演化，即使低于上一轮，跨轮同分也沿新程序前进”，目标方法已同步至§1–§2，代码尚未实施；完整工作包／存储优化设计见§26。最新 R1–R6 修复以 HEAD=`7a9273654305e519b9f8ce4ad370fc16851705ca` 和用户任务书 `Ours_7a927365_Codex_Fix_Instructions_20261207.md` 为准，实施与验收见 §23；前次公共合同/Reader/authoring 改动基线 `20fcf06f` 的记录见 §22。本文件是唯一长期规范。§21 保留最近单任务工程全链结果、方法未通过项和原始证据，原生收尾授权及重验仍见 §20.1。历史实验、版本规范、原始日志与收据保持原字节，不移用于本次验收。最新修改前完整规范和工作区／源码摘要存于 `/data-training/lyt/outputs/ours_forward_evolution_packet_plan_20261207_175626/archives/`；本轮仅完成方案与规范更新。

## 1. 本次确认的方法

2026-12-07 最新机械接口修复以 HEAD `a6f364f5ce7a20fa4b8eda936533ef6aa1b606be` 的当前工作树为基线，实施、427 项 CPU 验收、历史工具消费证据及后续优化提案见 §25。本轮没有启用新的科研方法或启动新的模型／GPU 实验；§25.6 为提案，不覆盖以下已确认方法。修改前完整文档与源码 SHA 保存在 `/data-training/lyt/outputs/ours_reader_tool_feedback_fixes_20261207_152136/archives/`。

Tool Pool = Skill Library，包括永久 locked 公开 API 和已发布生成工具。C_t 是本外轮可真实试用的离线 Top1，暂不在活动正式池。所有实现版本和冻结程序依赖保持不可变，A3 不覆盖正式工具；A5 只维护活动池及说明。研究方法是离线 critic 引导的候选进化、真实任务反馈驱动的 Agent 维护，不宣称已实现工具级强化学习 reward 或严格因果消融。

W0 在十二个开发 seed 真实执行 Fix，全成功则冻结。否则每外轮一次 A12，定义 1–3 个具体能力问题；五 Q（perception/navigation/manipulation/motion/recovery）保留为标签，同 Q 问题独立准备和演化，不是每轮固定五方向。最大外轮仍五。用户2026-12-07新确认的开发目标规则：Fix只作为第一外轮的参考程序；每外轮在该轮A4合法提交的程序集内按原官方指标选择本轮程序E_t，下一外轮以E_t为参考，即使低于上一轮也继续，同分不回到旧程序。上一参考的可信记录可按原规则复用用于比较与完整context来源，但不作为本轮晋级对手；本轮多个新程序同分继续用稳定program_id决胜。A3内轮同分保留冠军、单技能成功数／组合技能原progress优先、W0全成功早停及独立validation/held-out保持。实现状态：当前controller仍包含旧参考参与选优，待按§26修改，不能宣称已执行新规则。

### 1.1 统一问题与内循环

problems.json 每项只定义 id/Q/problem/use_plan。顺序 p01..p03；Q 只由 A12 定义一次并由宿主传递。所有问题统一生成独立的新候选；旧工具可作为背景或依赖，不要求相同 I/O、critic 或离线对照，也不以 kind/source_tool 分类。工具卡描述可复用功能、输入输出、条件和限制，use_plan 仅表达当前任务如何取得真实输入及消费输出。

每问题 A3 默认最多三轮，配置允许整数 1–3；每内轮恰好三个不同新实现，最多外轮数仍五。Host 在 A12 冻结完整实际 case 集、共同 case plan、critic、完整输入/输出 schema、独立同 case 配对 fixture 及 epoch；另确定与候选无关、优先覆盖结构/操作/缺失形式的五个唯一 smoke case，少于五个则全部实际 case 并报告 insufficient_case_count，各内轮与代码修订不重抽。A3 必须通过硬性 smoke 自测；只运行工具、检查依赖/异常/codec/完整硬契约，不调用 evaluate/check_effect、不输出质量分数、READY 或排名。正式提交后 Host 对完整固定 case 评分，原冠军评价缓存保留。

共同 plan 将 case 分为 quality、expected_rejection、unscorable。quality 输出满足硬契约后才由 evaluate 给有限非负非 bool 分数、严格 bool ready 和 dict measurements；合法 None/未知/拒绝不得把 quality case 移出分母。expected_rejection 来自公开输入不足或越域，必须命中显式拒绝 schema，不计质量分；正常公开输入缺少私有必要证据时为 unscorable，仍执行工具与硬契约检查，不能要求工具知晓私有缺测而拒绝。零 quality 在 A12 以 insufficient_evaluation_evidence 拒绝。候选运行/硬契约/应拒未拒错误使该候选 eligible=false、score_q=null；critic 异常或非法返回使整个共同问题比较无效，沿原失败路径退出，不补零选赢家。

只在共同 quality 子集按原 seed-balanced Fraction 和百万分之一量化聚合。同分保留冠军，再以稳定版本 hash 排序，无使用次数 bonus。READY 需至少一个 quality、全部 quality ready、全部 expected_rejection 合法、无候选/critic 错误且无 unscorable。分别报告 evaluable_cases_ready、all_fixed_cases_verified、质量/拒绝/缺证据数量、seed 覆盖、拒绝正确率和 hard_contract_pass_rate；任务意义的可用性没有声明指标时报告未定义；可评价部分已 ready 而仅剩 unscorable 时以 INSUFFICIENT_EVIDENCE 退出，保留带覆盖说明的每问题 Top1 给 A4，不让 A3 修私有证据。其余到配置上限 MAX_ROUNDS。不同 critic 分数不跨问题排序；U_ref 只是首个有效生成候选。

### 1.2 四阶段与决策边界

| 阶段 | Agent 的交付/判断 | 宿主职责 |
|---|---|---|
| A12 outer_XX/analysis | problems.json；每问题 target/preparer/critic/critic_fixtures.jsonl；明确的使用设想 | 白名单 problem_id 准备完整历史 context，验证完整共同 plan、独立样例与数值不变量，冻结 case/schema/critic/fixtures/epoch |
| A3 outer_XX/problems/pXX/inner_0N | submit.json 三目录，各 tool.py/card.json | 原隔离 worker 固定五 case 硬性 smoke；提交后完整 case 正式评分、冠军缓存、READY 和 Top1 |
| A4 outer_XX/programs | 1–5 个不同完整 policy.py 程序，允许 helpers/*.py | 统一程序契约/隔离导入验收、每程序 tool_requirements.json 声明验收、原 Builder 封存、冻结别名、真实开发执行、按官方成绩选赢家 |
| A5 outer_XX/maintenance | pool_update.json；综合真实成绩、调用和效果自主维护工具池 | 当前候选身份、locked、实现/依赖与原子事务结构校验 |

A4 初始直接获得 Builder 校验的完整当前业务源码（包括注册模块、常量与 helper）、正式池接口目录、新 Top1 完整合同及确定性执行事实。先设计 1–5 份完整程序集，再集中实现、统一合同检查并交付；5 是上限，不是配额。A4 以任务成功为第一目标，主动优先探索合适新候选的真实输入、有效调用和输出消费。可以自行设计有意义对照；没有强制 B、程序角色、program_plan.json、not_tested 表或使用次数 bonus。超过五个目录明确拒收，不按排序截断。工具注册、依赖、导入不算实际调用；真实状态仍取 monitor/wave。

新确认目标中的“当前程序”是第一轮Fix或最近一个外轮选中的E_t，不表示开发历史最高分；不新增历史最优回退轨道。相关提示、工作包、波次收据和恢复须一起修改。既有最终initial/final独立比较仍可使用Fix作为初始基线，不能与开发阶段回退混淆；该目标规则尚未实装。

A3 的候选执行入口只有 native Host self_test；公共 case 可分析结构、分布和适用性，不在阶段内运行候选、自建几何代理质量表、比较估计器或调参评分，公开上游估计也不是独立 golden。A4 不搭建替代物理桩或重复调用运维 CLI；真实任务实验由现有 Host 执行。通用 Python/Shell 仍可用，机制不声称绝对阻止手写计算，也不新增命令/AST 意图审查；实际职责遵守情况按原生会话取证。

A5 的 add/replace.new 必须指向本轮合法 C_t，不能临时写新实现伪装成候选，locked API 不能修改/删除。合并/拆分的新实现需走未来 A3 和真实执行。**不再使用脚本 actual_calls/primary pass/净增 seed/eligible 质量门槛**，也不生成 trial_report 或替代 reward 表。A5 先看 Host 的 maintenance_evidence 现成表：按版本区分当前波与去重历史的 runtime、output_quality、execution_effect、task_outcomes，保留联合观测、覆盖、缺测原因、active/依赖和原记录引用；结合 matrix_scores、stats/statistics 和 tool_usage 自主决定保留、添加、删除、替换和说明。未调用属未测试，unknown 不是 pass/fail，联合效果不证明各成员独立收益；宿主不保证 Agent 的主观维护决策正确，须后续实测。

### 1.3 冻结、预算与恢复

保留独立阶段会话、原阶段 3000 秒、既有离线调用时限、原生 CLI/DeepSeek、执行隔离、可信缓存、进程树停止证明、取消和原预算恢复；没有新增 Agent、模型响应次数硬限制、通用重试兜底、常驻不可信 worker、奖励数据库或经验平台；原生收尾使用 §20.1 用户授权的 600 秒及最多两次重试。旧 protocol_id 明确拒绝，旧在途工件须原 runtime，不做新旧 parser 兼容。本轮协议 ID 更新为 ours-tool-pool-v6-frozen-io-metric-pairs；Builder.seal 必须接收声明文件，Builder.initial 为原 Fix/W0 自动加入空声明且保留 Fix 源码字节。缺声明的旧封存包直接拒绝，不能默认补空；stage_runtime_revision 继续绑定当前 Builder/delivery/self_test/runtime 等源。声明文件摘要及 runtime_registry.required_tool_sites 进入原物理身份，不能与不同执行合同静默复用。

现行只有 A12/A3/A4/A5。旧 A1/A2 PROMPTS、编号、CLI 分支及提示文件删除，critic 绑定测试迁移为 A12。当前部署 alias 先继承原 incumbent 确切版本，新候选使用 trial_wXX_pXX，碰撞拒绝；未入池赢家依赖和已删除活动条目的历史实现仍可重放。

A12 无合法问题/有效 case 明确失败；A3 的三候选交付不合规保留具体错误并消耗原固定内轮，候选运行错误不参与排名，全部搜索无合法 Top1 则失败；A4 全无合法程序也失败，不能代写保底。A5 失败保持池并保留原结算/恢复。输出、日志、会话、测试 scratch 及缓存统一 `/data-training/lyt/outputs/`，原生运行保持实验内显式 LYT_NAVIGATION_MAP_CACHE_DIR，评测中不搬缓存。

<a id="token-cost"></a>

### 1.4 项目唯一的 token 与费用统计口径

本节适用于项目内 Ours、ASPIRE、CAP-X 的新增用量报告及比较。历史表保留原数值，并注明是否已按本节复核。金额同时标明计量范围和凭据。

| 账目 | 统计规则 |
|---|---|
| 计数单位 | 分列逻辑阶段、控制器发起的 turn、提供方模型响应。修订、重连或压缩产生的新模型响应按实际收据归属原任务和阶段；一次读文件或一次 HTTP 事件本身没有可入账的 token 数。 |
| 去重与归属 | 先对整个统计范围的原生响应去重，再按模型、任务、阶段、turn 汇总。在同一提供方的同一实验账本里，每个 response_id 只取一次单响应 usage。跨目录、拷贝、恢复记录或跨报告合并前先核对是否共享原收据。同号不同用量隔离核查。读取 Codex 的 token_usage_record.payload.usage；turn/thread 累计值、阶段和作业封装仅用于归属与对账。其他运行时优先使用等价的逐请求提供方收据；只有累计数时单列其覆盖范围。 |
| 输入 | 已知总输入中，命中输入 = cached_input_tokens，未命中输入 = input_tokens 减命中输入。缺少命中明细则保留输入总量、单列未拆分量。另有缓存写入收费的提供方须按其账单划分对应桶。 |
| 输出 | 已知总输出包含 reasoning_output_tokens；其他输出 = output_tokens 减推理部分。缺少明细单列未拆分输出。含工具调用参数的生成内容也可能在其他输出中。总 token 只加 input_tokens 和 output_tokens。 |
| 金额 | 对 DeepSeek 三档费率，分别用命中输入、未命中输入、全部输出乘对应的每百万 token 单价，再除以一百万。按提供方、实际模型或部署别名、账户适用费率、币种和响应发生时的有效期匹配。附价目来源。只合计同币种金额；已计量费用、小计覆盖的响应数和未定价响应分列，未知单价留空。实付金额单列提供方账单，反映折扣、赠额等账户结算。 |
| 缺口与比较 | 中断、缺收据、冲突、未归属、缺费率或提供方账单有差额时，给出已知部分和缺口，避免用零代替未知。报告清楚标明任务、种子、是否包含 Fix、演化、评估与协调器开销，及是否跑完。共享作业只分摊一次，无法可靠归属的保留在“未归属”。 |

项目的 Codex 复算入口为 `python scripts/reporting/codex_cost.py RUN`，其中 RUN 包含 `runtime-storage/codex`。可传 `--tariffs FILE`；每条价目含 `model`、带时区的 `from`/ `until`（左闭右开）、`currency`、`source` 和每百万的 `cache_hit`、`cache_miss`、`output`。统一使用本次部署的费率。工具返回实验、任务、阶段及 turn 的已知用量，以及有依据的费用小计。ASPIRE 共用协调器的 turn 需用其任务收据另行归属；缺乏证据时保留为未归属。

Codex Host 工具计时记录所有已进入回调的尝试，包括抛出异常及取消，单列 is_error/error_type；开始前已经取消而未准入的调用不算执行。工具错误不是新增模型响应或第二份 token 账单。旧日志没有记录的工具耗时保持未知，不从当前修复补造历史值。


当前 A12 阶段归属为 `outer_XX/analysis`，A3 为 `outer_XX/problems/pXX/inner_0N`；准备和 self_test 的工具时间归入同一 A12，计量收据仍按 response_id 去重。准备子任务的资源期限不另计一份逻辑阶段或 3000 秒预算；连接恢复只消耗原剩余预算。物理时间分开保留首次 resident 启动、每 trial 程序准备/reset/活动策略/采证收尾与服务退役；常驻服务总寿命不能重复摊入每 trial，也不能把并行工作时间之和称作任务墙钟。native-response.json 的 resident_metrics 记录请求边界和 prepare_program 耗时，既有原生事件及 facts.collection 仍保留。本次 v5 开门单任务的实际 token、耗时及缓存用量见 §15.3–§15.4；未提供适用费率，不给出费用金额或新版节省收益结论。


### 1.5 当前模型入口与依赖边界

本次选定 Codex CLI + DeepSeek API。模型参数唯一默认来源为 configs/models/codex_deepseek.yaml：deepseek-flash、https://api.deepseek.com、DEEPSEEK_API_KEY、Codex 0.170.0；上下文、推理、预算及工具期限维持现值。优先级仍为 profile 默认 < 该 profile overrides < model 直接字段。Ours 无 --config 时选择普通静态 configs/benchmark/ours_default.yaml，任务/GPU/workers/视觉服务/导航缓存/部署资源与通用 default.yaml 相同；其他方法仍用通用默认，显式 --config 优先，status 不解析配置。node4 preset 仅改为 codex_deepseek 并移除 Qwen 模型覆盖，不改变其资源。start_ours_campaign.sh 只转发 run --architecture ours，不再叠加模型默认或新参数。

实际链路是 ModelCalls → model_job → model_runtime → run_codex_task → Codex app-server → 所选 DeepSeek endpoint；无 Harness 包装或自动回退。prepare_cases/self_test 保留 Codex 动态工具返回格式。model_runtime 集中维护选中后端的源码/环境分支；递归收集后再过滤未选后端文件。Codex 的解析、plan、环境、preflight 和退出不读取 DSH/npm/Qwen 安装，不导入未选 Harness；共享 harness_model_pool 和端点租约/排队/亲和变量保留，感知/机器人/预算仍共享。选中后端必要文件缺失直接报错。两后端隔离命令统一复用现有 configs/harness/native/coreutils/ls 及其 manifest；这是共享的静态 GNU 工具，均进入源码、阶段与物理指纹，不要求 Harness JS/npm/Qwen 安装，不依赖本机异常的 /usr/bin/ls。退出只清理当前已导入且选中的模型运行时。resolved.json 保存实际模型/源码配置，run.json、invocations 和模型响应保留不含密钥的 model_route（profile/provider/name/endpoints/版本）。Harness 旧实验不能自动续接 Codex。

新运行的根 resolved.json 记录初始生效配置；恢复保留该历史原件，将本次生效的源码/资源配置另存 invocations/<本次身份>/resolved.json，并由 run.json 和 invocations.jsonl 的 resolved_config 指向它。两者均是运行收据，不是第二个默认配置来源。资源占用统一由 benchmark.read_effective_run_config 跟随 run.resolved_config，在 run 状态和 flock owner 验证后读取。仅字段缺失的 legacy run 使用根配置并应用原 GPU 覆盖；显式空值、越界、丢失、结构错误或 allocation 矛盾均报错，不回退 frozen 配置。历史实验身份消费者仍读原文件，不重算其 config_sha256。

当前 Ours Codex requested/effective：context_window=131072、自动压缩阈值 104857 确实写入私有 Codex 配置；远端实际容量尚未实测。max_tokens=20480、temperature=1.0 和 request_seconds=300 保留配置声明，但本路径 enforce_output_budget=False，既无适配器软提示也无原生 output cap，temperature/thinking cap 未应用，300 秒不是新 RPC 硬截止。三个 applied/enforced 标记仍为 false，阶段 3000 秒和现行工具期限不变。native/stage/job envelope 仍是不同层级，每个最终 response 路径只有一个发布者；RPC、usage baseline/checkpoint、原始 rollout 和逐响应收据保留。异常结算与正常结算共用当前 call/thread/turn 去重，保留已知增量与未知窗口，不补造执行结束时间，不叠加 checkpoint/wrapper 账单。

## 2. 完整执行链路

确认的目标链路：Fix→W0→轻量全局执行事实＋五Q原统计与完整context index→一次A12（问题意向与评价原理→定向批量取材→完整声明/preparer→正式prepare冻结→完成critic/fixtures→self_test）→选中唯一Q的方向包装配→逐问题并行A3→每问题Top1组成C_t→A4自由完整程序集→可信开发wave→仅在本轮A4程序集内按官方指标选E_t→原stats/matrix/tool_usage→A5自主池维护→以E_t进入下一外轮／冻结最新E_t→原validation→held-out。A12工作顺序及新晋级规则均待§26实施；当前代码和历史运行仍使用其原规则。没有强制程序计划、trial_report、quality eligibility或与旧生成工具的强制接口继承。

## 3. 资料、准备与 I/O 边界

records.history/statistics/winner 与 context_index.ordered_entries 完全保持。Rebuffer 六包仍从最近三轮 fresh 选原 trace（原 36 配额和 Q 判定不变），case 仍从完整允许 wave.rows（含可信 incumbent 引用）收集，而非只用包内代表执行。

### 3.1 一次公共装配与精确准备

工作区工具的Python环境由同一`workspace_tools._tool_environment`默认设置`PYTHONDONTWRITEBYTECODE=1`，避免普通导入产生提交字节码附件；原最终完整文件集和最后可信自测绑定仍严格验证，科学源码或输入在通过后变化继续使旧收据失效，不忽略额外文件、不补签回执。campaign只在当前全局cancelled Event已设置时传播InterruptedError，历史局部任务取消沿原interruption分支记录，健康任务继续，不合并不完整分支；不改变Agent、科学回合或恢复门禁。

A12 前 services.analysis_packet 只装配轻量全局公共事实与五 Q 原 history 数量统计，不调用全局全量 packet 装载原始 trace、点云和附件，也不完整装配五方向包。公共调用事实来自原 TrustedTrace.read 验真的 monitor；分别记录任务结果、公共 operation/status/明确错误/已有检查点、覆盖与来源，无 context 的 raised 调用仍保留，不做根因或工具收益推断。context 只按明确 capture/原 invocation 关联，不能按 seed/顺序猜配对。原 Monitor 新执行直接保存返回调用的 capture_id，缺少旧关联仍是 not_recorded。A12 验收 1–3 个问题后，controller 在本外轮按唯一 Q 各调用一次 services.packet(...,Q,"A3",...)；同 Q 问题各持独立外层 packet 深拷贝及 material 字典，底层不可变文件可共享。target/preparer/case/critic/epoch/会话/冠军均独立。方向 history 的原内容和筛选不变，无跨外轮缓存。路径在生成时前缀化为 history/global 和 history/directions/Q，删除 _route_packet 的 JSON 全字符串重写。程序集、payloads、dependencies 和同一 capture 的必要 snapshot 在本次内存装配共用原引用，trace/monitor/program 只加载一次；不持久缓存、不跨外轮复用。A3 已授权方向包保持原历史程序及附件；A12/A4 初始材料只含当前程序及本角色合法依赖，诊断历史 context 经原生 packet_read 按签发 operation/entry_id 读取。完整原始证据仍留在 Host，不因简报瘦身删除。公开 observation 简报来自最近已完成 wave，不固定叫 W0。

仅 merge_contexts 使用 load_trace(...,verify_files=False)，原 trace manifest 的 SHA/执行身份/tool index 仍校验。实际访问的 monitor/index/context bytes 继续 TrustedTrace.read 或逐条 sha256 验真；未访问大附件不再全读。正式 verify_trace、Native/wave、原 scorer/reference binder 全保留严格验证。

prepare_cases({"problem_id":"p01"}) 只接受清单 ID。target.context_operations **必须非空，且解析为 index 中实际存在的 exact operation**；其余 context 不送 preparer。沿用原成功/失败/程序轮换、每 seed 最多四个有效 case、单 context 独立执行、InputUnavailable、进度缓存及首次成功冻结。完整来源不因预筛缩成 Q 经验包。每问题单独 prepared/versions/cases/epoch；没有额外条件语言或并发调度器。

Host 先冻结材料，再从同一事实对象确定性生成多行机器包 task_packet.json 与分角色 inputs/brief.md，最后生成 prompt 和 capability/job 身份。common 与对应角色模板单次组成 system_prompt，user prompt 只含生成的 brief，职责规则不会以包内普通数据的优先级发送。首次请求直接注入简报一次，无需先选择入口或 cat 单行整包；两份原始提示均冻结，system_prompt SHA 进入 capability，两者进入 job 身份；续跑先检查运行时兼容，再读取原签发 prompt/材料/版本并核对 system 摘要。A12 直接获得目的、测得分布、程序位置、公开观察形态、参考目录和评价闭环；A3 获得完整 I/O、允许决策/依赖、正式反馈和固定 smoke；A4 获得候选完整 I/O、精确 alias/use_plan、拒绝消费和程序位置；A5 获得按版本的分层真实 Host 统计。工具目录保留名称/签名/用途/限制及冻结合同的非schema接口元数据原键值（包括单位、帧、顺序、缺失/失败语义）、依赖和精确alias合同查询；完整schema由同一工具对象按需批量读取，没有按source_tool特判或新索引平台；原生 packet_read 复用既有 StageTools 与同一 Reader 实现。

原生 `packet_read` 在 A12/A3/A4/A5 及 Codex/DeepSeek harness 的同一 StageTools 中注册。例：`packet_read({"sections":["execution_summary","context_catalog"]})`（A12）、`packet_read({"materials":{"operations":["EXACT_OPERATION"]},"view":"summary"})`（仅 A12）、`packet_read({"sections":["contract","feedback"]})`（A3）、`packet_read({"source":"incumbent"})`（A4 完整业务源码集合）、`packet_read({"tools":["EXACT_ALIAS"]})`、`packet_read({"sections":["maintenance_evidence"]})`（A5）。参数严格拒绝未知字段，查询只读且处于原阶段预算；在 before_publish/finish_workspace_jobs 之前返回，不取消普通工作进程。prepare_cases/self_test 仍走原发布屏障。初始目录和示例按角色存在项生成，未知 section/source/alias 列真实注册项；未 prepare 的 prepared 查询明确 not_prepared，不触发准备。

Reader 实例显式绑定 inputs 根，case_data 内部解析也显式传根，不修改 Host 全局 INPUTS/sys.path；Host 使用稳定包导入，工作区 CLI/公开函数只是同一实现的兼容包装。只有 A12 持原 source_index/source_identity，查询每次复核索引摘要并用原 ContextIndex.load(source=False) 验证原 context SHA、capture/operation/entry；目录不暴露 data_file/trace_ref/offset 或 Host 绝对定位。初始只展示 operation 数量与标明 example 的结构/身份预览，完整目录与原始值可定向分页取得。诊断阅读不调用 preparer、不生成 epoch/prepared/检查通过收据，不把阅读顺序、entry_id 子集或分页位置变成正式案例名单。原正式 sampler、seed 配额、平衡和程序轮转不变。

每页沿用 complete/source_version/export_version/offset/next_offset 与 JSON pointer 无损片段协议；大数组摘要与 full 原值导出分开，长 schema/enum/字符串可完整续页。完整导出位于 outputs/reads/packet_<内容摘要>.json，exported_complete 与 displayed_complete 分列，版本冲突和伪造同名导出拒绝；目录/文件/critic 草稿 symlink 均不得扩大 Host 读取/写入范围。原始 NaN/Inf/复数公开 codec 语义与合同数值校验保持分离。整源读取验逐文件 SHA，保留 imports、常量、装饰器、嵌套 helper；incumbent 的函数查询只定位主入口，其他模块用逐文件注册 source ID，不跨模块猜同名函数。普通规模完整当前业务源码按文件以原文代码块只在 A4 brief 展示一次，元数据不再重复嵌套转义源码，保留逐文件SHA/source ID；实际输入容量不足时明确未全部展示，并给出单次 source 查询的完整导出；运行时和冻结工具依赖只给注册入口。

A12 prepare 成功后的基础 case 读取不依赖 critic.json，返回公开 inputs/context、冻结合同、来源且 native api=None。仅显式 include_reference_diagnostics=true（必须 cases+problem_id，固定草稿位置）解析参考；草稿缺失为 not_configured、配置错误为 invalid_configuration，不掩盖已发布材料的 SHA/身份/路径损坏。native 不构造 critic API、不运行 critic、不注入资产 sys.path；工作区既有 read_case 在已配置 critic 下保留 API 行为。A3 api 始终 None，不获得私有 reference；A4/A5 不获得 source-index 能力。

读材料和导出不改变 inputs/grants/submission，因此不使已通过 self_test 收据失效；真实源码、冻结合同、依赖、验证器或 case 变化仍拒绝/失效。保留 A12 原稳定输入＋当前问题 prepared material_files＋bundle 的精确绑定，不新增粗粒度排除。stage_runtime_revision 覆盖当前 reader、case loader、事实投影、Monitor 与相关原运行库；StageTools 对已签发 task_packet/stage_context 的 SHA 和当前 role/workspace/runtime 继续验真。原会话、预算、grants、job/恢复身份不重签，旧已签发阶段仍须原 runtime。

A12 必须调用 `self_test({"problem_id":"p01"})`。共享检查器验证全部实际 case 的输入适用性/参考绑定/可评性、真实函数签名、严格数值返回、独立 same-case pair_id better/worse 与 boundary fixture、确定性，以及关闭 optional 诊断参考时 score/READY 不变；fixture 是有限合成单元样例，不是新增 case。事件的角色、检查点或声明参考不满足时，自测与真实执行均由 Host 保留 unknown，不调用 checker，也不对未执行 checker 施加数值返回校验；实际调用过的 checker（含其自己返回的 unknown）仍按原 metrics/missing 规则校验。独立预期状态不匹配使用已有 FixtureError 报告 expected/actual、JSON pointer 和未满足的前置条件；仅有不可执行事件样例时明确 checker 未测试。每参考明确 required true/false；optional 仅诊断。critic 的 classify_case 只接收 inputs/context 和必要参考，无候选、输出、case ID、seed 或旧成绩。未覆盖事件/分类分支明确 not_tested，不冒称物理检查已通过。critic_math 提供通用几何/角度 primitives 与独立单位检查；不新增任务专用评价引擎。

首次成功 prepare 同时冻结该问题的 id/Q/problem/use_plan 全条目，包含文字表述；这是原宿主 load_prepared 已执行的合同。published prepared bundle 直接携带同一 request.problem，A12 self_test 仅复核当前 problem_entry；最终统一用 problem_manifest 验证全局 1–3 条目，并继续复核原 target/preparer。Agent 在最终编辑后按问题运行原自测，不能在准备后润色问题元数据而仅重测 critic。没有新增阶段、重准备兜底、忽略文字差异或旧包缺字段默认值；preparation_revision / stage_runtime_revision 使已发行旧阶段保留原运行时。

prepare 在版本 bundle 与当前问题 bundle 中发布同一份确定性 summary：ok、preparation_version、case_count、排序 seeds、稳定 seed_counts、source_seed_count、seed_coverage、exclusion_counts、attempted，以及 inputs/... 相对 index_path/field_schemas_path/errors_path。沿用原统计分母，source_seed_count 仍包括未选 operation 的来源 seed；native 返回与 Host 冻结 summary 复用这些字段。仅原 Host/native diagnostics 包含耗时、operation 预筛数量、隔离调用数及累计 wall；时钟不写入公开 bundle，不进入请求或 case ID。发布后、冻结前中断仍以保存的 complete/progress 重入，版本 bundle 字节不因重试耗时改变。空 case 不形成成功冻结。摘要描述覆盖与排除，不是 critic 分数、READY 或任务成功率；不回填历史 bundle。

A3 保留完整授权公共 case 的 inputs_ref/context_ref、方向公开失败证据及允许的参考实现，不以 smoke 五条缩小学习输入。A3 不发布 executable critic、私有 reference payload/resolver、self_test/worker/call_core 等评分执行器。A4/A5 同样只发布所需数据/合同/公共运行接口。正常检查统一原生 Host self_test，检查所需受信 runtime 由 Host 注入隔离 clone，并由 validator_revision 绑定版本。运维 CLI 复用同一校验实现，默认唯一 attempt；显式既存目录和初始化异常返回结构化失败且不覆盖原报告。-B 导入检查不产生提交目录 bytecode，严格布局检查保留，不泛化忽略未知文件。CLI 报告不是 Host 凭证，也不作为 Agent 推荐流程。

完整 input_schema 与 output_schema={normal:JSON_SCHEMA,rejection:JSON_SCHEMA或null} 在首次 prepare 前提交；input_description/output_description 解释字段/单位/坐标/姿态顺序与 missing/null/空数组/负例；output_handling 给出 A4 消费每个输出分支的规则。标准 JSON Schema 2020-12 完整验证深层及全部元素，拒绝外部引用和非有限数。canonical_value 沿既有 codec 保留 ndarray 的 dtype/shape/items、tuple、complex、datetime/timedelta 表达。样例 value_schema/input_schemas 明确只是 sample_structure_preview_not_contract。每个 prepared input 验证完整输入合同；提取/结构错误明确停止，不通过排除困难负例制造覆盖。合同随原 preparation/problem_state/epoch/implementation/Pool/Builder 传递；真实 dispatch 对显式 inputs 与 preparer 产出使用同一冻结 input_schema，非法输入记运行/合同错误。合法显式 scope.call(...,inputs=...) 保留。物理 runtime registry 只含执行需要的 I/O，简报渲染和 critic epoch 不混入物理身份。

critic.json 显式 metrics 列表，每项 name/role(gate|ranking|diagnostic)/semantic/unit/reference/applicability/missing(error|unknown)/scopes；简单 gate 用 ge/le/eq 和有限字面 threshold，可用 output_pointer 绑定输出字段。共享 helper 核对必要 gate 与 READY/effect pass 的一致性；ranking/diagnostic 不作为 gate。复杂判据仍由 critic 加独立边界样例检查，不能声称证明任意数学或物理语义。fixtures 在零 worker 静态预检中检查记录类别、字段/枚举、case/metric 引用、独立答案来源和 schema。better/worse 的 pair_id 必须相同 input/context/reference/parameters、不同 output，仅配对内部排序；不强制无关 case 全局高低排序。每 gate 覆盖满足、边界、越界和缺失，并核对实际测量。独立来源说明不是机械独立性证明；解析字面样例、可信数值 invariants 与可验证参考分别记录局限。event 自带 context/subjects/checkpoint，不要求 dummy case；缺参考/检查点保留 unknown。

Host 回执在 Agent 不可写的 host_checks；inputs/checks 发布统一 {summary,details} 诊断结构，短回执保留 fixture_id/line/json_pointer/expected/actual/problem_id 及可读 details_file。A12 凭证绑定稳定公共依赖、Host 注册的当前 prepared material_files 及其参考闭包、当前问题源文件和单条元数据；不绑定另一问题的新 prepared 输入或整份 problems.json 的无关改动。新增 p02/p03 不使 p01 过期；修改自身 helper/schema/source/input/reference 仍失效，全局 manifest 最终统一校验，不自动重测所有问题。原随机/资源、环境锁、运行库与精确依赖版本继续绑定。A3 各候选缓存独立，修改一个只重跑其原五条，card 变化只重检格式。最终 sealed 字节必须匹配 returncode=0/state=complete/passed=true 的 Host 回执；已接受/拒绝阶段不增模型修复回合。结构检查不代替任务成功，A5 数字沿 Host 表，不将自由文本笔误变成事实。

公开机器人坐标合同唯一维护于 `configs/agent_tools/contracts/lift2_tool_contract.json` 的 `coordinate_definitions.lift2_tcp`。Lift2 物理 TCP 原点为 gripper_center，局部 +X 为 approach、+Y 为夹爪开合轴、+Z 为 binormal；R 将 TCP 局部向量映射到各接口声明的参考系，预抓取沿 -R[:,0] 位移且保持姿态。接口以 coordinate_ref 关联，由 `robolab.agent_tools.contracts` 展开、独立复制并渲染；未知/循环引用报错，普通 JSON Schema $ref 保持。Ours catalog/Pool/工作包/brief/Reader 与 ASPIRE、CAP-X 使用同源定义；world/base、XYZW/WXYZ、单位、参考点和 offset 仍逐接口明确，原始抓取模型转换、相机与其他机器人不继承该 TCP 约定。坐标规则不选择任务抓取方向、误差阈值或重试策略。复用 orientation_error_xyzw 等已有函数，q/-q 等价，无效形状、零值和非有限值仍报错。

Reader 严格区分冻结原始证据字节、public codec 恢复后的 Python 值和模型展示。materials 在原 ContextIndex 身份/SHA 校验后恢复公共值再展示；正式 preparer 的输入及原始证据不改。summary 显示小值及 ndarray dtype/shape/摘要/非有限计数，tuple 身份保留；full 提供所选完整值和原有无损分页/导出，不能把摘要声称 complete。`case_fields` 选择既有公开 case 顶层字段，`material_fields` 选择公开 context 顶层字段；`sections/fields` 仍只筛 section，不引入 JSONPath。非法字段/组合明确失败，投影先后均受原角色、问题、来源身份与路径授权约束。多 case 共同准备合同只展示一次；完全相同的实际输入通过内容身份共享展示，所有 case 关联和正式分母保留，不按形状/长度/摘要合并。prepared 首屏先列版本、case 索引、公共合同及覆盖，再列大型材料清单。初始执行事实区分 returned/raised、False/0/null/缺字段/未记录/无法投影及合同已声明的公共结果字段，不展开深层输出结构、不因任务失败生成局部因果归因。

原生 packet_read 的分页响应直接给出 `next_query`，精确保留 selectors、fields、summary/full、problem 与诊断开关，并绑定下一 offset 和本次 `export_version`；`source_version` 只标识签发包。更改查询后不沿用旧 offset/version，错误版本仍拒绝，不自动重试或复位。records 与完整响应封套分别受原 15000／20000 字符边界限制，完整导出和 displayed_complete 区分保留。material 条目在投影前列出精确 `available_fields`；工具返回值是 context.observation，entry_id/seed/program 等是另列目录元数据。原生 schema 的 sections 取已签发 available_sections，A12 才提供 problem_id/materials/prepared/stage_status，公开 case 查询仍只给 A12/A3；服务端原授权和签发身份继续复核。A3 初始 brief 注入与交付校验共用常量生成的 submit.json 对象示例、三目录及每目录 tool.py/card.json 清单。所有文件写齐后调用原 self_test({})；Host 不替 Agent 生成算法或科学内容。预期查询／缺文件错误返回结构化失败和准确参数说明，不生成通过收据、不放宽正式验收。

A12 的 authoring reference 从现有 validator 共享字段/枚举/函数签名和 fixture 期望规则生成，随初始 brief 注入；已注入事实可直接使用，无阅读凭证或必须再读一次的要求。A12 可选 `inputs/authoring.py` 的 output_fixture/classification_fixture/event_fixture、prepared_case、write_fixtures、coverage_summary、bind_parameter；直接 canonical JSONL 交付同样合法。prepared_case 复用 load_prepared_case 并独立复制解码值。prepare_inputs 接收已解码公共 context，直接返回符合 input_schema 的字典，Host 绑定原 context，不返回 inputs/context 包装。Agent 显式提供科学判断、独立 expected/answer_source、事件/参考可用性和参数；helper 只复制/编码/校验机械格式，不执行 critic/candidate、不补科学答案。显式 parameter→metric 绑定从同一 caller 值生成 parameters 与字面 threshold，冲突报错，未绑定值保留，不自动匹配/挑选阈值，critic 读 api.parameters。必要 gate 不替代充分 READY，原断言容差及边界规则不变。

A12 `packet_read({"sections":["stage_status"]})` 在读取时由原声明、首次准备冻结、当前精确 binding 与 Host 回执派生，区分未声明/未准备、已冻结待查、当前字节通过、通过后改动、失败或不完整；回执存在本身不是通过。每问题独立，状态不落新数据库、不修改 task_packet，动态内容版本进入原 export_version 防止混页；压缩恢复可先读短状态与当前交付，再补缺失事实。原 self_test 内静态预检集中报告独立 JSON/Python/必填项/签名/fixture 错误，保留 file/line/JSON pointer/expected/actual 和详情入口；解析失败跳过依赖检查，其他独立文件/合法行继续，未解析完整 fixture 集不制造覆盖假错。未隔离执行提交代码被禁止，原完整覆盖、隔离执行、整包缓存、最终可信回执与 accept_critic 冻结路径保留。authoring、公共合同/resolver/catalog、Reader/投影源纳入原 stage_runtime_revision，旧签发阶段不能混用新语义恢复；展示导出不进入正式物理评分身份。

新 Stages 装配只求值一次既有 published_runtime_files(role)，读取为固定 bytes；同一批 bytes 同时用于发布和 packet 源索引，A12 的 helper:authoring.py、helper:critic_math.py、helper:case_data.py 缺失明确失败。material、task assets 与 runtime 同路径内容冲突拒绝，相同内容可复用；不整体公开 checker_runtime_files，不向后续角色增加 A12 authoring/critic 权限。初始 brief 只给短参考与注册函数查询入口。Reader 返回 case.full_query 时保留显式 include_reference_diagnostics 的 true/false 及 case_fields/problem_id，不自动开诊断，不复制旧 summary 页的 offset/version；完整视图仍使用原导出和分页协议。

坐标解析只处理 tools[name] 元数据与其显式 coordinate_definitions 引用链，其余字段 deep copy。input_schema/output_schema、业务示例及 $ref/$dynamicRef/$defs/properties/items 保持原结构，同名业务字段不作为坐标槽。solve_ik 的输入参考点与 offset 含义由共享 JSON 声明：请求 EEF 原点只有在 offset 为零时与 gripper_center 重合；物理 TCP 定义、实际偏移和 world/base 变换未改。Ours、ASPIRE 和 eval 仍从共享合同生成说明。

运维 CLI 的 fixtures 选择在静态预检前 resolve 并验证 submission 边界；相对路径仍按进程 cwd，允许 submission 内兄弟目录，越界及指向外部的 symlink 在读取/hash 前拒绝。a12_static_diagnostics 的可选 keyword-only fixtures_path、原 fixture_preflight、隔离执行、错误文件定位和 fixture_sha256 使用同一选定路径；内部错误定位统一相对问题目录，单点转换为 workspace 相对路径。被拒绝路径不赋给实际 fixtures_path，最终 hash 为 null。native A12 self_test 仍只收 problem_id，CLI 不能产生可信 Host receipt，也不替代正式 canonical 交付。

### 3.2 L2 接口、参考绑定与历史 IK

每个参考都绑定到当前 case 的目标实体和采集时刻。最小元数据为 `entity`、`semantic`、`frame`、`unit`、`capture_id`；图像还含 `camera_id` 和图像帧。输出“可见点云 OBB 中心”时，应按同帧可见区域构造该中心，不能拿物体 prim 原点代替；指定目标由输入／任务绑定，不能让候选改成离其输出最近的另一个物体。

公开查询词和采证目录中的实体 ID 可能不同。对已核实的场景，A12 随新发出的工作包交付名称对应表和修订号。S05 把修订号绑定到 critic 的参考声明，离线评价和真实检查点沿用该版本。解析时核对该次采集目录中的完整场景 prim，优先尊重采集时已经登记的实体和别名，还须满足原有时刻、相机、帧和单位条件。未经核实的名称保留不可用。已发出的旧工作包、已结束的方向及已冻结的旧 critic 沿用原口径，原始物理执行和 Benchmark 任务评分保持封存。

| 能力层 | 功能与权限 |
|---|---|
| L1 公开接口 | 公开图像、状态、公开计算及实际执行接口；部署程序只能使用该层允许能力；离线 worker 只挂载满足历史输入一致性的只读计算子集 |
| L2 事实接口 | 同期实体位姿、可见 mask、相机、关节状态／轴／限位、几何与接触等；由脚本采集定时真值并为 critic 和效果检查提供参考。推理阶段直接读资产；已授权的执行快照也可按文件查看 |
| L3 规则／几何辅助 | 关闭。阶段工作包不挂载人工经验模块及规则文件，阶段提示和可调用能力清单不提供 L3 |

L2 原生入口共 13 个，包含一个目录和 12 个只读测量。目录直接返回字典。测量成功时返回 `Reading(data, stamp, source)`，`stamp` 含环境 ID、物理步、回合步和仿真时间（秒），`source` 说明读数来源。读取跨步或原生能力不可用时返回显式错误。图像另有相机帧号。

| 原生接口 | 输入 | 主要输出 | 作用 |
|---|---|---|---|
| `scene_catalog` | 无 | entities、joints 的 ID 与 prim 映射，相机与机器人 ID，查询分组 | 区分实体、关节与传感器，查当前实例登记身份 |
| `get_part_structure` | entity_id | 部件与父级 prim、类型、刚体／碰撞标记、关节与两端刚体 | 检查模型的实际连接关系 |
| `get_pose` | entity_id | 世界系原点 XYZ（m）、四元数 XYZW、参考点与 prim | 定位实体、比较相对位姿 |
| `get_body_velocity` | 刚体 entity_id | 世界系质心线速度 XYZ（m/s）、角速度 XYZ（rad/s） | 判断移动、转动或停止 |
| `get_surface_geometry` | entity_id | meshes，含世界顶点、面拓扑、边界与网格路径 | 量尺寸、形状与表面距离 |
| `get_collision_geometry` | 可选世界 AABB `bounds_world`（2×3 m），`detail="mesh"` 或 `"bounds"` | 与区域相交的启用碰撞形状、世界几何或保守边界、近似方式 | 检查障碍与空间余量；表示 USD 碰撞源几何 |
| `get_camera_state` | camera_id | 世界位姿、内参、图像大小、帧号、传感器时间、字段可用性 | 标定、坐标转换、帧对齐 |
| `get_visible_mask` | entity_id、camera_id | H×W 布尔 mask、可见像素数、实例 ID、相机及帧号 | 衡量指定视角的实际可见区域 |
| `get_robot_state` | robot_id，默认 robot | 根与连杆位姿、关节位置／速度、末端与夹爪记录、字段可用性 | 检查机器人自身状态 |
| `get_joint_axis` | joint_id | 类型、轴方向、世界锚点（m）、局部与世界关节坐标系、两端刚体 | 定位铰链／滑轨，核实连接 |
| `get_joint_limits` | joint_id | lower、upper，转动用 rad、平移用 m | 读取模型定义的行程范围 |
| `get_joint_position` | joint_id | 原生 articulation 自由度坐标（rad 或 m） | 读取当前关节量；无原生坐标时报告不可用 |
| `get_contact` | body_a、body_b，`detail="forces"` 或 `"points"` | 法向力向量（N）与传感器元数据；points 另含接触点（m）、法线、分离量（m） | 核对指定物体对的实际接触；详细点需要相应传感器配置 |

实际测量分两步。仿真采集器在调用前后记录已配置的通道，S07 的离线评价和 S12 的真实效果检查再按实体、时刻、坐标系与单位选取所需参考。采集器可记录的原生数据、快照可派生的测量、critic 可声明的参考类型各有自己的范围。

A12 自行组合测量，在 `evaluate` 和 `check_effect` 中给出离线评分及真实效果判定。当前工作包为每种参考列出主体类型、语义、单位、坐标系与可用选择字段。读取面板本身的位姿直接用实体；读取关节可绑定上下文中的关节 ID，也可在绑定实体的同时显式声明 `joint_id`。后者逐个检查点核对关节 prim 和 USD 两端刚体，只有与当前实体精确相连才可取数。同名关节处于不同子树时目录提供可区分的完整标识。没有选关节时沿用直接查询语义，实体到关节的自动选择仍待决定。

A12 声明的 26 类参考由上述读取器及封存的仿真事实提供。各行均隐含同一次执行的 capture 与采样边界。实体／关节参考可通过 `entity_binding` 从公开 context 字段选择，也可通过 `entity_id` 显式指定已记录场景目录中的精确 ID，二者择一。后者适用于公开调用参数是自由查询文字、与登记 ID 不同的情况，由 A12 自行选定实际资产，评测脚本按 ID 读取。关节可直接选择关节 ID，或选择实体后显式给出 `joint_id`。返回记录含 `available`、`value`、语义、坐标系、单位和采集编号；critic 使用已声明的参考 ID 调用 `reference_api.resolve(id)`。

| 参考名 | 输入主体／附加绑定 | 输出及用途 |
|---|---|---|
| `entity_origin` | 实体 | 世界 XYZ（m），测实体原点位置 |
| `entity_orientation` | 实体 | 世界四元数 XYZW，比较朝向 |
| `rotation_since_reset` | 同一实体，含同回合重置锚点 | 相对重置的旋转幅度（deg），衡量姿态变化 |
| `body_linear_velocity` | 刚体 | 世界质心速度向量（m/s），衡量移动 |
| `body_angular_velocity` | 刚体 | 世界角速度向量（rad/s），衡量转动 |
| `surface_bounds` | 实体 | 可视模型顶点的世界 AABB 两角（m），衡量外形范围 |
| `collider_bounds` | 实体 | 其 prim 子树下启用碰撞体的世界保守 AABB 两角（m），估计碰撞范围 |
| `part_structure` | 实体 | 部件记录列表，分析层级与连接 |
| `camera_state` | 相机、帧号 | 相机位姿／内参／帧信息，核对视点 |
| `visible_mask` | 实体、相机、帧号 | 可见区域布尔矩阵，用于图像区域比较 |
| `visible_geometry` | 实体、已采集的相机和帧号 | 可见点云定向包围盒中心，世界 XYZ（m），定位实际可见部分 |
| `joint_axis` | 关节 | 世界单位方向向量，比较铰链或滑轨朝向 |
| `joint_anchor` | 关节 | 世界 XYZ（m），定位关节锚点 |
| `joint_limits` | 关节 | 有限的上下限对（rad／m），检查行程范围 |
| `joint_position` | 关节 | 原生自由度读数（rad／m），检查当前关节状态 |
| `joint_geometric_position` | 关节、同帧轴与限位 | 两端坐标系推算的关节量（rad／m），附平移与旋转残差，用于几何估计 |
| `opening_angle_from_closed` | 已登记闭合基准的转动件 | 相对完全闭合的有符号开角（deg），衡量打开程度 |
| `opening_distance_from_closed` | 已登记闭合基准的滑动件 | 从完全闭合沿开启方向的有符号位移（m），衡量拉出量 |
| `closed_angle_residual` | 已登记闭合基准的转动件 | 与闭合姿态的整体旋转误差（deg），衡量关合偏差 |
| `closed_distance_residual` | 已登记闭合基准的滑动件 | 活动锚点距闭合锚点的三维距离（m），衡量关合偏差 |
| `joint_transverse_distance` | 已登记闭合基准的滑动件 | 垂直滑轨轴的位移幅度（m），衡量偏轨程度 |
| `robot_state` | 机器人 | 根、连杆、关节及夹爪状态记录，检查机器人姿态 |
| `historical_ik` | 机器人 | 冻结的模型和当时基座／关节状态，供历史 IK 计算；求解另传目标位姿、手臂与是否使用升降轴 |
| `contact_forces` | sensor_id、目标实体 | 世界法向力向量（N），量化该体对受力 |
| `contact_points` | sensor_id、目标实体 | 每个传感器刚体的接触点、法线、法向力及分离量，核对接触位置 |
| `held_target` | 目标实体、手臂 | 布尔值，核对指定手臂当时持有的对象 |

参考默认读取检查点的 after 边界。若同一次调用采集了前后两端，A12 可分别以 `sample_phase` 声明 before、after，再在自己的判定中计算变化。只有 after 的公开观测无法补出 before。对声明 consumer_completed 且确需 before 的参考，Monitor 在真实 scope 起点按需采 before、关闭时采 after；未声明不增加此采样。event.operations 关联实际公开 invocation_id、参数、capture 与返回；scope 外动作不归给已关 scope，完成公开操作与完成 consumer 分开。缺少离线评分所需事实时在候选生成前冻结共同 case plan，必要私有参考缺失为 unscorable，S12 缺少真实检查所需事实时把该项记为 unknown 并记录缺失引用。S11 检查缓存执行是否满足新声明的采集需求。外轮以 Benchmark 的任务结果结算，A12 的局部工具判定单独统计。

A12、A3 的查询必须落在各自可见记录或明确供应输入来源的封存快照上；没有快照支持时返回 unavailable。不能查询当前活跃环境，冒充另一个历史时刻。L2 的通用测量仍可用于这些快照。

快照文件另带 `SnapshotScene` 本地解码和分析方法。这些调用使用已采集的数据；下表补充原生读取器之外的公共方法，便于检查完整接口范围。

| 快照方法 | 输入 | 输出／用途 |
|---|---|---|
| `available_queries` | 当前快照和边界 | 已记录的查询、参数、状态和缺测原因 |
| `analyze_joint_position` | joint_id | 几何关节坐标、单位、残差和假设 |
| `analyze_pose_change` | earlier 快照、entity_id | 两端的平移、相对旋转、间隔及可算出的平均线速度 |
| `get_state_transition` | earlier、实体与关节 ID 集合 | 选中实体位姿及关节轴在两端的变化 |
| `get_contact_transition` | earlier、两个接触体、detail | 两端接触检测状态及最大法向力 |
| `get_action_effect` | earlier、公开动作记录、选中实体及关节 | 动作记录与对应的端点变化 |
| `measure_geometric_relation` | 两个实体，relation 为 distance 或 direction | 原点间位移、距离、可定义时的单位方向 |
| `check_candidate_pose` | 候选点／带边界的位姿、clearance_m | 对保守碰撞边界的检查结果及违反间隙的形状 |
| `check_candidate_trajectory` | N×3 采样点、clearance_m | 离散点检查结果及首个违规点；检查范围限于采样点 |

工具 worker 和最终程序不挂载私有事实 reader，不读取 critic、READY、评测系统效果判定或工作包私有附件来决定动作。Agent 可利用特权信息分析通用方法，但不得把某个 case 的私有真值硬编码进工具。

已核查仓库快照 `85ea7f04868dcc4704ae6f99cf05547e9e16122f` 的 L1 `solve_ik` 是当前状态的只读查询：输入世界坐标 XYZ 和 WXYZ，使用当前状态 warm start 与确定性多起点，返回完整 20D 目标；`include_lift=True` 可联动所选手臂与 joint4，底座固定。它依赖当前 `ctx.motion`，不能直接替历史 case 评分。

历史 IK 使用只读 `evaluate_ik(snapshot, pose, arm, include_lift)`：固定当时根／底座变换、有序完整关节、TCP／法兰与 offset、机器人模型、求解版本、warm start 和随机条件；每候选从同一冻结状态开始。返回 `FOUND`、`NOT_FOUND`、`UNAVAILABLE`；找到解时给出 FK 位姿残差、限位及实际检查范围。有限预算未找到解不证明数学上不可达。

`SnapshotScene.check_candidate_pose` 是目标点／给定 AABB 与场景保守 AABB 的检查；`check_candidate_trajectory` 检查离散 XYZ 点。这两项均为快照几何计算。它们不代表历史 IK、全机器人外部碰撞、连续扫掠或抓取稳定性。旧特权人工策略与运动包装已移除。待实现能力保持 unavailable，不能仅因名称存在就写入可用目录。

### 3.3 保留的待定方法

以下两项沿用之前的待定状态，本轮清理不替用户作决定：

- 未指定 joint_id 时，是否允许脚本自动沿实体关系选择关节。现行实现需要 A12 显式选择实体／关节，名称对应只处理已核实的同一实体。
- Agent 自编新底层仿真采集器的交付和运行权限。现行实现允许 A12 组合现有 L2 参考和普通数值算法，尚不安装 Agent 编写的仿真插件。

## 4. 并行、物理执行与 MPS

本轮 v6 的实际 CPU、模型/GPU、owner 与清理验收见 §16–§18；保留本节既有所有权、物理执行、阶段隔离和恢复边界。

原生启动统一经过 evaluation_app_startup：进入原 resident namespace 后先按 NUMERIC_ENVIRONMENT 的 1 线程初始化 NumPy，再在本次 SimulationApp 构造中显式配置既有 4 线程 native 上限，构造后恢复环境合同和 SDK 默认配置对象。Isaac Sim 5 默认 limit_cpu_threads=32 会覆盖 OPENBLAS_NUM_THREADS/PXR_WORK_THREAD_LIMIT，单靠外层环境和 Kit argv 不能保持数值库合同；不修改安装包源码，不新增运行模式或模型参数。独立 ASPIRE/Ours 入口和共享 resident 使用同一启动实现。

AppLauncher 构造后恢复构造前的 SIGINT/SIGTERM 处理者，构造失败同样恢复。SDK 的 SIGINT 直接 shutdown/unload 插件、SIGTERM 直接调用 SimulationApp.close，不能代替 evaluator 的策略 writer 关闭、采证、封存和退出顺序；两路原生入口仍由原 evaluator/监督者持有取消与强制停止职责。

FactRecorder 继续在原 before/after 边界冻结原值、策略结束后编码、按原捕获顺序提交同一字节配额。后端拥有的静态局部点数组设为只读；法线和 hole indices 仍在原采样边界保存 USD COW 值；策略结束后，原 owner 在每个相邻编码批次前将其转换为独立只读 NumPy 数组，用原公式重建 world vertices/bounds 并验证数值；后台仅写无损归档，不调用几何重建或读取 Vt/SDK 对象。既有 array_cache 每个 mesh/字段只保留最后一个精确相等的冻结值及转换结果；不同值重算，可变 NumPy 数组和 Python 容器不做身份复用。在既有单次 finalize 的 array_cache 内，每个不可变 mesh 只保留最近一个精确 transform（dtype/shape/bytes）对应的 world vertices/bounds。相同值复用，变换改变则重算；可变或借用数组不做身份复用，其他法线/拓扑/元数据仍取各自冻结值，每条 stamp 不合并。摘要散列用弱引用核对数组身份，避免保留所有旧姿态的大数组；缓存在原 finalize 结束清空，不跨 trial、问题或运行。不是新 Rebuffer/数据库，不改变采样、参考、Case、数学计算或配额。

同一 finalize 的 array_cache 还复用未变化只读数组的原 deflate 字节流，避免姿态变化使静态拓扑/法线重复压缩。仍由标准 ZipFile 与 NumPy NPY writer 写完整 NPZ、计算 CRC/长度/ZIP64；缓存按成员名、弱引用数组身份、完整 NPY header 与精确内容摘要核对。借用只读视图每次重新散列以检测可变 base；可变数组不复用，过期弱引用的压缩数据及时清除。原整包复用、hardlink、reading JSON、NPZ 字节、采证顺序和字节配额不变。

强制退役先向原 native owner 发 SIGINT，在原已有 10 秒 communicate 等待内允许它关闭上下文和已登记 writer；仍未停止才沿原 MPS 客户端退役及原强杀路径处理。实际 wait/资源释放才可确认退出；MPS 退役未确认时保留原句柄、jail 和失败状态，不补签整树停止证明。结果收尾按最新用户授权设为 600 秒（见 §20.1），活动策略和 MPS 30/60 秒控制期限保持；收尾失败沿原协调器最多重试两次，不新增清理进程。

A4 从真实公开观测构造候选输入时，立即保存原 tools.latest_observation() 返回的规范 context，供冻结 preparer 使用；不要在后续公开调用后才取 latest，也不要丢弃原 capture/entity/camera/frame。原公开 API 的 Open3D 对象 ABI 与历史 context 的数值字典表示保持各自语义，由已有 codec/context 接口衔接，不增加手写转换或改变原 API。tools.effect 的区间应覆盖实际输出消费。活动池成员与冻结程序依赖分开：移出活动池不会删除已封存实现或破坏旧别名，A5 不应以“保证 incumbent 可解析”误认必须保留活动条目，原自主决策和未测试标记继续保持。

程序包准入由唯一 Builder.verify 执行：files/hashes 同键、program_id/program_hash/原 hashes 身份一致，封存目录/常规文件/非符号链接完整，必要 tool/preparer/helpers 和同一依赖闭包完整。入口 alias 与 package/code.py 都对原 code 摘要，registry 从同次校验 JSON bytes 解析并与 descriptor 比较。TaskServices.program、manifest 派生、cache.ensure（含命中）、评测/恢复和 robot_job 执行边界均不能绕过。robot_job 将 verifier 返回的同份 bytes 交 publish_bytes；resident/native 末端对原 hashes.code.py 核对，不再读可变 alias 建立新基准。独立 --replay-code 必须是相邻 descriptor 声明的同一路径，字节偶同也不替换；检查早于 manifest/MPS/native。完整 registry 的科研身份与 runtime_registry 的物理身份仍分开，合法 checker/epoch 变化保留原物理复用，不把路径、时间或 program_id 塞入 execution key。

每批任务从同一已提交池建立私有分支，互不看到批内其他任务更新。批末合并新增和无冲突修改。互斥旧版本替换保留批初条目并记录冲突，下一批继承合并池。私有分支的原交付、统计和冲突证据保留。

每任务使用互不重叠的 GPU 组，Ours 资源校验的单卡上限为六 worker（保留早先三卡各六的授权能力，不改变其他默认）。2026-12-02 本轮按用户最新指令实际使用六卡、各三 worker，每任务两卡共六 worker；旧四 worker 实验记录保留。v4 的每 slot 由 durable ProcessJobs 监督一个 robot_job --serve，复用 OursTrialExecutor/SimulationApp；同 slot 通过跨进程锁串行处理请求。request、程序、seed、目录、Monitor、FactRecorder 及 policy 进程按 trial 独立；当前请求通过命令参数绑定，不能继承上次 LYT_OURS_TRIAL_REQUEST。普通任务失败仍可复用，基础设施失败必须退役；未确认停止不重派。开发、validation、held-out 分服务与 scratch，阶段边界先关闭前服务，任务 finally 清理所有槽位。ASPIRE 默认物理执行协议不变。seed 按既有映射固定到 GPU，同卡 worker 共享该 GPU 的待执行队列，不再将 seed 模余组永久固定到某一个 worker；多卡组的 worker 不跨 GPU 取任务。所有输出、日志、会话、缓存和 scratch 位于 /data-training/lyt/outputs/。导航缓存路径显式设定，执行期间保持固定。

Builder 的工具预检唯一来源是每个 A4 程序目录必需的 tool_requirements.json：{"aliases":["trial_w01_p01","pool_tool_02"]}，不使用生成工具时必须显式交 {"aliases":[]}。宿主只校验对象/字符串列表/去重/当前可用 alias，解析为确切版本 required_tool_sites；原声明文件与 registry 同时封存并由 verify 按原 alias 复验。已删除变量传播、字符串/作用域推理和任意 .call 扫描；普通 client.call、变量、分支、getattr(scope,"call") 不再被静态规则误判。完整工具 catalog/aliases/sites 仍可供 A4 选择；声明的是可能使用，实际使用只计 Monitor.calls。PublicPolicyExecutionMixin 在环境和公开 API 可用、policy 代码尚未执行的 Monitor.bind 边界预检：空集合零 tool worker；非空复用原 PolicyProcess 和注册/停止机制，仅创建一个，prepare 后通过同一 runtime.dispatch 的 prepare_only 分支导入依赖，不调用 run 或物理 API。预热失败在动作前退出；实际 dispatch 不再启动 worker。Scope.call 在 preparer 导入前检查声明，Monitor.invoke 在真实 dispatch/调用记账前用自己的冻结 registry 再检查一次；绕过 Scope 或篡改 policy 端 registry 也不能调用未声明版本。此类错误明确为 program dependency declaration error，属于程序合同错误，不归为工具离线效果或仿真器故障。嵌套依赖沿原闭包预加载，无需把内部依赖另作直接 alias 声明。monitor.tool_preflight 记录需要数、prepare/preload 秒数及真实外层调用数，嵌套调用仍用原 calls 关联。

资源所有权分为稳定 service_tmp（OursTrialExecutor.task_tmp/resident 身份）与每 execution/attempt 的 policy-tmp；逐请求 --ours-trial-request 携带后者，不通过常驻环境变量切换。PolicyProcess 创建即登记到本 trial Monitor，包括主 policy 和 tool worker，异常清空 env._policy_process 不丢句柄。PrivilegedResident.run 是 trial 统一收尾者：执行结束 → 关闭所有登记策略/写入者并确认 → finalize 已冻结 capture/封存 context/monitor → 发布当前 request/execution 绑定回执 → 决定复用。Monitor.close_processes 与 seal 分离，不以原生结果文件或 complete/reusable 单字段作为证明。实际 cwd、/tmp/scratch、输出均属于本次 policy 目录，native-response.task_tmp 记录该真实路径；不公开整个 service/实验/facts。共享 ResidentLift2Evaluator.run 仅新增可选 policy_task_tmp，缺省仍保持 ASPIRE 原目录和同 trial 多轮解释器状态。

PolicyProcess.close 幂等且保留停止句柄/状态；已 ready 的 namespace 发出 SIGKILL 后若原五秒等待未结束，保留可信 launcher 并沿既有 reaper 等待，未 ready 的 bootstrap 仍使用原 5+1 秒关闭。正常 launcher 等待 namespace PID1 退出才能证明子树停止。强杀 launcher/后台回收未确认不以 PID 消失或 process=None 充作成功，不删除仍可能被使用的临时资源，改由既有 ProcessJobs/service retirement 退场。关闭一个失败仍尝试其他进程，保留原异常和清理诊断。monitor.json.trial_finish（ours-trial-ownership-v1）绑定请求摘要、execution/seed/phase/program/policy_tmp、各进程证明及执行/证据完整性；response 和 ack 必须一致，ResidentSlots/NativeTrials/恢复读取端共同核验。trial policy_tree 与 service_process_tree_stopped 分开，健康空闲服务不冒称整个服务停止。正常成功、任务失败及原正常 policy timeout 均须证明停止且证据完整才可复用；reset/transport/rebuild/采证失败或停止未知保留 UNKNOWN 并退役，无可信 S/F。用户取消清理后退出，同 request 只观察原执行，旧 service 未停止不允许新 attempt。ResidentReplayExecutor.run 在原接收循环内也检查当前 cancel_event，包括 Isaac 初始化；首次取消向原 native 进程发送一次 SIGINT，使原 trial owner 先停止 writer、封存冻结证据，再由同一 worker 调既有 close(force=False) 退出 service，并抛 InterruptedError。取消接收截止点为原启动／物理截止点与取消时刻加同一个后处理常量（当前 600 秒）的较早者，不续期；没有响应或退役失败仍走现有严格退役并保留原错误，不能产生可信 S/F 或自动重跑。TrialExecutor.close 沿原 pool.shutdown 等待 worker 收束，不增清理器／重试；正常超时和任务判定不变。

进程身份读取的 ENOENT／ESRCH 退出竞态统一处理：只有 /proc 根仍可验证且该 PID 目录确已消失才返回无进程；目录仍存在、权限不足、身份不完整或 /proc 不可用继续报检查错误。该判断不替代 Supervisor 的 subreaper／ECHILD 整树证明，不据采样补签旧 false 收据。

停止等待期间保留 RPC 通道，待原 process.wait 结束才释放通道，避免提前 EOF 触发解释器自行析构并与强制停止重叠。namespace 已 ready 时，close 直接由可信 launcher 的专用 SIGUSR2 handler 向自己 fork 的 PID1 发 SIGKILL，launcher 继续 waitpid；原五秒快速等待未完成时交给同一既有 reaper，不强杀正在确认 namespace 的 launcher，也不提前清空句柄或删除资源。最终仍须真实 wait 返回、资源收尾完成才能证明停止；bootstrap 未 ready 保持原 TERM 五秒→强杀／一秒／既有 reaper 路径，强杀分支仍不能生成可信整树证明。

工具预检位于 policy_execution_activity(True) 之前：policy prepare→初始观测→Monitor.bind 公开 API/需求/worker prepare/preload→policy_execution_started。ResidentReplayExecutor.run 的原启动 watchdog 从请求开始生效，收到 trial_started(policy_activity_events=True) 后沿原规则重置启动期限；在 policy_execution_started 前仍由该启动 deadline（原值 600 秒）覆盖预检，之后才切到原活动策略余额。setup/preload 卡死走原 ResidentInfrastructureTimeout→原 Supervisor/MPS 清理，不新增超时或改变任务执行预算。

Ours 的 PublicPolicyExecutionMixin 在既有 policy_execution_finished 事件之前通知当前 Monitor.begin_finalization，截止点取自同一个 aspire_execution._POLICY_RESULT_GRACE_SECONDS（当前 600 秒；2026-12-06 用户明确授权扩大到十分钟），重复通知不延长。Monitor.close_processes 先向本 trial 所有登记进程请求停止，再以同一绝对截止点的剩余量等待其原停止事件；setup 未执行过 policy 时不新发后处理等待。外层原 Supervisor 期限仍有最终效力，主动取消导致外层期限更早时照常退役，不因内部等待刷新外层计时。没有第二份业务预算或新 reaper；收尾失败重试按下述原协调器门禁执行，等待计入原 native 后处理和 resident request_seconds 墙钟，不归为排队／恢复排除。原 policy 执行限额、Agent 阶段预算、ASPIRE/CAP-X 的 trial 内解释器状态和默认目录保持。

独立 ours_family.evaluate 在 NativeTrials 创建后立即向既有 ExitStack 注册 close，正常/异常/取消按 native.close → mps.close → 环境恢复退出；evaluate_programs phase 前关闭上一服务的责任保留。主入口、CAP-X/manual 与验收入口使用原 ExitStack/现有 closer；cleanup_on_exit 只是保留主要异常、附加清理错误的适配器，不拥有资源。MpsPool.close 尝试全部 _owned，任一未确认则汇总抛错并保留 owner/quarantine；全部确认才正常返回。业务收据不因清理失败被改写，整体也不宣布关闭成功。模型池在 lease/writer 清理完成前保持可用。

MPS 由启动器按 GPU 创建本实验私有服务，删除共享服务附着参数和分支。GPU 所有权锁防止重复占用，持久所有权记录防止未清理的服务在启动器退出后被误认为已释放；只允许相同实验清理自己的遗留服务，不按路径猜测接管历史服务。

MPS 的有界 /proc helper 仅用于外部控制器检查：先按 Linux comm（含截断形式）选择 MPS 候选，再严格校验 exe 和原 GPU 环境，候选读取未知仍报错。私有服务用 `nvidia-cuda-mps-control -f` 启动，直接交给现有 ProcessJobs/subreaper 拥有控制器和服务器后代；service-job 绑定原 job、pipe、UUID 和启动参数。原 native Popen 启动后，在同一服务事务锁内登记 PID/start/boot 客户端句柄并检查隔离状态。退出／恢复不再读取同一登录 cgroup 内无关进程的 environ；仅操作原服务 job、已登记客户端和本服务控制命令的原 owner。原始服务 job 的整树停止凭证未知、绑定不符或已登记 owner 不能退出，仍明确失败，不能以 PID 抽样替代整域证明。历史 daemon/cgroup 收据保留，使用原运行时处置，不叠加旧格式兼容清理分支。

退出和恢复共用一处跨进程事务锁，删除重复进程内锁及另一套恢复锁。队列按活跃等待者分配足够的事务等待时间，四 worker 同时退出不再受固定 90 秒排队限制。控制命令、服务启动、/proc 检查和清理均有截止时间；进程已 SIGKILL 但仍不能退出时，命令执行器不会再次无限 wait／communicate。/proc 检查在有界辅助进程中进行，避免驱动异常使主控制器卡在读取进程信息。

客户端列表查询及终止后的确认查询各允许 30 秒，客户端终止请求允许 60 秒。协调预算按活跃等待者数乘以完整事务预算（两次查询、终止及收尾）推导；当前每事务 180 秒＝60＋2×30＋既有收尾余量 20＋原服务 job 停止观察 40，最后另加 5 秒。服务观察 40 秒覆盖现有 ProcessJobs 的 TERM 3／KILL 30 秒及发布，并非延长模型、策略或结果期限。supervisor 的清理状态与等待使用同一推导预算，删除另一处固定 85 秒假设。查询仍超过上限或终止无法确认时，记录真实基础设施异常并隔离，不将慢查询无界延长，也不将失联当成退出成功。

正常退出需要收到成功确认；确认超时后重新查询客户端，只有新查询确认已离开才能接受这次超时。失败会立即记录隔离原因、命令输出及状态，阻止新试次派发。Ours 收齐当前槽终态后协调当前任务 GPU 的私有服务恢复；故障服务与其已确认归属的客户端作为一个范围停止，之后才重新启动服务。通用 supervisor 只向原生任务主进程请求退出，不向 CUDA 后代直接发信号绕过 MPS。保留 UNKNOWN，可信执行复用；原 UNKNOWN 收据不改写。恢复统一经过 confirm_original_stop：核对原 request/attempt/manifest、dispatch/service/job 与原 program，仅接收正确绑定的 subreaper_owned_descendants_v2 整域停止收据，再另存带终态摘要/作用域的 recovery_clearance。owners 名单全部消失、PID 复用、父进程消失或旧 clearance 都不把 terminal=false 升级成已停；无 record 与有 UNKNOWN 使用同一门槛。匹配的 ack+response+trial_finish 完整时重建原 trial，不重跑。仍不能确认停止则明确报基础设施错误，不盲目重派。一次恢复后仍失败即上报。恢复不选控制器或其祖先进程，不操作其他实验／其他 GPU 的服务。

2026-12-06 用户确认的收尾重试：仅结构化 failure_phase=finalization 的 UNKNOWN 在同一物理 execution key 下获得最多两次重试，初次加重试最多三次；不可变 attempt 记录跨 cache／resume 计数。可信 S／F 直接复用，F 不重试，其他基础设施错误沿原一次恢复，取消／未知异常不新增重试。原 proof 通过、槽位 drain 和原 MPS 协调退役／恢复均是重派前置条件；任一原停止证明失败仍禁止重派，不补签或建立兼容层。原 owner 的停止期限到达而 worker 仍活时，同样须在 owner 退出前协调原 cohort 退役。详见 §20.1。

新 UNKNOWN 的 stop_evidence.terminal、terminal_identity 和 terminal_ref 来自同一次原 Supervisor result.json 读取，ExecutionCache.ensure 仍严格比较原收据和绑定身份。ResidentSlots 的 service_process_tree_stopped、receipt_error 只进入派生 diagnostics，由 NativeTrials 的失败分支及正常记录读取，不污染原 terminal；无原收据保持未知。有 record 与无 record 均沿此原始含义，不删字段规范化旧 UNKNOWN，不补签或覆盖历史收据。

服务已隔离时，仍存活客户端的退出请求不再反复查询失联控制面。客户端原 owner 先有正常关闭机会；退役失败后，在原事务锁下停止已隔离私有服务的原 subreaper cohort，取得 CUDA 服务整树停止凭证后，才回收其登记客户端。通用 native supervisor 只有核实该原 MPS job 的绑定整树停止凭证后，才能按原通用路径清理剩余后代；否则继续禁止绕过 MPS 强杀 CUDA 后代。主 worker 已退出而仍有后代时，原 supervisor 保持 subreaper 所有权，在既有 5 秒正常收尾观察后请求同一私有服务协调停止，再继续原范围的回收和 ECHILD 检查；不得先退出并留下 false 证明，再用外部 PID 消失补签。协调失败仍 false／隔离。原始隔离原因和基础设施异常保留；停止不等于恢复，收齐槽终态后才执行既有的一次服务重启与原执行重派门禁。未知仍失败，不因新 cohort 的停止凭证改写旧 job 收据。

同一批原生 case 的一次恢复预算也覆盖进程已确认停止的独立基础设施 UNKNOWN（如 PhysX 显存分配失败）。收齐槽终态后通过同一执行缓存续跑，已可信的 case 直接复用，UNKNOWN 另建 attempt；只有隔离标记存在时才恢复 MPS，健康服务不重启。仍不能确认旧进程退出则缓存拒绝重派，第二遍仍失败即上报，不追加 Agent 推理、任务失败或无限重试。监控在 UNKNOWN 收据产生后即告警，不等其他槽结束；后续可信 attempt 完成后转为历史异常。

2026-12-02 用户要求基础设施故障先处置再继续：run_native_slots 首个异常即在原队列加锁停止本波新 seed 领取，在途调用先收束；随后仍只沿原关闭／隔离／停止证明和一次恢复流程，不跳过 UNKNOWN 发布不完整波次。未处理的异常或取消同样停止新派发并保留原异常，不新增自动恢复。robot_job.serve 在进入既有 executor.close 前置位原 cancelled Event，重复取消不再中断关闭过程；初次运行期取消仍按原 KeyboardInterrupt 传播，没有第二套清理器。

_process_identity 只有确认 PID 消失或 zombie 才返回 None，权限、/proc、boot-id 或解析错误保持 ProcessInspectionError；子进程枚举不以缺失 glob 抹掉错误，继续尝试已知归属的清理并保留诊断。supervisor 在 status.json 发布 running、cleanup、terminal 状态；cleanup 记录更新时间、活跃 PID 与截止时间，并兼容四 worker 正常退出排队。停止失败也发布 result.json，不再无限等待；控制器能识别仍存活但清理已过期的 supervisor。原生有效执行仍使用既有启动 watchdog 和活动策略预算，不额外套缩短评测的总墙钟时限。UNKNOWN 与可信任务失败分开记录。

效果统计严格区分 runtime / output_quality / execution_effect / task_outcomes，删除混合 display_success_rate。无执行效果声明为 not_requested，纯感知可由输出质量证明用途。缺测为 unknown+reference_unavailable，有明确实体连接/单位/坐标帧冲突才标 binding_error；未到检查点为 checkpoint_unreached；checker_error 保留 error_domain 和 evaluation_complete=false，不移出覆盖分母；checksum/不可变版本/trace 损坏仍严格抛错。联合效果单列且执行/effect 去重，关联任务结局不充当独立因果贡献。

## 5. v3 实现与验收（历史，原记录保留）

本轮将 v2.11 的已完成六任务记录作为历史证据。旧源码、文档和原测试完整归档于 /data-training/lyt/outputs/ours_simplification_20261127_000827/before.tar.gz，校验清单为同目录 before_sha256.json。历史成绩和原始实验文件保持原路径。额外共用文件与相关说明修改前的全文／校验清单分别见同目录 additional_before.tar.gz、related_docs_before.tar.gz、shared_evaluation_selection_before.py 及其校验记录。

实现检查覆盖配置清理、固定 critic、内轮执行（当前 0／1，旧 0／3 回归保留为历史）、首次新程序选择、目录更新、工作包精简、L3 清理及完整最终评测。2026-11-27 再次按用户原句追踪具体函数和异常分支后，确认此前“全部达到要求”的结论过满：主流程已改，但异常隔离、工具依赖打包、本地自测和 MPS 仍有缺口。下表是已有实现及测试证据，不代表任意输入及硬件故障都已动态遍历；§5.4 保留修复前发现，逐项修复见 §5.5，当前单内轮三任务完整实测及最终核验见 §5.6。旧实验补测不能混作新版六任务效果成绩。


### 5.1 逐项核对

| 要求 | 当前实现与核对结论 |
|---|---|
| 演化结束后固定走完最终评测 | controller → evaluate_frozen → 共用 validation 选择 → held-out → complete；当前三个任务均完成五外轮、各 24 个 validation 及 24 个 held-out 执行，程序身份、独立 seed 集及 trace 校验通过，见 §5.6 |
| Fix 只作为首次程序参考 | 首次开发矩阵仅含新程序，后续仅含新程序与演化 incumbent；无有效新程序仍消耗外轮；三外轮选择与无有效程序分支均通过 |
| 关闭交付修订重试 | 无 delivery_retries 配置、修订 prompt 或回修分支；验收失败仅记录；同会话连接恢复仍保留 |
| 删除 A3→A2 回退 | 每方向每外轮一个固定 critic；A3 只交候选；三内轮及失效内轮推进通过 |
| 当前预算 0／1 | 证据充分条件不变；低失败率跳过方向，否则仅执行一次 A3 与离线评分。旧 0／3 验证保留为历史 |
| Agent 仅交阶段功能 | A1 目标与 preparer，A2 评分／判定，A3 工具和说明，A4 程序，A5 池更新与经验；身份、实际依赖解析和发布由脚本完成 |
| 删除无实际用途的验收 | 已删 JSON Schema、好坏排序和确定性校准、来源／父版本／依赖手工声明、证据白名单、已读回执、部署表和 binding 表、opcode 输出使用证明、强制工具卡分析类型 |
| 全局包删除离线结果 | 全局 history 在读取 evaluation 前返回；A4/A5 无离线 result、case、诊断及对应附件。方向包保留相关记录 |
| 工作包可自行测试 | 提供同版字段检查、case 加载、API/event 构造与公开读回放；正式池和前内轮候选别名及依赖齐全；本地检查不要求提交回执 |
| 阶段独立会话与并行隔离 | 新实验每个完整逻辑 stage 创建独立 thread；同阶段连接恢复复用原身份与剩余预算。五方向并行/批末合并保持原控制器。mock 验证真实 start/resume 分支与冻结输入保护；§5.6 的18条跨外轮会话是旧实验事实，不作为新布局实测证据，见 §5.9 |
| A5 仅维护池 | pool_update 只接受实际目录操作、可选分组与经验；无下一轮维护请求通道或预设决策约束；失败保留原池 |
| MPS 退出及恢复 | 移除共享附着；单一跨进程事务锁；队列按等待者留足时间；命令／进程清理有界；状态和错误及时发布；失败不直接杀 CUDA 后代或冒充清理成功。真实服务失联、UNKNOWN 保留及自动恢复见 §5.6；最终三个私有服务关闭、所有权释放且无本实验残留进程，不代表驱动故障永不再现 |
| 旧代码与多余模式 | F09 所列无用字段／参数及调用已删，另删旧 BOUNDARY 常量、无效 scope 声明、contracts_hash 和静态覆盖推断；已移除 evolution_only、旧 Fix 成绩导入、手工 manifest／跨版本开关、旧特权策略、L3、fixture／legality／read_evidence 模块、历史独立启动入口及连带测试；仍适用的 L2、数据及费用回归保留 |
| 最新任务与版本验证 | 六个已有 ASPIRE Fix 均按当前任务输入重新生成并验证 manifest；历史 Fix 输入不同只记录来源，不导入旧分数；续跑为修复后的执行代码保存新 manifest，原件保留；任务／Fix／资产／scorer 改动仍明确拒绝混入 |
| 费用统计 | 唯一口径仍为 §1.4；当前实测 13,838 份唯一响应，逐阶段／任务合计与原生收据独立复算完全一致，无重复或冲突；5 个中断用量缺口及无账户费率单列，不称完整账单 |

`task_manifest.json` 保留导入时原件；`task_manifests/<identity>.json` 保存脚本实际使用的不可变运行记录，`current_task_manifest.json` 是当前引用。新执行按当时记录入账，已完成收据和最终报告继续引用自己的原件。Fix 的实际本地导入依赖自动解析后复制到本实验，Agent 无需填写依赖声明。

Ours 配置主体保留以下运行参数；共享 MPS 附着入口和相关分支已删除：任务顺序、批次宽度、外轮预算、证据分配阈值、阶段时间预算和抽样种子。原来用于陈述固定方法的“开关”已改为直接实现。GPU、并发、输出目录、Fix 来源和断点续跑仍是启动输入。代码改为 v3，不把 v2.11 的交付格式作为兼容分支保留。

### 5.2 首次实现时的验收证据与范围（历史）

- 回归：58 项通过，包含真实离线隔离进程、数值库异常、输入／输出编解码、场景参考与单位、开合基准、原生用量去重、会话恢复、三内轮、跨内轮工具依赖、helpers 导入、演化程序选择、维护失败推进、完整结算、执行代码修复后的续跑和 Fix 依赖独立保存。日志：`/data-training/lyt/outputs/ours_simplification_20261127_000827/regression_final_accepted.log`。
- 六任务 Fix 导入与 30 份真实打包器输出全部通过。mock 用于代替模型提交，不调用模型；检查实际文件、角色输入和共享对象。结果：同目录 `package_audit/verified_final.json`。本次结构检查的 stage_context 为 264 字节，提示正文为 2,753–4,941 字节；这不是实际模型 token 用量。
- 单卡四原生 worker：四个开发 seed 全部取得可信终态，工具执行与输出效果检查均为 pass。结果：同目录 `native_probe/verified.json`。
- 真实 held-out 路径：四 worker 的 seed 25–28 全部取得可信终态。结果：同目录 `final_native_probe/verified.json`。两项原生检查使用只读取位置并计算的受控程序，不执行任务动作；任务失败不能解读为方法效果成绩。
- 真实 MPS 故障注入：退出确认丢失、兄弟 worker 继续运行、隔离阻止新派发、恢复私有服务和新 CUDA worker 启动均已核对。结果：同目录 `mps_live_round3/verified.json`。前两次失败日志保留；其中恢复先发 quit 等待已连接客户端的问题已修复并复测。
- 未启动新版六任务 agent 演化。实际 token 节省和成功率需要新版正式实验测量，不能由包大小或受控测试推断。

### 5.3 旧实验缺失最终评测的补做

v2.11 已冻结的 task_19、15、12、23、20 补做 validation 和选定程序 held-out；task_11 已完成的 held-out 原样保留。补测不生成新候选、不调用 Agent、不重写旧演化收据和历史分数。为执行完全相同的旧程序，旧 Ours 运行代码从归档载入，私有 MPS 使用已修复基础设施；原程序文件逐一验证。

补测输出独立存放于 `/data-training/lyt/outputs/ours_simplification_20261127_000827/historical_final_completion/`，作用域、实际代码清单、冻结程序及逐 seed 事件均保留。五个任务现均已完成，逐任务 report.json 的 status 均为 complete，总 complete.json 已发布；加上 task_11 已有成绩，六任务都有 held-out 结果。此前 final_comparison/tasks.csv 仍需回填这次补测，不能把缺失列当作未执行或零成绩。此项不计作新版架构的六任务正式结果。


### 5.4 再次逐句、逐函数复核（修复前，2026-11-27）

本节保存当时的发现与原结论；下面的“未修复”状态以当次复核时间为准。后续执行的修复及当前验收以 §5.5 为准。

本次按最近五次相关对话（包括此前的六任务统计要求）拆成 50 条：29 条已完成或已有相应证据、17 条部分完成、3 条报告待补齐、1 条尚未实测。这里统计的是原句需求检查项，不是 50 个代码改动。此次只审查、复现和修正验收记录，没有修改实现代码、没有新增模型调用。

审核覆盖 Ours 生产代码、提示词、配置、测试及它直接调用的共享启动器、模型服务、原生执行器、MPS 和最终选择代码。已保留 72 个 Python 文件的原始校验值与 592 个函数／方法／嵌套函数及调用清单；这不等于 592 项动态测试。重新执行原有 58 项回归全部通过，新增受控复现仍发现下面的遗漏。测试通过不能据此升级为“所有链路无问题”。

审核证据根目录：`/data-training/lyt/outputs/ours_v3_function_audit_20261127_033825/`。`requirements.json/csv` 是逐条原句、结论和代码定位；`functions.json` 是函数调用清单；`paths.json` 是链路／分支检查；`findings.json` 是未修复问题；`confirmed/reproductions.json`、`supplementary/reproductions.json` 是复现结果；`regression.log` 是本次 58 项回归日志。实现文件的审核前后校验未变，旧文档全文和校验单保存在该目录。

| 编号 | 原句要求拆项 | 当前结论 |
|---|---|---|
| R01 | 所有任务都必须完成最终 held-out | 已完成／已有证据；58项回归通过；历史5任务补测 complete.json 已生成，task_11原成绩保留 |
| R02 | 分析旧实验外轮无提升原因 | 部分完成／存在缺口；已有结果表；尚缺逐任务逐外轮的工具/程序变化与结果不变的完整归因 |
| R03 | 逐方向查内轮实际交付、执行和失效原因 | 部分完成／存在缺口；方向轮数表已有；此次追通代码，但旧125个方向的逐项内容诊断未全部整理 |
| R04 | 比较旧实验程序实际代码差异 | 报告尚未补齐；program_id含研究元数据，不能用ID变化代替源码差异；缺逐外轮源码差异汇总 |
| R05 | 核实旧各外轮对最新候选的实际使用 | 报告尚未补齐；新代码记录selected/unselected；尚未将旧各外轮编程引用与实际调用完整汇总 |
| R06 | 统计旧重试原因并修复提示/验收 | 部分完成／存在缺口；旧delivery repair51次：A1=10 A2=30 A3=9 A5=2；新提示改过，仍发现A2字段延迟崩溃/A5类型漏接 |
| R07 | 区分A2原交付修订和critic重写 | 已完成／已有证据；A2交付repair30次，A3要求critic_revision17次；两者不是同一类重试 |
| R08 | 移除交付失败后重新query修订 | 已完成／已有证据；Ours未传required_files，通用runtime交付repair循环不可达；回归覆盖失败后一次退出 |
| R09 | 保留原会话模型连接恢复 | 已完成／已有证据；原writer停止+session已知+预算未尽时仅infrastructure_recovery；回归通过 |
| R10 | 删除A3→A2及提示/交付/配置支持 | 已完成／已有证据；固定critic；无修订交付分支；三内轮回归通过 |
| R11 | 完整解决MPS退出、隔离、恢复及不阻塞 | 部分完成／存在缺口；真实故障注入覆盖若干路径；_stop_tree=False之后仍有无timeout wait，且共享MPS入口隔离不足 |
| R12 | 所有内轮分配只取0或3 | 已完成／已有证据；默认cap3；证据充分且低失败率cap0；0/3回归通过 |
| R13 | A4/A5全局包无离线case/result/诊断 | 已完成／已有证据；global在读取evaluations前返回；方向结果仅q分支挂载；30份真实打包器检查 |
| R14 | 删除全局离线记录打包分支 | 已完成／已有证据；共享方向挂载循环仍保留，global selection没有results，不能把方向复用代码误判残留 |
| R15 | 定位首轮token并验证精简作用 | 尚未实测验证；已按需引用且删global离线记录；264字节索引与2753–4941字节prompt不是实测模型token，新版未跑真实Agent |
| R16 | 删除evolution_only等固定方法开关 | 已完成／已有证据；Ours拒绝--phases；无evolution_only或旧critic/delivery模式 |
| R17 | 最终流程直接固定且无跳过分支 | 已完成／已有证据；包括W0全成功、无演化程序、外轮用尽、续跑；heldout完整才complete |
| R18 | 检查全部参数及可达路径，不只删指定开关 | 部分完成／存在缺口；已逐参数检查；--reuse-mps-from仍可进入Ours且恢复可能影响同服务其他作业 |
| R19 | 删除无用分支和历史遗留代码 | 部分完成／存在缺口；大块旧模块已删；calls/prior_task_ids/unused parameters/final_rows字段残留 |
| R20 | 只把Fix设为首轮初始程序 | 部分完成／存在缺口；current_program符合；后续最近3波历史仍可能附带W0及Fix源码，不能解释为Fix完全不可见 |
| R21 | 首轮只在有效新候选中选E | 已完成／已有证据；首轮matrix programs+None，不含Fix；接受最多8个有效程序 |
| R22 | 外轮2起使用E作current_program | 已完成／已有证据；回归覆盖三外轮；首轮无有效E则后续current_program=None |
| R23 | 后续比较新候选和旧E | 已完成／已有证据；success/progress排名，平局留incumbent；Fix不混入 |
| R24 | Fix与E仅在最终validation竞争 | 已完成／已有证据；validation选择后只有winner进heldout；不按heldout回选 |
| R25 | Agent只交目标/preparer/critic/tool/program/池决策 | 已完成／已有证据；无人工执行manifest、发布表、来源证明等交付 |
| R26 | 取消Agent手工来源/父版本/身份声明 | 已完成／已有证据；身份由脚本计算，内容引用用于保存记录，不要求Agent生成 |
| R27 | 不要求手工依赖；自动处理可用工具 | 部分完成／存在缺口；A3普通import自动重写；A4动态别名漏打包，前内轮模块未挂载 |
| R28 | 删除任务细节和质量门槛等非必要验收 | 已完成／已有证据；已删Agent输出JSON Schema、严格分析标签、好坏排序校准、确定性校准和强制读回执；必要入口/JSON检查保留 |
| R29 | 解释预览构造与格式失败，并清除过严门槛 | 部分完成／存在缺口；旧输出schema要求已去除；输入来自Agent preparer+脚本采样；尚有A2字段错误可拖到真实结算而非交付阶段处理 |
| R30 | A2聚焦两个执行入口与参考/参数 | 已完成／已有证据；critic.py evaluate/check_effect +可选critic.json references/effects/parameters |
| R31 | 最小必要验收且坏交付不得卡住任务 | 部分完成／存在缺口；已复现notes=[]外泄AttributeError、subject_roles=1延迟TypeError、finite1e30排名InvalidOperation |
| R32 | 删除A2好坏排序/校准验收 | 已完成／已有证据；A2无校准排序；A3候选排名是内循环实际选择所需，不应一并删除 |
| R33 | 取消Agent哈希交付，不让Agent服务记账 | 已完成／已有证据；Agent无需计算哈希；脚本完整性/去重标识仍自动运行 |
| R34 | 所有阶段提供功能性交付样例 | 已完成／已有证据；样例为泛化标量/字典接口，没有任务解法或Benchmark成功阈值 |
| R35 | 交付样例与工作区允许按提示本地自测 | 部分完成／存在缺口；第二内轮声明round_01_tool_01却缺tool_round_01_tool_01.py，实际host离线调用可执行但Agent导入自测不成立 |
| R36 | 删证据白名单/已读回执等无用限制 | 已完成／已有证据；提供真实可用catalog/记录；读取不需receipts；无强制先读完才验收 |
| R37 | 参考接口、提示、实际包与运行一致 | 部分完成／存在缺口；同执行不同capture的root不同，被拒跨checkpoint对比；另有A3模块缺失 |
| R38 | A5只维护和记录、不限制下一轮 | 已完成／已有证据；无维护请求通道；notes/groups可选经验和检索标签，下一轮仍Agent自主决策 |
| R39 | 无新程序也按结果/剩余外轮结算，不因没有新执行冻结 | 已完成／已有证据；NO_VALID_PROGRAM消耗外轮并继续；止于全成功或max_outer |
| R40 | 追踪具体函数、调用及所有阶段路径 | 已完成／已有证据；本次生成72文件592函数/方法/嵌套函数清单并追踪入口→结算及直接共用依赖；不是592项动态测试 |
| R41 | 区分必要脚本职责和Agent职责 | 部分完成／存在缺口；手工元数据已去除；checker/evaluation身份仍嵌入code.py导致纯研究元数据变化重跑物理执行 |
| R42 | 无价值逻辑直接删除而非包装保留 | 部分完成／存在缺口；部分无调用字段/参数仍存在；尚未彻底清理 |
| R43 | 修改后按每条要求复核并保留真实证据 | 部分完成／存在缺口；58测试通过不代表完全符合；此次复现未覆盖错误，§5已据实更正，尚未修复这些新发现 |
| R44 | 整理6任务轮数/重试表 | 已完成／已有证据；6任务、125方向、97条各类重试/重跑记录；不要把物理重跑全算Agent修订 |
| R45 | 整理每阶段时长及重叠关系 | 部分完成／存在缺口；529条Agent阶段时长已有；缺同时间并行工作完整时间轴汇总 |
| R46 | 每外轮成功率表 | 已完成／已有证据；31行含W0/未完成边界，需按status解释，不能把未结算当0 |
| R47 | 补齐所有任务heldout后更新最终成绩汇总 | 报告尚未补齐；五个补测已完成，加task_11已有heldout六任务都有结果；旧tasks.csv尚未回填新补测 |
| R48 | 逐阶段和任务统计原生用量并去重 | 已完成／已有证据；已分cache hit/miss/output，native response去重；新版真实运行还未启动 |
| R49 | 同任务ASPIRE逐项比较 | 部分完成／存在缺口；Token基线及evo范围已有，最新补测heldout尚未回填；无定价或账单不能声称实付金额 |
| R50 | A1–A5与ASPIRE阶段平均统计 | 已完成／已有证据；35行分阶段/任务聚合；重试口径与model response数量需分列 |

以下是实际追踪的调用链和分支，不是只按文件名判断：

| 阶段 | 函数调用 | 分支与结论 |
|---|---|---|
| 入口/配置 | `scripts.benchmark.main → load/unified → resolve_config → OursCampaign.run` | 参数拒绝、最新任务检查、Fix来源、resume、私有/共享MPS；F10剩余入口 |
| Fix与W0 | `OursCampaign._manifest → import_fix/frozen_fix → make/verify/refresh_task_manifest → Builder.initial → execute_wave` | 历史分数不导入；W0全成功直接冻结；可信缓存与UNKNOWN分开；核心符合；最终结果已有 |
| 方向预算/并行 | `records.allocate → controller._search_directions → ThreadPoolExecutor(5) → Direction.run` | 0跳过、3独立运行、5方向汇合；DEFER和无输入；符合；未捕获异常仍可穿透Future |
| A1→输入预览 | `TaskServices.packet → Direction.stage_call → Stages.run → accept_target → make_preview → IsolatedCalls.execute` | 首次bootstrap、preparer异常、input_unavailable、每seed采样上限4；结构符合；输入质量频率需真实实验 |
| A2冻结critic | `Direction.stage_call → accept_critic → reference_catalog/resolve → frozen_cases/epochs` | 入口缺失/JSON错误方向失败；固定critic，不回A2；F02字段类型漏检 |
| A3三内轮 | `Direction.run → propose/new_tool → tool_dependencies → score_all → ranked → final` | 无候选/坏候选消耗轮、critic/case失败、READY或cap3、Top3交接；F03数值异常；F05自测模块缺失 |
| A4程序构建 | `TaskServices.packet → Stages.run → TaskServices.programs/_build_programs → Builder.build/seal` | 至多8有效程序、helpers、工具别名、部分拒绝、全无程序仍消耗外轮；F04漏绑定；F07元数据耦合 |
| S11真实执行 | `execute_wave → ExecutionCache.ensure → run_native_slots → NativeTrials.run → ProcessJobs.submit/wait → robot_job → TrialExecutor → PolicyProcess` | 缓存、capture replay、cancel、UNKNOWN、4workers、MPS隔离恢复；F06无限wait；F10共享服务边界 |
| S12效果/统计 | `TaskServices.wave → effects.classify → reference_bindings.resolve → facts.resolve → IsolatedCalls(effect) → records.statistics` | 检查点、consumer、联合角色、缺参考UNKNOWN、checker错误；F02可在此崩溃；F08跨capture比较限制 |
| A5与外轮 | `Stages.run → Pool.transaction → maintenance_receipt → outer_receipt → next outer/freeze` | 锁定初始接口、增删替换、经验、失败留旧池、仅结果/预算停止；F01格式错误穿透异常边界 |
| 最终评测 | `freeze → TaskServices.evaluate_frozen → evaluate_frozen_policies → evaluate_programs → select_validation_winner → heldout → report/complete` | 无E则Fix独立评测、validation完整性、heldout缺seed续跑；不把heldout回灌搜索；流程符合；继承F06基础设施问题 |
| 批次发布 | `OursCampaign.run → develop(private branch) → merge_snapshots → stats → next batch` | 任务互不见更新；全完成后保守合并；失败批次停止供续跑；符合隔离方法，但F01/02会误把Agent坏交付变成任务中断 |
| 模型会话/费用 | `Stages.run → ModelCalls.run/conversation_turn → ProcessJobs → model_job → run_model_agent → codex_runtime → codex_cost.summarize` | 本行是2026-11-27复核时的6持久会话历史；2026-11-30新阶段独立会话见§5.9。连接恢复和按response去重计费保持；新布局实际费用尚未测量 |

以下是当次复核时尚未修复的问题，不能以当时的 58 项测试登记为已验收；本轮修复对应关系见 §5.5：

| 编号 | 问题与具体调用 | 已验证现象及处理方向 |
|---|---|---|
| F01（P1） | A5格式错误仍可中断整个任务；`pool.Pool.transaction:74 → agent.Stages.run:254 → controller.run_task:132 → campaign.OursCampaign.run:112` | notes=[]触发AttributeError，没有转换DeliveryError；campaign把任务记interrupted并停止批次。后续应仅补消费字段的通用容器类型检查，把Agent交付格式错误归为DeliveryError；不要引入任务质量验收 |
| F02（P1） | A2错误effects字段通过后在真实结算崩溃；`search.Direction.accept_critic:167 → effects.classify:44` | subject_roles=1被A2接受，S12中len(1)抛TypeError。后续应A2只检后续确实消费的字段类型；不合法交付按方向失败记录并继续 |
| F03（P1） | 合法finite score可以使排名脚本崩溃；`search.assessment:18 → records.quantize:159 → records.aggregate:163 → search.Direction.score_all:344` | score=1e30通过finite检查，Decimal默认精度量化触发InvalidOperation。后续应数值聚合支持既有finite分数约定；数值失败按case记录，不用额外质量标尺限制critic |
| F04（P2） | A4工具名动态拼接时自动依赖解析漏打包；`builder.Builder.build:88 → runtime_public.Scope.call:49` | candidate_+zfill拼接candidate_01，alias/tools为空，Scope.call抛KeyError(candidate_01)。后续应让打包绑定和支持的运行接口一致，不要求Agent手工声明依赖 |
| F05（P2） | 跨内轮工具引用缺少Agent本地自测模块；`search.Direction.stage_call:73 → search.Direction.new_tool:196 → services.TaskServices.describe:112` | 内轮2反馈声明round_01_tool_01且有源码payload，但没有tool_round_01_tool_01.py；宿主离线重写后分数1→2可运行。后续应把前内轮可引用候选按统一别名和传递依赖挂入dependencies，自测和正式离线执行同源 |
| F06（P1） | 停止worker失败后supervisor仍无限等待；`process_job._stop_tree:57 → process_job.supervise:205 → native.NativeTrials.run:80 → execution.run_native_slots` | 受控替代进程证明_stop_tree=False后调用wait()不带timeout；结果文件与批末MPS恢复可能永远到不了。后续应清理失败也要有界返回并保留进程所有权/隔离证据，不能等待失控worker才发布终态 |
| F07（P2） | 纯研究元数据改变物理执行身份；`builder.Builder.build:106 → builder.Builder.build:113 → execution.bundle_execution_manifest:267` | policy.py与tool源码相同，仅evaluation/epoch变化便使code.py与physical_key改变。后续应拆开动作执行依赖和效果评估元数据，避免无动作变化导致无意义仿真重跑 |
| F08（P2） | 同execution跨capture端点比较被误拒；`views.snapshot:202 → inner.snapshot.SnapshotScene._same_execution:137 → inner.snapshot.SnapshotScene.analyze_pose_change:90` | 导出根路径包含capture ID，比较却以根路径等同当作同一execution；同执行不同capture抛ValueError。后续应以真实execution身份验证同执行，同时保留各capture文件根目录 |
| F09（P3） | 无调用的旧字段和参数尚未删尽；`builder.Builder.__init__.calls → services.TaskServices.prior_task_ids → search.assessment.critic → execution.ExecutionCache.ensure.stage_id/outer → monitor.call_index.final_rows` | 已删除用途的字段/参数仍留接口；不影响主路径但未达到彻底清理。后续应删除无读者字段及其调用传参，不删ASPIRE等方法确实使用的共享repair实现 |
| F10（P2-conditional） | 复用MPS入口与私有恢复边界不一致；`scripts/benchmark.py:324,475 → cuda_mps.MpsPool.__init__:80 → cuda_mps._recover_private_service:305` | Ours仍允许reuse-mps-from；恢复按同UID+pipe/log选客户端，不能证明只属于本实验。后续应Ours固定私有MPS所有权或使共享服务不可执行私有重置；其他方法有效选项不应误删 |

F06 的证明使用受控替代进程，确认清理失败后确实调用无 timeout 的 wait；没有声称重新制造了 NVIDIA 驱动挂死。F10 是复用共享服务时的静态可达风险，没有对真实共享服务执行重置。此前真实 MPS 注入通过只证明当时的已覆盖路径。F01/F02 属于必要的通用字段格式与异常归类缺口，修复不应重新引入任务细节验收、质量校准或 Agent 交付修订重试。

Fix 作为 `current_program` 和开发竞争者的处理已按要求实现；但“只首轮参考”不能表述成后续会话完全看不到 Fix：最近三波正式执行历史仍可能包含 W₀ 和对应源码。此处的跨轮会话记忆描述对应2026-11-27旧布局；2026-11-30已按用户确认改为阶段独立会话，仍不删除正式历史证据或增加记忆材料。

原生输入／输出 token 统计已按 §1.4 去重；新版精简后的真实模型耗时和费用尚未测量。包体大小、mock 阶段通过、旧统计表和受控程序运行都不能证明新版六任务效果或 token 节省。旧实验无提升原因、逐外轮源码差异／实际候选调用、补测后最终 ASPIRE 对比表仍须补齐，不能以“代码已改”代替这些分析交付。


### 5.5 逐项修复与复验（2026-11-27）

用户要求按上一轮十项解释／修改计划落实，并再次检查。本轮没有恢复交付修订重试、A3→A2 回退、复杂 Schema 或任务质量验收，没有新增方法开关。实现前完整源码、提示、测试和文档及校验单保存在 `/data-training/lyt/outputs/ours_contract_mps_repair_20261127_045452/before.tar.gz`、`before_sha256.json`；历史实验结果原样保留。

| 用户项／原发现 | 本轮处理 | 核对方式 |
|---|---|---|
| 1／F01、F02：交付格式和错误字段 | 执行所需通用字段检查与本地自测共用；错误 subject_roles 在 A2 处理；A5 可选注释错误记警告，合法池操作继续；不强制自测回执 | 实际 Stages 接收错误 A2 并产生 DeliveryError；实际 Pool 处理错误注释和合法 add；旧失败方向／内轮／外轮继续的回归仍通过 |
| 2／F03：评分数值 | Fraction 精确聚合与量化，不依赖默认 Decimal 精度；保留原评分与 READY 决定 | 普通分数、半单位舍入、1e30、1e308、大整数、按 seed 平均和失效 case 零贡献 |
| 3、9／F06、F10：MPS 和进程清理 | 私有所有权、单一事务协调、有界命令／检查／清理、正常四 worker 排队预算、隔离与一次恢复、状态／错误可见；删共享入口和历史接管猜测 | 四独立进程退出事务串行；真实四 CUDA worker 丢失退出确认、兄弟继续、隔离、私有恢复及新 worker 启动；受控停止失败确认无无界 wait |
| 4／F04：A4 动态工具名 | 完整允许目录冻结，运行时解析；源码共享引用，无人工依赖声明 | 动态拼接别名经实际 Builder→Runtime→Monitor 调用；原生开发／held-out 路径受控验证 |
| 5／F05：A3 本地模块 | previous_tools 索引和所有可引用前内轮别名模块、传递依赖实际挂载 | 三内轮复用前轮工具并检查实际模块文件；同源 case／API 对象和包内命令 |
| 6／F07：评估元数据与物理执行 | evaluation／epoch 不嵌入 code.py 或物理身份；执行目录与评分目录分开，必要新捕获仍保留原因 | 同源码／同工具绑定只改评估编号，物理键相同且实际 cache 只执行一次；动作代码变化则键变化 |
| 7／F08：跨观测比较 | facts 显式 execution_id，同执行不同 capture 可比较；不同 execution 拒绝；同步修正原生 fixture | 实际 SnapshotScene 的跨 capture／跨 execution 检查 |
| 8／F09：无用接口 | 删除 calls、prior_task_ids、无用 critic／stage／outer 参数及调用、final_rows、contracts 文件／hash、旧 BOUNDARY 常量、错误的“挂载即使用”覆盖记录 | 调用方同步清理、全库引用检查、实际原生运行和回归 |
| 10：提示／材料／作用域 | 五阶段按目标、材料、格式、规则、步骤、自测分块；纠正类型、快照路径、别名时效、saved observation 语义；补紧凑方向排名；删不生效的权限 scope 字段 | 六任务三十份当前工作包；真实 OS 隔离内执行自测；验证 inputs 不可改、不能越界读架构文件、A4/A5 无详细离线结果 |
| 继续检查发现的普通 Python 加载问题 | 离线 worker 和本地加载器将模块注册到 sys.modules，支持带字符串注解的 dataclass 工具 | 真实隔离 worker 导入、执行该工具并解码输出 |

证据目录为 `/data-training/lyt/outputs/ours_contract_mps_repair_20261127_045452/`。当前最终回归日志 `regression_complete.log`：72 项通过。前几次失败日志保留：一次清理参数后遗漏返回字段导致 NameError，已修复；新增 dataclass 测试第一次未解码公开 wire 格式，已修正测试后复跑。原生验证、最终工作包和逐项核对结果见同目录收据，不把 mock 或受控程序视作正式六任务方法成绩。

本轮没有调用模型，不能据此断言新版 Agent 将不再交错文件，也不能报告新版 token 节省或任务效果改善。Agent 自己的算法、评分质量和不合理交付仍可能失败，按既定阶段规则记录推进；基础设施无法释放旧进程时则清楚报错，不伪造可信任务失败或盲目重派。真实驱动不可杀的内核挂起无法由这些受控注入证明可修复；已检查的是超时后能否有界上报并保持资源归属。


本轮最终逐项收据为同目录 `requirements_verified.json`、`verified.json`。六任务的三十份最终工作包见 `package_audit/verified_final.json`，全部在隔离工具中运行了本地格式命令。GPU 4 的真实四 CUDA worker 故障恢复见 `mps_live/verified.json`。四开发 seed 的原生调用／效果检查见 `native_probe/verified.json`（可信终态、工具效果均 pass）；四 held-out seed 25–28 的原生执行见 `final_native_probe/verified.json`。这些原生程序只读取位置并做数值计算，没有执行任务解法，任务失败不能作为 Ours 方法效果成绩。三个私有服务的 cleanup.json 均确认 stopped，验证用原生作业全部已结束。

收尾额外检查了两条未被早期测试覆盖的路径：通用清理不得直接杀 CUDA 子进程；恢复完成后，旧 UNKNOWN 的“未确认停止”状态不能永久阻止已经取得退出证明的执行继续。均已补相应回归；原执行收据保持不变。没有恢复交付重新推理或扩大内外轮预算。


### 5.6 单内轮三任务真实实验（2026-11-27）

用户要求暂不进行多内轮，已将运行时预算分配改为 0／1，不增加方法开关。新 goal 使用原 ASPIRE Fix 开始当前任务 W₀ 和 Ours 演化：task_15 抓取杯子、task_12 开门、task_11 开抽屉。历史 Fix 开发成功数分别为 1／12、2／12、0／12，仅用于选择待测任务，不当作本次 W₀。三任务最初各用 GPU 6、7、4；2026-11-28 因其他进程的显存占用变化，后续分别迁到 GPU 2、7、1，每卡仍四 worker，缓存位置不变。同批私有池互不干扰，批末保守合并。外轮上限仍五轮，冻结→validation→held-out 的完整流程保留。模型为 Codex CLI＋DeepSeek，沿用项目内费用口径。

2026-11-28 最终状态：三任务均完成，控制器返回 0 并退出。下表开发成绩为当前十二 seed 的结果；validation 和 held-out 使用各自独立 seed，不与开发成绩混为同一总体。

| 任务 | 本次 W₀ | 外轮 1→5 最佳程序成功数（各／12） | validation：Fix／演化 | 最终选定 | held-out |
|---|---|---|---|---|---|
| task_15 抓取 | 2／12 | 5、5、5、5、5 | 2／12；1／12 | Fix | 2／24 |
| task_12 开门 | 1／12 | 2、3、3、3、3 | 0／12；0／12 | 演化（两个选择分数均平分，沿既定规则） | 2／24 |
| task_11 开抽屉 | 0／12 | 7、7、7、9、9 | 0／12；9／12 | 演化 | 18／24 |

最终核验共 919 项通过、无待完成项：导入原 Fix 文件身份、五方向 0／1 内轮上限、方向汇合屏障、候选上限、外轮 incumbent、18 条持久会话、阶段原预算、全部 144 个可信最终评测执行及 trace、私有池链、合并结果与统计身份均已核对。三分支结束后才发布批末池，纯合并函数复算一致，最终池 58 个条目、本次无冲突。控制器和只读观察器均已退出，GPU 2／7／1 的私有 MPS 服务确认关闭、所有权文件已释放；独立进程扫描未发现本实验残留。证据位于本实验 monitoring/workflow_audit_current.json、owned_process_audit_current.json 和 run/ours/library/batches/batch_01/。

共签发 236 个逻辑推理阶段（A1／A2／A3／A4／A5 为 70／69／67／15／15），245 个模型作业均终结；多出的 9 个是同会话连接续接，各沿原剩余预算，没有交付修订重试或 A3→A2 回退。5 个阶段失败原件保留（A1 1、A2 2、A3 1、A5 1），项目交付／连接缺陷和 Agent 错误的区别见下方实时修复历史及 monitoring/stage_failure_classification.json。75 个方向预算中，69 份输入预览可用、5 个零预算、1 个为已修复的项目 codec 交付错误，没有其他整份预览无输入的记录。局部 case 的 InputUnavailable 不等于整个方向失败。

费用报告遵循 §1.4：已知总 token 为 847,645,722，其中命中输入 791,304,576、未命中输入 42,071,083、输出 14,270,063；5 个中断计费窗口仍不完整，未提供账户适用费率，未推算金额。独立收据复算与逐阶段、逐任务合计完全一致。最终逐阶段耗时／token、逐外轮横向表及物理作业明细位于 monitoring/metrics_current/，独立费用复算见 monitoring/cost_audit_final.json，交叉核对见 monitoring/token_stage_reconciliation.json。实验中按修订记录切换执行实现并保留旧证据，不将此次边修边测称为统一源码版本的正式方法比较。

2026-11-28 三任务 ASPIRE 历史对照：使用导入 Fix 所在的 aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full，重新按 §1.4 读取原生收据；共享协调器用其明确绑定的任务／Fix 或 Evo 阶段及原生 turn 归属，不使用会话累计量。全部原生计量 turn 均成功归属，三个目标任务的 42 个逻辑阶段封装输入／输出与原生收据逐一一致，两实验真实响应 ID 无交集；ASPIRE 这三项无已知用量缺口。主比较都排除已共用的 Fix 生成，ASPIRE 的演化诊断、结尾总结和本任务 Evo 协调器仍计入演化成本。抓取／开门／抽屉 ASPIRE 演化已知总 token 分别为 43,964,659／29,462,859／37,753,198；Ours 对应为 283,276,310／287,799,040／276,570,372。每个任务均分列命中、未命中及输出；ASPIRE Fix 和完整流程、共用同份 Fix 后的累计范围也独立列出，避免把不同范围直接比较。

ASPIRE 历史最终 held-out 分别为 0／24、6／24、21／24；本次 Ours 为 2／24、2／24、18／24。额外核对 360 个 ASPIRE 试次的原生结果文件（含新增核对的 36 个 Fix 基线试次），演化曲线分别保存当代最佳与累计最佳；Ours 曲线保留演化 incumbent。ASPIRE 为历史任务／仿真实现，Ours 开门使用关节帧 v2 等当前输入，不能据此作同版本受控优劣结论。成功率对照表在第 1 外轮前列出各自实际 Fix 的十二 seed 基线：抓取／开门／抽屉的 ASPIRE 为 1／12、2／12、0／12，Ours 本次 W₀ 为 2／12、1／12、0／12；历史与当前执行结果分别保留。当前 Ours 抓取用量完整，开门／抽屉分别有 2／3 个未确认计费窗口。明细、复算脚本和完整工作簿位于本实验 monitoring/aspire_comparison/；report.json、accounting_reconciliation.json 和 three_task_comparison.xlsx 为本次对照入口，旧实验记录未改动。

以下按发生顺序保留实时检查、修复和阶段性观察；其中“当前／尚待”描述当时状态，最终完成状态以上述核验为准。

新实验目录：`/data-training/lyt/outputs/ours_one_inner_grasp_door_drawer_deepseek_20261127_150527`。监控保留阶段／内外轮、交付、时间、原生 token 收据去重统计、离线错误和 MPS 状态；代码问题保存原证据后修复续测，方法问题仍由用户决定。当前进度以实验的 run.json、monitoring/status.json 及后续收据为准。

本次启动检查发现系统 Codex 已更新为 0.171.0，未进入实验即被版本检查拒绝；报错保留。随后在实验 runtime/ 固定已验证的 0.170.0 逐响应计量二进制，使用不可变硬链接避免重复保存，校验单见 monitoring/runtime.json。正式控制器 PID 与后续续跑以 monitoring/launch.json 和 launches/ 历史为准。

实时监控修订 selector_contract_01：第 1 外轮 task_12/manipulation 的 A2 为 visible_geometry 只声明 entity_id，遗漏 camera_binding/time_binding，已作为交付失败记录，方向交空集而实验继续。补充后续 A2 提示、参考目录的明确必填说明和共享本地检查，默认仍不猜测相机／帧；不重发或重评已结束阶段。当前控制器已加载的参考目录不热替换，后续新发提示／自检可直接采用修订；目录文字更新在下次正常启动生效。修订原件与原因见实验 monitoring/revisions/selector_contract_01/。

后续核查确认，上述失败 A2 实际多次通过已签发的 self_test.py 格式检查，运行了 48 个预览 case 的评分测试，并用快照手工组装参考值测试 check_effect。未覆盖的是 critic.json→正式参考绑定：旧版本地检查漏查相机／帧必填项，手工组装参考值也绕过了此路径。因此记录为交付与项目自检覆盖不一致，不归因为 Agent 未自测。逐调用证据保存在同一修订目录的 agent_selftest_evidence.json；补充检查供后续新发阶段使用，已结束交付不重评。监控脚本另修正已拒收阶段的脚本耗时终点，并按实际接受的程序数统计本轮测试量：本轮 task_15 为 6×12，task_12／11 为 8×12，不能统一假定八程序。监控变更不重启实验控制器。

首外轮真实执行日志还发现 Agent 程序自身错误：task_15 把 sample_grasp_pose 的 graspnet_top_k 设为 0（已提供的公开 contract 明确允许 1–5）；task_11 的 helpers/scalar.py 对缺失点云直接 reshape，出现 ValueError，程序捕获后正常结束。get_object_pose 的少于四个点 RuntimeError 也属于公开失败约定。此类记录保留为有效任务失败，按正常演化向后推进，不代改已交付 Agent 程序、不重跑已结束 seed。它们与控制器／MPS／离线执行脚本失败分开统计，逐调用证据见 monitoring/generated_program_errors.json、native_log_audit.json；此前“没有执行异常”仅能用于控制器／原生作业终态，不代表 Agent 程序内部从未报错。

待用户确认：task_11 首外轮 S12 共生成 200 条局部效果记录（84 pass、116 unknown、0 checker 执行错误）。当前 effects.classify 在任一声明参考 available=false 时直接记 unknown，不调用 Agent 的 check_effect；因此 Agent 自行写的缺数据分支／备用参考也不会执行。已询问是否改为仍传递不可用状态及原因，由 checker 决定 pass/fail/unknown。在用户明确回答前保留当前规则，不改已结算效果、A5 事务或任务成绩。另有参考声明本身的问题，例如动态 joint_limits 未声明单位、把关节 ID 用作实体开合参考；scope 完成点仅采 after，声明 before 会不可用，须分别记录原因，不混称执行器异常。问题与首轮结算审计见 monitoring/task11_outer01_settlement_audit.json。

实时提示修订 context_operation_hint_06：task_11 第 2 外轮导航 A1 的 preparer 仅接收 initial_observation，却未提交 context_operations；S03 因而逐条扫描全部候选公开 context，准备耗时超过十分钟但持续有结果，并非死锁。旧提示将过滤值称为 bare public API names，未说明自动初始捕获的 operation 也合法。后续新发 A1 改为说明过滤字段直接使用已记录 context.operation，可包含 initial_observation；只支持特定操作时建议列出，仍保持可选、不增加验收、不猜测筛选或重发已结束交付。原文和校验单见 monitoring/revisions/context_operation_hint_06/。

首外轮三任务均已完成 S12→A5→S15 并进入第 2 外轮；开发赢家依次为 task_15 5／12、task_12 2／12、task_11 7／12，均非 held-out 成绩。task_11 的六条原生会话跨外轮身份一致，第二外轮 current_program 与首轮 winner 相同，其他私有分支仍使用各自原池。新发 task_12 第 2 外轮操作 A2 的 visible_geometry 显式提供 context.input_camera／context.input_frame，验收通过进入 A3，验证 selector_contract_01 已用于真实后续交付。第二外轮阶段与 token 细项仍持续记录；实验尚未完成冻结及独立评测。证据见 monitoring/first_outer_all_tasks.json、task11_outer02_handoff_audit.json、second_outer_transition.json。

实时修复 capture_unique_budget_07：task_15 第 2 外轮有 46 条效果参考因采证字节预算不可用。实测一个事实目录按逻辑文件长度累计 268,434,258 B，独立 inode 数据仅 56,566,404 B，硬链接共享的数组被反复计入保存预算。FactRecorder 改为按新增独立文件计数，删除以未压缩逻辑值加已保存数据作提前拒绝的混合判据；256 MiB 独立文件预算、单读数及待处理内存限制保留。采集收据新增 serialized_byte_accounting=unique_file_inodes 和 max_bytes，旧字段不重解释、不重写旧样本。

本次切换同时修复 Stages.run 的续跑：已签发工作包以原 stage_context／prompt／capability 为准，保留 Agent 实际看过的输入和原预算；已拒收交付沿用原错误，不因代码修复再验收。旧行为在 helper／目录描述更新后会报 stage object identity changed，独立回归已复现并验证修复。77 项完整回归在独立源码副本上通过；切换原件、测试、计数复现与维护时间保存在 monitoring/revisions/capture_unique_budget_07/。本次未修改参考缺失时是否执行 checker 的待定方法规则，也不重评已结算外轮。控制器停止派发后，四个已启动仿真作业正常退出再应用代码。后续运行版本及正式回归以同目录 activation／resume 收据为准。

连接续接修复 admission_connection_reconnect_08：代码切换后 task_11 第 3 外轮感知 A2 原生响应保存了已知 session_id，但结果为 <urlopen error [Errno 111] Connection refused>，被包装为 adapter_error，旧 Stages 仅允许 cli_error/api_error 续接，导致该任务暂时中断。现在仅将明确的 URL 连接拒绝纳入原有连接故障分支，仍要求旧写入进程已退出、原生会话已知，最多续接一次并沿用剩余预算；其他 adapter_error 不续接，不增加交付修订。该阶段已用 984.729 秒，剩余约 2015.271 秒；原响应和错误保留。此项为脚本错误分类修复，不改变 critic／参考缺失判定方法。回归与续跑证据见 monitoring/revisions/admission_connection_reconnect_08/。

上述修复已在正式源码上通过 79 项回归，并在真实会话上验证：task_11 感知 A2 从已用 984.729 秒续接至 994.156 秒，新增约 9.426 秒后验收通过，reconnects=1，原 3000 秒限额未变，随后进入 A3；task_12 操作 A1 的连接续接也已完成并继续输入准备。原中断均按 campaign 既有历史归档流程保留。第二次切换的 4 个在途仿真通过原 NativeTrials.run＋ExecutionCache.ensure 收取同一执行身份的终态，没有重新派发；六份已结束外轮收据校验不变。控制器 PID 和观察器以后续 launch／watch 收据为准。

采证去重修复也已在真实输出验证：观察到 81 份带 unique_file_inodes 标记的采集目录，其中 3 份仍因实际独立文件逼近 256 MiB 而触及保存上限（共 26 个读取不可用），这与重复计数问题分开记录，未将缺数据改成成功；见 capture_unique_budget_07/live_capture_verification.json。阶段监控另修正续接后终态／脚本时间的取点，并按当前执行运行时版本统计本轮 case，避免混入修复前的同程序记录；此修正只涉及监控，不重评任务。

交付检查修复 reference_target_contract_10：task_15 第 4 外轮感知 A2 的 camera_state 参考只写 time_binding，没有相机目标，S05 因 entity_binding 缺失报错并按交付失败结束该方向。补齐共享 critic_config 的目标选择字段检查：每个参考需 entity_id／entity_binding，机器人类另可使用 robot_id；补充 camera_state 的完整相机／帧样例和参考目录说明。检查仅消费所需字段，不涉及任务质量或额外报告要求，未来新发工作包可在本地直接发现此错误。已结束失败不重发、不重评。当前控制器已加载的验收函数不热替换，新提示与本地自检按已有签发规则使用；下一次正常启动加载全部修改。

公开参数说明修订 public_argument_hint_11：核对发现 sample_grasp_pose 的原公开工具卡已给 graspnet_top_k_bounds=[1,5]，工具正文也写明 top_k 为 1–5，原 ASPIRE Fix 实际调用 5。0 首次来自 Ours 第一外轮 A4 新增参数组合 ((0.06,3),(0.08,0))，后续程序沿用；现有证据未证明 Agent 是把数量误当索引还是想禁用神经候选。为减少误解，后续新发通用提示直接说明这是候选数量、不是返回列表索引，0 不代表禁用。用户提出 0→1 归一化作为另一种办法，尚未明确选择；当前公共工具行为及旧成绩不改，不默认采用该接口语义变化。提示没有任务对象、求解动作或 Benchmark 阈值。

2026-11-28 实际 MPS 故障与恢复：task_15 第 4 外轮 GPU 6 的客户端查询命令超时，4 个物理作业形成清理未确认的 UNKNOWN。既有流程停止该任务 GPU 的新派发，收齐槽终态后恢复其私有 MPS；原进程身份全部退出后，分别保存 recovery_clearance，再执行下一 attempt。4 个 UNKNOWN 原件保留，后续 attempt 均已产生可信 F，没有将基础设施错误直接算成任务失败；其他两张卡继续运行。此项验证一次实际控制命令超时路径，不代表所有驱动故障均可恢复。监控原先只看旧 result.json，恢复后仍持续告警；monitor_recovered_alert_13 现以对应 attempt 的退出证明与当前进程身份共同判定已恢复，将其列为历史故障，后续新故障仍独立告警。未修改评测、Agent 程序或控制器；证据见本实验 monitoring/revisions/monitor_recovered_alert_13/verified.json。

续跑修复 isolated_native_retry_14：task_11 第 4 外轮一条 PhysX 申请 256 MiB 显存失败记录已正确保存为 UNKNOWN，进程停止已确认，但 run_native_slots 先让该槽退出，收齐其他槽后仅在存在 MPS 隔离标记时续跑；无隔离标记则直接中断任务。现在将已有一次恢复预算用于两类基础设施错误，缓存仍执行相同的旧进程退出及记录身份检查，健康 MPS 不重启。新增验证覆盖独立 UNKNOWN 重试、可信 case 复用、不重置健康 MPS、再次失败有界报错；全套 82 项回归通过。监控同时补齐已清理 UNKNOWN 的实时告警。代码切换及真实续跑以本实验 monitoring/revisions/isolated_native_retry_14/ 后续收据为准；当前显存占用存在其他作业，未证明该错误是硬件故障，也不据此修改 Agent 代码或任务评分。

isolated_native_retry_14 已激活并验证真实续跑：控制器停止新派发后，4 个在途仿真正常结束，通过原 NativeTrials／ExecutionCache 收取同次物理执行收据；9 份已结束外轮收据校验不变，4 条执行在新配置下的物理键不变。切换时没有活跃 Agent 推理，不增加会话调用。task_11 原显存失败 seed 的 attempt 1 得到可信 F，attempt 0 的 UNKNOWN 保留，四 worker 恢复，监控已将该 UNKNOWN 转为历史记录。此次真实验证发生于断点续跑路径；不中断控制器时收齐槽后自动再执行的调度路径由新增回归覆盖，不将两种证据混称为同一动态验证。见同目录 live_retry_verified.json。

并发调度修复 native_gpu_queue_15：task_11 第 4 外轮尚余 9 个 case，seed 为 1／5／9，均固定在槽 0，其余三个同卡 worker 已无任务。run_native_slots 改为每 GPU 一条队列，同卡 worker 共享取任务；seed 的目标 GPU、每卡 worker 数、执行键、程序及评分保持原义。删除原固定模余槽的任务筛选，保留全部槽收齐后的一次基础设施恢复屏障。新增回归验证慢 seed 不阻止空闲同卡 worker 取后续 case，以及多卡组不跨 GPU 取任务或超过该卡 worker 数；全套 84 项通过。修改前原件、现场未完成 case 和后续激活证据位于本实验 monitoring/revisions/native_gpu_queue_15/。这项只调整物理任务调度，不改变方向内循环及任务间工具池隔离。

native_gpu_queue_15 已激活：切换发生在三个任务均无活跃 Agent 推理时，9 个在途仿真正常结束并通过原执行器收取原收据，10 份已结束外轮收据及 9 条物理执行键核对不变。真实续跑时，task_11 原先都归槽 0 的 seed 1／5／9 已由 GPU 4 的四个不同原生 worker 同时处理，各自请求身份独立，验证同卡队列共享生效；其他任务仍各用原 GPU。见同目录 live_queue_verified.json、physical_keys_verified.json、native_receipts_recovered.json。

参数说明的后续观察：task_15 第 5 外轮 A4 的实际 prompt.txt 已明确写出 graspnet_top_k 只能为 1–5、0 不表示禁用，但其 8 个交付仍保留 ((0.06,3),(0.08,0))。这是明确提示后 Agent 仍沿用非法参数的证据，不能再归结为这次提示未交付；原代码和结果保留，未修改公共接口或执行 0→1 转换。见 monitoring/revisions/public_argument_hint_11/outer05_live_noncompliance.json。

MPS 查询预算修复 mps_query_budget_16：GPU 6 第 5 外轮再次隔离。首次 ps 在 02:51:01.989 开始输出、到 02:51:15.858 才输出最后一个客户端，实际耗时 13.869 秒；旧调用只允许 5 秒，服务仍在输出时已触发隔离。其后 terminate_client 也确实超时，因此不能把整次服务失联全部归因于短查询上限。客户端查询改为 30 秒，协调预算包含两次完整查询和终止操作，supervisor 清理时限统一从协调函数取得；新启动的执行进程加载该修复，当前控制器内已导入模块不热替换，不增加 Agent 调用。新增受控回归覆盖 14 秒有效查询与四等待者预算，全套 86 项通过；这是受控延迟验证，不冒充修复后已完成同种真实硬件故障验证。原日志、校验单及后续恢复证据见 monitoring/revisions/mps_query_budget_16/。内核日志无读取权限，硬件根因仍未确认。

本次服务已通过原有一次恢复流程恢复，4 条 UNKNOWN 保留，清理未确认的两条另有退出证明，再启动后续 attempt。03:02 后实际 worker 的 ps 事件窗口已为 30 秒，对应命令正常返回，验证新预算已用于真实进程；本次查询未再耗时 14 秒，因此仅证明修复加载及正常查询，不代表真实高负载延迟已完全复现。逐 attempt 的可信终态仍以原收据为准，见同目录 live_recovery.json、live_worker_query.json。

隔离后退出修复 mps_quarantine_exit_18：本轮恢复后的 GPU 6 再次启动时发生 PhysX 显存分配失败，之后终止和 30 秒查询均超时；旧清理路径仍对已隔离服务重复查询，延长错误收尾。现在在排队前及取得事务锁后检查隔离状态，直接把仍存活客户端交给协调器，保留最初隔离原因及退出失败记录。没有增加重试或放宽成功条件。新增回归覆盖已隔离时不发命令，以及等待期间被隔离时不发命令；全套 88 项通过。当前进程已导入的旧模块不热替换，后续续跑会加载修复；原件、重复查询事件及验证见 monitoring/revisions/mps_quarantine_exit_18/。

GPU 重新分配 gpu_reallocation_17：GPU 6 发生真实 PhysX 256 MiB 分配失败，一次服务恢复后仍失败，任务按原规则明确中断，没有继续在同卡无限恢复。现场其他进程已占该卡约 55 GiB，不足以容纳四个原生 worker；准备续跑时 GPU 4 的外部占用也升至约 77 GiB。按启动前余量将 task_15／12／11 分别安排到 GPU 2／7／1，仍每卡四 worker。控制器停止派发后，4 个在途开门作业正常结束并收取原执行收据；11 份已结束外轮收据校验不变。原 GPU 6 和 GPU 4 的本实验服务及所属客户端通过受控接口确认停止，释放各自实验所有权，不操作外部进程；旧 UNKNOWN、隔离原因及清理证明保留。监控只将已确认停止且不再分配的服务归入历史状态，不能隐藏仍未清理的服务。新控制器加载 16／18，抽屉当时的两个 A2 和一个 A3 沿原会话及剩余预算续接，不重新建立阶段。实验配置、占用复核、收据、GPU 清理及会话续接证据见 monitoring/revisions/gpu_reallocation_17/；实际续接是否成功以该目录后续验证为准。

迁卡后验证：GPU 2 已启动四个真实原生 worker，GPU 6 的全部 12 条历史 UNKNOWN 均有相同物理键的可信后续结果，其中 7 条旧 UNKNOWN 记录由 GPU 2 上四个 case 的后续 attempt 闭环，原错误未改写。抽屉的两个 A2 和一个 A3 均已续接通过，reconnects 各为 1，原生会话及 3000 秒原预算不变；续接后的阶段累计耗时分别为运动 A2 442.237 秒、恢复 A2 542.110 秒、感知 A3 529.405 秒，没有额外增加内轮。恢复前重建离线输入的脚本时间不应描述为模型正在推理。见同目录 unknown_closure_verified.json、live_migration_verified.json、agent_reconnect_verified.json 和 agent_reconnect_final.json。

最终阶段监控修订 final_phase_monitor_19：只读观察器增加 validation／held-out 执行收据、逐 seed 进度和 UNKNOWN 告警，按冻结程序、独立 seed 集、阶段及当前执行运行时筛选；活跃作业显示实际请求中的阶段、seed 和 GPU。未重启控制器或改变评测。抓取第五外轮已完成并生成 S16，实际 validation 在 GPU 2 上四 worker 启动；逐 seed 计数的动态核对仍随评测继续，不能将启动证据表述为最终评测完成。

A5 别名提示修订 pool_selection_hint_20：抓取第五外轮 A5 在 add 中提交两个 12 位版本前缀，未使用候选目录已提供的 selection_name，因而按原规则记交付失败、保留旧池，随后正常冻结并进入 validation。实际旧提示已要求别名并给出 candidate_01 样例，因此不能说完全未说明格式；后续新签发 A5 补充直接复制 selection_name、不可截断目录版本号的说明。无新增验收、前缀猜测、交付重试或历史重评。原交付、对应候选与修订前原件见本实验 monitoring/revisions/pool_selection_hint_20/。

公开编解码交付修复 public_codec_delivery_21：开门第五外轮感知 A1 遵循提示在 preparer 中导入 public_codec，但离线输入目录没有提供该模块，全部准备调用形成 ModuleNotFoundError，方向已按原错误处理交空集。此项是项目交付不一致，不归为 Agent 自身错误或单纯的数据不兼容；原失败及消耗保留。现为所有离线模式和新构建 A4 程序包提供与推理工作区相同的公开 codec，模块随现有内容身份和只读挂载管理，不引入接口兜底。真实隔离器的 prepare／tool／critic／effect 四模式，以及独立 Python 从冻结程序包导入 preparer／tool 均已通过；全套 90 项回归通过。当前控制器导入的旧 sandbox／builder 不热替换，实验激活情况以同目录后续收据为准，不能将源码修复表述为旧控制器已加载。

public_codec_delivery_21 已由新控制器加载：8 个在途 validation 作业正常完成并经原 NativeTrials／ExecutionCache 收取相同物理键收据，14 份已完成外轮和 229 份已结束交付记录校验未变。新离线调用实际带有同版 codec；原感知 preparer 使用真实观测的独立回归回放成功，该回放未计入正式阶段或改变旧成绩。切换产生的两个 Model pool lease lost 和一个 URL connection refused 均有原生会话，后续沿已有一次连接续接和原剩余预算处理，不增加交付修订重试；实际续接终态仍待后续验证。新 A4 程序包的真实部署导入验证随开门 A4 继续，已冻结的抓取／抽屉程序不改。证据见同目录 activation.json、preserved.json、physical_keys_verified.json、real_capture_replay.json、live_codec_verified.json。

只读监控修订 monitor_resume_state_22：已结束模型作业尚待控制器重建阶段时，不再以缺少阶段 terminal.json 为由显示 running，改为 awaiting_resume；尚未提交模型作业则显示 prepared。实际推理时间仍只取模型预算，脚本重建不计入。观察器保存小型不可变执行元数据索引，避免每次重启重新解析历史大数组结果；索引只服务监控，不替代正式收据或费用审计，不改变实验控制器。修订前原件及后续动态核对见本实验 monitoring/revisions/monitor_resume_state_22/。

monitor_resume_state_22 已在真实续跑验证三个等待阶段的预算分别停在 215.532／245.320／645.039 秒，没有把重建时间累计为推理。元数据索引已保存逾 15 万条离线调用和 1435 条物理收据；使用索引重启观察器后正常刷新，控制器未动。此为监控实现验证，三个模型阶段的实际续接尚未完成。当前 75 个方向预算中，69 份输入预览可用、5 个零预算、1 个为上述项目 codec 交付错误；没有将该错误归为 Agent 无法获得合适数据，也没有据此新增方法约束。统计快照见 monitoring/input_preview_health.json，随实验继续更新。

最终评测已动态进入 S17→S18→S19：抓取的冻结 Fix 与演化程序在 validation seed 13–24 分别为 2／12、1／12，按既定规则保存 selection 后，仅 Fix 开始 held-out seed 25–48。逐请求核对程序身份、独立 seed 集及派发晚于 selection 保存；未用 held-out 反选程序。阶段和物理执行明细以本实验 monitoring/report_progress.py 输出到 metrics_current/，模型时间仍取阶段预算，物理时间取派发保留到终止的重叠区间并集，旧 UNKNOWN 与无顶层收据的真实作业也计入开销。token 仅使用 §1.4 的已有去重收据，最终仍须核对 wrapper 的未知计费窗口，不能将已知合计称为完整账单。

2026-11-28 抽屉 validation seed 13 在仿真初始化处触发既有 600 秒启动期限，保留的堆栈尚未进入策略执行；随后 MPS terminate_client 60 秒及 ps 30 秒均超时，服务已隔离，旧客户端未确认退出，执行记录为 UNKNOWN。其他同卡作业收齐终态后才进入原有一次恢复，不把此项算成任务失败，不更改期限或重试预算。私有服务、原日志与收据快照见 monitoring/mps_incidents/task11_validation_seed13_20261128/。这是新的真实服务失联，不能以之前回归通过声称驱动故障已消失。

监控修订 monitor_native_deadline_23：只读观察器提前显示活跃作业 runner.log 中明确的 supervisor_infrastructure_deadline／supervisor_finalization_deadline 事件，避免收据尚待客户端清理时只显示 running；普通策略预算耗尽不作为该类基础设施告警。真实超时日志已验证解析，控制器及任务评分不变；此次切换时作业已生成 UNKNOWN，因此实时提前告警路径仍需后续事件动态核对，不冒充已覆盖。原件与解析证据见 monitoring/revisions/monitor_native_deadline_23/。

抽屉此次故障已在同一控制器下自动闭环：收齐槽终态后恢复私有服务，4 条 UNKNOWN 的原进程均确认退出并保存 clearance，随后同程序、同 seed、同物理键的新 attempt 得到 3 个 S、1 个 F；原有 19 个可信 validation case 没有重跑。最后一个新 seed 完成后，冻结 Fix／演化程序的 validation 分别为 0／12、9／12，按规则选定演化程序并进入独立 held-out；原 UNKNOWN 均保留为基础设施开销。见同一 incident 目录的 recovery_started_verified.json、recovery_complete_verified.json，以及 monitoring/task11_frozen_evaluation_protocol_live.json。

开门第五外轮输入扫描的实际规模已单独核对：最近三波共有 312 次去重执行、9210 条 get_object_pose 观测；三个方向使用该操作筛选值，仍须逐条调用独立 preparer，续跑重建因此有显著脚本耗时。该段没有新增模型推理，不能把 waiting 状态或扫描耗时归于 A2／A3 重新思考。此项记录为当前性能开销，不在实验中临时更改输入总体或抽样规则；统计见 monitoring/task12_outer05_context_inventory.json。

模型接入修复 model_admission_timeout_24：开门第五外轮恢复方向 A3 的接入 HTTP 在旧 3 秒期限超时，当时没有 native model 请求、阶段仅消耗 0.156 秒且剩余约 2999 秒；codex_runtime 却将所有 TimeoutError 都标成 stage_time_exhausted，进而被记成缺少 submit.json 的交付失败。此项是传输错误归类缺陷，不能归因 Agent 未按格式交付；原记录和消耗保留，不重发已结束阶段。现在按真实停止状态区分连接超时与预算耗尽，并将接入传输等待改为 30 秒，队列轮询、3000 秒阶段预算及一次连接续接不变。新增测试覆盖有剩余预算的 socket 超时、真正耗尽不误改、接入传输与队列轮询分离；全套 93 项通过。本次所有已有模型收据中仅发现这一例误分类。新启动 model_job 子进程加载修复，无需重启控制器；已在运行的旧子进程不热替换。原件、实际误分类与回归证据见 monitoring/revisions/model_admission_timeout_24/。

当前两项已完整结束：抓取选定 Fix 的 held-out 为 2／24；抽屉选定演化程序的 held-out 为 18／24。两任务分别核对 48 个可信最终评测执行的物理身份、封存文件及 trace 校验，抽屉额外保留 4 个已闭环 UNKNOWN；私有 pool_end 已保存，但批末合并尚未提前发生。证据见 monitoring/task15_final_completion_verified.json、task15_final_trace_checksums_verified.json、task11_final_completion_verified.json。

开门已完成三个原中断阶段的同会话续接，各 reconnects=1、原 3000 秒预算未变；第 5 外轮 A4 用 329.177 秒正常交付 8 个程序，未续接。全部新程序包实际包含同版 public_codec.py，并在 GPU 7 上启动四 worker；A4 模型子进程启动晚于 24 修复，加载新连接处理。此观察时尚待的原生矩阵、A5 及独立最终评测现均完成：新程序 96 个开发 case 正常结束，A5 用原预算 88.852 秒一次通过；完整矩阵含缓存 incumbent 的 12 行，赢家仍为 3／12。开门 24 个 validation 与 24 个 held-out 记录均核对，selection 先保存、随后仅选定程序开始 held-out；最终结果见本节首段。实际代码包及续接证据见 public_codec_delivery_21/live_A4_bundle_verified.json、connection_continuations_complete_verified.json，A5 提示签发及冻结顺序见 monitoring/task12_outer05_A5_issued_verified.json、task12_frozen_evaluation_protocol_live.json；全部阶段拒收原因另列于 monitoring/stage_failure_classification.json，保留 Agent 错误与项目交付／连接缺陷的区别。

### 5.7 三任务双方最终演化程序的同环境复测（2026-11-28，已完成）

用户要求抓取 task_15、开门 task_12、开抽屉 task_11 的 ASPIRE 与 Ours 最终演化程序都重新执行 24 seed。新实验位于 /data-training/lyt/outputs/frozen_evo_ours_vs_aspire_grasp_door_drawer_24seed_20261128_171757，使用当前任务目录中的 held-out seed 25–48，每份程序均产生新物理执行，共 144 个目标 case，不复用旧成绩、不进行验证选择或 Fix 替代、不回灌演化池。

ASPIRE 取各任务 evo/evosearch_best_code.py，逐一核对其 selection.json 中最终演化代码的完整校验；三个源程序均为最终代候选而非 Fix 回退，且无本地 Python 模块依赖。Ours 取上一实验 final/report.json 的 freeze.final，复制完整冻结包并核对所有文件与 program_hash 不变。两者统一通过当前 NativeTrials／OursTrialExecutor 执行，原生结果里的 architecture=ours 表示共同执行适配器，方法标签依据 program_sources.json 的冻结程序来源，不能将 ASPIRE 程序统计为 Ours 方法。未调用 Agent 推理阶段。启动时因外部显存变化，最终 task_15／12／11 分配 GPU 1／4／6，每卡四 worker；配置、采样、程序来源、源码快照及服务健康状态均存于新实验。

最初的 frozen_evo_ours_vs_aspire_grasp_door_drawer_24seed_20261128_164555 仅保留启动适配脚本失败证据：第一次误用不可变发布接口写运行状态，未派发物理作业；第二次把 Event.is_set 回调传给要求 Event 的取消参数，导致 12 个作业在应用初始化时随协调器退出，均无可信评分。已核对所有原进程及私有 MPS 关闭。两项接口修正并完成本地接口检查后使用上述新目录启动，失败启动记录不计入新测试，不改 Benchmark 或 Agent 程序。

新实验已实际启动十二个 worker，并持续保存逐方法 seed 进度和基础设施告警。抓取首批 seed 25 的约 730 秒物理时间中，约 453 秒发生在 application_startup_started→application_startup_finished，随后才 trial_started；不能把整个冷启动都算成策略推理或无界等待。阶段分区的采样配置另核对为共用扰动范围，未设置 validation 专属更大扰动；具体样本难度仍可能不同。最终 144 个目标 case 均已收齐并逐执行核验，控制器及观察器退出、三个私有 MPS 服务关闭且所有权释放，本实验进程扫描无残留。正式运行历时 4103.189 秒（约 68 分 23 秒），不含另存的失败启动准备。

| 任务 | ASPIRE 最终演化程序 | Ours 最终演化程序 |
|---|---|---|
| task_15 抓取 | 1／24（4.17%） | 2／24（8.33%） |
| task_12 开门 | 4／24（16.67%） | 4／24（16.67%） |
| task_11 开抽屉 | 21／24（87.50%） | 17／24（70.83%） |

GPU 4 期间出现一次实际 MPS 查询超时，四个执行按基础设施错误保留为 UNKNOWN。既有一次恢复流程收齐槽终态、确认旧进程退出后，沿相同程序／seed／物理键重试，得到 F、F、S、F 四个可信后续结果；没有将 UNKNOWN 直接记为任务失败，也没有重跑其他已经可信的 case。共 148 个物理作业，正式统计恰好 144 个可信 case，每卡并发峰值四、总峰值十二。逐条核对执行键、trace 内容校验、真实执行入口、原冻结包及公共任务／评分器／配置身份，三个任务各 375 个物理执行相关源文件在此次运行期间均未改动。无 Agent 推理调用。

同冻结程序在相同编号的 held-out 上复测仍有结果变化：Ours 开门上次 2／24、本次 4／24，seed 36／45 由 F 变 S；Ours 抽屉上次 18／24、本次 17／24，seed 35／44 由 S 变 F，45 由 F 变 S。ASPIRE 抽屉历史合计与本次均为 21／24，但 seed 25／41 互有翻转；ASPIRE 历史环境与当前环境存在版本差异，不能把该变化全部归为同环境随机性。这些观察不单独证明开发／验证差距的原因，不能直接把所有下降都解释为过拟合。

本次原始成绩不覆盖此前实验。入口为新实验 audit.json、comparison_summary.csv、per_seed_results.csv 和 frozen_evolution_comparison.xlsx；过程见 monitoring/status.json、各 task 的 program_sources.json、monitoring/task12_mps_recovery_verified.json、monitoring/seed_partition_audit.json 及 controller 的 run.json。

### 5.8 DeepSeek 历史实验的 seed 波动诊断（2026-11-29）

本次只读复算 ASPIRE 单技能 24 任务、既有六任务 Ours 对照及 §5.6–5.7 的原生记录，不新增仿真、不修改程序、评分或选择协议。复算脚本、阶段表、同程序配对、逐 seed 翻转原日志和运行时校验结果保存在 `/data-training/lyt/outputs/seed_variance_analysis_20261129_0uBrPP/`；入口为 `summary.json` 和 `analyze.py`，不覆盖历史结果。

ASPIRE 单技能有 10 个任务的 validation Fix／Evo 实际代码 SHA256 相同。task_13 同程序、同 seed 13–24、同源清单校验、同 GPU 的两份结果为 10／12 与 1／12，seed 13–21 翻转；不能把该差距记为程序演化退化或跨 seed 泛化失败。两组首次 get_room_context 耗时中位数为 0.315 秒与 41.269 秒，300 秒策略期限触发数为 1 与 7。seed 13 首次导航最终位姿一致，但后续感知输出及停靠目标不同，停靠 y 坐标约 0.518 与 0.739 米；成功执行进行了后续 refine，失败执行没有。证明存在工具延迟／策略墙钟预算耦合及感知到控制的放大；由于 fast 模式没有保存该感知请求的精确输入 RGB，不能据此断言 SAM3 在完全相同图像上随机变化，也不能将全部差异归因于缓存或 GPU。task_22 总分两次均为 10／12，但 seed 18／22 互相翻转；总分相同不代表逐 seed 可复现。

Ours §5.6 与 §5.7 的同冻结开门／抽屉程序共 48 个 held-out seed 配对，分别有 2／24、3／24 翻转；48 对的 task_file、service_config、tool_implementation、tool_schema 校验字段全部相同。GPU、常驻进程历史及服务／缓存状态不是受控重复条件，因此这里只报告观测翻转，不将其当作完整同环境噪声估计。抓取前次 held-out 选择 Fix，后次运行 Evo，不计为同程序重复。

抽屉冻结包的 `workspace/outputs/package/policy.py` 设置 open_target=0.16 米，helpers/scalar.py 用分割点云前面估计差值达到该值即停止；官方成功要求实际关节开度至少 0.18 米。seed 35／44 复测分别估计 0.170／0.180 米并在两次后退后结束，官方均为 F；此前继续后退并触发官方 S。此为视觉代理量与真实关节量、停止阈值之间的具体失配，不能仅以程序日志的 opened_m 判成功，也不能从这些日志反推出精确真实关节开度。开门 seed 36 原执行首次夹持无效，复测首次夹持有效并最终 S，体现感知／接触分支对细小变化敏感。

跨分区差距另外混合了十二 seed 的有限样本误差、同开发集反复选优的选择偏差和真实场景敏感性。ASPIRE task_11 最终演化程序 development 9／12、validation 4／12、held-out 21／24，说明不能把所有 validation 下降单独解释为过拟合。历史 Fix 结束的正式开发复评通常为 seed 1–12，结束后的 validation 为 13–24；ASPIRE 最终代程序也不一定是跨代最高分程序。现有证据不足以定量分解各方差来源。后续分层重复执行、固定运行时及记录精确感知输入是诊断建议，尚未改为正式方法或验收要求。


### 5.9 阶段独立会话及 A2 自测、当前目录（2026-11-30）

用户确认本次分三批修改，仅用于新实验：①完整逻辑阶段独立会话；②A2 草稿配置归一化、授权参考绑定和可选自测；③当前 packet 的简短目录、摘要/详情输出及局部代码读取指引。没有新增记忆、交接、阶段内定时清理或选择性删除机制。模型、131072 窗口/104857 自动压缩阈值、阶段预算、候选数量、0/1 分配、READY、评分和正式评测集合不变。未调用付费模型、仿真或完整 benchmark；没有对旧实验热替换或重评。

第一批修改 agent.py、common.md 和会话回归。新 conversation 标识使用完整 stage 并受控校验，目录 model/conversations/stages/<stage>；角色/内轮/外轮/方向不共享聊天。同阶段仍保留锁、job 幂等、native thread 核验、断线续接及原剩余预算。原生构造函数 thread/start/resume 和运行时首次占位 ID 不传给 resume 的分支通过 mock；这不是实际提供方会话试验。

第二批新增 reference_core.py、published_references.py 和 test_report.py，复用 delivery、SnapshotScene、public codec 与 ours_critic_api；host facts 只保留封印数据运输，正式/本地共用计算及归一化。补齐 load_a2_case、--bind-preview、--fixtures、--out；原格式检查行为保持。样例输出/事件必须明确提供，局部报告留在当前阶段。参考 fixture 覆盖26类：25类直接核对正式/隔离工作区归一化与参考结果，historical_ik 核对冻结状态和模型文件装配；不表示所有真实资产、事件和物理效果均已验证。完整性错误不归类为普通缺参考；正式读取的 simulation stamp 不符现在明确报错。回归发现并修正了迁移有限分数检查时对大整数的兼容性，以及A2坏配置必须先按交付错误处理的时序；保持既有评分语义。

第三批在 views.py 增加纯投影，search.stage_call 提供索引 case 元信息和去重 schema，Stages 发布并登记 overview.json。只对当前材料生成目录，不读旧对话，不引入新任务事实。共用工具上限和读写 API 未改；A2 自测真实保存详细输出并返回短摘要，其他自测可复用报告工具。冻结目录恢复、原 case/seed/文件保持、global无离线case、报告不向后续阶段传播均有回归。

本次代码差异、分批源码快照、测试日志和核对结果位于 /data-training/lyt/outputs/ours_stage_context_implementation_20261129/；最终检查结果以该目录 final_verification.json 为准。此次本地验证不证明实际 token 或费用已下降。后续逐批对照必须使用各批对应源码快照和独立新实验目录，固定模型、任务、Fix、seed、内循环上限及阶段预算；按 §1.4 比较命中/未命中/输出、压缩数、唯一模型响应数、交付与成功率，不把旧实验直接续跑当作新布局对照。正式对照尚未启动。


### 5.10 参考读取、自测输出、目录与分类缓存修复（2026-11-30）

审查基准 c2db5fe7afc37237b008e44d2c92a78ceaef4cd7。本次只修改代码、合成 fixture 回归和本文件；不重跑、迁移、重分类任何旧实验。六项修复如下：

1. facts.sample_reading 在路径、checksum、数组及 simulation stamp 校验后，get_pose 复用 Pose.from_privileged，与 SnapshotScene 本地读取一致。当前 XYZW、明确标记的历史 WXYZ 统一成 XYZW，不推断顺序，不改变参考采样时刻或评分。完整性错误仍明确失败。
2. published_references 名称映射先判断非空字符串，dict/list/None/空字符串继续共用主体不可用语义，不再在字典成员查询处提前抛 TypeError。不吞完整性异常；缺参考不统一跳过 evaluate，effect 必要参考缺失仍为 unknown。
3. test_report.capture_output 在 A2 自测内同时捕获 Python 与文件描述符 1/2（包括继承标准流的子进程），刷新缓冲并 finally 恢复；终端只返回最终 JSON 摘要，函数输出落到本阶段 function_output.log。已有 timeout、incomplete、部分完成、非零退出及原预算保持。未修改共享 workspace tools 上限。
4. views.value_schema 的有限采样识别 public codec 列表元素的逻辑标记，ndarray/tuple/bytes 与普通 dict 不混淆。数组仅读取元数据，不为目录解码完整数组；原 inputs、case、seed 均不变。
5. overview.json 多行排版，完整 case/tool 目录存为一行一项的 JSONL，主目录含数量、前三项预览及详细入口；完整 schema 沿用 details/input_schemas.json 并多行排版。Agent 按 start_line/end_line 分页按需读取，不强制全读。所有目录随现有输入冻结、登记；A4/A5 不获得离线 case，自测报告不传播。
6. 新 interpretation.py 为正式效果分类定义 interpretation_revision：对明确列出的参考解码、名称表/绑定、参考计算、效果分类、checker 执行与公开编解码依赖源码内容，以及 numpy/scipy/yourdfpy/trimesh 版本做稳定摘要。包含 effects、facts、reference_core、reference_bindings、scene_entity_names、pose_api、measurements、privileged output/types、monitor、ours_critic_api、sandbox/worker、runtime/runtime_public/ours_public_api、historical_ik、lift2_model 及版本定义本身；不包含 prompt、overview、自测或报告，不使用整个仓库版本、mtime 或绝对路径。epoch 的 critic 代码和物理快照模型身份仍按已有封印链路验证，不替换为本版本。

services.wave 的分类键及分类收据均包含并校验 interpretation_revision。版本不同或无版本的旧分类文件不会被新请求采用；需要分类时写入新身份路径并保留旧文件。物理 ExecutionCache 身份不因 reference_core 解释变化而变化，不因此触发仿真。Campaign 在发布/调度前、run_task 在初始程序处理前检查已封存 wave 与继承 wave；缺版本或版本不同拒绝不兼容恢复并说明应使用原运行时，不自动迁移或重写已完成 wave、统计或最终结果。此为保守兼容边界：旧实验应使用其原实现查看或继续，不能用新解释直接续算。

验收使用部署环境 /home/lyt/miniconda3/envs/lyt_isaac50/bin/python。日志、合成 fixture 及核对结果位于 /data-training/lyt/outputs/ours_followup_repairs_20261130/。新增回归覆盖三种姿态参考的正式/隔离工作区一致性、五类主体×有无名称验证、自测 Python/fd/子进程输出及异常、codec 原始/编码 schema 一致性、48 case×多数组布局目录的实际 read_file 分页、解释缓存命中/换版/保留旧件及恢复拒绝。既有回归继续覆盖 checksum/stamp、timeout/部分完成、阶段 start/resume、剩余预算、冻结输入与材料访问范围。最终全套回归 124 项通过、0 失败、0 环境阻断（regression_complete.log，34.699 秒）；计数与日志见该目录 final_verification.json；mock 的分类/模型分支不是实际模型或物理任务试验。

阶段独立会话、同阶段续接、五方向并行、131072/104857 上下文设置、阶段预算、0/1 分配、候选数、READY、评分、排序和 seed 保持。未增加强制自测、修订、记忆或历史裁剪。此次验证不能证明 token/费用已下降；真实效果仍需后续固定条件的新实验。


### 5.11 新版三任务演化对照启动（2026-11-30）

按用户授权新建 goal，使用 §5.6 同份 ASPIRE Fix，仅重新执行 Ours W₀、演化及正式 validation/held-out，不重新生成 Fix。新目录 /data-training/lyt/outputs/ours_independent_stage_three_tasks_deepseek_20261130_025353；task_15 / task_12 / task_11 分别初始分配 GPU 1 / 2 / 6，每卡四 worker、三任务并行、五方向并行、批内私有池及批末保守合并。使用 §5.9–5.10 新会话与修复实现，保持现有 0/1 内轮、五外轮上限、模型、预算、131072/104857、评分及 seed。旧实验完全保留；旧 Fix 为输入来源，其历史成绩不充当本次执行结果。

监控目录每10秒更新流程、阶段及错误，每30秒增量去重统计原生 usage；resource_watch 每20秒记录 GPU/进程显存与模型阶段 usage 变化，超过180秒无 usage 变化仅发出检查标记，不自动判定模型停滞或杀进程。持续检查实际日志、进程与作业终态。代码问题保存证据后修复，冻结输入不热改，解释版本不兼容拒绝混用；方法问题由用户决定。外部 GPU 占用影响仿真时按用户授权安全换卡或扩为两卡，迁移必须沿现有退出证明、收据及物理缓存规则，不操作其他用户进程。当前状态以 run/run.json、monitoring/status.json 和 resource_health.json 为准，启动并不代表已完成或 token 已降低。

首外轮早期实测（本实验 monitoring/w0_complete.json、first_real_A1_A2_A3_sessions.json、first_real_A4_scope_and_thread.json）：W₀ 三任务依次为 0/12、2/12、0/12；15 个方向均获得非空预览，每方向 12–48 case。已观察到三条 A1→A2→A3 链的九个独立原生 thread；抓取五方向全部退出后才启动独立 A4 thread，其目录无离线 case/schema，仍可读原授权程序、候选和真实执行记录。A2 绑定/显式样例自测已在真实阶段使用，单位不匹配草稿经 Agent 自测修订；少量草稿/fixture/提前调用错误保留在本阶段报告，不改正式交付、不新增回修。曾出现一次较长 usage 间隔，原 worker 后续自行恢复连续响应，无人工重连或预算重置。此处仅为中间链路证据，不代表全部外轮、真实候选执行、最终评测或 token 节省已验证。

首外轮 S10/S11 实测补充：15 个 A2 均一次正式接收，15 个方向各用 1 内轮后退出（9 READY、6 MAX_ROUNDS），没有正式阶段拒收或整方向输入失效。三个 A4 分别主动交付 8/5/6 个程序，全部接收、无程序拒收；实际矩阵为 96/60/72 case，GPU 1/2/6 各四 worker 已同时执行。证据见 monitoring/first_outer_all_A2_accepted.json、first_outer_all_inner_complete.json、first_outer_A4_acceptance_summary.json。首批真实调用检查区分“部署注册”与“实际调用”：早期已结束程序未调用候选工具，记录并保留该 Agent 选择，不加调用门槛；不能因此声称真实效果 checker 已全面覆盖。一次较长收尾在原期限内形成可信记录且进程树停止，无强制重启；部分 IK/分割/终止后运动/限位拒绝另列为公开技能失败路径，未放宽物理规则。当前成功数和最终结算仍以运行收据为准，实验尚未完成。

监控修订 usage_gap_visibility_01：首外轮已结束 48 个逻辑阶段的封装终态中，task_15/outer_01/motion/target 标记 response_stream_disconnected，完整用量未知；同阶段原 worker 后续继续完成，没有重发逻辑阶段或重置预算。实时原生 response-ID 总账原先只显示已取得计量，现额外列 completed_wrapper_usage_gaps 与 completed_wrappers_checked，保留 wrapper usage_accounting 作为缺口定位，不把其 known_usage 再加进总账。此次只重启只读观察器；前后已知计量完全一致：输入 207618173（命中 196939492、未命中 10678681），输出 4105082，其中思考 2391212（输出子集），3899 个唯一计量响应。合计 211723255 仅为当前已知部分，不是完整收费量，缺失部分不补零、不估算。原始模型/物理收据不改，修订及验证位于本实验 monitoring/revisions/usage_gap_visibility_01/verified.json。

2026-11-30 后续观测：开门第5外轮四个 A1 结束后的 S03 输入准备完整耗时约37–38分钟，取代进行中暂记的20–30分钟。实查最近三波共有276个去重执行、11110个 get_object_pose 观测；四方向均选择该操作。make_preview 当前逐个运行 preparer，完整取得有效候选后再按每seed最多4个做既有平衡采样，因此脚本耗时随观测数增加；作业持续完成并更替，四方向最终各取得48个预览case，未发生死锁。未提前截断或改变采样/seed；只给本实验 poll.py 增加 post_agent_script_seconds 展示，避免将这部分混作 Agent 推理时间。证据：monitoring/slow_preview_context_count.json、slow_preview_diagnosis.json、slow_preview_completed.json。

相同时点的已结束 Agent 阶段比较保存在 monitoring/comparison_20261130/：219个已结束阶段中198个与旧Ours同任务/外轮/方向/角色阶段可做完整计量配对，排除任一侧用量不完整和旧版未发生模型请求者。配对已知 token 为旧690.524387M、新951.306052M（+37.8%）；A1/A2/A3/A4/A5 单阶段平均分别约变化−0.8%/+66.8%/+30.2%/+6.9%/+79.5%，本次不能宣称 token 已降低。这是当前演化轨迹的描述性比较，不是仅改变会话边界的控制实验；阶段推理耗时与 S03 脚本耗时分开统计，未知用量不补零。详见该目录 report.json、new_completed_stages.csv、paired_stages.csv。

后续真实效果判定证据：task_11 第3外轮存在36次带 scope 的候选调用，输出质量效果分类为34 pass、1 fail、1 unknown，checker错误0。fail为观测显示抽屉面但工具未报出测量；unknown为候选自身抛出“the observed samples do not define a face plane”，按未正常返回处理，不补为pass。该批只覆盖 output_quality，未据此声称全部 execution_effect/checkpoint 分支已实测。已只读核验本实验1032份分类收据均带当前 interpretation_revision，无旧版混用，也未做重分类或物理重跑。证据位于 monitoring/settled_wave_effects_audit.json、task11_outer03_nonpass_effects.json、live_classification_revision_audit.json。

本实验 task_11 已完成全链路（该任务结算时，其余两任务仍在运行，goal 未完成）：5外轮开发最佳为8/12、10/12、10/12、11/12、11/12；validation 的 Fix 为0/12、演化最佳为10/12，选择演化程序58f75bae0fa941917577408791d8e354a4f3ceaaac7550c140a5f5979b22e1ed。选择发布先于 held-out 派发；held-out seed25–48共24条、15成功9失败（62.5%），无缺seed，全部可信且执行进程树停止。已复核选定冻结包32个文件哈希、validation与held-out共48条原始trace校验和；task_11作用域进程扫描无残留。批末合并尚未发布，私有MPS/整个campaign所有权仍随其他任务保留，不提前声称全实验结束。证据：monitoring/task11_final_completion_verified.json、task11_final_trace_checksums_verified.json、task11_finished_process_scan.json，正式结果 run/ours/tasks/task_11/final/report.json。

截至2026-11-30 17:31，三个任务全部219个A1/A2/A3阶段已正式接收（task_15、task_12各75个，task_11为69个）；73个方向各执行1次内轮，45个READY、28个MAX_ROUNDS，另2个方向为ZERO_BUDGET，未签发模型阶段。无失效方向、无空预览，正式离线记录仅见正常执行或准备器的input_unavailable筛选状态。15个A4也均正式接收，无单程序构建拒收或整组失效。这里的接收与READY不代表评分设计正确或任务成功；草稿自测错误仍按原记录保留。核对依据：monitoring/all_tasks_inner_completion_verified.json、all_tasks_A2_completion_verified.json、all_tasks_A4_completion_verified.json。此前已结束的247个模型阶段原始终态均为returned/completed，无阶段超时或中断（model_terminal_audit_20261130_1717.json）；usage缺口仍按上述规则保留未知。

截至2026-11-30 17:31，task_12已完成5外轮，开发最佳依次为3/12、4/12、7/12、7/12、7/12。第5外轮8个新程序完成96条执行，与已有演化最佳12条组成108条比较记录；仍选择f1437973b45b2f0863ca40aeab60b9e9e81e667b430b7ca8cdb79dfe707356e1。A5接收后以MAX_OUTER_ROUNDS冻结，初始Fix为1b3e5e95bacaf378d7c894dd4493050b6fed7a3ebbc3f54f704939a8f620d90b；两冻结包共43个文件通过Builder.verify。已实际派发GPU2上的ours_validation、seed13–16，完整validation集合为seed13–24、两程序共24条；当时尚未发布selection或最终报告，不能把演化结束视为实验完成。task_15仍在第5外轮开发仿真。证据：monitoring/task12_outer05_wave_verified.json、task12_final_validation_start_verified.json，以及任务freeze.json；未热改冻结输入、迁移旧记录、调整并发/预算/seed或修改运行代码。

2026-11-30 18:23补充终验：task_12已发布S20 complete，validation为Fix 1/12、演化最佳6/12，按原validation规则选择上述演化程序。selection发布先于首批held-out派发；held-out seed25–48完整24条、7成功17失败（29.17%），仅执行选定程序。已逐条核对validation/held-out共48条可信终态、进程树停止、trace及登记原始文件SHA256和完整调用索引，并复核两冻结包43个文件；正式报告与原始成功数一致。任务作用域进程扫描无残留；共享服务及campaign私有MPS仍随task_15保留。失败样例检查中已查13个失败程序均正常退出，日志集中于感知未定位、IK/轨迹/抓取失败及硬限位拒绝，未放宽物理规则或修改成绩。证据：monitoring/task12_validation_selection_verified.json、task12_final_completion_verified.json、task12_finished_process_scan.json、task12_heldout_failure_inspection_1813_v2.json，正式结果 run/ours/tasks/task_12/final/report.json。当前仅task_15尚在运行，批末合并与整个goal仍未完成。

2026-11-30 19:23补充Agent链路终验：三个任务全部249个逻辑Agent阶段（task_15/task_12各85、task_11为79）均正式接收、returned/completed；249个原生thread ID互不相同，249份实际原生配置均保持131072/104857。没有新增阶段回修或A3回退A2。证据：monitoring/all_agent_stages_completion_verified.json。task_15第5外轮以新程序01ec135a8e1f6b21879848c56f412bffe0e8a2da6c4f4fff0d03aaba7384fe9c取得4/12，五外轮开发最佳依次3/12、3/12、3/12、3/12、4/12；最后A5接收后按MAX_OUTER_ROUNDS冻结。初始Fix为5391392a20a6ea8ce0c65dcfc6c8677010b7c1a1c57e367f040ee4a63d3b2199，两冻结包共59个文件通过Builder.verify。已启动GPU1、四worker的validation（seed13–24、两程序共24条），此时尚未结算，未启动held-out。证据：monitoring/task15_outer05_wave_verified.json、task15_final_validation_start_verified.json；批末实际发布文件是library/batches/batch_01/merge.json，必须等三个任务全部完成后核验，不能以任务演化结束或不存在result.json作为合并判据。

249阶段的Agent用量已按§1.4完成独立快照核对：22149个唯一计量响应，已知输入1197778410＝命中1135186416＋未命中62591994，输出22145195（其中思考12691249为输出子集），已知总计1219923605。逐阶段、逐任务及总账完全一致；task_15首外轮motion/A1的1处usage缺口仍未知，不把这些已知数称作完整收费量。已知任务合计依次为401.841707M、415.290911M、402.790987M，首项含缺口。对223组两侧均计量完整的同阶段样本，旧794.155877M、新1070.290769M（+34.77%）；A1–A5单阶段平均token变化依次+2.47%/+56.15%/+31.50%/+1.25%/+82.93%。其中配对A2的单次计量响应平均输入从60787降至55689，但每阶段响应数从83.81升至142.86，不能只据单次输入减少判断阶段节省。普通与压缩响应均计入，未把工具调用数当响应数；这仍是不同实际演化轨迹的描述性比较，不是单因素因果结论。Agent时间含模型和阶段内工具工作，S03与物理执行另计，并发阶段工作时间之和不是任务墙钟。快照、完整逐阶段CSV、配对CSV、各阶段汇总与响应量分解位于monitoring/agent_usage_complete_20261130_1923/；仅用已有计量解析生成，未增加模型调用、重算正式成绩或覆盖原始记录。

2026-11-30 20:01历史故障补核：task_15第3外轮实际发生过4条MPS相关UNKNOWN尝试（seed1/3/5/6），不能把当前告警为空解释为整次实验没有MPS故障。故障窗口约12:07–12:26，包含当时正在运行的case，不能全部算作纯额外损失或把四个并行尝试耗时相加当墙钟。原事件记录为退役客户端时MPS控制命令阻塞，随后ps命令30秒超时并隔离服务；既有协调器待槽位退出后重启私有服务。四条原UNKNOWN仍原样保留且不参与S/F成绩；已逐条核对原process_owners与recovery_clearance相同、原进程身份已退出、清理时间早于同execution_key的attempt1重跑，四个重跑结果均为可信且进程树停止的F。证据：monitoring/mps_four_unknown_recovery_verified.json、对应attempt0的recovery_clearance.json及run/mps/gpu-1/p-bn9rmdbn/automatic-recovery.json。底层超时原因不据此归咎于Agent或critic，也不据恢复成功承诺不会再发生MPS超时。

底层watch本来已保留UNKNOWN计数及清理证明，漏显发生在只读poll简报省略已恢复历史，观察时又只引用了当前告警。现复用已有计数，在简报及live_samples中增加historical_native_errors，独立显示UNKNOWN4条、已确认清理4条，不将已恢复项冒充当前阻塞。备份、差异与验证位于monitoring/revisions/native_history_visibility_01/；已知usage总账前后完全一致，不重启控制器、不修改运行代码/方法、不迁移会话或改写原始失败记录。抓取完整时间拆分位于monitoring/timing_breakdown_20261130_1946/：当时521条事件齐全的已结束物理记录（4条UNKNOWN另列）平均准备64.8秒、code活跃176.8秒、结束后处理41.9秒；code预算300秒，启动/准备看门狗600秒，结果收尾期限120秒。五外轮墙钟合计965.4分钟，其中仿真及等待609.1分钟、并行方向段含离线脚本268.9分钟、A4为57.8分钟、A5为22.0分钟、其余脚本7.6分钟；MPS故障窗口已包含在这些墙钟内，不能再加一遍。第3外轮关键方向的输入准备与A2工作包发布单独耗时44.0分钟，属于逐观测preparer和采样流程，不是仿真环境启动。task_15的validation现已完成（Fix2/12、演化6/12），按原规则选择演化程序后再派发held-out，核验见monitoring/task15_validation_selection_verified.json；最终held-out与批末合并仍在等待，goal未完成。


2026-11-30 仿真耗时比较补核（只读分析，不改运行设置）：以ASPIRE正式单技能实验aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full与本次实验的去重物理结果、runner显式事件为依据，开发阶段task_15/task_12/task_11每次trial平均总时长分别为ASPIRE221.9/217.6/231.0秒，Ours283.7/247.5/186.0秒；样本量分别480/480/480与480/420/384。ASPIRE实际为6worker，本次为4worker；旧ASPIRE复用worker resident，本次robot_job每seed构建executor并在finally关闭，Ours全部开发trial都有application_start事件。不能将并发差异或不同演化程序造成的总墙钟差归因于单一因素。Ours开发trial的准备/code活跃/结束后处理平均秒数依次为task_15 62.0/177.0/44.7、task_12 61.6/178.1/7.9、task_11 62.4/118.4/5.2；ASPIRE依次66.8/151.4/3.7、41.3/174.2/2.1、70.5/157.1/3.4。此处结束后处理严格指policy_finished至native trial finished，包含Monitor.finish与FactRecorder.finalize，不包含robot_job外层executor.close全部耗时，不应笼统称作进程退出耗时。开发采证索引的collection直接记录：含W0的task_15共492条，materialize_save平均42.54秒、每条保存约165.0MB；task_12共432条为5.78秒/43.4MB，task_11共396条为3.33秒/23.7MB。说明抓取快照物化、数组存储与校验是实测收尾开销，不能只把它归于模型推理。证据：monitoring/aspire_execution_timing_comparison_20261130_2004/{comparison.json,execution_timing.csv,fact_recording_costs.json}。

方向段为五方向异步A1→输入准备→A2→参考绑定→A3（当前最多1内轮）→离线评价→屏障的墙钟，并非仅内循环。search.make_preview当前遍历全部符合操作筛选的上下文、逐条隔离执行prepare，再按seed最多采样4条；task_12第5外轮上下文来自最近3波276个执行，其中get_object_pose有11110条，四方向输入准备实测37.4–38.0分钟，最终各48个case。脚本化不代表常数级处理；隔离进程启动、数组恢复与序列化会随观测数重复发生。本次只解释现有行为，未提前抽样、削减证据或取消隔离。方向关键路径逐段计时见monitoring/timing_breakdown_20261130_1946/critical_direction_breakdown.json。


2026-11-30 实验最终完成：控制器20:12:37正常退出（returncode=0），总墙钟62313.7秒，即17小时18分34秒。三个任务均完成五外轮演化、冻结、两程序validation及选定后24 seed held-out；task_15 validation Fix2/12、演化6/12，held-out演化3/24；task_12为1/12、6/12、7/24；task_11为0/12、10/12、15/24。三项均按既有validation规则选演化程序，全部72条held-out原生执行成功完成，任务失败与执行错误分开。task_15最终48条validation/held-out逐条校验原trace与封印文件checksum、seed、程序、可信终态和停止状态，两个冻结包共59文件通过Builder.verify，补齐此前待验项。批末保守合并经纯函数重放，三个分支与任务pool_end一致、冲突0、初始30个锁定工具原样保留；新池df9b5ecfaac295449bcecd000d3cc83fdfcd3f16bb17b6c54f1c5608cf9ba66f，快照与聚合统计内容身份均校验通过。

终态核验未发现本实验控制器、Agent、worker或监控残留进程，三私有MPS cleanup均stopped=true，当前无MPS进程；未终止共享视觉服务或其他用户进程。483个冻结运行源码摘要与启动清单一致，实验期间没有热改运行代码或提示词。完整收尾证明：monitoring/task15_final_completion_verified.json、final_batch_merge_verified.json、final_cleanup_and_source_verified.json、campaign_completion_audit.json；此前task11/task12终验文件保留。观察脚本修订、4条MPS历史UNKNOWN及其清理重跑、1处未知usage缺口均保留，不用最终正常结束掩盖这些限制。原先等待held-out和批末合并的记录为当时状态，现由本段及终验文件结算。


2026-11-30 最终运行报告（已有正式证据的只读派生统计）：monitoring/final_experiment_report_20261130/report.html及ours_three_tasks_report.zip给出三任务15外轮、249个Agent阶段的逐方向时间与token、75个方向槽位的关键脚本区间、W0/validation/held-out墙钟和成绩、异常及限制。原预算job起止时间重新计算，命中/未命中/输出/思考与唯一响应账完全核对；task_15首轮motion/A1缺口保持未知。单实际Agent阶段平均时间A1–A5为5.52/14.70/10.57/8.36/4.47分钟，平均已知token为2.528/8.191/4.343/4.797/3.224M；A1均值含一处未知缺口。方向内时间为工作时间，并发总和不等于任务墙钟。报告按job派发至进程树停止界定整波仿真，比此前task_15按trial finished边界每波多3.6–4.1秒，相应减少其余轮间脚本，外轮总墙钟不变。五外轮合计拆分：task_15为方向268.95、A4 57.84、仿真609.40、A5 21.95、其余7.29分钟；task_12为348.57/30.70/450.63/23.73/3.10；task_11为308.34/36.85/311.56/21.42/2.21。离线调用状态快照中prepare input_unavailable是单观测筛选结果，不将其107723条直接叫作整轮故障；空preview和方向invalid均为0，73活跃方向完成1内轮，2方向按0预算跳过。局部函数CPU profiling、所有Agent临时探索异常的全文分类和真实费用账单不在此次报告证据范围。报告为HTML/CSV/JSON数据交付，不新增竞争性架构/审计Markdown；未启动模型、仿真或改原始结果。


## 6. v4 A12 / 按需输入 / resident 实施与验收（2026-12-01）

本轮按当前工作树实施，HEAD 仍为 b5bf75869a64abcead5cb17f4acf58e12b567e0f，未 reset、clean 或回退。开始时已有本规范的历史补记及 main_results/ours_single_skill3_independent_stage_inner1_20261130_results.md，均保留；修改前规范全文及身份保存于 /data-training/lyt/outputs/ours_a12_demand_offline_20261201_161013/spec_before.md。§5 的既有正文逐字保留，static_validation.json 记录核对结果。

| 模块 | 实际入口与完成内容 |
|---|---|
| A12 | search.Direction.run → outer_XX/Q/target_critic；preparation.prepare/load_prepared、stage_tools.StageTools 贯通 ModelCalls/model_job/model_runtime/Codex/Harness。首次准备快照、幂等进度、目标/preparer/准备 contract/case 冻结与最终 critic/goals/epoch 冻结分开；epoch 含准备版本与 case 身份。defer、无兼容输入退出，正式交付失败不加模型修复循环。 |
| 预算和恢复 | 一个 business 模型阶段，默认 3000 秒；prepare 的 ProcessJobs 标 stage_subtask，继承父阶段归属和取消、只有调用资源期限，不建子阶段预算。父进程消失时收回；已确认停止的取消子调用在原 A12 内续接，未确认停止不重复执行。 |
| 共享记录 | summaries.facts/工具关系表投影已有授权包；每方向 direction_state.json 是当前冻结快照。A4/A5 只拿目标与正式 Top1 排名摘要，不拿方向私有 case、参考值、完整笔记或自测详情。实际调用/effect 由 calls/effects 去重统计，registry 仅表示可用。 |
| 输入 | context_index.py 共享轻量索引、execution 去重、offset/SHA256 定位；新 monitor.json 引用单份 contexts.jsonl，不重复内嵌大 context；旧格式建旁路。仅当前候选读 context，通过后才按引用载入源 trace 元数据，同一准备/验收内复用解析；不预载全量 arrays。failure/success 平衡、program 轮转，每 seed 四个有效 case 停止，逐 entry 进度决定恢复顺序。 |
| critic / 自测 | critic_math.py、critic_template.py 随工作包和正式 worker 发布；reference_core/ours_critic_api/delivery normalization 不替换。call_core.py 和 dependency_core.py 共用单次执行、依赖解析与 recorded-read 语义。A12/A3 的 self_test CLI 和宿主工具实际可执行；没有 fixture 明记 not_run；完整输出与日志保存在阶段 outputs/self_test。 |
| 候选 | A3 每内轮仍可交五候选，支持多个内轮，默认分配继续 0/1；最终只发布原排序 Top1，自动包含传递依赖。A4 最多五份有效去重程序，方向与程序不强制一对一。seed、Fix、incumbent、validation 选择及 held-out 规则不变。 |
| resident / 采证 | resident_slots.py 管理 ProcessJobs 监督的 robot_job --serve，一 slot 串行、多 trial 复用 executor。每请求命令携带来源身份；Monitor/FactRecorder/policy/scratch 隔离，基础设施失败退役，健康任务失败可复用。开发/validation/held-out 分服务，阶段边界和任务 finally 清理；MPS 故障保留 UNKNOWN，确认原身份停止后才续跑。ASPIRE 默认路径不改。 |
| 编码与校验 | 原数组 NPZ 表示、dtype/shape/stamp/query 状态和预算不放宽。只对 finalize 内持有的不可写自有数组复用编码摘要；跨 trial 清空。新 FileDigests 只在单次封存批次内对同 inode 别名去重，后续校验重新 hash，不依赖文件时间戳跨次缓存。参考 manifest 去掉重复 hash，完整性和损坏错误仍保留。 |

工程优化包括索引/按需加载、短摘要、公共计算/模板、统一隔离自测、worker 常驻与采证重复工作消除；A12 阶段结构、按需采样集合、方向 Top1 和五程序上限属于方法协议变更，统一使用 ours-tool-pool-v4-a12-demand。旧 v3 的 protocol.json、wave、epoch、case、评分和完成波次不迁移；配置版本与 interpretation/source 身份检查阻止静默兼容。

离线验收目录为 /data-training/lyt/outputs/ours_a12_demand_offline_20261201_161013/。完整 `unittest discover -s scripts/ours/tests` 在 final_verified.log 为 152 项通过（acceptance.log 同样为 152 项通过）；其中 MPS unavailable 行是受控错误分支测试的模拟输出，没有启动或停止真实 MPS/GPU 服务。新增 test_a12_demand_protocol.py 与 test_resident_protocol.py 覆盖两后端 mock 同会话准备后继续、单 business 预算和恢复、准备幂等/冻结/取消/超时、确定性分层采样及停止、无 fixture、统一评分、输入/module/scratch/随机状态隔离、脱离进程组子进程清理、五候选/多内轮/Top1 依赖、五程序去重、真实调用关系，以及 resident 串行/请求/阶段/退役、lossless 数组和损坏检测。原有针对参考、完整流程、MPS 退休、会话和数据边界测试继续运行。AST 检查 117 个 Python 文件通过；git diff --check 通过。最后的 epoch 绑定还以 final_epoch_protocol.log 和 final_a12.log 定向复验，两个定向文件分别 9/19 项通过，关系表的同名 checker 分组/公开 API 列另以 usage_final.log 单项通过；结果见对应日志及 validation.json。开发中失败的测试日志原样保留。

本轮未启动任何付费模型、Isaac/SimulationApp、GPU 仿真或完整 benchmark，也未接管/停止已有实验。两后端测试替代的是提供方传输；resident 测试替代的是仿真 executor，不能称作真实模型或真实仿真验证。真实 tool-stream 恢复、CUDA/PhysX 跨 trial 状态、场景拓扑切换、MPS 故障退休与真实采证开销仍待独立小规模实验。不能由 mock、case 数量或代码结构宣称 token/耗时已经下降。

本地自测采用现有 Bash 命名空间加每调用更窄的 Landlock、独立解释器/scratch/随机状态和拥有子进程的 subreaper；原因是外层工具沙箱不允许再创建嵌套 user namespace。正式离线 worker 继续使用原独立 OS jail。两者共用计算、读取绑定和返回检查，测试专门验证分离会话子进程的回收，不用一个常驻 Python 模块跨 case 执行。

后续最小真实验证依次为：（1）新建 v4 实验目录，用冻结工作包分别验证两后端 A12 prepare→critic→self_test→A3 与一次同会话连接恢复，核验冻结身份和预算；（2）同 slot 同场景 seed A→B→A（独立受控请求，确认第三次 A 实际执行而非执行结果缓存命中），核对 request/程序/采证/政策状态不串用，并验证任务失败可复用、取消/基础设施异常可确认退役及阶段隔离；（3）一个完整外轮，验证五方向独立推进、最多五个 Top1 工具及五个有效程序、同 seed 矩阵/原 incumbent 规则和 A4/A5 独立会话。全部输出另建目录，完成后再依据 §1.4 的逐响应收据、原生事件和采证计时评估收益，不重写旧记录。

## 7. Codex 默认入口与执行契约修复（2026-12-01）

本轮开始核对的 HEAD 为 fe01b0d1814a1eeae5d30a6278df681932fa7763，工作区干净；未回退或操作已有实验。原规范备份在 /data-training/lyt/outputs/ours_codex_fixes_20261201_181444/spec_before.md。§5/§6 历史记录保留；其中“自测与正式统一”“trial 资源隔离”原验收覆盖不足，不能据其通过数推断已验证本节修复的错误分支。当前规范的 §1、§3、§4 已同步真实边界。

| 根因 | 唯一共享实现与变更入口 |
|---|---|
| 默认配置与未选后端依赖 | 新 ours_default.yaml；benchmark.py 按 architecture 选静态默认、显式配置优先。node4 只切模型。model_runtime.backend_sources/backend_environment/close_model_runtimes 集中分支，unified 递归后应用过滤；Codex 不依赖 Harness/npm/Qwen 安装，保留共享端点池与预算。模型 YAML 本身、通用默认和 wrapper 不改。 |
| trial 所有权、目录和证明 | PolicyProcess 创建登记/有界停止证明 → Monitor.close_processes → PrivilegedResident.finalize/seal → robot_job response/ack → ResidentSlots/NativeTrials/ExecutionCache 校验。service_tmp 固定、policy_tmp 每 attempt 独立；共享 resident 仅增加缺省兼容参数。独立 evaluate 立即注册 native.close。 |
| 依赖不完整 | dependency_core.dependency_closure 为打包/正式离线/自测共用遍历；TaskServices 发布小型装载图，顶层选择权限不扩张。删除 Builder 和正式/自测各自的递归，合法被替换/未入池旧版本仍可作为传递依赖装载。 |
| 自测分数和终态不一致 | 原 records 精确评分原样提取 scoring_core，再重新导出；self_test/TestReport 统一 seed 等权、有效性、计划/活动检查、错误/未执行/中断/未完成及详情归属。候选自身错误继续下一候选；冻结材料/隔离错误终止为 incomplete。 |
| 结构/摘要身份丢失 | delivery 共用引用声明与重复 ID 检查；operations 在 preparation 冻结前统一；context_index 接受合法 program view、核对 trace/seed/outcome；effects/records/summaries 保留 epoch/contract/checker/Q/subject 身份并去重联合事件。 |

这些是工程正确性修复，未改变当前 v4 方法参数：A12、阶段独立会话、五方向并行、0/1、五候选、原排名 Top1、最多五份不同有效程序以及 seed/Fix/incumbent/validation/held-out 规则均保持。自测仍是同阶段预算内可选辅助。没有提高预算/重试或降低隔离；未处理 Harness 独有 JS 返回错误。共享 PolicyProcess/landlock 与 resident 缺省路径保留 ASPIRE/CAP-X 行为，CPU 测试验证同 trial 多次 execute 继续保留状态。

新签发 capability.execution_semantics 覆盖工作包、依赖和执行公共模块，缺少或不匹配时要求使用原运行时；解释身份纳入 normalization/依赖/评分核心。物理 execution_protocol_hash 使用 public_native_resident_trial_ownership_v3，源码及系统工具进入相应指纹，旧缺失所有权证明的收据不作为新可信结果。旧会话/输入/case/epoch/wave/S/F/原始失败均不迁移、不重评、不重写。进行中的旧实验应保留原冻结源码/配置/运行时；本次新版默认和验证后运行应另建目录。Harness 旧实验不得通过换默认 provider 续接。

可直接使用的入口（尖括号内容必须替换；真实运行本轮未执行）：

```bash
bash scripts/benchmark.sh plan --architecture ours
bash scripts/benchmark.sh plan --architecture ours --config configs/benchmark/ours24_single_skill_fix_node4.yaml
ROBOLAB_CODEX_EXECUTABLE="<CODEX_0.170.0_EXECUTABLE>" bash scripts/ours/start_ours_campaign.sh --tasks <TASK_ID> --ours-fix-source "<COMPLETED_FIX_RUN>" --output "/data-training/lyt/outputs/<NEW_RUN>"
```

DEEPSEEK_API_KEY 由既有环境提供，不记录密钥。真实本机版本探测为 codex-cli 0.172.0，严格 runtime preflight 因与固定 0.170.0 不同而拒绝（runtime_preflight.json）；未更改 profile、安装或全局认证。真实验收前须通过已有 ROBOLAB_CODEX_EXECUTABLE 指向匹配版本，不能修改期望版本绕过。本轮两份实际 plan 和环境解析通过，不联系模型/视觉服务；--check 的真实视觉服务连通检查未执行。

验收输出唯一新目录为 /data-training/lyt/outputs/ours_codex_fixes_20261201_181444/。完整无模型回归使用部署 Python、OURS_TEST_OUTPUT 和 HOME/TMPDIR/XDG/actor/runtime 存储均指向该目录，命令为 `python -B -m unittest discover -s scripts/ours/tests -p 'test_*.py' -v`。regression_final.log 为 173 项通过；加入专用验收脚本回归并补齐最后的隔离指纹后，冻结源码的 acceptance_verified.log 为 174 项全部通过（81.658 秒，0 失败/0 跳过）。accept_script_test.log 单独核验专用脚本的 CPU mock 控制流。AST 解析 122 个 Python 文件及最终 git diff --check 均通过；Ours 默认/node4、ASPIRE/CAP-X 通用默认的实际 plan 均通过，未启动服务。新增测试包括被替换依赖闭包、语法/导入错误后独立候选继续、冻结图/case 损坏、深层 traceback、两 seed 不等 case 评分、全错/部分错/READY=false/部分选择、import timeout、取消、defer、timer 恢复、旧阶段/模型拒绝续接；真实 CPU namespace/Landlock 验证主 policy/tool 及 detached writer 回收、A→B→A 临时文件隔离和同 trial 状态延续。模拟边界明确为 Codex/provider 传输、Isaac executor/采证失败与 MPS 故障；这些测试没有启动实际模型、Isaac、CUDA 或 MPS。开发中失败日志保留。最终检查及后续新日志索引见 validation.json。

后续真实最小验收仅在专用新目录执行：（1）匹配版本的 Codex A12 prepare→critic→self_test→独立 A3，注入一次连接中断并核对原 thread/准备版本/剩余预算；（2）`python scripts/ours/accept_resident.py --task-id <TASK_ID> --bundle "<CURRENT_BUNDLE_JSON>" --seeds <A> <B> --gpu <GPU_ID> --output "/data-training/lyt/outputs/<RESIDENT_ACCEPTANCE>"`，脚本直接调用现有 NativeTrials，同 slot 发三次独立请求，确认三个 execution 与目录、同一 service 及最终关闭；没有正式 cache-bypass 参数，也不经过外层物理结果缓存；（3）专用运行分别验证正常任务失败、policy timeout、取消/基础设施退役及 development→validation→held-out phase 边界；（4）一个完整外轮，核对五方向独立推进、Top1/五程序/固定 critic 与评测规则。真实 API、Isaac resident 跨 seed/程序、PhysX/CUDA 重置、真实采证封存及 MPS 退场均仍未验证，CPU/mock 不替代这些验收。未报告未经对照实测的 token/耗时收益。

## 8. 2430fab 后续确定性清理与验收（2026-12-01）

按用户更新的 ours_codex_cleanup_prompt_2430fab.txt（SHA256：097e8fde954723c516e86e2c78b0d30257ec946513a50e654c71fcfe75c66d63）实施。起点 HEAD=2430fab30dbc4b7de1b3a53b044cbfb6b42976f3，起始工作区只有用户未跟踪 TXT；没有回退、覆盖该 TXT、触碰运行中的实验或更改全局 Codex。旧规范/提示原件和本轮全部新证据在 `/data-training/lyt/outputs/ours_cleanup_2430fab_20261201_215623/`。§1、§3、§4 已同步实际实现，§5–§7 的历史试验与当时验收原样保留。

下表“验证”均指本轮代码与离线验证，真实 API/GPU 未执行；问题状态不能理解为已经完成生产部署或收益验证。详细测试函数、修改文件、保留的限制和日志引用另见该目录 issue_matrix.json、validation.json、changed_files.json。

| 问题 ID | 修改状态 | 根因消除/涉及函数 | 删除或合并的旧分支 | 测试与证据 | 未验证边界 |
|---|---|---|---|---|---|
| ID-01 | 已修并验证 | Builder.verify→cache/manifest/program/evaluate_frozen/robot_job；传同份验证 bytes 和 registry，删除裸读 alias 建新基准及重复 deployment ID 判定 | 别名裸读作新基准、descriptor registry 漂移和缓存前漏验 | test_cleanup_boundaries：真实 seal 的变异/缓存前拒绝、验真后换入口、已有 final report；test_contract_repairs：科研 metadata 仍复用物理执行 | 真实 GPU 提交 |
| ID-02 | 已修并验证 | 独立 evaluate 在 manifest/MPS 前绑定 requested path 与 descriptor 声明入口，同字节副本也拒绝 | 相邻 descriptor 存在便采用 | replay_descriptor_binds_declared_path_before_manifest_or_gpu | 真实独立评测 |
| LIFE-01 | 已修并验证 | _process_identity/_descendants 严格未知；NativeTrials 六类 UNKNOWN 共用 unknown_record 保留原请求/job/owners/终态引用 | 检查失败当退出、六个 UNKNOWN 各自丢字段 | ProcessJobs 真实 CPU timeout/cancel/脱离进程组后代；进程权限/枚举故障注入 | 驱动阻塞/MPS 真实故障 |
| LIFE-02 | 已修并验证 | confirm_original_stop 统一有/无 record、slot retirement 和 cache recovery；只接受原整域收据，不再按 owners 消失放行 | 按 owners 消失/旧 clearance 放行；服务退休阻断原完成 trial 重建 | bound_whole_job_stop、vanished_owners 拒绝、原回执绑定及 resident 串行/恢复回归 | 无充分正式回执的旧 UNKNOWN 继续阻挡，不能补签 |
| LIFE-03 | 已修并验证 | MpsPool.close 尝试全部资源后抛错；既有 ExitStack+cleanup_on_exit 保留主错误与其余清理；campaign/native、CAP-X/manual 同步 | 吞 close 异常、顺序 finally 漏后续 closer | 两服务均失败仍全尝试、原异常不被覆盖；evaluate/accept_resident mock 控制流 | 真实 MPS/Isaac 退场 |
| CODEX-01 | 已修并验证 | RPC 发送/ACK 与阶段超时分开；绑定原 thread/turn；deadline 资格不伪造 completed，未决 turn 不盲重派 | RPC 等待一律当阶段耗尽、到时文件改写 completed | rpc_send_ack_loss、deadline_delivery、原时钟/会话回归 | 本机 CLI 非 0.170.0；真实 RPC/断线对账尚未执行 |
| CODEX-02 | 已修并验证 | 原租约落盘、同 ID 有界 release；Stages 唯一继续出口，先保存合法交付，resume 先清理再重建原交付；缺最终响应从原 native/checkpoint 恢复 | release 失败覆盖模型事实并重开业务；恢复先重做 accept | stage_saves_acceptance、release_retries、crash_before_stage_response，模型派发数不增加 | 原 turn 无相关终态证据时保持 unresolved；没有臆造 thread/read RPC |
| CODEX-03 | 已修并验证 | 正常/异常共用当前 call/thread/turn 结算；保留部分用量和 response IDs，不造结束时刻、不重复加 checkpoint | 只有正常返回才累计 checkpoint/response 归属 | exception_checkpoint：100/10/2、错 thread 排除；data_boundaries/cost 原生收据回归 | 实际远端完整账单/命中细分未取得 |
| CODEX-04 | 已修并验证 | requested/effective 说明；native、stage response 各一个最终写 owner，保留 job envelope 和恢复证据 | 同路径重复最终发布、未生效参数称 advisory 软约束 | 原 route/version、flags、时钟及异常结果回归；配置构造与 plan | 未验证远端真实容量；未启用新的输出/温度/300 秒上限 |
| DATA-01 | 已修并验证 | wave 原 trace 投影→load_trace/TrustedTrace→消费者；已有索引也验来源和条目，禁止当前摘要补签 | 当前文件重算 SHA 作基线、已有索引直接返回 | 原 trace/monitor/merged index 损坏、新旧索引、多 program view；参考损坏回归 | 缺原证明的旧 wave 必须留在原运行时 |
| DATA-02 | 已修并验证 | A12/A3 check_call、TestReport 共用角色/状态；可信损坏 incomplete，草稿普通错误可继续，评分仍唯一 scoring_core | A12 局部吞 infrastructure、critic 错误笼统归 tool | 首 fixture infra 后停止、普通错误继续；不等 seed/错误行/READY/超时取消与深层 traceback 回归 | 无 fixture 仍未数值验证，不等同真实效果 |
| OPT-01 | 已修并验证 | 主线程先筛 handoff/零预算，active 为空不构造 contexts，准入仍由 run_task 保留 | 先 contexts 后判断所有方向无工作 | zero_work_skips_contexts；原 handoff/预算回归 | 未测完整外轮时间 |
| OPT-02 | 已修并验证 | s.packet 保持方向 worker 并行；调用内 Future/单遍 bootstrap，独立可变副本 | 每方向重复 bootstrap 两遍；不引入串行 packet | barrier 证明 packet 并行；固定原函数对照材料相同，25→3 loads、10→1 遍历 | 小 CPU fixture，非 benchmark 提速比例 |
| OPT-03 | 已修并验证 | 新成功 case 复用本次 context；恢复仅重载已存成功条目，不重跑 preparer | 成功后第二次加载同 context | demand_preparation：12 候选中 4 次 load/prepare 即停；幂等/中断恢复原回归 | 真实大波次未计时 |
| OPT-04 | 已修并验证 | 既有 SealedEvidence 的 32 MiB 批内缓存，按需 query；同次 verified bytes 解码/发布 | 每 reference 独立 hash/parse/decode；验完路径再裸读 | 两次 query 一次 np.load、返回不别名、容量 0 等价、新批发现损坏；原参考/快照/历史 IK 回归 | 大型真实 capture 的内存/耗时未实测 |
| OPT-05 | 已修并验证 | finalize 内先完成发布，再共用局部 inode digest；删除每 reading 重复 NPZ hash，无跨批摘要缓存 | 每 reading 重算共享 NPZ 摘要 | 与原 finalize 值/stamp/status 相同；2→1 hash，61,964→30,982 摘要字节，预算/损坏回归 | 小 CPU fixture，真实采证未计时 |
| OPT-06 | 已修并验证 | trajectory 一次 collider→同一数值 helper，保留输入/边界异常 | 轨迹逐点重新读取 collider | 与原 trajectory 完整返回相同，3→1 collider 读取 | 实际复杂场景未测 |
| OPT-07 | 已修并验证 | self_test 按声明路径解析；仍验证全部授权根闭包，只有所选 helpers 派发 | 每批 rglob 全输入树；保留全部授权根检查 | 禁止 rglob 的真实 batch 成功；hidden/multilevel/坏 graph/坏 file/越权依赖原回归 | 大目录实际耗时未比较 |
| OPT-08 | 已修并验证 | 父子 monotonic 分段写原 calls 详情；保留每调用新进程、模块、RNG、scratch 和隔离 | 未删除执行隔离，仅补原调用诊断 | 小型真实 CPU namespace/Landlock 批次及失败/取消回归；parent_timing/child timing | 不据此改常驻 worker；真实部署大型批次待测 |
| CFG-01 | 已修并验证 | read_effective_run_config 跟随当前 invocation；仅缺字段 legacy fallback，坏指针拒绝 | 当前资源占用仍读 frozen resolved.json | 真实 flock，模拟 /proc/locks；39001 不再假冲突，当前 39002/GPU 冲突仍拒绝 | 未启动模型 endpoint/GPU |
| PROMPT-01 | 已修并验证 | 一个 A12 goal；prepared 内嵌字段与路径基准，删除旧 target_file/contract_file/prepare_source_ref | 第二个 A12 goal、旧不存在字段、错误 format-only 标签 | 真实 Stages 展开、新 catalog 文件存在；prepare 返回及 no-fixture 原回归 | 真实 Agent 阅读/工具执行待验证 |

本轮只改现有模块、提示与测试；没有新增生产执行器、评分器、依赖解析器、supervisor、后台清理服务、跨阶段长对话或模型恢复轮数。新字段只传递原 RPC/usage/cleanup/停止证明；metadata 计时不参与评分。所有方法参数保持 v4 当前值。

固定 CPU 对照脚本 `compare_fixed_cpu.py` 从 git 只读提取 2430fab 的原函数，与当前函数在同一 fixture 上执行。bootstrap 材料完全相同；trajectory 的数组、诊断、首次碰撞与返回对象相同；finalize 的数值/stamp/status 相同。bootstrap 小样本 0.00593→0.00365 秒，finalize 0.00383→0.00429 秒，后者并未更快；这些单次毫秒计时只作诊断，不能外推 token、费用、总耗时或 GPU 收益。详情为 fixed_cpu_comparison.json。真实 CPU 自测另保留新解释器/隔离/等待与子调用分段，不能把重叠父/子时间直接相加。

兼容策略：方法协议名仍为 ours-tool-pool-v4-a12-demand，参数与评分不变；新 stage execution_semantics 纳入公共核心及所选后端项目源文件，解释/source 身份按现有机制改变，context 索引升为 context-offset-v2-original-trace。旧 issued stage、无作用域旧停止收据、缺原证据 wave 或不匹配冻结材料明确拒绝静默续用；旧实验/会话/原 result/record/wave/S/F 不改写，不按当前内容补签。能完整重验的旧程序包仍可读取；完整 registry 科研变化仍允许相同物理执行缓存复用。历史完整运行应保留原配置和运行时，本轮新版真实验收必须另建目录。

后续真实验收仍未执行，顺序与入口如下；所有尖括号均须替换为实际路径/身份，不是现成文件：

```bash
bash scripts/benchmark.sh plan --architecture ours
bash scripts/benchmark.sh plan --architecture ours --config configs/benchmark/ours24_single_skill_fix_node4.yaml
ROBOLAB_CODEX_EXECUTABLE="<CODEX_0.170.0_EXECUTABLE>" bash scripts/ours/start_ours_campaign.sh --tasks <TASK_ID> --ours-fix-source "<COMPLETED_FIX_RUN>" --output "/data-training/lyt/outputs/<NEW_CODEX_ACCEPTANCE>"
python scripts/ours/accept_resident.py --config configs/benchmark/ours_default.yaml --task-id <TASK_ID> --bundle "<CURRENT_BUNDLE_JSON>" --seeds <A> <B> --gpu <GPU_ID> --output "/data-training/lyt/outputs/<NEW_RESIDENT_ACCEPTANCE>"
```

先核对匹配 CLI、既有 DEEPSEEK_API_KEY 和合法冻结 Fix/工作包；验证一次真实 Codex A12→独立 A3、同阶段连接恢复及 release 失败后的原租约恢复、deadline 资格/原生终态分离。随后专用 accept_resident 直接使用 NativeTrials，三个不同 request/execution/output（A→B→A）不走外层物理缓存；除同 resident_job 外还核对 trial_finish.simulator_identity 的底层进程和 application 实例，缺少或变化不能称为常驻复用通过。再单独验证超时/取消退场、正常任务失败、基础设施异常及 phase 边界，最后一个完整外轮。没有新增正式 cache-bypass 参数。这些模型/GPU/PhysX/真实采证/MPS 检查仍未执行；CPU/mock 不替代真实验收。匹配版本、原生接口不能证明的 turn 保持未决并阻止盲重派，不能承诺无法证明的 exactly-once。

本轮最终验证：部署 Python 3.11.16 执行 `python -B -m unittest discover -s scripts/ours/tests -p 'test_*.py' -v`，`logs/reviewed_final.log` 为 **205 项通过，83.872 秒，0 失败/0 跳过**。最新公共 MPS 辅助脚本的独立 cwd 模块导入另以真实 CPU 子进程验证，只有 /proc 枚举被替换为空集；该 probe 不构成进程扫描或 MPS 实测。原 MPS 退场故障注入回归又独立复验，logs/mps_final.log 为 9 项通过、1.439 秒。四种最终 plan（Ours 默认、node4、ASPIRE、CAP-X）均通过；AST 与 git diff --check 通过。配置期望 Codex 0.170.0，本机实际 codex-cli 0.172.0，严格预检拒绝；没有修改版本、安装或认证。最终索引与源码摘要见 validation.json/source_manifest.json，文件清单和实际差异见 changed_files.json/final_tracked_changes.diff。

开发前四轮回归的旧 StageClock 夹具曾忽略 OURS_TEST_OUTPUT，在旧 CPU 检查桶创建 32 个新 UUID 目录。已修为统一 work()；按本次出生时间窗口、四轮×八项夹具和原进程已退出核对后，仅将这 32 个新目录原字节归档到本次 legacy_stage_clock/，映射和 SHA256 为 legacy_fixture_archive_manifest.json；任务开始前的记录完全未动，无兼容软链接。后续全部测试直接写本次独立目录。

## 9. 176e008 局部收尾实施与验收（2026-12-02）

本轮指令标识 **OURS-176e008-FOLLOWUP-v1**；实际工作区文件为 `ours_codex_followup_176e008.txt`，SHA256 为 `2a412845c02d17ed6e4b351e419b31f763e27953b4f07e021adbde1c6f3d133a`。开始时 HEAD 为 `176e0081cd8d50f288470b6e3ebbb5424fe30c24`，用户已有旧 TXT 删除及新 TXT 未跟踪状态原样保留，未回退或提交。§8 的旧 TXT 摘要、205 项结果、时间和验证边界完整保留；其 LIFE-02/CODEX-02/OPT-04 的当时通过不能覆盖本轮新复现的分支。本轮仅修 R1–R4、收敛 S1–S2，并保留 S3 已清楚的职责，不重新实施原 21 项。

| 条目 | 当前结果与实际函数 | 删除／保留的逻辑 | 本轮离线证据及边界 |
|---|---|---|---|
| R1 | ResidentSlots.dispatch 的派生状态移到 diagnostics；NativeTrials.run.unknown_record 同次读取原 result，生成 terminal/ref/identity，正常成功读取端也消费 diagnostics | 删除加工 terminal 和 receipt_error 替换原 error；保留 ExecutionCache.ensure 的完整原身份比较、record_stopped_attempt 和原停止门槛 | NativeTrials→ResidentSlots→ExecutionCache 贯穿有 UNKNOWN／无 record 两条恢复；原 JSON/hash 不变，后续 attempt 仅计数一次。错误 job/request/phase、stop=false、缺收据均阻断；完整回执重建回归仍通过。模拟服务替代 GPU |
| R2 | direction_attachments 与 TaskServices.packet 的非方向分支统一 native.read；JSON 从验真 bytes 投影，二进制用原 store_object | 删除索引/JSON 裸读和原可变二进制 Path 的延后发布；方向筛选与允许文件不变 | 实际 A12/A4/A5 packet 对索引、JSON、二进制分别篡改均拒绝；验真后换原文件仍发布原 bytes。未读取历史实验来推定污染 |
| R3 | model_lease 确认 renewer 后确定 lease_lost；run_codex_task 把必要终结事实写既有 cleanup；recover_call_payload 与 Stages.continue_stage 消费同一事实 | 占位 control_finalized=false，缺字段／未知 renewer 不放行；删除 writer 停止便补造 renewer 已确认的分支 | 正常／缺最终 stage response 判定一致；真实本地 HTTP 拒绝续租后两路径均保留 lease_lost=true、native completed 并暂停。覆盖 deadline 资格、原生未决、占位、缺字段和用量 100/10/2 不重复。模型和 workspace/session 外部边界用桩 |
| R4 | load_a2_case、run_a2_tests 对固定 stage/prepared/profiles/必要 snapshot 身份使用已有 DependencyError 出口 | 草稿 critic normalize、用户 case_ref 选择及 fixture 错误留在原分类；无全 loader 泛化捕获 | 真正发布的 A12 工作包 CLI 注入四类损坏，首次错误为 DependencyError/incomplete 并停批；后续 not_run。三类用户错误分类保留，无数值 fixture 仍未测试 |
| S1 | release_lease 单次；Stages.continue_stage/settle_call_cleanup 用 resume 参数区分首次 gate 与恢复 | 删除内部两次 release 循环、首次 gate 再 release 和恢复分支重复 gate；保留 writer/workspace/native/response 身份检查 | 本地 HTTP 始终 503：退出 1、首次 gate 仍 1、一次恢复 2，均同原 lease，模型计数 1；已释放恢复不再请求。没有真实外网调用 |
| S2 | SealedEvidence 只保留轻量 index 和当前 query 必需的临时 buffer/返回值 | 删除 EVIDENCE_CACHE_BYTES、cache_limit/cache_bytes/_memo/remember、数组大小递归、命中 deepcopy；保留 finalize 内 NPZ 摘要去重及单次 collider 读取 | 两次 query 各解码一次、独立结果、index 只解析一次；同一实例跨 query 新损坏被拒绝，原参考/stamp/type/shape 回归通过。没有大型 capture 内存/耗时结论 |
| S3 | 保留 codex_cli_agent 原生、codex_runtime 阶段、model_job envelope 各自单写 owner；仅补 R3 cleanup 控制事实 | 无响应发布平台、迁移或双写；CODEX-04 requested/effective 和全部期限保持现状 | 阶段最终 response 写入计数为 1，原 native response 存在，model_job envelope 通过；未运行真实 Codex API |

本轮修改 8 个生产文件、3 个测试文件及本规范；没有新生产模块、恢复框架、后台补偿、通用状态机、缓存或重试层。保持 Codex CLI + DeepSeek、A12/A3/A4/A5 独立阶段、同阶段原会话/预算、五方向并行、0/1、五候选/Top1/五程序、固定 critic、唯一评分和全部 seed/评测规则。响应单写职责没有机械回退，max_tokens/temperature/thinking cap/300 秒请求声明没有被启用为新限制。

本轮输出独立保存于 `/data-training/lyt/outputs/ours_followup_176e008_20261201_235634/`。部署 Python 3.11.16 执行下列真实命令，OURS_TEST_OUTPUT、HOME、TMPDIR、actor roots 和缓存均指向该目录，未写项目 outputs：

```bash
OURS_TEST_OUTPUT="<本轮输出>/targeted_final" /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests -p 'test_followup_176e008.py' -v
OURS_TEST_OUTPUT="<本轮输出>/regression_final" /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests -p 'test_*.py' -v
bash scripts/benchmark.sh plan --architecture ours
bash scripts/benchmark.sh plan --architecture ours --config configs/benchmark/ours24_single_skill_fix_node4.yaml
bash scripts/benchmark.sh plan --architecture aspire
bash scripts/benchmark.sh plan --architecture capx
```

最终定向 **12 项通过，3.867 秒**；最终完整 **217 项通过，87.158 秒，0 失败／0 跳过**。日志为 logs/targeted_final.log、logs/regression_final.log 和 logs/plan_*.json；开发时的失败夹具日志保留，没有用旧 205 项冒充本轮结果。AST 和 git diff --check 另列 validation.json。新增测试替代 simulator 创建／模型执行和后续派发为 CPU fixture／计数桩，收据比较、工作包附件验真、阶段 gate、真实本地 HTTP 续租线程、A12 CLI 和错误分类未被替代；既有 CPU namespace 与故障注入回归继续通过，真实 MPS 未启动。

只读版本核验仍显示期望 Codex 0.170.0、本机 codex-cli 0.172.0，verified_codex 按原约束拒绝；这是部署环境阻挡，未降约束或修改全局安装/认证。真实模型 API、Isaac/GPU/PhysX、真实采证和 MPS 退场均未执行；没有 token、总耗时或内存收益比例。完整差异及函数/文件清单在 final.diff、changed_files.json，指令和源文件摘要在 initial.json/source_manifest.json，历史 §8 原字节核对在 validation.json。

兼容性沿现有 execution_semantics、source_manifest 和解释身份机制：相关源码变化由原指纹收集；旧 issued stage 或不完整/已加工的 UNKNOWN 不迁移、不删字段转换或补签，缺终结控制事实仍暂停。已完成历史记录、分数和原始收据保留原运行时解释；进行中旧实验必须保留原冻结运行时，新版真实验收另建目录，不接管旧会话。

后续真实验收仍待用户单独启动：先提供匹配 Codex 0.170.0 可执行文件、已有 DEEPSEEK_API_KEY 和合法完成 Fix／冻结工作包，使用既有 `scripts/ours/start_ours_campaign.sh --tasks "<TASK_ID>" --ours-fix-source "<COMPLETED_FIX_RUN>" --output "/data-training/lyt/outputs/<NEW_CODEX_ACCEPTANCE>"`，可用现有 ROBOLAB_CODEX_EXECUTABLE 指定该版本。核对一次 A12→独立 A3、同阶段断线恢复和一次 release 失败后的原租约处理。再使用 §7 的 accept_resident 命令在专用目录直接调用 NativeTrials，逐请求独立身份与目录完成 A→B→A，不经过外层物理缓存，核对底层 simulator_identity；显式将 LYT_NAVIGATION_MAP_CACHE_DIR 放在该次验收目录，执行中保持固定。分别验证 timeout/cancel 退场、任务失败可复用及 phase 边界，最后一个完整外轮。条件不足保持未验证，不由本轮 CPU 结果替代。

2026-12-02 同日局部修正（起点 HEAD=9eb6fa37189c8319b23eccfc02ea30cc9b2624fd，工作区干净）：仅修 reconciled_turn_state 回溯较早完成调用的问题，新增两项行为测试：早调用已完成、末调用证据不足／身份不符仍 unresolved；末调用自身证据完整则 ended，已有明确状态不变。修前测试复现，修后部署 Python 执行 `python -B -m unittest test_cleanup_boundaries.CodexBoundaries test_followup_176e008.CodexControl test_stage_sessions -v`（PYTHONPATH 含项目及 scripts/ours/tests），**18 项 CPU 回归通过，1.328 秒**；两个修改 Python 文件的 AST 和 git diff --check 通过。证据在 `/data-training/lyt/outputs/ours_last_native_turn_20261202_011758/`。未改方法参数、恢复次数、预算、会话或版本要求，未新增状态管理／兜底；未调用真实模型或 GPU，真实验收继续按既有流程。

## 10. 三任务六 worker 真实实验（2026-12-02，已完成）

本轮 0724 正式目录的三任务、冻结评测、批末合并及本次资源退出均已完成并复验；最终结果与证据索引见本节末[本轮最终验收](#ours-20261202-final)。下面按时间保留准备、早期失败和运行中记录，其中“尚未完成”等描述属于当时状态；不将早期中断目录的成绩、会话、case 或费用混入本次正式目录。

用户明确授权启动并以 goal 实时监督，代码异常保留现场后修复，方法冲突仍询问用户。独立目录 `/data-training/lyt/outputs/ours_three_tasks_codex_a12_6workers_20261202_014008/`，正式运行目录为其 `run/`。task_15 抓取杯子／task_12 开门／task_11 开抽屉分别选 GPU 6／1／4，每卡六 worker，task_batch_size=3、同批私有分支。选择时三卡为显存占用较低的卡（约 11.3／8.4／21.2 GiB），仍有外部负载，不接管或停止外部进程。仅将统一配置的 Ours 上限四改六；默认 preset 资源不改，具体分配写入实验 config/benchmark.yaml。方向内轮仍按 0/1，最多五外轮、五方向并行、固定 critic、Top1／五程序、3000 秒预算和原评分／评测不变。

沿用原三任务的完成 Fix，来源 `/data-training/lyt/outputs/aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full`，三个最终 Fix replay 与源码摘要已由 _selected_fix_program 校验，不导入历史成绩。新目录私有 npm 安装 @openai/codex@0.170.0，经 ROBOLAB_CODEX_EXECUTABLE 指定，未修改全局 0.172.0 或项目版本要求；DeepSeek 参数继续来自唯一 codex_deepseek profile，凭据由已有项目 .env 提供，不写入日志。HOME/TMPDIR/cache、模型运行目录及显式 LYT_NAVIGATION_MAP_CACHE_DIR 均在本次目录；导航缓存执行中不移动。

启动前 plan/check 均通过，现有视觉服务健康，相关 CPU 回归 23 项通过（1.676 秒），日志 logs/prelaunch_cpu.log；launch/resolved_plan.json、launch/preflight.json 和 launch/gpu_selection.csv 保留实际依据。此前 reconciled_turn_state 的未提交修复保留并进入本轮源码身份。后续实际进度以 run/run.json、原生回执和 monitoring 证据为准；启动／CPU 通过不能代表真实实验已完成、常驻验收或 token 降低。

首次实际启动在 MpsPool._start 的服务创建前失败：同 UID 系统进程 PID 404430 `(sd-pam)` 的 /proc/404430/exe 不可读；environ 也为 PermissionError，而进程身份仍存在，按原严格规则不能忽略。该进程属于 user@1006.service/init.scope，不属于本次 session；sudo 非交互读取需要密码。此项当前归为环境读取能力阻挡，未降低扫描／停止证明标准、关闭 MPS 或操作该系统进程。控制器已退出，原 run.json/日志保留 failed，模型作业和原生请求均为零、本次无 MPS owner 收据；monitoring/status.json 记录实际状态。已请求提供具备必要 /proc 读取能力的环境／由管理员处理权限，goal 尚未完成，不将配置与启动尝试称为三任务实验已运行。

用户随后明确要求直接修复基建问题并继续原 goal。已修正上述初始归类：触发条件为系统权限限制，代码缺口为全 UID 扫描没有先限定需检查的进程范围。cuda_mps._SCAN/_processes/MpsPool._start 现采用 §4 的控制器候选／原 cgroup 范围；没有修改 sudo、系统权限、GPU 外部进程、停止证明或重试次数。真实主机 /proc 两种扫描通过（real_proc_scope_probe.json，不启动 MPS），新增三项行为回归连同原退出／身份边界共 21 项通过、1.642 秒，logs/mps_scope_cpu.log；原始失败和源码在 monitoring/revisions/mps_scope_1796149563656281954/ 保留。完整回归和真实恢复结果另依后续收据结算。

该修复完整 CPU 回归为 222 项通过、86.710 秒，logs/mps_scope_full_cpu.log；恢复前 check 再次通过。原 --resume 启动已成功，控制器 PID 38247，三个私有 MPS 服务均 ready，run/mps/services.json 含原 process_cgroup；三任务各六个原生 service 的 ProcessJobs 活句柄已核对，正在 W₀ 首次 Isaac 初始化。失败启动的 run.json/resolved.json/controller.log 原字节归档于同一 revision，根 run.json 现为本次调用的 running 状态，invocations 和 source-repair-resumes.jsonl 记录源码修复；未覆盖原生收据。monitoring/poll.py 仅生成只读运行快照，没有派发／重试／评分写入职责。此时还不能声称真实 trial 收尾、跨 trial 复用或实验完成；后续以正式回执更新。

后续真实 W₀ 暴露冷缓存首次 RTX/RtPso 编译、USD/材质及 PhysX SDF cooking 接近或超过原 600 秒初始化期限；部分进入策略的 trial 达到原 300 秒物理期限。此时尚无模型作业，不能称为模型超时或把“脚本化”理解为定时完成。首条可信 F 的正式 trial_finish 已复验整树停止、evidence_complete 和 reusable，下一独立 policy_tmp 使用相同 resident；完整 A→B→A 尚未验收。初始化／采证未完成及服务停止未确认只保留 UNKNOWN，不计作 F，也不发布完整波次。原始失败均保留，不能按 owners 后来消失把 false 收据补签成 true。

进一步定位到 robot_job.serve 的取消 handler 在 executor.close 正在等待退出时再次抛 KeyboardInterrupt，导致关闭中断、仿真后代残留。已由现有控制器 SIGINT 取消入口停止新派发并收束；旧控制器已退出，三个私有 MPS 的 cleanup.json 均 stopped=true，原残留身份已消失，证明见 monitoring/revisions/resident_close_signal_1796150851519782551/stop_verified.json。修复为 §4 的既有 cancelled Event 幂等关闭，并增加本波异常派发闸门；相关 CPU 回归先为 40 项通过／9.386 秒、再为 52 项通过／12.355 秒。原始取消重入已在 CPU 夹具复现，测试只替代模拟器边界。

用户随后授权分散单卡负载：新配置为 task_15=[6,7]、task_12=[1,3]、task_11=[2,4]，每卡三 worker、每任务仍六 worker，总计十八，保留 0/1 内轮及全部原预算／种子／评分。旧三卡分配原件保存在 launch/benchmark_three_gpu.yaml，不改旧请求。已核对六卡没有本 UID 的外部 MPS 控制器；代码修复改变 public_runtime_hash，新旧物理 execution_key 不同，不混用旧 false 停止收据或旧部分成绩。旧 W₀ 尚无完整波次、模型作业为零；下一调用以新源码身份重新形成完整 W₀，保留全部旧尝试。原目录缓存已由失败调用产生并保持原路径，恢复可复用，不扩大期限或在运行中迁移导航缓存。

最终基建代码 CPU 回归为 **225 项通过、87.898 秒**，原目录 logs/infra_complete_full_cpu.log；原服务关闭信号、异常／取消停止新派发及严格停止证明均有针对性覆盖，AST/diff --check 通过。旧调用最终停止后，70 个已记录原进程身份逐一核验均消失，原三卡 MPS cleanup 均 stopped=true；这只是整体退出核验，旧 stopped=false 收据保持原样。由于旧 slot 的原收尾证明不兼容，未绕过 require_stopped 在旧运行继续，旧目录完整保留为失败现场。

六卡可信实验另建 `/data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_030106/`，正式目录为其 run/；新配置/plan/check、Codex 0.170.0 和源码差异均保留，初始 PID 204993，running。一次性启动准备在新目录 fresh-output 校验后、所有 native/Agent 派发前暂停已确认身份的本次控制器，复制独立的 shader/CUDA/OptiX/纹理／导航缓存副本，随后恢复；约 6.575 秒计入启动墙钟，没有排除真实计算、额外逻辑阶段或常驻调度。只复制缓存，不复制 case、trace、成绩、原收据或模型会话；不使用可写硬链接、不修改旧缓存、不更改运行中的导航路径。记录见 launch/cache_preparation.json。此时仅证明新调用已启动，W₀ 和后续三任务结果仍待真实收据验收。

六卡运行首次 UNKNOWN 已触发受控全局停止，没有继续模型阶段。实际故障为 task_12/seed4 的策略约 163 秒正常返回后，PolicyProcess.close 强杀 launcher 并转 reaper，无法确认 namespace 整树停止，故未封存 monitor；不是该条策略超时。失败及取消在 monitoring/revisions/first_infra_1796152153046587711/，六卡 MPS 后续均 stopped=true、控制器退出。修复为上面的现有 launcher 内 namespace 升级关闭；真实 CPU namespace 测试加入忽略 TERM、non-daemon 线程和脱离进程组 writer，确认原 5+1 秒内全部停止且不强杀 launcher。相关 41 项回归通过／15.134 秒，完整 **225 项通过／92.617 秒**，logs/namespace_shutdown_cpu.log、namespace_full_cpu.log；未放宽停止或证据规则。

重新进行完整三任务前，先用原专用 accept_resident.py 直接 NativeTrials 在 GPU3 验收 task_12 的 seed4→1→4，目录 `/data-training/lyt/outputs/ours_namespace_acceptance_task12_20261202_031730/`，无外层物理缓存、额外 cache-bypass 参数或正式评分写入。其第一个 A 已产生可信 F、整树停止并复用服务，B 在执行；此时尚不能称为三次常驻及最终退出验收通过。GPU 过程中是否实际触发升级分支按 processes.namespace_kill_requested 如实记录，不将 CPU 强制分支冒充 GPU 已触发。

专用 GPU 验收现已完成：seed4→1→4 三次均为可信 F、process_tree_stopped/evidence_complete/reusable=true；三组 request/execution/policy_tmp 独立，底层 Isaac process/application_instance 完全相同。三份 trace 经正式 load_trace 复验，最后 native Supervisor 原收据整树停止、MPS cleanup stopped=true、控制器及记录的原进程身份均已退出；证据为该目录 launch/final_verification.json 和 run/acceptance.json。GPU 三次走正常 TERM 退出，namespace 升级分支只由前述真实 CPU namespace 测试覆盖，未声称 GPU 已触发强制分支。完整三任务另用新目录 `/data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_032958/`，配置/plan/check 已通过，仍按同六卡每卡三 worker；旧失败 slot/成绩/回执不移植。

上述新三任务调用已由正常 start_ours_campaign.sh 启动，控制器 PID 371338；六个私有 MPS ready、十八个原生 service 活句柄已核对，当前为 W₀ 初始化。启动缓存准备在首次派发前完成，独立副本耗时约 7.064 秒并计入启动墙钟，详见该目录 launch/cache_preparation.json；正式请求、原生收据及成绩均为新生成。此为运行中状态，不代表 W₀／外轮／最终评测完成。

随后十八路并发运行在 task_15/seed4 和 task_12/seed5 的正常任务终止后，再现 namespace 停止未确认；已在首次观察后 SIGINT 全局停止，没有进入模型阶段，最终十八 service 与六 MPS 均已退出，原 UNKNOWN 未补签。该失败目录为上一段 032958，原现场在 monitoring/revisions/first_infra_1796153808183142390/。此前顺序耗尽 TERM 五秒后仅余一秒等待 namespace，GPU 并发下不足；现改为已 ready 直接终止其 namespace，将原五秒用于内核整树退出，最后一秒及退场规则不变。旧函数的新增行为负例已复现，局部 45 项 CPU 回归通过／10.484 秒，日志 namespace_immediate_before.log、namespace_immediate_cpu.log；真实 CPU namespace 的隔离与 writer 停止测试继续通过。新 GPU 专用验收 `/data-training/lyt/outputs/ours_namespace_close_acceptance_task12_20261202_034023/` 用原 accept_resident.py 执行 seed5→4→5（包含刚才出错 seed），当前进行中，不据启动断言通过。

本次关闭顺序修正的完整离线回归为 **226 项通过／86.712 秒**，032958 目录 logs/namespace_immediate_full_cpu.log；同目录 stop_verified.json 逐一核验 107 个原进程身份均已退出，未因此改写任一旧 false 收据。真实 GPU seed5→4→5 验收仍在执行，完整三任务尚未完成。

新关闭顺序的真实 GPU seed5→4→5 已完整通过（S→F→S），三条 processes 均 namespace_kill_requested=true、returncode=137、forced_launcher_kill=false、reaper_pending=false，证明已由原 launcher 等到 namespace PID1 退出；三份 trace 复验、独立身份/目录、同一 Isaac 进程及最终 service/MPS 退出均通过，证据为 034023 验收目录 launch/final_verification.json。随后完整三任务用 `/data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_034236/` 启动，控制器 PID 490772，配置及模型/方法与上一调用一致，仅新 policy_execution 源码指纹改变；启动前缓存独立复制约 7.079 秒。真实十八路并发和后续模型／评测仍以该运行原始收据核验，不能以专用单 slot 验收替代。

后续 034236 的十八路并发仍在 task_15/seed1 与 task_11/seed4 正常结束后出现 namespace 未确认，故串行 S→F→S 通过不能覆盖并发验收。观察到原 UNKNOWN 即停止全局新派发，原现场在 monitoring/revisions/observed_fault_1796155062629607696/；六 MPS 与控制器最终退出，未继续模型阶段。另做十八路真实 CPU namespace 并发探针，全部停止（最慢约 0.65 秒），只排除单纯 CPU 进程数量，不冒充 GPU 修复验收；日志 logs/parallel_namespace_cpu.log。当前继续诊断，尚未宣称根因完整修复。专用 strace CPU namespace 探针通过；GPU 冷缓存诊断 `/data-training/lyt/outputs/ours_native_close_trace_task_15_20261202_040300/` 未进入策略即受控停止，没有有效任务结果。预热缓存的 task11 原 NativeTrials 专用诊断在 `/data-training/lyt/outputs/ours_native_close_trace_task11_warm_20261202_040753/`，只跟踪进程/信号以定位，不计入正式成绩或性能对照，不改变任何期限／重试。

诊断取消又暴露 /proc/stat 的 ESRCH 退出竞态，process_job._process_identity 现与 ENOENT 使用同一现存目录核验，新增已消失 PID／仍存在 PID 两种行为检查；修改前故障注入已复现，相关 **49 项 CPU 回归通过／4.550 秒**，日志为 034236/logs/esrch_identity_cpu.log。原 GPU6 诊断 MPS 退出未确认收据完整保留，沿原 MpsPool 同 owner_root 恢复并关闭资源（未派发 native／模型请求），新一代 MPS stopped=true、旧 false 与原 native 收据字节未改；见 040300/launch/mps_cleanup_recovery/result.json。暖缓存单 slot task11 首条为可信 F，跟踪显示 SIGUSR2→PID1 SIGKILL→waitpid 约 35 毫秒，未复现并发问题，已受控停止后续诊断；不能外推十八路修复验收。

为定位剩余并发故障，专用目录 `/data-training/lyt/outputs/ours_close_parallel_native_diagnostic_20261202_041842/` 直接调用原 NativeTrials，三任务各执行开发 seed1–6，六卡每卡三 slot，总十八路；无 ExecutionCache 查询、重试、模型阶段、外轮或正式评分写入。启动缓存于 native 派发前独立复制；用 --seccomp-bpf 的 strace 只跟踪进程／信号，CPU namespace 先验证未关闭隔离。控制器 PID 655701，当前进行中。该部分开发 seed 探针不构成完整 W₀、真实性能对照或三任务实验完成；原失败现场和 §8／§9 历史结果继续保留。

十八路跟踪已复现 task_15/seed5 故障：RPC 先关闭后，PID1 在 SIGKILL 到达前已进入解释器退出（先恢复 SIGINT／SIGTERM 默认处理），随后原五秒 wait 未完成并强杀 launcher。原完整 syscall 跟踪及提取在 041842/logs/process_signal.strace、launch/failing_policy_signal_trace.txt、failing_namespace_signal_trace.txt；首次失败即由诊断共享 cancel 终止其余请求，不跑模型／下一轮。最终六 MPS 均 stopped=true，原 Native service 的 false 停止证明继续保留，diagnostic.closed=false，不以事后 PID 消失补签。

PolicyProcess.close 的局部修正将原 RPC 释放移到既有 settle/process.wait 之后，沿用原终止／reaper／保留资源／严格证明，不增加状态层、期限或重试。旧函数的新行为负例已复现；83 项相关 CPU 回归通过／13.180 秒，完整 **228 项通过／84.965 秒**，日志为 041842/logs/rpc_order_before.log、rpc_order_targeted_cpu.log、rpc_order_full_cpu.log。真实 CPU namespace 测试额外注入 0.1 秒宿主发送延迟，确认 IPC 保持至停止、不提前触发 atexit，并继续覆盖非 daemon 线程、独立 writer 和跨 trial 隔离；故障注入不是 GPU 结果。

修后相同十八路首批负载在 `/data-training/lyt/outputs/ours_close_parallel_native_verify_20261202_043004/` 进行，无 strace、无模型／外轮／重试，控制器 PID 729458；仍仅每任务 seed1–6 的专用 NativeTrials 部分验证，尚未判定通过，也未恢复完整三任务。旧运行的原始成绩、trace、Supervisor 收据及 §8 历史统计保持。

043004 的非 strace 十八路验证仍复现早期 launcher 强杀，首次失败自动取消其余请求，六 MPS 最终 stopped=true；旧 UNKNOWN 和原 Supervisor 的 false 回执保持。RPC 顺序修正不是完整解决，当前确认另一契约不一致：外层本来有 120 秒结果后处理，内部五秒即杀掉仍等待 PID1 的可信 launcher，主动失去后续 proof。现按 §4 保留同一 launcher/reaper，Ours owner 仅消耗原后处理剩余量统一确认所有 writer；未确认依旧停止复用，没有增加总后处理期限或放宽证明。

新增旧函数负例、延迟 namespace 退出后原句柄取得真实 proof、所有 writer 先停止／共同剩余截止点、finished 事件挂接及 setup 不领新等待等 CPU 回归；相关 **86 项通过／13.560 秒**，完整 **231 项通过／85.411 秒**，位于 043004/logs/finalization_before.log、finalization_targeted_cpu.log、finalization_full_cpu.log。Kernel 迟退出由计数／事件桩注入，真实 CPU namespace／隔离回归继续通过，不将其冒充 GPU 内核已验证。

新同负载、无 strace 的十八路专用验证在 `/data-training/lyt/outputs/ours_close_owner_deadline_verify_20261202_044848/`，控制器 PID 838966，仍只直接 NativeTrials 执行三任务各 seed1–6，不派发模型／外轮或正式评分。当前正在执行，完整三任务入口尚未恢复；原模型配置／版本、0/1 内轮、五方向／Top1／五程序和全部评测规则保持。

原 owner 截止点修正的十八路真实验证已通过：17 F／1 S、无 UNKNOWN，18 条 trace 全部经正式 load_trace 验证，18 个 service 原始 Supervisor 的 job/request/stop_scope 整树停止证明与六个 MPS cleanup 全部通过，当前关键生产源码摘要与验证配置一致。证据为 044848/launch/final_verification.json，diagnostic.all_trusted=true／closed=true；仅证明首六个开发 seed 的并发执行／封存／退场，不当作完整 W₀、A12 API 或 A→B→A 全部验收。

完整三任务已在预备的新目录 `/data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_043412/` 正常启动，控制器 PID 907306（started=1370993886），实际启动时间以 launch/controller.json 为准。最新源代码 plan/check 已重跑，较早未派发的 plan/preflight 原件归档在 launch/plans_before_finalization/；旧失败运行不续用。仍为 task15=[6,7]、task12=[1,3]、task11=[2,4]，各卡三 worker，0/1 内轮和全部原协议／期限不改。派发前缓存独立复制约 6.906 秒，计入启动墙钟，详见 launch/cache_preparation.json。当前十八 service 正在 W₀ 初始化；此时还没有真实 Codex 阶段或完整三任务结果，后续由原始作业／波次／评测及退出收据验收。

043412 的 task11 W₀ 已完成十二条可信 F；首轮五方向 A12 在 native thread/turn 创建前约 0.2 秒内全部因私有 npm JS 启动器 exec 同包原生二进制被 Landlock 拒绝（EACCES）而停止。没有模型 turn 提交；原 usage_unknown 保留，不改写成零费用。观察后取消全局，十八 service 原 Supervisor 停止及六 MPS cleanup 均确认；已有 W₀ 和原始失败保留。现通过既有 ROBOLAB_CODEX_EXECUTABLE 指向同包同版本 0.170.0 原生 ELF，原只读授权可直接覆盖该执行文件，不扩大普通工具／安装目录权限，不改全局安装或认证；真实隔离 initialize+thread/start 检查通过且 turn/start=0，verification/native_codex_bootstrap/result.json。

ModelCalls.conversation_turn／Stages.run 局部补齐明确未提交的启动恢复，沿原 gate、单次恢复和 BudgetHandle，首个实际 thread 接收完整原角色提示词，非 not_submitted 丢身份仍拒绝。新增两项 CPU 行为回归（模型与 gate 边界用桩），完整 **233 项通过／84.176 秒**，logs/codex_bootstrap_full_cpu.log。五份未被 Agent 读取的 A12 capability 仅显式更新此次 bootstrap 修复的 execution_semantics；先核验各原 Supervisor、无 thread／turn／工具执行／准备版本／草稿，原 capability 字节、输入摘要、预算及模型回执身份均归档在 monitoring/revisions/prethread_bootstrap_repair_1796160468392260420/repair.json。没有通用迁移接口，全部原 inputs/prompt/grants/budget/preparation 不变；已被 Agent 使用或证据不足的旧阶段仍禁止迁移。

首次 Codex 修复恢复调用 PID1061200 被操作性监督检查误停：累计旧 UNKNOWN 的原停止时间早于本次调用，实际来自上次人工取消；现只按原 terminal.stopped_at 识别本次新故障，旧取消记录完整保留。误停在 Isaac 初始化中暴露另一个真实缺口：ResidentReplayExecutor.run 原来只在 _start 检查取消，TrialExecutor.close 的 pool.shutdown 等在执行中的 worker，直到 MPS 协调期限耗尽。四份原 Supervisor false 不补签；后来所有已记录原身份退出、十二份 MPS 清理 true 也不能使旧运行获得可恢复资格。五个 bootstrap 恢复模型均未派发。

该循环已补原 cancel_event 检查并调用现有 close(force=True)，没有新增执行器／清理器／等待期限。取消／退役失败边界以桩验证，相关 **73 项通过／19.119 秒**，完整 **234 项通过／87.143 秒**，目录 /data-training/lyt/outputs/ours_codex_inflight_cancel_fix_20261202_0535/；这不是 GPU 取消验收。因旧 false 证据不能安全续接，原失败实验封存，新相同方法实验在 /data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_053345/ 正常启动，PID1101204；不导入旧成绩、case、模型会话或预算，不把它称为原阶段续跑。plan/check 通过，仍六卡各三 worker，原协议／全部参数不变，派发前独立缓存复制约 6.632 秒计入启动墙钟。当前为真实 W₀ 运行，尚未确认新 Codex A12 API、真实取消或三任务完成。

053345 三任务 W₀ 均已完整封存（task15=1 S/11 F、task12=1 S/11 F、task11=12 F，无 UNKNOWN），初期十六条 trace 经正式 load_trace 复验；465 项冻结源码摘要初验一致。十五方向真实 Codex thread/turn/start 均有 ACK，prepare_cases 与 A3 已实际走通；此时仍未完成完整外轮和最终评测，不据此声称整轮验收或性能收益。

随后真实工具记录再次定位到本机 /usr/bin/ls 输出正常但返回 255，导致链式 Bash 提前结束；真实 CPU namespace 亦可复现。原版项目 GNU ls 与既有 manifest 摘要一致，三项同隔离链式命令返回零。当前 Codex backend_environment 选择系统 ls 是基建缺口；拟复用项目已有的静态 GNU 工具（不是 Harness JS/npm 运行时），并将其作为共享依赖进入 stage/physical 指纹，候选四项定向 CPU 测试通过（proposed_gnu_cpu.log；新函数仅加载在独立测试进程，运行源码尚未修改）。

工具字节同时属于 IsolatedCalls.semantic_identity，load_prepared 对当前外轮的固定准备版本严格比较，故不能中途替换 helper 或补签旧 case 身份。操作性维护最初在现有 conversation turns.lock 暂停后续派发，发现上述冻结边界后已恢复第一外轮正常推进，仅持有第二至第五外轮入口锁；先按原运行时完整封存第一外轮，再在无活动模型/原生 trial 时统一部署修复、正常 --resume，下一外轮新建准备版本。锁为本次人工维护操作，不增加生产状态机／重试／会话或方法屏障，不排除已派发调用真实耗时；原工具错误与费用保留，旧外轮不重新评分。依据和候选补丁在 monitoring/revisions/gnu_ls_shared_repair/，当前该修复仍待外轮边界正式实施与完整回归。


053345 后续十五方向 A12/A3 和三份 A4 均已提交，三任务各有五个有效去重完整程序；这仍不是完整外轮或最终实验结果。task15 新程序 seed11 在 policy 约 214 秒正常结束后，FactRecorder.finalize 的大网格 np.savez_compressed 超过原 120 秒后处理期限。首次观察 deadline 即取消全局，未将该 UNKNOWN 作为 F 继续；原现场见 monitoring/revisions/npz_finalize_failure/。取消时立即强退 resident 又触发 MPS ps 超时，十八份 service 原 Supervisor 中十五份停止证明为 false；这些原件封存，不以事后 PID 消失补签。六份原 MPS owner 记录及二十四份原收据已按摘要归档；GPU6 原 owner 清理曾遇瞬时 /proc environ 权限失败，后来仅沿原 MpsPool 恢复关闭成功。未忽略权限错误或放宽范围。旧 service 证明不足，旧运行不能安全续接，保留全部费用、会话、case 和成绩，不移植到下一新实验。

本轮局部修复：冻结采证采用上述至多四线程编码、原顺序预算提交；外部取消改为原 native SIGINT 收尾再退出，继续使用原 120 秒上限；GNU ls 复用正式部署，进入模型/阶段/物理指纹。ModelCalls 在取得原 conversation turn 锁后再次检查取消，避免排队时取消后仍提交 business job。此前人工维护锁均已释放。GNU 变更会改变 IsolatedCalls helper 身份，不能静默重绑旧 prepared case；此前拟在外轮边界部署的计划因实际基础设施故障提前停止而终止，未执行旧外轮迁移／重新评分。

离线输出为 /data-training/lyt/outputs/ours_finalize_and_cancel_fix_20261202_0710/：相关 **41 项通过／1.746 秒**，完整 **240 项通过／87.602 秒**。边界取消和乱序完成由桩注入，真实 CPU namespace 测试保留隔离。相同编码器的大网格 CPU 压力样本共 24 项，串行 46.721 秒、四线程 12.330 秒；两者均接受 19／拒绝 5、唯一文件 264441325 字节，每项状态及 reading JSON/NPZ 摘要完全一致。样本来自已冻结诊断输入，不写正式评分；不能据此声称真实 GPU 或完整实验的收益比例。

先行真实 GPU 验收位于 /data-training/lyt/outputs/ours_native_finalize_acceptance_20261202_0718/：直接使用现有 NativeTrials 和上轮冻结的新程序，六卡各三 worker，十八路包含上述故障 program/seed；随后同 slot 实际程序 A→Fix B→A 和主动取消／退场。无模型、外层物理缓存或正式外轮写入，所有 request/execution/输出目录独立。当前正在执行，尚未将 CPU 结果当作真实取消／重采证验收；三任务正式实验仍待该验收后以新目录继续。


0718 真实 GPU 验收已通过：24 条正常回放均有可信 S/F（4 S／20 F），三任务程序 A→Fix B→A 各复用相同原 service/Isaac process/application_instance，request/execution/policy_tmp 独立；三条活动策略主动取消均保持 cancelled，不产生 S/F、不重试。24 条 trace 全部经正式 load_trace 验证，18 份原 Supervisor job/request/stop_scope 整树停止证明、6 份 MPS cleanup 和 466 个冻结源文件摘要均通过。完整证据为该目录 launch/final_verification.json、run/acceptance.json。初始 A 与回放 A 的物理数据、stamp 和数组一致；场景重建后的 renderer instance_ids 重新分配，原读数和摘要未改，诊断比较见 initial_A_semantic_comparison.json。task15 相同 A 的结果曾 F→S，不能据此宣称任务轨迹/结果逐位确定或收益。此前故障 seed11 采证收尾约 56.97 秒，Fix B 大采证约 68.70 秒，均在原 120 秒内；仅为本次真实样本，不是正式性能对照。

下一正式三任务目录为 /data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_0724/，已用当前源码通过 plan/check，保持 Codex 原生 0.170.0、DeepSeek 路由、六卡各三 worker、0/1 内轮和全部原方法／评测期限。启动后由该目录 launch/controller.json 与 run 原始收据记实际进度；不导入旧失败实验的分数、case、会话或预算，也不据验收通过声称三任务已完成。


0724 目录正式调用已启动，实际控制器 PID1770667（started=1371943006），十八个 native service 在 W₀ 初始化；每任务六 worker、分在两卡。派发前独立缓存复制约 6.609 秒计入启动墙钟，466 项源码摘要初验一致。专用只读观察器每 20 秒检查原收据、任务中断和活动 native deadline；新基建故障只向绑定本次身份的控制器 SIGINT 一次并保留现场，不重启、不补评分、不改变生产恢复次数。证据为 launch/cache_preparation.json、monitoring/source_integrity_initial.json、launch/observer.json。当前是运行中状态，尚无完整外轮、validation/held-out 或三任务完成结论。


0724 正式运行的 W₀ 已完整通过：task15=0 S/12 F、task12=2 S/10 F、task11=0 S/12 F；36 条 trace 全部按原 load_trace 和 trial_finish 复验，证据 monitoring/W0_verified.json。十五个 A12 已实际使用独立原生 Codex thread，真实 prepare_cases 只读材料可以读取，后续 A3 沿本方向固定材料独立推进。task11 的 motion/recovery 分别因可选 direction_notes 字段不是 text/list 而按既有交付规则交空，原 invalid_delivery.json 保留，没有补模型轮次／改写失败；其他三方向正常交原排名 Top1。task12 五方向均交 Top1，五个有效去重 A4 程序已由唯一 Builder.verify 复验并进入真实第一外轮，见 monitoring/task12_outer01_programs_verified.json。首批新 trial 均为可信 S/F、无基建 UNKNOWN；首批抽样程序实际新工具调用数为零，不能把可用 registry 条目当实际使用，也不以部分波次声称效果提升。详见 monitoring/first_top1_verified.json、first_new_program_traces_verified.json。当前第一外轮／最终评测仍未完成。


0724 三任务第一外轮现均已进入原生仿真：每任务接受五个完整且去重的程序，Builder.verify 对源码、公开依赖、helpers、registry 与原摘要全部通过，见 monitoring/task11_outer01_programs_verified.json、task12_outer01_programs_verified.json、task15_outer01_programs_verified.json。正式新工具交付分别为 3／5／5，不强制工具方向与程序一一对应。31 个实际原生 thread 互异（15 A12、13 A3、3 A4），会话边界复核见 outer01_model_sessions_verified.json；此项没有强制断线，不冒充真实恢复验收。当前尚未完成第一外轮及最终评测；已有部分可信 S/F 和工具调用样本不作为完整成绩或收益结论。


0724 三任务首外轮现均已完整完成 S12→A5→S15，已按原流程进入第二外轮：开发赢家 task11=8/12、task12=2/12、task15=2/12，均非 validation/held-out 结果。36 条 W₀ 与 180 条新程序 trial 共 216 条均为可信 S/F，无基建 UNKNOWN；三份完整 wave 的原始绑定、文件摘要和 trial_finish 已由正式 reader 复验。每任务 72 条执行保持原六个 resident 身份、72 个独立 policy_tmp；34 个首轮原生 Agent thread 互异。总收据 monitoring/first_outer_all_tasks_verified.json，逐波详见 task*_outer01_wave_verified.json；尚未请求最终 service 退役，不能把试验收尾误作整个 service 停止。

第二外轮 task11/task12 五方向仍各 1 轮；task15 的 manipulation/motion 根据首轮十个 seed 的真实局部 pass、known_coverage=1、failure_rate=0，沿原 0/1 规则分配 0 轮，其他三方向各 1 轮。没有改模型配置、预算、采样或阈值。task11 跨轮当前程序等于原官方首轮赢家、五个 A12 使用新 thread，见 task11_outer02_handoff_verified.json。已核对 task15 两条 sandbox_rc=1：原 300 秒 policy-code 限额耗尽，真实动作/轨迹执行及一次策略越升降关节上限的请求在原日志中；对应 writer 停止和封存均确认，按原正常 policy timeout 保持 F，不改结果／预算／生成程序，见 task15_policy_timeout_diagnosis.json。这些不属于旧采证后处理超时的修复回归。完整三任务冻结、最终评测、分支合并与退出验收仍待后续真实收据。


0724 的 task11 第二外轮新程序 60 条均为可信 S；连同旧 incumbent 复用视图的完整 72 条 wave 原绑定／文件／trial_finish 复验通过，官方赢家为 12/12，见 monitoring/task_11_outer02_wave_verified.json。已按原 DEVELOPMENT_ALL_SUCCESS 条件完成 A5／冻结并启动 validation，未人为缩减外轮或 seed；尚不能作为 held-out 成绩。进入 validation 前，六份原 development service Supervisor result 已逐一核对原 job/request 身份及 subreaper_owned_descendants_v2 停止证明，见 task11_development_retirement_verified.json。

操作性观察器补齐 final/validation/executions_store 与 final/heldout/executions_store 的独立计数、活动请求和基建 deadline／原停止时间检查；普通 policy timeout 不作为基建 deadline。未完成的日志尾行暂不解析，观察超时仅继续观察同一原句柄，不判业务终态／不重派。八项 CPU 故障注入通过，控制器信号和后续调度用计数桩替代，无真实模型／GPU 测试派发，日志在 monitoring/revisions/evaluation_observer_20261202_102002/cpu_tests.log。仅替换本实验只读 observer，主控制器 PID1770667、源代码／预算／评分／评测流程均未改；旧 observer 源码、身份和摘要已归档，新 observer PID2616718，实际以 launch/observer.json 为准。开发、validation、held-out 任一新基建故障均按既有操作性 SIGINT 一次停止本控制器；不新增恢复或清理框架。

0724 的 task11 validation 已完成：原 Fix 0/12、冻结 Evo 11/12，进度分分别为 0 和 0.92；按原共享 validation 选择函数选 Evo，再仅对该赢家执行 seeds25..48 held-out。24 份原始绑定／文件摘要、冻结程序包、seeds13..24 完整性与六份原 validation Supervisor 整树停止证明均复验通过，见 monitoring/task_11_validation_verified.json。补充验证脚本 verify_evaluation_phase.py 只读取既有正式 reader／Builder／选择函数与原回执，不派发、不改评分。此时 held-out 仍在运行，task12 第三外轮、task15 第二外轮继续；尚非三任务完成或最终清理验收。

0724 的 task11 随后完成 S20／任务退出：所选 Evo 在 held-out seeds25..48 为 23/24 成功，进度分 0.96；原 Fix 不额外执行 held-out。48 条 evaluation 记录、S20 与冻结状态／正式 summary／selection 的一致性、私有 pool_end 身份均核验通过；开发／validation／held-out 各六份、合计十八份原 Supervisor 整树停止证明齐全，阶段 service 集互异，原前阶段停止时间早于后阶段 trial 开始。证据为 monitoring/task_11_heldout_verified.json 与 task_11_completed_task_verified.json。task15 第二外轮完整 72 条 wave 原证据复验通过，官方开发赢家 3/12；task12 第三外轮继续。全局分支合并、其余任务最终评测与 campaign MPS 退出尚未完成，不将单任务结果当成整个 goal 完成。

task11 开发阶段工具关系由现有 summaries.tool_usage 对 W₀ 及两份已验证 wave 投影，见 monitoring/task_11_development_tool_usage.json。冻结赢家的十二条开发执行允许八个生成工具，但实际生成工具调用为零，391 次实际调用均为原公开 API，未触发对应生成工具效果检查；不得把 registry 可用项当成实际调用或将该程序成绩归因为生成工具收益。此统计范围是开发阶段，不冒充 held-out 效果分类或消融结论；未为提高工具使用率改写已冻结程序／提示词／评分。

task11 二十二份实际模型阶段原 response 与 native_thread 登记、独立预算路径、正常释放／清理及 Codex 0.170.0 均复核一致，二十二个 thread 互异；没有新增 business／恢复调用，未强制断线，不能替代恢复故障验收。另逐一核对二十四份 held-out executed_code.py 与冻结代码摘要相同，seed33 是 sandbox_rc=0、execution_success=true 的正常任务失败。分别见 monitoring/task_11_complete_model_sessions_verified.json、task_11_heldout_executed_code_verified.json。当前 466 个运行源码仍与启动 manifest 一致，source_integrity_after_task11_20261202_1048.json 留存本次检查；其余任务和全局退出仍未完成。

第三外轮 task12 五方向各交原排名 Top1，十个 A12/A3 原生 thread 互异，固定材料身份已核对并记录于 monitoring/task_12_outer03_direction_handoffs_verified.json；A4 仍在运行，不将工具交付当成完整程序／wave 已完成。perception A3 期间三条 Bash 错误分别指向 Agent 临时 stdin 脚本除零、越界及缺少 scratch 脚本，同阶段已有可选自测 148 项检查正常结束、0 执行错误；原诊断见 task12_outer03_perception_tool_errors_checked.json，不构成评分／READY 质量通过或新增回归测试。没有为此追加模型修复轮次或修改运行代码。task15 第三外轮按原局部证据给 perception 0 轮，其余四方向各 1 轮，继续独立推进。

task12 第三外轮随后接受五个有效去重完整程序，正式 Builder.verify 对代码、helpers／公开依赖及原排名 Top1 映射复验通过，见 monitoring/task_12_outer03_programs_verified.json；六个原 development worker 已开始执行本轮，尚未形成完整 wave，不提前报告本轮赢家或可信成绩。task15 最后一个 A3 仍在执行，当前主控制器和原作业句柄存活、没有新基建 UNKNOWN；全局 goal 保持未完成。

task15 第三外轮随后完成四个原排名 Top1 交付、perception 原 0 轮交空，八个 A12/A3 thread 独立、固定材料身份与原交付映射复验通过，见 monitoring/task_15_outer03_direction_handoffs_verified.json；独立 A4 已启动。另只读检查三任务前两外轮合计 384 个不同 execution 中的异常调用，164 份原摘要验证的 monitor 共 351 条 raised 文本未命中所查的连接／传输／隔离／MPS 故障标记；常见为 IK 无解、关节限位、分割点不足及已终止 episode 的动作禁用。完整原文和检查范围保留于 completed_development_error_text_audit_20261202_1124.json；这只是诊断筛查，不改写 S/F、不派发测试，不将标记未命中当成排除所有潜在故障的证明。当前第三外轮和全局收尾仍待完成。

task15 第三外轮 A4 随后接受五个有效去重完整程序，代码、helpers／公开依赖与四个原 Top1 交付关系经正式 Builder.verify 复验通过，证据为 monitoring/task_15_outer03_programs_verified.json；原六个 development worker 已开始本轮真实执行。task12 同时继续第三外轮，两任务尚未形成完整 wave；没有调整 worker、预算、采样或评测规则，也不将部分执行当成外轮完成。

0724 当前已完成模型阶段的用量检查按 §1.4 复用 scripts/reporting/codex_cost.py：86 个逻辑阶段／86 个已报用量 business job，6,945 份不同原生响应，命中输入 358,913,256、未命中输入 19,073,989、输出 6,802,984 token（其中 reasoning 3,970,018），输入加输出总数 384,790,229；无冲突 ID、无重复累计、无未归属阶段或缺用量标记。原报告为 monitoring/token_checkpoint_after_outer03_models_20261202_1133.json，范围仅本次目录内 task11 两外轮、task12/task15 三外轮至 A4 的已完成模型阶段，不含旧中断运行／历史 Fix 的模型费用，不代表第三外轮物理评测或整个实验完成。未提供账户适用费率，6,945 响应均保持未定价、金额为 null，不将 CLI 的零金额当免费或据此声称 token／耗时收益。

当前 483 条已完成物理记录的只读快照逐一复用 bound_dispatch／load_trial_finish，并以原 trace 摘要验证 monitor 字节：483 个 execution ID、483 个 policy_tmp 均不同，request／monitor／native-response 的当次身份与收尾内容一致，执行 workspace 位于当次 policy_tmp 内，均有可信 S/F 与已确认的当次策略停止和封存。详见 monitoring/completed_trial_ownership_checkpoint_20261202_1138.json。此项排除当时仍活动的 trial，不重新复验所有 trace 资产、不证明尚在运行的 task12/task15 service 已退役，不替代最终完整 wave 与全局退出验收。

第三外轮物理身份计划复用现有 bundle_execution_manifest／execution_key 核对：task12/task15 各五个新程序、60 个不同程序-seed 执行键，分别与原 120／132 个已完成物理键无交集；incumbent 视图另行复用，不重跑其十二 seed。见 monitoring/outer03_physical_identity_plan_verified.json。补充复核脚本 verify_wave.py 现要求波次程序集合恰等于原 deployment_manifest 加上一轮官方 incumbent，防止漏掉整个程序但其余 seed 齐全时误称完整波次；旧复核脚本原字节归档于 monitoring/revisions/wave_checker_cohort_20261202_1155/。隔离副本中删除某程序全部十二行，实际新脚本明确拒绝，missing_program_regression.json 留存结果；仅为补充验证器 CPU 故障注入，零模型／GPU／native 派发，不更改生产调度、评分或此前验收记录。

task12 第三外轮正式 wave 随后生成：60 条新执行与原 incumbent 十二条复用视图组成完整 72 行、六程序矩阵，全部原始绑定／文件摘要／trial_finish 与上述精确程序集合复验通过，官方开发赢家为 6/12（第二外轮为 5/12）。见 monitoring/task_12_outer03_wave_verified.json，其 checker_sha256 记录实际复核脚本版本。此时原 A5 进行中，未达到全开发 seed 成功，不将开发成绩当成 validation／held-out；task15 第三外轮仍在真实执行，全局 goal 和最终清理尚未完成。

task12 随后完成原 A5／S15，第四外轮按原局部证据给 manipulation 0 轮（十二 seed 局部 pass、known_coverage=1），其余四方向各 1 轮；这不是整任务十二 seed 全成功，仍以第三外轮 6/12 的程序继续开发。task15 第三外轮随后完成并通过同一完整复核：72 行、六程序及全部原始绑定／文件／trial_finish 齐全，官方赢家仍为原第二外轮 incumbent、3/12，新程序未超过其成绩，原 A5 正在执行。见 monitoring/task_15_outer03_wave_verified.json。两任务第三外轮共 120 条新物理执行均为可信 S/F，没有新增基建 UNKNOWN；当前 466 个运行源码仍与原 manifest 一致，source_integrity_after_outer03_20261202_1211.json 留存本次核对。未据此结束 goal；剩余开发按原停止条件推进，最终评测、批次分支合并和全局 MPS 退出仍待实际完成。

task15 随后完成原第三外轮 A5／S15，第四外轮按原局部证据给 manipulation／motion 各 0 轮、navigation／perception／recovery 各 1 轮；两任务现均继续第四外轮，没有将方向局部通过视为整任务全成功，也未改为固定跑满五外轮。task11 已冻结完成的 held-out 23/24 及原收据保持不变；最终三任务报告、分支合并和 MPS 退出仍未齐备。

第四外轮两任务的 A4 随后各接受五个有效去重完整程序，代码／helpers／公开依赖和原 Top1 映射经唯一 Builder.verify 复验通过；task12 当前新 Top1 四个、task15 三个，零轮方向交空。分别见 monitoring/task_12_outer04_programs_verified.json、task_15_outer04_programs_verified.json，两任务原六个 development worker 均已开始本轮。现有执行身份函数另核对各 60 个不同物理键，与前 180／192 个物理键交集均为零，见 outer04_physical_identity_plan.json；该诊断只报告缓存交集，不增加强制重跑或 cache-bypass 规则，完整 wave 尚未完成。

截至第四外轮 A4 的 104 个实际逻辑阶段，原 request／native_thread 登记对应 104 个不同 thread、104 个独立原预算路径，每阶段只有一个 business 调用，选定 model/profile/endpoint/version/context/reasoning/budget 均与原 resolved 配置一致。103 份已结束原响应的 ended／control_finalized／cleanup_confirmed／lease_lost=false 及 Codex 0.170.0 已核对，另一个当时活动的 A4 由其随后原响应补齐，总计 104 份正常结束；没有覆盖原检查或新增恢复调用。证据为 monitoring/model_session_budget_checkpoint_outer04_20261202_1244.json 与 model_session_budget_checkpoint_outer04_completion.json。此项核验正常真实路径，未强制制造模型断线，不将其当作真实恢复故障验收；当前仍需完成剩余开发、validation／held-out、分支合并和全局退出。

同一统计入口随后更新第四外轮 A4 结束后的用量快照：104 阶段均有归属和已报用量，8,470 份不同已知原生响应；命中输入 435,261,282、未命中输入 23,458,410、输出 8,161,718 token（其中 reasoning 4,702,063），输入加输出总数 466,881,410，无冲突／重复累计或缺用量标记。见 monitoring/token_checkpoint_after_outer04_models_20261202_1304.json。范围仍仅本次 0724 目录已完成模型阶段，不含旧中断运行／历史 Fix，实验尚未结束；没有账户适用费率或提供方账单，全部响应保持未定价，金额为 null，不声称实付费用或收益比例。

第四外轮两份完整 wave 随后均通过同一正式 reader 复验：各五个新程序加原 incumbent，72 行、六程序、十二 seed 的精确集合、全部原始文件摘要与 trial_finish 均齐全；新增物理执行各 60 条均为可信 S/F，无新增基建 UNKNOWN。task12 官方开发赢家仍为第三外轮 incumbent、6/12，新程序未超过它，原 A5／S15 后进入第五外轮，五方向按原证据各分配 1 轮。task15 官方开发赢家为新程序 b25a6d9f37e73140221ce1091ac42e72b147b36c0cd2b2f803a2cebc4cd54929、7/12（第三外轮为 3/12），此时原 A5 进行中。证据为 monitoring/task_12_outer04_wave_verified.json、task_15_outer04_wave_verified.json；source_integrity_after_outer04_20261202_1336.json 确认 466 个运行源码仍与原 manifest 一致。上述为开发阶段记录，不提前当作 validation／held-out 或三任务完成；不增加第六外轮，仍待剩余开发、最终评测、分支合并及全局清理。

task15 随后完成原第四外轮 A5／S15，进入最后第五外轮，按原证据给 perception 0 轮、其余四方向各 1 轮；task12 第五外轮五方向各 1 轮已独立推进 A12→A3。当前两任务开发最佳分别为 6/12、7/12，均未达到全开发 seed 成功，仍按 max_outer_rounds=5 和 0/1 内轮推进，不添加第六外轮或验收后模型修复。task11 完成的 held-out 23/24 与原收据继续冻结，最终三任务评测、工具池批次合并及全局退出未完成。


0724 的 task12 第五外轮 A4 已接受五个有效去重完整程序及五方向原排名 Top1，代码、helpers 与公开依赖由原 Builder.verify 复验通过，见 monitoring/task_12_outer05_programs_verified.json；原六个 development worker 已开始本轮真实执行，尚未生成完整 wave，不提前报告本轮赢家。task15 第五外轮最后的 motion A12 在原会话／原 3000 秒预算内完成，已进入独立 A3，其余非零预算方向已交原 Top1。没有新增模型修复轮次、预算或第六外轮。task11 第二外轮 12/12 后按既有 S15 全成功提前停止规则冻结，五外轮是上限；其 validation 与 held-out 次序及既有 23/24 成绩保持不变，仍待其余任务、批次合并和全局退出。


0724 的 task12 第五外轮随后完成：60 条新物理执行为 15 S／45 F，无新增基建 UNKNOWN；原 incumbent 十二条复用视图合成完整 72 行、六程序矩阵。原部署程序集合加 incumbent、十二开发 seed、全部原始绑定／文件摘要／trial_finish 复验通过，官方赢家仍为第三外轮 faa6cb641e9bfac55a5c91efe6083ac61818c5cd48c4e90025deaa393bca1932、6/12，五外轮开发最佳依次为 2/12、5/12、6/12、6/12、6/12。证据为 monitoring/task_12_outer05_wave_verified.json；此时原 A5 进行中，尚未据此宣告冻结评测或任务完成。另对当时十三条新增 F 的原 trace 作诊断复验，均 sandbox_rc=0、execution_success=true，1,450 次实际调用均正常返回，见 task12_outer05_failure_calls_checkpoint_20261202_1430.json；这是有限范围诊断，不替代全部后续失败检查。

task15 第五外轮最后的 motion A3 模型调用在原 3000 秒预算内正常完成，实际已记用时约 2725.74 秒，原正常响应、cleanup 和 Supervisor 整树停止证明已核对；候选由宿主原规则验收后提交原排名 Top1，A4 随后独立开始。四个非零预算方向各交一个 Top1、perception 零轮交空；八个 A12/A3 thread、准备版本／epoch 及 A12 正式草稿字节摘要一致，见 monitoring/task_15_outer05_direction_handoffs_verified.json。只读补充核验器 verify_model_sessions.py 复用原 ProcessJobs／confirm_original_stop，已核对 task11 全部二十二个阶段的配置、独立会话／预算、原清理回执和原 Supervisor 绑定／停止证明，见 task_11_model_sessions_and_supervisor_verified.json；不新增执行器／模型或 GPU 派发，不将正常路径当作强制恢复测试。466 个运行源码仍与原 resolved manifest 一致，source_integrity_outer05_20261202_1435.json 留存本次检查；全局最终评测、分支合并和 MPS 退出仍未完成。


0724 的 task12 原 A5／S15 随后完成，以 MAX_OUTER_ROUNDS 冻结并进入 validation seeds13..24，未增加第六外轮。Fix 为 1b3e5e95bacaf378d7c894dd4493050b6fed7a3ebbc3f54f704939a8f620d90b，Evo 仍为上述第三外轮程序，冻结私有池 1881b8bbb0a2f650791746bad084e2f47953e59e86147f2b0709904550c44e7e；两程序包分别 3／30 个文件通过 Builder.verify，六份原 development Supervisor 的 job/request 摘要与整树停止证明一致。见 monitoring/task_12_development_retirement_verified.json；此时 validation 刚启动，未发布其成绩或 held-out。task12 全部五十八个实际模型阶段的独立会话、原预算、配置、清理回执和原 Supervisor 整树停止证明复验通过，均正常 completed，无新增 business／恢复调用；见 task_12_model_sessions_and_supervisor_verified.json。这仍不替代强制连接恢复测试。

task12 冻结 Evo 的开发工具使用投影复用 summaries.tool_usage，对全部开发 wave 中该程序的视图按原 execution/program 去重：十二条实际开发执行可用十二个生成工具，实际生成工具调用为零，1,273 次调用均为原公开 API，无未分类版本、无对应效果检查。见 monitoring/task_12_development_tool_usage.json。此统计仅为开发范围，不冒充 validation／held-out 调用或消融结论，也不能将程序成绩归因为生成工具效果；没有为提高调用率修改冻结程序或评分。当前 task15 第五外轮 A4、task12 最终评测及全局收尾仍在进行。


0724 的 task15 第五外轮 A4 随后正式接受五个有效且去重的完整程序，原 Builder.verify 对源码、helpers、公开依赖以及四个原 Top1 的交付映射复验通过，见 monitoring/task_15_outer05_programs_verified.json；原六个 development worker 已开始本轮真实执行。此时尚未形成完整 wave，不提前报告第五轮赢家或最终成绩。task12 继续已冻结的 validation，task11 已完成的原记录保持不变；最终剩余评测、批次合并与全局退出仍未完成。


0724 的 task12 validation 随后完整完成：Fix 1/12、冻结 Evo 4/12，原进度分 0.08／0.33，共享 validation_mean_progress_then_task_success_rate 规则选择 Evo faa6cb641e9bfac55a5c91efe6083ac61818c5cd48c4e90025deaa393bca1932。两程序 seeds13..24 的完整 24 条原始绑定／文件／trial_finish、冻结程序包、正式 selection 及六份原 validation Supervisor 的 job/request 摘要和整树停止证明均复验通过，见 monitoring/task_12_validation_verified.json。随后仅对所选 Evo 启动 held-out seeds25..48，不额外执行未选 Fix、不追加模型或修改冻结程序。此时 held-out 尚未完成，task15 第五外轮真实开发仍在执行；不能将 validation 或单任务阶段完成当作三任务实验及全局退出完成。


0724 的 task12 随后完成 held-out／S20／任务退出：所选 Evo 在 seeds25..48 为 6/24 成功，进度分 0.25，24 条 execution_success 均为 true。全部 24 条 held-out 原始绑定／文件／trial_finish、冻结程序包与六份原 held-out Supervisor 退役证明复验通过，见 monitoring/task_12_heldout_verified.json。S20 与原 freeze／validation／held-out／selection／pool_end 一致；348 条物理记录、348 个独立 policy_tmp、十八份原三阶段 service 整树停止证明齐全，service 集互异，原前阶段停止时间早于后阶段真实 trial 开始。见 task_12_completed_task_package_and_exit_verified.json。

补充核验器 verify_completed_task.py 只复用既有 Builder.verify(contents=True)、reference_bindings、load_trial_finish、ProcessJobs／confirm_original_stop 和正式 validation 选择函数：bundle.code 是路径，入口字节通过原 Builder 验真取得；入口 wrapper 相同本身不足以识别 policy。因此逐条还核对原 request 的完整冻结 bundle、execution manifest／key、实际 submitted code/context、当次 policy_tmp／working directory、准确 import directory 及唯一公开只读绑定。task12 全部二十五个冻结包和 task11 全部十一个冻结包均验证，Task11 对应 180 条记录、180 个策略目录、十八份原 service 退役证明、二十四份 held-out 入口亦通过，见 task_11_completed_task_package_and_exit_verified.json；旧核验报告保留。首次补充 probe 误对路径字符串取摘要而中止，未写通过收据、未影响正式运行，纠正记录在 checker_probe_correction_20261202_1545.json。此项是原证据 CPU 只读核验，不是新增模型／GPU 测试或 OS 逐调用审计。此时 task15 第五外轮仍在真实开发，全局分支合并与 MPS 退出尚未完成。


0724 的 task15 第五外轮随后完整完成：60 条新物理执行为 23 S／37 F，无新增基建 UNKNOWN；原 incumbent 十二条复用视图合成 72 行、六程序矩阵。原部署程序集合加 incumbent、十二开发 seed、全部原始绑定／文件摘要／trial_finish 复验通过，见 monitoring/task_15_outer05_wave_verified.json。官方赢家仍为第四外轮 b25a6d9f37e73140221ce1091ac42e72b147b36c0cd2b2f803a2cebc4cd54929、7/12，五外轮开发最佳依次为 2/12、3/12、3/12、7/12、7/12；此时原 A5 正在执行，未提前宣告冻结评测或任务完成。运行源码 466 项仍与原 resolved manifest 一致，见 source_integrity_after_task12_20261202_1555.json；当前仍需 task15 最终评测、私有分支批末合并与全局 MPS／控制器退出。


0724 的 task15 原 A5／S15 随后完成，以 MAX_OUTER_ROUNDS 冻结并启动 validation seeds13..24。Fix 为 5391392a20a6ea8ce0c65dcfc6c8677010b7c1a1c57e367f040ee4a63d3b2199，Evo 为上述第四外轮程序，冻结私有池为 0424b78ff2199f15be2b77ce5715d5d4e6b6807a8121dc688e279ab28a3bdb19；两冻结程序包分别 3／27 个文件通过 Builder.verify，六份原 development Supervisor 的 job/request 摘要及整树停止证明齐全，见 monitoring/task_15_development_retirement_verified.json。此时 validation 刚开始，尚未报告其成绩或 held-out。task15 冻结 Evo 的十二条开发执行可用九个生成工具，但实际生成工具调用为零，708 次调用均为原公开 API，无未分类版本或对应效果检查；现有 summaries.tool_usage 按原 execution/program 去重，见 task_15_development_tool_usage.json。三份冻结 Evo 在各自开发执行中均未实际调用生成工具，不能据其成绩证明生成工具的效果；此统计不冒充最终评测调用或消融。

全部 128 个实际逻辑模型阶段现已正常结束（task11／12／15 分别 22／58／48），原 request、独立会话／预算路径、所选完整模型配置、cleanup 和原 Supervisor job/request／整树停止证明逐一复验通过；128 个原生 thread 互异，每阶段只有原一次 business 调用，未新增模型修复或恢复 job。见 monitoring/model_sessions_and_supervisor_final_verified.json；这是正常真实路径核验，不替代强制连接恢复测试。

按 §1.4 复用 scripts/reporting/codex_cost.py，全部 128 阶段均已报用量，10,700 份不同原生响应：命中输入 547,233,628、未命中输入 29,638,330、输入共 576,871,958，输出 10,168,887（reasoning 5,846,779 为输出子集），输入加输出总数 587,040,845 token；无冲突／重复累计、未归属或已知缺用量标记。见 monitoring/token_final_model_stages_20261202_161703.json。此为本次 0724 正式目录模型阶段的最终已知用量，物理评测仍在进行，不包括较早中断目录和共用历史 Fix 生成，也不作为整个 goal 的累计开支。未提供账户适用费率／提供方账单，全部 10,700 响应未定价、金额为 null，不将其当免费或声称 token／耗时收益。全局 goal 仍待 task15 最终评测、批末合并及资源退出。


0724 的 task15 validation 随后完整完成：Fix 1/12、冻结 Evo 7/12，原进度分 0.08／0.58，按共享 validation_mean_progress_then_task_success_rate 规则选择第四外轮 Evo b25a6d9f37e73140221ce1091ac42e72b147b36c0cd2b2f803a2cebc4cd54929。两程序 seeds13..24 的完整 24 条原始绑定／文件／trial_finish、冻结程序包、正式 selection 及六份原 validation Supervisor job/request／整树停止证明均复验通过，见 monitoring/task_15_validation_verified.json。随后仅对所选 Evo 启动 held-out seeds25..48，不额外执行未选 Fix，不调用模型修复或调整评分。此时 held-out 尚未完成；三任务全部最终结果、批末合并与全局退出仍待实际核验。


<a id="ours-20261202-final"></a>
### 10.1 本轮最终验收（2026-12-02，完成）

正式目录为 `/data-training/lyt/outputs/ours_three_tasks_codex_6gpu_3workers_20261202_0724/`。主运行于本地时间 2026-12-02 16:47:45 正常完成，`run/run.json` 为 `status=complete, returncode=0`，本次 CLI 墙钟约 32,907.99 秒；较早修复／中断尝试及启动前缓存准备另有原记录，不混作该 CLI 时长或本目录成绩。

| 任务 | 本次 W₀（／12） | 实际外轮 | 冻结开发赢家（／12） | validation：Fix／Evo（各／12） | held-out：所选 Evo（／24） |
|---|---:|---:|---:|---:|---:|
| task15 抓取杯子 | 0 | 5 | 7 | 1／7 | 15 |
| task12 开门 | 2 | 5 | 6 | 1／4 | 6 |
| task11 开抽屉 | 0 | 2 | 12 | 0／11 | 23 |

开发 seeds1..12、validation seeds13..24、held-out seeds25..48；三个任务均按原 validation 选择函数选 Evo，再仅运行所选程序的 held-out。task11 在第二外轮达到开发 12/12，完成原 A5 后按既有 DEVELOPMENT_ALL_SUCCESS 提前冻结；其余两项按五外轮上限冻结。正式 held-out 合计 **44/72**，微平均成功率约 **61.11%**，原进度分汇总 **0.61**；72 条 held-out execution_success 均为 true，任务失败保持原成绩，不手改冻结程序或重跑挑选 seed。

六卡各三 worker 的原分配、五方向并行、0/1 内轮、A3 五候选／原排名 Top1、A4 最多五程序、独立阶段会话、Codex 0.170.0／DeepSeek、131072 上下文及原预算／期限均保持启动配置。全部 128 个 Agent 阶段（task11／12／15 为 22／58／48）正常结束，128 个独立原生 thread、128 份原阶段预算及原 Supervisor 停止证明齐全，无新增 business／恢复调用；正式运行期间没有热改运行源码，466 项源码摘要与启动 manifest 一致。此前用户已有源码改动仍保留，启动版本为 HEAD `9eb6fa37189c8319b23eccfc02ea30cc9b2624fd` 加原工作区差异。

退出后复用生产 `bound_dispatch / load_trace / load_trial_finish` 重新检查全部 **888 条物理记录**（744 条开发、72 条 validation、72 条 held-out）和 **2,658,209 个文件引用**；后者包含重复引用，不是独立文件数量。888 个 execution ID／policy_tmp 均独立，原始绑定、全部 trace 文件、固定 cohort 与当次策略停止／封存通过。三个任务各十八份、合计 **54 份原 native Supervisor 整树停止证明**齐全，开发→validation→held-out service 集互异，原先阶段停止早于后阶段真实 trial 开始。完整冻结包、实际 submitted entry/context、import directory 与公开只读绑定另由既有 Builder／reference_bindings 复验，避免仅凭共用入口 wrapper 的摘要识别不同 policy。

批末只在三任务完成后发布。复用原 `merge_snapshots`、`TaskServices.stats` 与 `aggregate_documents` 复算完全一致，零冲突，最终池为 `c24fab21712af3dd36165f5dfe3240bc77065a34eb8f375965a7d164aa46e576`，50 项工具中 30 项固定公开 API、20 项生成工具。控制器与只读观察器原身份均已退出；六份原 MPS cleanup 均 stopped=true，经现有按 pipe/log/cgroup 限定的 CPU 检查未见本次存活进程，原所有权释放，无本次 quarantine。未启动、接管或清理其他实验／外部服务。

最终只读证据入口均在正式目录 `monitoring/`：

- `final_completion_audit.json`：配置／方法、888 个唯一执行和目录、54 个原 service、128 个模型阶段、源文件及证据索引。
- `task_*_all_physical_traces_final_verified.json` 与同名前缀 `.log`：退出后的全部物理文件复验，三个 CPU 核验进程均零退出；不是重评分或额外仿真。
- `task_*_completed_task_package_and_exit_verified.json`、`task_*_validation_verified.json`、`task_*_heldout_verified.json`：三个任务原包、阶段与最终评测。
- `model_sessions_and_supervisor_final_verified.json`、`campaign_merge_and_summary_final_verified.json`、`campaign_resource_exit_final_verified.json`：模型身份／预算／停止、官方合并／统计复算、原资源退出。
- `token_final_model_stages_20261202_161703.json`：按 §1.4 的 10,700 个唯一原生响应，输入 576,871,958（命中 547,233,628／未命中 29,638,330）、输出 10,168,887（reasoning 5,846,779 为输出子集），总计 **587,040,845 tokens**；无重复、冲突、已知用量缺口或未归属。仅为本正式目录，不含旧中断尝试与历史共用 Fix；没有账户费率／账单，10,700 响应均未定价、金额 null，不称免费或整个 goal 的累计开支。

边界：本次完整真实实验验证了正常 Codex／GPU 路径；没有主动制造真实 Codex API 断线，不将正常结束和既有 CPU 故障注入冒充真实恢复验收。此前独立 GPU A→B→A／主动取消证据仍见 0718 目录及本节原记录；不声称轨迹／结果逐位确定。三份冻结 Evo 在各自十二条开发执行中生成工具调用均为零（原公开 API 调用分别 708／1,273／391），不将注册数量当实际使用，也不能将成绩归因于生成工具的实际执行。没有冻结工作包的受控前后对照，不宣称 token／耗时下降比例。

补充核验过程中两次操作性 probe 错误已纠正：一次误对 bundle.code 路径字符串而非已验源码字节取摘要，另一次退出检查片段重复关键字导致解析失败；均在写入通过报告前中止，未派发模型／仿真或修改正式记录。修正后的原读取器核验、资源退出检查和最终汇总均通过。这些不计作实验基建故障或新的单元回归项。最终文档／实际工作区 diff 与 `git diff --check` 结果另见 `final_delivery_verified.json`；§8 原 TXT 摘要、205 项结果及其历史验证边界保持原文。

本次逐阶段耗时／token、逐轮关键链路、resident／采证与异常统计另存为[三任务结果快照](main_results/ours_single_skill3_independent_stage_inner1_20261202_results.md)，仅为用户指定的 `main_results` 结果记录，不替代本规范。CSV／JSON及只读提取、渲染和校验脚本位于本实验 `monitoring/final_experiment_report_20261202_181056/`；采用A12及resident的实际计时边界，不照搬旧版A1/A2或逐seed重启的口径，不重跑模型／仿真或修改原评分。

## 11. v5 实施与验收记录（2026-12-03）

本次按用户提供 vNext §11 的依赖顺序修改，以实际 HEAD=06eabc0 为基线；原有 resident/MPS、停止证明、可信缓存、原生 CLI/DeepSeek、参考与开发/最终评测隔离修复继续保留。输入时本文件在工作树为删除状态；从 Git 保留历史全文后更新当前方法，旧全文及 checksum 另存数据盘，用户原有 followup 文本删除和 vNext 输入不作回滚。

| 修改任务 | 具体代码与消费端 | 删除或替代的路径 |
|---|---|---|
| FLOW-01 | config.py/defaults.json；两份 Ours benchmark YAML；delivery.py 统一数量常量与校验 | 旧 protocol_id、direction_round_allocation 配置解析 |
| FLOW-02 | controller._search_problems/run_task/delivery_summaries；search.Analysis/ProblemSearch | _search_directions、Direction 内启动 A12、allocate、direction_budget、五份零预算 handoff |
| FLOW-03 | preparation.problem_capability/prepare/load_prepared；Analysis.accept；stage_tools；agent/view | 无参数 prepare_cases；单方向共享准备/状态目录；正常 defer/零问题 |
| INNER-01 | ProblemSearch.propose/new_tool/score_all/ranked/run/final/stage_call；self_test | 每轮最多五候选；默认挂全部历史候选；同 Q 共用 offline scratch |
| PACKET-01 | controller._route_packet 与六包入口；services.packet 解除 Q 工具权限过滤；summaries/view | Q 限制合法正式工具访问；工作包文件同名覆盖 |
| PROG-01 | delivery.program_plan；services.program_tools/programs/_build_programs；Builder.build | 每程序默认注册全部本轮候选；旧 alias 静默换版；无计划目录遍历截断 |
| PROG-02 | run_task 首轮 Fix incumbent；trial_report；services.trial_report | 首轮强制从新程序选赢家；计划/registry 被误读作实际调用 |
| POOL-01 | Pool.transaction 的 add/replace.new 唯一门槛；宿主 eligibility；A5 输入 | 仅离线 Top1 即可入池；联合/unknown 充独立正证据 |
| PROMPT-01 | common/target_critic/inner_propose/program_compose/pool_maintain；self_test/view | 全角色通用 A12 命令；A12/A3/A4/A5 越界任务提示 |
| DOC/TEST-01 | 本规范当前章节、历史全文归档；旧测试迁移、新 test_problem_evolution.py | 旧 0/1、五方向阶段、五候选、首轮排除 Fix 的方法断言 |

实现限制：程序对照由 A4 声明共同控制关系，宿主不增加 AST 改写器或算法等价证明器，报告保守标为 program_comparison。任务对照准入要求完整同 cohort 的单候选变体成功 seed 净增，并且新增成功至少有实际候选调用；独立 primary pass 仍是另一合法准入来源。组合变化保留联合信息，不能拆为成员独立收益。没有扩大原 checker、重新设计经验权重或建立奖励模型。

数据不变性证据在 `/data-training/lyt/outputs/ours_v5_implementation_20261203/invariants.json`：context_index、scoring_core、effects、monitor、execution、native、resident_slots 与基线字节相同；records.history/statistics/winner 的 AST 与基线完全一致。preparation 仅增加问题入口、元信息冻结与独立发布路径，原 operation 预筛、需求采样、每 seed 四个有效 case、逐条 prepare 与 reference binder 继续复用。

本地测试使用 `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -m unittest discover -s scripts/ours/tests`，TMPDIR/OURS_TEST_OUTPUT/PYTHONDONTWRITEBYTECODE 显式设置到本次数据盘目录。系统默认 Python 缺 pytest，改用项目已有 unittest 和 Isaac Python，不安装新依赖。基线 240 项通过；最终 243 项全部通过（101.296 秒），Python 3.11 对改动源码的编译检查和 git diff --check 通过。迁移中失败日志完整保留，最终原始结果见同目录 `regression_final.log` 与 `validation_report.json`。

新 CPU 回归使用真实隔离准备/评分 worker、封存 Builder、StageTools 和原阶段收据；模型 provider 与物理 transport 为受控 fixture。覆盖 1/2/3 问题、同 Q 冻结隔离、一次 A12、首/二轮 READY、三问题九 A3、精英不重评分、跨 Q 访问、问题路径越权拒绝、program_plan 数量/省略、跨轮别名和未转正依赖、真实证据准入及一完整外轮的宿主衔接。原进程清理、恢复、身份、采样、参考、validation/held-out、批次合并测试继续运行。测试中的受控 MPS unavailable 输出属于故障注入，并非真实 GPU 验收。

**真实 GPU/模型小实验尚未运行，vNext §13.4.21 未验收。** 没有实际阶段模型 token 账单、真实候选调用覆盖或 B/工具版物理成功率结果，不能据 CPU fixture 声称省 token、改善任务成功率或 v5 科研验收全部完成。已有历史 v4 GPU 成绩保持历史身份，不用于替代本次验收。

## 12. R2 实施、CPU 验收与性能对照（2026-12-03）

基线 HEAD=3178d28d1aa3fe4480c784c89bc65f7ab0138789，初始工作树仅新增用户 R2 文件，无后续代码需回滚。同名 vNext 文件已逐字更新为 R2 全文；R2 为实施规格，实际状态以本节为准。旧全文和 checksum 保存在 `/data-training/lyt/ours_specs_r2_20261203/`。

| 变更 | 文件/函数 | 实际结果 |
|---|---|---|
| 统一问题 | delivery.problem_manifest；preparation.problem_capability；Analysis.accept/capability；ProblemSearch.final | 只消费 id/Q/problem/use_plan，删除 kind/source_tool 分支、字段及父版本接口要求 |
| 自由 A4 | services._build_programs/programs；delivery/self_test/view；program_compose 提示 | 1–5 目录、6 目录明确报错；原 Builder/去重/冻结继承保留；删除强制 program_plan、B、relation 和省略表 |
| 自主 A5 | pool.transaction；controller.run_task；services；pool_maintain 提示 | 删除 trial_report.py、服务函数/工件、eligibility 参数和实际调用/primary pass/正比较质量门槛；只保留结构权限、原事务与既有统计 |
| 公共装配 | services.analysis_packet/packet；controller._search_problems | catalog/describe/stats 六次变一次；原 history 逐项选择；源头前缀、共享程序/依赖/对象；删除 _route_packet；本次短期 trace/monitor/program/snapshot 缓存 |
| 按需验真 | context_index.merge_contexts | 仅索引使用 load_trace(verify_files=False)；访问到的原始 monitor/index/context 仍验 SHA，正式 verify_trace 不变 |
| 精确准备 | preparation.draft/prepare | 非空实际 operation 校验；沿用原 operation 过滤、sampler、InputUnavailable、单调用隔离、缓存及冻结 |
| 精简 A3 | ProblemSearch.stage_call | 固定 inputs/context/references 与 reference assets 保留；不再逐 case 物化 snapshots/facts；方向包必要证据保留 |
| 四角色收敛 | agent.PROMPTS/Stages；views；self_test；角色提示；critic_template | 删除 A1/A2 和两份旧提示；显式 problem_id 的 load_prepared_case/run_critic_self_test；无 PROBLEM_ID 全局；技术规则集中现有模板 |
| 协议/科学边界 | defaults/config 与两份 benchmark YAML；stage_runtime_revision | 唯一 ours-tool-pool-v5-agent-maintenance，拒绝旧 ID；新增行为源码入指纹；不兼容迁移旧在途阶段 |
| 测试与测量 | test_a12_critic_self_test（迁移原 A2 全部有价值测试）；test_problem_evolution；test_r2_io；benchmark_r2_cpu.py | 绑定/缺参考/隔离/清理覆盖保留；自由程序、自主池、数据/I/O、旧角色拒绝补测；固定 CPU 样本前后实测 |

CPU 验收：隔离基线 **243 项，102.764 秒，全部通过**（baseline_isolated.log）；最终 **248 项，101.796 秒，全部通过**（regression_final_clean.log）。前一次在编辑期间运行的 baseline.log 不作为基线，通过独立 HEAD worktree 重跑排除了活动工作树变化影响；迁移过程所有失败日志保留。新增 test_r2_io 五项含未用附件不读取、访问数据/原 manifest 篡改拒绝、unknown operation 在执行前拒绝、六包单次公共计算及挂载可读性、旧角色不派发。Python 3.11 对全部改动源码编译和 git diff --check 通过。

T01/T02/T03/T13：test_problem_evolution 的 1/2/3 问题、同 Q、三候选、冠军缓存、首/二轮 READY、九 A3 上限、精简合同及冻结别名测试；T04/T05/T06/T07/T08：自由 1–5/6 目录、原 monitor 实际调用、允许未测试/未知候选、locked/事务原子性及冻结依赖测试；T09/T10/T11：test_r2_io、旧历史/采样回归及固定数据前后实测；T12：迁移后的 A12 critic/reference/隔离测试及 A3 batch；T14：原阶段预算/恢复、可信缓存、resident/MPS 退出和 validation/held-out 测试继续全部通过。测试中 MPS unavailable 是受控故障注入，不是实际 GPU 验收。

受保护边界：records、scoring_core、effects、monitor、execution、native、resident_slots、reference_bindings、Builder、sandbox/worker/call_core 与基线字节一致；ordered_entries 和 ModelCalls 的 AST 不变。待定方法和 §5–§11 历史全文保留。证据：invariants.json。

固定 CPU 样本性能（同一原始 fixture；index/六包装配各 5 次，表中壁钟为中位数）：

| 项目 | 基线 | R2 |
|---|---:|---:|
| context index | 33.229 ms | 2.952 ms |
| 原始输入文件读取次数 / 返回字节 | 16 / 33,563,124 B | 8 / 5,280 B |
| 六包装配 | 79.670 ms | 9.494 ms |
| 包内文件数 / 逻辑字节数 | 241 / 708,622 B | 111 / 296,248 B |
| catalog / describe / statistics 调用 | 6 / 6 / 6 | 1 / 1 / 1 |
| prepare 1 问题总时长 | 0.858 s | 0.849 s |
| prepare 2 问题总时长 | 1.682 s | 1.671 s |
| prepare 3 问题总时长 | 2.416 s | 2.240 s |

六组问题各自均为 11 次尝试、8 个有效 case、3 次 InputUnavailable（两 seed 各最多四个有效 case），源 context、真实 inputs、inputs_ref SHA 和实际 critic score 完全一致；源码 revision 改变导致 case_id 改变，未冒称 hash 相同。六包 history 的 execution_id/results 集合逐项一致。读取统计针对固定原始 trace/monitor/附件（实际返回 bytes），不含派生输出/库源码及 OS 内核 I/O。时长是本机受控 CPU fixture 的结果，不外推到真实模型或 GPU。最终 *_exact 为两侧均含六份 packet.json 入口的完整配对装配；初组 perf_before/perf_after 及其不含基线入口文件的测量也完整保留，不用初组低估数代替最终结果。

每个源输入完全相同时原 IsolatedCalls 缓存仍生效，六组共 66 次 context 尝试、18 次不同隔离 prepare 调用，没有新进程池。单调用父壁钟中位 259.55→259.12 ms，父等待/收尾 255.30→254.93 ms，worker trusted import/isolation 72.675→72.386 ms。原 timing 的父等待包含执行/收尾，不相加冒作总时间。prepare 未证明稳定改善：初组 1/2/3 问题为 0.804/1.651/2.339→0.789/1.620/2.459 秒，三问题略慢；表中复测三问题则略快，方向不稳定。本次收益来自索引/包装，未削减 case、关闭消费校验或增加并发/重试来造加速。

复现脚本：scripts/ours/benchmark_r2_cpu.py，对原 HEAD worktree 和当前源根使用同一 perf_fixture 分别运行。全部输出位于 `/data-training/lyt/outputs/ours_v5_r2_refactor_20261203/`：performance_comparison.json、perf_before_exact/metrics.json、perf_after_exact/metrics.json、validation_report.json、implementation.patch、invariants.json 及原始 worker/job/日志。脚本和完整读数保留，可独立复核。

**真实 GPU/模型外轮尚未运行，R2 §11.3 未验收。** 阶段真实模型响应数、输入/输出 token、候选真实物理调用覆盖和官方任务成绩均未测量，不能由 CPU fixture 推断降 token、提高成功率、Agent 工具库质量或端到端阶段耗时。CPU 安全/数据和局部 I/O 验收完成，不宣称 GPU/科研收益已验证。

## 13. 运行时生命周期、工作包及仓库清理（2026-12-03）

起点为 HEAD `b9d7acfcd773b1e98df1f79057b6a39ee9234049`，tracked 工作区干净，仅用户本次任务书未跟踪。按任务书 §8 的顺序盘点、实现和验收，未回滚既有修复。证据根目录为 `/data-training/lyt/outputs/ours_lifecycle_cleanup_20261203/`；基线 detached checkout、源码/测试清单、过程失败日志与最终日志均保留。本节是工程验收，不是新一轮方法或正式结果。

### 13.1 实现与不变性

- Builder 从冻结 policy/helpers 的 AST 提取静态工具调用声明（常量名称、简单拼接等），无法可靠解析、未注册或间接保存 .call 时明确拒绝。required_tool_sites 封入 registry，verify 重推导；完整 aliases/sites 权限和工具依赖仍保留。未引用生成工具时零 worker；有声明时在真实 policy 执行前复用同一 PolicyProcess/dispatch 加载依赖，单 trial 一个 worker，不执行 run/物理 API，不延迟到首次动作。预检状态未完成时，即使共享执行器捕获 setup 异常并返回，PrivilegedResident 仍拒绝可信任务结果与复用。
- A12 前只装配全局材料和五 Q 轻量统计；清单验收后在当前外轮为选中唯一 Q 各装配一次原方向包。同 Q 的 packet 深拷贝、material 外层字典独立；底层不可变文件共享。测试使用 manipulation/manipulation/navigation，实际仅两次 A3 包装配、三个独立问题阶段；对实际传入的 p01 材料修改不会影响 p02。
- assessment 复用 score_result 严格校验 score/ready/measurements，缺失与错型按 critic 错误处理；search/self_test 不再默认补 False/{}。A12 prompt 和模板同步目标指标、更好输出更高分、固定 READY、可解释测量、确定性、参考不足 unknown 以及少量好坏样例自测。无新 Agent、奖励数据库或脚本质量门槛。
- Case 来源仍是完整历史 context index，非代表工作包。operation 精确预筛、每 seed 四个有效 case、成功/失败/程序轮换、InputUnavailable、不可信逐条隔离、300 秒单调用上限、progress/缓存/首次成功冻结不变。summary 只增加诊断；elapsed 是当前成功调用，隔离计数/累计 wall 来自该问题 prepare root 已落盘的 timing 收据（含其既往草稿和恢复），不冒称全部发生在本次调用；冻结恢复返回原 summary。
- 新增 per-ProcessJobs waiter 句柄和 supervisor_reaped 诊断；原 subreaper terminal 仍是整树证明。deferred resident cleanup 在原 process 上保留线程/状态，记录 pending/完成/错误，communicate 出错后仍 wait，确认退出后才释放资源；release 出错保留目录。日志写失败不得阻断 closer，无新清理服务。单 slot 同步运行并恢复 SLOT，真实多 slot 仍保留原线程池和恢复顺序。
- Resident 记录 service_started/request_started/request_finished/stop_requested/executor_closed；宿主只在原整树证明后发布 service_stopped。它们为测量准备，不能把 facade 启动、executor.close 返回或 PID 消失冒充 Isaac 启动/整树停止；没有缩短服务周期。

`invariants.json` 确认 records、context_index（含 ordered_entries）、scoring_core、effects、Pool、参考 binder、sandbox/worker/call_core、方法配置、公开 policy 执行器、MPS、Codex 协议及模型配置与起点字节相同。Rebuffer 的全局＋五 Q 筛选、trace 配额和标签、实际 context 来源、原 seed/成功判定/预算/可信绑定均保留。仍为一次 A12、1–3 问题、每内轮三新候选/至多三轮/READY、每问题 Top1、A4 任务成功优先自由 1–5 程序、A5 阅读真实执行自主维护。bootstrap 尚未 ready 时原 PolicyProcess 停止证明可保持 false 并保留资源，必须经原 Supervisor 退役；测试明确保护这一边界，不补签成功。

### 13.2 逐 owner 生命周期审计

下表的“CPU”只表示对应本地路径/故障注入，不表示真实 Isaac/模型验收。完整创建行号和验证范围见 `lifecycle_audit.json`，创建点原盘点为 `process_creation_inventory.txt`。

| 进程/线程 | 创建位置 | owner | 生命周期范围 | 正常关闭位置 | 停止证明 | 保留/实际问题与修改 |
|---|---|---|---|---|---|---|
| Campaign/task batch | policies/ours/campaign.py:105 | benchmark run lock / OursCampaign | campaign; one disjoint GPU batch | develop cleanup_on_exit(native.close); executor context join | task terminal + native original stop receipts | 保留；unchanged |
| Per-problem A3 threads | policies/ours/tool_pool/controller.py:40 | _search_problems | accepted 1–3 independent problems | executor context join | map ends or raises only after executor shutdown | 保留；local packet_by_q metadata deep copy; original case/epoch/session separation |
| Native slot threads | policies/ours/tool_pool/execution.py:454 | ExecutionCache / current wave | actual workers; TaskServices assigns len(gpus) | with context waits in-flight slots before original recovery | returned results + original native proof | 保留；one-worker synchronous fast path; restore SLOT; real multi-worker path retained |
| Resident Isaac service | policies/ours/tool_pool/resident_slots.py:110 | task / phase / slot generation / bound job_id | intentional service reuse across serial seeds | native.close -> ResidentSlots.close -> original supervisor wait/cancel | confirm_original_stop(subreaper_owned_descendants_v2); retirement_clearance | 保留；lifecycle.jsonl, timestamped stop request, service_stopped receipt; no shorter lifetime |
| TrialExecutor resident pool | robolab/benchmark/aspire_execution.py:729 | OursTrialExecutor / task service | task service / GPU slots | TrialExecutor.close pool.shutdown -> resident.close | native process wait/MPS retirement; outer ProcessJobs subreaper | 保留；original lifetime unchanged |
| MPS daemon | robolab/benchmark/cuda_mps.py:294 | benchmark/evaluate/accept ExitStack; persistent GPU owner and flock | experiment GPU allocation | MpsPool.close all _owned; retain failed owner/quarantine | exact original GPU/pipe/log/process identity and confirmed retirement | 保留；unchanged; no service created in this acceptance |
| ProcessJobs supervisor and waiter | robolab/benchmark/process_job.py:203 | per ProcessJobs instance + durable job request | one job | supervise _stop_tree; instance named waiter process.wait | subreaper terminal remains authoritative; new supervisor_reaped is wait-only diagnostic | 保留；instance handle map; named thread; reap receipt; waiter starts before identity inspection can fail |
| Native job worker | robolab/benchmark/process_job.py:306 | original supervisor | one native/offline/model job | supervisor cleanup; original MPS-aware owner retirement | original bound subreaper_owned_descendants_v2 terminal | 保留；unchanged |
| Policy interpreter | robolab/benchmark/policy_execution.py:170 | trial_monitor registers at construction; PrivilegedResident finally | trial policy execution | Monitor.close_processes -> PolicyProcess.close/wait_stopped | namespace ready + launcher wait; stop_receipt; trial_finish binding | 保留；original lifecycle unchanged |
| Tool interpreter | policies/ours/tool_pool/monitor.py:135 | same trial Monitor; no second registration | one trial; zero if required declarations empty | same Monitor close path on normal/error/cancel | same original PolicyProcess proof; bootstrap unready stays unconfirmed | 保留；AST-derived required set; prepare/preload before actions; no first-call bootstrap |
| Policy slow reaper | robolab/benchmark/policy_execution.py:449 | original PolicyProcess instance | only pending native namespace teardown | settle process.wait -> release -> stopped Event | reaper_pending/resources_retained and original absolute finalization deadline | 保留；unchanged |
| Deferred resident cleanup | robolab/benchmark/aspire_execution.py:93 | original process closure and executor state | only after bounded original close cannot finish | same thread communicate -> wait -> release, including pipe error | pending/completed/error/resources_released; external receipt; not whole-tree proof | 保留；small per-process handle/state and receipt; no new manager |
| Offline isolated worker | policies/ours/tool_pool/sandbox.py:25 | IsolatedCalls / problem stage capability | one untrusted call; existing 300s cap and original stage budget | ProcessJobs waits original terminal | subreaper terminal; source/result identities | 保留；sampler/isolation/cache unchanged; summary timing only |
| Self-test parent/child | policies/ours/tool_pool/self_test.py:449 | one batch report / stage Bash | one self-test call | self_test finally wait; self_test_worker subreaper kill/wait descendants | call results + descendant cleanup/timing files; outer namespace owner | 保留；strict critic contract; existing cleanup retained |
| Workspace Bash/file reapers | robolab/benchmark/workspace_tools.py:459 | workspace _BACKGROUND_PROCESSES / _FILE_TOOL_REAPERS | current stage turn / pending namespace teardown | finish_workspace_jobs before publish; atexit joins file reapers | isolated launcher completion + wait; sandbox retained until exit | 保留；unchanged; Stages and StageTools publication gates retained |
| Model job / Codex CLI / stderr thread | robolab/benchmark/codex_cli_agent.py:670 | ModelCalls original ProcessJobs job; workspace session registry | one stage turn/job; logical native thread resumes by receipts | runtime finally closes selected session; supervisor proves descendants stopped | native RPC/turn/usage + lease cleanup + original writer/subreaper terminal | 保留；model protocol/versions/budgets unchanged |
| Model lease renewer | robolab/benchmark/codex_runtime.py:234 | current model_lease context | one lease | finally done.set + join(timeout=4), one original release | renewer_stopped=False/control_finalized=False blocks continuation | 保留；unchanged |
| Campaign HTTP model pool | scripts/benchmark.py:489 | benchmark ExitStack | campaign, intentionally alive while clients hold leases | shutdown -> join -> server_close after owned runtimes close | join; run lock/resource state | 保留；unchanged |
| Optional Harness native/driver readers | robolab/benchmark/harness_native_tools.py:71 | NativeTools instance; reader closure; driver _CHILDREN | workspace executor / model job | _stop / reader wait + sandbox cleanup; driver stop_child; outer supervisor | cleanup_history/pending_kernel_cleanup/child_cleanup + supervisor terminal | 保留；retained optional backend; no protocol modification |
| External perception services | robolab/services/supervisor.py:100 | managed: ServiceSupervisor lock+handle; remote: deployment operator | managed episode or intentional external deployment | managed stop TERM/KILL/wait; remote not task-owned | managed Popen.wait; external deployment record outside this task | 保留；no stop of pre-existing services |
| Manual/assets/CAP-X wrappers | scripts/manual/gpu_admission.py:53 | calling suite worker / MpsPool / returned Popen or explicit launch record | manual suite/acceptance; detached queue hands off to launcher record | suite finally group TERM/KILL/wait and executor contexts; detached queue has no local wait | suite wait/returncode/owner leases; handoff is not an Ours trial proof | 保留；retained; not imported into Ours launch |
| Teleop streaming threads | lift2_teleop/control/stream_server.py:161 | StreamServer handles; teleop host process | intentional HTTP/WS service until teleop process exits | daemon/process exit; no independent join API found | no per-thread stop receipt; outside benchmark trial ownership | 保留；retained; cannot infer leak from alive thread |

真实进程检查见 `process_snapshot_before.txt`、`process_snapshot_after.json` 和 `preexisting_service_owners.json`。观察到 Contact-GraspNet PID 58248、SAM3 PID 1573245、Molmo/vLLM PID 1573246/1573247 及 EngineCore 1573988，它们在本任务开始前已存在数周；属于外部部署服务，不是本次 trial 新建进程，未停止。GPU 查询仅是进程/显存瞬时观察，不是 Resident idle 成本实验。CPU 解释器和 supervisor 的实际停止与保留证据另汇总到 `cpu_stop_proofs.json`；不把 mock receipt 当作真机证据，也不因无主 PPID/进程仍活着就宣布泄漏。

### 13.3 CPU 性能对照

同一不可变 fixture，基线 checkout 与当前源码分别串行执行统一 `scripts/ours/benchmark_r2_cpu.py`；它是固定 CPU 性能基准，R2 名称不表示第二个运行入口。index/包装各五次取中位数，prepare 为每组真实隔离调用；原始数据在 `perf_before_release/metrics.json`、`perf_after_release/metrics.json`，核对在 `performance_comparison.json`。

| 项目 | 起点 | 本次 |
|---|---:|---:|
| context index | 3.019 ms | 3.229 ms |
| 全局＋本轮选中 Q 包装配 | 26.806 ms | 17.855 ms |
| 装配文件数 | 303 | 194 |
| 装配逻辑 bytes | 894824 | 607306 |
| prepare 1 问题 | 0.985 s | 0.927 s |
| prepare 2 问题 | 1.900 s | 1.939 s |
| prepare 3 问题 | 2.972 s | 2.710 s |
| 无工具声明：实际 tool worker | 1 | 0 |
| 无工具声明：bind（3 次中位） | 1678.545 ms | 0.019 ms |

六组 prepare 问题各为预筛后 12 个 context、11 次尝试、8 个有效 case、3 次 InputUnavailable、3 次不同隔离 prepare 调用（原缓存命中仍生效）。来源/seed/真实 inputs、排除、critic scores 和 seed-balanced score_q 逐项一致；preparation/helper 源码 revision 引起 case_id 变化，不宣称跨版本 hash 一致。新诊断在同版本独立输出间不改变 case 内容与身份。global/manipulation/navigation 的原 history 选择完全一致，五 Q 原筛选均有回归。

包装开销在本固定样本下降；prepare 变化仅为本地波动（两问题复测略慢），不据此宣称稳定提速，未关闭隔离或增加并发。父 wall 包含 worker/收尾，不与其子项叠加计时。无声明 worker 测量使用实际 CPU namespace 和停止证明（worker_before/worker_after），不是 GPU 或控制策略运行时间，也不是整体实验速度。

### 13.4 文档与测试整理

完整文档逐项表为 `document_audit.json`，测试迁移和独有断言核对为 `test_migration.json` / `test_inventory.json`。项目自有 Markdown 链接核对覆盖 51 份（vendored/upstream 不批量改动）；历史外部缺失报告改为明确缺失的历史路径，没有编造新证据。

| 处理 | 文件/范围 | 理由 |
|---|---|---|
| 更新 | 本规范 §1–§4/§13；README、docs 三份、BENCHMARK_WORKFLOW、AGENT_TOOL_API、任务/场景索引、Harness/remote services、方法/debug/manual 说明 | 同步实际默认、当前路径/命令及职责；30 Tool 签名逐项对齐，23 处旧 summary 按注册表更新；34 个任务指令、白名单、scene/seed 路径核对；历史数值不改 |
| 保留并标历史 | ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN、SIM_ASSET_ISSUES | 保留独有旧决议/证据，显式区别当前规则与缺失历史 |
| 完整归档后删除 | OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN.md、OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN_R2.md | 两份 SHA256 相同；有效规则已迁入本规范，旧全文及 checksum 位于 /data-training/lyt/ours_specs_lifecycle_20261203/ |
| 保留 | AGENTS.md、policies/README、资产/许可/NOTICE、main_results/*.md、vendored 和 third_party | 仍有工作规则/入口/来源/唯一结果价值；main_results 字节保持不变 |
| 合并后删除 | test_codex_fixes.py、test_cleanup_boundaries.py、test_contract_repairs.py、test_followup_176e008.py、test_followup_repairs.py、test_r2_io.py | 按职责合并至 stage_sessions/runtime_ownership/current_protocol/data_boundaries/resident_protocol/offline_scoring/reference_boundaries/package_io；259 个合并前独有方法 AST 全保留（仅 helper import 路径迁移） |
| 移动，源码字节不变 | scripts/ours/test_privileged_isaac.py → scripts/validation/accept_ours_privileged_isaac.py；test_deferred_facts_isaac.py → accept_ours_deferred_facts_isaac.py | 真实 Isaac 人工验收保留，避免混入 CPU discovery |
| 保留并修入口 | scripts/validation/acceptance_test_all_tools.py、check_combo_tasks_isaac.py | 有独有 Tool/谓词/真实场景覆盖；去掉不存在任务默认，显式 task/output/report，启动前绑定数据盘存储并拒绝覆写既有报告 |
| 保留 | scripts/ours/accept_resident.py；唯一 benchmark_r2_cpu.py；所有长期核心回归 | Resident 真机验收和固定性能对照有独立用途；正式 launcher 不自动运行开发测试 |

历史 §5–§12 内的旧测试模块/命令保留为当时执行记录；当前唯一开发回归命令为：

```bash
PYTHONDONTWRITEBYTECODE=1 \
TMPDIR="/data-training/lyt/outputs/<本轮验收>/tmp" \
OURS_TEST_OUTPUT="/data-training/lyt/outputs/<本轮验收>/tests" \
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests
```

先创建该次独立 tmp 目录。正常实验不导入 test 模块；两份手工 Isaac 源码原样移动，accept_resident 与唯一性能基准均保留。新增用例覆盖 worker 预检/异常/取消/嵌套、同 Q 实际材料隔离、strict critic、summary 身份不变、真实 waiter/deferred cleanup、单 slot 上下文恢复和被共享执行器捕获的初始化故障。原 248 个独有 baseline 用例名字全部保留；合并不删除失败用例或安全断言。

### 13.5 最终验证与未验收边界

基线 **248 项，101.808 秒，全部通过**；最终 **262 项，138.295 秒，全部通过**（regression_release.log）。最终版本另有 48 项生命周期/预检定向回归通过（30.992 秒）；全量测试数增加，不能把总测试耗时当作性能退化或收益。Python 3.11.16 对 89 个相关/变更 Python 文件 compile 检查通过（不写 pycache）；30 Tool 静态 source_audit 通过，34 个任务指令/白名单/scene/seed 路径核对通过；git diff --check 通过。19 个关键函数/类 AST 与基线完全一致，另有 25 项源码/结果/移动文件字节不变核验。

本次最终 CPU 输出中共汇总 300 份实际解释器/监督进程/deferred cleanup 收据，复核时未发现仍运行的非预期 owned PID。一个注入的未 ready bootstrap 故障保持停止未确认和资源保留，未补签整树证明；其他未确认/隔离路径的 mock 回归与真实子进程证据分开。deferred cleanup 的 pipe 故障仍等待真实退出，release 故障保留目录并记录错误。最终可审查补丁、删除清单和验证报告分别为同证据根目录的 implementation.patch、deleted_files.json、validation_report.json。

没有进行本次真实 GPU/Isaac 完整 trial、真实 DeepSeek/Codex 推理或完整任务成功率实验。Resident 推理期间 idle 时长/显存成本、Isaac 冷启/重启成本、GPU 真实取消/namespace teardown/MPS 隔离与恢复、真实模型的预检及会话恢复仍需新实验收据；未改变驻留周期，也未把历史成绩移作本次通过。现有 requests 的依赖版本警告保留在日志，本次未改环境；MPS unavailable 为预期故障注入。

全仓外围手工队列的 detached launch record 与 teleop daemon 仍按其宿主进程范围保留，没有本轮独立退出实测；teleop 未发现独立 stop/join API，不能宣称其线程级退出已验收。外部部署服务的停止也不在本次 trial owner 范围。§3.3 的两项待定方法继续待定。本轮没有删除唯一执行证据、临时转移运行中缓存或为旧入口叠加兼容层。

## 14. 显式工具需求、预检边界与 waiter 竞态修复（2026-12-03）

本轮按用户 todo.md 顺序执行，以 6811578c666a91f785050fc9116c916587bc9e4e 为起点；基线 262 项 CPU 测试通过（128.833 秒）。唯一证据根目录：`/data-training/lyt/outputs/ours_explicit_requirements_20261203_145228/`。所有日志、真实进程收据、GPU 缓存/导航缓存和 scratch 位于数据盘；无付费模型调用，不使用 held-out 调试。

### 14.1 最终接口与修复

| 范围 | 当前实现与验收边界 |
|---|---|
| A4 声明 | 每目录 policy.py、可选 helpers、必需 tool_requirements.json；仅 aliases 字符串列表，拒绝遗漏、重复及未知 alias；同版本多 alias 只准备一次。完整可用目录不缩减，不强制使用候选或声明全部池。|
| Builder | build 读取原声明；seal 从声明及冻结 alias 推导版本；verify 同时核对文件摘要、声明/版本集合、原闭包及入口；不再分析调用源码。Python AST 只保留语法和入口函数检查。|
| Fix/W0/恢复 | initial 自动加空声明，原 Fix 源码不改；缺文件旧包拒收；两份 Ours 配置与唯一 defaults 使用新 protocol_id，原模型/预算/worker 数不变。旧实验须原运行时，原 stage_runtime_revision 身份门槛保留。|
| Runtime/Monitor | Scope 在 preparer 前、宿主在计账/dispatch 前核对确切版本；动态访问合法；未声明是程序依赖错误，不创建新 worker，不虚报实际调用，不作基础设施 UNKNOWN 或离线效果错误。原 preload/dispatch、Monitor 进程注册/停止证明不另实现。|
| 预检时限 | 原启动 watchdog 覆盖 policy 活动计时前的准备；实测 CPU 子进程模拟预检阻塞，只触发原基础设施期限及清理，不消耗/重置策略预算。预检真正失败仍不可作为可信 S/F；未 ready 的停止未确认及目录保留边界继续保护。|
| Waiter | 启动 supervisor→读取真实 owner（允许读取尚未 wait 的 zombie 身份，仅用于诊断）→发布 launch.json→finally 启动 waiter。线程参数固定 owner/launch_recorded；身份采集/写 launch 出错也确保 wait/reap 和移除实例句柄。默认进程存活查询仍排除 zombie；诊断收据不替代 subreaper_owned_descendants_v2。|
| 文档清理 | 一次性 OURS_RUNTIME_LIFECYCLE_AND_REPOSITORY_CLEANUP_CODEX_TASK.md 的有效边界已经在 §1–§4/§13/本节保留，原全文和 SHA256 在 input_archive；根目录删除该任务书，当前 README 无该任务书引用。AGENTS.md 唯一规范约束保持。用户当前 todo.md 作为未跟踪输入保留，不作为架构规范。|

### 14.2 CPU 与不变性

最终完整回归：268 项通过，143.895 秒（regression_release.log；前一次 regression_final.log 为 142.171 秒）；关键 Builder/问题流/真实 waiter/运行时所有权定向 69 项通过，48.736 秒（targeted2.log）。没有新增一次性测试模块；原 AST 特例断言已替换为显式声明及实际动态调用测试，保护三候选/Top1/READY、问题隔离、冻结别名、真实进程与恢复的既有用例继续保留。最终 diff 审查还将语法检查限定于 .py 文件，JSON 只由声明 schema 校验，已在最终回归覆盖。

T01/T02/T03/T04/T05/T06/T08/T09/T10/T11/T12：test_worker_preflight 的无工具/单工具/多工具/条件分支/getattr/普通 client.call/宿主绕过/registry 篡改/嵌套/异常与取消；首次真实 run 的计数从 1 开始，preload 不执行 run。T07/T13/T14：显式 schema、冻结文件/版本集合、旧包拒收和原跨轮别名不可重绑。T15/T16：test_public_process_jobs 的真实短命 zombie、owner 获取失败、launch 发布失败、正确 PID/owner/returncode 及句柄清除；T17：test_problem_evolution 与 test_final_flow 的现有 CPU 全链路，以及 test_current_protocol 的发布工作区 A4 self_test 格式验收。原 startup watchdog 由 test_runtime_ownership 的真实阻塞子进程测试覆盖。

Python 3.11.16 对 84 个相关/变更 Python 文件的 compile 检查通过，不写 pycache；关键源文件字节不变核对 45 项，Supervisor 整树停止/query/wait/cancel、Monitor.bind/close 和原 runtime.dispatch 的 AST 保持。固定 CPU fixture 的 6 组 prepare 中，每组 11 次尝试、8 个有效 case、3 次 InputUnavailable；原输入/来源/seed/排除/critic score/score_q 与历史选择逐项一致，源码 revision 使 case_id 可变化，未冒称跨版本身份相同。证据为 invariants.json、release_protected_ast.json、case_rebuffer_comparison.json。最终回归收集 306 份真实 CPU 解释器/监督进程收据（release_cpu_stop_proofs.json），复核无非预期 owned PID 存活；未 ready bootstrap 的未确认停止和资源保留仍作为预期故障保护，没有补签成功。

耗时对照：基线 262 项 128.833 秒，最终 268 项 143.895 秒；用例数量和覆盖增加，不据此推断运行时性能退化。相同固定 fixture 的六组 prepare 累计为修改前 5.029466 秒、修改后 5.137766 秒，均使用原隔离调用机制；仅一次串行测量，期间有真实 native probe 并行，不能据此宣称性能改善或显著退化。

### 14.3 Worker 计时与真实 Isaac 验收

下表为最终实际 CPU namespace fixture 的测量样本，不代表 Isaac 启动时间。全部首次实际调用均复用已准备的同一 worker。完整原始收据见 release_cpu_worker_timings.json / release_cpu_stop_proofs.json。

| 场景 | 声明版本数 | Tool Worker | Prepare 秒 | Preload 秒 | 实际外层调用 | 首次调用额外启动 |
|---|---:|---:|---:|---:|---:|---|
| 无生成工具 | 0 | 0 | 0.000000 | 0.000000 | 0 | 无 |
| 一个生成工具 | 1 | 1 | 1.472785 | 0.002006 | 2 | 无 |
| 多个生成工具 | 2 | 1 | 1.661778 | 0.002390 | 2 | 无 |
| 含嵌套依赖 | 2 | 1 | 1.625222 | 0.002318 | 2 | 无 |

真实 Isaac 5.0 小规模执行已在 GPU 3、task_04 的 development seed 1 完成；使用仓库已有 node4 配置、Builder/Pool/NativeTrials/ResidentSlots/MPS，未调用模型，没有使用 held-out。三个正常退出均得到可信原生终止和停止证明，任务标签为 F，因为程序只检查公开读操作和工具生命周期，不执行完成任务的操作，不能报告任务成功率。三个 trial 复用同一 Resident 服务，最终取消时才按原 owner 退役。

| 真实场景 | Tool Worker | Prepare 秒 | Preload 秒 | 实际外层／嵌套调用 | 原生 execution 秒 |
|---|---:|---:|---:|---:|---:|
| 无生成工具（首次冷启） | 0 | 0 | 0 | 0／0 | 402.919716 |
| 单工具（同服务） | 1 | 1.649631 | 0.017466 | 1／0 | 17.529558 |
| 嵌套工具（同服务） | 1 | 1.654492 | 0.017530 | 1／1 | 18.497812 |
| 活动 policy 有界取消 | 1 | 1.658879 | 0.017693 | 0／0 | 19.725973 |

单工具及嵌套依赖的模块加载时间早于 policy_execution_started，run 时间晚于该事件；实际调用没有再次创建 Worker。四个冻结 bundle、原 execution_id/manifest、三个可信 trace checksum 和 Monitor 收据逐项复核。取消使用原取消事件和期限，policy 在宿主观察取消后 0.070553 秒停止，Resident 整树在 6.926868 秒停止；原 subreaper_owned_descendants_v2 收据无 inspection_errors，supervisor 已 wait/reap，MPS cleanup.stopped=true。独立复查 12 个已记录进程（包括 zombie 检查）全部消失，原 MPS 有界 cgroup/pipe/log 检查也无存活 owned process。

证据见 gpu_acceptance/ 和 gpu_receipt_audit.json。外部实验验收脚本原本按“取消后返回 UNKNOWN record”编写，但 NativeTrials 的既有合同是抛出 InterruptedError；因此原 gpu_acceptance/report.json 保留 failed 和完整 traceback，未覆盖或补造取消 record。独立收据核查 passed_receipt_audit 只证明上述实际生命周期条件，不把原脚本进程称为正常通过。首次独立核查还保留跨 cgroup /proc 权限错误与探针自进程识别的失败日志，最终改用原 MPS 有界作用域检查并核对探针已 wait/reap，未忽略存活进程。GPU 运行后生产代码仅作上述 .py 语法检查范围收敛；冻结程序/工具/registry 字节继续 verify，通过的最终 CPU 回归覆盖该修改，未改 Monitor、dispatch、原生执行或 owner 代码。

GPU 冷启与同一 Resident 内热试次不可当成修改前后的性能比较；本次未进行成对 GPU 基线实验。真实模型推理、完整 A12→A5 演化/恢复、正式任务成功率、Resident 推理期间 idle 显存和冷重启取舍仍未验收。Isaac/驱动警告及 requests 依赖警告保留原日志，没有改环境、任务预算或部署模型。

本轮不是完整 Agent 演化实验，不报告新成功率、token/费用收益或 Resident idle/重启优化收益。§3.3 的两项待定方法继续待定；上一轮外围 teleop/手工 detached 启动的独立退出仍在其原验收范围之外。历史结果与原始执行证据不删除、不混算。

## 15. 开门 B1 新版全流程验收（2026-12-04）

用户要求 task_12 开门任务以两卡、每卡三 worker、1 内轮、2 外轮作真实全流程测试。启动基线 HEAD=c25e16d61f53810d857b4ec76318419c55b9309f，工作区干净；最初启动只增加 §1.1 的显式内轮上限配置及相应回归，默认仍为三轮；后续根因修复与最终验收见 §15.2–§15.3。实验根目录 `/data-training/lyt/outputs/ours_task12_v5_2gpu3workers_inner1_outer2_20261204_000432/`；配置、源码差异、预检与 CPU 日志在 launch/，正式运行在 run/。

配置冻结为 GPU group [3,6]、workers_per_task=6，实际 slots=[3,3,3,6,6,6]；max_inner_rounds=1、max_outer_rounds=2，READY 与开发全成功的原早停保留。沿用 Codex CLI 0.170.0 + deepseek-flash、3000 秒阶段预算、300 秒 single-skill policy 预算、视频与真实采证。系统 Codex 已升级为 0.173.0，首次正式预检正确拒绝；因此在本实验 launch/codex-0.170.0 隔离安装原要求的 0.170.0，并通过本次配置的 executable 显式选择，没有关闭版本核对或修改全局安装。三个既有视觉服务预检通过。

CPU 全量回归 269 项通过（148.831 秒），包含实际 A12→固定 case→单内轮三个新候选→Top1/MAX_ROUNDS 的新增回归；默认三轮和原 READY/停止证明测试保留。正式链路导入原已完成 ASPIRE Fix 程序，重跑当前任务 W0，最多两外轮 A12/A3/A4/A5，冻结后按原规则 validation 和 held-out。历史成绩不复用，不用 held-out 调试。该段为首次启动准备记录；旧尝试的失败及新源码完整重跑的最终结论见 §15.1–§15.3。

首次 run/ 已完成 W0：12 条可信执行、2/12 成功，均无生成 Tool Worker；A12 的两个既有连接尝试在 initialize 前以 EACCES 中断，native_turn_state=not_submitted，没有提交模型 turn。原因是本次实验隔离安装的 npm shim 在精确 Landlock grant 外再执行原生二进制；版本预检未覆盖这一启动边界。原任务、模型错误与使用量未知窗口记录不改写；6 个 Resident 的 subreaper_owned_descendants_v2 及两张卡 MPS 停止均已确认，详见 launch/first_run_failure_audit.json。

已通过现有 model.executable 配置直接选择同安装包的原生 Codex 0.170.0，不改隔离权限或生产模型代码。使用真实 _CodexAppServerSession 在同一 Landlock 入口完成 initialize/thread-start 并 wait/reap，未提交模型 turn；证据 launch/native_codex_handshake.json。新的完整执行在 run_native/、配置 launch/benchmark_native.yaml、日志 launch/controller_native.log，重新运行 W0，不覆盖首次失败或修改旧封存阶段，也不增加自动重试。

### 15.1 首次完整链路尝试及真实失败

run_native 第一外轮已完成 A12→两问题 A3→A4→开发 wave→A5。W0 2/12；最终 A12 选 perception / manipulation 两问题，分别冻结 48/47 case；两个 A3 各三个新版本、各一个 Top1，均 inner_cap=inner_used=1、MAX_ROUNDS、无交付错误。A4 交付三个完整程序及工具声明，开发成绩 2/12、3/12、2/12；宿主选择 3/12 的完整程序，wave.rows=48、fresh=36。A5 正常发布两个候选的活动池更新，进入第二外轮。

总计 48 条 native 记录全部 trusted，execution_success 全部 true，无 UNKNOWN。W0 的 12 条仅 policy；单工具声明的 24 条及双工具声明的 12 条均为 policy+一个 tool worker。实际 p01 调用 102 次、p02 调用 0 次：多工具声明的预加载和单 worker 共用已实测，但同 trial 两个不同生成工具的真实 dispatch 未被这批试次覆盖。A12 自测分别完成 66/64 项、error=0，同时 not_run=104/97；A3 自测 148/145 项全部完成、无 error/timeout/not_run。未运行的检查不算通过。

第二外轮 A12 在 prepare p01 后改写了 problems.json 中 p01 的 problem/use_plan，id/Q、target、preparer、contract 未变；p02 元数据未变。宿主正确以 DeliveryError: problem metadata differs from prepared version 拒收，运行以 returncode=1 结束；未进入第二外轮 A3、冻结及 validation/held-out。原结果及 prepared 文件保持原样。证据 monitoring/outer02_metadata_failure.json、run_native_terminal_audit.json；944 份真实 supervisor reap / 原整树停止证明已核查，已记录 owner 身份无存活，6 个 Resident 与两张卡 MPS 均停止。原运行的 464 项完整源码与 SHA256 已封存于 launch/frozen_runtime_before_contract_fix/，不以修复后源码伪称通过。

### 15.2 根因修复与继续验收（过程记录）

本节保留修复与运行中的逐次核查。下述“继续”“尚待”等均指当时状态；本次最终完成状态、效果和未覆盖项以 §15.3 为准。

用户明确要求切为持续 goal，发现基建问题从根源修复后继续测试。实际自测缺口是 published bundle 未包含原 request.problem，A12 self_test 仅检查 target/preparer，导致 metadata 改写未在自测提前失败。现已直接发布原冻结 problem 字段并用原 problem_manifest 在原自测入口比对；补入 problem/use_plan/Q 改写均拒绝、恢复原条目正常通过的回归。定向 52 项通过（51.857 秒），全量 270 项通过（151.467 秒），保留全部既有回归。

A4 还存在已复现的 Agent 程序错误：其手写 _jsonable 将真实公开 API 的 Open3D OrientedBoundingBox 转成 None，need_obb 守卫使 p02 永远没进入 Scope.call。CPU 公共表示回放见 launch/obb_context_probe/result.json，不能当真机新试次。原 tools.latest_observation 已返回与离线 case 一致的规范 context；A4 提示现在明确在相应公开读后立即保存该 context，保留原 capture/entity/camera/frame，效果 scope 覆盖输出消费，不再提示手写表示转换。原公开 API、codec、Runtime/Monitor、case 来源和采样保持。

A5 明知 p02 没有真实调用仍自主入池，并错误认为删除活动条目会让 incumbent 无法解析。当前方法不设调用次数准入门槛，未把该决策改成脚本 eligibility；提示仅澄清原冻结机制已保留所需实现，活动池删除不会使已封存程序不可重放。p02 不记作真实验证通过，完整程序 3/12 也不能归因于未调用的 p02。

这些修复未改变宿主冻结拒收、原 case/critic、预算和 Agent 阶段；不修改失败工件或增加原阶段重试。下一次完整真实执行需新源码身份与新运行目录，旧运行不能在新自测下续接。当时尚在继续验收（最终见 §15.3），修复后完整 GPU/模型验收尚待实际收据。

修复后真实运行已于 2026-12-04 启动：`/data-training/lyt/outputs/ours_task12_v5_2gpu3workers_i1_o2_contractfix_20261204_021603/run/`，配置在同实验 launch/benchmark.yaml，日志 launch/controller.log；控制器 PID=4023880。启动复核 464 项运行源码摘要完全匹配，实际 GPU slots 为 3/6 各三个。W0 完成 12 条可信正常执行、2/12 成功、零 Tool Worker。第一外轮 A12 已无重连验收通过，两个问题各 48 case；最终封存元数据、原 request.problem、published bundle.problem 和 problem_state 完全一致，新自测源码也与已发布文件一致。自测 error/timeout/interrupted 为零，not_run 保留；两个 A3 已按 inner=inner_cap=1 启动。证据 monitoring/outer01_A12_acceptance.json。完整两外轮、validation/held-out 与最终清理仍待后续实际收据，当时尚在继续验收（最终见 §15.3）。

随后第一外轮两个 A3 均正式接收，各产生三个不同新版本，各完成一内轮、无正式评分错误；感知问题 MAX_ROUNDS、操作问题 READY，分别交付唯一 Top1。两个可选自测均完成 148 项、error/not_run/timeout/interrupted 均为零。这只验证冻结 case 下的自测与正式搜索退出，不证明完整任务成功或实际工具调用。逐项证据 monitoring/outer01_A3_handoffs.json。

A4 已交付四个完整程序并全部通过原 Builder 独立复核，最终 surface_pca、grip_gate、surface_grip、surface_arc 成功数分别为 1/12、2/12、2/12、3/12；原 W0 为 2/12。第一外轮 wave 共 60 行、48 条新执行，按完整任务成功优先选中 surface_arc。全部 60 条记录可信、execution_success 与 trial process_tree_stopped 为真；108 个 policy/tool launcher PID 均已消失。W0 无 Tool Worker，48 个新 trial 各仅一个 Tool Worker，双工具程序 required_tool_count=2 时两个版本均实际调用而仍只有一个 Tool Worker。感知候选累计实际调用 162 次，操作候选 97 次；259 条输出质量判定为 pass=196、fail=50、unknown=13，零 checker 错误。实际生成的 call_tool 辅助函数在下游消费前关闭 effect，monitor 对应 operations 为空；本轮声明的 checker 均为 output_quality，不能将这些结果宣称为物理效果验证通过，也不修改封存程序。证据 monitoring/outer01_A4_frozen_programs.json、outer01_two_tool_real_trials.json、outer01_real_wave_records_complete.json、outer01_wave_selection_and_effects.json。

第一外轮 A5 在全部真实执行与 wave 发布后启动，无重连接收；自主添加两个 Top1，原 30 个工具条目逐项不变，新 Pool 共 32 条，after=0aa5f645804f756a4f4d0b8f0d3716e227b59faf5465c142da6d05ae638f4ade。胜出冻结程序及原 trial_w01_p01/p02 别名再次通过 Builder 验证。证据 monitoring/outer01_pool_publication.json、outer01_pool_bindings_and_outer02_owner.json。第二外轮 A12 已无重连接收，一个感知问题冻结 48 case（12 seed 各四条，无排除），最终封存元数据与 request/bundle/problem_state 完全相同。三份最终自测均 state=complete，各 completed=76、not_run=109、error/timeout/interrupted=0；运行中快照的中间计数不能当作最终结果。原先 outer02 metadata 合同错误未重现。证据 monitoring/outer02_A12_acceptance.json、outer02_A12_final_self_test_states.json。唯一 A3 亦已正式接收：一内轮三个不同新版本、零正式评分错误，MAX_ROUNDS 交付唯一 Top1；四份最终可选自测均 complete、148 项完成、其余状态计数为零。冻结源文件摘要不变，A4 输入的两项 inherited_aliases 与上一冻结冠军完全一致。证据 monitoring/outer02_A3_handoff_and_inherited_aliases.json。

A4 已无重连接收三个完整程序，各 13 个冻结文件均通过原 Builder 独立复核，旧别名保持原版本，新 trial_w02_p01 精确绑定本轮 Top1。三个新程序 prior_face_door_measure、prior_face_handle_center、prior_face_grip_audit 均完整执行 12 seed，均 0/12 成功；365 次候选实际调用全部 returned，其中新 Top1 266 次、旧感知工具 68 次、旧操作工具 31 次，未见工具调用或执行器异常。第二外轮 wave 共 48 行（36 fresh＋12 incumbent reuse），成功优先选择保留 surface_arc（3/12）。该 wave 的 419 条输出质量判定包含 54 次旧冠军调用复用，pass=301、fail=38、unknown=80，零 checker 错误，不能当作新增物理效果成功。证据 monitoring/outer02_A4_frozen_programs.json、outer02_wave_selection_and_effects.json。required_tool_count=3 的真实 trial 仍只创建一个 Tool Worker，旧/新版本实际调用与原停止证明均保留于 monitoring/outer02_three_declared_tools_one_worker.json。

第二外轮 A5 在真实执行及 wave 发布后无重连接收，自主添加新 Top1，Pool 为 33 条、after=710973493fd5f2aeb05c7ea5e751136c6eba5f27dbd86474e5e7fc8905c4f7e2；原 30 个锁定条目完全不变。两个旧生成工具的 active card 仅更新 experience/group，冻结程序仍通过 Builder，原版本与别名未被重新绑定。该入池决策遵循原自主维护规则；三个新程序的 0/12 结果照实保留，不新增脚本质量门槛或追加内轮。已按 MAX_OUTER_ROUNDS 在两外轮后正式冻结：initial=1c04c032774470b41ac4ffefa8725ea249a07300599a1f479f30d9760f7a95d6，final=b42530e533fead92bb15c9343d5b878b5c12333f3b70a68b85e416616a0ad959。证据 monitoring/outer02_pool_publication_and_freeze.json。

两外轮合计九个模型阶段：A12=2、A3=3、A4=2、A5=2，均 completed、正式接收、零重连、响应 SHA 与原终态一致；九个原生会话互异，实际均 codex-cli 0.170.0／codex_deepseek／deepseek-flash，模型运行时清理均确认。证据 monitoring/all_model_stages_completed_and_bound.json、all_model_sessions_and_runtime.json。开发阶段合计 96 条可信正常执行、624 次候选调用全部 returned；W0 的 12 个 trial 无 Tool Worker，其余 84 个 trial 各只有一个，required_tool_count 为 0/1/2/3 的 trial 数为 12/36/36/12。180 个 policy/tool launcher PID 全部消失，证据 monitoring/development_all_96_records_and_trial_cleanup.json。

开发阶段六个 resident 的原 subreaper 整树停止证明、绑定摘要和回收收据已核对，12 个原 supervisor/worker 身份和六个实际模拟器身份均已退出；全部停止确认早于六个新 validation 服务启动。证据 monitoring/development_to_validation_original_owner_audit.json、development_actual_simulator_identities_stopped.json。validation 已完整执行独立 seed 13–24：初始/最终程序各 12 条可信正常记录，任务成功率与平均 progress 均为零。独立从原执行记录复算与官方 summary/selection 一致，原完全同分优先 final 规则选择 surface_arc；其 62 次候选调用全部 returned，不能把该选择称为效果提升。证据 monitoring/validation_complete_and_independent_selection.json。

validation 六个 resident 的原整树停止证明与回收收据再次核对，18 个原 supervisor/worker/模拟器身份全部消失，早于六个新 held-out 服务启动；所有已发出的 held-out 请求仅指向所选冻结程序。证据 monitoring/validation_to_heldout_original_owner_audit.json。validation/held-out 的存活模拟器环境均实际确认 GPU 3、6 各三个 worker，实验 HOME/TMPDIR/缓存在输出盘、原导航缓存路径不变；证据 monitoring/validation_live_storage_and_gpu.json、heldout_live_storage_and_gpu.json。held-out 正在独立 seed 25–48 上运行，控制器 PID=4023880 存活；完整正式报告与最终 resident/owner/MPS 清理尚未完成，当时尚在继续验收（最终见 §15.3）。

第二外轮完整 context→case 来源已独立核对：index 包含全部 60 条真实执行、7,216 条 context，其中 target 对应 get_object_pose 为 1,748 条；48 个 case 来自 46 条执行，每个都能定位回原执行/capture/operation 索引，准备结果 identity 与原冻结摘要相符。A12 全局工作包展示 36 条 trace，而 19 个 case 来自该展示集合之外，证明 case 采样源未被工作包展示子集截断；原五方向概览与筛选均保留。证据 monitoring/outer02_full_context_case_sources.json。

相同冻结 W0 程序的相邻两次真实运行均为 2/12 成功，12 seed 从首次开始到最后结束的墙钟分别为 882.654 秒和 882.501 秒；程序字节、scorer、资产、seed/RNG、模拟器和环境版本逐项相同。运行源码指纹不同且未控制 GPU 共享与缓存状态，不据此宣称优化加速。单次 execution_seconds 均值分别为 389.711/400.472 秒，中位数为 389.635/379.159 秒；CPU 全量两次为 269 项/148.831 秒与 270 项/151.467 秒，测试数不同。原始路径和比较限制见 monitoring/w0_timing_comparison.json。存活的六个模拟器环境独立证实 GPU 3、6 各三个 worker，HOME/TMPDIR/导航缓存/MPS 等实验路径在输出盘；继承的 HF_HOME 原缓存启动后未见修改。证据 monitoring/live_native_storage_and_gpu_1796326276899569871.json、inherited_hf_cache_check.json。未迁移运行中缓存。

### 15.3 最终验收、耗时与限制

指定全流程已实际结束，控制器 status=complete、returncode=0；开始 2026-12-04T02:17:11+08:00，结束 2026-12-04T05:17:14+08:00，总墙钟 10803.505 秒（约三小时）。GPU 3、6 各三个 worker，1 内轮／2 外轮；本次统一源码的运行目录为 `/data-training/lyt/outputs/ours_task12_v5_2gpu3workers_i1_o2_contractfix_20261204_021603/run/`。原失败尝试、源快照和原始执行证据保留，没有热改或复评旧工件。最终交付在该实验 monitoring/final/，实际差异 worktree.diff、删除清单 deleted_files.json、验收报告 validation_report.json、校验清单 checksums.json；本轮删除文件为零。

Agent 计时来自原阶段 BudgetHandle.used_seconds，含模型、Bash、自测和 prepare 等阶段内等待；不含交付后的宿主正式评分/装配。全部九阶段已 completed、正式接收、零重连，无 lease 丢失；第一外轮两个 A3 并行，不能相加当外轮墙钟。

| 外轮 | A12 | A3 | A4 | A5 |
|---|---:|---:|---:|---:|
| 1 | 09:07 | p01 14:20；p02 02:55（并行） | 09:59 | 01:42 |
| 2 | 11:46 | p01 14:35 | 03:06 | 01:56 |

表中为分:秒。GPU 执行计时来自各 fresh cohort 首次 native started_at 到最后 finished_at，包含该区间 reset/采证，不叠加并行 trial 耗时，也不包含后续宿主效果解释与 A5。

| 执行批次 | 新执行数 | 墙钟（分:秒） |
|---|---:|---:|
| W0 | 12 | 14:43 |
| 第一外轮 | 48 | 33:47 |
| 第二外轮 | 36 | 24:00 |
| validation | 24 | 15:46 |
| held-out | 24 | 16:23 |

原始精确秒数、provider/native 计时和口径见 monitoring/final_stage_and_execution_timings.json。宿主正式离线评分、材料装配、效果解释和收尾等另有开销，表内各数不能直接相加替代总墙钟。

实际效果：W0 2/12；第一外轮胜出 surface_arc 3/12；第二外轮三个新程序均 0/12，成功优先保留原冠军。validation 初始与最终均 0/12、平均进度均零，原完全同分优先 final 规则选中冻结冠军，未用 held-out 选择。所选程序 held-out 为 3/24（12.5%），官方 mean_progress_score=0.12；任务效果仍差，未证明相对初始程序的独立集提升。A5 仍自主将第二外轮工具入池，属于现行自主维护决策，不把它改为脚本质量门槛。

全量 CPU 270 项通过（151.467 秒），定向 52 项通过（51.857 秒，属于同一回归范围）；日志 SHA 与启动收据一致，13 个运行/测试修改文件仍与受测版本一致。独立最终审计验证 464 个当前及归档源码摘要、原 CLI 二进制、八个冻结程序、144 条实际记录及 526609 个封存证据文件，全部通过；实际配置、物理 manifest/key、执行代码、原 trace、独立 seed 和选择均绑定正确。开发/validation/held-out 共 794 次候选实际调用，均 returned，无 UNKNOWN、执行器错误或 checker 错误。Scorer、Rebuffer/history、context index、Builder、Pool、公开运行时、恢复/停止证明等 17 个核心源文件与 HEAD 完全相同。证据 monitoring/cpu_release_log_and_current_source_verification.json、final_evidence_audit_1796333290214017898.json、final_protected_invariants_and_storage.json。

最终原所有权审计：1443 个作业的停止/回收证明和 2904 个原进程身份通过，264 个 trial launcher、18 个 resident 及其实际模拟器均已退出，两组实验 MPS 均 stopped 且原范围内无存活进程，控制器 PID=4023880 已消失。没有以 PID 采样替代原整树证明；二者均核对。实验输出、会话、视频、缓存、scratch 均在输出盘；项目 outputs 不存在且无兼容符号链接，原 HF 缓存启动后未见修改。证据 monitoring/terminal_lifecycle_audit_1796332881350567103.json 及各阶段 storage/owner 审计。共享 GPU 上其他用户/作业资源未清理，不能用整卡显存归零作为本实验清理标准。

本次已实测一次 A12／1–3 问题、三新候选／唯一 Top1／READY 判定、完整 context→case、A4 自由程序集与任务成功优先、A5 真验证后自主入池、跨轮冻结别名、1–3 声明工具共用一个 Tool Worker、正式冻结及独立 validation/held-out、原进程/MPS 退役。未覆盖的 GPU 路径包括多内轮实际节省、取消/中断恢复、嵌套生成工具调用和全部任务/Q 的能力改进；相关 CPU 覆盖不等于 GPU 验收。本次 checker 全为 output_quality；生成程序部分 effect 区间在下游消费前关闭，没有物理 execution_effect/因果收益验证，不称工具级 RL 奖励已经实现。

后续使用有明确部署条件：仓库约定并已验收的是 CLI 0.170.0，当前全局 `codex --version` 为 0.173.0，直接用该默认 PATH 仍会被原版本预检拒绝。本实验 launch/benchmark.yaml 显式选择原生 0.170.0 可执行文件，SHA=880819aab735adcf16f36cd628940b9f1e652a36c01d10a5d32f83cc84902971；不修改全局安装，也不增加自动回退。旧工件保留原运行时，新 Agent 交付仍可能含业务/critic 错误或违反声明/冻结合同而被明确拒绝；本次正常交付不保证未来任意产物零报错。§3.3 原两项待定方法继续待定，未以本次实测代替用户决议。

### 15.4 完整实验报告与分析数据（2026-12-04）

用户要求将本次已完成运行写成报告并统计后续分析所需数值，随后明确要求在项目下新建文件夹放置报告与数据。工作区副本位于 `ours_task12_v5_run_report_20261204/`：完整可独立阅读、打印的中文报告为 [report.html](/home/lyt/benchmark_new/My_Project/ours_task12_v5_run_report_20261204/report.html)，结构化入口为同目录 `summary.json`，完整下载为 `report_bundle.zip`。目录内有统计/绘图脚本、20 张 CSV 表、两幅图的 PNG/SVG、源证据与产物 SHA256、统计核对结果。实验原件仍在 `/data-training/lyt/outputs/ours_task12_v5_2gpu3workers_i1_o2_contractfix_20261204_021603/analysis_report_20261204_144812/`，未搬移或覆盖；工作区副本不包含缓存/scratch，也不单独展开封存规范快照，原始 ZIP 完整保留。`local_copy.json` 记录副本来源和清单口径，`checksums.json` 校验当前文件夹。未新增模型/GPU 试次或修改运行时代码、方法及已封存程序。

主范围仅为 §15.3 的最终成功 contractfix 运行，旧失败尝试不混入总量。逐条复算与原正式审计一致：144 次去重物理执行、8 个冻结程序、3 个问题/144 个冻结 case、9 个新候选/432 条正式配对评分、9 个 Agent 阶段/744 条原生响应、794 次实际生成工具调用。CSV 保留逐 seed 结果、程序 hash、GPU、耗时、证据路径、case 来源及引用、逐候选/case score 与 READY、真实调用与消费者、各波输出质量、池更新、14 次自测、1443 个受监督作业和 18 个 resident 原停止证明。`model_response_distributions.json`、`execution_distributions.json` 另列均值、中位数、P05/P25/P75/P95、极值和总体标准差；不同计时范围不叠加当墙钟。成功率的 Wilson 95% 区间只作描述。

按 §1.4 统计的阶段 token 如下。缓存命中已包含在输入，reasoning 已包含在输出；封装计量仅核对，没有再相加。

| 范围 | 输入 token | 命中输入 | 未命中输入 | 输出 token | 总 token | 原生响应数 |
|---|---:|---:|---:|---:|---:|---:|
| 外轮 1 | 20,805,179 | 19,690,880 | 1,114,299 | 368,166 | 21,173,345 | 409 |
| 外轮 2 | 18,350,291 | 17,356,288 | 994,003 | 301,949 | 18,652,240 | 335 |
| 合计 | 39,155,470 | 37,047,168 | 2,108,302 | 670,115 | 39,825,585 | 744 |

输入命中率为 94.62%；reasoning 输出 391,597，占输出 58.44%。角色总 token：A12 15,716,106（39.46%），A3 10,592,630（26.60%），A4 9,328,887（23.42%），A5 4,187,962（10.52%）。本地视觉服务推理、本助手会话、共享 Fix 生成和旧失败运行均不在此账本；未提供账户适用费率，不估算金额。

用于后续分析的观察：W0 成功 seed 为 5、6，第一轮冠军为 4、5、6，开发配对新增一个成功、无原成功丢失；validation 两程序均 0/12；held-out 成功 seed 为 30、45、47，3/24，逐 trial 原始平均 progress 为 0.125，官方 0.12 为舍入展示。没有本次 initial 的 held-out 成绩，不能证明独立集提升。第一轮两个问题的各三个候选 score_q 全部 1,000,000；感知候选各 26/48 READY，操作候选各 48/48 READY，Top1 沿原同分规则。第二轮候选 score_q 为 343078/341754/342747，各 10/48 READY，最高者仍为 MAX_ROUNDS。局部评分与完整任务效果分别记录，不改固定 critic，也不把同分自动解释为实现错误。

时间区间复算：Agent 原预算使用合计 4166.240 秒，扣除并行重叠后的阶段区间并集为 3992.552 秒；五个 fresh 物理批次区间并集 6278.553 秒，与 Agent 区间无交集。控制器总墙钟 10803.505 秒，尚有 532.400 秒位于这两类区间之外，只保留为未细分间隔，不归因成单一 CPU 开销。单 trial prepare_program 也与 A12 prepare_cases 分开保留；覆盖/并发代理量不当作 GPU 利用率。W0 相邻两次真实墙钟 882.654/882.501 秒，未控制共享 GPU/缓存和完整源码，不宣称加速。

输出质量与物理调用去重：开发 624、validation 62、held-out 108 次生成工具调用均 returned。两份完整 wave 有 678 条 output_quality 解释，其中 54 条为旧冠军复用；fresh 部分为 624 条，pass/fail/unknown=465/71/88。794 次调用记录的 consumer operations 总数为零，不能称物理 execution_effect 或因果收益已验证。池 30→32→33，第二轮真实验证后仍自主入池而三个新程序集成成绩均 0/12；原自主维护语义和冻结别名保留。

历史 ASPIRE 同一 task_12 的逐轮总 token 为 3,809,119／3,161,574／4,729,748／4,482,169／2,782,426，另有独立结束诊断、总结及知识维护共 10,497,823，完整五轮演化合计 29,462,859。Ours 前两轮分别为其前两轮的 5.56/5.90 倍，前两轮合计 5.71 倍。两者均排除共享 Fix 生成；ASPIRE 逐轮不摊独立收尾，Ours 每轮包含 A12/A3/A4/A5。虽同为 deepseek-flash 配置别名，Codex 为 0.163.0/0.170.0、源码/提示/工作量不同，不作同版本受控架构或费用结论。

原 `monitoring/final/` 交付未覆盖。其规范 SHA256 对应完整归档 `analysis_report_20261204_144812/canonical_before_report_update.md`（4e39a6a1f01f9204d9bb2f36ce0556e2320c16719b00c1f559a52f8525d3a20a）；新增报告后的文档摘要和报告校验另存，避免旧证据随当前文档更新失去历史版本。§15.3 未覆盖 GPU 路径、效果限制、部署条件及 §3.3 两项待定决议继续有效。

### 15.5 Codex 内部工具与模型多轮调用取证（2026-12-04）

用户指出逐响应 token 表缺少内部工具操作，要求直接解析服务器原生 JSONL。新增只读报告为 [Codex 内部工具取证报告](/home/lyt/benchmark_new/My_Project/ours_task12_v5_run_report_20261204/codex_tool_forensics/report.html)，数据同目录；原件在本实验 `codex_tool_forensics_20261204_v1/`。逐响应、逐工具、输出原文、文件引用、重复查询、压缩、自测与源码快照核对均可通过 native_file、ordinal、response_id 和 call_id 回查。没有重跑模型/GPU 或修改运行时、固定 case/critic、方法与待定决议。更新前的完整规范及 SHA256 留在输出盘 `codex_tool_forensics_doc_archive_20261204/`。

744 条原生计量响应完全归属：723 条发出工具、12 条自动压缩、9 条最终无工具响应；723 条工具响应共 834 个动作，Bash/read_file/write_file/edit_file/prepare_cases 为 766/21/41/3/3。原逻辑阶段仍为九个、零连接续接；工具返回后继续模型决策及 Codex 自动压缩是可观察到的多轮机制。

| 角色 | 模型响应 | 显式读引用* | Bash | 阶段内重复文件组* | 完整额外重读 | CLI self_test | 最大输入 token | 压缩响应 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A12 | 293 | 270 | 308 | 62 | 18 | 8 | 104,894 | 5 |
| A3 | 200 | 165 | 196 | 38 | 11 | 6 | 105,705 | 4 |
| A4 | 165 | 178 | 182 | 35 | 9 | 7 | 105,329 | 3 |
| A5 | 86 | 74 | 80 | 16 | 0 | 3 | 89,782 | 0 |

* 显式读引用为直接 read_file 与 Bash 可解析字面路径，按每工具调用内路径/读取方式去重；是静态引用/尝试，不能称实际 OS open 次数。重复文件组包含分页、字段提取和改后复查；不是全部无效读取。动态路径、循环和外部脚本内部 I/O 未完全展开。完整重读采用原生分页终止或完整 inputs 内容确实出现在未截断返回文本中的证据。

可验证完整重读为 27 个阶段内文件组、38 次额外完整返回，38 次全部跨越自动压缩窗口；该验证子集没有同一窗口内的完整重复返回。整条 Bash 命令未发现完全相同重复；相同读取子命令 argv 为 30 组、额外出现 33 次，外围命令/管道仍可能不同。静态可识别的 outputs/self_test 报告读取为六个不同路径、各一次，尚未确认同路径重复，不据此否认动态路径读取。十条显式 range(1,49) 命令说明重复 case 扫描/计算，不等于全部 case 原文重复进入模型。

12 次压缩合计 987,495 token（占全部 2.48%），输入 962,374、命中 13,056、未命中 949,318、输出 25,121。压缩占本次全部未命中输入 45.03%，但不直接换成费用比例。所有 834 条工具输出共 3,293,874 UTF-8 字节，单条最大 68,483 字节；调用参数共 746,614 字节。Bash 有 12 次明确截断，read_file 有分页，不能把完整磁盘内容当作已进入上下文。原生只有响应级用量：逐工具输出的精确 token 保持未知；输出字节、history 序号、下一响应输入增量分别保留，增量不作单输出因果分账。

可见 CLI 自测共 24 次：A12/A3 的 14 次保存完整摘要，另有 A4/A5 的 10 次结构检查，补齐 §15.4 只列摘要的口径。原自测 worker submitted.py 源码快照集合与去除路径的逐检查结果同时一致的有三组，执行次数为 2/3/3，合计五次再次执行；第二轮 A3 对应响应 59/64/72，后两次约 128.7 秒。其第 54 响应后的确修改了代码，未错误列入重复组。相同结果支持存在重复验证，不足以判定全部后续探索无价值或某时刻信息已经充分。

内部 Bash 非零返回有 27 次，含无匹配探测和 Agent 检查脚本的路径/schema/接口误用；25 次 stderr 有可识别异常，其中五次 shell 最终 rc=0，不能用管道最终退出码推断所有内部步骤成功。这与九个逻辑阶段最终正常交付分别统计。九阶段原生工具时间按阶段内并集约 907.318 秒，阶段预算累计 4166.240 秒；剩余约 3258.922 秒含模型生成、网络和编排，不能全称模型计算时间，也不当任务墙钟。

本报告的改进入口是压缩后保留已知接口/路径/交付与测试状态、合并相关只读查询、复用既有结构化摘要、区分改后复测与源码未变的再次验证。尚未实施或作受控对照，不能声称已经节省 token/耗时；§3.3 待定方法继续待定。


## 16. 通用工作包、硬契约与可信检查优化（2026-12-04）

本轮执行用户指定 OURS_CODEX_OPTIMIZATION_PLAN_20261204.md，基线 HEAD=7b47db7c9196740e370f7931bd1e3abc09b83ed1；未 reset、clean、覆盖历史实验或修改历史生成 critic/tool。原规范、任务书、AGENTS 和校验单保存于 `/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/archives/`。输入任务书是一次性交付，不构成第二份长期规范。现行方法已同步 §1–§4；§3.3 待定决议未改变，§5–§15 原文与修改前归档逐字一致。

### 16.1 实际代码变化

| 范围 | 当前入口与行为 |
|---|---|
| 工作包与 reader | views.task_packet / Stages.run 冻结唯一主入口，内嵌有来源/范围/版本的目标、完整硬契约、最新成绩、工具精确 alias、程序函数定位、正式反馈和维护表；packet_reader 支持登记 section/field/case 批量紧凑读取，统一 CaseRead.case/api/diagnostics。A12 示例显式 problem_id；A4/A5 不提供私有 case reader 入口。 |
| 输出与 case plan | validation.py 使用 JSON Schema 2020-12 与共享 canonical_value；preparation.draft 首成功准备前冻结 schema；A12 classify_case 只见 inputs/context/必要参考，检查全部实际 case 并冻结 quality/expected_rejection/unscorable；fixture 文件摘要及源码进入 epoch/source_files。 |
| A3 与正式评分 | self_test.run_batch 只运行固定五 case 的三候选硬 smoke，拒绝 --cases/--fixtures，无 critic/质量分/READY/排名；search.score_all 保留完整 case，候选错误失格，critic 错误终止共同比较。原 seed 平衡、Fraction、量化与冠军同分保留不变；unscorable 阻止 READY，必要时 INSUFFICIENT_EVIDENCE 带覆盖交 Top1。 |
| A12 可信检查 | 完整参考绑定/共同 plan、真实签名、严格数值返回、独立 better/worse/boundary 样例及通用几何/单位不变量、确定性和 optional 参考不影响 score/READY 的控制样例。未覆盖分支明确 not_tested，不是数学普遍正确性或物理效果证明。 |
| 回执与预算 | trusted_checks 复用原 ProcessJobs/隔离 worker/发布机制，在原阶段外侧 Host 目录冻结源码并签发结果；当前源码/依赖/数据/版本/环境绑定，不读 Agent 自写 passed。按候选复用成功 smoke；只改一候选测五次，改卡片不重跑；失败/超时/取消不作为通过缓存。缺/旧回执按原交付失败退出，未加 repair turn。 |
| A4/A5 | controller→TaskServices.stage_capability 实际装配 self_test；A4 与 Builder 共用布局/签名/依赖/别名检查与原隔离导入，最终按匹配 Host 回执复用导入结果；A5 维持自主、locked/依赖/原子事务校验，无调用数/pass/成功率门槛。 |
| 效果与维护 | Monitor.operations 记录真实公开 invocation_id，checker 由它关联参数/返回/capture，避免在每 scope 复制点云；声明需要 consumer before 时才采 scope before。records.statistics 和 summaries.tool_usage 分开 runtime/output_quality/execution_effect/task_outcomes；删混合 display_success_rate，保留原因、覆盖与联合效果。maintenance_evidence 区分当前波/去重历史、active/当前候选/历史依赖和精确 alias。 |
| 指纹与历史 | 新协议 ours-tool-pool-v6-frozen-case-plan，配置/阶段/prepare/解释指纹同步。已签发阶段若 checker helper 变化明确要求原 runtime。旧在途包不补字段、不迁移。纯解释变更不扩张物理来源集合；Monitor 真正采证语义变化进入原物理指纹。 |

没有整文件删除。被取代的 A3 全量质量自测、Agent 任意 case 选择、宽松部分分数排名和混合成功率路径已从原函数删除；没有保留旧行为兼容开关。没有新 Agent、Rebuffer、奖励数据库、复杂重试或工具调用次数预算。11 个受保护运行/采样/Pool/恢复源码文件及 10 个关键方法 AST 与 HEAD 相同，证明见 protected_invariants.json。

并行 CPU 测试发现一次真实基建问题：只读共享对象新增硬链接会改变 ctime/nlink，若用发布阶段的时间戳判据检查 Host 输入会误报 evidence changed while hashing。最终 Host 验证直接哈希内容，在本次同步读取内对同 inode 别名去重，最终交付重新哈希；不沿用跨验证缓存、不捕捉后忽略异常、不加重试。只读输入直接共享已签发 inode，Agent 可写源码另行复制/校验，避免再次存储全部 case 数组。原失败记录保留在 regression-04。 随后核对 Host 实际执行边界发现：旧 self_test_worker 依赖外层 Bash 的 PID/网络命名空间，Host 直接运行 CLI 缺少这层边界。用受控 localhost 监听端口实际复现 Host 网络可达后，原短跑通过控制器 SIGINT 停止并保留全部证据；最终 Host checker 经原 landlock_exec workspace jail 启动，未增加隔离服务/兜底。新增实际连接与 Host PID 不可见回归。随后用合成 canary 实际复现全量 Host 环境继承可经 /proc/self/environ 泄漏的问题；最终复用原 _tool_environment 白名单并关闭全量继承，候选的初始环境不可见 canary。两个实际子进程定向回归均通过。另将缺失 joint attachment 记录与已观测的附件矛盾分开：前者 reference_unavailable，后者 binding_error，独立缺失/矛盾/合法三态测试通过。以上均在旧控制器停止后修改，未热换已签发 Agent runtime，最终全量 297 项通过。

### 16.2 CPU 验收与耗时

最终全量 `scripts/ours/tests/test_*.py`：297 项全部通过，unittest 299.999 秒（包含发现/装载的统计 300.603 秒），skipped=0；相关源码前后摘要一致。修改前 270 项通过、146.868 秒。测试覆盖范围、必要 A12 fixture/确定性/Host 交付检查增加，因此不能把整套回归墙钟之比称作运行架构加速或退化。此前 291/294/295/296 项全量通过的记录及中途失败均保留，不改旧日志。

T01–T24、T27–T29 主要落在 test_codex_optimization、原 test_a12_critic_self_test/test_reference_boundaries/test_effect_intervals/test_problem_evolution；T25 沿 Pool 原子/locked/自主维护和多任务 barrier 用例；T26 沿 test_current_protocol/test_stage_sessions 的一次业务 turn、原预算恢复与交付失败不修订用例。实际 CPU 子进程、隔离权限、断连、取消、MPS 故障与 owner 清理用例继续保留。故障注入的超时、非法声明和未确认清理记录不作为正常通过的进程证据。

固定同一 CPU fixture/任务语义的对照：

| 项目 | HEAD 基线 | 新版 | 解释 |
|---|---:|---:|---|
| 48 case、3 候选 A3 自测 | 49.604 秒；144 tool + 144 critic + 1 import | 3.456 秒；15 tool | 硬 smoke 与质量评分分离；正式评价仍全量。此处只测 CPU CLI，未计算模型 token。 |
| 公共/Q 工作包中位装配 | 17.341 ms | 17.734 ms | 基线已有装配优化；没有证据宣称本段变快。 |
| 六组 prepare 累计 | 4.842 秒 | 4.891 秒 | 每组相同 11 次尝试、8 有效、3 InputUnavailable；完整来源/seed/输入/排除/score/score_q 一致。 |

同一 fixture 的 global/方向 Rebuffer 选择完全一致；新 helper/schema revision 导致 case ID 可以变化，不宣称跨版本 hash 一致。完整原始指标、对照脚本、数据及来源版本在 performance/（最终对照 comparison-final.json），所有产物均位于上述 `/data-training/lyt/outputs/` 实验目录，项目 outputs 未创建。当前没有模型 token 节省结论；费用沿 §1.4。

### 16.3 不同结构任务的真实短跑（已完成）

实验父目录：`/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/`。使用 task_15（橙色杯子入已打开柜子，与 task_12 开门结构不同）、原 ASPIRE 完成 Fix、max_inner=1、max_outer=1；GPU [3,6]、每卡三 worker；保留 12 开发 / 12 validation / 24 held-out 和原冻结选择。模型/提供方/上下文及压缩阈值、3000 秒 Agent 阶段预算、真实执行期限均未更改。复用明确选择的 Codex 0.170.0，模型配置和三个视觉服务预检通过；预检不是 GPU/模型流程验收。

首个 `real-task15-short` 于 19:52:09 启动，467 个启动源码冻结，source_manifest_sha256=e87a80b16b9e08106164d95d9f1d38dffafac02027e6fd24851bbb761b0ee2c7。W0 完成 12 条可信真实执行、2/12 成功，全部 trial 停止确认。A12 期间因上述 Host checker 外层隔离遗漏主动停止，未执行任何 Host checker，未验收 A12/A3/A4/A5；原 owner 已退出、两个私有 MPS stopped=true，原停止记录见 launch/cancel_cleanup_proof.json，不冒称全流程通过。原实验源码运行期间未热改。

`real-task15-isolation-v2` 于 20:20:50 独立启动，初始 source_manifest_sha256=9afc3583bda7aa591b298bd48496661fd5b3a4352f587a2f84a3b11bf672997e。W0 已完成六条可信结果（1/6 成功），环境/缺证据分类修复前在任何 Agent 签发前停止。原 --resume 只记录源码修复、不重置任务/预算；第二次恢复因原服务 whole-tree stop unconfirmed 明确失败。八条原生 supervisor 终态中三条停止未确认保持原文，即使核对的 49 个 owner 已无存活、四份私有 MPS cleanup stopped=true，也未越过原恢复门槛或伪造可信终态。该目录不再继续。另一个 `real-task15-final` 启动器提前初始化输出目录，触发原防覆盖检查；零执行/模型 job，保留失败日志，已修正外部启动器，不改 benchmark 防护。

最终独立验收目录 `real-task15-acceptance` 于 20:52:58 启动，controller owner PID=372675/start=1393985088，冻结 467 文件，source_manifest_sha256=b970edd19b0b2db307d8c90ef6e0d69a511890b51169c5c57950030af71acd75。原协议、种子数、模型/阶段预算和 GPU worker 分配不变；本次 W0 已完成 12 条可信真实执行、1/12 成功，未出现 UNKNOWN；A12 已合法交付一个 perception 问题，阶段 818.643 秒、零重连，48 个 quality case 全量冻结；三次 Host 自测中前两次 fixture 声明错误被拒，最终当前字节通过。A3 阶段 199.252 秒，三个新候选各同五 case 的 Host 硬 smoke 共 15 次 tool、零 critic；正式 scorer 另完整执行 144 tool+144 critic，Top1 48/48 READY、score_q=1000000，以 READY 收束。A4 用 626.132 秒交付三个完整程序，一次批量 Host 程序契约/隔离导入检查通过，阶段零重连；三个程序均完成十二个开发 seed，成功数 1/12、0/12、1/12，W0 为 1/12；本轮共 48 条可信开发记录、零 UNKNOWN。正式波次保留原 incumbent 为赢家；410 次生成工具调用均正常返回，410 条 output_quality 全 pass，无 checker_error；该问题未声明 execution_effect，按 not_requested 处理，不解释为物理成功。A5 用 74.898 秒、一次 Host 格式检查、零重连发布 add trial_w01_p01，无 remove/replace，真实验证后维护和原冻结别名机制已运行。freeze initial=final=554bdcea2eb2d28eaf538e0c4b159fe06900c27752114c721bcb40a444029c1a，已完成原全部 12 validation / 24 held-out seed，分别成功 2/12、2/24。当前运行控制器 complete、returncode=0，墙钟 6659.915 秒；84 条实际执行全部可信、零 UNKNOWN。最终核对 1471 个完整 owner 身份均无匹配存活，735 份 supervisor 终态 process_tree_stopped 全为 true，两份私有 MPS cleanup 均 stopped=true，原 stop_scope 证据完整，无按 PID 消失升级终态。A5 自写 notes 中有一处 3/36 的分子笔误，Host 表及同段 2 success/34 failure 正确；原件保留，报告按实际 2/36 统计，不把 Agent 判断升级成测量事实，必须以后续原终态和 owner 证明结算。此前中断的 A12 原生响应另列消耗，不算最终验收阶段。GPU 有其他用户负载，未终止/移动其他任务；冷启动 CUDA/Curobo 编译单列，不增 watchdog，本次墙钟不能作为独占资源性能结论。


### 16.4 最终交付与验收边界

实际差异与完整数据：[代码 diff](/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/implementation.diff)、[验收报告](/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/validation_report.html)、[T01–T29 对照](/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/acceptance_matrix.csv)、[实际检查账本](/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/actual_acceptance_ledger.json)、[真实 owner 证明](/data-training/lyt/outputs/ours_codex_optimization_20261204_184707/real_owner_proof.json)。没有整文件删除，deleted_files.json=[]；本轮源文件差异、四个新增文件、日志、源快照与原生会话均保留，未提交或改写 HEAD。

模型计量沿 §1.4，从原生 JSONL 按 response_id 去重；当前验收实验与先前中断的 14 条响应另列，未将本助手会话、视觉服务或共享 Fix 费用混入。

| 角色 | 原阶段用时/秒 | 模型响应 | 自动压缩 | 输入 token | 命中输入 | 输出 token | 总 token |
|---|---:|---:|---:|---:|---:|---:|---:|
| A12 | 818.643 | 96 | 2 | 5,667,621 | 5,276,928 | 92,886 | 5,760,507 |
| A3 | 199.252 | 38 | 0 | 1,573,935 | 1,511,168 | 24,540 | 1,598,475 |
| A4 | 626.132 | 109 | 2 | 5,918,549 | 5,501,952 | 77,758 | 5,996,307 |
| A5 | 74.898 | 31 | 0 | 775,447 | 736,640 | 7,340 | 782,787 |

合计 274 条模型响应、4 次压缩、14,138,076 token；原阶段预算实际用时累计 1718.925 秒。reasoning 112,298 已包含在输出 202,524 内，不重复相加。逐工具原文位置、输出 UTF-8 字节及真实区间另存 CSV/JSON；工具输出字节不能换成精确工具 token，阶段扣除工具区间后的剩余也不当作纯模型计算时间。不同任务结构、问题数量、程序改动与共享 GPU 负载均未受控，不把与历史 task_12 的数值差当架构降耗百分比。

本次能确认四阶段交付、可信检查、固定 smoke 与全量评分分离、Top1/READY、真实开发波次、分层 A5 证据、自主维护、原最终选择和正常清理均实际运行。三个新程序没有提高开发成功数，最终保留初始程序；410/410 output_quality 只证明所声明几何紧凑性判据，不证明物体身份、物理抓取/插入或因果收益。未声明 execution_effect，故真实 GPU 的 execution-effect before/after、拒绝/缺证据分支、多内轮早停及生成工具随最终程序进入独立集的冻结绑定未在本短跑覆盖，相关 CPU 回归通过；不强选较差程序或改 critic 来补造覆盖。§3.3 两项方法决议仍待定。

分析脚本曾漏扫 final/validation、final/heldout 独立 ExecutionCache，已修正为完整三阶段读取，原监控快照与 monitoring_correction.json 保留；未改变原实验、seed、评分或执行。A5 notes 的 3/36 分子笔误仍保留为 Agent 自写判断，Host 表、CSV 与报告按真实 2/36 统计。此前 v2 的未确认停止仍维持恢复拒绝，不用当前成功覆盖旧失败。

最终交付核对 31 项全部通过，见 delivery_verification.json；复核使用原 lyt_isaac50 Python 3.11 及原 Host job 记录的 ROBOLAB_NATIVE_LS，不能用缺包/缺工具身份的分析环境替代。运行原件、停止证明和源版本未改写，原阶段预算未续期。


### 16.5 task_15 v6 独立实验分析包

用户要求参照 task_12 v5 报告文件集另建目录。本次完整报告为 [task_15 v6 实验与分析报告](/home/lyt/benchmark_new/My_Project/ours_task15_v6_i1_o1_2gpu3workers_run_report_20261204/report.html)，[原生工具取证](/home/lyt/benchmark_new/My_Project/ours_task15_v6_i1_o1_2gpu3workers_run_report_20261204/codex_tool_forensics/report.html) 与同目录 report_bundle.zip 分别提供可检索页面、CSV/JSON、图表、冻结小型源码/packet/Host快照、case输入与候选输出/测量载荷、原始媒体索引及校验。按用户随后明确要求，已将此分析包从输出盘移到项目根目录；原始实验日志、模型会话、视频和缓存仍位于输出盘。未新增 CPU/GPU/模型运行。

主表限定 real-task15-acceptance 的 84 条可信执行和 274 条原生响应。额外原生取证确认 Host self_test 六次之外还有 CLI 诊断尝试六次，按权威/非权威分别计量；A4 的 bytecode 布局错误、重复输出目录错误与 echo/tail 掩盖退出码现象保留，不把 shell rc=0 当作检查通过。同一 task_15 的历史 ASPIRE 673 条原生响应已按原逻辑 turn 对账，逐外轮与独立收尾另列；版本/工作量不同，只作描述性消耗对照。费用仍统一沿 §1.4。

## 17. 2026-12-05 v6 后续优化：冻结 I/O、配对 Critic 与可读简报

### 17.1 实施边界与版本

基线 HEAD 为 be603e8fcc041c78846cbfa8c894d77ea8e40e12，开始时 tracked 工作区干净。用户任务书全文与修改前规范存于 `/data-training/lyt/outputs/ours_v6_followup_20261205_003712/`。新协议为 ours-tool-pool-v6-frozen-io-metric-pairs；配置、模板、loader 与验收同步更新，旧阶段/旧缺合同版本明确要求原运行时，不补默认字段冒称新协议验收。

沿用 A12→A3→A4→真实执行→A5，原每外轮一次 A12/1–3 问题、三新候选/固定五 smoke/最多三内轮/Top1/READY、原 Q/Rebuffer/full-context→case 来源、完整程序任务成功优先和真实执行后 Agent 自主维护。模型、上下文、阶段预算、seed、最终选择、恢复/owner/MPS 规则不变。没有新 Agent、重试层、评分数据库、质量入池阈值或后终态修复会话。

### 17.2 最终实现

| 范围 | 改动及依据 |
|---|---|
| I/O 与冻结 | target 必交完整 input_schema/描述/output_handling；标准 canonical codec/JSON Schema 全项验证。preparer 错误/非法结构明确失败；合法负例不通过过滤制造高分。合同随 preparation→problem_state/epoch→artifact→Builder/runtime 传递。真实显式输入与 preparer 两路统一验证，输出亦按同一冻结分支检查。 |
| Critic | 显式 metrics 区分必要 gate、ranking 和 diagnostic；共享有限数值比较核对 READY/effect。输出 fixtures 的 pair_id 绑定相同输入/context/reference/参数、不同输出，仅同对排序；记录独立答案来源并保留机械证明的局限。gate 覆盖满足/边界/越界/缺失，硬合同负例明确 contract_error。event 不再要求 dummy case。 |
| 凭证 | Host 当前问题 material_files/参考闭包加稳定公共依赖，源码仅当前 problem 子树，元数据仅当前 entry；实际哈希也按此集合读取。无关新问题不使旧凭证失效，自身源码/helper/schema/input/reference 变化仍失效。全局清单在最终统一验证，不自动重测所有问题。 |
| 材料与简报 | 同一事实对象渲染机器 JSON、分角色 brief 与 reader；先材料/brief、后 prompt/capability。初始提示直接注入 brief 一次，续跑保持原签发版本。A3 学习材料保留完整授权公共 cases/失败证据/依赖/反馈，但撤销可执行 critic、私有 reference 与评分器默认发布；其他阶段同样按职责发布。 |
| Reader | case_data 纯加载与执行器解耦；A3 无 private API。批量 sections/alias/registered source+qualified function；A12 prepared section按 problem_id 查询。20k 展示限额、完整逻辑记录/数组块分页、可校验版本/进展、完整多行导出；schema 列表不做数据预览截断，full 原值导出和显示完成分开。Bash 30k 保护未扩大。 |
| 自测与错误 | 正常统一 native Host self_test，Host 注入同一受信运行库；运维 CLI 默认唯一 attempt、既存目录和初始化异常结构化失败，不覆盖结果。短错误含 fixture_id/行/字段/预期实际值及 Agent 可读 details_file，详情结构为 summary/details。检查真实 returncode/JSON，不以 echo/tail 代表通过。 |
| 统计 | usable_output_rate 改名 hard_contract_pass_rate；未声明任务可用性则未定义。A5 沿 Host 数字和精确不可变版本解释 runtime/output_quality/execution_effect/task outcome，未请求、未知与失败分开。 |

### 17.3 CPU 验收与固定对照

同部署 Python 3.11、原 native GNU ls，HOME/TMPDIR/XDG/测试 scratch 均在本次数据盘目录。基线 297 项通过（含发现/装载 296.365 秒）；初版 312 项通过（unittest 319.966 秒，含发现/装载 321.140 秒）；最终代码全量 **314 项通过**（unittest 318.051 秒，含发现/装载 319.184 秒），没有跳过。新增 17 项通用测试覆盖真实 workspace_tools 传输、四角色简报及 system 身份、长 schema/enum 与原值导出、非有限/复数原始观测、A12 诊断路径、限定符号查询、深层/第九项输入、同 case 伪 critic、gate/字段/边界、零 worker 静态定位、跨问题检查不重测、两路真实 runtime 输入、候选隔离和 CLI 无覆盖/无 bytecode。已有隔离/回放/多内轮/共同分母/Top1/恢复/完整任务/owner/MPS 用例保留。

原始日志为 logs/baseline.log、logs/regression_final.log、logs/regression_release.log；开发中失败与后续定向日志均保留。regression_release 为最终运行库版本的全量检查，不把模拟模型/物理分支当真实模型/GPU 通过。

固定 CPU 比较复用原 benchmark_r2_cpu.py、相同 immutable fixture、部署环境与实际隔离进程。`performance/comparison.json`：经验选择、准备来源/seed/输入/排除/分数一致；六组 prepare 累计 5.662837→5.662163 秒；包装配中位数 18.491→31.287 ms，逻辑材料均 698392 bytes。没有观察到包装配提速；新增严格合同验证的代价和运行波动均在数值中，不将差异归因于单一因素。

凭证微基准为三问题各 48 条 32KiB 记录加共同材料，交替各 20 次：旧绑定读取 148 输入文件/4,761,106 bytes，新绑定读取 50 文件/1,608,890 bytes；中位数 16.160→10.670 ms。只证明绑定函数的读集合与局部耗时变化，不外推 Agent token 节省。数据见 performance/binding_comparison.json。

四份历史封存 task15 包只作不执行命令的固定展示数据，经真实 workspace_tools 查询相同 objective/results/tools：旧 A3/A4/A5 被截断，A12 该查询未超 30k；新 reader 四者均无截断、全部页内容与原事实相同，分别 3/3/4/4 页。该实验不是模型阶段回放；完整分页多于单次截断预览的耗时，不能声称已经减少模型响应/token。原报告/原始会话未改写。数据见 performance/reader_transport_comparison.csv。

### 17.4 真实短实验验收状态

新运行路径为 `/data-training/lyt/outputs/ours_v6_followup_20261205_003712/real-task15-acceptance/execution`。task_15、1 内轮/1 外轮、GPU 3/6 各 3 worker、原 12 开发/12 validation/24 held-out，Codex 0.170.0 / deepseek-flash、原 131072 上下文与 3000 秒预算。468 个运行源码在 launch/frozen_runtime 留有逐文件快照/摘要，当前实际入口为仓库。源码快照是证据，不是包含所有配置/资源的独立安装。

该初版运行以 failed 结束，墙钟 3547.296 秒。W0 十二条可信完成，1 成功/11 失败。A12、A3、A4 均在原阶段交付通过，无重连或结束后修复 turn；A12 首次自测因 lateral_offset_m/output_pointer 不一致而失败，原预算内修正后通过，短错误直接定位到 fixture 文件第 1 行。实际固定 32 条 quality case，覆盖全部十二 seed（每 seed 2–4 条），另排除 147 条不适用/输入缺失 context，其中 35 条 cloud shape() 不可用；不把这个窄杯子适用范围视为通用负例能力证明。三候选各五条 smoke、无 critic；Host 正式比较为三份各 32 条，共 96 条，硬合同均通过，每份 READY 为 26/26/25 条，按原 seed-balanced 聚合选每问题 Top1，MAX_ROUNDS 结束，没有人为调低 READY。

A4 交付两个程序：首个完成 12 条且 0 成功；第二个完成 2 条且 0 成功，另 6 条 infrastructure_error、4 条未发出。两卡各发生一次 MPS terminate_client 60 秒超时、随后 ps 30 秒超时并进入 quarantine；原 resident 服务无法取得完整停止证明，开发 wave 未完成，未执行 A5、validation、held-out 或最终赢家选择。不能把基础设施错误/未执行 seed 算作任务失败，也不能声称全流程或物理效果通过。底层 MPS 控制/驱动超时原因未证实，没有叠加重试或放宽停止判据。

逐 owner 核对 775 个原始 pid/start/boot 身份，当前匹配存活数 0；378 个 supervisor result 中仍有 6 个原始 process_tree_stopped=false，两张卡最终 MPS cleanup.stopped=true。这些记录分别保留，不能用 PID 消失将原 false 升级为清理通过，real_owner_proof.final_clean=false。

初版 A3 的原生记录发现额外本地几何估计器比较，**T11 在该真实运行失败**，虽然未取得私有参考或可执行 critic，仍违反职责。所有原始阶段保持封存。最后五个职责/展示修正在该 controller 与记录 owner 退出后安装：角色模板升为 system 指令、A3 明确禁止代理质量比较，补齐原始非有限观测和诊断路径。未热改旧运行的冻结材料/输入/critic/case；最终 468 文件与初版运行有五个运行文件差异，分别留有 source manifest。

修正后独立新 A3 回放保留同一 epoch、全部 32 case 身份、原五条 smoke、模型/上下文/预算和三候选工作量，独立会话、只借用模型网关，不重开已接受阶段。实际 23 个模型响应、一次 Host smoke 通过，工具记录未再运行候选或本地质量比较；公共点云结构/分布分析仍保留。回放未重复正式 scorer、程序开发、入池或 GPU。初版 A3 为 67 响应、输入/命中/输出 3504856/3345152/59086，预算 328.812 秒；回放为 23 响应、1057865/1017856/35671，164.546 秒。候选算法和职责/展示同时变化，这一个固定问题样本不证明通用节省率或单项改动因果收益，最终 A12/A4/A5 的真实模型职责尚未重验。

初版 A12/A3/A4 分别为 55/67/87 响应，总 token 3121325/3563942/5194341，阶段预算耗时 345.996/328.812/322.101 秒；A5 未运行，不以零成本阶段冒充交付。原生工具截断分别 0/1/0，A4 仍有 5 次跨压缩的已验证完整文件重读；不能宣称全部探索和重复读取已经消失。首次可静态识别的提交 Python 写入发生在响应 25/40/69，回放 A3 为 14；此前输入/输出用量分列在 agent_stages.csv，工具输出只计精确 UTF-8 bytes，不能冒称精确上下文 token。

第一次启动误在不完整源码快照运行，配置解析即失败，未派发模型/GPU；独立保留 real-task15-short/launch 的日志及 owner 退出证明，不计入当前运行结果。回放首次缺少 Host dependency_lock 的预检失败同样发生在模型派发前，单独保留 preflight_01；正式回放是一次独立会话。基准第一次 source overlay 缺父包初始化文件，实际加载当前代码，已保留为 invalid_source_overlay 并从对照排除；修正后基线/当前分别按各自模块运行。

### 17.5 交付文件与未解决项

数据根目录 `/data-training/lyt/outputs/ours_v6_followup_20261205_003712/`：acceptance_report.html / acceptance_report.json、T01–T24 acceptance_matrix.csv、agent_stages.csv、formal_candidates.csv、physical_*_partial.csv、host_checks.json、real_owner_proof.json、两份 model_evidence/codex_tool_forensics 的逐响应/工具/重复读取/压缩及输出大小表。完整实际差异在 changes.patch，逐文件摘要及删除/归档清单单列；原任务书完整归档并按 SHA 核对，从工作区移出，未新增竞争性设计 Markdown。tracked 文件未整文件删除，原 case 读取函数移至 case_data、提示中的旧矛盾路径被替换。

尚未解决/验收：MPS 控制超时根因及完整真机流程；最终 A12/A4/A5 模型职责；多任务真实效果、A5 入池与独立评测；跨压缩重读和剩余框架探索的普遍消失；任意 critic/目标/独立参考数学与物理正确性。CPU 和单阶段模型回放的通过不能覆盖这些结论。原有 §3.3 待定方法未作决策。

### 17.6 用户要求的独立真机重试与工作区报告（2026-12-05）

用户明确要求再次运行，使用最终 CPU 验收代码新建 `/data-training/lyt/outputs/ours_task15_v6_followup_rerun01_i1_o1_2gpu3workers_20261205_143226/`，不恢复已结束阶段。启动时 468 文件逐项匹配 release_runtime_source_manifest；GPU 3/6 各 3 worker、1 内轮/1 外轮、原 Fix、种子、模型、131072 上下文和预算保持。SAM3、Contact-GraspNet、Molmo 健康检查通过；两卡有其他用户 CUDA 负载，已记录显存和进程清单，未停止或修改外部任务，不将耗时作为独占性能对照。

本次 controller PID 3013936，运行 1014.557 秒后 failed。W0 首批六个 seed 均到达 policy_execution_finished，实际策略活动 174.085–257.186 秒；Isaac 冷启动 533.222–573.007 秒。六条都在策略结束约 120.001 秒后触发现有结果收尾期限，尚未取得完整 trial_finish。后台采证仍处于冻结网格矩阵变换或 NPZ 压缩/写出，随后强制 MPS terminate_client 及 ps 超时。没有进入 A12/A3/A4/A5，原生 Agent 响应与 token 为零；这不是零成本完成阶段。六条为 infrastructure_error/未知，不可将底层任务输出当作可信完成或六次任务失败。

复查初版失败日志也发现最早两条在 policy_execution_finished 后约 120 秒触发收尾期限，MPS 退役超时发生在后。因此，原先仅根据最终异常描述为“MPS 中断”遗漏了更早的采证收尾超时；完整事件对照见本次 failure_timeline.csv / failure_analysis.json。materialize_surface 第 311 行是 NumPy 对已冻结点数组的矩阵变换，并非再次读取 USD 场景；单次 Python 栈不能证明 USD 跨线程访问错误、死锁或具体慢因。序列化变慢与 MPS 退役卡住的底层原因仍未完成定位。未调整 120 秒收尾期限、策略时限、证据字节配额、采样或清理证明，也未加自动重试。

本次核对 19 个原始 owner 身份，匹配存活为 0；6 个 supervisor 原始停止凭证仍 false，两卡 MPS cleanup.stopped=true，final_clean=false。原始日志、会话、视频、缓存均留在数据盘，不修改两次运行的冻结事实和判定。

按用户明确要求，仿照既有 task15 报告结构发布两份工作区分析副本：

- [初版后续优化运行报告](ours_task15_v6_followup_i1_o1_2gpu3workers_partial_run_report_20261205/report.html)：主运行、独立 A3 回放、token/工具取证、32 case/96 评分、真实执行、CPU/性能和选定原始分析输入；回放单列，不并入主运行账本。
- [本次独立重试报告](ours_task15_v6_followup_rerun01_i1_o1_2gpu3workers_failed_run_report_20261205/report.html)：W0 六条未知、零 Agent 派发、MPS/owner 原证据、失败时间线和未执行范围。

两份均提供 CSV/JSON、analysis_inputs、来源 SHA256、离线验证结果及 report_bundle.zip，分别明确 partial/failed。离线校验仅证明表格、字节、计量代数和链接一致，不替代 GPU/模型验收；项目 outputs/ 仍为空，未建兼容软链接。没有新增竞争性方法 Markdown。

## 18. 采证收尾、数值线程合同与原生退役根因修复（2026-12-05，goal 执行中）

用户要求从根源修复并完成单任务全流程，已创建 active goal；保留已有全部 v6 代码与已通过修复，不回滚后续有效修改。本次数据根目录 `/data-training/lyt/outputs/ours_task15_evidence_cleanup_fix_20261205_150638/`，修改前源码/规范、原工作区 diff、SDK 源码摘要、离线性能样本及回归日志均独立保存。旧失败运行、false 停止收据和既有报告不改写。

### 18.1 根因证据与适用范围

安装中的 Isaac Sim 5 SimulationApp 默认 limit_cpu_threads=32，并在加载扩展前重写 OPENBLAS_NUM_THREADS/PXR_WORK_THREAD_LIMIT。旧外层虽声明 BLAS=1、Kit/TBB=4，构造期间数值库仍可能按 SDK 的 32 线程环境初始化；仅追加 Kit argv 不控制 BLAS。SDK 完整代码和 SHA 见 sdk_source/ 与 sdk_startup_source_evidence.json。这是明确的启动合同覆盖，不以栈中 NumPy 运算冒称 USD 跨线程读或已经证明死锁。

失败采证中同一大网格结果大量重复：已写出的六 seed 子集中，大网格记录数为 10/34/41/123/0/30，独立大数组归档仅 1/4/4/10/0/3。旧流程虽复用压缩归档，仍先重复计算世界顶点、范围并散列大数组。原相邻四记录批次及捕获顺序继续保留，本次不叠加新调度器。优先消除相同不可变网格/变换的重复数值工作，并防止散列 memo 保留每个旧姿态的完整大数组。

另一个顺序问题是 close(force=True) 直接对活跃 Kit 上下文调用 MPS terminate_client，绕过原 native owner 的正常关闭机会。现先由原进程接收 SIGINT、使用原 10 秒 communicate 等待，未退出才进入原严格 MPS 退役/强杀。CPU 故障注入保留原退役失败与资源句柄，不把关闭请求当作停止证明。首次新运行表明该顺序本身不能解除已阻塞的 USD 法线转换，真实 GPU 清理仍须最终重跑实测。

### 18.2 最终代码与 CPU/字节对照

七个运行文件：shared evaluate.py / persistent_evaluate.py 使用 runtime_setup.evaluation_app_startup；FactRecorder 调用后端时传入既有 array_cache；backend 为 owned immutable mesh 保存最近一个精确变换结果；output 的不可变数组散列身份采用 weakref；ResidentReplayExecutor 的强制关闭先交给原 owner。没有新 Agent、DB、Rebuffer、采证格式或恢复层。原活动策略 300 秒、结果收尾 120 秒、MPS 查询/退役 30/60 秒、阶段 3000 秒，以及字节配额、采样、Case 与评分规则均保持。

新增 7 项 CPU 回归：精确几何复用/变换失效/逐边界 stamp、可变或借用数组禁止复用、散列 memo 不保留旧大数组；SDK 构造及异常后线程合同、原生中断先关闭、超时仍需原 MPS 退役、退役失败保留原资源。定向 46 项通过，unittest 8.774 秒；该版全量 **321 项通过、无跳过**，unittest 315.300 秒（含装载 316.455 秒）。日志为 logs/native_start_stop.log、logs/regression_fixed.log。

固定真实大网格 CPU 样本含 748842 顶点：同为 BLAS=1 的 2560 条/64 网格，原源码 9.065 秒、修复 5.259 秒，均接受全部 2560 条、唯一文件 14713500 bytes；逐条 reading JSON 和数组归档 SHA 完全一致。按 SDK 的 BLAS=32 场景复现 640 条/16 网格耗时 13.018 秒，最终 BLAS=1/复用路径 4.569 秒，均为 14098164 bytes。前者隔离同线程设置下的重复工作，后者同时改变数值线程与复用；都是 CPU 诊断，不是完整 GPU 性能收益或泛化节省率。profile_evidence.py、profiles/*.json 与 profile_parity.json 保留原输入摘要与实际源码选择。

### 18.3 首次修复版真机复现（已失败并封存）

运行目录：`task15_full_fixed_20261205_152329/execution`，controller PID 3400907；task15、GPU 3/6 各 3 worker、1 内轮/1 外轮，原 Fix/12 开发/12 validation/24 held-out，模型/上下文/预算不变。468 运行文件逐项冻结，健康检查通过，GPU 外部负载另存；不做独占性能声称。六个实际 Kit 启动日志的 native threadCount/maxThreadCount 都为 4，没有旧 32 线程项，见 kit_thread_contract_proof.json。

本次实际运行 869.887 秒后 failed，六条均为 infrastructure_error、零可信 trial_finish、零 Agent 派发。五条在 policy_execution_finished 后触发 120 秒期限，另一条触发取消后的收尾期限。两个 MPS cleanup.stopped=true；19 个原始 owner 当前匹配存活为零，但六个 supervisor 中四个原始 process_tree_stopped=false，final_clean=false，旧凭证保持。线程与几何复用的 CPU 优化没有解决全部真机问题，不能以 321 项 CPU 通过替代此结论。

### 18.4 提前复制尝试与第二次真机复现（已停止并封存）

第一次新运行失败前使用只读 py-spy 取证，四个采证线程在多次采样中停于 materialize_surface 第 337 行 np.asarray(normals, dtype=float)，locals 明确为 Vec3fArray；主线程等候编码 Future/线程结束。普通 Python 栈及 locals 保存在该运行 diagnostics/。native C++ 栈采集 15 秒超时，没有取得原生栈；不据此宣称已证明具体 C++ 锁循环。脱离 Kit 的小型 USD 并行转换探针通过，也不宣称所有 VtArray 都会阻塞。先前纯 NumPy CPU 样本遗漏真实 USD 法线转换，这是验收覆盖缺口。

修正 _mesh 的采样边界：法线按原 float64、hole indices 按原 int64 在原采样线程复制为 owned readonly 数组，保留 None/空形状和每个边界原值；后台 materialize_surface 只处理 NumPy，不再触发 Vt 的 buffer 导出。没有重读场景、缓存动态法线、改变 before/after stamp、采样、配额或格式。新增两项 CPU 用例使用严格线程归属的数组对象，覆盖原线程转换、外部数据后续变化、非空 hole indices、空/缺失法线以及八条真实并行编码。定向回归通过；该版全量 **323 项通过、无跳过**，unittest 313.935 秒（含装载 315.070 秒），日志 logs/regression_detached.log。另用本机安装中的真实 Vt.Vec3fArray / IntArray 调用相同采样/八条并行编码流程，源数组后续变化不影响已冻结果，空法线形状仍 (0,3)；748842 法线复制约 0.003388 秒。该 CPU 检查未启动 SimulationApp，不冒充活跃 Kit 的复现或 GPU 验收。

最终数值路径固定 2560 条采证耗时 5.362 秒，全部接受、14713500 bytes，与原基线每条 reading JSON 和 NPZ 归档 SHA 相同；原 9.065 秒、第一版 5.259 秒分别保留，不覆盖基准。该比较输入已是 NumPy，不能用来证明修复了 Kit 内的 Vt 转换阻塞。

新的独立真机目录 `task15_full_detached_20261205_154512/execution`、controller PID 3508686，仍为 task15、GPU 3/6 各 3 worker、1 内轮/1 外轮和原 Fix/种子/模型/预算，启动时 468 运行文件冻结。该次仍未通过：一条可信完成（0 成功），五条 infrastructure_error，另已发出的一个 seed 无 terminal response；未派发 Agent。可信条目 capture_seconds=206.618、materialize_save_seconds=92.937，33 份 748842×3 的法线数值 SHA 全部相同。四个活跃 native 的 OpenBLAS 导出全局量经只读 proc mem 检查均为 1，说明线程合同已生效，但不足以解决重复转换。


### 18.5 原 owner 串行转换与精确值复用

第二次运行表明，移动线程本身不等于消除重复转换；提前逐边界复制还背离原 shared COW 的 pending-memory 设计。本次替换该尝试，恢复 _mesh 采样时保存原 SDK COW 值，仅在 finalize 的原相邻批次前，由原 owner 调用 detach_surface。只在既有 array_cache 内，每个 mesh/字段保存最后一个精确相同的冻结值及 owned readonly NumPy 结果，动态值变化即重新转换；后台只执行数值重建/校验/归档。保留原捕获顺序、四条批次、原 COW pending memory 计量、字节配额、stamp/来源和单条失败记录；没有新的 pipeline 阶段、Rebuffer、数据库或兼容层。原 120 秒收尾等期限保持。

定向检查通过，补充精确值复用/最小浮点变化失效/独立转换失败用例；最终全量 **324 项通过、无跳过**，unittest 321.609 秒，含装载 322.754 秒（logs/regression_serial_frontend.log）。实际安装 USD 的 CPU 集成检查中，八条并行编码保留源 COW 值；33 份 748842×3 的真实 Vt.Vec3fArray 仅执行一次数值转换，前处理共 0.144782 秒，复用的 owned 数组为 17972208 bytes。该数据不是活跃 Kit 或 GPU 全流程证明。

第二次运行在五条基础设施失败已确定后，通过原 controller SIGINT 取消，实际记录 interrupted、墙钟 1279.288 秒。取证中部分 native debugger 暂停过选定 owner，已核对身份并 SIGCONT 恢复，因此该轮耗时只作诊断、不作性能验收。十九个原始 owner 当前匹配存活零；四个原始 supervisor 停止凭证仍 false，一张卡 MPS 原 cleanup=false（同 cgroup 一个仍活跃进程的 environ 不可读取），另一张为 true。未忽略权限错误或降低停止判据；controller/记录 owner 退出后，仍使用原服务记录、原 GPU 锁及严格 _stop_service 再次核查，确认无剩余服务进程后仅释放其全局 owner 记录，另存 original_service_retirement_after_exit.json；原 cleanup=false 及其 SHA 完全保留，final_clean 仍 false。新的完整运行须独立取得全部原始停止证明。

最终数值实现对原同一大网格固定样本的 2560 条采证耗时 3.056 秒，全部接受、14713500 bytes，逐条 JSON 和 NPZ 归档 SHA 与原基线相同（profiles/serial_frontend_profile_parity.json）。这是已经脱离 SDK 的数值样本，与实际 Vt COW 前处理探针分列，不外推 GPU/模型提速比例。

第三次独立真机运行：`task15_full_serial_usd_20261205_161639/execution`，controller PID 3768270，仍使用原 task15、GPU 3/6 各 3 worker、1 内轮/1 外轮、原 Fix/种子/模型/上下文/预算；468 文件冻结。该轮 W0、Agent 进展及原始停止证明见 §18.6；其后为独立运行，前两次运行不恢复、不补签。


### 18.6 宿主 unknown 自测一致性与全流程重验

第三轮采证修复运行的 W0 十二条全部可信完成，2 成功/10 失败，零基础设施错误；capture 11.349–19.129 秒（中位数 15.860），编码 12.932–27.442 秒（中位数 17.322）。六个原生 owner 的 OpenBLAS 导出全局量只读实测均为 1；Kit 启动上限均为 4。本轮没有暂停式 native 调试。

后续 A12 的 fx10_effect_pass 反复报缺 lateral_offset_m，但其事件声明的 cup_visible_center 不可用，Host 实际未调用 check_effect。根因是 self_test 先构造前置条件不满足的 unknown/空 measurements，随后仍执行必需 metrics 校验，掩盖了真正的 fixture 预期 pass 与实际 unknown 差异；真实 effects.py 在同样条件直接保留 unknown 并跳过 checker/指标校验。新的两个 CPU 回归在原代码复现缺参考、未到检查点两支错误，另验证实际执行的 checker 自身 unknown 仍需遵守 missing:error，修复后通过。

修复只对齐自测与原真实执行：保留全部现有前置条件和参考可用性决议；只有真正调用 checker 时校验其 metrics；独立状态预期不一致复用现有 FixtureError，给出 expected/actual、pointer 和未满足前置条件；所有事件都未能执行 checker 时记 not_tested。同步 A12 提示解释事件前置条件。没有让缺参考变 pass、没有改变 optional/必要参考方法，也没有调整 §3.3 待定决议。开始全量回归，配置、Case、critic 科学语义与原预算不改。

为避免热改冻结运行，已通过原 controller 取消第三轮。实际 A12 最终在 1097.296 秒内交付通过（10 次自测、1 次通过）；随后 A3 已启动、累计 74.629 秒后被取消，不能声称 A3 完成。原冻结材料和交付不重开、不修写。全树核对 490 个记录 owner，匹配存活零；244 个原 Supervisor 停止收据全部 true，两张卡 MPS cleanup 均 true，停止各层均已确认。real_owner_proof.final_clean 仍为 false，因为该字段还要求完整实验 complete；此轮为 interrupted，不把停止通过误写为全流程通过。

上述第三轮 A12 的最终通过收据同时声明未覆盖 grasp_pose_ready 的独立事件 fixture 和 quality 分类 fixture；34 条 quality case 的准备/合同通过，不将其扩写为事件 checker 已测。全部原始收据与 181 响应/204 工具操作的原生离线取证保存，三个 compaction 单列，未并入后续主运行。

最终修复版全量 **326 项通过、无跳过**，unittest 328.007 秒（含装载 329.153 秒），日志 logs/regression_host_unknown.log；修复前定向回归在两种 Host 前置条件下失败，修复后两个新增用例通过，实际 checker unknown 的缺指标错误仍被拒绝。最终独立全流程位于 `task15_full_host_unknown_fix_20261205_170415/execution`，controller PID 20640；468 文件冻结，原两卡各三 worker、1 内轮/1 外轮、Fix/种子/模型和预算保持。该轮收尾故障与实际停止证明见 §18.7；未完成最终评测，不能宣称全流程通过。

### 18.7 静态数组压缩复用与独立重验

第四轮最终为 interrupted、1097.115 秒。实际派发 14 个 attempt，10 条可信（1 成功）、2 条基础设施错误、2 条无 terminal；未进入 Agent 阶段。收尾慢时只读采样定位到 zlib 压缩；原 NPZ 成员统计表明姿态改变后静态法线、拓扑等约 7MB 压缩结果也被重算，唯一归档总量仍低于原配额。31 个原 owner 匹配存活零，12 个原 supervisor 停止凭证及两卡 MPS cleanup 全部 true；原运行非 complete，所以 final_clean 仍 false。失败、不完整收据及原绑定不改写。

从根源减少重复编码，在原 finalize 缓存内按精确数组内容复用 deflate 流，数学计算和完整 NPZ 格式保持不变，细节见 §4。新增三项 CPU 回归覆盖大端/Fortran/结构化 Unicode 数组与变化姿态的逐字节标准 NPZ 一致性、可变 base 的只读视图失效、弱引用释放与过期压缩数据清除。最终全量 **329 项通过、无跳过**，unittest 324.134 秒（含装载 325.263 秒），logs/regression_array_members.log。

固定原大网格、12 个不同姿态/480 条采证的对照中，修复前后墙钟 25.152→8.299 秒，实际 deflate 输入 599088176→247624624 bytes、206→96 次调用；480 条全部接受、唯一保存 166887895 bytes 相同，每条 reading JSON 和 NPZ SHA 全部相同（profiles/array_members_parity.json）。两侧使用同一数值前处理和输入，仅替换压缩写入函数；这仍是 CPU 固定数据对照，不能外推共享 GPU 或模型耗时比例。

第五轮独立全流程为 `task15_full_array_memo_fix_20261205_173536/execution`，controller PID 306312，468 运行文件冻结；task15、GPU 3/6 各 3 worker、1 内轮/1 外轮、原 Fix/seed/模型/上下文/预算保持。该轮后来中断，详情见 §18.8；此前实验均独立封存、不恢复或补签。

### 18.8 SDK 信号所有权与复用 resident 的收尾定位（进行中）

第五轮 W0 十二条可信、3 成功/9 失败，编码中位数 10.067 秒、最大 20.501 秒；A12 435.052 秒且首次自测通过，A3 88.243 秒且首次自测通过。原 48 条 quality case、固定五 smoke、三候选/144 条正式评分、唯一 Top1 和 READY 实际运行。A4 413.026 秒交付四个完整程序，四次自测中三次通过；首次在尚未创建 submission 时正确返回交付合同错误。

进入真实开发 wave 后，第一个程序七条可信完成但任务未成功，22 次以上生成工具调用已正常返回；seed 11 的编码耗时 65.254 秒仍在原期限内。随后 seed 7/8/10 等在策略结束后触发原 120 秒结果期限，现场有 world_geometry/数组归约栈及 Future 等待；原数值库全局量仍为 1、未见 native swap。最终共 25 个 attempt：19 可信（其中 W0 的 3 成功）、4 基础设施错误、2 缺 terminal。未进入 A5、validation 或 held-out。原已打印的任务结果不能替代缺失的可信停止/采证收据。

原 controller 取消后 status=interrupted，墙钟 2946.640 秒。726 个原 owner 匹配存活零，355 个原 supervisor 收据中 5 个仍未确认停止；两卡 MPS 最终恢复/清理成功，先前退役失败凭证保留为 recovered 历史文件。保持 final_clean=false，不能以当前无进程或最终 MPS 成功补签旧失败。223 模型响应/253 工具调用、4 次 compaction 的原生取证独立封存。

只读现场同时确认 SDK 的 SIGINT 直接卸载插件、SIGTERM 回调递归进入 SimulationApp.close，跳过原 evaluator 的 writer/采证顺序。运行库改为在 AppLauncher 构造成功或失败后恢复原 SIGINT/SIGTERM 处理者；定向 CPU 回归检查实际 SIGINT 再次产生原 KeyboardInterrupt，原 owner 收尾和 MPS 严格失败留存测试通过。随后全量 **329 项通过、无跳过**，unittest 340.569 秒（含装载 341.688 秒），logs/regression_signal_ownership.log。真实执行收尾仍未验收，未将信号修复等同于采证计算阻塞已解决。

另对系统大页/内存压力假设做了六进程、每进程 64 个 748842×3 网格变换与 bounds 的 CPU 对照：默认大页 4.269 秒，关闭大页 4.369 秒，全部结果摘要相同；没有复现百秒阻塞，不向生产加入该未经证明的参数。

独立定位 `native_finalization_probe_20261205_183606` 复用第五轮已封存完整程序和 seed 7–12，原两卡各三 worker、原预算和采证规则，未暂停进程采样。结果三条可信完成，编码 10.636/12.929/20.043 秒；三条基础设施错误。20Hz 采样中，seed 8/9 的 world_geometry 分别有 2055/2083 条样本，明显超过压缩，不能把当前长尾仅归于 zlib。十四个原 owner 匹配存活零，六个 supervisor 中一个仍未确认停止；GPU 6 清理通过，GPU 3 原清理因同 cgroup 存活进程 environ 不可读而严格失败。原 owner 退出后，使用原全局 GPU 锁/原服务记录再次严格清理成功，另存停止凭证，原 cleanup=false 及 SHA 不改写。

当前 C 栈定位为 `native_finalization_probe_20261205_185807`，同一冻结程序/六种子/两卡各三 worker；仅慢条目在诊断中自动附加 debugger 并按原 owner 身份恢复运行，其耗时不作性能验收。上述定位均不调用模型、不计作新 Agent 阶段或全流程验收；查明并修复后须另起完整测试。

### 18.9 几何重建归原 owner，后台只编码文件（重验进行中）

第二次六种子定位再次出现后台 world_geometry 长尾。debugger 受到目标线程/符号读取限制，未取得足以断言 BLAS 或内核具体原因的 C 栈；暂停、超时、恢复记录均保留，其耗时不作性能验收。通过原 controller 取消并核对原十四个 owner 无匹配存活后，才修改运行库；原未确认 supervisor 收据不补签。

清理 FactRecorder 线程职责：在原相邻四条批次的 owner prepare 中，先 detach 原冻结 COW 值，再调用同一 materialize_surface 和 validate_numbers；原编码线程只调用 reading.save。删除后台重复的几何分支，无新 pipeline、Agent、重试或兜底。矩阵公式、精度、缓存、stamp、捕获顺序、提交次序、unique-inode 字节配额和失败逐条保留。

新增线程边界回归在修复前失败，修复后通过，同时检查几何都在原 owner、八条无损编码均在后台且采样数值保持。采证/原生收尾定向回归通过。固定 12 变化姿态/480 条采证的 CPU 比较耗时 8.891→8.947 秒，未观察到 CPU 提速；每条 reading JSON 和 NPZ SHA 全部相同、480 条接受、166887895 bytes 和 deflate 247624624 bytes/96 调用均不变（profiles/owner_geometry_parity.json）。该修改针对 SDK 原生进程内后台几何长尾，不能仅凭 CPU 测试宣称真机已修复。

全量 **330 项 CPU 回归通过、无跳过**，unittest 340.081 秒（含装载 341.288 秒），logs/regression_owner_geometry.log。无 profiler 的真实边界复核为 `native_owner_geometry_check_20261205_191537`，同一冻结完整程序、seed 7–12、GPU 3/6 各三 worker、原活动/收尾预算、原采证和原始停止判据；它只验收本次收尾修改，不替代之后包含 A12/A3/A4/A5、validation、held-out 的独立完整测试。

上述无调试器边界复核实际 complete，墙钟 764.466 秒；六条均有原生 execution/evidence/process_tree_stopped/reusable=true 收据，任务结果为零成功/六失败，零基础设施错误。编码 9.587–25.261 秒、中位数 14.791 秒。13 个记录 owner 匹配存活零，6 个原 supervisor 停止凭证全部 true，两卡 MPS cleanup 全部 true，final_clean=true。运行后 468 个源文件仍与启动冻结摘要一致。只证明这六条真实收尾和停止链，不将其写成任务收益或 Agent 全流程通过。

已启动独立完整运行 `task15_full_owner_geometry_20261205_192850/execution`，controller PID 1218354；468 运行文件冻结，原 task15、GPU 3/6 各三 worker、1 内轮/1 外轮、12 开发/12 validation/24 held-out 种子、Fix/模型/上下文/预算保持。该轮随后由助手提前取消，实际 W0 已全部完成，详情和纠正见 §18.10；未取得四角色及独立评测集完整验收。

### 18.10 成功版本对照、长尾判断纠正与用户指定换卡（进行中）

用户要求重新核对历史成功实现，暂停继续猜测性修改。本次对照 12 月 4 日成功完整运行的实际 frozen_runtime，而非仅参照设计文字；采证 evidence/backend/output 三文件、共享 evaluate/persistent_evaluate/runtime_setup/aspire_execution 四文件，在本 goal 开始时均与成功运行逐字节相同。旧版也使用四线程采证编码。其他版本差异清单保存为 validated_runtime_hash_comparison.json；当前 v6 方法、I/O 合同、提示和已修 self-test unknown 保持，不回滚用户此前有效改动。

192850 运行最终 W0 十二条均可信完成，3 成功/9 失败，零基础设施错误；编码中位数 18.959 秒、最大 113.224 秒，未超过原 120 秒期限。助手在最终收据落盘前因长尾请求取消，导致该轮 interrupted，墙钟 1037.696 秒；A12 仅使用 15.272 秒、9 响应/18 工具操作，未交付接受。把“接近超时”直接判断为“仍未修复”不准确，不再以长尾本身代替终态证据。旧成功 W0 的启动 411.570–413.462 秒，本轮 400.010–400.913 秒；旧编码中位数 24.288/最大 49.946 秒；两轮 query 中位数 1770/1680，未见采证量成倍增长。共享 GPU/宿主负载及实际物理结果未受控，不能由这些数据单独断言根因。

该轮十六个原 owner 当前无匹配存活，七个原 supervisor 停止收据全部 true。GPU 6 cleanup=true；GPU 3 原 cleanup=false，原因是当时同 cgroup 的 /proc/1218546/environ 不可读。原 owner 退出后，以原 GPU 全局锁、原服务记录再次严格检查，selected=[]，单独记录 original_service_retirement_after_exit.json，并仅释放相同的原全局 owner 记录；原失败 cleanup 及 SHA 保留。不能将原 false 改写为 true。

已在数据盘建立独立 HEAD 工作树，十六个原生相关源文件与成功 frozen_runtime 匹配，当前 My_Project 源码未改。该基线控制的首次启动因上述未完成服务记录被拒绝，实际 GPU trial=0，不作为已执行基线实验。删除线程池的临时想法未实施；继续暂停原生链代码改动，先核对资源差异。

用户随后要求找占用较少的卡。原生 owner 全部退出后，六次采样显示 GPU 3/6 平均利用率仍为 97.0%/98.8%，存在其他任务竞争。GPU 2 平均 0%、空余约 42GiB；GPU 4 平均 55.2%、空余约 61GiB。按每卡三 worker 的显存余量与计算占用，选择 GPU 2/4；没有停止、重置或修改其他用户任务。

新完整运行 `task15_full_gpu2_4_20261205_200947/execution`，controller PID 1527772，GPU 2/4 各三 worker。468 个运行文件与 192850 冻结版本完全一致，CPU 330 项结果仍适用；仅更换资源分配及新实验 pool_scope 元数据，Fix/代码/模型/上下文/原预算/种子/方法均保持。继续执行 W0→A12→A3→A4→真实开发→A5→validation→held-out→原始清理，结果尚未验收。真实超时、错误和原收据作为判断依据，不因耗时偏长提前补判失败。

### 18.11 用户授权五分钟收尾与独立完整重验（已失败，原 goal 已清除）

GPU 2/4 的 200947 运行仍发生真实 120 秒收尾超时，不能把前述选卡当作已解决问题。该轮取消后实际 status=interrupted，14 个开发 attempt 中 12 条可信、零任务成功，另两条 infrastructure_error；A12 仅使用 11.168 秒，未交付接受。完成条目编码中位数 13.675 秒、最大 111.598 秒；超时条目不纳入已完成编码时长。20 个记录 owner 均无匹配存活，9 个原 supervisor 停止凭证全部 true，两卡原 MPS cleanup 均 true；因实验中断，final_clean=false。

用户随后明确要求“把收尾超时扩大一点，比如到5分钟”。据此将既有 `_POLICY_RESULT_GRACE_SECONDS` 从 120 改为 300；Monitor 的 writer 等待、resident 正常结束/策略取消/外部取消沿用该单一常量，不增加第二个期限、重试或兜底。重复 begin_finalization 不延长原绝对截止点。策略活动仍为 300 秒、启动 600 秒、Agent 3000 秒，MPS 查询/退役 30/60 秒与可信停止要求不变；方法、Rebuffer、Case、采证样本和归档规则不改。本次暂停原生链的进一步重构及额外旧版诊断对照，先完成授权期限下的完整验收。

现有 CPU ownership 回归同步验证五分钟的剩余等待量和重复通知不续期；全量回归及新的两卡各三 worker、1 内轮/1 外轮测试结果待下文实测填写。旧失败与停止收据保持，不恢复旧运行或补签。五分钟设置本身不证明根因已定位或真机已通过；本节之后的当前设置优先于此前各次历史记录中的 120 秒说明。

五分钟设置下全量 **330 项 CPU 回归通过，无跳过**，unittest 322.423 秒（含装载 323.535 秒），日志 `logs/regression_grace300.log`；此前相同测试 340.081 秒，两侧时间为本机实测而非受控提速结论。完整重验位于 `task15_full_grace300_gpu2_4_20261205_204327/execution`，controller PID 1782348，468 文件冻结。与 200947 轮运行源码的差异仅为共享收尾常量及其说明，原 Fix、种子、两卡各三 worker、1 内轮/1 外轮与所有科学语义保持；GPU/模型阶段仍待实际完成验收。

该轮最终 failed：11 条可信（1 成功）、1 条在 policy_execution_finished 后 300.000995 秒触发期限，未进入 A12。已完成四条的 post-policy 响应时间为 159.742／172.345／198.202／278.605 秒，五分钟确实允许它们完成，但未消除全部长尾。14 个原 owner 均已退出，6 个原 supervisor 中 1 个停止凭证 false；GPU 4 原清理 true，GPU 2 原清理因同登录 cgroup 的 /proc/1929897/environ 权限拒绝而 false。原 owner 退出后，仅以相同 GPU 全局锁和原服务记录再次严格检查，selected=[]，释放相同旧 lease；原 cleanup=false 和 SHA 保留。该轮不能写成全流程通过。用户随后清除了 goal，未继续旧 goal；以下为新用户明确要求的 seed 顺序与 MPS 根因任务。

## 19. seed 顺序、resident 资源及 MPS 所有权诊断（2026-12-05，MPS 专项验收完成，CPU 长尾底层触发未确认）

新原始数据目录：`/data-training/lyt/outputs/ours_seed_order_mps_diagnosis_20261205_212042/`。保持当前工作树和既有方法、Rebuffer、完整 context→case、critic、采证、冻结绑定及 300 秒收尾规则。无新增 Agent 阶段、奖励数据库或重试预算。诊断运行不并入正式任务收益、模型 token 或 A5/validation/held-out 验收。

反向顺序 `12→…→1` 对照使用同一冻结 W0 程序、GPU 2/4 各三 worker，运行前原私有服务已按原证据清理。目录 `reverse_seed_order_20261205_212420`，controller PID 2028917，原生代码与 204327 轮一致。12 条均可信完成，墙钟 1170.753 秒；13 个记录 owner 匹配存活零，6 个原 supervisor 及两卡 MPS cleanup 均 true，final_clean=true。少量仅在策略结束后的主 TID 寄存器诊断暂停合计约 0.03 秒，逐项 detach 凭证保留；该轮为诊断，不能当作受控性能提速验收。

seed12 排到首批后采证归档为 10.600 秒（49 个采证 call、84,822,752 bytes），此前排在后批为 277.704 秒（52 call、99,562,553 bytes）；seed9 首批归档 9.535 秒，而此前后序触发 300 秒期限。每个 resident 的首条归档中位数 10.912、范围 9.535–30.223 秒，第二条中位数 145.799、范围 67.019–231.004 秒。物理轨迹、调用数和共享宿主负载仍有差异，不直接作纯顺序因果或提速结论。

已完成任务的 idle 样本共 204 条，原策略子进程残留最大为零；idle CPU 中位数约 21.64% 单核，短窗口最大 137.35%。resident 保留 SDK/渲染/数值库线程；第二条任务部分线程总量增至 283–415。后序长尾的非暂停 Python 栈位于 owner 的 materialize_surface/validate_numbers，编码线程多处于等待任务；主线程约占满一个 CPU 核。单 TID 寄存器还定位到 NumPy OpenBLAS 的 dgemm_kernel_SAPPHIRERAPIDS；NumPy/Scipy 映射库中的原导出线程量均为 1。不能由此断言线程数增长造成 CPU 枯竭，或已证明 OpenBLAS 内部具体错误。完整资源时间序列、线程 CPU 样本、GPU 用量和栈保留于 diagnostics。

已对慢 seed12 与快 seed6/12 的归档变换矩阵作离线核查：慢/快同为约 13–14 个唯一矩阵，未见 float64 subnormal；实际冻结网格点样本也无 subnormal。该结果排除这批样本的非正规浮点数解释，未改变任何数值或采样。单 resident 对照 `same_resident_20261205_220326` 实际完成 `12→12→6→12` 四条可信执行；同一 SDK PID 2302149，收尾分别 19.602／19.212／21.398／16.005 秒，owner CPU 5.051／4.791／6.198／4.614 秒，采证 call 81／79／95／65。NumPy、SciPy、OpenCV 和三份 OpenMP 的真实 getter 均为 1，亲和性 176 CPU，MXCSR 均 0x1fa2。重复 seed、场景复用和线程总数增长本身不足以复现长尾；仍需六 worker 并发对照。诊断入口仅在原 finalize 外记录 cProfile、真实数值库 getter/FPU/亲和性，附加源码单独冻结并计入 runtime 源摘要，原几何计算不改；不同物理轨迹／宿主负载与 profiler 开销不作受控因果或提速结论。

MPS 根因修复按 §4 的新所有权规则实施：删除 broad cgroup/environ 清理和后台 daemon 失去原进程树 owner 的路径；复用现有 ProcessJobs 管理前台私有服务。保留原控制事务锁、30/60 秒命令限额、已有一次恢复、原 UNKNOWN 和原停止绑定，不吞权限未知、不添加重试或兜底。MPS 命令完成/超时记录均保留其原 owner；CPU 和真实 CUDA 验收分列。

首批 49 项定向 CPU 检查通过。最初全量 334 项中 1 项新测试因 fake PID 文件非原子发布失败，未算通过；改为原子发布后，335 项通过，unittest 349.634 秒（含装载 350.710 秒）。再补 lost-worker 用例，真实 CPU 子进程复现原 supervisor 提前发布 false，修改前失败、修改后 6 项 cohort 定向通过（33.670 秒）。336 项首次全量中仅测试 teardown 删除仍在发布 reap 收据的临时目录发生竞态，不能记作通过；让 fixture 等待原 supervisor_reaped 后，最终全量 **336 项通过、无跳过**，unittest 375.172 秒（含装载 376.295 秒），日志 `logs/regression_owned_mps_final4.log`。失败 CPU fixture 仅向其已核对身份的原 subreaper 请求停止，未操作 GPU 或其他任务。所有失败日志保留。

真实 CUDA 双客户端故障注入 `gpu_mps_fault_check` 已 complete：真实 private MPS 的 ps 列出两个原客户端，两者均实际执行 torch CUDA 运算（sum=523776）；模拟 ps 控制请求超时后，新原生 closer 原样上报基础设施错误，同时 13.386 秒内取得原 MPS 服务整树停止证明、两个客户端退出、jail 释放，旁侧 nondumpable 无关进程保持存活，最终 MPS 原 cleanup=true。故障超时为注入，CUDA 连接、运算、服务和客户端停止均实际执行；这不等于复现了底层驱动硬挂起，也不代替 task15 全流程或模型验收。

六 resident 首次诊断 `parallel_profile_20261205_224216` 的自写 driver 误用不可变交付 publish 更新状态，在首条完成后中断；六条已发 case 均有可信回执，原状态文件和异常日志保留，另存 diagnostic_driver_failure.json，不把残留 running 字样当作仍在运行。23 个记录 owner 均已退出、两卡原 MPS cleanup=true，但 driver 的整树停止值未成功发布，所以 final_clean=false。修正的是外部诊断脚本，未放宽仓库不可变交付约束。

修正后 `parallel_profile_20261205_225609` 使用 GPU 2/4、每卡三 worker；每个 resident 固定串行 `(1,7)…(6,12)`，完成后仍保留到十二条全部结束，检验前序 resident 的资源保留。469 份冻结源码含单独诊断入口，运行后摘要全部一致。实际 12 条可信、零非注入基础设施异常，墙钟 957.875 秒；首条采证归档中位数 15.476、范围 10.882–30.688 秒，第二条中位数 18.480、范围 11.091–24.873 秒。seed12 为 22.627 秒，owner CPU 5.678 秒、96 call、几何 compute 累计 1.101 秒；编码等待 17.133 秒（嵌套累计时间不可直接相加）。没有再次出现百秒长尾，不能据此把 MPS 所有权改造等同于 CPU 长尾根因已证明。151 条空闲样本中原策略直接子进程最大零、CPU 中位数为单逻辑核 21.38%；主线程收尾样本未见 major fault。完整线程／CPU 时间序列与 cProfile 保留。

同轮完成后的真实 SDK 故障注入保留原 MPS 异常，6.502 秒内确认 GPU2 原服务整树停止及其客户端退出，GPU4 三个 SDK 进程仍存活（只证明进程保留，不冒称它们在故障期间重新完成 CUDA 运算）。既有的一次 GPU2 恢复实际成功，新 CUDA 客户端运算 sum=523776 后退出。最终三份原 MPS 服务 job（含恢复代际）停止证明均 true；原 driver 在同一 subreaper 内确认 ECHILD，31 个记录 owner 匹配存活零、两卡 cleanup=true，final_clean=true。ps 超时为注入，真实 SDK／CUDA／服务退役和恢复均实际执行；未调用 Agent，不代表完整方法或任务成功率验收。

无插桩复核 `unprofiled_confirmation_20261205_231223` 实际 complete，墙钟 889.765 秒；468 份当前生产源码冻结且运行后零摘要差异，原生入口未加载诊断模块或调用 getter／cProfile。原程序、12 seed、GPU 2/4 各三 worker、采证、预算、冻结绑定与同样的末尾故障检查保持；纯外部只读资源采样。十二条全部可信、零非注入基础设施异常，实际任务成功 2/12（剖析轮为 1/12，不把可信收尾解释成任务全成功）。首条归档中位数 13.112、范围 10.316–19.292 秒，第二条中位数 12.278、范围 8.825–36.201 秒；seed12 为 12.486 秒、48 call、84,624,789 bytes。两次新六 worker 运行都未复现原百秒长尾，但物理轨迹、调用数和宿主负载仍不同，不能断言已证明其底层触发或受控提速。107 条空闲样本中策略直接子进程最大零、CPU 中位数为单逻辑核 20.63%；采样收尾未见 major fault。常驻 SDK 及其线程继续按原生命周期保留，不据线程数增长直接判定资源泄漏。

无插桩轮的同一真实 SDK／ps 超时注入检查在 5.477 秒内完成 GPU2 原 cohort 退役，GPU4 SDK 进程保留，既有一次恢复后的真实 CUDA 运算 sum=523776。原 driver 整树证明为 true、三份原 MPS 服务 job 停止证明均 true、33 个记录 owner 匹配存活零，两卡 cleanup=true，final_clean=true；原基础设施异常和代际收据保留。原 ps 超时仍为立即注入，并非真实等待三十秒或底层驱动硬挂起。

补充 `gpu_lost_worker_check` 使用真实 CUDA 子客户端，先完成 sum=523776，登记原 PID/start/boot 后让其原 worker 故意退出（returncode=1），客户端忽略 INT／TERM 保持存活。原 native supervisor 在 8.378 秒内协调停止同一 MPS 服务、回收客户端，继续原范围 ECHILD 检查并发布绑定 request 的 process_tree_stopped=true；整项墙钟 11.335 秒。两个原 job（MPS／native）原始绑定和整树证明均通过，driver 原整树证明为 true，12 个记录 owner 匹配存活零，原 MPS cleanup=true。预期 worker_error 保留，不改成正常任务成功。它实际验证了此前仅 CPU fake fixture 复现的主 worker 提前退出路径，而不是只在终态之后核对 PID。

结论边界：旧顺序对照支持后序相关性，但没有证据证明前序策略／编码线程未退出造成资源耗尽；可信 trial 停止链、空闲资源和新无插桩对照均不支持该具体解释。旧慢栈定位到 owner 的 NumPy 几何变换／数组检查，确切底层触发仍未确认；本次没有为它更改数值算法、采样或增加重试。MPS 的 broad environ 权限失败、后台服务所有权和原 supervisor 提前退出缺陷已修复并完成 CPU／真实 CUDA／六 SDK 专项验收。未复现不可中断的驱动内核硬挂起，未知仍严格失败并保留 lease／隔离；本次未运行 A12–A5、validation、held-out 或模型实验，不作为完整方法验收。

具体增量差异、删除文件清单（空）和数据报告位于本节数据目录的 `changes.patch`、`changed_files.json`、`deleted_files.json`、`report.html`／`report.json`；差异以本任务开始时工作树快照为基线，保留此前有效修改，反向 git apply 检查通过。CPU 全量、失败前后 fixture、原生会话／收据、资源时间序列、源码摘要和各原 owner 停止证明均保留，不覆盖旧失败。不同测试数和共享宿主下的墙钟比较仅描述实测，不作纯性能因果结论。

## 20. 最新 MPS 修复后 task15 完整方法测试（2026-12-05—06，独立重验完成）

用户要求用最新 Ours 重做此前单任务完整实验，并切换 goal 监控，遇到代码问题从根因修复后续测。独立目录 `/data-training/lyt/outputs/ours_task15_v6_mpsfix_i1_o1_2gpu3workers_full_20261205_235108/`，controller 原 owner PID=3150279/start=1403694503/boot=8fe4e267-fcb0-4ab4-921b-bce3c9a3ddcf。启动 HEAD 仍为 be603e8fcc041c78846cbfa8c894d77ea8e40e12，已有工作区有效修改不回滚，完整 dirty diff／状态保存在 launch/starting_worktree.diff、starting_status.txt。

沿用 task15、GPU 2/4 各三 worker、1 内轮/1 外轮、12 development／12 validation／24 held-out seed、原 ASPIRE Fix 来源、DeepSeek Flash／Codex 0.170.0 和全部方法／采证／冻结规则；活动策略 300、结果收尾 300、Agent 阶段 3000 秒保持。HOME、TMPDIR、视频、模型会话和显式导航缓存均属于本实验的数据盘路径，seed cache 沿用 `/data-training/lyt/outputs/navigation_cache`，运行中不移动。三项本地模型服务健康检查通过，468 份运行源码与 §19 最新无插桩专项验收版本完全相同，源快照／摘要和预检保存在 launch/。

执行 W0→按原规则需要的 A12/A3/A4→真实开发→A5→validation→held-out→原始清理，不加插桩或诊断 Agent。此前 336 项 CPU 及 MPS 专项通过不替代本次完整方法验收；此处启动时仍在 W0，后续阶段、成功率、耗时、token 和最终 owner／MPS 清理均待实际结果。长尾本身不视为错误；真实异常先保留原收据、核实 owner 和停止证明，修复后仅沿已有一次恢复／原 resume 门禁续测，不能补签旧失败或盲目重派。

W0 已实际完成十二条可信执行，0 成功/12 失败、零 UNKNOWN；独立复核十二条原 trial_finish 及全部 468 份源码摘要通过，采证归档中位数 13.379／最大 34.880 秒，原始核对保存在 monitoring/w0_verified.json。随后 A12 在原 business job 和 3000 秒 BudgetHandle 内启动；当前仅有问题／target／preparer 草案，尚未交付接受，不提前宣称四角色或全流程通过。

A12 已在原一次 business job 内验收通过，672.001 秒、零重连，定义一个 perception 问题；实际冻结 46 case 覆盖全部十二开发 seed（20 quality／26 expected_rejection），固定五 smoke。A3 实际交付三个新实现、63.179 秒，Host 硬 smoke 为 15 次完成；正式比较保持完整固定 case，READY 在第一内轮收束，仅交接每问题 Top1。A4 已验收通过，329.276 秒，实际程序部署数及原 Host 收据保存在 monitoring/agent_stages_verified.json，随后进入真实开发矩阵；A5 与最终独立评测仍未验收。本轮尚无运行代码改动，沿用此前已通过 CPU／真机专项的源码。

### 20.1 三百秒收尾异常与用户授权十分钟／两次重试（2026-12-06，独立重验已完成）

上述完整运行在 A4 实际交付五个完整程序后进入开发执行。A3 的三个新候选与 A4 原本允许的 1–5 个完整程序保持区别。开发执行出现 seed10 的真实 300 秒收尾超时，last_phase=policy_execution_finished；原 controller 取消后 status=interrupted，A5／validation／held-out 未进入，不能宣称完整流程通过。离线共找到 60 个 attempt request，其中 53 份完整可信 trial_finish、1 份 infrastructure_error response，另 6 份无终态 response；可信缓存记录与取消条目另保存在原目录，不将缺失 response 计为任务失败。启动时 300 秒配置及全部原失败证据不改写。

只读采样显示 176 个逻辑核的 load 约 18、CPU PSI 小于 1%，不支持整机 CPU 被逐 seed 累积占满的解释。卡住 SDK 的五秒采样中 user ticks 不变、system ticks 增加约 500、无 major/minor fault 增长；同时内存 PSI 约 33–39%、compact_isolated 五秒增加 613371 页。冻结点数组为 748842×3、float64、C 连续、只读、无 subnormal。用同一冻结点数组在独立 NumPy 进程做无 SDK／无模型的 CPU 对照，同一运算四次墙钟为 0.192／58.428／0.067／0.061 秒、结果 SHA 相同；这支持共享宿主内存／内核分配停顿参与长尾，不能由相关性证明具体 THP 因果。负载解除后的 madvise 开／关对照均快速、结果 SHA 相同，未把猜测性 THP 选项写入生产启动。未取得可信 C／内核栈的尝试明确保留为失败，不冒称底层触发已完全查明。

原停止审计的 637 个记录 owner 均已退出、294 个 supervisor result 中一份原 process_tree_stopped=false，两卡原 MPS cleanup=true、读取错误零。该 false 的 request／job 绑定有效，不能用后来的 PID 消失补签。原目录停止证明、源码和配置快照保存在 before_retry_fix/。因此这一轮禁止原地强行 resume；修复回归后用新物理源码身份独立重启，不把旧 Agent／case／任务结果跨身份搬成新一轮验收。

用户随后明确授权“收尾调整到10min上限，收尾失败后有两次重试机会”。既有共享 `_POLICY_RESULT_GRACE_SECONDS` 改为 600，原 Monitor writer 等待和 resident 结果期限继续共用一个绝对截止点，重复 begin_finalization 不续期。活动策略 300／启动 600／Agent 3000 秒保持。通过原物理 execution key 下不可变 UNKNOWN 记录计数，收尾失败最多初次加两次执行；新 cache／resume 不重置次数，可信 S／F 直接复用、任务 F 不重试。收尾超时会退役原 SDK，重试需重执行缺失的同程序同 seed，不能仅重新读取已失效进程的结果文件。每次仍先原停止证明、全 slot drain、原 MPS 退役／恢复，再重派；原证明不成立仍严格阻止。其他基础设施故障保持原有一次恢复，取消和未分类异常不新增自动重试。没有新 Agent 阶段、奖励库或兼容层。

另从根源补齐原 owner 清理：原 worker 仍存活但协调停止期限到达时，由同一个原 supervisor 沿既有 quarantine／stop_quarantined_mps 停止私有 CUDA cohort，然后由原 owner 回收子孙并确认 ECHILD；此前只在 worker 已退出时触发该协调，可能让原 owner 过早发布 false。真实 CPU subreaper／fake MPS 复现测试修复前失败（6.638 秒）、修复后通过（6.594 秒），不将 fake MPS 称为 GPU 验收。保留 executor 原 timeout 与结构化 failure_phase，收据错误单列 receipt_error，避免“trial stop receipt contradicts process cleanup”覆盖原收尾原因。

本次 61 项定向 CPU 回归通过（53.525 秒）；新增分阶段截止、每 seed 两次重试、跨 cache 次数、不可变 UNKNOWN、可信 F 复用与停止证明门禁测试。全量 CPU、最新六 worker 真机、模型和最终清理仍待实际执行。所有新实验文件继续只写 `/data-training/lyt/outputs/`，后续实际验收结果在本节续记。

全量 CPU 已实际通过 **346 项、无跳过**，unittest 365.036 秒、含装载 366.215 秒，日志为原目录 retry_fix/regression.log／regression_result.json。上一版 336 项为 375.172／376.295 秒，测试数与宿主负载不同，不将差值写成算法提速。独立完整重验 `/data-training/lyt/outputs/ours_task15_v6_grace600_retry2_i1_o1_2gpu3workers_full_20261206_013150/` 已启动，原 controller PID=3977027/start=1404298734/boot=8fe4e267-fcb0-4ab4-921b-bce3c9a3ddcf；GPU 2/4 各三 worker、1 内轮/1 外轮、原 seed/Fix/模型/科学合同不变，实际共享收尾 600 秒、最多两次收尾重试，468 份生产源码冻结。CPU 和原失败修复 diff 复制在新目录 acceptance_cpu/，旧 false 及原请求保留在旧目录，绝不升级。当前进入 W0 六个 resident 启动，完整真机／模型／最终清理仍未验收。

013150 重验的 W0 已实际完成十二条可信终态，1 成功／11 失败、零 UNKNOWN、零收尾重试。十二份原 trial_finish 的 execution／evidence／process_tree_stopped／reusable 均为 true，request／execution_id／seed／物理键绑定独立复核通过；全部 468 份生产源码与启动摘要一致。采证归档中位数 14.236 秒、最大 34.318 秒，结果保存在 monitoring/w0_verified.json；当前仅证明 W0，不能替代完整方法验收。随后已进入本外轮原一次 A12 business job，A12 尚未交付接受。逐 resident 的先后顺序采证耗时与只读宿主 CPU／memory／I/O PSI、VM compaction 计数一并保留，不能用一次未复现宣称底层长尾完全消失。

013150 重验 A12 已接受，原一次 business job、零重连，计入阶段预算 465.901 秒；定义一个问题，完整 context→case 准备遍历 268 个 context，12 个固定 quality case 覆盖十二开发 seed，256 个按该 preparer 输入不可用而排除，独立准备耗时 70.636 秒。两次 critic_contract self_test 的最终收据为 25 项完成、错误／超时零、not_tested=[]，独立 output_quality 事件 fixture 的 pass／fail 都实际覆盖；首份 23 项收据的未覆盖项保留，不能将其误称最终仍未覆盖。A3 原一次业务交付接受、零重连，113.731 秒，恰好三个新候选，硬 smoke 为 3×5=15 次完成；三个候选各在同一 epoch 全部十二固定 case 上比较，共 36 份测量。search_exit=READY、inner_used=1，handoff 仅一个 Top1（0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7）；原完整 case／epoch／smoke／handoff 绑定及 468 份源码摘要独立复核通过，记录在 monitoring/agent_stages_verified.json。当前进入 A4 完整程序组合，尚未接受；真实开发波次、A5、validation、held-out 与最终清理仍待验收。

013150 重验 A4 已接受，计入阶段预算 505.852 秒、零重连，实际交付五个完整程序（p01lead／p01second／p01gate／p01align／p01lift），在原 1–5 允许范围内。最新 program_contract Host 收据覆盖全部十份 policy／tool_requirements 文件，摘要与接受交付逐字节核对一致；它只证明合同，不能称作真机任务通过。过程中一份草稿曾因 try 块缺少 except／finally 被 Host 拦下，Agent 在同一原会话修改后通过；原失败收据保留，不改运行库或增加交付重试阶段。当前开始五程序×十二开发 seed 的 60 条新真实执行，W0 的可信物理结果按原规则复用，六个原 resident 直接重建场景；实际任务优先排名、A5、validation／held-out 和最终清理尚待收齐收据。A12／A3／A4 与固定 case／smoke／Top1／最新五程序绑定的复核均在 monitoring/agent_stages_verified.json，468 份运行源码仍无漂移。

013150 真实开发的首个新程序已收齐十二可信终态，任务成功 2/12；第二个程序已收七条、第三个程序开始，当前含 W0 共 31 可信（新程序 19 条）、零 UNKNOWN／收尾重试。已完成的新程序 execution_success=true、sandbox_rc=0，原 Top1 生成工具累计 27 次真实调用均 returned。公共抓取 API 的少量 raised 事件被程序捕获处理，不等同于未捕获 Python 退出或基础设施故障。首程序采证归档中位数 15.861／最大 31.682 秒；实时分条审计在 monitoring/native_delivery_audit.json／csv，尚未执行完整波次效果判定，不将 returned 代替 output_quality 通过或 A5 入池。剩余开发、A5、独立评测和最终清理仍待验收。

013150 第三程序再次观察到慢收尾，但相关条目实际在 600 秒内完成，当前最大已完成归档为 194.475 秒、未触发重试；含 W0 共 46 可信、新程序 34/60、UNKNOWN=0，第四程序已开始。只读 nonblocking Python 栈定位为 world_geometry.compute／detach_surface，慢时策略子进程已退出；宿主 memory PSI avg10 约 39.76%、十秒 compact_isolated 增加 3116405 页，CPU load 约 17，不能将其写成整机 CPU 满载。原内核栈读取被 PermissionError 拒绝，没有取得可信 C／内核栈，具体底层触发仍未证实。resident 在完成约四至九条后线程数主要为 415–421；RSS 中位数从两条时约 13.3GB 到后续约 14.8–15.0GB，增长存在，但不能仅据此判断泄漏或将其归因于旧策略进程。采样与分组统计保存在 diagnostics/、monitoring/resources/ 和 host_samples.jsonl。未暂停 native、未更改运行源码／数值算法／采证合同，未因在预算内的长尾取消或重启；最大归档耗时也不等同于完整后处理截止占用。剩余波次、A5、最终评测和原清理仍待实际验收。

013150 真实开发已收齐五程序×十二 seed 的 60 条新执行，加 W0 为 72 条可信终态，UNKNOWN／基础设施重试均零。五个新程序任务成功分别 2/12、3/12、0/12、1/12、1/12，初始 Fix 为 1/12；六个程序均为同一十二 seed、无重复或缺失，每条原请求／execution_id／seed／程序／物理键／实际执行代码 SHA 及四项 trial_finish 绑定核验通过。所有 execution_success=true、sandbox_rc=0；实际 Top1 工具 89 调用均 returned。完整核对在 monitoring/development_verified.json 和 native_delivery_audit.json／csv，不将调用正常返回等同于真实效果通过。

第五程序 seed9／seed8 的采证归档实测为 312.208／379.876 秒，策略结束至原 executor finished_at 分别 313.352／381.024 秒；这两条实际超过旧 300 秒而在当前 600 秒内正常完成。第四程序 seed3／seed12 为 255.003／267.348 秒，并未超过旧上限，不能混为提高预算的因果重跑证据。所有原耗时及非侵入读取诊断均保留，未暂停 native、未重启或刷新截止点；真实 600 秒失败后的两次重试仍未在本轮 GPU 触发，CPU 已覆盖其计数／停止门禁。当前形成完整波次／真实效果统计，A5、冻结、validation／held-out 和最终所有者清理仍待验收。

013150 的 A5 已接受，原一次业务作业、零重连，37.778 秒；一次 pool_format Host 检查通过，它不是 GPU 效果试验。独立重算完整 wave 的 89 次真实 Top1 调用与 89 次 output_quality 观察逐调用一一对应，全部 evaluation_complete=true、pass、同一冻结 epoch；统计 runtime=returned89、known_coverage=1.0，与实际 wave 及 statistics 摘要一致。A5 据此评审后发布池快照，原锁定 30 个 API 逐项不变，只新增 Top1 0b7921…，共 31 项，无删除；published_wave、execution_stats_ref 和不可变快照 SHA 均核对通过。没有加入脚本 quality eligibility 或 kind/source_tool 特殊筛选。

真实开发胜者为 050571…（3/12），与 wave、A5 维护收据和 freeze.final 完全一致；freeze.reason=MAX_OUTER_ROUNDS、初始 Fix 和池版本绑定完整。当前进入 validation（初始／最终各 12 seed），之后只评测 validation 胜者的 24 held-out seed。开发六个原 SDK owner 当前均已退出；六份原 resident supervisor terminal 的请求绑定、subreaper_owned_descendants_v2 整树停止和 returncode=0 全部通过，未用后来 PID 消失补签。原服务证明在 monitoring/development_owner_retirement.json；完整波次／真实观察／Pool／冻结的独立核对在 pipeline_before_evaluation_verified.json，最终评测及 MPS 全局退出仍未验收。

四阶段原生模型记录现已封存计量（271 response_id、295 工具操作、解析缺口零；五项 token 字段均无缺失），按 §1.4：input=14,343,776（其中 cached_input=13,672,448，uncached_input=671,328）、output=209,106（其中 reasoning_output=121,603，已包含在 output）、total=14,552,882。A12／A3／A4／A5 的 total 分别 5,457,783／1,255,144／7,480,173／359,782；原始逐响应及内部工具参数／输出字节量在 model_evidence/。Host self_test 调用 10 次与 9 份唯一收据的差别来自 A12 同摘要缓存调用，不合并成新 Agent 阶段。未提供适用费率，不给出费用金额；这些为 Agent 原生提供方收据，不把工具输出字节换算为精确 token。GPU 独立评测仍在运行，整个实验报告尚未封卷。

013150 的 validation 已全部可信完成（初始／最终各 seed13–24），初始 1/12 成功、最终 2/12 成功，UNKNOWN=0；既有 Benchmark 选择记录为 validation_mean_progress_then_task_success_rate，实际 mean_progress 为 0.08／0.17、成功率 1/12／2/12。按相同函数和完整 seed 集独立重算，JSON 归一后与原 final/selection.json 完全一致，胜者为冻结最终程序 050571…；未用 held-out 结果参与选择。validation 六个原 SDK owner 均已退出，六份原 supervisor 的请求绑定及整树停止全部 true；证据在 validation_verified.json／validation_owner_retirement.json。现在只对该胜者启动 seed25–48 的 24 条 held-out 执行，新六 resident 初始化中，held-out 与最终 MPS／controller 清理仍待验收。

### 20.2 最终验收结果（2026-12-06）

本节前文按时间顺序保留原 300 秒失败与随后监控过程；本段是最终状态。独立目录 `/data-training/lyt/outputs/ours_task15_v6_grace600_retry2_i1_o1_2gpu3workers_full_20261206_013150/` 实际 status=complete、returncode=0，总墙钟 **7630.231 秒（2小时7分10秒）**。task15、GPU2/4 各三 worker、1 内轮／1 外轮、原 Fix／seed／Q／Rebuffer／Case／scorer／真实执行及冻结规则保持；全部 468 份生产源码与启动摘要一致，26 份 CPU 测试文件也无后续改写。

| 已验收项 | 实测结果 |
|---|---|
| CPU 回归 | 346 项、无跳过、全部通过；365.036 秒，含装载 366.215 秒 |
| W0 真实执行 | 12/12 可信，任务成功 1/12；并发区间 1011.481 秒 |
| A12 | 一次业务、一个问题、12 固定 quality case 覆盖十二开发 seed、固定 smoke5；465.901 秒、零重连 |
| A3 | 三个新候选、15 硬 smoke、36 同 epoch 完整 case 比较；第一内轮 READY，只交接 Top1；113.731 秒、零重连 |
| A4 与新开发矩阵 | 五个完整程序、60/60 可信新执行；成功 2/12、3/12、0/12、1/12、1/12；A4 505.852 秒，开发并发区间 3320.575 秒 |
| A5 与池发布 | 37.778 秒、零重连；89 次真实调用／89 次同冻结 epoch 的质量 pass，覆盖率1；锁定30项不变，只新增Top1，池31项 |
| 选优与冻结 | 开发胜者050571…，任务成功3/12优先；freeze初始／最终／池绑定完整，MAX_OUTER_ROUNDS |
| validation | 初始1/12、最终2/12；24/24可信，按完整validation选择最终程序；并发区间1065.017秒 |
| held-out | 仅validation胜者运行seed25–48，24/24可信、任务成功4/24（16.67%）；并发区间873.070秒 |
| 最终清理 | 873个记录owner无匹配存活，430份原supervisor结果均已确认整树停止、请求绑定有效，读取错误零；两卡原MPS cleanup=true，controller及两个只读监控进程已退出，final_clean=true |

总计 **120 条可信终态，零 UNKNOWN、零基础设施恢复／收尾重试**，每条原请求、seed、程序、物理执行键、实际代码 SHA 和 trial_finish 均已核验，全部 execution_success=true／sandbox_rc=0。四个Agent阶段均接受且零重连；A4曾有一份语法错误草稿被Host拦截，Agent在原业务预算内修正后交付，原失败收据保留。开发／validation／held-out各六个原resident都具备原请求绑定的整树停止凭证，未以PID后来消失补签；旧独立失败轮的那份false仍原样保留。

Agent计费字段及271份逐响应、295次内部工具操作与原生会话SHA均复核通过，五项token字段无缺失，按§1.4保留input／cache／output／reasoning包含关系，total=14,552,882。并发区间是原resident最早request_received_at至最晚request_finished_at，包含请求内启动／reset／活动／收尾；Host组装／解释／选优和服务退役等间隙不另造Agent阶段，完整总墙钟未排除这些时间。不同worker的累计秒数不可相加称为总墙钟；此前336项与本次346项CPU测试数不同，不作受控提速结论。

验收边界：底层NumPy几何／数组分配长尾的精确触发仍未确定，实际最长归档379.876秒、策略结束至终态381.024秒；只读栈和内存压力／页整理相关性不能单独证明THP或泄漏。真实GPU本轮没有触发600秒收尾失败后的两次重试，也未注入“主worker仍存活且协调停止期限到达”的MPS故障分支；这些新分支具备CPU回归，前者计数／原停止门禁及后者fake-MPS修复前失败、修复后通过均有证据，不称已完成相应GPU故障注入验收。本轮实际GPU已完成正常全链及所有原清理，held-out任务成功率16.67%，不外推为未来任意任务／驱动状态保证。未另跑初始Fix的held-out，不能给出同轮Fix的held-out增益或费用金额。

具体增量diff、10个改动文件、删除清单（空）、反向应用检查和源码摘要在 `acceptance_cpu/`；增量以保留的修复前工作树为基线，启动时全部已有dirty差异另存 `launch/starting_worktree.diff`，不回滚此前有效修复。最终 `report.html`／`report.json`、`phase_spans.csv`、`native_phase_timings.csv`、`native_delivery_audit.csv`、原生模型响应／工具明细、各阶段与最终owner证明、验收限制及校验清单均在上述数据目录。唯一规范的修改前完整副本与SHA在 `documentation_archive/`，项目outputs保持空，无兼容symlink。


## 21. A12/A4 执行与材料读取优化（2026-12-06，工程全链完成，A3 方法约束未通过）

本节各次启动及中止记录按原时序保留；最终状态以 §21.5 为准。

按用户外部执行工单实施，基线 HEAD=`2644e4821ba0702e33f2958be58591454d8b974a`；开始时 tracked 工作区干净，仅该工单未跟踪。修改前源码、唯一规范全文、工单与 SHA 归档在 `/data-training/lyt/outputs/ours_a12_a4_execution_20261206_170050/`，不覆盖 §20 已完成实验。当前协议 ID、Q/Rebuffer、完整 source→case、分类分母、scorer/READY/Top1、实际执行、冻结与原恢复/进程所有权均保留。

实施链路见 §1.2、§2、§3.1：A12 不在问题形成前装载全量原始附件；原生 Reader 提供同一授权读入口；A4 初始含完整当前业务源与精确候选合同，按设计/集中实现/合同检查交付。四阶段英文模板统一目标、交付物、编号流程、边界与结束条件，完整机器协议保留；不要求独立计划/阅读证明/长篇思考报告，不新增 Agent、次数/token 硬配额、自动入池阈值或复杂兜底。A4 合同检查保持隔离 import/signature/依赖，不执行 run_task/seed；新增 sentinel 行为测试。

确定性 CPU 对照使用扩展后的原 benchmark_r2_cpu.py、同一不可变 fixture、前后独立进程、各五次。最终源码对照中 A12 构包中位 104.851→9.428 ms，范围 100.189–107.002→9.365–9.606 ms；实际读 33,562,071→7,112 bytes，初始材料逻辑字节 33,806,093→233,732，问题选择前 context 读取 2→0，诊断 prepare worker 均0。完整 A4 业务源码覆盖和公共错误事实在新入口具备。简报因补全事实变长，旧/新 A12 字符 6,761/17,381、A4 4,069/14,976；公共事实/完整源/可读目录覆盖增加，不能以简报长度单独衡量效果。1/2/3 问题的原 prepare 每问题均8例/11尝试，相同原始 source/inputs/分类协议与评分，score_q=1,500,000；新旧 preparation_revision hash 可以合法不同，不删除运行时绑定求相等。OS 冷缓存未受控，不能把该 fixture 的 I/O 改善写成模型 token 或 GPU 端到端提速。

最终完整 CPU 回归已实际通过 **362 项、零跳过**，unittest 377.858 秒；解释器为 `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`，父子解释器一致。原始日志、实际命令、468份生产源与26份测试文件摘要、前后基准数据在本节数据目录 cpu/、performance/。此前220项中的旧标题检查、完整外轮 CPU 夹具缺原始 trace 及重复发布已封存收据等失败均保留；修正夹具使用原始签发/收据与可信复用，不削弱生产校验。新原生读取、根目录并发、完整分页/导出、critic 缺省/非法与显式参考、符号链接拒绝、原发布屏障、正式 prepare 阅读顺序独立、源码覆盖、合同不执行 run_task、恢复和原评分/循环均有行为回归。git diff --check 通过。

首轮真实入口 plan/check 均 returncode=0。首轮已因下述 A3 流程违规停止，不能标作完整方法通过。独立全流程目录 `/data-training/lyt/outputs/ours_task15_a12a4_packet_i1_o1_2gpu3workers_full_20261206_172414/` 使用原 task15、GPU2/4 各三 worker、1内轮/1外轮、原 Fix 与开发1–12/validation13–24/held-out25–48、模型/服务/3000秒阶段预算/采证/冻结规则；600秒收尾及最多两次重试不变。已完成 CPU 不替代实际 GPU/模型；本次正式结果、token/调用/耗时变化及最终清理仍待实际收据，不预报节省比例。


### 21.1 首轮真实会话取证与根源修正

首轮目录 `/data-training/lyt/outputs/ours_task15_a12a4_packet_i1_o1_2gpu3workers_full_20261206_172414/` 已保留全部原始证据。W0 实际12条可信、任务0/12、无基建执行错误；A12一次定义p01，235个匹配operation context沿原采样得48例（十二seed各4例、7 quality／41 expected_rejection），prepare 16.207秒、无排除。A12 726.941秒，A3 133.100秒，正式144条同epoch比较、第一内轮READY且Top1唯一，A4 357.479秒交付一个完整程序。可信Host收据与冻结绑定均曾在原468份源码及原ROBOLAB_NATIVE_LS环境下独立复核；这仍不代表所有Agent行为符合方法。

原生会话发现A3写临时脚本，导入三候选并在48个真实case及合成边界输入上自行执行、重建预期输出作比较。此次重排遗漏了旧模板更明确的“sole candidate execution entry／不得自行执行”边界，不能把数学指定函数的自行数值比对当作允许的替代硬检查。现已恢复完整旧边界，并明确即使单个toy、schema或精确公式检查也只用native self_test。没有添加命令/AST意图审查、执行次数/token上限、阅读证明、新Agent或重试状态机；通用Shell仍在，模型遵守情况必须取证，不能声称机制绝对阻止手写计算。

发现后仅向已核对identity的原controller发SIGINT。当时A4已经交付、六条新开发请求已开始，这六条取消且未形成可信提交，不能计作六次任务失败。原始W0、正式离线测量、模型会话及取消请求均保存；A5、完整开发波、冻结、validation和held-out未到达。最终456个记录owner无匹配存活，206份原supervisor请求绑定与整树停止确认，两卡原MPS cleanup=true；interrupted和final_clean=false原样保留，独立重启许可另存independent_restart_clearance.json，不补签完整验收。首轮模型计量188响应／205工具、total=12,596,243，按§1.4；A12/A3/A4分别7,521,212／1,203,749／3,871,282，A5未运行；与旧12case/5程序不同，不能作严格因果节省。

同时从实测输入发现无效重复：首外轮current_wave与allowed_history事实完全相同，brief把大段执行/operation细节显示两遍；机器包又内嵌已有逐调用详情文件。现仅在brief把相同细节引用一次，各范围的计数仍分列，完整机器事实和正式来源不变；execution_details用既有不可变file_ref及SHA按需由同一Reader载入，不新增动态inputs、排除目录或数据库。A12 scene section公开原已授权scene_entity_binding/names/validation，原stage_context、reference_profiles、资产和参考闭包保持。对同一首轮事实作离线展示投影，95,439→61,937字符；这是显示测量，不是新模型token收益。

修正后的29项定向行为检查通过；新的完整CPU回归、同一fixture性能对照及独立真实验收正在进行。修正工程目录 `/data-training/lyt/outputs/ours_a12_a4_execution_20261206_170050/correction_native_only_20261206_182615/`，拟运行目录 `/data-training/lyt/outputs/ours_task15_a12a4_nativeonly_rerun01_i1_o1_2gpu3workers_full_20261206_182615/`；仍为原task15、GPU2/4各三worker、1内轮/1外轮、原seed/Fix/模型/服务/预算。首轮未通过结论不得被后续重验覆盖。

修正后最终全量 **363项全部通过、零跳过**，unittest 375.751秒（包装 376.817秒），源码468份与测试26份摘要冻结；新一次plan/check均returncode=0。最终同fixture五样本A12构包中位104.851→9.814ms，实际读33,562,071→7,112bytes，材料逻辑字节33,806,093→233,732；原始context预读2→0、诊断prepare worker 0，正式case/source/inputs/评分一致。修正后fixture A12/A4 brief为15,408/12,883字符；首轮真实事实的61,937字符只是同事实离线投影，新的真实输入量另待收据。独立重测即将启动于上述nativeonly_rerun01目录，原停止证明和首轮未通过状态保留。


### 21.2 第二次真实会话的 A4 mock 执行违规（2026-12-06）

nativeonly_rerun01 独立重测已停止，目录 `/data-training/lyt/outputs/ours_task15_a12a4_nativeonly_rerun01_i1_o1_2gpu3workers_full_20261206_182615/`。W0 12/12 可信、任务2/12、零基础设施错误；A12 581.212秒交付两个问题，p01/p02分别48/30固定case，均覆盖十二seed、无排除。两个A3分别77.360/58.686秒，各三个新实现，234条正式同问题完整比较，第一内轮均READY且每问题Top1；全部22条实际Bash命令已人工核查，未发现私下候选执行或质量比较，原生源码和Host收据完整。

A4随后写出mock Public API、合成点云和持物状态机，经手写smoke.py调用run_task及冻结工具并按合成结果修改程序。这违反外部工单§6.3和A4不得自建替代模拟器的约束；即使其称为code-level smoke，也不能充当合同检查或真实开发验证。实际原生调用/输出证据在workflow_violation.json。只向核对PID/start/boot的原controller发送SIGINT，status=interrupted；A4未获最终acceptance，A5/真实开发新矩阵/validation/held-out未验收。850个原owner无匹配存活，418份原supervisor停止证明绑定有效且全部true，两卡原MPS停止确认，读取错误零。final_clean=false保留；独立重启许可只证明旧进程已停，不补签方法通过。

本轮180响应/212工具，input=10,805,033，cache=10,295,552，output=194,065（其中reasoning=101,942），total=10,999,098；A12/A3/A4分别5,602,858/955,222/4,441,018，A5未执行。A12六次native self_test中两次命中缓存，仍存在目录/环境查询、prepare草案返工；模型行为不等于严格遵循三步节奏，不能仅凭reader接线和CPU通过宣称效率验收。

根源修正只澄清原A4执行边界：明确不得通过mock/fake/stub Public或Tools、canned observations、synthetic inputs或code-level smoke执行run_task或冻结候选；不写手工harness，完成全集后仅native self_test，任务执行交原真实开发矩阵。没有命令意图过滤、新阶段、工具/token硬配额或新状态机。通用Shell仍可用，提示不能绝对强制模型服从，下一轮继续原生会话取证；本次不声称已从机制上杜绝任意模型违规。新源码全量CPU与独立全流程验收待实际完成，旧两轮失败均保留。


A4边界澄清后全量CPU **363项、零跳过、全部通过**，375.037秒（包装376.218秒）；同一原始fixture五样本构包中位104.851→9.748ms，原来源/context采样/inputs/分类及正式评分一致。新独立运行 `/data-training/lyt/outputs/ours_task15_a12a4_contractonly_rerun02_i1_o1_2gpu3workers_full_20261206_190942/` 已启动，controller原owner PID=3601286/start=1410707395/boot=8fe4e267-fcb0-4ab4-921b-bce3c9a3ddcf。两轮旧失败和原停止证明保留；GPU2/4各三worker、1内轮/1外轮、原seed/Fix/模型/服务/3000秒业务预算及600秒收尾/两次重试规则不变。新468份运行源码和26份测试摘要已冻结，启动plan/check均returncode=0；W0及后续实际模型/真机/清理结果待原收据，不能以CPU通过提前宣称全流程通过。


### 21.3 第三轮实际交付、语义错误及工程链观察（历史阶段记录，最终中止见 §21.4）

contractonly_rerun02 已完成W0：12/12可信、任务1/12、零UNKNOWN/基础设施错误/恢复/重试，采证归档中位15.781秒、最大37.811秒。A12 602.877秒接受两个问题：manipulation p01固定36 quality case、navigation p02固定12 quality case，均覆盖十二开发seed。p01完整来源251个匹配context，原采样尝试201条、排除165条（120非目标prompt、45空检测）；不能称为覆盖缺失检测/拒绝分支。p02无排除。两个成功prepare分别55.532/4.412秒，原冻结和采样未更改。

发现A12真实交付的已知语义错误：公开get_object_pose合同明确WXYZ，且已完整发布在原task_packet.tool_definitions中；p01 preparer却原样把该四元组放入cup_quat_xyzw，target和critic按XYZW解释，没有转换。结构schema、字节凭证及自建固定公式fixtures不能证明这种物理语义。证据monitoring/a12_semantic_review.json。Host合同/reader没有丢失该字段，不为这个单一source_tool添加Host特殊转换或eligibility脚本，不改写已冻结case/critic/epoch；本轮继续用于工程全链观察，但不能标作该问题语义通过。

A3两业务分别459.128/68.112秒，各三个新候选、各五条硬smoke。正式完整比较为108+36=144条；p01 Top1 score_q=522491、未READY，按配置1内轮以MAX_ROUNDS收束；p02 score_q=1000000、READY，两者各只交接Top1。原Host比较、冻结字节和468份运行源码复核通过。p01在输入约定诊断之后还对多种四元数/轴/PCA规则在公开case上作本地几何表格比较，超出sole-execution边界；没有发现直接导入执行提交tool.py，但不能因此将这些prototype比较当作合规。全部88条A3 Bash和5组明确比较证据记录在monitoring/a3_execution_boundary_review.json。不得添加复杂命令意图/AST过滤来补签通过，也不把既有可读case范围缩到五条。

A4 395.854秒交付obb_first、obb_topdrop两个完整程序，均声明两个精确Top1 alias，一次native self_test通过最终全集；Host工具调用墙钟1.395秒，不能把相关响应的全部历史token归给检查器。第33响应开始写生成脚本，最后检查后无新增工具调用/变体。人工核查全部56条Bash及写文件内容，未观察到mock Public/Tools、合成任务状态机或执行run_task/冻结工具；仍有重复的本地import/signature/symtable检查与历史事实查询。60361字节当前源完整地作为JSON字符串进入初始结构化brief，并非只给路径；源SHA逐字节核对，统计需按JSON解码判断完整性。原生会话base_instructions完整包含签发common+role，只追加原交付footer，初始完整prompt各出现一次。

截至A4结束，A12/A3/A4分别93/97/55响应、111/112/64工具、6,125,760/5,120,238/3,935,934 token（按§1.4），压缩2/1/2次。工具与问题工作量为两问题48case/六工具实现/两程序，与§20十二case/三实现/五程序不同；目前15,181,932 token还不含A5，不能宣称模型总token降低。之前两个中止轮另计23,595,341 token，保留失败总消耗，不混入本轮效果或隐藏。实际新开发矩阵、A5、validation、held-out及最终原owner清理仍在等待原始终态；最终工程与方法合规/语义结论须分开。


### 21.4 初始接口信息与源码展示的根因修正（2026-12-06）

进一步核对确认：完整工具合同在机器包与native tools查询中仍正确，初始brief的tools目录投影却只保留returns短句，丢掉quaternion/return_geometry等现有接口约定，不满足本轮对用途/限制/输入输出描述的要求。A4初始源虽完整可JSON解码，却作为一个转义长字符串呈现，影响直接阅读。第三轮因此在新开发尚未完成时停止，原28条可信终态和6条取消请求分别保留，不把取消当任务失败；W0任务1/12，第一新程序0/12、第二新程序已可信4条均失败。A5/冻结/validation/held-out未运行。最终1020个记录owner无匹配存活，488份原supervisor停止证明均确认，两卡MPS停止，读取错误零；interrupted/final_clean=false保留，独立重启许可只证明原进程已停。完整取证245响应/287工具/5次压缩，67组重复路径、11组已验证重复完整读取；这些是静态引用/可核查完整返回的下界，不等于系统调用总数或全部无效。

修复仅作用于同一views.task_packet/render_brief投影：所有工具统一保留原合同除input_schema/output_schema外的接口元数据，不按工具名、kind或source_tool重写含义；附原依赖和精确alias查询，完整schema仍由同一Reader读。源码元数据与原文代码块分开，逐文件正文一次，SHA和注册索引不变；围栏长度适配源内反引号，超容量仍明确未完全展示并提供原完整source导出。不添加四元数自动转换、评分规则、准入阈值、新Agent/工具/数据库或失败重试。A12交付错误不靠修改旧epoch补签。

新增通用opaque_probe约定回归和增强完整源码/内嵌围栏回归，修改前两项实际失败；根因修正后25项定向回归全部通过（8.141秒）。原A12/A3语义/行为失败仍保留，接口更清楚不等于能保证模型服从所有规则。修正工程目录 `/data-training/lyt/outputs/ours_a12_a4_execution_20261206_170050/correction_interface_brief_20261206_201634/`；新的完整CPU、同fixture性能和独立单任务全流程验收待实际结果。


上述投影修正后的全量CPU已实际通过 **364项、零跳过**，373.995秒（包装375.145秒）；源码468份、测试26份摘要冻结。五样本A12构包中位104.851→9.839ms；受跟踪fixture证据读取33,562,071→7,112bytes，构包材料逻辑字节33,806,093→233,732（不含随后生成的brief/task_packet，简报另计字符）；新A12/A4 fixture brief为21,408/18,963字符，增加的是接口约定，原来源/inputs/正式评分完全一致。OS冷缓存未受控，不外推为模型/GPU提速。新独立运行 `/data-training/lyt/outputs/ours_task15_a12a4_interface_brief_rerun03_i1_o1_2gpu3workers_full_20261206_201634/` 已启动，owner={'pid': 4179826, 'started': '1411117447', 'boot_id': '8fe4e267-fcb0-4ab4-921b-bce3c9a3ddcf'}，source_manifest_sha256=cd741d5f3774c6d51a10a600bf70712d856038c568d47aed81757a614860e11b，plan/check均returncode=0。仍为task15、GPU2/4各三worker、1内轮/1外轮、原seed/Fix/模型/服务/预算/采证/冻结；600秒收尾及两次重试保持。前三轮38,777,273模型token与所有失败证据、原停止证明分别保留。当前真实新一轮W0及所有后续结果仍待实际验收，不能提前宣称通过。


### 21.5 第四轮单任务全链最终验收（2026-12-06）

独立目录 `/data-training/lyt/outputs/ours_task15_a12a4_interface_brief_rerun03_i1_o1_2gpu3workers_full_20261206_201634/` 已实际完成，`status=complete`，总墙钟 **5206.007 秒（1小时26分46秒）**。task15、GPU2/4 各三 worker、1 内轮/1 外轮、原 Fix、开发 seed1–12/validation13–24/held-out25–48、模型部署与服务、阶段3000秒、策略300秒、启动/收尾600秒及最多两次收尾重试均保持。冻结身份为 `cd741d5f3774c6d51a10a600bf70712d856038c568d47aed81757a614860e11b`；启动后468份生产源码与26份测试文件均无漂移。没有为读材料或代理质量分析增加Agent、数据库、复杂兜底或新权限过滤。

**工程全链与原清理通过；完整方法验收未通过。** A3/p01 原生会话第10、13、14响应在本地计算公开抓取提案的standoff/tilt/轴向偏差与逐case minTilt表，超出只分析输入结构/分布的边界；没有发现直接导入执行提交的tool.py，但这些代理质量比较仍违反sole-execution。证据 `monitoring/a3_execution_boundary_review.json` 与原生call_id/会话SHA完整保留。正式Host的固定评分与可信物理收据通过，不能补签模型行为合规；本轮成绩作为工程观察记录，不作完全合规的方法实验结论。通用Bash授权保持，本轮没有添加命令/AST意图过滤、次数配额或继续盲目重跑第五次。

| 实际阶段 | 交付与结果 | 原阶段/并发区间秒 |
|---|---|---:|
| CPU | 364项通过、零跳过；包装375.145秒；T01–T18索引有32条现有行为测试定位（含跨项复用） | 373.995 |
| W0 | 12/12可信，任务2/12 | 958.407 |
| A12 | 一次业务、两个问题；p01/p02固定16/12 quality case，均覆盖十二开发seed；实际原始值/四元数约定逐例核对无已知不匹配 | 784.084 |
| A3/p01、p02 | 每问题三个新实现、固定五条hard smoke；84条正式同epoch比较；均第一内轮READY，各只交接Top1；上述本地代理计算违规单列 | 98.545 / 47.583 |
| A4 | 两个完整程序集、一次native self_test最终全集通过；未观察到mock/替代模拟器或阶段内run_task执行 | 360.551 |
| 新开发执行 | 两程序各12条可信，任务分别2/12、3/12；开发按原任务成功优先选92b35e52… | 917.601 |
| A5 | 真实调用与固定epoch质量证据后维护；锁定30项不变、增加两个Top1，池32项 | 65.596 |
| validation | 初始0/12、最终1/12，24/24可信；mean_progress 0.00/0.08；按原validation选择92b35e52… | 873.126 |
| held-out | 仅validation胜者运行，24/24可信、任务2/24（8.33%）、mean_progress 0.08 | 960.496 |

实际全部84条请求均可信终态，UNKNOWN=0、未捕获策略/基础设施执行错误=0、恢复/重试=0。上表物理区间取原resident最早request_received_at至最晚request_finished_at，不把并行worker累计秒数当墙钟；两个A3业务并行，不能把它们相加冒充阶段并发耗时。开发36条采证归档中位17.968秒、最大55.446秒；validation/held-out没有相同归档指标字段，保留缺测而不填零。各阶段六个原resident均已停止，十八份原服务终态请求绑定与整树停止均true；最终409个记录owner无匹配存活，198份原supervisor停止证明无未确认项，两卡原MPS stopped=true，controller退出且读取错误零。停止后重新验证84份trace、209701个文件引用、132005个唯一inode及6519791826唯一字节，全部原SHA一致。后来的PID消失不替代原停止证明，前三轮interrupted/final_clean=false仍保留。

A5入池的p01/p02分别实际调用36/5次、runtime全部returned、output_quality分别36/36和5/5 pass；没有声明execution_effect，所以是not_requested而非pass。任务结局为整个程序的联合结果，不证明两个组件独立收益。固定p02十二个source seed的inputs内容只有一个不同SHA；保留原context身份、采样、分类和固定分母，不自行去重减case。p01的空/畸形提案不是已测试拒绝分支。生成preparer残留手工codec/诊断和未使用缺省分支，只验了本轮实际映射，未证明任意未来缺参输入都正确。66条原公共API raised单列在public_api_errors.csv，包括IK无解等已捕获动作错误，不将其混成基础设施故障，也不据此推断所有任务失败的因果。

| 角色 | 原生模型响应 | 内部工具操作 | total token（按§1.4） |
|---|---:|---:|---:|
| A12 | 130 | 146 | 8,799,362 |
| A3（两个问题） | 36 | 43 | 1,370,219 |
| A4 | 76 | 78 | 5,188,957 |
| A5 | 20 | 20 | 817,270 |
| 本轮合计 | 262 | 287 | 16,175,808 |

本轮input=15,924,365，其中cache=15,013,248、uncached=911,117；output=251,443，其中reasoning=157,430；reasoning已包含于output，总token不再重复相加。5次压缩、最大输入104927、工具输出1012081 UTF-8 bytes，逐响应/工具/会话SHA均对账，解析缺口零。工具字节不是精确token或系统调用I/O。四轮按response_id跨目录复核无重复，875响应、总token **54,953,081**，其中前三次中止38,777,273另列，不隐藏失败消耗，也不并入本轮任务效果；不包含此次编程对话用量。未提供适用费率，不给费用金额。上一完成实验是1问题/12case/5程序、14,552,882 token，本轮2问题/28case/2程序、16,175,808 token；虽然本轮A4观察token较少，总量更高，不作受控提速/节省结论。

实际工作节奏：A12首次问题声明第46响应、首次prepare第49响应（inputs/context包装错误）、首次成功第54响应，p02 prepare第102响应；之后一个fixture格式错误由原Host拦截并修正，一次缓存复查，最后为event fixture补全后重检。A4第20响应开始写业务源码，第51响应写生成器，第52响应字符串替换不匹配，第57响应首次写成两份完整submission，第75响应一次native全集检查通过，第76响应结束、其后无工具调用。当前60361字节业务源码已在初始brief按原SHA以原文多行提供。A5首次检查第14响应已通过，却又修改说明并第18响应复测，第19响应读收据；这种额外工作不能归因于真实格式失败。原生取证发现53组重复文件引用，其中9组可核实重复完整读取、13次额外完整读取（A12五组/八次，A4四组/五次）；不是OS打开次数全量，也不能把每次重复都断言无效。相同完整Bash命令重复为零，不代表没有重复查询子操作或重复内容。原生Reader减少材料铺开，没有消除环境探索、重复读、生成返工或所有检查后编辑；效率机制不能宣称全部实现了预期模型行为。

同一fixture/前后独立进程各五样本的CPU结果仍为A12构包中位104.851→9.839ms；受跟踪证据读取33,562,071→7,112bytes、构包材料逻辑字节33,806,093→233,732，不含后生成的brief/task_packet、不是全磁盘/模型token。新A12/A4 fixture brief为21408/18963字符，原始source/context、inputs、分类与正式score保持；原生读取0.000806→0.003796秒，亦如实保留。OS冷缓存未受控，不能将其外推为GPU/模型因果提速。

原生调用有效示例（本轮A12第40响应实际使用）：`packet_read({"materials":{"operations":["sample_grasp_pose"]},"view":"summary"})`。materials仅A12，operations/entry_ids择一；A3只读本问题冻结公开case且api=None，A4/A5无source_index能力。统一显式根Reader的分页/完整导出不改变prepare来源或检查身份，源码/合同/依赖修改仍受原校验。真实本轮使用Codex CLI及原DeepSeek部署；直接DeepSeek harness后端为CPU运输/分派行为覆盖，未另跑其GPU全链。600秒收尾失败后的两次重试及病理MPS故障分支本轮均未触发，只有此前CPU故障注入，不声称完成相应GPU故障注入。未来任意模型/驱动状态和任意critic数学正确性仍不作保证。

完整report.html/report.json、attempt_comparison.csv/json、逐响应和内部工具取证、阶段/逐seed耗时、原owner与证据哈希证明均在上述数据目录。acceptance_cpu包含最终changes.patch、25文件差异清单、删除文件清单（空）、函数位置索引和T01–T18行为索引；删除的是被替代的默认bootstrap/全量取材调用链与重复投影代码，没有整文件删除。唯一规范修改前全文/任务书/SHA归档在数据盘；最终规范副本另存documentation_archive。所有14份stage私有/tmp绑定在数据盘，项目outputs为空，无兼容symlink；未删除原失败或唯一执行证据。


### 21.6 用户指定的项目内报告与分析包（2026-12-06）

用户明确要求参照 `ours_task15_v6_followup_i1_o1_2gpu3workers_partial_run_report_20261205`，将本次结果与分析文件放到项目根目录。已建立 [第四轮 A12/A4 完整工程测试报告](ours_task15_a12a4_interface_brief_rerun03_i1_o1_2gpu3workers_run_report_20261206/report.html)，对应目录提供 summary.json、22张CSV、冻结程序与问题/critic交付、Host原收据、case输入/context/候选输出/测量载荷、原生工具取证、CPU/性能证据、diff/删除清单、逐seed与阶段耗时、媒体/原日志索引及完整report_bundle.zip。没有独立A3回放，不建立伪造回放目录；本轮262响应/287工具/16,175,808 token，与前三轮中止成本分列。A5依据的41次开发调用和全实验115次生成工具调用明确分开；10次native self_test与9份唯一Host收据的差别来自一次缓存命中。

报告首页、summary和verification明确区分工程complete与方法NOT_FULLY_ACCEPTED；A3在native self_test之外作几何代理比较、重复读取/返工、固定案例泛化限制、直接harness GPU及故障注入未验收项均保留，不将ZIP/统计校验通过当作方法通过。六候选score_q已与原Host汇总逐项一致，84条可信执行/28个固定case/84条正式测量与阶段预算、token五字段、18个resident、原owner清理均对账；报告580个文件（含包/校验元数据），22张CSV，本地超链接和ZIP CRC/成员SHA全部通过。report_bundle.zip为4,483,905字节，SHA256=`8f7591153424fb097f0b7bc03197c52f1c290dde8e91ecc3eed54c61aef2a088`。

这次仅离线整理与复制衍生分析包，未运行模型/GPU/critic或新增CPU实验，未修改运行时代码、case、评分或原恢复机制。数据盘报告原件在 `/data-training/lyt/outputs/ours_task15_a12a4_report_export_20261206_220828/`；原始实验、日志、会话、视频、缓存和全部前三轮失败证据仍在原数据目录，未搬移/覆盖，项目outputs仍空且没有兼容symlink。local_copy.json记录本次明确授权的项目内副本来源；checksums.json/package.sha256.json核验本地包。规范更新前后全文及SHA保存于该导出目录的documentation_archive，不另立架构Markdown。

## 22. 公开坐标合同、可读投影与 A12 authoring（2026-12-07，CPU 验收完成）

### 22.1 实施范围与根源修正

完整读取用户 todo.md、AGENTS.md 与现行方法后，在当前 HEAD 本地修改。没有重置后续有效修复、上传、推送或合并远程分支。原始目标文档的完整副本和校验信息保存于 `/data-training/lyt/outputs/ours_public_contract_authoring_20261206_234443/archives/`；todo.md 保持用户字节。当前方法同步 §3.1；§3.3 的两个待定方法选择原样保留。

| 文件组与关键函数 | 修正的通用问题 |
|---|---|
| 公共 JSON、contracts.resolve_coordinates/load_public_contract/coordinate_guidance；manifest.public_tool_catalog | 单一 Lift2 TCP 定义、专用引用展开、独立副本、未知/循环拒绝；普通 $ref 保留；去掉白名单丢元数据及工具名特判 |
| lift2_prompt、aspire_workspace、perception/navigation 的 registry 摘要 | Ours/ASPIRE/CAP-X 同源坐标；公开用途摘要排除原来的具体任务调用示例；不改 API 集合或机器人函数实现 |
| packet_reader.Reader.materials/query/read_sections、stage_tools | 原证据/解码值/展示分层；先 codec 恢复；case_fields/material_fields 显式顶层投影及结构化错误；完整导出/分页；共同合同和相同输入仅展示去重 |
| summaries.result_observations/execution_facts；views.task_packet/render_brief | 从授权 monitor 提供 returned/raised、False/0/null/缺字段/未记录等事实；深结构留待按需读取；A12 目录保留用途、依赖、副作用与坐标查询；A4 完整当前业务源码保持 |
| authoring、validation、critic_template、A12/common/A3/A4/A5 prompts | validator 共享机械字段/枚举/签名/fixture 规则生成参考；A12 可选机械构造器与显式参数绑定；原 loader；删除重复格式说明与 Python 默认阈值；简洁工作步骤及明确完成条件 |
| trusted_checks.stage_status、preparation.verify_prepared_request、agent.stage_runtime_revision | 复用原冻结请求和精确 binding/回执，按问题派生当前状态与导出版本；新 helper、catalog、公共 JSON/resolver/投影源进入既有运行时身份 |
| validation.a12_static_diagnostics/fixture_preflight、self_test.run_critic_self_test | 在原静态预检汇总独立语法/格式/签名/fixture 错误；损坏行不遮蔽其他合法行，跳过依赖完整集合的检查；不在 Host 未隔离执行提交代码 |

### 22.2 科学协议与权限保持

每外轮一次 A12、1–3 个问题、每内轮三个新候选、配置内外轮上限、READY/Top1、全局＋五方向来源、Q/Rebuffer、完整 context→case 采样、分类、完整分母、seed balancing、真实开发成绩优先、A5 原维护职责、validation/held-out 及可信物理收据保持。原数值边界、gate/READY/atol、独立答案和必需 fixture 覆盖未放宽；MAX_FIXTURES 仅从原值 64 提取共享常量。没有新增 Agent、模型会话、响应/调用硬预算、经验数据库、重试兜底或新检查工作流。

首次成功 prepare 仍冻结问题/use_plan、target、preparer 与真实 cases；之后完成 critic/fixtures，最终 native self_test 绑定当前字节，由原 accept_critic 冻结 epoch。不存在看分后重采、自动解冻、自动填科学判断或将 output_quality 当物理成功。A12 helper 不向 A3/A4/A5 发布；A3 公共 case、A4/A5 和历史来源授权保持，SHA/路径/符号链接和 stage/workspace 检查持续生效。原始物理坐标转换与通用四元数数值函数没有修改。历史 target、critic、fixture、执行记录与报告均未改写。

### 22.3 实际 CPU 验收

最终命令：`PYTHONPATH=.:scripts/ours/tests python -B -m unittest discover -s scripts/ours/tests -p 'test_*.py'`，使用 `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`。**391 项全部通过，0 失败/错误/跳过；unittest 实际耗时见日志，外层墙钟 388.251 秒。** 测试期间生产代码、提示与测试源 SHA 保持不变，完整清单见 `cpu/accepted_result.json`。新增 `test_public_authoring.py` 27 项覆盖非平凡 +X/-接近位移、原始抓取模型→TCP、world/base 与四元数顺序、q/-q/非法数值、JSON→catalog→Pool→各 brief→Reader、ASPIRE/CAP-X 同源、codec/投影/完整分页重建、去重关联、三类 fixture、独立副本、显式绑定冲突、无未隔离代码执行、状态/收据/问题隔离及新源身份。

初轮 88 项中 2 项失败（公开说明 tuple→JSON list、通用 frame 字段漏传），扩展 160 项和首轮全量 391 项各保留 1 个目录用途示例残留失败；两处 registry 摘要的任务示例均已从源排除，未删除或削弱原“无 worked example”断言。修正后的 58 项定向检查及前一轮全量 391 项均通过；最终补明 case 对象访问格式后再次执行上述完整 391 项。所有失败日志保留于 cpu/，未覆盖旧结果。故障注入产生的 MPS unavailable、KeyboardInterrupt、policy error 为对应测试预期路径；NumPy format 3 与 requests 依赖警告未被隐藏，完整测试结论通过。

### 22.4 静态体积与格式对照

中性输入与声明相同；六个公开 API、Float64 12,000 元素、RGB uint8 数组与 tuple；独立 before/after 源进程。以下为实际 JSON/brief 字符或字节，不换算模型 token。

| 测量 | HEAD 基线 | 最终修改 |
|---|---:|---:|
| A12 brief 字符（相同六个 API） | 13,423 | 17,787 |
| A3 brief 字符（相同六个 API） | 12,049 | 16,954 |
| A4 brief 字符（相同六个 API） | 12,281 | 17,186 |
| materials summary 首次响应字节 | 1,435 | 1,616 |
| materials full 完整表示字节 | 206,041 | 239,767 |
| materials full 中内部 npy 编码字段数 | 2 | 0 |
| 双 case 相同输入完整展示字节 | 170,302 | 85,683 |
| 双 case 保留关联数 | 2 | 2 |
| 同一 prepared case 重复查询的合同副本数 | 2 | 1 |
| 中性 fixture authoring 示例代码字符 | 412 | 361 |
| 受控格式检查调用数（含最终通过） | 3 | 2 |

三类 fixture 格式经过原 validator，显式相同科学输入的 canonical 记录/答案摘要一致；中性示例 1,350 字节保持。格式检查调用数是对两个独立错误的受控 CPU 修复（含最终通过），没有新模型会话，不能解释成 Agent 真实返工回合下降。共同合同 2→1 测量来自同一个 prepared case 的重复查询，不是新增正式案例。两份不同 case 的相同输入按实际完整内容身份共享展示，所有身份关联仍保留。

初始 brief 增大，原因是补齐公开用途、坐标、依赖与完整 authoring 说明；数组 full 的可读值也可比压缩 npy/base64 更大。summary 添加 dtype/shape/数值/非有限信息及准确 full 查询入口，比原编码结构预览略大。这些均如实保留；收益在字段选择、可读信息、共同元数据/重复输入和机械交付，不声称所有材料都变小。A3/A4 完整必要接口及 A4 业务源码不为尺寸指标牺牲。

### 22.5 CPU 耗时与语义对照

复用未修改的 `scripts/ours/benchmark_r2_cpu.py`；HEAD 基线归档与最终源码共享原始不可变 fixture，同 Python，串行执行。各索引/装配/读取五次；1/2/3 问题 prepare 为单次测量，含真实隔离 prepare/score worker。OS 缓存及机器其他负载未控制，不作统计显著性或普遍加速承诺。

| 操作 | HEAD 基线 | 最终修改 |
|---|---:|---:|
| ContextIndex 构建，5 样本中位数 | 2.883 ms | 2.944 ms |
| 公共＋所选方向装配，5 样本中位数 | 44.130 ms | 45.360 ms |
| A12 轻量装配，5 样本中位数 | 9.670 ms | 10.092 ms |
| 两次材料读取，5 样本中位数 | 3.791 ms | 3.867 ms |
| 1 问题 prepare＋隔离评分，单次 | 1.588 s | 1.473 s |
| 2 问题 prepare＋隔离评分，单次 | 3.049 s | 2.914 s |
| 3 问题 prepare＋隔离评分，单次 | 4.643 s | 4.482 s |

对照 11 项语义不变量全部为 true：原 source 选择、全局/方向记录、每问题 11 个尝试/8 个有效/3 个明确 InputUnavailable、源/seed/解码输入、score_q=1,500,000 及逐例分数保持；quality/expected_rejection/unscorable 三种中性分类和独立评分保持；完整 A4 业务源码保持；初始原始 context 读取和诊断 prepare worker 均为零；双 case 关联保持；canonical 独立 fixture 不变。原始 fixture 的 SHA 前后逐文件复核。新运行时/preparation 身份导致的版本/case hash 改变单列，未要求旧 hash 复用。全部原始样本、命令、JSON 和 SHA 见 `performance/comparison_final.json`、`accepted_execution.json` 与 `original_fixture_sha256.json`。

### 22.6 交付、删除与仍未验收

实际本地补丁、干净 HEAD 副本应用检查及重建后逐文件 SHA 位于 `/data-training/lyt/outputs/ours_public_contract_authoring_20261206_234443/diff/`；完整验收索引见同目录上层 `acceptance.json`。本次删除文件清单为空；被替代的目录白名单/工具名特判、重复 critic 说明、模板默认阈值与重复角色提示段落已在原文件中删除。没有新兼容层或第二套 Rebuffer/奖励库。项目 outputs/ 为空，测试、缓存与临时目录均在数据盘；没有推送或远程合并。

本次按任务要求未运行新 GPU/模型实验；机器人真实执行、真机完整流、模型实际 token/费用/响应数/返工及未来职责遵守效果仍待新实验验收。CPU 坐标/隔离/收据测试不代替物理实验，也不证明任意 critic 的科学正确性或保证 Agent 不再犯错。此前 §21 的方法未通过记录保持原结论，本次不改历史成绩或补签。

## 23. 7a927365 读取链路与合同修复（2026-12-07，R1–R6 CPU 验收完成）

### 23.1 基线、边界与实际差异

完整阅读用户 589 行任务书，起点 HEAD 为 `7a9273654305e519b9f8ce4ad370fc16851705ca`，开始时仅用户任务书未跟踪。按要求依次实现 R1/R2、R3、R4/R6、R5，再合并最小英文提示与 reference 变更；没有回滚较新修复。原文完整归档与 SHA 位于 `/data-training/lyt/outputs/ours_7a927365_interface_fixes_20261207_015035/archives/`。§3.1 同步现行接口；历史 §22 的成绩和材料不回填。任务书本身保持用户字节，不计入本轮补丁。

| 项目 | 实际修改文件/函数 | 原触发与修复后验证 |
|---|---|---|
| R1 | preparation.prepare；authoring.reference 的公开摘要说明 | 原官方 prepared_query 请求 summary，但 bundle 缺字段，返回 ProjectionError。现在从同一 public_summary 发布版本/当前 bundle，并复用于 native/Host 返回；真实 Stages 中直接解析 brief 的实际示例及 stage_status.prepared_query 并经 StageTools 执行，均成功 |
| R2 | agent.Stages.run；views.task_packet | 原 helper 实际发布但 material 不含其内容，source_entry 静默漏注册。现在一次求值原 role 白名单、固定 bytes 同时发布/索引，material/assets/runtime 冲突拒绝、同内容复用；三 helper 的实际文件/SHA/原生函数查询一致，缺文件明确失败 |
| R3 | packet_reader.Reader.query | 原 full_query 丢 include_reference_diagnostics。现在保留未指定/false/true 与投影、problem_id；实际 follow-up 仍带 config/references/assets/unavailable 等诊断；无旧 offset/version，大数组通过原版本分页读完 |
| R4 | lift2_tool_contract.json 的 tools.solve_ik.reference_point | 原输入参考点无条件写 gripper_center。现在说明请求 EEF 原点仅零 offset 时与 TCP 重合；保留既有 WXYZ/world、默认零 offset 和原公式；未改物理代码 |
| R5 | self_test.run_critic_self_test；validation.a12_static_diagnostics | 原静态预检固定默认 fixtures，使合法 override 被阻断；越界拒绝后 finally 仍可能读/hash 该路径。现在先 resolve/验证 submission 边界，预检/原验证/执行/报告/hash 共用授权路径；相对 cwd、绝对及 submission 内兄弟路径均保留，越界/symlink 在读/hash 前拒绝且 hash=null |
| R6 | contracts.resolve_coordinates/load_public_contract | 原递归进入 properties.coordinate_ref 导致合法 schema 报未知坐标引用。现在只解析 tools 元数据及显式定义链，schema/业务数据 deep copy；未知/循环/冲突继续拒绝，各工具/下次加载独立 |

trusted_checks 的 prepared_query、stage_tools 的 native schema、manifest/case_data 与 ASPIRE/eval 生成出口经核验保持实现；无不一致时不制造 diff。原 A12 published_runtime_files 白名单与 A3/A4/A5 目标/交付物未变，未发布 checker runtime。仅 common/target_critic 与 authoring 的通用读取说明更新：先选择问题、再定向取材；准备后读公开计数/preview，helper 按具体函数读，follow-up 保留诊断。无新的阅读收据、思考报告、调用预算、Agent 或模拟器。

纯 packet 单元夹具补齐真实允许 runtime 材料以满足必需 helper 断言；关键 R2 回归使用实际 Stages 装配和 native Reader，不用手工 material 注入代替。受影响的 benchmark_r2_cpu.py 同时固定/publication 这批 helper bytes 后生成 packet，并单独完成前后入口回归。

### 23.2 复现与 CPU 实测结果

受支持解释器 `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`：Python 3.11.16、NumPy 1.26.0、SciPy 1.15.3、imageio 2.37.0。未改变生产解释器、Landlock、隔离配置、fixture 要求或科学规则。任务书提及的审查环境 25/27＋2 项环境受阻和另 18 项通过，是该次审查记录；不把它改写为本机完整验收。本机开始时原 test_public_authoring 的 27 项实际全部通过（4.364 秒），这些既有测试没有捕获上述生产接线问题。

在独立归档 `7a927365` 源码上执行六个复现方法，六类缺陷均触发；共记录 5 个失败断言及 2 个预期异常（R5 的缺失/损坏默认文件为两个 subtest），0 skip；不是 7 个不同任务，也不是环境错误。R6 仅为合法合成 schema 复现，不能写成历史真实 run 已发生。完整 old-source 路径、错误和命令在 `reproduce_baseline.py`、`cpu/baseline_reproduction.log/json`。

修复后受影响的 65 项回归通过（64.733 秒）。新增 `test_interface_review.py` 共 22 项通过（10.208 秒）；最终追加原跨问题收据检查后一并重跑 23 项通过（22.416 秒）。最终完整命令：

```bash
PYTHONPATH=.:scripts/ours/tests PYTHONDONTWRITEBYTECODE=1 \
OURS_TEST_OUTPUT=/data-training/lyt/outputs/ours_7a927365_interface_fixes_20261207_015035/cpu/accepted \
TMPDIR=/data-training/lyt/outputs/ours_7a927365_interface_fixes_20261207_015035/tmp \
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover \
  -s scripts/ours/tests -p 'test_*.py' -v
```

**413 项全部通过：0 失败、0 错误、0 环境错误、0 跳过；unittest 391.189 秒，外层墙钟 392.256 秒。** 生产/提示/测试源哈希在本次执行期间不变；完整命令、环境、SHA 在 `cpu/accepted_result.json`，全量逐测试结果在 `cpu/accepted.log`。初次集成运行包含导入 TestCase 导致的重复发现，实际 40 项中 2 项为测试断言问题（brief JSON 转义匹配、native 拒绝消息字面值），已改为解析并执行实际 brief 查询、核对 native 唯一 problem_id schema；未删科学断言。另一次完整执行为补新增收据断言的缺失 identity 导入而主动中止（returncode=-2），owner 与中断日志保留在 `cpu/full_interrupt_owner.json`、`cpu/full.log/full_result.json`，不计作通过。最终 413 项覆盖修正后的全部测试。故障注入的预期 MPS/KeyboardInterrupt/policy error 和既有依赖警告保持原日志，未隐藏失败。

### 23.3 生产链覆盖与协议不变量

- 实际 prepare → 两份公开 bundle → stage_status/brief 实际生成查询 → StageTools.packet_read。固定 summary 的 12 个公开字段与 native 返回一致，仅相对 inputs 路径，不含 Host request/source index/trace/traceback/时钟；重复调用不新跑 preparer，发布后冻结前中断重入的 bundle 字节不变；原空 case 不冻结，未选 operation 的 seed 仍计入原覆盖分母，非法字段与角色仍拒绝。
- 实际 published_runtime_files → Stages → 文件/SHA/sources → native 函数查询：authoring.event_fixture、critic_math.distance3、case_data.load_prepared_case 均可直接读；不存在函数仍拒绝；A3/A4/A5 无新增 authoring、helper ID、checker 或准备权限；不同内容冲突在模型 backend 前失败。
- summary → 返回的 full_query → 完整同一 case/输入及相同诊断选择。显式 false、true 和未选择均保留；12,000 元素完整数组经原 export_version/continuation 到结束，首屏不冒称完整。
- offset=0 与非零 offset、非平凡 EEF 旋转及非零 base 位姿：调用真实 IsaacLift2Runtime.solve_lift2_ik_world 与真实坐标转换/目标构造，只有重型求解器被替代，捕获实际目标矩阵；include_lift 两分支均覆盖。共享 JSON→resolver→catalog→真实 Ours brief/Reader、真实 ASPIRE api-reference 及 eval/CAP-X 提示同源。原 physical TCP 的 +X/+Y/+Z、原始模型转换及各接口四元数/参考系沿既有测试保持，robolab/core 未改。
- CLI 默认文件、默认缺失/损坏＋合法 alternate、cwd 相对/绝对/兄弟目录、损坏 alternate 多条错误/实际行号/实际 SHA，以及外部路径/外指 symlink 的读/hash spy 均覆盖；原独立配对、boundary、四类 gate、完整 plan/隔离执行仍运行。native self_test 仍只接受 problem_id；CLI 报告不产生或替代可信 receipt。
- 原真实 prepare 冻结、完整 context 来源与 Q/Rebuffer、case/classification/共同分母、seed balancing、正式评分、READY/Top1、A4 任务成功优先、A5 维护、validation/held-out 不变。p01 最终源/输入改变会使自身旧 receipt 失效、p02 保持，合法交错问题新增不使未变问题过期；将 p01 receipt 放到 p02 预期文件名仍拒绝。只产生正常新 revision，不恢复混用旧 runtime，不回填历史材料。

### 23.4 额外 CPU 入口对照、Token 与未验收范围

受影响 benchmark 入口在完整 suite 后对 `7a927365` 归档源与最终源使用相同原始 fixture、相同受支持 Python 串行执行；命令/耗时/全部样本保存于 `benchmark/execution.json` 与 before/after/metrics.json。五项核对全部通过：原来源选择、prepare 解码 I/O/源/seed/尝试/有效/排除/逐例分数与 score_q、原始 fixture 字节、完整 A4 当前业务源码、诊断阅读不调用 preparer。revision/version/case hash 的改变按原机制接受，不拿旧 hash 相等作为要求；CPU 数据不解释成物理任务成功率或普遍性能收益。

上述R1–R6验收当时为CPU范围；后续§24已真实完成三任务的模型、GPU执行、验证、held-out与退出验收。实际响应、token、阶段耗时、工具错误和物理成绩另表保存，但没有同工作量、同GPU/主机负载的严格前后对照，不能据此声称响应、上下文或物理成功率的改善由本修复造成。计量仍按§1.4提供方单响应usage口径，不重复加thinking。summaries.py高基数字符串/路径直方图的潜在上下文开销不在缺少对照时被改写为确定收益。

### 23.5 本地交付与清理范围

实际补丁与逐文件 SHA/干净 HEAD 重建校验在 `/data-training/lyt/outputs/ours_7a927365_interface_fixes_20261207_015035/diff/`，总验收与日志索引在同目录上层 `acceptance.json`。删除文件清单为空；没有新兼容层、奖励数据库、重试机制或并列规范。项目 outputs/ 无新输出；所有测试、日志、缓存、临时 workspace 和原始复现放在数据盘。用户任务书保持原字节，历史规范/成绩/报告/收据/模型日志未改；没有 commit、push 或 PR。尚未完成项仅为上述真实模型/GPU 效果与后续证据需求，本机 R1–R6 的 CPU 修复无环境阻塞。

2026-12-07 用户要求清理修改时的一次性测试脚本：两轮共 10 个复现/汇总/验收脚本已从活动资料目录移出，原文及 SHA 归档于 `/data-training/lyt/archives/ours_modification_helpers_cleanup_20261207_023734/source_scripts.tar.gz`；7 份解包基线或补丁重建副本经逐文件验证与 baseline_source.tar＋对应 patch 完全一致后删除。保留正式回归测试、固定 benchmark、原始 CPU 工作区/日志、结果、补丁和唯一执行证据；未改变运行代码、测试代码或原验收结论。当前资料索引已改指向基线压缩包和清理清单；原始命令中的历史路径保持记录。清理清单：`/data-training/lyt/archives/ours_modification_helpers_cleanup_20261207_023734/manifest.json`。


## 24. 最新架构三任务 5 外轮／3 内轮实验（2026-12-07，完整运行与清理验收完成）

后续用户质疑44/72→6/72的归因，已补充[最终代码／失败轨迹／随机性／原生响应诊断](ours_three_tasks_15_12_11_o5_i3_6workers_completed_run_report_20261207/analysis/program_and_variance_diagnosis_20261207/DIAGNOSIS.md)。旧466项运行源码由原HEAD＋启动diff重建并逐SHA对应；当前469项仍等于本次冻结版本。两次初始Fix业务源码相同，但最终开门/抽屉本次保留Fix，上次为演化策略。抓杯旧24次真实抓取全为水平接近且工具返回成功，新50次无水平接近、37次近竖直、12次返回成功；抽屉新20/24终态有效入位计数为0、IK raised247对旧13，另2条在自身视觉测量0.142/0.150m时按Fix的0.135m目标结束而正式F。正式0.18m评分函数未改，审计阈值不回流Agent或系统默认；该早停只对应2条，不能解释全部失败。492条执行及1974项源文件、6程序119项冻结文件、5828响应/6429工具请求已离线核验。Ours/ASPIRE同范围响应4079/1749为2.33倍，每响应输出约989/985、reasoning约594/530，不足以由累计时间推断“单次推理不足”。已记录本次20个旧计时回调外的原生工具异常及32个投影错误，原统计口径和原收据保持。当前结论仅为本次产出策略不同且效果较差；尚未做同环境冻结程序交叉重放或重复完整模型搜索，不能认定新架构期望性能普遍退化或量化噪声贡献。此轮未启动新GPU/模型、未改运行代码/历史分数/科学协议，只新增派生分析。

按用户本次明确指定，完成记录的分析副本整理到项目根目录 [ours_three_tasks_15_12_11_o5_i3_6workers_completed_run_report_20261207/README.md](ours_three_tasks_15_12_11_o5_i3_6workers_completed_run_report_20261207/README.md)：含完整报告、成绩/耗时/token表、配置与CPU日志、76份原生会话、744组执行记录、52个程序及76阶段交付归档、进程/MPS证明和逐文件SHA。原始实验、视频与大型材料仍在下述数据盘目录；未移动或改写原始记录，未混入此前中断批次，没有新增实验或临时测试脚本。项目outputs保持为空；此目录是用户要求的报告副本，不是另一份架构规范。

2026-12-07 补充只读[逐阶段与历史横向分析](ours_three_tasks_15_12_11_o5_i3_6workers_completed_run_report_20261207/analysis/comparison_20261207/ANALYSIS.md)及同目录15表Excel：展开76阶段、25问题/31内轮、15外轮的输入/输出/缓存token、Agent活跃时间、Host评分后内轮完整时间、物理执行和官方成功率。按§1.4重读本次、最近完整三任务Ours（12/02 0724）及同Fix来源ASPIRE（11/10）的原生收据，三账本无响应ID交集；216条最终held-out逐条与原生oracle对应，2568项读取来源SHA不变。主模型成本均排除共享Fix、包含各自演化维护/协调器；ASPIRE独立收尾不摊入五代。新/旧Ours总token为259158061/587040845（减少55.85%），批次墙钟21776.221/32907.992秒（减少33.83%），但held-out为6/72对44/72；历史ASPIRE111180716 token、27/72。当前平均单响应输入62546对旧53913，增加16.01%，不能把总用量下降解释为上下文变小。旧抽屉第二外轮12/12早停，当前五轮均0/12；方法/工作量、资源、历史环境不同，不作受控因果收益结论。另澄清旧128个原生模型阶段虽均结束，其首轮motion/recovery两个A12交付原件为拒绝（126接受/2拒绝），均保留成本；本次76接受/0拒绝。原阶段文件、科学协议、分数与历史报告不改，仅增加派生分析及索引。

**最终有效完整实验**：`/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253`。原控制器于北京时间2026-12-07 04:45:49启动、10:48:45正常结束，墙钟21776.221秒（6小时2分56秒）。三个任务各六真实worker、五外轮上限／三内轮上限，实际均以MAX_OUTER_ROUNDS冻结；所有代码改动仅在本地，HEAD仍7a927365，运行源码469项全程保持启动SHA。此前两个部分/取消实验保留原证据，不混入本表，不覆盖其历史分数。

|任务|W0|开发最终赢家|独立validation|最终held-out|
|---|---:|---:|---|---:|
|task15 抓杯|2/12|3/12|初始和冻结程序各1/12；原并列规则选择冻结程序|1/24，seed26|
|task12 开门|2/12|2/12|0/12|4/24，seeds30/37/45/47|
|task11 开抽屉|0/12|0/12|0/12|1/24，seed38|

正式汇总6/72（8.33%），72条held-out均真实执行。该结果证明已运行链路与验证/清理机制完成，物理任务效果仍低，不宣称新方法提升、所有工具调用成功或未来不会报错。全部744条原生记录（开发624、validation48、held-out72）实际执行文件SHA、冻结程序、seed、phase和原始任务成绩均对应；432个MP4保留。源码差异、逐条执行表、模型收据和最终报告在`analysis/`，报告入口`analysis/verification_report.md`。

76阶段（15 A12／31 A3／15 A4／15 A5）全部接受、0拒收、封存目录齐全且无pyc；15外轮各一次A12，25问题、31内轮、93候选，10个多问题外轮有真实并行重叠，三候选/三轮上限、固定epoch/完整分母、每问题Top1与READY早停均逐项核对。20 READY、3 MAX_ROUNDS、2 INSUFFICIENT_EVIDENCE保持真实含义。十五开发矩阵768行含588鲜执行和180复用，逐程序十二seed及任务成功优先无违规；第三任务最后冻结后，三私有分支无冲突合并到`740a5a7bfbb59780c217ef3f5f4c275e76c9775e89b085b42560c8033f08790b`。

所有原生任务收尾和资源退出验收完成：11538份原始ProcessJobs请求指纹/job_id/subreaper stop_scope及停止证明通过，23130个记录进程身份无同身份存活，无inspection error或缺终态；原三个MPS daemon作业与三个观测server PID均已停止，资源owner释放，三份原cleanup.stopped=true、无quarantine。控制器及只读观测器已自然退出，GPU3/4/6回到外部基线。证据`monitoring/final_original_owner_and_stop_proof.json`、`final_mps_owner_proof.json`、`final_mps_observed_server_absence.json`及分阶段原收据；不补签或重写历史执行记录。

CPU回归416项全通过（0失败/错误/跳过，unittest395.361秒、墙钟396.522秒），CPU验收所涉95源码/测试SHA仍一致。对照前次413项392.256秒的用例数和负载不同，不作速度收益推断。本轮根因修复仅为campaign局部历史取消隔离和工作区普通Python导入禁止默认写pyc，另三项真实回归；原科学算法、Q/Rebuffer、采样、fixture、READY/Top1、验证选择、held-out及既有600秒收尾/两次恢复机会未改。新增GPU批次未触发收尾失败重试或开发全成功早停，也未实际产生三问题外轮，不能把未触发分支冒称GPU验收。

按§1.4对已知原生收据去重计4079个提供方响应、76控制turn：input255125405（命中237441152／未命中17684253），output4032656（内含reasoning2421764），总259158061；未提供价目或账单，4079响应全部未定价，不以零元代替未知。逐响应CSV保留native_file/line，逻辑阶段/外轮/角色、工具与耗时另表；不把并行阶段的耗时之和当墙钟或从计数推断重复读文件。

资源观测有明确限制：运行期间1888个样本，GPU查询缺测21、进程查询缺测8，原观测器失败造成282.114秒连续缺口，均保留未插值。所选GPU观测显存峰值GPU3=61235MiB、GPU4=57815MiB、GPU6=63074MiB（含外部负载），不是无遗漏的绝对峰值。CPU/内存PSI曾升高，原因及耗时影响未完全定位；无本实验OOM/限额事件、无失败清理，不能据有限样本保证没有任何泄漏或作性能因果归因。原始资源和各项证据均在实验目录，项目outputs未增加实验记录。以下保留按发生时点记录的启动、失败、修复和阶段验收历史；早期“当前/尚未”只表示当时状态。


用户要求 task_15 抓取、task_12 开门、task_11 开抽屉使用最新架构测试，每任务六真实执行 worker、最多五外轮／三内轮，同外轮多个问题并行。实验目录 `/data-training/lyt/outputs/ours_three_tasks_latest_o5_i3_6workers_20261207_024730`，正式执行在 execution/；启动 HEAD 为 7a927365，使用已通过 413 CPU 回归的 R1–R6 工作树修复，另保留用户已进行的历史文档/报告清理状态，不恢复这些文件。当前方法和代码没有为启动新增策略。配置、原始工作区状态和运行源码差异在 launch/；原完整规范及 SHA 在该目录归档。

沿用原 ASPIRE Fix 来源 `/data-training/lyt/outputs/aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full`、开发 seeds1..12、validation13..24、held-out25..48、Codex 0.170.0＋codex_deepseek 配置与原预算、真实采证/评分/冻结/收据机制。三个任务同批私有池分支，task_batch_size=3；_search_problems 原 ThreadPoolExecutor(max_workers=len(states)) 已提供多问题并行，不新增 Agent 或调度平台。首次 GPU 分配依次为 4／2／7，各六 worker、组互不重叠；连续采样记录共享外部负载，监控实际显存/利用率并按用户授权在资源压力时安全调整到两卡组，不操作外部服务/其他用户任务。配置 plan/check 和三项感知服务健康检查通过；启动 469 个运行源码逐项 SHA 一致。

控制器原 PID 3056263，身份在 launch/process.json；只读每十秒 GPU/进程显存与任务阶段观测位于 monitoring/resources.jsonl/current.json。所有输出、缓存、模型会话和临时数据由原 storage_environment 指向数据盘；导航缓存 execution/navigation-cache 显式固定，种子缓存 /data-training/lyt/outputs/navigation_cache 不在评测中搬动。当前仅启动并进入 W0，尚无完整任务成绩；不宣称新 GPU 测试、模型效率、完整方法或清理验收已通过。发现问题先保留证据，基础设施缺陷根因修复并回归，依据原停止证明/恢复门禁续测；被冻结的科学输入、case/critic/fixture 与已结束评分不热改。


2026-12-07 首批单卡六 worker 实测触发资源迁移：task12 的原 Isaac 日志记录 RTX Spatial Hash Grid 显存不足；task11 所在 GPU7 使用接近 70GiB，单卡余量偏紧。按用户授权通过已验证 PID/start_ticks 向原控制器 SIGINT；原控制器退出，task15/12/11 合计 6/12/6 份 native 终态全部 process_tree_stopped=true，三份本实验 MPS cleanup.stopped=true、无 quarantine 后，依现有 --resume 门禁续测。保留原 UNKNOWN/OOM/中断证据，不删除或补签；本次没有改代码、评分、seed、预算或重试次数。新 placement 为 task15 GPU4×6，task12 GPU2/3 各3，task11 GPU7/6 各3；新配置 launch/benchmark_gpu_split01.yaml、旧停止检查 monitoring/resource_migration_01_stop_check.json，新 owner 3190394 在 launch/process_gpu_split01.json。新增GPU上有外部计算负载，持续观察真实吞吐与余量，不清理外部进程；原缓存位置保持不动。

调卡恢复后的实际进展：三个任务 W0 均为 1/12；task15 第一外轮 A12 交付两个问题，两个 A3 同时启动，各产三个候选、固定 case 为 12/8，各选一个 Top1，并在 READY 后停止，已进入 A4。此处 output_quality READY 仅为离线能力判断，不作为任务物理成功。task12 进入 A12。task11 原 A12 的显式取消记录 native_turn_state=unresolved，最后原生 checkpoint 的 terminal_seen=false；模型树停止和 lease 清理并不能替代 turn 终态证明，因此不重放该请求、不补签收据或重置预算。诊断在 monitoring/task11_resume_diagnosis.json。

另复现了独立的批次状态缺陷：旧任务取消抛出的 InterruptedError 被 campaign 无条件作为全局中断，未记录任务 interruption，且阻断批次最终汇报。campaign 现在仅在当前全局 cancelled Event 已设置时传播该异常；否则沿原有 interrupted 分支记录并等待其他任务，不合并不完整分支。新增两项回归分别覆盖局部历史取消及真正全局取消；修改前前者失败，修复后 final_flow／stage_sessions／public_process_jobs 共 52 项通过（unittest 8.777 秒，外层 9.166 秒）。差异、修改前源码、证明和日志在 repairs/local_cancel_reporting/。活动控制器已加载的原代码不热替换；公共 stage_runtime_revision 与原 capability 逐项相同，A12/A3/A4/A5、case、科学冻结和原恢复门禁均未改。

task11 需要保留旧证据后独立重做完整测试；准备目录 `/data-training/lyt/outputs/ours_task11_latest_restart_after_cancel_o5_i3_2gpu6workers_20261207_032042`，六 worker 分布 GPU7/6，各三，原问题数／内外轮／seed／Fix 来源不变。首次启动被现有 benchmark_lease 拒绝，未创建 execution、未进入模型或真机；不绕过原批次 GPU 资源预留。该启动日志及旧 task11 九个已停止 owner 校验保留在 launch/；待原批次释放资源锁后再启动，当前不能宣称三个任务完成。

第一外轮阶段性验收：task15 和 task12 的两个 A3 分别实际重叠 59.108／54.463 秒，均每问题三新候选、一个 Top1、首内轮 READY，并各交付三个完整程序；证明在 monitoring/outer01_protocol_observations.json。task15 完成 36 条新可信执行，加复用 incumbent 十二条形成 48 行完整矩阵，每程序开发 seeds1..12 各一条；三套新程序分别 3/12、1/12、0/12，按实际任务成功选 3/12，A5 后进入第二外轮。A5 自主添加两个候选，其中感知候选当前波零调用、未测试，notes 明确说明；这符合 §0 当前自主维护和取消脚本 eligibility 的决议，不能解读为该工具真机验证或独立任务收益已通过。原始矩阵和池变更分别在 monitoring/task15_outer01_matrix_audit.json、task15_outer01_pool_observation.json。task12 尚在第一外轮开发，validation／held-out／全局清理均未验收。

实际 GPU 进程父链证明 task15 为 GPU4 六个 SDK，task12 为 GPU2/3 各三个；monitoring/actual_worker_ownership_01.json 保留 PID/start_ticks 与原 native job。task15 第一外轮结束后仍是同六个 SDK，线程从早期约 240 增至 403–418，暂不能据两次采样归因为逐 seed 泄漏或宣称稳定上限；CPU／内存 PSI 未见压力，将继续观察后续轮次。单条 333.623 秒请求的 execution/evidence complete=true、策略树停止、reusable=true，已可信落为任务 F；不是收尾超时或重试。对应观察在 task15_outer01_worker_reuse.json、task15_outer01_program3_seed7_check.json；全部调卡前 UNKNOWN 和失败记录保持不改。

后续已观测 task15 第二外轮的非同步内循环：p02 首轮 READY 后停止，p01 两轮均三合法新候选、errors=[]、未 READY，再独立进入第三轮；第三轮 READY 后停止。p01 共九个唯一新版本，三轮 epoch_id 相同，p02 仅三个新版本，两问题均各交一个 Top1，无 inner_04，随后进入 A4。证据 monitoring/task15_outer02_inner03_started.json、task15_outer02_search_final.json；未观察到“三轮用尽仍未 READY”的 GPU 分支，不将其冒称实测。task12 第一外轮四程序完整 48 行矩阵包含 36 条新执行，三套新程序为 1/12、2/12、1/12；A5 后继承 2/12 进入第二外轮 A12。矩阵证明在 monitoring/task12_outer01_matrix_audit.json。469 个运行源码再次核对仅有预期 campaign.py 状态修改，其余与启动身份一致，见 source_identity_after_outer01.json；全程没有新增 Agent 阶段、调用硬预算或科学门槛。

第二外轮实际拒收及根因：task12 A12 原生 turn 正常 completed、writer/cleanup/control 均确认，最后原生 self_test 已通过；随后 Agent 删除 `problems/p01/__pycache__/critic.cpython-311.pyc`，最终 sealed 文件集合不再匹配 Host 收据，因此 rejection 为 missing or stale Host self_test receipt。按 canonical ROBOLAB_NATIVE_LS 身份重算，唯一变化为这一文件被删除，全部科学源码、声明和固定输入 SHA 相同；见 monitoring/task12_outer02_stale_receipt_canonical_environment.json。收据门禁正确，不补签、不忽略未知文件、不新增交付重试；原最终拒收永久保留。

共享 workspace_tools._tool_environment 原默认允许普通 Bash Python 导入向提交目录写字节码；两个中性导入的代码／输出相同，旧环境生成 pyc，新环境 PYTHONDONTWRITEBYTECODE=1 不生成，实测在 repairs/bytecode_environment/reproducer.json。现于唯一共享环境构造器设置该默认，覆盖前后台 Bash／两后端及既有文件工具，不改科学数据、评分、schema、真实程序执行器或采样。新增实际隔离 Bash 回归，修改前 False 17／失败，修改后连续两次 True 17、源码和提交文件集合保持不变；本次相关 103 项回归全部通过（41.668 秒，墙钟42.064秒），完整 CPU 回归仍在执行，不提前标通过。两处生产修复和三项新增回归的独立最小差异在 repairs/bytecode_environment/minimal_fixes.patch。

运行时身份变化后不能继续旧已签发阶段，本批又已有 task11 不可安全重放和 task12 拒收；因此不再等待剩余旧版本开发波完成，而保留部分结果后独立重启三个任务，避免混用运行语义。已核对原 controller PID/start_ticks 后仅发 SIGINT；原 run.status=interrupted、signal2 保留。1,925 份原 ProcessJobs request/terminal 身份和原整树停止证明一致，1,963 个记录 owner 无匹配存活，八份原 MPS cleanup.stopped=true、无 quarantine；见 monitoring/bytecode_repair_stop_proof.json。最终已落盘可信记录 task15=69（5S/64F，第二外轮不完整，无赢家结论）、task12=48（5S/43F，另原 UNKNOWN7）、task11=12（1S/11F）；取消且未可信落盘的请求不计作 F。均未冻结、未运行 validation/held-out。新的三任务实验会在完整 CPU 回归通过、实时 GPU 复核后使用同一修复版本启动，仍六 worker／五外轮／三内轮，原科学协议不变。

修复后的完整 CPU 回归已完成：**416 项，0失败/错误，unittest 395.361秒，墙钟396.522秒，生产/测试源码 SHA 全程一致**，日志和精确命令在旧根 repairs/bytecode_environment/full.log、full_result.json。前次413项392.256秒与本次用例数、主机负载不同，不据约1%的墙钟差推断性能收益。新增独立 Bash 回归验证默认字节码控制，严格最终文件集合及拒收测试均继续通过；并非 GPU 或模型全流程验收。

同修复版本三任务重启于 `/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253`，controller 3876068、只读观测 3876069；469运行源码在启动时逐项 SHA 一致，配置 plan/check 通过，CPU验收引用及原停止许可在 launch/。最终选较空且各六 SDK 具有约19GB以上估计余量的 GPU4/task15、GPU3/task12、GPU6/task11，每卡六 worker；GPU7外部负载约79%、GPU2已占38GB，未采用先准备的双卡草案，草案配置和 plan/check 单独保留。沿用原 Fix、seed、模型与预算、五外轮/三内轮、同外轮多问题并行和冻结机制；新实验全新目录，不覆盖或恢复旧拒收阶段。先前 task11 单任务准备目录已明确 superseded、从未执行，不再另启。每十秒观测记录 GPU/进程显存、CPU/内存 PSI、Host load、实际 model job 状态与 issued/accepted/rejected 阶段，当前进入新 W0，正式成绩、冻结、validation/held-out 和最终清理仍待真实执行。

新批次 W0 已实际完成：三任务各十二条可信，task15=2/12、task12=2/12、task11=0/12，无 UNKNOWN，证据 monitoring/w0_verified.json；这是新物理运行的原分数，不替换旧1/12基线或用于跨批因果结论。三个任务均进入首外轮 A12，task15/11 已各有一次原生自测通过，最终交付尚未接受；当前提交目录无 pyc。18个实际 GPU SDK 的 PID/start_ticks/父链和 HOME、TMPDIR、XDG/CUDA/导航缓存位置保存在 monitoring/actual_worker_ownership_01.json，均在数据盘，导航缓存未搬动。全部18 SDK 在原600秒启动门禁内 ready，原Kit记录在 initial_shader_compile.json。

观测质量限制：一次 nvidia-smi 超过10秒使旧只读观测脚本退出，造成282.114秒 GPU/Host连续采样缺口，native/model原始执行证据未受影响。保留失败日志、原脚本SHA和owner，query现将单次 TimeoutExpired/OSError 明确记录为 data_available=false，下一次常规轮询继续；不对真实执行增加重试、不用旧读数填补缺口。Timeout注入和八GPU真实查询验证在 observer_timeout_fix_validation.json，缺口起止在 observation_gap01.json。新观测 owner=3984963，当前样本约8秒内刷新；progress_and_host.jsonl 中缺口内沿用的Host快照不能解释为新测量。后续分析必须报告缺测和 observed peak，不能宣称完整时段无遗漏。

新批次三个 A12 均已正式接受，各两个问题，最终文件 SHA 与 sealed delivery 完全一致、无 pyc；六个问题的固定 case 数依次为 task15 的48/15、task12 的48/13、task11 的48/48，证据 all_three_outer01_a12_acceptance_verified.json。新 task11 p01 实际耗尽三内轮、九个唯一新候选仍未 READY，以 MAX_ROUNDS 停止且只交付一个 Top1，三轮同 epoch、无 inner_04；p02 首轮 READY。该 GPU 分支已实际覆盖，见 task11_outer01_max_rounds_and_top1_verified.json。新 task12 p01 为48例中13 quality、9 expected_rejection、26 unscorable，完整分母保留、非 READY，因 INSUFFICIENT_EVIDENCE 结束但仍有一个合法 Top1，不添加新证据或将不可评当通过，见 task12_outer01_insufficient_evidence_top1.json。

三个新 A4 均已正式接受，交付 task15/12/11 分别3/3/4个完整程序，均进入各任务六 worker 的真实开发波。task15 第一新程序0/12，task12 第一新程序2/12，其余尚在执行；这不是本轮全部程序集成绩或最终方法收益。当前新批次无 UNKNOWN/中断，GPU3/4/6观测显存约58/55/55GB。A5、外轮上限/全成功停止、冻结、validation、held-out、批末合并及最终清理仍待真实执行，不能因CPU回归或上述阶段完成而提前宣称全流程通过。

新批次第一外轮已全部完成并完成 A5：task15 的三新程序0/12、2/12、2/12，task12 为2/12、2/12、0/12，task11 的四新程序均0/12。完整矩阵为48/48/60行、鲜执行36/36/48，各程序独立保留十二开发 seed；官方赢家均保留原 incumbent，未将离线质量分替代任务成功，也未宣称成绩提高。task11 已完成第二外轮（三新程序均0/12）并进入第三外轮；task15 第二外轮 A4、task12 第二外轮执行仍在推进。矩阵复核在 development_matrices_verified_checkpoint01.json，第一外轮新执行均 execution_success=true、trial_finish.execution_error为空，任务F按原分数保留；未出现新 UNKNOWN、交付拒绝或中断。

Host执行后验证须与Agent模型耗时区分：第一外轮 task15/12/11 的 task-root offline 校验作业分别621/309/65，原停止终态均已落盘，task15约数分钟的结算期间没有业务模型调用，逐调用 output_quality/effect 评估进度持续变化；没有为缩时删验证或缩分母。第二外轮新 A12 和并行A3正常推进，已再次观察独立问题继续内轮。GPU6曾因新程序路径升至约60GiB后回落约57GiB，当前三个GPU仍有约20GiB以上余量，不据短期升高判定泄漏。主机CPU PSI升高时，一秒整机忙碌率采样仅约4.4%，176核可用、祖先cgroup无配额或节流；不是整机满载，仍保留等待指标观察。核查记录 cpu_scheduling_review.jsonl，冻结／validation／held-out及最终资源清理仍未验收。

2026-12-07 07:34 实时检查：task15 已完成两外轮及 A5，第三外轮两个问题均首内轮停止、A4 正式接受四个完整程序，六 worker 进入真实执行；task12 已完成三外轮并进入第四外轮 A12，第三外轮两新程序均1/12，原 incumbent 2/12 保持；task11 已完成三外轮并进入第四外轮 A12，新程序仍均0/12，原0/12保持。当前累计348条真实落盘记录，无 UNKNOWN、execution_error、阶段交付拒绝或任务中断；这只证明已运行部分，不能推出低任务成功率是基础设施错误或把任务F改为通过。第3/4/6号GPU约59/56/55GiB，任务各六SDK；三任务仍无最终冻结和独立validation/held-out结果。实际阶段、过程与资源原始记录仍在新根 monitoring/ 和各任务目录；源码及当前科学规则未热改。

2026-12-07 08:02 阶段复核：task11 第四外轮三个新程序均0/12，已完成 A5 并进入第五外轮 A12；task12 第四外轮 A4 正式接受三个完整程序，task15 第三外轮接受四个完整程序，两任务当前均在真实开发波执行，尚无这些未完成波的赢家结论。协议检查 monitoring/protocol_invariants_checkpoint03.json 覆盖18个已交接问题、24个完成内轮（72个新候选），逐问题无超过三轮、重复新版本、冻结 epoch 改变、READY 后继续、完整 case 分母变化或多Top1；实际退出包含 READY、MAX_ROUNDS、INSUFFICIENT_EVIDENCE，均按原规则保留。monitoring/development_matrices_verified_checkpoint02.json 覆盖9个完成外轮，每程序开发 seeds1..12 恰各一条，fresh execution_id 唯一，winner 任务成功数为当轮最大，复用 incumbent 的12条与鲜执行分开计数；三任务最佳开发成绩仍2/12、2/12、0/12，不能把离线READY解释为物理成功。

运行源码469项再次核对无变化（source_identity_checkpoint03.json）；原18个开发SDK均同PID/start_ticks，线程/RSS采样保留在 resident_workers_checkpoint03.json，未据线程数单独断定泄漏。只读GPU查询仍有偶发TimeoutExpired，缺测原样保留，下一次正常采样继续，不能据有缺口的数据宣称无遗漏的峰值或连续监控；原生执行和模型会话证据不以GPU遥测替代。当前只一个本批资源观测器，owner复核在 observer_ownership_checkpoint02.json。尚无最终冻结／validation／held-out／批末合并／整树和MPS最终清理验收，不宣称完整全流程通过。

2026-12-07 08:30 阶段结果：task15 第三外轮四新程序完整开发成绩为2/12、0/12、2/12、3/12，正式选择 ffd45396d6… 的3/12程序，60行矩阵含48鲜执行和12复用，十二seed恰各一条；原2/12 incumbent未被误选。原波和监测证明 task15_outer03_winner_verified.json 保留；A5完成后进入第四外轮A12。task12 第四外轮三新程序2/12、1/12、2/12，按既有并列规则仍选原2/12 incumbent，A5后进入第五外轮A12。task11 正在第五外轮三个完整程序的真实开发波，当前尚未完成，不提前填写最终成绩。源码469项仍与启动SHA一致（source_identity_checkpoint04.json）。

第三外轮 task15 最后seed12的独立证据核对：总执行墙钟433.084秒，trusted F、execution_success=true，原 execution_complete/evidence_complete/process_tree_stopped/reusable 均true、execution_error为空；第一原生attempt正常结束，无收尾超时或重试。证据在 task15_outer03_last_seed_finalization.json；此处process_tree_stopped针对该策略树，常驻SDK仍按原生命周期保持复用，不能冒充SDK或最终MPS停止证明。

主机内存PSI曾短时升高，已有回落和波动；本实验session无memory.high/max触发，OOM/OOM-kill均0，18 SDK均无swap，NUMA两节点仍有空闲内存，整机约500GiB以上MemAvailable。原始cgroup/RSS/NUMA记录在 memory_pressure_review.jsonl，尚不能据PSI归因于泄漏、宣称无性能影响或修改全局内存策略。GPU遥测缺测继续原样记录。当前新批次无UNKNOWN、执行错误、程序hash绑定不一致或交付拒收；冻结、独立validation/held-out、批末合并和最终清理仍未验收。

2026-12-07 08:50 首个冻结及独立评测阶段：task11 第五外轮三程序均0/12，A5完成后以MAX_OUTER_ROUNDS冻结，initial/final均为fab8c44d06…；validation的seeds13..24完整十二条均可信F（0/12）、execution_success=true，无执行错误或hash绑定不一致，正式summary已发布，随后进入held-out。开发和validation阶段各六份原始ProcessJobs请求指纹／job_id／subreaper stop_scope及终态已核对，原SDK和服务owner无同身份存活，分别在 task11_development_phase_stop_proof.json、task11_validation_phase_stop_proof.json；validation核对12个进程身份。GPU6在验证结束时实际回落约11.7GiB，再启动独立held-out SDK，不能把未停止的旧SDK混入后续阶段。MPS服务仍由本次运行统一持有，跨阶段复用；Native.close只关闭resident客户端，最终MPS cleanup属于整个运行结束，当前未到该边界，不手工关闭合法服务。

只读手工进度汇总曾误用final/*/executions_store/*路径，遗漏其executions子目录；已改为准确路径并记录 final_cohort_monitor_path_correction.json，原进度日志保留。此前“暂无验证成绩”的口头更新和空final_cohorts计数不代表真实记录尚未完成，不能用来计算阶段耗时。原始执行记录、模型会话、科学成绩和冻结收据均未受影响；不为此重启实验或修改框架。当前task15第四外轮两个问题首内轮均READY、各一Top1，A4接受四程序并开始真实执行；task12第五外轮两个问题首内轮均READY、各一Top1，A4接受三程序并开始真实执行。task11 held-out尚未完整，三任务最终报告、批末合并及全部MPS清理仍待实际完成。

2026-12-07 08:58 task11单任务完整结束：五外轮后原程序保留（开发0/12），正式validation为0/12，held-out为1/24（seed38成功，23失败）；不是离线质量通过率，也不宣称方法效果提高。final/report.json status=complete、pool_end.json已发布、无interruption。held-out的seeds25..48完整且各一条、全部可信并绑定最终验证选择与ours_heldout相位，原始记录无UNKNOWN或execution_error。最终六份原始服务请求/终态指纹及stop_scope核对通过，十二个SDK/服务owner无同身份存活，见 monitoring/task_11_heldout_final_acceptance_and_stop_proof.json；GPU6实际回落到约11.7GiB外部基线，未保留旧SDK进入其他阶段。原MPS服务仍属于整个活动批次，其最终cleanup需待另外两任务结束，不能把此处任务SDK清理等同全批MPS停止。task15第四外轮、task12第五外轮仍在真实执行，完整三任务批末合并和最终退出尚未验收。

2026-12-07 09:20 task12第五外轮已完整结算：三新程序均2/12，保留原2/12程序，以MAX_OUTER_ROUNDS冻结，initial/final同为43e926a1ca…。开发六SDK及其服务的原请求指纹、job_id、stop_scope、终态和实际owner已核对，全部停止，无同身份存活（monitoring/task_12_development_phase_stop_proof.json），目前进入独立validation，尚无完整最终成绩。task15第四外轮真实执行仍未全部完成；不提前填写其结算或最终评测。

监控口径补充：此前“无执行错误”指可信整程序终态未报execution_error／UNKNOWN，不表示每次内部工具调用成功。对当时588条已完成记录的monitor公共调用逐条核查，task15/12/11分别有145/62/887次raised；全部原文、对应记录和离线分类在 public_call_status_review_checkpoint02.json、tool_raised_exact_errors_checkpoint01.json、tool_raised_classification_checkpoint01.json。类别为IK求解拒绝、终止后运动保护、CuRobo起始关节硬限位拒绝、原规划超时、分割深度/点数不足和退化点云Qhull错误；公共合同明确求解错误及其他几何错误传播，原registry和planner显式保护仍生效，没有将它们吞成通过、改为零分默认值或添加几何/动作兜底。不能仅按错误次数作任务失败因果归因。SAM3/CGN/Molmo健康检查均200，revision一致，记录 perception_service_health.jsonl。

主机内存等待仍有波动：同步采样曾测整机CPU忙碌约12.94%、session memory PSI上升，但memory.high/max/oom/oom_kill均0，约595GiB可用内存。短样本换页/回收/compaction计数无增量，12个仍活跃的原开发SDK均各任务六个，无D态线程或swap；RSS较早期快照有所增加，不能据此宣称不存在泄漏，也不能只据PSI判定泄漏。完整原始指标保留在memory_pressure_review.jsonl，原因和对耗时的量化影响尚未确定；未改全局内存策略或重定位评测缓存。

2026-12-07 09:43 task12单任务完整结束：validation=0/12，held-out=4/24（16.67%，成功seeds30/37/45/47），final/report.json complete及pool_end.json均已发布，无interruption。held-out seeds25..48各一条、全部可信，绑定最终验证选择及ours_heldout相位；六份原始服务停止证明、十二个SDK/服务owner核对通过，无同身份存活，见 monitoring/task_12_heldout_final_acceptance_and_stop_proof.json。前一validation的同类证明在 task_12_validation_final_acceptance_and_stop_proof.json。GPU3实际回落约9.6GiB外部基线；task11保持已完成，整个批次仍等待task15，MPS统一服务最终退出未提前验收。

三任务全部A12/A3已真实完成：monitoring/all_fifteen_a12_and_problem_search_acceptance.json逐项覆盖十五外轮各一次A12、25问题（task15/12/11=10/7/8）、31内轮（12/7/12）、93新候选（36/21/36）；每内轮三唯一新版本、每问题最多三轮、同冻结epoch和完整case分母、每交接一个Top1均无违规。十个多问题外轮的首内轮实际native活跃区间有重叠，原响应路径和计时字段保留；不据该重叠直接宣称时间节省率。退出20 READY、3 MAX_ROUNDS、2 INSUFFICIENT_EVIDENCE；不把离线READY当物理成功。实际问题数为1或2，未触发三问题或开发全成功外轮早停，不能将这些未触发分支称为本次真机实测。

Task15第四外轮正式四新程序为1/12、2/12、1/12、1/12，60行含48鲜执行和12复用，保留此前3/12 incumbent；第五外轮两个问题均首轮交接，A4正在进行，尚无第五外轮真实成绩或最终评测。运行源码469项再次一致（source_identity_checkpoint06.json），数据盘约2.4TiB可用；没有为继续实验改变科学策略、原预算、seed或缓存位置。

2026-12-07最终收尾：task15第五外轮三新程序1/12、1/12、0/12，保留第三外轮3/12程序；其validation初始与冻结各1/12，原mean_progress_score/任务成功率并列选择冻结ffd45396d6…，held-out1/24（seed26）。全部744条真实记录完成代码文件SHA、原请求程序/seed/phase和oracle任务结果逐条核对，无不一致；原生视频432个。最终monitoring/task_15_heldout_final_acceptance_and_stop_proof.json、all_fifteen_development_matrices_acceptance.json、all_agent_stage_delivery_acceptance.json与analysis/native_execution_verification.json提供明细。原MPS daemon作业与三server PID已实际停止、owner释放，详见final_mps_owner_proof.json/final_mps_observed_server_absence.json；所有原始停止证明齐全。新批未再出现默认Python字节码导致的最终收据失配，不修改旧拒收记录。

最终公共调用审计覆盖744记录：task15/12/11的raised为286/75/887，共1248；原文均对应既有IK求解拒绝、episode终止运动保护、起始关节硬限位、原规划超时、点云不足/退化等显式路径，无未分类错误（analysis/final_public_call_errors.json）。这是工具层操作失败，与0个execution_error/UNKNOWN及76个阶段最终接受分别报告，不将returned当动作成功或按错误次数做因果归因。物理效果低、内存PSI波动原因未定位、观测有缺口及未触发GPU分支仍为本次结论的具体限制；并非未来所有任务无错误的保证。

## 25. 模型往返的基础设施修复与工具目标分析（2026-12-07）

### 25.1 范围、基线与证据

本轮按用户要求直接修复已确认的通用接口缺口，并分析“最多三个能力问题为何未形成有用工具演化”。运行代码基线 HEAD=`a6f364f5ce7a20fa4b8eda936533ef6aa1b606be`，开始时生产代码无本轮外的修改；已有三任务报告及规范的未提交分析更新原样保留。没有推送、合并或提交远程，也没有启动新的模型／物理实验。未改写任何历史 target、critic、fixture、执行记录或成绩。

新证据与回归均位于 `/data-training/lyt/outputs/ours_reader_tool_feedback_fixes_20261207_152136/`：`archives/baseline_sources.tar.gz`、`archives/source_sha256.json` 保留完整修改前规范和本轮涉及源码；`analysis/new_problem_objectives.json` 保留本次 25 个冻结目标、use_plan、指标、参考声明及搜索退出；`analysis/old_tool_consumption_examples.json` 保存旧版四个程序的开发成绩、实际调用、工具目标与消费者源码定位；`analysis/source_sha256.json` 核对其来源。历史原生取证继续引用 §24 实验目录的 `analysis/program_and_variance_diagnosis_20261207/`，不重算或覆盖其历史账本。

### 25.2 哪些往返确实涉及接口问题

同范围提供方响应为 Ours=4079、ASPIRE=1749，比例 2.33；仅取 ASPIRE 五代生成而排除其收尾时是1281，不能与 Ours 全阶段直接比较。Ours 原生工具请求4400次，旧 Host 已计时4380次，差额是20个抛异常的尝试，原模型收据没有漏计。另有32个已返回的 ProjectionError。它们需要修复接口反馈，但几十个错误不能解释全部4079次响应，更不能据此断言全部额外 token 来自基础设施。

| 原生记录中的实际现象 | 数量 | 通用缺口与本轮处理 |
|---|---:|---|
| export version 不匹配／offset 越界 | 9／1 | 原分页只给版本和下一位置，要求 Agent 重构同一查询；现在提供准确 next_query，并明确两个版本的用途，仍拒绝失配 |
| materials 选择组合不合法／编造 entry_id | 4／1 | 目录、schema 与错误说明明确 operations/entry_ids 择一、使用登记身份；不猜测或替换 ID |
| 材料字段投影失败 | 32 | 目录说明 context 与条目元数据的命名空间，摘要列出精确 available_fields；不自动把 result/seed 等改成其他字段 |
| A4 请求 A12 的 stage_status | 1 | 按角色投影原生参数与合法 sections，提示明确 A12 alone；原服务端权限不变 |
| A3 缺 submit.json／候选列表结构错误 | 2／1 | 初始注入共享校验定义生成的完整机械示例，写齐提交文件后自测；不自动造清单 |
| self_test 参数不支持 | 1 | 按角色发布准确参数，失败返回 expected_arguments 和结构化未完成状态 |
| 上述抛异常尝试未进入 Host 计时 | 20（与前项重叠） | 回调 finally 记录一次，保留错误类型、耗时和原异常传播；预期请求错误通过同一 StageTools 格式返回 |

非法请求本身也包含 Agent 的选择错误，不把每个错误都归因为 Host bug。原缺口主要是合同含糊、错误反馈不完整、schema 广告了本角色不能使用的参数，以及异常工具计时丢失；修复不代表保证模型此后不会再请求错误字段。

### 25.3 实际改动

| 文件／关键函数 | 实施内容 |
|---|---|
| context_index.ContextIndex.catalog | 只增加材料投影说明，catalog 不读取大证据；索引版本、选择、存储字节与 load 语义不变 |
| packet_reader.Reader.materials/response/query | 解码后列 available_fields；精确 next_query；把续页参数计入完整响应大小边界；完整导出、来源校验和失配拒绝保留 |
| delivery.candidate_names/candidate_layout/candidate_delivery_reference | 共享候选名称正则、三个目录与文件常量，并从同一校验定义生成公开机械示例 |
| views.task_packet/render_brief | A3 首屏直接注入 submission_contract；各角色 reader 说明明确分页合同；A4 当前完整源码不裁剪 |
| prompts/common.md、inner_propose.md | 同步材料命名空间、续页、A12 状态权限和 A3 manifest 格式／先写齐后自测；科学目标提示未改 |
| stage_tools.StageTools | schema 只发布本角色合法入口及已签发 sections；error_response 提供结构化失败、合法参数和准确入口，无修复执行或自动重试 |
| codex_runtime._recorded_tool_call/run_codex_task | 所有已准入工具尝试含抛异常／取消均记一次；ValueError/FileNotFoundError 返回上述错误对象；完整性 RuntimeError 等仍传播 |
| deepseek_harness_agent | 原异常运输路径复用同一 StageTools 错误说明，不引入 Codex 依赖或后端回退 |
| scripts/ours/tests/test_reader_tool_feedback.py | 新增11项永久 CPU 回归，覆盖真实回调运输、失败／取消计时、角色schema、共享交付示例、可信自测失败、48条批次和精确分页 |

复用现有运行时身份覆盖以上 reader、views、delivery、context_index、stage_tools 与所选模型后端。合同变化后仍不可混用旧已签发阶段恢复。冻结、prepare、scorer、Q/Rebuffer、case loader、Builder、Pool、执行、恢复和停止证明的原实现本轮没有修改。没有临时测试脚本、兼容层、新重试、预算、数据库或新 Agent 阶段；新增加的测试文件是维护这些合同的长期回归。

### 25.4 CPU 验收、体积与耗时

部署 Python=`/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`，`-B -m unittest discover -s scripts/ours/tests -p 'test_*.py' -v` 全量 **427项通过，0失败**。unittest 耗时390.031秒，父进程墙钟391.136秒；启动到结束498个源码／测试文件 SHA 无变化。完整日志与命令／摘要在 `cpu/full.log`、`cpu/started.json`、`cpu/full_result.json`。测试日志中的依赖拒绝 traceback 属相应故障注入预期，不能当成真实实验失败或遗漏。真实模型入口的单次回调路径用 mock 提供方测试，不等于实际模型／GPU验收。

`performance/comparison.json` 使用修改前归档的 Reader/views 在内存加载，与当前实现读取同一中性公共证据，依赖固定为当前版本；没有回滚生产工作树或执行旧完整框架。6000个 float64 值读完整分页，7次测量中位数为修改前147.561ms、修改后130.129ms；摘要0.976ms／0.857ms。48条显式 entry 批次两版都成功、均13页；原版最大15600字节，新版因准确续页参数为19199字节，单次0.805／0.882秒。原错误 source_version 两版均拒绝，原始证据 SHA 前后完全相同。局部缓存、测量顺序及负载未控制，不能把这些数字宣称为 Agent 或物理执行加速。

| 中性首屏 | 修改前 UTF-8 字节 | 修改后 | 增量 |
|---|---:|---:|---:|
| A12 | 8930 | 9069 | +139 |
| A3 | 1451 | 2112 | +661 |
| A4 | 1683 | 1822 | +139 |
| A5 | 1320 | 1459 | +139 |

本轮用少量准确合同换取更直接的机械操作，不以删除必要信息缩小首屏。字节不是 token；目前没有新模型响应数、token、Agent 时间或成功率改善结论。

### 25.5 工具目标与历史效果的实际发现

“全局一次 A12、选1–3个问题”不要求回到固定五方向。现有 target_critic 提示已经要求 reusable capability gap、实际消费者、区分程序整合与工具能力、质量目标不预定算法。因此本轮发现的缺口不能靠再加一句“聚焦工具”就宣称解决。

本次三个任务的25个问题（10／7／8）均没有声明私有参考；22份显式空 references、3份省略该可选字段，分析保留这一区别。无私有参考本身合法：公开输入足以独立确定答案的计算／查询工具可以有用，也可以正确READY。但本次一些目标把姿态、中心或分支答案限定成同一观测的固定重算；若评分再对齐同一公式，A3主要优化计算一致性，未必优化当前任务所需的物理估计。严格独立 fixtures 和正确公式不能单独证明该目标能改善任务决策。25问题中20 READY、3 MAX_ROUNDS、2 INSUFFICIENT_EVIDENCE均按原科学规则结束，不将“多跑内轮”作为补救。

旧版确有调用生成工具并取得较高开发成绩的程序，不能从“最终选中代码没有生成工具调用”否定这些中间证据：

| 旧开发程序 | 开发成功数 | 生成工具实际调用数 | 源码中可见的输出用途 |
|---|---:|---:|---|
| task15 d2dd6843bdb7… | 7/12 | 12 | 调用杯定位工具；该程序同时修改完整抓取／控制策略，独立工具收益未确定 |
| task12 c5d39c95c7d9… | 5/12 | 12 | 读取工具中心和法线，有条件采纳修正局部面坐标 |
| task11 eda1a5219e99… | 12/12 | 12 | 读取开向／中心，退化或分歧分支采纳轴并更新平面参数 |
| task11 9b29265aaaed… | 12/12 | 48 | 可见区域中心／开向工具，程序含采用中心修正瞄准位置的分支 |

上述工具分别声明 cup_bounds/cup_collider、observed_center/panel_orientation/panel_bounds、drawer_axis/visible_drawer、visible_patch 和 pull_axis/visible_center 等参考，将输出质量与独立目标联系。源码存在消费者、真实发生工具调用和整程序成功，仍不是每个 seed 都采用了输出或工具独立提高成功率的证明。历史 effect scope 有在动作前关闭的用法，不能补签成已验证物理作用。旧版三个最终被选程序的生成工具实际调用仍均为0；中间程序与最终赢家的陈述必须同时保留。旧版也有调用生成工具而0/12或1/12的程序，不理想化旧方法。

因此当前证据更支持“部分选题／评价把优化空间收窄，且完整程序整合策略不同”的待验证解释，不足以将44/72对6/72全部归因于问题数、内轮数、某次提示变更或随机性。旧抽屉赢家与当前保留Fix存在实际控制路径差异；程序结果差异不等同于架构期望性能差异。

### 25.6 后续优化提案（尚未启用，不替代 §1–§4）

建议保留一次 A12、最多三个问题，以“能改变当前任务决策的可复用工具能力”为选题单位。实施顺序如下；这部分是供用户确认的方案，本轮只实施 §25.3 的机械修复，不自动改变科学交付或验收。

1. **先明确决策缺口，再冻结目标。** 在现有 problem 文本说明授权证据里哪里不确定、现有API／工具提供了什么而还缺什么；在原 use_plan 说明真实输入生产者、输出被哪个控制决策消费，以及输出更准确时会怎样改变决定。区分证据事实、能力假设与未知原因，不把任务F或returned直接归因为某工具。沿用原1–3问题，不填满名额、不设五Q配额，也不新增计划文件、模型阶段或Host科学判定器。当前已要求工具化，因此需要改善这些内容的实际质量，而非重命名字段。

2. **冻结能力语义，让 A3 保留优化自由。** 若任务需要估计真实量，target 定义该量的实体／时刻／参考系、输入输出与适用条件，避免把某一SVD、阈值分支或已指定方向直接当唯一正确算法。真实公共输入、合同、critic和case仍按原规则一次冻结，preparer只抽取转换一个context。对本来就是精确计算的能力仍可明确公式，但应说明为何现有能力缺它、A4如何消费；不因lookup／确定性类型拒收，也不捏造“需要优化”的空间。

3. **在原 A12 会话内检查评价是否测到了所需能力。** 保留独立同case better/worse、边界和缺证据fixture；由Agent解释较差输出为何对目标能力更差。估计质量优先使用语义匹配的已有独立参考；能从公开事实独立确定答案时也可使用，但不把同一算法复算等同于真实估计精度。无合法参考就诚实收窄声明或保留缺证据，不能Host造golden、强制所有问题使用私有参考、删困难case或修改unscorable／READY规则。Host仍只做现有机械／数值／冻结检查，不用词语匹配判“问题有价值”。

4. **三个候选检验不同方法假设。** A3沿用同I/O、完整case和固定critic，三个实现尽可能对应可区分的方法假设，而非同公式的三份改写。后续轮只针对原正式反馈支持的差异迭代；不得阶段内运行自建质量代理或调参评分。READY仍立即停，每问题Top1不变。若三者同分且READY，应如实理解其所证明的范围，不额外给三轮以制造演化。

5. **A4直接解决完整程序决策，不受初始程序注释约束。** 初始code中的策略常量／解释是可修改假设，不是任务成功合同。保留完整源码与所有必要接口，允许独立改进控制、失败处理和合适的工具接入；对新工具说明并实际实现输入到输出消费的链路。复用原完整程序真实开发矩阵判断整程序收益，不强制使用无益工具、不设置调用次数奖励／脚本eligibility／强制对照程序。工具输出质量通过仍不等于动作或任务成功。

6. **利用原真实反馈闭合下一外轮。** 复用已有授权 stats/matrix/tool_usage/maintenance_evidence，按版本区分未调用、returned/raised、output_quality、execution_effect、任务结果及unknown。对于已READY但任务仍差的工具，下一次A12应思考目标是否偏离所需能力、A4是否消费、其他控制瓶颈是否更重要；不是默认再包装同公式。只投影已有授权事实，不新增奖励表、归因器或源访问权限；A5仍在真实执行后自主决定入池。

7. **分两层实测，避免再次把一次差异当架构结论。** 先用冻结旧／新程序在相同公开合同与评价环境下独立复测，估计固定程序波动；另做多次独立Agent搜索，评估架构结果分布。二者分开记录，正式validation／held-out保持原协议，不能用已查看held-out回调门槛或选择程序。跟踪目标类型、完整覆盖、候选区分度、READY范围、实际消费证据、开发／最终任务成绩，以及按§1.4统计的响应／token和墙钟。未实际进行前不宣称通过或保证不再出错。

§3.3两项待定方法继续待定。本轮解决的是信息与机械反馈的确定性缺口；上述方案的科学有效性、模型往返是否减少、工具能否更好帮助完整程序，均仍需新的真实模型和物理实验验证。

### 25.7 以 token 基本持平为目标的效果优化分析（2026-12-07，提案，未启用）

后续用户决议及完整材料分层设计见§26。本节保留当时的分析，涉及外轮incumbent保留／同分不换的建议已由§26.1替代；A3内轮规则不受这一变更影响。

用户本轮要求多角度分析稳定提升成功率的办法；本轮只读复核运行代码／历史结果并更新本规范，没有实施以下科学调整、启动新模型／GPU或重新跑CPU测试。上轮427项通过仍只验收§25.3实际修复，不能替本节提案背书。完整修改前规范、源码与183份来源摘要、逐波及工作包证据保存在 `/data-training/lyt/outputs/ours_effectiveness_optimization_analysis_20261207_170939/` 的 `archives/`、`mechanism_evidence.json`、`source_sha256.json`。以下判断区分代码事实与效果假设，不宣称已经证明因果。

**复核得到的具体缺口。** 三任务15外轮共交付49个新完整程序，只有task15第三外轮提高冠军开发成功数；task15/12/11冠军成功数依次为[2,2,3,3,3]／[2,2,2,2,2]／[0,0,0,0,0]，每项分母12。既有大量真实试验未形成持续改进，优先提高一次试验产生的信息在下一决策中的可用性。现有完整case和正式成绩始终保留，不能把展示缺口解释成原证据丢失。

| 环节 | 已核实的当前实现 | 风险与待验证假设 |
|---|---|---|
| A12选题 | 有当前程序、整波与近三波执行事实、完整授权context入口；15份packet的feedback均为None，正式池描述和矩阵仍可查询 | 正式池以外的前轮失败目标、未被采用的思路缺少简短连续反馈，可能重复定义相似易检查目标 |
| 执行摘要 | execution_facts按current_wave／allowed_history汇总操作；保留每条execution的program_id，但没有按当前冠军分开的操作统计 | 坏候选的高频错误可能遮住冠军自身瓶颈；模型需要自己重新分组才能比较 |
| A3后续内轮 | 六份inner02/03首屏中candidate_summaries均仅有身份；12条原规则抽样诊断含评分，top3实际为一个冠军的代码／全量结果引用 | 没有直接显示所有候选的全量score_q／覆盖／非READY汇总，可能依据局部样本或旧U_ref误解迭代方向；不是完全没有反馈 |
| A12→A4 | delivery_summaries投影problem、objective、epoch和Top1 ranking；完整合同及覆盖可查 | 未显式投影A12 judgments、搜索退出和评价证明范围，A4可能将计算正确或READY泛化成物理可靠 |
| A4跨轮 | 初始完整源码为正式incumbent，其他候选有真实矩阵／明细；同分保留incumbent | 抽屉五轮全零，下一轮继续围绕同一Fix，落选程序中值得检验的片段不容易继续利用；没有证据证明其中一定存在有效片段 |
| 工具接入 | task12第五轮三程序均声明两项本轮Top1，但36条开发执行没有本轮Top1实际调用 | 声明不代表实际接入所处失败路径；可能是条件未触发或执行未到达，不能据此直接断言运行时坏了或Agent故意不用 |
| 目标评价 | 本次25目标均未声明私有参考，其中包含固定计算和同观测重算 | 合法计算目标与有改进空间的估计目标需要分别理解，不能用参考数量自动裁定好坏 |

**建议先做四组改动，不增加阶段、候选、轮数或科研门槛。**

1. **把已有反馈压成直接支持决策的事实表。** 修改点集中在summaries.execution_facts、search.score_all、views与services已有投影。执行事实在原授权／近三波范围内明确当前冠军、其他本波程序与去重历史，按program_id列已有调用状态、明确布尔／空值及已记录检查点；没有阶段标签就不推断阶段。A3首屏直接列本轮三个新候选及当前冠军的原candidate_summary：原score_q、quality/rejection/unscorable数、READY与合同错误，必要时摘要原正式measurement的非READY／缺测情况，保留逐项详情入口。明确improve/regress原标签相对U_ref，不改标签、Rebuffer抽样或排名。已有全量分数与coverage直接投影，不重新评一次、不展示私有参考值、不靠抽样推算总体。它既减少取材步骤，也让科学判断基于完整比较。

2. **在首次prepare前把目标和评价原理一起想清楚。** 保留原首次成功prepare冻结时点，只调整同一A12会话的工作顺序：先利用已提供的公开事实／参考目录明确能力对象、可评价依据、消费者、预期较差输出，再完成target/preparer并正式prepare；实际case和参考可用性仍在prepare后通过原入口核实，之后完成critic/fixture。只把这些内容写入已有problem/use_plan、目标说明和critic，不新增前置报告、模型调用或Host语义审批。尤其检查：问题是否位于当前失败路径之前或能够通过本轮A4改造被实际用到；输入是否真的可由一个公开context准备并由部署程序取得；评价是在测能力还是复算特定实现。不能默认失败全由工具引起，也不能因评价困难而默默把物理估计目标改成容易满分的公式。既有better/worse fixture应覆盖语义上可信的较差答案，不能只靠明显形状错误证明判别力；完整独立覆盖和原计数要求不变。

3. **补齐Top1交接的“证明范围”。** 在已有problem_summaries/candidate_contracts/card投影中，短而准确地说明输入来源与合同、输出含义、原use_plan、声明指标的公开语义、case覆盖、退出原因、已有known_issues及哪些效果尚未验证。Host只转发原记录并标来源，不替Agent宣布“最适合当前任务”或把未验证部分自动补齐。质量／拒绝／缺证据与output_quality／execution_effect严格区分；A4不获得离线case、critic源码或私有参考。允许计算新姿态的工具按其合同使用，不强迫复制来源pose。多个问题继续并行A3；A12应考虑各自输入是否独立可得，不能让一个问题的正式输入依赖同外轮尚未生成的兄弟候选。A4在Top1交接后负责组合，不给A3新增兄弟工具权限。

4. **A4围绕策略不确定性形成有区分的程序集。** 1–5仍为上限，具体数量／策略由Agent决定，不设置固定“保守／激进／工具／基线”角色。每个额外程序应检验当前证据支持的一项重要不确定性；既允许必要的完整控制链改写，也避免多个程序只是同一错误假设的小参数变体。程序自己的完成条件、超时和注释是待验证假设，不能覆盖已授权任务定义；开发TaskF与内部自报成功不一致时需要重新检查。公开接口的returned、规划可行、抓取返回值、保持状态与完整任务成功分别理解。工具调用要与相关真实观测和输出消费相连，失败路径未到达的工具不算已验证。继续用原真实开发矩阵和正式任务评分选赢家，不做桩执行、不强制调用或消融、不把语义代码审查变成Host评分。

**在上述四组基础上，补强跨轮利用与鲁棒性。**

- **保留落选方案的可检验信息。** 复用原最近三轮授权历史、波次与冻结程序，不建记忆数据库。提供短索引：版本、程序身份、已观察调用／任务结果、已有解释的来源以及准确明细入口。可按原授权history范围为相关公共程序源码建立按需注册入口，仍验SHA，不扩大到任意Host路径、私有case或全部历史。正式winner、pool、incumbent与同分规则不变；Agent可在下一A4选择吸收片段或重新检验思路。Host不按“走得更远”自动选一个影子冠军，也不把更多调用或布尔True当进步。此项属于后续材料投影改动，尚未启用。
- **让三个候选有方法上的差别。** 在现有card说明方法假设／限制，在原冻结目标下比较；需要从数据估计量时，可区别如何处理噪声、异常和不完整证据，不能全被target限定成同一公式。后续内轮根据完整正式反馈修正错误假设，而非仅复制冠军。无需新卡片必填枚举、AST多样性检测或三轮配额；合法精确计算不强行制造差异，READY仍早停。
- **检查输入与消费场景是否一致。** A3的离线输入来自原真实context；A4换采集操作、参数、目标语义或观测条件后，不能假定旧测量质量仍成立。将实际已有适用条件和正常／拒绝行为交代清楚，部署程序利用允许的观测来判断状态与进展。需要历史状态的策略由A4完整程序负责，不让单context preparer凭空组合历史，也不扩大采样。高置信错误、重试次数及停止条件由Agent在当前问题／任务中判断，不能写入框架通用默认值。
- **A5留下可核实经验，下一A12能直接利用。** 复用stats、tool_usage和maintenance_evidence，按已有版本标明未调用、运行错误、质量、物理效果、共同任务结果及unknown；notes中区分观测与假设，保留引用。向下一A12投影简短已有事实／维护解释，避免只留下乐观用途描述。A5仍自主增删，不设置脚本质量门槛；没有任务成功样本不自动删工具，READY也不自动入池。未被采用／未入池的失败目标只作原授权历史中的诊断，不成为正式工具。
- **把资源造成的波动单独核查。** 部分程序用time.time派生动作预算；GPU／服务延迟可能改变可执行动作数量，即使没有execution_error。可对同一冻结程序做独立开发种子诊断，对照六worker单卡与六worker分两卡的配置、时延和程序提前退出，保持物理步进、超时、正式评分与case规则。此项不消耗新Agent token，但有GPU成本；结果未执行前不归因为MPS或并发，也不靠延长任务时间掩盖问题。
- **利用现有copy_file/edit_file处理机械复制。** 工具已存在，不新建生成平台。A4可以复制已读完整源码并提交明确批量文本修改，最终仍交付完整程序并走原Builder／self_test。它可能减少重写长程序的输出成本，让同一token规模容纳更明确的策略判断；不能强制只做小改动而继续困在错误控制链。现有A12 authoring同样只处理机械格式，指标、阈值、独立答案与策略仍由Agent给出。

**提示与交付的调整原则。** 以替换现有含糊句子／重复展示为主，不能把本节整篇塞给Agent。A12强调目标可区分且能被消费；A3强调针对冻结指标检验不同方法假设；A4强调完整任务和策略证据；A5强调真实证据与经验范围。短判断落在已有problem/use_plan/card/notes，保留必要安全／科学边界，不追加长推理过程或新总结报告。Host验收通过与科学目标是否有价值始终分开；不给“写得像能力问题”的文本机械加分。

**建议的实现与验收顺序。** 第一批先做按程序的执行事实、A3全量候选简表、Top1证明范围交接，以及A12/A4短提示调整；第二批补原授权历史下的落选方案入口和A5到下一A12的轻量事实。每批用CPU证明正式输入／case／分母／排名／READY／权限／冻结未变，并测量初始brief、后续读取和实际交付体积，不先宣称净token减少。新增表应替代模型从大材料手工重建的内容，不重复堆叠原统计。

真实验收分两类：冻结程序重复执行估计评测／资源波动，独立重复完整Agent搜索估计架构产出稳定性。先看同范围每任务的开发与最终成绩、候选区分度、非READY原因、实际调用／消费与unknown；token沿§1.4分阶段报告，近似持平是待实测目标，不新增硬预算。正式验证／held-out保持独立，审计发现的隐藏任务阈值或历史成功策略不回填公开默认。重复实验会增加总研究成本，不能把“每次运行token持平”表述成“验证稳定性没有额外成本”。目前全部科学效果仍未验收，§3.3待定方法及§1–§4现行协议不变。

## 26. 按轮前推演化与三级材料结构的完整优化方案（2026-12-07，代码待实施）

### 26.1 用户确认的开发链规则

用户明确给出Fix=2/12、首外轮新程序=0/12仍以该0/12程序进入第二外轮的例子。因此本次变更不只是给winner加“同分优先新程序”，而是改变开发选优范围：

- 第一外轮参考P_0=Fix；本轮A4交付合法程序集G_t，可信执行后在G_t内按原任务指标选E_t；下一外轮参考P_t=E_t。
- 即使E_t低于P_(t-1)也继续沿E_t演化；跨轮同分不能回到P_(t-1)。同一外轮的多个新程序按原任务指标比较，同分用稳定program_id排序，不用目录时间或文件mtime。
- 旧参考的原可信cohort可照常复用为对照事实，保留wave.rows和完整context来源，但不能进入本轮晋级集合。不新增历史最高分程序、自动回退或并行演化分支。
- 判断本轮程序集以原deployment_manifest中的合法program_id为准，不能用wave.fresh筛选：fresh表示物理执行是否为首次出现，与本轮是否提交该程序不同；原可信缓存与恢复必须保留。
- W0全成功早停、每外轮一次A12、1–3问题、每内轮三候选／最多三轮／READY早停、每问题Top1、A3内轮同分规则均不变。单技能与组合任务沿用各自原官方指标顺序；不增加替代进度分或使用次数奖励。
- A4无合法程序仍明确失败，不自动回到Fix。停止时freeze.final绑定最新E_t；既有initial/final独立validation与held-out流程不变，Fix可作为最终独立初始基线，但不再成为开发晋级对手。

实现涉及controller.run_task的选择集合、wave/outer_receipt的引用与恢复，以及提示、工作包中“当前程序”的含义。Builder、真实执行缓存和原任务评分尽量不改；为这项方法变化更新既有protocol/runtime身份，旧已签发实验仍须原运行时，不重算旧winner。开发曲线因此允许下降，不能再把“历轮成绩不降”作为验收条件。§25关于平台停滞的历史分析保留，但本方案不额外引入影子冠军来解决它。

### 26.2 Agent可见材料盘点与权限

当前入口散落在brief.md、task_packet.json、stage_context.json、overview.json、overview_tools/cases.jsonl、outer_facts.json、details/*，明细又可能通过inputs_ref/output_ref/measurements_ref进入payloads。底层内容寻址与冻结有价值，模型不应为普通业务读取理解这套内部存储链。

| 材料 | 实际内容／权威来源 | 可见范围与分层位置 |
|---|---|---|
| 阶段规则与交付格式 | common/角色提示；共享validator生成的短authoring/提交合同 | 对应角色一次性注入；不复制整份架构文档，不要求再读框架源码 |
| 任务目标与当前程序身份 | task manifest、P_(t-1)冻结bundle、parent/outer身份 | 各角色合法任务事实；L1摘要，L2程序，源码为L3；A4所需完整业务源码初始展开 |
| 执行结果 | 原wave、官方开发结果、可信monitor中的公共调用／检查点 | 按原授权和近三波范围；L1结果摘要，L2按程序对照，L3精确执行记录 |
| 五Q工作包与历史 | 原Rebuffer/history选择、方向结果与已授权附件 | 原选择不变；L1数量／索引，L2对应目录，L3原角色合法细节；不把五Q改成五个必选问题 |
| 公共工具与新Top1 | 原Pool/工件、alias/version、完整合同、依赖、当前card/use_plan | 完整allow-list保留；L1短目录／必要合同，L2准确接口，L3代码／preparer |
| 公开context | 原ContextIndex、来源SHA与public codec解码值 | 仅A12原来源权限；L1操作覆盖，L2结构与条目目录，L3定向完整材料 |
| 准备结果与公开case | 首次prepare冻结的bundle、schema、case索引、覆盖和排除记录 | A12本问题、A3本冻结问题；L1覆盖，L2合同／目录，L3公开inputs/context |
| 参考目录与诊断 | 原已授权L2参考目录、A12绑定与可用性诊断 | A12按原权限读取；A3 api=None，A4/A5不得因分层获得case、critic源码或私有参考 |
| A3正式比较 | 原完整固定case评分、candidate_summary、原抽样诊断与冠军详情 | 本问题A3；L1比较表，L2合并反馈，L3原授权的逐条结果；不扩大原诊断样本范围 |
| Top1交接 | 原target/use_plan、版本、ranking/coverage、search_exit、已有known_issues | A4/A5原合法合同信息；一张短表，不新增Agent报告 |
| 维护与跨轮经验 | 原stats/tool_usage/maintenance_evidence、Pool事务及已有notes | A5完整合法维护事实；下一A12获得原范围内的小事实与维护解释，观测／假设分开 |
| 自测与阶段状态 | 原Host检查结果／可信回执／精确字节绑定 | 工具直接返回摘要及详情入口；A12原stage_status权限不扩至其他角色；L3看所需错误详情 |
| 大附件与运行辅助 | 原图像、点云、授权快照、runtime/helper源码 | 仍按原角色/问题/文件授权；L3按需读取，初始摘要不列举全部附件 |

完整快照盘点位于 `/data-training/lyt/outputs/ours_forward_evolution_packet_plan_20261207_175626/workspace_inventory.json`。示例为已结束task11首轮各阶段，A12包含prepare后材料：A12/A3/A4/A5分别2016/247/38/2711个路径，表观文件字节约38.57/7.01/6.37/71.94MB。硬链接按多个路径重复计数，且并非初始注入内容，不能当作实际磁盘占用、装配耗时或模型token；这里只证明“文件很多”与“Agent需要的决策材料”必须分开设计。

### 26.3 固定三级结构：分级组织，不强制逐级访问

阶段提示一次性给全；任务材料只有L1摘要、L2专题、L3证据三个逻辑层级。它们是阅读粒度，不要求创建三级嵌套目录，也不要求Agent为证明阅读而逐层调用。知道具体ID或alias时可直接读L3；同一判断所需材料可一次批量查询。完整数据入口、权限、冻结与原证据均保留。

| 层级 | 内容 | 入口与约束 |
|---|---|---|
| L1初始决策材料 | 本阶段目标、当前程序/轮次、关键成绩/覆盖、必要比较表、角色所需合同、六类专题索引、具体记录的直接query示例 | 由brief一次注入；必需内容直接预展开，已注入不要求重复packet_read |
| L2专题材料 | 同一个决策所需的相关小事实、完整相关合同/统计、原诊断摘要和直接L3索引 | 用原sections/fields批量取；不是只返回又一份索引，也不默认展开数组、图像或整份历史 |
| L3具体证据 | 精确case/context、某条执行／评测、某工具合同或源码、某文件/函数、错误详情或大附件 | 现有cases/materials/tools/source选择器优先；必要时用下述唯一简单records入口读取已登记公共记录，不能传任意路径 |

L2的固定专题只是界面分组，复用原section，不增加六种新工具或查询语言：

| 专题 | 对应既有材料／section | 常见用途 |
|---|---|---|
| 执行与结果 | execution_summary、program_results、results、execution_details | 看当前演化程序、本波其他程序、去重历史的实际表现 |
| 问题与反馈 | objective、contract、evaluation、feedback；A12的prepared/stage_status | 设计目标、比较A3候选、检查准备与冻结状态 |
| 工具与合同 | tools、coordinate_definitions、准确alias合同查询 | 明确接口、版本、单位／参考系与依赖 |
| 程序与实现 | program、program_source、注册source/function | 读当前程序或原授权历史中的相关实现 |
| 证据与case目录 | context_catalog、cases、references等本角色已授权索引 | 找具体公开输入、真实case、必要参考说明 |
| Pool维护 | maintenance_evidence、tool_usage、原stats与notes | 区分已调用／未测试／质量／效果与任务共同结果 |

不同角色只显示其合法专题与入口，不为布局整齐展示无法调用的项目。authoring和格式参考属于一次性阶段规则；helper实现只给准确符号入口。self_test已返回的短结果同样可直接使用，只有具体失败需要读详情。

主入口只保留brief.md与其机器事实／索引task_packet.json，两者来自同一个事实对象。stage_context.json继续服务原内部绑定和自测，不再作为第二套业务导航。停止生成冗余的overview.json、overview_tools/cases.jsonl和outer_facts.json，移除其调用／引用与旧导航提示；如相关纯函数仍参与验收则复用而非删除整个验证逻辑。旧已冻结工作区的文件不清理或迁移，不为新布局叠加旧入口兼容层。

### 26.4 四个阶段的首屏、专题和交接

**A12。** 首屏给任务、当前P_(t-1)、按程序拆分的既有结果、操作状态与覆盖、公开context操作索引、五Q原数量概况、完整工具短目录、必要公共坐标提示、共享authoring和前轮短事实。无原始附件全量加载。只在缺少具体事实时批量读相关执行／context／准确接口。进入正式prepare前已考虑能力目标、输出消费者和评价原理；实际参考可用性在原prepare后核实，不新增预准备API或检查阶段。

**A3。** 首屏保留完整冻结I/O、指标/参数、固定smoke说明和准确提交格式；后续内轮直接展示最近已正式评分的三个候选及仍需比较的冠军，版本相同不重复。表含原score_q、READY、quality/rejection/unscorable数量及合同错误，不能把当前尚未评分的新代码或smoke通过当质量结果。L2 feedback合并候选表、原正式指标概况、原诊断样本的短内容、U_ref和冠军含义以及直接证据入口；不要求先读feedback.json再读rows_ref再追measurements_ref。完整原诊断、冠军明细、输入与代码仍按原权限L3读取；小值可直接展示，大数组给精确full入口。注册上一冠军source_id，避免先查hash文件名才能读代码。

**A4。** 首屏直接展开当前P_(t-1)完整业务源码和必要接口，提供原程序结果、候选完整合同及每问题一条短交接。源码逻辑上属于实现细节，但它是该角色必需输入，不因三级结构被藏进额外调用。交接仅补原use_plan、覆盖／退出范围、已有known_issues和准确来源，不要求A12/A3写新报告或A4做交接验收。以任务成功为目标设计有区分的合法程序集，不设固定程序角色，不强制使用工具。下一轮以本轮E_t继续；历史记录可查询，不新增自动最优回退轨道。

**A5及下一A12。** 首屏复用maintenance_evidence现成表、当轮任务结果、真实调用/输出质量/物理效果/unknown与简短交接。A5仍在真实开发波完成后自主维护Pool，在已有notes中区分观察和假设；Host把本来就已记录的小事实与解释引用带入下一A12。未调用仍是未测试，联合成功不证明单工具收益，不新增Pool eligibility、奖励库、总结文件或独立模型会话。

### 26.5 批量直读：解决跨文件链，而不增加查询负担

保留现有sections/fields、cases/case_fields、materials/material_fields、tools、source/functions及summary/full协议。索引返回可直接复制的准确query，同一决策允许一次请求多个section、多个case或多个记录；换查询不沿用旧export_version，分页继续使用准确next_query。

为执行/正式诊断等当前没有精确单条业务入口的内容，方案只增加一个简单可批量的records参数：只接受本阶段已登记记录ID，不接受路径、表达式、任意JSONPath或递归图查询。Reader在同一调用内解析该类型明确允许的inputs/output/measurements等引用，验证每个SHA并恢复公共值，返回一个可读业务记录；不让Agent追内部payload引用。原cases、materials和source不另造同义入口。登记范围来自原角色/问题/来源授权及原诊断选择，不因新入口开放所有候选明细、私有参考或Host目录。

接口示意（records为待实现设计）：

```python
# A3：一次读取本问题比较与指标，不逐文件追踪。
packet_read({"sections": ["feedback", "evaluation"]})
# A3：直接读一个已登记公开case；不用先访问上层目录。
packet_read({"cases": ["case_07"], "case_fields": ["inputs", "context"], "view": "full"})
# 相应角色：直接读已登记的公共明细，ID由初始索引或专题给出。
packet_read({"records": ["EXACT_REGISTERED_RECORD_ID"], "view": "summary"})
```

这里增加一项精确选择器，是为了替代多次模型驱动的文件追踪，不是新Agent工具平台。未知ID/非法组合明确结构化失败，不能猜测ID或静默代读其他记录。L2和L3小事实保留明确完整性、scope、来源与原版本；大结果仍导出/分页，exported_complete不代表已向模型显示全部数据。解码值、dtype/shape、tuple、精度、非有限值、缺失/null/空集合的区别不变；读取错误不能吞成unknown或0分。

### 26.6 存储与装配对齐：生产者生成事实，工作包只投影

不按展示层级另建数据库。沿用实验目录中的原executions、outer_XX、prepared、measurements、Pool工件与library/objects；原始证据／正式解码值不改，新增整理对象仅为可追溯的公开事实投影。固定专题是这些事实的读取视图，不要求复制六份大JSON。

| 数据产生时点 | 一次保存的小事实／索引 | 大数据保持的原形态 | 阶段装配需要做的事 |
|---|---|---|---|
| 单次可信执行完成／wave发布 | 公共调用状态与已声明小结果字段、程序/seed/执行身份；本波按程序汇总、每执行详情引用 | 原monitor/trace、附件、图像、点云和私有采证字节 | 取原授权波次的事实引用，汇总当前程序／本波其他程序／去重历史；不再为每角色扫描全部原附件 |
| prepare首次成功 | 原版本、完整case索引、合同、覆盖与排除摘要 | 同一冻结inputs/context及原snapshot/payload，原public codec | 发布引用与首屏覆盖，不再为了目录生成重复解码大数组 |
| A3正式评分完成 | 原candidate_summary表、已有measurement的合法统计、原诊断样本索引、冠军精确引用 | 原逐例正式结果与输出，完整固定分母和原标签 | 引用feedback事实对象并直接渲染；不重跑评分或跨文件重新推导总体成绩 |
| A3搜索交接 | 原Top1、问题/epoch、coverage、stop_reason、原use_plan/known_issues引用 | 原不可变工具/contract/preparer | 生成一条短交接行，无新Agent交付 |
| A5原子事务发布 | 原Pool变化、已有notes、绑定真实波次/统计的引用 | 原工具实现／依赖和历史版本 | 向下一轮带入小事实，不全量重算工具经验 |

具体要求：

1. 生产环节复用已经在内存中的可信事实生成上述公开投影，复用现有summaries和candidate_summary；不得另写第二个“近似评分／解释系统”。正式原件仍是权威，投影注明绑定的来源、schema/运行时身份与覆盖。历史工件不改写；新运行在产生时完成这一步。
2. 小元数据内联，尤其同一比较所需的score/coverage/错误计数放一起；大inputs/outputs、图像和点云仍用原不可变对象引用去重。case、共同合同、同值公开输入保留全部身份关联，不能因展示去重合并评测分母。
3. 一个对象保存一份，按原内容SHA复用；阶段工作区通过现有link_object/publish机制发布已授权引用及必要hardlink。Host绝对路径留在Host，不暴露为模型任意文件入口；不移动运行中缓存、不重写原trace路径。Pool活动卡变化与不可变实现分别绑定。
4. Stages.run只选择角色/问题允许的事实和对象，生成一份task_packet事实／索引，再从同一对象渲染brief。固定运行辅助和任务资产复用原发布方式，不重新序列化payload、不对完整JSON做路径字符串替换、不为目录读取图片像素。
5. 仍需进行来源身份、来源SHA和实际访问数据的原严格验证；摘要不能代替正式必需校验。Reader在一次调用内部完成有限类型引用解码与展示，不递归开放任意文件；不引入lazy授权、动态挂载平台或跨会话缓存服务。
6. prepare是受控动态发布，stage_status/可信检查仍按当前字节绑定读取，不能把初始静态索引误认为最新通过状态。数据、合同或运行实现变化继续使旧阶段/收据拒绝或失效。统一复用既有source_version/export_version和运行时身份，不为三个显示层增加三套独立版本系统。

物理目录可以保持当前已有组织：阶段inputs下是brief/task_packet、小的details与必要case/依赖入口；对象本体在原library/objects、原执行或prepared版本目录。存储文件嵌套并不要求模型照着目录逐层读取。records/cases/source等业务读取把这些路径差异封在Reader内。这样保留正式证据存储，避免工作包发布前再把整批原始数据转换成一套独立展示数据库。

### 26.7 A12工作顺序与最小提示调整

同一A12会话内按以下顺序完成，使用已有problem/use_plan/target/critic字段：

1. 利用初始摘要确定能力缺口、真实输出消费者，以及现有工具／程序本身的不足；选择1–3问题，不填名额或五Q配额。
2. 批量获取这些判断所缺的实际公开输入、准确接口和合法参考说明；从原目录直达，不为证明阅读重复读取。
3. 在首次prepare前明确能力的输入输出语义、评价原理和较好／较差输出的依据，再完成target/preparer。只在已有交付中表达必要科学判断，不新写计划或长推理报告。
4. 正式prepare沿原规则抽取完整实际case并冻结；核对原覆盖及参考可用性，完成critic和全部独立fixtures。实际证据缺失按原规则处理，不能补造golden、删除困难case或把估计目标悄悄变成同公式自测。
5. 用原self_test验证最终字节，修真实错误后提交。prepare不增加预检查会话，Host不自动替Agent选择阈值、参考、分类或目标。

A3提示引导使用同屏正式比较，三个新实现检验可区分的方法假设；A4提示明确当前参考为最近外轮E_t，完整任务优先、根据证据设计有区分的程序集；A5提示复用现成表并保留真实解释范围。用这些句子替换原含糊／重复指令，不把本方案全文加入上下文，不减少必要验证或加入响应次数硬预算。

### 26.8 实施依赖、文件范围和验收

| 顺序 | 修改范围 | 必须先满足的条件／验收 |
|---|---|---|
| 1 新开发链 | controller.run_task、原选择helper调用、相关config身份／恢复及测试 | 本轮合法program_id集合选优；Fix2→本轮0仍晋级新0；连续0选择最近轮；上轮高分不阻止本轮低分前推；缓存复用不改变集合；A3和最终评估不变 |
| 2 小事实与索引 | summaries、services.wave、search.score_all、已有preparation/Pool发布出口 | 利用已有可信数据生成一次；逐项与原正式结果一致；原case、Q/Rebuffer、seed balancing、私有范围和完整分母不变 |
| 3 单一导航与角色投影 | views、agent.Stages.run、阶段原capability／共享格式定义 | brief与task_packet同源；停止冗余导航生成；A4完整业务源码与必要接口仍初始可见；没有未授权角色入口 |
| 4 批量Reader | packet_reader、stage_tools及两个原模型后端的共享运输／必要case_data复用 | sections/fields语义保留；records严格注册/SHA/角色绑定；一请求解开原有限引用链；summary/full、分页和精确错误不变 |
| 5 精简提示与交接 | target_critic、inner_propose、program_compose、pool_maintain、delivery_summaries | 目标／评价顺序调整；A3比较表可直接使用；每问题短交接；无新增报告、计划、反思会话、科学硬门槛 |
| 6 CPU与真实性能 | 现有Ours回归和相关新合同回归；真实工作包只读对照 | 全套相关CPU通过；新协议拒绝混用旧阶段；实际I/O／装配／读取与大小对照；新模型／GPU结果另行验收 |

性能对照应分别测首次装配与恢复、prepare前后，记录每角色装配墙钟、读取文件数／字节、codec恢复次数、序列化字节、链接数、首屏大小、典型业务查询次数与响应大小。使用相同任务材料与原授权选择，注明冷热缓存和硬链接口径；不能用文件数或静态字节推算真实token。至少验证“看最近三候选完整比较”“读一个case”“读一条诊断及相关输出/measurement”“读取准确工具合同”“准备后检查状态”可以从初始索引直接定位或一次批量取得，不要求先逐级拿文件路径。

CPU需覆盖外轮新链全部分支、崩溃前后选择/父引用一致、同冻结绑定的真实执行复用、各角色case/参考权限、错误／缺测与0的区分、checksum篡改拒绝、共同元数据展示去重、完整数据导出、动态prepare/check身份、旧阶段拒绝和原MPS/进程owner停止机制。A3比较汇总必须与原Fraction/量化score_q和原coverage逐项一致，绝不从12条诊断样本估计总体。

本轮仅交付设计及更新唯一规范，运行代码仍未实施上述新方法。183份上轮分析来源、当前源码与新盘点均只读，历史报告、执行、case、target/critic/fixture和成绩不变。实现后的token沿§1.4实际计量，成功率稳定性需新模型／真实执行重复验证，不承诺必然提高；开发链允许下降是用户明确选择，不以“成绩不降”掩盖该变化。§3.3两项待定方法继续待定。
