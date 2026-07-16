# 数据存储和输出

默认情况下，proprio 数据会记录到 hdf5 文件中。要开启图像数据记录，需要将 `robolab.constants.RECORD_IMAGE_DATA` 设置为 True。

## 单环境与多环境记录

RoboLab 支持每个任务运行多个并行环境。记录系统同时处理两种情况：

**单环境**（`--num_envs 1`，默认）：

- 每个 run 一个 episode，写入 `run_{run_idx}.hdf5` 中的 `demo_0`
- 视频：`{instruction}_{run_idx}.mp4`
- 子任务日志：`log_{run_idx}_env0.json`

**多环境**（`--num_envs N`）：

- 每个 run 有 N 个并行 episode，全部写入 `run_{run_idx}.hdf5`，从 `demo_0` 到 `demo_{N-1}`
- 每个 `demo_i` 对应 `env_id=i`，并拥有独立轨迹数据
- 视频：`{instruction}_{run_idx}_env{env_id}.mp4`（每个 env 一个）
- 子任务日志：`log_{run_idx}_env{env_id}.json`（每个 env 一个）
- 每个 env 都有自己的 subtask state machine、event tracker 和 termination state
- Envs 独立终止 — 当某个 env 成功时，它会冻结，而其他 env 继续运行
- HDF5 记录使用 auto-flush（每 500 steps）并发 per-env streaming — 每个 env 的 buffer 会 flush 到自己的 demo，不干扰其他 env
- 总 episode 数 = `num_runs * num_envs`

> **提示：** 若要获得更多 episodes，优先增加 `--num_envs`。只有当目标 `num_envs` 超出 GPU 显存时，才增加 `--num-runs`（默认 1）。例如，当显存只能容纳 12 个 env 但你想运行 24 个 episode 时：`--num_envs 12 --num-runs 2`。

`episode_results.jsonl` 会独立跟踪每个 env，并为每个 env 提供唯一 `episode` ID（`run_idx * num_envs + env_id`）和 `env_id` 字段。每一行都是一个自包含 JSON 对象（JSONL 格式），适合安全的 append-only 写入。

## 输出目录结构

```text
output/
└── <output_folder>/
    ├── episode_results.jsonl
    ├── <ENV_NAME>/
        ├── run_0.hdf5                       # Run 0 data (demo_0..demo_{N-1} for N envs)
        ├── run_1.hdf5                       # Run 1 data (if num_runs > 1)
        ├── log_0_env0.json                  # Run 0, env 0 subtask log
        ├── log_0_env1.json                  # Run 0, env 1 subtask log
        ├── {instruction}_0_env0.mp4         # Run 0, env 0 observation video
        ├── {instruction}_0_env0_viewport.mp4
        ├── {instruction}_0_env1.mp4         # Run 0, env 1 observation video
        ├── {instruction}_0_env1_viewport.mp4
        └── env_cfg.json
```

关于 `ENV_NAME`，见 [environment registration](environment_registration.md)。

## HDF5 数据结构

每个 `run_{i}.hdf5` 文件包含以下层级结构（`h5glance run_0.hdf5`）：

```text
└data (2 attributes)
  ├demo_0 (2 attributes)
  │ ├actions      [float32: 470 × 8]
  │ ├ee_pose
  │ │ ├position         [float32: 470 × 3]   # EE (base_link) position, relative to env origin
  │ │ ├orientation      [float32: 470 × 4]   # world-frame quaternion (wxyz)
  │ │ ├linear_velocity  [float32: 470 × 3]   # world frame
  │ │ └angular_velocity [float32: 470 × 3]   # world frame
  │ ├initial_state
  │ │ ├articulation
  │ │ │ └robot
  │ │ │   ├joint_position [float32: 1 × 13]
  │ │ │   ├joint_velocity [float32: 1 × 13]
  │ │ │   ├root_pose      [float32: 1 × 7]
  │ │ │   └root_velocity  [float32: 1 × 6]
  │ │ ├rigid_object
  │ │ │ ├banana
  │ │ │ │ ├root_pose      [float32: 1 × 7]
  │ │ │ │ └root_velocity  [float32: 1 × 6]
  │ │ │ ├bowl
  │ │ │ │ ├root_pose      [float32: 1 × 7]
  │ │ │ │ └root_velocity  [float32: 1 × 6]
  │ │ │ └rubiks_cube
  │ │ │   ├root_pose      [float32: 1 × 7]
  │ │ │   └root_velocity  [float32: 1 × 6]
  │ │ └cameras                              # one entry per camera sensor in the scene
  │ │   ├over_shoulder_left_camera
  │ │   │ ├position    [float32: 1 × 3]     # camera position, relative to env origin
  │ │   │ └orientation [float32: 1 × 4]     # world-frame quaternion (ROS, xyzw)
  │ │   └wrist_cam
  │ │     ├position    [float32: 1 × 3]
  │ │     └orientation [float32: 1 × 4]
  │ ├obs
  │ │ ├arm_joint_pos      [float32: 470]
  │ │ ├over_shoulder_left_camera  [uint8: 470 × 720 × 1280 × 3]
  │ │ ├gripper_pos        [float32: 470]
  │ │ └wrist_cam          [uint8: 470 × 720 × 1280 × 3]
  │ ├states
  │ │ ├articulation
  │ │ │ └robot
  │ │ │   ├joint_position [float32: 470 × 13]
  │ │ │   ├joint_velocity [float32: 470 × 13]
  │ │ │   ├root_pose      [float32: 470 × 7]
  │ │ │   └root_velocity  [float32: 470 × 6]
  │ │ └rigid_object
  │ │   ├banana
  │ │   │ ├root_pose      [float32: 470 × 7]
  │ │   │ └root_velocity  [float32: 470 × 6]
  │ │   ├bowl
  │ │   │ ├root_pose      [float32: 470 × 7]
  │ │   │ └root_velocity  [float32: 470 × 6]
  │ │   └rubiks_cube
  │ │     ├root_pose      [float32: 470 × 7]
  │ │     └root_velocity  [float32: 470 × 6]
  │ ├subtask
  │ │ ├completed  [uint8: 470]
  │ │ ├score      [float32: 470]
  │ │ └status     [uint16: 470]
  │ └bbox
  │   ├bbox_mm
  │   │ ├banana       [int16: 470 × 8 × 3]   # OBB corners in mm (relative to env origin)
  │   │ ├bowl         [int16: 470 × 8 × 3]
  │   │ └rubiks_cube  [int16: 470 × 8 × 3]
  │   └centroid
  │     ├banana       [float16: 470 × 3]      # centroid in meters (relative to env origin)
  │     ├bowl         [float16: 470 × 3]
  │     └rubiks_cube  [float16: 470 × 3]
  ├demo_1
    ....
```

## 数据结构详情

### Episodes

- **`demo_i`**：`env_id=i` 的 episode 数据。单环境模式下只有 `demo_0`。多环境模式下，每个 `run_{run_idx}.hdf5` 中都有 `demo_0` 到 `demo_{N-1}`。

### 坐标系

所有记录的**位置**都在 **env-local frame** 中，即相对于每个 env 的 scene origin（`env.scene.env_origins`）。因此，不同并行 env 之间的轨迹可以直接比较。这包括 `ee_pose/position`、`*/root_pose`（initial_state 和 states）、`initial_state/.../cameras/position` 以及 `bbox` corners/centroid。所有记录的**朝向**和**速度**都在 world frame 中；它们不受每个 env 静态平移的影响。

### 数据组成

- **`actions`**：机器人控制命令（joint positions 时为 8 维）
- **`ee_pose`**：逐 step end-effector（`base_link`）pose 和 velocity
  - **`position`**：EE 位置，`(T, 3)`，env-local（相对于 env origin）
  - **`orientation`**：EE 朝向，world-frame quaternion `(w, x, y, z)`，`(T, 4)`
  - **`linear_velocity`** / **`angular_velocity`**：EE 速度，world frame，`(T, 3)`
- **`initial_state`**：机器人、物体和相机的初始配置
  - **`cameras/{name}`**：reset/randomization 后捕获的每相机外参 — `position`（env-local，`(1, 3)`）和 `orientation`（world-frame ROS quaternion `(x, y, z, w)`，`(1, 4)`）。场景中的每个相机 sensor 一个条目。
- **`obs`**：观测，包括关节位置、相机图像和夹爪状态
- **`states`**：机器人和物体随时间变化的完整状态轨迹
- **`subtask`**：任务进度跟踪指标
- **`bbox`**：所有 rigid objects 的逐 step oriented bounding box 数据
  - **`bbox_mm/{name}`**：OBB corners，以毫米为单位的 `int16`，shape `(T, 8, 3)`。角点顺序：`[0-3]` 为底面（z-low），`[4-7]` 为顶面（z-high）。位置相对于 env origin。转换为米：`corners_m = data[:] / 1000.0`
  - **`centroid/{name}`**：物体质心，以米为单位的 `float16`，shape `(T, 3)`。相对于 env origin。

### 物体跟踪

系统跟踪三个主要物体：

- **`banana`**：3D 空间中的位置和速度
- **`bowl`**：容器物体状态
- **`rubiks_cube`**：操作目标物体

## 文件说明

- **`run_{i}.hdf5`**：每个 run 的数据文件，包含该 run 中所有 env 的 episode 数据。文件中的每个 `demo_j` 对应 `env_id=j`。包含：
  - 机器人观测（关节状态、end-effector pose 等）
  - policy 执行的动作
  - 任务特定指标和成功/失败指示
  - episode 时间戳和 metadata

- **`env_cfg.json`**：包含环境设置的配置文件，包括：
  - 任务定义和参数
  - 机器人配置
  - 观测和动作空间规格
  - 场景和光照设置

## Episode Results

#### `episode_results.jsonl`

主结果文件，位于输出文件夹顶层。使用 JSONL 格式（每行一个 JSON 对象）以支持安全的 append-only 写入。每一行对应一个 episode，包含任务 metadata、成功/失败状态、subtask scoring、trajectory metrics 和 error events。

> **注意：** 旧格式文件夹可能包含 `episode_results.json`（JSON array 格式）。所有分析工具都会透明读取两种格式。

```jsonl
{"env_name": "RubiksCubeAndBananaTask", "task_name": "RubiksCubeAndBananaTask", "run_name": "RubiksCubeAndBananaTask_1", "episode": 1, "policy": "pi05", "instruction": "Put the cube and the banana in the bowl", "instruction_type": "default", "attributes": ["conjunction", "simple"], "success": true, "score": 1.0, "reason": "Completed subtask 'pick_and_place' 1/1", "episode_step": 232, "duration": 15.467, "dt": 0.06666666666666667, "metrics": {"ee_sparc": -3.971, "joint_sparc_mean": -6.190, "ee_isj": 213.389, "joint_isj": 5408.055, "ee_path_length": 1.126, "joint_rmse_mean": 0.022, "ee_speed_max": 0.195, "ee_speed_mean": 0.068}, "events": {"TARGET_OBJECT_DROPPED": 4}}
```

**字段：**

- `env_name`：环境名称（也是磁盘上的子文件夹名称）
- `task_name`：基础 task class 名称（多个 env_names 可以共享同一个 task_name）
- `run_name`：唯一 run 标识符（`<ENV_NAME>_<RUN_IDX>`）
- `run`：Run index（第几个并行 env batch）
- `episode`：全局 episode 编号（`run_idx * num_envs + env_id`）
- `env_id`：run 中的并行环境编号（0 到 num_envs-1）
- `policy`：使用的 policy backend
- `instruction`：任务语言指令
- `instruction_type`：使用的指令变体（例如 `default`、`vague`、`specific`）
- `attributes`：任务属性标签（例如 `simple`、`color`、`spatial`、`conjunction`）
- `success`：episode 是否成功
- `score`：子任务完成分数（0.0 到 1.0），启用 subtask tracking 时存在
- `reason`：完成或失败原因，启用 subtask tracking 时存在
- `episode_step`：episode 中的仿真 step 数
- `duration`：episode 持续时间，单位秒
- `dt`：仿真 timestep（每 step 秒数）
- `metrics`：轨迹质量指标，在每个 episode 结束时根据 HDF5 数据自动计算
  - `ee_sparc`：End-effector SPARC smoothness（越负越平滑）
  - `joint_sparc_mean`：arm joints 的平均 SPARC
  - `ee_isj`：End-effector Integrated Squared Jerk
  - `joint_isj`：Joint space Integrated Squared Jerk
  - `ee_path_length`：End-effector 路径长度，单位米
  - `joint_rmse_mean`：平均 joint tracking error（action vs actual）
  - `ee_speed_max`：最大 end-effector 速度（m/s）
  - `ee_speed_mean`：平均 end-effector 速度（m/s）
- `timing`：每个 episode 的 wall-clock timing 分解（始终记录）
  - `policy_inference_s`：policy server 查询总耗时
  - `policy_inference_avg_ms`：每 step 平均 policy 查询时间
  - `env_step_s`：`env.step()` 总耗时（physics + observations + termination）
  - `env_step_avg_ms`：每 step 平均 env step 时间
  - `video_write_s`：视频帧编码总耗时
  - `video_write_avg_ms`：每 step 平均视频写入时间
  - `wall_total_s`：所有计时段之和
  - `it_per_sec`：每秒 step 数（`steps / wall_total_s`）
- `events`：错误事件计数，在每个 episode 结束时从 episode log 文件中提取
  - `WRONG_OBJECT_GRABBED`：机器人抓取了非预期物体
  - `GRIPPER_HIT_TABLE`：夹爪接触桌面
  - `GRIPPER_HIT_OBJECT`：夹爪与物体碰撞
  - `GRIPPER_FULLY_CLOSED`：夹爪完全闭合（空抓）
  - `TARGET_OBJECT_DROPPED`：目标物体已被抓取但在搬运中掉落
  - `MULTIPLE_OBJECTS_GRABBED`：同时抓取多个物体
  - `OBJECT_BUMPED`：非目标物体被轻微碰到
  - `OBJECT_MOVED`：非目标物体发生明显位移
  - `OBJECT_OUT_OF_SCENE`：物体掉下桌子或移动到工作空间外
  - `wrong_objects_grabbed`：被错误抓取的物体名称列表

## 另见

- [Analysis and Results Parsing](analysis.md) — 用于汇总、比较和审计实验结果的脚本
