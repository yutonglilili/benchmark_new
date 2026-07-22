# ARX Lift2 移动双臂任务适配计划

## 当前目标

RoboLab 统一走“场景提供 mount，IsaacLab 负责 spawn 机器人”的路线：

```text
task.py
  -> robot_profile
      -> mounted_single_arm：读取单臂 mount，spawn Droid/Franka 单臂
      -> arx_lift2_dual_arm_mounted：读取 Lift2 mount，spawn ARX Lift2 双臂
```

不再尝试绑定完整场景 USD 里已经 payload 进去的 Lift2 articulation。原因是 IsaacLab 的 `ArticulationCfg` 在同一轮 scene 初始化里绑定场景内部 articulation 时，对 scene spawn 顺序、payload 展开时机和 articulation root path 都很敏感，容易出现 `Could not find prim`。

## 场景约定

Lift2 场景里只放机器人 spawn marker，不放真实 Lift2 机器人。

推荐 marker 名称：

```text
/World/lift2_mount
```

当前 kitchen 场景使用：

```text
/World/lift2_mount_bbox
```

route 会兼容这两个名字。marker 可以是透明 bbox，也可以最终设成 invisible；它不应加入 `contact_object_list`，不应有 collision 或 rigid body。

## task.py 约定

机器人选择写在具体 task 文件里，不增加命令行参数。

Lift2 第一阶段示例：

```python
robot_profile = RobotProfileCfg(
    route=ARX_LIFT2_DUAL_ARM_MOUNTED_ROUTE,
    name="lift2",
    mount_name="lift2_mount_bbox",
    default_arm="left",
    active_arms=("left", "right"),
    active_base=False,
    camera_mode="fixed",
)
```

`active_base=False` 只表示第一阶段不开放底盘动作；Lift2 本体仍然有底盘 joint，当前 route 用阻尼保持。

## 动作与 skill

任务层保留高层 `skill_plan`，例如：

```python
skill_plan = [
    grasp(object="orange1", arm="left"),
    place(object="orange1", target="plate_small", arm="left"),
]
```

如果 skill 不写 `arm`，执行层应该读取 `robot_profile.default_arm`。双臂任务必须允许在 task.py 里显式指定左臂或右臂。

第一阶段 action space：

```text
lift
left_arm
left_gripper
right_arm
right_gripper
```

暂不暴露底盘 `xyyaw`，后续再从 `xyyaw` 转到底盘三轮 joint。

## 代码分层

```text
robolab/core/task/robot_profile.py
  定义 mounted_single_arm 和 arx_lift2_dual_arm_mounted 两条 route

robolab/registrations/example/full_scene_auto_env_registration.py
  统一入口：加载 task，读取 robot_profile，分发 route，补灯光/背景/相机，创建 env cfg

robolab/registrations/routes/mounted_single_arm.py
  单臂 route：读取单臂 mount，spawn Droid/Franka

robolab/registrations/routes/arx_lift2_dual_arm_mounted.py
  Lift2 route：读取 lift2_mount/lift2_mount_bbox，spawn Lift2 USD

robolab/robots/lift2.py
  Lift2 USD、joint group、action cfg、proprioception obs、contact gripper、spawn cfg
```

## 重要实现点

Lift2 USD 的 spawn 根节点和 articulation root 不是同一个 prim：

```text
spawn prim: {ENV_REGEX_NS}/robot
articulation root under spawned USD: /Geometry/base_link
```

所以 `ArticulationCfg` 必须同时设置：

```python
prim_path="{ENV_REGEX_NS}/robot"
articulation_root_prim_path="/Geometry/base_link"
spawn=UsdFileCfg(usd_path=LIFT2_USD_PATH)
```

这比把 `prim_path` 直接写成 `/robot/Geometry/base_link` 更正确，因为 `prim_path` 同时也是 USD spawn 的目标路径。

## 后续风险

- Lift2 的 z offset 可能需要微调。当前 route 把 mount 当成地面 footprint origin，并给 robot root 加 `z=0.168`。
- 如果后续视频不想显示 mount，需要把 marker 或其 visual 子节点设成 `visibility = "invisible"`。
- 双臂 IK 不能复用 Droid/Franka 的 `panda_joint.*` 逻辑，需要左右臂独立 planner 或 waypoint controller。
- 后续加底盘时，需要实现 `xyyaw -> joint1/joint2/joint3` 的转换，并决定底盘动作和双臂动作的同步策略。
