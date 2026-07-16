# 物体

Objects 是操作任务中使用的 USD 资产。每个 object 都是一个自包含的 `.usd` 或 `.usda` 文件，并带有物理属性（rigid body、collision、mass、friction），使其能够在 IsaacSim 中被抓取和仿真。

RoboLab 在 [`assets/objects/`](../assets/objects/) 中提供多个物体数据集：

| 数据集 | 描述 |
|---------|-------------|
| `ycb` | YCB 物体集 |
| `hope` | HOPE household objects |
| `hot3d` | HOT3D objects |
| `handal` | HANDAL objects |
| `vomp` | VOMP object set |
| `fruits_veggies` | 水果和蔬菜 |

完整清单位于 [`assets/objects/object_catalog.json`](../assets/objects/object_catalog.json)，可视化表格位于 [`assets/objects/README.md`](../assets/objects/README.md)。

## 创建新物体

这需要 IsaacSim GUI 使用经验，并假设你已经准备好物体 mesh。

### 文件布局

将物体放到某个 dataset 文件夹下：

```text
assets/objects/
  my_dataset/
    banana/
      banana.usd
      textures/
        banana_diffuse.png
    mug.usd
```

使用简单名称（`object_name.usd`）。物体可以直接位于 dataset 文件夹中，也可以位于带有同级 `textures/` 文件夹的子目录中。

### USD 要求

- **`defaultPrim`** — 必须是顶层 prim，名称与文件名相同（例如 `banana.usd` 对应 `/banana`）。
- **RigidBodyAPI** — 应用到 `defaultPrim`。整个树中应该只有一个 prim 带有 `RigidBodyAPI`。
- **Collision** — 使用带有 `convexDecomposition` 的 `physxSchema` collision API（vertices: 256，shrinkwrap: 0.01）。**不要**使用 `UsdPhysics` collision API。
- **Mass** — 将 `MassAPI` 应用到 `defaultPrim`（使用 density 或 mass 均可）。
- **Friction** — 为了可靠抓取，静摩擦和动摩擦建议设为 2.0–5.0。
- **Attributes** — `defaultPrim` 应包含 `description`、`class` 和 `dataset` 属性，用于描述物体。
- **Textures** — 所有纹理路径必须相对于 USD 文件。不要使用绝对路径，也不要指向仓库外部。

### 工作流

创建物体后：

1. **（可选）转换格式** — 在二进制和 ASCII USD 之间转换：

```bash
python assets/objects/_utils/convert_usd_format.py my_dataset --to-usda
python assets/objects/_utils/convert_usd_format.py my_dataset --to-usd
```

2. **设置物理属性** — 批量更新所有物体的 friction 和 restitution：

```bash
python assets/objects/_utils/update_object_properties.py assets/objects/my_dataset \
    --static 5.0 --dynamic 5.0
```

3. **生成 catalog** — 扫描物体并构建 `object_catalog.json`：

```bash
python assets/objects/_utils/generate_catalog.py
python assets/objects/_utils/generate_catalog.py --objects assets/objects/my_dataset  # specific directory
```

4. **（可选）生成截图** — 渲染预览图（需要 IsaacSim）：

```bash
python assets/objects/_utils/generate_object_screenshots.py --datasets my_dataset
```

5. **生成 README** — 从 catalog 构建 markdown 表格：

```bash
python assets/objects/_utils/generate_readme.py --datasets my_dataset
```

### 检查 catalog

列出所有语义类别标签：

```bash
python assets/objects/_utils/generate_catalog.py --list-classes
python assets/objects/_utils/generate_catalog.py --list-classes --by-dataset
python assets/objects/_utils/generate_catalog.py --list-classes --by-dataset --verbose
```

## 在场景中使用物体

通过将物体拖入 IsaacSim viewport，可以把物体放到 USD 场景中（见 [Scenes](scene.md)）。当任务通过 `contact_object_list` 引用物体时，名称必须与场景中的 prim 名称匹配。

## 工具脚本参考

所有脚本位于 [`assets/objects/_utils/`](../assets/objects/_utils/README.md)。

| 脚本 | 用途 |
|--------|---------|
| `generate_catalog.py` | 扫描物体并构建 `object_catalog.json` |
| `generate_readme.py` | 从 catalog 构建 markdown README 表格 |
| `generate_object_screenshots.py` | 渲染预览图（需要 IsaacSim） |
| `update_object_properties.py` | 批量更新 USD 文件中的 friction、restitution |
| `convert_usd_format.py` | 在 `.usd`（二进制）和 `.usda`（ASCII）之间转换 |
| `common.py` | 共享 helper（`iter_object_files`、`load_catalog` 等） |

## 另见

- [Scenes](scene.md) — 创建包含物体的 USD 场景
- [Tasks](task.md) — 定义通过 `contact_object_list` 引用物体的任务
- [`assets/objects/README.md`](../assets/objects/README.md) — 所有物体的可视化 catalog
- [`assets/objects/_utils/README.md`](../assets/objects/_utils/README.md) — 工具脚本快速参考
