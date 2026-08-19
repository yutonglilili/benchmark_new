# Cap-X R1Pro / Lift2 Source-Level Tool Audit

日期：2026-08-18

这份审计按函数实现逐项比较，而不是只比较 Python 签名。每个接口都检查：调用顺序、参数变换、坐标系、默认值、返回值、异常/失败分支和副作用。

## 比对边界

- 原始实现：`policies/cap-x/capx/integrations/r1pro/control.py` 与其 R1Pro simulator helper。
- 项目实现：`robolab/agent_tools/tools/`、`robolab/core/capabilities/lift2.py`、`robolab/core/runtime/isaac_lift2.py`、`robolab/core/runtime/lift2.py` 和服务 client。
- `navigate_to_pose`、`get_navigation_pose`、`find_object_base_rotate` 本轮只记录，不扩展导航行为。
- 关节数量、Lift2 TCP、夹爪机构、联合 CuRobo planner 属于机器人硬件差异；只有确实由硬件导致的差异才允许保留。

## 逐接口结论

### Observation and perception

| API | R1Pro 源码行为 | Lift2 源码行为 | 结论 |
|---|---|---|---|
| `get_env_observation` | `_env.get_observation()`，取 ego RGB，去掉额外通道；返回 RGB 和 depth | `head_camera`，RGB 截为 3 通道并转 `uint8`；depth 转 `float32`、压平单通道；`+Inf` 截为最大 finite，NaN 保留 | `head_camera` 是 Lift2 的物理 ego camera；格式和深度处理一致 |
| `segment_sam3_text_prompt` | 直接调用 `sam3_seg_fn(rgb, text_prompt=...)` | 调用同一协议；额外保存 mask overlay debug | 返回值一致；debug 是项目要求的副作用 |
| `segment_sam3_point_prompt` | `Image.fromarray(rgb)` 后调用 point client；点为 `(x,y)` | 相同；服务 client 对 HTTP/响应错误显式抛异常 | 输入输出一致；服务故障不再伪装成空结果 |
| `point_prompt_molmo` | `Image.fromarray(image)`，单对象包装为 `objects=[text_prompt]` | 相同；坐标按模型输出 scale 转换为像素；无点返回 `(None,None)` | 一致 |
| `get_sam3_mask` | 取最高 score result 的 `mask.sum()`；空列表抛 `ValueError` | 相同 | 一致 |
| `get_object_pose` | 最高 score mask；低于 0.1 返回五个 `None`；深度反投影到 world；统计离群过滤；Open3D OBB；返回 position/WXYZ/extent/points/obb | 相同流程；使用 Lift2 camera world extrinsic；过滤 invalid depth；返回五元组 | 低分、OBB quaternion WXYZ、返回结构一致；Lift2 camera 是硬件差异 |
| `sample_grasp_pose` | SAM3 阈值 0.1；OBB simple pose；Contact-GraspNet best pose；返回 simple 与 graspnet-topdown 两个成对列表；无 grasp fallback simple | 相同候选数量和顺序；使用 Lift2 TCP frame transform 与 0.1034 m finger-baseline compensation | 候选合同一致；frame transform 是 Lift2 TCP 必要差异 |

### Motion and manipulation

| API | R1Pro 源码行为 | Lift2 源码行为 | 结论 |
|---|---|---|---|
| `get_current_joint_positions` | 返回完整 simulator joint vector | 返回完整固定顺序 Lift2 20D vector | 维度由硬件决定；完整状态语义一致 |
| `get_current_eef_pose` | world pose，返回 XYZW | world physical `gripper_center` pose，转换 WXYZ -> XYZW | TCP link 是硬件差异；公开四元数顺序一致 |
| `get_robot_relative_eef_pose` | base-relative EEF pose | base-relative physical Lift2 TCP pose，返回 XYZ/XYZW tuple | 一致，TCP 是硬件差异 |
| `get_robot_position` | position、quaternion XYZW、`np.array(yaw)` | 相同 | 一致 |
| `solve_ik` | WXYZ 输入；world -> base；将 `offset_translation` 作为目标 EEF 局部平移；返回完整状态、只改目标 arm | 相同 world/base/offset 流程；Lift2 solver 和 20D state | solver/link 是硬件差异；offset 语义一致 |
| `move_to_joint_positions` | 直接构造 target action；最多 `max_steps`；每 `settle_steps` settle；误差阈值 0.005；返回 bool | 相同控制循环和阈值；Lift2 额外禁止直接修改前三个 base wheel joints | base wheel 控制方式是硬件差异；失败返回 bool 一致 |
| `move_hand` | 调 `_move_hand(... ignore_all_obstacles=True ...)`；执行后 settle；返回 planner success | 调统一 Lift2 CuRobo planner；planner 保留机器人自碰撞和关节限制、不加载外部场景；tool wrapper 执行 settle；返回 bool | 规划器联合双臂实现是 Lift2 差异；公开行为一致 |
| `grasp_object` | 空姿态返回 False；open；首次 IK 目标为 `grasp_position + [0,0,-.02]` 且 offset `[0,0,-.02]`；200 步关节动作；settle；3 cm 误差纠偏；close；settle；lift；R1 不检查低层 bool 并不抛异常 | 同一顺序；候选列表额外按索引选择一对；Lift2 TCP 不做 R1 link rotation；不做不存在的 torso reset；低层 False 只打印 warning，继续原流程 | 非硬件的异常中断已移除；标准行为一致 |
| `lift_arm` | 复制当前 joints，arm 0/1 对应 R1 shoulder index 减 0.4；执行约 20 步；返回 None，不把低层 False 转异常 | Lift2 shoulder index 减 0.4；执行完整关节动作；False 只 warning；返回 None | index 是硬件差异；失败语义一致 |
| `open_gripper` | `_open_close_gripper(... max_steps=100, open=True)`；返回 None | `command_gripper(... fraction=1.0, max_steps=100)`；native command 转换；返回 None | 夹爪方向是硬件差异；公开语义一致 |
| `close_gripper` | `_open_close_gripper(... max_steps=100, open=False)`；返回 None | `command_gripper(... fraction=0.0, max_steps=100)`；真实接触状态追踪；返回 None | 夹爪方向和接触实现是硬件差异；公开语义一致 |
| `check_object_in_hand` | settle 后查询 simulator assisted-grasp object reference；不是夹爪开度 | 查询 Lift2 双指接触并维护 held-object reference；open/reset 清除 | assisted-grasp 语义一致，检测实现是硬件差异 |

### Artifact APIs

| API | R1Pro 源码行为 | Lift2 源码行为 | 结论 |
|---|---|---|---|
| `save_current_observation` | 保存 ego RGB 和 external RGB；返回 None | 保存 `head_camera` 和 `over_shoulder_left_camera`，安全清理文件名；返回 None | camera 名称是 Lift2 硬件差异；双图语义一致 |
| `write_video` | 写 `rgb`、`ego`、`left_wrist`、`right_wrist` 四路 | 写同四路，并将项目 frame buffers 映射到对应 suffix | 路数和公开命名一致 |

## 本轮实际修复

1. `grasp_object()` 首次 IK 恢复 R1Pro 的 `offset_translation=[0,0,-0.02]`。
2. `grasp_object()` 的低层 `move_to_joint_positions() == False` 不再异常中断，恢复 R1Pro 的 settle、纠偏、闭合、抬臂流程。
3. `lift_arm()` 的低层 False 不再异常中断，恢复 R1Pro 的 None/继续执行语义。
4. `grasp_object()` 对 Agent 误传候选列表时按相同索引选择一对姿态；标准单姿态输入不变。
5. SAM3 文本服务通信错误不再返回空检测；只有服务正常返回空列表才表示无检测。
6. Tool contract 明确标注：grasp pose 为 XYZW，OBB quaternion 为 WXYZ，sample 返回成对候选列表。

## 当前仍然明确属于 Lift2 的差异

- 20D 而不是 R1Pro 28D joint vector；
- `joint4 + 双臂` 的统一 CuRobo active cspace；
- Lift2 `gripper_center` TCP 与 Contact-GraspNet frame compensation；
- Lift2 双指接触/held-object 追踪；
- Lift2 base wheel 不能通过 joint target API 控制；
- Lift2 没有 R1Pro torso reset API。

## 验证

```text
/home/sim/miniconda3/envs/lyt_isaac50/bin/python -m pytest -q
134 passed
git diff --check
compileall 通过
```

