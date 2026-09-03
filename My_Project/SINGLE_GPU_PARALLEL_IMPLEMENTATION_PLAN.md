# 单台 RTX 5090 仿真场景优化与并行实施计划

## 1. 目标与适用范围

本计划只考虑一台 RTX 5090 主机，并且一次只运行一个待测架构：CaP-X、ASPIRE 或 Ours。目标是在不改变任务定义、观测协议和 Skill Evolution 因果顺序的前提下：

1. 降低单个 Isaac Sim 环境的碰撞、传感器、渲染、CuRobo 和场景加载开销；
2. 让同一个 Isaac Sim 进程内部同时运行多个相互独立的环境；
3. 让同一大型场景跨多个 task/seed 复用，而不是每个 trial 重新加载 USD；
4. 为 Molmo、GraspNet 等外部模型服务保留可追踪、可限流的异步接口；
5. 保证优化前后任务成功率、穿模率和随机性协议不被破坏。

最终目标不是追求最大的 `num_envs`，而是选择端到端 `successful episodes/hour` 最高、成功率稳定且显存有余量的安全点。

## 2. 总体执行顺序

```text
P0 原始场景基线
      ↓
P1 离线生成优化场景
      ↓
P2 统一 scene.usda 运行入口
      ↓
P3 实现确定性 reset(seed)
      ↓
P4 单环境连续多 seed 验证
      ↓
P5 单进程 num_envs 多环境压测
      ↓
P6 接入 Molmo/GraspNet 服务
      ↓
P7 接入 CaP-X / ASPIRE / Ours
      ↓
P8 正式 benchmark
```

不要在场景优化、seed 随机化、`num_envs`、模型服务和策略适配都未验证时直接运行完整 1624 trials。

## 3. P0：建立原始场景基线

先选择一个代表性场景，优先选择最复杂的 Frozen 场景和一个简单 Atomic 任务，例如：

- 复杂基线：`F2-A/T9` 或同等长程任务；
- 简单基线：一个单门/单抽屉 Atomic 任务。

只使用 `num_envs=1`，关闭正式视频，记录以下分项耗时：

- Isaac Sim 启动时间；
- USD stage load 时间；
- PhysX cooking 时间；
- physics step P50/P95；
- ContactSensor 更新时间；
- 相机渲染时间；
- CuRobo world 构建和 `update_world()` 时间；
- policy 推理时间；
- Molmo/GraspNet 网络、排队和推理时间；
- 单 trial 总时间和 GPU 显存峰值。

同时统计场景规模：

- visual mesh 数和三角形数；
- collision mesh 三角形数；
- collision shape 数；
- rigid body 数；
- articulation/joint 数；
- ContactSensor 数；
- 带 CollisionAPI 的 prim 数。

这些数据是后续每一步优化的比较基线。

## 4. P1：离线生成六个优化场景

你的 benchmark 有六个固定场景变体：

```text
F1-A、F1-B、F2-A、F2-B、F3-A、F3-B
```

每个场景只离线优化一次，不要为每个 task 或 seed 重新处理大型家具。

推荐输出分层 USD：

```text
assets/optimized/F2-A/
├── visual.usda
├── static_collision.usda
├── articulated.usda
├── scene.usda
├── physics_report.json
└── asset_hashes.json
```

### 4.1 visual 层

- 保留高模几何、材质和灯光表现；
- 只承担渲染，不承担复杂物理；
- 移除不必要视觉 mesh 的 CollisionAPI；
- 保证相机观测效果与原始场景一致或在允许误差内一致。

### 4.2 static_collision 层

用于墙、地面、台面、柜体外壳和大型固定家具：

1. 优先使用资产自带 collision proxy；
2. 其次使用 Box/Cuboid 等 primitive；
3. 再使用多 Box 组合或 convex decomposition；
4. 只有必要时才保留简化 mesh。

这些物体应是静态或固定对象，不应作为每步求解的动态刚体。

### 4.3 articulated 层

用于真实可能交互的门、抽屉、冰箱门、洗碗机门、微波炉门等。

- 使用专用 collider 或多个 Box/convex 组合；
- 不允许对开放柜体、抽屉、门直接使用整体 AABB；
- 为抽屉拉出空间和门的扫掠空间留出 clearance；
- 非当前任务的 articulation 默认冻结或禁用驱动；
- 当前任务对象通过白名单临时激活。

### 4.4 脚本要求

通用 USD 优化脚本应由目录分类和全局规则驱动，不要求逐任务手工改参数。必须支持：

- `--dry-run`；
- 幂等重复执行；
- 未匹配资产报告；
- 优化前后统计报告；
- 输入资产 hash 和规则版本；
- 原始 USD 回退路径；
- 单独输出视觉、静态碰撞和 articulation layer。

## 5. P2：建立统一场景运行入口

所有任务统一加载：

```text
scene.usda
```

运行时接口建议固定为：

```python
load_scene(scene_id)
reset_scene(scene_id, task_id, seed)
activate_task_objects(task_id)
set_initial_articulation_state(task_id, seed)
set_spawn_objects(task_id, seed)
set_navigation_start(task_id, seed)
```

其中：

- `load_scene()` 只在 worker 启动或真正切换场景时执行；
- `reset_scene()` 每个 trial 调用，但不能重新加载完整 USD；
- 静态 CuRobo world 只构建一次；
- 任务变化只更新目标对象和任务状态；
- seed 变化只更新规定的随机量。

## 6. P3：实现确定性 seed 随机化

同一个 `scene_id + task_id + seed` 必须得到相同的初始状态。

### 6.1 seed 可以改变的内容

- 小物体位置；
- 小物体朝向；
- 门初始开度；
- 抽屉初始开度；
- 光照；
- Navigation 起始位置；
- Navigation 起始朝向。

### 6.2 seed 不得改变的内容

- 房型结构；
- 大型家具布局；
- 大型家具资产型号；
- 桌面高度；
- 场景拓扑；
- 相机外参；
- 静态碰撞代理；
- 任务目标类型。

建议使用明确的随机接口：

```python
rng = np.random.default_rng(seed)
object_state = sample_object_state(rng, task_config)
articulation_state = sample_articulation_state(rng, task_config)
lighting_state = sample_lighting(rng, task_config)
navigation_state = sample_navigation(rng, task_config)
```

每次 trial 将最终采样值写入结果：

```json
{
  "scene_id": "F2-A",
  "task_id": "T8",
  "seed": 17,
  "object_pose": {},
  "door_open_fraction": 0.35,
  "drawer_open_fraction": 0.60,
  "navigation_start": {},
  "lighting": {}
}
```

## 7. P4：单环境连续 seed 验证

在启用并行前，用同一个 Isaac Sim worker 顺序运行多个 seed：

```text
F2-A/T8/seed0
F2-A/T8/seed1
F2-A/T8/seed2
...
```

每次只 reset，不重新加载 USD。

至少连续运行 20–50 个 seed，并使用顺序 seed 和打乱后的 seed 各运行一遍。验证：

- 小物体状态不残留；
- 门和抽屉状态不残留；
- 机器人关节状态正确恢复；
- dynamic/static 状态正确恢复；
- ContactSensor history 不污染下一个 seed；
- CuRobo 动态障碍不残留；
- 光照和相机正确恢复；
- success/failure/timeout/retry 状态清零；
- 相同 seed 可以复现相同初始状态。

这一阶段不通过，就不能进入 `num_envs>1`。

## 8. P5：单机多环境并行

### 8.1 首选模式：一个 Isaac Sim 进程，多环境

先在同一个 `scene_id + task_id` 中批量运行不同 seed：

```text
env_0 → seed 0
env_1 → seed 1
env_2 → seed 2
env_3 → seed 3
```

压测顺序：

```text
num_envs=1 → 2 → 4 → 8 → 16
```

每个环境必须拥有独立的：

- agent state；
- 对话历史；
- 当前 skill 状态；
- 机器人状态；
- 任务对象状态；
- Molmo/GraspNet request id；
- timeout/retry 状态。

环境完成后应支持 partial reset，用下一个 trial 填充该槽位，而不是等待所有环境一起结束。

### 8.2 备选模式：同卡多个 Isaac worker

如果策略完全无法 batch，可以测试：

```text
worker_0：num_envs=1
worker_1：num_envs=1
```

将其与：

```text
一个 worker：num_envs=2
```

进行端到端比较。默认优先单进程多环境，因为多个 Isaac Sim 进程会重复占用固定显存、渲染上下文和 PhysX buffer。只有 GPU 利用率低、显存保留至少约 20%、P95 step 不恶化时才保留多进程模式。

### 8.3 并发安全值

定义：

```text
N_safe = min(VRAM, PhysX, camera, policy batch, service queue, stability)
```

选择吞吐拐点，不选择 OOM 边界。最终保存：

```text
(method, scene_id, task_id) → N_safe
```

不要只用空场景或简单任务测出的高并发值覆盖复杂厨房和 T9。

## 9. P6：接入 Molmo/GraspNet 服务

推荐 5090 只运行 Isaac Sim，Molmo/GraspNet 放在外部服务机。

服务必须提供：

- `request_id`；
- `episode_id`；
- `env_id`；
- `step_id`；
- `seed`；
- timeout；
- 最大队列长度；
- 并发限制；
- batch inference；
- 健康检查；
- 推理和排队时间统计。

严格区分：

```text
Isaac num_envs
服务并发请求数
模型 batch size
```

使用异步请求时，允许其他 env 继续推进，但同一个 env 的时间顺序必须保持。正式实验固定模型版本、输入分辨率、量化方式、batch size、timeout、retry 和服务配置 hash。

## 10. P7：接入待测架构

接入顺序建议为：

1. oracle/空策略；
2. 固定动作控制器；
3. Ours 简化版本；
4. Ours 完整版本；
5. ASPIRE adapter；
6. CaP-X adapter；
7. 完整 Molmo/GraspNet 服务；
8. 正式 benchmark manifest。

每次只引入一个变量，避免把策略 bug 和场景/并行 bug 混在一起。

## 11. Evolution、Validation、Frozen 的并行边界

### Validation/Frozen

加载只读 Skill Library snapshot，可以直接运行多个环境并行。结果按唯一键写出：

```text
method / stage / scene_id / task_id / seed
```

### Evolution

如果 ASPIRE 或 Ours 的 trial 会更新 Skill Library，多个 env 不得同时写同一目录或数据库。推荐：

```text
library_version=k
       ↓
多个 env 只读采样
       ↓
单一 updater 按固定顺序合并
       ↓
library_version=k+1
```

每条结果记录：

- `library_version`；
- snapshot hash；
- parent version；
- rollout seed；
- 更新顺序；
- method commit。

如果原算法定义了逐 trial 在线更新，必须保持更新顺序；不能为了提高吞吐而改变算法因果关系。

## 12. Manifest 与本地槽位队列

统一 manifest 至少包含：

```yaml
- trial_id: ours__frozen__F3-B__T9__s017
  method: ours
  stage: frozen
  scene_id: F3-B
  task_id: T9
  seed: 17
  reset_signature: T9-v3
  policy_batchable: true
  num_envs_hint: 4
  timeout_s: 1000
  video: false
```

调度器按 `scene_id + task_id + reset_signature` 聚合，填充本机环境槽位。场景相同的任务优先连续执行，减少 USD 和 CuRobo world 重建。

结果 JSONL 必须支持：

- 原子写入；
- 断点续跑；
- trial_id 去重；
- env_id 追踪；
- 超时和异常状态；
- 配置/资产/model hash。

## 13. 验收门槛

进入正式实验前必须满足：

- 优化场景视觉效果正常；
- 目标门/抽屉可以正常操作；
- 非目标 articulation 不会自由运动；
- 机器人不穿模；
- 单环境 reset 20–50 次无状态泄漏；
- 相同 seed 可复现；
- `num_envs=2/4` 与单环境成功率一致；
- 不同 env 的模型请求和返回结果不串号；
- GPU 显存至少保留约 20%；
- P95 physics step 没有明显恶化；
- 服务排队不是主要瓶颈；
- 失败 trial 可以按 `scene_id/task_id/seed` 完整复现；
- 所有优化可以回退到原始 USD 和 debug profile。

## 14. 最终建议

当前最应该做的不是直接调高 `num_envs`，而是先完成一个最小闭环：

```text
一个规范场景
→ 一套目录驱动的 USD 优化规则
→ 一个统一 scene.usda 入口
→ 一个确定性 reset(scene, task, seed)
→ 单环境连续 seed 验证
→ 单进程 num_envs=2/4/8 压测
```

这个闭环稳定后，再复制到其余五个场景和全部任务。这样并行带来的吞吐提升才是可信的，也不会把场景错误、seed 污染和策略问题混在一起。
