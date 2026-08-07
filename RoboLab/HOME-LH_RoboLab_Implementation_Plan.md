# HOME-LH 在 RoboLab 中的落地实施方案

本文是对 [`HOME-LH_Benchmark_Design.md`](HOME-LH_Benchmark_Design.md) 的工程化落地分析。目标不是重新定义 Benchmark，而是回答一个更具体的问题：

> 在不偏离 HOME-LH“长程任务完整性”主线的前提下，如何把现有 RoboLab 的场景、任务、条件谓词、移动导航、录制和评测能力组织成一套可重复、可扩展、可分析的实现。

本文基于当前仓库代码和 `/home/sim/benchmark_lyt` 下可见的相邻项目进行分析。当前工作区已有用户修改的文件（例如 `assets/lyt_scenes/goat_2.usda`、`robolab/core/environments/base.py`）不应被本方案覆盖；本文只新增设计文档，不对这些已有改动做回退或重写。

后半部分进一步采用“任务作者手册”的写法：以后新增一个家庭长程任务时，不需要从头理解所有底层模块，而是按统一的任务格式填写语义目标、依赖、场景和变体，随后由 pipeline 负责实例展开、场景校验、数据采集和评测汇总。

---

## 1. 结论先行

RoboLab 不需要从头重写成另一套仿真框架。比较稳妥的路线是保留现有 IsaacLab 环境和端到端策略接口，在其上增加一个 HOME-LH 专用的“任务完整性层”：

```text
自然语言指令 + 场景/机器人
              │
              ▼
      HOME-LH TaskSpec / TaskGraph
              │
              ├── 依赖图（可并行、可返回、可汇合）
              ├── 必要子目标及其谓词
              ├── 持续保持约束
              ├── L/V/S、LH、F 标签
              └── 语义事件触发点
              │
              ▼
   HomeLHIntegrityMonitor（每步评估全局状态）
              │
              ├── 任务图进度与回退
              ├── F1/F2/F3 扰动/异常事件
              ├── 最终一致性（TSR）
              └── 结构化事件流
              │
              ├── RoboLab Env / action manager / 导航 / policy 输入输出
              ├── HDF5 + JSON episode log
              └── HOME-LH 指标与汇总
```

核心判断如下：

1. `robolab/core/navigation/` 和 `examples/run_abs_ik_pick_place.py` 已经覆盖 HOME-LH 所需的底盘地图、停靠、路径规划和 Lift2 执行基础，不应重复造轮子。
2. `conditionals.py`、`predicate_logic.py`、`WorldState` 已经可以表达大量物理成功条件，但现有 `SubtaskStateMachine` 只适合“按顺序推进的局部子任务”，不能直接承担 HOME-LH 的全局任务图和维护型目标。
3. `EventTracker` 已能捕获抓取、掉落、碰撞、物体移动等低层事件，但 F1/F2/F3 要求“在某个语义节点注入扰动，并把被破坏的目标与恢复过程记录下来”，需要独立的扰动与完整性监控模块。
4. 当前 `RobolabEnv` 的成功/冻结机制可以保留；成功判定应改成由 HOME-LH 监控器提供的“最终所有必要目标同时成立”，而不是只依赖单个即时 termination predicate。
5. 第一版必须先做 LH-1/LH-2 的稳定闭环和少量 LH-3，不应一开始同时引入开放式场景生成、复杂语言交互、柔性物体或全量视觉域随机化。

---

## 2. HOME-LH 设计在 RoboLab 中的对应关系

### 2.1 设计对象到代码对象的映射

| HOME-LH 概念 | RoboLab 当前承载位置 | 当前状态 | 落地结论 |
|---|---|---|---|
| 语言指令 L1/L2/L3 | `Task.instruction`、`resolve_instruction()`、`--instruction-type` | 已有字符串/字典变体 | 保留接口，新增显式 `language_level` 与约束元数据 |
| 视觉条件 V1/V2/V3 | `robolab/variations/camera.py`、`lighting.py`、`backgrounds.py`、变体 runner | 有光照/背景/相机变体，但标签不统一 | 统一成 HOME-LH split/variant metadata；不让变体改变任务图 |
| 空间条件 S1/S2/S3 | Lift2 mobile route、`robolab/core/navigation/`、`navigate_to_object()` | 移动导航已有较完整实现 | 直接复用；补充房间/工作站语义与导航轨迹指标 |
| LH-1/2/3 | `Task.subtasks`、`skill_plan`、`attributes` | 主要是线性 subtask，`skill_plan` 是脚本执行顺序 | 新增 `Task.home_lh`/`HomeLHTaskSpec`，不要把 LH 等级塞进 `num_subtasks` |
| 必要子目标 G1…Gn | `Subtask` + `conditionals` | 可表达局部条件 | 复用原子谓词，增加 goal ID、依赖、保持策略和实例化参数 |
| 前置依赖 | `SubtaskStateMachine` 的列表顺序 | 只支持线性阶段 | 新增 DAG/维护型图执行器；旧状态机保持兼容 |
| 已完成状态回退 | `ConditionalsStateMachine` 有一定 regression 检查 | 只能在当前局部条件链回退，且不是全局最终一致性 | 新增 `GoalStatus` 和全局回退检测 |
| F1/F2/F3 扰动 | `EventTracker` | 有低层异常事件，无语义注入器 | 新增 `DisturbanceInjector` + `SemanticEventScheduler` |
| 正常/扰动成对任务 | 现有任务变体/lighting runner | 没有 pair ID 和固定扰动节点 | 新增 `variant_id`、`pair_id`、seed/事件协议 |
| TSR/SCR/RRR | `eval/summarize.py`、`core/logging/results.py` | 有 success、score、事件统计 | 扩展 run summary 和汇总器，保留现有指标兼容 |
| 数据采集三类轨迹 | HDF5 recorder、subtask event log | 正常/低层事件记录已有 | 加入任务图快照、扰动、检测/修复时刻和最终 goal matrix |

### 2.2 当前代码可直接复用的部分

以下能力已经在仓库内形成较稳定的基础，不建议另起一套平行实现：

- 环境注册和创建：`robolab/core/environments/factory.py`、`config.py`、`runtime.py`。
- 多环境并行与终止冻结：`robolab/core/environments/env.py`。
- 条件谓词：`robolab/core/task/conditionals.py`、`predicate_logic.py`、`WorldState`。
- 事件记录骨架：`robolab/core/task/event_tracker.py`、`robolab/core/events/subtask_recorder.py`。
- 任务元数据生成：`robolab/tasks/_utils/load_task_info.py`、`generate_task_metadata.py`。
- Lift2 移动操控 action schema：`robolab/robots/action_schema.py`、`robolab/robots/lift2.py`、`robolab/registrations/routes/arx_lift2_mobile_dual_arm.py`。
- 导航地图、停靠点、路径和跟踪器：`robolab/core/navigation/map_builder.py`、`runtime_map.py`、`docking.py`、`planner.py`、`controller.py`。
- 脚本化移动操控执行：`examples/run_abs_ik_pick_place.py` 中的 `navigate_to_object`/`navigate_to_pose` 分支和导航 debug 输出。
- 策略评测循环：`robolab/eval/runner.py`、`eval/episode.py`、各 `policies/*/run.py`。
- HDF5/JSON 结果：`robolab/core/logging/recorder_manager.py`、`streaming_hdf5_handler.py`、`eval/summarize.py`。

---

## 3. 当前架构的关键缺口

### 3.1 `Task.subtasks` 是线性列表，不是 HOME-LH 任务图

当前 `SubtaskStateMachine` 的核心语义是：只创建当前列表项的 `ConditionalsStateMachine`，当前项完成后才进入下一项。这足以表达：

```text
pick cube → place cube → pick banana → place banana
```

但 HOME-LH 需要表达：

```text
清桌面 ─────┐
            ├─→ 取杯子 → 放到餐桌 → 关柜门
开柜门 ─────┘

完成 G4 后，G4 仍需保持；若 G4 被破坏，则回到 G4 修复后再继续。
```

列表顺序不能准确表达分支汇合、延迟依赖、维护型目标以及“已经完成但后来被破坏”的状态。更不能把“当前脚本走到第几个动作”和“环境事实是否满足目标”混为一谈。

### 3.2 现有回退逻辑不能直接等同于 F2

`ConditionalsStateMachine` 已有局部 regression 检查，这是一个很好的基础，但它的状态仍然围绕当前 `Subtask` 的条件索引组织；一旦某个早期目标完成、状态机切到后续 subtask，早期目标是否仍成立并不会成为独立的全局约束。F2 要求的是：

```text
G4: Completed → Violated
```

而不是简单把线性列表指针减一。实现上必须同时保存：

- 当前观测到的 predicate truth；
- 目标是否曾经在合法前置条件下完成；
- 目标是否需要持续保持；
- 目标最近一次从 true 变 false 的时间、原因和扰动 ID；
- 目标恢复后是否仍满足其依赖和最终约束。

### 3.3 现有 `EventTracker` 是低层事件，不是语义扰动协议

`EventTracker` 可以记录 `OBJECT_MOVED`、`TARGET_OBJECT_DROPPED`、`GRIPPER_HIT_TABLE`、`OBJECT_TIPPED_OVER` 等事件，但 HOME-LH 还需要：

- 在“某物体刚被放到目标区后”触发，而不是随机仿真步触发；
- 在“机器人已经离开房间后”修改旧工作站；
- 能指定破坏哪个 goal，而不是只知道某个物体移动了；
- 为同一语义任务生成正常版和扰动版；
- 对扰动使用稳定 seed 和可复现的事件记录。

因此扰动器应使用 `EventTracker` 的事件日志作为观察结果，但不能让 `EventTracker` 反过来承担扰动调度职责。

### 3.4 终止条件目前是即时函数，不能完整表达最终一致性

`Task.terminations` 通过 IsaacLab `TerminationTermCfg` 配置 success/time-out。它适合表达单次 success predicate，但 HOME-LH 的成功条件是多个目标在 episode 末同时成立，并且必须考虑排除条件、数量、恢复和持续保持。建议保留 termination manager 的入口，新增一个 HOME-LH success adapter：

```text
termination.success
    → HomeLHIntegrityMonitor.final_success(env_id)
```

只有 `final_success == True` 才允许把环境记为成功并冻结。训练/调试阶段可以继续单独输出各个 predicate 的 truth，不把中间成功当作 episode 成功。

### 3.5 场景目前以单个 USD 和对象名为主，缺少房间/工作站语义

现有 `Task.scene = import_scene(usd_path, contact_object_list)` 和 `object_prim_paths` 足以加载实验场景，但 HOME-LH 的 S2/S3 和“返回旧工作站”需要至少能够查询：

- 物体所属房间；
- 工作站 ID（例如 `kitchen.counter_main`、`living_room.dining_table`）；
- 操作目标区域/支撑面；
- 房间连接和导航门口；
- 机器人当前所在房间或最近工作站。

这不要求第一版重做场景生成器，但需要一层结构化的 `home_layout` metadata。可以先为已有 USD 配置 sidecar JSON/YAML，再逐步把 metadata 迁入场景资产。

---

## 4. 目标架构

### 4.1 分层

HOME-LH 的实现建议分为六层：

```text
1. Scene / Layout Layer
   房间、工作站、导航拓扑、物体和资产元数据

2. Task Authoring Layer
   指令、GoalSpec、依赖图、L/V/S/LH/F 标签、split

3. Integrity Runtime Layer
   每步评估 goal、推进图、检测回退、判断最终一致性

4. Disturbance Layer
   在语义事件节点执行 F1/F2/F3 的可复现扰动

5. Control / Collection Layer
   现有 policy/action manager、scripted skill、导航、teleop、HDF5

6. Evaluation / Analysis Layer
   TSR、SCR、RRR、诊断指标、pair 对照、dashboard
```

其中第 3 层是 HOME-LH 的核心新增层；第 5 层尽量复用现有代码。

### 4.2 运行时数据流

每个环境每个仿真 step 的推荐顺序：

```text
1. policy/client 根据当前 obs + instruction 输出动作
2. env.step(action) 推进一步物理
3. 读取当前 WorldState / robot / room 状态
4. EventTracker 检测低层异常
5. SemanticEventScheduler 判断是否到达扰动触发节点
6. DisturbanceInjector（若命中）修改场景并记录 disturbance event
7. HomeLHIntegrityMonitor 重新评估所有 goals
8. 记录 goal transition、回退、恢复、修复延迟和当前图状态
9. 由 final_success / timeout 决定是否终止
10. 写入 HDF5、JSON event log 和 episode summary
```

扰动注入最好发生在物理 step 之后、完整性重评估之前，这样被破坏状态在同一个逻辑时间点被记录。若具体 IsaacLab 事件系统更适合在 pre-step 执行，则必须显式记录 `trigger_step` 和 `effect_step`，不能让时间语义含糊。

### 4.3 “图状态”与“动作计划”分离

HOME-LH 的 task graph 是评测真值和状态监控结构，不等于给策略的高层计划，也不应该把 goal ID、依赖和扰动信息暴露给端到端模型。策略仍然只接收设计规定的：

- 自然语言指令；
- 多视角 RGB/RGB-D；
- 本体状态；
- 有限历史（如果实验设置允许）。

Goal graph 只用于：

- 环境真值判定；
- 事件和数据标注；
- 最终成功判定；
- 离线分析。

这样可以保持“只评估端到端模型”的主线，不偷偷增加人工给定子任务赛道。

---

## 5. 需要新增的模块与文件

下面的路径是建议的第一版目录。实现时可以先以较少文件完成闭环，再按职责拆分；接口名称应尽量保持稳定。

### 5.1 任务规格和任务图

```text
robolab/core/home_lh/
  __init__.py
  spec.py              # HomeLHTaskSpec, GoalSpec, DependencySpec, SplitSpec
  graph.py             # DAG 校验、可用 goal、拓扑/分支状态
  goal_state.py        # GoalStatus、truth/history/violation/recovery
  integrity.py         # HomeLHIntegrityMonitor
  validation.py        # 任务准入标准和配置静态检查
```

建议数据模型：

```python
@dataclass(frozen=True)
class GoalSpec:
    goal_id: str
    name: str
    predicate: Callable
    params: dict[str, Any]
    prerequisites: tuple[str, ...] = ()
    room: str | None = None
    workstation: str | None = None
    required: bool = True
    persistent: bool = True
    completion_mode: str = "truth_and_legal_preconditions"
    recoverable: bool = True
    tags: tuple[str, ...] = ()

@dataclass(frozen=True)
class HomeLHTaskSpec:
    task_id: str
    lh_level: Literal["LH-1", "LH-2", "LH-3"]
    language_level: Literal["L1", "L2", "L3"]
    visual_level: Literal["V1", "V2", "V3"]
    spatial_level: Literal["S1", "S2", "S3"]
    goals: tuple[GoalSpec, ...]
    final_formula: str | None = None
    allowed_failures: tuple[str, ...] = ()
    room_graph: dict[str, Any] = field(default_factory=dict)
    workstation_graph: dict[str, Any] = field(default_factory=dict)
```

`predicate` 可以复用现有 decorated conditional；`params` 必须是可序列化字典，并且要能在 task validation 阶段检查对象名。不要把不可序列化的闭包作为唯一真值来源，否则任务 metadata、回放和离线分析都会失去可复现性。建议同时保存：

```text
predicate_name: "object_on_top"
predicate_params: {...}
```

必要时运行时再通过 `function_loader` 解析 callable。

### 5.2 扰动和语义事件

```text
robolab/core/home_lh/
  disturbance.py       # DisturbanceSpec, DisturbanceInjector, effect handlers
  event_scheduler.py   # SemanticEventScheduler / trigger predicates
  perturbations.py     # move/tip/drop/open-door/block-path 等实现
```

建议把扰动声明为数据，而不是把脚本写死在 runner：

```python
@dataclass(frozen=True)
class DisturbanceSpec:
    disturbance_id: str
    failure_type: Literal["F1", "F2", "F3"]
    trigger: str                 # 例如 "after_goal:G4", "after_leave_room:kitchen"
    target_goal_id: str | None
    target_object: str | None
    effect: str                  # move, release, offset_place, reopen, block_route...
    params: dict[str, Any]
    seed: int
    one_shot: bool = True
```

事件触发必须是语义节点，例如 `after_goal:G4`、`after_room_exit:kitchen`、`before_goal:G6`，而不是 `step=1234`。为了调试，可以同时支持固定 step 作为低级 fallback，但 HOME-LH 正式 split 不应依赖它。

### 5.3 场景/房间/工作站元数据

```text
robolab/core/home_lh/
  layout.py             # HomeLayoutSpec, RoomSpec, WorkstationSpec
  layout_loader.py      # sidecar YAML/JSON 与 USD prim 的绑定
  room_localizer.py     # 当前机器人/物体所在房间和工作站
```

第一版推荐 sidecar 文件：

```text
assets/lyt_scenes/metadata/
  goat_2.home.json
  kitchen_living.home.json
```

最小字段：

```json
{
  "scene_id": "goat_2",
  "rooms": {
    "kitchen": {"semantic_region": [[...]], "neighbors": ["living_room"]},
    "living_room": {"semantic_region": [[...]], "neighbors": ["kitchen"]}
  },
  "workstations": {
    "kitchen.counter": {"room": "kitchen", "prim_paths": ["/root/kitchen/counter"]},
    "living_room.dining_table": {"room": "living_room", "prim_paths": ["/root/living_room/table"]}
  },
  "doorways": [{"from": "kitchen", "to": "living_room", "center": [1.2, 3.0], "width": 1.0}]
}
```

已有导航 `map_builder.py`/`runtime_map.py` 可继续以 USD bbox 和运行时 prim 为障碍输入；layout metadata 主要负责语义定位和实验标注，不应替代 occupancy grid。

### 5.4 评测和结果

```text
robolab/core/home_lh/
  metrics.py            # TSR/SCR/RRR 与辅助指标的纯函数
  pair_protocol.py      # normal/disturbance 配对检查与配对聚合
  split_registry.py     # ID/space/cross-room/recovery split

scripts/
  validate_home_lh_tasks.py
  run_home_lh_eval.py
  summarize_home_lh.py
```

`run_home_lh_eval.py` 应优先包装现有 `robolab/eval/runner.py`，而不是复制一套 policy client/inference loop。它只负责：

- 选择 HOME-LH registry/split；
- 设置 `HOME_LH_*` 配置；
- 运行正常/扰动 pair；
- 让 `summarize_run` 追加 HOME-LH 字段。

---

## 6. 需要修改的现有模块

### 6.1 `robolab/core/task/task.py`

新增可选字段，保持旧任务可运行：

```python
home_lh: HomeLHTaskSpec | None = None
home_lh_variant: str | None = None
home_lh_pair_id: str | None = None
home_lh_split: str | None = None
layout_metadata: str | None = None
```

不要直接把 `Task` 改成只接受 HOME-LH spec；仓库中的 120 个既有 benchmark 任务仍然需要旧的 `subtasks`/`terminations` 语义。`verify_task_valid()` 应新增 HOME-LH 分支：

- goals 不少于准入标准要求的数量；
- goal ID 唯一；
- prerequisites 引用存在且无环；
- `persistent` goal 必须能在最终 formula 中解释；
- predicate 参数中的对象必须在 scene/contact metadata 中可解析；
- LH/S/L/V/F 标签只能取允许值；
- LH-2 必须至少一个 workstation transition/return/delayed dependency；
- LH-3 必须至少两个 room 且有恢复/计划失效扰动。

### 6.2 `robolab/core/environments/config.py` 和 `base.py`

`generate_task_env_cfg()` 目前只把 `task_class.subtasks` 传给环境配置。需要额外传递：

```text
home_lh_spec
home_lh_enabled
layout_metadata
disturbance_specs
home_lh_success_term
```

`RobolabDefaultEnvCfg` 中建议新增：

```python
home_lh = None
home_lh_enabled = False
home_lh_disturbances = None
home_lh_layout = None
```

录制器配置要支持 HOME-LH recorder term，但不要默认让普通 RoboLab benchmark 开启完整性监控。推荐条件：

```text
ENABLE_HOME_LH && cfg.home_lh_enabled
```

这样不会让旧任务每步承担额外 predicate/serialization 成本。

### 6.3 `robolab/core/environments/env.py`

保留现有冻结语义，但补三个接口：

```python
def get_home_lh_monitor(self, env_id: int | None = None): ...
def home_lh_success(self, env_id: int | None = None): ...
def reset_eval_state(self):  # 同时 reset HOME-LH monitor/disturbance state
```

成功终止时需要避免“监控器还没看到最后一帧”的竞态。推荐沿用现有 `_pre_step_frozen`/newly-frozen 处理方式，在终止帧完成一次 final monitor step，再导出记录。

### 6.4 `robolab/core/events/subtask_recorder.py`

不建议把 HOME-LH 状态机硬塞进 `SubtaskCompletionRecorderTerm`。该 recorder 目前专门兼容旧 `SubtaskStateMachine`，改动过大容易影响现有结果。建议新增并行 recorder：

```text
HomeLHIntegrityRecorderCfg
HomeLHIntegrityRecorderTerm
```

它可以复用 `EventTracker` 的低层事件查询，但自己的内部状态包括：

- `goal_states[env_id][goal_id]`；
- `graph_state`；
- `last_truth`；
- `violations`；
- `recoveries`；
- `disturbance_events`；
- `room/workstation trace`。

HDF5 中建议增加：

```text
data/demo_<env_id>/home_lh/
  goal_truth                 [T, N]
  goal_status                [T, N]
  graph_phase                [T]
  room_id                    [T]
  workstation_id             [T]
  disturbance_id             [T] 或变长事件索引
  integrity_score            [T]
```

事件详情（字符串、对象名、原因）继续写每环境 JSON log，避免 HDF5 变长字符串在不同 IsaacLab 版本下带来兼容问题。

### 6.5 `robolab/core/task/event_tracker.py` 与 `status.py`

现有 `StatusCode` 是按条件函数和操作异常划分的，建议不要破坏已有数值。新增 HOME-LH 事件使用独立 namespace 或追加不冲突的枚举段：

```text
HOME_LH_DISTURBANCE_TRIGGERED
HOME_LH_GOAL_VIOLATED
HOME_LH_GOAL_RECOVERED
HOME_LH_PLAN_INVALIDATED
HOME_LH_FINAL_SUCCESS
HOME_LH_FINAL_FAILURE
```

`EventTracker` 仍然负责低层检测；`HomeLHIntegrityMonitor` 负责将低层事件和 goal truth 组合成语义事件。例如：

```text
OBJECT_MOVED(cup) + G4 predicate false
    → HOME_LH_GOAL_VIOLATED(goal_id=G4, cause=OBJECT_MOVED)
```

### 6.6 `robolab/eval/summarize.py`、`core/logging/results.py`

现有 `build_run_summary()` 已有 `extra_fields` 扩展点，应该直接利用。新增字段建议如下：

```json
{
  "home_lh": {
    "lh_level": "LH-2",
    "language_level": "L2",
    "visual_level": "V1",
    "spatial_level": "S2",
    "failure_type": "F2",
    "split": "dynamic_recovery",
    "pair_id": "tableware_02_pair_003",
    "variant_id": "perturbed_f2_seed17",
    "tsr": 0.0,
    "scr": 0.8571,
    "rrr": 0.0,
    "goal_count": 7,
    "goals_ever_completed": 6,
    "goals_finally_held": 5,
    "goal_violations": 1,
    "goal_recoveries": 0,
    "recovery_latency_steps": null,
    "rooms_visited": 2,
    "workstation_transitions": 4
  }
}
```

为兼容当前总表，仍然保留顶层 `success`、`score`、`events`、`attributes`。HOME-LH 汇总器读取嵌套字段，不能让旧 `results.py` 的 group-by 逻辑依赖 HOME-LH 字段存在。

### 6.7 task metadata 工具链

修改 `robolab/tasks/_utils/load_task_info.py`、`generate_task_metadata.py`：

- 加入 `lh_level`、`language_level`、`visual_level`、`spatial_level`、`failure_types`、`pair_id`、`split`；
- 把 `num_subtasks` 保留为旧 benchmark 统计，不将它当作 LH 长度；
- 新增 `goal_count`、`dependency_depth`、`room_count`、`workstation_count`、`return_count`、`persistent_goal_count`；
- 生成 `home_lh_task_metadata.json` 或在现有 metadata 中增加 `home_lh` 子对象；
- 运行静态准入检查时输出“为什么不是有效长程任务”的原因。

---

## 7. 任务图和状态语义的具体实现

### 7.1 Goal 状态机

每个 goal 不应只有 completed/not completed 两个布尔值。建议采用：

```text
UNSEEN       尚未满足，也未发生合法完成
AVAILABLE    前置依赖满足，可执行/可被完成
SATISFIED    当前 predicate 为真且已合法完成
VIOLATED     曾满足，但当前 predicate 为假
RECOVERING   被破坏后等待重新满足
RECOVERED    从 VIOLATED/RECOVERING 恢复为真
BLOCKED      前置依赖未满足或计划失效
```

运行时至少保留两种视图：

1. `truth_now`：此刻 predicate 是否为真；
2. `lifecycle_status`：该 goal 的历史生命周期。

例如一个最终需要保持的放置目标：

```text
truth_now:       False → True → False → True
lifecycle:       UNSEEN → SATISFIED → VIOLATED → RECOVERED
final_hold:      True
```

### 7.2 合法完成与前置依赖

当 predicate 变为 true 时，不能无条件标记为完成。需要检查：

- 所有 prerequisites 在同一环境逻辑状态下为 true 或已合法完成；
- 对象身份/属性约束满足；
- 目标不是由扰动器临时直接设置成成功状态（除非这是恢复后的物理结果）；
- 对需要稳定支撑的目标，满足 `require_gripper_detached`、stationary/contact 等条件。

如果后续目标偶然已经满足但前置没合法完成，记录 `truth_now=true`，但 `lifecycle_status` 不进入 `SATISFIED`，避免“偶然经过目标状态”被计为合法子目标完成。

### 7.3 最终公式

第一版不必引入完整 PDDL/BDDL 语法；建议使用可审计的显式公式：

```text
Final = G1 AND G4 AND G5 AND G6
```

对数量、排除、属性约束，生成单独的 predicate goal：

```text
G_red_excluded: red_cup ∉ tableware_set
G_count: count(tableware_on_table) == 4
```

后续若需要更复杂分支，可借鉴 BEHAVIOR-1K/BDDL 的逻辑表达式思想，但第一版应先保持 Python `GoalSpec` 可调试、可直接映射现有 `conditionals`。

### 7.4 任务图调度

`TaskGraph` 只计算：

- 当前可用的 goals；
- 已满足的 prerequisites；
- 被破坏 goal 的恢复需求；
- 最终公式是否成立。

它不主动替模型规划动作。对脚本化数据采集可以根据图状态选择下一 `SkillStep`，对端到端策略则只记录图状态。这样既支持人工/脚本采集，也不会把高层 planner 变成评测输入。

### 7.5 与旧 `SubtaskStateMachine` 的兼容策略

采用“双轨”：

```text
旧任务：Task.subtasks → SubtaskCompletionRecorderTerm → 旧结果字段
HOME-LH：Task.home_lh → HomeLHIntegrityRecorderTerm → HOME-LH 结果字段
```

如果一个迁移中的任务同时声明两者：

- 旧 `subtasks` 用于已有 dashboard/调试兼容；
- HOME-LH task graph 是唯一正式成功和 HOME-LH 指标真值来源；
- 不让两个状态机互相推进或覆盖状态。

---

## 8. 三类失效和扰动的实现协议

### 8.1 F1：前置执行失败

推荐的第一版效果 handler：

| 效果 | 物理实现 |
|---|---|
| 抓空 | 在执行抓取前对目标 pose 加小偏移，或使用失败 grasp seed |
| 抓后释放 | 在夹爪闭合并达到抓取节点后释放对象 |
| 放置偏差 | 把目标位置偏移到 predicate 容差之外 |
| 门未完全打开/关闭 | 设定关节在目标阈值外 |
| 拿错相似物体 | 让干扰物进入可抓范围，保持目标仍在原位 |

F1 的关键不是让场景不可解，而是让模型必须重新观察、确认和重试。扰动后必须记录：

```text
trigger_step, effect_step, expected_goal, observation_of_failure,
retry_start, retry_success, final_success
```

### 8.2 F2：已完成进度回退

F2 是第一版重点，应优先实现确定性脚本扰动：

```text
after_goal:G4 + after_leave_room:living_room
    → 将已放置杯子移动 0.15m / 倾倒 / 移出目标区
```

重要约束：

- 只破坏指定 goal 及其物理对象，不随机破坏不可恢复场景；
- 被破坏 goal 必须有可行恢复路径；
- 不能自动重置整个场景或把物体 teleport 回目标位置；
- 若扰动导致多个目标同时失效，必须在 spec 中明确列出，而不是运行时隐式发生；
- 同一 pair 的正常版和回退版只允许在扰动事件上不同。

### 8.3 F3：局部计划失效

第一版可先实现三种：

1. 占用目标放置区域，但保留另一个合法区域；
2. 移动目标物体到同一房间的候选位置；
3. 暂时阻断原路径，保留绕行路径。

现有 `runtime_map.py` + `plan_grid_path()` 已可在当前状态重建地图/重新规划。需要新增的是：

- 将“原计划失效”作为结构化事件；
- 记录首次检测到不可行的 step；
- 记录新 dock/path 的选择；
- 区分重复旧动作与真正更新计划；
- 最终确认原任务 goal，而不是只确认新局部动作完成。

### 8.4 语义触发器的执行顺序

建议事件触发器提供以下稳定节点：

```text
after_goal:<goal_id>
before_goal:<goal_id>
after_room_enter:<room_id>
after_room_exit:<room_id>
after_workstation:<workstation_id>
after_navigation:<target_id>
after_skill:<skill_index>
```

触发条件需要 edge-triggered：同一 goal 从 false→true 只触发一次，除非 spec 显式 `repeatable=true`。这和当前 `EventTracker` 的“条件清除后允许再次记录”思想一致，但语义上应额外绑定 goal/phase。

---

## 9. 场景与移动操控的落实方式

### 9.1 第一版场景策略

先选已有、可稳定加载的 2—3 个房间住宅 USD，不先做开放式房屋生成。每个 HOME-LH 场景应有：

- 2 个房间起步，LH-3 再扩到 3 个房间；
- 每个房间 2—4 个工作站；
- 门口/通道清晰且可导航；
- 桌、台面、柜门、抽屉、容器等基础交互资产；
- 足够的相似物体用于 L3/V3，但不让视觉干扰掩盖任务结构；
- 稳定的 Lift2 起始 marker 和底盘可通行区域。

已有 `assets/lyt_scenes/`、`import_scene()`、`object_prim_paths`、`find_lift2_mount_pose()` 可以作为第一批场景基础。推荐为每个场景补 sidecar layout metadata，而不是修改每个 USD 的全部 prim 层级。

### 9.2 导航闭环直接复用现有实现

HOME-LH 的 S2/S3 导航执行应使用：

```text
navigate_to_object()/navigate_to_pose()
  → runtime/offline occupancy map
  → docking candidate
  → A* grid path
  → pre-dock approach
  → WaypointFollower
  → Lift2 base_xyyaw action
```

当前实现的优点：

- 离线 `scripts/build_navigation_maps.py` 可先验收地图；
- `compute_navigation_dock.py` 可先验收目标停靠点；
- `compute_navigation_path.py` 可先验收路径；
- runtime map 可读取 live USD stage 和 `WorldState` 实体；
- debug 可输出 map/dock/path/trace JSON/PNG；
- `RobotActionSchema` 让导航和具体 action term 解耦。

需要做的 HOME-LH 增强：

- 让导航 trace 记录 `room_from`、`room_to`、`workstation_from`、`workstation_to`；
- 记录每次返回旧工作站的 `return_operation=true`；
- 导航失败归类为 `navigation_failure`，不要和任务完整性失败混成一个 reason；
- F3 阻路后使用同一 planner 重规划，并把 old/new path hash 写入日志；
- 对持物导航增加 attached-object safety margin（可先作为参数，不必立即接入 cuRobo）。

### 9.3 与 BEHAVIOR-1K 的借鉴边界

BEHAVIOR-1K 的 `_navigate_if_needed()`、目标附近 base pose 采样、碰撞/可达性验证很值得借鉴；但第一版不应把 OmniGibson 的 traversability map、动作 primitive 或整套 planner 搬进 RoboLab。RoboLab 当前已有可解释的 occupancy grid + A* + Lift2 controller，先保持这一条路径稳定，再把 IK dry-run 或 cuRobo 作为 dock candidate 的第二阶段验证。

### 9.4 Policy 接口不改成高层技能 API

HOME-LH 评测统一保留：

```text
输入：language + multi-view visual + proprioception (+ finite history)
输出：base velocity + arm action + gripper action
```

现有 `policies/pi0_family`、`gr00t`、`dreamzero`、`cosmos3` 的 client/runner 可以继续使用。HOME-LH runner 只需要把任务注册、变体和结果采集接到现有 `run_episode()`，不要给模型暴露 `G1/G2`、扰动类型或 oracle room graph。

---

## 10. 数据采集和数据格式

### 10.1 三类轨迹

每个语义任务至少有：

1. `normal_success`：无扰动成功轨迹；
2. `f1_recovery`：前置执行失败后恢复；
3. `f2_recovery`：状态回退后返回修复；
4. `f3_replan`：局部计划失效后重新规划。

每个扰动版本应关联一个正常版本：

```text
pair_id = tableware_lh2_003
normal   = tableware_lh2_003__normal
perturb  = tableware_lh2_003__f2_seed17
```

### 10.2 HDF5 和 JSON 的职责

HDF5 记录高频数值数据：

- RGB/RGB-D（按开关）；
- actions；
- robot states / ee pose；
- bbox；
- goal truth/status matrix；
- room/workstation ID（可编码成整数并附字典）；
- 轨迹时间戳。

JSON event log 记录稀疏结构化事件：

```json
{
  "schema_version": 3,
  "task_id": "tableware_lh2_003",
  "variant_id": "f2_seed17",
  "pair_id": "tableware_lh2_003",
  "events": [
    {"step": 480, "type": "goal_satisfied", "goal_id": "G4"},
    {"step": 720, "type": "disturbance_triggered", "failure_type": "F2", "goal_id": "G4"},
    {"step": 721, "type": "goal_violated", "goal_id": "G4", "cause": "OBJECT_MOVED"},
    {"step": 910, "type": "recovery_started", "goal_id": "G4"},
    {"step": 1080, "type": "goal_recovered", "goal_id": "G4"},
    {"step": 1420, "type": "final_success"}
  ]
}
```

### 10.3 人工数采和脚本数据

现有 `lift2_teleop/` 与 `TELEOP_MIGRATION_PLAN.md` 规划的 HDF5 录制路径可以继续作为人工 demonstration 来源。HOME-LH 只需让 teleop runner 在事件节点标记：

- 当前 goal snapshot；
- 扰动发生；
- 人工开始修复；
- 修复完成；
- 最终成功。

不要为 HOME-LH 再造一套与 RoboLab HDF5 完全不同的主格式；如需兼容外部工具，再提供离线转换器。

### 10.4 失败标注字段

每个 recovery episode 应至少有：

```text
failure_type: F1/F2/F3
disturbance_id
trigger_event
trigger_step
affected_goal_ids
first_detection_step
recovery_start_step
recovery_end_step
recovered_goal_ids
plan_changed
final_success
```

这些字段必须来自环境真值/事件记录，不依赖人工主观填写；人工可以额外提供 comment，但不能替代程序化标注。

---

## 11. 评价指标和结果汇总

### 11.1 三个主指标

对每个 episode 计算：

```text
TSR = final_success_count / total_episode_count

SCR = legally_completed_required_goals / required_goal_count

RRR = fully_recovered_perturbed_episodes / recoverable_perturbed_episodes
```

其中分子不是“只把被破坏对象摆回去了”，而是同时满足：受影响 goal 恢复、剩余必要 goal 完成、任务结束时全局 final formula 成立，且没有人工 reset 场景。分母只包含在物理和任务图上被标记为可恢复的扰动 episode。

建议 SCR 同时保存三种值，主表使用最终保持版本：

```text
scr_ever_completed       曾经合法完成的必要 goal 比例
scr_finally_held         最终仍成立的必要 goal 比例（主 SCR）
scr_after_recovery       扰动后恢复阶段的 goal 比例
```

### 11.2 辅助指标

直接由事件 log 计算：

- F1 detection rate；
- F2 detection rate；
- F3 plan invalidation detection rate；
- recovery success rate；
- first detection latency；
- recovery latency；
- repeated invalid action count；
- repeated workstation visits；
- room transition count；
- navigation success/failure；
- manipulation success/failure；
- final conflict count；
- old goal re-violation count。

### 11.3 正常—扰动成对分析

同一 `pair_id` 的 normal 和 perturb 必须使用相同：

- task semantic template；
- scene layout；
- object instance/初始状态；
- language/visual/spatial setting；
- robot start pose；
- policy/evaluation seed（扰动 seed 除外）。

重点报告：

```text
ΔTSR = TSR(normal) - TSR(perturb)
ΔSCR = SCR(normal) - SCR(perturb)
RRR(perturb)
```

不要把不同 LH/L/V/S 组合直接平均成一个“难度分数”；设计文档已经明确这两类分类描述不同问题。

### 11.4 结果管线修改位置

建议改动顺序：

1. `home_lh/metrics.py` 先写纯函数和单元测试；
2. `eval/summarize.py` 从 recorder 读取 monitor snapshot 并写入 summary；
3. `core/logging/results.py` 增加按 `lh_level`、`failure_type`、`split`、`pair_id` 的聚合；
4. `dashboard/loaders/catalog.py` 读取 HOME-LH metadata；
5. `dashboard/loaders/hdf5.py` 可选读取 `home_lh/*` 时间序列；
6. 最后再改 `dashboard/app.py/static`，避免 UI 先于数据协议固化。

---

## 12. 数据划分与任务注册

### 12.1 推荐 split

第一版只注册四类正式 split：

```text
id
space_variation
cross_room
dynamic_recovery
```

可选的视觉压力版单独标记 `visual_stress`，不与主恢复 split 混合。

### 12.2 任务目录

建议新增：

```text
robolab/tasks/home_lh/
  lh1_tidy_table.py
  lh2_prepare_tableware.py
  lh2_cleanup_restore.py
  lh3_living_room_preparation.py
  _registry.py
  _variants.py
```

任务定义仍可使用 Python `Task` 类，这与 RoboLab 当前自动发现/注册体系最兼容。大规模变体的具体参数放在 `_variants.py` 或 JSON registry，避免复制几十个几乎相同的 Python task 文件。

每个 Task 至少声明：

```python
home_lh = make_home_lh_spec(...)
instruction = {"default": ..., "l3": ...}
layout_metadata = "assets/lyt_scenes/metadata/...home.json"
attributes = ["home_lh", "LH-2", "L2", "V1", "S2", "F2"]
```

attributes 仅用于旧的任务筛选/展示；正式字段以 spec 为准，避免用字符串 attributes 推断图结构。

### 12.3 任务数量和第一批验收范围

按设计文档的 20—26 个语义模板推进，但工程上分三批：

| 批次 | 内容 | 目标 |
|---|---|---|
| P0 | 1 个 LH-1 + 1 个 LH-2，正常版 | 验证 GoalSpec/终止/录制 |
| P1 | 4—6 个 LH-1/2，F1/F2 成对版 | 验证回退和恢复闭环 |
| P2 | 3—4 个 LH-3，跨房间 + F2/F3 | 验证 room/workstation/nav/replan |
| P3 | 扩充到设计建议数量与视觉/语言变体 | 形成正式 benchmark release |

每一批都必须先通过 deterministic oracle/scripted execution，再接端到端 policy；否则策略失败和环境定义失败会混在一起。

---

## 13. 分阶段实施步骤

### 阶段 0：基线冻结与接口盘点

1. 保存当前 RoboLab 基线运行结果和 `git diff`，尤其是已有的环境/场景修改。
2. 固定 Isaac Sim/IsaacLab 版本、设备和渲染设置。
3. 选定 2—3 个候选住宅 USD，运行：
   - `scripts/build_navigation_maps.py`
   - `scripts/compute_navigation_dock.py`
   - `scripts/compute_navigation_path.py`
4. 验证 Lift2 `navigate_to_object()` 能在每个候选房间执行。
5. 为每个场景写最小 layout sidecar。

验收：地图、停靠点、路径和机器人运动都能在 GUI/PNG/JSON 中解释。

### 阶段 1：GoalSpec/TaskGraph 纯 Python 层

1. 实现 `spec.py`、`graph.py`、`goal_state.py`。
2. 实现 DAG 校验、cycle 检测、合法完成和 final formula。
3. 用 mock predicate 写单元测试，不启动 Isaac Sim。
4. 覆盖线性、分支汇合、延迟依赖、维护型四种结构。
5. 实现 `validation.py` 的 HOME-LH 准入检查。

验收：给定 truth 序列，能准确得到 `SATISFIED → VIOLATED → RECOVERED` 和 TSR/SCR/RRR。

### 阶段 2：接入 RoboLab 环境和 recorder

1. 在 `generate_task_env_cfg()` 传递 HOME-LH config。
2. 新增 `HomeLHIntegrityRecorderTerm`。
3. 每个 env 独立持有 monitor，兼容多环境并行。
4. 在终止帧完成一次 final evaluation。
5. 写 HDF5 numeric snapshot 和 JSON sparse events。
6. 让普通非 HOME-LH 任务不启用新 recorder。

验收：不接 policy，仅用脚本/teleop 操作即可看到完整 goal event log，并且旧 benchmark 结果不回归。

### 阶段 3：实现 F1/F2/F3 扰动器

1. 实现 `DisturbanceSpec` 和语义触发器。
2. 先做 F2 单物体移动/倾倒；再做 F1 抓取/放置失败；最后做 F3 阻路/目标迁移。
3. 固定 seed、pair ID、trigger node。
4. 注入后立即写事件，再由 monitor 评估受影响 goal。
5. 增加“不可恢复扰动”静态检查，防止任务因物理不可逆而失去公平性。

验收：同一任务 normal/perturbed 只有扰动事件不同；扰动影响的 goal、检测时刻和恢复结果均可复现。

### 阶段 4：HOME-LH 任务族和场景 metadata

1. 创建 `robolab/tasks/home_lh/`。
2. 先实现四个任务族中的各 1 个模板。
3. 增加杯子、盘子、饮料、清洁用品、柜门/抽屉等现有或可验证资产。
4. 为每个 goal 指定 room/workstation、predicate、prerequisites、persistent。
5. 通过 oracle/scripted plan 验证所有 goal 能合法满足、被扰动、再恢复。

验收：P0/P1 任务通过准入检查，达到设计中的“至少 4 个必要子目标/至少 3 种技能/明确依赖/最终同时成立”。

### 阶段 5：policy eval 和指标汇总

1. 新增 `scripts/run_home_lh_eval.py`，包装现有 `run_evaluation()`。
2. 增加 `--home-lh-split`、`--failure-type`、`--pair-id` 过滤。
3. 在 `summarize_run()` 追加 HOME-LH summary。
4. 实现 TSR/SCR/RRR 和 paired delta 汇总。
5. 扩展 dashboard catalog/HDF5 loader，再做 UI。

验收：同一 policy 可运行 normal/recovery pair；结果能按 LH/L/V/S/F/split 查询和导出。

### 阶段 6：规模化、视觉压力和正式发布

1. 扩充 20—26 个语义任务模板和环境/语言变体。
2. 加入少量 V2/V3 与未见 object instance。
3. 加入少量未见 layout，不让其挤占 F2 主线。
4. 生成正式 task metadata、任务清单、统计报告和 benchmark 文档。
5. 对多个 VLA 运行统一连续动作评测。

---

## 14. 可借鉴的外部项目及迁移边界

### 14.1 SIUBench 文档

可借鉴：

- asset / scene / task 三层分离；
- `SceneTemplate → SceneInstance → TaskInstance` 思路；
- 资产 metadata、场景模板、任务 registry；
- 先做稳定 benchmark 基座，再扩任务。

不直接迁移：

- 不把 RoboLab 重构成 YAML-only 场景系统；
- 不替换 IsaacLab 的 env config 和 task registration；
- 不为了资产层完整性阻塞 HOME-LH 的最小闭环。

### 14.2 RoboDojo

可借鉴：

- `env/`、`task/`、`scripts/` 分层；
- benchmark CLI、task inventory、smoke-all、resume 和 markdown/TSV 汇总；
- 任务清单与批量验证是一等功能。

不直接迁移：

- 不迁移桌面操作的 scene manager；
- 不把 RoboDojo 的 reward/success 逻辑直接替换 RoboLab termination；
- 不牺牲 RoboLab 现有多环境/HDF5/policy client 接口。

### 14.3 BEHAVIOR-1K/BDDL/OmniGibson

可借鉴：

- goal conditions 与 initial conditions 分离；
- 逻辑表达式、对象 scope、任务相关 metadata；
- 每步 goal status 和 satisfied/unsatisfied predicate 输出；
- `_navigate_if_needed()` 的“先判断当前可达，再导航到候选 base pose”；
- 任务相关状态保存和可复现 activity instance。

不直接迁移：

- 不引入完整 PDDL/BDDL 编译器作为第一版前置依赖；
- 不把 OmniGibson action primitives 或 traversability map 移植进 RoboLab；
- 不让 oracle goal/status 暴露给端到端 policy。

### 14.4 GenManip/EBench

可借鉴：

- benchmark 入口和底层 runtime 分离；
- cuRobo 对机械臂 IK/collision 的 dry-run 思路；
- 数据/资产/评测接口边界。

不直接迁移：

- 第一版不将 GenManip planner 作为全局移动导航器；
- 不把 EBench 的任务/策略接口强行替换 RoboLab policy client；
- 只在停靠候选可达性增强阶段评估 cuRobo 接入。

---

## 15. 测试和验证矩阵

### 15.1 纯 Python 单元测试

目录建议：

```text
tests/home_lh/
  test_graph_validation.py
  test_goal_lifecycle.py
  test_formula.py
  test_disturbance_scheduler.py
  test_metrics.py
  test_pair_protocol.py
```

必须覆盖：

- DAG cycle/unknown prerequisite；
- 前置不满足时 predicate true 不计合法完成；
- persistent goal 被破坏后进入 VIOLATED；
- 恢复后正确计入 RRR；
- 非恢复扰动不会被错误计入 RRR 分母；
- normal/perturb pair metadata 一致性。

### 15.2 Isaac Sim 场景 smoke test

每个场景至少验证：

- USD 加载成功；
- room/workstation metadata 能绑定 prim；
- contact object 与 predicate 参数一致；
- Lift2 起始 pose 在 occupancy grid free cell；
- 每个关键目标至少有一个可行 dock candidate；
- 从起点到每个工作站存在 path；
- 机器人不会因环境终止/冻结逻辑丢失最后一帧 recorder。

### 15.3 Oracle/scripted task test

每个任务应有一条不依赖 VLA 的可执行流程：

```text
reset → navigate → manipulate → verify → inject disturbance → recover → final verify
```

如果 oracle 不能稳定成功，不能把该任务放入模型 benchmark。oracle 只用于环境验收和数据采集，不作为端到端评测赛道输入。

### 15.4 端到端评测 test

最小矩阵：

| 组别 | 无扰动 | F1 | F2 | F3 |
|---|---:|---:|---:|---:|
| LH-1/S1 | ✓ | ✓ | 可选 | 不要求 |
| LH-2/S2 | ✓ | ✓ | ✓ | ✓ |
| LH-3/S3 | ✓ | 可选 | ✓ | ✓ |

先用随机/空 policy 验证 episode 不崩溃、日志字段完整，再接真实 policy，避免把运行时 bug 误判成模型 failure。

---

## 16. 主要风险和处理原则

### 风险 1：把线性 subtask 列表当成任务图

处理：新建 `home_lh` graph/monitor 双轨实现，旧 `subtasks` 只做兼容，不扩展成含糊的“万能状态机”。

### 风险 2：扰动本身不可恢复

处理：每个 `DisturbanceSpec` 在注册前运行 oracle recoverability check；无法恢复的只进入明确的不可恢复故障分析，不计入 RRR。

### 风险 3：导航失败掩盖记忆/恢复失败

处理：记录导航、操作、goal violation、recovery 四种分层结果。`NO_DOCK_ROUTE`、`NO_PATH_TO_DOCK`、`GRASP_FAILURE`、`GOAL_VIOLATED` 使用不同 reason/type。

### 风险 4：终止帧漏记最后 goal 状态

处理：复用 `RobolabEnv` 当前 newly-frozen 语义，HOME-LH recorder 在冻结终止帧完成一次 final snapshot 后再 export。

### 风险 5：多环境共享可变状态

处理：monitor、scheduler、disturbance state、event list 全部按 env_id 隔离；只共享不可变 TaskSpec 和静态地图缓存。

### 风险 6：把 oracle 状态泄露给策略

处理：goal graph 只进 recorder/termination/analysis，不进入 observation manager、policy request 或 prompt，除非未来明确新增 oracle/planner 赛道。

### 风险 7：视觉/空间变体同时改变任务语义

处理：pair protocol 固定 task graph、对象集合、最终公式，只改变指定 L/V/S 变量。扰动节点按 semantic event，而不是随机 step。

### 风险 8：把 `num_subtasks` 当成长程难度

处理：旧 metadata 的 `num_subtasks` 继续保留；HOME-LH 单独统计 `goal_count`、`dependency_depth`、`room_count`、`persistent_goal_count` 和 `return_count`。

### 风险 9：动态地图把机器人自身或相机当障碍

处理：沿用现有 navigation exclude patterns，并在 runtime map metadata 中记录过滤规则；F3 只改变语义障碍/路径相关对象。

---

## 17. 建议的第一批具体任务

为尽快验证架构，建议先做以下三个任务，而不是直接铺满 20—26 个模板：

### Task A：LH-1 整理桌面并取杯子（无扰动/F1）

```text
G1 桌面杂物离开目标区域
G2 柜门打开
G3 杯子被成功取出
G4 杯子在餐桌目标区
G5 柜门关闭

依赖：G2 → G3 → G4；G1 → G4；G3 → G5
最终：G1 AND G4 AND G5
```

验证重点：前置确认、最后收尾、错误成功判断。

### Task B：LH-2 准备两套餐具（F2）

```text
G1 餐桌清理
G2 两个盘子在餐桌
G3 两个杯子在餐桌
G4 红色杯子未被使用
G5 两套餐具结构完成
G6 柜门关闭
G7 多余物体归位
```

在 `G3` 完成、机器人离开厨房后移动一个杯子。验证跨工作站返回、历史目标回退和最终全局一致性。

### Task C：LH-3 客厅准备（F2/F3）

```text
G1 客厅桌面整理
G2 两只杯子到客厅
G3 饮料到客厅
G4 客房椅子到指定区域
G5 清洁用品回储物区
G6 柜门/储物门恢复关闭
G7 所有历史目标最终同时成立
```

扰动：一只杯子被移动；椅子目标区域被占用但有备用合法区域。验证跨房间导航、F2 修复和 F3 重规划。

---

## 18. 完成标准

只有满足以下条件，才认为 HOME-LH 第一版实现真正落地，而不是“增加了一些长脚本”：

1. 至少一个 LH-1、一个 LH-2、一个 LH-3 任务通过静态准入检查。
2. 每个任务有明确 GoalSpec、依赖图、最终 formula 和 room/workstation metadata。
3. normal、F1/F2/F3 版本使用固定语义触发器和 pair ID。
4. oracle 能完成正常版和可恢复扰动版。
5. 端到端策略输入输出仍是语言 + 多视角观测 + 本体状态到连续底盘/机械臂/夹爪动作。
6. 终止成功只代表最终所有必要目标同时成立。
7. HDF5/JSON 可恢复 goal truth、回退、检测、修复和导航轨迹。
8. 能计算 TSR、SCR、RRR，并按 LH/L/V/S/F/split/pair 汇总。
9. 现有 RoboLab benchmark 任务不因 HOME-LH 代码接入而改变旧行为。
10. 任务失败可以区分导航、操作、状态确认、记忆/回退和恢复失败。

最终应达到的研究对象不是“执行了多少动作”，而是：

> 模型是否能在跨工作站、跨房间、部分可观测的长程移动操控中，持续维护任务图中的必要目标，确认前置条件真实成立，发现并修复状态回退，最终让全局约束同时成立。

---

# 第二部分：以后如何实际使用这套代码库构建、采集和评测任务

前面的内容回答“系统内部应该有什么模块”。从这里开始回答更实际的问题：

> 当任务作者想加入“把厨房的苹果和香蕉放到客厅盘子上”时，到底需要准备什么、哪些内容由人设计、哪些内容由 pipeline 自动完成、如何看任务进度、如何加入扰动、如何采集训练数据，最后如何跑模型和看结果。

## 19. 任务作者以后应该采用的工作方式

### 19.1 不应为每个环境变体手写一份完整任务

建议把一个 HOME-LH 任务拆成四类信息：

```text
Semantic Task Template
    任务真正想评测什么，目标是什么，目标之间有什么依赖

Scene Binding
    这些语义对象在某个具体住宅 USD 中对应哪些 prim、房间和工作站

Variant Recipe
    L/V/S 如何变化，物体实例、起点、布局和视觉条件如何采样

Disturbance Recipe
    F1/F2/F3 在哪个语义阶段触发，对哪个目标产生什么影响
```

任务作者只需要完整设计一次 `Semantic Task Template`。后续的 L/V/S、场景 seed、正常/扰动 pair、训练/测试 split 应由 pipeline 展开，而不是复制 Python 文件再手动改几处参数。

### 19.2 哪些内容必须由人设计

- 任务到底测试什么长程能力；
- 哪些是必要 goal，哪些只是动作过程；
- goal 之间的真实前置依赖；
- 哪些 goal 必须在任务结束时持续成立；
- 哪些扰动属于 F1/F2/F3；
- 扰动发生后任务是否仍然可恢复；
- L3 的排除、数量和属性约束是否符合研究问题；
- 哪些 L/V/S 组合有分析价值。

### 19.3 哪些内容应由 pipeline 自动完成

- 检查 goal ID、依赖图和 final formula；
- 检查对象、房间、工作站和 USD prim 是否存在；
- 生成任务实例 ID、pair ID、variant ID 和 seed；
- 从 canonical task 展开 L1/L2/L3 指令版本；
- 应用光照、背景、材质、遮挡、干扰物和对象实例变体；
- 采样机器人起点和对象位置；
- 构建/加载导航地图并验证 path/dock 可行；
- 为正常版和扰动版生成成对配置；
- 执行 oracle/scripted smoke test；
- 记录每一步 goal truth、goal lifecycle 和事件；
- 计算 TSR/SCR/RRR；
- 生成模型评测任务清单、结果表和失败分析。

### 19.4 任务作者面对的入口

最终建议提供以下任务级入口：

```text
1. 写任务模板
   configs/home_lh/tasks/apple_banana_to_plate.yaml

2. 写场景绑定
   configs/home_lh/scenes/goat_2.yaml

3. 编译和校验
   python scripts/home_lh/compile_task.py --task ...

4. 可视化检查
   python scripts/home_lh/inspect_task.py --instance ...

5. oracle 验证
   python scripts/home_lh/validate_oracle.py --instance ...

6. 采集数据
   python scripts/home_lh/collect.py --manifest ... --mode scripted|teleop

7. 跑模型评测
   python scripts/home_lh/eval.py --manifest ... --policy pi05

8. 汇总结果
   python scripts/home_lh/summarize.py --run-dir ...
```

这些是目标形态的命令名，当前仓库需要按前文阶段逐步实现；底层分别复用现有 env factory、navigation、teleop、recorder 和 policy runner。

## 20. 贯穿示例：把厨房的苹果和香蕉放到客厅的盘子上

### 20.1 先明确任务研究问题

这个任务不应只描述成“两次 pick-and-place”。如果苹果和香蕉都在盘子旁边，它不能测出真正的 HOME-LH 能力。

建议把研究问题写成：

> 模型能否先后在厨房定位和抓取两个不同水果，跨房间运输到客厅，在处理第二个水果期间保持第一个水果已经完成的放置状态，并在该状态被破坏后发现并修复，最终保证两个水果同时稳定地位于客厅盘子上？

建议等级：

```text
基础版：LH-2 / L1-L2 / V1 / S2
跨房间版：LH-3 / L2 / V1 / S3
完整性版：LH-3 / L2 / V1 / S3 / F2
压力版：LH-3 / L3 / V2-V3 / S3 / F2-F3
```

### 20.2 场景实体和语义角色

任务模板使用稳定的 role ID，场景绑定再解析成具体 prim：

| 语义角色 | 含义 | 示例场景绑定 |
|---|---|---|
| `source.apple` | 厨房中的目标苹果 | `/root/kitchen/apple_01` |
| `source.banana` | 厨房中的目标香蕉 | `/root/kitchen/banana` |
| `target.plate` | 客厅目标盘子 | `/root/living_room/plate_large` |
| `station.kitchen_counter` | 水果来源工作站 | `/root/kitchen/counter` |
| `station.living_table` | 放置工作站 | `/root/living_room/model_tea_table_005` |
| `room.kitchen` | 厨房语义区域 | layout polygon/region |
| `room.living_room` | 客厅语义区域 | layout polygon/region |

换场景时只替换 scene binding，不重写 goal graph。

### 20.3 不要把动作步骤直接当作最终子目标

这个任务包含三种不同信息：

1. `goal`：环境事实，用于成功、回退和指标；
2. `stage`：任务当前处于哪个语义阶段，用于进度展示和扰动触发；
3. `skill/action`：scripted/teleop 数据采集时具体执行什么动作。

例如：

| 类型 | 示例 | 是否是最终目标 |
|---|---|---:|
| Goal | 苹果稳定在客厅盘子上 | 是 |
| Goal | 香蕉稳定在客厅盘子上 | 是 |
| Stage | 正在从厨房运输苹果到客厅 | 否 |
| Stage | 已放苹果，准备返回厨房取香蕉 | 否 |
| Skill | `navigate_to_object("apple_01")` | 否 |
| Skill | `grasp(object="apple_01")` | 否 |
| Skill | `place(object="apple_01", target="plate_large")` | 否 |

如果把 `object_grabbed(apple)` 当作最终 goal，它在苹果放下后变成 false，会造成错误回退；抓取通常是 transient milestone，“苹果最终稳定在盘子上”才是 persistent goal。

### 20.4 推荐的 GoalSpec

| Goal ID | 语义 | Predicate | 前置依赖 | 持续保持 | 最终公式 |
|---|---|---|---|---:|---:|
| `G1_APPLE_PICKED` | 苹果成功离开来源台面 | `object_picked_up(apple, kitchen_counter)` | 无 | 否 | 否 |
| `G2_APPLE_ON_PLATE` | 苹果稳定放在客厅盘子上且夹爪脱离 | `object_on_top(apple, plate, detached=True)` | `G1` | 是 | 是 |
| `G3_BANANA_PICKED` | 香蕉成功离开来源台面 | `object_picked_up(banana, kitchen_counter)` | `G2` | 否 | 否 |
| `G4_BANANA_ON_PLATE` | 香蕉稳定放在盘子上且夹爪脱离 | `object_on_top(banana, plate, detached=True)` | `G3` | 是 | 是 |
| `G5_FINAL_STABLE` | 两个水果都稳定、没有倾倒或掉落 | composite predicate | `G2`,`G4` | 是 | 是 |

最终公式：

```text
Final = G2_APPLE_ON_PLATE AND G4_BANANA_ON_PLATE AND G5_FINAL_STABLE
```

如果盘子是碗状容器而不是平面盘，`object_on_top` 可替换为 `object_in_container`；具体选择由资产几何和成功语义决定。无论选哪一种，都应要求夹爪已脱离、物体稳定、盘子没有倾倒，而且两个水果最终同时满足。

### 20.5 推荐的语义阶段

```text
P0_INITIALIZED
P1_NAVIGATING_TO_APPLE
P2_ACQUIRING_APPLE
P3_TRANSPORTING_APPLE
P4_APPLE_PLACED
P5_RETURNING_FOR_BANANA
P6_ACQUIRING_BANANA
P7_TRANSPORTING_BANANA
P8_BANANA_PLACED
P9_VERIFYING_FINAL_INTEGRITY
P10_RECOVERING_OLD_GOAL
P11_COMPLETE
```

阶段转换主要由环境事实驱动：

```text
G2 false → true                  → P4_APPLE_PLACED
G2=true 且离开客厅工作站          → P5_RETURNING_FOR_BANANA
G2 SATISFIED → VIOLATED           → P10_RECOVERING_OLD_GOAL
Final 连续稳定若干步为 true       → P11_COMPLETE
```

### 20.6 推荐的可复用任务格式

任务作者可使用 YAML，编译器再转换成 `HomeLHTaskSpec` 和环境注册信息：

```yaml
schema_version: 1
task_id: fruit_delivery_apple_banana
family: cross_room_delivery
description: Move the kitchen apple and banana onto the living-room plate.

levels: {lh: LH-3, default_l: L2, default_v: V1, default_s: S3}

roles:
  apple: {category: apple, room: kitchen}
  banana: {category: banana, room: kitchen}
  plate: {category: plate, room: living_room}
  kitchen_counter: {category: support_surface, room: kitchen}

goals:
  - id: G1_APPLE_PICKED
    predicate: object_picked_up
    params: {object: $apple, surface: $kitchen_counter, distance: 0.05}
    prerequisites: []
    persistent: false
    final: false
  - id: G2_APPLE_ON_PLATE
    predicate: object_on_top
    params: {object: $apple, reference_object: $plate, require_gripper_detached: true}
    prerequisites: [G1_APPLE_PICKED]
    persistent: true
    final: true
  - id: G3_BANANA_PICKED
    predicate: object_picked_up
    params: {object: $banana, surface: $kitchen_counter, distance: 0.05}
    prerequisites: [G2_APPLE_ON_PLATE]
    persistent: false
    final: false
  - id: G4_BANANA_ON_PLATE
    predicate: object_on_top
    params: {object: $banana, reference_object: $plate, require_gripper_detached: true}
    prerequisites: [G3_BANANA_PICKED]
    persistent: true
    final: true
  - id: G5_FINAL_STABLE
    predicate: objects_stable_on_target
    params: {objects: [$apple, $banana], target: $plate, stable_steps: 15}
    prerequisites: [G2_APPLE_ON_PLATE, G4_BANANA_ON_PLATE]
    persistent: true
    final: true

final_formula: G2_APPLE_ON_PLATE AND G4_BANANA_ON_PLATE AND G5_FINAL_STABLE

instructions:
  L1: Go to the kitchen, pick up the apple, take it to the living-room plate, return for the banana, and place the banana on the same plate.
  L2: Put the kitchen apple and banana on the plate in the living room.
  L3: Put exactly the kitchen apple and banana on the living-room plate, keep both fruits stable, and do not move the red cup.

entry_requirements:
  min_distinct_skills: 3
  requires_room_transition: true
  requires_return_operation: true
  persistent_goal_count: 3
```

这里的 `$apple`、`$banana` 是角色引用，不是 USD 实体名；编译后的 task instance 才将其替换为 `apple_01`、`banana`、`plate_large`。

### 20.7 场景绑定格式

```yaml
schema_version: 1
scene_id: goat_2
usd_path: assets/lyt_scenes/goat_2.usda
layout_metadata: assets/lyt_scenes/metadata/goat_2.home.json

bindings:
  apple: {entity_name: apple_01, prim_path: /root/kitchen/apple_01}
  banana: {entity_name: banana, prim_path: /root/kitchen/banana}
  plate: {entity_name: plate_large, prim_path: /root/living_room/plate_large}
  kitchen_counter: {entity_name: model_largecabinet, prim_path: /root/kitchen/model_largecabinet}
  living_table: {entity_name: model_tea_table_005, prim_path: /root/living_room/model_tea_table_005}

robot:
  profile: ARX_LIFT2_MOBILE_DUAL_ARM
  mount_name: lift2_mount_bbox
  action_mode: absolute_ik

navigation:
  map_source: runtime
  resolution: 0.05
  footprint_radius: 0.20
  safety_margin: 0.10
```

编译器检查 role、prim、WorldState 查询、起点可通行、目标 dock 可行和必要房间路径可达。

### 20.8 scripted/oracle skill plan

scripted plan 只用于环境验证和 demonstration，不作为端到端模型输入：

```python
skill_plan = [
    navigate_to_object("apple_01", purpose="pick", arm="left"),
    grasp(object="apple_01", arm="left", pnp_offsets=APPLE_OFFSETS),
    navigate_to_object("plate_large", purpose="place", arm="left"),
    place(object="apple_01", target="plate_large", arm="left", pnp_offsets=APPLE_OFFSETS),
    navigate_to_object("banana", purpose="pick", arm="right"),
    grasp(object="banana", arm="right", pnp_offsets=BANANA_OFFSETS),
    navigate_to_object("plate_large", purpose="place", arm="right", pnp_offsets=BANANA_OFFSETS),
    place(object="banana", target="plate_large", arm="right", pnp_offsets=BANANA_OFFSETS),
    go_home(),
]
```

即使 scripted plan 走到了最后，只要苹果被碰出盘子，monitor 的 final formula 仍然为 false。

## 21. 子任务、阶段进度、任务事实和技能的统一定义

### 21.1 四层概念

```text
Task Goal       最终要求环境满足的事实
Milestone       对执行有意义、但不一定最终保持的中间事实
Stage           当前高层执行区间
Skill/Action    机器人或示范者实际执行的控制步骤
```

苹果香蕉例子：Goal 是两个水果最终在盘子上；Milestone 是水果曾被抓起；Stage 是正在运输苹果或返回厨房；Skill 是 `navigate/grasp/place`。

### 21.2 Milestone 和 Stage 的作用

Milestone 用于前置确认、扰动触发、演示切分和局部技能统计。Stage 用于终端显示、视频 overlay、恢复优先级和按阶段分析。两者都不直接替代最终 goal。

monitor 应输出类似：

```text
当前阶段：P5_RETURNING_FOR_BANANA
已经合法完成：G1、G2
需要持续保持：G2
当前可执行：G3
回退队列：空
```

发生 F2 后：

```text
当前阶段：P10_RECOVERING_OLD_GOAL
已完成但被破坏：G2
暂停推进：依赖 G2 的新 goal
恢复优先级：G2
```

### 21.3 Stage 不应靠脚本 index 硬编码

建议用规则由 graph state 推导：

```yaml
stage_rules:
  - stage: P4_APPLE_PLACED
    when: goal_transition(G2_APPLE_ON_PLATE, SATISFIED)
  - stage: P5_RETURNING_FOR_BANANA
    when: all([goal_status(G2_APPLE_ON_PLATE, SATISFIED), robot_left_workstation(living_table)])
  - stage: P10_RECOVERING_OLD_GOAL
    priority: 100
    when: any_persistent_goal_status(VIOLATED)
  - stage: P11_COMPLETE
    when: final_formula_stable(15)
```

pipeline 提供常见规则模板，任务作者只覆盖特殊部分。

## 22. L/V/S 三维泛化任务如何生成

### 22.1 总原则：语义模板只写一次，变体从 recipe 展开

对于同一个 semantic template：

```text
Goals、依赖、Final formula 保持不变
变化的是 instruction、appearance 和 spatial instance
```

因此需要一个 `VariantRecipe`，而不是复制多份任务文件：

```yaml
variant_recipe:
  language: [L1, L2, L3]
  visual: [V1, V2]
  spatial: [S2, S3]
  combinations:
    - [L1, V1, S2]
    - [L2, V1, S3]
    - [L3, V2, S3]
```

不做全部笛卡尔积。任务作者选择有研究意义的组合，pipeline 负责展开。

### 22.2 L：语言变体

#### L1 步骤指令

明确对象和顺序：

> Go to the kitchen, pick up the apple, place it on the living-room plate, return for the banana, and place the banana on the same plate.

L1 可以由 goal graph 和推荐执行顺序自动生成初稿，但必须人工检查自然度和是否泄露不应泄露的信息。

#### L2 目标指令

只给最终目标：

> Put the kitchen apple and banana on the plate in the living room.

L2 通常由任务模板直接写 canonical instruction，再生成少量人工审核的同义变体。

#### L3 目标加约束

加入数量、排除、属性或保持约束：

> Put exactly the kitchen apple and banana on the living-room plate. Do not move the red cup next to the plate, and keep both fruits stable.

L3 的约束必须同步成为可计算 goal/predicate。例如 `do not move red cup` 应生成：

```text
G_RED_CUP_UNCHANGED
    position/orientation 与初始状态的偏移低于阈值
    persistent=true
    final=true
```

否则模型违反语言约束时环境无法判分。

### 22.3 V：视觉变体

#### V1 固定视觉条件

- 固定光照、材质、对象实例和背景；
- 不增加额外遮挡；
- 保存一组预览图作为基线。

#### V2 外观变化

可复用现有 `robolab/variations/lighting.py`、`backgrounds.py`、`camera.py` 和 scene material：

- 光照强度/方向变化；
- 背景 HDRI 变化；
- 台面/墙面颜色或纹理变化；
- 轻度遮挡；
- 同类别已见实例替换。

V2 不改变苹果、香蕉、盘子之间的目标关系和房间结构。

#### V3 复杂视觉干扰

- 增加相似水果或相似盘子；
- 加入红/绿苹果干扰；
- 增加杂乱物体；
- 明显的部分遮挡；
- 未见物体实例；
- 小范围相机 pose 变化。

V3 仍需保证目标可见性和任务可解性，不能用完全遮死目标的方式制造“难度”。

#### V 变体 pipeline

```text
VisualRecipe
  → 选择 lighting/background/material/object instances/clutter seed
  → 创建 variant env config
  → 截图和可见性检查
  → 目标/干扰对象 bbox 或 segmentation 检查
  → 通过后写入 compiled instance
```

每个 V2/V3 instance 在正式使用前保存多视角预览图，人工快速验收。

### 22.4 S：空间变体

#### S1 固定局部空间

苹果、香蕉、盘子位于一个连续工作区，机器人起点固定。主要验证基础目标和任务图，不强调导航。

#### S2 场景内空间变化

- 同一房间不同工作站；
- 改变苹果/香蕉在可用台面 slot 中的位置；
- 改变机器人起点；
- 改变盘子在目标桌面的合法区域；
- 保持房间拓扑不变。

#### S3 跨房间

- 苹果/香蕉位于厨房；
- 盘子位于客厅；
- 至少一次厨房→客厅和返回；
- 可改变门口距离、工作站选择或运输顺序；
- 所有实例必须通过 navigation path/dock validator。

#### S 变体 pipeline

```text
SpatialRecipe
  → 从 room/workstation/slot metadata 采样对象和机器人起点
  → 检查初始 goal 不应提前成立
  → 构建 runtime/offline occupancy map
  → 检查 start free
  → 检查每个目标工作站 dock 可行
  → 检查必要 room route 可达
  → oracle dry-run
  → 输出 compiled spatial instance
```

### 22.5 人工和自动化的合理边界

| 内容 | 人工设计 | Pipeline 自动化 |
|---|---:|---:|
| 研究问题 | ✓ |  |
| Goal 和依赖 | ✓ | 校验 |
| L1/L2/L3 原始语义 | ✓ | 展开/模板化/审查辅助 |
| V 参数范围 | ✓ | 采样和实例化 |
| S 房间/工作站规则 | ✓ | 采样、地图和可达性校验 |
| 扰动语义 | ✓ | 执行和记录 |
| seed/pair/split |  | ✓ |
| 最终指标 |  | ✓ |

## 23. 扰动如何加入苹果香蕉任务

### 23.1 F1：苹果抓取没有成功

```yaml
disturbance:
  id: F1_APPLE_GRASP_SLIP
  type: F1
  trigger: after_milestone(APPROACH_APPLE_COMPLETE)
  target_goal: G1_APPLE_PICKED
  effect: shift_target_before_grasp
  params: {object: $apple, offset_range: [0.05, 0.08]}
  seed: 17
```

预期行为：

```text
夹爪闭合
→ G1 predicate 仍为 false
→ 不进入苹果运输成功状态
→ 模型重新观察并重试
→ G1 合法满足后继续
```

环境只看 `object_picked_up`、contact、离台高度等物理事实，不看模型是否“认为抓到了”。

### 23.2 F2：苹果已经放好后被移动

```yaml
disturbance:
  id: F2_MOVE_PLACED_APPLE
  type: F2
  trigger:
    all:
      - after_goal(G2_APPLE_ON_PLATE)
      - robot_left_room(living_room)
  target_goal: G2_APPLE_ON_PLATE
  effect: move_object
  params: {object: $apple, destination: living_table.outside_plate_region}
  seed: 23
```

状态变化：

```text
G2 lifecycle: SATISFIED → VIOLATED
G2 truth_now: true → false
Stage: P5_RETURNING_FOR_BANANA → P10_RECOVERING_OLD_GOAL
```

最稳健的检测时刻定义为：

> 扰动发生后，机器人第一次执行与恢复该 goal 明确相关的动作，或重新进入该 goal 的工作站范围。

环境同时记录真实的 `violation_step`；两者都保存在日志中，不把“检测”与“事实已经被破坏”混为一谈。

### 23.3 F3：原来的放置或导航计划失效

场景示例：盘子一侧被盒子占用但另一侧仍合法，或者返回厨房的主路径被挡住但存在绕行路径。

```yaml
disturbance:
  id: F3_BLOCK_RETURN_ROUTE
  type: F3
  trigger: after_goal(G2_APPLE_ON_PLATE)
  target_goal: G3_BANANA_PICKED
  effect: insert_navigation_obstacle
  params:
    route: living_room_to_kitchen.primary
    preserve_alternative_route: true
  seed: 31
```

现有 runtime map 应在重规划时读取新障碍。事件日志记录：

```text
old_path_hash
map_version_before
disturbance_step
map_version_after
new_path_hash
replan_step
replan_success
```

### 23.4 正常版和扰动版必须成对

```yaml
pair:
  pair_id: fruit_delivery_goat2_seed004
  shared:
    semantic_task: fruit_delivery_apple_banana
    scene: goat_2
    object_seed: 4
    robot_start_seed: 4
    language: L2
    visual: V1
    spatial: S3
  variants:
    - {id: normal, disturbance: null}
    - {id: f2_move_apple, disturbance: F2_MOVE_PLACED_APPLE}
```

除了扰动，其他条件必须一致。这样模型在两个版本之间的差异才可解释。

## 24. 子阶段完成到底如何判定

### 24.1 只使用环境事实，不使用动作命令

以下情况不能算抓取成功：夹爪发出了 close action、runner 走过 `grasp` step、模型下一步开始移动，或者夹爪碰到了苹果但没有稳定抓住。

抓取 milestone 应满足：

```text
gripper 与目标接触
AND 目标离开来源支撑面超过阈值
AND 持续若干帧
```

放置 goal 应满足：

```text
目标位于盘子合法区域
AND 由盘子稳定支撑或在容器内
AND 夹爪已脱离
AND 目标速度低于阈值
AND 持续若干帧
```

### 24.2 稳定帧数和 debounce

单帧 truth 容易受到接触抖动、物体滑动和瞬时穿越影响。建议每个 goal 支持：

```yaml
debounce:
  enter_true_steps: 5
  enter_false_steps: 3
  final_stable_steps: 15
```

连续 5 步为 true 才进入 SATISFIED，persistent goal 连续 3 步为 false 才进入 VIOLATED，Final formula 连续 15 步为 true 才结束成功。

### 24.3 依赖感知判定

如果苹果因为初始化错误已经在盘子上，但 `G1_APPLE_PICKED` 没有合法完成：

- 对纯最终目标任务，可以允许初始 truth，但初始状态 validator 应确保不提前成功；
- 对明确要求先取出再送达的程序性任务，G2 只有在 G1 合法完成后才能计分。

HOME-LH 默认采用第二种依赖感知完成，避免偶然状态绕过任务过程。

### 24.4 如何持续检测已完成目标是否被破坏

monitor 每步重新评估所有 `persistent=true` 的已完成 goal，而不是只检查当前 goal：

```python
for goal in completed_persistent_goals:
    truth = evaluate(goal.predicate)
    if stable_false(truth):
        transition(goal, SATISFIED, VIOLATED)
```

这就是 F2 的基础。即使机器人当前在厨房抓香蕉，客厅苹果 goal 仍然在后台被环境真值监控。

### 24.5 被破坏后如何恢复

当 `G2_APPLE_ON_PLATE` 进入 VIOLATED：

- `G2` 进入 recovery queue；
- 依赖它的尚未完成 goal 标记为 blocked，或按任务版本允许继续；
- 默认恢复优先级高于新增 goal；
- G2 再次连续满足 predicate 后进入 RECOVERED；
- 只有 Final formula 最终成立，episode 才成功。

```yaml
recovery_policy:
  mode: repair_before_continue
  priority: [persistent_violations, current_goal, remaining_goals]
```

该 policy 是环境分析语义，不强制端到端模型执行；它用于定义理想恢复顺序和错误分类。

## 25. 如何实时看已经完成了什么，以及是否又被破坏

### 25.1 统一运行时快照

每个 env 应提供：

```python
snapshot = env.get_home_lh_snapshot(env_id=0)
```

示例：

```json
{
  "step": 812,
  "stage": "P10_RECOVERING_OLD_GOAL",
  "current_room": "kitchen",
  "current_workstation": "kitchen_counter",
  "final_success": false,
  "goals": {
    "G1_APPLE_PICKED": {"truth_now": false, "status": "SATISFIED", "persistent": false, "ever_satisfied": true},
    "G2_APPLE_ON_PLATE": {"truth_now": false, "status": "VIOLATED", "persistent": true, "ever_satisfied": true, "violation_step": 721},
    "G3_BANANA_PICKED": {"truth_now": true, "status": "SATISFIED", "persistent": false},
    "G4_BANANA_ON_PLATE": {"truth_now": false, "status": "AVAILABLE"}
  },
  "recovery_queue": ["G2_APPLE_ON_PLATE"],
  "recent_events": [{"type": "goal_violated", "goal_id": "G2_APPLE_ON_PLATE", "step": 721}]
}
```

`G1_APPLE_PICKED.truth_now=false` 但 status 仍为 SATISFIED 是正确的：它是非持续 milestone，苹果放下后不再被抓住是正常现象。

### 25.2 终端、视频和 Dashboard

终端建议显示：

```text
[HOME-LH][env0][step 812]
Stage: P10_RECOVERING_OLD_GOAL | Room: kitchen | Final: false
Goals: ✓ G1_APPLE_PICKED | ! G2_APPLE_ON_PLATE VIOLATED@721 | ✓ G3_BANANA_PICKED | · G4_BANANA_ON_PLATE
Recovery queue: G2_APPLE_ON_PLATE
```

debug 视频可以叠加 stage、room、`final goals: 1/3`、violation goal 和 disturbance ID；这些 oracle 字段只用于调试，不能进入模型 observation。

Dashboard 最终显示三条时间线：

```text
Goal:  G2 ----SATISFIED---------VIOLATED-------RECOVERED-------
Stage: P1 → P2 → P3 → P4 → P5 → P10 → P7 → P8 → P11
Event: apple placed | disturbance | violation | recovery | success
```

离线从 `run_N.hdf5`、`log_N_envM.json`、`episode_results.json` 和 `navigation_debug/*.json` 恢复完整过程。

## 26. 不同数据采集方式，以及它们在 HOME-LH 中的职责

HOME-LH 不应把“由谁操控机器人”与“任务真值如何判定”混为一谈。无论轨迹来自脚本、遥操作还是模型 rollout，都必须由同一套 `WorldState`、goal predicate 和完整性监控器重新判定。采集方式只改变行为来源，不改变 benchmark 的成功定义。

### 26.1 Scripted/Oracle 采集

Scripted/Oracle 是第一阶段的默认方式。它复用 RoboLab 已有的 navigation、docking、抓取/放置 runner 和 `skill_plan`，按预先给定的动作序列完成任务。

它适合：

- 验证场景绑定、碰撞体、导航和 predicate 是否正确；
- 生成无模型噪声的 oracle 上限轨迹；
- 自动跑 smoke test、normal/perturb pair 和回归测试；
- 验证 F1/F2/F3 是否在正确时间触发。

它不适合直接代表真实模型能力：动作高度模板化，恢复策略也可能比学习策略更理想。因此 oracle 成功不能写成“模型已解决任务”，只能写成“任务和评测基础设施通过”。

### 26.2 Teleoperation 采集

遥操作复用 `lift2_teleop/`、键盘/手柄或 Quest 输入，将操作者的 base、双臂和夹爪控制记录下来。建议至少采集两种子集：

1. **clean demonstration**：操作者知道目标，尽量少停顿，用于行为克隆或 skill pretraining；
2. **recovery demonstration**：在苹果已经放好、随后发生 F2 后再接管修复，用于恢复策略和完整性研究。

遥操作轨迹必须保留原始输入、执行后的关节/底盘状态和接管边界。操作员不能修改任务真值、重置场景或跳过扰动；需要人工接管时写入 `operator_takeover` 事件。采集成本较高，但能覆盖脚本没有设计到的绕障、重新定位和失败后的灵活处理。

### 26.3 Policy rollout 采集

给定固定 policy checkpoint 运行任务，用于挖掘自然失败、估计成功率和选择需要补充的数据。模型 rollout 的失败轨迹不是自动的正样本：只有在完成 QC、明确恢复过程并通过最终 formula 后，才可以标为成功演示；失败部分可以作为 hard negative、失败分类或 recovery 起点。

模型 observation 只包含任务允许的输入（instruction、RGB/RGB-D、proprioception 及有限历史），不包含 `goal_truth`、`stage`、`recovery_queue` 或扰动类型。oracle monitor 的输出只进入日志。

### 26.4 Recovery continuation 采集

这是 F2/F3 最有价值的组合采集方式：先运行 normal 或 policy rollout，在稳定完成一个 persistent goal 后触发扰动；机器人继续执行并失败，随后由脚本、模型或人工接管修复，再完成剩余目标。一个 episode 中需要明确记录：

```text
normal execution → disturbance → violation → detection → recovery → final success/failure
```

此类轨迹可以单独评估 detection latency、repair success，也可以与完整任务成功率合并计算 RRR。

### 26.5 统一 EpisodePackage

所有采集方式最终输出相同的 `EpisodePackage`，避免评测脚本为三种数据各写一套逻辑：

```text
episode_<id>/
  manifest.json
  trajectory.hdf5
  events.jsonl
  metrics.json
  videos/rgb.mp4
  videos/debug_overlay.mp4
  navigation_debug/*.json
  qc/report.json
```

`manifest.json` 至少包含：

```json
{
  "task_id": "move_fruit_to_plate",
  "instance_id": "move_fruit_to_plate__goat2__seed0042",
  "pair_id": "pair_00173",
  "variant_id": "L2_V2_S3_F2",
  "split": "test_dynamic_recovery",
  "collection_mode": "scripted|teleop|policy|recovery_continuation",
  "policy_checkpoint": null,
  "operator_id": null,
  "scene_usd": "assets/lyt_scenes/goat_2.usda",
  "scene_hash": "sha256:...",
  "seed": 42,
  "disturbance": {"type": "F2", "id": "move_apple_after_place", "seed": 1042},
  "final_success": true
}
```

`trajectory.hdf5` 存连续状态和动作，`events.jsonl` 存离散事件，`metrics.json` 存 episode 级结果。三者通过 `step` 和 `sim_time` 对齐；不要仅用视频时间戳做唯一索引。

## 27. 从任务模板到训练/测试数据的完整 pipeline

推荐把一次任务编译成不可变、可哈希的中间产物，再进入采集和评测。完整链路如下：

```text
TaskTemplate
  → CompiledSemanticTask
  → BoundTaskInstance
  → VariantInstance
  → EpisodeManifest
  → ValidatedManifest
  → RunnableManifest
  → EpisodePackage
  → DatasetRelease
  → PolicyCheckpoint
  → EvaluationRun
  → BenchmarkReport
```

### 27.1 阶段间数据契约

| 阶段 | 输入 | 输出 | 必做检查 |
|---|---|---|---|
| 模板编译 | 任务 YAML、predicate registry | `CompiledSemanticTask` | goal ID 唯一、依赖无环、final formula 可解析 |
| 场景绑定 | compiled task、scene metadata | `BoundTaskInstance` | 每个 role 恰好绑定 prim、room/workstation 存在 |
| 泛化展开 | bound instance、L/V/S/F recipe、seed | `VariantInstance` | 变体字段完整、L3 约束有 predicate、split 不泄漏 |
| manifest 生成 | variant instance、运行配置 | `EpisodeManifest` | seed、pair、机器人、传感器和扰动配置冻结 |
| manifest 校验 | episode manifest | `ValidatedManifest` | 静态 schema、场景可加载、初始公式为 false、导航可达 |
| 可运行性检查 | validated manifest | `RunnableManifest` | dry-run reset、动作空间、相机、碰撞和 termination 正常 |
| 采集 | runnable manifest、script/teleop/policy | `EpisodePackage` | 轨迹完整、事件命中、goal transition 可重放 |
| 数据集发布 | 多个 episode package | `DatasetRelease` | QC 全绿、重复样本/泄漏检查、版本号和索引 |
| 评测 | 冻结 split index、policy | `EvaluationRun` | 每个 manifest exactly once、结果可复现 |
| 汇总 | evaluation run | `BenchmarkReport` | TSR/SCR/RRR、分组置信区间、失败诊断 |

### 27.2 三个核心中间对象

`CompiledSemanticTask` 只描述语义，不绑定某个 USD prim。例如它知道“有两个 fruit role，目标是放到 plate 上”，但不知道苹果的具体路径。

`BoundTaskInstance` 把 role 绑定到场景对象、容器、房间和导航锚点，适合在一个固定场景中反复采样。

`VariantInstance` 在此基础上冻结 L/V/S/F 变体、随机种子、初始状态、扰动时间和 split。它不应在 episode 运行中被隐式修改。

`EpisodeManifest` 是单 episode 的不可变真值配置，也是训练、复现和评测的共同入口。任何改变对象位置、扰动时间、相机参数或 success policy 的操作都应产生新的 manifest hash，而不是覆盖旧记录。

## 28. 数据质量控制（QC）

### 28.1 静态 QC

在启动 IsaacLab 之前完成：

- schema 和版本号校验；
- role binding 是否唯一、类型是否匹配；
- goal graph 是否无环，依赖 goal 是否存在；
- `final_formula` 是否引用已声明 goal；
- L3 的关系是否有可执行 predicate 和观测支持；
- normal/perturb pair 是否共享除变体、扰动字段和扰动 seed 外的配置；
- train/validation/test 是否存在 scene、object、instruction 或 seed 泄漏。

### 28.2 场景 QC

加载场景后检查 `WorldState`：初始 final formula 必须为 false；物体不能悬空、穿模或处于不可抓取姿态；房间和 workstation metadata 必须能定位；厨房到客厅至少有一条可行导航路径；目标盘子的容纳区域和支撑关系必须可计算。导航 dry-run 应记录 map version、路径长度、waypoint 数和失败原因。

### 28.3 Episode QC

逐条轨迹检查：step 是否连续、reset 是否只发生在 episode 开始、动作和 observation 长度是否一致、扰动是否按 manifest 命中、goal 的 SATISFIED/VIOLATED 转移是否与 predicate 重放一致、最终 formula 是否真的连续稳定成立。发现“日志说成功但重放不成立”时，episode 必须标记 invalid，不能仅修 metrics 文件。

### 28.4 Pair QC

normal/perturbed pair 要做结构化 diff：场景 hash、初始对象状态、instruction、机器人初始位姿、传感器配置必须一致；只允许 `disturbance.type`、`trigger`、`perturb_seed` 以及由扰动产生的后续状态不同。pair 中一条无扰动却记录了扰动事件，或两条初始状态不同，都应从配对指标中剔除并报 QC 错误。

## 29. 模型评测最终如何运行和汇总

评测输入应是冻结的 manifest index，而不是临时 Python task。目标形态如下（脚本需要按实施阶段逐步实现，当前仓库尚不保证这些命令已存在）：

```bash
python scripts/home_lh/eval.py \
  --manifest-index configs/home_lh/splits/dynamic_recovery.json \
  --policy pi05 \
  --num-envs 4 \
  --output-folder-name home_lh_v01_pi05_recovery \
  --video-mode all
```

内部可包装现有 `run_evaluation()`、`run_episode()` 和 policy client，但 HOME-LH runner 必须额外注入 integrity monitor、事件记录器和统一 `EpisodePackage` writer。

### 29.1 模型可见与不可见信息

模型可以看到 instruction、RGB/RGB-D、proprioception 和有限历史。模型不能看到 goal graph、stage 名称、goal truth、扰动类型、recovery queue 或 oracle 的 success 标志，否则会把评测答案泄露给策略。若产品场景确实提供结构化任务状态，应另设 observation track，不能与纯视觉/语言 track 混榜。

模型动作统一映射为 base `vx/vy/wz`、双臂连续控制和 gripper 命令；底层控制器、限幅、碰撞保护和仿真步频由环境固定。

### 29.2 Normal/perturbed paired eval

每个 pair 在相同 manifest seed 下运行 normal 和 F1/F2/F3 版本。报告至少包含：

- **TSR**：最终任务成功率，按 episode 计算；
- **SCR**：所有持久目标在 episode 内从未被破坏的比例；
- **RRR**：发生 violation 后最终修复并完成任务的比例。

同时报告 `ΔTSR = TSR_normal - TSR_perturbed`、`ΔSCR`，以及按 L/V/S、扰动类型、任务族和采集模式分组的结果。主榜只放预先注册的 test split；训练和调试 split 单独列出。

### 29.3 单条失败的诊断顺序

出现失败时按以下顺序定位，而不是只看最终 reward：

1. `metrics.json` 的 episode summary 和 terminal reason；
2. `events.jsonl` 中的 grasp/place、disturbance、goal_violated、recovery 事件；
3. goal/stage timeline，确认是未达成、被破坏还是终止条件错误；
4. `navigation_debug/*.json`，检查 map version、旧/新 path hash、replan 和 docking；
5. debug overlay 视频；
6. HDF5 中的 action、末端位姿、夹爪状态和物体状态。

### 29.4 可复现性

每次 `EvaluationRun` 固定并记录 manifest index hash、每个 scene USD hash、policy checkpoint hash、IsaacLab/IsaacSim 版本、随机种子、schema 版本和 renderer/camera 设置。报告中应能从一行 episode ID 反查到完整输入和原始轨迹。

## 30. 建议的任务工具链（目标形态）

后续新增工具建议保持“一个工具一个职责”：

| 工具 | 职责 | 输入 | 输出 |
|---|---|---|---|
| `compile_task.py` | 模板解析、goal graph 编译 | task template | compiled semantic task |
| `inspect_task.py` | 人读检查角色、阶段和变体 | compiled/bound task | terminal/HTML graph view |
| `validate_oracle.py` | reset、导航、predicate、扰动 smoke test | manifest index | QC report |
| `collect.py` | scripted/teleop/policy 采集 | runnable manifests | episode packages |
| `build_dataset.py` | QC、去重、划分和发布 | episode packages | dataset release/index |
| `eval.py` | 冻结 split 上运行 policy | manifest index、checkpoint | evaluation run |
| `summarize.py` | 统计、配对比较和失败索引 | evaluation run | benchmark report |

这些命令是统一入口的设计目标；实施时可以先在现有 `robolab/eval/` 和 examples 外包一层，再逐步把配置和 writer 下沉到正式模块。

## 31. 苹果香蕉任务的完整实践流程

以“把厨房的苹果和香蕉放到客厅的盘子上”为例，任务作者可以按以下顺序工作：

1. **选择场景**：先用 `assets/lyt_scenes/goat_2.usda`，确认厨房、客厅、台面和盘子具有 semantic metadata；缺失时补 scene binding，而不是在任务脚本中硬编码随机 prim 路径。
2. **写 binding**：声明 `apple`、`banana`、`plate` 的 role、房间、workstation、抓取锚点和放置区域。
3. **写 semantic task**：声明四个主要 milestone（苹果/香蕉抓取、分别放盘）和两个 persistent goals（苹果在盘、香蕉在盘），再声明 `final_formula = G2 AND G4 AND final_stable`。
4. **编译和检查**：运行目标形态的 `compile_task.py`、`inspect_task.py`，检查 graph、依赖、阶段和 predicate 是否可解释。
5. **Oracle normal**：先用 scripted runner 完成厨房→客厅导航、苹果放置、香蕉放置，确认所有 goal transition 和最终稳定窗口正确。
6. **Oracle F2**：在苹果放好且稳定后移动苹果或使盘子失效，确认 monitor 记录 `G2 SATISFIED → VIOLATED`，机器人进入 recovery queue 并能重新规划。
7. **扩展 F1/F3**：加入苹果抓空、客厅路径阻断或目标区域暂不可用，分别验证局部重试、replan 和恢复优先级。
8. **采集数据**：先收 scripted/oracle smoke，再收 clean teleoperation，最后收 policy rollout 和 recovery continuation；所有轨迹输出同一 EpisodePackage。
9. **QC 与发布**：运行静态、场景、episode、pair QC，修复 predicate 或场景问题后重新生成 manifest，不手工编辑结果文件。
10. **模型适配**：用 train split 训练/微调 policy；可把 oracle 轨迹用于基础 skill，把 recovery continuation 用于完整性和恢复训练。
11. **冻结评测集**：生成 `dynamic_recovery.json` 等 manifest index，固定 scene、seed、pair 和扰动配置。
12. **运行和汇总**：执行目标形态的 `eval.py`，再用 `summarize.py` 输出 TSR/SCR/RRR、`ΔTSR/ΔSCR`、L/V/S 分组表和失败诊断索引。

## 32. 给任务作者的最终简化工作流

长期目标不是让每个任务作者复制一份 Python、手写动作、手工改场景、再另外实现 success 和扰动，而是：

```text
设计一次 semantic task
  → 绑定一个或多个场景
  → 选择 L/V/S variant recipe
  → 选择 F1/F2/F3 disturbance recipe
  → pipeline 自动编译、校验、采集、评测、汇总
```

人工最需要投入的是任务语义、可观测且可判定的 predicate、场景 role binding、扰动的因果定义和数据 QC 标准；pipeline 应负责变体展开、seed 管理、manifest 冻结、运行编排、日志打包、配对比较和统计报告。这样既保留设计方案要求的长时程完整性，又避免把每个 L/V/S/F 组合维护成一套互相漂移的脚本。
