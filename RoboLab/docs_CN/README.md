# RoboLab 文档

## RoboLab 如何工作

RoboLab 会在环境注册时，动态地将**任务**与用户指定的**机器人**、**观测**、**动作**和**仿真参数**组合起来。

## 术语

| 术语 | 含义 |
|------|---------|
| **scene** | 描述工作空间静态内容的 USD/USDA 文件，包括物体、固定装置、桌子及其空间布局。可在多个任务之间复用。见 [Scenes](scene.md)。 |
| **task** | 一个 `Task` dataclass，将场景与语言指令、终止条件以及可选子任务绑定。见 [Tasks](task.md)。 |
| **environment** | 任务与机器人、相机、光照、背景和仿真配置组合后注册成的 Gymnasium env。`--num-envs N` 会在网格中生成 `N` 个并行实例，每个实例由 `env_id` 索引。见 [Environment Registration](environment_registration.md)。 |
| **episode** | 一个环境实例从 reset 到 termination 的一条轨迹。 |
| **run** | 对所有环境的一次顺序遍历（一次 reset → step loop → termination → `end_episode` 循环）。如果使用 `--num-envs N` 运行，则每个 run 会产生 `N` 个 episode。|


核心概念包括：

#### Objects、Scenes、Tasks

- **[Objects](objects.md)** — 带有操作所需物理属性的 USD 物体资产
- **[Scenes](scene.md)** — 基于 USD 的环境，包含物体、固定装置和空间布局
- **[Tasks](task.md)** — 语言指令、终止条件和场景绑定
- **[Task Libraries](task_libraries.md)** — 管理任务集合、生成 metadata、查看统计信息

#### Task Conditionals

- **[Subtask Checking](subtask.md)** — 任务内部的细粒度进度跟踪
- **[Conditionals](task_conditionals.md)** — 用于定义成功/失败条件的谓词逻辑
- **[Event Tracking](event_tracking.md)** — 执行期间监控与任务相关的事件

#### Variations

- **[Robots](robots.md)** — 机器人 articulation 配置、actuator 和 action space
- **[Cameras](camera.md)** — 场景相机和机器人挂载相机
- **[Lighting](lighting.md)** — 场景光照（sphere、directional 和 custom lights）
- **[Backgrounds](background.md)** — HDR/EXR dome light 背景

#### Environments

- **[Environment Registration](environment_registration.md)** — 如何把任务与机器人/观测/动作/仿真配置组合成可运行的 Gymnasium 环境
- **[Environment Generation](environment_generation.md)** — 接触传感器创建、subtask tracker 和运行时环境内部机制
- **[Running Environments](environment_run.md)** — 创建环境、评测脚本、CLI 参考和鲁棒性测试
- **[`num_envs` VRAM size guide](env_vram_size_guide.md)** — L40 上每任务 `num_envs` 上限，基于 pi05 测量

#### Policy

- **[Inference Clients](../policies/README.md)** — 内置 policy client 和 server 设置说明

#### Output

- **[Data Storage and Output](data.md)** — 输出目录结构、HDF5 布局和 episode result 字段
- **[Analysis and Results Parsing](analysis.md)** — 用于汇总、比较和审计实验结果的脚本

#### Debug

- **[Debugging](debug.md)** — verbose/debug flags、world state 检查和诊断脚本
- **[Known Issues](known_issues.md)** — 已记录的 bug 和规避方法


## 开发和使用 RoboLab

如果你正在构建新的 benchmark 和新的实验流程，请按以下步骤顺序进行。否则，选择与你用例相关的部分即可。

### 创建新资产、任务和 benchmark

0. **[Benchmark 任务构建手册](benchmark_task_construction_manual.md)** — 从任务构思到 Isaac Sim 搭场景、添加物体、编写 `task.py`、注册运行和验收的完整流程。
1. **[Waypoint 与关节几何 Skill 方案](waypoint_and_joint_skill_design.md)** — 特殊抓取 waypoint、冰箱/烤箱/旋钮/水龙头关节轨迹的采集、坐标系参数化、IK/CuRobo 执行、skill library 和 `task.py` 调用设计。
2. **[Creating New Objects](objects.md)** — 创建带有 rigid body、collision 和 friction 属性的 USD 物体资产。包含 catalog 生成、截图和物理调参流程。
3. **[Creating New Scenes](scene.md)** — 使用 IsaacSim 将物体组合成 USD 场景。包含 settling、metadata 生成和截图工具。
4. **[Creating New Tasks](task.md)** — 定义带有语言指令、终止条件和场景绑定的 task dataclasses。任务可以放在你自己的仓库中。
5. **[Managing Task Libraries](task_libraries.md)** — 将任务组织成集合，生成 metadata（JSON、CSV、README），并计算统计信息。

### 配置机器人、相机、光照和背景

- **[Robots](robots.md)** — 定义或自定义机器人 articulation、actuator 和 action space。可以使用内置配置（DROID、Franka），或引入你自己的 IsaacLab 配置。
- **[Cameras](camera.md)** — 设置场景相机和机器人挂载相机（例如 wrist cameras）。
- **[Lighting](lighting.md)** — 配置评测或鲁棒性测试所需的场景光照。
- **[Backgrounds](background.md)** — 设置 HDR/EXR dome light 背景，以获得更真实的场景渲染。

### 用新的 policy 评测 benchmark

1. **[Setting Up Environment Registration](environment_registration.md)** — 使用你的机器人/观测/动作/仿真设置注册任务。对于使用 joint-position actions 的 DROID，可以直接使用内置注册。
2. **[Evaluating a New Policy](policy.md)** — 为你的模型实现 inference client，并运行多任务评测。所有内容都可以放在你自己的独立仓库中。

### 分析

1. **[Statistical Significance of Results](statistical_significance.md)** — 讨论如何运行评测，使结果具备统计显著性。

### 浏览 benchmark 和评测结果

- **[Dashboard](dashboard.md)** — 用于查看 scenes、tasks 和 eval outputs 的自包含网页查看器。可通过 `robolab-dashboard --output-dir output/` 在本地运行；绑定 `0.0.0.0`，因此局域网内其他人可以访问你的 IP。

### AI 工作流

- **[Scene Generation](scene.md#ai-workflows-scene-generation)** — 使用 `/robolab-scenegen` Claude Code skill 从自然语言生成 USD 场景。见 [`skills/robolab-scenegen/`](../skills/robolab-scenegen/)。
- **[Task Generation](task.md#ai-workflows-task-generation)** — 使用 `/robolab-taskgen` Claude Code skill 从自然语言生成任务文件。见 [`skills/robolab-taskgen/`](../skills/robolab-taskgen/)。
