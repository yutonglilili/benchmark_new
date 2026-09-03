# USD 场景优化完整操作手册

本文档针对当前项目中的单个场景：

```text
assets/lyt_scenes/scene_1_bread_plate.usda
```

目标是把原始场景处理成可供任务运行的任务级 USD 文件夹，同时保持渲染效果、世界坐标系和任务交互语义，减少不必要的 PhysX 刚体和关节计算。

本流程只修改场景配置、场景处理脚本和生成的 USD，不修改 CaP-X、ASPIRE 或其他评测核心逻辑。目前也不处理 seed reset 和并行环境。

---

## 1. 最终的资产分类

场景中的房间层级继续保留，例如：

```text
/root/kitchen
/root/living_room
/root/second_bedroom
```

不需要把资产从房间目录移动到 `visual_only`、`static_collision`、`interactive` 目录。资产的物理角色由外部清单定义。

### A 类：视觉固定资产

典型对象：灯、落地灯、壁画、装饰和确认不会进入机器人运动空间的摆件。

- 保留 Render Mesh、材质、纹理和位姿；
- 关闭碰撞；
- 关闭刚体和关节；
- 不创建碰撞代理；
- 不参与 PhysX 求解。

### B 类：静态碰撞资产

典型对象：墙、地面、台面、大型家具外壳和固定家电外壳。

- 保留视觉 Mesh；
- 优先复用资产自带的局部 Collision Mesh；
- 关闭刚体、关节和非任务 articulation root；
- 作为固定障碍物参与碰撞；
- 不生成覆盖整件家具的总 AABB。这样不会填充柜体、冰箱和抽屉的内部空腔。

### C 类：任务交互资产

典型对象：当前任务需要打开或关闭的柜门、抽屉、微波炉门、冰箱门，以及需要抓取或放置的苹果、面包、盘子等物体。

- 保留真实 articulation、joint、limit、axis 和 drive；
- 保留适合运动的碰撞体；
- 当前任务目标保持激活；
- 当前任务不使用的门、抽屉或电器部件冻结；
- 交互家具不能使用包住整棵树的整体 AABB。

---

## 2. 需要准备的内容

从一个新的原始场景 USD 到最终任务文件夹，完整产物链是：

```text
原始场景.usda
   + 场景资产清单.json
   + 任务清单.json
   + scripts/build_task_scene.py
   ↓
assets/optimized_tasks/<场景名>/<任务名>/
├── scene.usda
├── physics_report.json
├── audit_source.json
├── audit_optimized.json
├── scene_config.json
└── task_config.json
```

其中 `scene.usda` 是任务运行器需要加载的入口；原始 USD 始终保持不变。

### 2.1 Isaac Sim Python 环境

当前脚本会自动启动 headless `SimulationApp`，因此使用项目环境中的 Python 即可：

```bash
conda activate lyt_isaac50
which python
python --version
```

`which python` 应该指向：

```text
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python
```

如果 `pxr` 或 `isaacsim` 不可用，脚本会报错。此时不要使用系统 Python，应切换到 `lyt_isaac50` 环境或 Isaac Sim 自带的 Python。

### 2.2 项目目录

```bash
cd /home/lyt/benchmark_new/My_Project
```

### 2.3 原始 USD

确认输入存在：

```bash
test -f assets/lyt_scenes/scene_1_bread_plate.usda
```

原始 USD 只读。所有输出都放到新的文件或目录中，不能把输出路径写成原始文件路径。

### 2.4 场景资产清单和任务清单

当前已经准备好：

```text
configs/scenes/scene_1_bread_plate_assets.json
configs/tasks/scene_1_bread_plate_default.json
```

场景清单描述默认角色；任务清单只描述当前任务激活哪些交互对象、冻结哪些 articulation。今后扩展任务时，复制任务清单并修改目标路径即可，不需要手工修改每个 USD prim 的 Physics 参数。

---

## 3. 第一步：审计原始 composed stage

不要只查看 `.usda` 文本。场景中有 payload、reference 和外部 USD，必须通过 Isaac Sim 打开 composed stage。

运行：

```bash
python scripts/audit_usd_scene.py \
  --input assets/lyt_scenes/scene_1_bread_plate.usda \
  --output outputs/scene_1_bread_plate.audit.json
```

终端会打印 Isaac Sim 启动日志和 JSON 摘要，完整报告写入：

```text
outputs/scene_1_bread_plate.audit.json
```

报告包含：

- `default_prim`：默认根 prim；
- `prim_count`：composed stage 中的 prim 数；
- `meshes`：Mesh 数量；
- `collision_api_prims`：带 CollisionAPI 的 prim 数；
- `collision_enabled_prims`：实际启用碰撞的 prim 数；
- `rigid_body_api_prims`：带 RigidBodyAPI 的 prim 数；
- `rigid_body_enabled_prims`：实际启用刚体的 prim 数；
- `joints`：关节数量；
- `articulation_roots`：articulation 根数量；
- `prims`：每个 prim 的路径、类型、物理属性和来源 layer。

当前原始场景的审计基线约为：

```text
prim_count: 1746
meshes: 517
collision_api_prims: 292
rigid_body_api_prims: 103
joints: 71
articulation_roots: 10
```

这些数字是优化前基线，用于后续比较，不代表优化一定正确。

---

## 4. 第二步：检查和编辑场景清单

打开：

```text
configs/scenes/scene_1_bread_plate_assets.json
```

其中：

- `visual_fixed` 定义 A 类匹配规则；
- `static_collision` 定义 B 类资产根路径；
- `exclude` 定义不能被 B 类代理覆盖的交互子树；
- `interactive_defaults` 定义默认 C 类对象。

当前关键路径包括：

```text
/root/kitchen/model_cupboard
/root/kitchen/model_fridge_1
/root/kitchen/model_bread_001_69323
/root/kitchen/model_plate
```

橱柜和冰箱的门、抽屉必须写入 `exclude`。如果后续发现新的交互子部件，应先通过审计报告确认真实 prim path，再加入清单。

任务配置位于：

```text
configs/tasks/scene_1_bread_plate_default.json
```

其中：

- `activate`：当前任务的 C 类激活对象；
- `freeze_articulations`：当前任务不操作、需要冻结的 articulation 根。

例如，面包和盘子作为动态交互对象：

```json
"activate": [
  "/root/kitchen/model_bread_001_69323",
  "/root/kitchen/model_plate"
]
```

---

## 5. 第三步：构建任务级优化场景

运行：

```bash
python scripts/build_task_scene.py \
  --scene-config configs/scenes/scene_1_bread_plate_assets.json \
  --task-config configs/tasks/scene_1_bread_plate_default.json \
  --output assets/optimized_tasks/scene_1_bread_plate/scene.usda
```

脚本处理顺序为：

1. 打开原始 composed stage；
2. 创建新的 anonymous override layer；
3. 通过 subLayer 引用原始 USD；
4. 明确在最外层 override 写入 `upAxis = "Z"` 和 `metersPerUnit = 1`；
5. 对 A 类关闭碰撞、刚体和关节；
6. 对 B 类按源资产原有局部 Collision Mesh 保留碰撞，关闭刚体、关节和非任务 articulation root；
7. 对 B 类排除 `exclude` 中的门、抽屉和其他任务交互子树；
8. 保留 `activate` 中的 C 类对象及其动态刚体/关节；
9. 冻结 `freeze_articulations` 中的非目标 articulation；
10. 冻结其他不在任务白名单内的刚体和关节；
11. 导出新的任务级 USD 和报告。

脚本不会覆盖：

```text
assets/lyt_scenes/scene_1_bread_plate.usda
```

如果 `activate` 中的路径不存在，脚本会直接失败并打印缺失路径，避免生成静默错误的场景。

---

## 6. 输出目录结构

构建完成后，推荐的任务目录结构如下：

```text
assets/optimized_tasks/scene_1_bread_plate/
├── scene.usda
└── physics_report.json
```

### `scene.usda`

任务运行入口。它是一个轻量 override layer：

- 引用原始 `scene_1_bread_plate.usda`；
- 在覆盖层中写入 `upAxis = "Z"`、`metersPerUnit = 1` 以及碰撞、刚体、关节禁用属性；
- 保留源资产已有的局部静态 Collision Mesh，不保存整件家具总 AABB；
- 不复制整个 composed stage；
- 原始场景更新后可以重新生成。

### `physics_report.json`

本次构建的机器可读报告，包括：

- source 和 output 路径；
- task id；
- 交互目标列表；
- A/B/C 匹配结果；
- 禁用的刚体、碰撞和关节数量；
- 静态代理数量；
- 冻结的 articulation 根。

此外，独立审计报告建议放在：

```text
outputs/scene_1_bread_plate.audit.json
outputs/scene_1_bread_plate.optimized.audit.json
```

前者是原始场景审计，后者是优化场景审计。

---

## 7. 第四步：审计优化后的 USD

构建结束后，必须重新审计输出文件：

```bash
python scripts/audit_usd_scene.py \
  --input assets/optimized_tasks/scene_1_bread_plate/scene.usda \
  --output assets/optimized_tasks/scene_1_bread_plate/audit_optimized.json
```

重点检查：

```text
collision_enabled_prims
rigid_body_enabled_prims
joints
articulation_roots
```

并在 `prims` 中检查：

- Stage 的 `upAxis` 是否为 `Z`、`metersPerUnit` 是否为 `1`；
- A 类 prim 的 `collision_enabled` 是否为 `false`；
- B 类的局部 Collision Mesh 是否保留且对应刚体已冻结；
- 不应出现覆盖整件家具的 `/root/__optimized_collision_proxies` 总盒体；
- 面包、盘子等 C 类对象及其子树是否仍然存在；
- 非目标门、抽屉的刚体和关节是否为 disabled；
- 目标门、抽屉没有被 B 类代理覆盖。

当前示例构建已经能够重新打开输出场景，说明 subLayer、reference 和 override layer 结构有效。

---

## 8. 第五步：在 Isaac Sim 中做物理验收

脚本审计只能证明属性写入正确，不能证明机器人运动一定正确。将 `assets/optimized_tasks/scene_1_bread_plate/scene.usda` 作为场景入口，在 Isaac Sim 中做以下检查：

1. 场景和全部 payload/reference 正常加载；
2. 灯、壁画和装饰仍然可见；
3. 机器人不会穿墙、穿地面、穿台面或穿固定家具；
4. A 类物体不会产生碰撞接触；
5. B 类代理能阻挡机器人；
6. 当前任务的门、抽屉和小物体能按预期运动；
7. 非目标门、抽屉不会自行打开或漂移；
8. 初始状态没有明显穿透或重叠；
9. 门全开、抽屉拉出时不会被静态代理卡死；
10. CuRobo/规划器读取到的障碍物与 PhysX 代理一致。

当前面包/盘子场景已通过 Play 验收：盘子和面包可正常交互，其他家具固定且碰撞正常。橱柜和冰箱若用于新的开门/拉抽屉任务，必须重新建立任务配置，把对应门或抽屉加入 `activate`；不能复用已移除非目标 articulation root 的固定场景。

---

## 9. 后续任务的使用方式

对于同一基础场景的新任务，不修改原始 USD，只需：

1. 复制一个任务配置 JSON；
2. 根据审计得到的 prim path 修改 `activate` 和 `freeze_articulations`；
3. 运行 `build_task_scene.py` 生成新的任务目录；
4. 在任务启动配置中把场景入口改成新生成的 `scene.usda`。

例如：

```bash
python scripts/build_task_scene.py \
  --scene-config configs/scenes/scene_1_bread_plate_assets.json \
  --task-config configs/tasks/task_open_cupboard.json \
  --output assets/optimized_tasks/scene_1_bread_plate/task_open_cupboard/scene.usda \
  --report assets/optimized_tasks/scene_1_bread_plate/task_open_cupboard/physics_report.json
```

任务运行代码只需要加载任务级 `scene.usda`，不需要在每个 episode 中重新遍历资产或修改 Physics 参数。seed reset 和多环境并行应在场景通过物理验收之后再接入。

---

## 10. 全新场景的从零流程（以 `scene_1_open_drawer.usda` 为例）

`build_task_scene.py` 不会根据文件名自动判断哪些物体是抽屉，也不会自动决定哪些家具固定。全新场景必须先审计，再建立场景资产清单和任务清单。

### 10.1 审计原始 USD

```bash
mkdir -p outputs configs/scenes configs/tasks \
  assets/optimized_tasks/scene_1_open_drawer

python scripts/audit_usd_scene.py \
  --input assets/lyt_scenes/scene_1_open_drawer.usda \
  --output assets/optimized_tasks/scene_1_open_drawer/audit_source.json
```

从 `outputs/scene_1_open_drawer.audit.json` 中查找真实的 `prims[].path`，重点确认家具、抽屉、关节、刚体和碰撞 Mesh 的路径：

```bash
rg -n 'drawer|cabinet|joint|articulation|Collision|RigidBody' \
  outputs/scene_1_open_drawer.audit.json
```

同时确认原始场景的 `default_prim`、`upAxis`（应为 `Z`）和 `metersPerUnit`（通常为 `1`）。

### 10.2 建立场景资产清单

```bash
cp configs/scenes/scene_1_bread_plate_assets.json \
   configs/scenes/scene_1_open_drawer_assets.json
```

编辑新 JSON：修改 `scene_id`、`source_usd`；用审计报告中的实际路径填写 `visual_fixed` 和 `static_collision`；在每个静态家具的 `exclude` 中排除门、抽屉等可动子树；在 `interactive_defaults` 中列出可能交互的对象。

示例结构（路径必须替换为新场景的真实路径）：

```json
{
  "scene_id": "scene_1_open_drawer",
  "source_usd": "assets/lyt_scenes/scene_1_open_drawer.usda",
  "visual_fixed": [{"path": "/root/.*/(?:light|picture|decoration)"}],
  "static_collision": [{
    "path": "/root/kitchen/model_new_cabinet",
    "exclude": ["/root/kitchen/model_new_cabinet/drawer_01"]
  }],
  "interactive_defaults": ["/root/kitchen/model_new_cabinet/drawer_01"]
}
```

### 10.3 建立任务清单并指定交互对象

```bash
cp configs/tasks/scene_1_bread_plate_default.json \
   configs/tasks/scene_1_open_drawer_default.json
```

编辑新任务 JSON：`activate` 是本任务真正允许运动或抓取的 Prim；`freeze_articulations` 是本任务不操作、必须固定的 articulation 根。例如：

```json
{
  "task_id": "scene_1_open_drawer_default",
  "activate": ["/root/kitchen/model_new_cabinet/drawer_01"],
  "freeze_articulations": [
    "/root/kitchen/model_new_cabinet",
    "/root/kitchen/model_new_fridge"
  ]
}
```

目标路径必须来自审计报告。若目标是某家具的子树，冻结列表和场景清单的 `exclude` 必须把该子树保护出来。

### 10.4 构建最终任务文件夹

```bash
python scripts/build_task_scene.py \
  --scene-config configs/scenes/scene_1_open_drawer_assets.json \
  --task-config configs/tasks/scene_1_open_drawer_default.json \
  --output assets/optimized_tasks/scene_1_open_drawer/scene.usda
```

结果为：

```text
assets/optimized_tasks/scene_1_open_drawer/
├── scene.usda
├── physics_report.json
├── audit_source.json
├── audit_optimized.json
├── scene_config.json
└── task_config.json
```

输出是引用原始 USD 的 override layer，最外层明确写入 `upAxis = "Z"` 和 `metersPerUnit = 1`，不会修改原始 USD，也不会生成整件家具总 AABB。

### 10.5 审计、打开和验收

```bash
python scripts/audit_usd_scene.py \
  --input assets/optimized_tasks/scene_1_open_drawer/scene.usda \
  --output assets/optimized_tasks/scene_1_open_drawer/audit_optimized.json

isaacsim /home/lyt/benchmark_new/My_Project/assets/optimized_tasks/scene_1_open_drawer/scene.usda
```

先不 Play，确认网格地面与房屋地面平行、Z 轴竖直向上；再 Play，确认目标抽屉沿关节轴运动，其他家具固定，机器人没有被错误碰撞体挡住。通过审计和 Play 验收后，才把该目录交给任务运行器。

## 11. 当前已知边界

当前脚本已经完成当前标准场景的可运行闭环，但仍有三项工作属于正式 benchmark 前的必要增强：

- 对没有作者提供 Collision Mesh 的资产，按局部 Mesh 或 rigid body 做紧致代理/convex decomposition；
- 对门旋转扫掠、抽屉滑动 clearance 和初始重叠的自动检查；
- 基于原始/优化审计报告的性能基准（加载时间、单步 PhysX 时间和 GPU 显存）。

当前标准场景禁止使用整件家具总 AABB。任何新增代理都必须保留真实局部占据空间和空腔，经过审计与 Play 验收后才能纳入 benchmark。
