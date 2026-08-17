# LYT Isaac Project

> 新机器部署、模型下载、远端服务和完整评测流程见
> [QUICK_START.md](QUICK_START.md)。本页保留项目结构和常用开发入口。

这是从原型代码中整理出的独立 Isaac Lab / Isaac Sim 工程，面向 ARX Lift2 的完整交互链路：

- USD 场景与其本地资产依赖；
- Python 任务定义、Gymnasium 环境注册和成功判定；
- 键盘 / 浏览器 / Meta Quest 遥操作与 HDF5、视频数据采集；
- waypoint 采集、修正和回放；
- 绝对 IK、移动底盘和导航辅助脚本；
- pi0 / pi0.5 / ALOHA 协议的远程模型推理与评测。

工程不读取相邻的 `RoboLab`、`openpi` 或其他源码目录。场景、机器人、任务、轨迹和推理传输客户端都位于本目录内。模型服务和模型权重作为运行时服务部署，不是 Python 源码依赖。

## 目录

```text
assets/
  lyt_scenes/        场景 USD 与场景内自制物体
  extwin/            场景实际引用的家具/物体闭包
  objects/           goat 场景引用的 apple、banana、plate
  robots/            Lift2 USD
  skill_library/     waypoint 技能 JSON
third_party/
  curobo/            project-local CuRobo source snapshot
  sam3/              project-local SAM3 source snapshot
robolab/
  core/              环境、任务、判定、日志、导航、技能与执行器
  tasks/             可直接注册的项目任务
  registrations/     完整场景和机器人路由注册
  inference/         项目内置 MessagePack/WebSocket 推理传输
  robots/            Lift2 控制、观测和动作 schema
lift2_teleop/        交互与数据采集
policies/pi0_family/ Lift2 模型适配与评测入口
examples/            面向用户的脚本化技能执行入口
scripts/             正式的场景、导航和数据转换工具
tools/               仓库检查、debug 诊断和离线 data 处理工具
```

## 环境安装

推荐 Python 3.11。Isaac Lab 2.2 / Isaac Sim 5.0：

```bash
cd My_Project
UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX" uv sync \
  --locked --inexact --extra isaac50 --extra evaluation
```

该命令仅用于本机 Isaac 环境。远端 Molmo/Contact-GraspNet 主机必须使用 `scripts/setup_remote_environment.sh` 的独立 vLLM 环境，不要在远端执行本机的 `uv sync`，否则会覆盖 vLLM 所需的 PyTorch 版本。

如果机器已经有匹配的 Isaac 环境，可直接在该环境中安装本工程：

```bash
python -m pip install -e .
```

不要把本工程和另一个同名 `robolab` 包同时放入同一个环境；本工程已经内置运行所需的 `robolab` 包。

## 快速使用

先做不启动仿真的完整性检查：

```bash
python tools/validate_project.py
```

显式选择任务并采集完整 HDF5 episode：

```bash
python lift2_teleop/collect_episodes.py \
  --task-file robolab/tasks/bread_plate.py \
  --record-images
```

采集冰箱 waypoint：

```bash
python lift2_teleop/collect_waypoints.py \
  --mode keyboard \
  --task-file robolab/tasks/open_fridge_scripted.py \
  --waypoint-output assets/skill_library/waypoint/my_open_fridge.json \
  --waypoint-skill-id my_open_fridge \
  --waypoint-reference fridge \
  --waypoint-reference-prim /root/kitchen/model_fridge_1
```

执行任务内置的 waypoint / 导航技能：

```bash
python examples/execute_skill_plan.py \
  --task-file robolab/tasks/open_fridge_scripted.py
```

连接已启动的 pi0-family WebSocket 模型服务并评测：

```bash
python policies/pi0_family/evaluate_lift2.py \
  --task-file robolab/tasks/bread_plate.py \
  --policy pi05 \
  --remote-host localhost \
  --remote-port 8000
```

任务清单和维护方式见 [docs/architecture.md](docs/architecture.md)、[docs/execution_and_agent_architecture.md](docs/execution_and_agent_architecture.md) 与 [docs/adding_tasks_and_scenes.md](docs/adding_tasks_and_scenes.md)。调试脚本的用途和调用时机见 [tools/debug/README.md](tools/debug/README.md)。

## 当前任务

| 任务文件 | 场景 | 用途 | 成功判定 |
|---|---|---|---|
| `bread_plate.py` | `scene_1_task_1.usda` | 遥操作、数据采集、模型评测 | 面包在盘内/接触盘且双夹爪均释放 |
| `cup_from_rack_scripted.py` | `scene_1_task_1.usda` | waypoint 回放 | 仅超时；适合作为采集/技能模板 |
| `open_fridge_scripted.py` | `scene_1_task_1.usda` | 冰箱 waypoint 回放 | 仅超时；需按目标关节补充终态判定 |
| `apple_banana_to_plate_scripted.py` | `goat_2.usda` | 双臂移动导航技能 | 仅超时；当前用于脚本执行与调试 |

没有复制引用缺失 USD 的旧任务和空任务骨架，避免默认入口指向不可运行内容。
