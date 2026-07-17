# SIUBench: Isaac Sim 6.0.1 长程任务 Benchmark 搭建方案

## 1. 目标定义

你的目标不是先做一个“能跑几个任务”的 demo，而是先搭一个：

- 基于 **Isaac Sim 6.0.1**
- 面向 **长程任务（long-horizon tasks）**
- 场景丰富、资产丰富、任务可扩展
- 结构稳定、便于修改、便于调试
- 后续可以逐步接入策略评测、数据生成、任务扩容

的仿真 benchmark 基座。

这意味着第一阶段的设计重点不应该是“任务多”，而应该是：

- 环境组织方式是否清晰
- 资产库是否可持续扩充
- 场景拼装是否低成本
- 任务定义是否模块化
- 每次修改后是否容易验证
- Isaac Sim 6.0.1 下是否稳定

一句话概括：

> 先做一个稳定的“房屋场景操作系统”，再往里面装任务。


## 2. 参考现有项目后得到的核心结论

### 2.1 从 RoboDojo 借鉴什么

RoboDojo 最值得借鉴的是它的 **benchmark 组织方式**，不是它的具体任务内容。

它的优点在于：

- `env/`、`env_cfg/`、`task/`、`scripts/` 分层明确
- 公共配置和任务覆写分开
- 任务注册和批量运行入口很清晰
- benchmark 运行方式是产品化的，不是开发脚本堆起来的

对 SIUBench 的启发：

- 需要单独的 `benchmark CLI`
- 需要“全局默认配置 + 场景覆写 + 任务覆写”机制
- 需要从一开始就设计任务清单、批量 smoke test、结果汇总

### 2.2 从 GenManip 借鉴什么

GenManip 最值得借鉴的是它的 **场景抽象和资产驱动配置**。

它的优点在于：

- `SceneConfig` 很完整，把机器人、对象、布局、随机化、生成参数都抽象出来了
- 对象和资产不是硬编码在任务类里，而是通过配置驱动
- 有资产搜索、场景加载、随机布局、domain randomization 的基础能力
- 有从已有 USD 和资产库中拼任务的思路

对 SIUBench 的启发：

- 场景和任务必须解耦
- 资产必须有统一 metadata
- 布局要成为一等公民，而不是散落在脚本里
- 长程任务需要依赖“房屋基础场景 + 交互资产增量注入”的机制

### 2.3 从 RoboLab 借鉴什么

RoboLab 最值得借鉴的是它的 **环境运行、注册、评测接口和文档化风格**。

它的优点在于：

- 环境创建接口比较统一
- 任务被定义为“scene + instruction + termination/subtasks”
- 多环境并行、随机化、记录、评测流程都比较清楚
- 对“任务作者如何写任务”有相对清晰的抽象

对 SIUBench 的启发：

- 应该尽早定义任务 authoring API
- success/subtask/attributes/instruction variants 这些概念要提前固定
- 评测不是最后补的，而是架构的一部分


## 3. 你应该做成什么样的系统

建议把 SIUBench 定义成一个 **三层系统**：

1. **资产层 Asset Layer**
2. **场景层 Scene Layer**
3. **任务层 Task Layer**

它们之间的关系应该是：

- 资产层提供可复用的房间、家具、容器、工具、小物体、可交互部件
- 场景层负责把这些资产装配成“一个可长期复用的住宅空间”
- 任务层只描述“本任务需要激活哪些交互对象、目标状态是什么、成功条件是什么”

核心原则：

- **不要让任务直接控制整个场景搭建**
- **不要让场景文件和任务逻辑耦合在同一层**
- **不要让资产信息只存在于 USD 文件名或 Python 脚本里**


## 4. 推荐的总体技术路线

### 4.1 Isaac Sim 6.0.1 作为唯一运行基座

既然你已经确定要用 Isaac Sim 6.0.1，那么建议：

- SIUBench 第一版只支持 **Isaac Sim 6.0.1**
- 不做 5.x / 6.x 双兼容
- 也不要先引入太多“为了兼容旧项目而写的 shim”

原因：

- 你现在是从 0 开始，不应该背历史包袱
- Isaac Sim 6 的 API、资产组织、摄像头与渲染行为需要单独稳定
- 双版本兼容会显著增加调试面

建议环境策略：

- 单独 conda 环境：`siubench`
- Isaac Sim 6.0.1 本地安装路径固定
- 通过官方 `python.sh` / `setup_conda_env.sh` 激活运行
- 只在这个环境中安装项目依赖


## 5. 推荐的仓库结构

建议从一开始就把目录设计清楚，后续会省很多痛苦。

```text
siubench/
  README.md
  pyproject.toml
  scripts/
    siubench.sh
    doctor.sh
    smoke.sh
    build_scene_cache.sh
    validate_assets.sh
  docs/
    architecture.md
    asset_spec.md
    scene_spec.md
    task_spec.md
    evaluation_spec.md
  configs/
    sim/
      default.yaml
      headless.yaml
      debug.yaml
    robots/
      mobile_manipulator.yaml
      single_arm.yaml
    cameras/
      default_house.yaml
      debug.yaml
    benchmark/
      benchmark_default.yaml
      splits.yaml
    randomization/
      visual.yaml
      physics.yaml
      layout.yaml
  assets/
    manifests/
      rooms/
      furniture/
      props/
      articulated/
      materials/
    usd/
      rooms/
      furniture/
      props/
      articulated/
    previews/
    processed/
  scenes/
    templates/
      apartment_studio/
      apartment_two_bedroom/
      villa_open_plan/
    generated/
    cache/
  tasks/
    long_horizon/
      kitchen/
      living_room/
      bedroom/
      mixed_room/
    primitives/
    registries/
  siubench/
    app/
    assets/
    scenes/
    tasks/
    envs/
    eval/
    logging/
    utils/
  outputs/
    logs/
    runs/
    videos/
    summaries/
```

这个结构背后的原则是：

- `assets/` 放资产及 metadata
- `scenes/` 放场景模板与生成结果
- `tasks/` 放任务定义，不放核心运行框架
- `siubench/` 放 Python 包代码
- `scripts/` 放对外入口
- `configs/` 放全局与模块化配置
- `outputs/` 放运行结果


## 6. 核心架构设计

### 6.1 Asset Layer：资产层

这一层的目标是把“可用资产”组织成一个长期可维护的库。

#### 6.1.1 资产分类

建议至少分成这几类：

- `room_shell`
  - 房屋外壳、墙体、门窗、地板、天花板
- `structural_furniture`
  - 橱柜、台面、衣柜、书架、床、沙发、桌子
- `interactive_furniture`
  - 抽屉、柜门、冰箱门、微波炉、洗碗机、烤箱、收纳盒
- `small_props`
  - 杯子、盘子、遥控器、书、瓶子、玩具、文具、衣物
- `task_objects`
  - 任务明确需要交互的小物体，如苹果、碗、勺子、钥匙、垃圾袋
- `semantic_clutter`
  - 不一定参与任务，但增强真实感的背景物品
- `materials_lights`
  - 材质、贴图、HDRI、灯光预设

#### 6.1.2 每个资产必须有 metadata

不要只存 `.usd`，必须配套 metadata。

建议每个资产对应一个 YAML 或 JSON：

```yaml
asset_id: kitchen_cabinet_001
category: interactive_furniture
sub_category: cabinet
usd_path: assets/usd/furniture/kitchen_cabinet_001.usd
scale: [1.0, 1.0, 1.0]
up_axis: z
tags: [kitchen, storage, articulated]
physics:
  rigid_body: false
  articulated: true
  collision_approx: convex_decomposition
  mass: null
interaction:
  openable: true
  joints:
    - name: left_door_joint
      type: revolute
      limits: [0.0, 1.57]
semantic:
  affordances: [open, store]
placement:
  support_surface: floor
  room_types: [kitchen]
stability:
  tested_in_isaac_sim: 6.0.1
  validated: true
  notes: "Door hinge stable after collider simplification"
```

必须有 metadata 的原因：

- 任务系统需要知道对象能不能打开、能不能抓、能不能放
- 场景生成器需要知道它适合摆在哪种房间
- 调试时需要知道哪个资产不稳定

#### 6.1.3 资产准入标准

你后续一定会遇到“资产多但不好用”的问题，所以建议定义资产准入门槛：

- 可以在 Isaac Sim 6.0.1 正常加载
- 坐标系正确
- 缩放合理
- collider 可用
- 质量和惯性不离谱
- articulated 关节限制合理
- 可抓取物体在夹爪接触下不爆炸
- 放置到支撑面上不会穿透/抖动

建议为每个资产做 3 个状态标签：

- `raw`: 只导入，未验证
- `processed`: 已做基础处理
- `validated`: 已通过稳定性测试

只有 `validated` 资产才允许进入 benchmark 主线。


### 6.2 Scene Layer：场景层

这一层的目标是构建“通用住宅环境”，而不是单任务特化环境。

#### 6.2.1 场景分三级

建议把场景拆成三层：

1. **Room Shell**
2. **Furniture Layout**
3. **Prop Population**

具体含义：

- `Room Shell`
  - 决定房型和房间边界
  - 如开间公寓、两居室、别墅一层
- `Furniture Layout`
  - 决定大件家具布置
  - 如厨房岛台在哪、沙发朝向、餐桌位置
- `Prop Population`
  - 决定背景物品和任务物品的摆放
  - 如杯子在桌上、书在书架、垃圾桶靠墙

这样拆的好处是：

- 房型可以复用
- 家具布局可以复用
- 物品布置可以针对任务单独替换

#### 6.2.2 推荐的场景模板体系

建议第一版先做 4 到 6 个“高质量基础模板”，不要一开始追求几十个。

推荐优先级：

- `studio_apartment_01`
  - 一室一厅式紧凑住宅
- `family_apartment_02`
  - 两居室家庭住宅
- `open_kitchen_living_01`
  - 开放式厨房客厅
- `bedroom_study_01`
  - 卧室带书桌
- `utility_room_01`
  - 储物/清洁/洗衣区域
- `mixed_home_01`
  - 多房间串联长程任务专用模板

每个模板不只是 `.usd` 文件，还要有 template config：

```yaml
scene_template_id: open_kitchen_living_01
room_type: mixed
base_usd: scenes/templates/open_kitchen_living_01/shell.usda
zones:
  - id: kitchen_counter_zone
    type: support_surface
  - id: dining_table_zone
    type: support_surface
  - id: sofa_side_zone
    type: clutter_zone
  - id: floor_walkway_zone
    type: navigation_zone
furniture_slots:
  - id: fridge_slot
    category: interactive_furniture
  - id: sofa_slot
    category: structural_furniture
prop_slots:
  - id: tabletop_slot_a
    support: dining_table
  - id: shelf_slot_b
    support: wall_shelf
```

重点是 `zones` 和 `slots`。

长程任务 benchmark 最终不是在“坐标点”上定义任务，而是在：

- 空间区域
- 支撑表面
- 存储容器
- 交互部件

上定义任务。

#### 6.2.3 场景不要只靠手工 USD

建议场景构建方式采用：

- **基础 USD 模板**
- 加上 **配置驱动二次装配**
- 再加 **可控随机化**

而不是只有一个巨大手工搭好的场景文件。

推荐流程：

1. 手工做一个干净的基础房屋模板
2. 用 scene builder 根据 slot 配置注入家具
3. 用 prop populater 注入背景物品
4. 用 task injector 注入任务专用资产
5. 生成最终 episode scene

这样后期改布局、换家具、加任务都更便宜。


### 6.3 Task Layer：任务层

这一层应该尽量轻，重点放在：

- instruction
- goal state
- subtask graph
- success/failure
- task-specific object injection

#### 6.3.1 推荐的任务抽象

一个任务建议由以下部分组成：

- `task_id`
- `task_family`
- `scene_template_pool`
- `required_objects`
- `distractor_objects`
- `initial_state_rules`
- `instruction_variants`
- `subtasks`
- `success_conditions`
- `failure_conditions`
- `episode_budget`
- `randomization_profile`

例如：

```yaml
task_id: tidy_living_room_remote_to_drawer
task_family: household_tidy
scene_template_pool:
  - open_kitchen_living_01
required_objects:
  - remote_control
  - side_table
  - drawer_unit
distractor_objects:
  - book
  - cup
  - toy
instruction_variants:
  default: "Put the remote control into the drawer near the sofa."
  vague: "Tidy up the remote."
subtasks:
  - locate remote_control
  - grasp remote_control
  - navigate_to drawer_unit
  - open drawer_unit.top_drawer
  - place remote_control in drawer_unit.top_drawer
  - release and retract
success_conditions:
  - object_in_container: [remote_control, drawer_unit.top_drawer]
  - articulation_state: [drawer_unit.top_drawer, partially_open_or_closed_ok]
  - gripper_detached: true
failure_conditions:
  - object_fallen_outside_room: remote_control
  - timeout: 300
```

#### 6.3.2 长程任务建议采用“子任务图”

你要做的是 long-horizon benchmark，所以不要只做单条 success rule。

建议每个任务内部维护：

- 线性子任务序列，或者
- 有条件分支的 task graph

因为长程任务常见结构是：

- 找目标
- 移动到区域
- 打开容器
- 取/放物体
- 关闭容器
- 移动到另一房间
- 继续操作

如果没有 subtask graph：

- 调试困难
- 很难做中间进度统计
- 很难分析策略失败点

#### 6.3.3 任务不拥有整个房屋

任务只应该声明：

- 需要哪些区域
- 需要哪些资产类型
- 哪些对象是关键对象
- 初始状态如何采样

而不应该在任务类里手工写：

- 柜子坐标
- 桌子坐标
- 房门坐标
- 每个 clutter 的具体位置

这些都应该由 scene/template/slot system 管。


## 7. 强烈建议的配置系统

建议做四种配置：

### 7.1 Sim Config

控制：

- physics dt
- rendering dt
- headless / GUI
- GPU device
- renderer mode
- contact / CCD / solver 参数

### 7.2 Asset Config

控制：

- 资产根目录
- 哪些资产集启用
- 是否允许 `raw` 资产进入
- 资产搜索规则

### 7.3 Scene Config

控制：

- 使用哪个场景模板
- 启用哪套布局
- clutter 密度
- 哪些区域开放用于任务
- visual randomization / lighting randomization

### 7.4 Task Config

控制：

- task family
- scene pool
- episode 数
- 随机种子
- success/failure thresholds

配置合并顺序建议：

1. 全局默认
2. benchmark profile
3. scene template
4. task definition
5. runtime CLI overrides

这和 RoboDojo 的“common + task override”思路一致，但你可以做得更系统。


## 8. 资产处理流水线

这是整个项目里最值得你尽早投入的部分。

建议单独做一条资产流水线，而不是边做任务边修资产。

### 8.1 Asset Ingestion Pipeline

每个新资产进入 SIUBench 的流程应该固定：

1. 导入原始 USD/OBJ/FBX
2. 统一坐标系与单位
3. 统一命名规范
4. 生成或修正 collider
5. 设置 rigid/articulation 属性
6. 设置质量、阻尼、关节限制
7. 生成 metadata
8. 跑自动验证
9. 通过后进入 validated 库

### 8.2 自动验证脚本

建议尽早写以下工具脚本：

- `validate_asset_load.py`
  - 能否正常加载
- `validate_asset_rest_pose.py`
  - 是否能静止稳定落地
- `validate_asset_graspability.py`
  - 是否适合抓取
- `validate_articulation_range.py`
  - 关节是否能正常开合
- `validate_collision_sanity.py`
  - collider 是否过粗/过碎/穿透
- `generate_asset_preview.py`
  - 自动截图，便于人工筛查

### 8.3 不要一开始追求海量资产

你的目标是“丰富且稳定”，顺序应该是：

- 先少量高质量 validated assets
- 再逐步扩展多样性

建议第一阶段资产数量：

- 房间模板：4 到 6
- 家具：30 到 50
- 可交互家具：10 到 20
- 小物体：80 到 150
- 任务关键物体：30 到 50

这个规模已经足够支撑第一版 long-horizon benchmark。


## 9. 房屋环境如何设计才方便改

这是你现在最关心的问题之一。

### 9.1 用“功能区域”而不是“绝对坐标”思考

场景设计时，不要只在 USD 里摆物体，而要显式定义：

- `kitchen_counter_zone`
- `sink_zone`
- `fridge_zone`
- `dining_table_zone`
- `sofa_side_zone`
- `tv_console_zone`
- `bedside_zone`
- `desk_zone`
- `storage_cabinet_zone`

以后任务写法就可以是：

- 从 `kitchen_counter_zone` 取苹果
- 把杯子放到 `dining_table_zone`
- 去 `storage_cabinet_zone` 打开抽屉

而不是：

- 从 `(1.42, -0.67, 0.91)` 取苹果

### 9.2 支撑面和容器必须显式建模

长程 household 任务里，最关键的实体其实不是“物体”，而是：

- 支撑面 support surfaces
- 容器 containers
- 可开合部件 articulations

建议在 metadata 里为这些对象定义统一接口：

- `support_surface_ids`
- `container_ids`
- `articulation_parts`
- `placement_slots`

例如一张桌子可以有：

- `table_top_main`
- `table_edge_left`

一个抽屉柜可以有：

- `drawer_top_inner`
- `drawer_middle_inner`

这样任务成功条件和初始放置规则都更干净。

### 9.3 房屋里必须有“无关资产”

你已经明确提到房间里要有不一定参与任务的家具和物品，这非常重要。

原因：

- 更接近真实家庭环境
- 增加视觉干扰
- 增加搜索与规划复杂度
- 避免任务环境过于“舞台化”

但要控制无关资产的方式：

- 不参与任务 ≠ 完全随机乱堆
- 仍需要语义合理和物理稳定

建议把 clutter 分级：

- `decorative_static`
  - 纯装饰，不参与交互
- `passive_rigid`
  - 可碰撞但通常不需交互
- `potential_distractor`
  - 外观相似、可能误导策略
- `task_related_optional`
  - 和任务有关但非必需操作


## 10. 稳定性设计：这是第一优先级

如果你要做的是长期可维护 benchmark，那么稳定性要压倒“炫酷”。

### 10.1 场景稳定性的主要风险

在 Isaac Sim 6.0.1 下，最容易出问题的是：

- collider 太复杂导致接触抖动
- articulated 家具关节参数不合理
- 小物体质量和接触参数不合理
- 多物体初始放置轻微穿透
- 大场景里材质/灯光/纹理导致渲染或内存问题
- 多环境并行时 env spacing 不够
- 相机过多导致显存爆炸

### 10.2 第一版 benchmark 的稳定性原则

建议你在第一版坚持以下原则：

- 优先 rigid object，不要过早上布料/流体/软体
- articulated 只选最必要的：门、抽屉、冰箱门、微波炉门
- 任务关键对象尺寸不要过小
- 单场景交互对象数量受控
- 每个模板先跑 1000 次 reset 稳定性测试
- 每个任务先跑 200 次无策略随机/脚本回放 smoke test

### 10.3 必须做的稳定性脚本

建议一开始就有下面这些验证：

- `scene_reset_stability_test`
  - 连续 reset 500 到 1000 次，检查爆炸/漂移/穿透
- `object_drop_test`
  - 常见小物体在多种支撑面上掉落稳定性
- `articulation_open_close_test`
  - 柜门/抽屉循环开合稳定性
- `task_spawn_test`
  - 任务对象注入后初始状态是否有效
- `camera_render_test`
  - 多相机下是否掉帧或报错

你后面会发现，这些工具比新任务本身更值钱。


## 11. 推荐的 Python 抽象

建议在 `siubench/` 包里至少做下面这些核心模块。

### 11.1 `siubench.assets`

负责：

- 资产索引
- metadata 读取
- 资产查找与过滤
- 资产验证状态管理

建议核心类：

- `AssetRecord`
- `AssetRegistry`
- `AssetFilter`
- `AssetValidator`

### 11.2 `siubench.scenes`

负责：

- 场景模板
- 家具布局
- prop 注入
- scene compile / build

建议核心类：

- `SceneTemplate`
- `FurnitureLayout`
- `PropPopulationRule`
- `SceneBuilder`
- `SceneCompiler`

### 11.3 `siubench.tasks`

负责：

- 任务定义
- 任务注册
- 指令变体
- 子任务图
- success/failure 条件

建议核心类：

- `TaskSpec`
- `TaskRegistry`
- `SubtaskSpec`
- `TaskCondition`
- `TaskEpisodeBuilder`

### 11.4 `siubench.envs`

负责：

- Isaac Sim app 启动
- world lifecycle
- env reset/step/close
- 多环境并行

建议核心类：

- `SimAppManager`
- `BenchmarkEnv`
- `EpisodeRuntime`
- `EnvFactory`

### 11.5 `siubench.eval`

负责：

- rollout
- 结果记录
- per-subtask 统计
- benchmark summary

建议核心类：

- `EpisodeRunner`
- `BenchmarkRunner`
- `ResultWriter`
- `SummaryAggregator`


## 12. 任务定义建议采用“双层定义”

建议每个任务分成两层：

### 12.1 Task Spec

声明性定义：

- 用哪些场景模板
- 需要哪些对象
- 子任务图
- 成功条件
- 随机化范围

### 12.2 Task Runtime

执行性定义：

- 如何在 episode 中实例化对象
- 如何绑定 success checker
- 如何收集中间状态

这样做的原因：

- spec 可读，适合批量维护
- runtime 可编程，适合复杂逻辑

不要所有事情都塞进 Python 类里，也不要所有事情都塞进 YAML 里。

推荐方式：

- `YAML/JSON` 做任务配置
- `Python` 做运行逻辑和条件检查


## 13. 任务类型规划建议

你既然聚焦 long-horizon，建议从“家庭整理与跨区域操作”入手，而不是传统桌面 pick-place。

推荐第一批任务家族：

### 13.1 Tidy / Restore

- 把遥控器放回抽屉
- 把书放回书架
- 把餐具归位
- 把洗漱用品放回柜子

优点：

- 很符合家庭场景
- 自然带有“找物体 + 开容器 + 放置”链条

### 13.2 Fetch and Deliver

- 从厨房拿杯子到餐桌
- 从卧室拿书到书桌
- 从储物柜拿清洁用品到水槽边

优点：

- 强调跨区域导航与搬运

### 13.3 Multi-Object Organization

- 把桌面三样东西分别归位
- 把散落物品分类放进不同容器

优点：

- 天然是长程、多步、多约束

### 13.4 Open-Search-Interact-Close

- 打开柜门找到指定物体并取出
- 打开抽屉放入物体并关闭

优点：

- 强调 articulated furniture 与容器交互

### 13.5 Cross-Room Sequential Tasks

- 去厨房拿杯子，再去客厅放到茶几上
- 去卧室拿书，再去书房放到书桌左侧

优点：

- 更贴近 long-horizon benchmark 的核心价值


## 14. Benchmark 评分体系建议

不要只做 binary success rate。

建议至少记录：

- `task_success`
- `subtask_completion_rate`
- `time_to_success`
- `path_efficiency`
- `manipulation_error_count`
- `object_drop_count`
- `collision_count`
- `recovery_needed`

建议把评分分成三层：

1. **最终成功**
2. **中间进度**
3. **行为质量**

这样后续分析模型能力时更有价值。


## 15. 可维护性的关键约束

### 15.1 统一命名规范

资产、区域、对象、关节、任务 id 必须统一命名。

建议：

- 资产：`category_name_index`
- 任务：`family_room_goal_variant`
- 区域：`roomname_function_zone`
- 关节：`object_part_joint`

### 15.2 每一个模板和任务都要能单独预览

必须提供：

- `preview scene template`
- `preview task spawn`
- `preview articulation`

否则后面每改一点都要人工开大工程调试，效率会很差。

### 15.3 不要依赖隐式约定

例如：

- 不要默认“所有 drawer 的第一根关节叫 joint_0”
- 不要默认“所有桌面高度都差不多”
- 不要默认“同类资产碰撞体质量一致”

这些信息都应该显式出现在 metadata 或 config 里。


## 16. 推荐的开发顺序

下面这个顺序是为了尽量降低返工。

### Phase 0: 基础环境打通

目标：

- Isaac Sim 6.0.1 环境稳定运行
- 项目骨架建立
- CLI 和配置加载打通

交付物：

- `pyproject.toml`
- `scripts/siubench.sh`
- `doctor` 命令
- 最小 world 启动脚本

### Phase 1: 资产库和验证流水线

目标：

- 建立资产 metadata 规范
- 建立资产导入与验证脚本
- 积累一批 validated assets

交付物：

- `AssetRegistry`
- `validate_assets.sh`
- 第一批高质量资产

### Phase 2: 通用房屋模板

目标：

- 建立 4 到 6 个房屋模板
- 每个模板支持家具 slot 和 clutter zone
- 场景编译器可导出最终 scene

交付物：

- `SceneTemplate`
- `SceneBuilder`
- 模板预览脚本

### Phase 3: 任务注入系统

目标：

- 支持往基础房屋模板里注入任务专用对象
- 支持初始状态采样与合法性校验
- 支持 success/failure checker

交付物：

- `TaskSpec`
- `TaskEpisodeBuilder`
- `ConditionChecker`

### Phase 4: 第一批长程任务

目标：

- 先做 10 到 15 个高质量 long-horizon 任务
- 分布在 3 到 4 个房屋模板中

交付物：

- 任务注册表
- 任务 smoke 测试
- benchmark summary 输出

### Phase 5: 评测与扩容

目标：

- 支持批量评测、结果汇总、seed 管理
- 扩到 30+ 任务

交付物：

- `BenchmarkRunner`
- `SummaryAggregator`
- task splits


## 17. 第一版最小可行产品（MVP）建议

不要一开始就做“全屋多房间超复杂任务集合”。

建议 MVP：

- 2 个房屋模板
- 1 个机器人 embodiment
- 40 到 60 个 validated assets
- 8 到 10 个任务
- 3 类任务家族
- 统一评测接口

推荐 MVP 组合：

- 模板：
  - `open_kitchen_living_01`
  - `bedroom_study_01`
- 任务：
  - 收纳类 4 个
  - 取放类 3 个
  - 开合容器类 3 个

这样比较容易在 6.0.1 上先打稳。


## 18. 你现在最应该避免的坑

### 18.1 不要先做超多任务

任务多但环境不稳，后面会全部返工。

### 18.2 不要直接复刻别人的代码结构

你可以借鉴 RoboDojo、GenManip、RoboLab 的思想，但不要硬拼三套框架。

更好的做法是：

- 学 RoboDojo 的 benchmark 外壳
- 学 GenManip 的配置驱动场景和资产思路
- 学 RoboLab 的任务抽象和运行方式
- 但用你自己的最小核心实现

### 18.3 不要让场景生成逻辑散落在任务脚本里

这是后期最容易失控的地方。

### 18.4 不要让资产验证依赖人工记忆

一定要脚本化、可追踪。

### 18.5 不要太早引入复杂物理

布料、液体、碎物、高自由度可变形体，第一版都应谨慎。


## 19. 我建议你现在就定下来的规范

建议立即写成文档并严格执行：

- 资产 metadata 规范
- 场景模板规范
- 区域与 slot 命名规范
- 任务 spec 规范
- success/subtask 规范
- 输出结果格式规范

如果这几件事不先定，后面任务一多会非常痛苦。


## 20. 最终建议的落地方案

如果让我帮你定一个最可行、最稳、最适合从 0 开始的方案，我会建议：

### 方案主线

- 用 **Isaac Sim 6.0.1**
- 新建独立项目 `siubench`
- 先不做历史兼容
- 先做 **资产验证系统 + 房屋模板系统 + 任务注入系统**
- 先完成 **少量高质量 long-horizon household tasks**

### 架构主线

- `Asset Registry`
- `Scene Template + Slot + Zone`
- `Task Spec + Subtask Graph + Condition Checker`
- `Benchmark Runner + Smoke Test + Summary`

### 第一阶段成功标准

只要你能做到下面这些，就说明方向对了：

- 两个房屋模板可稳定 reset
- 至少 50 个 validated assets
- 至少 10 个 long-horizon 任务可批量跑
- 每个任务有 subtask progress 和 final success
- 每次改场景/资产后能快速 smoke test

这比一开始堆 50 个脆弱任务要强得多。


## 21. 建议的下一步行动清单

你现在最值得马上开始做的事情，按顺序是：

1. 建 `siubench` 仓库骨架和 `pyproject.toml`
2. 定义资产 metadata schema
3. 写资产验证与预览脚本
4. 先做 2 个房屋模板
5. 做 `zone / slot / support surface / container` 抽象
6. 做 `TaskSpec` 和 success checker
7. 先落 8 到 10 个任务
8. 做 smoke test 和 benchmark summary


## 22. 如果继续推进，我建议的具体协作顺序

如果你愿意，我下一步最适合继续帮你的不是再写泛泛建议，而是直接继续做下面三件事之一：

1. 为 `siubench` 直接起一个 **项目骨架**
2. 为 `siubench` 写一份 **资产 metadata schema + scene/task config schema**
3. 为 `siubench` 写一个 **MVP 目录结构 + 最小运行入口 + 文档模板**

这三步会把上面这份规划真正变成能动手的工程起点。
