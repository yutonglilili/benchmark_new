# 机器人

RoboLab 使用 IsaacLab 的 `ArticulationCfg` 来定义机器人。详情请参考 IsaacLab 关于机器人的文档。机器人配置会在 RoboLab 的 [environment registration](environment_registration.md) 中作为 `robot_cfg` 传入。

## 内置机器人配置

| 配置 | 文件 | USD 资产 | 夹爪 | 备注 |
|--------|------|-----------|---------|-------|
| `DroidCfg` | `robolab/robots/droid.py` | Franka + Robotiq 2F-85 | Robotiq binary | 高 PD gains (400/80)，挂载 wrist camera，禁用重力 |
| `FrankaCfg` | `robolab/robots/franka.py` | Franka Panda | Panda fingers | 标准 PD gains (80/4)，用于 EE 的 frame transformers |
| `FrankaCfg`（高 PD） | `robolab/robots/franka_high_pd.py` | Franka Panda | Panda fingers | 高 PD gains (400/80)，禁用重力 |

每个机器人文件还定义：

- **Action configs** — Joint position、IK 或 relative IK action spaces
- **Proprioception observations** — 关节位置、夹爪状态、EE pose
- **Contact gripper** — 用于夹爪手指接触检测的 prim paths

## 使用内置机器人

导入机器人配置，并在注册函数中作为 `robot_cfg` 传入（完整示例见 [Environment Registration](environment_registration.md#step-2-write-a-registration-function)）：

```python
from robolab.robots.droid import DroidCfg, DroidJointPositionActionCfg, contact_gripper

# Inside your register_envs() function:
auto_discover_and_create_cfgs(
    robot_cfg=DroidCfg,
    actions_cfg=DroidJointPositionActionCfg(),
    contact_gripper=contact_gripper,
    # ... other registration kwargs
)
```

## 定义自定义机器人

> [!NOTE]
> **在 RoboLab 中创建新机器人与在 IsaacLab 中创建机器人完全相同。**
> 你可以直接迁移任何 IsaacLab 机器人配置（包括所有内置配置，以及你为 IsaacLab 定义的自定义资产），也可以根据 IsaacLab 的 [asset configuration](https://isaac-sim.github.io/IsaacLab/main/source/how-to/write_articulation_cfg.html) 和 [robot configuration](https://docs.nvidia.com/learning/physical-ai/getting-started-with-isaac-lab/latest/train-your-second-robot-with-isaac-lab/02-robot-configuration-in-isaac-lab.html) 教程，从零创建新的 `ArticulationCfg`/`@configclass` 机器人。
>
> 除了在 configclass 中拥有一个类型为 `ArticulationCfg` 的 `robot` 字段之外，RoboLab 对机器人定义没有额外要求。
>
> **如果它能在 IsaacLab 中工作，就能在 RoboLab 中工作（再加上[一个小补充](#Contact-Gripper)）！**


RoboLab 的机器人配置是一个 `@configclass`，其中包含一个 `robot` 字段（一个 `ArticulationCfg`），并可选包含 sensor 字段（例如相机）。它可以放在你自己的仓库中，不要求添加到 RoboLab 包里。


IsaacLab 为许多机器人提供 USD 资产和预构建配置。你可以使用其中任意一种。关于如何编写 `ArticulationCfg`（spawn settings、initial state、actuators 等），请参考 IsaacLab 文档：

- [Writing an Asset Configuration](https://isaac-sim.github.io/IsaacLab/main/source/how-to/write_articulation_cfg.html) — 如何使用 USD 资产、rigid body 属性和 actuators 定义 `ArticulationCfg`
- [Interacting with an Articulation](https://isaac-sim.github.io/IsaacLab/main/source/tutorials/01_assets/run_articulation.html) — 在仿真中生成并控制 articulated robots
- [Robot Configuration in IsaacLab](https://docs.nvidia.com/learning/physical-ai/getting-started-with-isaac-lab/latest/train-your-second-robot-with-isaac-lab/02-robot-configuration-in-isaac-lab.html) — 配置新机器人的端到端教程

RoboLab 专用 wrapper 是一个 `@configclass`，它将 `ArticulationCfg` 暴露为 `robot` 字段：

```python
# my_repo/my_robot.py

from isaaclab.utils import configclass
from isaaclab.assets import ArticulationCfg


@configclass
class MyRobotCfg:
    robot = ArticulationCfg(
        # See IsaacLab docs for full ArticulationCfg reference:
        # spawn, init_state, actuators, rigid_props, articulation_props, etc.
        ...
    )
```

该字段**必须**命名为 `robot`，并使用 `prim_path="{ENV_REGEX_NS}/robot"` 以兼容多环境。

### 为机器人添加腕部相机

机器人挂载相机（例如 wrist cameras）定义为 robot config 上的字段。相机的 `prim_path` 必须位于**机器人 USD 层级之下** — 详情见 [Cameras](camera.md)。

```python
from isaaclab.sensors import TiledCameraCfg

@configclass
class MyRobotCfg:
    robot = ArticulationCfg(...)

    wrist_cam = TiledCameraCfg(
        prim_path="{ENV_REGEX_NS}/robot/ee_link/wrist_cam",
        height=720, width=1280,
        data_types=["rgb"],
        spawn=sim_utils.PinholeCameraCfg(
            focal_length=2.8,
            focus_distance=28.0,
            horizontal_aperture=5.376,
            vertical_aperture=3.024,
        ),
        offset=TiledCameraCfg.OffsetCfg(
            pos=(0.01, -0.03, -0.07),
            rot=(-0.42, 0.57, 0.58, -0.41),
            convention="opengl",
        ),
    )
```

### 定义动作和 proprioception

你还需要定义与机器人关节匹配的 action config 和 proprioception observations。请参考内置示例：

- **Joint position actions:** `DroidJointPositionActionCfg` 位于 `robolab/robots/droid.py`
- **IK actions:** `FrankaIKActionCfg` / `FrankaRelIKActionCfg` 位于 `robolab/robots/franka_definitions.py`
- **Proprioception:** `ProprioceptionObservationCfg` 位于 `robolab/robots/droid.py`

### Contact Gripper

对于 RoboLab，你必须定义夹爪接触 prim paths。这会标记哪些 grippers 与物体“接触”。

```python
contact_gripper = {"gripper": "{ENV_REGEX_NS}/robot/my_gripper/.*finger"}
```

在注册 kwargs 中以 `contact_gripper=contact_gripper` 传入。

## 另见

- [Cameras](camera.md) — 相机放置（场景相机和机器人挂载相机）
- [Environment Registration](environment_registration.md) — 将机器人、相机、观测和动作接入环境
