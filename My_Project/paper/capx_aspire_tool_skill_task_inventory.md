# CaP-X 与 ASPIRE：Tool、Skill、导航规划与仿真 Benchmark 代码调查

> 范围说明：本文是对两个上游原版仓库的历史/研究调查，不是当前 RoboLab Lift2
> Agent Tool API 声明。当前项目唯一权威声明见根目录 `AGENT_TOOL_API.md`。

## 1. 范围、方法与统计口径

本报告只调查两个原版代码库及配套论文：

- CaP-X：`/home/lyt/benchmark_new/cap-x`；论文 `paper/2603.22435v1.pdf`。
- ASPIRE：`/home/lyt/benchmark_new/ASPIRE`；论文 `paper/2607.00272v1.pdf`。

“Tool”按代码中 integration 类的 `functions()` 实际暴露给代码生成 agent 的可调用函数统计；类的私有方法、内部 simulator API 不算 agent tool。“Skill”按可复用的操作/策略程序统计，包括人工编写的 skill 文档和从成功 trial 中抽取、验证、持久化的函数。论文中的 skill taxonomy 与代码中当前运行时库是两个层次：前者是方法学分类，后者是具体库内容。

## 2. Tool 与 skill 的区别

| 项目 | Tool | Skill |
|---|---|---|
| 形态 | 已注册的函数/API，带参数和 docstring | 一段可复用的策略/函数代码，或指导 agent 的 skill 文档 |
| 进入 agent 的方式 | integration 的 `functions()` 返回并注入 namespace | 静态 `.claude/*/skills/*.md`，或动态 skill library 注入 namespace |
| 生命周期 | 随机器人/环境 wrapper 发布 | 可由 trial 经验演化、验证、晋升并持久化 |
| 典型例子 | `navigate_to_pose`、`solve_ik`、`get_object_pose` | Multi-Angle Approach、Waypoint Hopping、OBB-aligned grasp |
| 是否等价 | 否。skill 通常通过一个或多个 tool 实现；tool 是执行接口，skill 是可复用方法/程序 | — |

## 3. CaP-X

### 3.1 Tool 包装层级与暴露方式

CaP-X 的 API 入口是各 integration 类的 `functions()`。同一机器人有不同 wrapper，形成由高到低、由特权到视觉/精简的包装等级：

源码文件级统计：`capx/integrations` 下检出 20 个含 `functions()` 的类（含 `base_api.py` 基类）；去掉基类后为 18 个 Franka 任务/包装类加 1 个 R1Pro 类。这里的“18+1”是 wrapper 类数量，不是所有类暴露函数数目的总和，因为多个 wrapper 通过继承复用父类函数。

| 包装/接口 | 主要代码 | 暴露给 agent 的代表性 tool | 说明 |
|---|---|---|---|
| 高层 Franka | `capx/integrations/franka/control.py` | `get_object_pose`、`sample_grasp_pose`、`goto_pose`、`open_gripper`、`close_gripper`（仿真另有 `home_pose`） | 任务级操作；将感知、抓取采样、运动执行封装起来 |
| Privileged Franka | `control_privileged.py`、`libero_privileged.py`、`handover_privileged.py`、`spill_wipe_privileged.py`、`two_arm_lift_privileged.py`、`nut_assembly_privileged.py` | 与高层接口同名，但物体位姿可直接来自结构化仿真状态 | 用于特权信息对照/上限，不代表真实传感器可得信息 |
| Reduced Franka | `control_reduced.py`、`libero_reduced.py`、`handover_reduced.py` | `get_observation`、`point_prompt_molmo`、SAM3 text/point（或 OWL-ViT+SAM2）、`plan_grasp`、`get_oriented_bounding_box_from_3d_points`、`solve_ik`、`move_to_joints`、夹爪控制 | 将感知、几何计算、IK、关节/夹爪动作拆成细粒度 tool，供 agent 组合 |
| Reduced example-less | `control_reduced_exampleless.py`、`handover_reduced_exampleless.py` | 继承 reduced tool，删去任务不适用函数/usage examples | 研究 tool 文档/示例对 agent 影响的变体 |
| Reduced skill-library | `control_reduced_skill_library.py`、`libero_reduced_skill_library.py` | reduced tool + 9 个几何/抓取 helper：`rotation_matrix_to_quaternion`、`decompose_transform`、`depth_to_point_cloud`、`mask_to_world_points`、`pixel_to_world_point`、`transform_points`、`interpolate_segment`、`normalize_vector`、`select_top_down_grasp` | 额外暴露可复用低层技能函数 |
| R1Pro | `capx/integrations/r1pro/control.py` | 导航、视觉分割、位姿/关节、IK、抓取、视频等完整移动双臂接口 | 约 27 个函数（见下表） |

R1Pro `functions()` 中核对到的函数为：

```text
get_env_observation, segment_sam3_text_prompt, segment_sam3_point_prompt,
point_prompt_molmo, navigate_to_pose, get_robot_position,
get_robot_relative_eef_pose, get_current_eef_pose, get_current_joint_positions,
solve_ik, move_hand, move_to_joint_positions, sample_grasp_pose, grasp_object,
open_gripper, close_gripper, lift_arm, check_object_in_hand, get_object_pose,
get_sam3_mask, get_navigation_pose, find_object_base_rotate,
find_object_torso_rotate, reset_torso, save_current_observation, write_video
```

这些函数中，导航相关的是 `navigate_to_pose`、`get_robot_position`、`get_navigation_pose` 以及底盘/torso 姿态调整函数；抓取相关的是分割、目标位姿、抓取采样、IK、手部和夹爪函数。

### 3.2 CaP-X skill library

代码位置：`capx/skills/library.py`、`extractor.py`、`envs/trial.py`。

- `extract_functions()` 用正则从成功 trial 的 agent 代码中抽取顶层函数。
- `Skill` 记录 `name`、`code`、`docstring`、`occurrences`、`source_tasks`、`promoted`。
- 仅当 trial 成功且配置 `evolve_skill_library=true` 时抽取；默认 `min_occurrences=2` 后自动 promote。
- 默认持久化文件为 `.capx_skills.json`；promoted skill 通过 `inject_into_namespace()` 注入后续 agent。
- 论文提到“9 synthesized skills”，但源码没有固定注册 9 个函数；运行时数量取决于 rollout、重复出现次数和 admission 条件。

因此 CaP-X 的动态 skill 不是另一套机器人专属原语库，而是建立在各 wrapper 已暴露 tool 之上的可复用组合程序。不同 task wrapper 会改变可用 tool 集合，skill library 文件则按实验/工作目录持久化。

## 4. ASPIRE

### 4.1 原生 tool 与机器人差异

ASPIRE 的 R1Pro 集成位于 `aspire/sim/cap/integrations/r1pro/control.py`，`functions()` 暴露约 27 个函数，函数清单与上面的 R1Pro 清单一致（环境观测、SAM/Molmo 分割、导航、机器人位姿/关节、IK、抓取、录像和状态保存）。LIBERO/Franka 等任务通过各自 integration 暴露操作和视觉/运动 API；BEHAVIOR 移动双臂任务使用 R1Pro 专用 API 与 `.claude/behavior/skills/r1pro-api.md` 指南。

ASPIRE 的 integration 文件布局基本复用 CaP-X：Franka 有高层、privileged、reduced、example-less、skill-library 及按任务（LIBERO、handover、spill-wipe、two-arm-lift、nut-assembly）的变体，R1Pro 是移动双臂专用的一套。因而机器人差异主要体现为：Franka 提供机械臂末端/关节和夹爪工具，R1Pro 额外提供底盘导航、机器人位置、torso/base 旋转和移动中的观测工具；并不存在一套对所有机器人完全相同的可调用 API。

ASPIRE 的静态 skill 文档包括：

- LIBERO：`.claude/libero/skills/grasp.md`、`localize.md`、`transport.md`、`manipulation.md`。
- BEHAVIOR：`.claude/behavior/skills/grasping.md`、`navigation.md`、`perception-and-search.md`、`r1pro-api.md`、`radio-table-tasks.md`、`interactive-policy.md`、`search.md`、`time-budget.md`、`system-pipeline.md`。

其中许多 BEHAVIOR 文件是 Placeholder/Registry，用于给 agent 提供流程约束或索引，不能当作 Python tool。

### 4.2 ASPIRE 的动态、可复用 skill

代码位置：`aspire/sim/cap/skills/library.py`、`extractor.py`、`claude_integration.py`、`envs/trial.py`。机制与 CaP-X 类似：从成功 trial 抽取函数、记录来源和出现次数、验证后持久化并注入后续上下文；ASPIRE 论文进一步强调 coordinator–actor、failure-trace attribution、validated repair、skill admission 和 evolutionary search，只接纳具有跨任务/环境复用价值的修复模式。

论文 Appendix A 的 skill taxonomy（不是固定的 Python 注册表）包括：

1. debugging；
2. localization/disambiguation；
3. navigation：Multi-Angle Approach、Waypoint Hopping、Exploration-Based Search；
4. strategic grasping：OBB-aligned bottle grasp、thin-object push、post-close grasp verification；
5. motion primitives：push、knob turning、drawer opening；
6. scene reasoning：OBB axis semantics、container disambiguation；
7. perception/prompting；
8. execution/recovery。

这些 skill 由原生 tool（分割、点云/位姿、导航、IK、夹爪、观测保存等）组合而成；成功修复可被 agent 生成并保存，故“原生 tool”和“agent 生成 skill”是不同来源、不同生命周期的对象。

## 5. ASPIRE `nav to pose` 与 CuRobo 避障（关键核查）

R1Pro 的公开 tool `navigate_to_pose` 位于 `aspire/sim/cap/integrations/r1pro/control.py`（约 1143–1169 行）：读取当前 pose，将目标与当前 pose 插值成 5 个 waypoint，逐个调用环境 `_navigate_to_pose`；任一 waypoint 成功即返回，不保证一次调用严格到达原始目标。

环境层 `aspire/sim/cap/envs/simulators/r1pro_b1k.py`（约 459–477 行）调用 controller 的 `_navigate_to_pose` generator，并逐步 `self.step(a)`。

实际 OmniGibson/B1K 实现（ASPIRE 工作树中的 b1k gitlink 在本机未展开；同版本展开副本可核对 `/home/lyt/benchmark_new/cap-x/capx/third_party/b1k/OmniGibson/omnigibson/action_primitives/starter_semantic_action_primitives.py`）：

1. `_navigate_to_pose()` 把 2D 目标转换为 `base_footprint_link` 目标；
2. 调用 `_plan_joint_motion(..., embodiment_selection=CuRoboEmbodimentSelection.BASE)`；
3. `_plan_joint_motion()` 调用 `_motion_generator.update_obstacles()`、`compute_trajectories()`、`path_to_joint_trajectory()`，并用 `max_inter_dist=0.01` 插值执行。

`CuRoboMotionGenerator.update_obstacles()`（`.../omnigibson/action_primitives/curobo.py`）遍历 `robot.scene.objects`、每个 `obj.links` 和 `link.collision_meshes`，读取 collision mesh 的 `prim_path`、`points`、`faces`、scale 与 pose，构造 CuRobo `Mesh`/`WorldConfig`；地面还直接从 `og.sim.floor_plane.prim` 读取 mesh。因此 R1Pro 底盘导航的碰撞世界使用仿真场景对象 collision geometry（包括 floor/USD 资产），不是仅由相机观测点云在线重建。

ASPIRE 另有 `aspire/sim/cap/integrations/motion/curobo_api.py` 的 `create_curobo_world_from_depth*()` 和 `create_curobo_world_from_pointcloud()`，以及 `plan_to_grasp_poses()`；这些接口主要服务机械臂抓取规划，可选择 `use_world_collision`，不能据此改写 R1Pro 底盘 `navigate_to_pose` 的障碍物来源。相机 RGB-D/点云主要用于 SAM 分割、目标/桌面位姿、导航 docking pose 计算和抓取感知。

**可迁移性结论：** 仿真中的 R1Pro 导航避障依赖 simulator scene collision geometry，属于 privileged world model。若直接把同一实现搬到真实场景且不提供等价的地图/碰撞模型，CuRobo 无法获得完整障碍物，因而不能宣称具备真实环境避障能力；需要额外接入深度点云/激光建图、在线碰撞几何重建或人工地图，并处理感知噪声和动态障碍。导航目标定位仍可由视觉观测完成，但这不等于导航避障完全视觉化。

## 6. 仿真任务与 Benchmark

### 6.1 CaP-X

CaP-X 论文正文描述 CaP-Bench 的 7 个核心任务，每任务 100 trials。Robosuite 表中的精确名称为：

```text
cube_lift, cube_stack, cube_restack, spill_wipe,
two_arm_handover, two_arm_lift, nut_assembly
```

任务所需能力分别覆盖：单臂抓取与抬升、堆叠/重排、擦拭溢出物、双臂协同搬运/交接、螺母装配中的精确对准与旋拧。论文另报告 LIBERO-PRO（`libero-object`、`libero-goal`、`libero-spatial`，每 suite 10 tasks，含 pose/task perturbation），以及 BEHAVIOR-1K 的 R1Pro 任务 **Pick up Radio**、**Pick up Soda Can**；后者每 task 25 trials，并分别报告 Navigation success 与 Task success，要求主动搜索、相机/torso 调整、导航、抓取和成功验证。

### 6.2 ASPIRE

ASPIRE 仿真 benchmark family 与 CaP-X 重叠但实验协议不同：

- LIBERO-Pro：`libero-object`、`libero-goal`、`libero-spatial`；seeds 51–65 用于 skill acquisition/debug，seeds 1–50 为 held-out；并评估 LIBERO-90 skills 向 LIBERO-Pro Long 的迁移。
- Robosuite：同样的 7 个任务（上面的精确名称），每任务 100 个 held-out trials。
- BEHAVIOR-1K：**Soda Can pick-up**、**Radio pick-up**；evaluation seeds 1–25，skills 从 seeds 26–35 累积。

ASPIRE 论文还报告真实机器人（YAM 双臂平台）的 bowl placement、soda-can lifting、drawer manipulation；这是 real-robot study，不应与仿真 benchmark 混为一谈。

ASPIRE 所需技能包括：场景/目标消歧与主动搜索，多角度接近和 waypoint 导航，RGB-D/SAM 分割及 OBB 几何推理，抓取姿态选择与低分拒绝，薄物体推动、抽屉/旋钮操作，post-close/在手检测，失败归因、恢复和时间预算管理。

## 7. 代码与论文证据索引

### CaP-X 代码

- Tool wrappers：`capx/integrations/franka/*.py`、`capx/integrations/r1pro/control.py`。
- Skill extraction/persistence：`capx/skills/library.py`、`capx/skills/extractor.py`、`capx/envs/trial.py`。

### ASPIRE 代码

- R1Pro tools：`aspire/sim/cap/integrations/r1pro/control.py`。
- R1Pro simulator adapter：`aspire/sim/cap/envs/simulators/r1pro_b1k.py`。
- Skill library：`aspire/sim/cap/skills/library.py`、`extractor.py`、`claude_integration.py`、`envs/trial.py`。
- CuRobo arm APIs：`aspire/sim/cap/integrations/motion/curobo_api.py`。
- CuRobo world/collision implementation：`capx/third_party/b1k/OmniGibson/omnigibson/action_primitives/curobo.py` 与 `starter_semantic_action_primitives.py`（ASPIRE 中对应 b1k 为 gitlink）。

### 论文

- CaP-X：`paper/2603.22435v1.pdf`；CaP-Bench、LIBERO-PRO、BEHAVIOR-1K 和“9 synthesized skills”描述见正文实验章节。
- ASPIRE：`paper/2607.00272v1.pdf`；LIBERO-Pro/Robosuite/BEHAVIOR 协议和 Appendix A skill taxonomy。

## 8. 最终回答用户关切的两点

1. **ASPIRE 的 `navigate_to_pose` 并非纯相机点云避障。** 在仿真 B1K/R1Pro 路径中，CuRobo 的底盘碰撞世界由 simulator scene 的 collision meshes 和 floor geometry 构建；相机数据主要负责感知、目标定位和 docking pose。
2. **这并不意味着 ASPIRE 在真实场景“必然废了”，但原样移植会失去避障所需的世界模型。** 真实部署必须用深度/激光点云建图、在线 mesh/体素碰撞模型或人工地图替代仿真几何，并重新处理定位、动态障碍和模型误差；论文的真实机器人实验不能证明仿真 privileged 导航模块无需这些改造。

## 9. 关于“操控工具是否只有 grasp”的澄清

并不是只有 `grasp`。`grasp` 是“抓取策略/动作序列”的高层概念；实际暴露的操控接口还包括：

- 单臂 Franka：`get_observation`、视觉检测/分割、`plan_grasp`、`get_oriented_bounding_box_from_3d_points`、`solve_ik`、`move_to_joints`、`open_gripper`、`close_gripper`；高层 wrapper 还提供 `get_object_pose`、`sample_grasp_pose`、`goto_pose`。
- 双臂 Franka：`solve_ik_arm0/arm1`、`move_to_joints_arm0/arm1`、`move_to_joints_both`、两只手臂各自的 `goto_pose` 和开/关夹爪接口。
- R1Pro：除上述手臂/夹爪/IK 外，另有 `navigate_to_pose`、`get_robot_position`、`find_object_base_rotate`、`find_object_torso_rotate`、`reset_torso` 等移动与姿态工具。

### 9.1 按钮、擦拭、推/拉是怎样做的

代码中没有一个通用的 `press_button`、`push` 或 `pull` 原生函数。agent 通过“感知/几何 + IK + 关节执行 + 夹爪”的组合产生接触动作：

- 按钮/接触操作：从 RGB-D 分割或点提示得到目标像素/点云，计算目标表面点和朝向，调用 `solve_ik`，再用 `move_to_joints` 沿接近—接触—按压的多个位姿执行；按压方向和步长写在生成的 Python 中。
- 擦拭：`franka_spill_wipe.py` 的 oracle 示例先取得 spill 的 OBB，再生成 `np.arange` 网格和往返 waypoint，连续调用 `goto_pose` 在桌面高度运动。它不是调用 `wipe()` tool。
- Pull：LIBERO 示例 `franka_libero_env.py` 先对抽屉把手求 IK 并闭合夹爪，然后把目标位置改为 `grasp_pos + [0, pull_distance, 0]`，再次 `solve_ik` + `move_to_joints`，完成直线拉动；随后执行 retreat。
- Push：同样可将末端保持在接触姿态、沿物体法向或切向生成一串目标位姿，调用 IK/关节动作；ASPIRE 论文把该类程序归纳为 “thin object push” 等 skill，但仓库中没有同名的底层 `push` API。

ASPIRE 还随仓库提供了面向 agent 的文字型操作指南，例如 `.claude/libero/evosearch/skills/push-contact-tasks.md` 给出“先垂直下降到接触点、再沿 push direction 推动”、把末端目标与物体最终位置按半径错开、以及通过再次观测判断物体是否真的移动等代码模式；`.claude/libero/skills/manipulation.md` 则是抽屉、旋钮、开关和推动技能的登记/扩展模板。它们是 prompt 级知识和候选程序模板，不是 simulator 中额外注册的执行 primitive。

### 9.2 螺母装配和双臂交接的代码证据

- 螺母装配 oracle（`capx/envs/tasks/franka/franka_nut_assembly.py`）调用 `sample_grasp_pose` 获取把手抓取姿态，用两个 `get_object_pose` 得到螺母中心和方块/peg 位姿，在 Python 中计算刚体变换 `T_handle_to_center`，把该变换应用到 peg 位姿，再用 `goto_pose` 接近、插入并 `open_gripper`。所谓“装配 skill”是这段几何推理和动作序列，不是单一 `assemble_nut` tool。
- 双臂交接 oracle（`capx/envs/tasks/franka/two_arm_handover.py`）分别调用 `goto_pose_arm0`、`goto_pose_arm1`、两臂夹爪开关；先由 arm0 抓取并抬升，再移动到两臂初始位置中点，arm1 接近并闭合，最后 arm0 释放和撤回。双臂同步搬运则使用 `goto_pose_both` 或 `move_to_joints_both`。

### 9.3 tool 的实现细节到底暴露到什么程度

需要区分“提示词可见内容”和“Python 执行器实际权限”：

1. 正常 agent 提示词通过 `ApiBase.combined_doc()` 注入每个已注册函数的名称、`inspect.signature` 签名和完整 docstring（包括参数、返回值和示例）。这是 agent 设计调用的主要依据。
2. 原生 tool 的函数体、CuRobo/Pyroki 内部实现不会作为 API 文档自动发送给 agent；agent 看到的是接口契约，不是实现源代码。
3. 动态 promoted skill 则不同：`format_skills_for_prompt()` 会把 skill 的 docstring、来源任务、出现次数以及完整函数源码放进 prompt；`inject_into_namespace()` 还会 `exec` 这些源码，使其成为可直接调用的 Python 函数。因此 agent 可以参考和复用“以前 agent 生成的 skill 源码”，但不等于看到了原生 `goto_pose`/CuRobo 的源码。
4. ASPIRE 的 `SimpleExecutor` 明确把 `env`、`APIS`、`INPUTS` 放入执行全局，并允许导入已安装 Python 包；代码注释甚至写明可直接与 `env` 交互。也就是说，从实现权限上看，生成代码并非操作系统级沙箱中的纯函数调用。实验规约要求只使用暴露 API、不要读取 simulator ground truth，但这是约束/协议而非 Python 语言层面的强制隔离；如果 agent 代码主动访问 `env` 的内部字段或导入仿真模块，就可能绕过“仅 API”意图，应在复现实验时单独审计。

需要注意，仓库中没有预先提交一个固定内容的 `.capx_skills.json` 动态库；该文件由启用 `evolve_skill_library` 的成功 trial 在运行目录生成。静态 `.claude/.../skills/*.md` 和论文 Appendix A 的示例不能直接等同于当前 checkout 中已经存在的可执行 skill 集合。

### 9.4 “agent 怎么会控制机器人”——实际闭环

这里的“学会”主要是 LLM 在 trial 中生成、执行、修复 Python 控制程序，而不是端到端训练一个关节策略网络：

```text
任务文字 + API 签名/docstring +（已有 promoted skills）
        ↓ LLM 生成 Python
感知 tool 得到 RGB-D/分割/点云/位姿
        ↓ 几何计算（numpy/scipy，可由 agent 自己写）
IK/轨迹接口得到关节目标
        ↓ move_to_joints / goto_pose / gripper / navigation
仿真执行与 reward/trace/错误反馈
        ↓ 多轮重生成、修复；成功代码抽取为 skill 并持久化
```

因此新操控技能的创造路径是：agent 将已有低层接口组合成一个带名字的 Python 函数（例如沿把手方向拉动、分段按压、OBB 对齐抓取），在任务中执行并成功；skill library 从成功代码中抽取顶层函数，按出现次数/跨任务来源晋升，再以文档和源码形式提供给后续 agent。它不会自动发明新的底层执行器或新的机器人驱动协议；若缺少合适的 IK、关节控制、夹爪或观测 tool，单靠 skill library 不能凭空控制机器人。

## 10. 与自有项目基础 tool 的对应关系和边界

如果自有项目暴露了与原版相同的最小闭环：`get_observation`/视觉定位、`solve_ik`、`move_hand` 或 `move_to_joints`、夹爪开关，以及必要的状态反馈，那么从“程序表达能力”看，可以复现原版大多数桌面非 pick-and-place benchmark 的动作序列。原版代码本身就是把这些基础接口组合成按压、擦拭、拉抽屉、螺母插入和双臂交接。

但不能把这句话理解为“所有非 pick-and-place 都只要 IK 就自动解决”：

- IK 只回答“给定末端位置和姿态，求一组关节角”，不决定接触点、运动方向、按压力度、推/拉距离或动作时序。
- `goto_pose`/`move_to_joints` 通常是位置/关节目标执行，不是力控或阻抗控制；原版 benchmark 依赖仿真接触模型容忍一定的位姿穿透，真实按钮、抽屉和旋钮可能需要力/触觉反馈。
- 方向和姿态不是 IK 自动推断的。agent 必须从分割点云、OBB、表面法向、任务文字或先前 skill 中计算/选择 quaternion；原版 oracle 中大量方向是显式写死的 quaternion 或位移向量。
- 原版 Robosuite 的 `goto_pose` 路径主要是逐次 IK + blocking joint control，许多中间姿态没有完整的全身碰撞规划；双臂交接 prompt 甚至要求 agent 自己分解 waypoint 并留出碰撞间隙。
- 只有特定导航路径使用 CuRobo 底盘世界模型；机械臂是否使用 CuRobo、是否启用环境碰撞，取决于具体 integration。不能从存在 `solve_ik` 推出已经有避障轨迹规划。

因此，若你的项目 tool 集合只有 `solve_ik` 和 `move_hand` 而没有可靠观测、姿态/方向计算、夹爪状态和反馈，那么它只能执行预先给定的 waypoint，不能独立完成原版所展示的完整非 pick-and-place 技能。

## 11. ASPIRE 论文实验逐图逐表解读：如何评测“自进化”

### 11.1 图 1：系统流程图（方法结构，不是性能实验）

图 1 展示 coordinator–actor 架构：coordinator 管理共享 skill library，并为每个任务派生 actor；actor 生成、执行、调试和修复机器人 Python 程序；执行引擎记录每个 perception/planning/grasp/control primitive 的输入、输出、返回状态和关键帧；验证过的修复交给 coordinator 审核后写入共享库；后续任务把 skill 作为上下文提示。Evolutionary search 则在同一任务上产生多个候选程序，按执行结果和失败 trace 继续生成下一代。该图证明的是“经验如何流动”，不提供成功率。

### 11.2 图 2：BEHAVIOR-1K Radio 的单次 trace-debug case study

这是定性案例，不是总体统计。任务是移动 R1Pro 找到并拾取 radio。初始程序已经通过视觉定位找到 radio，但把底盘目标放在桌边碰撞缓冲区内，`navigate_to_pose` 多次返回 `PLANNING_ERROR`。agent 从逐 primitive trace 判断：感知和抓取不是故障源，问题是导航目标不可行；随后生成 Multi-Angle Approach，围绕目标尝试 180°、±90°、±45° 等接近方向，找到可行侧后重新观察和抓取，最终 reward=1。这个例子展示了“trace attribution → 定向 repair → 验证 → skill admission”，但单个成功案例不能代表平均性能。

### 11.3 图 3：skill library 的定性内容

图 3 不是固定原语清单，也没有数量或成功率统计。它展示从失败中提炼的类别和代码草图：localization（多对象 front/back/left/right 消歧、SAM prompt、置信度过滤）、navigation（Multi-Angle Approach、Waypoint Hopping、Free Exploration）、motion primitives（平面 push、knob turning、drawer opening）、strategic grasping（OBB 轴对齐、瓶子抓取、post-close/air-grasp 检查）及 scene reasoning/debugging。图中的 `push_object`、`move_to`、`set_gripper_width` 等是代表性 skill sketch，具体可执行函数仍受当前机器人 API 约束；图底部用 bowl-on-plate、drawer push/pull、can 说明仿真发现的 skill 可作为另一 embodiment 的 in-context guidance。

### 11.4 图 4 / 表 2：LIBERO-Pro 主结果

目的：测试短时域操控在三种扰动下的跨 seed 泛化。`libero-object`、`libero-goal`、`libero-spatial` 每个 suite 有 10 个任务；每个扰动轴使用 50 个 held-out seeds（1–50）；skill/debug 学习使用不重叠的 seeds 51–65；每个任务只生成一个程序，再在 held-out seeds 上执行。

表 2 的宏平均 Pos/Task 为：OpenVLA 0/0、π0 0/0、π0.5 0.25/0.01、CaP-Agent0 0.20/0.16、ASPIRE 0.77/0.67；ASPIRE 三个 suite 分别为 object 0.98/0.95、goal 0.81/0.45、spatial 0.51/0.60，总体 All=0.72。该实验测的是修复后的一个程序对 50 个不同场景的鲁棒性及对语言/空间变化的适应，不是单个场景记忆。

### 11.5 图 4 / 表 3：Robosuite 接触丰富操控

目的：测试单臂、双臂和接触/装配动作。ASPIRE 在 seeds 101–125 学习，在 seeds 1–100 上用每任务一个程序做 100-trial held-out evaluation；two-arm 任务为双臂。

| 任务 | CaP-Agent0 | ASPIRE |
|---|---:|---:|
| cube_lift | 0.97 | 0.97 |
| cube_stack | 0.98 | 0.99 |
| cube_restack | 0.89 | 1.00 |
| spill_wipe | 1.00 | 0.99 |
| two_arm_handover | 0.20 | 0.92 |
| two_arm_lift | 0.74 | 0.71 |
| nut_assembly | 0.00 | 0.09 |
| Mean | 0.68 | 0.81 |

ASPIRE 对 lift/stack/wipe 接近饱和，对 handover 从 20% 提升到 92%；但 nut assembly 只有 9%，two-arm lift 还略低于 CaP-Agent0，说明自进化没有解决所有精密接触问题。

### 11.6 图 4 / 表 4：BEHAVIOR-1K 长时域移动操控

目的：测试主动搜索、底盘导航、视觉重定位、抓取和成功验证的长链条。ASPIRE 在 seeds 26–35 累积 skill，在 seeds 1–25 评测；采用 incremental block-by-block code generation，每个后续 block 依据当前多模态 trace 生成。Navigation success 与最终 Task success 分开统计。

| 任务 | Human Nav/Task | CaP-Agent0 Nav/Task | ASPIRE Nav/Task |
|---|---:|---:|---:|
| Soda Can pick-up | 0.80 / 0.72 | 0.84 / 0.72 | 0.92 / 0.88 |
| Radio pick-up | 0.88 / 0.36 | 0.80 / 0.56 | 1.00 / 0.88 |

Radio 上 ASPIRE 的 Task success 从 CaP-Agent0 的 0.56 升至 0.88，Nav success 达到 1.00。Nav 与 Task 分开报告可区分移动失败和后续抓取/验证失败。

### 11.7 图 5 / 表 5–6：跨任务、长时域 zero-shot skill transfer

目的：直接测试积累经验是否让新任务变好。skill library 在 LIBERO-90 上累积；测试对象是未参与修复的 LIBERO-Pro Long 10 个任务。对每个 held-out task 只生成一个程序，测试时不再 debug、不重试、不更新 library。

表 5 的 library snapshot 为 `N∈{0,25,50,90}` 个源任务，宏平均 Pos/Task/Overall 为：

```text
N=0   : 0.000 / 0.094 / 0.047
N=25  : 0.056 / 0.218 / 0.137
N=50  : 0.138 / 0.292 / 0.215
N=90  : 0.226 / 0.383 / 0.305
```

完整 N=90 库达到约 31% overall，明显高于 CaP-Agent0 的 3.8% 和 π0.5 的 5%。图 5(b) 的平均成功率随库规模总体上升；但表 6 的逐任务结果并非单调，说明 skill 检索存在冗余、过时或不匹配条目，论文也承认长期 memory management 尚未解决。这组实验是最直接的经验累积测试：学习任务和测试任务分离，测试阶段禁止额外修复。

### 11.8 表 1：跨 embodiment 的真实机器人 skill transfer

目的：检验仿真发现的 skill 是否能作为另一套机器人/API 的调试先验，而不是把仿真程序直接部署到真实机器人。真实平台是双臂 YAM；agent 改用 Codex GPT-5.5 reasoning-xhigh。对 bowl placement、soda-can lifting、drawer push/pull，各比较不提供对应仿真 skill和提供 skill 作为上下文两组，每任务 20 次评测；指标是首次成功前 token 和最终成功次数。

| 任务 | Total tokens 无/有 skill (M) | 成功次数 无/有 skill |
|---|---:|---:|
| Put bowl on plate | 8.65 / 5.11 | 20/20 / 20/20 |
| Lift soda can | 61.94 / 6.58 | 13/20 / 19/20 |
| Open/push drawer | 334.917 / 81.67 | 0/20 / 11/20 |

有 skill 时三项任务的调试成本均下降；soda-can 成功率从 13/20 提升到 19/20；drawer 从 0/20 到 11/20。该实验支持 skill 是可迁移的失败恢复知识，但不证明仿真控制代码无需重新感知、标定和适配；论文明确称这不是直接 policy deployment。

### 11.9 图 6 / 表 7–9：组件消融与 evolutionary search

#### (a)(b) Robot execution engine 和 evolutionary search 的增益

在 LIBERO-Pro 上依次比较：(1) 不使用 robot execution engine 和 evolutionary search（仅 zero-shot Claude Opus 4.6 + 15 个 example programs）；(2) 加入 execution-engine trace debugging 和 skill library，但不做 evolutionary search；(3) 在此基础上加入 evolutionary search。图 6 的总体宏平均从约 14% 升至 62%，再升至 72%。表 7（Pos）总体行给出 0.20→0.62→0.68（raw evo）→0.77（最终 winner），表 8（Task）给出 0.09→0.61→0.59→0.67。最终 ASPIRE 列在 held-out validation seeds 66–80 上于“修复程序”和“evo 候选”间选择，再到 seeds 1–50 报告结果。

这说明最大增益来自能看到逐 primitive trace 并验证修复的执行引擎；evolutionary search 对剩余难例有额外帮助，但不是全部提升的来源。

#### 图 6(c) / 表 9：搜索迭代曲线

对低性能任务逐轮生成多个候选程序；每个候选在同一 debug seed 集执行，下一轮根据 top candidates 和 residual traces 继续提议。表 9 例如显示 `Push plate→stove` 为 0.00→0.80，`Bowl→plate` 为 0.62→0.60→0.60→0.18→0.86。图 6(c) 显示前几轮提升较快，后面仍提升但边际收益下降。表 9 的数值标注为 seeds 1–50 的 held-out success，用于展示候选随迭代的泛化进展；最终候选选择仍使用 seeds 66–80 validation，不能把每一轮 held-out 数值理解为 agent 当时可见的反馈。

## 12. ASPIRE 是否真正证明了“自进化”

论文使用四个互补证据：

1. 同任务跨 seed 泛化：每任务一个程序在 50/100 个未见 seed 上运行，检验修复是否过拟合单次场景。
2. 跨任务 library-size scaling：N=0/25/50/90 的 LIBERO-90 skill snapshot transfer 到全新 LIBERO-Pro Long，测试时禁止 debug/retry/update。
3. 机制消融：去掉 execution engine 和 evolutionary search，观察性能约从 14%→62%→72% 的增益，并用 per-task 表检查不是单一任务贡献。
4. 跨 embodiment 真实实验：仿真 skill 只作为上下文，比较真实 YAM 上的 token 成本和成功率，检验是否学到修复模式而非记住仿真坐标。

证据边界也很明确：ASPIRE 使用冻结的 Claude Opus 4.6（仿真）/Codex GPT-5.5（真实），没有更新 LLM 权重；continual/self-improving 指程序、trace 经验和 skill library 的持续积累。真实实验不是自主 lifelong loop，reset、成功检测、安全监控和标定维护仍需额外系统支持。行为表达能力受预定义 perception/planning/control API 限制；如果任务需要 API 外的新感知或控制能力，agent 只能近似、低效执行，或由人扩展 API。Evolutionary search 评测的是程序候选搜索是否提高 held-out success，不是学习新的底层动力学控制器。

严格表述应是：ASPIRE 证明了“基于执行 trace 的程序修复 + 跨任务 skill library + evolutionary program search”能够在固定 API 之内累积和迁移经验；它尚未证明 agent 可以不依赖预定义 API、碰撞模型、IK/控制器或人工安全基础设施，自主发明全新的底层机器人控制能力。
