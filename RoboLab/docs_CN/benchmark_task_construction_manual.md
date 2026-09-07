# Benchmark 任务构建手册

本文档面向 RoboLab 中新的 benchmark 任务构建，重点说明三件事：

1. 如何在 Isaac Sim 中搭建可复用的 USD/USDA scene。
2. 如何向 scene 中添加、命名和检查物体。
3. 如何编写可运行、可评测的 `task.py`。

如果只想快速做出一个任务，可以直接看 [最小工作流](#最小工作流) 和 [标准 task.py 模板](#标准-taskpy-模板)。

## 核心概念

RoboLab 把任务拆成几个层次：

| 概念 | 文件/代码位置 | 作用 |
|---|---|---|
| object | `assets/objects/` | 可被抓取、碰撞和追踪的 USD 物体资产 |
| scene | `assets/scenes/*.usda` 或自定义目录 | 只描述空间布局、家具、容器、可操作物体 |
| task | `robolab/tasks/benchmark/*.py` 或自定义任务目录 | 绑定 scene、语言指令、成功条件、episode 时长和子任务 |
| environment | 注册后生成的 Gymnasium env | task + 机器人 + 相机 + 动作空间 + 仿真设置 |

一个好的 benchmark 任务应该满足：

- scene 可以独立打开和检查。
- task py 中引用的物体名都能在 scene 中找到。
- success termination 与语言指令一致。
- episode 时长、子任务和 attributes 能反映任务难度。
- 任务不依赖某个 policy 的特殊行为，除非这是专门的技能链任务。

## 最小工作流

推荐按这个顺序做：

```text
任务想法
  -> 选择或创建物体 USD
  -> 在 Isaac Sim 中搭 scene
  -> 保存为 .usda
  -> 运行 physics settling
  -> 写 task.py
  -> 注册环境
  -> reset/运行一条 episode 验证
  -> 生成 metadata/README
```

对应常用路径：

```text
assets/objects/                 # 物体库
assets/scenes/                  # 标准 benchmark scenes
robolab/tasks/benchmark/        # 标准 benchmark task py
robolab/lyt_tasks/test_tasks/   # LYT / Lift2 / 导航测试任务
assets/lyt_scenes/              # 如果使用自定义大场景，可放这里或其它明确目录
```

## 多人协作与资产可迁移

如果多人在各自电脑上搭 scene 和写 task，最重要的原则是：

```text
不要让 USD 或 task.py 依赖某个人电脑上的绝对路径。
只保证仓库内的相对目录结构一致。
```

也就是说，别人不需要也不应该把项目放在：

```text
/home/sim/benchmark_lyt/RoboLab
```

他们可以放在：

```text
/home/alice/projects/RoboLab
D:\workspace\RoboLab
/data/robot/RoboLab
```

但仓库内部结构要一致：

```text
RoboLab/
  assets/
    lyt_scenes/
    extwin/
    objects/
    ArtVIP/
  robolab/
    lyt_tasks/
    tasks/
```

### 为什么相对位置重要

USD 里的 asset reference / payload 通常是相对于当前 USD 文件解析的。例如 `assets/lyt_scenes/goat_1.usda` 中引用：

```text
@../extwin/container/fridge004/model_fridge.usd@
```

这表示：

```text
assets/lyt_scenes/goat_1.usda
assets/extwin/container/fridge004/model_fridge.usd
```

只要 `lyt_scenes` 和 `extwin` 仍然都在同一个 `assets/` 下，这个 scene 在任何电脑上都能打开。

坏例子是：

```text
@/home/sim/benchmark_lyt/RoboLab/assets/lyt_scenes/textures/foo.png@
@D:/my_assets/extwin/container/fridge004/model_fridge.usd@
```

这种路径只能在作者自己的电脑上工作，别人打开会丢材质或丢模型。

### 推荐的协作目录约定

为了避免多人互相覆盖，建议每个人或每组任务有独立命名空间：

```text
assets/lyt_scenes/
  scenes/
    alice/
      kitchen_fruit_plate.usda
    bob/
      livingroom_bookshelf.usda
  objects/
    alice/
      custom_box/
        custom_box.usd
        textures/
    bob/
      soft_food/
        bread_soft.usda

robolab/lyt_tasks/
  alice/
    kitchen_fruit_plate_lift2.py
  bob/
    livingroom_bookshelf_nav_lift2.py
```

如果暂时还用 `robolab/lyt_tasks/test_tasks/`，也建议文件名前缀带上作者或任务集名称：

```text
alice_kitchen_fruit_plate_lift2.py
bob_livingroom_bookshelf_nav_lift2.py
```

不要让两个人同时改同一个 scene 文件。USD scene 是大文本/二进制混合资产，冲突很难手动合。

### 上传和分发方案

推荐把“代码”和“大资产”分开管理。

#### 方案 A：小团队最稳妥

代码继续用 Git 仓库管理，大资产打包成统一压缩包或放到共享网盘/NAS：

```text
RoboLab code repo
RoboLab-assets-YYYYMMDD.tar.zst
```

压缩包解压后必须得到同样的目录：

```text
RoboLab/assets/lyt_scenes/
RoboLab/assets/extwin/
RoboLab/assets/objects/
RoboLab/assets/ArtVIP/
```

优点是简单，适合资产很大、Git LFS 不方便的情况。缺点是版本追踪弱，需要明确资产包版本。

#### 方案 B：长期协作推荐

使用 Git + Git LFS 管理资产：

```text
RoboLab/                 # 代码 + 小型 usd/usda + task.py
assets/                  # 大 usd/usdc/png/exr/hdr/stl 由 Git LFS 跟踪
```

建议 LFS 跟踪：

```text
*.usd
*.usdc
*.usdz
*.png
*.jpg
*.jpeg
*.exr
*.hdr
*.stl
*.obj
*.fbx
```

优点是每个人 `git pull` 后资产版本一致。缺点是需要 Git LFS 存储额度，首次 clone 会比较慢。

#### 方案 C：资产单独仓库

如果主代码仓库不适合放大资产，可以建一个单独的资产仓库或 release：

```text
RoboLab/
  assets/        # 由 RoboLab-assets 仓库、软链接或下载脚本填充
```

关键仍然是：下载/同步完成后，本地必须呈现同样的 `RoboLab/assets/...` 相对结构。

### 给协作者的 setup 要求

可以给每位协作者发一个简短 setup checklist：

```text
1. clone RoboLab 代码仓库。
2. 下载统一资产包或 git lfs pull。
3. 确认本地存在 assets/lyt_scenes、assets/extwin、assets/objects。
4. 不要在 USD 中保存 /home/xxx、D:/xxx 这类绝对路径。
5. 新 scene 放到 assets/lyt_scenes/scenes/<your_name>/。
6. 新 object 放到 assets/lyt_scenes/objects/<your_name>/ 或 assets/objects/<dataset>/。
7. 新 task.py 放到 robolab/lyt_tasks/<your_name>/ 或约定任务目录。
8. 提交前运行绝对路径扫描。
```

### 绝对路径扫描

每次提交或打包前运行：

```bash
rg -n "/home/|/Users/|/mnt/|[A-Za-z]:\\\\|extwin" \
    assets/lyt_scenes robolab/lyt_tasks \
    -g "*.usd*" -g "*.py"
```

注意：

- 命中 `@../extwin/...@` 是正常的，因为它是相对路径。
- 命中 `/home/sim/...`、`/Users/...`、`D:\...` 是需要修的。
- `doc = "Generated from ... /home/..."` 这类注释一般不影响加载，但最好也清理，避免混淆。

更聚焦地查 USD asset 路径：

```bash
rg -n "@(/home/|/Users/|/mnt/|[A-Za-z]:\\\\)" assets -g "*.usd*"
```

### 如何修 USD 路径

在 Isaac Sim 中修：

1. 打开 scene。
2. 找到丢失或绝对路径引用的 payload/reference/texture。
3. 重新指向仓库内的 `assets/...` 文件。
4. 保存时确认使用相对路径。

在 `.usda` 文本中修：

```text
@/home/sim/benchmark_lyt/RoboLab/assets/lyt_scenes/objects/sandwich/textures/foo.png@
```

改成相对于当前 `.usda` 文件的路径，例如：

```text
@textures/foo.png@
```

或：

```text
@../textures/foo.png@
```

具体取决于 texture 文件和 `.usda` 文件的相对位置。

### 交付包应该包含什么

每个协作者交付一个任务时，至少包含：

```text
assets/lyt_scenes/scenes/<author>/<scene_name>.usda
assets/lyt_scenes/objects/<author>/...        # 如果新增了自定义物体
assets/extwin/...                             # 如果用了新的 extwin 资产
assets/objects/...                            # 如果用了新的标准 object 资产
robolab/lyt_tasks/<author>/<task_name>.py
```

建议额外附一个简单说明文件：

```text
assets/lyt_scenes/scenes/<author>/<scene_name>.md
```

内容包括：

```text
scene: assets/lyt_scenes/scenes/alice/kitchen_fruit_plate.usda
task: robolab/lyt_tasks/alice/kitchen_fruit_plate_lift2.py
new_assets:
  - assets/lyt_scenes/objects/alice/custom_plate/custom_plate.usd
  - assets/extwin/new_cabinet/model_cabinet.usd
instruction:
  default: ...
validated_on:
  Isaac Sim version: ...
  RoboLab commit: ...
```

### 你如何拉回别人做的场景运行

你收到别人提交后，按这个顺序检查：

```bash
# 1. 更新代码和资产
git pull
# 或解压对方给的资产包到 RoboLab/ 下

# 2. 扫描绝对路径
rg -n "@(/home/|/Users/|/mnt/|[A-Za-z]:\\\\)" assets -g "*.usd*"

# 3. 检查 task 中硬编码路径
rg -n "/home/|/Users/|/mnt/|[A-Za-z]:\\\\" robolab/lyt_tasks -g "*.py"

# 4. 打开 scene 或运行 env.reset 验证
```

如果对方遵守了相对路径规则，你不需要把项目放到和他一样的本地目录；只要你的 `RoboLab/assets/...` 结构完整，就能跑他的 scene。

### 不影响别人的协作规则

- 每个人只在自己的 `assets/lyt_scenes/scenes/<author>/` 和 `robolab/lyt_tasks/<author>/` 下新增文件。
- 修改共享资产前先沟通，例如 `assets/extwin/`、`assets/objects/` 中已有文件。
- 新增资产尽量只新增，不覆盖别人已有的 USD、texture、material。
- scene 文件名、task 文件名、prim 名尽量全局唯一。
- 大资产不要反复改名或移动，否则所有引用它的 scene 都会断。
- 每个任务提交时附带最小可运行说明和绝对路径扫描结果。

## 设计任务

在打开 Isaac Sim 前，先把任务写成一行规格：

```text
把 <要操作的物体> 从 <初始位置/容器/表面> 移到 <目标容器/表面/相对位置>，并满足 <额外约束>。
```

示例：

```text
把 banana 从 table 上抓起来，放进 bowl 中。
把 rubiks_cube 先放进 bowl，再把 banana 放进 bowl。
把 kitchen 中的 apple_01 和 banana 拿到 living_room 的 plate_large 上。
```

设计时要确认：

- **目标对象是否可抓取**：通常需要 dynamic rigid body、collision、mass、合适 friction。
- **目标位置是否可检测**：容器用 `object_in_container`，表面用 `object_on_top`，相对位置用 `object_left_of` / `object_right_of` 等。
- **是否需要顺序**：例如“先 cube 后 banana”需要 `objects_placed_in_container_in_order` 或分阶段 `subtasks`。
- **是否需要移动底盘**：跨房间或远距离任务应考虑 `robot_profile` 和 `skill_plan`。
- **是否有干扰物**：benchmark 任务可以加入 distractors，但不要让成功条件含糊。

## 准备物体

### 使用已有物体

优先从 `assets/objects/object_catalog.json` 或 `assets/objects/README.md` 找已有资产。常见数据集包括：

| 数据集 | 说明 |
|---|---|
| `ycb` | YCB 物体 |
| `hope` | 家庭物品 |
| `hot3d` | HOT3D objects |
| `handal` | HANDAL objects |
| `vomp` | VOMP object set |
| `fruits_veggies` | 水果蔬菜 |
| `basic` | 基础形状、容器、桌面辅助物 |

### 新增物体的要求

新物体建议放在：

```text
assets/objects/<dataset>/<object_name>/<object_name>.usd
```

物体 USD 需要满足：

- 顶层 prim 设置为 `defaultPrim`。
- `defaultPrim` 名称最好与文件名一致，例如 `banana.usd` 对应 `/banana`。
- 可操作物体需要 `RigidBodyAPI`、collision、mass。
- collision 优先使用 PhysX convex decomposition。
- friction 足够大，抓取任务建议静摩擦/动摩擦在 `2.0` 到 `5.0`。
- texture/reference 使用相对路径，不要使用本机绝对路径。
- `description`、`class`、`dataset` 等属性尽量补齐，便于 catalog 和语义统计。

常用工具：

```bash
python assets/objects/_utils/update_object_properties.py assets/objects/my_dataset \
    --static 5.0 --dynamic 5.0

python assets/objects/_utils/generate_catalog.py
python assets/objects/_utils/generate_object_screenshots.py --datasets my_dataset
python assets/objects/_utils/generate_readme.py --datasets my_dataset
```

## 使用 Isaac Sim 搭建场景

### scene 应该包含什么

scene 只放任务世界本身：

- 桌子、架子、柜子、房间结构等静态或运动学物体。
- 任务涉及的可操作物体。
- 干扰物、容器、目标表面。

scene 不建议放：

- 机器人。
- policy 相机。
- benchmark 光照和背景。
- 与任务无关的大量装饰物。

机器人、相机、光照、背景通常在 environment 注册或运行配置中加入。

### 新建 scene

推荐从模板开始：

1. 打开 Isaac Sim。
2. 打开 `assets/scenes/base_empty.usda` 或一个相似 scene。
3. 另存为新的 `.usda` 文件，例如：

```text
assets/scenes/my_banana_bowl.usda
```

建议使用 `.usda`，因为它是文本格式，便于 diff、review 和检查引用路径。

### 设置 defaultPrim

顶层 prim 必须设置为 `defaultPrim`。RoboLab 的 scene import 会依赖稳定的 USD 层级，建议统一使用一个清晰的 root，例如：

```text
/root
  /table
  /banana
  /bowl
```

对于大场景也可以：

```text
/root
  /kitchen
    /apple_01
    /banana
  /living_room
    /plate_large
```

### 添加物体

在 Isaac Sim 中把 `assets/objects/` 下的 object USD 拖入 viewport 或 stage。添加后检查引用路径：

```text
../../assets/objects/fruits_veggies/banana/banana.usd
```

不要保留这种绝对路径：

```text
/home/user/project/RoboLab/assets/objects/fruits_veggies/banana/banana.usd
```

绝对路径会导致换机器、换容器或 CI 环境后 scene 失效。

### 命名 prim

prim 名称就是 task py 里使用的对象名。命名要稳定、短、可读：

```text
banana
bowl
table
rubiks_cube
grey_bin
apple_01
plate_large
model_largecabinet
```

避免：

```text
banana_very_new_final2
Cube
Object
banana copy
```

规则：

- 使用小写 snake_case。
- 多个同类物体用编号：`banana_01`、`banana_02`。
- 颜色/位置/语义可写进名字：`red_mug`、`left_bin`、`plate_large`。
- task py 中 `contact_object_list`、conditionals、subtasks、`object_prim_paths` 必须和 prim 名完全一致。

### 移动物体

在 Isaac Sim 里调整位置时，建议选中 stage tree 中的物体根 prim，通过右侧 Transform 面板修改 position/rotation。

不要直接在 viewport 中拖 mesh 子节点，否则可能移动了 mesh，而不是物体的根 `Xform`。这种 scene 看起来对了，但仿真时 collision、rigid body 或 conditionals 会错位。

### 物体摆放建议

- 物体之间留出足够抓取空间，尤其是夹爪两侧。
- 容器口径要足够大，否则 policy 成功率会被物理难度主导。
- 目标容器/表面不要被其它物体遮挡。
- 初始状态不要已经满足 success，除非任务就是“确认/整理”类。
- 需要视觉辨识的属性要明显，例如颜色、大小、类别。
- 若使用移动机器人，大件家具之间要留出底盘可通过的通道。

### 运行 settling

保存初版 scene 后，用 physics settler 让物体自然落稳，并清除残余速度：

```bash
python assets/scenes/_utils/settle_scenes.py --scene assets/scenes/my_banana_bowl.usda
```

如果确认结果没问题，可以覆盖原文件：

```bash
python assets/scenes/_utils/settle_scenes.py \
    --scene assets/scenes/my_banana_bowl.usda \
    --replace \
    --screenshot
```

settle 完建议重新打开 scene 检查：

- 物体是否掉穿桌面。
- 容器是否翻倒。
- 物体是否互相爆开。
- 位姿是否仍符合任务语言。
- 所有 reference 是否仍是相对路径。

### 生成 scene metadata

标准 benchmark scene 可以生成截图和 README：

```bash
python assets/scenes/_utils/generate_scene_metadata.py --scene assets/scenes/my_banana_bowl.usda --generate-images
python assets/scenes/_utils/generate_scene_readme_only.py
```

如果是自定义 scene 目录：

```bash
python assets/scenes/_utils/generate_scene_metadata.py \
    --scene-folder /path/to/my_scenes \
    --generate-images
```

## 编写 task.py

task py 的职责是把 scene、指令和判断逻辑绑定起来。标准结构如下：

```text
imports
  -> scene import
  -> Terminations configclass
  -> Task dataclass
       contact_object_list
       scene
       terminations
       instruction
       episode_length_s
       attributes
       subtasks
```

### 标准 task.py 模板

下面是一个最常用的“把物体放进容器”任务模板：

```python
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.conditionals import object_in_container, pick_and_place
from robolab.core.task.task import Task


@configclass
class MyBananaBowlTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=object_in_container,
        params={
            "object": "banana",
            "container": "bowl",
            "gripper_name": "gripper",
            "tolerance": 0.0,
            "require_contact_with": True,
            "require_gripper_detached": True,
        },
    )


@dataclass
class MyBananaBowlTask(Task):
    contact_object_list = ["banana", "bowl", "table"]
    scene = import_scene("my_banana_bowl.usda", contact_object_list)
    terminations = MyBananaBowlTerminations
    instruction = {
        "default": "Pick up the banana and place it in the bowl.",
        "vague": "Put the fruit in the bowl.",
        "specific": "Grasp the yellow banana on the table and place it inside the bowl.",
    }
    episode_length_s: int = 60
    attributes = ["pick_place", "semantics"]
    subtasks = [
        pick_and_place(
            object=["banana"],
            container="bowl",
            logical="all",
            score=1.0,
        )
    ]
```

### import_scene 的选择

常规 benchmark scene 放在 `assets/scenes/` 下时，可以只写文件名：

```python
scene = import_scene("banana_bowl.usda", contact_object_list)
```

`import_scene` 会在 `assets/scenes/` 中递归搜索同名 USD。

如果 scene 放在自定义目录，建议传绝对路径：

```python
import os

SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes")
scene = import_scene(os.path.join(SCENE_DIR, "goat_1.usda"), contact_object_list)
```

快速原型也可以自动导入所有 dynamic rigid body：

```python
from robolab.core.scenes.utils import import_scene_and_contact_object_list

scene, contact_object_list = import_scene_and_contact_object_list("my_scene.usda")
```

但正式 benchmark 更推荐手写 `contact_object_list`，这样 task 依赖更清楚，也避免把无关刚体加入接触追踪。

### contact_object_list 怎么写

`contact_object_list` 应包括：

- 被操作物体，例如 `banana`。
- 容器/目标表面，例如 `bowl`、`plate`、`grey_bin`。
- 需要接触检测的支撑物，例如 `table`。

如果某个 condition 需要接触信息，该物体通常要在 `contact_object_list` 中。常见例子：

```python
contact_object_list = ["banana", "bowl", "table"]
```

大场景导航任务如果主要依赖技能链，不做接触终止判断，可以为空：

```python
contact_object_list = []
```

但只要 success/subtask 需要检测某物是否被抓取、放入容器、放到表面，就应把相关物体加入列表。

### 终止条件

每个任务至少要有 `time_out`。正式 benchmark 还应有 `success`：

```python
@configclass
class Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(func=object_in_container, params={...})
```

常见成功条件：

| 场景 | 条件 |
|---|---|
| 放进容器 | `object_in_container` / `object_inside` |
| 放到表面 | `object_on_top` |
| 抓起物体 | `object_grabbed` / `object_picked_up` |
| 按相对位置放置 | `object_left_of`、`object_right_of`、`object_in_front_of`、`object_behind` |
| 竖直摆正 | `object_upright` |
| 堆叠 | `stacked` 或 `object_on_top` |
| 多物体排序 | `object_groups_in_containers` |
| 顺序放置 | `objects_placed_in_container_in_order` |

建议在 success 中加上：

```python
"require_gripper_detached": True
```

这样可以避免“物体还被夹着悬在目标上方”被误判成功。

如果希望物体确实和容器/目标接触，可以加：

```python
"require_contact_with": True
```

对于容器任务，`True` 表示要求与 container 接触；也可以指定其它物体名或列表。

### 语言指令

建议同时提供三种 instruction：

```python
instruction = {
    "default": "Put the banana in the bowl.",
    "vague": "Put the fruit away.",
    "specific": "Pick up the yellow banana on the table and place it inside the red bowl.",
}
```

写法原则：

- `default`：正常评测指令，清晰但不过度泄露实现。
- `vague`：更接近日常口语，考察语义理解。
- `specific`：明确对象、颜色、位置、目标和顺序。

指令必须和 success 一致。例如 instruction 说“放到 plate 上”，success 不应检查 `object_in_container(..., "bowl")`。

### episode_length_s

经验值：

| 任务类型 | 建议时长 |
|---|---|
| 单物体桌面 pick/place | `40` 到 `60` 秒 |
| 两到三个物体 | `60` 到 `120` 秒 |
| 排序/清理多个物体 | `120` 到 `300` 秒 |
| 精细重定向/堆叠 | `60` 到 `120` 秒 |
| 移动底盘跨区域任务 | `180` 到 `300` 秒 |

过短会把任务变成速度测试；过长会拖慢 benchmark。通常先用保守时长跑通，再根据 policy 行为和人类 teleop 耗时微调。

### attributes

`attributes` 用于筛选、统计和分析任务。常见标签：

```python
attributes = ["pick_place", "semantics", "color", "spatial", "sorting"]
```

推荐标签集合：

| 标签 | 用途 |
|---|---|
| `pick_place` | 基础抓放 |
| `semantics` | 需要理解类别或物体语义 |
| `color` | 颜色选择 |
| `size` | 大小比较 |
| `spatial` | 左右、前后、上下等空间关系 |
| `sorting` | 多物体分类/清理 |
| `counting` | 数量条件 |
| `stacking` | 堆叠 |
| `reorientation` | 姿态调整 |
| `affordance` | 需要理解用途/可供性 |
| `conjunction` | and/or/then 等组合指令 |
| `navigation` | 移动底盘或跨区域 |
| `dual_arm` | 双臂协作 |
| `mobile_base` | 底盘参与 |

## 子任务 subtasks

`subtasks` 不一定决定 episode 是否结束，但它们对进度跟踪、数据分析和 debug 很有用。

### 单物体 pick/place

```python
subtasks = [
    pick_and_place(
        object=["banana"],
        container="bowl",
        logical="all",
        score=1.0,
    )
]
```

### 多物体全部完成

```python
subtasks = [
    pick_and_place(
        object=["apple", "yogurt"],
        container="bowl",
        logical="all",
        score=1.0,
    )
]
```

### 多阶段顺序任务

```python
subtasks = [
    pick_and_place(object=["rubiks_cube"], container="bowl", score=1.0),
    pick_and_place(object=["banana"], container="bowl", score=1.0),
]
```

### 放到表面

```python
from robolab.core.task.conditionals import pick_and_place_on_surface

subtasks = [
    pick_and_place_on_surface(
        object=["banana"],
        surface="plate",
        logical="all",
        score=1.0,
    )
]
```

## Lift2 / 导航类 task.py 模板

如果任务不是简单桌面抓放，而是需要移动底盘、双臂或技能链，可以参考 `robolab/lyt_tasks/test_tasks/goat_apple_banana_plate_nav_lift2.py` 的结构。

核心字段包括：

- `object_prim_paths`：把任务对象名映射到 scene 中完整 prim path。
- `robot_profile`：声明机器人 route、底盘、双臂、默认手臂、动作模式等。
- `skill_plan`：声明导航、抓取、放置、回 home 的高层技能序列。
- `instruction`：明确任务自然语言。

模板：

```python
import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.skills import PnPOffsets, go_home, grasp, navigate_to_object, place
from robolab.core.task.task import Task


SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes")

PNP_OFFSET_GROUPS = {
    "fruit_to_plate": PnPOffsets(
        name="fruit_to_plate",
        pre_grasp=(0.0, 0.0, 0.12),
        grasp=(0.0, 0.0, 0.0),
        post_grasp=(0.0, 0.0, 0.14),
        pre_place=(0.0, 0.0, 0.14),
        place=(0.0, 0.0, 0.0),
        post_place=(0.0, 0.0, 0.14),
    ),
}


@configclass
class FruitToPlateNavLift2Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)


@dataclass
class FruitToPlateNavLift2Task(Task):
    object_prim_paths = {
        "apple_01": "/root/kitchen/apple_01",
        "banana": "/root/kitchen/banana",
        "plate_large": "/root/living_room/plate_large",
    }

    contact_object_list = []
    scene = import_scene(os.path.join(SCENE_DIR, "goat_1.usda"), contact_object_list)

    robot_profile = RobotProfileCfg(
        route=ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE,
        name="lift2",
        mount_name="lift2_mount_bbox",
        default_arm="left",
        active_arms=("left", "right"),
        active_base=True,
        base_command_mode="xyyaw",
        action_mode="absolute_ik",
        camera_mode="fixed",
        initial_joint_positions={"joint4": 0.4},
    )

    skill_plan = [
        navigate_to_object("apple_01", purpose="pick", arm="left"),
        grasp(
            object="apple_01",
            arm="left",
            pnp_offsets=PNP_OFFSET_GROUPS["fruit_to_plate"],
            grasp_hint="top",
        ),
        navigate_to_object("banana", purpose="pick", arm="right"),
        grasp(
            object="banana",
            arm="right",
            pnp_offsets=PNP_OFFSET_GROUPS["fruit_to_plate"],
            grasp_hint="top",
        ),
        navigate_to_object("plate_large", purpose="place", arm="left"),
        place(
            object="apple_01",
            target="plate_large",
            arm="left",
            pnp_offsets=PNP_OFFSET_GROUPS["fruit_to_plate"],
            place_hint="inside_or_on",
        ),
        place(
            object="banana",
            target="plate_large",
            arm="right",
            pnp_offsets=PNP_OFFSET_GROUPS["fruit_to_plate"],
            place_hint="inside_or_on",
        ),
        go_home(),
    ]

    terminations = FruitToPlateNavLift2Terminations
    instruction = {
        "default": "Pick up the apple and banana and place them on the large plate.",
        "vague": "Put the fruit on the plate.",
        "specific": "Navigate to the apple and banana, pick them up, then place both on plate_large.",
    }
    episode_length_s: int = 240
    attributes = ["pick_place", "semantics", "dual_arm", "mobile_base", "navigation"]
    subtasks = []
```

注意：

- `object_prim_paths` 的 key 应与 `skill_plan` 中对象名一致。
- value 必须是 USD stage 中真实存在的完整 prim path。
- `navigate_to_object` 要求目标附近有可导航区域；大场景需要提前检查 navigation map / dock pose。
- `PnPOffsets` 是抓放成功率的关键，建议按对象类别单独调。
- 如果要把导航类任务纳入正式 benchmark，后续最好补一个真正的 `success` termination，而不只依赖 `time_out`。

## 注册并运行任务

任务 py 写好后，需要注册成环境才能运行。

### 使用任务目录注册

可参考 `docs_CN/environment_registration.md`。典型模式：

```python
from pathlib import Path

from robolab.core.environments.factory import auto_discover_and_create_cfgs
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg
from robolab.registrations.droid.camera_presets import WRIST_LEFT
from robolab.robots.droid import (
    DroidCfg,
    DroidJointPositionActionCfg,
    ProprioceptionObservationCfg,
    contact_gripper,
)
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg
from robolab.variations.lighting import SphereLightCfg


def register_my_envs():
    task_root = Path(__file__).parent / "tasks"
    ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
    })

    auto_discover_and_create_cfgs(
        task_dir=task_root,
        pattern="*.py",
        env_prefix="",
        env_postfix="DROIDJointPosition",
        observations_cfg=ObservationCfg(),
        actions_cfg=DroidJointPositionActionCfg(),
        robot_cfg=DroidCfg,
        camera_cfg=WRIST_LEFT,
        lighting_cfg=SphereLightCfg,
        background_cfg=HomeOfficeBackgroundCfg,
        contact_gripper=contact_gripper,
        add_tags=["my_benchmark"],
    )
```

环境名通常是：

```text
<TaskName>-<EnvPostfix>-v0
```

例如：

```text
MyBananaBowl-DROIDJointPosition-v0
```

### 创建环境验证

注册后可以用 `create_env` 做一次最小验证：

```python
from robolab.core.environments.runtime import create_env

env, env_cfg = create_env(
    "MyBananaBowl-DROIDJointPosition-v0",
    device="cuda:0",
    num_envs=1,
    use_fabric=True,
)

obs, _ = env.reset()
env.close()
```

也可以直接跑对应 policy 脚本，例如：

```bash
python policies/pi0_family/run.py \
    --headless \
    --task MyBananaBowlTask \
    --num_envs 1 \
    --num-runs 1
```

具体参数以你的注册入口和 policy 脚本为准。

## 验证清单

### scene 检查

- `.usda` 能被 Isaac Sim 打开。
- 顶层 prim 设置了 `defaultPrim`。
- 所有 asset reference 都是相对路径。
- scene 中不包含机器人、benchmark 光照、policy 相机。
- dynamic 物体有 rigid body、collision、mass。
- 容器/桌面 collision 正常。
- 点击 play 后物体不会爆开、掉穿、飞走。
- settle 后初始状态仍符合任务语言。

### task.py 检查

- 文件中只有必要 imports，没有启动 Isaac app 的副作用。
- `Task` 类名唯一且可读。
- `contact_object_list` 中的名字都存在于 scene。
- conditionals 中对象名和 scene prim 名完全一致。
- `instruction["default"]` 与 `success` 条件一致。
- `episode_length_s` 足够完成任务。
- `attributes` 能支持筛选和统计。
- `subtasks` 的阶段顺序和任务描述一致。

### 运行检查

- 环境能注册成功。
- `env.reset()` 不报错。
- 画面中机器人、目标物体和目标容器/表面可见。
- 手动或 teleop 能完成任务。
- 完成后 success termination 触发。
- 失败或超时时 time_out 正常触发。
- HDF5 / result log 能记录 task name、instruction type、success。

## 常见问题

### 找不到 scene

如果写：

```python
scene = import_scene("my_scene.usda", contact_object_list)
```

RoboLab 会在默认 `assets/scenes/` 中递归查找。如果 scene 在其它目录，请传绝对路径或用 `os.path.join` 从当前 task 文件构造路径。

### 找不到物体

通常是 prim 名不一致。检查：

- Isaac Sim stage tree 中的 prim 名。
- `contact_object_list`。
- success condition 的 `object` / `container` 参数。
- `subtasks` 中的 object/container/surface。

可以用 `verify_objects_in_scene` 辅助检查：

```python
from robolab.core.scenes.utils import verify_objects_in_scene

ok, error = verify_objects_in_scene(["banana", "bowl", "table"], "assets/scenes/my_banana_bowl.usda")
print(ok, error)
```

### 物体看得到但抓不起来

优先检查：

- 是否有 collision。
- 是否有 mass。
- 是否是 dynamic rigid body。
- scale 是否异常。
- friction 是否过低。
- 夹爪是否能接近抓取点。

### success 一直不触发

优先检查：

- condition 选型是否正确：容器用 `object_in_container`，表面用 `object_on_top`。
- `require_contact_with` 是否过严。
- `require_gripper_detached` 是否导致还夹着物体时不算成功。
- 容器 collision/hull 是否合理。
- object/container 名是否与 scene 完全一致。

### success 过早触发

常见原因：

- 初始状态已经满足条件。
- 没有要求 `require_gripper_detached`。
- 没有要求接触或稳定。
- 对多物体任务使用了 `logical="any"`，但实际希望全部完成。

### Isaac Sim 中移动后仿真错位

通常是移动了 mesh 子节点，而不是根 prim。回到 stage tree，选择物体根节点调整 transform。

### 多环境运行时互相干扰

增大 `env_spacing`：

```python
env, env_cfg = create_env(
    "MyTask-DROIDJointPosition-v0",
    num_envs=8,
    env_spacing=8.0,
)
```

大场景、移动底盘、长机械臂任务需要比桌面任务更大的间距。

## Metadata 和 benchmark 维护

新增或修改任务后，重新生成 metadata：

```bash
python robolab/tasks/_utils/generate_task_metadata.py \
    --tasks-folder robolab/tasks/benchmark \
    --output-folder robolab/tasks/_metadata
```

查看统计：

```bash
python robolab/tasks/_utils/compute_task_statistics.py \
    --metadata-file robolab/tasks/_metadata/task_metadata.json \
    --verbose
```

自定义任务库也可以使用同样脚本：

```bash
python robolab/tasks/_utils/generate_task_metadata.py \
    --tasks-folder /path/to/my_task_library/tasks \
    --output-folder /path/to/my_task_library/tasks/_metadata
```

## 推荐目录结构

标准 RoboLab benchmark：

```text
assets/scenes/my_scene.usda
robolab/tasks/benchmark/my_task.py
```

自定义任务库：

```text
my_benchmark/
  scenes/
    my_scene.usda
  tasks/
    my_task.py
    _metadata/
```

LYT / Lift2 导航测试：

```text
assets/lyt_scenes/goat_1.usda
robolab/lyt_tasks/test_tasks/my_nav_lift2_task.py
```

## 交付前 Checklist

- [ ] 任务规格一句话说得清楚。
- [ ] scene 文件已保存为 `.usda`。
- [ ] scene 已运行 settling。
- [ ] 所有 reference 都是相对路径。
- [ ] prim 名、`contact_object_list`、conditionals 完全一致。
- [ ] task py 可 import。
- [ ] 环境可注册。
- [ ] `env.reset()` 成功。
- [ ] 成功完成任务时 success 触发。
- [ ] 失败时 time_out 触发。
- [ ] metadata 已更新。

## 相关文档

- [物体](objects.md)
- [场景](scene.md)
- [任务](task.md)
- [任务条件](task_conditionals.md)
- [子任务](subtask.md)
- [任务库](task_libraries.md)
- [环境注册](environment_registration.md)
- [运行环境](environment_run.md)
