# USD 场景批处理

使用 `scripts/optimize_usd_scene.py` 统一处理场景，不需要为每个任务手工改资产参数。规则同时匹配 composed USD 的 prim path 和生成该 prim 的 payload/reference 文件路径，因此同一份规则可以用于多个任务场景；原始文件不会被覆盖。

```bash
/isaac-sim/python.sh scripts/optimize_usd_scene.py \
  --input assets/lyt_scenes/scene_1_open_microwave.usda \
  --output assets/lyt_scenes/optimized/scene_1_open_microwave.usda \
  --rules configs/usd_optimization_rules.json \
  --task-file robolab/tasks/open_microwave.py
```

先做审计：

```bash
/isaac-sim/python.sh scripts/optimize_usd_scene.py \
  --input assets/lyt_scenes/scene_1_base.usda \
  --rules configs/usd_optimization_rules.json --dry-run
```

规则文件有四种动作，且第一条匹配规则优先：

- `dynamic`：始终保留刚体、关节和碰撞，用于苹果、盘子等动态小物体。
- `articulated`：默认关闭刚体和关节并生成静态代理；只有 `--dynamic-target` 指定的子树保持动态。用于冰箱、抽屉柜和电器。
- `static_proxy`：禁用原资产子树的碰撞、刚体和关节，在默认 prim 下生成一个 12 三角形 AABB Mesh。视觉网格仍保留；代理同时可被 PhysX 和当前 CuRobo Mesh 提取器读取。
- `visual_only`：保留渲染，禁用该子树的碰撞、刚体和关节。

推荐把资产按物理类别放入以下目录，场景继续使用 payload/reference 引用它们：

```text
assets/scene_assets/
├── dynamic/       # 始终动态的小物体
├── articulated/   # 门、抽屉和其他按任务启用的关节资产
├── static_proxy/  # 大型固定家具、电器和结构
└── visual_only/   # 无需碰撞的装饰资产
```

默认 JSON 规则已经识别这四个目录。推荐传 `--task-file`：脚本使用 AST 静态读取任务中已有的字面量 `OBJECT_PRIM_PATHS`，不会导入 Isaac 或执行任务代码。也可以重复传入 `--dynamic-target` 做额外覆盖。没有指定目标时，`articulated/` 下的资产全部冻结。规则也可以匹配 composed prim path，例如 `/root/kitchen/model_cupboard`，用于兼容尚未搬目录的旧资产。

默认输出是轻量 override USD：它通过相对 sublayer 引用输入场景，只保存物理属性覆盖和代理 Mesh，因此原场景更新后仍可复用。只有需要把所有 payload/reference 打包为单个独立文件时才使用 `--flatten`；复杂房间展平后可能达到数百 MB。分类始终在展平前完成，因此来源目录信息不会丢失。

`static_proxy` 使用单个 AABB，适合橱柜主体、固定电器和墙体外壳；对需要让机械臂伸入的开放柜体，不要直接用整物体 AABB，应拆成若干窄规则或单独制作 proxy asset。脚本不对视觉网格做 decimate；视觉 LOD 应在资产发布阶段处理，避免改变观测分布。

生成后必须检查：非目标门/抽屉在一个 episode 内不自行移动，机器人不能穿过墙和台面，目标门/抽屉仍可操作，并记录 `CuRobo update_world` 时间和代理数量。由于脚本依赖 `pxr`，必须使用 Isaac Sim Python；普通系统 Python 会明确报错。
