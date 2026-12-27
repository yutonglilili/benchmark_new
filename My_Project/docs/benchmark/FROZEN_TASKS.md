# Frozen 35–64 英文指令、计分与验证

30 个任务各有 24 个独立的评测布局，编号为 25–48，共 720 个实例。点击任务名可查看实际运行的 Python 定义。[中文指令与场景路径](TASK_CATALOG.md#最终-frozen30-项)用于核对资产。[运行时资产表](../../configs/frozen_scene_assets.json)进一步标出实际使用的刚体、固定基座和关节。

## 英文指令与权重

每项满分 100 分，分项均为 5 分的正整数倍。中文列用于核对，评测时使用英文指令。只有 54 的抓杯单独计抓取分。38 号指令只写开门，到达冰箱旁仍计导航分。

| 任务 | 中文指令 | 运行时英文指令 | 子任务及权重 | 最终成功判定 |
| --- | --- | --- | --- | --- |
| [35 文具入盒](../../robolab/tasks/frozen_tasks/task_35_stapler_knife_basket.py) | 把订书器和壁纸刀放进收纳盒。 | Put the stapler and the utility knife in the storage box. | 订书器入盒 45%、壁纸刀入盒 55% | 两件文具都在收纳盒内。 |
| [36 土豆入炸锅](../../robolab/tasks/frozen_tasks/task_36_potato_airfryer.py) | 把土豆放进空气炸锅，关闭空气炸锅。 | Put the potato in the air fryer and close the air fryer. | 打开空气炸锅 25%、土豆入篮 55%、关闭空气炸锅 20% | 土豆在炸篮内，空气炸锅已关。 |
| [37 杯架取杯](../../robolab/tasks/frozen_tasks/task_37_cup_table.py) | 从杯架上取下白杯，放到餐桌上。 | Take the white cup off the rack and set it on the dining table. | 从杯架取下杯子 60%、杯子放稳在餐桌上 40% | 白杯已脱架，稳放在餐桌上。 |
| [38 开冰箱上门](../../robolab/tasks/frozen_tasks/task_38_open_fridge_door.py) | 打开冰箱上门。 | Open the upper refrigerator door. | 到冰箱旁 25%、打开上门 75% | 冰箱上门打开至少 75°。 |
| [39 充电器入屉](../../robolab/tasks/frozen_tasks/task_39_drawer_changer.py) | 把充电器放进电视柜上棕色小柜子的抽屉，关闭抽屉。 | Put the charger in the drawer of the small brown cabinet on the TV stand and close the drawer. | 打开抽屉 25%、充电器入屉 60%、关闭抽屉 15% | 充电器在抽屉内，抽屉已关。 |
| [40 苹果燕麦冷藏](../../robolab/tasks/frozen_tasks/task_40_apple_beverages_fridge.py) | 把厨房台面上的苹果和燕麦盒放进冰箱，关闭冰箱。 | Put the apple and the oatmeal box from the kitchen counter in the fridge and close the fridge. | 到燕麦盒旁 10%、到冰箱旁 10%、燕麦盒入冰箱 35%、苹果入冰箱 25%、关闭冰箱 20% | 苹果和燕麦盒都在冰箱内，上下门均已关。 |
| [41 遥控器送茶几](../../robolab/tasks/frozen_tasks/task_41_remote_control_plate.py) | 把电视柜上的遥控器放到茶几的花篮旁。 | Put the remote from the TV stand next to the flower basket on the coffee table. | 到遥控器旁 10%、到茶几旁 20%、遥控器放到花篮旁 70% | 遥控器放稳在茶几上，其中心到花篮水平包围盒的最短距离不超过 25 cm。 |
| [42 魔方上书架](../../robolab/tasks/frozen_tasks/task_42_cube_drawer_table.py) | 把床头柜上层抽屉里的魔方放到书架上，关闭抽屉。 | Move the puzzle cube from the top drawer of the bedside table to the bookshelf and close the drawer. | 到床头柜旁 10%、打开上层抽屉 20%、关闭抽屉 15%、到书架旁 10%、魔方放上书架 45% | 魔方在书架层板上，上层抽屉已关。 |
| [43 面包入微波炉](../../robolab/tasks/frozen_tasks/task_43_bread_microwave.py) | 把木盒里的面包放进微波炉，关闭微波炉。 | Put the bread from the wooden box in the microwave and close the microwave. | 到面包旁 5%、到微波炉旁 5%、打开微波炉 20%、面包入炉 45%、关闭微波炉 25% | 面包在微波炉内，微波炉已关。 |
| [44 罐头上二层](../../robolab/tasks/frozen_tasks/task_44_2can_cabinet.py) | 把餐桌上的两罐罐头放到旁边柜子的第二层。 | Move both cans from the dining table to the second shelf of the nearby cabinet. | 到餐桌旁 10%、到柜子旁 10%、沙丁鱼罐头放上第二层 40%、猫粮罐头放上第二层 40% | 两罐都在指定的第二层层板上。 |
| [45 魔方湿巾入屉](../../robolab/tasks/frozen_tasks/task_45_cube_box_drawer.py) | 把书架上的魔方和书桌上的湿巾罐放进床头柜。 | Put the puzzle cube from the bookshelf and the wipes from the desk in the bedside table. | 到书架旁 5%、到书桌旁 5%、到床头柜旁 5%、打开抽屉 15%、魔方入屉 30%、湿巾罐入屉 40% | 魔方和湿巾罐各自在任一抽屉内，可同屉或分屉，无需关屉。 |
| [46 炸锅取苹果](../../robolab/tasks/frozen_tasks/task_46_apple_plate.py) | 把空气炸锅里的苹果放到绿盘上，关闭空气炸锅。 | Move the apple from the air fryer to the green plate and close the air fryer. | 到空气炸锅旁 10%、打开空气炸锅 20%、取出苹果 15%、关闭空气炸锅 15%、到绿盘旁 10%、苹果入盘 30% | 苹果在绿盘上，炸篮已关。 |
| [47 玉米入锅上灶](../../robolab/tasks/frozen_tasks/task_47_corn_kitchenware.py) | 移开锅盖，把盘里的玉米放进锅里，盖上锅盖，把锅端上灶台。 | Remove the lid, put the corn from the plate in the pot, replace the lid, and put the pot on the stovetop. | 移开锅盖 15%、玉米入锅 30%、盖上锅盖 25%、锅放上灶台 30% | 玉米在锅里，锅盖盖在锅上，锅在灶台上。 |
| [48 双玩偶入框](../../robolab/tasks/frozen_tasks/task_48_2toy_basket.py) | 把书架上的绵羊玩偶和茶几上的恐龙玩偶放进地上的橙色筐。 | Put the toy sheep from the bookshelf and the toy dinosaur from the coffee table in the orange bin on the floor. | 到书架旁 10%、到茶几旁 10%、到橙筐旁 10%、绵羊入筐 35%、恐龙入筐 35% | 两只玩偶都在橙色筐内。 |
| [49 取牛奶放咖啡杯](../../robolab/tasks/frozen_tasks/task_49_milk_cup.py) | 把冰箱里的牛奶放到咖啡机旁，关闭冰箱，把绿杯放到咖啡机的接水盘上。 | Put the milk from the fridge next to the coffee machine, close the fridge, and put the green cup on the drip tray. | 到冰箱旁 10%、关闭冰箱 15%、到咖啡机旁 10%、牛奶放到咖啡机旁 30%、绿杯放到接水盘上 35% | 牛奶在咖啡机旁，绿杯在接水盘上，冰箱已关。 |
| [50 苹果梨入碗](../../robolab/tasks/frozen_tasks/task_50_apple_pear_bowl.py) | 把厨房的苹果和梨放进客厅茶几上的碗里。 | Put the apple and pear from the kitchen in the bowl on the living room coffee table. | 到苹果旁 10%、到碗旁 20%、苹果入碗 35%、梨入碗 35% | 苹果和梨都在指定碗内。 |
| [51 果汁送书桌](../../robolab/tasks/frozen_tasks/task_51_juice_table.py) | 把厨房架子上的果汁放到卧室书桌的鼠标旁。 | Put the juice from the kitchen shelf next to the mouse on the bedroom desk. | 到果汁旁 15%、到书桌旁 25%、果汁放到鼠标旁 60% | 果汁放稳在书桌上，其中心到鼠标水平包围盒的最短距离不超过 25 cm。 |
| [52 烛台上餐桌](../../robolab/tasks/frozen_tasks/task_52_drawer_shoe_box.py) | 把卧室深绿色柜子里的白色烛台放到餐桌上，关闭抽屉。 | Move the white candle holder from the dark green bedroom cabinet to the dining table and close the drawer. | 到抽屉柜旁 10%、打开抽屉 20%、关闭抽屉 15%、到餐桌旁 15%、烛台放上餐桌 40% | 烛台在餐桌上，抽屉已关。 |
| [53 洗碗机取碟](../../robolab/tasks/frozen_tasks/task_53_washer_machine_plate.py) | 从洗碗机中取出碟子，关上机门，把碟子放到餐桌上。 | Take the plate out of the dishwasher, close the dishwasher door, and put the plate on the dining table. | 到洗碗机旁 10%、打开洗碗机 20%、关上机门 20%、到餐桌旁 10%、碟子放上餐桌 40% | 碟子在餐桌上，洗碗机门已关。 |
| [54 杯碗入洗碗机](../../robolab/tasks/frozen_tasks/task_54_cup_boal_wash_machine.py) | 把客厅茶几上的碗和卧室书桌上的杯子放进冰箱旁的洗碗机，关闭洗碗机。 | Put the bowl from the living room coffee table and the cup from the bedroom desk in the dishwasher next to the fridge. Close the dishwasher. | 到茶几旁 5%、到洗碗机旁 5%、打开洗碗机 15%、碗放入洗碗机 25%、到杯子旁 5%、抓杯 10%、杯子放入洗碗机 20%、关闭洗碗机 15% | 碗和杯子都在洗碗机内，洗碗机已关。 |
| [55 归置闹钟椅子魔方](../../robolab/tasks/frozen_tasks/task_55_clock_chair_cube.py) | 把闹钟放到床头柜上，把椅子推到书桌下，把魔方放到客厅茶几上。 | Put the alarm clock on the bedside table, push the chair under the desk, and put the puzzle cube on the living room coffee table. | 到闹钟旁 5%、闹钟放到床头柜上 25%、椅子推到桌下 30%、到茶几旁 10%、魔方放到茶几上 30% | 闹钟在床头柜上，椅子落地直立、朝向书桌且坐垫前缘中点伸入桌下至少 15 cm，魔方在客厅茶几上。 |
| [56 丢罐合电脑收遥控](../../robolab/tasks/frozen_tasks/task_56_trush_computer_container.py) | 把卧室的易拉罐扔进厨房垃圾桶，合上笔记本电脑，把卧室书桌上的遥控器放进客厅茶几上的灰筐。 | Throw the can from the bedroom in the kitchen trash, close the laptop, and put the remote from the bedroom desk in the gray bin on the living room coffee table. | 到易拉罐旁 5%、到垃圾桶旁 10%、易拉罐入桶 25%、合上电脑 20%、到灰筐旁 10%、遥控器入筐 30% | 易拉罐在垃圾桶内，电脑已合上，遥控器在客厅茶几的灰筐内。 |
| [57 存苹果送可乐](../../robolab/tasks/frozen_tasks/task_57_apple_fridge_coke.py) | 把客厅的苹果放进冰箱，把冰箱里的可乐放到卧室书桌上，关闭冰箱。 | Put the apple from the living room in the fridge, move the cola from the fridge to the bedroom desk, and close the fridge. | 到苹果旁 5%、到冰箱旁 10%、打开冰箱上门 15%、苹果入冰箱 25%、关闭冰箱 10%、到书桌旁 10%、可乐放上书桌 25% | 苹果在冰箱内，可乐在卧室书桌上，冰箱已关。 |
| [58 三杯分放三盘](../../robolab/tasks/frozen_tasks/task_58_3cup_3plate.py) | 把厨房咖啡机旁的三个杯子放到客厅茶几的三个空盘上，每盘一杯。 | Move the three cups beside the kitchen coffee machine to the living room coffee table, one on each empty plate. | 到厨房咖啡机旁 10%、到客厅茶几旁 15%、一盘有杯 25%、两盘各有一杯 25%、三盘各有一杯 25% | 三个盘子上各有一个目标杯，杯盘任意配对。 |
| [59 收球关屉丢双罐](../../robolab/tasks/frozen_tasks/task_59_ball_basket_can.py) | 把床头柜打开的抽屉里的玩具球放进电视柜旁的橙筐，关闭抽屉，把客厅的两个易拉罐扔进厨房垃圾桶。 | Take the ball from the open bedside drawer and put it in the orange bin by the TV stand. Close the drawer and throw both cans from the living room in the kitchen trash. | 到抽屉旁 5%、关闭抽屉 15%、到橙筐旁 10%、球入筐 30%、到垃圾桶旁 10%、第一罐入桶 15%、第二罐入桶 15% | 抽屉已关，球在橙筐内，两个易拉罐都在垃圾桶内。 |
| [60 转旋钮送杯](../../robolab/tasks/frozen_tasks/task_60_cup_microwave_desk.py) | 把餐桌上的杯子放进微波炉，关上微波炉，把旋钮转四分之一圈。取出杯子，关上微波炉，把杯子放到卧室书桌上。 | Put the cup from the dining table in the microwave, close the microwave, and turn the knob a quarter turn. Take out the cup, close the microwave, and put the cup on the bedroom desk. | 到餐桌旁 5%、到微波炉旁 5%、打开微波炉 10%、杯子入炉 20%、放杯后关上微波炉 10%、旋钮转四分之一圈 20%、重新打开微波炉 5%、取杯后关上微波炉 5%、到书桌旁 5%、杯子放上书桌 15% | ① 杯在炉内、微波炉已关、旋钮相对初始角转动 90°±5°。② 杯在卧室书桌上、微波炉已关。第一项在本轮达成过，第二项当前成立。 |
| [61 水池旁归置三物](../../robolab/tasks/frozen_tasks/task_61_detergent_brush_toy.py) | 把卧室湖蓝色柜子里的洗衣液放到厨房水池旁，关闭柜子。把水池旁的刷子和客厅的恐龙玩偶放进水池。 | Move the detergent from the turquoise bedroom cabinet to the counter beside the kitchen sink and close the cabinet. Put the brush and the toy dinosaur from the living room in the sink. | 到湖蓝色柜子旁 5%、打开柜子 15%、关闭柜子 10%、到水池旁 5%、洗衣液放到水池旁 25%、刷子入池 15%、到恐龙旁 5%、恐龙入池 20% | 柜子已关，洗衣液在水池旁，刷子和恐龙玩偶都在水池内。 |
| [62 端苹果到茶几](../../robolab/tasks/frozen_tasks/task_62_apple_airfryer_plate.py) | 把空气炸锅里的苹果放到盘子上，关闭空气炸锅，把盘子端到客厅茶几上。 | Put the apple from the air fryer on the plate, close the air fryer, and move the plate to the living room coffee table. | 到空气炸锅旁 5%、打开空气炸锅 15%、关闭空气炸锅 10%、苹果入盘 25%、到茶几旁 10%、盘子放到茶几上 35% | 炸篮已关，苹果在盘子上，盘子在客厅茶几上。 |
| [63 取碗盛香蕉](../../robolab/tasks/frozen_tasks/task_63_bowl_drawer_banana.py) | 把餐厅柜子第二层抽屉里的碗放到客厅茶几上，关闭抽屉，把厨房的香蕉放进碗里。 | Move the bowl from the second drawer of the dining room cabinet to the living room coffee table, close the drawer, and put the banana from the kitchen in the bowl. | 到抽屉柜旁 5%、打开第二层抽屉 15%、关闭抽屉 10%、到茶几旁 10%、碗放到茶几上 25%、到香蕉旁 5%、香蕉入碗 30% | 第二层抽屉已关，碗在客厅茶几上，香蕉在碗里。 |
| [64 挂杯收遥控](../../robolab/tasks/frozen_tasks/task_64_cup_remote_control.py) | 把客厅的杯子挂在厨房水池旁的杯架上，把卧室书桌上的遥控器放进客厅茶几上的收纳筐。 | Hang the cup from the living room on the cup rack by the kitchen sink and put the remote from the bedroom desk in the bin on the living room coffee table. | 到杯子旁 10%、到杯架旁 10%、挂杯 40%、到遥控器旁 5%、到收纳筐旁 10%、遥控器入筐 25% | 杯子在杯架上，遥控器在收纳筐内。 |

## 进度与成功

[阶段定义](../../robolab/tasks/frozen_tasks/plans.py)给出权重、依赖和终态标记。[回调](../../robolab/tasks/frozen_tasks/evaluation.py)按环境和控制步独立记录，重置时清除历史。每次评测的 `subtask_progress.json` 包含阶段定义、首次达成步、当前条件、依赖、历史和即时进度。评测汇总以 `task_completed` 计算成功率。

- `fraction` 是曾达成的阶段权重之和除以 100。`score` 只保留已达成的过程分和当前仍成立的终态分。完成阶段个数只用于诊断。例如 35 号只有壁纸刀入盒时得 55%，它掉出后当前进度回到 0%，历史进度仍为 55%。
- 要求表中所有终态同时成立，另有过程要求的任务见下文。放置和终态要求物体脱离夹爪，相关刚体按相邻控制帧的实际位移和最短转角计算速度，连续 0.5 秒线速度不超过 0.01 m/s、角速度不超过 0.1 rad/s。目标失效会撤销成功。达到完整目标后可补记未捕捉到的导航、抓取、开门取物、揭盖等准备动作。指定的先后事件不能补记。
- 导航沿用 0.75 m 邻近判定，抓取沿用双指间隙与物体包围盒的相交判定。开门至少 75°，关门距全闭不超过 5°。抽屉、碗架和炸篮开启至少 75% 行程，关闭距全闭不超过 5% 行程。每个 seed 从实际关节坐标计算，见[统一标准](TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#joint-standard)。
- 普通桌面放置要求投影覆盖至少 50%，底面距支撑面不超过 5 mm。容器、盘子和电器检查投影及高度。书架、灶台、滴水盘、桌下空位等使用各场景的专用几何范围。49 和 61 的“旁边”要求物体中心距参照物水平包围盒 1–20 cm，并满足目标台面高度。

### 进度与成功的区别

进度栏列出各项分值。只有 46 号单列“取出苹果”。49、52、53、57、60、61、62、63 的取出动作不单独计分。涉及取物的关闭分只在物品已离开容器时计入，避免初始闭合直接得分。独立终态不依赖是否观察到取物、开门或导航过程。

- **独立终态**。45、47、49、52、53、55、57、59、61、62、63、64 只看表中目标是否同时成立。允许任意顺序，例如 62 可以先把盘子放在茶几上，再把苹果放进盘里。53 不检查碗架的状态或运动。
- **有先后要求的任务**。37 先脱架再放稳，取下杯子时可以仍在手中。36、39、40、43、54 装入目标物品后关闭容器，允许物品和容器同时稳定。46 先取出苹果，再完成关闭和放置。提前达成且保持不变的后续状态不会自动取得顺序分。
- **41 和 51 的距离**。取遥控器或果汁瓶可见网格的包围盒中心，计算其水平投影到花篮或鼠标水平轴对齐包围盒的最短距离。投影在框内记 0，框外取最近边或角点的距离，25 cm 整也算。两项均要求指定桌面支撑、松手并放稳。
- **45 的抽屉**。24 个场景均有两个活动抽屉，上屉行程 40 cm，下屉 20 cm。两件物品分别判定，允许分放。开屉是过程分，关屉无分值，抽屉开合不影响成功。54 的洗碗机允许两物同放或分放，整机关闭时两个滑动部件均须归位。
- **47 的锅盖**。空锅初始带盖不计盖回分。玉米在锅内时，锅盖中心相对锅体中心沿锅轴高 6.9 ± 1.2 cm、横向偏移不超过 2.5 cm，盖与锅轴夹角不超过 12°，锅体倾斜不超过 15°。终态要求锅盖仍盖好。
- **55 的椅子**。按坐垫前缘中点伸入桌沿至少 15 cm 判断。桌下净宽约 1.07 m，坐垫中心离两侧各至少 25 cm，前缘中点离两侧各至少 15 cm，坐垫中心最多深入 26 cm。椅子正面与推入方向夹角不超过 40°，倾斜不超过 15°，最低点距实测落地高度 3 cm 的偏差不超过 2.5 cm。
- **58 的杯盘**。三个指定杯子在三个指定盘子上各占一盘即可。六种排列都有效，同一杯或同一盘不能重复得分。
- **60 的两项条件**。本轮中，杯在微波炉内、微波炉关闭且旋钮相对本轮初始角转动 85°–95° 时记录第一项。取杯后保留此记录，旋钮无需维持原角度。当前微波炉关闭、杯在卧室书桌上时满足第二项。成功要求第一项有记录且第二项仍成立。无需额外检测重新开门或取杯动作。环境重置清除记录。
- **64 的挂杯**。用挂杆端点和杯体的空间关系判断支撑。允许不同杯口朝向，仅靠近杯架或悬在上方不计分。

## 资产与随机化

仅修改 [优化场景](../../assets/optimized_frozen_tasks)，保留原始 USD。30 个场景统一显式向下重力 9.81 m/s² 和 256 MiB 的 GPU 碰撞栈。核对了 27 个任务关节和 23 个额外关节。停用 19 个无关关节及对应的活动刚体，另将闹钟指针、洗衣液盖等 4 个关节锁在零位。

| 编号 | 复核和修复 |
| --- | --- |
| 36、43、56 | 36 将容易倾倒的土豆横放。43 的面包和 56 的遥控器补齐刚体变换。 |
| 47 | 对照几何和材质，灶台采用 `model_largecabinet/E_body_146/E_parts04_30`。按炉面和炉架范围检查锅底，接受 0.840–0.885 m，锅体和锅盖分别绑定。停用会封住锅口的整锅凸包，保留分块锅底和侧壁，并增加两个把手碰撞体。 |
| 49 | 冰箱下门从约 110.82° 调到 95°，保留 100° 上限。 |
| 50 | 表中已有两个水果。核对模型和纹理后，`model_chopping_board/E_Component113_06` 对应黄梨，`E_Component18_05` 对应红苹果，分别绑定为可抓取刚体。 |
| 52 | 抽屉由约 −0.03938 m 调至 −0.056 m，位于 −0.050 m 上限内。烛台跟随抽屉并下调 27 mm。停用发生重叠的非任务物件 `model_cabinet`、`model_sound005` 和 `model_detergent010`，保留深绿色柜和烛台。 |
| 55 | 保留整椅刚体和各部件碰撞体，移除 13 个已禁用子刚体的嵌套刚体声明。重建该任务的导航缓存，24 个随机布局保持不变。 |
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
| [任务加载与回调](../validation/frozen_20261221/callbacks.json) | 每项取 25、48 两个 seed，共 60/60 通过。加载任务、读取 USD 网格，构造双环境受控姿态，检查初态、达成、撤销成功和重置。另在 GPU 上用 seed 25 复测回调，30/30 通过。47 和 55 的 CPU 回调覆盖全部 24 个 seed，55 的 GPU 回调加测 seed 48。另有 12 项进度测试、19 项共用几何测试、40 项运行时回归测试通过。 |
| 评测计划 | CAP-X 与 ASPIRE transfer 分别解析出 30 项、每项 24 个评测 seed。 |

物理检查保留启用的刚体及初始包围盒周围 25 cm 内的碰撞体，检查活动件和关节基座。普通物体总位移上限 75 mm、下落上限 50 mm、沉降后位移上限 40 mm。关节件位移和转角变化上限为 10 mm 和 2°，固定基座为 2 mm 和 0.5°。原资产存在非均匀缩放和碰撞网格烘焙警告。无界面 Isaac 启动时内置 Warp 1.7.1 报告找不到 CUDA 的 `cuDeviceGetUuid` 入口，随后在同一进程中成功完成 GPU 数组读写和回调测试。尚未运行整场 GPU 机器人策略，以上结果不能证明每条路线都可通行或每个物体都能成功抓取。

## 评测与复查命令

[正式 Frozen 三组执行说明](ASPIRE_FROZEN_RUNBOOK.md)使用同一套 CaP-X 连续回合协议，每回合 3600 秒，每轮直接输入头部、左腕和右腕三张当前 RGB 图像，只生成一次代码或结束决策，关闭候选合成与图像差分。无库、ASPIRE 库和 Ours 库分别测试 30 题，每题 24 个 seed（25–48），每个 seed 只跑一个 trial。[配置](../../configs/benchmark/frozen_eval.yaml)中的 900 秒属于单程序执行设置，不叠加到该回合。下面命令仅用于查看旧入口计划，aspire-transfer 的一次编程模式不属于三组对照。

```bash
python scripts/benchmark.py plan --architecture capx --config configs/benchmark/frozen_eval.yaml
python scripts/benchmark.py plan --architecture aspire-transfer --config configs/benchmark/frozen_eval.yaml --skill-library assets/skill_library
```

在项目根目录执行检查。前五条使用项目的 Isaac Sim 5 环境。第六条在含独立 OpenUSD、PyTorch 和项目导航依赖的 Python 环境运行，读取配置中的导航缓存。若仅用已归档物理数据复查，可将第六条的 `--physics` 指向 `docs/validation/frozen_20261221/physics`。

```bash
python scripts/validation/check_frozen_physics.py --output /tmp/frozen-check/physics
python scripts/validation/check_frozen_tasks_isaac.py --cache /tmp/frozen-check/kit --seeds 25 48
python scripts/validation/check_frozen_tasks_isaac.py --cache /tmp/frozen-check/kit --device cuda --seeds 25
python scripts/validation/check_frozen_tasks_isaac.py --cache /tmp/frozen-check/kit --task 47 55 --seeds $(seq 25 48)
python scripts/validation/check_frozen_tasks_isaac.py --cache /tmp/frozen-check/kit --device cuda --task 55 --seeds 25 48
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
