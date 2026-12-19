# 单 skill、组合 skill 与最终评测任务索引

> 当前判定版本 `stable-state-2026-12-19`。本页是 01–34 的正式任务设计、成功与进度判定规范。参见[运行规则](#geometry-rules)和[任务清单](TASK_CATALOG.md)。

本文件汇总任务指令、成功判定和资产索引。单 skill 与组合 skill 使用各自的正式 task Python 定义和优化后的 `scene.usda`；两类任务均使用 evaluation seed **25–48（24 个 seed）**，development 为 1–12，validation 为 13–24。

资产索引由三部分组成：任务文件（指令与判定）、`scene.usda`（场景入口）和任务清单指定的 `seed_file`（seed/初始状态索引）。下面的 MOVABLE/TARGETS/JOINTS 是任务代码中实际引用的 prim 索引。

## 最终评测协议

| 项目 | 单 skill | 组合 skill |
|---|---|---|
| 任务数量 | 24 | 10 |
| 最终 seed | 25–48，共 24 个 | 25–48，共 24 个 |
| 成功判定 | 任务 `success()` 返回真，最终按 `task_completed` 记录 | 所有 final 状态同时稳定成立，最终按 `task_completed` 记录 |
| 场景资产 | `assets/optimized_single_skill_tasks/Task_XX_*/scene.usda` | `assets/optimized_combo_skill_tasks/Task_XX_*/scene.usda` |

这两套正式任务的留出评测使用 seed 25–48。另列的 Frozen 35–64 有场景和任务清单，尚无对应的正式成功回调，本规范不把它们计入已实现的评测。

<a id="joint-standard"></a>

## 门与抽屉的唯一评测标准（2026-12-19 起）

以下标准适用于所有方法、所有 seed 分区，以及任务中所有柜门、冰箱门、微波炉门、抽屉和空气炸锅抽篮。按本次确认，已实现范围为 24 个单 skill、10 个组合 skill 和现有独立任务入口；frozen 35–64 本次不处理。

| 操作 | 唯一成功条件 |
| --- | --- |
| 开门 | 当前门与完全关闭姿态的最短夹角 **≥75°** |
| 关门 | 当前门与完全关闭姿态的最短夹角 **≤5°** |
| 开抽屉 / 抽篮 | 从完全关闭位置沿开启轴的有符号开度 **≥0.75 L** |
| 关抽屉 / 抽篮 | 相对完全关闭位置的轴向距离绝对值 **≤0.05 L** |

每个 seed 单独读取实际加载 USD 的上下限。滑轨总行程 L = upperLimit − lowerLimit。seed 会一起平移两端的限位以重设关节坐标，不能用 upperLimit 本身或 reset 后的增量代替行程。利用关闭端、局部关节轴和锚点在固定柜体坐标系内重建全闭位姿，排除柜体平移或旋转。门取相对全闭姿态的最短旋转角，范围为 0–180°。滑轨沿打开方向投影，关抽屉取轴向距离绝对值。角度保留 4 位小数，距离和行程换算的阈值保留 6 位小数（米），边界计成功。

| 滑动资产 | 任务 | L（m，约） | 打开下限（m） | 关闭上限（m） | 拉到底的外轮廓投影重叠（约） |
|---|---|---:|---:|---:|---:|
| 餐桌小抽屉 | 05、10 | 0.200000 | 0.150000 | 0.010000 | 88 mm |
| 白色床头柜抽屉 | 11 | 0.305099 | 0.228824 | 0.015255 | 89 mm |
| 白色床头柜抽屉 | 20 | 0.300345 | 0.225259 | 0.015017 | 88 mm |
| 空气炸锅抽篮 | 17、21 | 0.180000 | 0.135000 | 0.009000 | 19 mm |
| 取杯用抽屉 | 16 | 0.220000 | 无开关要求 | 无开关要求 | 68 mm |
| 餐桌小抽屉 | 25、32 来源 | 0.200000 | 0.150000 | 0.010000 | 88 mm |
| 茶几接收抽屉 | 32 目标 | 0.273837 | 0.205378 | 0.013692 | 64 mm |

行程核对覆盖表中 10 个任务与滑轨组合的全部 48 个 seed。投影取柜体主体和抽屉主体网格，排除短小把手及电线。最后一列包含顶板外伸等结构，可用于粗查脱离风险，不能代替导轨接触长度或内腔遮挡深度，也不参与运行时评分。空气炸锅原行程 200 mm，拉到底时篮体后缘越过机身前缘约 1.4 mm，现保留 18.6 mm 搭接。11 和 20 的 USD 限位略有不同，按各自的 L 判断。

**内腔复核**　沿全开方向在储物腔中央切取网格截面，用前后板内侧之间的距离作为可用深度，用上方顶板前缘估计从正上方取物时的遮挡。截面以 seed 1 核对，毫米值取近似值。

| 任务 | 可用内深 | 全开时从上方可见 | 被遮住 | 露出比例 |
|---|---:|---:|---:|---:|
| 05、10 餐桌小抽屉 | 264 mm | 188 mm | 76 mm | 71.2% |
| 16 取杯用抽屉 | 264 mm | 208 mm | 56 mm | 78.8% |
| 11、20 白色床头柜 | 约 332 mm | 约 265 mm | 约 67 mm | 约 80% |

餐桌抽屉的外轮廓重叠中包含 12 mm 后板。白色床头柜顶板比柜体前缘多伸出约 20 mm。按柜体前缘计算，白色床头柜抽屉主体的外轮廓重叠约 68–69 mm。以上为部分拉出式结构，保留现有限位。[Hettich 部分拉出式滑轨说明](https://www.youtube.com/watch?v=WzkDTCA8D8s)给出的部分产品行程损失约 56–80 mm，供量级比对，不能据此认定仿真资产使用同型号五金。成功判定仍只读取物理行程比例。

唯一运行实现是 [joint_opening.py](../../robolab/tasks/single_skill_tasks/joint_opening.py) 的 `joint_open` / `joint_closed` 及四个常量。单 skill 的 `success`、独立任务的 `DoneTerm` 和组合 skill 的 `common.evaluate` 均直接调用该实现，不再接受任务局部阈值。YAML `thresholds` 只记录相同标准，不向实际判定注入参数；正式清单与 evaluation 子集同步维护，现有 `verify_current_tasks` 拒绝过期的任务配置。

组合任务以最终放置和关闭状态为准；导航、抓取、放置任务不会因为场景包含门或抽屉而自动增加开关要求。历史输出和已归档成绩保留原始含义，新标准下的成绩另行记录，不将旧结果重新标成新标准结果。

历史[验收记录](../validation/joint_standard_20261208.json)已通过：6 项 CPU 验收（864 组真实 seed 关节参考、720 条独立初始开度对照）、3 项既有回归，以及 24 个单 skill、10 个组合 skill、4 个独立入口的原生配置/回调验收。此次修改新增的 CPU 脚本和单任务受控状态夹具已按要求清理，记录保留当时结果。项目原有的[组合任务集成检查](../../scripts/validation/check_combo_tasks_isaac.py)继续保留；不传 `--live` 时加载组合任务配置并检查受控状态回调，`--live` 才执行指定任务的 reset/step。

<a id="geometry-rules"></a>

## 运行时判定与任务设计

每项任务绑定具体的 seed 场景、物体别名和 USD 路径。任务定义见[单技能清单](../../configs/benchmark/single_skill_tasks.yaml)和[组合技能清单](../../configs/benchmark/combo_tasks.yaml)。各方法调用同一套 `DoneTerm(func=success)`，最终以 `task_completed` 为准。工具返回成功、程序正常退出或 Agent 自述均不能替代任务判定。历史运行保留原判定口径，新实验应在重新加载代码的进程中独立运行。

### 几何规则

[共享实现](../../robolab/tasks/benchmark_geometry.py)以米为单位，批量计算各环境局部坐标。几何边界含等号，比较容差为 1e−6。目标采用任务绑定的 USD 几何。放置物体使用可见网格的凸包顶点，首次计算后缓存，随刚体位姿变换。这些点与原网格在任意轴上的极值相同，能避免用倾斜香蕉或杯子的包围盒空角判断穿模。

| 判定 | 计算方法 |
|---|---|
| 导航 `navigate` | 底盘中心到目标水平矩形的最短距离 ≤ **0.75 m**。落在矩形内为 0。没有朝向、高度、视线或在线 IK 条件。组合任务中 `anchor: initial` 使用 seed 初始区域，其他目标取当前位姿。 |
| 组合抓取进度 `grasp` | 目标包围盒与任一手两指之间的区域相交。这个中间阶段可由后续成果回填。 |
| 放在表面 `surface` | 水平覆盖率 ≥ **50%**，物体最低点相对桌面或层板顶面的高度为 **−0.5 至 +0.5 cm**。餐桌顶面约 0.95340 m，任务 15 的层板顶面约 0.99153 m。 |
| 浅托盘 `tray` | 水平覆盖率 ≥ **50%**，最低点从底部下方 **0.3 cm** 到上沿上方 **0.5 cm**。 |
| 圆盘 `plate` | 满足托盘条件，且物体在盘坐标系内的投影外接矩形中心落在圆盘内。半径按盘子水平短边的一半计算，03 约 9.99 cm。 |
| 深收纳箱 `bin` | 满足托盘条件，且最低点低于箱沿至少 0.5 × min(物体高度, 箱高)。08 箱高约 10.04 cm，直立罐至少进入 5.02 cm，允许罐顶露出。 |
| 在内部 `inside` | 水平覆盖率 ≥ **50%**，物体高度与目标高度区间的重叠占物体自身高度 ≥ **50%**。15 还要满足开口层板的 `surface`。 |
| 离开来源 `outside` | 在原容器当前坐标系内，X 或 Y 方向交叠长度 ≤ 1e−6 m。允许贴边，禁止仍有正面积覆盖。04、09、16 还必须满足桌面 `surface`。 |
| 开关门及抽屉 | 使用[全闭基准与行程比例](#joint-standard)。 |

**导航距离依据**　Lift2 两臂第一关节在底盘坐标系内的 XY 分别为 (0.154067, 0.251007)、(0.154067, −0.248993) m，中点在前方约 15.4 cm。收臂导航姿态的机器人水平包络半径约 42.1 cm。对 6 × 48 张静态地图进行 45 cm 半径净空检查，最受限的任务 07 也能在约 61.8 cm 处找到候选栅格。75 cm 给停车和转向留出余量。正对目标时，从肩到前方 75 cm 中线点的水平距离约 64.6 cm。导航达标不保证实际抓取可达。

**指间区域**随两指实时位姿和开度移动。按 [Lift2 URDF](../../assets/robots/ARX-lift2/urdf/lift2.urdf)，左手取 left_link17、left_link18，右手取 right_link27、right_link28。两指垫在各自连杆上的局部偏移分别为 (58.43, −24.9, 0) 和 (58.43, 24.9, 0) mm。用两垫中心的中点和第一指朝向建立定向盒，取两垫在三轴上间距的一半，分别再加 20、5、15 mm。用分离轴测试判断两个盒子是否相交。放置、开关任务在稳定窗口内分别检查四个指垫与操作对象包围盒是否分离。任一指垫相交就重新计时。张开后指垫已分离，即使物体仍在两指之间也可通过。该方法是几何近似，不测接触力，也不读取持物身份。

**水平覆盖率**取目标水平坐标系内物体网格与目标包围盒投影外接矩形的交叠面积，除以被放置物体自身的投影外接矩形面积。水平轴取目标局部 X 轴在地面的投影，垂直时改用局部 Y 轴，另一轴与之正交。桌边恰好一半在内可通过，两轴各一半只有 25%，不能通过。远离桌心不会扣分。该比例是矩形近似，不能解释为精确网格支撑面积。

### 判定时机

ASPIRE 和 Ours 在 01–24 每个 episode 最多 300 秒仿真时间，15 Hz 下共 4500 步。CAP-X 正式 trial 统一使用 1800 秒墙钟时间，多轮执行不累计限制仿真步数。各方法的墙钟和轮次预算见[运行流程](BENCHMARK_WORKFLOW.md#时间与资源)。

目标状态和速度约束同时连续满足至少 0.5 秒。待交互刚体的三维线速度模长 ≤ 0.01 m/s，三维角速度模长 ≤ 0.10 rad/s。15 Hz 下至少跨 8 个完整间隔，即连续 9 次采样。超速、状态失效、跳步或 reset 都重新计时，同一步重复查询不累加。代码返回后按 1.5 秒预算保持推进，15 Hz 下向上取整为 23 步，成功或超时即停止，不能超出 episode 预算。

- 导航检查底盘和目标。底盘只检查水平速度 ≤ 0.01 m/s 和偏航角速度绝对值 ≤ 0.10 rad/s。[底盘控制器](../../robolab/robots/lift2.py)每个物理子步重设高度、横滚、俯仰和竖直速度。任务 01 的 seed 25 实测写入高度 0.234474 m、竖直速度 0，求解后高度 0.233899 m、竖直速度约 −0.0654 m/s。连续 25 个控制步的求解后高度相同，不存在累计下沉。02、14、19 读取当前动态目标并检查完整三维速度。无需检查手臂或夹爪。
- 开关检查活动门、抽屉或抽篮及其与指垫的分离状态。开任务从全闭区间内随机起步，关任务允许部分打开。
- 放置检查物体、接收目标及相关来源或层板，静态目标速度为零。所有放置共用一次稳定窗口，15 的柜内与层板条件在同一窗口内判定。无需证明抓起、搬运或松手的动作过程。

当前 05、06、11、12、17、18、21 使用 `seeds_joint_limits_v3`，16 沿用 `seeds_clearance_v2`。[共享餐桌资产](../../assets/extwin/dining%20table001/model_board.usd)的薄面板统一使用 `boundingCube`，不再逐任务覆盖。桌面上、下表面高度约 0.953400 和 0.943073 m。任务 04、seed 25 的木碗在四个位置落放，旧凸包的碗底约在 0.94312 m，靠近薄面板下表面。改为盒形碰撞后碗底约在 0.953085 m，距顶面约 −0.32 mm。修复只改变碰撞近似方式，保留 ±5 mm 判定。已核验 34 × 48 个正式场景均启用该碰撞体。

[RoboDojo 初始布局检查](https://github.com/RoboDojo-Benchmark/RoboDojo/blob/d419d611ff7c5541be986c43e63420fa70e792c8/env/scene_manager/layout_manager.py#L661-L707)在 300 步的最后 100 步比较位置和姿态，使用各轴 4 cm 和 10°。这里独立检验任务终态。0.5 秒内按速度上限持续匀速移动，位移约 5 mm，转角约 2.86°。任务 03 的受控落放在第 19 个控制步才满足稳定条件，原先 1 秒的补步不足。

### 组合技能的成功与进度

1. 所有 `final` 放置和关闭状态同时稳定成立即成功，直接得到 100%。不要求先观测到导航、抓取或开门。
2. `after` 描述可回填的关联阶段。已放好物体会补齐对应的取物和送达进度，不会代替另一物体的放置或独立的关闭要求。初始闭合不提前计分。带物到达按底盘和指定物体都进入目的地 0.75 m 范围判定，无需先记录抓取。独立分支可换序。
3. `SCORED_STAGES` 等权计分。历史进度 `fraction` 为已取得的计分项数除以计分项总数。终局进度 `score` 在同一分母下扣除已失效的最终项。两者按 seed 保留两位小数。报告用 `score`。
4. `subtask_progress.json` 记录 `ruleset`，事件可区分回填阶段。见[条件入口](../../robolab/tasks/combo_skill_tasks/common.py)、[进度计算](../../robolab/tasks/combo_skill_tasks/evaluation.py)和[进度记录](../../robolab/tasks/combo_skill_tasks/progress_recording.py)。

### 变更与验收

本版核对了单技能 24 × 48 个 USD 初始状态。6 个放置任务另以 288 个场景的真实几何构造放好且指垫相交、指垫撤离两种状态，检查稳定窗口的重计时。

Isaac 受控停车测试使用 seed 25。6 项导航均先在远处停留 12 步，未通过。将底盘设到目标附近并重新锁定停靠位姿后，01、02、07、13、14 在第 9 步通过，19 的苹果还在转动，直到第 11 步才通过。该测试不包含自动寻路。

Isaac 受控落放测试使用 seed 25。03、04、08、09、15、16 分别在第 19、10、12、10、15、10 个控制步通过。04、09、15、16 的最低点相对支撑面偏差均在 0.5 mm 以内。门和滑轨在 seed 1、25、48 上做了 36 次 PhysX 端点检查，开门置于 80°、开滑轨置于最大行程、关闭置于全闭端，再推进 1.5 秒。以上检查验证几何、物理和判定逻辑，不代表策略自主执行的成功率。

新增任务复用共享几何函数和关节函数，避免在任务或策略内另设成功阈值。修改本规范时同步更新共享实现及边界测试。使用 Isaac Python 环境，依次运行以下检查。最后一项的报告路径应为新文件。

```bash
python scripts/validation/check_benchmark_geometry.py
python scripts/validation/check_skill_target_poses.py
python scripts/validation/check_combo_tasks_isaac.py --headless --all-seeds --report "/data-training/lyt/outputs/geometry_$(date +%s)/check.json"
```

## 单 skill 任务

| 任务 | 指令 | 成功判定 | 资产索引 |
|---|---|---|---|
| `task_01` (`task_01_nav2_microwave`) | Navigate to the microwave. | 导航到 `model_microwave_3`（target）附近：机器人 base_link 到目标定向包围盒 XY 边界 ≤0.75m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_01_nav2_microwave.py`<br>`assets/optimized_single_skill_tasks/Task_01_nav2_microwave/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_01_nav2_microwave/seeds/manifest.json`<br>TARGETS={"target":"/root/kitchen/model_microwave_3"} |
| `task_02` (`task_02_nav2_apple`) | Navigate to the apple on the coffee table in the living room. | 导航到 `E_apple_001_apple_001_2`（target）附近：机器人 base_link 到目标定向包围盒 XY 边界 ≤0.75m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_02_nav2_apple.py`<br>`assets/optimized_single_skill_tasks/Task_02_nav2_apple/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_02_nav2_apple/seeds/manifest.json`<br>MOVABLE={"target":"/root/kitchen/model_apple_003_69323/E_apple_001_apple_001_2"} |
| `task_03` (`task_03_banana_plate`) | Place the banana on the plate. | `banana` 放入 `plate` 内，按 plate 判定。 | 任务文件 `robolab/tasks/single_skill_tasks/task_03_banana_plate.py`<br>`assets/optimized_single_skill_tasks/Task_03_banana_plate/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_03_banana_plate/seeds/manifest.json`<br>MOVABLE={"banana":"/root/kitchen/model_Banana_A_69323/E_Object002_2"}<br>TARGETS={"plate":"/root/kitchen/model_plate/E_body_92"} |
| `task_04` (`task_04_bowl_basket`) | Take the wooden bowl out of the pink storage box and put it on the table. | `bowl` 离开 `box` 并放在 `table` 上，按移出原容器及 surface 判定。 | 任务文件 `robolab/tasks/single_skill_tasks/task_04_bowl_basket.py`<br>`assets/optimized_single_skill_tasks/Task_04_bowl_basket/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_04_bowl_basket/seeds/manifest.json`<br>MOVABLE={"bowl":"/root/kitchen/model_WoodenBowl_69323/E_Bowl_B07YZ5XG5T_Green001_2"}<br>TARGETS={"box":"/root/kitchen/model_pinkstoragebox/E_body_7","table":"/root/furnished_living_and_dining/dining_table"} |
| `task_05` (`task_05_open_drawerA1`) | Open the drawer of the small unit on the dining table. | 餐桌抽屉开度 ≥0.150000 m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_05_open_drawerA1.py`<br>`assets/optimized_single_skill_tasks/Task_05_open_drawerA1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_05_open_drawerA1/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"drawer":"/root/kitchen/model_drawer/E_drawer_59"} |
| `task_06` (`task_06_open_doorA1`) | Pull open the door of the grey-green bedside table. | 旋转部件打开：当前门与完全关闭姿态的最短夹角 ≥75°。 | 任务文件 `robolab/tasks/single_skill_tasks/task_06_open_doorA1.py`<br>`assets/optimized_single_skill_tasks/Task_06_open_doorA1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_06_open_doorA1/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"door":"/root/second_room/model_OLDERDALEN_bedside_table_grey_green_pine_47x43cm_1_/E_door_7"} |
| `task_07` (`task_07_nav2_dining_table_with_drawer`) | Navigate to the drawer on the dining table. | 导航到 `model_drawer`（target）附近：机器人 base_link 到目标定向包围盒 XY 边界 ≤0.75m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_07_nav2_dining_table_with_drawer.py`<br>`assets/optimized_single_skill_tasks/Task_07_nav2_dining_table_with_drawer/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_07_nav2_dining_table_with_drawer/seeds/manifest.json`<br>TARGETS={"target":"/root/kitchen/model_drawer"} |
| `task_08` (`task_08_coke_opened_basket`) | Put the coke can into the pink storage box. | `can` 放入 `box` 内，按 bin 判定。 | 任务文件 `robolab/tasks/single_skill_tasks/task_08_coke_opened_basket.py`<br>`assets/optimized_single_skill_tasks/Task_08_coke_opened_basket/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_08_coke_opened_basket/seeds/manifest.json`<br>MOVABLE={"can":"/root/kitchen/model_drink064/E_Component81_1"}<br>TARGETS={"box":"/root/kitchen/model_pinkstoragebox/E_body_7"} |
| `task_09` (`task_09_fender_opened_basket`) | Take the drink can out of the pink storage box and put it on the table. | `can` 离开 `box` 并放在 `table` 上，按移出原容器及 surface 判定。 | 任务文件 `robolab/tasks/single_skill_tasks/task_09_fender_opened_basket.py`<br>`assets/optimized_single_skill_tasks/Task_09_fender_opened_basket/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_09_fender_opened_basket/seeds/manifest.json`<br>MOVABLE={"can":"/root/kitchen/model_drink016/E_fanta_ca_1"}<br>TARGETS={"box":"/root/kitchen/model_pinkstoragebox/E_body_7","table":"/root/furnished_living_and_dining/dining_table"} |
| `task_10` (`task_10_close_drawerA1`) | Close the drawer of the small unit on the dining table. | 餐桌抽屉距全闭 ≤0.010000 m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_10_close_drawerA1.py`<br>`assets/optimized_single_skill_tasks/Task_10_close_drawerA1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_10_close_drawerA1/seeds/manifest.json`<br>MOVABLE={"drawer":"/root/kitchen/model_drawer/E_drawer_59"} |
| `task_11` (`task_11_open_drawerB1`) | Pull open the drawer of the white bedside table. | 白色床头柜抽屉开度 ≥0.228824 m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_11_open_drawerB1.py`<br>`assets/optimized_single_skill_tasks/Task_11_open_drawerB1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_11_open_drawerB1/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"drawer":"/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm/E_drawer_4"} |
| `task_12` (`task_12_open_doorB1`) | Pull open the door of the brown bedside table. | 旋转部件打开：当前门与完全关闭姿态的最短夹角 ≥75°。 | 任务文件 `robolab/tasks/single_skill_tasks/task_12_open_doorB1.py`<br>`assets/optimized_single_skill_tasks/Task_12_open_doorB1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_12_open_doorB1/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"door":"/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7"} |
| `task_13` (`task_13_nav2_apple_in_drawer`) | Navigate to the open drawer with the apple in the living room. | 导航到 `E_drawer1_22`（target）附近：机器人 base_link 到目标定向包围盒 XY 边界 ≤0.75m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_13_nav2_apple_in_drawer.py`<br>`assets/optimized_single_skill_tasks/Task_13_nav2_apple_in_drawer/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_13_nav2_apple_in_drawer/seeds/manifest.json`<br>TARGETS={"target":"/root/furnished_living_and_dining/living_coffee_table/E_drawer1_22"} |
| `task_14` (`task_14_nav2_pink_bowl_livingroom`) | Navigate to the pink bowl in the living room. | 导航到 `E_Bowl_B07YZ5XG5T_Green001_2`（target）附近：机器人 base_link 到目标定向包围盒 XY 边界 ≤0.75m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_14_nav2_pink_bowl_livingroom.py`<br>`assets/optimized_single_skill_tasks/Task_14_nav2_pink_bowl_livingroom/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_14_nav2_pink_bowl_livingroom/seeds/manifest.json`<br>MOVABLE={"target":"/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/E_Bowl_B07YZ5XG5T_Green001_2"} |
| `task_15` (`task_15_cup_opened_cabinet`) | Put the orange cup on the open shelf inside the cabinet. | `cup` 放入 `cabinet` 内，同时满足柜内 inside 和层板 surface。 | 任务文件 `robolab/tasks/single_skill_tasks/task_15_cup_opened_cabinet.py`<br>`assets/optimized_single_skill_tasks/Task_15_cup_opened_cabinet/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_15_cup_opened_cabinet/seeds/manifest.json`<br>MOVABLE={"cup":"/root/kitchen/model_Cup_B0CMPB8FNY_LavaBurst_69323/E_Cup_B0CMPB8FNY_LavaBurst001_2"}<br>TARGETS={"cabinet":"/root/kitchen/model_sliding_door_2/E_body_1","shelf":"/root/kitchen/model_sliding_door_2/E_body_1/E_Component4_13"} |
| `task_16` (`task_16_cup_opened_drawer`) | Take the cup out of the open drawer and put it on the table. | `cup` 离开 `drawer` 并放在 `table` 上，按移出原容器及 surface 判定。 | 任务文件 `robolab/tasks/single_skill_tasks/task_16_cup_opened_drawer.py`<br>`assets/optimized_single_skill_tasks/Task_16_cup_opened_drawer/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_16_cup_opened_drawer/seeds_clearance_v2/manifest.json`<br>MOVABLE={"cup":"/root/kitchen/model_Cup_B0CNJP2KZF_GreenOrange_69323/E_Cup_B0CNJP2KZF_GreenOrange001_2","drawer":"/root/kitchen/model_drawer/E_drawer_59"}<br>TARGETS={"table":"/root/furnished_living_and_dining/dining_table"} |
| `task_17` (`task_17_open_airfryerA`) | Pull open the air fryer basket. | 空气炸锅抽篮开度 ≥0.135000 m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_17_open_airfryerA.py`<br>`assets/optimized_single_skill_tasks/Task_17_open_airfryerA/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_17_open_airfryerA/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"basket":"/root/kitchen/model_airfryer001/E_basket_2"} |
| `task_18` (`task_18_open_microwaveA`) | Open the microwave door. | 旋转部件打开：当前门与完全关闭姿态的最短夹角 ≥75°。 | 任务文件 `robolab/tasks/single_skill_tasks/task_18_open_microwaveA.py`<br>`assets/optimized_single_skill_tasks/Task_18_open_microwaveA/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_18_open_microwaveA/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"door":"/root/kitchen/model_microwave_3/E_door_10"} |
| `task_19` (`task_19_nav2_apple_dining_table`) | Navigate to the apple on the dining table. | 导航到 `E_apple_001_apple_001_2`（target）附近：机器人 base_link 到目标定向包围盒 XY 边界 ≤0.75m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_19_nav2_apple_dining_table.py`<br>`assets/optimized_single_skill_tasks/Task_19_nav2_apple_dining_table/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_19_nav2_apple_dining_table/seeds/manifest.json`<br>MOVABLE={"target":"/root/kitchen/model_apple_003_69323/E_apple_001_apple_001_2"} |
| `task_20` (`task_20_close_drawerB1`) | Push the drawer of the white bedside table closed. | 白色床头柜抽屉距全闭 ≤0.015017 m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_20_close_drawerB1.py`<br>`assets/optimized_single_skill_tasks/Task_20_close_drawerB1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_20_close_drawerB1/seeds/manifest.json`<br>MOVABLE={"drawer":"/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm/E_drawer_4"} |
| `task_21` (`task_21_close_airfryerA`) | Push the air fryer basket closed. | 空气炸锅抽篮距全闭 ≤0.009000 m。 | 任务文件 `robolab/tasks/single_skill_tasks/task_21_close_airfryerA.py`<br>`assets/optimized_single_skill_tasks/Task_21_close_airfryerA/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_21_close_airfryerA/seeds_joint_limits_v3/manifest.json`<br>MOVABLE={"basket":"/root/kitchen/model_airfryer001/E_basket_2"} |
| `task_22` (`task_22_close_doorA1`) | Push the door of the grey-green bedside table closed. | 旋转部件关闭：当前门与完全关闭姿态的最短夹角≤5°。 | 任务文件 `robolab/tasks/single_skill_tasks/task_22_close_doorA1.py`<br>`assets/optimized_single_skill_tasks/Task_22_close_doorA1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_22_close_doorA1/seeds_joint_frames_v2/manifest.json`<br>MOVABLE={"door":"/root/second_room/model_OLDERDALEN_bedside_table_grey_green_pine_47x43cm_1_/E_door_7"} |
| `task_23` (`task_23_close_doorB1`) | Push the door of the brown bedside table closed. | 旋转部件关闭：当前门与完全关闭姿态的最短夹角≤5°。 | 任务文件 `robolab/tasks/single_skill_tasks/task_23_close_doorB1.py`<br>`assets/optimized_single_skill_tasks/Task_23_close_doorB1/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_23_close_doorB1/seeds_joint_frames_v2/manifest.json`<br>MOVABLE={"door":"/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7"} |
| `task_24` (`task_24_close_microwaveA`) | Push the microwave door closed. | 旋转部件关闭：当前门与完全关闭姿态的最短夹角≤5°。 | 任务文件 `robolab/tasks/single_skill_tasks/task_24_close_microwaveA.py`<br>`assets/optimized_single_skill_tasks/Task_24_close_microwaveA/scene.usda`<br>`assets/optimized_single_skill_tasks/Task_24_close_microwaveA/seeds/manifest.json`<br>MOVABLE={"door":"/root/kitchen/model_microwave_3/E_door_10"} |

## 组合 skill 任务

| 任务 | 指令 | 成功判定 | 资产索引 |
|---|---|---|---|
| `combo_25` (`task_25_drawer_apple_basket`) | 从桌面上的抽屉里取出苹果并放到粉色盘子里，并关闭抽屉。 | open_drawer：打开 `drawer` ≥该滑轨总行程的 75%；grasp_apple：抓住 `apple`（目标包围盒与指间区域相交）；关联：open_drawer；place_apple：将 `apple` 放入 `plate`（plate，几何达标）；关联：grasp_apple；close_drawer：关闭 `drawer`，沿开启轴距完全关闭位置 ≤该滑轨总行程的 5%；关联：grasp_apple。最终成功：final 子任务（place_apple, close_drawer）同时稳定成立。进度：`completed / 3`，其中分母是 SCORED_STAGES=open_drawer, place_apple, close_drawer；最终 score 为仍满足 final 条件的 scored milestone 数 / 3。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_25_drawer_apple_basket.py`<br>`assets/optimized_combo_skill_tasks/Task_25_drawer_apple_basket/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_25_drawer_apple_basket/seeds/manifest.json`<br>MOVABLE={"apple":"/root/kitchen/model_apple_003_69323/E_apple_001_apple_001_2","drawer":"/root/kitchen/model_drawer/E_drawer_59"}<br>TARGETS={"plate":"/root/kitchen/model_plate/E_body_92","drawer_base":"/root/kitchen/model_drawer/E_body_43"}<br>JOINTS={"drawer":["drawer_base","/root/kitchen/model_drawer/E_drawer_59/PrismaticJoint_drawer_down","upper"]} |
| `combo_26` (`task_26_door_bbottle`) | 将可乐放到桌面上的柜子里，并关闭柜门。 | open_door：打开 `door` ≥75°；grasp_drink：抓住 `drink`（目标包围盒与指间区域相交）；place_drink：将 `drink` 放入 `cabinet`（inside，几何达标）；关联：open_door, grasp_drink；close_door：关闭 `door`，距闭合位姿 ≤5°；关联：place_drink。最终成功：final 子任务（place_drink, close_door）同时稳定成立。进度：`completed / 3`，其中分母是 SCORED_STAGES=open_door, place_drink, close_door；最终 score 为仍满足 final 条件的 scored milestone 数 / 3。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_26_door_bbottle.py`<br>`assets/optimized_combo_skill_tasks/Task_26_door_bbottle/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_26_door_bbottle/seeds_joint_frames_v2/manifest.json`<br>MOVABLE={"drink":"/root/kitchen/model_drink064/E_Component81_1","door":"/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7"}<br>TARGETS={"cabinet":"/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_MUSKEN_bedside_table_brown_45x58cm_4"}<br>JOINTS={"door":["cabinet","/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7/RevoluteJoint_middle","lower"]} |
| `combo_27` (`task_27_banana_redbull_plate_basket`) | 将香蕉放到篮筐里，将红牛放到盘子里。 | grasp_banana：抓住 `banana`（目标包围盒与指间区域相交）；place_banana：将 `banana` 放入 `basket`（bin，几何达标）；关联：grasp_banana；grasp_redbull：抓住 `redbull`（目标包围盒与指间区域相交）；place_redbull：将 `redbull` 放入 `plate`（plate，几何达标）；关联：grasp_redbull。最终成功：final 子任务（place_banana, place_redbull）同时稳定成立。进度：`completed / 2`，其中分母是 SCORED_STAGES=place_banana, place_redbull；最终 score 为仍满足 final 条件的 scored milestone 数 / 2。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_27_banana_redbull_plate_basket.py`<br>`assets/optimized_combo_skill_tasks/Task_27_banana_redbull_plate_basket/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_27_banana_redbull_plate_basket/seeds/manifest.json`<br>MOVABLE={"banana":"/root/kitchen/model_Banana_A_69323/E_Object002_2","redbull":"/root/kitchen/model_drink065/E_Component151_1"}<br>TARGETS={"plate":"/root/kitchen/model_plate/E_body_92","basket":"/root/kitchen/model_pinkstoragebox/E_body_7"} |
| `combo_28` (`task_28_snack_captainer`) | 将桌子上的口香糖放到厨房微波炉旁的开放柜里。 | navigate_to_snack：导航到 `snack` 附近 ≤0.75m；grasp_snack：抓住 `snack`（目标包围盒与指间区域相交）；关联：navigate_to_snack；navigate_to_cabinet_with_snack：导航到 `cabinet` 附近 ≤0.75m；关联：grasp_snack；place_snack：将 `snack` 放入 `cabinet`（inside，几何达标）；关联：grasp_snack, navigate_to_cabinet_with_snack。最终成功：final 子任务（place_snack）同时稳定成立。进度：`completed / 3`，其中分母是 SCORED_STAGES=navigate_to_snack, navigate_to_cabinet_with_snack, place_snack；最终 score 为仍满足 final 条件的 scored milestone 数 / 3。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_28_snack_captainer.py`<br>`assets/optimized_combo_skill_tasks/Task_28_snack_captainer/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_28_snack_captainer/seeds/manifest.json`<br>MOVABLE={"snack":"/root/kitchen/model_snack030/E_snack_1","milk":"/root/kitchen/model_drink092/E_milk_1"}<br>TARGETS={"cabinet":"/root/kitchen/model_sliding_door_2/E_body_1"} |
| `combo_29` (`task_29_potato_plate_microwave`) | 将红薯放进厨房的微波炉并关门。 | navigate_to_potato：导航到 `potato` 附近 ≤0.75m；navigate_to_microwave：导航到 `microwave` 附近 ≤0.75m；grasp_potato：抓住 `potato`（目标包围盒与指间区域相交）；关联：navigate_to_potato；open_microwave：打开 `door` ≥75°；关联：navigate_to_microwave；navigate_to_microwave_with_potato：导航到 `microwave` 附近 ≤0.75m；关联：grasp_potato；place_potato：将 `potato` 放入 `microwave`（inside，几何达标）；关联：grasp_potato, open_microwave, navigate_to_microwave_with_potato；close_microwave：关闭 `door`，距闭合位姿 ≤5°；关联：place_potato。最终成功：final 子任务（place_potato, close_microwave）同时稳定成立。进度：`completed / 5`，其中分母是 SCORED_STAGES=navigate_to_potato, navigate_to_microwave, open_microwave, place_potato, close_microwave；最终 score 为仍满足 final 条件的 scored milestone 数 / 5。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_29_potato_plate_microwave.py`<br>`assets/optimized_combo_skill_tasks/Task_29_potato_plate_microwave/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_29_potato_plate_microwave/seeds/manifest.json`<br>MOVABLE={"potato":"/root/kitchen/model_sweet_potato_004_69323/E_hongshu_2","door":"/root/kitchen/model_microwave_3/E_door_10"}<br>TARGETS={"microwave":"/root/kitchen/model_microwave_3/E_body_3","plate":"/root/kitchen/model_plate/E_body_92"}<br>JOINTS={"door":["microwave","/root/kitchen/model_microwave_3/E_door_10/RevoluteJoint_microwave_3_left","upper"]} |
| `combo_30` (`task_30_fenda_desk`) | 将床头柜上的芬达放到书桌上。 | navigate_to_fanta：导航到 `fanta` 附近 ≤0.75m；grasp_fanta：抓住 `fanta`（目标包围盒与指间区域相交）；关联：navigate_to_fanta；navigate_to_desk_with_fanta：导航到 `desk` 附近 ≤0.75m；关联：grasp_fanta；place_fanta：将 `fanta` 放入 `desk`（surface，几何达标）；关联：grasp_fanta, navigate_to_desk_with_fanta。最终成功：final 子任务（place_fanta）同时稳定成立。进度：`completed / 3`，其中分母是 SCORED_STAGES=navigate_to_fanta, navigate_to_desk_with_fanta, place_fanta；最终 score 为仍满足 final 条件的 scored milestone 数 / 3。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_30_fenda_desk.py`<br>`assets/optimized_combo_skill_tasks/Task_30_fenda_desk/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_30_fenda_desk/seeds/manifest.json`<br>MOVABLE={"fanta":"/root/second_room/model_drink016/E_fanta_ca_1"}<br>TARGETS={"desk":"/root/second_room/model_table_2/E_body_1/E_part2_4"} |
| `combo_31` (`task_31_biscuit_table`) | 将厨房台面上的饼干盒放到客厅的白色托盘上。 | navigate_to_biscuit：导航到 `biscuit` 附近 ≤0.75m；grasp_biscuit：抓住 `biscuit`（目标包围盒与指间区域相交）；关联：navigate_to_biscuit；navigate_to_tray_with_biscuit：导航到 `tray` 附近 ≤0.75m；关联：grasp_biscuit；place_biscuit：将 `biscuit` 放入 `tray`（tray，几何达标）；关联：grasp_biscuit, navigate_to_tray_with_biscuit。最终成功：final 子任务（place_biscuit）同时稳定成立。进度：`completed / 3`，其中分母是 SCORED_STAGES=navigate_to_biscuit, navigate_to_tray_with_biscuit, place_biscuit；最终 score 为仍满足 final 条件的 scored milestone 数 / 3。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_31_biscuit_table.py`<br>`assets/optimized_combo_skill_tasks/Task_31_biscuit_table/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_31_biscuit_table/seeds/manifest.json`<br>MOVABLE={"biscuit":"/root/kitchen/model_snack032/E_snack_1","orange":"/root/kitchen/model_Orange_A_69323/E_Object002_2","distractor_drink":"/root/kitchen/model_drink016/E_fanta_ca_1"}<br>TARGETS={"tray":"/root/living_room/model_redtray/E_redtray_28"} |
| `combo_32` (`task_32_drawer_snack_drawer`) | 从餐桌上的抽屉里取出零食罐子，放到客厅茶几的开着的抽屉里，并关闭抽屉。 | open_target：打开 `target_drawer` ≥该滑轨总行程的 75%；navigate_to_source_drawer：导航到 `source_drawer` 附近 ≤0.75m；open_source：打开 `source_drawer` ≥该滑轨总行程的 75%；关联：navigate_to_source_drawer；grasp_snack：抓住 `snack`（目标包围盒与指间区域相交）；关联：open_source, navigate_to_source_drawer；close_source：关闭 `source_drawer`，沿开启轴距完全关闭位置 ≤该滑轨总行程的 5%；关联：grasp_snack；navigate_to_target_drawer_with_snack：导航到 `target_drawer` 附近 ≤0.75m；关联：grasp_snack, close_source；place_snack：将 `snack` 放入 `target_drawer`（inside，几何达标）；关联：grasp_snack, open_target, navigate_to_target_drawer_with_snack；close_target：关闭 `target_drawer`，沿开启轴距完全关闭位置 ≤该滑轨总行程的 5%；关联：place_snack, navigate_to_target_drawer_with_snack。最终成功：final 子任务（close_source, place_snack, close_target）同时稳定成立。进度：`completed / 6`，其中分母是 SCORED_STAGES=navigate_to_source_drawer, open_source, close_source, navigate_to_target_drawer_with_snack, place_snack, close_target；最终 score 为仍满足 final 条件的 scored milestone 数 / 6。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_32_drawer_snack_drawer.py`<br>`assets/optimized_combo_skill_tasks/Task_32_drawer_snack_drawer/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_32_drawer_snack_drawer/seeds/manifest.json`<br>MOVABLE={"snack":"/root/kitchen/model_snack025/E_snack_1","source_drawer":"/root/kitchen/model_drawer/E_drawer_59","target_drawer":"/root/furnished_living_and_dining/living_coffee_table/E_drawer1_30"}<br>TARGETS={"source_base":"/root/kitchen/model_drawer/E_body_43","target_base":"/root/furnished_living_and_dining/living_coffee_table/E_tea_table_1"}<br>JOINTS={"source_drawer":["source_base","/root/kitchen/model_drawer/E_drawer_59/PrismaticJoint_drawer_down","upper"],"target_drawer":["target_base","/root/furnished_living_and_dining/living_coffee_table/E_drawer1_30/PrismaticJoint_tea_table_003_down5","lower"]} |
| `combo_33` (`task_33_table_drink_snack_door`) | 将客厅茶几上的饮料和零食放到厨房湖蓝色柜子里，并关闭柜门。 | navigate_to_cabinet：导航到 `cabinet` 附近 ≤0.75m；navigate_to_snack：导航到 `snack` 附近 ≤0.75m；navigate_to_drink：导航到 `drink` 附近 ≤0.75m；open_door：打开 `door` ≥75°；关联：navigate_to_cabinet；grasp_snack：抓住 `snack`（目标包围盒与指间区域相交）；关联：navigate_to_snack；grasp_drink：抓住 `drink`（目标包围盒与指间区域相交）；关联：navigate_to_drink；navigate_to_cabinet_with_snack：导航到 `cabinet` 附近 ≤0.75m；关联：grasp_snack；navigate_to_cabinet_with_drink：导航到 `cabinet` 附近 ≤0.75m；关联：grasp_drink；place_snack：将 `snack` 放入 `cabinet`（inside，几何达标）；关联：open_door, grasp_snack, navigate_to_cabinet_with_snack；place_drink：将 `drink` 放入 `cabinet`（inside，几何达标）；关联：open_door, grasp_drink, navigate_to_cabinet_with_drink；close_door：关闭 `door`，距闭合位姿 ≤5°；关联：place_snack, place_drink。最终成功：final 子任务（place_snack, place_drink, close_door）同时稳定成立。进度：`completed / 6`，其中分母是 SCORED_STAGES=navigate_to_snack, navigate_to_cabinet, open_door, place_drink, place_snack, close_door；最终 score 为仍满足 final 条件的 scored milestone 数 / 6。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_33_table_drink_snack_door.py`<br>`assets/optimized_combo_skill_tasks/Task_33_table_drink_snack_door/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_33_table_drink_snack_door/seeds_joint_frames_v2/manifest.json`<br>MOVABLE={"snack":"/root/living_room/model_snack030/E_snack_1","drink":"/root/living_room/model_drink059/E_Component87_1","door":"/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7"}<br>TARGETS={"cabinet":"/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_MUSKEN_bedside_table_brown_45x58cm_4"}<br>JOINTS={"door":["cabinet","/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7/RevoluteJoint_middle","lower"]} |
| `combo_34` (`task_34_fenda_redbull_trashcan`) | 将卧室和客厅桌面上的饮料瓶扔进餐厅餐桌旁的垃圾桶里。 | navigate_to_fanta：导航到 `fanta` 附近 ≤0.75m；navigate_to_redbull：导航到 `redbull` 附近 ≤0.75m；grasp_fanta：抓住 `fanta`（目标包围盒与指间区域相交）；关联：navigate_to_fanta；grasp_redbull：抓住 `redbull`（目标包围盒与指间区域相交）；关联：navigate_to_redbull；navigate_to_trashcan_with_fanta：导航到 `trashcan` 附近 ≤0.75m；关联：grasp_fanta；navigate_to_trashcan_with_redbull：导航到 `trashcan` 附近 ≤0.75m；关联：grasp_redbull；place_fanta：将 `fanta` 放入 `trashcan`（inside，几何达标）；关联：grasp_fanta, navigate_to_trashcan_with_fanta；place_redbull：将 `redbull` 放入 `trashcan`（inside，几何达标）；关联：grasp_redbull, navigate_to_trashcan_with_redbull。最终成功：final 子任务（place_fanta, place_redbull）同时稳定成立。进度：`completed / 4`，其中分母是 SCORED_STAGES=navigate_to_fanta, navigate_to_redbull, place_fanta, place_redbull；最终 score 为仍满足 final 条件的 scored milestone 数 / 4。 | 任务文件 `robolab/tasks/combo_skill_tasks/task_34_fenda_redbull_trashcan.py`<br>`assets/optimized_combo_skill_tasks/Task_34_fenda_redbull_trashcan/scene.usda`<br>`assets/optimized_combo_skill_tasks/Task_34_fenda_redbull_trashcan/seeds/manifest.json`<br>MOVABLE={"fanta":"/root/living_room/model_drink016/E_fanta_ca_1","redbull":"/root/second_room/model_drink065/E_Component151_1"}<br>TARGETS={"trashcan":"/root/kitchen/model_pressthetrashcan1/E_body_8"} |

## 资产索引入口

- 单 skill 配置：[single_skill_tasks.yaml](../../configs/benchmark/single_skill_tasks.yaml)；场景/资产角色：[single_skill_scene_optimization_24.json](../../configs/single_skill_scene_optimization_24.json)。
- 组合 skill 配置：[combo_tasks.yaml](../../configs/benchmark/combo_tasks.yaml)；场景/资产角色：[combo_skill_scene_optimization.json](../../configs/combo_skill_scene_optimization.json)。
- 优化资产说明：[optimized_single_skill_tasks README](../../assets/optimized_single_skill_tasks/README.md)；组合固定程序与验证索引：[FIXED_PROGRAM_CATALOG.json](../../manual_codes/combo_skill/FIXED_PROGRAM_CATALOG.json)。
