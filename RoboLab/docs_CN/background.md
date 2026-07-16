# 背景

RoboLab 使用以 dome light 渲染的 HDR/EXR 环境贴图来提供真实的场景背景。background config 是一个带有 `dome_light` 字段的 `@configclass`，并在 [environment registration](environment_registration.md) 时作为 `background_cfg` 传入。这些配置可以放在你自己的仓库中。

## 选择背景策略

评测中有三种不同的背景使用方式。根据你想回答的问题进行选择：

| 策略 | 注册的 envs | 适用场景 | 注册方式 | Eval 脚本 |
|----------|-----------------|-------------------------|--------------|-------------|
| **单个固定背景**（默认） | `tasks × 1`，所有任务共享一个 bg | 正常运行 benchmark；背景不是实验变量 | `auto_register_droid_envs()` | `run_eval.py` |
| **每任务随机背景**（新） | `tasks × 1`，每个任务得到不同随机 bg | 在一次运行中为 benchmark 增加视觉多样性，同时不膨胀 env 数量 | `auto_register_droid_envs(randomize_background=True)` | `run_eval.py --randomize-background` |
| **任务 × 背景矩阵** | `tasks × backgrounds`，注册每个组合 | 测量同一个任务在多个背景下的鲁棒性 | `auto_register_droid_envs_bg_variations()` | `run_eval_background_variation.py` |

下方详细章节：[单个固定背景](#using-a-background-config) · [每任务随机背景](#per-run-random-background-per-task) · [任务 × 背景矩阵](#background-variation-for-robustness-testing)。

## 内置背景

RoboLab 在 `assets/backgrounds/` 中提供按类别组织的 HDR/EXR 背景资产：

```text
assets/backgrounds/
├── default/          # 默认背景
├── indoors/          # 精选室内环境
└── _utils/           # 背景管理脚本
```

仓库中只附带少量精选背景。如果需要更多变化，包括室外环境，可以使用 [Poly Haven](https://polyhaven.com/hdris)（CC0）上的任何 HDR/EXR 环境贴图；见 [使用自己的 HDR/EXR 文件](#using-your-own-hdrexr-files)。

### 预定义背景配置

位于 `robolab/variations/backgrounds.py`：

| 配置 | 文件 | 描述 |
|--------|------|-------------|
| `HomeOfficeBackgroundCfg` | `home_office.exr` | 大多数注册的默认背景 |
| `EmptyWarehouseBackgroundCfg` | `empty_warehouse.hdr` | 工业仓库 |
| `BilliardHallBackgroundCfg` | `billiard_hall.hdr` | 台球厅 |
| `BrownPhotoStudioBackgroundCfg` | `brown_photostudio.hdr` | 摄影棚 |

## 使用背景配置

导入配置，并在注册函数中作为 `background_cfg` 传入（完整示例见 [Environment Registration](environment_registration.md#step-2-write-a-registration-function)）：

```python
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg

# Inside your register_envs() function:
auto_discover_and_create_cfgs(
    background_cfg=HomeOfficeBackgroundCfg,
    # ... other registration kwargs
)
```

## 定义自定义背景

background config 是一个带有 `dome_light` 字段的 `@configclass`，该字段会生成 `DomeLightCfg`。它可以放在你自己的仓库中。

```python
import isaaclab.sim as sim_utils
from isaaclab.assets import AssetBaseCfg
from isaaclab.utils import configclass


@configclass
class MyBackgroundCfg:
    dome_light = AssetBaseCfg(
        prim_path="/World/background",
        spawn=sim_utils.DomeLightCfg(
            texture_file="/path/to/my_background.hdr",
            intensity=500.0,
            visible_in_primary_ray=True,
            texture_format="latlong",
        ),
    )
```

`DomeLightCfg` 的关键参数：

| 参数 | 描述 | 默认值 |
|-----------|-------------|---------|
| `texture_file` | `.hdr` 或 `.exr` 文件的绝对路径 | *必需* |
| `intensity` | 光照强度 | `500.0` |
| `visible_in_primary_ray` | dome 是否在相机渲染中可见 | `True` |
| `texture_format` | 纹理投影格式 | `"latlong"` |

## 动态生成背景

对于程序化生成（例如遍历大量 HDR 文件），使用辅助函数：

```python
from robolab.variations.backgrounds import find_and_generate_background_config

# Generate a config from a specific file
bg_config = find_and_generate_background_config(
    filename="my_scene.hdr",
    folder_path="/path/to/my/backgrounds",
    intensity=600.0,
)

# Pass to your registration function
auto_discover_and_create_cfgs(background_cfg=bg_config, ...)
```

`find_and_generate_background_config` 会在给定文件夹中递归搜索指定文件名，并返回一个可直接作为 `background_cfg` 使用的 `@configclass`。

如果想直接从绝对路径生成：

```python
from robolab.variations.backgrounds import generate_background_config

bg_config = generate_background_config(
    background_path="/absolute/path/to/scene.hdr",
    intensity=500.0,
)
```

## 用于鲁棒性测试的背景变化

> **任务 × 背景矩阵：** 注册 `N tasks × M backgrounds` 个 env（每个组合一个），因此每个任务会在每个背景下单独评测。用它来测量同一个任务在多个背景下的鲁棒性。

通过 `robolab/registrations/droid/auto_env_registrations_bg_variations.py` 中的 `auto_register_droid_envs_bg_variations()` 注册。内置评测脚本 `policies/pi0_family/run_background_variation.py` 会遍历已注册矩阵，并报告每个 `(task, bg)` 的结果。

> **这不是你想要的吗？** 如果你希望 benchmark 中每个任务只获得一个随机背景（让整个 run 跨越多个背景，但不增加 env 数量），请改用 [Per-Run Random Background per Task](#per-run-random-background-per-task)。

## 每次运行中每任务随机背景

`auto_register_droid_envs` 接受 `randomize_background=True`，用于在注册时为每个任务采样一个随机背景（排除默认 `home_office.exr`）。每个注册 env 在整个 run 中都会使用一个固定背景；所选 texture 会写入每个任务的 `env_cfg.json` 中的 `scene.background.dome_light.spawn.texture_file`。

```python
from robolab.registrations.droid.auto_env_registrations_jointpos import auto_register_droid_envs

auto_register_droid_envs(
    randomize_background=True,
    background_seed=42,        # optional, for reproducibility
)
```

或通过 `run_eval.py`：

```bash
python policies/pi0_family/run.py --headless --randomize-background --background-seed 42
```

机制：将一个每任务 factory closure 作为 `background_cfg` 传入，factory（`robolab.core.environments.factory._resolve_per_task_kwargs`）会在注册期间为每个任务调用一次。没有 `--background-seed` 时，每次调用的采样都是非确定性的。

> **这不是你想要的吗？** 如果你希望在一次 run 中让**同一个**任务跨**多个**背景评测，请改用 [Task × background matrix](#background-variation-for-robustness-testing)。

## 使用自己的 HDR/EXR 文件

你可以使用任何 HDR 或 EXR 环境贴图。免费来源包括：

- [Poly Haven](https://polyhaven.com/hdris) — CC0 授权的 HDR 环境贴图
- [HDRI Haven](https://hdrihaven.com/) — 高质量室内和室外 HDRI

把 `.hdr` 或 `.exr` 文件放在磁盘任意位置，并在 background config 中通过绝对路径引用即可。

## 另见

- [Lighting](lighting.md) — 场景光照（sphere、directional 和其他 light types）
- [Environment Registration](environment_registration.md) — 将 backgrounds 传入已注册环境
- [Running Environments](environment_run.md) — 背景变化评测脚本
