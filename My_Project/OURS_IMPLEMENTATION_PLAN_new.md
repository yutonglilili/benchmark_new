# OURS TOOL POOL IMPLEMENTATION PLAN

技能库驱动的五方向演化架构 · 目标规格 2.2 · `ours-tool-pool-v2.2` · 2026-11-19

第一部分说明方法、参数和正常执行顺序；第二部分规定文件、算法、Prompt、校验与恢复。A1–A5调用Agent，S0–S5及包准备、文件验收、输入构造、评分和统计均由脚本执行。阶段契约与验收标准见正文。当前代码入口、验证覆盖和真实仿真验收状态分别见 §12.5、§12.8。

# 第一部分　方法设计

## 1. 方法、对象与规模

本方法的工具池就是技能库（Skill Library，记作T），保存可复用的可执行工具、规格、使用经验和执行统计；不另建一套并列的skill library。每个外轮从当前程序P、正式工具池快照T_t和已提交真实记录出发。五类方向分别定义一个目标工具，先制定critic，再在固定公开输入上搜索，最终各交付最多三个候选。它们组成临时候选目录C_t，不立即进入工具池。

A4使用T_t和C_t编写最多八份完整任务程序。S3执行真实仿真，S4计算调用效果、任务成绩和工具执行统计，更新P并提交真实波次。随后重新构造包含本波的全局工作包，A5提出工具池维护，S5验收并发布T_{t+1}，最后判断继续外循环或冻结。

### 1.1 主要对象

| 对象 | 含义 |
|---|---|
| P₀／P | Fix程序／当前完整任务最优程序，始终保留独立对照 |
| T_t | 正式工具池在本外轮开始时的已发布快照，含锁定的初始 API 和 A5 已收录的生成工具。成员身份表示可供选用，实测程度另记 |
| C_t | 本外轮最多15个最终候选及代码、契约和离线评价，只供临时集成 |
| 版本原件库 | 所有候选、正式池和已下架版本的不可变代码、契约、依赖及评价；不等于正式目录 |
| Q／方向d | 五种固定职责／本外轮在某Q下的一项工具优化任务 |
| case／result | 一份公开回放输入／某准确工具版本处理该输入后的执行和评分记录 |
| trace | 一份完整程序在一个seed上的真实执行原件 |
| wave | 一个已提交真实矩阵及其调用分类、准确工具引用和选优收据 |
| H_d[Q] | 五类之一的方向工作包索引：固定历史、输入预览、冻结评价与当前内轮反馈；只引用原件 |
| H_g_pre／H_g_post | A4使用的执行前全局包／A5使用的包含本波的执行后全局包 |
| 维护请求 | A5 对生成工具提出的修改、合并或拆分意图；草稿在产生完整、离线验收的版本前只作请求保存 |

工具池由实验启动时固定的pool_scope_id隔离。同一作用域可累计多个开发任务的使用史；每个任务仍有自己的P、开发seed和rebuffer波次窗口。wave_id和execution_id在pool_scope内全局唯一，局部轮号须附task/run命名空间。validation/held-out不得参与可继续更新的执行统计、A5决策或工具优化。

### 1.2 参数

| 参数 | 默认值或上限 |
|---|---:|
| 外轮／固定Q管线／每Q目标 | 5／5／1 |
| 每方向内轮上限b_Q／每内轮候选／最终候选 | 按上一波统计分配1、3或5／≤5／≤3 |
| 每方向固定输入 | 12个开发seed，每seed≤4，共≤48 case |
| 每方向每个生成轮 | ≤5份实现、≤240条首次离线评价 |
| 每外轮新实现／首次离线评价 | ≤5Σb_Q／≤240Σb_Q，绝对上限125／6000；换 critic 对旧候选的重评另记工作量 |
| 临时候选C_t／对应最终评价行 | ≤15／≤720 |
| 完整候选程序 | ≤8 |
| 每程序真实开发seed／候选trace | 12／≤96 |
| 独立P对照 | 12 seed，可复用身份匹配的旧结果 |
| 单波真实执行原件 | 候选≤96＋P≤12，总≤108；缓存不新增物理原件 |
| 单个历史包 | 总≤36 trace＋≤72条关联result |
| 全局trace目标 | 任务成功18、失败18；类内code均衡 |
| 方向trace目标 | 局部失败12、unknown12、成功12；类内code均衡 |
| 历史result目标 | 提升/下降/持平/报错各18；类内工具版本均衡 |
| 当前方向诊断 | 总≤108 result，四类各27；逐轮替换 |
| 历史入口 | 当前任务最近3个已提交波；最新波合格trace总量不足36才补旧波 |
| Agent逻辑阶段 | 3000秒；中断记录当前阶段、作业与已用时间 |

五条方向管线按后端许可运行。没有 critic 回退时，五方向 A1/A2 各一次、A3 各至多 b_Q 次，加上 A4/A5，合计至多 `12＋Σb_Q` 次。发生回退时，另记 A2 修订和同一编号内轮 A3 再进入的实际调用。生成轮数、修订次数、旧候选重评行数分别报告。公共单 skill 300 秒限制沿用现有执行器作用域。

### 1.3 按真实执行表现分配内轮

每个外轮开始、A1之前，脚本从当前任务上一份已提交wave的全量新候选trace统计五类Q，分别冻结b_Q∈{1,3,5}。不使用36条阅读抽样、离线分数、跨任务累计通过率或A5的文字评价决定轮数。

统计单位为`(execution_id,Q)`：本次真实执行中该Q有实际主体且任一目标fail，计一份fail；否则有unknown计unknown；否则有pass计pass；未实际执行该Q不计。失败后重试成功仍保留一次fail观察，用来反映局部不稳定，不表示该Q是整任务失败根因。多次重试和多个目标不会增加同一执行/Q的票数。

令P、F、U为上述数量，已知失败率r=F/(P+F)，已知覆盖率c=(P+F)/(P+F+U)。分母为零时为null。只有已知结局覆盖至少一半开发seed（12 seed时至少6个）且c≥0.50，才按失败率分档。

| 观察条件 | 内轮上限b_Q |
|---|---:|
| 无观察、已知seed不足一半或已知覆盖率不足0.50 | 3 |
| 观察充分且r≤0.10 | 1 |
| 观察充分且0.10<r<0.30 | 3 |
| 观察充分且r≥0.30 | 5 |

阈值是预先固定的资源分配参数，不是critic的质量阈值。unknown不算失败，也不能用于证明低失败率；共同目标只按自身冻结Q贡献一份方向观察，不复制为各参与工具独立失败。P独立对照和旧执行的缓存alias不作为新候选观察。W₀可一次使用合法Fix原件；Fix无局部Q时五方向均默认3轮，不按程序行号补标签。

b_Q 在本外轮固定。S1 达到 READY 即交付；额度用完，按当前 epoch 的完整合法成绩交历史 Top3。第 2 轮已结束时，b_Q=5 的方向还可生成 3 轮，b_Q=3 的方向还可生成 1 轮。回 A2、重评旧输出、更换包或接回作业都保留 inner_used。

## 2. 工具、主类与小类

### 2.1 五类职责

| Q | 职责 | 示例 |
|---|---|---|
| perception | 从公开观测估计目标、环境和状态 | 分割、定位、姿态/轴估计、状态验证 |
| navigation | 底座站位、靠近和路线 | 合法目标、路径、间隙、到达提案 |
| manipulation | 物体交互 | 单/双臂抓取、放置、开门、开合交互 |
| motion | 机械臂、关节和末端运动 | IK目标、轨迹、局部运动调整 |
| recovery | 依据公开反馈选择恢复动作 | 重试、切换、回退、停止决策 |

每条管线的primary_Q固定；工具Q列表包含它，复合职责可列其他Q。每个真实目标检查项只有一个明确Q。观测/状态和记录支持不是新增Q；null是未分型记录入口，不是第六条优化管线。

小类由Agent提出、A5统一维护，例如`manipulation/single_arm_grasp`、`manipulation/dual_arm_grasp`、`manipulation/open_door`。它只帮助检索工具，不改变rebuffer筛选、历史effect.Q或critic。没有合适小类可留null；脚本检查Q内slug唯一和引用有效，不自行猜语义同义词。

### 2.2 三种内容分开保存

| 内容 | 谁产生 | 是否可由A5修改 |
|---|---|---|
| 可执行版本 | A3或已有合法公开实现 | 不原地改；代码/接口/依赖变化产生新版本 |
| 工具卡及正式目录 | A5提出，S5发布 | 可改说明、小类和推荐条目；必须对应真实代码和契约 |
| 执行统计与任务证据 | 宿主和统计脚本 | 不允许Agent改计数、测量或原始结论 |

每个工具应能直接打开：功能、Q/小类、输入输出schema、规格/坐标/单位、实现步骤、代码和依赖、适用条件、限制、预期目标、任务使用史及实际效果。方法说明不复制实验流水账；任务事实通过执行统计和证据引用保留。

### 2.3 初始池、候选与依赖

S0 首次创建 scope 时按固定公开 API 注册表建立 T₀。每个直接与仿真环境交互的原生工具标记 `origin=initial_api, locked=true`，保留原生签名和版本。各任务继承同 scope 最近发布的正式池。A4 程序可以直接调用当前任务授权的原生 API，生成工具也可声明它们为依赖。离线 worker 只提供本工具及其依赖已声明的只读 API。对每个固定 case，仅在调用名、参数与该公开 capture 相符时回放所记录的公开返回值。动作、其他帧和不匹配的查询均不可用；worker 不启动仿真。任务授权按完整依赖闭包校验：当前任务不能调用某依赖时，相应工具仍在目录，但本任务不可执行。Fix/P 内普通函数保存在程序与 trace 中。生成工具使用 `run(inputs)` 和冻结的输入准备、消费者契约。

本轮五方向固定读取同一T_t，不读取其他方向本轮尚未交付的新结果。候选源码只依赖T_t中的公开工具或自身完整辅助代码，不相互导入同批新候选。A4可以将不同候选输出传入其他候选，真实组合效果由S3检验。

S2 封存 C_t。与 T_t 已收录版本源码、入口、契约和依赖身份完全相同的提交只记录重复引用，不占新候选名额。改动实现后生成新版本，记录父版本、独立离线评价和执行统计。S2 的交付与 T_t 按准确版本互斥。A4 从两者选择注册工具并自由编写程序代码。部署固定实际选用工具的版本、artifact、epoch 和 final_view；下架版本可供原已固定依赖解析。

### 2.4 可复用与实例答案

可以编写香蕉专用抓取工具，使用一组对象相对抓取姿态、预抓取距离、抬升量、接近方向或公开机器人标定。这些参数须有坐标、单位、来源和适用条件。固定世界目标坐标、task/seed到答案的查表、私有位姿和复制的某次成功轨迹不得进入工具代码或共享方法说明。

统计中的任务名称、次数、目标达成情况可以保留；具体目标位置等实例数值留在受控trace/result证据中。不能以“有小数”判断泄露，也不能将实例答案改名为default/cache后放行。

### 2.5 权限

| 执行者 | 允许范围 |
|---|---|
| A1/A2/A3 | 本方向H_d、T_t相关工具及维护请求；对明确来源做授权快照L2/L3分析 |
| A4 | T_t＋C_t、H_g_pre、P/完整成绩和工具执行统计摘要；无私有reader |
| A5 | T_t、C_t、H_g_post、全量调用生成的执行统计摘要、P依赖和已有维护请求；无任意全库读取 |
| 候选worker/任务程序 | 公开输入、许可公开依赖/L1，不读取critic、L2/L3或宿主判定 |
| critic/效果评价worker | 冻结case/scope对应的只读参考；不替程序执行动作 |

### 2.6 技能库的跨任务积累

工具池与skill library是同一对象：T保存可部署技能及其规格、分类和经验；rebuffer保存任务执行证据，C_t保存本轮待实测候选。不能把T实现成只活一轮的候选文件夹，也不能在旁边再建一套互不一致的技能库。

ASPIRE所称的skill library与这里的工具池在对象层面对应；本规格给出Ours的五Q分类、工具契约和演化期维护规则，不要求复制基线的存储格式。不同方法使用独立scope，Ours的更新不能写入基线评测所用的技能库。

| 入口 | 技能库与任务状态 |
|---|---|
| 首次创建pool_scope | 从锁定的原生公开 API 建立 T₀，固定作用域、API 版本和任务顺序 |
| 同一任务恢复 | 接回原T_t、P、wave、工作包、轮数分配和剩余预算 |
| 下一个开发任务 | 继承同scope最后已发布T及简短经验/执行统计；重新建立本任务Fix/P、seed、W₀与三波窗口 |
| 冻结validation/held-out | 固定本任务P、准确依赖及T快照；只读评测，不更新技能、经验、统计或后续轮数依据 |

新任务通过技能卡、代码、按任务分组的统计和A5精简经验利用旧任务知识；旧任务完整trace/result不会自动进入当前工作包。新任务的轮数分配从自身W₀/后续wave开始，不因旧任务某Q表现好就直接压成1轮。尚未完成的维护请求可继承，但只有当前任务适用的请求进入对应Q目标选择。

实验manifest记录pool_scope、起始快照、预定开发任务顺序及每任务结束快照。顺序积累使用同一scope并按顺序发布；禁止并发任务临时争用“最新库”而让调度顺序决定继承。独立任务实验使用独立scope。后续开发可继续更新库，但旧任务的冻结依赖与评测记录保持不变，held-out反馈不得流回开发库。

## 3. Rebuffer与执行统计

### 3.1 记录保存

真实执行完整保存trace，离线执行完整保存result，先保存事实再发布索引。未入池、下架或未选工具的代码、输入输出、观测、评分和错误仍保留。三波只限制默认trace入口，不是原件删除条件。

trace的任务成功/失败读官方结果。某个工具是否完成作用，由预先冻结目标、真实调用、消费者和检查点证据计算。成功/失败两栏必须带具体invocation和序号；unknown留在effects。不能按设计Q或超时最后一行猜根因。

### 3.2 全局包

H_g_pre从执行前已提交历史中取一份总≤36 trace：任务成败各18、类内code均衡、最新波优先，只有总量不足才补旧波。选定trace后沿全部实际调用精确关联最终离线视图，去重后按四类各18、类内版本均衡选≤72 result。数量不足按实给，不另选trace凑result。

S4提交新wave并更新索引后，另生成H_g_post给A5，采用相同规则但必须包含本次最新wave作为首个来源。不得复用H_g_pre或未完成的矩阵。即使最新波缺某标签，也先用该波其他类别补足，不为配比回读旧波。

### 3.3 方向包

H_d.history按实际目标Q和已执行主体调用筛选，按失败→unknown→成功归桶，目标各12、类内code均衡，总≤36 trace；只沿匹配调用关联≤72 result。历史在该方向内固定。

每外轮维护五个H_d[Q]索引，分别对应五类方向；A1/A2/A3只得到本Q当前索引。工作包只保存对象ID、准确版本、哈希、选中调用和模块引用，不复制完整trace、图像、点云或result。多个包引用同一原件时只保留一份内容。

A1确定目标后，脚本从独立的语义兼容公开context构造≤48输入预览，允许兼容Fix来源且不受历史36条名单限制；A2按需查阅，脚本逐项检查并冻结合法子集。A3读取固定历史/case/critic和一份当前诊断：上一完成内轮优先选四类各27，总≤108，不足才补更早同目标同epoch内轮，不逐轮累加。

36 条 trace 与 72 条 result 是每份历史包的供应上限。Agent 按当前决策选择记录，可用脚本提取具体调用、输入输出、观测或反馈后再返回模型。宿主记录可核验的整件读取；未读、局部读取或缺少阅读回执均不影响交付验收和轮次推进。未选记录的引用不递归授予权限。工具小类不参与这些筛选。

### 3.4 固定统计与经验归纳

S4从全部可信实际调用统计，而不是从36条抽样估计。每版本分别保存：调用次数与执行终态、独立目标pass/fail/unknown、共同目标参与、任务使用次数/任务结果、测量和检查条件分组。重试是不同调用；同一execution的缓存alias不重复计数；任务成功不等于每个工具成功。

调用和目标分开计数。同一调用有多个目标时只算一次调用，各目标独立保留；共同目标不能复制成各参与工具的独立失败。未执行的候选是not_observed，不是失败或零失败高质量工具。

脚本只记录冻结目标的判定、测量、异常及缺证据状态，不解释工具为什么成功或失败。A5结合新真实记录、代码和统计生成简短使用经验，区分observed、hypothesis和unresolved并引用证据。全波统计不因此开放全波原件。

### 3.5 精确关联不能依赖正式目录

所有部署绑定保存`tool_artifact_ref/tool_version_id/evaluation_epoch_id/final_evaluation_ref`。它们可以指向已收录工具、下架版本或尚未入池的C_t候选。A5的增删改合拆不改写这些历史绑定；三波内选中的trace可沿准确引用读取更早评价，但只开放抽中的result。

## 4. 完整执行顺序

| 顺序 | 执行者 | 工作与交付 |
|---|---|---|
| 1 S0初始化 | 脚本 | 验收Fix、12开发seed、初始T和执行身份；建立/恢复W₀ |
| 2 轮数与方向包准备 | 脚本 | 从上一wave全量统计冻结五Q的1/3/5轮上限；固定T_t及五份H_d索引 |
| 3 A1定义目标 | 每Q独立Agent | 功能、I/O、prepare_inputs、消费者契约、local_goals和primary_goal_ids；或defer |
| 4 目标验收/预览 | 脚本 | 验收输入准备，独立构造12seed×每seed≤4的合法预览 |
| 5 A2制定critic | 每方向Agent | critic.json/py、校准和可选有依据的READY、可移植效果模板 |
| 6 校准冻结 | 脚本 | 解析准确参考、校准、冻结供应预览的合法子集和epoch |
| 7 A3生成候选 | 每内轮Agent | 交同一目标下≤5份实现；在继续的内轮也可先据前轮反馈请求回 A2 修订 critic |
| 8 S1离线评分 | 脚本 | 评价所有正式 case，记录工具/critic 异常、分数和测量；按当前 epoch 排名，READY 直接交付，否则按额度继续或结束 |
| 9 S2封存C_t | 脚本 | 五方向各≤3，验收准确代码/契约/final_view，组成≤15候选，不更新T_t |
| 10 H_g_pre准备 | 脚本 | 已提交历史36/72包，另供P、完整成绩、T_t和C_t |
| 11 A4完整程序 | Agent | 自由编写≤8份程序，参考 T_t 与 C_t，提交实际选用工具的部署、消费与检查点绑定 |
| 12 构建验收 | 脚本 | 实际模块/依赖/无动作路径smoke通过，封存部署manifest |
| 13 S3真实执行 | 脚本 | 候选≤8×12；P另12可复用；完整保存trace和检查点事实 |
| 14 S4分类与提交 | 脚本 | 逐调用effects/两栏/Q，真实矩阵选P，提交wave并更新rebuffer及执行统计 |
| 15 H_g_post准备 | 脚本 | 包含新wave的最新36/72包；另供全量执行统计摘要 |
| 16 A5维护提案 | Agent | 结合新记录维护技能库，交增删改合拆、工具卡和简短适用经验；不能确认的原因标unresolved |
| 17 S5事务发布 | 脚本 | 核验真实证据、源码/说明、依赖和操作冲突，原子发布T_{t+1} |
| 18 继续或冻结 | 脚本 | A5/S5结束后再判断下一外轮、开发全成功或五外轮结束 |

### 4.1 初始事实

Fix执行身份匹配时可复用，不因搜索协议名或池目录变化强制重跑。W₀可一次导入匹配Fix×12结果；缓存alias不刷新年龄。Fix无局部监测时两栏可为空、null视图为真。初始P已全部开发成功且没有新增真实wave时可直接冻结，不虚构A5所需新证据。

### 4.2 A1/A2：定义可验证功能

每Q的A1定义一个任务相关但可复用的功能，可引用旧工具改造、拆分、合并或从零实现。它不写完整任务程序。输入、输出、消费者约束、主要目标及Q在生成实现前确定，`primary_goal_ids`必须是local_goals中非空的冻结子集，A5不能事后挑一个容易的辅助目标当主要效果。

每Q的A1同时查看已有维护请求：先处理该Q最早仍适用的请求，交付采纳、修正或基于当前任务不适用的理由；不强制执行无关改法。被采纳请求仍占本Q唯一目标和已分配b_Q轮额度。split产生多目标时按请求顺序跨外轮处理，未处理项保留；不增加隐含优化循环。

A2 在候选生成前交付 `critic.json/py`。离线 `evaluate` 对公开输出和同源参考计算分数。每个生成工具的每个目标另附真实效果模板和可执行 `check_effect`（能力缺失则显式标 unavailable），说明目标实体、实际主体、取证事件、仿真真值、判据和缺证据时的处理。宿主在指定时点采证，隔离 worker 作脚本判定。例如定位工具返回时比较同帧中心，抓取工具若承诺抬升后仍持物，则在真实消费者完成抬升时检查指定物体。两者串联仍各按自己的目标判定；共同目标须由模板预先声明各主体角色，A4 只实例化实际调用。

### 4.3 A3/S1：离线只决定候选

A3每轮最多五个实质不同的完整实现，交付简短method_steps/参数含义并与源码一致。S1跑全部固定case，先seed内平均再不同seed等权，half-up量化；合法低分仍参与，候选自身硬错误不入排名，参考/worker故障不能冒充工具低分。

S1 先检查 READY，成立即交付；最后一轮结束也直接交当前 epoch 的历史 Top3。只有继续到下一编号内轮的 A3 可以依据前轮输入、输出、异常与实际测量请求回 A2。脚本校验契约、运行和评分格式，不因低分、高分或主观判断触发回退。A2 的修改边界、旧候选重评与计数见 §9.9。

### 4.4 S2/A4：临时使用候选

A4 可以从公开观测出发，自行编写感知、规划、动作、分支、重试与辅助函数，也可直接选用 T_t 和 C_t。Prompt 要求先读新候选，在适配实际任务步骤时尽量尝试并消费输出。允许只用旧工具或自写程序。A4 编写的函数是该程序的骨架代码，随 P 和程序依赖封存，即使程序胜出也不在 A4 或 S5 自动登记为工具。

构建验收按提交程序实际选用的工具检查可达调用点、输入、消费者和无动作 smoke。按整个 C_t 报告已选、未选和实际调用情况，不设选用数量或覆盖率门槛。未选、分支未到达均不计工具失败。没有合法可执行程序时保留 P 和 C_t，不提交新 wave。

### 4.5 S3/S4：真实任务与局部作用分开判断

S3 只在固定开发 seed 上执行封存程序。官方失败、算法异常和执行超时保留真实结局。基础设施中断则落盘并暂停；完整矩阵未决时不发布赢家或 wave。若仅改变效果监测，先用同源旧事实重新分类；新检查点缺必要真值时允许用新采证配置重跑对应程序/seed，分别保存两次身份与采用收据。每个矩阵单元只采用一个结果，不能择优或为覆盖、低分重赌。

宿主先记scope/调用，再记真实uses和检查点。S4运行冻结checker，输出调用级pass/fail/unknown；没有充分证据就unknown，不按最后代码行归因。整任务按成功数优先、同口径平均官方进度其次、并列P优先选优，局部分数不替代它。

wave先封存准确矩阵、分类和T_t/C_t部署引用；rebuffer索引及执行统计按实际execution幂等更新。此时本外轮仍未完成，下一步必须用新wave准备A5，而不是直接检查早停。

### 4.6 A5/S5：基于实测维护

A5 依据 H_g_post、C_t、正式池、执行统计和 P 依赖，决定保留哪些准确版本。已完成离线和构建验收的生成工具可以入池，包括未调用、仅 unknown、部分主要目标有结果或已观察到失败的版本。正式池成员由 A5 选择、S5 发布。逐目标报告观察状态、次数和局限；卡片可显示“成功率 0，已判定 0 次，待验证”。Agent 可在后续外轮自行选用，系统不安排强制复测。

初始 API 始终锁定。A5 可新增、替换、并存或下架生成工具版本。仅有新行为构想或草稿的修改、合并和拆分进入维护请求，后续通过方向管线产生可发布版本。

S5检查操作和实例答案风险，原子发布正式目录。下架只移除未来推荐入口，不删除源码、历史评价或P/已提交程序依赖。元数据可以更新，源码不可原地覆盖，新版本不继承父版本执行统计。

## 5. 工具维护的边界

工具卡写可复用机制，执行统计写事实，解释明确证据等级。A5不得手写成功计数、把unknown转失败、把代理IoU/IK通过写成已经真实抓取，也不得把某次香蕉位置复制为工具默认坐标。

代码/说明检查结合依赖白名单、可验证静态数据流、来源对照和契约fixture；发现task/seed查表、实例固定世界目标或私有真值依赖即拒绝。普通相对距离、姿态模板、硬件标定不因是常量而被拒绝。适用时用一致变换的公开fixture检查目标平移/旋转后的输出关系；这种契约自检不替代真实任务、不改正式case/分数，也不宣称可机械证明任意源码无泄露。

小类可自由提出但须简短、唯一、可检索，不包含任务ID或场景答案。A5合并/拆分目录说明不等于合并/拆分可执行功能：真正产生新入口、路由、依赖或I/O的实现必须作为新版本验证。

## 6. 外轮完成、恢复与冻结

真实wave与工具池维护是两个相连的提交：wave引用T_t/C_t，维护收据反向引用本wave，outer_receipt最后联结wave和T_{t+1}。恢复遇到“wave已提交、A5未完成”时只接回A5/S5，不重跑S3、不跳到下一轮。执行统计、抽样名单、维护事务和预算均幂等。

每次新增真实 wave 都先完成 A5/S5，再判断早停或外轮耗尽。只有缓存矩阵时不制造新 wave。A4 交付被拒且没有新程序可执行时，用当轮预算记录原因并继续下一外轮。A5 交付验收失败时封存 MAINTENANCE_FAILED，保留 T_t、合法 P 和全部真实执行，沿既有早停条件和剩余额度继续。系统中断或取消保存检查点。

开发结束冻结初始 Fix、最终 P、各自准确依赖和正式池快照。沿用共享 Benchmark：两版在 manifest 的 validation seed 上比较，平均官方进度优先，其次整任务成功率，完全平分选最终 P；只对赢家运行 held-out。评测使用公开执行环境，结果不回流开发统计和工具选择。

# 第二部分　实现规格

## 7. 文件与交接

### 7.1 文件布局

```text
ours_tool_pool/
  config.json
  artifacts/tools/<tool_version_id>/     # 所有不可变实现，含未入池和下架版本
  pool/snapshots/<snapshot_id>.json       # 已收录工具/卡片/小类/执行统计/请求引用
  pool/cards/<card_revision_id>.json
  pool/maintenance/<maintenance_id>.json
  pool/pending/<request_id>.json
  execution_stats/contributions/<execution_id>.json
  execution_stats/snapshots/<execution_stats_snapshot_id>.json
  outer/<outer_id>/
    pool_start_ref.json
    direction_budget.json  direction_views.json
    directions/<Q>/target.json  schemas/  prepare_inputs.py  fixtures/
    directions/<Q>/epochs/<epoch_id>/critic.json  critic.py  epoch.json
    directions/<Q>/H_d_versions/  inner/  critic_revision_requests/
    candidates/C_t.json
    program_generation/H_g_pre.json
    program_generation/submission/programs.json
    program_generation/submission/deployment_manifest.json
    program_generation/submission/integration_plan.json  coverage_map.json
    program_generation/submission/<program_name>/policy.py  fixtures/
    deployment_manifest.json  coverage_receipt.json
    execution_matrix.json  wave_receipt.json  execution_stats_receipt.json
    maintenance/H_g_post.json  submission/pool_update.json  card_patches/
    maintenance/maintenance_receipt.json
    outer_receipt.json
  rebuffer/objects/  rebuffer/waves/<wave_id>/manifest.json
  runtime/budgets/  runtime/jobs/
```

版本ID绑定源码、入口、schema、输入准备、目标/消费者契约和公开依赖。case_id绑定来源execution/capture、seed、公开输入和prepare_inputs/契约身份，不能只按数值内容去重。program_id绑定完整程序和准确依赖，不因池中无关条目或说明改变就使P缓存失配。

### 7.2 候选目录与解析

```json
{
  "candidate_bundle_id": "C_01",
  "outer_id": "outer_01",
  "pool_start_ref": "pool/snapshots/T_01.json",
  "candidates": [{
    "tool_version_id": "tv_station_v1",
    "tool_key": "station_goal",
    "Q": ["navigation"],
    "tool_artifact_ref": "artifacts/tools/tv_station_v1",
    "target_contract_ref": "artifacts/tools/tv_station_v1/target.json",
    "evaluation_epoch_id": "epoch_station_01",
    "final_evaluation_ref": "evaluations/epoch_station_01/tv_station_v1/final.json",
    "card_draft_ref": "artifacts/tools/tv_station_v1/tool_card.json"
  }]
}
```

S2 核对每方向≤3、总≤15、与正式池准确版本互斥，以及完整 case 视图、源码、契约、依赖和导入 fixture。重复版本只记来源，真正修改的子版本独立封存。原件和评价永久可追溯。

### 7.3 目标与输入准备

A1交target.json、schema、真实prepare_inputs代码和fixture。必需字段为action、target_id、direction_id、primary_Q、Q、tool_key、objective、source_tool_version_ids、input_schema、output_schema、prepare_inputs、public_dependencies、consumer_contract、local_goals、primary_goal_ids、fixtures和证据ID。主要目标在此冻结，不由A5补选。

prepare_inputs(public_context)一次只返回一份合法dict；必需公开字段缺失时抛公共InputUnavailable(reason)，其他代码/schema错误记录为 A1 交付失败。它不获取新观测、动作或私有事实。脚本枚举context、去重后按12seed每seed≤4选完整预览。worker入口为run(inputs)，输入不是工作包。

每个局部目标的 objective 可以自由描述。goal_kind 接受 output_quality（返回值可用时检查）和 execution_effect（消费者执行后的作用）。target_binding 指向一个已有的公开上下文字段。context_operations 可选，指定准备函数接受哪些公开操作。get_object_pose 的几何坐标系为 world，input_frame 是相机帧号。

A1可提供subcategory_hint；A3继承类别并交tool_card.json草稿，含实际method_steps、参数来源和限制，使用§7工具卡长度约束。A5根据代码和实测事实修订正式卡片，不复述每条trace。

### 7.4 A4交付

| 文件 | 结构 |
|---|---|
| programs.json | action=submit；≤8个program_name/policy_file/entry/fixtures；指向下列三个草稿文件 |
| deployment_manifest.json | 每个程序声明 tool_bindings，含本地 binding_id 和目录 selection_name（填入 tool_version_id）。宿主从本轮封存目录补全 T_t、C_t、原件、epoch 和最终评价引用 |
| integration_plan.json | 每程序 sites 声明 call_site、binding_id、subject_role、consumer、scope_key。宿主按所选版本绑定冻结的输入准备、消费者契约和目标模板 |
| coverage_map.json | selected_candidate_tool_version_ids 与 coverage 按实际程序绑定生成并核对，可为空。宿主从 C_t 与选用清单之差报告未选版本 |

program_name是提交内名称；宿主验收后计算program_id。真实部署manifest联结binding_id和call_site，固定工具原件、T_t/C_t引用、消费者、目标和检查点。原生L1没有评价时epoch/final_view为null。S3不从Agent可写草稿执行。

消费者ABI为consume_output(public, tool_output, public_context)。A4实现实际函数并满足冻结消费者契约。目标绑定由宿主解析，程序不能更改参考、Q、容差或主要目标。

```python
def run_task(public, runtime):
    context = acquire_public_context(public)
    with runtime.effect_scope(
            scope_key='approach_station', public_context=context) as scope:
        inputs = runtime.prepare_inputs("station", context)
        proposal, invocation = runtime.call_tool(
            tool_version_id='station', inputs=inputs,
            call_site='approach.station', scope=scope)
        runtime.consume(
            consumer_binding='candidate_01.consume_station', output=proposal,
            public_context=context, uses=[invocation], scope=scope)
```

A4 交付获取上下文和消费输出的实际代码，通过公开 runtime 使用封存的输入准备函数。单工具消费传原输出，多工具共同消费按 uses 的顺序传各次调用的输出列表。每次重试新建scope和invocation。监测引用留宿主，公开部署包不挂载critic、工作包或私有reader。

### 7.5 技能档案：实现、说明、执行事实与使用经验

| 部分 | 生成者 | 字段与边界 |
|---|---|---|
| 可执行版本 | A3/已有合法实现，脚本验收 | `tool_version_id`、源码、入口、输入准备、I/O schema、消费者契约、局部目标、公开依赖、评价epoch与最终视图 |
| 检索说明 | A5维护，脚本校验 | 名称、可选子类、功能、实现方法、适用条件、限制、可复用参数及预期作用；Q由冻结契约只读投影 |
| 使用与效果事实 | 运行宿主和统计脚本 | 哪些任务实际调用、准确版本/调用/目标、pass/fail/unknown、测量、错误与证据引用；不由A5手写计数 |
| 简短结论 | A5提出，引用事实 | 已观察到的适用情况、主要失败模式、实际与预期是否吻合及未验证范围；不把共现当因果 |

检索说明不嵌入完整trace、点云、相机图像或逐任务轨迹。工具代码与完整记录各有准确引用，Agent按阶段允许范围打开；目录说明不替代它们。

工具版本更换不继承旧版本成功次数。工具家族可以显示按版本分组的历史，但不得把多版本执行统计压成新版本已经取得的成绩。未实际调用、仅导入或仅在静态接线中出现的候选，执行统计为未实测，不是0次失败。

### 7.6 工具卡的最小格式

```json
{
  "tool_version_id": "tv_banana_grasp_v2",
  "tool_key": "banana_grasp_proposer",
  "primary_Q": "manipulation",
  "Q": ["manipulation"],
  "subclass_id": "manipulation/single_arm_grasp",
  "name": "Banana grasp proposal",
  "purpose": "Generate object-relative grasp candidates for elongated curved objects.",
  "input_schema_ref": "contracts/banana_grasp/input.json",
  "output_schema_ref": "contracts/banana_grasp/output.json",
  "target_contract_ref": "contracts/banana_grasp/target.json",
  "primary_goal_ids": ["grasp_proposal_quality"],
  "consumer_contract_ref": "contracts/banana_grasp/consumer.json",
  "code_ref": "tools/tv_banana_grasp_v2/tool.py",
  "method_steps": [
    "Estimate the long axis from the supplied public object geometry.",
    "Place candidate contacts along the usable central segment.",
    "Combine a declared set of object-relative wrist orientations.",
    "Offset the pregrasp pose along the declared approach axis."
  ],
  "parameters": [
    {"name": "pregrasp_distance", "unit": "m", "frame": "object",
     "kind": "method_parameter", "source": "declared reusable approach policy"}
  ],
  "applicability": ["Public target geometry and an object-frame estimate are available."],
  "limitations": ["Not validated for objects outside the declared geometry assumptions."],
  "expected_effect": "Provide feasible grasp proposals to the public grasp consumer.",
  "usage_stats_ref": "execution_stats/snapshots/B_01/tv_banana_grasp_v2.json",
  "assessment": {
    "summary": "Observed outcomes support the stated use under the recorded conditions.",
    "evidence_refs": ["execution_stats/tv_banana_grasp_v2/condition_group_01"],
    "analyses": [{
      "type": "observed",
      "statement": "The supplied goal measurements establish only the recorded conditions.",
      "evidence_refs": ["execution_stats/tv_banana_grasp_v2/condition_group_01"]
    }]
  }
}
```

示例只说明格式，不表示该工具或执行统计已经存在。schema中规定实际形状、单位、坐标和空值约束；`purpose`不能替代这些规格。代码引用必须解析到通过验收的准确版本，不允许在说明中声称实现了源码没有的逻辑。

tool_version_id绑定准确实现，tool_key是功能家族的检索名；显示名和目录分组不是执行身份。target_contract_ref、primary_goal_ids和Q从准确版本的冻结契约投影，A5不能修改。卡片中的usage_stats_ref由宿主按本阶段固定执行统计快照填入，A5不能手写统计。

说明长度统一限制：name≤80字符，purpose与expected_effect各≤160字符，method_steps最多6项且每项≤120字符，applicability/limitations各最多4项且每项≤120字符，assessment.summary≤240字符、evidence_refs最多4项。assessment.analyses最多3项，type只能为observed/hypothesis/unresolved，每项statement≤240字符且至多两句话、evidence_refs≤4项。超长说明在交付验收时拒收，不能截断后丢失含义。完整代码、schema和脚本事实文件不受这些说明字段长度代替。

### 7.7 子类只用于目录检索

每个Q下维护一个可扩展的平面子类表，例如`manipulation/single_arm_grasp`、`manipulation/dual_arm_grasp`、`manipulation/open_door`。A5可创建子类、给工具分配子类或合并同义子类。A5 工作包列出已登记子类和别名。A3 草稿中的未登记子类是建议；A5 未显式采用时可照常收录工具并留空子类，建议保留在原始草稿。若 A5 显式指定子类，则须注册且属于该工具冻结的主 Q。没有合适子类时允许null，不强制为了填字段创建分类。

子类ID由Q和规范化slug组成；已有同义分类优先复用，显示名可以为中文。子类只表达功能检索，不包含task_id、seed、场景坐标或成功率。它不参与rebuffer的Q筛选，不改变冻结critic、历史effect.Q或case身份。

工具契约Q与目录主类必须一致。需要改变工具的目标职责、输入输出或消费者语义时形成新契约/版本；A5不能仅改目录Q就把旧执行事实变成另一类成功。子类和说明的纯目录修订可直接生效。

### 7.8 可复用参数与禁止的实例记忆

工具可以专门处理香蕉、门把手或某类机器人配置。可复用不要求对象无类别，也不要求所有参数都由模型临时计算。以下内容可以进入方法或代码：

| 可接受内容 | 必须明确的含义 |
|---|---|
| 固定或有限候选抓取姿态 | 相对于对象、接触面或末端坐标系，说明轴/四元数顺序 |
| 预抓取距离、抬升量、夹爪开度 | 通用方法/硬件/对象类别参数，具有单位、范围和适用条件 |
| 机械臂接近方向 | 公开坐标约定或由当前公开几何计算，不是某seed目标位置 |
| 机器人标定、关节限位、重力方向 | 已登记公开模型/标定常量及版本，不能伪装成目标物体真值 |
| 语义类别和形状假设 | 说明何类几何适用，不保存某次实验物体的位置索引 |

下列内容不得进入可部署代码或检索说明：任务中目标的固定世界坐标、按task_id/seed选择的答案表、从L2/L3抄入的实例位姿/轴/轨迹、特定私有capture的成功动作序列，以及用record ID触发返回真值的规则。将这些数值换名为“default”“cache”或写在说明字段中同样不合法。

A5可在证据引用中使用任务/调用ID，但不复制这些记录的实例数值到工具说明。使用史可以列任务名称、次数和事实结论；输入、输出与检查点的完整数值继续保存在受控记录原件。判断“方法参数还是实例答案”依据来源和用途，不依据是否出现小数或world字样。

### 7.9 A5读取什么

脚本在S4提交完成后更新rebuffer索引和工具执行统计，再封存新的全局包：

```python
post_snapshot = pin_history_including_committed_wave(new_wave)
H_g_post = make_history_packet(
    post_snapshot, requested_Q=None,
    rng=seeded_rng(config.sampling_seed, outer.id, "A5_H_g"))
```

H_g_post仍是一份总≤36 trace＋≤72 result的全局包，采用任务成败18/18、类别内code均衡、最新波优先补缺、准确调用关联和结果四类各18的同一规则。它不是A4用过的H_g_pre，也不是把所有新trace直接塞进Prompt。

A5另外读取工具池精简目录、C_t全部候选卡、当前P的部署依赖，以及统计脚本生成的全量执行统计摘要。摘要按本波所有可信真实调用计算，不能从36条抽样估计成功率；它不开放未选trace的完整附件。A5需要查看详细原因时使用H_g_post已选记录及统计摘要中的测量/证据索引，不借引用扩大原件读取范围。

脚本输出计数、原始测量和固定检查条件，不生成成功/失败原因。A5负责推理可能的机理、适用情形和限制，须引用新记录并说明证据不足之处；不得改计数、把unknown转fail或把局部未达成直接说成整任务失败根因。

### 7.10 六类维护操作

每个operation引用准确工具版本、证据与前置快照。A5不直接写正式工具池或删除源码。

| 操作 | 当次可生效内容 | 不能直接生效的内容 |
|---|---|---|
| `add` | 从 C_t 或阶段已授权的既存封存版本中收录离线与构建验收完整的生成工具；写明用途、当前证据及局限 | 只有构想、未封存实现、确认违规或依赖不合法的版本不能发布 |
| `retire` | 从下一正式目录移除工具/版本，记录原因和替代项 | 不删除历史代码、评价、部署manifest或P所需依赖 |
| `update_metadata` | 修正说明、方法摘要、适用范围、子类与证据结论 | 不改变源码、I/O、prepare_inputs、消费者目标或真实统计 |
| `modify` | mode=activate_version，以完整验收的准确子版本替换旧生成工具，执行统计分开 | 仅有改法或草稿时提交维护请求 |
| `merge` | 提出将多个工具功能合成一个新工具的请求；同义子类可通过taxonomy_ops单独合并 | 新组合须有独立实现、构建与离线验收；仅有草稿时记为请求 |
| `split` | 提出将一个工具拆成多个独立功能的请求，逐项说明目标与接口 | 每个新入口均须有自己的完整实现、接口、构建与离线验收收据 |

`modify/merge/split` 引用完整封存的生成工具替代版本时，逐项按 add 的实现、权限和离线验收条件检查。只有草稿则写入 `pending_requests`，交后续对应 Q 的 A1，在该方向既有目标与轮数额度内处理。锁定初始 API 可以作为新工具的依赖，不能作为被替换、拆除或改写的父条目。

请求状态为pending/adopted/deferred_for_task/rejected/completed，状态变更随收据记录；同Q的多个拆分目标按请求内顺序逐轮处理。尚未被采纳的请求本身不是可执行工具，不出现在A4推荐目录。最后外轮留下的请求可归档，但冻结评测只能使用已经验证的准确程序与依赖。

正式池的目录成员身份、软件验收和真实效果分别记录。无调用、全 unknown、部分目标无已知结局和已知失败均可由 A5 收录。未收录的 C_t 版本留在原件库，不自动在下一轮展示或占方向名额。待验证但已收录的版本按正式池普通条目供 Agent 主动选择。

S5 的发布收据核对工具与评价的准确引用，并按 `primary_goal_id` 投影已知和 unknown 次数。观察方式记录为 `none / independent / jointly_observed / mixed`；共同目标保留参与组合，不增加单工具的独立成败。主要目标用于解释效果，不设覆盖率或通过率门槛。A5 只能依据已供应的事实描述观察范围。

### 7.11 A5交付格式

根文件为 `pool_update.json`。Agent 选择目录名、操作、证据和卡片补丁。宿主从本阶段固定的输入取得池快照、候选集、真实波、历史和统计身份，并在发布收据中记录。未提出后续请求时可省略 pending_requests。完整引用由脚本解析；每项理由只写结论，不重复trace流水账。

```json
{
  "action": "propose",
  "reason": "Apply the supported catalog changes after this real execution wave.",
  "taxonomy_ops": [{
    "op_id": "tax_01",
    "op": "create_subclass",
    "primary_Q": "manipulation",
    "subclass_id": "manipulation/single_arm_grasp",
    "name": "单臂抓取"
  }],
  "operations": [{
    "op_id": "op_add_01",
    "op": "add",
    "tool_version_id": "candidate_01",
    "card_patch_ref": "cards/banana_grasp_v2.json",
    "evidence_refs": ["execution_stats"],
    "reason": "Retain the object-relative proposal method within its observed geometry conditions."
  }, {
    "op_id": "op_retire_01",
    "op": "retire",
    "tool_version_id": "pool_tool_01",
    "replacement_version_ids": ["candidate_01"],
    "evidence_refs": ["execution_stats"],
    "reason": "The same registered function is covered by a better-supported retained version."
  }],
  "pending_requests": [{
    "request_id": "request_split_01",
    "op": "split",
    "primary_Q": "manipulation",
    "parent_tool_version_ids": ["tv_multi_grasp_v1"],
    "targets": [
      {"name": "estimate_contact_region", "purpose": "Estimate a usable contact region from public object geometry.",
       "input_spec": "Public target point cloud and object frame.",
       "output_spec": "Object-frame contact region with a validity flag."},
      {"name": "propose_wrist_orientation", "purpose": "Generate object-relative wrist candidates from the supplied contact frame.",
       "input_spec": "Public contact frame and declared gripper geometry.",
       "output_spec": "Object-relative quaternion candidates with explicit ordering."}
    ],
    "evidence_refs": ["execution_stats"],
    "reason": "Separate reusable geometry estimation from orientation proposal for independent validation."
  }]
}
```

operations与pending_requests可为空，合法无操作交付仍需引用本波证据并写`reason`。不要求为了每轮显示更新而制造删除或新子类。每个operation.reason≤240字符；每个tool_version_id在当次事务只能有一个最终目录状态。存在依赖的“添加替代项→退役旧项”放在同一原子事务，不让中间状态对下一Agent可见。

维护schema采用固定判别字段，不让脚本根据理由猜操作：

| 数组/操作 | 必需字段与数量约束 |
|---|---|
| operations.add | op_id、op、tool_version_id、card_patch_ref、evidence_refs、reason；每项只提升一个准确版本 |
| operations.retire | op_id、op、tool_version_id、evidence_refs、reason；replacement_version_ids可为空 |
| operations.update_metadata | op_id、op、tool_version_id、card_patch_ref、evidence_refs、reason；patch只允许检索说明字段 |
| operations.modify | op_id、op、mode=`activate_version`、parent_tool_version_ids恰一项、replacement_tool_version_ids恰一项、card_patch_refs、evidence_refs、reason |
| operations.merge | 同上；parent_tool_version_ids至少两项，replacement_tool_version_ids恰一项 |
| operations.split | 同上；parent_tool_version_ids恰一项，replacement_tool_version_ids至少两项 |
| pending_requests.modify | request_id、op、primary_Q、parent_tool_version_ids恰一项、targets恰一项、evidence_refs、reason |
| pending_requests.merge | 同上；parent_tool_version_ids至少两项、targets恰一项 |
| pending_requests.split | 同上；parent_tool_version_ids恰一项、targets至少两项 |
| taxonomy_ops.create_subclass | op_id、op、primary_Q、subclass_id、name；ID尚不存在或已存在相同定义 |
| taxonomy_ops.merge_subclass | op_id、op、primary_Q、source_subclass_ids、target_subclass_id；同Q内合并且目标已存在或在同事务创建；脚本原子重指向受影响目录卡，保留旧子类别名 |

即时modify/merge/split把替代版本激活并将全部父版本从正式目录下架，作为一个原子操作；父版本原件与固定依赖保留。父项必须是 base_pool 中已发布的非锁定生成版本，替代项必须是不同的准确版本，每项独立通过add门槛。card_patch_refs按替代版本ID映射到卡片补丁；记录父→子谱系，不继承父执行统计。同一事务不得再对这些版本提交冲突操作；不下架父项时使用普通add，不宣称完成替换。

工具分配子类通过update_metadata的subclass_id完成。patch允许name、purpose、method_steps、参数说明、applicability、limitations、subclass_id和assessment；源码、Q、接口与真实统计不在patch白名单。pending.targets至少声明name、purpose、input_spec、output_spec与相对父工具的功能边界；这些说明字段各≤240字符；若A5附完整代码草稿，另存draft_ref，但仍为pending。

### 7.12 脚本验收与发布

脚本按顺序完成：

1. 核对base_pool、C_t、最新wave、H_g_post和执行统计收据身份，防止A5用旧包做新维护。
2. 校验操作、冲突和锁定清单。比较事务前后每个 `locked=true` 条目的成员身份、卡片定义、源码、原生签名和版本绑定；含分类间接变更在内，Agent 操作不能改写这些条目。宿主可追加独立的观察统计。
3. 检查新增/替代的生成版本及依赖、契约、离线评价、构建收据和合法性；把该准确版本已有的真实观察如实附上。调用次数与主要目标已知数量都可为零。
4. 检查说明/代码中的实例答案与权限问题。字面量检查、来源对照和公开依赖检查只负责找可验证违规，不声称可机械证明所有源码泛化；有明确问题则拒绝该操作，不能静默删数值后接受。
5. 先按独立封存的硬违规收据，从已完成矩阵排除受影响程序并确定合法P；再计算下一正式池索引与目录元数据，确认P和已提交程序的准确依赖可解析。
6. 封存metadata、taxonomy、pending请求及合法P引用，一次原子发布T_{t+1}和maintenance_receipt；retire不动版本原件。

维护事务全有或全无，同一 scope 互斥发布并核对 base_pool_ref。基底冲突时记录系统中断，不覆盖已发布更新。普通交付不合格时记录 MAINTENANCE_FAILED，保留合法 P、T_t、C_t 和本波事实，后续外轮沿用原池；取消、存储故障或其他系统中断保存检查点。

脚本确认的源码、权限或契约硬违规独立封存。按违规版本的传递依赖确定受影响程序，整条执行从选优、后续历史/预览抽样、预算、累计统计和入池举证中排除；同一合法工具在其他合规执行中的事实继续可用。保留原 wave、trace、旧快照和排除原因。发布新合法性视图并按它重建后续统计；历史快照即使因维护失败被继承，解析器也始终拦截已禁版本和依赖者。A5 的怀疑或单纯文案问题不构成程序违规。无合法 P 则 SYSTEM_BLOCKED。

```python
def run_A5_and_publish(outer, old_pool, candidates, committed_wave, P,
                       stats, history, config):
    post_snapshot = outer.pin_post_history_once(history, committed_wave)
    Hg_post = make_history_packet(
        post_snapshot, requested_Q=None,
        rng=seeded_rng(config.sampling_seed, outer.id, "A5_H_g"))
    packet = make_A5_packet(old_pool, candidates, P, Hg_post, stats)
    # 验收回调含全部操作/证据/卡片/泄露检查，不关闭预算再开新推理。
    proposal = run_and_accept(
        "A5", packet,
        lambda delivery: validate_pool_transaction(
            delivery, old_pool, candidates, committed_wave, stats, P,
            hard_rejection_store=outer.confirmed_hard_rejections))
    # 即使提案验收失败，也不能冻结已经被确认违规的P。
    safe_P = apply_confirmed_hard_rejections_and_reselect(
        P, committed_wave, outer.confirmed_hard_rejections)
    stats = rebuild_eligible_stats_if_legality_changed(stats, outer.confirmed_hard_rejections)
    if proposal.deferred_or_failed or not evidence_still_supports(proposal, stats):
        return maintenance_failed_without_publication(
            proposal, admissible_program=safe_P)
    require_pinned_dependencies_resolvable(safe_P, old_pool, candidates)
    return S5_commit_pool_transaction_once(
        outer.id, old_pool, proposal.validated_transaction,
        evidence_wave=committed_wave.id,
        execution_stats_snapshot_ref=stats.ref, admissible_program_ref=safe_P.ref,
        hard_rejection_refs=outer.confirmed_hard_rejections.refs)
```

validate_pool_transaction核对整份事务并计算新目录，不执行未验证新工具。validated_transaction完整包含taxonomy_ops、operations、卡片补丁、谱系和pending_requests，不能只应用其中的add/retire。S5 对最终合法性视图重新核对操作和证据。若提案依赖已排除的统计或事实，则整份维护失败。S5_commit_pool_transaction_once先写不可变对象再发布T_{t+1}/收据；相同outer/wave/base只应用一次。返回的pool_after与admissible_program均按收据固定引用加载，不事后修改收据。P重选仅针对脚本已确认的权限/实例答案等硬违规，不因A5不收录、下架或成功率低而改变程序有效性。合法P可以继续固定引用未入active的候选原件。ControlStop原样checkpoint。

## 8. 真实记录、离线记录与工作包实现

本章定义记录从执行、封存、分类到供应 Agent 的唯一链路。执行器保存事实，冻结的 checker 计算局部效果，抽样器只决定阅读范围。A1/A2/A3 使用本方向 `H_d`，A4使用H_g_pre，A5使用包含最新wave的H_g_post；这些阶段不直接遍历记录根目录。

### 8.1 对象、身份与保存顺序

| 对象 | 固定含义 | 唯一身份与必要内容 |
|---|---|---|
| `trace` | 一个完整程序在一个 seed 上的一次真实执行 | `execution_id`；程序/工具版本、官方结果与进度、完整公开代码、观测、调用、消费、检查点、异常、局部 effects |
| `case` | 一份固定公开回放输入 | `case_id`；seed、输入内容、context/capture 来源、prepare_inputs 身份、参考语义锚点；不含候选输出或分数 |
| `tool_output` | 某工具对某 case 的实际返回 | result 中的输出及 codec/schema 身份，不单独当成一个 case |
| `result` | 某工具版本处理某 case 后的一次逻辑评价 | `(epoch_id, tool_version_id, case_id)`；输出、critic 身份、测量、分数、比较标签、错误及实际测量内轮；direction_Q从冻结target.Q复制 |
| `final_evaluation` | 已保留工具的完整最终评价视图 | 工具版本、epoch 和全部正式 case 的准确 result 引用；可以引用较早内轮的实际评价 |
| `wave` | 一次已提交真实开发矩阵及其不可变清单 | `wave_id`；候选程序、P 对照、采用的 execution、部署绑定、工具发布和评价引用 |
| `H_g / H_d` | 该阶段唯一可见工作包 | 包 ID/版本、可读对象 allowlist、来源计数、缺口、采样条件与随机种子 |

执行结束先保存全部原件，再追加索引和发布收据。未抽中、被淘汰、程序失败以及早于最近三波的记录都不删除。相同源码、输入或图像可以共享不可变对象；每次实际来源和调用身份仍须可达。

一个 case 被五份候选处理，产生一份 case 和最多五条 result。每方向最多 48 case；一内轮最多 5 份候选、240 条首次评价 result，换 epoch 重评另记。拒收的空文件或模块导入失败只产生候选错误摘要，不能伪造 48 次 case 执行。

缓存 alias 指向原始 execution/result，不产生新物理记录，也不刷新来源年龄。W₀ 可以一次性导入执行身份匹配的 Fix 结果，明确登记导入身份；不能伪装为新执行。

候选封存、离线保存、真实wave和池维护是不同收据。S2只封存C_t；候选未入池或后续下架，其源码和评价原件仍永久可解析。wave引用T_t和C_t；S5维护收据反向引用wave，outer_receipt最后联结wave与pool_after。未提交真实矩阵不成为历史trace来源。

### 8.2 从工具检查模板绑定到真实程序

A2 为每个生成工具交付可移植的真实效果检查模板，固定 `goal_id`、`goal_kind`、`Q`、主体角色、消费者契约、目标、取证事件、参考绑定、判据和 availability。单主体使用 `subject_role`；共同目标须在模板中列出完整 `subject_roles`，并规定各角色对目标的作用及相互绑定。宿主按真实 scope 与 invocation 对应角色，A4 不能自行追加共同目标。真实部署固定产生最终评价的同一 epoch 中的 checker 身份。关节开启目标使用同一检查点的私有参考 opening_angle_from_closed（度）或 opening_distance_from_closed（米）。宿主在当前 seed 的 USD 中读取闭合侧限位，将活动件与固定件的实时姿态还原到关节坐标，测量沿开启方向的转角或位移。关闭目标使用 closed_angle_residual（度，距闭合姿态的完整旋转角）或 closed_distance_residual（米，关节锚点距闭合位置的三维距离）。组合抽屉开启还使用 joint_transverse_distance（米，锚点位移垂直于滑轨的分量长度）。三个量均从刚体姿态直接计算后分别舍入。旧档案缺少对应字段时返回 unknown。离线 critic 与真实 checker 按同一实体、单位和检查点读取封存值。rotation_since_reset 仅供衡量相对重置帧的运动。门板别名随任务事实索引封存，门把手是不同部件，缺少其独立绑定时返回 unknown。

A4 的 `integration_plan` 将选用工具的模板绑定到真实程序：

| 绑定内容 | 脚本必须核验 |
|---|---|
| `tool_version_id / subject_role / call_site` | 是池中准确版本，实际入口与角色契约匹配，不以工具同名代替身份 |
| `scope_key` | 计划中声明的作用范围名；宿主每次进入时创建新的 scope_id，重试和循环不能复用上次主体 |
| `consumer / consumer_contract_id` | 计划中的实际消费函数满足已冻结契约，采用的输出或确定性投影可由宿主记录；运行包装器将已解析函数注册为 consumer_binding |
| `target_binding` | 来自任务或声明的公开上下文，实体、时点、坐标、单位一致，不跟随输出挑容易的目标 |
| `checkpoint` | 是已登记且真实发出的事件；产物质量绑定输入/输出时刻，执行作用绑定消费者完成后的事实 |
| `evaluation_epoch_id / final_evaluation_ref` | 与准确工具版本匹配；旧池工具可引用原发布 epoch 的最终视图 |

接线验收只实例化冻结模板，不允许 A4 偷换目标、容差、Q、评分公式或真实效果判据。不可用 checker 保持 unavailable；不能因生成了新消费者就自行改成 available。

以下 `runtime.*` 是需要实现并验收的宿主包装接口，不是假定仓库已经存在的公开机器人 API：

```python
with runtime.effect_scope(scope_key="pick_attempt", public_context=context) as scope:
    output, invocation_ref = runtime.call_tool(
        tool_version_id="U_pick_v3", inputs=prepared_inputs,
        call_site="pick.propose", scope=scope)
    runtime.consume(
        consumer_binding="consume_pick", output=output,
        public_context=context, uses=[invocation_ref], scope=scope)
```

`scope_key` 来自 integration_plan，不是工具 binding_id 或一次运行的 scope_id。宿主在进入范围时从 public_context 按冻结 target_binding 解析目标。call_tool 的 tool_version_id、call_site 和 scope 必须与该范围已解析计划一致；consume 的 consumer_binding 是计划 consumer 字段解析并注册的准确函数，不能在运行时换成另一个同名函数。

引用已有 capture 时，宿主校验程序传入的原始操作、参数、观测及帧身份；允许附加当前消费者所需的公开派生字段。每次消费均分配独立检查点，包括没有引发新相机帧的连续调用。联合输出按同一 scope 中被同一消费者实际使用的主体集合，在最后一个主体返回时评价一次。

宿主在执行工具前分配调用身份，在消费前后记录实际参数与子调用，在声明检查点只读采集必要事实。任意 `critic.py` 在完整程序结束后的隔离 worker 中求值，分数或效果判定不反馈给正在运行的程序。

### 8.3 调用级事实、两栏与可靠的 unknown

每次实际工具入口至少记录：

```json
{
  "invocation_id": "u7", "call_no": 7, "tool_call_no": 2,
  "parent_invocation_id": null,
  "tool_key": "pick.proposal", "tool_name": "propose_grasp",
  "tool_version_id": "U_pick_v3", "call_site": "pick.propose",
  "input_ref": "objects/input_7", "output_ref": "objects/output_7",
  "execution_status": "returned", "error_ref": null
}
```

`call_no` 是本 trace 的全局入口序号，`tool_call_no` 是同一规范职责键的第几次调用。两者都只在入口登记一次，重建索引不重编号。嵌套调用保留实际父子关系。

`returned / raised / timed_out / interrupted` 只表示调用如何结束。正常返回、返回 True、动作 API 不抛异常都不自动等于目标达成；全程序超时也不把最后正在执行的工具自动判为能力失败。

每个 `effect` 评价一次实际范围内的一个目标，至少保存：

```json
{
  "effect_id": "e7", "scope_id": "pick_attempt_2",
  "goal_id": "hold_target", "goal_kind": "execution_effect",
  "Q": "manipulation", "status": "pass",
  "checker_id": "target_held.v1", "contract_hash": "contract_pick_v1",
  "subject_invocation_ids": ["u7"],
  "producer_invocation_ids": ["u7"],
  "consumer_event_ids": ["consume7"],
  "target_ref": "task/cup_1", "checkpoint_ref": "host/consume7/after_lift",
  "measurements": {"target_held": true},
  "reason": "The specified cup was held at this checkpoint.",
  "evidence_refs": ["host/consume7/held_witness"]
}
```

`subject_invocation_ids` 表示这项判据评价的实际主体；上游 producer 不自动成为失败主体。一个共同目标可以关联多个主体，但只保存一条 effect 和一份调用列表，不能复制成多个独立失败。

判定顺序固定：

1. 模板可用，目标和主体与冻结 integration_plan 唯一匹配。
2. 本项目标的检查点已到达，所需事实与参考齐全，实体/时点/坐标/单位一致。
3. `execution_effect` 另需核实实际消费；`output_quality` 按自身输出检查点评价。
4. 运行冻结 `check_effect` 并验证返回的 `status / measurements / reason`。

具备充分证据且未满足冻结条件时记 fail；目标达成记 pass。缺主体绑定、缺检查点、缺同期参考、缺消费证据、能力 unavailable 或 checker 异常记 unknown，并保存具体原因。unknown 不是一个推测出来的失败原因。

```python
def evaluate_effect(scope, spec, evidence):
    record = make_host_effect_record(scope, spec, evidence, status="unknown")
    if not spec.available or not evidence.valid_subject_bindings(spec):
        return record.with_reason("UNAVAILABLE_OR_UNBOUND_SUBJECT")
    if not evidence.checkpoint_reached(spec):
        return record.with_reason("CHECKPOINT_NOT_REACHED")
    if not evidence.valid_reference_semantics(spec):
        return record.with_reason("MISSING_OR_MISMATCHED_REFERENCE")
    if spec.goal_kind == "execution_effect" and not evidence.valid_consumer(spec):
        return record.with_reason("NO_VERIFIED_CONSUMER")
    verdict = isolated_validated_check_effect(spec, scope, evidence)
    return record.with_verdict(verdict)  # 异常/非法返回统一成为unknown。

def project_call_columns(trace):
    actual = {c.invocation_id: c for c in trace.tool_invocations}
    success, failure = [], []
    for effect in trace.effects:
        if effect.status not in ("pass", "fail"):
            continue
        ids = stable_unique(effect.subject_invocation_ids)
        require(ids and all(i in actual for i in ids), "BROKEN_EFFECT_SUBJECT")
        row = project_effect_and_exact_calls(effect, [actual[i] for i in ids])
        row.joint_goal = len(ids) > 1
        (success if effect.status == "pass" else failure).append(row)
    key = lambda row: (min(c.call_no for c in row.calls), row.goal_id, row.effect_id)
    return sorted(success, key=key), sorted(failure, key=key)
```

成功栏 `success_records` 和失败栏 `failure_records` 均带完整调用列表：准确 invocation_id、全局序号、工具序号、工具名称/版本、Q、目标、测量、原因及证据。`success_Q / failure_Q` 只从两栏去重生成查询索引，不代替明细。

同一抓取工具第③次失败、第⑦次成功，保留两条不同调用，分别进入失败栏与成功栏。一次调用有多个独立目标时可出现在两栏，但目标 ID 不同。unknown 保留在 effects 及原始调用中，可展开原因，不另造一个主要成功/失败栏。

未执行的分支不造调用、不记该工具失败。无局部监测的 Fix、未分型代码、任务失败但没有已确认能力失败等进入 `null_view`，它是查询入口，不是第六个 Q。不能由 null 推断“控制代码已被证明是根因”。

S3 在单 execution 封存后即可触发分类；S4 只幂等补缺并核验收据。分类键包含 execution、冻结 integration_plan 及 schema 版本；原件先完整，effects/两栏/Q 索引核验通过后一起发布。坏引用不能静默删掉：先用不可变事实重建，仍失败则暂停该分类收据，不重赌机器人任务。

### 8.4 阅读窗口与公共抽样函数

历史入口为最近三个已提交真实波次，按新到旧检查。每包总量目标是 36 trace 和 72 result，不是每波各给一份。上波有足够合格 trace 时，缺某个标签先用该波其他标签补；仅合格总量不足 36，才补前两波。补入旧波时继承本包已经选定的类别和 code 计数。

全局包先按任务 success/failure 各18，再在类别内均衡 program_id。方向包先筛实际目标 Q，按 fail/unknown/pass 各12，再在桶内均衡 program_id。不存在“九个 code 每个先固定四条”的前置规则。

独立 incumbent 的完整成绩另供 A4。有新候选程序时，历史抽样母体只含候选程序；初始化的合法对照波才使用baseline。采用结果按真实 execution 去重，缓存 alias 不产生新年龄。

```python
from collections import Counter, defaultdict
EFFECTS = ("improve", "regress", "tie", "error")

def equal_targets(total, order):
    base, extra = divmod(total, len(order))
    return {k: base + (i < extra) for i, k in enumerate(order)}

def deficit_quotas(capacity, take, targets, already, order):
    quota = {k: 0 for k in order}
    rank = {k: i for i, k in enumerate(order)}
    for _ in range(min(take, sum(capacity.get(k, 0) for k in order))):
        active = [k for k in order if quota[k] < capacity.get(k, 0)]
        k = min(active, key=lambda x: (
            already.get(x, 0) + quota[x] - targets[x], rank[x]))
        quota[k] += 1
    return quota

def balanced_pick(rows, count, group_key, row_key, rng, prior=None):
    groups = defaultdict(list)
    for row in rows:
        groups[group_key(row)].append(row)
    order = sorted(groups); rng.shuffle(order)
    rank = {k: i for i, k in enumerate(order)}
    used, chosen = Counter(prior or {}), []
    for _ in range(min(count, len(rows))):
        active = [k for k in order if groups[k]]
        k = min(active, key=lambda x: (used[x], rank[x]))
        options = sorted(groups[k], key=row_key)
        row = options[rng.randrange(len(options))]
        groups[k].remove(row); chosen.append(row); used[k] += 1
    return chosen
```

配额为软目标。`deficit_quotas` 每次优先补最大剩余缺口；本来源某类耗尽后将名额分给其他类。类别配额先于 code/工具版本均衡。所有输入先按稳定身份排序，随机流由包键与封存的 sampling_seed 派生，无放回抽样；读取或恢复同一包不能重新抽名单。

### 8.5 实际 Q 匹配、36 trace 与准确定位

方向入口只认 effects 中已经声明的 Q 和可验证的实际主体。只有 design_Q、工具名字相似、计划会调用、未执行分支或不明主体的旧 Q 集合都不够。

```python
def matching_effects(trace, requested_Q):
    actual = {c.invocation_id: c for c in trace.tool_invocations}
    matched, gaps = [], []
    for e in trace.effects:
        if e.Q not in requested_Q or e.status not in ("fail", "unknown", "pass"):
            continue
        ids = stable_unique(e.subject_invocation_ids or [])
        if not ids or any(i not in actual for i in ids):
            if e.status in ("pass", "fail"):
                raise BrokenClassification(e.effect_id)
            gaps.append((e.effect_id, "NO_PROVEN_ACTUAL_SUBJECT")); continue
        matched.append(e)
    return matched, gaps

def runtime_bucket(trace, requested_Q):
    matched, _ = matching_effects(trace, requested_Q)
    statuses = {e.status for e in matched}
    return next((s for s in ("fail", "unknown", "pass") if s in statuses), None)

def eligible_wave_traces(wave, seen):
    programs = set(wave.candidate_program_ids) or {wave.baseline_program_id}
    unique = {}
    for t in sorted(wave.adopted_completed_rows(), key=lambda x: x.trace_row_id):
        imported = wave.is_bootstrap and t.execution_id in wave.bootstrap_import_ids
        if t.program_id not in programs or (t.origin_wave_id != wave.id and not imported):
            continue
        if t.execution_id not in seen and wave.legality_view.permits_trace(t):
            unique.setdefault(t.execution_id, t)
    return list(unique.values())

def sample_history_traces(waves, rng, requested_Q=None, limit=36):
    order = ("success", "failure") if requested_Q is None else ("fail", "unknown", "pass")
    targets, totals = equal_targets(limit, order), Counter()
    code_counts = {k: Counter() for k in order}
    chosen, seen, source_counts = [], set(), []
    for wave in list(waves)[:3]:
        remaining = limit - len(chosen)
        if remaining == 0: break
        groups = {k: [] for k in order}
        for t in eligible_wave_traces(wave, seen):
            k = t.task_outcome if requested_Q is None else runtime_bucket(t, requested_Q)
            if k in groups: groups[k].append(t)
        quota = deficit_quotas({k: len(groups[k]) for k in order}, remaining,
                              targets, totals, order)
        added = Counter()
        for k in order:
            rows = balanced_pick(groups[k], quota[k], lambda t: t.program_id,
                                 lambda t: t.trace_row_id, rng, code_counts[k])
            for t in rows:
                chosen.append(make_selected_trace_entry(wave, t, requested_Q, k))
                seen.add(t.execution_id); totals[k] += 1
                code_counts[k][t.program_id] += 1; added[k] += 1
        source_counts.append((wave.id, dict(added)))
    return chosen, source_counts
```

`make_selected_trace_entry` 使用同一个 matching_effects 结果保存 `matched_effect_ids`、`matched_call_ids`、`source_wave_id` 和完整原件引用，不重新判定。归失败桶只占一个 trace 名额，不隐藏该 trace 内其他成功调用。

每份 SelectedTrace 还带 `task_outcome / progress`、`success_records_ref / failure_records_ref / unknown_effects_ref / public_trace_ref`。读取服务可按 `(execution_id, invocation_id)` 打开准确调用、源码、输入输出和对应效果。定位字段不是替代真实记录的“轻量账本”；Agent 可以打开被选中 trace 的完整公开原件。

上一波108条全失败时，全局仍从它选36条失败，不去旧波找成功。上一波只有20条全失败时先取20条，再从下一旧波尽量补16条成功；下一旧波可以填满总缺口时不再读第三波。

### 8.6 从准确实际调用取得72条历史 result

先封存整份 trace 名单，再建立关联池。H_g 沿所选 trace 的全部实际调用；H_d 只沿 matched_call_ids。每条result的`direction_Q`只从该epoch已验收target.Q复制，不能由候选输出自报；同一字段保存在final_evaluation行及索引中。每个程序部署 manifest 在工具绑定中携带：

```json
{
  "program_id": "program_hash_01", "binding_id": "pick_main",
  "call_site": "pick.propose", "tool_key": "pick.proposal",
  "tool_version_id": "U_pick_v3", "evaluation_epoch_id": "EP_pick_02",
  "final_evaluation_ref": "evaluations/EP_pick_02/U_pick_v3/final",
  "tool_artifact_ref": "artifacts/tools/U_pick_v3"
}
```

Agent草稿部署绑定通过 `(提交内程序名, binding_id)` 与 integration_plan 的 sites 连接；宿主验收后将程序名归一化为实际 program_id，并为每个调用点展开一条上述最终绑定。tool_key及版本/epoch/final_view从准确池条目解析，不信任自由文本同名替代。同一program重复使用同一工具时，call_site区分静态调用点；同一调用点的循环/重试再由scope_id和invocation_id区分实际尝试。历史resolver只读取这个已展开的宿主最终manifest。

已收录的旧工具和C_t候选均可在新程序中使用。resolver按tool_artifact_ref加载准确原件，不要求版本仍在active池。关联通过该 trace 来源波的准确部署绑定，打开其 `final_evaluation_ref`；这个引用可指向更早发布的工具评价，不能强行要求它在本外轮重新产生一份 final_view。最近三波限制 trace 入口，不切断这些真实调用所引用的旧工具视图；只有最终抽中的 result 获得阅读权限，不因此开放整个旧波。

```python
def result_key(r):
    return (r.epoch_id, r.tool_version_id, r.case_id)

def linked_history_results(entries, wave_by_id, requested_Q=None):
    pool, links, gaps = {}, defaultdict(set), []
    for entry in entries:
        wave = wave_by_id[entry.source_wave_id]
        trace = wave.load_exact_trace(entry.trace_ref)
        actual = {c.invocation_id: c for c in trace.tool_invocations}
        ids = set(actual) if requested_Q is None else set(entry.matched_call_ids)
        for invocation_id in sorted(ids):
            call = actual.get(invocation_id)
            require(call is not None, "PACKET_CALL_IS_NOT_ACTUAL")
            binding = wave.resolve_exact_binding(trace.program_id, call.call_site,
                                                 call.tool_key, call.tool_version_id)
            if binding is None or binding.final_evaluation_ref is None:
                gaps.append((trace.execution_id, invocation_id, "NO_FINAL_VIEW")); continue
            view = load_and_verify_final_view(binding.final_evaluation_ref,
                tool_version_id=call.tool_version_id, epoch_id=binding.evaluation_epoch_id)
            for row in view.rows:
                if requested_Q is not None and not (set(row.direction_Q) & set(requested_Q)):
                    continue
                if row.effect not in EFFECTS: continue
                key = result_key(row)
                require(key not in pool or pool[key].result_id == row.result_id,
                        "CONFLICTING_ADOPTED_RESULT")
                pool[key] = row
                links[key].add((entry.source_wave_id, trace.execution_id, invocation_id))
    return list(pool.values()), links, gaps

def sample_result_details(pool, rng, limit=72, targets=None, counts=None, versions=None):
    pool = require_unique_adopted_results(pool, key=result_key)
    groups = {k: [r for r in pool if r.effect == k] for k in EFFECTS}
    targets = targets or equal_targets(limit, EFFECTS)
    counts = counts if counts is not None else Counter()
    versions = versions if versions is not None else {k: Counter() for k in EFFECTS}
    quota = deficit_quotas({k: len(groups[k]) for k in EFFECTS}, limit,
                          targets, counts, EFFECTS)
    selected = []
    for k in EFFECTS:
        selected += balanced_pick(groups[k], quota[k],
            lambda r: (r.epoch_id, r.tool_version_id), result_key, rng, versions[k])
    return selected
```

精确版本、epoch、case 相同才是一条逻辑 result；同输入经不同工具处理不能合并，跨 epoch 不因源码 hash 相同就合并。原生 API、没有离线视图的旧工具或无法解析的旧绑定，保存缺口和原件，不伪造 case。

每类 result 目标18，类内均衡工具版本。合法最终工具通常没有候选硬错误，因此历史 error 桶可以为空；其余三类充足时可各取24。关联池不足72就少给，不另取未入选的 trace，不借入没有实际调用连接的淘汰工具凑报错。

同一 trace 可关联多份工具，一份工具可被多条 trace 使用。36×48 不是独立结果数；例如36条都用同一版本，去重后最多只有48条该版本 result。连接只表示“实际用了这个有离线评价的版本”，不表示历史 case 由这次真实调用现场产生。

### 8.7 当前方向内轮的108条诊断

当前诊断与历史72条使用相同 result schema，但来源不同。它允许包含本方向尚未进入完整程序、被淘汰或真实工具报错的候选结果；只限当前目标、同一 epoch，不跨方向、目标或外轮混入。

```python
def sample_current_results(state, rng, limit=108):
    pool = require_unique_adopted_results(state.completed_case_results(), key=result_key)
    pool = [r for r in pool if r.epoch_id == state.epoch_id and r.effect in EFFECTS]
    targets, totals = equal_targets(limit, EFFECTS), Counter()
    versions = {k: Counter() for k in EFFECTS}
    selected, sources = [], []
    for inner_id in sorted({r.measured_inner_id for r in pool}, reverse=True):
        remaining = limit - len(selected)
        if not remaining: break
        batch = [r for r in pool if r.measured_inner_id == inner_id]
        rows = sample_result_details(batch, rng, remaining, targets, totals, versions)
        selected += rows
        for r in rows:
            totals[r.effect] += 1
            versions[r.effect][(r.epoch_id, r.tool_version_id)] += 1
        sources.append((inner_id, dict(Counter(r.effect for r in rows))))
    return selected, sources
```

四类各27是软目标。上一已完成内轮有足够总量时，缺类先用该轮其他类补齐，不为配比读旧轮；只有总量不足108才补更早内轮，并继承剩余配额。来源用尽仍不足就按实返回。

`measured_inner_id` 是实际采用评价首次发生的内轮，缓存复用、重复提交和发布 final_view 不刷新它。critic/参考/worker 故障不冒充候选 error；尚未形成 U_ref 的正常评分先保存 effect=null，不编造比较标签。

每次 S1 发布最新反馈，包括所有候选摘要、当前 epoch 的 Top3 源码和数值表，以及≤108条诊断。对候选/critic 代码异常，在候选摘要中按错误域附 case、实际输入、已有输出和 traceback 的受控摘录；即使所有 critic 结果均无分、四类抽样为空，下一内轮 A3 也能定位故障。相同根因聚合，宿主显式授权代表样本，不沿摘要开放全库。

首次 A2 和首轮 A3 没有前轮反馈。修订 A2 只额外取得 A3 指出的本 Q、当前 epoch 故障与已授权样本。换 epoch 后旧详细反馈留档，当前反馈使用新评分和合法输入。排序及 READY 使用所有正式结果。

### 8.8 独立回放输入入口与48 case冻结

每个固定Q的 A1开始时，只看到该Q的工具池视图和历史36/72包，尚无本目标 case。A1交付目标契约和纯 `prepare_inputs(public_context)` 后，脚本再构造输入预览，供A2按需查阅。

历史36条严格按实际Q筛选；输入来源不受这份名单限制。脚本可从最近三波的兼容公开 context 取得输入，包括没有局部Q的Fix上下文。它们只成为输入来源，不能被伪标为该Q成功、失败或unknown。

`prepare_inputs(public_context)` 每次返回一份合法输入dict；缺公开必需字段或明确不适用时抛公共 `InputUnavailable(reason)`，不返回零至多份列表或空占位。需要多份输入时，由脚本枚举不同context/capture分别调用。它只选取已保存的公开字段并作声明的确定性计算，不补拍、不动作、不读取特权事实、不执行完整任务前缀。不能拼接另一执行的相似图像、mask或状态。

脚本先检查来源资格与公开语义兼容性，再运行prepare_inputs。InputUnavailable只用于可复核的context不可用原因；返回schema错误、源码异常、非法访问或错误目标/坐标转换是A1交付问题，记为 A1 交付不合格，不能把所有来源都排除后伪装成“无输入”。

```python
def prepare_case_pool(target, contexts):
    pool, rejected = [], []
    for context in contexts:
        try:
            inputs = run_pure_prepare(target.prepare_inputs, context.public)
        except InputUnavailable as e:
            rejected.append((context.ref, typed_reason(e)))
            continue
        # 其他异常及下面的验收错误均属 A1 交付错误，不能逐context吞掉。
        validate_schema(inputs, target.input_schema)
        validate_target_time_frame_unit(inputs, context, target)
        pool.append(make_preview_row(context, inputs, target.prepare_inputs_hash))
    return unique_prepared_inputs(pool), rejected

def select_replay_preview(pool, dev_seeds, rng):
    chosen = []
    for seed in dev_seeds:
        rows = [r for r in pool if r.seed == seed]
        groups = {k: [r for r in rows if r.source_task_outcome == k]
                  for k in ("success", "failure")}
        quota = deficit_quotas({k: len(v) for k, v in groups.items()}, min(4, len(rows)),
                              {"success": 2, "failure": 2}, Counter(), tuple(groups))
        for k in groups:
            chosen += balanced_pick(groups[k], quota[k], lambda r: r.program_id,
                                    lambda r: r.input_id, rng)
    return seal_preview(chosen, exact_source_windows(chosen), read_mode="on_demand")

def freeze_cases(target, critic, H_d, dev_seeds):
    preview = load_exact_preview(H_d.replay_preview.ref)
    cases, excluded = [], []
    for row in preview.rows:
        refs = resolve_declared_same_source_references(row, critic)
        if row.seed not in dev_seeds or not refs.available or not critic.applicable(row, refs):
            excluded.append((row.input_id, exclusion_reason(row, refs))); continue
        cases.append(complete_case_without_changing_public_input(row, refs))
    require_unchanged_subset(cases, preview)
    return seal_dataset(cases, preview.ref, excluded, defer_if_empty=True)
```

只使用来源可验证且通过当前合法性视图的开发执行。按来源/capture、公开输入和参考语义锚点去重。每个 manifest 开发 seed 最多 4 个 case，成功/失败来源尽量各 2 个；各桶先均衡不同程序，再在程序内抽不同采集时刻。不足时按实给。仅 1 个 seed 的 1 个合法 case 也可按实排名和交付，报告实际覆盖，达不到声明的 READY 覆盖则继续。

预览总数≤48，全部输入和必要来源窗口在A2开始前就明确授权。冻结阶段只取供应预览中公开内容未变的合法子集，不另开候选池补样。参考补齐只服务评价，不能改写公开输入；全不可用则该目标defer。

正式public_case含 `case_id / canonical_seed_id / inputs / source_context_ref / prepare_inputs_hash`，以及宿主从source_context_ref物化的 `context`。该context只含同一capture的已授权公开目标与元数据，包括被本契约使用的target_entity、input_camera、input_frame。critic中的 `context.target_entity` 等绑定解析到 `public_case.context`；不能从另一时点补齐同名字段。真实效果评价的 `effect_context.public_context` 由宿主从该scope的实际公开上下文封存并按同一语义供应，候选不能自行覆盖。

固定输入、prepare_inputs、critic、参考与语义条件共同定义 epoch。A1 目标和公开契约在本方向固定。修订 A2 重新核验同一已供应预览，从中冻结合法子集，可因参考绑定变化而与旧子集不同。不能为修订扩大预览或新增传感器观测。

### 8.9 包构建、版本与阶段可见范围

五个 H_d 与 H_g_pre 从执行前快照各自构建，H_g_post 从包含新 wave 的快照构建。包缓存键包含任务、快照与合法性视图、Q、来源波、配额、采样器版本，以及实际随机流身份（sampling_seed 和含 outer/角色的完整派生路径）。首次封存后按该键复用。

H_d的history是已封存packet对象；`replay_preview / frozen_dataset / current_feedback`统一是带ref与内容哈希的只读描述对象，未产生时为null。A1后追加replay_preview对象，A2后追加frozen_dataset及critic身份；禁止混用同名裸引用字段`replay_preview_ref`。下列rng是包键派生的独立随机流提供器，`rng.child(label)`返回具有shuffle/sample/randrange接口的独立StableRng子流（§12）；控制器不能直接传没有child方法的Random作为包rng。

| 阶段 | 本阶段供应材料 | 允许的记录范围 |
|---|---|---|
| 各Q的A1 | 本Q工具视图、H_d.history全部选中记录、公开任务/P、本Q轮数和相关请求 | 同Q历史≤36 trace＋≤72 result；此时preview/frozen/current_feedback为空 |
| 各目标A2 | 同一history、目标契约、完整replay_preview及准确来源窗口 | 同一36/72历史＋≤48预览；允许对所供材料查询授权L2/L3 |
| 各内轮A3 | 同一history、冻结case/critic、本版本current_feedback | 同一36/72历史、≤48固定case、当前≤108诊断及固定规模候选/Top3材料 |
| A4 | H_g_pre全部选中历史、P/矩阵、T_t和C_t、工具执行统计摘要 | 执行前全局36/72；不开放全部内循环附件 |
| A5 | H_g_post全部选中历史、T_t/C_t、P依赖、全量脚本执行统计摘要 | 首来源必须为本次新wave；36/72范围外证据引用不递归授权 |
| 修订 A2 | 原 A1 契约、同一预览与来源窗口、前版 critic、A3 的修订请求及引用的已授权诊断 | 限本 Q、所指 epoch 和供应材料；新 epoch 按同一权限规则重新封存 |

A1/A2/A3的L2/L3只作用于明确供应材料的准确执行、capture、目标和封存快照；不因全库原件存在就获得任意历史查询。候选工具worker和最终程序不挂载私有reader，不接收critic分数或宿主局部判定。

```python
def make_history_packet(snapshot, requested_Q, rng):
    waves = snapshot.last_committed_waves(limit=3)
    entries, sources = sample_history_traces(waves, rng.child("traces"), requested_Q)
    pool, links, gaps = linked_history_results(entries, by_id(waves), requested_Q)
    results = sample_result_details(pool, rng.child("results"), limit=72)
    return seal_history_once(entries, results, sources, links, gaps,
                             read_mode="on_demand", trace_target=36, result_target=72)

def initialize_direction_package(snapshot, fixed_Q, pool_snapshot, budget):
    history = get_or_make_history(snapshot, requested_Q=(fixed_Q,))
    roots = [t for t in pool_snapshot.task_permitted_tools(snapshot) if fixed_Q in t.Q]
    tool_view = seal_tool_view_refs(roots, public_dependency_closure(roots))
    return seal_H_d(history=ref_and_hash(history), tool_view_ref=tool_view.ref,
                    source_pool_ref=pool_snapshot.ref,
                    direction_budget=budget.entry_ref(fixed_Q),
                    requested_Q=[fixed_Q], replay_preview=None,
                    frozen_dataset=None, current_feedback=None)

def prepare_direction_views(snapshot, pool_snapshot, budget, config):
    packages = {Q: initialize_direction_package(snapshot, Q, pool_snapshot, budget)
                for Q in config.Q_values}
    return seal_direction_view_index_once(snapshot.ref, pool_snapshot.ref,
                                          budget.ref, packages)

def publish_direction_feedback(previous_H_d, state):
    require_same_history_preview_epoch(previous_H_d, state)
    diagnostic, sources = sample_current_results(state, state.feedback_rng())
    return new_H_d_version(previous_H_d, current_feedback={
        "diagnostic_results": diagnostic, "source_inner_counts": sources,
        "candidate_summaries": state.summaries_with_scoped_error_examples(),
        "retained_sources": state.top3_sources(),
        "retained_case_values": state.top3_complete_case_values(),
        "read_mode": "on_demand"})
```

`new_H_d_version`接收current_feedback的payload后先封存该payload，再把带ref/hash的只读描述对象写入新H_d；不把一个未封存的inline dict当成不同形态的最终字段。`state.feedback_rng()`按sampling_seed、direction_id、epoch_id和已提交inner_id派生StableRng，重启不重抽。

包的allowlist只包含当前选中历史、明确输入来源窗口、当前诊断、候选摘要及已授权工具/任务材料。`parent_version_ref`、`prior_feedback_refs`、来源波计数、未选case ID均为审计身份，不递归授予读取权限。包括补入的旧波记录在内，Agent 自选查看对象和字段。整件回执只用于审计；缺少回执表示完整读取未经确认。

公开trace读取必须提供完整代码、调用序列、观测/反馈、两栏及相关unknown目标，不能只给索引卡替代原件。私有参考按阶段隔离；A4可看已发布测量与原因，不能通过证据路径读取私有原始reader。哈希未变的共享源码可复用读取收据，但包版本变化不能重置内轮或Agent预算。

#### 索引存储与五方向视图

全量内容按不可变对象保存一次；H_d、H_g和历史选择表只保存引用、内容哈希及匹配调用。包版本修订只切换preview、dataset或feedback模块引用，固定history不复制；本地只读缓存按内容哈希共用，不按Q复制图像/点云。

```json
{
  "package_id": "Hd_o01_manipulation_v03",
  "requested_Q": ["manipulation"],
  "source_pool_ref": "pool/snapshots/T_01.json",
  "tool_view_ref": "objects/tool_view_manipulation.json",
  "direction_budget": "outer/outer_01/direction_budget.json#manipulation",
  "history": {"ref": "objects/history_manipulation.json", "hash": "H_HISTORY"},
  "replay_preview": {"ref": "objects/preview_manipulation.json", "hash": "H_PREVIEW"},
  "frozen_dataset": {"ref": "objects/dataset_manipulation.json", "hash": "H_DATASET"},
  "current_feedback": {"ref": "objects/feedback_inner_02.json", "hash": "H_FEEDBACK"}
}
```

对象路径表示受控逻辑引用，不是原件库的可遍历绝对路径。source_pool_ref、来源wave和父包引用只用于身份校验，不代表可读取全部目录。外轮的direction_views.json保存五Q→当前H_d引用；各方向提交反馈时只原子更新自己的指针，旧索引供审计，不能让当前Agent自由访问全部旧版本。

本 Q 的可执行根须同时满足 `Q in tool.Q`、当前任务 API 许可及最新合法性视图，含复合职责工具。其准确公开依赖闭包可跨Q，用于当前工具的实现/理解，不开放另一个Q的记录。入选trace仍完整公开，因此可以包含别类工具调用及其代码；这不等于获得另一个方向工作包。历史源码可供分析，但下架/未入池版本不会因此成为新程序可选根工具。

A2独立预览可能来自历史36条之外，脚本只将选中输入和必要的同源公开窗口显式加入本Q索引；来源trace整体不自动开放。A3使用冻结case的必要窗口，不继承A2已排除的额外预览。索引可以保留preview身份，但A3读取权限只包含冻结子集；Top3完整数值表属于明确授权摘要，不开放全部result附件。

#### 文件可见范围如何强制执行

控制器为每次Agent调用编译只读read_capability，固定角色、Q、包版本、对象/公开投影、附件及允许的L2/L3来源；不能由Agent编辑。所有读取、搜索、图像加载和缓存命中都检查它。允许名单只枚举所选trace/result的公开附件，不沿final_evaluation、parent、source_wave递归展开。

```python
def compile_stage_capability(role, stage_packet):
    verify_controller_sealed_packet(role, stage_packet)
    history = load_exact_history_index(stage_packet.history.ref)
    allowed = selected_public_trace_objects_and_attachments(history)
    allowed |= selected_public_result_objects_and_attachments(history)
    # 下列函数严格按本节阶段表取材料，不信任Agent自报路径。
    allowed |= approved_tool_code_contracts_and_dependencies(role, stage_packet)
    allowed |= approved_task_target_and_budget_materials(role, stage_packet)
    if role == "A2":
        allowed |= selected_preview_inputs_and_source_windows(stage_packet)
        if stage_packet.is_critic_revision:
            allowed |= prior_critic_and_selected_revision_evidence(stage_packet)
    elif role == "A3":
        allowed |= frozen_cases_and_required_windows(stage_packet)
        allowed |= current_feedback_selected_details_and_retained_tables(stage_packet)
        allowed |= frozen_critic_projection_and_epoch(stage_packet)
    elif role in ("A4", "A5"):
        allowed |= approved_global_matrix_candidates_and_stats(role, stage_packet)
    return seal_stage_capability(role, stage_packet.id, allowed,
                                 snapshot_queries=authorized_snapshot_scopes(role, stage_packet))
def read_authorized_object(capability, object_id, projection, chunk):
    require(capability.allows(object_id, projection, chunk), "ACCESS_DENIED")
    data = object_service.read_exact(object_id, projection, chunk)
    verify_exact_content_identity(data, capability, object_id, projection, chunk)
    record_read_receipt(capability.id, object_id, projection, chunk)
    return data
```

read_file和图片工具通过读取网关；bash/Python在只挂载公共SDK、阶段授权只读视图及可写submission的隔离进程中运行。宿主原件根目录、其他Agent目录、其他任务记录和私有reader目录不挂载。不能用指向全库的符号链接代替隔离；解析实际目标后校验路径，拒绝路径穿越、符号链接/归档逃逸及未授权文件描述符继承。无权限时统一ACCESS_DENIED，不返回目录内容。

L2/L3查询也按同一capability验证role、snapshot、capture、entity及注册接口。A1/A2/A3只分析本Q显式供应来源；A4/A5没有私有查询能力。候选worker和真实程序使用独立公开执行环境，不继承Agent工作包或私有服务凭据。

重启恢复相同索引和权限，不重新抽样；新内轮只授权最新反馈，旧物理对象仍保存但不能自动读。只写Prompt中的“禁止越界”或只记录allowlist而仍让bash看到全库，不满足本规格。权限编译和隔离由所有Agent阶段共用的一套runner实现。

A3 的 critic 视图包含评分实现、参数、参考语义和 READY 条件。原始 A2 校准附件由宿主保留；若 calibration_pairs 内含已排除预览的输入、参考或数值，A3 只得到剔除这些附件的投影和原始哈希，不能从 JSON 内联内容重新取得未授权样本。

同键不同采用结果属于结构冲突；final_view 核对来源、版本、epoch、case 完整性和收据；对象先封存再发布指针。结构或存储中断记录并暂停，不能用重抽样覆盖。

### 8.10 工具执行统计：从真实调用形成版本级证据

执行统计是宿主从真实执行事实生成的只读视图，不由Agent填写成功次数。它同时适用于已在池中的工具和临时候选目录C_t中的工具。是否被A5收录不影响本轮已经发生的调用、结果和评价来源。

每个工具保存三个相互分离的部分：

| 部分 | 保存什么 | 使用边界 |
|---|---|---|
| 可复用工具卡 | Q/小类、功能、输入输出、方法、参数含义、适用条件、源码和契约引用 | 给Agent选工具和生成程序；不含任务实例坐标、seed查表或私有真值 |
| 执行统计摘要 | 按准确工具版本统计的调用结果、目标结果、任务使用史和已测条件 | 由脚本重建；给A1/A4/A5分析，不能当作该工具普遍有效的证明 |
| 任务证据 | 具体task/execution/invocation/effect、测量、原因、检查点和原始附件引用 | 完整留在rebuffer；详细读取受H_d/H_g允许名单约束 |

一个工具可以针对“香蕉抓取”这一物体类别，也可以使用固定抓取姿态模板、目标坐标系中的预抓取距离或公开机器人标定参数。具体任务里香蕉的固定世界坐标、某个seed对应的姿态答案、私有目标位置不得写进工具卡、代码或可部署默认参数。任务原件仍完整保留这些真实测量，不能为了防止泄露而删除执行证据。

#### 统计单位

统计仅使用可信开发执行及其被采用的分类收据；独立validation/held-out结果不进入可继续更新的工具池。

| 项目 | 唯一单位 | 固定规则 |
|---|---|---|
| 实际调用 | `(execution_id, invocation_id)` | 入口已登记即为一次调用尝试；返回、异常、超时和中断分别保存 |
| 单主体目标结果 | `(execution_id, effect_id)` | 仅一个实际主体的目标才进入该工具的独立目标统计 |
| 共同目标结果 | `(execution_id, effect_id, tool_version_id)` | 同一工具版本对该共同目标只记一次参与；保存全部主体，不记成单工具独立成败 |
| 任务使用 | `(execution_id, tool_version_id)` | 同一程序/seed中调用十次也只记一次任务暴露，另外保留十次调用 |
| 缓存复用 | 原始execution/result身份 | 不新增执行统计，不刷新任务或波次年龄 |

重试产生新的scope和invocation，因此每次尝试都保留。一次调用有多个目标，目标结果分别统计；不能把多个目标当成多次调用。

为便于看总览，每次调用另生成一个`independent_verdict`：有任一单主体目标fail则为fail；否则有unknown则为unknown；否则有pass则为pass；没有可独立判定目标也为unknown。这个总览不覆盖原目标明细。同一次调用可以有“输出质量通过、实际执行作用未达成”，总体只计一次fail，同时保留两个不同goal结果。

只有共同目标的调用，其独立总览为unknown，原因是`JOINT_GOAL_ONLY`；共同目标自身的pass/fail另列。共同目标未达成不能复制成各参与工具的独立失败。尚未执行的工具不增加调用数、失败数或unknown数。

#### 执行统计字段

```json
{
  "tool_version_id": "tv_grasp_03",
  "tool_artifact_ref": "artifacts/tools/tv_grasp_03",
  "as_of_wave_ref": "rebuffer/waves/wave_02/manifest.json",
  "source_split": "development",
  "calls": {
    "attempted": 24,
    "execution_status": {"returned": 22, "raised": 1, "timed_out": 1, "interrupted": 0},
    "independent_verdict": {"pass": 12, "fail": 8, "unknown": 4}
  },
  "goal_groups": [{
    "goal_id": "hold_target", "goal_kind": "execution_effect",
    "checker_id": "target_held.v1", "contract_hash": "contract_grasp_03",
    "Q": "manipulation", "joint_goal": false,
    "expected_goal_ref": "contracts/contract_grasp_03#hold_target",
    "outcomes": {"pass": 12, "fail": 8, "unknown": 4},
    "known_coverage": 0.833333,
    "expected_actual_alignment": "mixed",
    "condition_groups": [{
      "condition_key": "target_held.v1/hold_target/GOAL_NOT_MET",
      "count": 8,
      "observed_condition": "The specified target was not held at the frozen checkpoint.",
      "measurement_names": ["target_held"],
      "aggregate_evidence_ref": "execution_stats/tv_grasp_03/hold_target/not_met"
    }]
  }],
  "joint_goal_groups": [],
  "task_exposures": [{
    "task_id": "task_pick_fruit",
    "executions": 12,
    "task_outcomes": {"success": 7, "failure": 5, "unknown": 0},
    "goal_outcomes": {"pass": 12, "fail": 8, "unknown": 4}
  }],
  "evidence_index_ref": "execution_stats/tv_grasp_03/evidence_index.json"
}
```

示例计数仅演示字段，不作为保留阈值。不同工具可以经历不同任务、seed和控制程序，不能仅按累计成功率判断谁更优。

`goal_groups`按`goal_id/goal_kind/checker_id/contract_hash/Q`分组，保留预期目标契约引用。输出质量与真实执行作用不能混算；更换目标或判据后不把旧测量伪装成同一个目标。

底层观察通过率为 `pass/(pass+fail)`，分母为零存 null。卡片另投影 `display_success_rate`：分母为零显示 0，同时展示 `attempted`、`known_count=pass+fail` 和观察状态。例如“成功率 0，调用 0 次，已判定 0 次，待验证”和“成功率 0，调用 8 次，已判定 8 次，8 次失败”。全 unknown 时展示实际调用数和 unknown 数。`known_coverage`、共同目标率、任务成功率独立计算；显示用的 0 不进入统计或轮数分配。

#### 固定检查结果与A5使用经验

脚本不根据自然语言名字、最后代码行或整任务成败生成归因。它从冻结checker结果取得以下内容：

1. 预期目标是什么，检查的是输出质量还是执行作用。
2. 在哪一项实际调用、消费者和检查点评价。
3. 哪些测量与冻结条件满足或不满足；unknown缺什么证据。
4. 原checker的诊断返回和对应原件引用；reason字段不是系统推理出的因果解释。

若checker声明并实际返回已注册的`reason_code`或条件明细，脚本只按这些固定诊断分组；没有时只使用`GOAL_MET`、`GOAL_NOT_MET`或已知unknown错误域，并保留原始reason/测量。condition_groups不包含脚本生成的自然语言解释；“目标未达成”不等于已经知道为什么未达成。

原始数值和具体目标身份在任务证据中保留。共享工具卡只写通用方法、公开参数语义及适用范围，不把某次测得的目标世界坐标复制进默认参数。执行统计摘要可描述“目标未被持有”“消费者完成后位置误差超过冻结容差”等可核验事实，具体数值通过任务证据定位。

A5可补充简短分析，每条必须区分：

| 类型 | 含义 | 要求 |
|---|---|---|
| `observed` | checker与真实调用已经直接支持的事实 | 引用执行统计分组或允许读取的具体effect |
| `hypothesis` | 对失败机理、适用范围或后续改法的解释 | 明确为假设，列证据与反例/缺口，不能改写计数或判定 |
| `unresolved` | 当前没有足够证据 | 说明缺失的目标、输入、检查点或观察条件 |

A5为本波新增或有新观察需要修订的版本更新assessment：最多三条当前经验，每条≤240字符、≤2句、≤4个证据引用。内容回答何种输入/对象条件适用、何处不生效，以及成功/失败的可能机理；推断须标hypothesis，证据不足写unresolved。不强制为未观察工具给出实测原因。当前经验以精简修订替换旧说明，旧卡片版本保留，不逐轮追加长日志。不得把task/seed实例答案写入经验；未调用或只有unknown不能写成已验证有效。

#### 脚本更新顺序

S4完成可信分类和本波提交后，脚本为本波所有实际使用的版本生成统计增量，再从增量重建执行统计快照。统计增量包含候选C_t和旧工具T_t，不只统计最终P采用的工具。

```python
from collections import defaultdict

def independent_call_verdict(effects):
    statuses = {e.status for e in effects}
    for status in ("fail", "unknown", "pass"):
        if status in statuses:
            return status
    return "unknown"

def build_execution_stats_contribution(trace):
    require_trusted_adopted_classification(trace)
    calls = {c.invocation_id: c for c in trace.tool_invocations}
    by_call = defaultdict(list)
    joint_by_version = defaultdict(list)
    for effect in unique_by_effect_id(trace.effects):
        subjects = stable_unique(effect.subject_invocation_ids or [])
        if not subjects:
            continue  # 没有实际主体，不能给某个工具造执行统计。
        require(all(i in calls for i in subjects), "BROKEN_EFFECT_SUBJECT")
        if len(subjects) == 1:
            by_call[subjects[0]].append(effect)
        else:
            versions = {calls[i].tool_version_id for i in subjects}
            for version in versions:
                joint_by_version[version].append(effect)

    contribution = new_execution_contribution(
        execution_id=trace.execution_id,
        classification_ref=trace.classification_receipt_ref,
        task_id=trace.task_id, official_outcome=trace.task_outcome)
    for invocation in calls.values():
        effects = by_call[invocation.invocation_id]
        contribution.add_call_once(
            invocation, independent_call_verdict(effects), effects,
            no_independent_goal_reason=missing_independent_goal_code(
                invocation, effects, trace.effects))
    for version, effects in joint_by_version.items():
        contribution.add_joint_participations_once(version, effects)
    contribution.add_task_exposure_once_per_actual_version(calls.values())
    return seal_contribution(contribution)

def update_execution_stats_snapshot_once(wave, store):
    require_committed_wave(wave)
    require(wave.source_split == "development", "NON_DEVELOPMENT_STATS_FORBIDDEN")
    for trace in unique_by_execution_id(wave.adopted_execution_traces()):
        contribution = build_execution_stats_contribution(trace)
        store.adopt_execution_contribution_once(contribution)
    return store.rebuild_and_seal_version_summaries(
        as_of_wave=wave.id, legality_view=store.current_legality_view(),
        ensure_version_ids=load_candidate_bundle(wave.candidate_bundle_ref).tool_version_ids)
```

`add_call_once`按`(execution_id, invocation_id)`记一次调用，分别累加调用终态和独立总览；将每项单主体effect记入其准确goal分组。`add_joint_participations_once`按`(execution_id,effect_id,tool_version_id)`去重，不计入独立pass/fail。`add_task_exposure_once_per_actual_version`不把多次重试当成多次任务。

统计增量采用键为`execution_id`，同execution的缓存alias只引用已有统计增量。重复提交相同分类收据返回已有对象；不同分类收据冲突先由分类服务确认唯一被采用版本，统计视图据此重建，不能再次直接增计数。执行统计快照是可重建缓存，原调用和effect仍为事实真源。

重建器先枚举ensure_version_ids，为全部C_t候选建立档案，再归并真实贡献；不会因为没有调用贡献就漏掉某个候选。从未实际调用的版本 attempted=0、known_count=0、底层比率为 null、卡片显示 0、状态 not_observed。本波未调用但已有历史执行统计的版本保留旧计数并注明本波未观察，不刷新最近使用波次。

#### 临时候选和历史result的连接

本轮实际执行工具可能尚未进入正式池。A4部署manifest须为实际绑定的旧工具及所选C_t候选保存准确`tool_artifact_ref/tool_version_id/evaluation_epoch_id/final_evaluation_ref`。resolver先按不可变引用定位，不要求工具当前仍在active索引中。

A5拒收、删除、合并、拆分或替换工具时，只改变未来池的可用索引与谱系；原部署绑定和评价视图不改。三波窗口限制用于抽样的trace入口，不切断它实际调用的更旧版本或未入池候选的final_evaluation。历史72条result仍按准确引用取样；不能因工具不在新池就改借同Q其他版本。

#### A5使用统计和新记录归纳经验

A5在S4完成后使用重新生成的`H_g_post`：其历史快照包含刚提交的真实wave，仍按既定36 trace/72 result规则取样。它不能使用A4开始前那份H_g冒充最新记录，也不能把五类方向包拼成新的全量历史权限。

脚本另供本波所有实际使用版本和全部C_t候选的执行统计摘要、完整开发矩阵、旧池目录以及准确候选源码/契约。摘要覆盖整波可信执行，不受36条trace抽样偏差影响；这些是版本级计数和检查条件分组，不是额外开放整波原件或全部离线结果。

A5可依据宿主摘要中的`aggregate_evidence_ref`引用统计事实。只有H_g_post已选记录及明确任务材料可展开详细代码、观测、输入输出和测量；摘要里的其他execution/effect路径只作溯源，不自动授予读取权限。没有实际打开的原件不能声称逐条审阅。

工具小类由A5维护，仅用于池目录检索；执行统计的Q来自冻结目标，rebuffer抽样仍只认五类主Q。重命名小类不改工具历史Q、调用结论、epoch或统计来源。

#### 执行统计验收

| 情况 | 必须得到的结果 |
|---|---|
| 一调用两个目标，一pass一fail | 调用总数1、独立总览fail；两个目标各保留自己的结论 |
| 同工具先失败后重试成功 | 两次调用，失败和成功均保留；任务暴露只计该execution一次 |
| 两工具共同目标失败 | 一个共同effect；两版本各记共同参与一次，不能各加独立失败 |
| 同版本两次调用共同作用 | 保留两次调用；该共同effect对该版本只记一次共同参与 |
| 程序没到候选工具 | 没有该工具的新增调用和成败记录，状态not_observed |
| 程序任务失败但目标导航通过 | 导航目标记pass，任务暴露记failure，两者不互相改写 |
| 相同execution多波缓存复用 | 贡献采用一次，不增加执行统计或刷新最近使用时间 |
| A5没有收录某已运行候选 | 候选的调用、执行统计、源码及final_view仍可精确解析 |
| checker只给“目标未达成” | 检查条件分组只到这一事实层级，不猜姿态/碰撞/感知根因 |
| A5写出任务实例固定坐标 | 不得进入工具卡、可部署参数或源码；原始任务证据照常保留 |
| 多任务、程序、seed分布不同 | 同时显示任务/条件及样本数，不把聚合成功率当工具独立贡献 |
| A5更新小类名称 | 只影响池检索，不改变rebuffer五类Q和历史统计 |

重建器在每个goal分组内生成expected_actual_alignment：已知样本仅pass为observed_consistent，仅fail为observed_not_met，两者都有为mixed，无已知结局为unknown；同时按该分组计数计算known_coverage，分母为零时null。这只描述已测条件，不把辅助质量通过写成物理动作完成。归纳文案使用通用事实模板，具体世界位姿/轨迹值留在任务证据，不复制进共享工具卡。

### 8.11 五方向内轮预算的确定性分配

轮数分配只由脚本执行。输入是执行前snapshot中当前任务最近的已提交wave、固定开发seed及统一配置；采用该wave的准确分类/合法性收据，不读取其他任务全量记录。统计遍历所有合格候选原件，不调用阅读包抽样器。

```python
from fractions import Fraction
from math import ceil

def budget_source_traces(source_wave):
    if source_wave is None:
        return []
    # 复用§8.5来源资格：execution去重，旧alias不视为新观察。
    rows = eligible_wave_traces(source_wave, seen=set())
    if not source_wave.is_bootstrap:
        candidate_ids = set(source_wave.candidate_program_ids)
        rows = [t for t in rows if t.program_id in candidate_ids
                and t.program_id != source_wave.baseline_program_id]
    return exclude_confirmed_invalid_executions(rows, source_wave)

def decide_direction_cap(counts, known_seed_count, development_seed_count, cfg):
    P, F, U = (counts[k] for k in ("pass", "fail", "unknown"))
    K, N = P + F, P + F + U
    rate = Fraction(F, K) if K else None
    coverage = Fraction(K, N) if N else None
    required_seeds = ceil(development_seed_count * Fraction(str(cfg.min_known_seed_fraction)))
    enough = (known_seed_count >= required_seeds and coverage is not None
              and coverage >= Fraction(str(cfg.min_known_coverage)))
    if not enough:
        return cfg.default_rounds, "INSUFFICIENT_OBSERVATION", rate, coverage
    if rate <= Fraction(str(cfg.low_failure_rate)):
        return 1, "LOW_OBSERVED_FAILURE", rate, coverage
    if rate >= Fraction(str(cfg.high_failure_rate)):
        return 5, "HIGH_OBSERVED_FAILURE", rate, coverage
    return 3, "MEDIUM_OBSERVED_FAILURE", rate, coverage

def allocate_direction_budget(source_wave, development_seeds, config):
    rows = budget_source_traces(source_wave)
    require(all(t.canonical_seed_id in development_seeds for t in rows),
            "BUDGET_SEED_MISMATCH")
    entries = {}
    for Q in config.Q_values:
        counts = {"pass": 0, "fail": 0, "unknown": 0}
        known_seeds = set()
        for trace in rows:
            label = runtime_bucket(trace, {Q})
            if label is None:
                continue  # 未实际执行本Q，不补造unknown。
            counts[label] += 1
            if label in ("pass", "fail"):
                known_seeds.add(trace.canonical_seed_id)
        cap, rule, rate, coverage = decide_direction_cap(
            counts, len(known_seeds), len(development_seeds),
            config.direction_round_allocation)
        require(cap in (1, 3, 5) and cap <= config.absolute_max_inner_rounds,
                "INVALID_DIRECTION_CAP")
        entries[Q] = {
            "inner_cap": cap, "rule": rule, "counts": counts,
            "known_seed_count": len(known_seeds),
            "failure_rate": ratio_or_null(rate),
            "known_coverage": ratio_or_null(coverage)}
    return seal_direction_budget(
        source_wave_ref=source_wave.ref if source_wave else None,
        source_receipts=adopted_source_receipt_refs(source_wave),
        entries=entries, config_identity=config.identity)
```

exclude_confirmed_invalid_executions只按已有明确不合格收据排除越权/实例答案等无效执行；不因任务失败、低分或A5下架而排除。W₀只允许既定的一次Fix导入；其他波不补P对照。ratio_or_null将精确分数序列化为审计用数值或null，决策始终用有理数比较，0.10/0.30边界不依赖浮点舍入。

预算封存文件为`outer/<outer_id>/direction_budget.json`，包含source_wave_ref、分类/合法性收据、配置身份和五Q条目。各方向Agent只得到自己的条目；全表由控制器调度使用。恢复读取原预算，不因source新添索引重算；下一外轮才使用新wave。它不改变3000秒Agent阶段预算，也不额外启动Agent调用。

| 示例（均为12开发seed） | 分配 |
|---|---:|
| P=24,F=0,U=0，已知结局覆盖12seed | 1 |
| P=19,F=5,U=0，覆盖12seed | 3 |
| P=14,F=10,U=0，覆盖12seed | 5 |
| P=0,F=8,U=0，但只来自1seed | 3 |
| P=1,F=1,U=10，或本Q完全未执行 | 3 |

## 9. Critic、离线执行与方向搜索实现

### 9.1 评价对象、交付与冻结边界

每个方向先由 A1 定义一个目标工具，再由 A2 设计评价，最后由 A3 生成实现。五个方向分别拥有自己的工具契约、输入集、critic、评价 epoch 和搜索状态；分数只在同方向同 epoch 内比较。一个方向的 READY 不会替其他方向提前结束。

| 对象 | 必须包含 | 产生与使用 |
|---|---|---|
| A1 工具契约 | 目标功能、Q、输入输出 schema、`prepare_inputs`、`consumer_contract`、局部目标 | A2 评价与 A3 实现的共同约束；A4 按此消费输出 |
| `critic.json` | 声明参考、测量、参数、评分含义、校准、可选 READY、真实效果检查模板 | A2 交付；冻结脚本验收；评价 worker 按声明挂载只读参考 |
| `critic.py` | `evaluate(tool_output, public_case, reference_api)` 与真实效果 `check_effect(effect_context, reference_api)` | 每个目标有脚本判定或明确 unavailable 的模板；宿主隔离求值 |
| `epoch` | 契约、输入准备、实际 case、参考绑定、critic 双文件、参数、READY、依赖的内容身份 | 在 A3 第一次生成候选前冻结；同 epoch 全部实现使用同一条件 |
| `final_evaluation` | 一个工具版本在该 epoch 全部实际 case 上的准确结果引用与汇总 | S1 交付历史 Top3；S2候选验收与S5入池验收；后续真实 trace 精确关联历史 result |

`critic.json` 负责声明和审计，`critic.py` 是唯一的评分实现。不另建一套 JSON 公式解释器，也不让 A3 根据分数改指标。A2 交付中的 `action="ready"` 表示“评价器已提交、等待脚本验收”；搜索出口 `stop_reason="READY"` 表示“工具局部质量达标”，两者必须使用不同字段。

A1 尚未选定目标前，方向包只提供按固定 Q 筛出的历史 36/72 包。目标确定后，脚本从最近三个已提交波次的兼容公开上下文构造输入预览。兼容的 Fix 上下文即使没有可靠局部 Q 也能作为输入来源；它不会因此被贴成该 Q 成功或失败。每方向 12 个开发 seed、每 seed 最多 4 份公开输入，共最多 48 case。A2 读取全部预览，随后脚本只能冻结这份预览中公开输入未变的合法子集；不能在 A2 之后另取新记录补满 48。

### 9.2 数学原子与测量声明

系统提供通用数学原子，A2 决定比较哪些量、从哪里取得参考、如何组合成分数。Q 是工具职责与检索类别，不是指标白名单。感知、导航或操控可以使用相同的距离原子；物理含义由测量及参考声明表达。

| 原子 | 计算与输出 | 必须声明的约束 |
|---|---|---|
| `difference(a, b)` | `a-b` | 相同形状、单位；不隐式广播 |
| `norm(v, p=2)` | 指定轴的向量范数 | 聚合轴、范数阶数 |
| `l2_distance(a, b)` | `sqrt(sum((a-b)**2))`；标量为绝对差 | 相同实体语义、坐标系和单位 |
| `point_to_set_distance(p, S)` | `min(||p-s||₂ for s in S)` | 集合定义、空集合处理 |
| `direction_angle(a, b, directed)` | 有向为 `acos(clip(dot(â,b̂),-1,1))`；无向对点积取绝对值 | 有向／无向；有限非零向量；弧度 |
| `quaternion_angle(q, r, symmetries)` | `2*acos(clip(abs(dot(q̂,r̂)),0,1))`；声明对称时取合法等价旋转最小值 | WXYZ／XYZW、归一化、已验证对称集合 |
| `overlap(A, B)` | 交集、并集、precision、recall、IoU | 同形状布尔集合，空分母规则 |
| `interval_violation(x, lo, hi)` | `max(lo-x,0)+max(x-hi,0)` | `lo<=hi`，逐元素或聚合方式 |
| `membership(x, S)` / `equal(a, b)` | 离散成员／匹配结果 | 正确集合或参考值的来源 |
| `mean/min/max/sum/clip` | 聚合与限幅 | 聚合轴，不悄悄丢弃缺失值 |
| 纯数值组合 | 加权和、单调归一化、逻辑门控 | 公式、权重、常量和异常处理在候选生成前冻结 |

原子实现拒绝非有限输入、未知形状与未声明的广播。`overlap` 的 precision 为交集／预测集，recall 为交集／参考集，IoU 为交集／并集；零分母返回明确的 undefined，不能自动算满分。参考可见且合法预测为空，可预先规定 IoU=0；参考本身不可用则属于参考不可用，不能按候选质量低处理。

A2 允许用纯 Python／NumPy 组合原子，但必须返回所有已声明原始测量和一个有限的 `[0,1]` 分数，越大越好。归一化尺度决定排序曲线，不自动成为任务容差。所有合法候选恰好同分不证明 critic 无效；始终返回常数且不能通过预期评分关系自检的 critic 不得冻结。

### 9.3 参考绑定、L1／L2／L3与 IK

每个参考都绑定到当前 case 的目标实体和采集时刻。最小元数据为 `entity`、`semantic`、`frame`、`unit`、`capture_id`；图像还含 `camera_id` 和图像帧。输出“可见点云 OBB 中心”时，应按同帧可见区域构造该中心，不能拿物体 prim 原点代替；指定目标由输入／任务绑定，不能让候选改成离其输出最近的另一个物体。

| 能力层 | 功能与权限 |
|---|---|
| L1 公开接口 | 公开图像、状态、公开计算及实际执行接口；部署程序只能使用该层允许能力；离线 worker 只挂载满足历史输入一致性的只读计算子集 |
| L2 事实接口 | 同期实体位姿、可见 mask、相机、关节状态／轴／限位、几何与接触等；用于 A1／A2／A3 的授权快照分析、critic 和宿主效果检查 |
| L3 规则／几何辅助 | 几何关系、位姿建议、有限范围的候选检查；分析时可用，评价中只使用已声明且无副作用的能力 |

A1、A2、A3 的查询必须落在各自可见记录或明确供应输入来源的封存快照上；没有快照支持时返回 unavailable。不能查询当前活跃环境，冒充另一个历史时刻。L3 建议不是天然答案，用作评价必须写清假设、范围及校准依据。

工具 worker 和最终程序不挂载私有事实 reader，不读取 critic、READY、宿主效果判定或工作包私有附件来决定动作。Agent 可利用特权信息分析通用方法，但不得把某个 case 的私有真值硬编码进工具。

已核查仓库快照 `85ea7f04868dcc4704ae6f99cf05547e9e16122f` 的 L1 `solve_ik` 是当前状态的只读查询：输入世界坐标 XYZ 和 WXYZ，使用当前状态 warm start 与确定性多起点，返回完整 20D 目标；`include_lift=True` 可联动所选手臂与 joint4，底座固定。它依赖当前 `ctx.motion`，不能直接替历史 case 评分。

历史 IK 使用只读 `evaluate_ik(snapshot, pose, arm, include_lift)`：固定当时根／底座变换、有序完整关节、TCP／法兰与 offset、机器人模型、求解版本、warm start 和随机条件；每候选从同一冻结状态开始。返回 `FOUND`、`NOT_FOUND`、`UNAVAILABLE`；找到解时给出 FK 位姿残差、限位及实际检查范围。有限预算未找到解不证明数学上不可达。

`SnapshotScene.check_candidate_pose` 是目标点／给定 AABB 与场景保守 AABB 的检查；`check_candidate_trajectory` 检查离散 XYZ 点，L3 `_validate_candidate` 复用这些能力。它们不代表历史 IK、全机器人外部碰撞、连续扫掠或抓取稳定性。`privileged_validation.ik_move` 会执行运动，不能当离线只读查询。待实现能力保持 unavailable，不能仅因名称存在就写入可用目录。

### 9.4 最小 JSON 与 Python ABI

下例是“可见几何中心估计”的结构样例。供应阶段必须把 reference profile、目标、坐标、容差及覆盖配置解析成真实可用的值；示例名不是已存在能力的证明。

```json
{
  "action": "ready",
  "target_id": "t_o01_perception",
  "direction_id": "outer_01/perception",
  "critic_file": "critic.py",
  "references": [{
    "id": "R1", "profile": "visible_geometry",
    "entity_binding": "context.target_entity",
    "camera_binding": "context.input_camera",
    "time_binding": "context.input_frame",
    "semantic": "visible_obb_center", "frame": "world", "unit": "m"
  }],
  "measurements": [{
    "id": "center_error", "atom": "l2_distance",
    "prediction_path": ["center_world"], "reference_id": "R1",
    "unit": "m", "better": "lower"
  }],
  "parameters": {"normalization_scale_m": 0.1},
  "score": {
    "range": [0, 1], "better": "higher",
    "description": "clip(1-center_error/normalization_scale_m,0,1)"
  },
  "readiness": {
    "mode": "predicates", "case_quantifier": "all",
    "coverage_profile_ref": "task.visible_center_local_coverage_v1",
    "all": [{
      "measurement": "center_error", "operator": "<=",
      "threshold_ref": "contract.consumer_max_position_error_m"
    }]
  },
  "effect_checkers": [{
    "checker_id": "visible_center_quality.v1", "goal_id": "target_center_quality",
    "goal_kind": "output_quality", "Q": "perception",
    "subject_role": "center_estimate",
    "consumer_contract_id": "center_for_geometry.v1",
    "target_binding": "context.target_entity",
    "checkpoint": "subject_output_available",
    "availability": "available",
    "reference_ids": ["R1"],
    "parameter_bindings": {
      "center_tolerance_m": "contract.consumer_max_position_error_m"
    }
  }]
}
```

`effect_checkers` 是可移植模板：A2 时还没有 A4 的完整程序，因此不填写尚不存在的程序 ID、`call_site` 或具体 consumer 函数。A4 的 `integration_plan` 为每次接线绑定工具版本、目标角色、消费端、scope 和可信检查点；脚本检查其符合冻结模板后，宿主按实际 invocation 生成效果记录。A4 可以选用控制流程，不能改测量含义、目标身份来源、容差和通过条件。

```python
from ours_critic_api import atoms, np, ReferenceUnavailable

def evaluate(tool_output, public_case, reference_api):
    reference = reference_api.resolve("R1")
    if not reference.available:
        raise ReferenceUnavailable("R1")
    error = float(atoms.l2_distance(tool_output["center_world"], reference.value))
    scale = reference_api.parameters["normalization_scale_m"]
    return {
        "measurements": {"center_error": error},
        "score": float(np.clip(1.0 - error / scale, 0.0, 1.0))
    }

def check_effect(effect_context, reference_api):
    if (effect_context.checker_id != "visible_center_quality.v1"
            or effect_context.goal_kind != "output_quality"
            or not effect_context.checkpoint.reached
            or len(effect_context.subjects) != 1):
        return {"status": "unknown", "measurements": {},
                "reason": "No matching completed output-quality context."}
    reference = reference_api.resolve("R1")
    if not reference.available:
        return {"status": "unknown", "measurements": {},
                "reason": "The same-frame reference is unavailable."}
    error = float(atoms.l2_distance(
        effect_context.subjects[0].output["center_world"], reference.value))
    tolerance = reference_api.parameters["center_tolerance_m"]
    return {
        "status": "pass" if error <= tolerance else "fail",
        "measurements": {"center_error": error},
        "reason": "Measured against the frozen consumer tolerance."
    }
```

隔离评价进程内的 `ours_critic_api` 导出 `atoms`、受限 `np` 和 `ReferenceUnavailable`；worker 包装器捕获该异常并保存参考不可用，不把它归成工具算法失败。

`prepare_inputs(public_context)` 对一份上下文只返回一份符合输入 schema 的 `dict`，不得返回输入列表。缺少已声明必需公开字段时抛公共 `InputUnavailable`，脚本记录排除原因；其他程序异常或 schema 错误记录为 A1 交付不合格，不能一律当成数据缺失。脚本枚举不同合法上下文后，再统一去重、按每 seed 最多四份选预览。`run(inputs)` 只接收这一份公开 `dict`，不接收整包或私有引用。

`public_case` 至少含 `case_id`、`canonical_seed_id`、`inputs`、`source_context_ref` 及只读 `context`。宿主从预览已封存的 `source_context_ref` 解析同一 capture 的公开上下文，形成 `public_case.context`；本例必须有 `target_entity`、`input_camera`、`input_frame` 和对应 capture 身份。它们可在来源上下文而不在工具输入 schema 内，但不得由 critic 扫目录、读取另一执行或自行猜值补足。缺少参考绑定所需字段时，冻结前标明确不可用并排除，冻结后区分参考绑定错误（本轮无分并反馈 A3）和参考服务中断（保存现场、不提交本轮）。

离线 JSON 绑定中的 `context.*` 唯一解析到 `public_case.context`；线上同名绑定唯一解析到宿主提供的 `effect_context.public_context`。后者来自 A4 已验收接线在真实 scope 的实际公开上下文，宿主验证实体、capture／相机／时刻与冻结模板一致，不能使用候选自报的同名字段覆盖。私有事实仍只能经该 checker 的 `reference_api` 读取。

`reference_api.resolve(id)` 只解析已声明、已绑定本 case／scope 的参考，返回 `available/value/entity/semantic/frame/unit/capture_id`，图像另含相机与图像帧。`reference_api.parameters` 只读，不能被候选覆盖。契约内容哈希由宿主计算；A2 的 `target_id` 引用已接受目标，不自行分配一个替代目标身份。

效果入口只获得本 checker 的参数和同期证据。对抓取提案，离线可能评价位姿几何，线上 `execution_effect` 则必须等 A4 消费输出完成动作后检查“指定物体实际被持有”；不能把工具函数正常返回当目标达成，也不能用历史动作 after 状态代表新提案的执行后果。

### 9.5 冻结前的脚本校准

进入 A3 前，统一冻结函数依序执行下列检查；不隐含 Agent 调用。

1. 校验文件、JSON schema、`evaluate` 签名、受限依赖、A1 契约和测量声明。
2. 对每份预览解析同源参考，检查实体、语义、时刻、相机、单位、坐标与 helper 可用性。
3. 用系统数值夹具检验原子，用错帧／错单位／错实体／非法值／合法空输出检验行为。
4. 至少验证一组合法输出变化的预期评分关系；系统夹具不足时用 A2 的 `calibration_pairs` 补充。
5. 同输入重复执行，验证确定性；审计参考读取、资源、写入、网络及副作用。
6. 校准 effect 模板；无法可靠监测的目标明确 unavailable／unknown。解析 READY 的真实阈值、来源和覆盖要求。
7. 对完整供应预览逐项校验，仅排除不合法／不适用输入，不修改公开输入、不补包外输入；冻结非空合法子集和全部评价身份。

校准夹具是评价器自检，不占候选名额或 48 个正式 case。Agent 补充夹具放在同一 JSON，不增加第三个必交文件：

```json
{
  "calibration_pairs": [{
    "public_case_ref": "replay_preview/case_s03_01",
    "better_output": {"center_world": [1.0, 0.0, 0.5]},
    "worse_output": {"center_world": [1.2, 0.0, 0.5]},
    "expected_relation": ">",
    "reason": "The supplied fixture reference is [1.0, 0.0, 0.5]."
  }]
}
```

该例只在真实 fixture 确有此参考时有效；`public_case_ref` 必须指向本方向已供应预览，复杂数组可用不可变文件引用。不得改参考迎合 critic。真实候选恰好同分不触发重新设计；校准未通过则记录该方向的评价交付失败，不提交空 Python。

worker 隔离文件、网络、导入与资源。已封存的 epoch 只读；方向仍在继续且 A3 提出修订时，由 A2 重新校准并封存新 epoch。A1 的功能、Q、I/O、输入准备、消费者契约和主要目标固定。

### 9.6 离线执行、错误域与分数

S1 验收并封存 A3 的完整候选，对每个候选执行全部正式 case。每个生成轮至多 5 份新实现、240 条首次评价。每外轮新生成与首次评价上限见 §1.2；修订后的旧候选重评有独立作业身份与数量，不占新的生成轮或候选名额。

候选只执行 `公开输入 → 输出` 的离线计算／提案逻辑，不步进机器人。实际动作和输出消费由 A4 编写的完整程序在 S3 执行。不能离线拆分并可靠评价的目标应 defer，不把“旧轨迹之后任务成功”写成新工具的成绩。

| 结局 | 记录与筛选 |
|---|---|
| 合法低质量或按契约允许的空输出 | 按冻结公式评分，可进入合法排名 |
| 工具异常、非法输出、越权、工具执行上限 | `actual_tool_error`，保存准确错误；实现不进入有效 Top3 |
| critic 执行异常、参考绑定或评分格式错误 | 保留 case、输入、已有输出、异常域与堆栈；该行无分，候选在此 epoch 不具完整排名资格。正常结束该生成轮并给下一 A3 反馈 |
| worker 未启动、存储写失败、作业无法判定是否完成 | 标记系统中断并保存已有事实，当前内轮不提交、不增 inner_used；不自动重试或填零 |
| 模块导入失败，没有开始 case | 保存候选错误摘要，不造 case 行。只要作业正常完成，即使全部实现报错，也提交该内轮 |

全部实际 case 完成、没有工具硬错误、原始测量和分数完整，才能得到 `valid_complete=true`。每 case 和最终聚合分数都以十进制 half-up 量化成百万分制；先用原始 case 分数在 seed 内平均，再对实际不同 seed 等权平均。

```python
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict

def quantize_score(score):
    return int((Decimal(str(score)) * Decimal(1000000)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))

def aggregate_score(rows, frozen_case_ids):
    require_exactly_one_trusted_row_per_case(rows, frozen_case_ids)
    require_complete_no_tool_errors(rows)
    by_seed = defaultdict(list)
    for row in rows:
        by_seed[row.canonical_seed_id].append(Decimal(str(row.score)))
    seed_means = [sum(values) / Decimal(len(values))
                  for values in by_seed.values()]
    score = sum(seed_means) / Decimal(len(seed_means))
    return int((score * Decimal(1000000)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))
```

上述两个 `require_*` 分别检查准确逻辑 case 身份及可信终态、工具错误与有限合法分数；由统一验收包装器捕获失败。多个程序贡献同 seed 的输入不增加 seed 权重。不同 Q／epoch 的分数不相加、不放进同一 Top3。

### 9.7 固定比较参照 U_ref 与四类结果标签

首轮没有强制 f0，也不要求目标功能已经在工具池存在完整实现。A3 可从零生成，`parent_id=null`；后续候选可继承该方向已有实现。`U_ref` 只为提升／下降／持平标签提供固定参照，不是额外仿真基线，也不占五个生成名额。

在最早出现完整合法实现的内轮，待本轮所有已接收候选的必要结局明确、没有基础设施未决后，按“内轮号、该轮提交序号”选择首个全 case 合法、数值完整的实现并冻结 U_ref。不得按最高分或并行完成时间选择。早期没有合法实现就继续寻找；没有 U_ref 时，已有合法评分先保存且 `effect=null`。

```python
def classify_offline_result(row, reference_row):
    if row.actual_tool_error:
        return "error"
    if not row.scored or reference_row is None or not reference_row.scored:
        return None
    delta = row.score_q - reference_row.score_q
    return "improve" if delta > 0 else "regress" if delta < 0 else "tie"
```

比较必须为同 epoch、同 case。U_ref 对自身是 `tie`；U_ref 退出 Top3 不换参照。形成后用已有分数补建比较索引，不重跑工具；父候选差分可另展示，但不替代四类标签。合法 final_evaluation 通常没有工具报错，历史 72 的报错桶可能为空；当前诊断可以包含淘汰工具的实际报错，配额均按可用性补缺。

旧 U_ref 随旧 epoch 保留。§9.9 的修订交付生效时，在新 epoch 按原提交顺序选择首个完整合规版本并重建比较索引。critic／参考／worker 故障不被标成工具 `error`。四类标签不决定 Top3，不决定 READY。

### 9.8 历史Top3、READY与额度耗尽交付

S1 从该方向同 epoch 的全部历史完整合法实现直接排序，得分降序、相同分数按稳定工具版本 ID 升序，取最多三份。必须排除已确认契约无效的版本；提交时先识别与 T_t 完全相同的版本并记为重复，不参与新候选评分、READY 或 Top3；本方向重复引用同一新版本只计一次。不设置 ≤4 的 Agent 审阅短名单，也不让 Agent 重新决定三个保留名额。

```python
def historical_top3(state):
    reports = state.ledger.adopted_reports_by_version()
    valid = [r for r in reports
             if r.epoch_id == state.epoch.id
             and r.valid_complete
             and not state.start_pool.contains_exact_version(r.tool_version_id)
             and not state.invalid_versions.contains(r.tool_version_id)]
    return sorted(valid, key=lambda r: (-r.score_q, r.tool_version_id))[:3]
```

READY 只判断局部质量是否已有充分依据，可提前去真实仿真。A2 依次寻找任务明确标准、A1 `consumer_contract` 的已有输入容差、可验证的几何／可达域界限。消费者契约虽由 A1 描述，阈值必须能追溯供应配置或可校验推导，不能由 Agent 随意写一个容易达标的数字。

标准 Fix 导入从任务目录条目读取 thresholds 与 coverage_profiles。task_12 开门的官方标准为相对完全闭合达到 60°（≥），任务阈值名为 task.door_open_min_deg。各抽屉及炸锅篮沿滑轨相对完全闭合的位置，以任务各自的米数阈值判定。 两份单技能目录为六个关闭任务登记上限（门 10°、抽屉和篮 0.02 m）。组合任务目录登记各自的开、关阈值，组合滑轨还登记横向允许误差 0.02 m。combo_32 分别绑定源抽屉 0.12 m 和目标抽屉 0.16 m。它不提供定位误差容差。

无法给出可信阈值或覆盖配置时用 `readiness.mode="unavailable"`，方向仍可正常搜索。可用 READY 的最小解析结果如下；0.02 只在供应消费者配置真实要求 0.02 米时成立，不是系统默认值。

```json
{
  "mode": "predicates",
  "case_quantifier": "all",
  "predicates": [{
    "measurement": "center_error", "operator": "<=",
    "threshold": {
      "value": 0.02, "unit": "m",
      "source_ref": "contract.consumer_max_position_error_m",
      "source_hash": "HASH_OF_SUPPLIED_CONFIG"
    }
  }],
  "coverage": {
    "required_seed_ids": [1,2,3,4,5,6,7,8,9,10,11,12],
    "min_cases_per_required_seed": 1,
    "required_target_ids": [],
    "source_ref": "task.visible_center_local_coverage_v1",
    "source_hash": "HASH_OF_SUPPLIED_COVERAGE_CONFIG"
  }
}
```

解析器支持 `<=`、`>=`、`==`、有限集合成员 `in`，默认所有谓词都满足；需要任一逻辑时用冻结的 `any` 子组。不执行 JSON 中的任意 Python。unknown、NaN 或必需测量缺失不能通过。需要额外现象覆盖时提供已验收的固定覆盖函数和身份，不仅添加一个自定义名称。

```python
def readiness_passes(top1, epoch):
    cfg = epoch.resolved_readiness
    if cfg.mode == "unavailable" or not top1.valid_complete:
        return False
    if not coverage_passes(cfg.coverage, epoch.cases):
        return False
    for case in epoch.cases:
        row = get_exact_evaluation(epoch, top1.tool_version_id, case.case_id)
        if not row.trusted_scored_without_tool_error:
            return False
        if not frozen_predicates_pass(cfg.predicates, row.measurements):
            return False
    return True
```

覆盖检查要求每个声明 seed 的最低实际 case 数、全部要求实体以及已声明的其他覆盖条件。它只统计冻结的实际输入，不因多轮重复回放而增加覆盖。S1 对当前 Top1 在全部实际 case 上检查，不只测采样出来的 108 条诊断。

正常方向出口只有 `READY` 或 `MAX_ROUNDS`：有依据达标才提前结束；没有连续无改善早退。分配的最后一轮仍未READY时，从本方向所有已用内轮的有效实现选Top3，而非只取最后一轮新工具。有效实现不足三份就交实际数量；没有有效实现交空列表和原因，S2不封存空函数。

### 9.9 搜索、反馈与最终视图伪代码

只有一个入口能修订 critic：上一生成轮已提交、未 READY 且仍有额度，下一编号内轮的 A3 从反馈判断评价器有问题，在提交候选前请求回 A2。请求须引用可见的错误或输入/输出/测量。A2 负责修订参考绑定、测量、评分公式、READY 条件和对应的真实效果 checker；每项改动仍须通过 §9.5 校准。目标功能、公开输入输出、输入准备、消费者语义和主要目标需改变时，留给后续外轮 A1。脚本只按明确的错误域和冻结规则处理事实。

回退只发生在两个上一已完成轮与下一待生成轮之间。同一轮间边界只处理一次 A3 请求；修订完成后回到同一编号的 A3 生成候选，再有质疑可在又一轮实际评价之后提出。修订 A2 无合格交付时记录该方向的评价失败并交空集；基础设施中断另行记录。READY 当场交付，最后一轮结束直接交当前 epoch 的历史 Top3，均不追加 Agent 复核。

修订后的 epoch 对本方向此前所有合规候选重新建立同口径评价，包括此前因旧 critic 无分和未进 Top3 的实现。对同一准确实现和相同公开输入、来源及执行依赖，复用已保存的实际输出，用新 critic 重新打分；新纳入或输入不同的 case 才执行相应离线工具。已有可归责于工具的错误仍保留为该输入的事实。按原候选生成轮/提交序建立新 U_ref，重建四类索引、Top3、READY 测量与最终视图。新行分别引用原输出、原生成轮、新评分作业和新 epoch；旧分数保留供审计。重评不增加 inner_used。

```python
def search_direction(direction, state, config):
    while not state.terminal and state.inner_used < state.inner_cap:
        inner = state.inner_used + 1
        packet = state.current_packet()
        may_request = state.inner_used > 0 and not state.revised_before(inner)
        delivery = run_A3(packet, inner, allow_revision_request=may_request)
        if delivery.action == "request_critic_revision":
            require(may_request, "INVALID_REVISION_BOUNDARY")
            revised = run_A2_revision(direction.contract, state.preview, delivery)
            if not revised.accepted:
                return finish_direction(state, "CRITIC_REVISION_FAILED")
            state.bind_revision_and_rescore_prior_candidates_once(inner, revised)
            continue  # 同一 inner，以新 epoch 的反馈回到 A3
        if delivery.failed_without_acceptable_units:
            state.commit_rejected_submission(inner, delivery.reason)
            continue  # 记录原件及本轮编号，不执行空 case 作业
        units = accept_complete_units(delivery, maximum=config.max_new_tools_per_inner)
        facts = S1_evaluate_all_frozen_cases(state.epoch, record_and_filter_duplicates(units, state))
        persist_facts_before_adoption(state, inner, facts)
        if facts.infrastructure_interrupted:
            raise ControlStop(facts.job_ref)
        # 普通工具/critic 代码错误也是作业的可信终态；阶段无分时仍可继续。
        state.commit_inner_and_current_feedback_once(inner, facts)
        top = historical_top3(state)
        if top and readiness_passes(top[0], state.epoch):
            return finish_direction(state, "READY")
        if state.inner_used == state.inner_cap:
            return finish_direction(state, "MAX_ROUNDS")
    return state
```

提交内轮时原子记录已用轮数、当前 epoch 的 U_ref、标签、Top3 及反馈索引。修订请求/交付、重评与生成作业按身份封存；断点只用于接回已有状态。普通 A3 整份交付失败照计当前内轮，保存原因和此前排名。下一编号的 A3 可读取拒收原因；额度耗尽时交当前 epoch 已完成评分的历史版本。修订失败不得拿已经质疑且未完成重评的旧视图作新交付。

当前 108 条诊断从上一已完成内轮优先取四类各 27、类内工具版本均衡；只在总量不足时补更早同方向同 epoch 内轮。每次替换一份，不把历轮 108 明细拼接。另供截至上轮全部候选汇总（正常最多5b_Q份，绝对不超过25份）、Top3 源码和最多 3×48 行逐 case 数值；未入选详细附件不能通过汇总或 parent 引用绕过可见范围。完整排名使用全部评价，不使用抽样诊断重算。

方向结束后对每个保留工具生成最终视图：

```python
def publish_direction_tools(state):
    if state.stop_reason == "CRITIC_REVISION_FAILED":
        return seal_direction_handoff([], [], state.stop_reason)
    retained = historical_top3(state)
    final_views = []
    for tool in retained:
        rows = []
        for case in state.epoch.cases:
            row = get_exact_evaluation(state.epoch, tool.tool_version_id, case.case_id)
            require(row is not None, "MISSING_ADOPTED_RESULT")
            require_exact_identity_trusted_terminal_and_valid_score(row)
            rows.append(row)
        require_score_receipt_matches(rows, tool, state.epoch)
        final_views.append(seal_final_evaluation(tool, rows))
    return seal_direction_handoff(retained, final_views, state.stop_reason)
```

最终视图保留全部正式 case 的准确行及原始输出、评分、U_ref、原生成轮和评价批次。封存时结构性缺失触发中断，不能为发布悄悄重跑。

S2 核对工具版本/契约/依赖与当前 epoch 的完整合法分数、真实 checker 身份和 final_view 后封存 C_t。S5 是否发布该生成版本由 A5 提案和软件/权限验收决定。原生 L1 无离线视图时显式记录 null。

淘汰实现、错误和旧版本原件继续保存；它们可用于本方向后续内轮诊断。历史 trace 只通过实际调用的准确版本连接最终视图；最近三波限制 trace 的检索入口，准确绑定允许引用更旧 epoch 的视图，但只展开被选入的至多 72 条历史 result，不开放整批旧记录。五方向正常最多交付 15 个候选工具与最多 720 行最终 case 数值，没有跨方向总分排名。

## 10. Agent Prompt 与最小交付样例

### 10.1 Prompt 文件与注入规则

工作包中的 selection_name 在本阶段有效。A2 可引用 case_01，A3 可引用 case_01、diagnostics_01 等当前证据，A4/A5 通过 candidate_01、pool_tool_01 等选择版本。A5 使用包中列明的 trace_01、result_01 等名字引用可见历史。宿主负责解析、校验、计算并归档准确身份。

每个逻辑阶段使用一个公共前缀和一个角色 Prompt。控制器提供 `stage_context.json`、准确路径、固定 IDs、允许读取的工作包版本与能力目录；不把整份方法文档拼进每次模型请求。Prompt 的任务约束使用英文，简短理由和证据说明可使用中文或英文。

| 文件 | 使用者 | 必交根文件 |
|---|---|---|
| `common.md` | 所有 Agent 阶段 | 由控制器注入；Agent 不重复输出 |
| `target_define.md` | 每个 Q 的 A1 | `target.json`，或合法 `defer` |
| `critic_prepare.md` | 每个目标的 A2 | `critic.json`、`critic.py`，或合法 `defer` |
| `inner_propose.md` | 每个内轮的 A3 | `submit.json` 与零至五个完整候选，或在允许的轮间边界交 critic 修订请求 |
| `program_compose.md` | 每个外轮的 A4 | `programs.json`、完整程序、部署/效果接线/覆盖清单 |
| `pool_maintain.md` | 每个真实wave后的A5 | `pool_update.json`及工具卡补丁 |

能力目录、数学原子目录、当前输入/输出 schema、参考能力和任务容差作为有标题的只读附件。缺失能力必须明确显示 unavailable，不能靠 Prompt 中列出名字就当作接口已经实现。所有样例的 ID、路径和引用均由实际供应对象替换，Agent 不得编造池版本、已完成评分或读取回执。

A5使用S4完成后重新构造的H_g_post和全量执行统计摘要，细节见本章pool_maintain.md。

阶段允许范围：

- A1：本 Q 的起点工具池视图、`H_d.history`、当前任务公开说明；此时目标尚未冻结，输入预览和当前内轮反馈为空。
- A2：同一方向历史、已验收目标、全部已授权预览与来源窗口、评价能力。首次无内轮反馈；修订时另供前版 critic 和该请求引用的受控诊断。
- A3：固定历史、固定 case/critic、最新一份当前诊断、候选汇总和 Top3 材料；不开放旧版本反馈的额外明细。
- A4：T_t目录、C_t全部候选源码/契约、H_g_pre、P/完整成绩及脚本执行统计摘要。可按准确工具 ID 打开当前池的旧工具源码及其公开依赖；这不扩大历史记录的可见范围。
- A5：H_g_post、T_t与C_t、当前P依赖、维护请求和固定执行统计摘要；详细原件仅限H_g_post允许名单，使用§7的维护操作格式。

A1/A2/A3 可以使用阶段允许名单内历史快照的授权 L2/L3 分析服务。A4/A5不获得私有事实reader；候选工具及部署程序始终只能使用公开输入与许可的公开依赖。

### 10.2 公共前缀：common.md

```text
TASK
Complete only the current stage and write its complete deliverable units.
The controller owns experiments, scoring, selection, IDs and publication.

READ
Use only the supplied immutable stage_context and its allowed records/services.
Start with the task and stage_interface in inputs/stage_context.json. Choose
the supplied records that help with your decision. Use Python to extract the
relevant fields, calls or observations before printing them into the conversation.
For a detailed claim, inspect the supporting record. The optional read_evidence.read
helper logs whole-object reads for names in inputs/read_plan.json.
References do not grant access to an entire parent directory, wave or old packet.

DO
Cite the supplied evidence IDs supporting your decision. Describe only the evidence you inspected.
Treat the supplied working package as an index, not archive-wide permission.
Use authorized object reads only; shell/code tools obey the same stage view.
For A1/A2/A3, use only this Q's current H_d version and frozen inner_cap.
Do not open another Q package, old feedback details or alter the round cap.
Inspect success/failure entries by exact invocation, tool version and goal.
Q is an index of a goal outcome. Design Q or the last timeout location is not
a proved failure cause. A failed local goal is not automatically a root cause.
Authorized snapshot queries must use the supplied entity, capture and time.

DELIVER
Write the required root JSON and complete referenced files under submission/.
Use UTF-8 JSON without Markdown fences. Do not overwrite accepted/frozen files.
Prefer a complete valid subset over many incomplete units. Explain genuine gaps.

STOP
Stop after saving the requested units. Do not run a new experiment, open an
unselected archive, redesign another stage, or append speculative future work.

Paths in the packet are relative to inputs/. For an authorized snapshot read
snapshots/<execution>/<capture>/facts.json. Import SnapshotScene from inputs/snapshot.py
with phase="after". inputs/l3.py contains the human-authored rules for these snapshots.
For historical IK use the selected capture’s ik/historical_ik.py and its model files, with the historical_ik field from the selected facts.json phase. evaluate_ik accepts a world position_world and quaternion_wxyz_world, optional local offset_translation, arm and include_lift. Missing facts are unavailable. Replay inputs and case windows
are self-contained. On disk the host stores arrays losslessly. At runtime helpers get decoded NumPy
arrays and native Python dictionaries/lists. A recorded box has numeric fields
center, R, extent and color. A recorded cloud has points, colors and normals.
Use those fields directly. The host handles encoding, checksums and version pinning.
Read stage_interface in stage_context for the exact import and call restrictions.
```

Agent 可直接解析授权文件、读取片段或使用 read_evidence.read。使用该阅读器时宿主核验整件回执；直接打开或缺少回执的对象归入 unconfirmed。交付按原有内容与证据引用规则验收，读取覆盖率不参加验收。`evidence_ids` 只列支撑关键选择的记录。

### 10.3 A1：target_define.md

每个固定 Q 独立调用一次 A1，定义本外轮在该 Q 上要优化的一个目标工具。五个 A1 读取同一个起点池快照的相应视图，不读取其他 Q 在本外轮尚未发布的新工具。目标可以从已有工具改造、拆分、合并或从零建立；来源关系不要求提前有一个 f0。

```text
TASK
Define one useful target tool for the supplied fixed direction Q.
Do not write a full task program and do not generate candidate implementations.

READ
Use this Q's start-of-wave pool and applicable pending maintenance requests. Inspect H_d.history entries that inform your target.
For the oldest applicable request, report adoption, revision or task-inapplicability; do not add another target slot.
History is at most 36 traces and 72 linked results in total. Use matched calls
to inspect actual local success, failure and unknown outcomes. An empty Q history
is legal. Authorized L2/L3 analysis is limited to supplied snapshot sources.

DO
Choose a concrete task-relevant function whose public input and output can be
evaluated offline. Consider reusing, adapting, splitting or merging supplied
tools, or starting a new implementation. State the useful functional change.
Use execution evidence to choose the objective; do not optimize only the first
observed failure. Do not invent an optimization just to fill the direction.
Define input/output schemas, pure prepare_inputs(public_context), output semantics,
a portable consumer_contract and one or more named local goals.
Declare nonempty primary_goal_ids from local_goals before candidates exist.
A5 must report the observed outcome of these goals, including unknown or unobserved.
Suggest a concise Q-local subclass only as a retrieval hint; do not change Q.
Write the goal in your own words. goal_kind only selects how to check it:
output_quality checks the tool's return at subject_output_available;
execution_effect checks an effect after the consumer's actual operation.
Use consumer_completed or after_<bare public API name> for execution_effect.
target_binding names exactly one available subject field, e.g. context.target_entity.
Each goal has one Q, subject_role (or subject_roles) and a checkpoint.
Each public context is one saved call: operation, args, kwargs, observation,
capture_id and, where measured, target_entity, input_camera and input_frame.
operation is the bare public function name, e.g. "get_object_pose".
input_frame is an integer camera frame number, e.g. 2, paired with input_camera.
The spatial coordinate system of world_points is world, independent of that frame number.
get_object_pose observation is [center, quaternion_wxyz, extent, world_points, box]
or five None values. Other API results keep their declared structure. Use
context_operations to list just the source operations that your preparer accepts.
Use 'from ours_public_api import InputUnavailable'. Fixtures are examples of the
prepared input matching input_schema; use the selection_name for generated dependencies.
List a native read dependency only when the target truly uses it. Offline, the
recorded operation and arguments must match at this case's capture.
Keep the requested direction Q. Do not bind to a future program or call_site.
prepare_inputs returns exactly one input dictionary for one supplied context.
If a required public field is unavailable, raise the supplied public
InputUnavailable(reason); do not return None or a list. Other code/contract
errors must be reported as delivery errors.
prepare_inputs may transform supplied public context only. It cannot obtain new
observations, advance simulation, query private facts or hardcode instance truth.
Declare required fields, coordinate frames, units and unavailable inputs.
The later program author must be able to use the tool through this contract.
Consumer tolerances must cite supplied task/consumer requirements, not arbitrary
numbers selected to make an offline score look good.

DELIVER
Write target.json, input/output schemas, prepare_inputs.py and public fixtures.
Include exact source tool IDs when applicable; an empty source list is legal.
Submit action="defer" with a concrete reason when no valid target can be defined.

STOP
Do not write critic.py, candidate tools, a shared skeleton or a complete policy.
```

`target.json` 的最小有效示例：

```json
{
  "action": "define",
  "target_id": "t_o01_perception",
  "direction_id": "outer_01/perception",
  "primary_Q": "perception",
  "tool_key": "target_center_estimator",
  "Q": ["perception"],
  "objective": "Estimate the specified target's visible geometry center from public points.",
  "source_tool_version_ids": [],
  "input_schema": "schemas/input.json",
  "output_schema": "schemas/output.json",
  "prepare_inputs": "prepare_inputs.prepare_inputs",
  "public_dependencies": [],
  "consumer_contract": {
    "consumer_contract_id": "center_for_geometry.v1",
    "required_output_paths": ["center_world"],
    "meaning": "Use the specified target center in subsequent public geometry decisions.",
    "frame": "world",
    "unit": "m",
    "tolerance_refs": ["contract.consumer_max_position_error_m"]
  },
  "primary_goal_ids": ["target_center_quality"],
  "subcategory_hint": "perception/object_localization",
  "maintenance_request_dispositions": [],
  "local_goals": [{
    "goal_id": "target_center_quality",
    "goal_kind": "output_quality",
    "subject_role": "center_estimate",
    "Q": "perception",
    "target_binding": "context.target_entity",
    "checkpoint": "subject_output_available"
  }],
  "fixtures": ["fixtures/public_center_input.json"],
  "evidence_ids": ["trace_o00_s03"],
  "rationale": "Incorrect geometry input was observed before a target-relative decision."
}
```

本样例假定 `contract.consumer_max_position_error_m` 确实存在于供应配置。不存在时删除该容差引用，不编造数值；A2 可以正常设计排序指标，同时把需要该容差的 READY/真实效果判据设为 unavailable。

对应公开 schema 的最小形态如下。实际运行中的数组大小和 codec 由契约固定，不允许各候选自行解释同名字段。

```json
{
  "$id": "PointsWorldInput.v1",
  "type": "object",
  "required": ["points_world", "target_entity", "capture_id"],
  "additionalProperties": false,
  "properties": {
    "points_world": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "array",
        "minItems": 3,
        "maxItems": 3,
        "items": {"type": "number"}
      }
    },
    "target_entity": {"type": "string"},
    "capture_id": {"type": "string"}
  }
}
```

```json
{
  "$id": "TargetCenterOutput.v1",
  "type": "object",
  "required": ["center_world"],
  "additionalProperties": false,
  "properties": {
    "center_world": {
      "type": "array",
      "minItems": 3,
      "maxItems": 3,
      "items": {"type": "number"}
    }
  }
}
```

可复用工具中的公开fixture必须包含符合输入schema的明确标记的合成公开数据或不含实例答案的规范化/局部坐标数据；它验证接口，不冒充实验 trace。`prepare_inputs(public_context)` 文件应给出实际函数，成功时返回一份符合 schema 的dict；缺必需公开字段时抛公共 `InputUnavailable(reason)`，由脚本明确排除该context。源码、契约或字段接线错误记为 A1 交付失败，不能悄悄当成数据少。点集输入不必重复图像元数据，但预览来源清单必须提供该 capture 对应的相机和图像帧；本例的参考绑定只有在这些来源字段实际供应并校验一致时才可用。真实任务context可用于本外轮smoke，但留在受控实验夹具中，不复制为共享工具的固定答案示例。

合法 defer 的根文件：

```json
{
  "action": "defer",
  "target_id": "t_o01_perception",
  "direction_id": "outer_01/perception",
  "reason": "No supplied public context supports a task-relevant replayable input contract."
}
```

### 10.4 A2：critic_prepare.md

A1 交付被接受后，脚本从独立兼容公开上下文准备输入预览。它可以使用未被历史36条选中的兼容上下文，但必须在 A2 前显式供应完整预览和必要来源窗口。A2 不自己从全库挑更多输入。

```text
TASK
Define the evaluator for this accepted target. On a revision request, read the prior critic and the cited evidence, then submit a complete replacement evaluator for the same A1 contract.

READ
Use the frozen target contract, prepare_inputs and public schemas. Inspect
history, preview cases and their source windows as needed to design the evaluator.
Use the supplied atom catalog, reference profiles, task tolerances and authorized
snapshot L2/L3 services. Initial preparation has no inner feedback. For a revision, inspect only the supplied request and its authorized evidence.
Only an unchanged legal subset of this exact preview may become frozen cases.

DO
Choose mathematical atoms and state exactly which output quantity is compared
with which reference. Bind entity, semantic anchor, frame, unit, capture and camera.
Q is a retrieval category, not a metric whitelist. Atoms may be composed.
Available atoms include difference, norm, L2 distance, point-to-set distance,
direction/quaternion angle, overlap, interval violation, membership/equality,
aggregation, clipping and pure numerical composition. Use only available entries.
Declare atom arguments in measurements/parameters and use the same explicit
arguments in Python: axes, norm order p, directedness, quaternion order/symmetry,
and empty-set/zero-denominator handling whenever applicable.
Return raw measurements plus one finite score in [0,1], higher is better.
Freeze scales, weights, missing-data rules and reference bindings before search.

Write critic.json and critic.py. Python exports
evaluate(tool_output, public_case, reference_api) and is the scoring implementation.
Declare portable effect_checkers for the accepted local goals using subject_role,
consumer_contract_id, target_binding and checkpoint. Do not invent a future
program call_site or consumer function. A later integration plan binds those.
Separate output quality from the physical effect after the consumer executes.
An old action's after-state is not the outcome of a new offline proposal.

For early READY, use an official task requirement, a supplied consumer tolerance,
or a checkable derived geometric bound. Cite its source and required coverage.
A normalization scale is not an acceptance tolerance. Without a supported bound,
set readiness.mode="unavailable" and continue ordinary ranked search.
Supply at least one strict calibration pair in critic.json. public_case_ref is
the supplied case_ref, for example "case_01". expected_relation is exactly ">"
or "<" for a strict pair; equal controls may use "==". Each pair declares public_case_ref, better_output, worse_output,
expected_relation and reason. Use valid outputs from a supplied public case;
do not change the reference. Candidate ties alone do not invalidate an evaluator.
Use unknown for unavailable real-effect evidence; do not label it a tool failure.

DELIVER
Write critic.json, critic.py and any declared calibration files. Submit
action="defer" with a concrete reason if no valid offline evaluator is available.

STOP
Do not generate tools, change target semantics, fetch unlisted records or begin
simulation. action="ready" means submitted for calibration, not search READY.
```

下面示例与 A1 的 `target_center_estimator` 使用同一输入、输出和目标。它假定供应了同帧可见几何参考、真实消费者容差以及相应覆盖配置；缺失项按 §9 的 unavailable 规则处理。

```json
{
  "action": "ready",
  "target_id": "t_o01_perception",
  "critic_file": "critic.py",
  "calibration_pairs": [{
    "public_case_ref": "case_01",
    "better_output": {"center_world": [0.0, 0.0, 0.0]},
    "worse_output": {"center_world": [1.0, 0.0, 0.0]},
    "expected_relation": ">",
    "reason": "Replace both example outputs with legal values for the selected case."
  }],
  "references": [{
    "id": "R1",
    "profile": "visible_geometry",
    "entity_binding": "context.target_entity",
    "camera_binding": "context.input_camera",
    "time_binding": "context.input_frame",
    "semantic": "visible_obb_center",
    "frame": "world",
    "unit": "m"
  }],
  "measurements": [{
    "id": "center_error",
    "atom": "l2_distance",
    "prediction_path": ["center_world"],
    "reference_id": "R1",
    "unit": "m",
    "better": "lower"
  }],
  "parameters": {"normalization_scale_m": 0.1},
  "score": {
    "range": [0, 1],
    "better": "higher",
    "description": "clip(1-center_error/normalization_scale_m,0,1)"
  },
  "readiness": {
    "mode": "predicates",
    "case_quantifier": "all",
    "coverage_profile_ref": "task.visible_center_local_coverage_v1",
    "all": [{
      "measurement": "center_error",
      "operator": "<=",
      "threshold_ref": "contract.consumer_max_position_error_m"
    }]
  },
  "effect_checkers": [{
    "checker_id": "visible_center_quality.v1",
    "goal_id": "target_center_quality",
    "goal_kind": "output_quality",
    "subject_role": "center_estimate",
    "consumer_contract_id": "center_for_geometry.v1",
    "Q": "perception",
    "target_binding": "context.target_entity",
    "checkpoint": "subject_output_available",
    "availability": "available",
    "reference_ids": ["R1"],
    "parameter_bindings": {
      "center_tolerance_m": "contract.consumer_max_position_error_m"
    }
  }]
}
```

```python
from ours_critic_api import atoms, ReferenceUnavailable


def _error(output, reference_api):
    reference = reference_api.resolve("R1")
    if not reference.available:
        raise ReferenceUnavailable("R1")
    return float(atoms.l2_distance(output["center_world"], reference.value))


def evaluate(tool_output, public_case, reference_api):
    error = _error(tool_output, reference_api)
    scale = reference_api.parameters["normalization_scale_m"]
    score = max(0.0, min(1.0, 1.0 - error / scale))
    return {"measurements": {"center_error": error}, "score": score}


def check_effect(effect_context, reference_api):
    if (
        effect_context.checker_id != "visible_center_quality.v1"
        or effect_context.goal_kind != "output_quality"
        or not effect_context.checkpoint.reached
        or len(effect_context.subjects) != 1
    ):
        return {
            "status": "unknown",
            "measurements": {},
            "reason": "No matching completed quality-check context.",
        }
    reference = reference_api.resolve("R1")
    if not reference.available:
        return {
            "status": "unknown",
            "measurements": {},
            "reason": "The same-input-frame reference is unavailable.",
        }
    error = _error(effect_context.subjects[0].output, reference_api)
    tolerance = reference_api.parameters["center_tolerance_m"]
    return {
        "status": "pass" if error <= tolerance else "fail",
        "measurements": {"center_error": error},
        "reason": "Actual output checked against the frozen tolerance.",
    }
```

`ours_critic_api` 是需要实现并验收的评分接口；本示例不是可直接导入任意现有项目的已存在模块。异常由统一评价包装器分类，缺参考不伪装为候选的低分/报错。示例的0.1米只影响排序曲线；READY和在线判定的容差必须从供应契约解析。

### 10.5 A3：inner_propose.md

```text
TASK
Each candidate card accepts only the fields and limits in stage_interface.tool_card.
For a small draft, name, purpose and method_steps suffice.
Generate up to five complete implementations for this one frozen target.

READ
Use the current target contract, prepare_inputs and frozen critic. Choose
supporting cases and diagnostics from the supplied history, current feedback,
candidate summaries and retained Top3 materials.
Detailed current diagnostics total at most 108 results, not 108 per old round.
Do not open old feedback versions or unselected detailed attachments.
Authorized L2/L3 analysis is restricted to supplied snapshots and cases.

DO
Use concrete output/measurement failures to form computational hypotheses.
At a continuing round boundary with allow_revision_request=true, you may submit
action="request_critic_revision" with reason and evidence_ids in submit.json,
before generating candidates. Identify the evaluator defect for A2. A low score
alone does not require a revision. Only A2 writes a replacement critic.
When re-entering the same round after revision, use the new epoch and rescored
history to propose candidates. READY and the final round have no review call.
You may improve a supplied parent or start afresh with parent_id=null.
Different names are not different mechanisms. Explain a meaningful change in
representation, estimation, filtering, search, ranking, parameters or decision.
Parameter tuning is allowed when justified, but does not create a new target.
Every run(inputs) must use the fixed public contract and allowed dependencies.
Do not import private readers, stored answers, critic scores or instance truth.
Do not change input preparation, the consumer contract, cases, target, critic,
weights, references, comparison reference or READY conditions.
Do not use another Q's unpublished new tools from this wave.

DELIVER
Write submit.json and complete candidate folders, each with tool.py,
candidate.json and a bounded tool_card.json draft describing its actual method,
parameter sources and limitations. A tool exports run(inputs) and satisfies
the output schema.
Use an empty candidates list plus a concrete reason if no proposal is supported.

STOP
Do not self-declare READY or stop because earlier scores did not improve.
The controller checks READY and the frozen 1/3/5-round cap and retains historical Top3.
Stop after saving the complete units; do not run your own unbounded search.
```

轮间请求和候选提交使用同一根文件，两种 action 互斥。请求例：

```json
{"action":"request_critic_revision","target_id":"t_o01_perception","reason":"The reference and prediction use different frames.","evidence_ids":["diagnostics_01"]}
```

正常候选提交的 `submit.json`：

```json
{
  "action": "propose",
  "target_id": "t_o01_perception",
  "candidates": ["candidate_01"]
}
```

`candidate_01/candidate.json`：

```json
{
  "target_id": "t_o01_perception",
  "parent_id": null,
  "Q": ["perception"],
  "tool_file": "tool.py",
  "card_file": "tool_card.json",
  "entry": "run",
  "public_dependencies": [],
  "change": "Reject isolated public point components before estimating the center.",
  "evidence_ids": ["case_s03_02", "result_t01_i01_c02_k07"],
  "expected_effect": "Reduce center error caused by a nearby disconnected distractor."
}
```

每候选另交tool_card.json草稿：method_steps、参数来源和适用限制按§7工具卡字段长度填写，与代码一致；无任务坐标/seed答案。

候选文件必须是真实完整代码，不是 diff、伪代码或“后续补充”的占位文件。`parent_id` 只说明源码谱系，不继承旧分数；控制器按实际源码/依赖身份分配工具版本 ID。少于五份是合法交付；完整空列表及理由占用一内轮。相同内容改名不成为额外候选。

### 10.6 A4：program_compose.md

A4 在 S2 后读取 T_t 与 C_t 并自由编写最多八份完整程序。程序内可以直接实现感知、规划或操控逻辑。选择注册工具时遵守其冻结契约，只对实际选用的调用路径进行构建验收。

```text
TASK
Write up to eight complete executable task programs using public observations and APIs.
Review the new candidates first. When one fits a real task step, try it in a
program and use its output meaningfully. Select any subset, including none.
You may freely implement policy logic and local helpers. They belong to the
program and receive no tool ID, tool card or automatic catalog registration.
Use submission-local program_name. The host computes program_id after validation;
do not assign its content identity or hash yourself.

READ
Use the current P, development scores and the T_t and C_t catalogs. Inspect
candidate contracts, source, and H_g_pre traces/results relevant to your program.
Open exact old tool IDs as needed through the authorized pool view.
This does not grant access to unselected trace/result archives or private facts.

DO
Design complete control logic from public observations and the supplied task. Use only APIs permitted for this task, including through transitive dependencies.
Combine new and old tools when useful. Alternative implementations of one
function may be used in different programs. Do not assume a fixed execution
order or enumerate bindings into a shared skeleton.
Use the accepted prepare_inputs function and actual consumer implementation.
Return and consume exact runtime invocation references, not guessed timestamps.
Open runtime.effect_scope(scope_key=..., public_context=context) as scope.
Call runtime.call_tool(tool_version_id=..., inputs=..., call_site=..., scope=scope),
then runtime.consume(consumer_binding=..., output=..., public_context=context,
uses=[invocation], scope=scope). The host resolves frozen target_binding from
public_context; candidate output does not select an easier target.
Bind each portable effect template to real call_site, scope, subject role,
consumer, target source and checkpoint in integration_plan.json.
Open an effect scope before its subject tool; give repeated attempts new scopes.
Output quality is checked at its declared output checkpoint; execution effects
wait for the actual consumer. Do not change frozen goals or tolerances.
Use public inputs/APIs only. Do not mount critic, packets or private readers in
the deployable program, and do not branch on host pass/fail or critic results.

Report the candidates actually selected in coverage_map.json. For each selected
binding, supply a reachable call, a real consumer and a public-input smoke
fixture. A discarded output does not establish use. The host separately records
unselected and unreached candidates. Do not add calls solely for coverage.

DELIVER
Write programs.json, each complete policy.py and its declared public helpers,
deployment_manifest.json, integration_plan.json, coverage_map.json and fixtures.
Choose a supplied selection_name (e.g. candidate_01 or pool_tool_01). Bind it
once to a local binding_id, then use that binding_id in Python. The host supplies
pool, candidate, artifact, epoch, checker and final-evaluation identities.
Use public.<function>(...) directly. Python source may use only the published
imports and calls. Local helpers can take public as an argument.

STOP
Do not run the real development matrix or choose P. The controller validates,
freezes, executes and selects. Report uncertain runtime reachability honestly.
```

下例中 A4 选用了 `candidate_01`。即使 C_t 中还有其他候选，程序也只声明实际选用的版本；全部未选时两个数组均可为空。

`programs.json`：

```json
{
  "action": "submit",
  "programs": [{
    "program_name": "program_01",
    "policy_file": "program_01/policy.py",
    "entry": "run_task",
    "fixtures": ["program_01/fixtures/center_path.json"]
  }],
  "deployment_manifest": "deployment_manifest.json",
  "integration_plan": "integration_plan.json",
  "coverage_map": "coverage_map.json",
  "evidence_ids": ["trace_o00_s03"]
}
```

`deployment_manifest.json`（`submission/`内的待验收声明）：

```json
{
  "programs": [{
    "program_name": "program_01",
    "tool_bindings": [{
      "binding_id": "center_main",
      "tool_key": "target_center_estimator",
      "tool_version_id": "candidate_01"
    }]
  }]
}
```

`integration_plan.json`：

```json
{
  "programs": [{
    "program_name": "program_01",
    "sites": [{
      "call_site": "target.center_estimate",
      "binding_id": "center_main",
      "subject_role": "center_estimate",
      "prepare_inputs": "prepare_inputs.prepare_inputs",
      "public_context_builder": "program_01.policy.make_center_context",
      "consumer": "program_01.policy.consume_center",
      "consumer_contract_id": "center_for_geometry.v1",
      "scope_key": "center_attempt",
      "goal_bindings": [{
        "goal_id": "target_center_quality",
        "checker_id": "visible_center_quality.v1",
        "target_binding": "context.target_entity",
        "checkpoint": "subject_output_available"
      }]
    }]
  }]
}
```

`coverage_map.json`：

```json
{
  "selected_candidate_tool_version_ids": ["candidate_01"],
  "coverage": [{
    "tool_version_id": "candidate_01",
    "program_name": "program_01",
    "call_site": "target.center_estimate",
    "fixture_ref": "program_01/fixtures/center_path.json",
    "use": "Consume the estimated center in target-relative task geometry."
  }]
}
```

`program_name`是提交内局部名，跨四份A4清单准确互联；脚本验收源码、依赖、入口和接线后计算真实`program_id`。`entry="run_task"`由对应`policy_file`加载，不能再混写成另一套模块路径规则。A4提交的deployment声明不是执行入口；宿主重新解析、检查覆盖与smoke并封存外轮根目录的最终`deployment_manifest.json`，S3只读取后者。

`scope_key` 是程序接线中的声明名，不是一次真实执行的 scope ID；后者由宿主在每次进入范围时生成。效果目标由宿主按冻结的`target_binding`从传入`public_context`解析。fixture 必须调用程序实际上下文准备、工具和消费路径，不另写一段看似等价的测试实现。非动作 smoke 只验证公开参数/分支和消费接线，不替程序提前跑真实物理任务。

每条演化工具绑定携带准确评分 epoch 和最终评价视图引用。一个旧池工具可以指向较早 epoch 的精确视图；该引用只开放相关结果，不开放整个旧波原件。不得因为工具本轮又被使用就复制旧视图、刷新其年龄或伪造一次新离线执行。

构建前检查实际代码与部署绑定及所选接线清单一致。运行时只登记真实到达的调用；名义选用、未到达、未选择分别保留，不因此新增 seed 或拒绝其他程序。没有任何可构建的完整程序时记录 PROGRAM_BUILD_BLOCKED，保留原 P、T_t 和 C_t，在下一编号外轮继续。此轮不产生真实 wave。

### 10.7 A5 Prompt：pool_maintain.md

```text
TASK
Maintain the reusable tool catalog after the supplied real execution wave.
Return one bounded pool_update.json proposal. Do not write an essay.
This catalog is the persistent skill library reused by later development tasks.

READ
Use the active catalog, candidate bundle, pinned P dependencies and host
execution_stats summaries. Inspect H_g_post records that support your maintenance decisions.
H_g_post already includes the latest committed real wave. Its selected 36/72
records do not replace the host statistics computed from all trusted calls.
Evidence references do not grant access to an unselected record archive.

DO
Choose useful additions, retirements, metadata revisions and catalog grouping.
Create a Q-local subclass only when it improves retrieval; reuse existing names.
taxonomy lists the registered subclass IDs. An unregistered A3 hint leaves an added
tool unclassified unless you explicitly create and assign that class in this proposal.
Keep Q fixed to the supplied five classes. Subclasses never reroute rebuffer.
Inspect exact tool versions, invocations, goals and measured outcomes.
Distinguish pass, fail, unknown, unexecuted tools and joint effects.
Use host counts, measurements and frozen-check conditions as immutable facts.
The script does not explain causes. Infer why a tool may succeed or fail from
the newly supplied traces, its actual code and measured effects; label causal
interpretations as hypotheses and report missing evidence honestly.
Revise concise applicability, limitations and assessment.analyses for versions
with relevant new evidence. Keep at most three current notes, each no more than
240 characters, two sentences and four evidence references. Replace compact
current notes instead of appending a growing report. Do not invent a reason for
unobserved tools. Preserve task-use evidence in references and usage history.

Describe public inputs/outputs, the actual algorithm, object-relative conventions,
reusable grasp/orientation candidates, approach distances and applicable limits.
Object-specific tools are allowed. Task/seed-specific world coordinates, private
poses, answer tables and copied successful instance trajectories are forbidden.
A decimal constant is not automatically leakage; declare its source and role.

You may publish an exact generated version with accepted source, contract,
dependencies and complete offline evaluation even if it has zero calls, only
unknown outcomes, partial primary-goal evidence or observed failures. State why
it is useful to keep and what is known. Show attempted and known counts with
the display rate. Joint evidence supports only the declared combination.
Keep every initial API locked. Apply catalog edits only to generated tools.
For modify/merge/split, use mode=activate_version for sealed replacements and
retire the named generated parents atomically. You may keep both versions by
adding the new one, or keep the old one. Store unbuilt behavior changes as
pending requests. Preserve pinned artifacts, exact evaluations and version history.

DELIVER
Write pool_update.json, its referenced bounded tool-card patches and optional
draft files explicitly referenced by pending_requests. Drafts remain pending
artifacts and cannot execute as active tools.
Use operation IDs and the catalog selection_name for each version. Cite
current_wave, execution_stats, <selection_name>_evaluation or a name from
history_evidence_names (trace_01, result_01, etc., only when listed). Use
result_01 for a listed offline result. Inner-round case_01 is outside the A5
evidence catalog. The same choices apply inside assessment and its analyses.
The host pins the actual base pool, candidate set, wave, history and statistics.
Use at most four evidence refs per conclusion.
Keep reasons under 240 characters and obey tool-card field limits.
Write only the fields you are changing in each card patch. stage_interface.tool_card
lists every allowed field and its limits. Put identity and evidence on the operation;
never copy the catalog entry into the patch. A minimal patch is {"name":"Door center"}.
assessment.analyses is optional. If present, choose at most three notes total;
check the final saved JSON array length before submitting.
Use empty operation arrays when no justified change exists; do not invent updates.

STOP
Do not edit active pool files, counters, raw traces, critics or deployed programs.
The controller validates and atomically publishes the transaction before the
next-outer decision. Do not launch additional experiments or restart reasoning.
```


## 11. 阶段交付与中断

### 11.1 正常阶段

A1–A5 使用统一的 stage_runner。每次逻辑阶段最多 3000 秒有效运行时间；获准运行前的排队不计时。提交或到时后隔离 writer，封存稳定文件，用 schema、引用、权限和相应阶段的验收规则检查完整单元。可无歧义规范化 JSON 表示。完整单元和未交付单元分别入账。工程故障不触发额外 Agent 修复阶段。§9.9 的 A3→A2 是内循环的方法步骤。

| 阶段 | 普通交付结果 |
|---|---|
| A1、首次 A2 | 无合法目标、合法评价或非空可评分数据时，本方向交空集和原因 |
| A3 | 完整子集进入 S1；有理由的空列表占当前内轮。交付整体失败照计一轮并保留错误和历史排名，尚有额度时进入下一 A3 |
| S1 | 工具或 critic 代码出错保留错误和已有输出，提交该轮；有效低分正常排名。下一 A3 可改候选或请求 A2；READY 或额度耗尽直接交付 |
| 修订 A2 | 验收后新建 epoch、重评旧候选并回到同一编号 A3。若未能形成合法评价，记录方向失败，不发布旧 epoch 为新的评价 |
| A4 | 至多八个完整程序按实际选用工具和本地代码验收。有合法子集则可继续，无合格程序则保留 P、T_t 和 C_t，进入下一外轮 |
| A5 | 无操作提案可接受。无合法事务则保留原池及合法 P，记录维护失败并按剩余外轮和正常早停条件继续 |

### 11.2 中断与收据

worker 未启动、存储故障、引用损坏或取消时，保存作业、已有原件、阶段时间、评价版本与最后已提交内轮，状态为中断或 SYSTEM_BLOCKED。管理者显式接回时沿原身份继续；未完成的作业不自动重试。内轮提交之前的系统中断不增加 inner_used。S3 矩阵不全不能产生 wave。真实 wave 已提交而 S5 尚未发布时，沿原 wave 接回剩余事务。物理任务程序依据公开反馈执行的重试属于策略动作，仍逐次记录。

显式 resume 读到同一物理身份已封存的 UNKNOWN、确认对应进程树已停止后，可用下一 attempt_sequence 重跑。原 attempt 永久保留。同一身份已有可信成功或失败则直接采用。

普通失败、系统中断和正常终态分别封存。已完成的作业、评分、波次及池事务按准确身份幂等采用；保存检查点不启动共享恢复调度器。

## 12. 控制器、配置与验收

### 12.1 正常流程与恢复位置

```python
Q_VALUES = ("perception", "navigation", "manipulation", "motion", "recovery")

def evolve_task(task, config):
    validate_fixed_config(config, task)
    P, T, history = S0_initialize_or_resume_campaign(task, config)
    initial_fix = load_pinned_initial_fix(task)
    if initial_fix_already_succeeded_without_pending_outer(task):
        return freeze_and_evaluate_by_shared_benchmark(initial_fix, P, T, task.seed_manifest)

    for outer_index in remaining_outer_indices(task, config):
        outer = open_or_resume_outer_once(task, outer_index)
        start_pool = outer.pin_pool_once(T)

        if outer.has_committed_real_wave:
            # wave已提交但维护未完：不重复A1/A3/A4/S3。
            wave = load_exact_wave(outer.wave_ref)
            P = load_exact_selected_program(wave.selection_ref)
            C = load_exact_candidate_bundle(wave.candidate_bundle_ref)
            history = history.adopt_wave_once(wave)
        else:
            pre_snapshot = outer.pin_pre_execution_history_once(history)
            budget = outer.pin_direction_budget_once(
                lambda: allocate_direction_budget(
                    pre_snapshot.latest_committed_wave_or_none(),
                    task.development_seeds, config))
            views = outer.pin_direction_views_once(
                lambda: prepare_direction_views(pre_snapshot, start_pool, budget, config))
            runs = map_with_shared_permits(
                Q_VALUES,
                lambda Q: run_one_direction(
                    outer, Q, start_pool, pre_snapshot, config,
                    views.package_ref(Q), budget.entry(Q)))
            C = S2_seal_candidate_bundle_once(
                outer.id, start_pool, collect_verified_terminal_handoffs(runs))
            Hg_pre = make_history_packet(
                pre_snapshot, requested_Q=None,
                rng=seeded_rng(config.sampling_seed, outer.id, "H_g_pre"))
            packet = make_A4_packet(
                start_pool, C, Hg_pre, P,
                complete_development_matrix(history),
                pinned_execution_stats_snapshot=outer.pin_execution_stats_snapshot_once())
            draft = run_and_accept("A4", packet, validate_A4_submission)
            build = validate_build_and_smoke(draft, start_pool, C)
            if not build.programs or (build.has_rejections and not build.has_new_program_besides(P)):
                commit_rejected_build_without_wave(outer, P, start_pool, C, build)
                continue
            deployment = seal_host_deployment_manifest(build, max_new_programs=8)
            if not deployment.has_new_program_besides(P):
                return finish_without_new_wave(
                    outer, "NO_NEW_PROGRAM", P, start_pool)
            matrix = S3_execute_or_reuse_exact_jobs(
                deployment.programs, incumbent=P, seeds=task.development_seeds,
                task_execution_config=task.executor, capture_spec=deployment.required_facts)
            require_complete_or_control_stop(matrix)
            classification = S4_finish_effect_columns_and_indexes(matrix, deployment)
            require_valid_receipts_or_control_stop(classification)
            P = select_program_from_complete_matrix(matrix, incumbent=P)
            if not matrix.has_fresh_candidate_execution and build.has_rejections:
                commit_outer_without_new_execution(outer, P, start_pool, C, build)
                continue
            if not matrix.has_fresh_candidate_execution:
                return finish_without_new_wave(
                    outer, "NO_NEW_EXECUTION", P, start_pool)
            wave = commit_real_wave_once(
                outer, matrix, classification, deployment, C,
                pool_before_ref=start_pool.ref, winner=P)
            history = history.adopt_wave_once(wave)

        # 必须先提交wave再生成post包；即使已全成功也先做本次维护。
        stats = update_execution_stats_snapshot_once(wave, outer.execution_stats_store)
        maintenance = run_A5_and_publish(
            outer, start_pool, C, wave, P, stats, history, config)
        P = maintenance.admissible_program
        if maintenance.failed_without_publication:
            T = start_pool
        else:
            T = maintenance.pool_after
        commit_outer_once(outer, wave, maintenance, P, T)
        if complete_development_success(P):
            break
    return freeze_and_evaluate_by_shared_benchmark(initial_fix, P, T, task.seed_manifest)

def run_one_direction(outer, Q, start_pool, snapshot, config, package_ref, budget_entry):
    state = open_or_resume_direction_once(outer, Q)
    state.bind_direction_budget_once(budget_entry)
    Hd = load_sealed_Hd(package_ref)
    tool_view = load_exact_tool_view(Hd.tool_view_ref)
    a1 = run_and_accept(
        "A1", make_A1_packet(Q, tool_view, Hd, relevant_pending_requests(start_pool, Q)),
        lambda delivery: validate_A1_target_and_preview(
            delivery, snapshot, outer.task.development_seeds,
            seeded_rng(config.sampling_seed, state.id, "preview")))
    if a1.deferred_or_failed:
        return seal_empty_terminal_handoff(state, a1.reason)
    target, preview = a1.target, a1.preview
    Hd = seal_Hd_with_same_history_and_preview(Hd, preview, a1.input_exclusions)
    a2 = run_and_accept(
        "A2", make_A2_packet(target, Hd),
        lambda delivery: validate_calibrate_and_freeze(delivery, target, Hd))
    if a2.deferred_or_failed:
        return seal_empty_terminal_handoff(state, a2.reason)
    state.bind_frozen_epoch_and_package(a2.frozen)
    state = search_direction(target, state, config)
    propagate_control_stop(state)
    return publish_direction_tools(state)
```

remaining_outer_indices只跳过已有完整outer_receipt的外轮，不能因wave_ref存在就跳过。pin_*恢复时返回原引用；bind_direction_budget_once只绑定一次相同Q预算，inner_cap来自宿主收据；bind_frozen_epoch_and_package不清零inner_used或覆盖最新反馈。S3完成、执行统计更新、A5和S5事务各有准确收据，恢复接回相同job/提案和剩余预算。

S0入口必须区分下列分支，不得每task重置技能库：

```python
def S0_initialize_or_resume_campaign(task, config):
    checkpoint = find_exact_task_checkpoint(task.id)
    if checkpoint is not None:
        return load_checkpoint_P_library_and_history(checkpoint)
    library = open_or_initialize_skill_library_scope_once(
        config.pool_scope_id, config.initial_public_registry,
        config.development_task_order)
    require_predeclared_task_turn(library, task.id)
    start = pin_task_start_snapshot_once(task.id, library.last_published_snapshot)
    P, history = initialize_or_resume_task_Fix_and_W0(task, start)
    return P, load_exact_pool_snapshot(start.pool_ref), history
```

任务开始引用先封存，再建立Fix/W₀；进程重启沿同一task_start接回，不能重新挑后来更新的“最新库”。A1/A2/A3的stage_packet由本Q索引编译，A4/A5分别把H_g_pre/H_g_post映射为stage_packet.history。公共runner在每次调用前按§8.9生成权限；传入后端控制器的全量对象不得原样序列化给Agent。

A1 的验收回调含目标、输入准备和预览；A2 含参考、校准与冻结。所有脚本作业或 Agent 阶段遇到取消、存储故障等系统中断均传播 ControlStop。评价代码报错按 §9.6 作为本轮反馈处理。

```python
def campaign_entry(task, config):
    try:
        return evolve_task(task, config)
    except ControlStop as stop:
        return checkpoint_control_stop(task, stop)
```

finish_without_new_wave先保存明确原因，再按 §6 将初始 Fix 与合法 P 交给共享评测，封存原正式工具池，不制造真实wave或调用无新证据的A5。维护失败由 outer_receipt 联结已提交的 wave、原正式池和合法 P，保存拒收原因，剩余额度内进入下一外轮。所有正常冻结函数都检查同一硬违规收据库；无合法程序统一SYSTEM_BLOCKED。系统未决/取消只checkpoint，不混入正常冻结出口。

### 12.2 候选封存与程序集成

```python
def S2_seal_candidate_bundle_once(outer_id, pool, handoffs):
    candidates = []
    for handoff in stable_order(handoffs):
        require(len(handoff.final_tools) <= 3, "TOO_MANY_DIRECTION_TOOLS")
        for item in handoff.final_tools:
            require_exact_handoff_code_contract_and_final_view(item, pool)
            if pool.contains_exact_version(item.tool_version_id):
                record_duplicate_submission(item)
                continue
            candidates.append(store_immutable_tool_artifact(item))
    candidates = unique_by_exact_version(candidates)
    require(len(candidates) <= 15, "TOO_MANY_CANDIDATES")
    return seal_candidate_bundle_once(outer_id, pool.ref, candidates)

def validate_build_and_smoke(draft, pool, candidates):
    resolver = exact_artifact_resolver(pool, candidates)
    accepted = []
    for program in validate_complete_program_units(draft, maximum=8):
        receipt = check_program_unit(
            program, resolver, enforce_task_public_api=True,
            check_declared_against_actual_bindings=True,
            smoke_selected_calls_and_consumers_without_actions=True)
        store_build_evidence(receipt)
        if receipt.valid:
            accepted.append(program)
    selected = candidate_ids_bound_by(accepted, candidates)
    return seal_build_receipt(accepted, selected=selected,
                              unselected=candidates.tool_version_ids - selected)
```

程序身份覆盖 A4 写的全部本地代码及准确执行依赖。清单由宿主核对实际调用路径，允许只用原生 API 或自写逻辑；选用的注册工具必须有合法绑定。应区分未选、静态接线成功和真实到达。

### 12.3 真实选优、维护硬校验与随机流

```python
def select_program_from_complete_matrix(matrix, incumbent, excluded_versions=()):
    require_complete_same_seed_cohort(matrix)
    valid = [p for p in matrix.programs if matrix.legality_view.permits_program(p)
             and not (set(p.transitive_dependency_versions) & set(excluded_versions))]
    require(valid, "NO_ADMISSIBLE_PROGRAM")
    use_progress = matrix.has_same_official_progress_semantics_for_all_cells
    def key(program):
        rows = matrix.rows_for(program)
        success = sum(r.official_success for r in rows)
        progress = quantize_half_up_mean_progress(rows) if use_progress else 0
        return (-success, -progress,
                0 if program.program_id == incumbent.program_id else 1,
                program.program_id)
    return min(valid, key=key)

import hashlib, json, random
class StableRng:
    def __init__(self, seed, path=()):
        self.seed, self.path = seed, tuple(path)
        blob = json.dumps([seed, self.path], ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
        self.random = random.Random(int.from_bytes(hashlib.sha256(blob).digest(), "big"))
    def child(self, label):
        return StableRng(self.seed, self.path + (str(label),))
    def shuffle(self, values):
        return self.random.shuffle(values)
    def sample(self, values, count):
        return self.random.sample(values, count)
    def randrange(self, count):
        return self.random.randrange(count)

def seeded_rng(seed, *path):
    return StableRng(seed, path)
```

S4先按完整可信矩阵选P。若S5发现并由脚本确认某源码/契约有越权、实例答案或不可执行等硬违规，保留原成绩，追加不合格收据，从同一已完成矩阵中排除受影响依赖后重新选合法P，不重跑仿真。没有合法程序则SYSTEM_BLOCKED，不冻结违规程序。低成功率、A5不收录或目录下架本身不构成程序不合格。

所有rng.child均使用稳定子流，不以进程hash或并行完成顺序决定抽样。require、seal和resolver由统一验收包装为结构化错误/收据。只读trace/result/package与可持久化更新的控制器state分开，state.epoch_id是state.epoch.id的只读派生值。

### 12.4 统一配置

```json
{
  "protocol_id": "ours-tool-pool-v2.2",
  "pool_scope_id": "development_campaign_01",
  "initial_public_registry": "public_registry/current.json",
  "development_task_order": ["development_task_01", "development_task_02"],
  "max_outer_rounds": 5,
  "Q_values": ["perception", "navigation", "manipulation", "motion", "recovery"],
  "targets_per_Q_per_outer": 1,
  "absolute_max_inner_rounds": 5,
  "direction_round_allocation": {
    "levels": [1, 3, 5],
    "default_rounds": 3,
    "low_failure_rate": 0.10,
    "high_failure_rate": 0.30,
    "min_known_coverage": 0.50,
    "min_known_seed_fraction": 0.50,
    "source": "LATEST_COMMITTED_CURRENT_TASK_WAVE_FRESH_CANDIDATES",
    "unit": "EXECUTION_Q",
    "bootstrap_fix_import": "ONCE_IF_ADOPTED",
    "count_incumbent_control": false
  },
  "max_new_tools_per_inner": 5,
  "max_retained_tools_per_Q": 3,
  "max_candidate_bundle_tools": 15,
  "max_new_programs": 8,
  "development_seed_count": 12,
  "replay": {"target_distinct_seeds": 12, "max_cases_per_seed": 4, "within_outcome_balance": "SOURCE_PROGRAM"},
  "pool": {
    "semantics": "PERSISTENT_SKILL_LIBRARY",
    "new_task_start": "INHERIT_LAST_PUBLISHED_SCOPE_SNAPSHOT",
    "update_stage": "AFTER_REAL_WAVE_A5_THEN_S5",
    "snapshot_during_program_execution": "READ_ONLY",
    "candidate_bundle_is_active": false,
    "retire_policy": "REMOVE_ACTIVE_KEEP_IMMUTABLE_ARTIFACTS",
    "initial_api_locked": true,
    "generated_versions_require_sealed_offline_evaluation": true,
    "subclasses_affect_rebuffer": false,
    "admission_requires_known_real_outcome": false,
    "unobserved_display_rate": 0,
    "joint_primary_evidence": "REPORT_SEPARATELY"
  },
  "history": {
    "max_source_waves": 3,
    "trace_target": 36,
    "result_target": 72,
    "global_trace_targets": {"success": 18, "failure": 18},
    "direction_trace_targets": {"fail": 12, "unknown": 12, "pass": 12},
    "direction_bucket_priority": ["fail", "unknown", "pass"],
    "result_targets": {"improve": 18, "regress": 18, "tie": 18, "error": 18},
    "wave_policy": "NEWEST_FIRST_FILL_TOTAL_TRACE_SHORTFALL_ONLY",
    "trace_balance": "CATEGORY_THEN_PROGRAM",
    "result_balance": "EFFECT_THEN_EPOCH_TOOL_VERSION",
    "result_pool": "ACTUAL_CALLS_TO_EXACT_ARTIFACT_AND_FINAL_VIEW",
    "read_mode": "on_demand"
  },
  "current_diagnostics": {
    "result_target": 108,
    "effect_targets": {"improve": 27, "regress": 27, "tie": 27, "error": 27},
    "scope": "CURRENT_TARGET_SAME_DIRECTION_SAME_EPOCH",
    "inner_policy": "LATEST_COMPLETED_FIRST_FILL_TOTAL_SHORTFALL_ONLY",
    "accumulate_detail_packets": false
  },
  "execution_stats": {
    "source_split": "development",
    "deduplicate_by_execution_and_invocation": true,
    "joint_effects_separate": true,
    "candidate_versions_included": true,
    "agent_writable_counters": false
  },
  "packages": {
    "storage": "REFERENCE_INDEX_SINGLE_COPY_OBJECTS",
    "direction_views": "FIVE_Q_HEADS_PER_OUTER",
    "enforcement": "STAGE_CAPABILITY_GATEWAY_AND_ISOLATED_EXECUTION",
    "A1": "H_d_history_start_pool_pending_requests",
    "A2": "H_d_history_complete_replay_preview",
    "A3": "H_d_fixed_cases_critic_current_feedback",
    "A4": "H_g_pre_T_t_C_t_execution_stats_summaries",
    "A5": "H_g_post_latest_wave_T_t_C_t_execution_stats_summaries",
    "freeze_rule": "UNCHANGED_PREVIEW_SUBSET"
  },
  "final_evaluation": "SHARED_BENCHMARK_VALIDATION_FIX_VS_FINAL_THEN_WINNER_HELDOUT",
  "inner_early_exit": "READY_IMMEDIATE",
  "critic_revision": {"requester": "CONTINUING_A3", "owner": "A2", "preserve_inner_used": true, "rescore_prior_candidates": true},
  "program_generation": {"candidate_use": "ENCOURAGE_WHEN_RELEVANT", "require_all_candidates": false, "register_local_helpers": false},
  "effect_reference": "FIRST_COMPLETE_VALID_BY_LOGICAL_SUBMISSION_ORDER",
  "storage": {"keep_all_records": true, "partition_by": "outer_id"},
  "agent_stage_seconds": 3000,
  "execution_budget_source": "shared_executor_task_config",
  "offline_code_error": "RECORD_AND_COMMIT_INNER_WITHOUT_SCORE_FOR_FAILED_CASE",
  "on_infrastructure_interruption": "CHECKPOINT_WITHOUT_AUTOMATIC_RETRY",
  "sampling_seed": 0,
  "score_quantum": "0.000001"
}
```

配置样例中的开发任务名和公开registry路径由实验manifest提供。validate_fixed_config要求五Q固定、levels恰为[1,3,5]、default_rounds=3、absolute_max_inner_rounds=5，且0≤low_failure_rate<high_failure_rate≤1、0<min_known_coverage≤1、0<min_known_seed_fraction≤1。配置在本次实验启动冻结；修改分档参数应作为新实验配置记录，不能在某Q搜索中途临时更改。

### 12.5 接线入口

统一入口为 `scripts/benchmark.py run --architecture ours`。从完成的共享 Fix 开始时传入 `--ours-fix-source`，使用逐任务冻结清单时传入 `--ours-task-manifests`。两种输入进入同一个 `policies.ours.campaign.OursCampaign`。从新实验的 `protocol.json`、`library/campaign.json` 可核对协议和任务继承次序。下表中未带目录的模块均在 `policies/ours/tool_pool/`。

| 执行环节 | 代码入口 | 可核对的结果 |
|---|---|---|
| 初始化与跨任务继承 | `policies/ours/campaign.py`、`manifest.py`、`config.py` | 校验 Fix、任务授权 API、原始场景和依赖身份，按任务次序保存起止池快照 |
| 外循环 | `controller.run_task`、`services.TaskServices` | W₀、冻结方向预算、C_t、真实矩阵、波次、维护收据及最终冻结版 |
| 方向工作包与 Agent | `records.history`、`views.py`、`agent.Stages`、`prompts/` | 分阶段只读投影、可见文件清单及可选的整件读取回执，工作包引用内容寻址原件 |
| A1、A2、A3、S1 | `search.Direction`、`sandbox.IsolatedCalls`、`worker.py`、`ours_critic_api.py` | 输入准备、校准、冻结 epoch、逐 case 输出／错误、真实已用轮数和同 epoch Top3 |
| A4 与 S2 | `builder.Builder`、`runtime_public.py` | 完整程序与依赖、实际调用／消费 smoke、绑定和部署清单。程序本地函数随程序归档 |
| S3 与现场采证 | `execution.py`、`native.NativeTrials`、`robot_job.py`、`policies/ours/resident.py`、`monitor.py` | 原生执行收据、独立调用身份、消费者的每次公开操作及其当时快照。由共享 benchmark 计算任务进度与成功 |
| S4 与私有查询 | `effects.classify`、`facts.py`、`historical_ik.py`、`records.py` | 依据准确版本的 checker 与同期绑定判定 pass／fail／unknown，区分独立和共同目标，按唯一执行更新统计 |
| A5 与 S5 | `pool.Pool.transaction`、`legality.py` | 锁定原生工具，原子发布工具卡、版本关系、替换／合拆／下架及待办请求，保留不可变旧版本 |
| 独立评测 | `services.TaskServices.evaluate_frozen`、`robolab/benchmark/evaluation_selection.py` | validation 比较 Fix 和最终 P；赢家进入 held-out，结果独立保存 |

历史 IK 的快照包含根位姿、有序完整关节、TCP 名称、URDF、求解器与数值依赖版本。传入世界系 `position_world` 与 `quaternion_wxyz_world`，可附目标局部系 `offset_translation`。评价 worker 以 `reference_api.evaluate_ik(ref_id, pose, arm, include_lift)` 调用已声明的机器人参考。每次从冻结关节重新求解，成功结果记录 FK 残差、所选臂与升降轴限位，以及 `collision_checked=false`。现场动作和私有查询分别运行在各自的进程中。

### 12.6 必须通过的验收

| 情况 | 必须结果 |
|---|---|
| 充分观察且Q失败率恰为10%／30% | 分别分配1／5轮，边界用有理数比较 |
| Q全unknown、未执行或已知seed不足6 | 默认3轮；不把unknown算fail或未执行算unknown |
| 同trace同Q重试多次、多个目标 | 预算统计只贡献一份执行/Q观察；原始调用统计全部保留 |
| Q共同目标fail | 按目标自身Q记方向观察，不扩散为各工具独立失败 |
| 历史别任务工具表现良好 | 可复用技能经验；本任务预算仍从自身wave取，不借旧任务成功率降档 |
| 预算冻结后恢复、换包或改epoch | inner_cap和inner_used不重置，不转赠剩余额度 |
| 分配1轮且未READY | 完成本轮离线评分后交合法历史Top3，不额外追加4轮 |
| 五Q包引用同一观测原件 | 原件仅一份，包只增加索引引用 |
| 方向Agent读别Q包、旧反馈或全库绝对路径 | 读取网关或沙箱拒绝；引用和bash均不能绕过 |
| 入选trace包含多个Q调用 | 完整公开trace可读，不开放其他未选trace或result |
| A2输入源不在历史36条内 | 仅显式选定预览与来源窗口可读，来源整trace不自动开放 |
| A3请求A2排除预览 | 拒绝；只读冻结case及其必要窗口 |
| 新任务启动 | 继承最后已发布技能库，重建本任务Fix/P和rebuffer窗口 |
| A5更新使用经验 | 每版本当前最多3条，简短修订；脚本统计不含推理出的原因 |
| 内循环结束交15候选 | 只生成C_t，正式工具池T_t未变 |
| A4交9程序 | 拒收超额；最多8份，按合法程序的实际选用绑定验收 |
| 完整真实执行 | 候选≤96 trace，P另≤12；当前诊断仍108而非96 |
| A4仅import、未消费输出 | 不计有效接线覆盖 |
| 真实没走到候选 | not_observed，不记失败、不靠补seed重赌 |
| 新wave提交 | 必须先更新rebuffer/执行统计，再生成H_g_post；不能复用H_g_pre |
| 已全成功或最后外轮 | 本次A5/S5仍先完成，再判断冻结 |
| wave已提交但A5未完成时重启 | 只接回维护，不重新真实执行或跳过本外轮 |
| 缓存alias | 不增执行统计/波次，不刷新原执行年龄 |
| 一调用两目标一pass一fail | 调用数1、目标分别统计；不得把目标数当调用数 |
| 多工具共同目标失败 | 单列共同参与，不复制为独立失败 |
| 不同任务、seed、程序暴露分布不同 | 逐任务/goal显示样本与unknown，不把总胜率当因果贡献 |
| 已测候选未入池或旧工具下架 | 原artifact和final_view仍能被trace与P准确解析 |
| A5补任务世界坐标或seed答案表 | 拒绝操作；完整原始任务测量不删除 |
| 通用对象相对姿态、预抓取距离 | 来源/坐标/单位合法时允许，不以出现数字判泄露 |
| A5 提交超长卡片或手写统计 | 拒收不合格维护事务，保留宿主原统计 |
| 全 unknown 或从未调用 | A5 可收录；卡片展示 0、实际调用/已判定数及待验证状态，下轮可自选 |
| 两个主要目标只有一个有已知结局 | 可入正式池，逐目标分别报告已知与 unknown |
| 主要目标只有共同证据 | 标jointly_observed及组合限制，不记独立工具成功 |
| 替换为已实测准确版本 | 新版本用自己的执行统计，原P依赖继续可解析 |
| 已测modify/merge/split | 按1→1／多→1／1→多激活准确替代项并原子下架父项 |
| A5提出新行为修改/功能合拆 | pending；下一对应Q管线处理，不直接active或继承父执行统计 |
| 新小类 | 只改检索目录，不改rebuffer五Q或历史effect.Q |
| 同事务添加替代/下架原项 | 原子发布，不暴露半完成目录 |
| A5事务冲突、源码硬违规 | 整体不发布；硬违规单独生效，合法性视图排除涉及的整条执行并重选 P |
| A5验收失败且P已确认源码违规 | 先从既有矩阵重选合法P，继承原池并按剩余外轮继续；无合法P则SYSTEM_BLOCKED |
| 最新108条历史全失败 | 本来源取36失败，不为配比看旧波 |
| 最新20失败且旧波充分 | 继承配额尽量补16成功，共36 |
| 方向trace同时fail/pass | 一次入fail桶，保留完整其他目标 |
| 36trace关联同一版本 | 按epoch/version/case去重，可能只48 result |
| 历史result不足72 | 按实给，不另找未入选trace或同Q其他工具凑数 |
| 最新内轮240条单标签 | 本轮取108，不为缺标签读旧轮 |
| 最新内轮只有100条 | 只补8条更早同目标同epoch结果 |
| heldout新结果 | 不进入execution_stats、维护请求、工作包或下一开发选择 |

上述为目标规格的验收条件。实现及评测状态须由对应收据确认。

### 12.7 本次修订与回归场景

2026-11-19，本次确认了内轮 critic 修订、A4 自由编程与候选自选、锁定初始 API、正式池发布语义及正常流程的错误边界。新增验收场景如下。

| 场景 | 验收结果 |
|---|---|
| S1 达到 READY；或最后一轮结束 | 直接交当前 epoch 的合法 Top3（可为空），不增加 A3 复核 |
| b_Q=5，已完成第2轮，第3轮 A3 请求回 A2 | inner_used 保持2；新 epoch 重评后回第3轮，最多还可生成3轮。同样条件下 b_Q=3 只剩1轮 |
| 第3轮修订 A2 后回到 A3 | 只能完成这个编号的生成步骤；同一间隔不再次回 A2。改变 A1 功能、I/O、消费者或主要目标的修订拒收 |
| 原候选实现/输入相同但评分器改变 | 复用原输出，仅生成新 epoch 评分。新增合法 case 按需执行；全部合规旧候选按新标准获得参评机会。两版 U_ref/分数可追溯且不混排 |
| 候选或 critic 代码异常、所有候选都无分 | 保存 case、已有输出和各自错误域，完成本轮。仍有下一 A3 时收到错误摘要；额度耗尽只交当前完整合法版本 |
| 可执行、分数偏高或偏低 | 脚本保留数值，不作评分质量判断。只有继续内循环的 A3 能据反馈请求修订 |
| worker 未启动或写盘中断 | 保留现场、无自动重试、不提交当前轮，不把系统问题记作候选错误 |
| A4 读取15个候选但用1个或0个 | 合法程序可运行；只检查实际选用的接线。本地抓取函数随程序归档，不注册为工具 |
| 已收录工具原样再次提交；或生成修改版 | 前者记重复，不占 C_t 名额；后者独立版本/评价/统计，由 A5 选择并存、保留或替换 |
| 初始 API 被提议修改或退役 | 拒绝事务，当前任务经授权仍可直接调用，生成工具也可将其声明为依赖 |
| 监测变化、旧 trace 缺新检查点事实 | 同 cohort 允许按新采证身份重跑，保留旧原件；旧事实齐全则仅重判 |
| 已确认违规工具与合规工具同次运行 | 该执行退出后续抽样、统计和入池举证；合规工具的其他合法执行继续使用 |
| 非空合法子集只覆盖1个 seed | 可排名，记录实际 case/seed 数；需要更多 seed 的 READY 不通过 |
| 正式池卡片均显示成功率0 | 区分“调用0次、已判定0次、待验证”和“已判定8次、失败8次”；只有后者有8个已知失败 |
| 独立评测 | manifest 指定 validation 比较 Fix/最终 P，按平均进度、整任务成功率、平分取最终 P 选赢家，仅赢家执行 held-out |


### 12.8 代码迁移与验收记录（2026-11-19）

本次以 `ours-tool-pool-v2.2` 替换原 Ours 搜索、候选集成、工具池维护和执行入口。开发与独立评测沿用共享 benchmark 的执行器、任务计分与最终选择。被替换的版本及校验清单归档于 `/data-training/lyt/ours_before_tool_pool_20261119_214018/`。本文件是工作区中的架构与验收正文，原计划文件名指向本文件。

| 验证范围 | 本次结果 |
|---|---|
| 内循环、候选接线、池事务 | 在部署 Python 中运行回归，覆盖 1／3／5 预算、回 A2 后按原轮数继续、跨 epoch 复用原输出和重评、候选自选、本地 helper、锁定 API、待验证版本收录。隔离解释器实际运行工具、critic、checker 与程序消费路径 |
| 同期真值与历史 IK | 定位以同相机同帧匹配，错帧为 unknown；“抓取后释放”分别在两个实际动作的检查点判定。用项目 Lift2 URDF 和求解器校验固定升降轴与臂加升降轴两种模式、局部 offset、FK 残差和历史依赖不符时的 UNAVAILABLE |
| 跨任务与独立评测编排 | 受控模型与仿真返回驱动两个任务，经过真实 campaign、事务与最终选择代码；每任务 Fix 与新程序覆盖 12 个开发 seed，验证继承、重复接入、validation 与赢家 held-out 的隔离 |
| 原生运行 | 已对实际配置、任务及场景资产生成执行清单。两次单 seed Isaac 验证均在启动前遇到另一 benchmark 持有的资源锁。三个感知服务的健康端点均可达，配置中的四个模型端点直连均返回连接拒绝。原生完整闭环、§12.6 尚未逐项取得的收据及正式成绩保留待验收状态 |

验证记录根目录为 `/data-training/lyt/outputs/ours_tool_pool_v22_implementation_check_20261119/`。回归使用 `scripts/ours/tests/`。22 项测试的最终输出见 `validation.log`，24 任务的正式入口解析结果见 `plan_verified.json`。原生尝试及服务状态见 `native_check_final.log` 和 `endpoint_direct.json`。正式实验从独立输出目录开始。


### 12.9 单技能开门的真实验证（2026-11-20）

使用 GPU 6、两个 seed worker、DeepSeek 官方接口的 `deepseek-flash`、任务 `task_12_open_doorB1` 和已有的冻结 Fix。任务要求拉开棕色床头柜的门，官方成功条件为门相对重置姿态旋转超过 60°。本次验证沿用开发 1–12、validation 13–24、held-out 25–48。独立 I/O 探针也通过了真实模型读文件、交付文件及宿主读取回执的核对。实验根目录为 `/data-training/lyt/outputs/ours_v22_open_doorB1_deepseek_gpu6_20261120_0017/`。

| 验证环节 | 实际观察与证据 |
|---|---|
| W₀ 与首次预算 | 12 个 seed 均有可信终态，5、6、9 号成功开门。宿主记录 1,152 次公开调用。Fix 的原生调用没有生成工具的局部目标判定，五个方向分配的上限均为 3。见实验目录 `checks/run_01_wave_00_audit.json` |
| 真实参考绑定 | seed 1、2 的 61 个带相机目标的公开上下文中，查询词包含 cabinet door、door handle 等，而本次采集的可见几何以实体 door 登记。这 61 次用原始上下文解析均不可用。扩大到整份 W₀ 后，296 个带相机目标的上下文有 7 个按原始实体、相机和帧匹配成功，分布在 7 个 seed。详见 `checks/wave00_reference_coverage.json`。独立对照在相同快照显式指定 door 可解析，改错帧后不可解析。这条路径需要可验证的目标身份和部件语义。见 `checks/seed_01_02_references.json` 和 `checks/private_reference_controls.json` |
| 门开启角与 READY | 整份 W₀ 的 1,157 个已采检查点均显式报告独立刚体铰链没有原生关节坐标。官方任务计算相对重置姿态的旋转角；该量目前未进入此任务的私有参考目录。标准 Fix 导入的 task manifest 中阈值表、覆盖表均为空，本次不能以声明阈值的谓词触发提前 READY。见 `checks/manifest_capabilities.json` |
| 必读回执 | 独立探针只读 65,536 字节文件的首字节，现有 inotify 回执已记录整份文件、missing 为空。它可以证明发生了访问；完整分块读取仍缺少证明。见 `checks/read_receipt_boundary/probe.json` |
| 首次 A1 | 感知方向交付 4 个目标。其中 3 个使用冻结格式之外的 goal_kind（invariance、output_validity、determinism），交付以 invalid local goal 结束，该方向没有进入 A2。当前 A1 模板给出了 output_quality 的示例，未列出可选值全集。见 `run_01/ours/tasks/task_12/outer_01/perception/invalid_delivery.json` 和对应 sealed_submission |
| 第一外轮五方向 | A1 的五份提交均被拒，感知、导航、运动、恢复四个方向提交了无效 goal_kind，操作方向因 `from __future__ import annotations` 被静态导入检查拒绝。独立用同一检查器验证五份已封存的 prepare_inputs.py，全部命中该导入限制。C_t 有 0 个候选，A2/A3 未执行。详见 `checks/a1_*.json` 与 `run_01/ours/tasks/task_12/outer_01/C_t.json` |
| A4 交付与冻结 | DeepSeek 交付了四个完整程序。模板举例使用的两个文件路径被原样填入 deployment manifest，宿主要求的是 stage_context 内两个内容哈希，正式交付以 `invalid deployment identity` 被整批拒绝。仅在封存交付的独立副本中换回两个哈希后，宿主继续检出了四个程序都用 `globals()` 给公开 API 绑定名字，均在 smoke 之前被静态检查拒绝。宿主按 `PROGRAM_BUILD_BLOCKED` 冻结原 Fix，工具池快照未变；本轮没有 W₁ 和 A5。见 `checks/a4_identity.json`、`outer_01/outer_receipt.json` 和 `freeze.json`（后两项在任务目录中） |
| 可用于定位评分的实际交集 | W₀ 的 296 条带相机的 `get_object_pose` 记录中，161 条公开返回包含中心和点云；能按原始绑定取到私有可见中心的另 7 条，公开返回五项全为空。若工具要求该次调用的公开点云，且 critic 要求同一目标、相机、帧的可见中心，这批初始记录提供 0 个同时具备两者的 case。见 `checks/visible_overlap.json` |
| 门转角与程序验收的独立对照 | 对同一 seed、同一门的已封存世界姿态，以 episode step 0 和最后一个公开检查点的四元数重算转角，12/12 与官方终局成败一致。三个成功 seed 的转角为 61.9°、62.3°、61.8°。此项对照说明已存姿态可支持有明确锚点的参考实现；新增 reader 后仍需在实际工具调用的检查点验收。另用同一 A4 验收器、真实公开 API 返回值和最小直接调用程序，smoke 通过。见 `checks/door_rotation.json` 和 `checks/a4_native_api_control_02/result.json` |
| 真正的点云输入在离线准备时超时 | 另取开发 seed 1 的 `capture_7`，用只读取公开点云的简单 prepare 做单变量对照。传入完整 `get_object_pose` 返回时，离线 worker 用尽 300 秒，方向以 `invalid prepare_inputs` 终止。仅在诊断副本把未使用的第 5 项有向包围盒换成 null，同一代码、同一份中心和点云在 0.223 秒返回。worker 会在进入 prepare 前递归还原整个 context，遇有向包围盒时会导入 Open3D。开发集中 161 条带该类型，实际超时计数来自上述一条对照。见 `checks/obb_prepare_audit.json` |
| 单独调用真实 A2 | 人工提供一个估计公开门面中心的 A1 契约，取开发 seed 1、5 的真实点云和公开中心，两条诊断输入均省略未用的包围盒。DeepSeek 按原 A2 模板交付了 critic，宿主在校准前以 `unpublished import: base64` 拒收。模型看到封存数组的序列化形式，自行写了解码函数；实际 worker 会在调用 critic 前恢复数组。另核对 3 组校准样例，`expected_relation` 全是英文句子，宿主要求至少一组填写 `>` 或 `<`。本次单独诊断没有冻结评价 epoch。见 `checks/real_case_critic_projection/result.json` 及同目录下封存的 critic |
| 独立验证集 | 冻结策略与初始 Fix 哈希相同。seed 13–24 全部取得可信终态，22、23 成功，成功率 2/12；共享汇总的 mean_progress_score 为 0.17。见任务目录内 `final/validation/summary.json` |
| 留出集基础设施中断 | seed 25–34 均已有可信终态。seed 35 第一次执行在清理 CUDA MPS 客户端时控制命令超时，宿主登记 `UNKNOWN` 并结束该次调用。原程序与任务评分器均已冻结。缓存能在多个 attempt 中选择最早的可信终态，但 `ExecutionCache.ensure` 固定使用 `attempts/0`，遇已封存的 UNKNOWN 会阻塞普通 resume。已保留该记录和原运行状态；确认旧进程退出后，使用同一原生执行器、相同执行身份、GPU 6 单 worker 显式提交 `attempts/1`。证据在 `checks/heldout_interruption_35/` 与同一执行键下的两个 attempt。 |
| 留出集与正式终态 | seed 35 的第二次尝试取得可信失败。正式入口显式 resume 后采纳原有可信记录，随后完成 seed 36–48。留出 seed 25–48 全部完成，25、27、30、36、39、45、47 成功，成功率 7/24（29.2%），mean_progress_score 为 0.29。run 和 task 最终状态均为 complete，进程退出码 0。初始与最终程序哈希相同，起止工具池哈希相同。见任务目录 `final/report.json` 和实验目录 `checks/final_audit.json`。 |

本任务的端到端架构验收未通过。已有实证覆盖 DeepSeek 文件交付、原生开发执行、程序冻结、独立验证与留出评分。正式运行在 A1 和 A4 的交付验收受阻，A2/A3 评分与 critic 修订、候选工具的真实调用及 checker 判定、A5 发布新池均待实证。补测使用的人工目标和诊断副本单独归档。后续验收可在同一任务追踪一个候选的准确版本，从离线评分到真实调用、可核验的效果和 A5 维护收据。

### 12.10 单技能开门的流程复核（2026-11-20）

本次以任务 task_12、GPU 6、真实 Isaac 和独立 DeepSeek 文件会话检查演化链路。实验目录为 `/data-training/lyt/outputs/ours_evolution_flow_check_20261120_MUhNB0/`。诊断缩小到一个外轮，开发、验证、留出各用一个 seed（1、13、25）。初始程序采集一次柜门观测。诊断消费者的 0.05 m 容差只用于验证工具判定的接线。当时的常规任务目录使用门板相对重置姿态旋转超过 60° 的旧标准。

| 环节 | 修订与实证 |
|---|---|
| 目标与输入准备 | A1 的工作包明确区分自由描述的功能目标和两种合法 goal_kind。公开函数的裸名、目录限定名、相机帧号和世界坐标系均有明确解释。历史 seed 1 的完整观测（包含第五项 OBB）和原 prepare 源码在隔离执行器中用约 0.32 秒返回，结果与早先仅省略 OBB 的对照逐项相同。见 `pointcloud_replay.json`。 |
| 离线评价与内轮预算 | `native_02` 用固定阶段交付，实际执行校准、工具和 critic。感知方向完成第 1 轮，继续第 2 轮时 A3 提请回到 A2。新 epoch 重评原版本，第 2、3 轮各提交一次，最终 inner_used=inner_cap=3。READY 立即退出和五轮额度分别有回归覆盖。见 `native_02/acceptance.json` 及任务目录的内轮收据。 |
| A4、真实调用与统计 | 固定交付将候选绑定到本地名字，由宿主绑定实际版本和评价身份。S2 构建与 smoke 后，注册候选在 seed 1 的原生 W₁ 中真正返回。脚本在同一相机帧测得中心误差约 0.0151 m，判为 pass，统计记录一次独立已知结果。程序局部消费函数留在程序包中。真实 DeepSeek 在独立 A4 会话也提交了一份使用候选且通过构建与 smoke 的程序。见 `native_02/acceptance.json` 和 `live_a4/acceptance.json`。 |
| A5 与冻结 | `native_01` 保留了省略空 pending_requests 导致拒收的原始证据。修复后，`native_02` 由同一控制器发布新池、保留锁定原生条目，继续完成 validation 与 held-out。独立 DeepSeek A5 首次交付夹带工具卡只读字段，另一次交付的分析条数超限；宿主均未发布。阶段接口现列出可写字段及条数，`live_a5_03/acceptance.json` 记录了真实 A5 对同一候选的正式入池事务。 |
| 仿真真值 | 新采集索引登记经任务确认的整扇门别名。rotation_since_reset 从同一实体、同一环境的重置姿态与检查点姿态计算世界系相对角。12 个历史开发 seed 按真实实体 door 重放，与官方判定 12/12 一致，其中 3 个超过 60°。原件保持既有实体命名。见 `rotation_replay.json`。 |
| 读取、重跑与工具依赖 | 提供的阅读器自动为完整内容生成回执，宿主按只读原件核验，当时单字节访问会被拒收；该规则已由后续的按需阅读决定替代。显式 resume 只对同一身份、已停止且封存为 UNKNOWN 的旧尝试另建 attempt。已声明的原生只读依赖支持按本 case 的公开调用与参数回放，动作和其他查询不会启动离线仿真。 |

DeepSeek 交付的跨阶段验证见 `chain_verification.json`。使用 `live_02` 的 DeepSeek A1/A2 原件和 `live_03` 的 DeepSeek A3 交付，两个阶段目录中的冻结 case 与 epoch 相同。工具版本 `cd005f22040d…` 经真实 DeepSeek A4、构建、smoke 和 Isaac 调用，在原生 W₁ 中同帧中心误差为 0.008426 m，冻结 checker 判为 pass。完整版本、离线评价、程序、调用、效果和五份模型交付的读取收据已逐项核对。

该版本的首次 A5 使用了内循环的 case_01，宿主以证据不在 A5 供应范围为由拒收。加入 A5 专用 trace/result 短名后，在这份封存 wave 上重新调用 DeepSeek。它改为引用实际供应的 trace_01、result_01。此时又发现，池发布器会把 A3 的未登记子类建议自动带入正式卡，误拒一份没有指定子类的合法补丁。修正后以原样封存的第二份 A5 提案重放 S5；基底池、候选集、wave、历史和统计身份逐一相同，版本成功入池。原拒收、提案和修后收据分别在 `model_chain_02`、`chain_maintenance_02` 和 `chain_publication` 下。这是独立的诊断重放，正式控制器保留原有轮数和失败边界。

原生动作探针另检出一个公开上下文比对错误。get_object_pose 中的 OBB 旋转矩阵可按列连续保存，策略 RPC 按行连续传回，数值逐项相同。比较序列化字节会误拒这个真实 scope，导致调用尚未登记就结束。修订后的监测器核验数组形状和数值，同一位置的 NaN 可相等，实质改动仍被拒收。原始失败见 `native_action_01`，用原始 capture 经实际 RPC 编解码的对照见 `public_scope_replay.json`。使用新版 runtime 对真实 DeepSeek A4 原交付重新做构建与 smoke 的结果见 `build_replay/acceptance.json`。

修后动作探针在同一条新的原生 trial 中区分了两种目标。`native_action_02/acceptance.json` 记录工具在 call_2 返回时中心误差 0.01763 m，output_quality 判为 pass。真实消费者随后调用 open_gripper，宿主在 capture_3 读取相对重置姿态的门板转角 0.0°，按严格大于 60° 的规则将 execution_effect 判为 fail。工具调用、动作返回、消费范围和两个不同的检查点均可追溯。该动作探针使用固定交付，对照了成功和失败两种判定路径。

本次验收归档包括 `accepted_regression.log`（32 项测试通过）、`chain_verification.json`（真实模型版本与五阶段收据）、`pool_delta.json`（30 个锁定初始条目逐项相同，仅新增该生成版本）以及两条原生执行的检查器结果。回归还覆盖 READY 后直接结束、五轮内修订、已有可信结果复用、无可信终态时显式重跑、单个 A4 交付错误不影响合法兄弟程序、版本合拆与下架。验收范围是 task_12 的流程和上述分支，正式多任务表现另行评价。

### 2026-11-20　交付拒收后的轮次推进与绝对开度验收

本次确认的标准以活动件完全闭合为零点。对门使用铰链轴上的有向转角，对抽屉和炸锅篮使用沿滑轨的有向位移。S3 官方判据与 S4 私有取证调用同一测量函数。宿主从当前 seed 的 USD 读取固定件、活动件、局部关节坐标系和闭合侧限位，在检查点读取这两个刚体的姿态。结果在度保留四位小数、米保留六位小数后进行包含等号的阈值比较。离线或真实 checker 均可通过指定的 profile 读取该值。无对应实体、相位或单位时参考不可用。此前按相对重置姿态取得的记录保留原评分口径。

使用 Isaac 对开发 seed 1 的门和抽屉分别测试初始、部分开启、略低于阈值、达到阈值、超过阈值和完全闭合六个状态。task_12 的初始实测为 12.0002°，受控设置为 30° 和 59.9° 时未通过，60° 和 63° 时通过。task_05 初始实测为 0.022109 m，0.119 m 未通过，0.120 m 通过。12 个检查点均经官方终止条件和隔离 worker 中的 execution_effect checker 核验，另从原生两侧关节坐标系和限位独立重算。状态由验证脚本设置，结果用于检验评分和数据传递。另完成 15 个单技能入口、5 个有关节的组合任务入口的基础场景及 seed 1 共 40 次绑定检查，其中组合任务执行了受控姿态的阶段判定。两个旧编号场景曾引用已经更名的源 USD，本次纠正底层引用，更名前后的源内容按历史 Git LFS 摘要核对。

故障注入覆盖 A3 第四轮提交非法 JSON、第五轮收到原因并继续；A4 第一外轮无可构建程序、A5 第二外轮维护被拒、第三外轮成功发布，以及重启后按已提交收据接回。模型阶段达到时间额度后验收已落盘的完整交付，模型服务错误、取消和封存记录损坏按系统故障传播。完整 Ours 回归 34 项通过。此轮使用受控交付触发故障，未重新采样 DeepSeek 完整策略。验收记录在 `/data-training/lyt/outputs/ours_closed_reference_flow_20261120_LKvh5c/`，原生状态和各项判定见 `door_final/report.json`、`drawer_final/report.json`、`checker_replay/*/acceptance.json`，轮次收据见 `accepted_tests/`。

### 2026-11-20 全部开合任务复核与冻结场景换版

现行 24 个单技能与 10 个组合任务中，12 个单技能及 5 个组合任务有开合成功条件。单技能开／关配对为 05／10（抽屉 A，0.12 m）、11／20（抽屉 B，0.18 m）、17／21（炸锅篮，0.12 m）、06／22（柜门 A）、12／23（柜门 B）、18／24（微波炉门）。三种门的开启下限均为 60°。关闭上限为滑轨锚点距闭合位置 0.02 m 或门板距闭合姿态 10°。combo_25、26、29、32、33 依各自的阶段使用这些口径。combo_32 的源和目标抽屉分别使用 0.12 m 和 0.16 m，目标初始已开时可直接达成该开启阶段。跨阶段的依赖和最终关闭条件仍由组合任务状态机执行。

组合抽屉开度与横向偏移改为分别从原始向量投影测量。曾经用两个已舍入的长度反算横向偏移，可能在横向恰为 0.02 m 时误判，例如轴向 0.18 m。S4 私有读取新增完整关闭残差与滑轨横向距离。阈值、单位和比较符见各自正式任务目录。旧编号单技能 25、31、33 及四个独立示例属于目录外入口。独立微波炉和冰箱上门使用 60°，独立红柜抽屉和炸锅篮沿用各自的 0.10 m 和 0.08 m。冰箱示例的目标与原 waypoint 的 target_body 一致。

冻结场景的额外核查发现，旧生成器从带缩放的 USD 矩阵中提取旋转后直接归一化四元数，重设铰链零点时引入了偏差。task_06、12、22、23 和 combo_26、33 的旧清单中，287/288 个起始角与刚体实测相差超过 0.001°，最大约 10.8984°。宿主已修正资产优化、seed 生成及刚体 reset 的旋转提取，seed 校验器也从两侧刚体姿态反算其关节坐标。经用户确认，上述六项正式任务启用同目录下的 `seeds_joint_frames_v2/manifest.json`，沿用原协议的随机数种子、分区及任务阈值。原 `seeds/manifest.json` 和旧场景留在原路径。旧清单的 Fix、执行和成绩按原场景哈希归档，新清单产生独立评测身份。

验收包括 17 项任务各 48 个现行 seed 的边界与反方向受控检查、六个换版任务各 48 个关节闭合终点与原始源模型的独立比对，以及开发 seed 1 的原生 Isaac 官方判定和 Ours 同检查点私有取证。两份单技能清单、组合清单和资产索引均指向新版本。原 288 个 USD 和六份原清单逐文件对照交付前 SHA-256。原生 Isaac 对 17 个正式任务的开发 seed 1 共取 111 个检查点；正式判定与 Ours 对应私有取证一致。独立红柜抽屉、炸锅和冰箱的活动件由原生 articulation 管理，reset 恢复关节状态。这三个示例另以 PhysX 关节坐标设置阈值两侧及等号姿态，并在开启后执行第二次 reset。独立微波炉也通过了原生检查。35 项 Ours 回归全部通过。受控验收覆盖评测机制；没有将这些检查计为策略完成率。汇总见验收目录中的 `acceptance.json`。证据目录为 `/data-training/lyt/outputs/joint_predicate_audit_Fi18J1/`。

### 2026-11-20　工作包按需阅读

A1–A5 自主选择当前工作包中的记录和字段。36 条真实 trace 和 72 条关联离线 result 是历史包采样上限。预览、固定 case 和诊断也可按需查看，宿主继续对全部实际 case 执行规定的校准和评价。阶段提示引导 Agent 在工作区提取相关调用或测量，再将所需内容返回模型。宿主在阶段收据中记录用阅读器核验的整件读取以及未确认项，交付照常进入内容校验。

柜门 B 旧版正式运行中每个 A1 方向的历史都是空的，各有一份约 103 KB 的阶段上下文。A4 获得 12 条真实 trace、0 条关联 result。每条 trace 对应一个执行记录文件和一个观测文件，12 份执行记录合计 208,504 字节，12 份观测合计 58,578,792 字节。这些数值衡量磁盘内容，模型用量以实际响应回执计量。

本次 35 项 Ours 回归通过。阶段入口覆盖无读取回执、只读一字节、完整读取以及用时耗尽但已有交付四种情况，有效交付均封存并可进入后续验收。模型服务错误仍按原有流程上报。本次使用受控模型交付检查执行逻辑；按需阅读后的真实 DeepSeek 用量尚未测量。验收日志在 `/data-training/lyt/outputs/ours_on_demand_evidence_20261120_soEQzv/regression.log`。
