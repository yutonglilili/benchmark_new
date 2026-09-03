# USD 场景优化方案：三类资产、任务级 USD 与单机并行准备

## 1. 当前采用的最终思路

当前场景还没有把“待交互资产”放到统一目录中。因此不应继续依赖目录名猜测资产语义，也不应直接对整棵场景使用宽泛的 AABB 规则。

场景目前按 `second_bedroom`、`kitchen`、`living_room` 等房间组织是合理的，不需要为了优化把 root 下的资产物理搬到 `visual_only`、`static_collision`、`interactive` 三个目录。房间层级表达空间归属，A/B/C 分类表达物理角色，两者是正交信息。推荐保留原有房间树，并在外部资产清单中为每个 composed prim 标注角色；任务级 override 再覆盖默认角色。

推荐采用以下流程：

```text
原始场景 USD（只读、永不覆盖）
        ↓
一次性建立 root 下的资产分类/任务元数据
        ↓
为每个 task 生成一份优化后的 task USD
        ↓
Isaac Sim 验证单任务功能和物理
        ↓
同一 task 的多个 seed 只 reset 状态，不重新生成 USD
        ↓
单台 5090 上测试 num_envs=2/4/8...
```

你的三类资产定义如下：

| 类别 | 典型资产 | 视觉 | 碰撞 | 刚体/关节 | 任务期间状态 |
|---|---|---|---|---|---|
| A：视觉固定资产 | 灯、壁画、装饰、基本不会撞到的摆件 | 保留 | 关闭 | 关闭 | 固定 |
| B：静态碰撞资产 | 墙、地面、台面、大型家具外壳、固定家电 | 保留 | 低成本代理 | 静态/固定 | 固定 |
| C：任务交互资产 | 需要开关的柜门/抽屉/微波炉门，苹果、盘子等 | 保留 | 专用 collider | 动态/kinematic/articulation | 由任务和 seed 改变 |

分类是“资产在 benchmark 中的物理角色”，不是资产名称。一个冰箱可能在任务 1 中属于 B（只作为障碍物），在任务 8 中属于 C（需要打开冰箱门）；因此建议资产有一个默认分类，每个任务再生成一层 override，把当前目标部件提升为 C。

## 2. 原始场景 USD 应该怎么处理

原始文件，例如：

```text
assets/lyt_scenes/scene_1_bread_plate.usda
```

必须视为只读输入。不要直接在这个文件上保存优化结果，也不要为了不同任务修改它。第一步应完成以下工作：

### 2.1 确认 composed stage

在 Isaac Sim Python 环境中打开原始 USD，记录：

- default prim；
- 所有 root 下的一级资产路径；
- payload/reference 来源；
- Mesh、RigidBody、CollisionAPI、Joint、ArticulationRoot；
- 资产的视觉子树和物理子树；
- 门、抽屉、微波炉、冰箱等关节的真实 prim path；
- 苹果、盘子等小物体的真实 prim path。

不能只看源文件中的几行文本；最终分类应基于 composed stage 中 Isaac Sim 实际加载的 prim path。

### 2.2 建立场景资产清单（不改原始 root 层级）

建议为每个基础场景建立一份清单，例如：

```text
configs/scenes/scene_1_assets.yaml
```

示例：

```yaml
scene_id: scene_1
source_usd: assets/lyt_scenes/scene_1_bread_plate.usda
assets:
  - id: cupboard_main
    prim_path: /root/kitchen/model_cupboard
    default_role: static_collision
    visual: true
    collision_proxy: structured_boxes
    articulated_parts:
      - prim_path: /root/kitchen/model_cupboard/drawer_01
        joint_path: /root/kitchen/model_cupboard/joint_drawer_01

  - id: wall_picture_01
    prim_path: /root/living_room/model_picture_01
    default_role: visual_fixed
    visual: true
    collision: false

  - id: plate_01
    prim_path: /root/kitchen/plate_01
    default_role: interactive
    interactive_type: dynamic_object
    collision_proxy: asset_or_convex
```

清单是人工确认一次、脚本重复使用；不是每个任务重新编辑完整 Physics 参数。清单中的 `prim_path` 可以继续是 `/root/kitchen/...` 或 `/root/living_room/...`，不要求移动 prim 或重写原始场景。

## 3. 三类资产的具体处理规则

### A 类：视觉固定资产

适用对象：灯、壁画、装饰画、墙上装饰、远离机器人运动空间且不需要作为障碍物的摆件。

处理方式：

1. 保留 Render purpose 的视觉 Mesh、材质、纹理和变换；
2. 对视觉 Mesh 设置 `physics:collisionEnabled = false`；
3. 禁用或移除其 RigidBodyAPI、ArticulationAPI 和 Joint；
4. 不创建 ContactSensor 或 contact report；
5. 不生成碰撞 proxy；
6. 不在每个 seed 中重新设置位置，这些资产保持固定。

注意：只有确认机器人不会依赖它作为障碍物时才能归入 A 类。如果墙上突出的装饰可能被机械臂碰到，应归入 B 类或为其保留简单 Box proxy。

### B 类：静态碰撞资产

适用对象：墙、地板、天花板、台面、柜体外壳、大型固定家具、固定家电外壳。

处理方式：

1. 视觉 Mesh 保留用于渲染；
2. 关闭高模 Mesh 的 CollisionAPI；
3. 创建低成本静态碰撞代理；
4. 代理不作为动态刚体，不参与关节求解；
5. 只在机器人可能到达的区域保留必要碰撞；
6. 不为背景 B 类资产创建 ContactSensor。

碰撞代理优先级：

```text
资产自带 proxy
    > primitive（Box/Cuboid）
    > 多 Box 组合
    > convex decomposition / CoACD
    > 低三角形 Mesh
```

墙、地面、台面和实体柜体可以使用 Box 或简单 convex。代理需要略微留出合理的安全 margin，但不能扩大到阻塞真实可操作空间。

### C 类：任务交互资产

适用对象：当前任务需要打开/关闭的柜门、抽屉、冰箱门、洗碗机门、微波炉门，以及苹果、盘子等需要被抓取、放置或移动的物体。

处理方式：

1. 保留真实 articulation 链、joint、limit、axis 和 drive；
2. 保留或制作适合运动的专用 collider；
3. 当前任务目标的 articulation 设置为 active；
4. 非当前任务的 articulation 固定在指定初始状态；
5. 动态小物体保留质量、摩擦、碰撞和可抓取属性；
6. 只有必要的目标对象进入动态/接触白名单。

#### 绝对禁止：交互家具使用整体 AABB

冰箱、橱柜、抽屉、微波炉和洗碗机不能用一个包住整个资产的 AABB 作为碰撞体。整体 AABB 会填满：

- 门前的旋转扫掠空间；
- 抽屉的滑出空间；
- 柜体和冰箱内部的可达空间；
- 把手周围的机械臂接近空间。

正确做法是：

- 使用资产作者提供的专用 collision proxy；
- 或将柜体拆成底板、侧板、顶板、后板和门板等多个薄 Box；
- 门板作为随 joint 运动的独立碰撞体；
- 抽屉箱体和抽屉面板作为关节子树；
- 为门的 sweep volume 和抽屉拉出方向定义 clearance；
- 在 Isaac Sim 中检查初始状态无重叠、全开状态无异常穿透。

## 4. 默认分类与任务 override

不建议为每个任务复制一套复杂规则。推荐两层配置：

```text
scene_assets.yaml       # 每个场景的默认资产分类
task_override.yaml      # 当前任务把哪些部件激活为 C 类
```

示例：

```yaml
task_id: T8
scene_id: F2-A
activate:
  - prim_path: /root/kitchen/model_cupboard/drawer_01
    role: articulation_target
    initial_state: seed_defined
  - prim_path: /root/kitchen/model_microwave001/door
    role: articulation_target
    initial_state: seed_defined
dynamic_objects:
  - prim_path: /root/kitchen/apple_01
    role: dynamic_target
  - prim_path: /root/kitchen/plate_01
    role: dynamic_target
freeze:
  - /root/kitchen/model_fridge_1
```

脚本读取默认清单和任务 override，生成任务专属 USD。任务只声明“哪些对象激活”，不重新描述整套场景。

## 5. 每个任务生成一份优化 USD 的推荐结构

你的想法是合理的：预先为每个任务生成一份优化 USD，可以避免运行时反复修改大型场景。但建议使用可追溯的 composition layers，而不是复制一份无法追踪来源的巨大 flatten 文件。

推荐目录：

```text
assets/optimized_tasks/F2-A/T8/
├── scene.usda                 # 任务运行入口
├── visual_override.usda       # A 类视觉属性和可选 LOD
├── static_collision.usda      # B 类静态代理
├── articulated_override.usda  # C 类 articulation/冻结/碰撞设置
├── task_metadata.yaml         # 任务目标和激活白名单
├── physics_report.json        # 优化前后统计
└── source_hashes.json         # 原始 USD/规则/任务配置 hash
```

`scene.usda` 通过 subLayer/reference 组合原始场景和 override layers。原始资产仍可更新，任务 USD 可以根据 hash 重新生成。只有外部工具明确要求单文件时，才生成 flatten 副本。

## 6. 从原始 USD 到任务 USD 的严格处理顺序

### 当前已落地的脚本与文件

本场景已经提供可运行的最小闭环（均只生成新文件，不覆盖源文件）：

* `scripts/audit_usd_scene.py`：在 composed stage 上输出 prim、Mesh、碰撞、刚体、关节和 articulation root 清单。
* `scripts/build_task_scene.py`：读取场景资产清单和任务清单，关闭 A 类物理、为 B 类生成排除交互子树的静态代理，并保留 C 类目标。
* `configs/scenes/scene_1_bread_plate_assets.json`：当前场景的默认 A/B/C 角色和橱柜/冰箱排除项。
* `configs/tasks/scene_1_bread_plate_default.json`：当前示例任务的交互白名单（面包、盘子）及冻结 articulation。

先审计原始 composed stage：

```bash
conda activate lyt_isaac50
cd /home/lyt/benchmark_new/My_Project
python scripts/audit_usd_scene.py \
  --input assets/lyt_scenes/scene_1_bread_plate.usda \
  --output outputs/scene_1_bread_plate.audit.json
```

再构建任务级入口 USD：

```bash
python scripts/build_task_scene.py \
  --scene-config configs/scenes/scene_1_bread_plate_assets.json \
  --task-config configs/tasks/scene_1_bread_plate_default.json \
  --output assets/optimized_tasks/scene_1_bread_plate/scene.usda \
  --report assets/optimized_tasks/scene_1_bread_plate/physics_report.json
```

输出的 `scene.usda` 是引用原始场景的轻量 override layer，位于
`assets/optimized_tasks/scene_1_bread_plate/`；原始
`assets/lyt_scenes/scene_1_bread_plate.usda` 不会被写入。当前实现的代理是
“排除交互子树后的包围盒”，用于先打通链路；橱柜/冰箱正式基准仍应进一步把
柜体侧板、底板、背板等替换成结构化多个 Box，并对门/抽屉做 sweep/重叠回归。

对每个基础场景和任务按以下顺序执行：

### Step 1：审计原始场景

- 记录 composed prim 树和来源 layer；
- 导出资产清单；
- 标记 A/B/C 默认类别；
- 标记所有 articulation、joint 和 collision mesh；
- 确认任务目标路径；
- 检查未分类资产。

### Step 2：审计任务 override

- 确认当前任务需要激活的门、抽屉、电器和小物体；
- 确认非目标 articulation 的冻结状态；
- 检查 `tracked_object` 不会被误当成 dynamic；
- 检查每个目标路径确实存在于 composed stage；
- 检查任务场景和阶段边界没有数据泄漏。

### Step 3：生成 A 类 override

- 关闭 A 类 CollisionAPI；
- 禁用其刚体和关节；
- 保留视觉和材质；
- 写入 A 类统计。

### Step 4：生成 B 类静态代理

- 关闭 B 类高模碰撞；
- 创建静态 Box/primitive/convex proxy；
- 合并可合并的固定结构，减少 shape 数；
- 确认代理没有占据 C 类的开口和扫掠空间；
- 写入 proxy 类型、体积、三角形和 shape 数。

### Step 5：生成 C 类交互覆盖

- 保留目标 articulation 链和 joint；
- 移除会重复计算的高模 collider；
- 加载专用碰撞 proxy；
- 应用 joint axis、limit、drive 和初始状态；
- 将动态小物体设置为 dynamic rigid body；
- 只把当前任务对象加入 contact/query 白名单。

### Step 6：输出任务 USD 和报告

- 输出 `scene.usda` 和各 layer；
- 不覆盖原始 USD；
- 保存 source/rule/task hash；
- 统计 active rigid body、articulation、joint、collision shape、mesh triangle、sensor 数量；
- 记录未匹配 prim 和警告；
- 输出可回退路径。

## 7. 第一个场景应该怎么做

建议先处理：

```text
assets/lyt_scenes/scene_1_bread_plate.usda
```

但第一轮不要直接批量处理全部任务。先建立一个安全样例任务：

1. 确认面包和盘子的真实 prim path；
2. 确认它们是否需要被抓取/移动；
3. 确认场景中的橱柜、冰箱、微波炉和抽屉路径；
4. A 类先处理灯和壁画；
5. B 类先处理墙、地面、台面和确定没有开口的固定家具；
6. 橱柜/冰箱/微波炉等暂时保留原 collider，除非已经有专用 proxy；
7. 生成第一份任务 USD；
8. 在 Isaac Sim 5.0 中加载原始和优化场景；
9. 用固定动作验证移动、接近、抓取/放置和必要的门/抽屉动作；
10. 验证通过后，再把安全规则复制到其余任务。

## 8. 物理和功能验收

每个任务 USD 至少做以下检查：

### A/B/C 分类检查

- A 类仍然可见；
- A 类无 CollisionAPI、RigidBody 或 Joint；
- B 类能够阻挡机器人；
- B 类不作为动态刚体漂移；
- C 类目标关节可按规定运动；
- 非目标 C 类部件不会自行运动；
- 动态小物体可被抓取和放置。

### 几何和可达性检查

- 目标初始状态与静态代理不重叠；
- 门把手可达；
- 门全开或规定开度可达；
- 抽屉能拉出规定距离；
- 柜体内部空间没有被代理封死；
- 机器人不会穿墙、穿台面或穿固定家具；
- CuRobo 和 PhysX 使用的静态世界基本一致。

### 性能检查

记录优化前后：

- USD load 时间；
- PhysX cooking 时间；
- active rigid body/articulation/joint 数；
- collision shape 数；
- collision mesh 三角形数；
- ContactSensor 数；
- physics step P50/P95；
- CuRobo world 构建时间；
- GPU 显存峰值；
- episode 端到端耗时。

优化只有在功能不回归且端到端耗时下降时才算成功。

## 9. 与 seed 和单机并行的衔接

任务 USD 生成后，同一任务的不同 seed 不再生成新的 USD，只调用运行时 reset：

```text
load task scene.usda：一次
seed 0：reset 动态小物体、开度、光照、导航起点
seed 1：reset 动态小物体、开度、光照、导航起点
...
```

seed 不改变：房型、大型家具布局、资产型号、静态代理和场景拓扑。

seed 只改变：

- 小物体位置/朝向；
- 目标门/抽屉初始开度；
- 光照；
- 导航起点/朝向。

先在单环境中连续 reset 20–50 个 seed，确认状态不残留，再在同一个 Isaac Sim 进程中运行：

```text
num_envs=1 → 2 → 4 → 8 → 16
```

同一个 batch 先限制为相同 `scene_id + task_id`，多个环境只使用不同 seed。每个 env 必须拥有独立的 agent state、任务状态、动态物体状态、关节状态和模型请求 ID。

## 10. 现有脚本的定位和需要修改的地方

当前 `scripts/optimize_usd_scene.py` 可以保留作为基础，但需要按本方案演进：

1. 继续保留 `--dry-run`、override 输出和原始文件回退；
2. 规则输入从简单 action 列表升级为场景资产清单 + task override；
3. `static_proxy` 的单 AABB 仅允许用于明确的 B 类实体静态物体；
4. 增加 `proxy_mode=asset_proxy|boxes|convex|mesh`；
5. 增加 `clearance` 或 door/drawer sweep 配置；
6. 增加 `dynamic_target`、`articulation_target`、`tracked_object` 语义；
7. 生成独立的 visual/static/articulated layers；
8. 增加 `--report` 和 `source_hashes`；
9. 将未匹配 prim 视为警告或错误，而不是静默跳过；
10. 在 Isaac Sim 中增加真实 stage load 和 Physics 回归脚本。

当前脚本不应直接用以下方式生成正式任务场景：

```bash
--task-file some_task.py
```

如果该参数只是从 `OBJECT_PRIM_PATHS` 读取路径，不能证明这些对象都必须是动态物体。正式任务应改用明确的 task override 清单。

## 11. 当前 `scene_1_bread_plate.usda` 的下一步命令

先做审计，不写文件：

```bash
conda activate lyt_isaac50
cd /home/lyt/benchmark_new/My_Project

python scripts/optimize_usd_scene.py \
  --input assets/lyt_scenes/scene_1_bread_plate.usda \
  --rules configs/usd_optimization_rules.json \
  --dry-run \
  --report outputs/scene_1_bread_plate.dry_run.json
```

这一步只验证当前旧规则命中了哪些 prim，不能直接作为正式任务优化结果。当前已知该场景的 dry-run 命中灯具、橱柜和冰箱；在完成 A/B/C 清单前，不应直接把冰箱或橱柜的整体 AABB 用于任务。

完成资产清单和任务 override 后，再使用升级后的脚本生成：

```bash
python scripts/build_task_scene.py \
  --scene-config configs/scenes/scene_1_assets.yaml \
  --task-config configs/tasks/T8.yaml \
  --output assets/optimized_tasks/scene_1/T8/scene.usda \
  --report assets/optimized_tasks/scene_1/T8/physics_report.json
```

上面的 `build_task_scene.py` 是目标接口示例；当前仓库还需要先把现有优化脚本扩展到该接口，不能假设这个命令现在已经存在。

## 12. 完成标准

第一阶段完成的定义：

- 原始 USD 从未被覆盖；
- 一个真实场景有完整 A/B/C 资产清单；
- 一个任务有明确 task override；
- 任务 USD 可以被 Isaac Sim 5.0 加载；
- A 类不参与物理；
- B 类可阻挡机器人且不产生不必要动态计算；
- C 类目标可以完成规定交互；
- 非目标门、抽屉和家电不会自行运动；
- 单环境固定动作和 20–50 个 seed reset 通过；
- 优化前后统计数据完整；
- 任务 USD 可以回退到原始场景；
- 通过后才开始 `num_envs=2/4/8` 并行压测。

核心原则是：

> 先把每个任务的物理语义写清楚，再生成任务级 USD；视觉固定资产不进入物理，静态结构使用低成本代理，当前任务交互资产保留真实关节和专用碰撞体；同一任务的 seed 只做 reset，最后才在单台 5090 上增加 `num_envs`。
