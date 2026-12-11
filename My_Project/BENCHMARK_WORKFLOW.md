# 当前评测流程

2026-12-12 新授权：A1–A5阶段回放与必要连续实验已进入设计/执行，详见 `Ours_Stage_Independent_Experiment_20261212/PLAN.md`。下面的“不启动实验”说明仅对应上一轮代码准备；当前允许模型阶段测试、修复和同输入复测，完整机器人任务另行进行。

2026-12-12 当前范围：代码/文档与 CPU 验证，暂不启动模型、仿真或完整任务实验。A2/A3 交付稳定与 critic 必要功能优先；完整任务预计 token 目标为 ASPIRE 的 2–3 倍，同时报告仅演化口径和阶段分摊。当前采用 F+S 及必要边界修复，P2/W2 整体流程继续不采用。详见 `Ours_Stage_Stability_Token_Budget_Plan_20261212.md` 和 `Ours_Stage_Stability_Budget_20261211/README.md`；历史实验保留原记录。

配置来自 `configs/benchmark/*.yaml`，任务及分区来自 `configs/benchmark/single_skill_tasks.yaml`（24 项）或 `combo_tasks.yaml`（10 项）。两类任务均使用 development 1–12、validation 13–24、evaluation 25–48。计分以真实终态为准；基础设施缺失记录不伪造为已执行失败，部分成绩标明实际分母和缺失 seed。

门、抽屉及家电开关自 2026-12-08 起统一按[唯一评测标准](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#joint-standard)执行：以实际场景的完全关闭状态为基准，开门 ≥60°、关门 ≤10°、沿开启轴开抽屉 ≥12 cm、关抽屉距离绝对值 ≤2 cm。各方法使用同一个 `joint_opening.py` 判定入口，任务局部和 YAML 不覆盖阈值；抽屉不附加横向距离条件。此次范围为 24 单 skill、10 组合 skill 及独立任务入口，frozen 暂不处理。历史成绩保留其原评分含义。

## 实验存储

新实验输出统一存到 `/data-training/lyt/outputs/<独立实验名>/`。
可显式传入该目录下的独立实验路径。旧 `outputs/<新实验名>` 参数会映射到该输出根目录；
未迁移的旧实体目录不会被静默拆成两个续跑目录。

`robolab/benchmark/storage.py` 统一配置每次实验的日志、模型会话、沙箱、临时目录、
CUDA/数值计算缓存、Isaac portable 缓存和导航地图缓存。Agent 隔离沙箱内的 `/tmp` 仍是任务私有挂载；
实际文件位于数据盘。宿主机协调锁、活动 SSH/MPS 服务路径和仍在使用的历史共享缓存不搬动。
历史输出迁移须先校验内容，禁止覆盖已有结果或为新实验创建项目 outputs 软链接。

`runtime.navigation_cache_seed_dir` 为各方法共用的只读静态导航缓存来源。
新实验仅复制与当前场景内容、障碍策略、动态对象过滤和栅格配置一致的缓存对，
写入自己的导航缓存目录；缺失或校验失败则正常冷建图。动态门、抽屉等障碍仍从
当前仿真状态刷新。设置为 `null` 可禁用跨实验复用，不能只为 manual 单独热缓存。

<a id="shared-navigation-geometry"></a>

## 共享导航与几何修复（2026-10-21 至 2026-10-22）

manual、ASPIRE、Ours 和 CAP-X 均通过同一 `Lift2ToolSession`、capabilities 与
`IsaacLift2Runtime` 执行公开工具，不提供方法专用的持物导航或包围盒开关。
当前工作区共享工具版本 `2026-10-22-relative-navigation-precision-v2` 写入新工具会话的
`agent_tool_manifest.json`；实现哈希包含 WorldState、USD 工具、导航模块、
运行时以及手臂和底盘 CuRobo 适配器。手臂附件和 CAP-X 底盘规划都通过
`get_held_object_geometry` 获取同一份持物几何，不单独重算 USD 边界。

导航栅格仅用于家具、家电、墙壁和门/抽屉等关节部件。场景登记的自由可抓取
小物体按完整 prim 子树排除，未抓取、持有、释放或掉落后均不进入环境占据层，
也不加入机器人导航轮廓。通过接触对象登记与 USD 关节关系区分自由物体和关节
部件，不按单个 mesh 尺寸过滤，避免错误删除椅腿、门把手等家具组成部分。
停靠候选、跨房间路线和实际执行遵循同一规则，保留原 body/full 机器人范围。
body 范围继续排除手臂/夹爪投影。双侧夹持接触丢失仍停止本次底盘运动并返回
`PAYLOAD_CONTACT_LOST`，但不会因此把自由小物体恢复成导航障碍。真实物理碰撞、
手臂规划器的持物附件、资产和成功判定不变；也不向 agent 开放物体真值接口。
导航缓存版本为 `runtime-navigation-cache-v5-furniture`，排除名单参与缓存键，
旧缓存不删除或原地修改，新运行只复用匹配新规则的缓存。新旧运行时成绩不混算。
此前持物高度过滤提案已废弃、未应用。

当前匹配 furniture-v5 的只读静态种子缓存为
`/data-training/lyt/outputs/navigation_cache_v5_furniture_20261022`。从已结束的同规则
原生运行提取缓存对，校验网格、记录、schema、key、配置及SHA256，并写入
`static_seed_manifest.json`；shared benchmark 默认和当前manual后续启动模板统一
使用它。动态障碍仍在每次导航前刷新。已有运行的配置和缓存不修改；未命中的
任务/seed仍按原逻辑冷建图，不把缓存命中当作任务成功。

公开 `navigate_relative` 统一提供可选终点容差：`final_xy_tolerance` 单位米，
默认 0.01，可收紧至 0.002；`final_yaw_tolerance` 单位弧度，默认 3°，可收紧至
0.25°。不允许放宽超过原默认值。底层执行与返回成功标志均使用调用方请求的
容差，不保证运动中间点或抓门圆弧的轨迹精度。此接口对所有方法一致开放；
原家具导航运行环境中的进行中评测保持原版本，新版本原生效果仍需隔离验证。
首轮原生检查发现小角度运动段仍有写死的3°过滤，已按请求容差修复；严格容差
请求还使用随终点误差降低的接近速度，并检查段末实际距离，防止毫米移动过冲后
耗尽运动段。原1cm/3°及更宽默认路径沿用原控制分支。

WorldState 将同一 USD 快照中各 Boundable 的局部边界逐个转到刚体根坐标后汇总，
避免先合并世界 AABB 再逆旋转造成形状膨胀，保留缩放、镜像及 resetXformStack
子节点影响；查询时仅应用一次实时物理位姿。成功判定公式、
容差和任务资产不因修复改变。旧冻结结果保留原版本；新旧成绩不能
直接合并，已有达标代码需在新运行时重测。

历史版本 `2026-10-21-payload-and-usd-geometry-v2` 仅修正导航返回值中的 `navigation_cache`：规划前刷新地图后，复制本次地图
的缓存统计，避免返回抓取前的持物计数。运动、接触识别、地图和成功判定行为
与此前 `2026-10-21-payload-and-usd-geometry-v1` 相同；已冻结的 v1 运行保留原实现与日志，不重写统计。零位移提前返回
未重新建图，其缓存字段仍表示最近一次已知地图，不能用于证明当前持物状态。

历史行为（已被上述 furniture-navigation-v1 取代）：2026-10-22 曾补齐持物修复的规划端：原 v1/v2 候选位置与房间路线漏计持物，
实际执行才加入，可能推荐随后被拒绝的路径。现改为从候选支撑面检查、全地图
检查、路线规划到执行均包含已确认持物，且同一状态下可复用已验证路线。工具数量、
参数、碰撞范围、扫掠精度、阈值和物理不变；不应用尚待用户决定的连续朝向退离提案。

2026-10-22 补齐同一几何修复在 CuRobo 持物附件上的遗漏：此前该路径独立读取
`ComputeLocalBound(...).GetRange()`，忽略 BBox3d 的矩阵，并将刚体根原点当作
包围盒中心。真实饼干资产的约 23cm 尺寸因此被读成约 67cm，中心偏移也未应用。
现在附件直接使用 WorldState 的统一尺寸和实时包围盒中心；将 env-local 中心
加上对应环境原点后送入世界坐标附件接口。已有附件接触选择、0.8 缩放因子、
碰撞检查、关节限制、物理参数与成功判定不变，也没有向 agent 新增真值接口。
回归需显式加载真实 USD，覆盖缩放、局部中心偏移、独立实时姿态和非零环境原点；
仅包围盒缓存或导航测试通过，不能代替附件路径验证。此前版本结果保留原范围，
不得与此版本合并计分。IK 候选替换修复与连续退离提案仍未应用。

本轮组合 manual 目标以用户最新要求为准：10 项各用同一固定公开代码，正式组合 skill 与单 skill 均为每任务 48 seed，分区为 12/12/24。固定代码目录中保留的原始 16-seed 验证记录只用于追溯，新正式复跑统一使用 48 个 seed。执行仍为 600s，每 GPU 最多 4 worker，不混版本拼 seed。

实验索引须区分历史调度、当前排队、运行中、已返回结果和完整验收；已结束的
调度请求不能继续标为排队。运行状态应核验进程命令、原生工具 manifest 的共享
版本/实现/契约哈希及冻结代码清单。尚待决定的工具行为或判定参考面提案须同时
列明“未应用”，不能只检查工具提案而遗漏评测变更。源码一致性检查和 CPU 回归
不代表原生任务成功；工作区基线也不能冒充尚未通过完整验收的最新候选集合。

本轮组合 manual 的双队列选卡增加稳定空闲准入：连续三次、每次间隔5秒，
显存占用不超过2048MiB且利用率不超过15%，同时排除另一队列租约及已占用的
MPS锁。没有合格卡时等待，不再把显存中仍驻留训练任务的瞬时低利用率卡当成
空闲卡。此为本轮实验的资源调度策略，不改变公开工具、仿真步长或评测预算。
已启动任务保留结果并在边界切换调度；空闲准入无法阻止其他账户在运行途中
进入同一卡，因此仍须记录资源干扰，不能仅凭超时认定代码冗余或资产故障。

耗时口径须分开：`trial-result.json` 的 `execution_wall_seconds` 包含初始化等
宿主开销，不能仅凭它超过 600s 判断策略超时。公开工具首尾时间跨度只作执行耗时
代理，也可能遗漏纯 Python 工作或未完成调用；是否超时应以原生执行预算和明确
的超时结果为准。普通的工具/阶段返回失败不能归因为时间上限。

## ASPIRE

|阶段|Agent 当前收到的指导与文件|程序执行的工作|
|---|---|---|
|初始探索|Fix initial prompt；实际任务语言、选中 API 文档和公开实现、当前共享技能只读视图、宽视图与腕部近景|程序提供首次观察；Agent 保存六项短分析与 initial_code 后返回，不做提前回放研究。程序运行首 seed smoke-test，真实运行崩溃由同一 Fix 会话修复；随后回放全部配置开发 seed。初始回放不占修订轮数。|
|共享修订|Fix shared-repair prompt；历史最佳父代码及其完整开发 cohort 结果、最新证据与已有 analysis|最多三轮，每轮修订后均回放全部配置开发 seed；第三轮也回放。所有新代码现场回放均计入，Fix 不开放额外 replay/REPL；读取既有证据和离线计算不计入。父代依次比较 mean_progress_score、成功数、reward 总和、执行成功数，同分取较新版本。完整开发 cohort 全成功可提前结束 Fix。|
|Fix 定稿|Fix findings prompt；末次修订及开发证据|冻结末次修订，不综合、不额外验证；findings 只总结研究。|
|Fix 冻结与晋升|Coordinator promotion prompt；findings，缺失则 Actor 返回摘要；必要时读 final code 与当前技能|冻结 Fix 及完整开发结果并提交开发知识；此时不跑 held-out。共享 Fix 可以单独一次性跑完，再分别启动独立的 ASPIRE／Ours 演化实验。|
|Evo 首代|Evo initial + generate prompt；真实场景图、实际语言、Fix 代码、Fix 在本次配置的开发 cohort 上与代码哈希匹配的汇总基线（不提供 held-out 汇总）、共享技能、companion 技术指导|同一调用连续分析并生成八候选；A 原样复制 Fix。程序发现实际 code.py：无候选报错，少于八份仍按实际文件评估，不因缺身份 JSON 反复调模型；记录目标八份、实际数量及部分交付标记。|
|Evo 后续代|Evo iterate + generate prompt；本代结果、公开 trace/summary/关键帧、历史 top-3 代码、当前 analysis|同会话诊断并生成下一代；最多五代；任一候选在完整配置开发集全成功时结束演化，plateau 本身不触发提前结束。可通过 Bash replay/REPL 连续获取真实开发证据。|
|Evo 定稿|冻结选择；最后实际完成的一代结果诊断与开发总结；之后为 findings prompt 与 Stage 2 汇总|开发集全成功则冻结实际成功的候选；否则保留最后一代榜首与历史 candidate_A 的原筛选规则，不胜则使用 Fix。后续代 A 不强制固定，也不强制改变。末代诊断同时写 development-findings，Coordinator 仅用开发总结与最终代码完成 Evo 晋升。随后交共享 Benchmark 最终评测；包含 held-out 的 findings 只用于实验报告，不用于晋升。|
|比较报告|无研究调用|ASPIRE／Ours 由共享 evaluation_selection.py 的显式模式编排：ASPIRE 按 mean_progress_score、whole-task success rate 选版；Ours 仅按成功率比较 Fix 与演化历史最优，同率取演化最优；仅赢家执行 held-out。缺失结果不补零，不测另一版以作额外对照，不用 held-out 反向选版。|

批量评估不额外生成 highlight 重跑；Evo 诊断 replay 可捕获公开图像。代码、逐 seed 原生产物、逐候选结果和整代汇总各自保留。已完成代码版本不可覆写；恢复只补未完成工作。模型返回缺 usage 仅记为未知，不触发重新研究。

每任务 Fix 一个会话、Evo 另一个会话；任务切换不混用 Actor 历史。Coordinator 使用持续会话且是共享技能唯一提交者；Fix/Evo 分别记录晋升，保留 begin/finish/verify 及缺 findings 时的 Actor 摘要分支。提交后发布不可变技能版本，每次 Actor 阶段调用绑定一个版本并记录其哈希，正在执行的调用不会读到部分修改；下一阶段刷新到最新已提交版本。Coordinator 只收到最终代码文本，不开放策略执行上下文。阶段 prompt 由方法层选择；工具层不指导业务阶段，provider 不改写阶段 prompt。

每会话提供普通 `/tmp` 下的 scratch_directory，Bash 的 TMPDIR 指向同一位置；临时文件名按此目录归属，HOME 不改。Bash 每次从工作区启动，cd/export 不跨调用延续。输出预览、截断与完整输出回读按所选工具后端的契约执行，不因输出长度终止命令；Codex共享工具保留30,000字符内联窗口，Harness使用官方原生工具的输出保留机制。详细诊断命令与证据格式在需要诊断的阶段引用，避免每次重复注入公共 prompt。逐阶段原版对照见指导文件第 9.9 节。

2026-10-29 用户确认：ASPIRE 与 Ours 是两个独立实验，共用评测规则和执行器代码。Ours 从本次显式指定的已评测 Fix 产物开始，不重新调用模型生成 Fix；会话、预算、输出目录和实验成绩独立。已有 Fix 的历史分数不冒充新版本／新 cohort 的执行成绩。 ASPIRE 续跑使用 completed_fix_selection；Ours 从正式入口导入完成且冻结的 Fix，具体导入与 W₀ 规则见[唯一规范](OURS_IMPLEMENTATION_PLAN_new.md)。最终只测 validation 赢家，另一版 held-out 及未执行的成败增减保持未知。

## 模型选择

Harness 当前采用官方原生文件/图片/搜索/Bash/job工具，工具在复用的独立工作区环境执行，模型/API会话在外侧。只读根和公开引用、可写交付目录与任务/tmp、私有PID/network/IPC以及能力清零限制实际访问；模型密钥不进入工具环境。Actor写outputs/，Coordinator写working/，显式发布的任务API socket按原阶段权限使用。没有工具隔离失败后的裸跑回退。旧Harness会话不会在不标记版本差异的情况下换用新工具，现有历史实验不重标。

模型 profile 统一由 `configs/models/harness_qwen.yaml` 或 `codex_deepseek.yaml` 提供，实验 YAML 以 `model.profile` 选择；三个方法、ASPIRE Fix 续跑及 Ours 正式入口共用 model_runtime.py 分派，预算与交付检查共用 model_policy.py。项目 .env 的 DEEPSEEK_API_KEY 只进入所选模型进程的认证环境。Codex 使用原生 Responses、私有会话与公共动态工具，CAP-X completion 不提供工具；其内部请求数未知时不填成 turn 数。Codex 原生 CLI 不支持 Qwen thinking budget 或原生逐请求 max_tokens 限制，报告明确参数未强制生效；不能用请求目标冒充实际服务端上限。Qwen 精确 tokenize 路径只在 Harness 后端使用。切换模型使用新实验身份，运行入口与具体参数见 README。

## 时间与资源

Ours token 预算是离线工程验收标准，不能冒充 CLI 强制的累计 token 限流。共享 Fix 在两个完整任务口径中各计一次；阶段数按实际问题/内轮计，一次 A3 的三个候选不乘成三次 Agent 调用。所有失败、修复和压缩计入，A1/A4/A5 缺测时不宣告整体达标。未来完成同版本稳定交付、必要功能和预算核验后再进入完整任务测试。

64K/32K 容量分别与同压缩阈值的128K基线比较：C48(131072/49152)↔L64(65536/49152)、C24(131072/24576)↔L32(32768/24576)。默认仍为131072/104857；CPU `context-check` 保存完整提示/schema与规划余量、材料身份和估算限制，不能把字节代理超限或压缩阈值当成实际容量不可容纳的证据。上下文对照不以P2/W2取得收益为前提，实际模型对照尚未运行。

- ASPIRE/Ours 每模型阶段统一采用 `time_budget.stage_seconds=3000`，单阶段总上限50分钟，全程保持工具权限；旧1800＋1200秒配置拒收。开始、临近截止及压缩恢复时给出指导。Harness／Qwen 使用 low／4096 思考及单次总输出 20480；Codex 使用 profile 中的原生 reasoning effort 与能力记录；摘要及工具执行计入原阶段预算，模型准入排队及恢复期间行政停机不消耗有效余额；resume接回原job而不重置预算；交付修订策略由各方法规范规定，无请求次数限额。legacy 的限制收尾仅用于解释旧运行。CAP-X 保留方法原有更短的生成轮次预算。详见 [运行时契约](configs/harness/README.md)。
- ASPIRE 演化代耗尽模型预算且交付未完成时，若已有完整有效评测代，则停止演化，使用此前最佳候选继续既定 validation／赢家 held-out；失败代不参与选版，也不追加预算。确认记录与适用边界见 历史确认归档（历史路径当前缺失：`/data-training/lyt/ours_architecture_archive_20261103/OURS_IMPLEMENTATION_PLAN.f05fad6d844945b8f4d43f35b14d1f04f06031b5fa96073238fbf2d5ecb928c3.md`）第16.2.1节；该链接仅记录ASPIRE历史决议，Ours当前以[唯一规范](OURS_IMPLEMENTATION_PLAN_new.md)为准。
- 三种方法共用最终请求的精确上下文容量检查及原生压缩/超限恢复。模型池只负责副本准入和租约，队列等待如实记录，不增加方法侧重试。
- Isaac 启动/场景加载与策略运行边界分开。执行时间来自任务 tier 的 `runtime.execution_seconds`，不是模型预算。默认每任务四个 seed worker，具体并发以统一配置为准。
- 按空闲 GPU 槽动态领取任务。任务级代码／框架失败持久化后，槽位立即领取下一任务，不原地重试、不退休；显式 resume 可重排失败 checkpoint。Fix 阶段先完成队列，再分别开展独立演化，失败 Fix 不阻塞其他已冻结任务。每个 worker 管自己的 resident Isaac 子进程，取消时结束整个进程组。
- `run.json` 保留首次启动时间、本次启动耗时和包含恢复间隔的全程墙钟；`aspire/report.json` 记录实际任务结果及请求/压缩/工具/执行时间与 token 统计。并发请求累计时间与墙钟分别记录。用量报告见[项目 token 与费用统计口径](OURS_IMPLEMENTATION_PLAN_new.md#token-cost)。

## CAP-X

原有连续场景中的反馈—九候选—synthesis—执行轮次保留。首轮 generation 360 秒，后续 600 秒，总计最多十轮；以配置为准。候选和 synthesis 通过同一 Harness provider，保持各自原 prompt、图像和温度。模型获配后计时，单请求受配置与轮次剩余有效预算约束。

## 入口与恢复

```bash
scripts/benchmark.sh plan --architecture aspire --config configs/benchmark/default.yaml
scripts/benchmark.sh run --architecture aspire --config configs/benchmark/default.yaml --output outputs/example
scripts/benchmark.sh run --architecture aspire --config configs/benchmark/default.yaml --output outputs/example --resume
```

恢复保留已完成阶段、会话与 seed 结果；源码或部署配置变化直接拒绝恢复，须新建输出目录。GPU 分配和 worker 数调整另记调用审计；正式对比必须固定同一并发配置。三种方法均记录共享评测、导航、运动、工具、模型运行层及各自实现的源码哈希。旧运行目录保留，不把历史结果改写为新版本结果。

改动验证见指导文件末尾实施记录。受控调度测试、真实 Harness 协议测试与 Isaac 接口验证分别证明不同边界，均不能代替完整 24 任务正式评测。

请求统计保留传输层逐请求账本，收到服务端 usage 即记录，避免等待 Harness 完成汇总时丢失已测量 token。没有收到的 usage 标为未知；不补估为零，也不因此重跑 Agent。

## 公共执行条件（2026-10-17 对齐）

三种方法在共享 Isaac runtime 初始化时预加载同样的两份固定机器人导航碰撞模型，耗时单独记录，位于策略预算之外；只复用机器人自模型，场景占据图和关节姿态相关缓存仍按各自生命周期维护。每次 episode 开始清空对象搜索结果与诊断，并重置 CuRobo 自有随机采样器。清除启动 shell 遗留的 ROBOLAB_LIFT2_* 机器人参数覆盖，使用版本化源码默认值；数值线程统一为 1、Python hash seed 为 0，策略子进程的 Python/NumPy 随机状态每 episode 固定初始化，CAP-X 同一 episode 的后续代码轮次不重置。Kit 文件监视与 path-stat 缓存统一关闭。

Cap-X、ASPIRE、Ours 的 Agent 程序共用 PublicPolicyExecutionMixin/PolicyProcess 和公开 API RPC，禁止访问仿真内部、资产或私有文件。CAP-X 保留连续场景中的多轮变量状态；显式手写诊断模式仍保留原有后端访问。Ours 的额外特权传感器只用于 development；validation/held-out 构建普通传感器配置，禁止继承内循环传感器。私有诊断原文保存在任务审计中，不进入可复用技能库 lineage。

本轮没有更换视觉/碰撞资产，没有提高或降低相机分辨率，没有改变物理参数、公开动作算法或各方法原有候选数量。统一的配置与实现仍需完成真实 Isaac 小样本验收后冻结；CPU 测试不证明仿真确定性或任务效果。

组合manual的记录收尾修复先在 `/data-training/lyt/outputs/manual_combo_formal_600s_20261021_0015/shared_runtime_fix_20261021/recording_finalization_v2/runtime_project` 中验证，版本为 `2026-10-22-recording-finalization-v2`。它在共用RobolabEnv的reset/close前导出未落盘状态；不增加物理步、公开观测或真值接口。409项公共回归通过；短任务、长任务正常返回及600s策略超时三种原生记录覆盖均已验证，见该共享运行时目录的native_teardown_validation.json。记录完整性不等于任务成功，也不覆盖强杀或断电。仍直接使用当前工作区的正式Ours进程保留原实现，工作区共享执行源码未切换。旧500/1000条状态是已落盘批次，不能称为总记录上限，也不能补造缺失状态。
