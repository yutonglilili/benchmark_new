# Benchmark 场景优化规范

> 2026-12-03 源码索引复核：任务表、登记入口及引用文件按当前工作树核对；本轮未重新运行真实 Isaac 资产或任务验收。

> 本文件是项目中唯一有效的场景优化规范。活动区当前只包含正式的 24 个
> `Task_01`–`Task_24` 单 skill 场景。原始 50 个场景、旧优化集合和旧 small
> 集合仅作为追溯证据保存在 `/data-training/lyt/archive/single_skill_tasks_legacy_20261028/`。
>
> 目标不是把所有非目标资产从物理中删除，而是把物理计算分配给真正会影响任务结果的对象，同时保留机器人感知和碰撞的真实性。

## 1. 目标和边界

优化后的任务场景必须满足：

1. 原始场景、外部资产和材质文件不被覆盖；每个任务生成独立的 USD override 入口。
2. 墙、窗、地面、台面以及固定家具外壳能阻挡机器人和动态物体，不能穿模。
3. 任务家具只保留当前任务真正需要的可动部件；其外壳、底座和不动部件固定在原始位姿。
4. 任务物体和干扰物体仍是真实动态刚体，能够被抓取、放置、堆叠并产生碰撞。
5. 非任务门、抽屉、按钮和内部组件不再被 PhysX 当作自由动态系统求解。
6. 视觉观测保留真实外观；碰撞几何可以独立简化，但不能制造空气墙、封死容器开口或改变可交互空间。
7. 场景入口、任务目标路径、初始位姿和物理属性可被脚本审计，能够支持后续在一个 Isaac Sim 进程中创建多个环境。

本规范不规定评测端具体使用多少环境，也不把模型推理、视频编码等运行时问题混入 USD 资产优化。它只规定一个场景在物理和资产层面应达到的质量标准。

## 2. 四类资产模型

资产角色按“在当前任务中的物理作用”定义，而不是按文件夹名称、语义名称或资产类型定义。同一个冰箱在一个任务中可以是固定障碍物，在另一个任务中可以是任务家具。

### 2.1 固定家具和固定组合物件

包括大型且现实中不会被机器人移动的家具、灯具、墙面挂件、中小型组合物件、固定家电外壳等。

- 保留视觉 Mesh、材质、纹理、层级和 authored transform。
- 根节点不作为动态 rigid body；关闭其刚体驱动、关节和 articulation root。
- 保留碰撞，但优先替换为低成本的静态 proxy 或资产自带 collision mesh。
- 内部不会被机器人接触的装饰性组件可以关闭碰撞；外壳、支撑面和机器人可能接触的突出部分必须保留碰撞。
- 该类资产在仿真中是静态碰撞几何，不进行关节、速度、摩擦堆叠等动态求解。

这里的“固定”不是删除物理，而是把资产从动态刚体改为静态障碍物。机器人仍然必须能撞到它。

### 2.2 场景结构体

包括墙、窗框和窗户、地面、天花板、台面、踢脚线以及其他定义房间边界的结构。

- 碰撞是强制保留项，即使该结构没有视觉 Mesh，也必须存在有效的静态 collider。
- 不挂动态 rigid body、joint 或 articulation root。
- 碰撞 proxy 应覆盖真实实体表面，而不是只用一个会填满房间内部的包围盒。
- 地面和台面必须保持正确高度、厚度和边缘；不能因为简化而让物体悬空或穿过桌面。
- 窗户玻璃是否碰撞由任务可达空间决定：机器人可能接触的玻璃/窗框保留碰撞，明确不可达的装饰玻璃可只保留视觉。

### 2.3 当前任务真正交互的家具

包括当前任务需要打开、关闭、拉出或推动的空气炸锅、微波炉、柜门、抽屉、冰箱门等组合资产。必须按“固定部分”和“可动部分”拆分处理。

**固定部分：** 外壳、柜体、台座、导轨基座、铰链固定页、内部不会移动的底板和背板。

- 保持原始世界位置和朝向。
- 作为静态碰撞几何或固定 articulation base。
- 不能因为冻结外壳而关闭其与机器人接触所需的碰撞。

**可动部分：** 抽屉盒、门扇、空气炸锅篮子、微波炉门等当前任务目标。

- 保留真实的 joint/articulation 层级、轴、方向、限位、drive 和初始 pose。
- 只激活当前任务需要的可动子树，不激活整个家具根节点。
- 初始 joint state 必须从任务 USD 的 authored pose 或明确的任务初始值推导，不能在 reset 时强制回到另一个固定开度。
- 动态可动部件的 collider 必须使用 box、convex hull、convex decomposition 或其他支持动态刚体的近似；禁止把 `None/MeshSimplification` 三角网格直接挂在动态刚体上。
- 可动部件的碰撞不能覆盖门缝、抽屉内部、篮子可抽出的扫掠空间。

一个柜子任务的正确结构是“固定柜体 + 可动抽屉”，而不是“整个柜子 dynamic”，也不是“整个柜子 static AABB”。

### 2.4 无关节的小型动态刚体

包括任务中要抓取、放置、推移的物体，以及从后续干扰物体库中选择的桌面/容器内干扰物。

- 保留 dynamic rigid body 和有效碰撞。
- 没有关节时不创建 articulation；质量、惯性、摩擦和 restitution 必须是有限且非负的。
- 优先使用 convex hull 或 convex decomposition；物体不能使用动态三角 Mesh 碰撞。
- 任务目标与干扰物体使用相同的物理质量标准，区别只体现在任务清单和成功条件。
- 小物体视觉 Mesh 不因碰撞简化而改变；视觉几何和碰撞几何分离保存。

## 3. 推荐的数据组织

源场景继续按房间组织，不需要把 prim 物理搬到 `static`、`interactive` 等目录。用清单表达角色：

```text
configs/scenes/<scene_id>.json       # 默认资产角色和碰撞策略
configs/tasks/<task_id>.json         # 当前任务的动态目标、干扰物和冻结项
assets/optimized_tasks/<scene_id>/<task_id>/
├── scene.usda                        # 评测入口，引用源场景和 override
├── physics_report.json               # 优化统计和警告
├── audit_source.json
├── audit_optimized.json
├── scene_config.json
└── task_config.json
```

场景清单建议使用以下字段：

```json
{
  "scene_id": "Task_21_close_airfryerA",
  "source_usd": "assets/single_skill_tasks/Task_21_close_airfryerA.usda",
  "assets": [
    {
      "id": "airfryer",
      "prim_path": "/root/kitchen/model_airfryer001",
      "default_role": "task_furniture",
      "fixed_subtrees": ["/root/kitchen/model_airfryer001/E_body_1"],
      "movable_subtrees": ["/root/kitchen/model_airfryer001/E_basket_4"],
      "collision_mode": "structured_proxy"
    }
  ]
}
```

任务清单只激活当前任务真正需要运动的 prim：

```json
{
  "task_id": "Task_26_close_airfryer",
  "activate": ["/root/kitchen/model_airfryer001/E_basket_4"],
  "dynamic_objects": [],
  "distractors": [],
  "freeze_articulations": [
    "/root/kitchen/model_wardrobe",
    "/root/second_room/model_table_2"
  ]
}
```

`interactive_defaults` 只能作为资产库或场景清单中的候选提示，不能自动并入 `activate`。默认候选不等于当前任务目标；否则会把家具根节点和内部组件错误地重新激活。

## 4. 场景生成流程

### Step 1：在 composed stage 上审计

使用 Isaac Sim Python 打开 payload/reference 完整解析后的 stage，记录：

- default prim、世界坐标系和单位；
- 一级资产根路径及来源 layer；
- 所有 rigid body、joint、articulation root；
- 每个碰撞 Mesh 的 approximation、三角形数量和启用状态；
- 任务家具的固定子树、可动子树和真实 joint path；
- 动态小物体和候选干扰物的真实 prim path。

不能只通过 `.usda` 文本或资产文件名推断路径。所有路径必须在 composed stage 中验证存在。

### Step 2：为每个任务生成角色覆盖

先应用场景默认角色，再应用任务覆盖：

1. 结构体和固定家具变为静态碰撞；
2. 固定家具内部无关刚体、joint、articulation root 被关闭；
3. 任务家具的固定部分保持静态碰撞；
4. 任务家具的可动子树重新启用关节和动态碰撞；
5. 任务目标和干扰物作为 dynamic rigid body；
6. 未列入任务白名单的动态部件全部冻结，但保留必要静态碰撞。

冻结顺序必须早于目标激活，最后只重新激活显式列出的可动子树。不能先激活家具根节点再依赖名称猜测其内部组件。

### Step 3：建立碰撞几何

碰撞优化和视觉优化分开进行：

- 固定墙、地面、台面：用少量 Box/平面/薄壳覆盖可达表面。
- 固定家具：用资产自带 proxy；没有 proxy 时用多个结构化 Box 或 convex decomposition，分别表示侧板、底板、背板、台面和支撑脚。
- 柜门、抽屉、空气炸锅篮子：使用局部 convex/Box collider，跟随可动 link 变换。
- 小型动态物体：一个 convex hull 或少量 convex decomposition；不能使用动态三角 Mesh。
- 容器内部：只保留真实底面、侧壁和边缘的碰撞，不能用包围整个容器的 AABB 封住内部空间。

禁止对所有家具统一生成整体 AABB。整体 AABB 会填充柜体、抽屉、空气炸锅和冰箱的空腔，造成空气墙、物体悬空或机器人无法伸入。

每个 proxy 应记录 `mode`、shape 数、三角形数、包围范围和是否排除了可动子树。

### Step 4：控制视觉 Mesh 面数

不要直接修改源资产的 render Mesh，也不要为了减少 PhysX 开销而把观测模型大幅 decimate。推荐三层策略：

1. **关键视觉资产**：任务目标、抓取部位、门缝、抽屉前板、容器边缘、桌面接触区保留原始高质量 Mesh 和材质。
2. **近场固定资产**：保持轮廓、接触边缘和纹理细节，只在不影响观测的内部背面、不可见小零件上做轻度 LOD。
3. **远场背景资产**：可以使用 render LOD 或合并静态网格，但不能合并会遮挡机器人、改变语义分割或影响导航的表面。

面数预算应按相机距离和任务重要性确定，而不是使用全场景统一比例。优化报告至少同时给出 render Mesh 和 collision Mesh 的三角形统计。视觉 LOD 必须在 Isaac Sim 中用 RGB、深度和分割图回归确认。

## 5. Physics 属性规范

- 静态资产不得保留可求解的动态 rigid body；需要固定的 articulation root 应移除或转换为静态结构。
- 关节只存在于当前任务真正操作的 articulation；非任务 joint 在优化层 deactivate，避免 PhysX 继续创建无用约束。
- 动态刚体必须有合法质量和惯性，质量不能为负，惯性对角线不能为负或零。
- 动态刚体不能使用三角 Mesh collision；发现 `approximation=None/MeshSimplification` 时必须在资产发布或 override 中修正。
- 碰撞 Mesh 的 `MeshCollisionAPI` 和 approximation 必须同时存在并生效，不能只写 `physics:approximation` 属性。
- `contact_offset`、`rest_offset` 和摩擦系数应保持项目统一基线；单个资产只有在穿透或抖动有证据时才单独调整。
- Contact report/sensor 只为夹爪、任务目标和任务判定所需对象启用；固定背景资产不加入接触传感器白名单。
- 不在 USD 优化阶段强制改变世界坐标、单位、初始相机或机器人位姿。

## 6. 自动验收标准

每个任务生成后必须自动运行源场景和优化场景审计，并输出差异报告。最低检查项：

### 结构和物理

- 非目标动态 rigid body 数量为 0，或只包含任务清单中的目标和干扰物；
- 非目标启用 joint 数量为 0；
- 非目标 articulation root 数量为 0；
- 所有动态碰撞体都使用允许的近似；
- 目标可动子树的 joint、axis、limit、初始 pose 与任务清单一致；
- 固定家具、墙、窗、地面、台面仍有碰撞；
- 没有负质量、负惯性或无效变换。

### 几何和任务回归

- 静态 proxy 不覆盖柜体、抽屉、冰箱、微波炉和空气炸锅的可达内部空间；
- 机器人末端在桌面上方不会被无实体空气墙阻挡；
- 动态物体放到桌面后能落到桌面，不悬空、不穿透；
- 任务家具外壳在 Play 后保持初始位置和朝向；
- 门、抽屉、篮子可以从任务 authored 初始开度继续运动；
- 连续 reset 后目标开度、动态物体 pose 和静态家具 pose 不漂移；
- RGB、深度和分割观测与源场景在关键目标区域一致。

### 运行规模基线

在完成上述功能验收后，再由评测端测量不同环境数量。场景侧至少记录：USD load/cooking 时间、碰撞 shape 数、动态 body 数、joint 数、GPU buffer 使用和单步物理时间。不能只看总 FPS，因为 8 个环境可能掩盖单环境速度下降。

## 7. 当前实现与入口

当前 [scripts/assets/optimize_single_skill_tasks.py](../../scripts/assets/optimize_single_skill_tasks.py)
是正式 24 个任务场景的生成入口。旧的 [scripts/assets/optimize_usd_scene.py](../../scripts/assets/optimize_usd_scene.py)
和 [scripts/assets/build_task_scene.py](../../scripts/assets/build_task_scene.py) 只保留给旧示例场景使用，不能作为本批任务的发布入口。

当前生成器已经落实以下规则：

1. `configs/single_skill_scene_optimization_24.json` 是正式 24 个任务的角色清单，字段包含动态目标、静态目标和任务家具 profile。
2. `scripts/assets/optimize_single_skill_tasks.py` 只把清单白名单作为 dynamic/joint 白名单，固定基座保留为 kinematic，其他刚体 API 移除、其他 joint deactivate。
3. 任务关节会从源场景当前 body pose 计算 Joint State，并把该 pose 重基准为零点，平移限位区间；因此用户调整源 USD 后重新生成即可继承开度。
4. `scripts/assets/validate_single_skill_tasks.py` 检查 composed stage、依赖、碰撞数量、质量/近似、Joint State、固定基座漂移、动态目标坠穿和 Play 状态。
5. 外部材质路径已修复到仓库内 `assets/materials`；源场景和优化层都不依赖本机 Isaac Sim 安装路径。

优化场景已经由上述入口生成到 `assets/optimized_single_skill_tasks`。发布前仍必须在源场景或角色清单变化后重新执行优化、seed 构建和验证。

## 8. 推荐的落地顺序

1. 先建立 24 个正式任务的 composed-stage 审计和资产路径表。
2. 为每个任务标记四类角色，特别标出任务家具的固定外壳与可动子树。
3. 选一个抽屉、一个门、一个空气炸锅、一个微波炉和一个抓取放置任务作为样板。
4. 修正生成器的白名单和碰撞近似逻辑，生成样板任务 USD。
5. 在 Isaac Sim 中完成 Play、抓取、放置、开度、碰撞和 reset 回归。
6. 将同一规则覆盖到 24 个正式任务，生成源/优化差异报告。
7. 最后再测量评测端的环境数量、渲染和推理配置。

当前批量命令为：

```bash
scripts/assets/optimize_all_single_skill_tasks.sh --clean
scripts/assets/build_all_single_skill_seeds.sh
scripts/assets/validate_all_single_skill_seeds.sh --skip-play
scripts/assets/validate_all_single_skill_seeds.sh --physics-samples-per-partition 1
```

物理验证入口会把 24 个任务拆成每批 5 个任务、每批独立启动 Isaac Sim，再汇总到
`assets/optimized_single_skill_tasks/seed_validation_summary.json`，避免 Isaac Sim 5.0 在长时间反复替换大型 stage 时的 RTX/Hydra 状态累积。

验证器不加载完整 RoboLab Lift2 控制器；它验证的是场景层面的加载、物理角色和 Play 稳定性。24 个正式任务的真实抓取、放置、开门动作仍需评测端注册 task/controller 后执行。

## 9. 当前仓库状态判断

2026-12-03 以正式任务表与当前 seed manifest 核对：24 个单技能任务、10 个组合任务，每任务 48 seed（12/12/24），单技能共 1152、组合共 480。路径入口仍由两份任务 YAML 精确指定；本次只有 CPU 源码/manifest 核对，没有重新执行物理或交互验收。

以下为原 16-seed 版本的历史状态，不能代替当前 48-seed 验收：

当前 24 个正式场景已经生成到 `assets/optimized_single_skill_tasks`，每个任务包含 16 个冻结 seed，共 384 个 seed。抓放任务中的盘子、篮子和桌面架已作为静态碰撞目标处理，只有被搬运的小物体保留 dynamic。对于 A2/B2 一类家具根节点非均匀缩放的场景，生成器会把根缩放下放到直接刚体 link 并补偿 link 平移，避免旋转门产生 PhysX 无法表示的 shear/ScaleOrientation，同时保留门的 dynamic、collider 和 RevoluteJoint。正式任务和 seed 的静态路径检查已通过；Isaac Sim 的 Play 验证受运行环境许可限制时应明确记录为跳过。

## 10. 2026-10-15 独立几何优化版本（历史，单 skill24 + 组合10）

下文两个 geometry_optimized_20261015 目录当前已不在工作区，相关运行/发布状态只表示当时记录；不能当作现存可复核资产或本轮验收。历史输出按同名目录在 /data-training/lyt/outputs/ 查找，缺失内容不补造。

用户另行授权视觉与碰撞几何优化。原场景和外部资产继续只读；新版本位于
`assets/geometry_optimized_20261015`，尚处于真实环境验证阶段，当前033评测没有切换资产。
前面的“保留视觉Mesh”是原物理冻结流程的规则；本独立几何版本允许在误差验证后减面，不能静默覆盖原视觉数据。

处理管线只有三个职责明确的入口：

- `scripts/assets/geometry_pipeline.py`：纹理保留QEM减面，检查双向采样距离及坐标拓扑；未通过的网格仅做保持原逐面位置/法线/UV的索引压缩，仍不可压缩则保留原网格。生成共享几何、34个场景和544个seed override，不重采样任务布局。
- `scripts/assets/bake_collision_geometry.py`：在独立IsaacSim中读取原生PhysX凸表示，保存显式凸包并验证重新加载后的形状。缓存键使用authored参数及缩放度量；原生默认值另作记录，避免未加载PhysxSchema的CPU USD与Isaac默认属性枚举不同导致错误匹配。
- `scripts/assets/validate_geometry_assets_isaac.py`：加载完整机器人任务环境，执行reset/物理步进、检查刚体/机器人有限状态，记录三路RGB/深度，并与原资产同配置对照。每个进程只负责一个场景，避免反复替换stage造成RTX状态累积。

成熟方法依据：[PyMeshLab纹理保留QEM](https://pymeshlab.readthedocs.io/en/latest/filter_list.html#meshing-decimation-quadric-edge-collapse-with-texture)、[BEHAVIOR资产转换与碰撞生成](https://behavior.stanford.edu/reference/utils/asset_conversion_utils.html)、[ManiSkill多凸包碰撞处理](https://maniskill.readthedocs.io/en/latest/user_guide/tutorials/custom_robots.html)。本轮优先导出已有PhysX形状，未直接用CoACD重新拟合替代原物理。

重要约束：

1. 视觉与碰撞分离；没有通过原生重加载对照的碰撞保留原始points/indices数组和近似配置，不能仅凭“几何表面相同”认定重排索引后的自动分解一定一致。
2. 目前16组原生凸表示中14组通过微米级重加载检查；另外两组饮料/零食薄片重算差异最高约0.675毫米，已排除其烘焙替换并保留原碰撞，不能将其写成“全部通过”。
3. 保持物理材质、关节、刚体层级和任务语义路径。凸包以隐藏proxy子节点承载；任务原路径保持不变。SDF未做未经交互验证的批量替换。仅保持原USD质量属性不足以保证自动推导的质心/惯量不变，详见下述动态质量分布验收。
4. 新任务目录内`single_skill_tasks.json`、`combo_tasks.json`是可供后续benchmark配置引用的独立任务清单。默认配置和当前实验不改；发布前仍需完成全部真实环境及代表性交互检查。
5. 新版本静态组合验证覆盖全部34场景、全部544个seed的目标/机器人初始变换，已通过。完整过程记录在`outputs/ours_asset_optimization_20261015`；`native_validation_queue.json`记录真实环境队列，未完成项不能按成功计入。

### 动态质量分布验收与第二版

第一版34/34完整机器人环境smoke通过后，重复检查发现组合29红薯的自动质心/惯量发生变化，第一版已标记`rejected_pending_native_mass_preservation`，没有发布给默认评测。不能用静态属性相同和凸表面接近代替原生动力学核对。

`bake_collision_geometry.py --mass-properties-only`可直接导出原始PhysX的质量、主惯量、主轴和质心；`geometry_pipeline.py --mass-report`将原始动态质量分布显式写入MassAPI。中心位置按已验证的刚体缩放转换，显式主惯量不再次缩放；非米/kg、shear/reflection或seed缩放不匹配均拒绝，不推测修复。kinematic刚体保留原配置，不能拿其tensor默认质量与动态物体质量分布混用。

第二版`assets/geometry_optimized_20261015_v2`保留相同减面结果及已核对的凸包二进制，用原始PhysX查询结果保留45个动态刚体记录（跨34任务计数）。未从惯量张量做特征分解或反推主轴。`validate_geometry_assets_isaac.py --expected-mass`在真实任务环境中逐动态刚体核对质量、完整惯量张量和质心；主轴符号或等价表示不作为独立的动力学变化判据。

第二版34场景/544seed静态核对通过；首个组合29原生核对通过，静置终态位置/旋转与原版相同。其余真实环境与相同公开策略对照在`outputs/ours_asset_optimization_20261015/v2`继续运行，第二版仍未发布替换。原版baseline未改动，按相同scene路径和记录复用，避免重复跑未改变的原资产。
