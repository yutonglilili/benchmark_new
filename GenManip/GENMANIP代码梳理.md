# GenManip Project Guide And Custom Task Workflow！！！

## 1. 这份文档解决什么问题

你现在要做的事情，不只是“看懂代码”，而是要基于 GenManip 自己的脚本，模仿做一个小任务，并且完整跑通下面这条链路：

1. 定义任务
2. 选场景
3. 选资产
4. 定义动作
5. 运动与轨迹规划
6. 渲染处理
7. 数采落盘
8. 最终拿到你自己的 1 条数据

这份文档分成两部分：

- 前半部分：逐层梳理仓库里各目录、关键文件是做什么的
- 后半部分：给出一条最稳妥的“从 0 到 1 条数据”的落地路径

建议你第一次不要一上来就换新场景和新资产，而是先在官方 `banana_example.yml` 或 `minimal.yml` 上改出一个自己的小任务，先把全流程打通。

---

## 2. 先建立整体心智模型

GenManip 的最核心主线其实不复杂，可以压缩成这几步：

1. `demogen.py`
   读取任务配置，启动 Isaac Sim，进入 `DemoGenWorkflow`
2. `SceneConfig`
   把 YAML/JSON 任务配置解析成结构化配置对象
3. `Scene`
   加载场景 USD、机器人、相机、对象、物理设置
4. `build_up_scene` + `domain_randomization`
   按任务配置激活对象、摆放对象、做随机化
5. `generation_config.goal` / `action_path`
   生成任务目标和动作序列
6. `SkillFactory`
   把动作交给具体技能执行，比如 `pick_and_place`
7. `CuroboPlanner`
   负责机械臂轨迹规划
8. `PlanningRecorder`
   记录规划过程数据，保存到 `saved/demonstrations/.../trajectory/...`
9. `render.py`
   再读取 trajectory，进入 `RenderWorkflow`
10. `RenderRecorder`
   渲染 RGB / depth / mask / bbox 等，保存到 `saved/demonstrations/.../render/...`

一句话总结：

`配置 -> 场景装载 -> 对象摆放 -> 技能执行 -> 规划求解 -> 成功判定 -> trajectory 落盘 -> render 落盘`

---

## 3. 仓库逐层梳理

下面按“仓库根目录 -> 配置与资产 -> 核心包 genmanip -> 输出目录”的顺序看。

### 3.1 仓库根目录

- `README.md`
  项目总介绍，告诉你这是一个基于 Isaac Sim 的通用操作仿真套件。
- `requirements.txt`
  Python 依赖说明。
- `demogen.py`
  数采主入口。你做自定义任务时，最常用的就是这个脚本。
- `render.py`
  渲染主入口。规划轨迹生成后，再用它把图像、深度、mask 等渲染出来。
- `ray_eval_server.py`
  评测服务入口，面向并行 worker 和 server 评测，不是你做第一条数据的必需项。
- `scripts/install.sh`
  安装脚本。
- `demos/`
  示例脚本。
- `configs/`
  任务、相机、机器人等配置模板。
- `assets/`
  静态元数据和部分原始资产。
- `saved/`
  下载后的资产、环境、任务输出、缓存等。
- `standalone_tools/`
  独立工具脚本，包含资产下载、格式处理、数据检查等。
- `genmanip/`
  真正的核心代码包，下面重点讲。

### 3.2 `configs/`

这个目录决定“你要生成什么任务”。

#### `configs/tasks/`

- `minimal.yml`
  最小任务模板。最适合作为第一条数据的起点。
- `banana_example.yml`
  香蕉放到锅上的单臂 pick-and-place 示例，适合模仿。
- `banana_robotiq_example.yml`
  Robotiq 夹爪版本示例。
- `banana_robotiq_simbox_example.yml`
  SimBox 相关版本示例。
- `mobile_manip_demo.yml`
  双臂/移动操作示例，复杂度更高，不建议作为第一次自定义任务入口。
- `iros_challenge_refined_*/*.yml`
  IROS 挑战任务配置。
- `scaling_up/*.yml`
  大规模生成配置。
- `ebench/`
  Benchmark 打包配置和说明。

#### `configs/cameras/`

- `fixed_camera.yml`
  默认固定相机配置，最常用。
- `fixed_camera_for_debug.yml`
  调试场景时更方便的相机配置。
- `fixed_camera_robotiq.yml`、`fixed_camera_aloha_*`、`fixed_camera_lift2_*`
  针对不同机器人或实验设置的相机模板。
- `mf_camera*.yml`
  多视角相机配置。

#### `configs/robots/`

- `curobo/franka.yml`
  Franka 的 cuRobo 规划配置。
- `curobo/franka_robotiq.yml`
  Franka + Robotiq 的 cuRobo 规划配置。
- `tcp/franka_tcp.yaml`
  Franka TCP 定义。
- `tcp/franka_robotiq_tcp.yaml`
  Franka + Robotiq TCP 定义。

#### `configs/miscs/`

- `anygrasp.yml`
  AnyGrasp 服务地址配置。

### 3.3 `assets/` 和 `saved/`

这两个目录要分开理解：

- `assets/`
  更像“元数据和模板源”。
- `saved/`
  更像“实际使用中的下载资产、运行环境、生成结果”。

#### `assets/`

- `assets/objects/`
  对象元数据。
  这里默认会配合 `objaverse_annotation_refined_pnp.pickle`、`articulation_data.json` 一类文件，给对象 UID、caption、category、尺寸、是否可抓、是否带 articulation 等信息。
- `assets/robots/`
  机器人相关原始描述资源。

#### `saved/`

- `saved/assets/`
  实际运行时加载的 USD 资产目录。
  期望这里会有：
  - `scene_usds/...`
  - `object_usds/...`
  - `robot_usds/...`
  - `miscs/...`
- `saved/demonstrations/`
  规划轨迹和渲染输出最终会落在这里。
- `saved/tasks/`
  Evalgen/benchmark 模式下生成的任务包。
- `saved/eval_results/`
  评测输出。
- `saved/envs/curobo/`
  内置/下载的 cuRobo 环境。
- `saved/.cache/`
  huggingface 等缓存。

### 3.4 `demos/`

- `demos/example_case/replay.py`
  回放已有任务/轨迹的脚本，适合你检查生成结果。
- `demos/example_case/test_demoscene.py`
  轻量级场景和相机连通性测试脚本。
- `demos/example_case/export_object_from_scene.py`
  从场景导出对象。
- `demos/example_case/dolly_zoom.py`
  相机效果示例。
- `demos/develop/*`
  偏开发辅助。

### 3.5 `standalone_tools/`

这个目录不是主链路，但非常实用。

- `download_assets.py`
  下载基础场景、香蕉示例资产、机器人资产、Objaverse 子集等。
- `collect_benchmark_assets.py`
  收集 benchmark 资产。
- `genmanip2lerobot.py`
  数据格式转换。
- `data_vis.py`
  数据可视化。
- `client.py`
  客户端辅助脚本。
- `fake_port.py`
  端口辅助调试。
- `tools/usda_gen.py`
  如果 `.usda` 代理文件缺失，可批量生成。
- `verify/check_data_valid.py`
  检查 trajectory/render 目录结构和关键数据是否完整。
- `for_developper/assets_process/*`
  资产预处理、USD 转换、mesh 导入导出等开发者工具。
- `for_developper/data_process/*`
  数据后处理脚本。

---

## 4. `genmanip/` 核心代码包逐层梳理

这个目录是整个项目的核心。

### 4.1 `genmanip/core/`

这是最底层抽象。

#### `core/registry.py`

- 通用注册器。
- 机器人、技能、指标都通过这个机制做插件式加载。

#### `core/scene/`

- `scene_config.py`
  任务配置的数据模型。你在 YAML 里写的字段，最后基本都由这里定义和校验。
- `scene.py`
  场景运行时核心对象。
  负责：
  - 加载 USD 场景
  - 收集对象
  - 创建机器人
  - 创建相机
  - 初始化物理
  - 建立 metrics manager
  - 推进一步仿真

#### `core/robot/`

- `base.py`
  机器人通用抽象。
  定义了：
  - 机器人创建接口
  - planner 绑定接口
  - FK / IK
  - 轨迹规划接口
- `singlearm_manip.py`
  单臂操作抽象。
- `dualarm_manip.py`
  双臂/移动操作抽象。
- `utils.py`
  `RobotFactory` 定义。

#### `core/skill/`

- `base.py`
  技能基类。
- `utils.py`
  `SkillFactory` 定义。

#### `core/metrics/`

- `base.py`
  指标基类。
- `metrics_manager.py`
  负责把 goal 转换成可执行 success metrics，并逐步评估任务是否完成。
- `utils.py`
  `MetricFactory` 相关工具。

#### `core/evaluator/`

这是 server/eval 体系，不是你做第一条样本的主入口，但要知道它的角色。

- `eval_server.py`
  评测服务。
- `isaac_worker.py`
  单个 Isaac worker。
- `isaac_worker_pool.py`
  worker 池。
- `env.py`
  评测环境抽象。
- `progress_manager.py`
  进度管理。
- `exceptions.py`
  异常定义。
- `logging_utils.py`
  日志工具。
- `utils.py`
  评测辅助方法。

### 4.2 `genmanip/demogen/`

这是“数据生成”主链路。

#### `demogen/workflow/`

- `workflow/demogen.py`
  数采主工作流。
  核心顺序就是：
  - 读取 config
  - 构造 `SceneConfig`
  - 初始化 `Scene`
  - `preload_objects`
  - `build_up_scene`
  - `domain_randomization`
  - `collect_task_data`
  - 调技能执行动作
  - 用 `MetricsManager` 判断成功
  - 用 `PlanningRecorder` 保存 trajectory
- `workflow/render.py`
  渲染工作流。
  它会读取前一步生成的 trajectory，然后重建场景、回放轨迹并渲染 RGB/depth/mask。
- `workflow/utils.py`
  工作流辅助函数。
  包括：
  - 判断任务是否已完成
  - 处理 `goal`
  - 生成 `task_path`
  - 重写 instruction

#### `demogen/random_place/`

- `random_place.py`
  对象摆放核心逻辑。
  支持 `top/in/near/left/right/front/back/between` 等关系的摆放采样。
- `scene_graph_placement.py`
  基于 scene graph 的摆放。
- `__init__.py`
  包初始化。

#### `demogen/recoder/`

这里名字是 `recoder`，但实际上就是 recorder。

- `planning_recorder.py`
  保存 planning 阶段数据。
  重点记录：
  - robot qpos/qvel
  - arm_action / gripper_action
  - object pose
  - articulation pose
  - frame status
  - meta_info.pkl
  - lmdb
- `render_recorder.py`
  保存 render 阶段数据。
  重点记录：
  - RGB
  - depth
  - semantic mask
  - bbox2d / bbox3d
  - tcp trace
  - object pose
  - robot state
  - meta_info.pkl
  - lmdb
- `utils.py`
  recorder 相关解析工具。

### 4.3 `genmanip/extensions/`

这里是插件扩展层，所有“默认机器人/默认技能/默认指标”都在这里。

#### `extensions/robots/`

- `__init__.py`
  自动 import 各机器人实现，让它们注册到 `RobotFactory`。
- `default/franka/panda_hand.py`
  Franka + Panda Hand 的实现。第一次自定义任务最推荐走这条。
- `default/franka/robotiq.py`
  Franka + Robotiq。
- `default/franka/robotiq_simbox.py`
  Robotiq SimBox 版本。
- `default/aloha_split/piper.py`
  Aloha Split / Piper。
- `default/r5a/lift2.py`
  Lift2 / R5a 相关机器人实现。

#### `extensions/skills/`

- `__init__.py`
  自动加载技能实现。
- `default/pick_and_place/pick_and_place.py`
  最核心的默认技能。你做第一条数据大概率就是靠它。
- `default/pick_and_place/utils.py`
  pick-and-place 规划前处理。
- `default/pick/utils.py`
  pick 相关辅助。
- `default/move_to/move_to.py`
  移动/底盘对齐类动作，更多用于双臂/移动操作。
- `default/custom_motion/custom_motion.py`
  自定义 motion。

#### `extensions/metrics/`

- `__init__.py`
  自动加载指标实现。
- `default/sr_based_genmanip_relationship.py`
  最关键的 success metric。
  它负责判断 `top/in/left/right/front/back/near` 等关系是否达成。
- `default/sr_based_genmanip_range.py`
  范围约束指标。
- `default/sr_based_genmanip_axis_align.py`
  轴对齐指标。
- `default/check_joint_angle.py`
  关节角检查。
- `default/match_local_world_orientation.py`
  朝向匹配。
- `default/count_multi_object_relationship.py`
  多对象关系计数。
- `exciting_benchmark/*.py`
  benchmark 定制指标实现。

### 4.4 `genmanip/utils/`

这是大型工具层。

#### `utils/loader/`

这是最重要的工具子模块之一。

- `scene.py`
  场景装载与恢复工具。
  包括：
  - 加载世界 USD
  - 收集对象列表
  - 创建相机
  - preload objects
  - 恢复 trajectory/render 场景
- `domain_randomization.py`
  场景构建和随机化。
  包括：
  - build_up_scene
  - reset_scene
  - 相机随机化
  - 机器人初始位姿随机化
  - 桌子/材质/光照随机化
- `asset_search.py`
  通过路径表达式搜索资产。
- `preload_rules.py`
  资产预载入规则。
- `hardcode_rule.py`
  特定规则修补。
- `utils.py`
  loader 通用辅助。

#### `utils/planner/`

- `planner/curobo/base.py`
  cuRobo 封装，是默认轨迹规划核心。
- `planner/mplib/utils.py`
  mplib 辅助，部分随机姿态/IK 场景会用到。

#### `utils/annotation/`

- `annotation/object_pool.py`
  对象元数据池。
  负责从 `.pickle` 里读取对象 UID、caption、category、shape 等信息。

#### `utils/anygrasp/`

- `anygrasp.py`
  AnyGrasp 抓取相关接口。

#### `utils/pointcloud/`

- `pointcloud.py`
  点云生成与处理。
- `transform.py`
  点云变换。
- `utils.py`
  点云数据结构与工具。

#### `utils/usd_utils/`

这是底层 USD/Isaac 操作工具集。

- `camera_utils.py`
  相机参数、annotator、图像获取。
- `collision_utils.py`
  collider 操作。
- `physics_utils.py`
  物理设置。
- `prim_utils.py`
  prim 操作。
- `rigid_utils.py`
  rigid body 操作。
- `joint_utils.py`
  关节相关工具。
- `material_utils.py`
  材质操作。
- `light_utils.py`
  光照操作。
- `mesh_utils.py`
  mesh 处理。
- `semantic_utils.py`
  语义标签。
- `transform_utils.py`
  USD 坐标与变换工具。
- `export_utils.py`
  导出工具。
- `__init__.py`
  对外统一导出。

#### `utils/standalone/`

通用纯 Python 工具。

- `file_utils.py`
  配置加载、pickle/json/yaml 保存、默认路径解析。
- `utils.py`
  通用辅助，包含 `parse_demogen_config` 等。
- `transform_utils.py`
  位姿和变换数学。
- `robot_utils.py`
  机器人辅助。
- `pc_utils.py`
  几何/点云区域计算。
- `frame_utils.py`
  帧相关工具。
- `meta_utils.py`
  处理配置里随机选项、投影等逻辑。
- `socket_utils.py`
  socket 工具。
- `io_utils.py`
  I/O 工具。
- `gpt_utils.py`
  GPT 相关辅助。
- `version_utils.py`
  老版本配置兼容处理。

#### `utils/rerun/`

- `rerun_utils.py`
  rerun 可视化辅助。

---

## 5. 从代码角度看“全流程”到底怎么串起来

下面按运行时真实顺序梳理。

### 5.1 任务定义

入口是：

- `demogen.py`

它会读取 `-cfg` 指向的任务文件，然后进入：

- `genmanip/demogen/workflow/demogen.py`

这个文件里：

1. `load_task_config(args.config)` 读 YAML
2. `parse_demogen_config(self.config)` 取出 `demonstration_configs`
3. 每个 config 都会转成 `SceneConfig`

也就是说，你定义任务最重要的地方就是任务 YAML。

### 5.2 场景选择

由这几个字段决定：

- `usd_name`
- `table_uid`
- `domain_randomization.cameras.config_path`

实际加载逻辑在：

- `core/scene/scene.py`
- `utils/loader/scene.py`

`Scene.initialize()` 会从：

- `saved/assets/<usd_name>.usda`

去加载场景代理文件，再把场景中的对象、桌子、机器人、相机都挂起来。

### 5.3 资产选择

有两种主要方式：

1. 用已有对象 UID
   `object_config.<key>.type: existed_object`
2. 从路径加载对象
   `object_config.<key>.type: load_object_from_path`

对象元数据默认来自：

- `assets/objects/objaverse_annotation_refined_pnp.pickle`

articulation 元数据默认来自：

- `assets/objects/articulation_data.json`

对应代码：

- `utils/loader/scene.py` 里的 `load_object_pool`
- `utils/loader/scene.py` 里的 `load_articulation_data`

### 5.4 场景摆放

相关逻辑在：

- `utils/loader/domain_randomization.py`
- `demogen/random_place/random_place.py`

这里会根据 `layout_config.type` 决定如何摆：

- `None`
  不额外随机摆放
- `random_obj1_range`
  在范围内随机摆放某对象
- `random_custom_tableset`
  自定义一组对象的随机布局
- `scene_graph`
  基于 scene graph 摆放

你第一次做最小任务，推荐沿用 `banana_example.yml` 的 `random_obj1_range`，或者直接用 `minimal.yml` 的 `None`。

### 5.5 动作定义

动作入口是：

- `generation_config.action_path`

有两种模式：

1. `mode: auto`
   自动从 `goal` 推动作
2. `mode: manual`
   你自己写 `actions`

代码在：

- `demogen/workflow/utils.py`

`auto` 模式最省事，特别适合最简单的单步 pick-and-place。
因为默认如果动作里没写 `type`，执行时会默认走：

- `pick_and_place`

### 5.6 技能执行

动作最终通过：

- `SkillFactory.get(...)`

映射到技能实现。

默认最重要的是：

- `extensions/skills/default/pick_and_place/pick_and_place.py`

这个技能会做几件事：

1. 确定抓取对象和目标对象
2. 计算抓取姿态
3. 计算放置终态
4. 调 planner 求轨迹
5. 回放轨迹并记录

如果是移动底盘或双臂对齐，会更多用：

- `extensions/skills/default/move_to/move_to.py`

### 5.7 运动与轨迹规划

规划核心在：

- `utils/planner/curobo/base.py`

机器人实例在创建时就会绑定自己的 planner。
例如 Franka：

- `extensions/robots/default/franka/panda_hand.py`

它会：

1. 创建 Franka 机器人
2. 读取 `configs/robots/curobo/franka.yml`
3. 初始化 `CuroboPlanner`

所以“规划能不能跑通”强依赖：

- 机器人配置
- 场景碰撞体设置
- 目标抓取姿态是否合理
- 对象尺寸/碰撞属性是否合理

### 5.8 成功判定

执行完成后，不是简单看代码是否跑完，而是看 metric。

核心逻辑在：

- `core/metrics/metrics_manager.py`
- `extensions/metrics/default/sr_based_genmanip_relationship.py`

例如你的 goal 写的是：

- `position: top`

最后就会检查 obj1 是否真的在 obj2 的上方/支撑区域上。

### 5.9 数采保存

规划阶段保存由：

- `demogen/recoder/planning_recorder.py`

负责，输出目录通常是：

- `saved/demonstrations/<task_name>/trajectory/<episode_name>/`

典型文件：

- `meta_info.pkl`
- `config.yaml`
- `lmdb/`
  - `data.mdb`
  - `lock.mdb`
  - `info.json`

### 5.10 渲染保存

渲染阶段由：

- `render.py`
- `demogen/workflow/render.py`
- `demogen/recoder/render_recorder.py`

负责，输出目录通常是：

- `saved/demonstrations/<task_name>/render/<episode_name>/`

它会把：

- RGB
- depth
- semantic mask
- bbox
- tcp trace
- robot/object state

写入 render 的 `lmdb` 和 `meta_info.pkl`。

---

## 6. 如果你要做一个自己的小任务，最推荐的推进方式

不要一口气同时换：

- 新场景
- 新对象
- 新机器人
- 新动作
- 新相机

最稳妥的顺序应该是：

### 第 1 步：先复制官方最小样例

最推荐从这两个模板选一个：

- `configs/tasks/minimal.yml`
- `configs/tasks/banana_example.yml`

我更推荐你第一次用：

- `banana_example.yml`

原因：

- 它已经包含完整的 scene、object、goal、planner、camera
- 是标准单臂 pick-and-place
- 最适合验证你的环境和整条 pipeline

### 第 2 步：先只改“任务身份”，别急着换资产

先复制一个新文件，比如：

- `configs/tasks/my_first_task.yml`

先改这些字段：

- `task_name`
- `instruction`
- `num_episode: 1`
- `num_test: 1`

先保持下面这些不变：

- `usd_name`
- `table_uid`
- `robots`
- `camera config`
- `object_config`
- `goal`

这样你的第一轮目的不是“任务创新”，而是“确认全链路能产出 1 条数据”。

### 第 3 步：再开始做你自己的任务定义

你真正要改的主要是这几部分：

#### A. `task_name`

必须改，避免和官方任务输出目录冲突。

#### B. `instruction`

这是语言指令。

#### C. `object_config`

定义任务里有哪些对象。

最常见写法：

```yaml
object_config:
  "0":
    type: existed_object
    uid_list:
      - fb1b6fc41f7e49adbf467e5e5988d190
  "1":
    type: existed_object
    uid_list:
      - 1fdc84a7be2c4348b281490c89d76062
```

这里 `"0"`、`"1"` 只是任务内引用 ID，不是资产真实 UID。

#### D. `generation_config.goal`

这是任务成功条件，也是默认动作生成依据。

最小 pick-and-place 目标一般像这样：

```yaml
generation_config:
  action_path:
    mode: auto
    robot: 0
  articulation: []
  goal:
    - - obj1_uid:
          - "0"
        obj2_uid:
          - "1"
        position:
          - top
  mode: manual
  planner: curobo
```

这里的含义是：

- 把任务内对象 `"0"` 放到任务内对象 `"1"` 的 `top`

#### E. `layout_config`

如果你不想先碰随机摆放，第一次可以直接用：

```yaml
layout_config:
  ignored_objects: []
  type: None
```

如果你希望起始布局稍微有变化，可以用 `banana_example.yml` 的：

```yaml
layout_config:
  ignored_objects: []
  random_range_angle: 0
  random_range_h: 0.35
  random_range_w: 0.4
  random_range_x: -0.15
  random_range_y: 0.1
  type: random_obj1_range
```

#### F. `robots`

第一次建议保持：

```yaml
robots:
  - type: manip/franka/panda_hand
```

因为这一条是最成熟、最稳的路径。

#### G. `domain_randomization.cameras.config_path`

第一次建议保持：

- `configs/cameras/fixed_camera.yml`

#### H. `usd_name` 和 `table_uid`

这两个字段决定你加载哪个场景。

第一次建议不要换。
等你先拿到 1 条数据之后，再换成自己的场景。

---

## 7. 我建议你分成两轮，而不是一轮完成

### 7.1 第一轮目标：只求产出 1 条成功数据

做法：

1. 复制 `banana_example.yml`
2. 改成 `my_first_task.yml`
3. 只改：
   - `task_name`
   - `instruction`
   - `num_episode: 1`
   - `num_test: 1`
4. 运行 `demogen.py`
5. 运行 `render.py`
6. 检查输出目录

这一轮先不追求“我的新资产、新场景、新关系”，只追求把链路打通。

### 7.2 第二轮目标：换成你自己的任务元素

等第一轮通了，再逐步替换：

1. 替换 instruction
2. 替换 object uid
3. 替换 relation
4. 替换 layout
5. 替换 scene
6. 最后才考虑换 robot

---

## 8. 你真正要做的事情，按执行顺序列出来

下面这部分最重要。你可以直接照着做。

### 8.1 准备环境和资产

你至少要确认下面这些东西齐了：

1. Isaac Sim 可正常启动
2. cuRobo 环境可用
3. `saved/assets/scene_usds/...` 存在对应场景
4. `saved/assets/object_usds/...` 存在对应对象 USD
5. 任务引用的 `.usda` 代理文件存在

如果缺基础资产，可以先用：

```bash
python standalone_tools/download_assets.py --dataset basic
python standalone_tools/download_assets.py --dataset banana
python standalone_tools/download_assets.py --dataset objaverse-subset
```

如果缺 `.usda` 代理文件，可以用：

```bash
python standalone_tools/tools/usda_gen.py -f saved/assets/scene_usds -r
```

### 8.2 先造你的任务配置文件

建议从这里复制：

- `configs/tasks/banana_example.yml`

新建：

- `configs/tasks/my_first_task.yml`

第一版建议至少改成这样：

```yaml
demonstration_configs:
  - task_name: My_First_Task
    instruction: put the banana on the top of the vintage rusty frying pan.
    usd_name: scene_usds/debug_scenes/banana_plate_scenes/base
    table_uid: aa49db8a801d402dac6cf1579536502c
    mode: manual
    num_episode: 1
    robots:
      - type: manip/franka/panda_hand
    domain_randomization:
      cameras:
        type: fixed
        config_path: configs/cameras/fixed_camera.yml
      random_environment:
        has_wall: false
        hdr: false
        robot_base_position: false
        robot_eepose: false
        table_texture: false
        table_type: false
        wall_texture: false
      rewrite_instruction: false
    generation_config:
      action_path:
        mode: auto
        robot: 0
      articulation: []
      goal:
        - - obj1_uid:
              - "0"
            obj2_uid:
              - "1"
            position:
              - top
      mode: manual
      planner: curobo
    layout_config:
      ignored_objects: []
      random_range_angle: 0
      random_range_h: 0.35
      random_range_w: 0.4
      random_range_x: -0.15
      random_range_y: 0.1
      type: random_obj1_range
    object_config:
      "0":
        type: existed_object
        uid_list:
          - fb1b6fc41f7e49adbf467e5e5988d190
      "1":
        type: existed_object
        uid_list:
          - 1fdc84a7be2c4348b281490c89d76062
    preprocess_config:
      - type: collider
        config:
          type: convexDecomposition
          config: default
      - type: ccd

evaluation_configs:
  - task_name: My_First_Task
    instruction: put the banana on the top of the vintage rusty frying pan.
    usd_name: scene_usds/debug_scenes/banana_plate_scenes/base
    table_uid: aa49db8a801d402dac6cf1579536502c
    mode: manual
    num_test: 1
    robots:
      - type: manip/franka/panda_hand
    domain_randomization:
      cameras:
        type: fixed
        config_path: configs/cameras/fixed_camera.yml
      random_environment:
        has_wall: false
        hdr: false
        robot_base_position: false
        robot_eepose: false
        table_texture: false
        table_type: false
        wall_texture: false
      rewrite_instruction: false
    generation_config:
      action_path:
        mode: auto
        robot: 0
      articulation: []
      goal:
        - - obj1_uid:
              - "0"
            obj2_uid:
              - "1"
            position:
              - top
      mode: manual
      planner: curobo
    layout_config:
      ignored_objects: []
      random_range_angle: 0
      random_range_h: 0.35
      random_range_w: 0.4
      random_range_x: -0.15
      random_range_y: 0.1
      type: random_obj1_range
    object_config:
      "0":
        type: existed_object
        uid_list:
          - fb1b6fc41f7e49adbf467e5e5988d190
      "1":
        type: existed_object
        uid_list:
          - 1fdc84a7be2c4348b281490c89d76062
    preprocess_config:
      - type: collider
        config:
          type: convexDecomposition
          config: default
      - type: ccd
```

这个版本本质上还是官方 banana 流程，但已经是你的任务名字、你的输出目录、你的 1 条样本。

### 8.3 先跑 planning / trajectory

```bash
python demogen.py -cfg configs/tasks/my_first_task.yml -l
```

说明：

- `-l` 表示本地 GUI 模式，第一次调试更直观
- 如果你在服务器无界面环境，可去掉 `-l`

跑完后，你期待看到：

- `saved/demonstrations/My_First_Task/trajectory/...`

里面应至少有：

- `meta_info.pkl`
- `config.yaml`
- `lmdb/`

### 8.4 再跑 render

```bash
python render.py -cfg configs/tasks/my_first_task.yml -l
```

跑完后，你期待看到：

- `saved/demonstrations/My_First_Task/render/...`

里面应至少有：

- `meta_info.pkl`
- `config.yaml`
- `lmdb/`

### 8.5 做数据完整性检查

```bash
python standalone_tools/verify/check_data_valid.py --data_path saved/demonstrations/My_First_Task/trajectory --type trajectory
python standalone_tools/verify/check_data_valid.py --data_path saved/demonstrations/My_First_Task/render --type render
```

### 8.6 用 replay 或 scene test 做肉眼确认

可选用：

- `demos/example_case/replay.py`
- `demos/example_case/test_demoscene.py`

确认：

1. 对象初始布局合理
2. 机械臂抓取姿态合理
3. 放置关系正确
4. 相机视角能拍到关键对象

---

## 9. 当你准备把它改成“你自己的任务”时，要改哪里

这里按任务元素拆开说。

### 9.1 改语言指令

改：

- `instruction`

如果你还想让系统自动根据 goal 重写语言，可以打开：

- `domain_randomization.rewrite_instruction: true`

### 9.2 改成功关系

改：

- `generation_config.goal`

最常见关系有：

- `top`
- `in`
- `near`
- `left`
- `right`
- `front`
- `back`

对应 success check 主要在：

- `extensions/metrics/default/sr_based_genmanip_relationship.py`

### 9.3 改动作生成方式

如果还是简单单步搬运，继续用：

- `action_path.mode: auto`

如果你要多步动作或者插入移动底盘动作，就改成：

- `action_path.mode: manual`
- `action_path.actions: [...]`

并给每一步写 `type`，比如：

- `pick_and_place`
- `move_to`

### 9.4 改对象

改：

- `object_config`

方式 1：继续用 `existed_object`

适合已有 UID 的对象。

方式 2：用 `load_object_from_path`

适合你明确知道 USD 路径的对象，例如：

```yaml
object1:
  type: load_object_from_path
  path: scene_usds/IROS_scenes_aloha_final/object_place1/clock
  fixed_scale: 0.0007
  option:
    - plain_replace
```

### 9.5 改布局

改：

- `layout_config`

如果只是单对象轻微随机，优先用：

- `random_obj1_range`

如果要多对象联合布局，再考虑：

- `random_custom_tableset`

### 9.6 改场景

改：

- `usd_name`
- `table_uid`

注意：

- 这两个字段必须和真实场景 USD 中的对象组织对应
- 这是最容易引入新问题的一步

所以建议放到你已经拿到第一条数据之后再做。

### 9.7 改机器人

改：

- `robots`

支持的默认实现入口可以从这里看：

- `extensions/robots/default/franka/panda_hand.py`
- `extensions/robots/default/franka/robotiq.py`
- `extensions/robots/default/aloha_split/piper.py`
- `extensions/robots/default/r5a/lift2.py`

第一次不建议换机器人。

---

## 10. 你最终会得到哪些输出

### 10.1 trajectory 阶段

目录：

- `saved/demonstrations/<task_name>/trajectory/<episode_name>/`

关键内容：

- `meta_info.pkl`
  任务元数据、frame status、key 索引等
- `config.yaml`
  当次任务配置快照
- `lmdb/`
  - 标量序列
  - 机器人状态
  - object pose
  - action 记录

### 10.2 render 阶段

目录：

- `saved/demonstrations/<task_name>/render/<episode_name>/`

关键内容：

- `meta_info.pkl`
- `config.yaml`
- `lmdb/`
  - RGB 图像
  - depth
  - semantic mask
  - bbox
  - tcp trace
  - state

如果你只想证明“我已经拿到一条自己的数采数据”，最小标准就是：

1. trajectory 目录里有一条有效 episode
2. render 目录里有对应 episode
3. `check_data_valid.py` 能通过

---

## 11. 最小落地方案，我替你直接定一个

如果你的目标是“尽快拿到第一条自己任务的数据”，我建议你严格按下面做：

### 方案 A：最稳妥

1. 复制 `configs/tasks/banana_example.yml`
2. 新建 `configs/tasks/my_first_task.yml`
3. 只改：
   - `task_name`
   - `instruction`
   - `num_episode: 1`
   - `num_test: 1`
4. 跑：
   - `python demogen.py -cfg configs/tasks/my_first_task.yml -l`
   - `python render.py -cfg configs/tasks/my_first_task.yml -l`
5. 检查：
   - `saved/demonstrations/My_First_Task/trajectory/...`
   - `saved/demonstrations/My_First_Task/render/...`

这一步完成后，你已经完成了“模仿造一个小任务并拿到 1 条数据”。

### 方案 B：再往前一步，开始有一点你自己的内容

在方案 A 成功后，再改：

1. `generation_config.goal` 的关系
2. `object_config` 的对象 UID
3. `layout_config`

但仍然不要先改：

1. 机器人
2. 场景 USD
3. 相机系统

---

## 12. 常见坑

### 12.1 场景能加载，但 `.usda` 缺失

现象：

- workflow 提示 USD file does not exist

处理：

```bash
python standalone_tools/tools/usda_gen.py -f saved/assets/scene_usds -r
```

### 12.2 资产路径存在，但对象 metadata 对不上

现象：

- UID 找不到
- caption/尺寸/是否可抓信息缺失

处理：

- 检查 `assets/objects/objaverse_annotation_refined_pnp.pickle`
- 检查 `domain_randomization.object_data_path`

### 12.3 规划失败

常见原因：

1. 抓取姿态不合理
2. 碰撞体太激进
3. 目标放置点不可达
4. 对象 scale 不合理
5. layout 把物体摆到奇怪位置

第一次建议：

- 先不要改官方 banana 的对象和场景

### 12.4 生成了 trajectory，但 render 没产出

常见原因：

1. trajectory 目录不完整
2. render 目录已存在被跳过
3. 相机 annotator 异常
4. recovery_scene_render 阶段恢复失败

优先检查：

- `meta_info.pkl`
- `lmdb/info.json`
- render 日志

---

## 13. 最后给你的实操建议

如果你的目标是“尽快复刻出一个自己的任务并拿到 1 条数据”，最优先级不是“创新”，而是“变量隔离”。

请按这个顺序推进：

1. 先复制 `banana_example.yml`
2. 只改任务名字和条数，先拿到 1 条数据
3. 再改 instruction
4. 再改 goal relation
5. 再改 object uid
6. 再改 layout
7. 最后才改场景和机器人

这样你每次只改一层，出了问题也知道该往哪一层查：

- 配置层
- 装载层
- 摆放层
- 技能层
- 规划层
- 渲染层
- 落盘层

如果你愿意，下一步最自然的动作就是：

1. 我再帮你基于 `banana_example.yml` 直接产出一个 `configs/tasks/my_first_task.yml`
2. 然后我再继续帮你把“你自己的第一个任务”具体字段填好

那样你就可以直接开始跑，不用再自己手动拼配置。
