# 组合技能任务

入口位于 `robolab/tasks/combo_skill_tasks/`，对应 `task_25_*.py` 至 `task_34_*.py`，使用
`assets/optimized_combo_skill_tasks`。通过现有 `--task-file` 入口加载，
`ROBOLAB_TASK_SCENE_USD=/绝对路径/seed_XXXX.usda` 可选择 seed。
每个文件包含对象路径、目标、关节、具名阶段、指令及 `success()`。
单技能任务保持独立。Task_34 的静态垃圾桶碰撞形状见下方资产修复说明。

## 英文指令、进度与最终成功

25–34 使用 `combo-weighted-2026-12-21`。数字是每项可得的百分点，按操作难度分配，未用模型成绩拟合。各项每轮最多记一次，表格顺序不限制动作顺序。最后一列各条件须**同时成立并稳定**。

| 任务 | Agent 收到的指令 | 进度项及权重 | 最终场景 |
|---|---|---|---|
| 25 | Take the apple out of the drawer on the dining table, put it on the pink plate, and close the drawer. | 开餐桌抽屉 20%，苹果离开抽屉并上粉盘 65%，苹果已在抽屉外且抽屉关闭 15% | 苹果在粉盘上且在屉外，抽屉关闭 |
| 26 | Put the can of cola in the small cabinet on the dining table and close the cabinet door. | 开小柜门 30%，可乐入柜 50%，关柜门 20% | 可乐在小柜内，柜门关闭 |
| 27 | Put the banana in the pink storage bin and the can of Red Bull on the pink plate. | 香蕉入粉色收纳箱 45%，红牛上粉盘 55% | 香蕉在箱内，红牛在盘上 |
| 28 | Put the chewing gum from the dining table on the open shelf of the cabinet next to the microwave in the kitchen. | 到口香糖旁 10%，到开放柜旁 10%，口香糖放上指定层板 80% | 口香糖在柜内且落在开放层板上 |
| 29 | Put the sweet potato from the plate on the dining table inside the kitchen microwave and close the microwave door. | 到红薯旁 5%，到微波炉旁 5%，开炉门 25%，红薯入炉 35%，关炉门 30% | 红薯在炉腔内，炉门关闭 |
| 30 | Move the Fanta from the bedside table to the desk in the same bedroom. | 到芬达旁 10%，到卧室书桌旁 10%，芬达上书桌 80% | 芬达在书桌桌面上 |
| 31 | Put the box of biscuits from the kitchen counter on the white tray on the living room coffee table. | 到饼干盒旁 10%，到白色托盘旁 10%，饼干盒上托盘 80% | 饼干盒在白色托盘上 |
| 32 | Move the snack canister from the drawer on the dining table to the open drawer in the living room coffee table. Close both drawers. | 到餐桌源屉旁 5%，开源屉 15%，罐已在源屉外且源屉关闭 10%，到茶几目标屉旁 5%，罐离开源屉且入目标屉 50%，关目标屉 15% | 零食罐在目标屉内且在源屉外，两个抽屉都关闭 |
| 33 | Put both the drink and the snack from the living room coffee table inside the light blue cabinet in the kitchen and close the cabinet door. | 到饮料旁 5%，到零食旁 5%，到湖蓝柜旁 5%，开柜门 20%，饮料入柜 25%，零食入柜 25%，关柜门 15% | 饮料和零食都在柜内，柜门关闭 |
| 34 | Put both the Fanta from the living room coffee table and the Red Bull from the bedroom desk in the trash can next to the dining table. | 到客厅芬达旁 5%，到卧室红牛旁 5%，到垃圾桶旁 10%，芬达入桶 40%，红牛入桶 40% | 芬达和红牛都在桶内 |

## 进度更新与成功判定

- 每个控制步采样当前几何状态。单项首次满足即记分，后续不扣回，重置环境后清零。不判断抓取动作、持物身份或携物导航，也不要求先开门才能成功。
- 后续成果沿 `after` 回填关联的导航、打开进度。不会回填另一件物品的放置或必须关闭的部件。33 只放入饮料可得 55%（饮料旁 5%、柜旁 5%、开门 20%、放入 25%），不自动取得零食分支的分数。
- 25 和 32 的源屉必须在物品已离开时关闭才记分。26、29、33 的门和 32 的目标屉，只有对应放置项已取得或本步达成时才能记关闭分。初始闭合不送分。32 目标屉起始已打开，不设打开项。
- 所有最终几何条件同时满足，进度立即为 100%。若物体随后滑落、仍被夹住或门弹开，历史进度保留，任务继续。只有 `success()` 能报告任务成功。
- 在同一段连续 **0.5 秒仿真时间** 内，所有终态条件都要成立。四块指垫都必须和被放物、要求关好的门或抽屉分离。物品、放置目标、指定层板及要求关闭的部件线速度 ≤0.01 m/s、角速度 ≤0.10 rad/s。15 Hz 下至少 8 个完整间隔、9 个采样点。任一条件失效重新计时。
- [进度记录](../../robolab/tasks/combo_skill_tasks/progress_recording.py)在 `subtask_progress.json` 中写入 schema 2 的单一 `score`，取已达成项的权重和除以 100。`completed`、`total` 仅用于计数。`task_success` 独立记录稳定终态，实验以 `task_completed` 汇总。不同版本的历史结果分开报告。

## 数值边界

- 到某处指底盘中心到目标水平定向矩形的最近距离 ≤0.75 m。取物点和源屉取该 seed 的初始区域，接收目标取当前区域。
- 全闭为零。门打开 ≥75°，关闭 ≤5°。抽屉打开 ≥总行程的 75%，关闭 ≤5%。25、32 的源屉行程 200 mm，打开 ≥150 mm，关闭 ≤10 mm。32 茶几抽屉行程约 273.837 mm，关闭 ≤13.692 mm。离开原抽屉要求物品在抽屉局部 X 或 Y 上的投影重叠长度 ≤0.001 mm。
- 桌面、层板、盘、托盘和收纳箱沿用[单技能几何标准](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)。水平覆盖率是目标局部 X、Y 两轴分别覆盖物品投影的比例之积，至少 50%。桌面和层板要求物品底部距顶面 ±5 mm。28 还要求物品与柜体在水平方向覆盖 ≥50%、垂直方向重叠 ≥物品高度的 50%，层板限定为 `E_Component4_13`。
- 盘、托盘和箱的物品底部要在容器底部下方 3 mm 至上沿上方 5 mm 之间。圆盘还要求物品水平外接矩形中心在盘内。收纳箱要求进入深度至少为物高和箱高较小值的一半。
- 封闭容器按[实际内腔](../../robolab/tasks/combo_skill_tasks/evaluation.py)检查物品可见几何的极值。下表单位 mm，X、Y 在当前容器刚体坐标系，Z 自其包围盒最低点向上。各边界容差 5 mm。33 允许两件物品在柜内叠放。34 要求所有点距桶轴 ≤167 mm，高度 0–478 mm，同样允许 5 mm 容差。

| 任务 | X 范围 | Y 范围 | 物品最低点 Z | 物品最高点上限 Z |
|---|---:|---:|---:|---:|
| 26 小柜 | −165 至 165 | −165 至 178 | 12 至 14 | 251 |
| 29 微波炉 | −262 至 129 | −370 至 −30 | 44 至 63 | 310 |
| 32 茶几抽屉 | −194 至 221 | −339 至 −8 | 3 至 14 | 108 |
| 33 湖蓝柜 | −176 至 176 | −165 至 178 | ≥13 | 288 |

## Seed、资产与验证范围

[生成配置](../../configs/benchmark/combo_skill_seed_pipeline.json)采用 `combo_skill_seed_v3_12_12_24`。每项开发 1–12、验证 13–24、评测 25–48。按 [任务清单](../../configs/benchmark/combo_tasks.yaml) 的 `seed_file` 选取。26 和 33 沿用 `seeds_joint_frames_v2` 目录名。每项每个 seed 的机器人起点可在 X、Y 各 ±10 cm、偏航 ±30° 内随机化。正式评测使用[预建地图](BENCHMARK_WORKFLOW.md)，旧地图不能代替新 seed 的缓存。

25 修正苹果碰撞体，25、27 补足薄盘底部的碰撞支撑。27 避开两接收容器相交。29 红薯和盘子共同平移与旋转，保留落稳姿态。31 调整初始位置和扰动范围。32 校正源屉中零食罐的初始姿态。

本版 480 个 seed 已检查 USD 组合、起点占用、地图对应关系和局部初态物理。PhysX 批量检查保留物品附近碰撞体，60 Hz 运行 120 步，比较初始及第 30、120 步的位姿。最大初始位移 2.583 mm，最大转角约 1.96°。各任务另用 seed 1 做受控放置检查。未用机器人策略逐一完成 480 个场景。

可用 `python scripts/validation/check_benchmark_geometry.py` 检查边界、进度和记录读写。Isaac 环境中运行 `python scripts/validation/check_combo_tasks_isaac.py --headless --all-seeds --report /tmp/combo_load.json` 检查场景加载与受控回调。加 `--live 28 --progress-check --enable_cameras` 可实测任务 28 的 reset、step 和写盘。全量加载检查本身不执行全量物理滚动。

## Task_34 静态垃圾桶碰撞修复

`2026-10-22-task34-open-bin-static-triangle-v1` 将垃圾桶桶身与两层桶沿的三个凹面 mesh 从 `convexHull` 改为静态三角网格碰撞 `none`，保留开口；碰撞仍启用。可见几何、位姿、尺寸、材质、动态物体质量和所有任务判定不变。原始 16 seed 的随机化记录和 seed 文件不变，seed manifest 更新 base scene 校验和并记录资产版本。所有策略通过同一任务资产加载该修复。

原生场景查询及自由落体对照用于验证碰撞开口，不作为公开 API manual code 或任务成功率证据。修复前后的整任务成绩必须分别保存，不跨资产版本拼接 seed。
