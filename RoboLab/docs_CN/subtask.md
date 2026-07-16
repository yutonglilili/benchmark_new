# RoboLab 子任务系统：完整指南

本指南完整说明 RoboLab 中子任务的定义方式，覆盖所有支持的格式、逻辑模式和典型用例。

## 目录

1. [概览](#概览)
2. [子任务定义](#子任务定义)
3. [Subtask Dataclass](#subtask-dataclass)
4. [条件格式](#条件格式)
5. [逻辑模式](#逻辑模式)
6. [组合函数](#组合函数)
7. [顺序子任务](#顺序子任务)
8. [评分系统](#评分系统)
9. [子任务数量与难度评分](#子任务数量与难度评分)

---

## 概览

RoboLab 使用分层状态机架构来管理复杂操作任务，尤其是涉及多个物体和顺序执行阶段的任务。

## 子任务定义

子任务被定义为一组 subtask group 的列表。每个 subtask group 可以处理并行子任务检查，以及 `"all"`、`"any"`、`"choose"` 这类组合任务。当前子任务组必须完成后，状态机才会进入下一个子任务阶段。

<p align="center">
  <img src="images/subtask_state_machine.png" alt="Subtask State Machine Diagram" width="300px">
</p>

### 关键组件

```text
Subtask(conditions, logical, score, K)  ← Subtask dataclass
    ↓
SubtaskStateMachine  ← 管理顺序子任务
    ↓
ConditionalsStateMachine  ← 管理并行条件
    ↓
带回归检查的并行执行
```

## Subtask Dataclass

`Subtask` dataclass 是定义任务条件的核心构件。每个 subtask 必须完成后，才能进入下一个 subtask。

```python
from robolab.core.task.subtask import Subtask

@dataclass
class Subtask:
    """Self-documenting container for a group of parallel conditions."""
    conditions: Union[Callable, list, set, dict]
    score: float = 1.0
    logical: Literal["all", "any", "choose"] = "all"
    K: Optional[int] = None  # Required when logical="choose"
    name: str = "unnamed_subtask"
```

## 条件格式

`conditions` 参数支持多种便捷格式，但在加载时都会被统一成内部格式。

### 格式 1：单个 Callable（原子子任务）

**用例**：检查单个条件。

```python
from functools import partial
from robolab.core.task.subtask import Subtask
from robolab.core.task.conditionals import object_grabbed
Subtask(
    conditions=partial(object_grabbed, object='banana'),
    name="grab_banana"
)
```

**内部结构**：`{"conditions": [(func, 1.0)]}`

---

### 格式 2：Callable 列表

**用例**：多个条件作为独立 group，每个 group 分数相同。

```python
Subtask(
    conditions=[
        partial(object_grabbed, object='banana'),
        partial(object_grabbed, object='rubiks_cube')
    ],
    logical="any",  # 抓起任意一个物体即可
    name="grab_any_object"
)
```

**内部结构**：每个 callable 变成一个独立 group，分数相同。

```python
{
    "group1": [(func1, 0.5)],
    "group2": [(func2, 0.5)]
}
```

---

### 格式 3：Tuple 列表（Callable, Score）

**用例**：多个条件具有自定义分数权重。

```python
Subtask(
    conditions=[
        (partial(object_grabbed, object='banana'), 0.3),
        (partial(object_in_container, object='banana', container='bowl'), 0.7)
    ],
    logical="all",
    name="weighted_conditions"
)
```

**内部结构**：每个 tuple 变成独立 group。

```python
{
    "group1": [(func1, 1.0)],  # group 内部分数会归一化
    "group2": [(func2, 1.0)]
}
```

---

### 格式 4：Callable 集合

**用例**：与 list 类似，但语义上不关心顺序。

```python
Subtask(
    conditions={
        partial(object_grabbed, object='banana'),
        partial(object_grabbed, object='rubiks_cube')
    },
    logical="any",
    name="grab_any_set"
)
```

**注意**：内部会转换为 list，顺序可能变化。

---

### 格式 5：Tuple 集合（Callable, Score）

**用例**：多个带分数的条件，且不关心顺序。

```python
Subtask(
    conditions={
        (partial(object_grabbed, object='banana'), 0.5),
        (partial(object_grabbed, object='rubiks_cube'), 0.5)
    },
    logical="any",
    name="weighted_set"
)
```

---

### 格式 6：Dict，值为单个 Callable

**用例**：显式命名 group，每个 group 一个条件。

```python
Subtask(
    conditions={
        "banana": partial(object_grabbed, object='banana'),
        "cube": partial(object_grabbed, object='rubiks_cube')
    },
    logical="all",  # 两个都必须被抓起
    name="grab_both_explicit"
)
```

**内部结构**：

```python
{
    "banana": [(func1, 1.0)],
    "cube": [(func2, 1.0)]
}
```

---

### 格式 7：Dict，值为 Callable 列表

**用例**：每个 group 内有多个顺序条件，分数相同。

**这是复杂多步骤任务最常用的格式。**

```python
Subtask(
    conditions={
        "banana": [
            partial(object_grabbed, object='banana'),
            partial(object_above_bottom, object='banana', reference_object='bowl'),
            partial(object_dropped, object='banana'),
            partial(object_in_container, object='banana', container='bowl')
        ],
        "cube": [
            partial(object_grabbed, object='rubiks_cube'),
            partial(object_above_bottom, object='rubiks_cube', reference_object='bowl'),
            partial(object_dropped, object='rubiks_cube'),
            partial(object_in_container, object='rubiks_cube', container='bowl')
        ]
    },
    logical="all",  # banana 和 cube 都必须完成全部步骤
    name="pick_and_place_both"
)
```

**内部结构**：每个 callable 在其 group 内获得相同分数。

```python
{
    "banana": [(func1, 0.25), (func2, 0.25), (func3, 0.25), (func4, 0.25)],
    "cube": [(func1, 0.25), (func2, 0.25), (func3, 0.25), (func4, 0.25)]
}
```

**关键特性**：每个 group 内的条件会按顺序检查，并带有回归检查。

---

### 格式 8：Dict，值为 Tuple 列表（Callable, Score）

**用例**：完全控制 group、顺序和分数。

**这是最灵活的格式。**

```python
Subtask(
    conditions={
        "banana": [
            (partial(object_grabbed, object='banana'), 0.1),
            (partial(object_above_bottom, object='banana', reference_object='bowl'), 0.2),
            (partial(object_dropped, object='banana'), 0.3),
            (partial(object_in_container, object='banana', container='bowl'), 0.4)
        ],
        "cube": [
            (partial(object_grabbed, object='rubiks_cube'), 0.25),
            (partial(object_above_bottom, object='rubiks_cube', reference_object='bowl'), 0.25),
            (partial(object_dropped, object='rubiks_cube'), 0.25),
            (partial(object_in_container, object='rubiks_cube', container='bowl'), 0.25)
        ]
    },
    logical="all",
    name="fully_weighted"
)
```

**注意**：每个 group 内的分数会归一化，使总和为 1.0。

---

### 格式 9：Dict，值为 Callable 集合

**用例**：每个 group 中的顺序条件不关心书写顺序。

```python
Subtask(
    conditions={
        "banana": {
            partial(object_grabbed, object='banana'),
            partial(object_in_container, object='banana', container='bowl')
        },
        "cube": {
            partial(object_grabbed, object='rubiks_cube'),
            partial(object_in_container, object='rubiks_cube', container='bowl')
        }
    },
    logical="any",  # banana 或 cube 任意一个完成即可
    name="pick_and_place_any"
)
```

**注意**：内部会转换为 list。

---

## 逻辑模式

`logical` 参数决定 subtask group 在什么情况下被视为完成。

### 模式 1：`"all"`（默认）

**语义**：所有 group 都必须完成全部条件。

**进度跟踪：**

```text
Completed: 0/2 groups, Score: 0.00
  rubiks_cube: 0/4 conditions (0% complete)
  banana: 0/4 conditions (0% complete)

Completed: 0/2 groups, Score: 0.375
  rubiks_cube: 0/4 conditions (0% complete)
  banana: 3/4 conditions (75% complete)

Completed: 1/2 groups, Score: 0.75
  rubiks_cube: 2/4 conditions (50% complete)
  banana: 4/4 conditions (100% complete) ✓

Completed: 2/2 groups, Score: 1.0 ✓
  rubiks_cube: 4/4 conditions (100% complete) ✓
  banana: 4/4 conditions (100% complete) ✓
```

---

### 模式 2：`"any"`

**语义**：任意一个 group 完成全部条件即成功。

**进度跟踪：**

```text
Completed: 0/3 groups, Score: 0.00
  red_block: 0/4 conditions (0% complete)
  blue_block: 0/4 conditions (0% complete)
  green_block: 0/4 conditions (0% complete)

Completed: 0/3 groups, Score: 0.50
  red_block: 0/4 conditions (0% complete)
  blue_block: 2/4 conditions (50% complete)
  green_block: 0/4 conditions (0% complete)

Completed: 1/3 groups, Score: 1.0 ✓ (blue_block completed)
  red_block: 0/4 conditions (0% complete)
  blue_block: 4/4 conditions (100% complete) ✓
  green_block: 1/4 conditions (25% complete)
```

---

### 模式 3：`"choose"`

**语义**：恰好 K 个 group 完成全部条件时成功。

**重要**：使用 `logical="choose"` 时必须提供 `K` 参数。

**进度跟踪：**

```text
Completed: 0/5 groups, Score: 0.30, Need K=2
  banana_01: 0/4 conditions (0% complete)
  banana_02: 3/4 conditions (75% complete)
  banana_03: 1/4 conditions (25% complete)
  banana_04: 0/4 conditions (0% complete)
  banana_05: 2/4 conditions (50% complete)
  Top 2: [0.75, 0.50] → avg = 0.625

Completed: 1/5 groups, Score: 0.75, Need K=2
  banana_01: 0/4 conditions (0% complete)
  banana_02: 4/4 conditions (100% complete) ✓
  banana_03: 1/4 conditions (25% complete)
  banana_04: 0/4 conditions (0% complete)
  banana_05: 2/4 conditions (50% complete)
  Top 2: [1.0, 0.50] → avg = 0.75

Completed: 2/5 groups, Score: 1.0 ✓ (K=2 reached!)
  banana_01: 0/4 conditions (0% complete)
  banana_02: 4/4 conditions (100% complete) ✓
  banana_03: 1/4 conditions (25% complete)
  banana_04: 0/4 conditions (0% complete)
  banana_05: 4/4 conditions (100% complete) ✓
  Top 2: [1.0, 1.0] → avg = 1.0
```

---

## 组合函数

组合函数会自动展开为多个原子子任务，为常见任务模式提供快捷写法。

### `pick_and_place()`

`pick_and_place()` 是一个组合函数，会创建完整的 pick-and-place 序列。

**签名：**

```python
@composite
def pick_and_place(
    object: str | list[str],
    container: str,
    logical: Literal["all", "any", "choose"] = "all",
    K: Optional[int] = None,
    score: float = 1.0
) -> Subtask:
```

**返回值**：具有以下结构的 `Subtask` dataclass。

```python
{
    "object1": [
        (partial(object_grabbed, object='object1'), 0.25),
        (partial(object_above_bottom, object='object1', reference_object='container'), 0.25),
        (partial(object_dropped, object='object1'), 0.25),
        (partial(object_in_container, object='object1', container='container'), 0.25)
    ],
    "object2": [
        # ... object2 的相同序列
    ]
}
```

**示例：**

```python
from robolab.core.task.conditionals import pick_and_place

# 示例 1：两个物体都必须放入
subtasks = [
    pick_and_place(
        object=["rubiks_cube", "banana"],
        container="bowl",
        logical="all",
        score=1.0
    )
]

# 示例 2：任意一个物体完成即可
subtasks = [
    pick_and_place(
        object=["red_block", "blue_block", "green_block"],
        container="bin",
        logical="any",
        score=0.5
    )
]

# 示例 3：3 个物体中恰好 2 个
subtasks = [
    pick_and_place(
        object=["banana_01", "banana_02", "banana_03"],
        container="bowl",
        logical="choose",
        K=2,
        score=1.0
    )
]
```

**注意**：不要把 `pick_and_place()` 用作 termination condition，应改用 `object_placed_in_container`。termination 只检查最终状态，而 subtask 会跟踪中间进度。

---

## 顺序子任务

可以把多个 `Subtask` 对象串联起来创建多阶段任务。每个阶段必须完成后，下一个阶段才会开始。

### 基本顺序示例

```python
subtasks = [
    # 阶段 1：
    Subtask(...),
    # 阶段 2：
    Subtask(...)
]
```

### 混合逻辑模式

```python
subtasks = [
    # 阶段 1：任意拿起一个 block，完成后才能进入下一阶段
    pick_and_place(
        object=["red_block", "blue_block"],
        container="bowl",
        logical="any",
        score=0.3
    ),

    # 阶段 2：两个水果都必须放入
    pick_and_place(
        object=["banana", "apple"],
        container="bowl",
        logical="all",
        score=0.4
    ),
]
```

**进度跟踪：**

```text
Overall Progress: 0/2 stages complete (0%)
Current Stage 1: logical='any', score=0.3
  red_block: 2/4 (50%)
  blue_block: 0/4 (0%)

Overall Progress: 1/2 stages complete (50%)
Current Stage 2: logical='all', score=0.4
  banana: 0/4 (0%)
  apple: 0/4 (0%)

Overall Progress: 2/2 stages complete (100%) ✓
```

---

## 评分系统

### 分数归一化

**每个 group 内部**：条件分数是相对权重，会被归一化到总和为 1.0。

```python
# 归一化前
conditions = {
    "banana": [
        (func1, 0.1),
        (func2, 0.2),
        (func3, 0.3)
    ]
}
# 总和：0.6

# 归一化后（自动）
conditions = {
    "banana": [
        (func1, 0.167),  # 0.1 / 0.6
        (func2, 0.333),  # 0.2 / 0.6
        (func3, 0.500)   # 0.3 / 0.6
    ]
}
# 总和：1.0
```

**多个 subtask 之间**：subtask 的分数也是相对权重，会被归一化到 1。

```python
subtasks = [
    Subtask(..., score=0.2),  # 总任务的 20%
    Subtask(..., score=0.5),  # 总任务的 50%
    Subtask(..., score=0.3)   # 总任务的 30%
]
# 这些值不需要加起来等于 1.0，但会定义相对权重
```

### 一个物体组的子任务状态跟踪可视化示例

下面是 `RubiksCubeBananaTaskHomeOffice_0` 的日志片段，展示了系统如何跟踪 banana 和 rubiks_cube 在四步 pick-and-place 中的当前进度。原始输出保留英文状态名，便于和程序日志直接对应。

```text
Running RubiksCubeBananaTaskHomeOffice_0: 'put the cube and banana in the bowl'

...
Current Object Progress: {'rubiks_cube': 0, 'banana': 1}
Objects and their current subtasks:
  rubiks_cube (step 0/4):
     0. ❌ object_grabbed(object=rubiks_cube) <-- CURRENT
     1. ❌ object_above_bottom_surface(object=rubiks_cube, surface=bowl) (pending)
     2. ❌ object_dropped(object=rubiks_cube) (pending)
     3. ❌ object_in_container(object=rubiks_cube, container=bowl, tolerance=0.05) (pending)
  banana (step 1/4):
     0. ✅ object_grabbed(object=banana) (completed)
     1. ❌ object_above_bottom_surface(object=banana, surface=bowl) <-- CURRENT
     2. ❌ object_dropped(object=banana) (pending)
     3. ❌ object_in_container(object=banana, container=bowl, tolerance=0.05) (pending)
...

Current Object Progress: {'rubiks_cube': 4, 'banana': 4}
Objects and their current subtasks:
  rubiks_cube (step 4/4):
     0. ✅ object_grabbed(object=rubiks_cube) (completed)
     1. ✅ object_above_bottom_surface(object=rubiks_cube, surface=bowl) (completed)
     2. ✅ object_dropped(object=rubiks_cube) (completed)
     3. ✅ object_in_container(object=rubiks_cube, container=bowl, tolerance=0.05) (completed)
  banana (step 4/4):
     0. ✅ object_grabbed(object=banana) (completed)
     1. ✅ object_above_bottom_surface(object=banana, surface=bowl) (completed)
     2. ✅ object_dropped(object=banana) (completed)
     3. ✅ object_in_container(object=banana, container=bowl, tolerance=0.05) (completed)
```

---

## 子任务数量与难度评分

系统会根据任务的子任务结构和属性，自动为任务分配 **difficulty score** 和 **difficulty label**。该评分是确定性的，直接由任务定义计算得到，不需要人工标注。

### 子任务数量（`num_subtasks`）

`num_subtasks` 指标统计机器人必须执行的不同操作动作数量，并考虑 subtask 的 `logical` 模式：

| 逻辑模式 | 子任务数量 |
|:--|:--|
| `"all"` | object group 数量，每个 group 都必须完成 |
| `"any"` | 1，只需要一个 group 完成 |
| `"choose"` | K，恰好 K 个 group 必须完成 |

总数会在任务的所有顺序阶段上求和。例如，一个任务有两个顺序阶段：第一阶段要求 2 个物体 `"all"`，第二阶段要求 3 个物体中 `"any"` 一个，则总子任务数为 `2 + 1 = 3`。

实现见 `robolab/core/task/subtask_utils.py` 中的 `count_subtasks()`。

### 难度分数

难度分数结合了操作数量和技能复杂度：

```text
difficulty_score = num_subtasks + max(skill_weight)
```

其中 `max(skill_weight)` 是任务属性中最高的权重。技能权重如下：

| 权重 | 属性 |
|:--|:--|
| 0 | color, semantics, size, conjunction, vague |
| +1 | spatial |
| +2 | counting, sorting, stacking, affordance |
| +3 | reorientation |

### 难度标签

标签根据固定阈值分配：

| 标签 | 分数范围 |
|:--|:--|
| **simple** | score <= 2 |
| **moderate** | score 3-4 |
| **complex** | score >= 5 |

### 示例

| 任务 | 子任务数 | 最大技能权重 | 分数 | 标签 |
|:--|:--|:--|:--|:--|
| `RubiksCubeTask`，1 个 pick-and-place，无特殊属性 | 1 | 0 | 1 | simple |
| `BowlStackingLeftOnRightTask`，1 个子任务，spatial | 1 | 1 | 2 | simple |
| `Stack3RubiksCubeTask`，2 个子任务，stacking | 2 | 2 | 4 | moderate |
| `BlockStackingSpecifiedOrderTask`，3 个子任务，stacking+color | 3 | 2 | 5 | complex |
| `ReorientAllMugsTask`，4 个子任务，reorientation | 4 | 3 | 7 | complex |

### 实现

评分常量和函数位于 `robolab/core/task/subtask_utils.py`：

- `SKILL_WEIGHTS`：属性到权重的映射
- `DIFFICULTY_THRESHOLDS`：`(simple_max, moderate_max)` 元组
- `compute_difficulty_score(num_subtasks, attributes)`：返回 `(score, label)`

元数据流水线 `robolab/tasks/_utils/load_task_info.py` 会自动为每个任务填充 `num_subtasks`、`difficulty_score` 和 `difficulty_label`。可以用以下命令查看汇总统计：

```bash
python robolab/tasks/_utils/compute_task_statistics.py --difficulty
python robolab/tasks/_utils/compute_task_statistics.py --difficulty -v  # 完整任务列表
```
