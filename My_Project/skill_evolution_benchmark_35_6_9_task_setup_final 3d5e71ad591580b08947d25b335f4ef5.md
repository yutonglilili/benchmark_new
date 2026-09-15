# skill_evolution_benchmark_35_6_9_task_setup_final

# Skill Evolution Benchmark — Task Setup

## 1. 总体任务设置

Benchmark 共包含 **50 个任务**，分为三个阶段：

| 阶段 | 任务数 | Skill Library | 场景 |
| --- | --- | --- | --- |
| Single-Skill Evolution | **35** | 持续更新 | F1-A / F1-B |
| Multi-Skill Evolution | **6** | 持续更新 | F1-A / F1-B |
| Frozen Test | **9** | **冻结，不再更新** | F2-A / F2-B / F3-A / F3-B |
| **总计** | **50** |  |  |

任务设置的重点如下：

- **Single-Skill 阶段**只学习一个明确 Skill。除 Navigation 外，所有任务都在**单工作台**内完成，不引入跨工作台移动或其他 Skill 组合。
- Single-Skill 共覆盖 **20 个 Pick & Place、6 个 Prismatic、6 个 Door、3 个 Navigation**。
- 每个 Single-Skill Task 固定交互资产和 Asset Path，通过 seed 随机位置、朝向、初始开度和光照等条件。
- **Multi-Skill 阶段**使用前面已经积累的 Skill，在单工作台、同房多工作台和跨房间任务中进行组合。
- 完成 35 + 6 个 Evolution Task 后，**冻结 Skill Library**，再进入 F2/F3 的 9 个最终测试。
- Frozen Test 使用新房型、新布局和新资产，测试已经积累 Skill 的迁移和组合能力。

> Single-Skill 表中的 Asset Path 优先采用你 CSV 中已经填写的原始路径。对于 CSV 空缺但同名资产已在其他任务中出现的情况，复用已有 path；当前材料中完全没有提供的 path 明确标为“待补”，不做猜测。
> 

---

# 2. Stage 1：35 个 Single-Skill Evolution Tasks

每个 Single-Skill Task 计划使用：

- **12 Evolution seeds**
- **6 Validation seeds**
- 即每任务 **12 Evo + 6 Val**

## 2.1 Pick & Place ×20

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P1** | Pick & Place | 单工作台 | 盘子，香蕉 | 从桌面抓香蕉 → 放到盘子上 | `/root/kitchen/model_plate/root/kitchen/model_Banana_A_69323` | 12 Evo + 6 Val |
| **P2** | Pick & Place | 单工作台 | 盘子，苹果 | 从桌面抓苹果 → 放到盘子上 | `/root/kitchen/model_plate/root/kitchen/model_apple_003_69323` | 12 Evo + 6 Val |
| **P3** | Pick & Place | 单工作台 | 桌面架，碗A | 从桌面抓碗A → 放到桌面架上 | `/root/kitchen/model_WoodenBowl_69323/root/kitchen/model_table1` | 12 Evo + 6 Val |
| **P4** | Pick & Place | 单工作台 | 桌面架，牛奶盒 | 从桌面抓牛奶盒 → 放到桌面架上 | `/root/kitchen/model_drink092/root/kitchen/model_table1` | 12 Evo + 6 Val |
| **P5** | Pick & Place | 单工作台 | 开放篮，可乐 | 从桌面抓可乐 → 放入开放篮 | `/root/kitchen/model_drink064/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P6** | Pick & Place | 单工作台 | 开放篮，饼干盒 | 从桌面抓饼干盒 → 放入开放篮 | `/root/kitchen/model_snack032/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P7** | Pick & Place | 单工作台 | 开放单层柜，马克杯 | 从桌面抓马克杯 → 放进开放单层柜 | `/root/kitchen/model_sliding_door_2/root/kitchen/model_Cup_B0CYL5PSR3_Orange_69323` | 12 Evo + 6 Val |
| **P8** | Pick & Place | 单工作台 | 开放单层柜，芬达 | 从桌面抓芬达 → 放进开放单层柜 | `/root/kitchen/model_drink016/root/kitchen/model_sliding_door_2` | 12 Evo + 6 Val |
| **P9** | Pick & Place | 单工作台 | 开放抽屉，红牛 | 从桌面抓红牛 → 放入已经打开的抽屉 | `/root/kitchen/model_drawer/root/kitchen/model_drink065` | 12 Evo + 6 Val |
| **P10** | Pick & Place | 单工作台 | 开放抽屉，碗B | 从桌面抓碗B → 放入已经打开的抽屉 | `/root/kitchen/model_drawer/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323` | 12 Evo + 6 Val |
| **P11** | Pick & Place | 单工作台 | 盘子，苹果 | 从盘子抓苹果 → 放到桌面上 | `/root/kitchen/model_plate/root/kitchen/model_apple_003_69323` | 12 Evo + 6 Val |
| **P12** | Pick & Place | 单工作台 | 盘子，香蕉 | 从盘子抓香蕉 → 放到桌面上 | `/root/kitchen/model_plate/root/kitchen/model_Banana_A_69323` | 12 Evo + 6 Val |
| **P13** | Pick & Place | 单工作台 | 桌面架，可乐 | 从桌面架抓可乐 → 放到桌面上 | `/root/kitchen/model_table1/root/kitchen/model_drink064` | 12 Evo + 6 Val |
| **P14** | Pick & Place | 单工作台 | 桌面架，饼干盒 | 从桌面架抓饼干盒 → 放到桌面上 | `/root/kitchen/model_snack032/root/kitchen/model_table1` | 12 Evo + 6 Val |
| **P15** | Pick & Place | 单工作台 | 开放篮，芬达 | 从开放篮抓芬达 → 放到桌面上 | `/root/kitchen/model_drink016/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P16** | Pick & Place | 单工作台 | 开放篮，碗B | 从开放篮抓碗B → 放到桌面上 | `/root/kitchen/model_WoodenBowl_69323/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P17** | Pick & Place | 单工作台 | 开放单层柜，牛奶盒 | 从开放单层柜抓牛奶盒 → 放到桌面上 | `/root/kitchen/model_drink092/root/kitchen/model_Kitchencabinet` | 12 Evo + 6 Val |
| **P18** | Pick & Place | 单工作台 | 开放单层柜，红牛 | 从开放单层柜抓红牛 → 放到桌面上 | `/root/kitchen/model_drink065/root/kitchen/model_sliding_door_2` | 12 Evo + 6 Val |
| **P19** | Pick & Place | 单工作台 | 开放抽屉，马克杯 | 从已经打开的抽屉抓马克杯 → 放到桌面上 | `/root/kitchen/model_drawer/root/kitchen/model_Cup_B0CNJP2KZF_GreenOrange_69323` | 12 Evo + 6 Val |
| **P20** | Pick & Place | 单工作台 | 开放抽屉，碗A | 从已经打开的抽屉抓碗A → 放到桌面上 | `/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/root/kitchen/model_drawer` | 12 Evo + 6 Val |

## 2.2 Prismatic ×6

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P21** | Prismatic Open | 单工作台 | 抽屉A | 从关闭状态开始 → 抓住抽屉A把手 → 向外拉开抽屉 | `/root/kitchen/model_drawer` | 12 Evo + 6 Val |
| **P22** | Prismatic Open | 单工作台 | 抽屉B | 从关闭状态开始 → 抓住抽屉B把手 → 向外拉开抽屉 | `/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm` | 12 Evo + 6 Val |
| **P23** | Prismatic Open | 单工作台 | 空气炸锅A | 从关闭状态开始 → 抓住空气炸锅抽拉篮把手 → 向外拉开抽拉篮 | `/root/kitchen/model_airfryer001` | 12 Evo + 6 Val |
| **P24** | Prismatic Close | 单工作台 | 抽屉A | 从打开状态开始 → 接触抽屉A把手/前面板 → 向内推至关闭 | `/root/kitchen/model_drawer` | 12 Evo + 6 Val |
| **P25** | Prismatic Close | 单工作台 | 抽屉B | 从打开状态开始 → 接触抽屉B把手/前面板 → 向内推至关闭 | `/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm` | 12 Evo + 6 Val |
| **P26** | Prismatic Close | 单工作台 | 空气炸锅A | 从打开状态开始 → 接触空气炸锅抽拉篮 → 向内推回至关闭 | `/root/kitchen/model_airfryer001/E_basket_2` | 12 Evo + 6 Val |

## 2.3 Door ×6

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P27** | Door Open | 单工作台 | 单门柜A | 从关闭状态开始 → 抓住单门柜A把手 → 沿铰链弧线打开柜门 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P28** | Door Open | 单工作台 | 单门柜B | 从关闭状态开始 → 抓住单门柜B把手 → 沿铰链弧线打开柜门 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P29** | Door Open | 单工作台 | 微波炉A | 从关闭状态开始 → 抓住微波炉A把手 → 沿铰链弧线打开微波炉门 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P30** | Door Close | 单工作台 | 单门柜A | 从打开状态开始 → 接触/抓住单门柜A柜门 → 沿铰链弧线推回至关闭 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P31** | Door Close | 单工作台 | 单门柜B | 从打开状态开始 → 接触/抓住单门柜B柜门 → 沿铰链弧线推回至关闭 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P32** | Door Close | 单工作台 | 微波炉A | 从打开状态开始 → 接触/抓住微波炉A门 → 沿铰链弧线推回至关闭 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |

## 2.4 Navigation ×3

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P41** | Navigation | 厨房 | 空气炸锅A | 导航至空气炸锅A所在工作台前 | `/root/kitchen/model_airfryer001` | 12 Evo + 6 Val |
| **P42** | Navigation | 厨房 | 苹果 | 导航至客厅 → 到达苹果所在工作台前 | `/root/kitchen/model_apple_003_69323` | 12 Evo + 6 Val |
| **P43** | Navigation | 厨房  | 餐桌 | 随机房间起点 → 导航至厨房 → 到达餐桌前 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| P44 |  | 客厅  | 茶几 | 导航到客厅茶几开着的抽屉的旁边 |  |  |
| P45 |  | 卧室  |  | 导航到开着的柜门旁边 | /root/second_room/model_OLDERDALEN_bedside_table_grey_green_pine_47x43cm_1_ |  |
| P46 |  | 客厅→厨房  |  | 导航到厨房的餐桌的开着的棕褐色小柜子前面 | /root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm |  |
| P47 |  | 卧室→厨房  |  | 从卧室导航到厨房的餐桌的苹果面前 |  |  |
| P48 |  | 厨房→客厅  |  | 从厨房导航到客厅的茶几的粉色碗面前 |  |  |
| P49 |  | 厨房→卧室  |  | 从厨房导航到卧室的书桌前 |  |  |
| P50 |  | 客厅→卧室 |  | 从客厅导航到卧室的床旁边 |  |  |

### Single-Skill 数量汇总

| Skill Family | 任务数 |
| --- | --- |
| Pick & Place | 20 |
| Prismatic Open / Close | 6 |
| Door Open / Close | 6 |
| Navigation | 3 |
| **合计** | **35** |

Single-Skill 阶段的关键约束是：**每个任务只让 Agent 解决一种 Skill 本身的问题。**

例如 Pick & Place 中容器始终预先保持开放；Drawer/Door 任务不再额外加入取物或放物；Navigation 任务只要求到达目标区域。这样可以把执行失败直接归因到正在演化的那个 Skill，而不是其他子任务。

---

# 3. Seed Randomization

Single-Skill 的任务模板和 Asset Path 固定，seed 只改变执行条件：

| 随机项 | 设置 |
| --- | --- |
| 小物体位置 | 工作面 6 区；区内 X/Y ±3 cm |
| 小物体朝向 | 0° / 90° / 180° / 270°，每档 ±10° |
| Drawer / Door 位置 | 左 / 中 / 右；区内 X/Y ±3 cm |
| Drawer / Door 朝向 | -15° / 0° / +15° |
| 光照 | 0.8× / 1.0× / 1.2× |
| Open 初始开度 | 0–5% |
| Close 初始开度 | 35% / 60% / 85% |
| Navigation 起点 | 任务允许区域内随机 |
| Navigation 起始朝向 | 0° / 90° / 180° / 270°，每档 ±10° |

> 桌高跟随真实桌子资产，不单独随机；**Seed 不随机资产型号**。
> 

---

# 4. Stage 2：6 个 Multi-Skill Evolution Tasks

Stage 2 仍然只使用 **F1-A / F1-B**。任务设置沿用原来的 6-task 版本，分为：**单工作区 ×2、单房间多工作台 ×2、跨房间 ×2**。

## 4.1 单工作区连续调用

| ID | 房型 / 布局 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Episode 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C1** | F1-A / F1-B，单工作台 | D01–D04；O01–O09；C01–C03 | 打开抽屉 → 抓出物体 → 关闭抽屉 → 将物体放入旁边托盘 | **打开抽屉 → 抓取 → 关闭抽屉 → 放置** | Drawer随机4种；物体随机9种；容器随机3种；位置6区；灯光3种 | 12 train + 6 val | 学习 Drawer 与 Pick & Place 的连续调用 |
| **C2** | F1-A / F1-B，单工作台 | H01–H04；O01–O09；C01–C03 | 打开门 → 抓出物体 → 关闭门 → 将物体放入旁边托盘 | **打开门 → 抓取 → 关闭门 → 放置** | Door随机4种；物体9种；容器3种；位置随机；灯光3种 | 12 + 6 | 学习 Door 与 Pick & Place 的连续调用 |

## 4.2 单房间、多工作台

| ID | 房型 / 布局 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Episode 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C3** | F1-A / F1-B，同一房间两工作台 | D01–D04；O01–O09；C01–C03 | 工作台 A 打开抽屉 → 抓出物体 → 关闭抽屉 → 移动至工作台 B → 放入托盘 | **打开抽屉 → 抓取 → 关闭抽屉 → 工作台间移动 → 放置** | 两工作台固定位置；Drawer4种；Object9种；Container3种；小资产位置随机 | 12 + 6 | 培养切换工作区后的 Skill 连贯性 |
| **C4** | F1-A / F1-B，同一房间两工作台 | H01–H04；D01–D04；O01–O09 | 工作台 A 打开 Door → 抓取物体 → 关闭 Door → 移动至工作台 B → 打开 Drawer → 放入物体 → 关闭 Drawer | **打开门 → 抓取 → 关闭门 → 工作台间移动 → 打开抽屉 → 放置 → 关闭抽屉** | Door4种；Drawer4种；Object9种；左右工作台分配随机；灯光3种 | 12 + 6 | 学习两种 articulated Skill 的串联 |

## 4.3 跨房间

| ID | 房型 / 布局 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Episode 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C5** | F1-A / F1-B，多房间 | H01–H04；O01–O09；C01–C03 | 房间 A 打开 Door → 抓出物体 → 关闭 Door → 导航到房间 B → 将物体放入托盘 | **打开门 → 抓取 → 关闭门 → 跨房间导航 → 放置** | 起始房间/目标房间随机；Door4种；Object9种；Container3种；小资产位置随机 | 12 + 6 | 学习 Manipulation → Navigation → Manipulation |
| **C6** | F1-A / F1-B，多房间 | D01–D04；H01–H04；O01–O09 | 房间 A 打开 Drawer → 取出物体 → 关闭 Drawer → 导航到房间 B → 打开 Door → 放入物体 → 关闭 Door | **打开抽屉 → 抓取 → 关闭抽屉 → 跨房间导航 → 打开门 → 放置 → 关闭门** | 起终房间随机；Drawer4种；Door4种；Object9种；位置随机；灯光3种 | 12 + 6 | 演化阶段最复杂任务，学习跨房间多 Skill 长序列 |

这 6 个任务的重点不是再增加新的 primitive，而是检查前面学到的 Skill 能不能**连续调用、跨工作区复用、跨房间组合**。

---

# 5. Stage 3：9 个 Frozen Test Tasks

完成 C6 后：

> **FREEZE SKILL LIBRARY**
> 

测试阶段不允许新增或修改 Skill。所有测试只使用 F2-A、F2-B、F3-A、F3-B，以及 Evolution 阶段未出现的新资产。

每个 Frozen Test：

- **24 Test Seeds**
- F2-A：6
- F2-B：6
- F3-A：6
- F3-B：6

## 5.1 T1–T3：新场景中的基础 Skill 迁移

| ID | 测试房型 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Test Seeds | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **T1** | F2-A/F2-B/F3-A/F3-B | 新物体 O10–O12；新容器 C04 | 从新房型中的工作台抓取全新物体，并放入全新开放容器 | **抓取并放置** | 每个 Layout 6 seed；物体3种；6位置；4朝向；灯光3种 | **24** | 测 Pick & Place 在 scene-disjoint + object-disjoint 条件下的迁移 |
| **T2** | F2-A/F2-B/F3-A/F3-B | 新抽屉 D05；新物体 O10/O11；C04 | 打开全新 Drawer → 抓出物体 → 关闭 Drawer → 放入容器 | **打开抽屉 → 抓取 → 关闭抽屉 → 放置** | 每 Layout 6 seed；Drawer位置3种；物体2种；灯光3种 | **24** | 测 Drawer Skill 对全新 fixture 的泛化 |
| **T3** | F2-A/F2-B/F3-A/F3-B | 新 Door H05；新物体 O12/O13；C05 | 打开全新 Door → 抓出物体 → 关闭 Door → 放入容器 | **打开门 → 抓取 → 关闭门 → 放置** | 每 Layout 6 seed；Door位置3种；物体2种；灯光3种 | **24** | 测 Door Skill 对全新 fixture 的泛化 |

## 5.2 T4–T6：新场景中的多工作台组合

| ID | 测试房型 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Test Seeds | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **T4** | F2/F3，单房间两工作台 | O10–O15；D06 | 工作台 A 抓起物体 → 移动至工作台 B → 打开全新 Drawer → 放入物体 → 关闭 Drawer | **抓取 → 工作台间移动 → 打开抽屉 → 放置 → 关闭抽屉** | F2/F3四 Layout 均分；Object6种；Drawer位置3种 | 24 | 测新场景下 PickPlace 与 Drawer 的重新组合 |
| **T5** | F2/F3，单房间两工作台 | H06；O10–O15；C04/C05 | 工作台 A 打开全新 Door → 取物 → 关闭 Door → 移动至工作台 B → 放入开放容器 | **打开门 → 抓取 → 关闭门 → 工作台间移动 → 放置** | Door位置3种；Object6种；Container2种；四 Layout 均分 | 24 | 测 Door Skill 与工作区切换能力 |
| **T6** | F2/F3，单房间两工作台 | D07；H07；O10–O15 | 工作台 A 打开全新 Drawer → 取物 → 关闭 → 工作台 B 打开全新 Door → 放入 → 关闭 | **打开抽屉 → 抓取 → 关闭抽屉 → 工作台间移动 → 打开门 → 放置 → 关闭门** | Drawer/Door均全新；Object6种；四 Layout 均分 | 24 | 测两种未见 articulated fixture 的 Skill composition |

## 5.3 T7–T9：新房型跨房间长程测试

| ID | 测试房型 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Test Seeds | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **T7** | F2/F3 跨房间 | D05/D06；O10–O15；C04/C05 | 房间 A 打开全新 Drawer → 抓出物体 → 关闭 Drawer → 导航到房间 B → 放入开放容器 | **打开抽屉 → 抓取 → 关闭抽屉 → 跨房间导航 → 放置** | F2/F3均出现；起终房间随机；Object6种；Container2种 | 24 | 测最基础的新场景跨房长程迁移 |
| **T8** | F2/F3 跨房间 | H05/H06；D06/D07；O10–O15 | 房间 A 打开全新 Door → 取出物体 → 关闭 Door → 导航到房间 B → 打开全新 Drawer → 放入物体 → 关闭 Drawer | **打开门 → 抓取 → 关闭门 → 跨房间导航 → 打开抽屉 → 放置 → 关闭抽屉** | Door/Drawer实例随机；F2/F3布局均衡；物体6种 | 24 | 测跨房间 Door + Drawer 新组合 |
| **T9** | F2/F3，多房间 | D05–D07；H05–H07；O10–O15；C04/C05 | 房间 A 从 Drawer 取 Object A → 房间 B 从 Door 资产取 Object B → 房间 C 将两个物体分别放入指定目标区域 | **打开抽屉 → 抓取 A → 关闭抽屉 → 跨房间导航 → 打开门 → 抓取 B → 关闭门 → 跨房间导航 → 放置 A → 放置 B** | 三房顺序随机；Object A/B不重复；Drawer3种；Door3种；目标容器2种 | 24 | 最终综合测试：未见场景、未见资产、长序列、多 Skill 组合 |

Frozen Test 的重点是把“继续学习”完全拿掉，只看前面 41 个任务积累出的 Skill 是否能够直接迁移到：

- **全新房型和家具布局**
- **全新可抓物体**
- **全新 Drawer / Door fixture**
- **新的 Skill 组合**
- **更长的跨房间任务链**

---

# 6. Episode / Seed 数量汇总

| 阶段 | 单任务设置 | 任务数 | 总 Episode |
| --- | --- | --- | --- |
| Single-Skill Evolution | 12 Evo + 6 Val | 35 | **630** |
| Multi-Skill Evolution | 12 Train + 6 Val | 6 | **108** |
| Frozen Test | 24 Test Seeds | 9 | **216** |
| **单个完整 Evolution 方法** |  | **50 tasks** | **954 episodes** |

其中：

- Single-Skill：35 × 18 = **630**
- Multi-Skill：6 × 18 = **108**
- Frozen Test：9 × 24 = **216**
- 总计：**954 episodes / method**

正式 Trial：

- `timeout = 1000 s`
- 最大 Code Generation / Regeneration：`10 次`

# Skill Evolution Benchmark — Task Setup

## 1. 总体任务设置

Benchmark 共包含 **50 个任务**，分为三个阶段：

| 阶段 | 任务数 | Skill Library | 场景 |
| --- | --- | --- | --- |
| Single-Skill Evolution | **35** | 持续更新 | F1-A / F1-B |
| Multi-Skill Evolution | **6** | 持续更新 | F1-A / F1-B |
| Frozen Test | **9** | **冻结，不再更新** | F2-A / F2-B / F3-A / F3-B |
| **总计** | **50** |  |  |

任务设置的重点如下：

- **Single-Skill 阶段**只学习一个明确 Skill。除 Navigation 外，所有任务都在**单工作台**内完成，不引入跨工作台移动或其他 Skill 组合。
- Single-Skill 共覆盖 **20 个 Pick & Place、6 个 Prismatic、6 个 Door、3 个 Navigation**。
- 每个 Single-Skill Task 固定交互资产和 Asset Path，通过 seed 随机位置、朝向、初始开度和光照等条件。
- **Multi-Skill 阶段**使用前面已经积累的 Skill，在单工作台、同房多工作台和跨房间任务中进行组合。
- 完成 35 + 6 个 Evolution Task 后，**冻结 Skill Library**，再进入 F2/F3 的 9 个最终测试。
- Frozen Test 使用新房型、新布局和新资产，测试已经积累 Skill 的迁移和组合能力。

> Single-Skill 表中的 Asset Path 优先采用你 CSV 中已经填写的原始路径。对于 CSV 空缺但同名资产已在其他任务中出现的情况，复用已有 path；当前材料中完全没有提供的 path 明确标为“待补”，不做猜测。
> 

---

# 2. Stage 1：35 个 Single-Skill Evolution Tasks

每个 Single-Skill Task 计划使用：

- **12 Evolution seeds**
- **6 Validation seeds**
- 即每任务 **12 Evo + 6 Val**

## 2.1 Pick & Place ×20

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P1** | Pick & Place | 单工作台 | 盘子，香蕉 | 从桌面抓香蕉 → 放到盘子上 | `/root/kitchen/model_plate/root/kitchen/model_Banana_A_69323` | 12 Evo + 6 Val |
| **P2** | Pick & Place | 单工作台 | 盘子，苹果 | 从桌面抓苹果 → 放到盘子上 | `/root/kitchen/model_plate/root/kitchen/model_apple_003_69323` | 12 Evo + 6 Val |
| **P3** | Pick & Place | 单工作台 | 桌面架，碗A | 从桌面抓碗A → 放到桌面架上 | `/root/kitchen/model_WoodenBowl_69323/root/kitchen/model_table1` | 12 Evo + 6 Val |
| **P4** | Pick & Place | 单工作台 | 桌面架，牛奶盒 | 从桌面抓牛奶盒 → 放到桌面架上 | `/root/kitchen/model_drink092/root/kitchen/model_table1` | 12 Evo + 6 Val |
| **P5** | Pick & Place | 单工作台 | 开放篮，可乐 | 从桌面抓可乐 → 放入开放篮 | `/root/kitchen/model_drink064/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P6** | Pick & Place | 单工作台 | 开放篮，饼干盒 | 从桌面抓饼干盒 → 放入开放篮 | `/root/kitchen/model_snack032/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P7** | Pick & Place | 单工作台 | 开放单层柜，马克杯 | 从桌面抓马克杯 → 放进开放单层柜 | `/root/kitchen/model_sliding_door_2/root/kitchen/model_Cup_B0CYL5PSR3_Orange_69323` | 12 Evo + 6 Val |
| **P8** | Pick & Place | 单工作台 | 开放单层柜，芬达 | 从桌面抓芬达 → 放进开放单层柜 | `/root/kitchen/model_drink016/root/kitchen/model_sliding_door_2` | 12 Evo + 6 Val |
| **P9** | Pick & Place | 单工作台 | 开放抽屉，红牛 | 从桌面抓红牛 → 放入已经打开的抽屉 | `/root/kitchen/model_drawer/root/kitchen/model_drink065` | 12 Evo + 6 Val |
| **P10** | Pick & Place | 单工作台 | 开放抽屉，碗B | 从桌面抓碗B → 放入已经打开的抽屉 | `/root/kitchen/model_drawer/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323` | 12 Evo + 6 Val |
| **P11** | Pick & Place | 单工作台 | 盘子，苹果 | 从盘子抓苹果 → 放到桌面上 | `/root/kitchen/model_plate/root/kitchen/model_apple_003_69323` | 12 Evo + 6 Val |
| **P12** | Pick & Place | 单工作台 | 盘子，香蕉 | 从盘子抓香蕉 → 放到桌面上 | `/root/kitchen/model_plate/root/kitchen/model_Banana_A_69323` | 12 Evo + 6 Val |
| **P13** | Pick & Place | 单工作台 | 桌面架，可乐 | 从桌面架抓可乐 → 放到桌面上 | `/root/kitchen/model_table1/root/kitchen/model_drink064` | 12 Evo + 6 Val |
| **P14** | Pick & Place | 单工作台 | 桌面架，饼干盒 | 从桌面架抓饼干盒 → 放到桌面上 | `/root/kitchen/model_snack032/root/kitchen/model_table1` | 12 Evo + 6 Val |
| **P15** | Pick & Place | 单工作台 | 开放篮，芬达 | 从开放篮抓芬达 → 放到桌面上 | `/root/kitchen/model_drink016/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P16** | Pick & Place | 单工作台 | 开放篮，碗B | 从开放篮抓碗B → 放到桌面上 | `/root/kitchen/model_WoodenBowl_69323/root/kitchen/model_pinkstoragebox` | 12 Evo + 6 Val |
| **P17** | Pick & Place | 单工作台 | 开放单层柜，牛奶盒 | 从开放单层柜抓牛奶盒 → 放到桌面上 | `/root/kitchen/model_drink092/root/kitchen/model_Kitchencabinet` | 12 Evo + 6 Val |
| **P18** | Pick & Place | 单工作台 | 开放单层柜，红牛 | 从开放单层柜抓红牛 → 放到桌面上 | `/root/kitchen/model_drink065/root/kitchen/model_sliding_door_2` | 12 Evo + 6 Val |
| **P19** | Pick & Place | 单工作台 | 开放抽屉，马克杯 | 从已经打开的抽屉抓马克杯 → 放到桌面上 | `/root/kitchen/model_drawer/root/kitchen/model_Cup_B0CNJP2KZF_GreenOrange_69323` | 12 Evo + 6 Val |
| **P20** | Pick & Place | 单工作台 | 开放抽屉，碗A | 从已经打开的抽屉抓碗A → 放到桌面上 | `/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/root/kitchen/model_drawer` | 12 Evo + 6 Val |

## 2.2 Prismatic ×6

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P21** | Prismatic Open | 单工作台 | 抽屉A | 从关闭状态开始 → 抓住抽屉A把手 → 向外拉开抽屉 | `/root/kitchen/model_drawer` | 12 Evo + 6 Val |
| **P22** | Prismatic Open | 单工作台 | 抽屉B | 从关闭状态开始 → 抓住抽屉B把手 → 向外拉开抽屉 | `/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm` | 12 Evo + 6 Val |
| **P23** | Prismatic Open | 单工作台 | 空气炸锅A | 从关闭状态开始 → 抓住空气炸锅抽拉篮把手 → 向外拉开抽拉篮 | `/root/kitchen/model_airfryer001` | 12 Evo + 6 Val |
| **P24** | Prismatic Close | 单工作台 | 抽屉A | 从打开状态开始 → 接触抽屉A把手/前面板 → 向内推至关闭 | `/root/kitchen/model_drawer` | 12 Evo + 6 Val |
| **P25** | Prismatic Close | 单工作台 | 抽屉B | 从打开状态开始 → 接触抽屉B把手/前面板 → 向内推至关闭 | `/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm` | 12 Evo + 6 Val |
| **P26** | Prismatic Close | 单工作台 | 空气炸锅A | 从打开状态开始 → 接触空气炸锅抽拉篮 → 向内推回至关闭 | `/root/kitchen/model_airfryer001/E_basket_2` | 12 Evo + 6 Val |

## 2.3 Door ×6

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P27** | Door Open | 单工作台 | 单门柜A | 从关闭状态开始 → 抓住单门柜A把手 → 沿铰链弧线打开柜门 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P28** | Door Open | 单工作台 | 单门柜B | 从关闭状态开始 → 抓住单门柜B把手 → 沿铰链弧线打开柜门 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P29** | Door Open | 单工作台 | 微波炉A | 从关闭状态开始 → 抓住微波炉A把手 → 沿铰链弧线打开微波炉门 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P30** | Door Close | 单工作台 | 单门柜A | 从打开状态开始 → 接触/抓住单门柜A柜门 → 沿铰链弧线推回至关闭 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P31** | Door Close | 单工作台 | 单门柜B | 从打开状态开始 → 接触/抓住单门柜B柜门 → 沿铰链弧线推回至关闭 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| **P32** | Door Close | 单工作台 | 微波炉A | 从打开状态开始 → 接触/抓住微波炉A门 → 沿铰链弧线推回至关闭 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |

## 2.4 Navigation ×3

| 任务 ID | 使用 Skill | 场景类型 | 交互物体 | 任务 | 资产 Path | 计划 Seed 数量 |
| --- | --- | --- | --- | --- | --- | --- |
| **P41** | Navigation | 厨房 | 空气炸锅A | 导航至空气炸锅A所在工作台前 | `/root/kitchen/model_airfryer001` | 12 Evo + 6 Val |
| **P42** | Navigation | 厨房 | 苹果 | 导航至客厅 → 到达苹果所在工作台前 | `/root/kitchen/model_apple_003_69323` | 12 Evo + 6 Val |
| **P43** | Navigation | 厨房  | 餐桌 | 随机房间起点 → 导航至厨房 → 到达餐桌前 | **待补（源 CSV 未填写）** | 12 Evo + 6 Val |
| P44 |  | 客厅  | 茶几 | 导航到客厅茶几开着的抽屉的旁边 |  |  |
| P45 |  | 卧室  |  | 导航到开着的柜门旁边 | /root/second_room/model_OLDERDALEN_bedside_table_grey_green_pine_47x43cm_1_ |  |
| P46 |  | 客厅→厨房  |  | 导航到厨房的餐桌的开着的棕褐色小柜子前面 | /root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm |  |
| P47 |  | 卧室→厨房  |  | 从卧室导航到厨房的餐桌的苹果面前 |  |  |
| P48 |  | 厨房→客厅  |  | 从厨房导航到客厅的茶几的粉色碗面前 |  |  |
| P49 |  | 厨房→卧室  |  | 从厨房导航到卧室的书桌前 |  |  |
| P50 |  | 客厅→卧室 |  | 从客厅导航到卧室的床旁边 |  |  |

### Single-Skill 数量汇总

| Skill Family | 任务数 |
| --- | --- |
| Pick & Place | 20 |
| Prismatic Open / Close | 6 |
| Door Open / Close | 6 |
| Navigation | 3 |
| **合计** | **35** |

Single-Skill 阶段的关键约束是：**每个任务只让 Agent 解决一种 Skill 本身的问题。**

例如 Pick & Place 中容器始终预先保持开放；Drawer/Door 任务不再额外加入取物或放物；Navigation 任务只要求到达目标区域。这样可以把执行失败直接归因到正在演化的那个 Skill，而不是其他子任务。

---

# 3. Seed Randomization

Single-Skill 的任务模板和 Asset Path 固定，seed 只改变执行条件：

| 随机项 | 设置 |
| --- | --- |
| 小物体位置 | 工作面 6 区；区内 X/Y ±3 cm |
| 小物体朝向 | 0° / 90° / 180° / 270°，每档 ±10° |
| Drawer / Door 位置 | 左 / 中 / 右；区内 X/Y ±3 cm |
| Drawer / Door 朝向 | -15° / 0° / +15° |
| 光照 | 0.8× / 1.0× / 1.2× |
| Open 初始开度 | 0–5% |
| Close 初始开度 | 35% / 60% / 85% |
| Navigation 起点 | 任务允许区域内随机 |
| Navigation 起始朝向 | 0° / 90° / 180° / 270°，每档 ±10° |

> 桌高跟随真实桌子资产，不单独随机；**Seed 不随机资产型号**。
> 

---

# 4. Stage 2：6 个 Multi-Skill Evolution Tasks

Stage 2 仍然只使用 **F1-A / F1-B**。任务设置沿用原来的 6-task 版本，分为：**单工作区 ×2、单房间多工作台 ×2、跨房间 ×2**。

## 4.1 单工作区连续调用

| ID | 房型 / 布局 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Episode 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C1** | F1-A / F1-B，单工作台 | D01–D04；O01–O09；C01–C03 | 打开抽屉 → 抓出物体 → 关闭抽屉 → 将物体放入旁边托盘 | **打开抽屉 → 抓取 → 关闭抽屉 → 放置** | Drawer随机4种；物体随机9种；容器随机3种；位置6区；灯光3种 | 12 train + 6 val | 学习 Drawer 与 Pick & Place 的连续调用 |
| **C2** | F1-A / F1-B，单工作台 | H01–H04；O01–O09；C01–C03 | 打开门 → 抓出物体 → 关闭门 → 将物体放入旁边托盘 | **打开门 → 抓取 → 关闭门 → 放置** | Door随机4种；物体9种；容器3种；位置随机；灯光3种 | 12 + 6 | 学习 Door 与 Pick & Place 的连续调用 |

## 4.2 单房间、多工作台

| ID | 房型 / 布局 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Episode 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C3** | F1-A / F1-B，同一房间两工作台 | D01–D04；O01–O09；C01–C03 | 工作台 A 打开抽屉 → 抓出物体 → 关闭抽屉 → 移动至工作台 B → 放入托盘 | **打开抽屉 → 抓取 → 关闭抽屉 → 工作台间移动 → 放置** | 两工作台固定位置；Drawer4种；Object9种；Container3种；小资产位置随机 | 12 + 6 | 培养切换工作区后的 Skill 连贯性 |
| **C4** | F1-A / F1-B，同一房间两工作台 | H01–H04；D01–D04；O01–O09 | 工作台 A 打开 Door → 抓取物体 → 关闭 Door → 移动至工作台 B → 打开 Drawer → 放入物体 → 关闭 Drawer | **打开门 → 抓取 → 关闭门 → 工作台间移动 → 打开抽屉 → 放置 → 关闭抽屉** | Door4种；Drawer4种；Object9种；左右工作台分配随机；灯光3种 | 12 + 6 | 学习两种 articulated Skill 的串联 |

## 4.3 跨房间

| ID | 房型 / 布局 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Episode 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C5** | F1-A / F1-B，多房间 | H01–H04；O01–O09；C01–C03 | 房间 A 打开 Door → 抓出物体 → 关闭 Door → 导航到房间 B → 将物体放入托盘 | **打开门 → 抓取 → 关闭门 → 跨房间导航 → 放置** | 起始房间/目标房间随机；Door4种；Object9种；Container3种；小资产位置随机 | 12 + 6 | 学习 Manipulation → Navigation → Manipulation |
| **C6** | F1-A / F1-B，多房间 | D01–D04；H01–H04；O01–O09 | 房间 A 打开 Drawer → 取出物体 → 关闭 Drawer → 导航到房间 B → 打开 Door → 放入物体 → 关闭 Door | **打开抽屉 → 抓取 → 关闭抽屉 → 跨房间导航 → 打开门 → 放置 → 关闭门** | 起终房间随机；Drawer4种；Door4种；Object9种；位置随机；灯光3种 | 12 + 6 | 演化阶段最复杂任务，学习跨房间多 Skill 长序列 |

这 6 个任务的重点不是再增加新的 primitive，而是检查前面学到的 Skill 能不能**连续调用、跨工作区复用、跨房间组合**。

---

# 5. Stage 3：9 个 Frozen Test Tasks

完成 C6 后：

> **FREEZE SKILL LIBRARY**
> 

测试阶段不允许新增或修改 Skill。所有测试只使用 F2-A、F2-B、F3-A、F3-B，以及 Evolution 阶段未出现的新资产。

每个 Frozen Test：

- **24 Test Seeds**
- F2-A：6
- F2-B：6
- F3-A：6
- F3-B：6

## 5.1 T1–T3：新场景中的基础 Skill 迁移

| ID | 测试房型 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Test Seeds | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **T1** | F2-A/F2-B/F3-A/F3-B | 新物体 O10–O12；新容器 C04 | 从新房型中的工作台抓取全新物体，并放入全新开放容器 | **抓取并放置** | 每个 Layout 6 seed；物体3种；6位置；4朝向；灯光3种 | **24** | 测 Pick & Place 在 scene-disjoint + object-disjoint 条件下的迁移 |
| **T2** | F2-A/F2-B/F3-A/F3-B | 新抽屉 D05；新物体 O10/O11；C04 | 打开全新 Drawer → 抓出物体 → 关闭 Drawer → 放入容器 | **打开抽屉 → 抓取 → 关闭抽屉 → 放置** | 每 Layout 6 seed；Drawer位置3种；物体2种；灯光3种 | **24** | 测 Drawer Skill 对全新 fixture 的泛化 |
| **T3** | F2-A/F2-B/F3-A/F3-B | 新 Door H05；新物体 O12/O13；C05 | 打开全新 Door → 抓出物体 → 关闭 Door → 放入容器 | **打开门 → 抓取 → 关闭门 → 放置** | 每 Layout 6 seed；Door位置3种；物体2种；灯光3种 | **24** | 测 Door Skill 对全新 fixture 的泛化 |

## 5.2 T4–T6：新场景中的多工作台组合

| ID | 测试房型 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Test Seeds | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **T4** | F2/F3，单房间两工作台 | O10–O15；D06 | 工作台 A 抓起物体 → 移动至工作台 B → 打开全新 Drawer → 放入物体 → 关闭 Drawer | **抓取 → 工作台间移动 → 打开抽屉 → 放置 → 关闭抽屉** | F2/F3四 Layout 均分；Object6种；Drawer位置3种 | 24 | 测新场景下 PickPlace 与 Drawer 的重新组合 |
| **T5** | F2/F3，单房间两工作台 | H06；O10–O15；C04/C05 | 工作台 A 打开全新 Door → 取物 → 关闭 Door → 移动至工作台 B → 放入开放容器 | **打开门 → 抓取 → 关闭门 → 工作台间移动 → 放置** | Door位置3种；Object6种；Container2种；四 Layout 均分 | 24 | 测 Door Skill 与工作区切换能力 |
| **T6** | F2/F3，单房间两工作台 | D07；H07；O10–O15 | 工作台 A 打开全新 Drawer → 取物 → 关闭 → 工作台 B 打开全新 Door → 放入 → 关闭 | **打开抽屉 → 抓取 → 关闭抽屉 → 工作台间移动 → 打开门 → 放置 → 关闭门** | Drawer/Door均全新；Object6种；四 Layout 均分 | 24 | 测两种未见 articulated fixture 的 Skill composition |

## 5.3 T7–T9：新房型跨房间长程测试

| ID | 测试房型 | 使用资产 | 完整任务 | Skill 调用链 | 随机化设置 | Test Seeds | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **T7** | F2/F3 跨房间 | D05/D06；O10–O15；C04/C05 | 房间 A 打开全新 Drawer → 抓出物体 → 关闭 Drawer → 导航到房间 B → 放入开放容器 | **打开抽屉 → 抓取 → 关闭抽屉 → 跨房间导航 → 放置** | F2/F3均出现；起终房间随机；Object6种；Container2种 | 24 | 测最基础的新场景跨房长程迁移 |
| **T8** | F2/F3 跨房间 | H05/H06；D06/D07；O10–O15 | 房间 A 打开全新 Door → 取出物体 → 关闭 Door → 导航到房间 B → 打开全新 Drawer → 放入物体 → 关闭 Drawer | **打开门 → 抓取 → 关闭门 → 跨房间导航 → 打开抽屉 → 放置 → 关闭抽屉** | Door/Drawer实例随机；F2/F3布局均衡；物体6种 | 24 | 测跨房间 Door + Drawer 新组合 |
| **T9** | F2/F3，多房间 | D05–D07；H05–H07；O10–O15；C04/C05 | 房间 A 从 Drawer 取 Object A → 房间 B 从 Door 资产取 Object B → 房间 C 将两个物体分别放入指定目标区域 | **打开抽屉 → 抓取 A → 关闭抽屉 → 跨房间导航 → 打开门 → 抓取 B → 关闭门 → 跨房间导航 → 放置 A → 放置 B** | 三房顺序随机；Object A/B不重复；Drawer3种；Door3种；目标容器2种 | 24 | 最终综合测试：未见场景、未见资产、长序列、多 Skill 组合 |

Frozen Test 的重点是把“继续学习”完全拿掉，只看前面 41 个任务积累出的 Skill 是否能够直接迁移到：

- **全新房型和家具布局**
- **全新可抓物体**
- **全新 Drawer / Door fixture**
- **新的 Skill 组合**
- **更长的跨房间任务链**

---

# 6. Episode / Seed 数量汇总

| 阶段 | 单任务设置 | 任务数 | 总 Episode |
| --- | --- | --- | --- |
| Single-Skill Evolution | 12 Evo + 6 Val | 35 | **630** |
| Multi-Skill Evolution | 12 Train + 6 Val | 6 | **108** |
| Frozen Test | 24 Test Seeds | 9 | **216** |
| **单个完整 Evolution 方法** |  | **50 tasks** | **954 episodes** |

其中：

- Single-Skill：35 × 18 = **630**
- Multi-Skill：6 × 18 = **108**
- Frozen Test：9 × 24 = **216**
- 总计：**954 episodes / method**

正式 Trial：

- `timeout = 1000 s`
- 最大 Code Generation / Regeneration：`10 次`