# CaP-X R1Pro / Lift2 API 对齐报告

日期：2026-08-18

## 结论

本轮按原始 `R1ProControlApi` 的实际源码合同重新审计并修改 Lift2。审计范围包括函数签名、参数默认值、四元数顺序、返回结构、失败语义、副作用和 RoboLab bridge 是否执行真实动作。

- 用户列出的同名 API 函数签名已与 R1Pro 对齐。
- `get_lift_position` 已从 agent API 和 bridge 根部完全删除；`move_lift` 直接读取完整关节状态的索引 3 检查 joint4。
- `navigate_to_pose` 本轮未修改。
- `segment_sam3_text_prompt` 和 `segment_sam3_point_prompt` 保留 Lift2 debug 图保存。
- `move_hand` 已接入项目拥有的统一 Lift2 CuRobo planner，覆盖 `joint4 + 左右 6DoF arm`、整机自碰撞、关节限制、另一臂状态和 held-object attachment；公开行为继续忽略外部场景障碍。
- 所有 canonical tool ID 使用 `lift2.*@1`；R1Pro 只作为本报告和冻结合同中的功能参考。
- Tool Session、感知服务、CuRobo 和 Contact-GraspNet 资产均由项目拥有，不再读取 `policies/` 下的 R1Pro 源码或模型路径。

## 公开坐标和关节合同

| 接口 | R1Pro | 修改后的 Lift2 |
|---|---|---|
| `get_current_eef_pose` | `(XYZ, quaternion_xyzw)` | 相同 |
| `get_robot_relative_eef_pose` | `(XYZ, quaternion_xyzw)` | 相同，不再返回拼接的 7D WXYZ 数组 |
| `get_robot_position` | `(XYZ, quaternion_xyzw, yaw)` | 相同 |
| `move_hand` | 输入 `(XYZ, quaternion_xyzw)` | 相同 |
| `sample_grasp_pose` / `grasp_object` | 姿态为 XYZW | 相同 |
| `solve_ik` | 输入 quaternion WXYZ | 相同；这是原 R1Pro 唯一保留 WXYZ 的公开运动接口 |
| `get_object_pose` | 物体 OBB quaternion WXYZ | 相同；它不是手部目标姿态 |
| `get_current_joint_positions` | 完整机器人关节向量 | Lift2 返回完整 20D 向量 |

Lift2 20D 固定顺序：

```text
0..2   joint1, joint2, joint3                    底盘轮关节
3      joint4                                    双臂平台升降
4..9   left_joint11 .. left_joint16              左臂
10..15 right_joint21 .. right_joint26            右臂
16..17 left_joint17, left_joint18                 左夹爪
18..19 right_joint27, right_joint28               右夹爪
```

与 R1Pro 文档一致，base joint 不允许通过 `move_to_joint_positions` 直接修改。Lift2 的底盘 action 是速度控制，不是虚拟 base position joint，因此直接修改会抛出 `ValueError`，底盘移动仍使用导航 API。

## 逐 API 对比

| API | R1Pro 实际行为 | 修改后的 Lift2 | 状态 |
|---|---|---|---|
| `get_env_observation` | ego RGB `uint8 (H,W,3)`；depth `float32 (H,W)`；`+inf` 截为最大有限深度，NaN 保留 | 使用 `head_camera`，类型、shape 和无穷深度处理相同 | 对齐 |
| `segment_sam3_text_prompt` | 返回 SAM3 result list | 返回相同；另外保存 mask overlay debug | 按用户要求保留 debug |
| `segment_sam3_point_prompt` | 返回 SAM3 result list | 返回相同；另外保存 mask overlay debug | 按用户要求保留 debug |
| `get_sam3_mask` | 返回最高分 mask 的 `mask.sum()` 标量；无检测抛 `ValueError` | 已从完整 bool mask 改成像素数标量；无检测抛相同错误 | 对齐 |
| `get_object_pose` | SAM 阈值 0.1；低分返回五个 `None`；Open3D 统计离群过滤和 OBB；返回 WXYZ | 阈值、失败返回、离群过滤、OBB 和五元组已对齐；点云仍使用 Lift2 相机真实外参 | 对齐 |
| `sample_grasp_pose` | 只接收 `object_name`；低分 `(None,None)`；无 GraspNet 结果回退 simple pose；成功返回 simple + GraspNet-position/top-down 两组 | 签名、阈值、fallback、候选数量和 XYZW 返回已对齐；top-down 旋转按 Lift2 `+X` approach TCP 定义；CG 原点到 Lift2 finger baseline 保留 0.1034 m 物理补偿 | 对齐，保留必要机器人几何差异 |
| `grasp_object` | 空姿态返回 `False`；open；IK（首次调用使用 TCP-local `[0,0,-0.02]` offset）；200 步移动；settle；3 cm 到位检查和纠偏；close；settle；lift；reset torso | 完整移植同一流程；Lift2 TCP 已是物理 `gripper_center`，不重复 R1 gripper-link 旋转补偿；忽略不存在的 torso reset；额外接受 `sample_grasp_pose` 的候选列表并按相同索引选一对 | 对齐，保留必要机器人结构差异 |
| `get_current_joint_positions` | 返回完整 28D articulation 状态 | 返回上述完整 20D Lift2 articulation 状态，包含底盘、joint4、双臂和双夹爪 | 对齐 |
| `get_current_eef_pose` | world XYZ + XYZW | 已由 WXYZ 改为 XYZW | 对齐 |
| `get_robot_relative_eef_pose` | base-relative `(XYZ, XYZW)` tuple | 已由拼接 7D WXYZ 改为相同 tuple | 对齐 |
| `solve_ik` | 参数名、默认 offset、WXYZ 输入、返回完整关节向量，未选关节保持 | 签名和默认值相同；返回完整 20D，只改选中 6DoF arm；offset 在 Lift2 TCP 局部 frame 中应用 | 对齐，保留 TCP link 差异 |
| `move_to_joint_positions` | `max_steps=20, settle_steps=10`；完整 joint target；返回 bool | 默认值和完整向量相同；真实下发双臂、joint4 和夹爪并检查到位；base 变化按 R1 文档拒绝 | 对齐 |
| `lift_arm` | 只接收 `arm`；对应 shoulder joint 固定减 0.4；返回 `None` | 删除额外 `distance`；对 Lift2 对应第一臂关节减 0.4；返回 `None` | 对齐 |
| `open_gripper` | 最多 100 步打开并等待 | 最多 100 步，真实转换 CaP-X `1=open` 到 RoboLab native `0=open`，检查 finger joint 到位 | 对齐 |
| `close_gripper` | 最多 100 步闭合并等待 | 最多 100 步，真实转换 CaP-X `0=closed` 到 RoboLab native `1=close`；闭合或真实双指接触即完成 | 对齐 |
| `check_object_in_hand` | 查询 OmniGibson assisted-grasp 持有对象引用；不是看夹爪开度 | 删除“开度大于 0 即抓住”的错误逻辑；只有最近是 close 且两个指端对同一任务物体有真实接触才建立/返回 held-object 状态；open/reset 清除 | 对齐到 RoboLab 可实现的 assisted-grasp 语义 |
| `get_robot_position` | XYZ、XYZW、yaw scalar array | 已由 WXYZ 改为 XYZW，并返回 scalar array yaw | 对齐 |
| `find_object_base_rotate` | 当前 yaw 开始，每次累计 +0.5 rad；SAM score 必须 `>0.1` | 累计旋转和严格阈值已对齐 | 对齐 |
| `save_current_observation` | 保存 ego `<name>_rgb.png` 和外部 `<name>_external_rgb.png`；返回 `None` | ego=`head_camera`；external=`over_shoulder_left_camera`；保存两张并返回 `None` | 对齐 |
| `write_video` | 写 `rgb` external、`ego`、`left_wrist`、`right_wrist` 四路 | 同样四路和同样 suffix；主 `rgb` 映射外部 over-shoulder 相机 | 对齐 |
| `move_hand` | 输入 XYZW；OmniGibson `_move_hand` 调 cuRobo；`ignore_all_obstacles=True` 会忽略外部场景障碍，但保留机器人模型、自碰撞和关节限制规划 | 一个统一 Lift2 planner 管理 joint4 和双臂；目标手受 terminal pose 约束，另一手保留当前目标但参与整机自碰撞；忽略外部场景，支持 held-object attachment，执行完整联合轨迹 | 对齐，保留 Lift2 联合双臂实现差异 |
| `move_lift` | R1Pro 无此 API；其 torso API 控制躯干 | Lift2 真实控制 joint4 双臂平台并检查限位/到位；是否暴露由 task `agent_tools` 决定 | Lift2 必要能力 |
| `get_lift_position` | 无 Lift2 对应需求 | 未进入项目 Registry；读取 joint4 使用 `get_current_joint_positions()[3]` | 不存在 |
| `navigate_to_pose` | R1Pro waypoint/fallback 导航 | 未进入项目 Registry、任务 allowlist 或 Agent adapter | 本轮排除 |

## Registry 和任务暴露

项目只有一个 Lift2 Tool Registry。任务通过 `task.py` 的 `agent_tools` 精确声明 canonical IDs，Session 据此绑定一个 `BoundToolPool`；不存在按 Agent 框架划分的 perception/manipulation/navigation API 实现。CaP-X 只通过单个 `Lift2ToolPoolApi` 转发已经绑定的函数。

`apple_plate.py` 当前声明 20 个工具，不包含 `navigate_to_pose` 或 `move_lift`。其他任务可以从项目 Registry 选择能力，但 Agent adapter 不能自行增删 task allowlist。

## 测试证据

完整项目测试：

```bash
/home/sim/miniconda3/envs/robolab50/bin/python -m pytest -q
```

结果：`134 passed`。原 Lift2/CaP-X 基线子集单独复跑结果为 `56 passed`。

覆盖包括：深度和 SAM 返回合同、SAM debug、副低分失败、Open3D OBB 合同、GraspNet 默认参数、simple fallback、CG/TCP 坐标、完整抓取纠偏序列、20D 关节顺序、XYZW/WXYZ 边界、IK 保持未选关节、base 修改拒绝、夹爪命令方向、双指真实接触、平台限位、搜索阈值、双图保存和四路视频后缀。

额外真实检查：

- 在不包含 `policies/` 的隔离项目副本中成功创建全部 24 个工具的 `Lift2ToolSession` 和 manifest v2；
- 使用真实 CUDA CuRobo 创建统一 Lift2 planner，左臂 same-pose 和右臂 5 mm 目标均成功生成 `(38, 13)` 轨迹；
- 从项目 `third_party/contact_graspnet_pytorch` 成功加载真实 checkpoint，并完成一次合成 depth/segmentation 推理；
- `compileall` 和 `git diff --check` 通过。

本轮没有运行完整 `apple_plate` Agent episode；该路径还需要可用的外部 Molmo OpenAI-compatible runtime。

## `move_hand` CuRobo 实现

项目当前使用一个 `Lift2ArmMotionPlanner`，active cspace 固定为 `joint4 + 左右 6DoF arm`，tool frames 固定为 `left_gripper_center` 和 `right_gripper_center`。Lift2 robot YAML、URDF、collision spheres、self-collision ignore matrix 和 attachment links 均位于项目 `assets/robots/ARX-lift2/`。

规划策略固定为：

- 32-step TrajOpt，不启用 graph planning；
- 128 IK seeds、4 TrajOpt seeds、最多 100 个目标尝试、60 秒 timeout；
- 最大相邻 joint waypoint 差为 0.01；
- `robot_self_only` collision world，不加载 floor、桌面、墙体或任务物体；
- 左右臂共享一个序列化 planner，另一臂参与自碰撞；
- 根据 Lift2 双指接触 held-object 状态，把抓持物 attach 到对应手臂 link。

CuRobo 只服务 `move_hand`。`solve_ik`、`move_to_joint_positions`、`grasp_object` 和 `lift_arm` 保持原有项目实现和公开语义。
