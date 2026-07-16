# 场景

**scene** 是一个 USD 文件，其中包含按空间布局排列的物体和固定装置（桌子、架子、厨房台面等）。每个 [task](task.md) 都会引用一个 scene，用于定义 episode 的物理环境。Scenes **不应该**包含机器人、光照、背景等。

RoboLab 在 [`assets/scenes/`](../assets/scenes/) 中提供 scenes。可视化 catalog 位于 [`assets/scenes/README.md`](../assets/scenes/README.md)，metadata 位于 `assets/scenes/_metadata/`。

## 创建新的 USD 场景

> [!NOTE]
> 通过 GUI 创建新的 USD scene 假设你已经熟悉 IsaacSim GUI，并且已经准备好 [object](objects.md) USD 文件。

1. **从模板开始** — 在 IsaacSim 中打开一个现有场景（例如 `base_empty.usda`）作为起点。用可读名称另存该场景。建议保存为 `.usda`，因为这是人类可读文件。

   ![Start from base scene](images/start_from_base_scene.gif)

2. **设置 `defaultPrim`** — 顶层 prim 必须设置为 `defaultPrim`。

3. **添加物体** — 将物体 USD 文件从 object 文件夹（例如 `assets/objects/`）拖入 viewport。完成后，确保 reference payload 是_相对路径_，例如 `../../assets/objects/object.usd`，而不是全局路径。

   ![Drag and drop from assets](images/drag_and_drop_from_assets.gif)

   添加物体后，确保 reference payload 是相对路径：

   ![Relative paths](images/relative_paths.png)

4. **谨慎命名 prim** — 点击 stage tree（右侧面板）中的物体来重命名。任务会在 `contact_object_list` 和 conditionals 中使用这些 prim 名称。

5. **在场景中移动物体（位置/朝向）** — 在右侧面板中选择物体并移动。**不要**直接在 viewport 中拖拽物体；这样会把 mesh 从物体的基础 `XFormPrim` 上移开。

   ![Do not click on object in scene](images/do_not_click_on_object_in_scene.gif)

6. 你可以点击 play 和 stop 来观察物体的物理行为。不需要把它们精确放在表面上，我们会运行 settler 来让所有物体自然稳定。

   ![Play scene](images/play_scene.gif)

### 场景 settling

放置物体后，运行 physics settler，让物体自然静止并清除残余速度：

```bash
# Settle a single scene
python assets/scenes/_utils/settle_scenes.py --scene my_scene.usda

# Settle all scenes in a directory
python assets/scenes/_utils/settle_scenes.py --scene /path/to/scenes/

# Replace originals in-place
python assets/scenes/_utils/settle_scenes.py --scene my_scene.usda --replace

# Settle and take screenshots
python assets/scenes/_utils/settle_scenes.py --scene my_scene.usda --replace --screenshot
```

建议你重新打开场景，检查所有想放置的物体是否看起来正常。

## AI 工作流：场景生成

我们提供了一个 Claude Code agent skill，可以使用 `/robolab-scenegen` skill 从自然语言描述生成 scene 文件。描述你想要的物体和布局，agent 会生成一个完整、有效的 USDA scene 文件，运行 physics settling，并生成截图。详情见 [`skills/robolab-scenegen/`](../skills/robolab-scenegen/)。

## 在任务中使用场景

关于如何在 task definitions 中使用 scenes（通过 `import_scene` 和 `import_scene_and_contact_object_list`），见 [Tasks](task.md#importing-scenes)。

## 生成场景 Metadata

RoboLab 提供工具脚本，用于为 scenes 生成 metadata、截图和统计信息。这些脚本可以用于任何 scene 目录。

### 生成 metadata（JSON、CSV 和 README）

分析 scene USD，写出 `scene_metadata.json`、`scene_table.csv`，并重新生成 `README.md`：

```bash
python assets/scenes/_utils/generate_scene_metadata.py
python assets/scenes/_utils/generate_scene_metadata.py --scene-folder /path/to/scenes
python assets/scenes/_utils/generate_scene_metadata.py --scene my_scene.usda  # single scene
python assets/scenes/_utils/generate_scene_metadata.py --generate-images      # also take screenshots
```

### 仅生成截图

渲染预览图，不重新分析 USD：

```bash
python assets/scenes/_utils/generate_scene_screenshots.py
python assets/scenes/_utils/generate_scene_screenshots.py --scene my_scene.usda
python assets/scenes/_utils/generate_scene_screenshots.py --view top   # top/front/angled
```

### 仅重新生成 README

基于已有 `scene_table.csv` 重建 `README.md`，无需运行 Isaac：

```bash
python assets/scenes/_utils/generate_scene_readme_only.py
```

### 计算场景统计

分析 `scene_metadata.json`，统计物体数量、数据集分布等：

```bash
python assets/scenes/_utils/compute_scene_statistics.py
python assets/scenes/_utils/compute_scene_statistics.py --save  # write scene_statistics.json
```

## 工具脚本参考

所有脚本位于 [`assets/scenes/_utils/`](../assets/scenes/_utils/README.md)。

| 脚本 | 用途 |
|--------|---------|
| `settle_scenes.py` | 运行物理仿真让物体稳定，清除速度，导出干净 USD |
| `generate_scene_metadata.py` | 分析 scene USD 并生成 JSON、CSV 和 README |
| `generate_scene_screenshots.py` | 渲染预览图（front/angled/top views） |
| `generate_scene_readme_only.py` | 从已有 CSV 重建 README（不需要 Isaac） |
| `compute_scene_statistics.py` | 从 scene metadata 计算统计信息 |

## 另见

- [Objects](objects.md) — 创建和管理 USD 物体资产
- [Tasks](task.md) — 定义将 scenes 绑定到指令和终止条件的任务
- [Task Libraries](task_libraries.md) — 将任务组织成集合
- [`assets/scenes/README.md`](../assets/scenes/README.md) — 所有 scenes 的可视化 catalog
- [`assets/scenes/_utils/README.md`](../assets/scenes/_utils/README.md) — 工具脚本快速参考
