# 共同评测流程

[Benchmark 任务设计、成功与进度判定规范](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)适用于正式任务 01–34。组合进度版本为 `combo-weighted-2026-12-21`，共享几何版本为 `stable-state-2026-12-19`。

[Frozen 35–64](FROZEN_TASKS.md) 的 30 个任务使用 `frozen_eval.yaml` 和 `frozen_tasks.yaml`，仅有 evaluation 25–48。

单技能与组合技能配置来自 `configs/benchmark/*.yaml`，任务及分区来自 `configs/benchmark/single_skill_tasks.yaml`（24 项）或 `combo_tasks.yaml`（10 项）。两类任务均使用 development 1–12、validation 13–24、evaluation 25–48。成功以稳定终态为准。基础设施缺失记录不伪造为已执行失败，部分成绩标明实际分母和缺失 seed。

门、抽屉及家电开关自 2026-12-19 起统一按[唯一评测标准](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#joint-standard)执行：以实际场景的完全关闭状态为基准，开门 ≥75°、关门 ≤5°、沿开启轴开抽屉 ≥总行程的 75%、关抽屉距全闭 ≤总行程的 5%。各方法使用同一个 `joint_opening.py` 判定入口，任务局部和 YAML 不覆盖阈值；抽屉不附加横向距离条件。适用范围为 24 单 skill、10 组合 skill、30 Frozen 及独立任务入口。历史成绩保留其原评分含义。

## 切换到稳定状态判定

使用 [现行判定规范](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)。单技能评价目标状态，[组合任务](combo_tasks.md)的 `score` 累计各项权重，允许后续成果回填关联进度。进度达到 100% 不触发提前结束。稳定窗口按仿真时间计算，不能用宿主进程休眠替代。只超时判失败，最后允许步已满足稳定条件则记成功。相机预热不计入判定。程序返回和收到工具成功信号都不能代替环境终止记录。

05、06、11、12、17、18、21 使用 `seeds_joint_limits_v3`，16 使用 `seeds_clearance_v2`。正式全量表和 25–36 子集均以 YAML 中的 `seed_file` 为准。启动检查分区归属，允许合法子集。沿用同一个编号不保证初态相同。跨版本比较应固定代码、规则、任务文件、清单和场景哈希，旧结果只作历史对照。详见[既有验收记录](../validation/single_skill_audit_20261218/README.md)与[逐 seed 数据](../../main_results/single_skill_audit_20261218/revised_seeds.csv)。

多 worker 运行前按[资源排查顺序](../architecture.md#performance)核实设备分组、静态地图缓存、服务排队和磁盘余量。并发实验只改变并发数，使用同一批任务和 seed，冷启动与热运行分开统计。

## 实验存储

新实验输出统一存到 `/data-training/lyt/outputs/<独立实验名>/`。
可显式传入该目录下的独立实验路径。旧 `outputs/<新实验名>` 参数会映射到该输出根目录；
未迁移的旧实体目录不会被静默拆成两个续跑目录。

`robolab/benchmark/storage.py` 统一配置每次实验的日志、模型会话、沙箱、临时目录、
CUDA/数值计算缓存、Isaac portable 缓存和导航地图缓存。Agent 隔离沙箱内的 `/tmp` 仍是任务私有挂载；
实际文件位于数据盘。宿主机协调锁、活动 SSH/MPS 服务路径和仍在使用的历史共享缓存不搬动。
历史输出迁移须先校验内容，禁止覆盖已有结果或为新实验创建项目 outputs 软链接。

CAP-X、ASPIRE 和 Ours 每任务 4 个 worker。统一入口要求 `runtime.navigation_cache_seed_dir` 指向已发布的静态地图。Kit 缓存和导航地图独立管理，见[启动对照](../architecture.md#performance)。

<a id="shared-navigation-geometry"></a>

## 共享导航与几何修复（2026-12-18 更新）

manual、ASPIRE、Ours 和 CAP-X 均通过同一 `Lift2ToolSession`、capabilities 与
`IsaacLift2Runtime` 执行公开工具，不提供方法专用的持物导航或包围盒开关。
当前工作区共享工具版本 `2026-12-19-lift2-motion-v7` 写入新工具会话的
`agent_tool_manifest.json`；实现哈希包含 WorldState、USD 工具、导航模块、
运行时以及手臂和底盘 CuRobo 适配器。34 项任务统一使用 [29 个公开工具](../runtime/AGENT_TOOL_API.md#3-tool-总览)。

新实验从注册表生成分条的英文工具说明。工具说明随签名一起计入 `tool_schema_sha256`，调整说明即可区分新旧提示版本，运动参数版本仍为 v7。CAP-X 的预检和正式提示共用渲染入口，ASPIRE 根据源码版本和工具哈希更新工作区参考，Ours 的公开工具说明保留完整换行和默认值。比较实验时核对新运行的工具清单，旧的冻结策略、阶段提示和历史记录保留原文。

旧策略、冻结程序或已生成技能须检查 `get_current_eef_pose`、`check_object_in_hand`、旧抓取结果和世界坐标动作输入。两个旧查询已移除。当前末端、物体点云、抓取候选和运动目标使用调用时的底盘坐标系。地图查询 `check_navigation_reachability` 接受世界目标，`get_navigation_pose` 返回底盘系可达停靠点。旧三元数组可能通过形状检查但指向错误位置，必须按坐标含义迁移。

v7 保留全部 29 个接口，调整单指驱动和 CuRobo 轨迹执行。涉及运动参数对比时应分开统计 v6、v7，旧实验不回填新版本。四个 worker 仍各自持有规划器和 Kit 缓存。跨实验共用 Warp 编译产物目录 `/data-training/lyt/outputs/.runtime/warp/isaac-5.0-warp-1.7.1`，与只读导航地图缓存分别维护。升级 Isaac Sim 或 Warp 后应在 [storage.py](../../robolab/benchmark/storage.py) 切换版本目录。

三种策略均可用 [get_env_observation](../runtime/AGENT_TOOL_API.md#41-get_env_observation) 读取头部、左腕或右腕 RGB-D 和当帧标定。无参调用仍返回头部两项。ASPIRE 新建场景观测程序时会顺序读取三路，将对应的 K 和 T_base_camera 写入 `stage0/stage0-summary.json` 的 `calibration` 字段。Ours 按调用参数标出观测来源。录像和运动关键帧保持原有开关及采集范围。旧场景快照可能只有图像，后续动作使用实时读数。

自 v6 起 `get_robot_relative_eef_pose` 默认返回法兰盘，传给运动工具的夹爪中心位姿须显式查询 `reference="tcp"`。将旧抓取调用改为 `grasp_object(grasp, pregrasp_pose=pre, arm=0)`。运动直接判断布尔值，移除 `["success"]`。移除 `surface_kind` 和 `return_bbox_extent`，物体尺寸固定在结果索引 2。详见[公开工具手册](../runtime/AGENT_TOOL_API.md)。

夹爪驱动和关节限位也有更新。复现实验时固定机器人资产、工具实现版本和控制配置。全身抓取首次调用才初始化额外规划器，记录耗时应区分首次和后续调用。

导航栅格仅用于家具、家电、墙壁和门/抽屉等关节部件。场景登记的自由可抓取
小物体按完整 prim 子树排除，未抓取、持有、释放或掉落后均不进入环境占据层，
也不加入机器人导航轮廓。通过任务物体列表 `contact_object_list` 与 USD 关节关系区分自由物体和关节
部件，不按单个 mesh 尺寸过滤，避免错误删除椅腿、门把手等家具组成部分。
停靠候选、跨房间路线和实际执行遵循同一规则，保留原 body/full 机器人范围。
body 范围继续排除手臂和夹爪投影。导航不查询夹持状态，掉落后不会自动刹车。
规划器不附加持物几何。仿真仍计算实际碰撞和摩擦。夹爪只接收位置命令，
抓取返回动作执行结果，评测单独检查任务要求的物体状态。
导航缓存版本为 `runtime-navigation-cache-v5-furniture`，排除名单参与缓存键，
旧缓存不删除或原地修改，新运行只复用匹配新规则的缓存。新旧运行时成绩不混算。
此前持物高度过滤提案已废弃、未应用。

**2026-12-21 静态地图发布（保留 1,152 份单技能地图，重建 480 份组合任务地图）**  当前目录为 `/data-training/lyt/outputs/navigation_cache_v5_combo_20261221`，共 24 个单技能、10 个组合任务，每个 48 份，合计 1,632 对 NPZ/JSON，约 4.9 GiB。保留旧目录。正式运行直接读取共享文件，检查清单、SHA-256、版本、场景键、配置和边界。缺清单会阻止启动，缺键或损坏会在首次查询时报错，禁止在线补建。每个 episode 在内存保留静态层副本，门、抽屉等仍用实时位姿覆盖。查看 `navigation_cache.static_seed_status`、`tier` 和 `path` 区分首次共享命中与内存复用。

任务目录、seed、引用的 USD 资产、物体注册或建图策略变更后，先在仓库根目录离线生成一个新版本。键包含绝对路径、场景内容与直接引用，深层依赖变更也要主动重建。下列命令使用本机 Isaac 自带的 OpenUSD，输出目录须尚不存在。

```bash
env_root=/home/lyt/miniconda3/envs/lyt_isaac50
usd=$(echo "$env_root"/lib/python3.11/site-packages/isaacsim/extscache/omni.usd.libs-*/)
PYTHONPATH="$PWD:$usd" LD_LIBRARY_PATH="$usd/bin:$env_root/lib:${LD_LIBRARY_PATH:-}" \
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PXR_WORK_THREAD_LIMIT=2 \
  "$env_root/bin/python" -B scripts/assets/build_navigation_cache.py \
  /data-training/lyt/outputs/navigation_cache_v5_furniture_NEXT
```

[离线脚本](../../scripts/assets/build_navigation_cache.py)使用 4 个 CPU 进程逐个合成 seed，回读校验后原子发布。核对任务数、地图数和真实 worker 命中后同步更新配置及统一入口默认路径。运行 `scripts/validation/check_benchmark_runtime.py` 可验证缺失与损坏处理、并发缓存隔离、相机和证据开关。

公开 `navigate_relative` 统一提供可选终点容差：`final_xy_tolerance` 单位米，
默认 0.01，可收紧至 0.002；`final_yaw_tolerance` 单位弧度，默认 3°，可收紧至
0.25°。不允许放宽超过原默认值。底层执行与返回成功标志均使用调用方请求的
容差，不保证运动中间点或抓门圆弧的轨迹精度。此接口对所有方法一致开放；
历史冻结结果沿用原版本。
首轮原生检查发现小角度运动段仍有写死的3°过滤，已按请求容差修复；严格容差
请求还使用随终点误差降低的接近速度，并检查段末实际距离，防止毫米移动过冲后
耗尽运动段。原1cm/3°及更宽默认路径沿用原控制分支。

WorldState 将同一 USD 快照中各 Boundable 的局部边界逐个转到刚体根坐标后汇总，
避免先合并世界 AABB 再逆旋转造成形状膨胀，保留缩放、镜像及 resetXformStack
子节点影响；查询时仅应用一次实时物理位姿。成功判定公式、
容差和任务资产不因修复改变。旧冻结结果保留原版本；新旧成绩不能
直接合并，已有达标代码需在新运行时重测。

导航缓存和几何修复的早期验证、手写程序选卡与收尾记录见[历史说明](../archive/navigation_and_manual_202610.md)。

## 执行时间

耗时口径须分开：`trial-result.json` 的 `execution_wall_seconds` 包含初始化等
宿主开销，不能仅凭它超过 600s 判断策略超时。公开工具首尾时间跨度只作执行耗时
代理，也可能遗漏纯 Python 工作或未完成调用；是否超时应以原生执行预算和明确
的超时结果为准。普通的工具/阶段返回失败不能归因为时间上限。

## ASPIRE

ASPIRE 默认从只有标题的技能文件开始。Fix 和 Evo 只获得记录格式说明，Evo 另有开发回放接口说明。操作经验由本轮开发结果产生，经 Coordinator 晋升后才写入技能库。独立 Fix 仅关闭晋升，仍可读取传入的库。

[组合任务预设](../../configs/benchmark/aspire10_combo_deepseek_v4_1_flash_20261112.yaml)在[正式系列入口](ASPIRE_FROZEN_RUNBOOK.md)中只在全体 Fix 完成后通过 `--evo-skill-library` 继承单技能终库。历史命令的 `--skill-library` 会影响 Fix，正式系列禁止传入。

三个任务并行，每任务四个 worker。每版代码在每个 seed 上有 600 秒仿真时间和 600 秒活动执行墙钟预算，先到者生效。使用已发布的新版地图。

单技能和组合技能均启用 `independent_fix: true`。每项任务独立读取同一份初始库，Fix 冻结后跳过总结与晋升。全部任务完成 Fix 才进入 Evo。开发集达到 8/12 可提前结束 Fix，未达到时最多修订两次。漏评的 seed 需要补齐。

调度遵循 [官方 EvoSearch 协调器](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/.claude/skills/evosearch/main-agent-prompt.md#L66-L86)。单技能正式预设并发 4 项，组合并发 3 项，每项 4 个 worker。一个任务结束后空位接下一个，任务间没有整批等待。Lift2 在任务开始 Evo 时固定已发布的技能快照，该任务的各代和断点续跑使用同一版本。后续新任务可读取其他任务已发布的开发经验。不同调度顺序仍可能影响新任务拿到的版本，复核时查看各轮 `input-manifest.json`。

任务完成开发搜索后，Coordinator 在最新的工作库中合并有开发证据支持的发现，串行发布新快照。若内容未变，版本号保持不变。验证集和留出集结果不参与积累。恢复时按首轮 `turn_001/input-manifest.json` 中的哈希绑定原版本，快照丢失或内容不符时报告错误，避免自动换库。

[官方步骤 6 和 7a](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/.claude/skills/evosearch/subagent-prompt.md#L263-L350)规定从上一代取前三名。常规选版比较历代最佳和历代 A 最佳，严格超过时提交末代榜首，否则退回原始 Fix。首代 A 由控制器直接使用冻结的 Fix 和依赖。后续 A 可以演化。Lift2 沿用本地 12/12 提前结束、模型阶段超时回退及组合任务同分比较进度的约定。官方当前模板的提前结束条件是 80%。

所有 ASPIRE 排名都先比较完整任务成功率，只有成功率相同才比较平均进度。此顺序适用于 Fix 父代、每代候选、上一代前三名、演化定稿比较、超时回退、验证选版与报告复算。100% 进度不能代替稳定终态成功。

|阶段|Agent 当前收到的指导与文件|程序执行的工作|
|---|---|---|
|初始探索|Fix initial prompt、任务指令、公开 API 和实现、共享技能、头部及腕部观测|控制器在首个开发 seed 采集观测。Agent 提交分析和一份初始代码，控制器直接在全部开发 seed 上并行评测。默认 4 个 worker 领取 12 个 seed，全部返回后再修订。初评不占修订轮数。运行报错和策略失败共用后续两轮修订，没有单 seed 试跑或独立修错重试。|
|共享修订|Fix shared-repair prompt；历史最佳父代码及其完整开发 cohort 结果、最新证据与已有 analysis|初版后最多修订两轮，每版均回放全部开发 seed。默认最多测试 3 版，共 36 次策略执行，另有 1 次场景观测。Fix 不开放额外 replay/REPL，读取既有证据和离线计算不占轮次。父代依次比较完整任务成功率、平均进度，同分取较新版本。每版跑完全部 12 个开发 seed，成功至少 8 个即冻结该版并结束 Fix。|
|Fix 定稿|已评测的完整开发结果|冻结末次完成评测的版本，不再调用总结或技能晋升。|
|Evo 首代|Evo initial + generate prompt；真实场景图、实际语言、Fix 代码、Fix 在本次配置的开发 cohort 上与代码哈希匹配的汇总基线（不提供 held-out 汇总）、共享技能、记录格式和回放说明|同一调用连续分析并生成八候选；A 原样复制 Fix。程序发现实际 code.py：无候选报错，少于八份仍按实际文件评估，不因缺身份 JSON 反复调模型；记录目标八份、实际数量及部分交付标记。|
|Evo 后续代|Evo iterate + generate prompt；本代结果、公开 trace/summary/关键帧、上一代 top-3 代码、当前 analysis|同会话诊断并生成下一代；最多五代；按候选名称顺序逐份执行，同一候选的 seed 并行。任一候选完整开发集全成功（单技能 12/12）立即冻结，跳过本代余下候选及后续代，保留独立验证和最终评测，plateau 本身不触发提前结束。每次额外诊断只使用一个开发 seed，重置场景和 Python 解释器。允许一次性只读观测，或回放已评测的冻结候选。新动作策略只能在正式候选评测时运行。|
|Evo 定稿|冻结选择；最后实际完成的一代结果诊断与开发总结；之后为 findings prompt 与 Stage 2 汇总|开发集全成功则冻结实际成功的候选；否则保留最后一代榜首与历史 candidate_A 的原筛选规则，不胜则使用 Fix。后续代 A 不强制固定，也不强制改变。末代诊断同时写 development-findings，Coordinator 仅用开发总结与最终代码完成 Evo 晋升。随后交共享 Benchmark 最终评测；包含 held-out 的 findings 只用于实验报告，不用于晋升。|
|比较报告|无研究调用|ASPIRE 和 Ours 在验证集上先比较完整任务成功率，成功率相同时比较所有验证 seed 的平均进度，两项都相同时选择演化版。只有赢家进入留出集。验证结果不完整时暂停选版，留出集成绩不参与选择。|

批量评估不额外生成 highlight 重跑；Evo 诊断仅在生成和最终诊断阶段开放，耗时计入该模型阶段。额外诊断返回执行状态及公开证据路径，隐藏评分摘要及目录中的成绩。正式评测保留完整评分。代码、逐 seed 原生产物、逐候选结果和整代汇总各自保留。已完成代码版本不可覆写；恢复只补未完成工作。模型返回缺 usage 仅记为未知，不触发重新研究。

每个任务的 Fix 与 Evo 各使用一个会话。Coordinator 在 Evo 开发结束后读取开发总结和冻结的代码文本，执行 begin/finish/verify 并发布不可变技能版本。验证和留出集结果不参与晋升。

每会话提供普通 `/tmp` 下的 scratch_directory，Bash 的 TMPDIR 指向同一位置；临时文件名按此目录归属，HOME 不改。Bash 每次从工作区启动，cd/export 不跨调用延续。输出预览、截断与完整输出回读按所选工具后端的契约执行，不因输出长度终止命令；Codex共享工具保留30,000字符内联窗口，Harness使用官方原生工具的输出保留机制。详细诊断命令与证据格式在需要诊断的阶段引用，避免每次重复注入公共 prompt。逐阶段原版对照见指导文件第 9.9 节。

## Ours

Ours 从显式指定的已完成 ASPIRE Fix 导入冻结代码及依赖，独立运行会话、预算与评测。当前开发集重新执行基线。每轮依次发现问题、为各问题冻结评价并搜索工具、集成程序、执行开发集、维护工具池。不同问题可并行，A3 不回退到 A2 修改已冻结的评价。

新实验使用 [脚本化配置](../../configs/benchmark/ours_scripted.yaml)。阶段边界和停止条件见 [Ours 方法](../ours/README.md)，并行和恢复见 [操作手册](../ours/operations.md)。Ours 开发选优与最终验证使用不同规则，详见 [结果与计量](../ours/accounting.md)。

## 模型选择

Harness 当前采用官方原生文件/图片/搜索/Bash/job工具，工具在复用的独立工作区环境执行，模型/API会话在外侧。只读根和公开引用、可写交付目录与任务/tmp、私有PID/network/IPC以及能力清零限制实际访问；模型密钥不进入工具环境。Actor写outputs/，Coordinator写working/，显式发布的任务API socket按原阶段权限使用。没有工具隔离失败后的裸跑回退。旧Harness会话不会在不标记版本差异的情况下换用新工具，现有历史实验不重标。

模型 profile 统一由 `configs/models/harness_qwen.yaml` 或 `codex_deepseek.yaml` 提供，实验 YAML 以 `model.profile` 选择；三个方法、ASPIRE Fix 续跑及 Ours 正式入口共用 model_runtime.py 分派，预算与交付检查共用 model_policy.py。项目 .env 的 DEEPSEEK_API_KEY 只进入所选模型进程的认证环境。Codex 使用原生 Responses 与私有会话，工具权限由方法和阶段决定，CAP-X completion 不提供工具；其内部请求数未知时不填成 turn 数。Codex 原生 CLI 不支持 Qwen thinking budget 或原生逐请求 max_tokens 限制，报告明确参数未强制生效；不能用请求目标冒充实际服务端上限。Qwen 精确 tokenize 路径只在 Harness 后端使用。切换模型使用新实验身份，运行入口与具体参数见 README。

## 时间与资源

ASPIRE 和 Ours 的单技能 01–24 在 Isaac 中最多运行 300 秒仿真时间（15 Hz、4500 步）。程序返回后的稳定补步计入同一预算。ASPIRE 和 Ours 每次执行固定程序还受 `runtime.execution_seconds.single_skill=300` 的活动策略墙钟预算约束。启动、加载以及模型阶段分别计时。仿真时间与墙钟时间的流速不同，先触及的限制生效。

Ours 的阶段 token 预算用于离线分析。上下文容量和自动压缩阈值分别配置。CPU 的 `context-check` 只提供装配估算，实际消耗必须根据原生用量复算。

- ASPIRE/Ours 每模型阶段统一采用 `time_budget.stage_seconds=3000`，单阶段总上限50分钟，全程保持工具权限；旧1800＋1200秒配置拒收。开始、临近截止及压缩恢复时给出指导。Harness／Qwen 使用 low／4096 思考及单次总输出 20480；Codex 使用 profile 中的原生 reasoning effort 与能力记录；摘要及工具执行计入原阶段预算，模型准入排队及恢复期间行政停机不消耗有效余额；resume接回原job而不重置预算；交付修订策略由各方法规范规定，无请求次数限额。legacy 的限制收尾仅用于解释旧运行。CAP-X 各轮共享同一个 trial 预算，具体限制见下文。详见 [运行时契约](../runtime/harness.md)。
- ASPIRE 演化代耗尽模型预算且交付未完成时，若已有完整有效评测代，则停止演化，使用此前最佳候选继续既定 validation／赢家 held-out；失败代不参与选版，也不追加预算。
- 各后端按自身机制处理上下文。Harness 使用精确 tokenize 检查，Codex 使用原生压缩与超限恢复。
- Isaac 启动/场景加载与策略运行边界分开。执行时间来自任务 tier 的 `runtime.execution_seconds`，不是模型预算。Ours 正式配置每任务四个 seed worker，具体并发以统一配置为准。
- ASPIRE 按空闲 GPU 槽动态领取任务。任务级代码／框架失败持久化后，槽位立即领取下一任务，不原地重试、不退休；显式 resume 可重排失败 checkpoint。独立 Fix 模式要求所有任务的 Fix 评测完整，断点续跑也检查全队列。每个 worker 管自己的 resident Isaac 子进程，取消时结束整个进程组。
- `run.json` 保留首次启动时间、本次启动耗时和包含恢复间隔的全程墙钟；`aspire/report.json` 记录实际任务结果及请求/压缩/工具/执行时间与 token 统计。并发请求累计时间与墙钟分别记录。用量报告见[项目 token 与费用统计口径](../ours/accounting.md#token-cost)。

## CAP-X

### 运行 24 个单技能任务

使用 [DeepSeek 单技能配置](../../configs/benchmark/capx06_single_skill_deepseek_gpu2_7_4workers.yaml) 时，预检和运行应指定同一份配置。省略 `--config` 会选择默认的 Qwen 配置，模型后端和本地服务端口都会变化。

```bash
cfg=configs/benchmark/capx06_single_skill_deepseek_gpu2_7_4workers.yaml
bash scripts/benchmark.sh check --architecture capx --config "$cfg"
bash scripts/benchmark.sh run --architecture capx --config "$cfg"
```

这份配置使用评测 seed 25–48，共 576 个 trial。GPU 2 和 7 各运行一个任务，每任务 4 个 worker，最多同时运行 8 个 seed。如需总共 4 个 worker，在两条命令中都追加 `--gpus 2`。需要两张卡各分两个 worker、同时只跑一个任务时使用 `--gpus 2,7`。

Codex 版本由 [模型配置](../../configs/models/codex_deepseek.yaml) 固定。默认命令为 `codex` 时，优先使用 `~/.local/share/robolab/codex-<版本>/bin/codex`，找不到时查找 PATH。显式指定的 `ROBOLAB_CODEX_EXECUTABLE` 优先级最高。所有入口都校验版本。预检能检查部署和本地工具服务，模型账号、额度及推理结果仍需通过真实请求验证。

### 按 seed 调度和运行环境

[12 worker 配置](../../configs/benchmark/capx_single_skill_queue12.yaml) 使用 GPU 2、6、7，每张卡 4 个 worker。启用 `runtime.shared_seed_queue` 后，调度器按任务顺序将每个任务的 seed 25–36 放进同一队列。每个 worker 固定在一张卡上，完成一个 seed 后直接领取下一项。单次运行不会自动重试失败项。显式 `--resume` 会重新提交未完成项，因此仅需补测某个基础设施故障时，应使用独立的任务和 seed 子集，保留原始结果。

CAP-X 的每个候选使用独立的 Codex app-server。子进程的 Tokio 和 Rayon 线程池各设为 2，初始化握手最多等待 60 秒，受当前请求及 trial 的剩余时间约束。检查本地初始化故障可查看 `seed_N/model-requests/<请求>/codex_call_001/` 下的 `response.rpc.json` 和 `response.json`，核对失败阶段及模型是否收到请求。

本机驱动 580.95.05 下，Kit 附带的 Warp 1.7.1 查询 CUDA 设备 UUID 时会报错。正式 CAP-X 优先从 `~/.local/share/robolab/warp-1.8.1` 加载隔离安装的 `warp-lang==1.8.1`，使用独立编译缓存。该目录缺失时沿用 Kit 的版本。启动日志中的 `[CAP-X] Warp` 行可用于核对加载路径。

### 计时和结果核对

[统一配置](../../configs/benchmark/default.yaml)的 `capx` 段是所有正式任务唯一的 trial 配置。单技能使用 1800 秒，组合技能和 [Frozen 三组 CaP-X 对照](ASPIRE_FROZEN_RUNBOOK.md) 均使用 3600 秒墙钟时间。Frozen 每题固定使用全部 24 个 evaluation seed（25–48）。部署预设负责选择任务、模型与硬件，不能按任务修改时限。旧预设文件名中的 `_3600`、`_2700` 仅供历史脚本定位文件，当前预算以解析后的 `capx.trial_timeout_seconds` 为准。每任务 4 个 worker。

使用 Codex CLI + DeepSeek 时，[Codex 适配器](../../robolab/benchmark/codex_runtime.py)未向模型提交温度，回执为 `temperature_applied=false`。单技能和组合技能的九候选将相同输入独立发送九次。候选标签 0.1 至 0.9 和合成标签 0.2 仅表示 CaP-X 声明的参数。Frozen 单次生成声明 1.0，三组均使用服务端默认采样设置。

正式入口解析任务类型，worker 启动器按当前任务文件绑定同一套计时参数。启动时清除旧回放路径、分轮截止时间、旧实例列表和输出路径，并从当前配置设置种子、模型参数、执行环境和录像开关。

每次公开工具返回时，CAP-X 检查仿真器已缓存的终止标志。若已通过稳定判定且任务成功，立即结束隔离程序并进入结算，防止程序捕获运动禁用异常后继续调用查询工具直至超时。单次运动返回 True 不能触发这条路径。

按 trial 统计轮数时，使用 `timing/execution.jsonl` 的 `generation_start` 和 `code_start`，并与 `bounded_rounds.json` 的轮次列表和 `execution_started_at` 核对。单技能和组合技能的九候选及合成属于一轮推理。Frozen 三组使用 `capx.frozen`，每轮将头部、左腕和右腕三张当前 RGB 图像一起输入并生成一次，关闭合成与图像差分。返回 FINISH 或生成超时的轮次没有代码执行。

在运行目录的 `capx/<任务编号>/` 下可以核对实际生效值。

- `seed_N/stage-status.json` 记录 reset 后的起算时间和截止时间。正常结束时状态变为 `finished`。子进程处理总时限到期后标记 `timed_out`，随后保存结果。若子进程超过截止时间 15 秒仍未完成收尾且状态仍为 running，父进程会终止它并写入 `infrastructure-failure.json`。`seed_N/trial-progress.json` 记录最近一次代码提交、改写及结束计数。
- `<模型>/seed_N/bounded_rounds.json` 记录分轮执行、实际仿真步数和终止条件。当前单技能配置中 `simulation_step_limit` 和 `execution_seconds` 均为 `null`，`termination_terms` 仅含 `success`。
- 同目录的 `benchmark_results.json` 中，`benchmark_seed.seed_scene` 应与 `env_cfg.json` 的场景路径一致，`instance_id` 应等于 N。启动器和恢复流程只验收当前模型当前 seed 的单个 trial。`capx-state.json` 的 `complete` 表示评测已产出结果，`execution_success` 表示代码执行成功，任务是否达标看 `task_completed`。具体标准见[任务指令、资产与成功判定](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md)。

[执行循环](../../policies/cap-x/capx/envs/bounded_trial.py)在 reset 完成后启动计时。每个 trial 一次尝试、同一场景、最多 10 轮。代码生成、启用时的候选合成、代码执行、稳定等待、视觉反馈和改写共同消耗对应 trial 的总预算。单次模型请求允许连续静默 200 秒。每轮没有独立代码执行时限，也没有累计仿真秒数或步数限制。成功、明确结束、轮次用尽或总时限到达均会结束 trial，单轮代码可能耗尽剩余时间。

[模型请求](../../robolab/benchmark/model_completion.py)使用 `capx.model_request_seconds` 控制连续静默时间。单技能和组合技能的视觉差分、并行候选、最终合成各自计时。Frozen 在同一请求内发送图像和生成代码。排队和本地初始化消耗 trial 总时间。Codex CLI 从模型 turn 启动后计时，收到推理增量、正文增量、有效输出计数增长或对应消息开始与完成事件时刷新。Harness 从准入后计时，收到推理或正文增量时刷新。连接保活不刷新计时。只要流持续有进展，单次生成可以超过 200 秒，仍受原 trial 截止时间限制。服务端未对外发送的内部推理无法被客户端观测。

Codex 返回 `max_output_tokens` 截断且原会话仍可用时，在同一线程续写一次，沿用原截止时间。续写失败不会重新提交整条请求。两次输出的用量合并记入原生调用。

连续静默满 200 秒时中断当前请求。清理后如 trial 有剩余时间且未取消，使用新会话和相同输入重发该条请求一次。不会重置场景、重跑已完成的候选、延长 trial 或将半截回答交给执行器。每次请求单独保留审计记录。第二次仍静默时，该请求按超时处理。Codex 的 `response.json` 中 `idle_timeout` 标记静默超时，`progress` 记录启动、首次推理、首次正文、最后活动及中断时间中实际观测到的项目。旧运行的 200 秒为固定请求上限，统计时应区分两种配置。

查超时先对照 `bounded_rounds.json` 中的错误路径与 `seed_N/model-requests/<请求>/response.json`。单个候选超时仍可能完成合成。`active_seconds` 记到终态或本地观察结束，[中断与用量结算](../../robolab/benchmark/codex_cli_agent.py)会带来额外耗时。`duration_ms` 还包括等待准入和清理。若 `usage_unknown=true`，不能把计数器中的零解释为模型没有输出。若 `max_tokens_enforced=false`，配置中的 `max_tokens` 没有作为硬上限执行。

CAP-X 可在 `services.contact_graspnet_replicas` 配置额外的 Contact-GraspNet 服务地址列表。使用与主服务相同的模型版本，每个进程独立加载模型。启动前检查所有地址，按每个调度队列中的 worker 序号轮流分配主服务及副本。没有配置副本时使用原服务。服务地址由部署环境提供，运行器不会自行占用额外 GPU 或重启现有服务。

检查工具开销时读取 `tool_trace/<工具名>_<序号>.json` 的 `timing`。快速模式也保留这些数字。运动工具记录仿真步数、环境步进和额外录像采集时间。规划器提供分段信息时还记录规划与执行时间，后者和环境步进时间有重叠。抓取采样记录视觉预测缓存命中、请求和批量 IK 耗时。服务升级后会额外返回排队时间及预测时间，旧服务缺少这两项。HTTP 时间包含服务耗时，不能重复相加。

[适配器](../../policies/cap-x/capx/envs/simulators/lift2_robolab.py)在创建环境前关闭 Isaac 的 `time_out`，并使上层代码执行环境跳过累计步数截断。真实步数、状态、稳定窗口及终态判定继续生效。未改写任务类的默认 episode 长度。历史轨迹回放有单独的预算。受控边界测试从计数器 4495 开始，两次提交含稳定补步后分别到达 4526 和 4559，均未被截断，后续导航终态正常通过。

上游 CaP-X 的[调度器](https://github.com/capgym/cap-x/blob/0743b9ca7b87d98c632f8076ee7d278f72b0d7a3/capx/envs/runner.py#L39-L40)给每次尝试 1000 秒，超时最多尝试 3 次。[多轮循环](https://github.com/capgym/cap-x/blob/0743b9ca7b87d98c632f8076ee7d278f72b0d7a3/capx/envs/trial.py#L650-L660)在 reset 后重启总计时，[执行环境](https://github.com/capgym/cap-x/blob/0743b9ca7b87d98c632f8076ee7d278f72b0d7a3/capx/envs/tasks/base.py#L263-L285)另读后端步数上限。以上仅用于解释上游行为。

## 入口与恢复

```bash
scripts/benchmark.sh plan --architecture aspire --config configs/benchmark/default.yaml
scripts/benchmark.sh run --architecture aspire --config configs/benchmark/default.yaml --output outputs/example
scripts/benchmark.sh run --architecture aspire --config configs/benchmark/default.yaml --output outputs/example --resume
```

恢复保留已完成阶段、会话与 seed 结果；不兼容的源码或部署变更会拒绝恢复。Ours 仅允许已明确登记且通过校验的源码迁移。GPU 分配和 worker 数调整另记调用审计；正式对比必须固定同一并发配置。三种方法均记录共享评测、导航、运动、工具、模型运行层及各自实现的源码哈希。旧运行目录保留，不把历史结果改写为新版本结果。

受控调度测试、真实 Harness 协议测试与 Isaac 接口验证分别证明不同边界，均不能代替完整 24 任务正式评测。

请求统计保留传输层逐请求账本，收到服务端 usage 即记录，避免等待 Harness 完成汇总时丢失已测量 token。没有收到的 usage 标为未知；不补估为零，也不因此重跑 Agent。

## 公共执行条件

三种方法在共享 Isaac runtime 初始化时预加载同样的两份固定机器人导航碰撞模型，耗时单独记录，位于策略预算之外；只复用机器人自模型，场景占据图和关节姿态相关缓存仍按各自生命周期维护。每次 episode 开始清空对象搜索结果与诊断，并重置 CuRobo 自有随机采样器。清除启动 shell 遗留的 ROBOLAB_LIFT2_* 机器人参数覆盖，使用版本化源码默认值；数值线程统一为 1、Python hash seed 为 0，策略子进程的 Python/NumPy 随机状态每 episode 固定初始化，CAP-X 同一 episode 的后续代码轮次不重置。Kit 文件监视与 path-stat 缓存统一关闭。

Cap-X、ASPIRE、Ours 的 Agent 程序共用 PublicPolicyExecutionMixin/PolicyProcess 和公开 API RPC，禁止访问仿真内部、资产或私有文件。CAP-X 保留连续场景中的多轮变量状态；显式手写诊断模式仍保留原有后端访问。Ours 仅在 development 为相机增加实例分割，validation 和 held-out 使用普通相机。各阶段均不创建夹爪接触传感器。私有诊断原文保存在任务审计中，不进入可复用技能库 lineage。
