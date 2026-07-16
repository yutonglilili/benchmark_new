# 运行环境

完成 [环境注册](environment_registration.md) 后，本页说明如何创建、step 和评测环境，覆盖从单任务运行到完整多任务 benchmark 评测的流程。

## 创建环境

使用 `create_env` 可以根据已注册环境名或配置对象创建并初始化环境。这支持在不重启仿真的情况下顺序运行多个环境。

```python
from robolab.core.environments.runtime import create_env

env, env_cfg = create_env(
    "BananaInBowlTask",       # 已注册环境名
    device="cuda:0",
    num_envs=1,
    use_fabric=True,
)

obs, _ = env.reset()
# ... step 环境 ...
env.close()
```

**`create_env` 参数：**

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `scene` | `str` 或 `ManagerBasedEnvCfg` | *必填* | 已注册环境名，或预先构建好的环境配置对象 |
| `device` | `str` | `"cuda:0"` | 仿真使用的设备 |
| `seed` | `int` | `0` | 随机种子 |
| `num_envs` | `int` | `1` | 并行环境数量 |
| `env_spacing` | `float` | `5.0` | 环境原点之间的距离，单位米，见 [多环境配置](#多环境配置) |
| `use_fabric` | `bool` | `True` | 是否为物理使用 Fabric，见 IsaacLab 文档 |
| `events` | `dict` 或 configclass | `None` | 合并到环境中的事件配置，例如位姿随机化、相机变化 |
| `instruction_type` | `str` | `"default"` | 当任务定义了多种指令版本时要使用的版本 |
| `policy` | `str` | `None` | policy 后端名，会保存在 `env_cfg` 中供下游使用 |
| `renderer` | `str` | `"realtime"` | RTX 渲染器：`"realtime"` 或 `"pathtracing"`，会记录到 `env_cfg.json` |
| `rendering_mode` | `str` | `None` | 实时渲染质量预设：`"performance"`、`"balanced"`、`"quality"`；`None` 使用 IsaacLab 默认值 |
| `eye` | `tuple` | `None` | 覆盖相机 eye 位置 |
| `lookat` | `tuple` | `None` | 覆盖相机 look-at 位置 |

## 查询已注册环境

使用 `get_envs` 可以按任务、标签或全部注册环境查询环境名：

```python
from robolab.core.environments.factory import get_envs

all_envs = get_envs()                                # 所有已注册环境
task_envs = get_envs(task="BananaInBowlTask")        # 某个任务的所有变体
task_envs = get_envs(task=["BananaInBowlTask", "RubiksCubeTask"])  # 多个任务
tag_envs = get_envs(tag="pick_place")                # 带某个标签的所有环境
tag_envs = get_envs(tag=["spatial", "simple"])        # 多个标签
```

## 指令类型选择

当任务定义了多个指令版本时，见 [task.md — 指令变体](task.md#指令变体)，可以在运行时选择使用哪一个：

```python
env, env_cfg = create_env(
    "BananaInBowlTask",
    device="cuda:0",
    num_envs=1,
    instruction_type="vague",
)

print(env_cfg.instruction)             # 例如 "Put stuff in the bowl"
print(env_cfg._instruction_variants)   # 原始 instruction 字段，dict 或 str
```

当 `instruction_type` 不是 `"default"` 时，类型名会追加到 run 名称中，便于区分输出文件，例如 `MyTask_vague_0.mp4`，并会在 episode 结果中记录为 `"instruction_type"`。

## Recorder Manager Patch

RoboLab 使用 patched recorder manager 对 HDF5 数据记录进行细粒度控制。它必须在注册环境之前设置：

```python
from isaaclab.app import AppLauncher

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

# Patch recorder manager（注册前）
from robolab.core.logging.recorder_manager import patch_recorder_manager
patch_recorder_manager()

# 注册环境（patch 之后）
from robolab.registrations.droid.auto_env_registrations_jointpos import auto_register_droid_envs
auto_register_droid_envs()
```

每个 episode 结束时，需要显式调用 `end_episode`，把记录的数据 flush 到 HDF5 文件：

```python
from robolab.core.environments.runtime import create_env, end_episode

env, env_cfg = create_env("BananaInBowlTask", device="cuda:0", num_envs=1, use_fabric=True)

# ... 运行 episode ...

end_episode(env)   # 导出记录数据到 run_*.hdf5
env.close()
```

## 多环境配置

当 `num_envs > 1` 时，IsaacLab 会以网格布局生成多个场景副本。`env_spacing` 参数控制环境原点之间的距离，单位米。

**设置环境间距：**

```python
env, env_cfg = create_env(
    "BananaInBowlTask",
    device="cuda:0",
    num_envs=20,
    env_spacing=5.0,        # 环境原点之间 5 米，默认值
)
```

或直接使用 `parse_env_cfg`：

```python
env_cfg = parse_env_cfg("BananaInBowlTask",
    device="cuda:0", num_envs=20, env_spacing=5.0)
```

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `num_envs` | `int` | `1` | 要生成的并行环境数量 |
| `env_spacing` | `float` | `5.0` | 网格布局中环境原点之间的距离，单位米 |

**选择 `env_spacing`：** 间距必须足够大，避免相邻环境中的物体重叠或互相干扰。默认 5.0m 对大多数桌面操作任务足够。紧凑场景可减小到例如 2.0m，以便视口中容纳更多环境；如果场景包含大物体或机器人有大范围运动，则应增大间距。

**选择 `num_envs`：** 并行环境数量受 GPU 显存限制。粗略估计，一个带单相机的 DROID 桌面环境使用约 1-2 GB 显存。L40 48GB 上按任务实测的上限见 [num_envs 显存大小指南](env_vram_size_guide.md)。如果显存不足，可以降低 `num_envs` 并增加 `--num-runs`，达到相同 episode 总数：

```bash
# 总共 20 个 episode：20 envs × 1 run（如果显存允许）
python policies/pi0_family/run.py --headless --num_envs 20

# 总共 20 个 episode：10 envs × 2 runs（如果 20 放不下）
python policies/pi0_family/run.py --headless --num_envs 10 --num-runs 2
```

**多环境 episode 处理：** 当 `num_envs > 1` 时，每个环境独立运行一个 episode。内置 `run_eval.py` 会自动处理每个环境的终止、视频记录和结果日志。如果你在写自定义评测循环，可参考 `robolab/eval/episode.py` 中的多环境 runner 模式（`from robolab.eval import run_episode`），它会管理每个环境的视频 writer、独立终止跟踪和批量 policy 推理。

## 初始条件随机化

如果要在 episode 之间随机化物体位姿：

1. 使用 `parse_env_cfg` 显式加载环境配置
2. 把需要的随机化作为 `events` 参数加入配置
3. 将修改后的配置传给 `create_env`

```python
from robolab.core.environments.runtime import create_env
from robolab.core.environments.config import parse_env_cfg
from robolab.core.events.reset_pose import RandomizeInitPoseUniform

env_cfg = parse_env_cfg("BananaInBowlTask",
    device="cuda:0", seed=42, num_envs=1, use_fabric=True)

env_cfg.events = RandomizeInitPoseUniform.from_params(
    objects=["banana", "bowl"],
    pose_range={"x": (-0.1, 0.1), "y": (-0.05, 0.05), "z": (0.0, 0.0)},
)

env, env_cfg = create_env(env_cfg,
    device="cuda:0", seed=42, num_envs=1, use_fabric=True)

# episode 之间，reset() 会根据 seed 重新随机化位姿
```

也可以通过 `events` 参数直接传给 `create_env`，但不推荐这样做。

```python
from robolab.core.events.reset_camera import RandomizeCameraPoseUniform

events = RandomizeCameraPoseUniform.from_params(
    cameras=["over_shoulder_left_camera"],
    pose_range={"x": (-0.05, 0.05), "y": (-0.05, 0.05)},
)
env, env_cfg = create_env("BananaInBowlTask", events=events)
```

## 编写评测脚本

典型评测脚本遵循这个模式：注册环境，遍历任务和 episode，运行推理，记录结果。下面的示例展示了多任务评测、视频记录、轨迹指标和结果日志的完整流程。

顶部的注册 import 决定哪些环境可用。对于使用 joint-position action 的 DROID，可以直接使用内置注册。如果你配置了自定义注册，见 [环境注册](environment_registration.md)，则导入你自己的函数。

```python
# run_eval.py

import argparse
import cv2  # 必须在 isaaclab 前导入
import os
import re
import sys
import traceback

from isaaclab.app import AppLauncher
from robolab.constants import get_timestamp, DEFAULT_TASK_SUBFOLDERS

# ── CLI args ──────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser(description="Evaluate my policy on RoboLab benchmark")
parser.add_argument("--num_envs", type=int, default=1)
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None, help="Specific task(s) to evaluate")
parser.add_argument("--tag", nargs="+", default=None, help="Tag(s) of tasks to evaluate")
parser.add_argument("--task-dirs", nargs="+", default=DEFAULT_TASK_SUBFOLDERS)
parser.add_argument("--num-runs", type=int, default=1)
parser.add_argument("--remote-host", type=str, default="localhost")
parser.add_argument("--remote-port", type=int, default=8000)
parser.add_argument("--output-folder-name", type=str, default=None)

args_cli, _ = parser.parse_known_args()
args_cli.enable_cameras = True
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

# ── Imports that require IsaacSim runtime ─────────────────────────────────
import torch
from tqdm import tqdm

import robolab.constants
from robolab.constants import PACKAGE_DIR, set_output_dir
from robolab.core.environments.factory import get_envs
from robolab.core.environments.runtime import create_env, end_episode
from robolab.core.logging.recorder_manager import patch_recorder_manager
from robolab.core.logging.results import (
    check_all_episodes_complete, check_run_complete,
    init_experiment, update_experiment_results, summarize_experiment_results,
)
from robolab.core.observations.observation_utils import unpack_image_obs
from robolab.core.utils.video_utils import VideoWriter

# ── Register environments ─────────────────────────────────────────────────
# 选项 A：使用内置 DROID joint-position 注册
from robolab.registrations.droid.auto_env_registrations_jointpos import auto_register_droid_envs
auto_register_droid_envs(task_dirs=args_cli.task_dirs, task=args_cli.task)

# 选项 B：使用自己的自定义注册，见 environment_registration.md
# from my_policy.register_envs import register_envs
# register_envs(task_dirs=args_cli.task_dirs, task=args_cli.task)

# ── Import YOUR inference client ──────────────────────────────────────────
from my_policy.inference_client import MyPolicyClient

patch_recorder_manager()


def run_episode(env, env_cfg, client, episode, headless=False):
    """运行一个 policy 控制的 episode（单环境示例）。

    多环境示例见 robolab/eval/episode.py，它会处理每个环境的
    video writer、policy client 和独立终止。
    """
    obs, _ = env.reset()
    obs, _ = env.reset()
    max_steps = env.max_episode_length
    video_fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt)
    instruction = env_cfg.instruction

    cleaned = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")
    output_dir = robolab.constants.get_output_dir()
    # 多环境（num_envs > 1）时，使用 f"{cleaned}_{episode}_env{env_id}.mp4"
    video_writer = VideoWriter(os.path.join(output_dir, f"{cleaned}_{episode}.mp4"), video_fps)

    success = None
    episode_step = 0

    for step in tqdm(range(max_steps)):
        ret = client.infer(obs, instruction)

        if not headless:
            cv2.imshow(instruction, cv2.cvtColor(ret["viz"], cv2.COLOR_RGB2BGR))
            cv2.waitKey(1)

        action = torch.tensor(ret["action"]).unsqueeze(0)
        obs, reward, term, trunc, info = env.step(action)

        frame = unpack_image_obs(obs, scale=0.5).get("combined_image")
        video_writer.write(frame)

        episode_step = step
        if term:
            success = True
            break
        if trunc:
            success = False
            break

    video_writer.release()
    client.reset()
    return success, episode_step


def main():
    if args_cli.output_folder_name is None:
        args_cli.output_folder_name = get_timestamp() + "_my_policy"
    output_dir = os.path.join(PACKAGE_DIR, "output", args_cli.output_folder_name)
    os.makedirs(output_dir, exist_ok=True)

    task_envs = get_envs(task=args_cli.task) if args_cli.task else get_envs(tag=args_cli.tag) if args_cli.tag else get_envs()
    episode_results_file, episode_results = init_experiment(output_dir)

    # 创建一次推理 client，在任务之间共享
    client = MyPolicyClient(remote_host=args_cli.remote_host, remote_port=args_cli.remote_port)

    for task_env in task_envs:
        scene_output_dir = os.path.join(output_dir, task_env)
        os.makedirs(scene_output_dir, exist_ok=True)
        set_output_dir(scene_output_dir)

        total_episodes = args_cli.num_runs * args_cli.num_envs
        if check_all_episodes_complete(episode_results=episode_results, env_name=task_env, num_episodes=total_episodes):
            print(f"[MyPolicy] Task `{task_env}` already done. Skipping.")
            continue

        env, env_cfg = create_env(task_env, device=args_cli.device, num_envs=args_cli.num_envs, use_fabric=True)

        for i in range(args_cli.num_runs):
            if check_run_complete(episode_results=episode_results, env_name=task_env, episode=i):
                continue

            print(f"[MyPolicy] Running {task_env} episode {i}: '{env_cfg.instruction}'")
            success, episode_step = run_episode(env, env_cfg, client, i, headless=args_cli.headless)

            end_episode(env)
            dt = env_cfg.sim.dt * env_cfg.decimation
            run_summary = {
                "env_name": task_env,
                "task_name": env_cfg._task_name,
                "episode": i,
                "instruction": env_cfg.instruction,
                "success": success,
                "episode_step": episode_step,
                "duration": episode_step * dt,
                "dt": dt,
            }
            episode_results = update_experiment_results(
                run_summary=run_summary,
                episode_results=episode_results,
                episode_results_file=episode_results_file,
            )

        env.close()

    summarize_experiment_results(episode_results)
    simulation_app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[MyPolicy] Terminated with error: {e}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)
```

## `run_eval.py` CLI 参考

内置 `policies/pi0_family/run.py` 支持完整评测功能：

| 参数 | 说明 | 默认值 |
|---|---|---|
| `--task TASK [TASK ...]` | 要评测的具体任务名 | 所有已注册任务 |
| `--tag TAG [TAG ...]` | 评测带指定标签的所有任务 | `None` |
| `--task-dirs DIR [DIR ...]` | 注册时扫描的任务目录 | `DEFAULT_TASK_SUBFOLDERS` |
| `--policy BACKEND` | Policy 后端，如 `pi0`、`pi0_fast`、`pi05`、`gr00t` 等 | `pi05` |
| `--num_envs N` | 并行环境数量，也就是每个任务的 episode 数 | `1` |
| `--num-runs N` | 顺序运行次数。只有当 GPU 显存限制 `num_envs` 时才需要增加。总 episode 数为 `num_runs * num_envs` | `1` |
| `--instruction-type TYPE` | 指令变体，如 `default`、`vague`、`specific` 等 | `default` |
| `--remote-host HOST` | Policy server host | `localhost` |
| `--remote-port PORT` | Policy server port | `8000` |
| `--output-folder-name NAME` | `output/` 下的输出文件夹。复用已有文件夹会跳过已完成 episode | `<timestamp>_<policy>` |
| `--enable-subtask` | 启用子任务进度检查，会记录分数、原因和子任务日志 | `False` |
| `--record-image-data` | 将图像观测记录到 HDF5 | `False` |
| `--video-mode MODE` | 保存哪些视频：`all`、`viewport`、`sensor` 或 `none` | `all` |
| `--renderer MODE` | RTX 渲染器：`realtime` 或 `pathtracing` | `realtime` |
| `--rendering-type MODE` | 实时质量预设：`performance`、`balanced`、`quality`。在 `--renderer pathtracing` 下无效 | IsaacLab 默认值 `balanced` |
| `--randomize-background` | 注册时为每个任务采样一个随机非默认背景，并记录到 `env_cfg.json` | `False` |
| `--background-seed N` | 与 `--randomize-background` 配合使用，用于可复现背景采样 | `None` |
| `--headless` | 无实时显示窗口运行。多任务运行推荐使用 | `False` |
| `--enable-verbose` | 详细输出 | `False` |
| `--enable-debug` | 调试输出 | `False` |

### 渲染器选择

`--renderer` 的两个模式都是 RTX 渲染器；该参数选择 IsaacLab 通过 `RenderCfg` 配置哪一种渲染模式，也就是设置 `/rtx/rendermode` carb 值。

- **`realtime`**（`RaytracedLighting`）：默认模式。速度快、逐帧确定，并兼容评测流水线使用的 tiled multi-env 相机。评测通常应使用它。
- **`pathtracing`**（`PathTracing`）：基于物理的渲染器，具有更准确的全局光照、环境遮蔽和软阴影。它会在连续帧上累积采样，在静态场景上逐渐收敛。

> **路径追踪会影响评测相机。** 它作用于用于观测和 viewport 视频的 `TiledCamera` sensor，不只是独立截图。两个限制仍然存在：第一，PT 会在静态场景中累积采样，因此在 rollout 中机械臂和物体每帧都在运动时，逐帧收敛会下降，画面可能比静态截图更噪；第二，它明显慢于 realtime。因此，realtime 仍是大规模评测的默认和推荐渲染器，而 path tracing 更适合高保真或慢速/静态采集。最干净的路径追踪静态图来自 standalone viewport 工具 `misc/compare_renderers.py` 和 `misc/capture_scene_image.py`，它们会在冻结场景上累积。

`--rendering-type` 只对实时渲染器有效。最终解析出的渲染器会记录到每次运行的 `env_cfg.json` 中，包括顶层 `renderer` 以及 `sim.render.carb_settings["/rtx/rendermode"]`，便于溯源。

**示例：**

```bash
# 运行所有 benchmark 任务
python policies/pi0_family/run.py --headless

# 运行指定任务
python policies/pi0_family/run.py --task BananaInBowlTask RubiksCubeTask

# 按标签运行任务
python policies/pi0_family/run.py --tag pick_place

# 并行运行 20 个 episode，并启用子任务跟踪
python policies/pi0_family/run.py --headless --num_envs 20 --enable-subtask

# 如果 20 个环境放不进显存，拆成多次 run
python policies/pi0_family/run.py --headless --num_envs 10 --num-runs 2 --enable-subtask

# 使用不同 policy 后端，每个后端位于 policies/<policy>/run.py
python policies/gr00t/run.py --remote-host 10.0.0.1 --remote-port 5555

# 使用特定指令变体
python policies/pi0_family/run.py --task BananaInBowlTask --instruction-type vague

# 使用路径追踪渲染
python policies/pi0_family/run.py --task BananaInBowlTask --renderer pathtracing

# 恢复之前的运行，已完成 episode 会自动跳过
python policies/pi0_family/run.py --output-folder-name 2026-01-24_15-35-59_pi05
```

**运行时间估计：** 每个任务最多运行 900 steps。考虑 policy 推理开销，单 GPU 上每个任务每次运行大约 **15 分钟**，取决于 `num_envs` 和 policy 后端，通常约 1-2 it/s。完整 120 任务 benchmark 在单机上大约需要 **每 100 个任务 20-30 小时**。如果任务提前成功，会更早终止，因此实际时间通常偏低。

## 评测功能

内置 `run_eval.py` 提供以下功能：

- **可恢复运行**：如果 `--output-folder-name` 指向已有运行目录，已完成任务和 episode 会自动跳过，便于重启中断的评测。
- **轨迹指标**：每个 episode 结束时，会从 HDF5 数据计算轨迹指标，如 SPARC smoothness、路径长度、速度、关节跟踪误差，并写入 `episode_results.jsonl`。
- **错误事件提取**：从 episode 日志中提取错误事件，如抓错物体、夹爪撞桌、物体掉落等，并记录到结果中。
- **视频记录**：每个 episode 保存两个视频：观测相机视角和 viewport 相机视角。
- **子任务跟踪**：启用 `--enable-subtask` 后，会记录每个 episode 的子任务完成分数和原因。
- **结果汇总**：所有任务完成后，会打印汇总表。更详细分析见 [分析与结果解析](analysis.md)。

## 鲁棒性评测脚本

额外评测脚本用于测试 policy 在视觉或物理变化下的鲁棒性：

| 脚本 | 说明 |
|---|---|
| `policies/pi0_family/run_lighting.py` | 在光照强度、阴影和颜色变化下评测 |
| `policies/pi0_family/run_background_variation.py` | 使用不同 HDR 背景场景评测 |
| `policies/pi0_family/run_camera_pose_variation.py` | 使用随机相机位姿扰动评测 |
| `policies/pi0_family/run_table_variation.py` | 使用不同桌面材质评测，如 oak、maple、bamboo、black |

## 示例脚本

| 脚本 | 说明 |
|---|---|
| [`examples/run_empty.py`](../examples/run_empty.py) | 使用随机动作进行环境初始化测试，不需要 policy server |
| [`policies/pi0_family/run.py`](../policies/pi0_family/run.py) | 完整多任务 policy 评测，支持多环境 |

## 另请参阅

- [环境注册](environment_registration.md)：如何把任务注册为可运行环境
- [评测新 Policy](policy.md)：为模型实现推理 client
- [数据存储与输出](data.md)：输出目录结构、HDF5 布局和结果字段
- [分析与结果解析](analysis.md)：实验结果汇总脚本
