# 环境生成

## 接触传感器创建

在环境配置过程中会自动创建接触传感器，用于检测物体和夹爪之间的物理接触。

### 传感器如何创建

生成环境时，RoboLab 会根据两个配置字段动态创建接触传感器：

1. **`contact_object_list`**：需要监控的物体名称列表（在 Task 类中定义）

    ```python
    @dataclass
    class MyTask(Task):
        contact_object_list = ["table", "apple", "plate"] # <-- 会为这些物体创建接触传感器。
        scene = import_scene("my_scene.usda", contact_object_list)
    ```

2. **`contact_gripper`**：从夹爪名称到 prim path pattern 的字典映射（在机器人配置中定义，例如 `robolab/robots/droid.py`）


会创建三种传感器。在代码中，物体名称通过两个下划线 `__` 分隔。

| 传感器类型 | 命名模式 | 用途 |
|-------------|----------------|---------|
| 批量夹爪传感器 | `{gripper}__all_objs` | 高效批量查询夹爪与所有物体的接触 |
| 夹爪-物体成对传感器 | `{gripper}__{object}` | 单独检查夹爪与物体的接触 |
| 物体-物体成对传感器 | `{object1}__{object2}` | 检测物体之间的接触 |

### 力方向约定

传感器的 `force_matrix_w` 返回的是**过滤体作用在传感器体上的力**。通过 `WorldState.get_contact_force(body1, body2)` 获取接触力时：

- 如果传感器以 `body1__body2` 的形式存在：直接返回该力
- 如果传感器以 `body2__body1` 的形式存在（顺序相反）：对力取负，以得到 `body2` 作用在 `body1` 上的力

这保证了当物体放在表面上时，`get_contact_force(obj, surface)` 会返回向上的力（Z 方向为正）。

### 使用方式

这些信息可以通过 RoboLab 的 world state 访问：

```python
# 查询接触力（robolab/core/world/world_state.py）
world = get_world(env)
force = world.get_contact_force("apple", "table")  # 桌子作用在 apple 上的力
supported = world.is_supported_on_surface("apple", "plate")  # 接触力锥检查
```

### 关键文件

- `robolab/core/sensors/contact_sensor_utils.py`：传感器创建和查找函数
- `robolab/core/world/world_state.py`：`get_contact_force()`、`is_supported_on_surface()`


## 子任务和失败模式 tracker 创建
