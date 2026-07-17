# SIUBench 基于任务文件的场景构建计划

## 目标

本文档描述 SIUBench 第一阶段的代码构建计划：

> 给定一个任务定义文件 `task.yml`，启动 Isaac Sim，并搭建出一个后续可以用于交互、执行和数采的仿真环境。

当前阶段只关注“搭场景”。暂时不做策略推理、奖励判断、轨迹保存、模型训练。

目标流程是：

```text
task.yml
  -> 任务配置读取与校验
  -> 资产解析
  -> 场景构建
  -> 场景检查
  -> Isaac Sim GUI / 截图 / 保存 stage
```

## 总体判断

RoboDojo 可以参考，但不适合照抄。它比较适合桌面操作任务，场景大多是：

```text
简单 room 壳 + 桌子/传送带 + 桌面物体 layout
```

SIUBench 面向移动操控，需要更丰富的室内场景：

```text
不同房型
不同房间风格
家具摆放结构
支撑面
容器
机器人起点
导航空间
目标交互物体
```

因此，SIUBench 应该把“场景”当作任务的一等组成部分。更合理的设计是拆成：

```text
SceneTemplate  场景模板
SceneInstance  场景实例
TaskInstance   任务实例
```

## 数据分层设计

### 1. SceneTemplate：场景模板

场景模板描述一种可复用的房型或公寓结构。它不是某个具体任务，而是一个可复用的空间模板。

负责描述：

```text
房间 shell
房间拓扑
墙 / 地板 / 门
语义区域
家具槽位
支撑面槽位
导航区域
```

示例：

```yaml
scene_template_id: kitchen_living_01
type: apartment
base_usd: assets/scenes/templates/kitchen_living_01/shell.usda

rooms:
  kitchen:
    polygon: [[0, 0], [4, 0], [4, 3], [0, 3]]
  living_room:
    polygon: [[0, 3], [5, 3], [5, 7], [0, 7]]

slots:
  kitchen.counter_main:
    type: support_surface
    pose: [1.2, 0.4, 0.9, 1, 0, 0, 0]
    size: [2.4, 0.6]
  kitchen.fridge_slot:
    type: furniture
    allowed_categories: [fridge]
```

### 2. SceneInstance：场景实例

场景实例是一个具体布置好的房间。第一版可以在 Isaac Sim GUI 里手工摆好，然后导出成结构化 YAML。

负责描述：

```text
具体 room 资产
具体家具资产
家具 pose
支撑面 metadata
容器 metadata
导航 metadata
机器人可用起点区域
```

示例：

```yaml
scene_instance_id: kitchen_seed_0001
template: kitchen_living_01
base_stage: configs/scenes/authored/kitchen_seed_0001.usda

entities:
  room_0:
    role: room
    asset_id: room_kitchen_001
    prim_path: /World/Scene/Room/room_0
    pose: [0, 0, 0, 1, 0, 0, 0]
    scale: [1, 1, 1]

  counter_0:
    role: furniture
    category: counter
    asset_id: counter_012
    prim_path: /World/Scene/Furniture/counter_0
    pose: [0, 0, 0, 1, 0, 0, 0]
    scale: [1, 1, 1]
    surfaces:
      top:
        frame: [0, 0, 0.92, 1, 0, 0, 0]
        size: [1.4, 0.6]

  sink_0:
    role: container
    category: sink
    asset_id: sink_003
    prim_path: /World/Scene/Furniture/sink_0
    pose: [1.5, 0.2, 0.8, 1, 0, 0, 0]
```

### 3. TaskInstance：任务实例

任务实例引用一个场景实例，并在其中加入机器人、目标物体、指令和后续执行信息。

负责描述：

```text
引用哪个场景实例
机器人类型和起点
目标物体
自然语言指令
未来的成功条件
未来的动作和执行设置
```

示例：

```yaml
task_id: kitchen_pick_mug_0001

scene:
  instance: configs/scenes/scene_instances/kitchen_seed_0001.yml

robot:
  id: mobile_manipulator_01
  start_pose: [1.2, 2.4, 0.0, 1, 0, 0, 0]

objects:
  target_mug:
    role: target
    category: mug
    asset_id: mug_red_004
    spawn_on: counter_0.top
    pose: [0.3, -0.2, 0.92, 1, 0, 0, 0]
    scale: [1, 1, 1]
    physics: rigid

instruction:
  text: Pick up the red mug from the counter.

interaction:
  enabled: false

success:
  enabled: false
```

第一阶段只真正使用这些字段：

```text
scene
robot
objects
```

其他字段可以先保留，但不执行。

## 推荐代码目录

```text
siubench/
  specs/
    task_spec.py
    scene_spec.py
    robot_spec.py
    object_spec.py

  io/
    load_yaml.py
    export_stage.py
    export_seed.py

  assets/
    catalog.py
    resolver.py
    metadata.py

  scene/
    builder.py
    entity.py
    validators.py
    randomize.py

  sim/
    app.py
    stage.py
    prims.py
    physics.py
    camera.py

  tools/
    view_task.py
    validate_task.py
    export_from_gui.py
    snapshot_task.py

configs/
  assets/
    catalog.yml
  robots/
    robots.yml
  scenes/
    templates/
    instances/
    authored/
  tasks/
```

## 核心脚本

### `tools/view_task.py`

这是第一阶段最重要的入口脚本。

示例：

```bash
python tools/view_task.py --task configs/tasks/kitchen_pick_mug_0001.yml --gui
```

功能：

```text
读取 task YAML
校验 task schema
启动 Isaac Sim
解析 asset_id 到 USD 路径
加载 scene instance
加载家具
加载机器人
加载目标物体
设置 pose / scale / physics
打开 GUI
可选保存 assembled USD stage
```

建议流程：

```python
app = launch_isaac(headless=args.headless)
task = TaskSpecLoader.load(args.task)
resolved_task = AssetResolver(catalog).resolve_task(task)
built_scene = SceneBuilder().build_task(resolved_task)
SceneValidator().validate(built_scene, task)
save_stage_if_requested(built_scene)
app.run_until_closed()
```

### `tools/validate_task.py`

无 GUI 的任务检查脚本。

示例：

```bash
python tools/validate_task.py --task configs/tasks/kitchen_pick_mug_0001.yml
```

功能：

```text
检查 YAML schema
检查资产路径是否存在
检查机器人路径是否存在
检查 pose 格式
检查 spawn_on 引用是否合法
检查被引用的支撑面是否存在
可选做简单 bbox 碰撞检查
```

### `tools/snapshot_task.py`

用于批量视觉验收。

示例：

```bash
python tools/snapshot_task.py --task configs/tasks/kitchen_pick_mug_0001.yml --out previews/
```

输出：

```text
previews/kitchen_pick_mug_0001_front.png
previews/kitchen_pick_mug_0001_top.png
previews/kitchen_pick_mug_0001_meta.json
```

功能：

```text
构建任务场景
设置标准相机
渲染预览图
写出 metadata 摘要
```

### `tools/export_from_gui.py`

从 Isaac Sim GUI authoring 到结构化场景 seed 的桥接脚本。

示例：

```bash
python tools/export_from_gui.py --out configs/scenes/instances/kitchen_seed_0001.yml
```

功能：

```text
读取当前 USD stage
遍历 /World/Scene
读取 prim transform
读取 custom attributes，例如 role/category/asset_id
导出 scene_instance.yml
可选保存当前 stage 为 authored_scene.usda
```

推荐 authoring 流程：

```text
打开 Isaac Sim GUI
手动摆放 room / furniture / robot / objects
给 prim 稳定命名
添加 custom attributes：role/category/asset_id
运行 export_from_gui.py
运行 view_task.py 重新加载并验证
```

## 核心模块

### `specs/*`

定义任务、场景、机器人、物体的数据结构。

职责：

```text
把 YAML 解析成结构化对象
提供默认值
规范化路径和 pose
校验必要字段
保留未来字段，但不执行
```

第一版可以用 dataclass。后续如果需要更严格 schema，再换成 Pydantic 或 JSON Schema。

### `assets/catalog.py`

读取资产目录。

示例：

```yaml
assets:
  mug_red_004:
    category: mug
    type: object
    usd_path: assets/objects/mugs/mug_red_004.usd
    default_scale: [1, 1, 1]
    physics:
      type: rigid
      mass: 0.12

  counter_012:
    category: counter
    type: furniture
    usd_path: assets/furniture/counters/counter_012.usd
    surfaces:
      top:
        local_pose: [0, 0, 0.9, 1, 0, 0, 0]
        size: [1.4, 0.6]
```

职责：

```text
asset_id -> USD 路径
asset_id -> 默认 scale
asset_id -> 默认 physics
asset_id -> 语义 metadata
category -> 候选资产池
```

### `assets/resolver.py`

把任务和场景里的引用转成可构建记录。

职责：

```text
解析 asset_id 到 USD 路径
合并 task 覆盖项和 asset 默认值
解析 spawn_on 引用
把相对 pose 转成世界 pose
返回 resolved scene entities
```

### `scene/builder.py`

真正构建 Isaac Sim 场景的核心模块。

职责：

```text
创建或清空 stage
加载 scene instance
加载 room shell
加载家具
加载机器人
加载目标物体
设置 transform
设置 scale
设置 physics
创建 light 和 camera
返回 BuiltScene 句柄
```

第一版建议使用 Isaac Sim 原生 API，不要一开始绑定 Isaac Lab：

```text
SimulationApp
add_reference_to_stage
create_prim
set transform
apply rigid body / collision APIs
```

Isaac Lab 可以等第三阶段需要多环境 reset/step、大规模执行时再接入。

### `scene/validators.py`

构建后的场景检查工具。

职责：

```text
检查缺失资产
检查缺失 prim
检查非法 spawn_on 引用
检查基础 bbox 碰撞
检查物体是否悬空
检查机器人起点
检查标准截图是否能正常渲染
```

### `scene/randomize.py`

第一阶段可以先留空，但建议预留。

后续职责：

```text
小范围位置扰动
同类资产替换
材质替换
颜色随机化
灯光随机化
从 seed 生成 task variants
```

## Isaac Sim GUI Authoring 策略

一开始不要手写所有 pose。建议先用 Isaac Sim GUI 手工搭几个高质量 seed。

推荐第一批 seed：

```text
kitchen_counter_seed_0001
living_room_table_seed_0001
bedroom_nightstand_seed_0001
bathroom_sink_seed_0001
office_desk_seed_0001
```

每个 seed 至少包含：

```text
一个房间 shell
3-8 个家具资产
一个机器人起点
1-3 个可操作支撑面
1-3 个可交互物体
支撑面 metadata
必要时包含容器 metadata
预览图
```

每个手工 seed 保存三份东西：

```text
authored_scene.usda
scene_instance.yml
preview.png
```

## 第一阶段里程碑

### Milestone 1：最小静态场景

输入：

```text
一个 scene_instance.yml
一个 task.yml
一个 asset catalog
```

输出：

```text
Isaac Sim 能打开
room 能加载
一个家具能加载
一个目标物体能加载
```

### Milestone 2：机器人和物体摆放

新增：

```text
机器人加载
机器人 start pose
spawn_on 支撑面解析
目标物体 pose 放置
```

### Milestone 3：检查和预览

新增：

```text
validate_task.py
snapshot_task.py
缺失资产检查
基础碰撞/悬空检查
预览图生成
```

### Milestone 4：GUI 导出

新增：

```text
export_from_gui.py
custom attribute 命名约定
scene_instance 导出
round-trip 测试：GUI authored scene -> YAML -> rebuilt scene
```

### Milestone 5：为后续交互准备

新增：

```text
physics 设置
collision 设置
articulated object 支持
稳定保存 stage
BuiltScene API，供后续 executor 使用
```

## 第一阶段完成标准

第一阶段完成时应该满足：

```text
给定一个 task.yml，view_task.py 能打开正确的 Isaac Sim 场景
场景中包含 room、家具、机器人、目标物体
场景可以保存为 assembled USD
snapshot_task.py 能生成预览图
validate_task.py 能发现缺失资产和非法引用
GUI 手工搭建的 seed 可以导出并重新加载
代码不依赖 policy server、reward loop、data recorder
```

## 后续扩展路径

第一阶段之后：

```text
第二阶段：任务管理 / 任务生成
  从场景 seed 批量生成 task 文件
  做小范围 pose/material/asset randomization

第三阶段：执行和数采
  增加 controller / teleop / planner / model policy
  增加 observation manager
  增加 recorder
  增加 success checker

第四阶段：训练和推理
  消费采集到的数据集
  训练模型
  把模型重新接回 executor
```

注意：这些后续阶段不要塞进 `SceneBuilder`。`SceneBuilder` 应该始终只负责搭建场景。
