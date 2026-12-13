# 架构与运行链路

> 2026-12-03 源码索引复核：任务表、登记入口及引用文件按当前工作树核对；本轮未重新运行真实 Isaac 资产或任务验收。

## 核心链路

1. `robolab/tasks/*.py` 声明场景、机器人 profile、指令、技能计划、termination 和 subtask。
2. `register_full_scene_envs()` 读取任务，解析场景中的 Lift2 mount，组合相机、动作与观测配置，并注册 Gymnasium 环境。
3. `robolab/core/environments/runtime.py` 创建和关闭 Isaac Lab 环境。
4. termination 在每步执行成功判定；subtask 状态机提供分阶段得分。
5. teleop、脚本技能或 policy adapter 产生动作；logging/recorder 将状态、图像和结果写到 `/data-training/lyt/outputs/<实验名>/`。

## 路径规则

所有项目路径都集中在 `robolab/constants.py`：

- `PROJECT_ROOT` / `PACKAGE_DIR`：当前工程根目录；
- `LYT_SCENE_DIR`：`assets/lyt_scenes`；
- `ROBOTS_DIR`：`assets/robots`；
- `WAYPOINT_DIR`：`assets/skill_library/waypoint`；
- `TASK_DIR`：`robolab/tasks`；
- `DEFAULT_OUTPUT_DIR`：默认数据盘下独立的 `standalone_<时间>_<pid>/`，可通过 `LYT_OUTPUT_DIR` 覆盖；正式实验由统一 storage 模块绑定独立目录。

任务不得自行推算固定层数的父目录，也不得写入机器绝对路径。USD 内部资产引用使用相对路径；Isaac 自带 MDL（如 `OmniPBR.mdl`）由 Isaac Sim 解析。

统一评测入口按配置任务表和可选的 `--tasks` 选择任务。使用任务文件的独立入口中，`--task-file` 必须指向实际存在的文件，并在启动 Isaac Sim 前完成校验；正式评测使用任务表绑定的场景和 seed 文件。旧任务的 `assets/lyt_scenes` 路径约定见[新增任务说明](adding_tasks_and_scenes.md)。

场景中的几何、碰撞体、机器人和对象贴图均已本地化。少量室内装饰材质仍使用 NVIDIA 官方 Materials URL；它们由 Isaac Sim 内容缓存解析，不指向任何相邻源码项目。需要完全离线渲染时，应先在目标机器缓存这些官方材质，或在 USD 中替换为 Isaac 自带 MDL；这不会影响场景物理与任务逻辑。

## 推理边界

正式 CAP-X、ASPIRE 和 Ours 入口统一读取 `configs/benchmark/`，共享 Lift2 工具、仿真和成功判定。模型与感知服务通过各自客户端连接，方法实现与适配位于 `policies/capx_family/`、`policies/aspire_family/`、`policies/ours/` 与 `policies/ours_family/`。Ours 见[方法与阶段说明](ours/README.md)。

脚本技能和 Agent 接口见 [execution_and_agent_architecture.md](execution_and_agent_architecture.md)。

## 维护边界

- `robolab/core` 是稳定框架层；
- 当前任务和场景由 `configs/benchmark/single_skill_tasks.yaml`、`combo_tasks.yaml` 精确绑定；`assets/lyt_scenes` 是仍可用于旧任务的场景目录，不是当前正式场景总表；
- `robolab/robots` 与 `registrations/routes` 共同定义动作/观测契约，修改时必须同步检查 policy adapter 和 teleop mapper；
- 大模型权重、采集结果、缓存和虚拟环境不进入源码库。

## 命名规则

- Python 包、模块、任务文件统一使用 `snake_case`；
- 可执行脚本使用“动作 + 对象”命名，如 `collect_episodes.py`、`execute_skill_plan.py`、`compute_docking_pose.py`；
- 命令行参数统一使用 kebab-case，如 `--task-file`、`--num-envs`；
- 模型协议转换层使用 `*_adapter.py`，模型评测入口使用 `evaluate_*.py`；
- `tools/debug` 只保留 `inspect_*` 与 `repair_*` 诊断工具，不参与正式运行链路。
