# 架构与运行链路

## 核心链路

1. `robolab/tasks/*.py` 声明场景、机器人 profile、指令、技能计划、termination 和 subtask。
2. `register_full_scene_envs()` 读取任务，解析场景中的 Lift2 mount，组合相机、动作与观测配置，并注册 Gymnasium 环境。
3. `robolab/core/environments/runtime.py` 创建和关闭 Isaac Lab 环境。
4. termination 在每步执行成功判定；subtask 状态机提供分阶段得分。
5. teleop、脚本技能或 policy adapter 产生动作；logging/recorder 将状态、图像和结果写到 `output/`。

## 路径规则

所有项目路径都集中在 `robolab/constants.py`：

- `PROJECT_ROOT` / `PACKAGE_DIR`：当前工程根目录；
- `LYT_SCENE_DIR`：`assets/lyt_scenes`；
- `ROBOTS_DIR`：`assets/robots`；
- `WAYPOINT_DIR`：`assets/skill_library/waypoint`；
- `TASK_DIR`：`robolab/tasks`；
- `DEFAULT_OUTPUT_DIR`：默认 `output/`，可通过 `LYT_OUTPUT_DIR` 覆盖。

任务不得自行推算固定层数的父目录，也不得写入机器绝对路径。USD 内部资产引用使用相对路径；Isaac 自带 MDL（如 `OmniPBR.mdl`）由 Isaac Sim 解析。

所有正式 CLI 都要求显式选择任务。`--task-file` 必须指向实际存在的文件，并在启动 Isaac Sim 前完成校验；场景相对路径只按 `assets/lyt_scenes` 精确解析，不递归搜索同名文件，也不根据旧目录结构自动改写。

场景中的几何、碰撞体、机器人和对象贴图均已本地化。少量室内装饰材质仍使用 NVIDIA 官方 Materials URL；它们由 Isaac Sim 内容缓存解析，不指向任何相邻源码项目。需要完全离线渲染时，应先在目标机器缓存这些官方材质，或在 USD 中替换为 Isaac 自带 MDL；这不会影响场景物理与任务逻辑。

## 推理边界

`robolab/eval/agent.py` 定义统一 Agent 接口；评测循环只调用 `act_batch()`，并严格校验输出动作维度。`robolab/inference/websocket_policy.py` 内置 NumPy + MessagePack 编解码和 WebSocket 客户端。`policies/pi0_family` 负责把 Lift2 观测转换为模型协议，并把动作块转换为 Lift2 的 15 维 joint-position 动作。

模型权重与 GPU 模型服务可以位于另一台机器。客户端只依赖服务协议和 `ws://` / `wss://` 地址，不会向 `sys.path` 添加外部源码目录。认证可通过 `POLICY_API_KEY` 环境变量传入。

脚本技能执行、pi0.5 动作映射和新 Agent 接入方式见 [execution_and_agent_architecture.md](execution_and_agent_architecture.md)。

## 维护边界

- `robolab/core` 是稳定框架层；
- `robolab/tasks`、`assets/lyt_scenes`、`assets/skill_library` 是高频业务层；
- `robolab/robots` 与 `registrations/routes` 共同定义动作/观测契约，修改时必须同步检查 policy adapter 和 teleop mapper；
- 大模型权重、采集结果、缓存和虚拟环境不进入源码库。

## 命名规则

- Python 包、模块、任务文件统一使用 `snake_case`；
- 可执行脚本使用“动作 + 对象”命名，如 `collect_episodes.py`、`execute_skill_plan.py`、`compute_docking_pose.py`；
- 命令行参数统一使用 kebab-case，如 `--task-file`、`--num-envs`；
- 模型协议转换层使用 `*_adapter.py`，模型评测入口使用 `evaluate_*.py`；
- `tools/debug` 只保留 `inspect_*` 与 `repair_*` 诊断工具，不参与正式运行链路。
