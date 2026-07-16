# 任务

RoboLab 中的任务把一个场景、语言指令和终止条件绑定在一起。任务本身应当尽量与机器人和环境无关，因此可以放在你自己的仓库中，并通过注册系统加载。

## 任务结构

一个任务通常是一个 Python 文件，其中包含一个 `Task` dataclass。任务假设对应的 USD 场景已经存在。

示例目录结构：

```text
my_tasks/
└── tasks/
    └── my_task.py
```

## 完整示例

```python
# my_tasks/tasks/my_task.py

from dataclasses import dataclass, field

from robolab.tasks import Task
from robolab.tasks.conditionals import (
    object_inside_container,
    time_out,
)
from robolab.tasks.scene_utils import import_scene_and_contact_object_list


scene, contact_object_list = import_scene_and_contact_object_list(
    usd_path="assets/my_scene.usd",
)


@dataclass
class MyTerminations:
    time_out = time_out()
    success = object_inside_container("banana", "bowl")


@dataclass
class MyTask(Task):
    scene = scene
    contact_object_list = contact_object_list
    terminations = MyTerminations()
    instruction = "Put the banana in the bowl."
    episode_length_s = 15.0
    attributes = ["pick_and_place", "fruit"]
```

## `Task` 基类参考

```python
@dataclass
class Task:
    scene: object
    contact_object_list: list[str]
    terminations: object
    instruction: str | dict[str, str]
    episode_length_s: float
    subtasks: list | None = None
    attributes: list[str] = field(default_factory=list)
    task_name: str | None = None
```

## 必填字段

| 字段 | 含义 |
|---|---|
| `contact_object_list` | 需要启用接触传感器和状态跟踪的物体 |
| `scene` | IsaacLab scene 配置 |
| `terminations` | 终止条件集合 |
| `instruction` | 语言指令，支持字符串或多版本字典 |
| `episode_length_s` | episode 最大时长 |

## 可选字段

| 字段 | 含义 |
|---|---|
| `subtasks` | 子任务定义，用于分阶段评估或数据标注 |
| `attributes` | 任务标签，用于注册、筛选和分析 |
| `task_name` | 逻辑任务名，可用于把多个变体归并到同一任务 |

## 导入场景

最常见方式是使用 `import_scene()`：

```python
from robolab.tasks.scene_utils import import_scene

scene = import_scene("assets/my_scene.usd")
```

也可以导入外部绝对路径：

```python
scene = import_scene("/abs/path/to/my_scene.usd")
```

`import_scene()` 会自动：

- 发现刚体和静态物体
- 保留 USD 中的物体初始位姿
- 生成 `RigidObjectCfg` 和 `AssetBaseCfg`
- 为接触物体启用 contact sensor

### 自动生成 `contact_object_list`

```python
from robolab.tasks.scene_utils import import_scene_and_contact_object_list

scene, contact_object_list = import_scene_and_contact_object_list(
    "assets/my_scene.usd"
)
```

这适合快速把一个 USD 场景变成可交互任务原型。

### 手动配置场景

如果需要完全控制，也可以手写 scene 配置：

```python
from isaaclab.scene import InteractiveSceneCfg
from isaaclab.assets import RigidObjectCfg


class MySceneCfg(InteractiveSceneCfg):
    banana = RigidObjectCfg(...)
    bowl = RigidObjectCfg(...)


scene = MySceneCfg(num_envs=1, env_spacing=2.0)
```

## 终止条件

每个任务通常至少需要两个终止条件：

- `time_out`
- `success`

```python
from dataclasses import dataclass
from robolab.tasks.conditionals import time_out, object_inside_container


@dataclass
class MyTerminations:
    time_out = time_out()
    success = object_inside_container("banana", "bowl")
```

条件函数中的参数名必须与 `contact_object_list` 和 scene 中的对象名一致。可用条件函数见下方表格。

## 指令变体

### 单条指令

```python
instruction = "Put the banana in the bowl."
```

### 多种指令版本

```python
instruction = {
    "default": "Put the banana in the bowl.",
    "brief": "Banana into bowl.",
    "detailed": "Pick up the banana and place it inside the bowl.",
}
```

运行时可通过 `--instruction-type` 选择指令版本。解析顺序为：

1. 使用请求的指令类型
2. 如果不存在，回退到 `"default"`
3. 如果仍不存在，使用第一个可用指令

单字符串写法仍然兼容。运行方式见 [运行环境与评测](environment_run.md)。

## 使用 `task_name` 定义任务变体

多个任务文件可以共享同一个逻辑任务名：

```python
@dataclass
class BananaInBowlUniformInitPose10cmTask(Task):
    task_name = "BananaInBowl"
    ...
```

默认情况下，`task_name` 来自类名。显式设置 `task_name` 可以把不同初始位姿、不同随机化范围或不同资产变体归并到同一个任务下，便于日志和分析。

## 子任务定义

子任务是可选的，常用于跟踪任务进度：

```python
from robolab.tasks.subtask import Subtask
from robolab.tasks.conditionals import object_grasped, object_inside_container

subtasks = [
    Subtask(
        name="pick_banana",
        success=object_grasped("banana"),
    ),
    Subtask(
        name="place_banana",
        success=object_inside_container("banana", "bowl"),
    ),
]
```

更多内容见 [子任务](subtask.md)。

## 可用条件函数

| 函数 | 用途 |
|---|---|
| `time_out()` | episode 超时 |
| `object_inside_container(obj, container)` | 物体进入容器 |
| `object_grasped(obj)` | 物体被抓取 |
| `object_in_contact(obj_a, obj_b)` | 两个物体接触 |
| `object_not_in_contact(obj_a, obj_b)` | 两个物体不接触 |
| `object_moved(obj)` | 物体发生移动 |
| `object_at_pose(obj, pose)` | 物体到达指定位姿 |
| `joint_position_reached(...)` | 关节到达目标位置 |

具体可用函数以 `robolab.tasks.conditionals` 中的实现为准。

## 运行时访问任务信息

环境会在运行时暴露任务相关信息：

```python
task_name = env.unwrapped._task_name
task_attributes = env.unwrapped._task_attributes
instruction = env.unwrapped.instruction
```

这些字段会被用于日志、结果分析和数据记录。

## 管理任务库

如果你想维护一个包含多个任务、场景和变体的任务库，请参见 [任务库](task_libraries.md)。

## AI 工作流：任务生成

RoboLab 提供了 `/robolab-taskgen` 工作流，用于根据自然语言描述生成任务草稿。

## 注册并运行

任务写好后，需要先注册成环境，再运行评测：

- [环境注册](environment_registration.md)
- [运行环境与评测](environment_run.md)
