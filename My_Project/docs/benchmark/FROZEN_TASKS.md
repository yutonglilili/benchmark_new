# Frozen 35–64 英文指令、计分与验证

30 个任务各有 24 个独立的评测布局，编号为 25–48，共 720 个实例。这里给出第一版计分方案。点击任务名可查看实际运行的 Python 定义。[中文原文与场景路径](TASK_CATALOG.md#最终-frozen30-项)用于核对资产。[运行时资产表](../../configs/frozen_scene_assets.json)进一步标出实际使用的刚体、固定基座和关节。

## 英文指令与权重

每行合计 100%。导航和抓取分开记录，跨房间运送、受限空间放置、开合关节和精确操作占较大权重。相同难度的重复动作可以同分。表中排列便于阅读，只有下文列出的依赖要求顺序。

| 任务 | 运行时英文指令 | 子任务及权重 |
| --- | --- | --- |
| [35 文具入盒](../../robolab/tasks/frozen_tasks/task_35_stapler_knife_basket.py) | Put the stapler and the utility knife in the storage box. | 抓订书器 15%、订书器入盒 30%、抓壁纸刀 20%、壁纸刀入盒 35% |
| [36 土豆入炸锅](../../robolab/tasks/frozen_tasks/task_36_potato_airfryer.py) | Put the potato in the air fryer basket. | 拉开炸篮 35%、抓土豆 20%、土豆入篮 45% |
| [37 杯架取杯](../../robolab/tasks/frozen_tasks/task_37_cup_table.py) | Take the white cup off the cup rack and set it on the dining table. | 抓杯 40%、杯子脱架 25%、杯放桌面 35% |
| [38 开冰箱上门](../../robolab/tasks/frozen_tasks/task_38_open_fridge_door.py) | Go to the refrigerator and open its upper door. | 到冰箱前 25%、打开上门 75% |
| [39 充电器入屉](../../robolab/tasks/frozen_tasks/task_39_drawer_changer.py) | Put the charger in the drawer of the small cabinet in front of you. | 拉开抽屉 35%、抓充电器 25%、充电器入屉 40% |
| [40 苹果燕麦冷藏](../../robolab/tasks/frozen_tasks/task_40_apple_beverages_fridge.py) | Put the apple and the box of instant oatmeal by the stove in the refrigerator, then close the refrigerator. | 到燕麦盒旁 8%、抓燕麦盒 10%、到冰箱前 10%、燕麦盒入冰箱 24%、抓苹果 8%、苹果入冰箱 20%、两扇门关好 20% |
| [41 遥控器送茶几](../../robolab/tasks/frozen_tasks/task_41_remote_control_plate.py) | Move the remote control from the TV stand to the coffee table and place it next to the flower basket. | 到遥控器旁 12%、抓遥控器 23%、到茶几旁 20%、遥控器放花篮旁 45% |
| [42 魔方上书架](../../robolab/tasks/frozen_tasks/task_42_cube_drawer_table.py) | Take the puzzle cube out of the drawer and put it on the bookshelf. | 到床头柜前 12%、拉开抽屉 23%、抓魔方 20%、到书架前 15%、魔方上书架 30% |
| [43 面包入微波炉](../../robolab/tasks/frozen_tasks/task_43_bread_microwave.py) | Put the bread in the microwave. | 到面包旁 10%、抓面包 18%、到微波炉前 12%、开门 25%、面包入炉 35% |
| [44 罐头上二层](../../robolab/tasks/frozen_tasks/task_44_2can_cabinet.py) | Move both cans from the dining table to the second shelf of the nearby cabinet. | 到餐桌旁 10%、到柜子前 14%、抓沙丁鱼罐头 12%、沙丁鱼罐头上二层 26%、抓猫粮罐头 12%、猫粮罐头上二层 26% |
| [45 魔方湿巾入屉](../../robolab/tasks/frozen_tasks/task_45_cube_box_drawer.py) | Put the puzzle cube from the bookshelf and the canister of disinfecting wipes from the desk in the bedside cabinet drawers. | 到书架前 7%、到书桌旁 7%、到床头柜前 8%、拉开任一抽屉 18%、抓魔方 10%、魔方入屉 19%、抓湿巾罐 10%、湿巾罐入屉 21% |
| [46 炸锅取苹果](../../robolab/tasks/frozen_tasks/task_46_apple_plate.py) | Take the apple out of the air fryer basket and put it on the green plate. | 到炸锅前 12%、拉开炸篮 25%、抓苹果 20%、到绿盘旁 13%、苹果入盘 30% |
| [47 玉米入锅上灶](../../robolab/tasks/frozen_tasks/task_47_corn_kitchenware.py) | Put the corn from the plate into the pot, then carry the pot with the corn in it to the stovetop. | 移开锅盖 15%、抓玉米 12%、玉米入锅 25%、抓锅 13%、锅放灶上 35% |
| [48 双玩偶入框](../../robolab/tasks/frozen_tasks/task_48_2toy_basket.py) | Put the toy sheep from the bookshelf and the toy dinosaur from the coffee table in the orange basket on the floor. | 到书架前 8%、到茶几旁 8%、到橙框旁 10%、抓绵羊 13%、绵羊入框 24%、抓恐龙 13%、恐龙入框 24% |
| [49 取牛奶放咖啡杯](../../robolab/tasks/frozen_tasks/task_49_milk_cup.py) | Take the milk out of the refrigerator and set it next to the coffee machine. Then place the coffee cup beside the machine on its drip tray. | 到冰箱前 10%、抓牛奶 15%、到咖啡机旁 12%、牛奶放机旁 20%、抓咖啡杯 13%、杯放接水盘 30% |
| [50 苹果梨入碗](../../robolab/tasks/frozen_tasks/task_50_apple_pear_bowl.py) | Put the apple and the pear from the kitchen in the bowl on the living room coffee table. | 到苹果旁 12%、到碗旁 18%、抓苹果 12%、苹果入碗 22%、抓梨 13%、梨入碗 23% |
| [51 果汁送书桌](../../robolab/tasks/frozen_tasks/task_51_juice_table.py) | Take the juice from the kitchen shelf and place it next to the mouse on the bedroom desk. | 到果汁旁 15%、抓果汁 22%、到书桌旁 23%、果汁放鼠标旁 40% |
| [52 烛台上餐桌](../../robolab/tasks/frozen_tasks/task_52_drawer_shoe_box.py) | Take the white candle holder out of the dark green drawer cabinet in the bedroom and set it on the dining table. | 到抽屉柜前 14%、拉开抽屉 24%、抓烛台 20%、到餐桌旁 17%、烛台上桌 25% |
| [53 洗碗机取碟](../../robolab/tasks/frozen_tasks/task_53_washer_machine_plate.py) | Take the plate out of the kitchen dishwasher and set it on the dining table. | 到洗碗机前 10%、开门 18%、拉出下层碗架 17%、抓碟子 20%、到餐桌旁 12%、碟子上桌 23% |
| [54 杯碗入洗碗机](../../robolab/tasks/frozen_tasks/task_54_cup_boal_wash_machine.py) | Put the bowl from the living room coffee table and the cup from the bedroom in the dishwasher next to the refrigerator. | 到茶几旁 8%、到杯子旁 10%、到洗碗机前 10%、拉开任一洗碗抽屉 16%、抓碗 10%、碗入屉 18%、抓杯 10%、杯入屉 18% |
| [55 归置闹钟椅子魔方](../../robolab/tasks/frozen_tasks/task_55_clock_chair_cube.py) | Put the alarm clock on the nightstand and push the chair under the desk. Then put the puzzle cube on the living room coffee table. | 到闹钟旁 7%、抓闹钟 9%、闹钟放床头柜 18%、推椅入桌下 27%、抓魔方 9%、到茶几旁 11%、魔方放茶几 19% |
| [56 丢罐合电脑收遥控](../../robolab/tasks/frozen_tasks/task_56_trush_computer_container.py) | Put the drink can from the bedroom in the kitchen trash can, close the laptop, and put the remote control in the gray basket on the coffee table. | 到罐旁 7%、抓罐 9%、到垃圾桶旁 10%、罐入桶 17%、合上电脑 20%、抓遥控器 10%、到灰框旁 10%、遥控器入框 17% |
| [57 存苹果送可乐](../../robolab/tasks/frozen_tasks/task_57_apple_fridge_coke.py) | Put the apple from the living room in the refrigerator. Then take the cola out of the refrigerator and set it on the bedroom desk. | 到苹果旁 7%、抓苹果 10%、到冰箱前 10%、开上门 14%、苹果入冰箱 17%、抓可乐 10%、到书桌旁 13%、可乐上桌 19% |
| [58 三杯分放三盘](../../robolab/tasks/frozen_tasks/task_58_3cup_3plate.py) | Move the three cups beside the kitchen coffee machine to the coffee table, placing one cup on each empty plate. | 到咖啡机旁 10%、到茶几旁 15%、配好一对杯盘 25%、配好两对 25%、配好三对 25% |
| [59 收球关屉丢双罐](../../robolab/tasks/frozen_tasks/task_59_ball_basket_can.py) | Take the toy ball out of the open bedroom drawer, close the drawer, then put the ball in the orange basket beside the living room TV stand. Put both drink cans from the living room in the kitchen trash can. | 到抽屉前 7%、球出屉 15%、关抽屉 16%、到橘框旁 9%、球入框 17%、到垃圾桶旁 10%、第一罐入桶 13%、第二罐入桶 13% |
| [60 转旋钮送杯](../../robolab/tasks/frozen_tasks/task_60_cup_microwave_desk.py) | Put the cup from the dining table in the microwave. Turn the knob a quarter turn, then take the cup out and set it on the bedroom desk. | 到餐桌旁 7%、抓杯 9%、到微波炉前 9%、开门 12%、杯入炉 17%、转旋钮四分之一圈 20%、到书桌旁 10%、杯上书桌 16% |
| [61 水池旁归置三物](../../robolab/tasks/frozen_tasks/task_61_detergent_brush_toy.py) | Take the laundry detergent out of the turquoise cabinet in the bedroom and set it beside the kitchen sink. Then put the nearby brush in the sink, followed by the toy dinosaur from the living room. | 到湖蓝色柜前 7%、打开任一柜门 14%、抓洗衣液 9%、到水池旁 9%、洗衣液放池旁 15%、抓刷子 7%、刷子入池 12%、到恐龙旁 9%、恐龙入池 18% |
| [62 端苹果到茶几](../../robolab/tasks/frozen_tasks/task_62_apple_airfryer_plate.py) | Take the apple out of the air fryer basket and put it on the plate. Then carry the plate with the apple on it to the living room coffee table. | 到炸锅前 9%、拉开炸篮 17%、抓苹果 12%、苹果入盘 18%、抓盘 10%、到茶几旁 12%、盘放茶几 22% |
| [63 取碗盛香蕉](../../robolab/tasks/frozen_tasks/task_63_bowl_drawer_banana.py) | Take a bowl from the second drawer of the dining room cabinet and set it on the living room coffee table. Then put a banana from the kitchen in the bowl. | 到抽屉柜前 8%、拉开第二层抽屉 16%、抓碗 11%、到茶几旁 12%、碗放茶几 17%、到香蕉旁 8%、抓香蕉 9%、香蕉入碗 19% |
| [64 挂杯收遥控](../../robolab/tasks/frozen_tasks/task_64_cup_remote_control.py) | Hang the cup from the living room on the cup rack beside the kitchen sink. Then put the remote control from the bedroom desk in the basket on the living room coffee table. | 到杯旁 8%、抓杯 12%、到杯架旁 12%、挂杯 28%、到遥控器旁 7%、抓遥控器 9%、到收纳框旁 8%、遥控器入框 16% |

## 进度与成功

[阶段定义](../../robolab/tasks/frozen_tasks/plans.py)给出权重、依赖和终态标记。[回调](../../robolab/tasks/frozen_tasks/evaluation.py)按环境和控制步独立记录，重置时清除历史。每次评测的 `subtask_progress.json` 包含阶段定义、首次达成步、当前条件、依赖、历史和即时进度。评测汇总以 `task_completed` 计算成功率。

- `fraction` 是曾达成的阶段权重之和除以 100。`score` 只保留已达成的过程分和当前仍成立的终态分。完成阶段个数只用于诊断。例如 35 号抓到壁纸刀并入盒得 55%，刀又掉出后只保留抓取的 20%。历史进度仍为 55%。
- 要求所有终态同时成立，且通过相关顺序检查。放置和终态要求物体脱离夹爪，相关刚体连续 0.5 秒线速度不超过 0.01 m/s、角速度不超过 0.1 rad/s。目标失效会撤销成功。达到完整目标后可补记未捕捉到的导航、抓取、开门取物、揭盖等准备动作。指定的先后事件不能补记。
- 导航沿用 0.75 m 邻近判定，抓取沿用双指间隙与物体包围盒的相交判定。开门至少 75°，关门距全闭不超过 5°。抽屉、碗架和炸篮开启至少 75% 行程，关闭距全闭不超过 5% 行程。每个 seed 从实际关节坐标计算，见[统一标准](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#joint-standard)。
- 普通桌面放置要求投影覆盖至少 50%，底面距支撑面不超过 5 mm。容器、盘子和电器检查投影及高度。书架、灶台、滴水盘、桌下空位等使用各场景的专用几何范围。“旁边”要求物体中心距参照物水平包围盒外沿 1–20 cm，并满足目标台面高度。45、54 允许分别使用任一指定抽屉，不要求关屉或同屉。

### 有顺序或特殊几何要求的任务

先决条件必须在较早的控制步达成。若先决条件也是终态，则触发下一步时它必须仍成立。提前完成后一直保持的后续状态不会自动得分。

| 编号 | 判定细节 |
| --- | --- |
| 37、38 | 37 要求杯子脱离杯架并放稳在餐桌上。38 只检查上门的开启终态，下门不计分。 |
| 40 | 苹果和燕麦盒都入冰箱后再关闭冰箱，两扇门最终都要关好。 |
| 47、62 | 先放入玉米或苹果，再将装有目标物的锅或盘放到指定位置。结束时检查两层关系。 |
| 49、57 | 49 先放好牛奶，再把杯子放到接水盘。57 先存苹果，再把可乐放到书桌上。 |
| 55、56 | 55 闹钟就位和椅子正立推入书桌左侧空位后再放魔方。56 三个目标可独立完成，合盖按屏幕关节判定。 |
| 58 | 枚举杯盘的一对一匹配，按最多匹配对数给分，每多一对加 25%。同一盘上放三杯最多算一对。 |
| 59 | 球出屉后关屉，再将球放入橘框。两罐分别入桶，可独立完成。 |
| 60 | 杯子放稳在炉内后才记录旋钮基准。杯子仍在炉内时相对转角为 90° ± 5°，松手并稳定后才计分。再把杯子放到书桌。未转完就取出杯子会重置角度基准。 |
| 61、63 | 61 依次放好洗衣液、刷子、恐龙。63 先把碗放到茶几，再把香蕉放入碗内。 |
| 64 | 指定杯子无把手，按倒扣挂杯处理。杯口朝下、杯架杆端进入杯腔近似范围且放稳后，再把遥控器放入收纳框。直立靠近杯架不能得挂杯分。 |

## 资产与随机化

仅修改 [优化场景](../../assets/optimized_frozen_tasks)，保留原始 USD。30 个场景统一显式向下重力 9.81 m/s² 和 256 MiB 的 GPU 碰撞栈。核对了 27 个任务关节和 23 个额外关节。停用 19 个无关关节及对应的活动刚体，另将闹钟指针、洗衣液盖等 4 个关节锁在零位。

| 编号 | 复核和修复 |
| --- | --- |
| 36、43、56 | 36 将容易倾倒的土豆横放。43 的面包和 56 的遥控器补齐刚体变换。 |
| 47 | 对照几何和材质，灶台采用 `model_largecabinet/E_body_146/E_parts04_30`。按炉面和炉架范围检查锅底，接受 0.840–0.885 m，锅体和锅盖分别绑定。停用会封住锅口的整锅凸包，保留分块锅底和侧壁，并增加两个把手碰撞体。 |
| 49 | 冰箱下门从约 110.82° 调到 95°，保留 100° 上限。 |
| 50 | 表中已有两个水果。核对模型和纹理后，`model_chopping_board/E_Component113_06` 对应黄梨，`E_Component18_05` 对应红苹果，分别绑定为可抓取刚体。 |
| 52 | 抽屉由约 −0.03938 m 调至 −0.056 m，位于 −0.050 m 上限内。烛台跟随抽屉并下调 27 mm。停用发生重叠的非任务物件 `model_cabinet`、`model_sound005` 和 `model_detergent010`，保留深绿色柜和烛台。 |
| 57、59 | 57 的 seed 39 初测苹果不稳定，固定重采样一次。59 保证起始抽屉已经打开，球随抽屉移动。 |

[生成器](../../scripts/assets/build_frozen_seeds.py)复用单技能的确定性随机数、关节和灯光工具。[参数文件](../../configs/benchmark/frozen_seed_pipeline.json)记录重采样次数与受限物件。普通物体水平各轴最多扰动 5 cm、偏航 10°，狭窄区域通常采用 1.2 cm 和 4°。杯架与杯子、锅与盖、玉米与盘子等联动。机器人起点水平各轴最多扰动 10 cm，偏航 30°。灯光强度缩放 0.8–1.2，色温 4500–7000 K。

40 上门和 49 下门初始开度在 78°–95°，59 抽屉初始开度为 87%–93%。其余普通门和滑轨在全闭附近扰动，幅度至多 5° 或 12 mm。每个场景目录的 `seeds/manifest.json` 记录基础场景和各层哈希、随机数、初始关节、灯光、位姿及所属分区。

## 验证范围

2026-12-21 的[逐 seed 报告](../validation/frozen_20261221/seeds.json)和[逐物体测量](../validation/frozen_20261221/physics/)可用于复核。每个物体的两组测量依次为初始至末帧、沉降后至末帧，每组记录位移长度、垂直位移和转角，单位为 m、m、度。

| 检查 | 覆盖及结果 |
| --- | --- |
| USD、清单与布局 | 720/720 通过。每项 24 种不同布局。核对场景归属、哈希、刚体、关节引用与限位、重力和灯光。 |
| 起点与静态地图 | 720 张地图，Lift2 初始姿态与静态障碍重叠均为 0 格。 |
| Isaac Sim 5 局部 CPU PhysX | 720/720 通过。以 60 Hz 先沉降 30 步再观察 90 步。最大初始至末帧下落 41.18 mm，最大沉降后位移 6.03 mm 以内。 |
| 47 号[玉米落锅](../validation/frozen_20261221/physics/47_corn_drop.json) | 24/24 通过。在临时测试层去掉锅盖，将玉米中心置于锅中心上方 16 cm 释放。2 秒后玉米落在锅内，最后 0.5 秒位移均小于 10 mm。 |
| [任务加载与回调](../validation/frozen_20261221/callbacks.json) | 每项取 25、48 两个 seed，共 60/60 通过。加载任务、读取 USD 网格，构造双环境受控姿态，检查初态、达成、撤销成功和重置。另在 GPU 上用 seed 25 复测回调，30/30 通过。另有 5 项进度测试、15 项共用几何测试、38 项运行时回归测试通过。 |
| 评测计划 | CAP-X 与 ASPIRE transfer 分别解析出 30 项、每项 24 个评测 seed。 |

物理检查保留启用的刚体及初始包围盒周围 25 cm 内的碰撞体，检查活动件和关节基座。普通物体总位移上限 75 mm、下落上限 50 mm、沉降后位移上限 40 mm。关节件位移和转角变化上限为 10 mm 和 2°，固定基座为 2 mm 和 0.5°。原资产存在非均匀缩放和碰撞网格烘焙警告。无界面 Isaac 启动时内置 Warp 1.7.1 报告找不到 CUDA 的 `cuDeviceGetUuid` 入口，随后在同一进程中成功完成 GPU 数组读写和回调测试。尚未运行整场 GPU 机器人策略，以上结果不能证明每条路线都可通行或每个物体都能成功抓取。

## 评测与复查命令

[配置](../../configs/benchmark/frozen_eval.yaml)使用本机部署、`codex_deepseek` 模型配置和每任务 900 秒预算。[任务表](../../configs/benchmark/frozen_tasks.yaml)只包含 evaluation。CAP-X 和 ASPIRE transfer 可以直接解析此分区。需要开发和验证样本的训练或筛选流程不使用这批留出数据。以下命令只解析计划，ASPIRE transfer 的技能库路径换成实际待评测库。

```bash
python scripts/benchmark.py plan --architecture capx --config configs/benchmark/frozen_eval.yaml
python scripts/benchmark.py plan --architecture aspire-transfer --config configs/benchmark/frozen_eval.yaml --skill-library assets/skill_library
```

在项目根目录执行检查。前三条使用项目的 Isaac Sim 5 环境。第四条在含独立 OpenUSD、PyTorch 和项目导航依赖的 Python 环境运行，读取配置中的导航缓存。若仅用已归档物理数据复查，可将第四条的 `--physics` 指向 `docs/validation/frozen_20261221/physics`。

```bash
python scripts/validation/check_frozen_physics.py --output /tmp/frozen-check/physics
python scripts/validation/check_frozen_tasks_isaac.py --cache /tmp/frozen-check/kit --seeds 25 48
python scripts/validation/check_frozen_tasks_isaac.py --cache /tmp/frozen-check/kit --device cuda --seeds 25
python scripts/validation/check_frozen_seeds.py --physics /tmp/frozen-check/physics --output /tmp/frozen-check/seeds.json
python scripts/validation/check_frozen_progress.py
python scripts/validation/check_benchmark_geometry.py
python scripts/validation/check_benchmark_runtime.py
```

已有场景和清单可直接使用。仅在重新发布时运行以下命令，第一条会重写所有随机层和清单。导航缓存使用全新目录，并同步修改配置中的 `runtime.navigation_cache_seed_dir`。重建后需重新验证。

```bash
python scripts/assets/build_frozen_seeds.py
python scripts/assets/build_navigation_cache.py /tmp/frozen-nav-new --catalog configs/benchmark/frozen_tasks.yaml
```
