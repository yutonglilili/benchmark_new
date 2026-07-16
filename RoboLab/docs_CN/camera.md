# 相机

RoboLab 支持两类相机：**场景相机**（固定在世界中）和**机器人挂载相机**（安装在机器人上，例如 wrist cameras）。两者都使用 IsaacLab 的 `TiledCameraCfg`，并作为 config classes 传入 [environment registration](environment_registration.md)。

## 场景相机

场景相机是固定位置相机，定义为独立的 `@configclass` 对象。它们独立于机器人，从静态视角观察场景。这些配置可以放在你自己的仓库中。

```python
# my_repo/cameras.py

import isaaclab.sim as sim_utils
from isaaclab.sensors import TiledCameraCfg
from isaaclab.utils import configclass


@configclass
class MyExternalCameraCfg:
    over_shoulder_left_camera = TiledCameraCfg(
        prim_path="{ENV_REGEX_NS}/over_shoulder_left_camera",
        height=720,
        width=1280,
        data_types=["rgb"],
        spawn=sim_utils.PinholeCameraCfg(
            focal_length=2.1,
            focus_distance=28.0,
            horizontal_aperture=5.376,
            vertical_aperture=3.024,
        ),
        offset=TiledCameraCfg.OffsetCfg(
            pos=(0.05, 0.57, 0.66),
            rot=(-0.393, -0.195, 0.399, 0.805),
            convention="opengl",
        ),
    )
```

关键字段：

| 字段 | 描述 |
|-------|-------------|
| `prim_path` | 场景路径；为支持多环境，使用 `{ENV_REGEX_NS}/<camera_name>` |
| `height` / `width` | 图像分辨率，单位为像素 |
| `data_types` | 要采集的数据类型列表（例如 `["rgb"]`、`["rgb", "depth"]`） |
| `spawn` | 相机模型 — 带有焦距、孔径等参数的 `PinholeCameraCfg` |
| `offset` | 相机 pose：`pos` (x, y, z)、`rot`（四元数 w, x, y, z）和 `convention`（`"opengl"` 或 `"ros"`） |

### 内置场景相机

RoboLab 在 `robolab/variations/camera.py` 中提供多个场景相机预设：

| 配置 | 属性名 | 描述 |
|--------|---------------|-------------|
| `OverShoulderLeftCameraCfg` | `over_shoulder_left_camera` | 左侧越肩视角 |
| `OverShoulderRightCameraCfg` | `over_shoulder_right_camera` | 右侧越肩视角 |
| `HeadCameraCfg` | `head_camera` | 正面俯视视角（操作者视角） |
| `EgocentricWideAngleCameraCfg` | `egocentric_wide_angle_camera` | 广角正面视角 |
| `EgocentricMirroredCameraCfg` | `egocentric_mirrored_camera` | 正面镜像视角（480×864） |
| `EgocentricMirroredWideAngleCameraCfg` | `egocentric_mirrored_wide_angle_camera` | 广角正面镜像视角 |
| `EgocentricMirroredWideAngleHighCameraCfg` | `egocentric_mirrored_wide_angle_high_camera` | 高角度正面镜像视角 |

### 将场景相机传给注册函数

在注册函数中，场景相机会以 `camera_cfg`（单个 config 或列表）的形式传入（完整示例见 [Environment Registration](environment_registration.md#step-2-write-a-registration-function)）：

```python
from robolab.variations.camera import OverShoulderLeftCameraCfg, EgocentricMirroredCameraCfg

# Inside your register_envs() function:
auto_discover_and_create_cfgs(
    camera_cfg=[OverShoulderLeftCameraCfg, EgocentricMirroredCameraCfg],
    # ... other registration kwargs
)
```

## 机器人挂载相机

机器人挂载相机（例如 wrist cameras、head cameras）会在执行过程中随机器人一起移动。它们不是独立 config class，而是定义为**机器人配置**上的字段。

> **重要：** 机器人挂载相机的 `prim_path` 必须位于 USD 场景中机器人的 prim 层级之下。这能保证相机刚性地跟随它所挂载的机器人 link 移动。

例如，内置 `DroidCfg` 定义了一个 wrist camera：

```python
@configclass
class DroidCfg:
    robot = ArticulationCfg(...)

    wrist_cam = TiledCameraCfg(
        prim_path="{ENV_REGEX_NS}/robot/Gripper/Robotiq_2F_85/base_link/wrist_cam",
        height=720,
        width=1280,
        data_types=["rgb"],
        spawn=sim_utils.PinholeCameraCfg(
            focal_length=2.8,
            focus_distance=28.0,
            horizontal_aperture=5.376,
            vertical_aperture=3.024,
        ),
        offset=TiledCameraCfg.OffsetCfg(
            pos=(0.011, -0.031, -0.074),
            rot=(-0.420, 0.570, 0.576, -0.409),
            convention="opengl",
        ),
    )
```

当你为自己的机器人定义 wrist camera 时，确保相机的 `prim_path` 指向机器人 USD 中的某个 link。`offset` 是相对于该 link 的。完整示例见 [Robots](robots.md#adding-a-wrist-camera-to-your-robot)。

## 将相机接入观测

观测配置中的相机名称必须与相机 config class 上的属性名匹配。例如，如果你的场景相机配置有属性 `over_shoulder_left_camera`，机器人配置有 `wrist_cam`，那么观测配置就引用这些同名字段。

最快的方法是让 RoboLab 根据你挂到场景上的同一组相机配置生成 observation group：

```python
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras
from robolab.registrations.droid.camera_presets import WRIST_LEFT

ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
```

任何挂到场景上的相机都会每 step 渲染，因此 preset 应该只列出你希望 policy 读取的相机。`camera_presets.py` 中可用 preset：`WRIST`、`WRIST_LEFT`、`WRIST_RIGHT`、`WRIST_LEFT_RIGHT`、`WRIST_LEFT_RIGHT_HEAD`、`LEFT_RIGHT`。将你选择的 preset（或你自己的列表）传给 `auto_register_droid_envs(cameras=...)`。像 `EgocentricMirroredCameraCfg` 这样的 viewport-only 相机会单独挂载用于视频记录，不列在 preset 中。

**当你需要每相机自定义时，定义自己的 `ImageObsCfg`** — 例如不同 data types（depth）、noise corruption、normalization flags，或通过多个 key 读取同一个 tiled prim：

```python
from isaaclab.managers import ObservationTermCfg as ObsTerm, SceneEntityCfg
import isaaclab.envs.mdp as mdp

@configclass
class ImageObsCfg(ObsGroup):
    over_shoulder_left_camera = ObsTerm(
        func=mdp.observations.image,
        params={"sensor_cfg": SceneEntityCfg("over_shoulder_left_camera"), "data_type": "rgb", "normalize": False},
    )
    wrist_cam = ObsTerm(
        func=mdp.observations.image,
        params={"sensor_cfg": SceneEntityCfg("wrist_cam"), "data_type": "rgb", "normalize": False},
    )

    def __post_init__(self) -> None:
        self.enable_corruption = False
        self.concatenate_terms = False
```

`SceneEntityCfg("over_shoulder_left_camera")` 字符串必须匹配相机 config class 上的**属性名**（例如 `OverShoulderLeftCameraCfg.over_shoulder_left_camera`）。

## 相机 Pose 随机化

用于鲁棒性测试时，你可以在 episode reset 时随机化相机 pose。见 [Running Environments — Initial Condition Randomization](environment_run.md#initial-condition-randomization)：

```python
from robolab.core.events.reset_camera import RandomizeCameraPoseUniform

events = RandomizeCameraPoseUniform.from_params(
    cameras=["over_shoulder_left_camera"],
    pose_range={"x": (-0.05, 0.05), "y": (-0.05, 0.05)},
)
env, env_cfg = create_env("BananaInBowlTask", events=events)
```

## 另见

- [Robots](robots.md) — 机器人定义和 wrist camera 挂载
- [Environment Registration](environment_registration.md) — 将相机接入已注册环境
- [Running Environments](environment_run.md) — 运行时相机 pose 变化
