# Isaac Sim 场景、并行与性能调研及本项目加速方案

调研对象：`/home/lyt/benchmark_new/RoboLab`、`/home/lyt/benchmark_new/EBench`、`/home/lyt/benchmark_new/RoboDojo`，并与当前 `My_Project`（Isaac Sim 5.0 / Isaac Lab 2.2 / ARX Lift2 / CuRobo）对照。

## 摘要结论

这几个项目并没有一个可以直接证明“所有高模碰撞都被自动简化”的统一魔法配置。它们的速度主要来自四件事：

1. 使用 Isaac Lab 的向量化 `num_envs`，把同一任务的多个环境放在一个进程/GPU 中批量 step；
2. 评测时 headless、降低渲染频率、避免保存不必要的视频；
3. 场景按“动态物体、运动学物体、静态物体、接触关注物体”分层，而不是把每个场景 prim 都注册成动态刚体；
4. GPU 不够时使用多个独立 worker/进程/节点，每个 worker 绑定一张 GPU，任务在 worker 之间分片。

对本项目最可靠的路线是“双层并行 + 两级场景”：

- **进程级并行**：多个 Isaac Sim worker，每个 worker 独占一张 GPU，任务/场景按 worker 分片；
- **单进程向量化并行**：每个 worker 内运行尽可能多的同构环境 `num_envs`；
- **场景轻量化**：视觉高模保留，Physics 仅保留机器人、任务对象和结构化低模静态代理；非目标门/抽屉冻结；
- **评测模式与演示模式分离**：批量评测 headless、低 render frequency、video off；调试时才开启 GUI/视频。

不能直接照搬其他项目的最大 `num_envs`。上限由 GPU 显存、相机数量和分辨率、机器人关节数、接触传感器、场景碰撞形状、策略推理显存共同决定，必须在你的机器上做二分压测。

## 调研证据

### RoboLab

RoboLab 是最接近当前项目架构的参考：Isaac Lab 环境、USD 场景、CuRobo、DROID/Franka/Lift2 路由。

**场景处理方式**

- `robolab/core/scenes/utils.py` 用 `UsdFileCfg` 导入整个 USD 场景，然后通过 `get_usd_objects_info()` 区分 dynamic、kinematic、static body。
- 动态刚体按 `RigidObjectCfg` 注册；kinematic 和 static 多数按 `AssetBaseCfg` 注册，避免把所有场景物体都当成独立动态对象。
- 任务可以传 `objects_of_interest`；只有关注对象才加入可查询/接触对象集合。任务的 `contact_object_list` 用于生成接触传感器。
- 但场景导入配置当前仍写有 `activate_contact_sensors=True`，机器人配置也启用了接触传感器；这说明它是“按关注对象过滤接触”的设计，而不是“整个场景完全没有传感器”。
- RoboLab 的 scene 文档要求场景 USD 只包含物体和固定装置，不包含机器人、光照和背景；资产通过相对 payload/reference 复用。提供 settling、metadata、截图和统计脚本，但没有看到一个通用脚本自动把任意高模场景全部转换为碰撞代理。

**并行方式**

- `robolab/eval/runner.py` 支持 `--num-envs`，同一进程中批量 rollout；总 episode 数为 `num_runs * num_envs`。
- `robolab/core/environments/runtime.py` 将 `num_envs` 传入 Isaac Lab，并默认 `use_fabric=True`，减少频繁 USD 读写开销。
- 注册路由通常使用 `decimation=8`、`render_interval=8`；也就是物理以更高频率运行，但观测/渲染不必每个物理子步都更新。
- 评测文档明确建议优先提高 `num_envs`，显存不足时再增加串行 `num_runs`。

**可量化上限**

RoboLab 自带的 [env_vram_size_guide.md](../RoboLab/docs/env_vram_size_guide.md) 给出了单张 48 GB L40、headless 条件下的实测上限：大量简单任务可到 `num_envs=100`，多数任务在 70–90，较重任务约 60。该表是按 OOM、PhysX GPU kernel failure、Vulkan render graph failure 等日志判定的上限，不是保证稳定吞吐的推荐值，也不是 Lift2 厨房场景的上限。

RoboLab 文档还写明：120 个 benchmark 任务约 40 GPU 小时（假定推理 step 约 200 ms），平均速度约 1.4 it/s。这是包含策略推理的端到端参考，不能直接当作纯 PhysX FPS。

### GenManip（EBench 的 Isaac Sim 服务端）

EBench README 明确说明 Isaac Sim 服务端和任务配置由 GenManip 提供，因此实际场景处理必须看 `/home/lyt/benchmark_new/GenManip`：

- `genmanip/core/evaluator/isaac_worker.py` 每个 Ray actor 启动一个独立 `SimulationApp`，设置 `headless`（非 local 时）和 `multi_gpu=False`，并把 `/physics/cooking/ujitsoCollisionCooking` 设为 false。
- `IsaacWorkerPool` 用 Ray 管理 worker；`@ray.remote(num_gpus=NUM_GPUS_REQUIRED_PER_JOB)` 为每个 worker 申请 GPU 资源。代码以约 20 GB/job 估算单卡可放置的 worker 数，`max_workers = int(world_size / NUM_GPUS_REQUIRED_PER_JOB)`，因此“最大 worker 数”是资源调度上限，不是物理稳定性上限。
- GenManip 有明确的 USD 资产预处理工具：`standalone_tools/for_developper/assets_process/articulation_preprocess.py` 支持 `convexHull`、`convexDecomposition`、`sdf`、`meshSimplification`、`PhysxMeshMergeCollisionAPI`；`merge_usd.py` 设置 convex hull vertex limit=64；`export_usds_from_usds.py`/`export_usds_from_scene.py` 使用 CoACD 生成分解碰撞网格。这是“离线生成简化 collider”，比运行时用一个整物体 AABB 更成熟。
- `genmanip/utils/loader/scene.py` 默认对导入对象使用 `convexDecomposition`，并在 `collision_utils.py` 配置 hull 数、误差和 shrink-wrap。说明它们通常保留视觉 mesh、另备碰撞近似体，而不是每步用渲染高模碰撞。

因此，GenManip/EBench 的场景简化证据比 EBench 项目入口更直接：**碰撞近似和合并是在资产预处理阶段完成的，运行时 worker 主要负责加载已经处理过的资产**。

按这段代码的估算，48 GB GPU 的资源上限大约是 2 个 worker/GPU，24 GB 约 1 个，80 GB 约 4 个；实际 Isaac Sim 显存、策略模型和相机通常会让安全值更低。GenManip worker 本身是独立 SimulationApp，不能把这个 worker 数误认为一个进程内的 `num_envs` 上限。

### EBench

EBench 仓库本身主要是评测入口和 baseline；Isaac Sim 服务端和任务配置在其 GenManip 依赖中。README 给出的事实是：

- Isaac Sim 在服务端运行，模型侧是轻量 client；
- 完整验证集约 794 条评测任务，README 宣称 8× RTX 4090 约 30 分钟完成一轮；
- `scripts/run_xvla_eval.sh` 按 `WORKER_IDS` 启动多个独立 Python worker，并可通过 `GPU_IDS` 为 worker 设置 `CUDA_VISIBLE_DEVICES`；多主机只需共享 `RUN_ID`、分配不重叠的 worker id。

这说明 EBench 的主要扩展方式是**服务端 worker/多 GPU 横向扩展**，而不是在一个 Isaac Sim 进程里无限增加环境。仓库公开内容没有给出统一的场景 collider 面数、每场景 PhysX shape 数或单 worker `num_envs` 上限，因此不能据此断言它比当前项目单环境更轻。

### RoboDojo

RoboDojo README 明确把“heterogeneous parallel simulation”作为卖点：可以在 Isaac Sim 上并发运行不同任务、场景和进程。

**场景与物理**

- 场景由 `env_cfg/scene/*.yml`、任务 YAML、机器人 YAML 和对象/布局资产组合；默认场景配置包含 Room、Table、Ground、Background 等。
- `env_cfg/scene/default.yml` 的默认示例为 `dt=0.004`、`decimation=1`、`render_interval=10`、`scene.num_envs=10`、`env_spacing=7`。这不是所有任务的固定值，但说明评测默认把渲染间隔拉大。
- `utils/pipeline_utils.py` 会按任务类型限制随机 clutter 任务的环境数（默认 `clutter_env_limit=5`），并可按任务关闭机器人 self-collision。
- `src/eval_client/main.py` 将 `num_envs` 写入 `sim.scene.num_envs`；如果 policy 的 `eval_batch=false`，会强制降为 1；随机任务还会应用上限。RoboDojo 的限制说明了：环境数不只由 Isaac Sim 决定，还受策略接口是否支持 batch 和场景随机化成本影响。
- `scripts/eval_policy.sh` 以 `--headless` 启动 Isaac Sim，并从 YAML 读取 `render_interval` 和 `num_envs`。非 headless 多次重建环境会有 RTX viewport/GPU 显存泄漏风险，官方 workaround 是批量评测使用 headless。

**并行方式**

- 同一进程内：`num_envs` 向量化环境。
- 同一主机多进程：`robodojo.sh`/`eval_policy.sh` 按 policy/env GPU 启动不同评测客户端。
- 多主机：由 XPolicyLab/评测调度层分配任务；每个进程绑定独立 `env-gpu`，失败可重启并通过 run id/resume manifest 续跑。

RoboDojo 的论文链接为 [arXiv:2607.04434](https://arxiv.org/abs/2607.04434)，README 同时引用 RoboTwin 2.0 和 MagicSim。仓库和论文摘要强调的是统一评测、异构并行和可复现配置；没有证据表明它把所有视觉高模自动降面后再做物理，因此不要把“并行”误解为“单环境物理成本很低”。

## 与当前 My_Project 的对比

| 维度 | 当前 My_Project | 参考项目可借鉴做法 | 判断 |
|---|---|---|---|
| 场景导入 | `AssetBaseCfg + UsdFileCfg` 整体导入，开启 contact sensors | RoboLab 也整体导入 USD，但另外 scrape dynamic/kinematic/static；RoboDojo 用 YAML 分层配置 | 当前需要增加“物理关注集合”，不能只靠整场景导入 |
| 目标关节 | 冰箱/微波炉/空气炸锅/抽屉等在 USD 中有刚体和关节 | RoboLab 只把任务关注对象作为 contact/query 重点；RoboDojo 按任务配置 | 当前应冻结非目标关节，并只保留目标 articulation 链 |
| 碰撞代理 | 新增脚本目前为匹配资产生成单 AABB Mesh | 参考项目未显示通用单 AABB 自动化；工程上通常使用资产 collider/primitive | 单 AABB 对门/抽屉有堵塞风险，必须改多 Box/专用 proxy |
| CuRobo | 目前主要按 Mesh 提取并 `update_world()` | 参考项目强调 CuRobo，但没有证据显示统一 primitive pipeline | 应将 Cube 直接转 Cuboid，并缓存静态 world |
| 接触传感器 | 场景 `activate_contact_sensors=True`，目标/机器人接触逻辑较多 | RoboLab 按 `contact_object_list` 建 batch 和 pairwise sensor；RoboDojo 可按任务减少 | 这是当前最可能的隐藏开销之一 |
| 物理/动作频率 | 当前注册常见 `dt=1/120`、`decimation=8`，约 15 Hz action | RoboLab 常见 decimation/render interval 8；RoboDojo 示例 dt 0.004、render 10 | 频率不一定异常，瓶颈更可能是资产、sensor、推理和视频 |
| 单进程并行 | 已有 `num_envs` 接口，但需确认 full-scene/Lift2 路由实际传递 | RoboLab 实测 L40 多数任务 70–100；RoboDojo 默认示例 10，按任务限制 | 具备基础，需做本项目专属压测 |
| 跨任务并行 | 当前主要按任务循环 | EBench/RoboDojo 用 worker + GPU 分片 | 应增加多进程调度，不要在一个进程混合不同 scene reset |

此外，当前 `InteractiveSceneCfg` 路径里使用的是 `replicate_physics=False`。这会优先保证每个环境的物理实例独立，但可能增加初始化和内存；是否改为 `True` 必须在静态场景、无随机化和关节目标不共享的前提下 A/B 测试，不能直接照搬。

## 为什么当前项目可能比参考项目慢

不能仅凭“都使用 Isaac Sim”判断速度。当前项目的潜在额外成本包括：

- 厨房 payload 中大量高面数 Mesh 仍带 CollisionAPI；
- 非任务门、抽屉、洗碗机等保留动态刚体/关节，可能参与 broad/narrow phase；
- 场景导入整体开启 contact sensors；项目接触传感器会生成 batch、pairwise 和对象间传感器；
- Lift2 articulation 的 solver position iterations 较高（当前代码约 128），全局 CCD 也开启；
- CuRobo 将碰撞 Mesh 转换后更新 world，若静态世界每个 episode 重建会有额外成本；
- 视频、相机和非 headless viewport 会把 GPU/CPU 预算从 PhysX 抢走；
- 单环境 action loop 还包含策略推理、观测转换、日志和视频编码，不能把端到端慢全部归因于碰撞。

因此应先 profile 再改参数：分别测 scene load、PhysX cooking、physics step、sensor、CuRobo、policy inference、render/video，而不是只看总耗时。

## 面向本项目的可靠实施方案

### A. 先做两条评测模式

**Fast benchmark mode（默认）**：

- `--headless`；
- `video_mode=none`，只在失败样本抽取视频；
- `render_interval` 设为 8–16，物理仍按稳定频率运行；
- 关闭调试可视化、viewport camera 和多余 observation camera；
- `use_fabric=True`；
- 静态 CuRobo world 只构建一次，任务目标变化时增量更新。

**Debug/visual mode**：

- 单环境或极少环境；
- GUI、视频、debug draw 全开；
- 用于检查门/抽屉可达性和穿模，不用于吞吐基准。

### B. 场景物理分层

建议目录/manifest 只维护资产类别，不维护每个任务的完整 Physics 参数：

```text
assets/scene_assets/
├── visual_only/    # 只渲染：灯、装饰、背景
├── static_proxy/   # 固定结构：墙、地面、台面、柜体外壳
├── articulated/    # 门、抽屉、电器；默认冻结
└── dynamic/        # 苹果、盘子等任务动态物体
```

脚本生成 override layer 的方向可以保留，但规则应补充：

- `proxy_mode: asset_proxy | boxes | convex | mesh`；
- `dynamic_targets` 或 `articulation_target`；
- `clearance`/door-sweep 区域；
- 代理最大尺寸、最大三角形数、允许的碰撞 margin；
- 未匹配资产清单和每个 prim 的 action report。

**重要**：对门、抽屉、开放柜体禁止直接使用单整体 AABB。优先资产自带 collision proxy，其次用多个 Cube/Box 组成侧板、顶板、底板和后板，并为空间扫掠区域留空。

### C. ContactSensor 最小化

当前接触逻辑应改成按任务对象白名单：机器人手指/末端 + 当前任务对象 + 必需支撑面（通常 table/ground）。不要为所有背景对象生成 pairwise sensor 或保留长历史。建议先将 `history_length` 从 6 做 A/B 测试，并统计传感器数量和每步耗时。

### D. CuRobo 优化

扩展场景提取器：

- USD Cube → Cuboid；
- Sphere/Capsule → primitive；
- 复杂障碍才转 Mesh；
- 静态结构缓存，只有动态目标/障碍变化时更新。

这样既减少 Mesh 顶点拷贝，也避免每个环境重复构建完全相同的静态碰撞世界。

### E. 并行架构

采用“GPU 数 × 每 GPU 环境数”的容量模型：

```text
总并发 episode ≈ worker 数 × num_envs_per_worker
```

- 一个 worker = 一个 Isaac Sim 进程 + 一张 GPU（最稳妥）；
- worker 内使用同构任务/同一 scene 类型，`num_envs` 才能真正向量化；
- 不同任务/不同场景放到不同 worker，避免反复 `new_stage()` 和资源互相污染；
- 同一 GPU 上多个 Isaac Sim 进程只在实测确认显存和上下文开销可接受后使用，默认不要这样做；
- 多 GPU 用 `CUDA_VISIBLE_DEVICES`/`--device` 明确绑定，日志按 worker 分开；
- 大任务拆成若干 batch，使用 `num_runs` 或调度队列续跑，不追求一次把所有 episode 塞入显存。

建议调度顺序：先每 GPU 运行一个 worker，测 `num_envs=1,2,4,8,16,...`；达到 OOM 或吞吐拐点后回退 20–30%，再横向增加 GPU worker。并行上限取以下约束的最小值：

```text
N_safe = min(N_VRAM, N_PhysX, N_camera, N_policy_batch, N_stability)
```

参考值只能作为起点：RoboLab 的 L40 headless 表显示简单任务可到 100，但你的 Lift2 厨房 full-scene 很可能远低于此；RoboDojo 默认示例为 10 并按任务限制；EBench 的 8×4090/30 分钟是多 worker 吞吐，不是单 worker 上限。

### F. 逐步压测矩阵

固定任务、随机种子、策略和 GPU，依次测试：

1. 原始场景、`num_envs=1`；
2. 仅关闭非目标刚体/关节；
3. 再换静态碰撞代理；
4. 再关闭背景 ContactSensor；
5. 再启用 headless/video off；
6. 最后增加 `num_envs` 和多 worker。

每次只改变一个因素，记录：stage load、PhysX cooking、physics step P50/P95、action step、CuRobo update、policy inference、render/video、GPU 显存、active shapes、sensor 数量、成功率和穿模次数。

## 建议的初始容量策略

在没有本机数据前，不给“最大能开多少”做虚假承诺。可以采用保守起点：

- Lift2 厨房 full-scene：每 GPU 先从 `num_envs=2` 或 4 开始；
- 关闭视频、headless、静态代理和 sensor 裁剪后，按 2 倍递增压测到 8/16/32；
- 选择吞吐（episodes/s）最高且 P95 physics step 不恶化、显存留有 20% 余量的点；
- 若单环境仍很慢，优先继续减碰撞/sensor/CuRobo 开销，而不是盲目增加并行；
- 多 GPU 时每卡一个 worker，worker 内使用上述安全 `num_envs`，总吞吐近似线性但需考虑策略服务器带宽。

## 论文和公开资料的正确解读

- RoboLab 本地文档提供了可复现实测的 `num_envs` VRAM ceiling，这是最有用的工程证据，但它针对 L40、headless 和特定任务/策略。
- RoboDojo 的 [RoboDojo 论文](https://arxiv.org/abs/2607.04434)强调 heterogeneous parallel simulation 和配置驱动场景，支持“多进程/多任务调度”的方向；论文摘要没有给出你的厨房资产级 collider 面数或单环境 PhysX 成本。
- EBench README 明确给出 8×4090 完整验证约 30 分钟及 worker 分片脚本；其论文在当前仓库 README 中标为即将发布，因此不能从“论文”获得尚未公开的场景简化细节。
- 三者都不能作为“他们一定比当前项目快”的直接证明。可迁移的是架构和测量方法，不是未经验证的绝对 FPS。

## 最终执行优先级

1. **本周先完成 profile**：把当前单环境耗时拆成 load/cooking/physics/sensor/CuRobo/inference/render。
2. **立即切 Fast benchmark mode**：headless、video off、render interval 提高、禁用 debug draw。
3. **实现并验证 articulated 专用 proxy**：多 Box/资产 proxy/clearance；暂不扩大单 AABB 使用范围。
4. **裁剪 ContactSensor**：只保留手指、任务对象和必要支撑面。
5. **实现 Cuboid primitive 和静态 world cache**。
6. **做单 GPU `num_envs` 二分压测**，保存每个任务的 `N_safe` 配置。
7. **增加多 GPU worker 调度**，每 worker 一张 GPU、任务分片、独立日志和失败重试。
8. **最后调 solver/CCD/decimation**，用成功率和穿模回归保护物理正确性。

验收标准不是“脚本生成成功”，而是：在相同任务成功率和观测协议下，单 GPU episode 吞吐明显提升；目标门/抽屉可完成规定运动；非目标关节不漂移；机器人不穿模；并行环境在显存和 PhysX 稳定性范围内持续运行。

## 针对你的最终实验矩阵的并行设计

你的实验不是“25 个完全不同的大场景”，而是：

- 6 个固定场景变体：F1-A、F1-B、F2-A、F2-B、F3-A、F3-B；
- 25 个任务；
- 每个任务有多个 seed；同一任务的不同 seed 只改变小物体位姿/朝向、门抽屉初始开度、光照或导航起点，大型家具布局和房型不变；
- CaP-X 312 trials、ASPIRE 488 trials、Ours-Final 488 trials，另有 Ours 开发阶段 336 trials，正式和开发合计约 1624 trials。

这类矩阵最适合“按场景分组、按任务分组、seed 批量化”，而不是每个 seed 都新建 Isaac Sim 进程。

### CAP-X 与 ASPIRE 的原版并行方式

原版 CAP-X 和 ASPIRE 的代码都提供 `num_workers`，但它们的 worker 语义与 Isaac Lab 的 `num_envs` 不同：

- `capx/utils/parallel_eval.py` 使用 Python `spawn`，支持动态共享队列 `run_parallel_dynamic()` 和“每个 worker 初始化一次环境、随后重复取 trial” 的 `run_parallel_with_setup()`；
- `capx/envs/runner.py` 在 `num_workers>1` 时为每个 worker 创建一个环境实例，trial 完成后复用该环境，避免每个 trial 重新加载场景；
- ASPIRE 复用了同一套结构，`aspire/sim/cap/utils/parallel_eval.py` 明确把昂贵的 environment setup 放在 worker 初始化阶段，随后动态领取 trial，避免固定切块造成长尾；
- 两者的并行单位通常是“一个 trial/seed 一个 worker 任务”，不是在同一个物理世界中同时推进很多 Isaac Lab env。ASPIRE 的 B1K 运行路径使用 OmniGibson，部分配置也支持 RoboSuite/MuJoCo；因此不能把它们的 `num_workers` 直接当作 Isaac Sim `num_envs`。
- 两者默认使用 headless 批处理；视频录制是可选项，开启后会显著降低吞吐。ASPIRE 文档中的单 trial 时间包含场景加载、推理和视频/感知开销，不能与纯 PhysX step 时间直接比较。

可迁移的核心经验是：**昂贵仿真环境在 worker 内只创建一次，seed/trial 在同一环境中复用；使用动态队列平衡不同长程任务的时长；每个 worker 单独记录日志并能超时/杀死卡死进程。**

### 推荐的三层调度模型

建议把你的评测器设计成三层，而不是让 CaP-X、ASPIRE 和 Ours 各自发明一套并行逻辑：

```text
实验矩阵（method, scene_id, task_id, seed）
        │
        ├─ 任务调度层：按 GPU 分配 scene/task batch，动态队列防止长尾
        │
        ├─ Isaac worker 层：每 GPU 一个 Isaac Sim 进程，场景加载一次
        │       └─ 同一 worker 内 num_envs 个同构 env，seed 向量化 reset/step
        │
        └─ 策略/技能层：CaP-X、ASPIRE、Ours 作为可替换 policy client
```

一个 worker 的推荐生命周期：

1. 启动一次 Isaac Sim（headless、Fabric、优化后的 USD）；
2. 加载一个 `scene_id`（例如 F1-A）及一个任务所需的静态碰撞代理；
3. 创建 `N_env` 个环境，给每个 env 分配不同 seed；
4. 批量 reset/step，完成该任务的 seed batch；
5. 只重置小物体、门/抽屉初始状态和随机光照，不重新加载大型家具 USD；
6. 同一场景下切换下一个任务时，若机器人、相机和静态场景兼容，只更新任务对象/目标/skill state；若需要不同 articulation 拓扑，再销毁并重建 worker；
7. 动态队列领取下一个 `scene_id × task_id × seed_batch`，写出 per-trial 结果。

### 不同方法的公平并行方式

CaP-X、ASPIRE 和 Ours 的并行度必须用同一套外部 trial manifest 控制：

- 每行唯一键：`method/scene_id/task_id/seed`；
- 三种方法读取同一批 seed，不允许某个方法因为失败而跳过 seed；
- 结果按唯一键写 JSONL，支持断点续跑；
- 统一 headless、相机分辨率、render interval、视频策略和 timeout；
- 如果 CaP-X/ASPIRE 只能单环境运行，不要为了“看起来一样”强行降低 Ours 的向量化能力；应分别报告 `episodes/s`，同时保证每个 trial 的物理和观测协议一致；
- 记录“环境创建时间”和“trial 执行时间”两项，避免某个方法重复加载大场景却把加载时间隐藏掉。

### 场景缓存与 seed 批处理的关键边界

由于同一任务不同 seed 的大型场景完全不变，最有价值的优化是：

- 预先为 6 个 scene 生成优化 USD/碰撞代理并缓存；不要每个 seed 运行 USD 优化脚本；
- 一个 worker 尽量连续处理同一 `scene_id` 的多个任务/seed；
- `num_envs=N` 时，让 N 个 env 使用 N 个 seed，初始小物体和门/抽屉状态通过向量化 reset 写入；
- 静态 CuRobo world、房间几何、家具代理和材质缓存跨 seed 复用；
- 只在任务确实改变 articulation 目标集合时更新动态碰撞白名单；
- F1-A/B 只用于 Evolution/Validation，F2/F3 只在 Frozen Test 阶段进入队列，调度器不能混淆阶段造成数据泄漏；
- 任务内 seed 顺序可以打乱以做负载均衡，但最终结果必须按 manifest key 聚合。

### 你应该如何选并行维度

对你的矩阵，优先级如下：

1. **同一 scene + 同一 task 的不同 seed → `num_envs` 向量化**。这是最省场景加载成本的维度。
2. **同一 scene 的不同 task → 同一个 worker 串行切任务**，只要任务拓扑和机器人配置兼容；避免 25 个任务各自重新加载同一房间。
3. **不同 scene（F1-A 到 F3-B）→ 不同 worker 或 worker 的长生命周期切换**。如果场景切换必须 `new_stage()`，优先使用独立 worker，避免污染和显存碎片。
4. **不同方法 → 独立进程/策略服务**。不要让 CaP-X、ASPIRE 和 Ours 共享同一个可变环境实例。
5. **不同 GPU → 每 GPU 一个 Isaac worker 起步**。确认显存余量后，才考虑一张卡多个轻量 worker。

不推荐把 6 个房型、25 个任务和所有 seed 一次性塞进一个 `num_envs` 张量：不同任务的 episode 长度、相机/关节拓扑、动态对象集合不同，会导致 padding、条件分支和 reset 复杂度抵消向量化收益。

### 容量估算与建议起点

设每 GPU 的安全环境数为 `N_safe(scene, task, method)`，则：

```text
并行吞吐 ≈ GPU 数 × worker_per_GPU × N_safe × 有效利用率
```

你的安全值应按最重组合（通常 F2/F3 长程 + Lift2 + 相机 + 门/抽屉）确定，而不是按空场景或 Pick & Place 确定。建议：

- 每 GPU 先启动 1 个 worker；`N_env=1,2,4,8,16` 逐级压测；
- 取吞吐拐点而不是 OOM 边界，至少保留 20% 显存；
- 先为每个 scene/task 记录 `N_safe`，再在调度器中取该 batch 的最小值；
- 长程任务按预计 wall time 动态调度，不要静态平均切 25 个任务；
- 小于 `N_safe` 的尾批次允许 padding，但结果写入时必须过滤 padding env；
- 如果策略服务不支持 batch，则该方法的 `N_env=1`，通过多 worker/GPU 扩展；
- 若一个 worker 内的 GPU 利用率低而显存富余，再测试同卡 2 worker；任何 PhysX/CUDA 错误都回退到 1 worker/GPU。

### 按最终 benchmark 文件核对后的任务量

`Long Horizon with Skill Evolution Benchmark FINAL ...md` 中的阶段与场景边界应作为调度器的唯一事实来源，不能把 25 个任务都当成 Frozen 场景：

| 阶段 | 任务数 | 场景范围 | 每任务 seed | 阶段 trials（单方法） |
|---|---:|---|---:|---:|
| Stage 1 Atomic Evolution + Validation | 12 | F1-A / F1-B | 12 + 6 | 216 |
| Stage 2 Multi-Skill Evolution + Validation | 4 | F1-A / F1-B | 8 + 6 | 56 |
| Stage 3 Frozen Test | 9 | F2-A/B、F3-A/B | 24 | 216 |
| **合计** | **25** | **6 个固定场景变体** | — | **488（完整跑该方法）** |

正式实验分配为：CaP-X 312、ASPIRE 488、Ours-Final 488；Ours 一周开发迭代另有 336，因此全项目 1624 trials。调度器必须保存 `stage` 与 `method` 字段，不能仅用 `task_id` 推断是否允许更新 skill library。

推荐将 6 个场景视为一次生成、长期复用的缓存单元：

```text
optimized_usd/F1-A.usda ... optimized_usd/F3-B.usda
      └─ worker 启动时各加载一次
         └─ seed batch 只改变小物体/开合度/光照/导航起点
```

同一 `scene_id` 的任务应尽量在同一长期 worker 中完成；只有 articulation 拓扑或相机集合不兼容时才重建 worker。这样 Frozen 的 24 个 seed 不会重复 USD parse、PhysX cooking 和 CuRobo 静态 world 构建。

## 建议新增的统一 manifest

建议为三种方法共用一个 manifest（YAML/JSONL 均可）：

```yaml
- method: ours
  stage: frozen
  scene_id: F2-A
  task_id: T8
  seeds: [0, 1, 2, 3, 4, 5]
  usd: assets/optimized/F2-A.usda
  physics_profile: lift2_fast_v1
  num_envs_hint: 4
  video: false
```

调度器根据 `scene_id` 聚合、根据 `task_id` 设置目标 articulation、根据 `seeds` 切成 batch；`num_envs_hint` 只是建议值，最终需受实测 `N_safe` 限制。manifest 还应保存 commit、资产版本、Isaac Sim/Isaac Lab 版本、GPU、随机种子和配置 hash，保证三种方法可复现比较。

为支持长期 worker 和公平复现实验，建议增加以下字段：

```yaml
- trial_id: ours__frozen__F3-B__T9__s017
  method: ours                 # capx | aspire | ours
  stage: frozen                # atomic | composition | frozen | dev
  scene_id: F3-B
  task_id: T9
  seed: 17
  seed_batch: 4                # 同一 scene/task 可向量化的 batch
  reset_signature: T9-v3       # reset 时需更新的对象/关节集合
  policy_batchable: true
  timeout_s: 1000              # 最终 benchmark 定义的是秒，不是物理 step 数
  video: false
  worker_gpu: auto
```

外部调度器按 `scene_id + reset_signature + policy_batchable` 聚合，再切成 `seed_batch`；不要按文件列表静态平均切分。每个 worker 从共享队列原子领取一个 batch，完成后立即领取下一个，以吸收 T7/T8/T9 等长程任务的尾部延迟。

最小调度伪代码（描述接口，不要求现在改主代码）：

```python
queue = group_by_scene_task_seed(manifest)
for gpu in gpus:
    start_worker(gpu, headless=True, scene_cache=True)

worker(scene_id, batch):
    load_once(optimized_usd[scene_id])
    for task_id, seeds in batch:
        reset_vectorized(task_id, seeds)  # 不 new_stage()
        step_until_done_or_timeout(timeout_s=1000)
        write_jsonl(method, stage, scene_id, task_id, seeds)
```

`start_worker` 默认采用“一张 GPU 一个 Isaac Sim 进程”。如果 CaP-X/ASPIRE 的策略接口不能 batch，则将 `seed_batch` 固定为 1，通过更多 worker 扩展；不要因此改变物理、相机或 timeout 协议。

## 对你这个项目的落地顺序

1. 从 6 个房型分别生成一次优化 USD，并对每个可操作门/抽屉验证 proxy clearance。
2. 建立 `scene_id/task_id/seed` manifest，先不接模型，运行 oracle/空策略压测。
3. 先实现单台主机一个长期单环境 worker，确认不同 trial reset 时不重载 USD。
4. 为 Ours、ASPIRE、CaP-X 分别做 adapter，但由同一个调度器分配 trial。
5. 每 GPU 一个长期 worker；worker 内先只跑一个 scene，完成该 scene 的任务队列后再切换。
6. 单环境稳定后，只对支持 batch 的方法测试 `num_envs=2/4/8`，测得 `N_safe`；用动态队列处理 C4/T9 等长程任务的长尾。
7. 最后开启少量失败样本视频重放，不要在正式吞吐测试中默认录制全部 1624 个 trial。

这样既利用了你“同一大场景跨 seed 不变”的结构，也避免把不同任务拓扑硬塞进同一个向量化 batch；并行收益和单环境优化可以独立测量、独立回退。

## 单台 RTX 5090 主机下的最终并行方案（一次只测一个架构）

本节只考虑一台 RTX 5090 主机。三种架构不需要、也不应该在同一轮中互相争抢 GPU；每一轮只选择一个方法，在这台主机上完成该方法的 manifest。Molmo、GraspNet 等模型作为外部服务运行，但必须把服务延迟、队列和请求并发纳入容量计算。

> 本节是针对单台 5090 的最终建议，优先级高于前文的通用并行建议。`num_envs=1` 只用于基线和排错，正式吞吐应在单个 Isaac Sim 进程内运行多个环境；只有策略无法 batch 时才考虑同卡多进程。

### 单机资源角色

如果 Molmo/GraspNet 已有独立服务机，5090 全部留给仿真：本机运行一个长期 Isaac worker，worker 内再运行多个环境，当前被测方法的 policy client 连接外部服务：

```text
Host (RTX 5090)
Isaac worker（一个进程）
N_safe 个环境槽位 / trial
            │
外部 Molmo / GraspNet 服务
```

模型服务有两种部署模式：

1. **独立模型服务器（推荐）**：5090 只运行 Isaac Sim，Molmo/GraspNet 在其他服务器部署。优点是仿真显存和算力稳定；代价是网络传图和服务排队必须计时。
2. **同机服务（备用）**：模型与 Isaac 共卡。只有外部网络成为主要瓶颈且实测显存仍有余量时才采用。

不要让多个环境共享一个没有并发限制的 Molmo 服务端点。单个服务队列会形成瓶颈，使增加 `num_envs` 反而不能提高端到端吞吐。服务至少要支持：请求超时、最大队列长度、批量推理、按 `request_id` 返回结果和健康检查。

### 一次只测一个架构时，如何定义“内部并行”

每轮实验固定 `method`，例如整轮只运行 Ours；下一轮再整轮运行 ASPIRE 或 CaP-X。每轮的并行度应拆成三个可控层级：

| 层级 | 并行单位 | 用途 | 默认策略 |
|---|---|---|---|
| L1 | 一个 Isaac worker 内的 `num_envs` 个同构 seed | 策略、观测和服务均支持 batch 时提高吞吐 | 基线 1，正式测试 2、4、8、16 |
| L2 | 同一主机的多个 Isaac 进程 | 当策略不支持 batch 或单进程 GPU 利用率很低 | 默认关闭，确认显存余量后最多尝试 2 个 |
| L3 | 同一主机内的独立 trial/环境槽位 | 处理不同 scene/task/seed | 通过 L1 或 L2 实现 |

**最终推荐运行形态是单机 L1：一个 Isaac Sim 进程内部运行 `N_safe>1` 个环境；总并发 episode 约为 `N_safe`。** 例如压测得到 `N_safe=4`，该主机就同时维护 4 个独立 trial。CaP-X、ASPIRE、Ours 分三个独立轮次运行。

虽然正式目标是 `num_envs>1`，仍应先用 `num_envs=1` 建立基线，因为长程 agent 往往有每个 episode 独立的对话历史、代码状态、技能库状态和不同长度的 Molmo/GraspNet 请求。同步向量环境容易被最慢的 seed 拖住；强行 batch 还可能改变原算法的控制时序。满足以下条件后再从 2 逐级增加到 4、8：

- 同一 batch 的 env 使用完全相同的 scene、task、机器人、相机和 observation schema；
- policy adapter 能维护独立的 episode state，并接收部分 env reset/done；
- 模型服务支持带 request id 的异步请求或真正的 batch inference；
- 不要求所有 env 等待最慢请求后才能继续；
- 相比三个单环境 worker，端到端 episodes/hour 确实提高且成功率不变。

一台 5090 不应默认同时开多个 Isaac Sim 进程。Isaac Sim、渲染上下文、PhysX GPU buffer 和模型服务都会占用固定显存；只有在 `num_envs=1` 时 GPU 利用率明显偏低、显存仍有至少 20% 余量，并且 P95 step 没有恶化时，才做 L2 的 2 进程 A/B 测试。任何 OOM、Vulkan/PhysX kernel failure、服务超时或成功率下降都回退到一个进程。

### 单机内场景亲和性与调度

本机维护一个 manifest 队列，worker 保持场景亲和性：

```text
当前 method + 当前 stage 的 trial manifest
   └─ 单机 worker：按 scene/task 分组，填充 N_safe 个 env 槽位
```

worker 在加载某场景后优先领取该场景的其他任务，直到队列耗尽才切换，以减少 25 个任务造成的重复 USD 加载。若某阶段存在严格数据隔离，调度器必须拒绝非法分配（例如 Evolution worker 不得领取 F2/F3 Frozen trial）。

#### 单机 worker 的本地调度

不需要跨主机 coordinator。从统一 manifest 按 `scene_id + task_id + reset_signature` 分组，放入本机动态队列；按预计 wall time 排序，让所有 `N_safe` 个 env 槽位尽量保持忙碌。启动参数可以固定为：

```text
GPU_ID=0
MANIFEST=manifest.jsonl
NUM_ENVS=N_safe
METHOD=capx|aspire|ours       # 一轮只填一个
```

结果文件必须带 `env_id` 和唯一 `trial_id`；同一 trial 只能被一个 env 槽位领取。worker 中途停止后，根据 JSONL 中已完成的唯一键跳过已完成项，支持断点续跑。

每个 worker 的生命周期应为：

1. 读取当前轮次的 method、commit、Isaac 版本和 physics profile；
2. 启动 headless Isaac Sim，加载一个优化后的 `scene_id.usda`；
3. 基线构造一个环境并领取一个 trial；正式版本构造 `N_env` 个同构环境并分配不同 seed；
4. `N_env` 个环境领取同一 `scene_id + task_id + reset_signature` 的 seed batch；若本方法不支持 batch，则在本机使用多个独立 worker 分别领取 trial；
5. 只更新小物体位姿、门/抽屉开度、光照、导航起点和任务状态，不执行 `new_stage()`；
6. 将观测请求发送给本机或指定的 Molmo/GraspNet 服务，使用 request id 对齐异步结果；
7. 完成或超时后写入 JSONL，释放该 batch 的临时张量，再领取下一个 batch；
8. 只有场景拓扑、相机集合或 articulation schema 不兼容时才销毁并重建场景。

### Evolution 阶段的并行边界

并非 1624 个 trial 都可以无条件并行。Stage 1/2 中 ASPIRE 和 Ours 会更新 Skill Library，同一库存在先后依赖；若多个 env 同时写入，会产生竞态，并改变“先从 seed A 学习、再执行 seed B”的算法语义。调度器必须将 trial 表示成依赖 DAG：

```text
Evolution rollout(s) → 唯一 updater 合并/写入 → library version +1
                                              ↓
                                     下一批 Evolution rollout(s)

library snapshot（只读）→ Validation / Frozen seeds 可在单机多个 env 并行
```

推荐规则如下：

- **CaP-X 正式实验**没有 evolution 更新，其 312 个 evaluation/frozen trial 可以在单机多个 env 中动态并行。
- **ASPIRE 与 Ours 的 Evolution**：若原算法定义为在线逐 trial 更新，保持严格串行更新顺序；可以并行的只能是一次更新所需的无状态子调用（例如候选生成、独立感知），不能并发修改 Skill Library。
- 若算法本身允许 batch evolution，可让多个 env 基于同一只读 `library_version=k` 并行采样，然后由 updater 按固定 seed 顺序合并，生成 `k+1`；所有 env 通过版本屏障后才能继续。该做法必须在实验协议中明写。
- **Validation/Frozen Test** 加载冻结的 library snapshot，禁止任何写入，可以安全执行三个独立 trial，之后也可以测试 `num_envs>1`。
- 每条结果必须记录 `library_version`、snapshot hash、父版本、更新顺序和 method commit；失败重试仍使用原版本，不能偷偷使用后续 trial 学到的 skill。

因此，内部并行优先放在“不改变算法语义”的层级：Frozen/Validation 的 trial 并行、远程模型请求并行、同版本下允许的采样并行。不要为了吞吐修改 evolution 因果顺序。

在没有跨主机 coordinator 的情况下，Evolution 有两个可行选择：

1. **严格复现实验（推荐）**：指定一台主机作为 updater，Evolution trial 按 benchmark 顺序执行；另外两台主机只运行该版本允许的只读 rollout 或暂不占用。每次更新完成后手工同步新的 library snapshot/hash，再进入下一批。
2. **并行采样实验（需在论文协议中声明）**：多个 env 从同一个 frozen library snapshot 开始，各自采样不写库的 episodes；汇总结果后由 updater 按固定顺序更新 library。不能让多个 env 直接并发写同一个目录或数据库。

Validation/Frozen 则没有这个限制：单机多个 env 可以同时推进，最后按 trial_id 合并结果即可。

### 服务化 Molmo/GraspNet 的并行注意事项

- 服务端应区分 `perception_batch_size` 与仿真 `num_envs`。例如 `num_envs=8` 不代表必须一次给 Molmo 发送 8 张图；可按显存将请求拆成 2 或 4 张的小批次。
- 使用异步 pipeline：仿真在等待模型时可以推进其他 env，但不能改变同一 env 的时间顺序；每个观测携带 `episode_id、step_id、seed`，防止乱序结果污染任务。
- 统一记录 `sim_step_time`、`observation_wait_time`、`model_inference_time`、`queue_wait_time`。否则无法判断瓶颈是在碰撞、渲染、网络还是模型服务。
- 正式速度基准应固定服务模型版本、量化方式、输入分辨率、batch size、timeout 和并发请求上限。调试视频不要与正式 Molmo 请求混用。
- 若 CaP-X/ASPIRE/Ours 使用不同数量的感知调用，必须同时报告端到端 wall time 和单位 trial 的模型调用次数；不能只比较 Isaac physics FPS。

### 建议的容量与吞吐测试

在每个方法的独立轮次中，单台 5090 使用固定场景优化版本和相同观测协议，先测出每个场景/任务的安全环境数：

```text
N_safe = min(VRAM, PhysX、camera、policy batch、service queue、稳定性约束)
总并发 episode ≈ 单机 worker 数 × N_safe
```

具体步骤：

1. 固定一个最重的 Frozen 任务（优先 T9）和一个最轻的 Atomic 任务，各运行 300–500 个物理 step，测试 `N_env=1,2,4,8,16`。
2. 对每个点记录显存峰值、GPU 利用率、P50/P95 physics step、端到端 step、服务排队时间和成功率；选择吞吐拐点，不取 OOM 边界。
3. 分别测试 `video=false/render_interval=8~16` 与调试配置，正式 benchmark 采用前者。
4. 固定 `N_env` 后重复多个长程 workload，检查吞吐是否稳定；若服务队列时间显著上升，降低请求并发或增加服务副本。
5. 最后才测试同机双 Isaac worker（L2），并与单 worker 对比。若端到端 episodes/s 提升小于约 10% 或 P95/失败率恶化，则放弃 L2。

建议配置分两步：基线阶段一个 worker、`N_env=1`；正式吞吐阶段仍保持一个 worker，将 `N_env` 从 2、4、8、16 逐级压测，取这台主机该方法的 `N_safe`。如果策略无法在一个 Isaac 进程内 batch，可在同一主机启动 2 个独立 worker、每个 `N_env=1`，但必须和单 worker 的 `N_env=2` 实测比较。

按正式 timeout 1000 秒估算，完全并行且每个 trial 都跑满 timeout 时，单台主机若安全并发为 `N_safe`，最坏时间约为 `trials×1000/N_safe/3600` 小时。若 `N_safe=4`，CaP-X 约 21.7 小时，ASPIRE 或 Ours-Final 各约 33.9 小时，1288 个正式 trial 合计约 89.4 小时，Ours 开发约 23.3 小时。实际通常更短，但 Evolution 串行依赖、场景切换、服务排队和失败重试会使 wall time 更长；这些数字仅用于容量规划。

### 六个场景的离线产物结构

为了既避免逐任务手工修改，又让不同 seed 复用大型场景，建议优化脚本为每个布局输出 USD composition layers，而不是把所有内容烘焙成无法调整的单文件：

```text
assets/optimized/F2-A/
├── visual.usda             # 高模外观、材质；不承担复杂物理
├── static_collision.usda   # 墙/地面/柜体/台面的低模代理
├── articulated.usda        # 可交互门、抽屉、电器及专用 collider
├── scene.usda              # 引用以上 layers 的运行入口
├── physics_report.json     # shape/triangle/rigid body/joint 统计
└── asset_hashes.json       # 输入资产与规则版本，支持复现/缓存失效
```

任务差异通过运行时白名单或很薄的 task override layer 表达：目标 articulation 解冻，背景 articulation 保持 fixed/disabled；seed 只写初始状态，不生成新 USD。目录分类规则由一份全局 JSON/YAML 驱动，六个场景批量处理，脚本必须提供 `--dry-run`、未匹配资产报告、幂等输出和原始 USD 回退路径。

离线处理的正确优先级为：使用资产自带 collision proxy；没有时使用 primitive/多 Box；再使用 convex decomposition/CoACD；只有确实需要凹几何的少数静态结构才保留简化 mesh。视觉高模可以存在，但应移除其 CollisionAPI，避免视觉 mesh 与 proxy 同时参与物理。

### 后续必须完成的工作清单

**场景离线处理**

- 按 `visual_only / static_proxy / articulated / dynamic` 目录归类资产；六个场景各生成一次优化 USD。
- 对墙、地面、台面、柜体使用合并后的低模/primitive/convex proxy；视觉 mesh 保留用于渲染。
- 门和抽屉禁止使用单整体 AABB，改用资产自带 collider 或多 Box/convex 组合，并验证扫掠空间 clearance。
- 非当前任务的 articulation 设为固定/禁用驱动；仅任务对象进入 dynamic/contact 白名单。
- 运行报告记录每个 prim 的 collision shape 数、三角形数、动态刚体数、关节数和未匹配资产。

**仿真与观测**

- 关闭背景 ContactSensor，只保留末端/手指、任务对象和必要支撑面。
- 将 USD Cube/Sphere/Capsule 映射为 CuRobo primitive，静态 world 跨 seed 缓存。
- 建立 fast benchmark profile：headless、video off、较大的 render interval、关闭 debug draw；保留 debug profile 做穿模回归。
- 对 `replicate_physics`、solver iterations、CCD、sensor history 做单变量 A/B 测试，以成功率和穿模次数为约束。

**并行调度与服务**

- 实现统一 manifest、单机 env 槽位队列、超时终止和断点续跑。
- 明确本机 `GPU_ID`、Isaac worker PID、模型服务 endpoint；设置显存/请求并发上限。
- Molmo/GraspNet 增加健康检查、批量接口、request id、超时和指标导出。
- 三种方法分三轮运行，同一轮内只运行一个 method；每轮使用相同 seed、场景 USD、相机、timeout 和服务版本。
- 先完成 Ours 的 oracle/空策略压测，再接入 CaP-X、ASPIRE adapter，避免把策略 bug 与仿真吞吐混在一起。

**验收指标**

- 单环境和 `N_env` batch 的 episodes/s、总 wall time、GPU 显存峰值；
- stage load、USD/PhysX cooking 是否只发生一次/scene；
- model queue/inference 占比；
- 三种方法在相同 trial manifest 下的成功率、超时率、穿模率；
- `num_envs` 增加后的吞吐效率和服务排队变化；
- 任何优化都必须能回退到原始 USD 和 debug profile。

### 推荐实施阶段与通过门槛

按以下顺序实施，前一阶段没有通过就不要用后续并行掩盖问题：

| 阶段 | 工作 | 通过门槛 |
|---|---|---|
| P0 基线 | 原始 USD、单主机、单 env，拆分 load/physics/render/sensor/CuRobo/model 时间 | 选定轻任务和 T9，结果可重复，指标完整 |
| P1 场景优化 | 批量生成六个 layered USD；冻结背景关节、替换 collider、裁剪 sensor | 目标交互成功；无新增穿模；physics step 和 load 至少有明确改善 |
| P2 长期 worker | 同一 scene 连续 reset 多个 seed，不重启 Isaac、不重新 cooking | 连续运行 20–50 trials 无显存持续增长、状态串扰或随机性污染 |
| P3 单机多环境 | 一个 Isaac worker，`num_envs=2/4`，动态槽位队列、JSONL/断点续跑 | 相对单 env 吞吐提升且无状态串扰 |
| P4 服务压测 | 外部 Molmo/GraspNet 按 `N_env` 并发，记录传输、排队和推理 | 队列等待不成为主要瓶颈；超时/重试可追踪且不改变 seed |
| P5 可选 L1 | 对真正支持 batch 的方法测试 `num_envs=2/4/8` 和异步 partial reset | episodes/hour 提升、成功率不降、显存留有约 20% |
| P6 正式实验 | 按 method 分轮，锁定所有版本/hash，先小规模 canary 再全量 | manifest 全覆盖，可复现，可审计，Evolution 无版本竞态 |

P1 的性能验收不能只看“面数下降”：至少比较 active rigid bodies、active articulations、collision shapes、接触 pair/sensor 数、PhysX cooking 时间、P50/P95 physics step 和 CuRobo world 更新时间。P3/P5 则以端到端 `successful episodes/hour` 为主指标，因为仅提高 physics FPS 不一定能缩短带模型调用的长程 trial。

### 最终推荐配置

在尚未取得压测数据前，正式实现应以如下配置为目标：

```text
一次只选择 CaP-X / ASPIRE / Ours 中的一个方法
一台 RTX 5090 = 一个长期、headless Isaac worker
基线 num_envs=1；正式运行使用压测得到的 N_safe>1
六个场景使用离线生成的 visual + static collision + articulated layers
Molmo/GraspNet 放在外部服务器，以限流、异步 request id 和指标接口提供服务
Validation/Frozen trial 通过单机 N_safe 个环境槽位并发
Evolution 由单一 updater 控制更新顺序，只并行算法允许的只读采样
确认方法支持异步 batch 后，才把单 worker 扩为 num_envs=2/4/8
```

这套方案先获得确定的场景复用收益，再逐级增加单机向量环境；它不会要求三种方法同时运行，也不会为了加速而改变 Skill Evolution 的因果顺序。
