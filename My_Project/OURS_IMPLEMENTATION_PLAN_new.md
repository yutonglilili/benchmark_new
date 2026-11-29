# Ours 实现方案与验收记录

目标协议 `ours-tool-pool-v3`，当前实现更新于 2026-11-30。本文件是工作区唯一的 Ours 架构、方法决定和验收说明。上一版全文、源码及校验清单已保存于实验数据盘。

## 1. 本次确认的方法

完整实验依次执行 ASPIRE Fix 程序导入、当前任务 W₀、演化、冻结、validation、程序选择、held-out 和实验完成。Fix 的历史得分不作为当前 W₀。程序来源信息由脚本记录。

每个完整逻辑 Agent 阶段独立创建 Codex thread，会话身份由实验根目录、任务和完整 stage 路径共同确定。A1→A2、A2→A3、A3 跨内轮、A4→A5、跨外轮及跨方向均不继承聊天、推理或压缩摘要。一个阶段内部的读写、测试和多次模型响应仍使用同一 thread；连接恢复沿用该阶段的 thread、workspace、scratch 和原剩余预算。五方向继续由原控制器独立并行推进，全部封存后进入 A4，不增加总控 Agent 或 Codex 子 Agent。同阶段仍用 Codex 自动压缩，模型上下文保持 131072、自动压缩阈值保持 104857。

第一外轮仅把 Fix 和 W₀ 当参考，开发赢家从新程序中产生。之后以演化最佳程序作为当前程序，从本轮新程序和上一轮演化最佳程序中选新赢家。单技能先比任务成功数再比平均进度，组合任务先比平均进度再比成功数。完全相同的成绩优先保留已有演化程序。Fix 在演化结束后的 validation 才与演化程序比较。

每外轮最多八个新程序，默认最多五外轮。某外轮没有有效新程序时记录失败并消耗该外轮，已有演化程序继续作为后续起点。第一轮失败后，后续工作包以执行历史和任务信息为依据建立程序。全部外轮均无演化程序时，冻结记录 final=null，Fix 完成最终评测。W₀ 已全成功时可直接进入最终评测。

### 1.1 内轮预算

以最新已结算开发波中新增真实执行的局部表现分配；复用执行记录不重复增加预算证据。已知结果覆盖率至少 50%，并且覆盖至少 50% 开发 seed 时视为证据足够。证据足够且失败率≤10%分配 0 轮，其余分配最多 1 轮。首次缺少局部效果证据分配 1 轮。0 轮直接交空集，跳过方向推理；非零方向本外轮只执行一次 A3 和离线评分。2026-11-27 用户要求本轮先取消多内轮，当前默认由原 0/3 改为 0/1。

一个方向每外轮仅执行一次 A2，critic 在本方向全部内轮固定。A3 每轮只交 0–5 个候选。评分和错误保留为后续外轮的历史证据；当前单内轮结束时交本轮 Top3。失败 case 按零贡献参与固定 case 总体比较，至少有一个有效分数的候选可以排名。相同得分比较有分 case 数和稳定身份。

### 1.2 Agent 与脚本的职责

| 阶段 | Agent 交付 | 脚本职责 |
|---|---|---|
| A1 | target.json、prepare_inputs.py，目标和输入输出说明 | 分配方向和目标身份，准备真实输入预览 |
| A2 | critic.py、critic.json，离线评分、L2 读取与真实效果判定 | 供应接口与记录，加载交付并固定本方向 critic |
| A3 | submit.json 列出候选目录，每目录 tool.py、card.json | 识别导入依赖，执行所有 case、评分、排名和归档 |
| A4 | 各程序目录中的 policy.py，可带 helpers/*.py | 冻结当前允许工具目录和文件依赖，真实执行并记录实际调用 |
| A5 | pool_update.json 中的增删替换、分组及简短经验 | 原子发布目录和统计，记录本波维护结果 |

各阶段提供可运行结构样例。Agent 在当前正常 turn 内自行检查与测试，然后提交。ID、哈希、来源记录、执行编号、文件发布和统计均由系统产生。交付不要求来源版本列表、依赖清单、证据白名单、已读回执、部署表、integration plan、工具绑定表或操作 ID。

### 1.3 错误与恢复

交付后只检查执行需要的文件和入口、数据可读性及返回格式。删除复杂 JSON Schema、好坏样例排序校准、确定性校准及输出使用的 opcode 证明。

`delivery.py` 只检查执行器实际消费的字段容器和入口类型，并作为 `ours_delivery.py` 发布给 Agent 的本地自测。A2 的 references、effects、subject_roles、参数及选择器类型在交付时处理，不允许延迟到真实效果结算才抛类型异常。A5 的可选 notes/groups 不可用时记录警告，合法增删替换仍可原子完成；不可执行的核心操作按交付失败处理。缺省／空的可选集合统一处理，不做任务质量验收。

验收失败只记录一次，脚本不追加 prompt 让 Agent 修订。A1/A2 失败使该方向交空集，A3 失败消耗当前内轮且可进入下一内轮，A4 无有效程序使该外轮结算失败，A5 失败保留当前池并完成结算。候选代码和 critic 异常在 case 记录中保留。离线输出超过实际文件限额、运行中主动退出或本地数值库崩溃均留下 case 错误，不能按缺少完整响应直接阻塞全部方向；worker 尚未初始化的错误单列为基础设施故障。合法程序仍参与后续选择。

模型连接故障仅在原进程已停止、原生会话已知和原预算仍有剩余时同阶段原 thread 续接一次。正常阶段预算仍为 3,000 秒。人工取消直接保存现场。执行基础设施错误单独记录，UNKNOWN 不计作任务失败。新阶段会话登记在任务 model/conversations/stages/<完整 stage>/，沿用 job 幂等登记、锁和 native_thread.json 校验；恢复 job_id 改变不重置会话或阶段预算。首次 turn 经原运行时 thread/start，恢复经 thread/resume，不 fork 旧对话。此布局仅用于新实验；缺少新会话登记的旧未结束阶段必须由原运行时处理，不迁移原会话，也不重写已签发输入。旧终态收据保持封存。

模型池接入的传输等待与阶段预算分开：队列单次轮询仍为 1 秒，接入 HTTP 传输最多等待 30 秒；续租及释放维持各自的短期限。socket 超时只有在真实阶段／阶段组预算耗尽或取消时才按相应终态处理，仍有预算的连接超时归为 api_error，沿既有原会话连接续接规则，不追加交付修订或新预算。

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


## 2. 完整执行链路

| 步骤 | 执行内容 | 分支 |
|---|---|---|
| S00 | 导入完成的 Fix 程序及实际文件依赖，当前任务运行十二开发 seed 得 W₀ | W₀ 全成功进入冻结，否则开始外轮 |
| S01 | 从上次开发波分配五方向 0/1 预算 | 0 轮直接封存空交付 |
| S02 → A1 | 准备方向包与当前目录，独立会话定义目标和 prepare_inputs | 无有效目标结束本方向 |
| S03 | 按实际公开 context 准备每 seed 最多四个输入，保留排除原因 | 无输入结束本方向 |
| S04 → A2 | 提供预览目录、任务资产、L2 接口及交付样例，独立会话可用 A2 草稿自测 | 一次提交，失败结束本方向 |
| S05 | 固定 critic、实际 case 和参考读取配置 | 参考缺失记录不可用，其他 case 可继续 |
| S06 → A3 | 独立会话提供固定 critic、case 目录、上一内轮正式反馈与候选摘要 | 提交候选或空列表 |
| S07 | 真实离线运行、逐 case 评分和历史 Top3 | 当前最多一轮，评分后结束方向 |
| S08 | 汇合五方向交付和最多十五个候选 | 全部 handoff 到齐进入 A4 |
| S09 → A4 | 准备全局真实执行包与目录，独立会话生成完整程序 | 一次提交各程序目录 |
| S10 | 加载和封装有效程序与实际工具引用 | 某程序无效记录错误，其余继续 |
| S11 | 新程序和已有演化程序在相同开发 seed 执行 | 首次建立演化程序时不把 Fix 加入候选矩阵 |
| S12 | 工具局部效果判定、任务矩阵结算、选择演化最佳程序 | 一直保留任务官方结果与局部效果各自定义 |
| S13 → A5 | 独立会话读取最新真实执行包、目录、工具统计及候选摘要 | 仅交目录更新和经验 |
| S14 | 原子发布私有池和对应统计 | 无效事务保留前池 |
| S15 | 封存本外轮程序、池和结果 | 全成功或外轮用尽进入冻结，否则下一外轮 |
| S16 | 冻结 Fix、演化最佳程序及已提交池 | 没有演化程序时冻结 final=null |
| S17 | validation seed 13–24 比较冻结 Fix 和演化程序 | 相同程序只执行一份 |
| S18 | 按 validation 选定程序并先保存 selection.json | 平均官方进度优先，成功率次之，完全平分选演化程序 |
| S19 | 仅选定程序执行 held-out seed 25–48 | 不把 held-out 成绩反馈给选定过程 |
| S20 | 生成正式结果及实验完成状态 | 全部可信 seed 和报告完成后才标记 complete |

validation 与 held-out 复用共享 Benchmark 执行器、任务计分和选择函数。结果不反馈给方向搜索，也不进入跨任务工具统计。独立评测缺 seed 时保留执行证据并从未完成 seed 续接。

## 3. 工作包与交付接口

全局包只选真实执行 trace，按最近三波由新到旧抽样，总上限 36。A4/A5 不关联、不挂载离线 result、case 输出或诊断。真实执行摘要含整任务成败、进度、程序入口、公开调用和实际工具效果。目录、候选、统计和矩阵通过文件引用按需读取。

方向包按本 Q 的实际工具效果选取 trace 和相关调用，保留全程序入口与整次执行摘要。最多 36 条 trace 和 72 条关联离线 result。A3 当前诊断最多 108 条，优先最近内轮，不累计历史工作包。首次 W₀ 缺少局部效果记录时提供简短执行摘要和每种公开观测的一份示例文件；摘要仅列字段和路径。后续方向包没有带效果标签的 trace 时同样提供最新开发矩阵的执行摘要。输入准备可复用最近三波矩阵中仍有效的真实观测，按 execution_id 去重，与统计中是否计为新增执行分开处理。数组、图片和程序文件使用单份内容对象及引用，存储副本不进入模型上下文。

所有推理阶段可直接读取任务交互资产清单中的 USDA、mesh 和依赖。L3 推荐器和旧人工特权策略已退出当前方法。L2、公开数据编解码、坐标转换和采证接口服务于离线与真实效果检查。

工作区、离线隔离执行和新构建的真实程序包均提供同一份 public_codec.py，来源为 policies/ours/runtime.py。Agent 按提示使用的公开编解码模块由脚本交付，不要求 Agent 复制文件或声明该依赖；增加模块不扩大可读取的记录或真值范围。已冻结程序包仍保持原字节。

### 3.1 工具接口

prepare_inputs(context) 返回一个工具输入字典。记录缺少数据时可抛出 InputUnavailable。工具导出 run(inputs)，公开 API 在真实执行时以 public.<name> 和裸函数名提供。离线公开读取仅回放同一 capture 的真实调用和参数，无法推进仿真。生成工具可通过 tool_<selection_name> 模块导入，系统解析真实依赖。

A2 的 evaluate(output, case, api) 返回非负有限 score（不做分数质量校准），可带 measurements 和 ready。check_effect(event, api) 返回 pass/fail/unknown，可带 measurements 和 reason；后两项缺省时脚本保存空对象和空文字。参考配置描述实际读取需要的 profile 和实体、相机或关节选择器，固定单位及语义由接口目录供应。critic 负责自己的参数、效果和 READY 语义。未列 effects 时默认用一项 subject_output_available 上的 output_quality 检查，仍调用该 Agent 交付的 check_effect。所有推理工作区提供同版 ours_public_api.py、ours_critic_api.py 与工具别名模块，供 Agent 在正常 turn 内自测；不因未提供自测报告而拒收。真实任务打分标准对 Agent 隐藏。

A4 可在 helpers/ 保存普通局部模块，以 from helpers.<module> import <function> 导入；模块封装为独立包，避免覆盖运行时文件。A4 导出 run_task(public, tools)。通过 tools.latest_observation() 取得公开 context。使用 with tools.effect(context) as scope 包围工具调用与相关公开动作，scope.call(selection_name, inputs=None, role="output") 执行工具。inputs 省略时自动调用冻结 preparer。系统分配调用 ID、scope、检查点和模块绑定。多输出联合检查可以在实际调用中指定语义角色。普通内部依赖调用也保留调用记录，但没有独立检查点绑定时统计为 unknown，不借用上层工具的 pass 充作自身成功。

A5 的 add、remove、replace 决策操作工具别名，notes 和 groups 为可选文字。一次 replace 的 old/new 列表支持一对一、多对一和一对多，系统执行原子事务并记录对应关系。初始公开 API 固定。生成工具可在无真实调用、全 unknown 或存在失败时入池，统计由脚本按 execution_id 和 invocation 去重生成。

五阶段使用同一结构：目标、当前材料、交付格式、接口规则、建议工作顺序、本地自测。先读 inputs/overview.json 的当前目录，再按需读 stage_context.json 及详细原件；没有强制全读。目录只投影已授权 packet/material，列阶段、必交文件、程序/目标/critic、工具短别名与签名及详细契约位置、case ID/操作/seed/文件入口。overview.json 使用多行 JSON，只保留各索引前三项预览、总数及 overview_cases.jsonl / overview_tools.jsonl 全量分页索引入口；完整去重 schema 仅放在 details/input_schemas.json，不再内嵌目录。数组仅显示 type/shape/dtype，不显示数值；单位和坐标系只用既有声明，不猜测。所有原件保留，A4/A5 不通过目录获得离线 case 或 result。目录与辅助代码正常冻结并登记，阶段恢复继续使用原冻结输入。

self_test.py 保留可选格式命令、引用式 case 加载、普通模块加载和同捕获公开读数回放。load_a2_case(case_ref, critic_json) 从当前 preview 索引解析 case_ref，每次重读草稿 critic.json 并调用 delivery.normalize_critic，与正式 accept_critic 共用默认值、引用 ID、参数和 effect/checkpoint 解释。facts.SealedEvidence 用宿主封印读取，published_references.PublishedEvidence 只用已授权 SnapshotScene；两者调用同一 reference_core 计算参考，不另写几何/关节/相机算法。get_pose 两条路径均通过 Pose.from_privileged 解码，只依据明确 quaternion_xyzw / quaternion_wxyz 字段转换；非字符串或空主体返回 unavailable，evaluate 仍可处理缺参考，effect 缺必要参考保持 unknown。当前任务已验证名称与 prim 对应关系、捕获别名随材料发布，不读取宿主私有名称库。缺 phase、query、reset anchor、名称校验或单位相机帧兼容性时保留 unavailable；manifest、数组及 stamp 的完整性错误明确报错。未发布 reset anchor 时不能用当前姿态代替它。正式 S05 仍只按最终交付创建 epoch 和绑定 case。

加载后的 case 与正式 worker 一致；case_ref、inputs_ref/context_ref/references_ref、snapshot_file 只用于加载与诊断，不给 critic 增加专有字段。API/event 对象、有限分数和 effect 返回检查与正式执行共用。以下命令是可选能力，不是新的交付门槛：

    python inputs/self_test.py A2 outputs/submission
    python inputs/self_test.py A2 outputs/submission --bind-preview case_01 case_02 --out outputs/self_test/binding_01
    python inputs/self_test.py A2 outputs/submission --fixtures outputs/function_samples.jsonl --out outputs/self_test/functions_01

fixtures 是 JSONL：每行显式指定索引中的 case_ref，可提供 output 或 event；output 必须为适用的已有授权输出或 A2 自编函数样例，不自动生成理想输出、不把 inputs 当 output。缺 output/event 明记未执行。evaluate 仍能自行处理不可用参考；effect 缺必要参考时为 unknown。低分或 READY=false 是函数完成而不是执行异常；非法返回/NaN 不修复成合法分数。人工事件只验证函数，不证明真实物理效果；不新增事件回放系统。

结果仅保存到本阶段 outputs/self_test/<run_id>/，与 submission 分开；终端打印检查、完成/错误/未执行/超时等计数、全部异常类别、不可用原因、评分/READY简述和详情位置。详细返回及数组、完整 Python traceback 和本次捕获 stdout/stderr 落盘（A2 自测进程内重定向文件描述符 1/2，包含 Python、原生写入及继承标准流的子进程；finally 刷新并恢复），不重复复制已有 Bash 长日志。测试进行中持久记录 active_check 和 incomplete；捕获到中断/可选本地 timeout 时保存已有结果。SIGKILL 等不可捕获终止不能补造终态，保留 incomplete。--timeout-seconds 仅限制本地测试，不增加阶段预算。报告不传下一阶段、不入池、不写正式评分或影响分配，也不要求必交或修订重试。

使用现有 grep 定位、read_file 的 start_line/end_line 分页、edit_file 精确当前文本和 copy_file 局部复用；编辑失败先读当前文本。共享 workspace tools 的分页、输出上限、日志落盘及短写入回执保持原样。本次不裁剪阶段内已有消息，也不增加发现筛选、记忆摘要或额外交接。

A3 的全部可引用前内轮候选及其传递依赖挂到 inputs/dependencies，previous_tools 列出实际别名模块。A4 冻结完整的本次允许目录，支持运行时计算工具名，不再以 AST 中是否出现完整字符串推测工具使用。文件按共享对象引用保存；S10 记录可用目录，不把“已挂载”记作“已使用”。实际调用由 Monitor 记录。A4/A5 仅补充各方向候选的紧凑排名摘要，不恢复逐 case 的离线输出／诊断，跨不同 critic 的数值不视为可直接比较。

效果评估的 evaluation／epoch 编号不写入执行入口 code.py；机器人只能取得工具／别名／公开 API 的运行目录。物理缓存身份使用实际代码、preparer、工具绑定、公开运行时和环境输入，不使用评分记录编号；执行后的效果归类仍绑定当前评估记录。新参考确实需要旧执行未采集的数据时，记录补采原因后重新执行。只改评估记录且实际执行目录不变时复用物理执行。

作用域以实际 OS 工作区和公开引用挂载为准：inputs/evidence 只读，outputs 可写，/tmp 隔离。最终文件由 outputs/submission 收取。删除 Ours 请求中不实际生效的逐路径 scope 声明；这不扩大宿主仓库、其他任务或 held-out 的读取权限。上下文仍按文件索引自主读取，阶段切换不自动挂载以前的临时文件。

### 3.2 L2 接口、参考绑定与历史 IK

每个参考都绑定到当前 case 的目标实体和采集时刻。最小元数据为 `entity`、`semantic`、`frame`、`unit`、`capture_id`；图像还含 `camera_id` 和图像帧。输出“可见点云 OBB 中心”时，应按同帧可见区域构造该中心，不能拿物体 prim 原点代替；指定目标由输入／任务绑定，不能让候选改成离其输出最近的另一个物体。

公开查询词和采证目录中的实体 ID 可能不同。对已核实的场景，S04 随新发出的 A2 工作包交付名称对应表和修订号。S05 把修订号绑定到 critic 的参考声明，离线评价和真实检查点沿用该版本。解析时核对该次采集目录中的完整场景 prim，优先尊重采集时已经登记的实体和别名，还须满足原有时刻、相机、帧和单位条件。未经核实的名称保留不可用。已发出的旧工作包、已结束的方向及已冻结的旧 critic 沿用原口径，原始物理执行和 Benchmark 任务评分保持封存。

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

A2 自行组合测量，在 `evaluate` 和 `check_effect` 中给出离线评分及真实效果判定。当前工作包为每种参考列出主体类型、语义、单位、坐标系与可用选择字段。读取面板本身的位姿直接用实体；读取关节可绑定上下文中的关节 ID，也可在绑定实体的同时显式声明 `joint_id`。后者逐个检查点核对关节 prim 和 USD 两端刚体，只有与当前实体精确相连才可取数。同名关节处于不同子树时目录提供可区分的完整标识。没有选关节时沿用直接查询语义，实体到关节的自动选择仍待决定。

A2 声明的 26 类参考由上述读取器及封存的仿真事实提供。各行均隐含同一次执行的 capture 与采样边界。实体／关节参考可通过 `entity_binding` 从公开 context 字段选择，也可通过 `entity_id` 显式指定已记录场景目录中的精确 ID，二者择一。后者适用于公开调用参数是自由查询文字、与登记 ID 不同的情况，由 A2 自行选定实际资产，评测脚本按 ID 读取。关节可直接选择关节 ID，或选择实体后显式给出 `joint_id`。返回记录含 `available`、`value`、语义、坐标系、单位和采集编号；critic 使用已声明的参考 ID 调用 `reference_api.resolve(id)`。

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

参考默认读取检查点的 after 边界。若同一次调用采集了前后两端，A2 可分别以 `sample_phase` 声明 before、after，再在自己的判定中计算变化。只有 after 的公开观测无法补出 before。缺少离线评分所需事实时逐 case 保存不可用记录，由 critic 决定能否给分，S12 缺少真实检查所需事实时把该项记为 unknown 并记录缺失引用。S11 检查缓存执行是否满足新声明的采集需求。外轮以 Benchmark 的任务结果结算，A2 的局部工具判定单独统计。

A1、A2、A3 的查询必须落在各自可见记录或明确供应输入来源的封存快照上；没有快照支持时返回 unavailable。不能查询当前活跃环境，冒充另一个历史时刻。L2 的通用测量仍可用于这些快照。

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

- 未指定 joint_id 时，是否允许脚本自动沿实体关系选择关节。现行实现需要 A2 显式选择实体／关节，名称对应只处理已核实的同一实体。
- Agent 自编新底层仿真采集器的交付和运行权限。现行实现允许 A2 组合现有 L2 参考和普通数值算法，尚不安装 Agent 编写的仿真插件。

## 4. 并行、物理执行与 MPS

每批任务从同一已提交池建立私有分支，互不看到批内其他任务更新。批末合并新增和无冲突修改。互斥旧版本替换保留批初条目并记录冲突，下一批继承合并池。私有分支的原交付、统计和冲突证据保留。

每任务独立 GPU，单卡最多四个原生 worker。seed 按既有映射固定到 GPU，同卡 worker 共享该 GPU 的待执行队列，不再将 seed 模余组永久固定到某一个 worker；多卡组的 worker 不跨 GPU 取任务。所有输出、日志、会话、缓存和 scratch 位于 /data-training/lyt/outputs/。导航缓存路径显式设定，执行期间保持固定。

MPS 由启动器按 GPU 创建本实验私有服务，删除共享服务附着参数和分支。GPU 所有权锁防止重复占用，持久所有权记录防止未清理的服务在启动器退出后被误认为已释放；只允许相同实验清理自己的遗留服务，不按路径猜测接管历史服务。

退出和恢复共用一处跨进程事务锁，删除重复进程内锁及另一套恢复锁。队列按活跃等待者分配足够的事务等待时间，四 worker 同时退出不再受固定 90 秒排队限制。控制命令、服务启动、/proc 检查和清理均有截止时间；进程已 SIGKILL 但仍不能退出时，命令执行器不会再次无限 wait／communicate。/proc 检查在有界辅助进程中进行，避免驱动异常使主控制器卡在读取进程信息。

客户端列表查询及终止后的确认查询各允许 30 秒，客户端终止请求允许 60 秒。协调预算按活跃等待者数乘以完整事务预算（两次查询、终止及收尾）推导；supervisor 的清理状态与等待也使用这一预算，删除另一处固定 85 秒假设。查询仍超过上限或终止无法确认时，记录真实基础设施异常并隔离，不将慢查询无界延长，也不将失联当成退出成功。

正常退出需要收到成功确认；确认超时后重新查询客户端，只有新查询确认已离开才能接受这次超时。失败会立即记录隔离原因、命令输出及状态，阻止新试次派发。Ours 收齐当前槽终态后协调当前任务 GPU 的私有服务恢复；故障服务与其已确认归属的客户端作为一个范围停止，之后才重新启动服务。通用 supervisor 只向原生任务主进程请求退出，不向 CUDA 后代直接发信号绕过 MPS。保留 UNKNOWN，可信执行复用；原 UNKNOWN 收据不改写；若恢复后原进程身份全部确认退出，另存 recovery_clearance 后续跑；仍不能确认停止则明确报基础设施错误，不盲目重派。一次恢复后仍失败即上报。恢复不选控制器或其祖先进程，不操作其他实验／其他 GPU 的服务。

服务已隔离时，仍存活客户端的退出请求立即交给该服务的恢复协调器，不再排队反复查询已失联服务；等待锁期间若另一个请求触发隔离，取得锁后同样不再发送控制命令。原始隔离原因保留，退出错误仍明确返回，不能据此标记客户端已退出。

同一批原生 case 的一次恢复预算也覆盖进程已确认停止的独立基础设施 UNKNOWN（如 PhysX 显存分配失败）。收齐槽终态后通过同一执行缓存续跑，已可信的 case 直接复用，UNKNOWN 另建 attempt；只有隔离标记存在时才恢复 MPS，健康服务不重启。仍不能确认旧进程退出则缓存拒绝重派，第二遍仍失败即上报，不追加 Agent 推理、任务失败或无限重试。监控在 UNKNOWN 收据产生后即告警，不等其他槽结束；后续可信 attempt 完成后转为历史异常。

supervisor 在 status.json 发布 running、cleanup、terminal 状态；cleanup 记录更新时间、活跃 PID 与截止时间，并兼容四 worker 正常退出排队。停止失败也发布 result.json，不再无限等待；控制器能识别仍存活但清理已过期的 supervisor。原生有效执行仍使用既有启动 watchdog 和活动策略预算，不额外套缩短评测的总墙钟时限。UNKNOWN 与可信任务失败分开记录。

## 5. 本次实现与验收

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
