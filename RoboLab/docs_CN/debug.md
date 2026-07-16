# 调试

RoboLab 在 `robolab.constants` 中提供了三个全局调试开关。默认情况下它们都是 `False`。

## `VERBOSE`

`VERBOSE` 会在环境注册、创建与执行过程中打印更详细的运行信息。它适合用来确认系统是否按预期加载任务、场景、机器人和数据记录器。

常见输出包括：

- 环境注册与创建信息
- episode 录制状态
- 子任务状态机状态
- 位姿随机化信息
- 相机操作
- 接触检测信息

### 通过命令行启用

```bash
python scripts/evaluate_policy.py --verbose ...
```

### 在代码中启用

```python
import robolab.constants as C

C.VERBOSE = True
```

## `DEBUG`

`DEBUG` 会打印每一步的条件判断结果。它比 `VERBOSE` 更详细，适合排查终止条件、子任务条件和状态机逻辑。

典型输出包括：

- 每个 conditional function 的返回值
- 成功 / 失败条件是否满足
- 子任务进入、保持、完成状态
- 状态机转移

### 通过命令行启用

```bash
python scripts/evaluate_policy.py --debug ...
```

### 在代码中启用

```python
import robolab.constants as C

C.DEBUG = True
```

## `VISUALIZE`

`VISUALIZE` 会在每个仿真 step 渲染世界状态可视化，例如包围盒和位姿坐标轴。它适合检查物体位置、边界框、接触对象和相机观测是否合理。

### 在代码中启用

```python
import robolab.constants as C

C.VISUALIZE = True
```

启用后，RoboLab 会调用：

```python
get_world(env).visualize()
```

## 世界状态可视化

你也可以在环境运行时手动可视化世界状态：

```python
from robolab.utils.scene_utils import get_world

world = get_world(env)

# 可视化所有物体
world.visualize()

# 只可视化指定物体
world.visualize(["bowl", "banana"])
```

这会在 Isaac Sim 视口中显示物体包围盒、坐标轴和其他调试几何。

![World visualization](images/world_visualization.png)

## 组合调试开关

这些开关可以组合使用：

```bash
python scripts/evaluate_policy.py --verbose --debug ...
```

| 开关 | 范围 | 输出量 |
|---|---|---|
| `VERBOSE` | 高层运行流程 | 中等 |
| `DEBUG` | 每 step 条件判断 | 很高 |
| `VISUALIZE` | Isaac Sim 视口可视化 | 视觉输出 |

## 世界状态检查

RoboLab 的 world wrapper 提供了一组常用查询接口：

```python
from robolab.utils.scene_utils import get_world

world = get_world(env)

# 位姿
pose = world.get_pose("banana")

# 速度
velocity = world.get_velocity("banana")

# 尺寸
dims = world.get_dimensions("banana")

# 轴对齐包围盒
aabb = world.get_aabb("banana")

# 有向包围盒
bbox = world.get_bbox("banana")

# 质心
centroid = world.get_centroid("banana")

# 接触查询
contacts = world.get_contacts("banana")
is_touching = world.in_contact("banana", "bowl")
```

这些接口常用于调试 termination、subtask 和数据记录逻辑。

## 诊断脚本

### 验证环境注册

```python
from robolab.utils.env_utils import print_env_table

print_env_table()
```

或运行测试：

```bash
pytest tests/test_env_registration.py
```

### 验证任务是否有效

```bash
pytest tests/test_tasks.py
pytest tests/test_task_validity.py
```

### 运行一个完整 episode

```bash
pytest tests/test_policy_run.py
```

### 验证 IsaacLab 安装

```bash
pytest tests/test_isaaclab_installation.py
```

### 检查 HDF5 文件

```bash
h5glance outputs/my_run/run_000000.hdf5
```

### 读取 HDF5 中的子任务状态

```bash
python scripts/read_subtask_status_from_hdf5.py outputs/my_run/run_000000.hdf5
python scripts/read_subtask_status_from_hdf5.py outputs/my_run/run_000000.hdf5 -e demo_0
```

### 检查结果完整性

```bash
python analysis/check_results.py outputs/my_run
python analysis/check_results.py outputs/my_run --diagnose
```

更多结果检查工具见 [分析与结果解析](analysis.md)。

## 已知问题

如果遇到渲染、仿真、数据记录或 Isaac Sim 相关问题，请先查看 [已知问题](known_issues.md)。
