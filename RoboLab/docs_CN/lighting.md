# 光照

RoboLab 使用 IsaacLab 的 light spawners 来配置场景光照。lighting configs 是 `@configclass` 对象，会向仿真中添加光源，并在 [environment registration](environment_registration.md) 时作为 `lighting_cfg` 传入。这些配置可以放在你自己的仓库中。

## 内置光照配置

RoboLab 在 `robolab/variations/lighting.py` 中提供多个光照预设：

### Sphere Lights

| 配置 | 强度 | 颜色 | 位置 | 备注 |
|--------|-----------|-------|----------|-------|
| `SphereLightCfg` | 5,000 | White | (0.0, -0.6, 0.7) | 大多数注册的默认配置 |
| `ExtremelyDimSphereLightCfg` | 50 | White | (0.0, -0.6, 0.7) | 用于测试低光照条件 |
| `RedSphereLightCfg` | 100,000 | Red | (0.0, 0.0, 1.0) | 彩色光照变化 |
| `GreenSphereLightCfg` | 100,000 | Green | (0.0, 0.0, 1.0) | 彩色光照变化 |
| `BlueSphereLightCfg` | 100,000 | Blue | (0.0, 0.0, 1.0) | 彩色光照变化 |

### Directional Lights

| 配置 | 方向 | 强度 | 备注 |
|--------|-----------|-----------|-------|
| `FrontDirectionalLightCfg` | Front | 3,000 | 从机器人前方照向机器人 |
| `BehindDirectionalLightCfg` | Behind | 3,000 | 从机器人后方照向机器人 |
| `TopDownDirectionalLightCfg` | Top-down | 3,000 | 顶部光照 |
| `LeftDirectionalLightCfg` | Left | 3,000 | 左侧侧光 |
| `RightDirectionalLightCfg` | Right | 3,000 | 右侧侧光 |

## 使用光照配置

导入配置，并在注册函数中作为 `lighting_cfg` 传入（完整示例见 [Environment Registration](environment_registration.md#step-2-write-a-registration-function)）：

```python
from robolab.variations.lighting import SphereLightCfg

# Inside your register_envs() function:
auto_discover_and_create_cfgs(
    lighting_cfg=SphereLightCfg,
    # ... other registration kwargs
)
```

## 定义自定义光照

lighting config 是一个带有一个或多个 `AssetBaseCfg` 字段的 `@configclass`，每个字段都会生成一个光源。它可以放在你自己的仓库中。

### Sphere Light

```python
import isaaclab.sim as sim_utils
from isaaclab.assets import AssetBaseCfg
from isaaclab.utils import configclass


@configclass
class MySphereLightCfg:
    my_light = AssetBaseCfg(
        prim_path="/World/my_sphere_light",
        spawn=sim_utils.SphereLightCfg(
            intensity=8000,
            color=(1.0, 0.95, 0.9),   # Warm white
            radius=0.1,
        ),
        init_state=AssetBaseCfg.InitialStateCfg(pos=(0.0, -0.5, 1.0)),
    )
```

### Directional (Distant) Light

```python
@configclass
class MyDirectionalLightCfg:
    directional_light = AssetBaseCfg(
        prim_path="/World/directional_light",
        spawn=sim_utils.DistantLightCfg(
            intensity=3000,
            angle=0.53,
            exposure=3.0,
        ),
        init_state=AssetBaseCfg.InitialStateCfg(
            pos=(0.0, 0.0, 5.0),
            rot=(0.7071, 0.0, 0.7071, 0.0),  # Front-facing
        ),
    )
```

### 多个光源

你可以在一个 config 中定义多个 light 字段：

```python
@configclass
class MyStudioLightingCfg:
    key_light = AssetBaseCfg(
        prim_path="/World/key_light",
        spawn=sim_utils.SphereLightCfg(intensity=10000),
        init_state=AssetBaseCfg.InitialStateCfg(pos=(0.5, -0.8, 1.2)),
    )
    fill_light = AssetBaseCfg(
        prim_path="/World/fill_light",
        spawn=sim_utils.SphereLightCfg(intensity=3000),
        init_state=AssetBaseCfg.InitialStateCfg(pos=(-0.5, -0.3, 0.8)),
    )
```

## 可用光源类型

IsaacLab 通过 `isaaclab.sim` 提供以下 light spawners：

| Spawner | 描述 |
|---------|-------------|
| `sim_utils.SphereLightCfg` | 来自球体的点光源；参数：`intensity`、`color`、`radius` |
| `sim_utils.DistantLightCfg` | 方向光（类似太阳）；参数：`intensity`、`angle`、`exposure` |
| `sim_utils.DomeLightCfg` | 环境贴图光源（HDR/EXR）；用于 [Backgrounds](background.md) |
| `sim_utils.DiskLightCfg` | 圆盘面光 |
| `sim_utils.CylinderLightCfg` | 圆柱面光 |
| `sim_utils.RectLightCfg` | 矩形面光 |

## 用于鲁棒性测试的光照变化

要评测 policy 在不同光照条件下的鲁棒性，可以注册多个使用不同 `lighting_cfg` 值的环境变体。完整示例见 `robolab/registrations/droid/auto_env_registrations_lighting_variations.py`。

内置评测脚本 `policies/pi0_family/run_lighting.py` 会自动跨光照条件运行 benchmark。

## 另见

- [Backgrounds](background.md) — 用于环境背景的 HDR dome lights
- [Environment Registration](environment_registration.md) — 将 lighting 传入已注册环境
- [Running Environments](environment_run.md) — 鲁棒性评测脚本
