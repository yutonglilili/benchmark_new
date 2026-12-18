# Lift2 交互与数据采集

`lift2_teleop/` 提供两条核心采集链路和一个回放入口。

## 核心入口

### `collect_waypoints.py`

遥操作 Lift2 并保存 waypoint JSON，产物用于任务的 `skill_plan`。它不写 HDF5。

键盘采集示例：

```bash
python lift2_teleop/collect_waypoints.py \
  --mode keyboard \
  --task-file robolab/tasks/open_fridge_scripted.py \
  --action-mode absolute_ik \
  --waypoint-output assets/skill_library/waypoint/my_skill.json \
  --waypoint-skill-id my_skill \
  --waypoint-reference fridge \
  --waypoint-reference-prim /root/kitchen/model_fridge_1
```

### `collect_episodes.py`

执行完整遥操作 episode，保存 action、proprio、HDF5 和可选相机视频。

```bash
python lift2_teleop/collect_episodes.py \
  --task-file robolab/tasks/bread_plate.py \
  --record-images
```

采集结果默认写入 `output/lift2_teleop/`。可以通过 `LYT_OUTPUT_DIR` 修改统一输出根目录。

### `replay_episodes.py`

按原始 action 重放已有 HDF5。任务文件、动作模式和 decimation 必须与采集时一致。

```bash
python lift2_teleop/replay_episodes.py \
  --hdf5 output/lift2_teleop/<run>/<task>/teleop_data.hdf5 \
  --task-file robolab/tasks/bread_plate.py \
  --mode relative_ik \
  --teleop-decimation 2 \
  --headless
```

### `correct_waypoints.py`

根据目标刚体的运动轨迹修正已经记录的 waypoint TCP 位姿：

```bash
python lift2_teleop/correct_waypoints.py \
  --input assets/skill_library/waypoint/<skill>.json \
  --anchor <anchor_waypoint> \
  --start <first_waypoint> \
  --end <last_waypoint> \
  --output assets/skill_library/waypoint/<skill>_corrected.json
```

只修改所选 waypoint 的 `tcp_world` 和 `tcp_reference`，不覆盖原始记录。

## `collect_waypoints.py` 操作说明

这个入口只采 waypoint JSON，不记录 episode。输入设备由 `--mode keyboard` 或
`--mode quest` 选择，两种模式互斥。

### Waypoint：键盘模式

启动参数是 `--mode keyboard`。本地操作时保持 `Lift2 Waypoint Collector`
OpenCV 窗口处于焦点；使用 `--stream` 时，打开键盘网页、点击 `Connect` 并保持
网页焦点。

| 按键 | 实际功能 |
| --- | --- |
| `W` / `S` | 左臂末端沿 `+X` / `-X` 移动 |
| `A` / `D` | 左臂末端沿 `+Y` / `-Y` 移动 |
| `E` / `Q` | 左臂末端沿 `+Z` / `-Z` 移动 |
| `Z` / `C` | 左臂末端绕 `Y` 轴正向 / 反向旋转 |
| `X` | 切换左夹爪闭合 / 张开 |
| `U` / `J` | 右臂末端沿 `+X` / `-X` 移动 |
| `H` / `K` | 右臂末端沿 `+Y` / `-Y` 移动 |
| `I` / `Y` | 右臂末端沿 `+Z` / `-Z` 移动 |
| `B` / `M` | 右臂末端绕 `Y` 轴正向 / 反向旋转 |
| `N` | 切换右夹爪闭合 / 张开 |
| `Shift` | 浏览器键盘按住时，双臂平移和旋转步长变为 2 倍 |
| `↑` / `↓` | 底盘沿自身 `+X` / `-X` 前进或后退 |
| `←` / `→` | 底盘沿自身 `+Y` / `-Y` 横移 |
| `[` / `]` | 底盘左转 / 右转 |
| `1` / `2` / `3` | `joint4` 移到低 / 中 / 高档，默认 `0.10 / 0.28 / 0.46 m` |
| `P` | 保存一个左臂 waypoint |
| `O` | 保存一个右臂 waypoint |
| `R` | 重置场景；本地 OpenCV 键盘使用此键，浏览器使用页面 `Reset` 按钮 |
| `Esc` | 退出 waypoint 采集 |
| `Enter` / `Backspace` | 无功能；waypoint 入口会丢弃 episode 开始/停止命令 |

`P` 或 `O` 每按一次就立即更新输出 JSON。对应记录包含所选手臂的 TCP 和夹爪状态，
以及当时的底盘、`joint4`、全部关节状态和目标刚体位姿。

### Waypoint：Quest 模式

启动参数是 `--mode quest`。该模式每个仿真周期都会清空键盘状态，因此下面只列
Quest 中真正生效的输入。先在 Quest 页面点击 `Connect`；需要用手柄位姿控制双臂时，
再点击 `Enable XR Pose`。

| Quest 输入 | 实际功能 |
| --- | --- |
| 左手柄 `X` | 按下沿触发一次原子采点，同时保存左右臂 TCP、两个夹爪、底盘、`joint4`、全部关节状态和目标刚体位姿；按住期间还会启用底盘精细模式 |
| 左手柄 `Y` | 重置场景 |
| 右手柄 `A` | `joint4` 降低一档 |
| 右手柄 `B` | `joint4` 抬高一档 |
| 左摇杆上 / 下 | 底盘前进 / 后退 |
| 左摇杆左 / 右 | 底盘向左 / 向右横移 |
| 右摇杆左 / 右 | 底盘左转 / 右转 |
| 右摇杆上 / 下 | 无功能 |
| 左扳机 `Trigger` | 启用左手柄位姿跟随；按住时手柄的位移和旋转驱动左臂末端，松开后保持机械臂 |
| 右扳机 `Trigger` | 启用右手柄位姿跟随；按住时手柄的位移和旋转驱动右臂末端，松开后保持机械臂 |
| 左握把 `Grip/Squeeze` | 按压超过一半时关闭左夹爪，松开时张开 |
| 右握把 `Grip/Squeeze` | 按压超过一半时关闭右夹爪，松开时张开 |
| 同时按下左右摇杆 | 重新标定双臂的手柄跟随基准，等同于页面 `Recenter` |

底盘精细模式会把左摇杆输入锁定到幅度更大的单一轴，并降低移动速度。Quest 页面上的
`Reset Sim` 有效。任何 episode 开始/停止录制命令都会被这个入口丢弃。键盘状态
（包括 `Esc`）在此模式下会被清空。单独按一个摇杆没有功能，只有同时按下两个摇杆
才会重新标定。Quest 系统按钮和菜单按钮未映射。

## `collect_episodes.py` 操作说明

这个入口记录完整 episode。默认输入是键盘；添加 `--quest` 才启用 Quest 页面。
这里的 `--mode relative_ik|absolute_ik` 是机械臂 action 模式，不是输入设备选项。

### Episode：键盘模式

| 按键 | 实际功能 |
| --- | --- |
| `W` / `S` | 左臂末端沿 `+X` / `-X` 移动 |
| `A` / `D` | 左臂末端沿 `+Y` / `-Y` 移动 |
| `E` / `Q` | 左臂末端沿 `+Z` / `-Z` 移动 |
| `Z` / `C` | 左臂末端绕 `Y` 轴正向 / 反向旋转 |
| `X` | 切换左夹爪闭合 / 张开 |
| `U` / `J` | 右臂末端沿 `+X` / `-X` 移动 |
| `H` / `K` | 右臂末端沿 `+Y` / `-Y` 移动 |
| `I` / `Y` | 右臂末端沿 `+Z` / `-Z` 移动 |
| `B` / `M` | 右臂末端绕 `Y` 轴正向 / 反向旋转 |
| `N` | 切换右夹爪闭合 / 张开 |
| `Shift` | 浏览器键盘按住时，双臂平移和旋转步长变为 2 倍 |
| `1` / `2` / `3` | `joint4` 移到低 / 中 / 高档，默认 `0.10 / 0.28 / 0.46 m` |
| `Enter` | 开始记录 episode；仅本地 OpenCV 键盘直接处理该键 |
| `Backspace` | 停止记录并保存 episode；仅本地 OpenCV 键盘直接处理该键 |
| `R` | 重置场景并丢弃尚未保存的数据；仅本地 OpenCV 键盘直接处理该键 |
| `Esc` | 退出 episode 采集 |
| `P` / `O` | 无功能，不保存 waypoint |
| `↑` / `↓` / `←` / `→` / `[` / `]` | 无功能；episode 入口当前没有键盘底盘控制 |

使用 `--stream` 时，浏览器键盘可以控制双臂、夹爪和 `joint4`，但浏览器不会把
`Enter`、`Backspace`、`R` 转成录制或重置事件；应点击页面上的 `Start Rec`、
`Stop Save` 和 `Reset` 按钮。

### Episode：Quest 模式

`--quest` 是在 episode 入口中增加 Quest 输入，并不会像 waypoint 入口那样清空
本地键盘；非 headless 运行时本地键盘仍可使用，但不要同时用两套设备控制同一只手臂。

| Quest 输入 | 实际功能 |
| --- | --- |
| 左手柄 `X` | 按住时启用底盘精细模式；不会保存 waypoint |
| 左手柄 `Y` | 重置场景，并丢弃当前尚未保存的 episode 数据 |
| 右手柄 `A` | 开始记录 episode；不会降低 `joint4` |
| 右手柄 `B` | 停止记录并保存 episode；不会抬高 `joint4` |
| 左摇杆上 / 下 | 底盘前进 / 后退 |
| 左摇杆左 / 右 | 底盘向左 / 向右横移 |
| 右摇杆左 / 右 | 底盘左转 / 右转 |
| 右摇杆上 / 下 | 无功能 |
| 左扳机 `Trigger` | 按住时用左手柄位移和旋转控制左臂末端，松开后保持机械臂 |
| 右扳机 `Trigger` | 按住时用右手柄位移和旋转控制右臂末端，松开后保持机械臂 |
| 左握把 `Grip/Squeeze` | 按压超过一半时关闭左夹爪，松开时张开 |
| 右握把 `Grip/Squeeze` | 按压超过一半时关闭右夹爪，松开时张开 |
| 同时按下左右摇杆 | 重新标定双臂的手柄跟随基准，等同于页面 `Recenter` |

Quest 模式下，`A/B` 只负责 episode 录制，不控制升降台；`X` 只负责底盘精细模式，
不触发 waypoint 采点。Quest 系统按钮和菜单按钮未映射。

## Quest TLS

Quest/WebXR 需要 HTTPS。项目只读取以下两个固定位置，不接受命令行证书路径：

- `config/quest_tls/cert.pem`
- `config/quest_tls/key.pem`

证书只需在当前机器生成一次，具体命令见 `config/quest_tls/README.md`。之后直接运行：

```bash
python lift2_teleop/collect_waypoints.py \
  --mode quest \
  --task-file robolab/tasks/open_fridge_scripted.py \
  --waypoint-output assets/skill_library/waypoint/my_skill.json \
  --waypoint-skill-id my_skill \
  --waypoint-reference fridge \
  --waypoint-reference-prim /root/kitchen/model_fridge_1 \
  --headless
```

## 内部模块

- `control/input.py`：键盘、网页和 Quest 的线程安全输入状态；
- `control/lift2_mapper.py`：把输入映射成 Lift2 action；
- `control/stream_server.py`：浏览器和 Quest 的 HTTP/WebSocket 传输；
- `recording/waypoint_recorder.py`：写 waypoint JSON；
- `recording/episode_recorder.py`：写完整 episode HDF5 和视频；
- `web/`：键盘、Quest 和状态监控页面。

离线视频导出不属于实时采集链路，位于 `tools/data/export_hdf5_video.py`。
