# 任务条件

## 目录

- [运行 demo](#运行-demo)
- [Conditionals](#conditionals)
  - [逻辑项](#逻辑项)
  - [函数装饰器](#函数装饰器)
  - [空间条件中的坐标系](#空间条件中的坐标系)
  - [几何包含](#几何包含)
  - [接触力锥检测](#接触力锥检测)

## 运行 demo

运行 conditionals 测试套件：

```bash
python debug/scripts/test_conditionals.py --headless
```

测试会使用以下测试场景：

<img src="images/conditionals_scene.gif" alt="Conditionals scene" style="max-width:600px;">

## Conditionals

实现细节见 [`robolab/robolab/core/task/conditionals.py`](../robolab/core/task/conditionals.py)。

### 逻辑项

对于支持 logicals 的函数，可用 logicals 为：

- `any`：至少 1 个物体满足条件
- `all`：所有物体都需要满足条件
- `choose`：给定大小为 `N` 的 `objects` 集合，必须恰好有 `K` 个物体满足条件

### 函数装饰器

#### Atomic Functions

基础函数；既可用于 task `Terminations`，也可用于 `subtasks`。

#### Composite Functions

这些函数会展开成多个 atomic subtasks。它们不能用于 `Terminations`。

- `pick_and_place(object, container, logical)`：抓取物体并将其放入容器
  - 自动创建序列：grab → move above → drop → verify in container
  - 支持多个物体，并可使用 "all" 或 "any" 完成逻辑

### 空间条件中的坐标系

空间条件（`object_right_of`、`object_left_of`、`object_in_front_of`、`object_behind`）支持不同参考系模式：

- **`frame_of_reference="robot"`**（默认）：使用机器人的自我中心视角
  - X 轴：机器人前方
  - Y 轴：机器人左方
- **`frame_of_reference="world"`**：使用全局世界坐标

**`mirrored=False`**（默认）使用机器人的自然视角。设置 **`mirrored=True`** 会得到翻转的 XY 视角，就像从机器人对面观察场景。

<img src="images/conditionals_frame_overlay.png" alt="Frame of Reference Overlay" style="max-width:600px; width:100%;">

### 几何包含

#### `object_in_container` / `object_inside` / `object_outside_of` / `object_enclosed` — centroid-in-convex-hull 检查

谓词定义在 [`conditionals.py`](../robolab/core/task/conditionals.py) 中；逐 step 测试（[`_obj_centroid_in_container`](../robolab/core/task/predicate_logic.py)）和 hull primitive（[`LocalHull` / `point_in_hull`](../robolab/core/task/hull_check.py)）位于相邻文件中。

**inside-object 的 hull 顶点质心**会被变换到**容器局部坐标系**中，并相对于容器的**凸包面平面**进行测试。在容器自身坐标系中运行测试使其与方向无关，因此翻转、倾倒或旋转的容器都能正确处理。每个 hull 会在 scene-load 时基于 prim 的 mesh points（`scipy.spatial.ConvexHull`）构建一次，并缓存在 `WorldState` 上。对于 open-top 语义，向外法线在容器局部 +z 上投影 ≥ 0.7 的 faces 会被删除，使 polytope 在开口方向上无界；因此即使物体被举到 rim 上方，仍会被判断为 inside。

##### 数学形式

令 $\mathbf{p}_c, \mathbf{q}_c$ 为容器的世界位置和四元数，$\mathbf{p}_o, \mathbf{q}_o$ 为 inside-object 的世界位置和四元数，$\bar{\mathbf{v}}$ 为物体 hull 顶点在**物体自身局部坐标系**中的质心，$\{(\mathbf{n}_i, d_i)\}_{i=1}^F$ 为容器 hull face planes（外法线 + offset），定义在**容器局部坐标系**中。

质心会按 object-local → world → container-local 变换：

```math
\mathbf{x}_w = \mathbf{q}_o \cdot \bar{\mathbf{v}} + \mathbf{p}_o
```

```math
\mathbf{x}_c = \mathbf{q}_c^{-1} \cdot (\mathbf{x}_w - \mathbf{p}_c)
```

谓词随后计算一个布尔值：

```math
\text{inside} \;=\; \max_i \big( \mathbf{n}_i \cdot \mathbf{x}_c + d_i \big) \;\le\; 0
```

也就是说，质心需要同时满足每个 face 的 half-space constraint。

| variant | 使用的 face set | 语义 |
| -------- | -------------- | ----------- |
| `object_in_container` / `object_inside` | open-top（删除 top faces，$n_z \ge 0.7$ 过滤） | 当且仅当质心位于 cavity 中时为 true，包括 rim 上方的空气柱 |
| `object_outside_of` | open-top（in_opentop_container 的取反） | 当且仅当质心位于 cavity / column 外时为 true |
| `object_enclosed` | 完整闭合 hull | 当且仅当质心被完全包围时为 true（所有 faces，无开放顶部） |

##### 实现说明

- **USD scale。** Mesh points 通过 prim 的完整 local-to-world transform 读取（吸收嵌套的 `xformOp:scale` 和 `metersPerUnit`），然后通过 `Gf.Matrix4d.RemoveScaleShear()`（仅平移 + 旋转）重新表达在 prim 的旋转坐标系中。无论 authoring units 如何，hull 尺寸都会保持世界米制；一个以 cm 为单位、`xformOp:scale = 0.01` 的容器会得到与米制 scale 1 容器相同的 hull。
- **为什么使用质心。** 单个 hull-centroid 点提供无阈值布尔语义，并避免早期方法的两种失败模式：OBB corners（细长物体的 8 个 corner 可能全部在 cavity 外，而物体主体在里面）和 fraction-of-vertices（某个尖端伸入 column 时会落在 frac ≈ 0.3–0.6 的模糊区间，既不满足“mostly out”也不满足严格“all out”）。它每 step 也便宜约 30×。
- **每 step 成本。** 一次 `quat_apply`，一次 `quat_apply_inverse`，一次 $(F, 3) \cdot (3,) + (F,)$ matmul-and-max — 完全跨 envs 向量化。预计算 hull 数据按 body 缓存在 `WorldState` 上。

### 接触力锥检测

#### `object_on_top` — 稳定支撑检测

`object_on_top` conditional 使用基于物理的接触力分析，判断物体是否被表面稳定支撑。

##### 数学形式

令 $\mathbf{f} = [f_x, f_y, f_z]^\top$ 为表面 $B$ 作用在物体 $A$ 上的接触力，并表示在 **world frame** 中（Z-up）。

为了使 $A$ 被 $B$ 稳定支撑，该力必须位于一个**向上锥体**内：

- **锥轴**：$\hat{n} = [0, 0, 1]^\top$（向上方向）
- **锥半角**：$\theta_{\max}$（默认 45°）

**稳定支撑条件：**

```math
\begin{aligned}
\text{1. Meaningful contact:} \quad & \|\mathbf{f}\| > f_{\min} \\
\text{2. Upward force:} \quad & f_z > 0 \\
\text{3. Within cone:} \quad & f_z \geq \|\mathbf{f}\| \cdot \cos(\theta_{\max})
\end{aligned}
```

锥约束（3）可由点积推导：

```math
\cos(\theta) = \frac{\mathbf{f} \cdot \hat{n}}{\|\mathbf{f}\|} = \frac{f_z}{\|\mathbf{f}\|} \geq \cos(\theta_{\max})
```

##### 与几何检测的比较

| 函数 | 方法 | 使用场景 |
|----------|--------|----------|
| `object_on_top` | 接触力锥 | 稳定放置检测（terminations） |
| `object_above` | Bounding box 几何 | 基于位置的检查（例如被举到表面上方） |
| `object_in_container` / `object_inside` / `object_outside_of` / `object_enclosed` | 物体 hull 顶点质心 vs 容器 convex-hull face planes（方向无关；open-top 变体删除 top faces，因此 rim 上方空气柱也算“in”） | 包含关系检测（terminations、subtasks） |

##### 使用方式

```python
# Check if orange is stably resting on plate
object_on_top(env, object="orange", reference_object="plate", require_gripper_detached=True)

# Geometric check (e.g., for lifted detection)
object_above(env, object="orange", reference_object="table", z_margin=0.05)
```
