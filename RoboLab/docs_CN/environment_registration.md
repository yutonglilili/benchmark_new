# 环境注册

本指南说明如何把 RoboLab 任务注册成可运行的 Gymnasium 环境，并为它们指定机器人、观测、动作空间和仿真设置。通常你不需要修改 RoboLab 源码；只需要在自己的项目中写一个注册文件即可。

## 什么时候需要自定义注册

当你需要以下能力时，应当写自己的注册逻辑：

- 使用不同机器人
- 使用不同动作空间
- 使用自定义观测
- 使用不同光照、背景或仿真参数
- 将自己的任务库注册成可运行环境

如果你使用 DROID joint-position 评测，RoboLab 已经提供了现成注册配置。

## 第一步：定义观测配置

DROID 用户可以直接导入预生成的图像观测和本体观测配置：

```python
from robolab.robots.droid.observation_cfg import (
    image_obs_cfg,
    proprio_obs_cfg,
)
```

RoboLab 还提供了一组常用相机预设：

```python
from robolab.robots.droid.camera_presets import (
    WRIST,
    WRIST_LEFT,
    WRIST_RIGHT,
    WRIST_LEFT_RIGHT,
    WRIST_LEFT_RIGHT_HEAD,
    LEFT_RIGHT,
)
```

| 预设 | 含义 |
|---|---|
| `WRIST` | 单腕部相机 |
| `WRIST_LEFT` | 腕部 + 左侧相机 |
| `WRIST_RIGHT` | 腕部 + 右侧相机 |
| `WRIST_LEFT_RIGHT` | 腕部 + 左右相机 |
| `WRIST_LEFT_RIGHT_HEAD` | 腕部 + 左右 + 头部相机 |
| `LEFT_RIGHT` | 左右相机 |

视口相机通常单独附加，不一定作为 policy 输入。

如果需要不同观测，可以定义自己的 `ImageObsCfg`：

```python
from robolab.robots.droid.observation_cfg import ImageObsCfg

my_image_obs_cfg = ImageObsCfg(
    cameras={
        "wrist": WRIST,
        "left": LEFT_RIGHT["left"],
    },
    concatenate_images=False,
)
```

相机名会从配置映射到观测字典中的 key。你可以混合使用内置相机预设和自定义相机配置。

只有在你需要改变相机挂载、分辨率、视角、观测 key 或图像拼接方式时，才需要手写 `ImageObsCfg`。

## 第二步：编写注册函数

在你的项目中创建一个注册文件，例如：

```python
# my_policy/register_envs.py

from pathlib import Path

from robolab.robots.droid import (
    DROID_JOINT_POSITION_ACTION_CFG,
    DROID_ROBOT_CFG,
)
from robolab.robots.droid.observation_cfg import image_obs_cfg, proprio_obs_cfg
from robolab.tasks.utils import auto_discover_and_create_cfgs


def register_my_envs():
    task_root = Path(__file__).parent / "tasks"

    auto_discover_and_create_cfgs(
        tasks=[task_root],
        robot_cfg=DROID_ROBOT_CFG,
        action_cfg=DROID_JOINT_POSITION_ACTION_CFG,
        image_obs_cfg=image_obs_cfg,
        proprio_obs_cfg=proprio_obs_cfg,
        env_postfix="DROIDJointPosition",
        add_tags=["my_policy"],
    )
```

然后在运行 policy 前调用：

```python
from my_policy.register_envs import register_my_envs

register_my_envs()
```

## 第三步：验证注册结果

```python
from robolab.utils.env_utils import print_env_table

print_env_table()
```

这会列出已注册环境、任务名、标签和配置类。

也可以运行测试：

```bash
pytest tests/test_env_registration.py
```

## 注册自定义任务

### 注册单个任务文件

你可以把任务文件路径直接传给 `tasks`：

```python
auto_discover_and_create_cfgs(
    tasks=["/path/to/my_task.py"],
    robot_cfg=DROID_ROBOT_CFG,
    action_cfg=DROID_JOINT_POSITION_ACTION_CFG,
    image_obs_cfg=image_obs_cfg,
    proprio_obs_cfg=proprio_obs_cfg,
    env_postfix="DROIDJointPosition",
)
```

### 自动发现目录中的任务

```python
auto_discover_and_create_cfgs(
    tasks=[Path("/path/to/my_tasks")],
    robot_cfg=DROID_ROBOT_CFG,
    action_cfg=DROID_JOINT_POSITION_ACTION_CFG,
    image_obs_cfg=image_obs_cfg,
    proprio_obs_cfg=proprio_obs_cfg,
    env_postfix="DROIDJointPosition",
)
```

你也可以多次调用 `auto_discover_and_create_cfgs`，同时注册 benchmark 任务和自己的任务。建议用 `env_postfix` 或 `add_tags` 区分不同实验设置。

## 示例注册文件

RoboLab 仓库中包含一些示例注册文件：

- DROID joint-position 环境注册
- 不同相机观测组合的注册
- benchmark 任务批量注册

这些文件可以作为自定义项目的模板。

## API 参考

### 命名约定

| 名称 | 含义 |
|---|---|
| Task Name | 任务的逻辑名称，通常来自 `Task.task_name` 或类名 |
| Environment Name | Gymnasium 中注册的环境 id |
| Config Class Name | 自动生成的环境配置类名 |
| Tag | 用于查询和筛选环境的标签 |

### 环境名公式

```text
<TaskName>-<EnvPostfix>-v0
```

例如：

```text
BananaInBowl-DROIDJointPosition-v0
```

同一个 Task Name 可以对应多个 Environment Name：

```text
BananaInBowl
├── BananaInBowl-DROIDJointPosition-v0
├── BananaInBowl-DROIDDeltaPose-v0
└── BananaInBowl-FrankaJointPosition-v0
```

### 查询环境

```python
from robolab.utils.env_utils import get_envs

# 查询所有环境
envs = get_envs()

# 按标签查询
envs = get_envs(tags=["droid"])

# 按任务名查询
envs = get_envs(task_name="BananaInBowl")
```

常用辅助函数还包括：

```python
from robolab.utils.env_utils import (
    get_envs,
    print_env_table,
)
```

### 标签

RoboLab 会自动为环境添加 `all` 标签，并把任务属性也作为标签加入。你还可以通过 `add_tags` 添加自定义标签：

```python
auto_discover_and_create_cfgs(
    tasks=[task_root],
    robot_cfg=DROID_ROBOT_CFG,
    action_cfg=DROID_JOINT_POSITION_ACTION_CFG,
    image_obs_cfg=image_obs_cfg,
    proprio_obs_cfg=proprio_obs_cfg,
    env_postfix="DROIDJointPosition",
    add_tags=["my_policy", "debug"],
)
```

### 配置选项

常见 policy 相关参数：

- `robot_cfg`
- `action_cfg`
- `image_obs_cfg`
- `proprio_obs_cfg`
- `env_postfix`
- `add_tags`

常见场景相关参数：

- 任务文件或任务目录
- 光照配置
- 背景配置
- 仿真 dt
- episode 长度
- 相机配置

## 下一步

- [运行环境与评测](environment_run.md)
- [管理任务库](task_libraries.md)
