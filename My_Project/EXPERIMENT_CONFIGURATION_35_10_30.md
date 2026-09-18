# Skill Evolution Benchmark：35 个单 Skill、10 个组合演化任务与 30 个冻结测试

## 1. 总体设置

本 benchmark 按“原子技能学习 → 已见场景中的技能组合 → 冻结迁移测试”组织。空间范围和任务链长度逐级增加：**单桌面 → 同房间跨桌面 → 跨房间**。

| 阶段 | 任务数 | 技能库状态 | 目标 |
| --- | ---: | --- | --- |
| Stage 1：Single-Skill Evolution | 35 | 持续更新 | 分别学习抓取、放置、关节操作与导航原语 |
| Stage 2：Multi-Skill Evolution | 10 | 持续更新 | 在已见场景中学习原语的串联与空间迁移 |
| Stage 3：Frozen Test | 30 | **完全冻结** | 在隔离测试场景中评估迁移与组合能力 |
| 合计 | **75** |  |  |

前两个阶段合计 **45 个演化任务**。Stage 2 的 10 个组合任务按单操作台 3 个、同房跨操作台 3 个、跨房间 4 个分配；它们是构造 skill library 的最小而完整的组合课程，不以镜像换位凑数。最终测试仍为 30 个任务，其中单操作台 5 个、跨操作台 10 个、跨房间 15 个。

单 Skill 的场景与资产严格从当前代码库 `assets/optimized_sinle_skill_tasks_small/` 选择；不修改原有 `Task_XX` 的 USD、manifest 或任务 ID。该目录现有每任务 30 个候选 seed，本协议在实验开始前为每个演化任务固定选取 **4 development、6 validation、8 evaluation** 个 seed。

## 2. 技能定义与阶段边界

| 技能 | 定义 |
| --- | --- |
| Pick | 从开放空间或容器/家具内部可靠抓起目标物体 |
| Place | 将已抓住物体稳定放入指定容器、盘或支撑面，并释放夹爪 |
| Prismatic Open / Close | 拉开或推回抽屉、空气炸锅篮等平移关节 |
| Revolute Open / Close | 打开或关闭柜门、微波炉门等旋转关节 |
| Navigation | 将移动底盘移动至指定交互区域，并满足距离与朝向条件 |

Stage 1 只要求一种原子能力。尤其是：

- **Place 任务**从桌面抓物、再放入容器或目标区域，难点主要在目标放置。
- **Pick 任务**的物体初始位于盘、架、收纳盒、柜体或已打开抽屉内，需取出后放到桌面；难点主要在遮挡、边界约束和抓取。
- 在“放入已打开抽屉/柜体”的 Place 任务中，目标容器在 reset 时已经打开；在 Pick 任务中，源容器也已经打开。因此它们不暗含开关家具技能。

Stage 2 允许更新技能库，但只能使用 Stage 1 已覆盖的原语。完成 Stage 2 后，技能库、代码、模型版本、提示词、参数、检索索引和任务/seed manifest 一并冻结；Stage 3 禁止生成、修复、推广或写回任何技能。

## 3. Stage 1：35 个 Single-Skill Evolution Tasks

### 3.1 Place ×5：桌面取物，向目标放置

| ID | 代码库任务 | 任务说明 | 主要难点 |
| --- | --- | --- | --- |
| P1 | `Task_01_banana_plate` | 从桌面抓取香蕉，放到盘子上 | 小型开放容器内的落点 |
| P2 | `Task_03_bowlA_shelf` | 从桌面抓取木碗，放到置物架上 | 支撑面 footprint 与稳定放置 |
| P3 | `Task_05_coke_opened_basket` | 从桌面抓取可乐罐，放入粉色收纳盒 | 容器边界与释放位置 |
| P4 | `Task_07_cup_opened_cabinet` | 从桌面抓取橙色杯子，放入已打开滑门柜 | 柜内空间的放置 |
| P5 | `Task_09_redbull_opened_drawer` | 从桌面抓取红牛罐，放入已打开抽屉 A | 抽屉边界内的放置 |

### 3.2 Pick ×5：从容器内取物，放到桌面

| ID | 代码库任务 | 任务说明 | 主要难点 |
| --- | --- | --- | --- |
| K1 | `Task_11_apple_plate` | 从盘中取出苹果并放到桌面 | 盘沿附近的抓取 |
| K2 | `Task_13_coke_shelf` | 从置物架取出可乐罐并放到桌面 | 架面和邻近结构约束 |
| K3 | `Task_15_fender_opened_basket` | 从粉色收纳盒取出饮料罐并放到桌面 | 容器壁遮挡 |
| K4 | `Task_17_milk_opened_cabinet` | 从已打开滑门柜取出牛奶盒并放到桌面 | 柜内可达性与姿态 |
| K5 | `Task_19_cup_opened_drawer` | 从已打开抽屉 A 取出杯子并放到桌面 | 抽屉内遮挡和窄空间抓取 |

`fender` 为代码库原有任务名；报告中可标作“饮料罐（资产语义待核）”，但任务 ID 和场景资产保持不变。

### 3.3 Prismatic Open ×5

现有 small 集中该类别包括抽屉和空气炸锅篮；二者均为平移关节，因此共同用于学习开 prismatic 技能。

| ID | 代码库任务 | 任务说明 |
| --- | --- | --- |
| DO1 | `Task_21_open_drawerA1` | 拉开厨房抽屉 A |
| DO2 | `Task_22_open_drawerA2` | 拉开厨房抽屉 A 的另一场景实例 |
| DO3 | `Task_23_open_drawerB1` | 拉开卧室白色床头柜抽屉 B |
| DO4 | `Task_24_open_drawerB2` | 拉开抽屉 B 的缩放场景实例 |
| DO5 | `Task_25_open_airfryerA` | 拉开空气炸锅抽拉篮 |

### 3.4 Prismatic Close ×5

| ID | 代码库任务 | 任务说明 |
| --- | --- | --- |
| DC1 | `Task_26_close_drawerA1` | 关闭已打开的厨房抽屉 A |
| DC2 | `Task_27_close_drawerA2` | 关闭抽屉 A 的另一场景实例 |
| DC3 | `Task_28_close_drawerB1` | 关闭已打开的卧室抽屉 B |
| DC4 | `Task_29_close_drawerB2` | 关闭抽屉 B 的缩放场景实例 |
| DC5 | `Task_30_close_airfryerA` | 推回空气炸锅抽拉篮 |

### 3.5 Revolute Open ×5

| ID | 代码库任务 | 任务说明 |
| --- | --- | --- |
| HO1 | `Task_31_open_doorA1` | 打开卧室灰绿色床头柜门 A |
| HO2 | `Task_32_open_doorA2` | 打开门 A 的另一场景实例 |
| HO3 | `Task_33_open_doorB1` | 打开厨房棕色床头柜门 B |
| HO4 | `Task_34_open_doorB2` | 打开门 B 的缩放场景实例 |
| HO5 | `Task_35_open_microwaveA` | 打开微波炉门 |

### 3.6 Revolute Close ×5

| ID | 代码库任务 | 任务说明 |
| --- | --- | --- |
| HC1 | `Task_36_close_doorA1` | 关闭已打开的卧室门 A |
| HC2 | `Task_37_close_doorA2` | 关闭门 A 的另一场景实例 |
| HC3 | `Task_38_close_doorB1` | 关闭已打开的厨房门 B |
| HC4 | `Task_39_close_doorB2` | 关闭门 B 的缩放场景实例 |
| HC5 | `Task_40_close_microwaveA` | 关闭微波炉门 |

### 3.7 Navigation ×5

五项任务覆盖厨房内近距导航、客厅目标与卧室目标；Task 44 的目标明确为厨房抽屉，历史名称不影响评测目标。

| ID | 代码库任务 | 导航目标 |
| --- | --- | --- |
| N1 | `Task_41_nav2_microwave` | 厨房微波炉 |
| N2 | `Task_42_nav2_apple` | 厨房苹果 |
| N3 | `Task_44_nav2_apple_in_drawer` | 厨房抽屉 |
| N4 | `Task_48_nav2_pink_bowl_livingroom` | 客厅粉色碗 |
| N5 | `Task_50_nav2_bed_bedroom` | 卧室床 |

## 4. Stage 2：10 个 Multi-Skill Evolution Tasks

组合任务只使用已见家具、物体、容器和房间。每项均有一个不可由其他任务替代的主要学习变量；相近任务仅在需要隔离平移/旋转关节或源端/目标端状态管理时同时保留。

### 4.1 单操作台组合 ×3

| ID | 完整任务 | 技能链 | 保留理由（唯一主变量） |
| --- | --- | --- | --- |
| C1 | 打开抽屉 A，取出物体，关闭抽屉，放入旁边收纳盒 | 开 prismatic → Pick → 关 prismatic → Place | 最短的“源端关节状态必须复原”闭环。 |
| C2 | 打开目标门柜，从台面抓取物体，放入并关门 | 开 revolute → Pick → Place → 关 revolute | 目标端旋转关节的状态管理，不与源端开门取物重复。 |
| C3 | 将两件外观相近的物体分别放入两个指定目标 | Pick A → Place A → Pick B → Place B | 不引入家具操作，单独学习多对象身份绑定、顺序记忆和重复抓放。 |

### 4.2 同房跨操作台组合 ×3

“跨操作台”指同一房间中两个不同工作台/家具操作区之间的持物底盘移动；不要求穿门或房间级导航。

| ID | 完整任务 | 技能链 | 保留理由（唯一主变量） |
| --- | --- | --- | --- |
| C4 | 在操作台 A 抓取物体，移动到操作台 B 并放入容器 | Pick → 跨操作台移动 → Place | 给跨操作台持物移动提供不混入关节操作的基线。 |
| C5 | 在 A 的抽屉中取物并关闭，移动到 B 的架面放置 | 开 prismatic → Pick → 关 prismatic → 跨操作台移动 → Place | 将源端抽屉复原与持物移动结合，并改变目标为支撑面而非容器。 |
| C6 | 在 A 的门柜取物并关闭，移动到 B 暂放；打开 B 的抽屉，重抓后放入并关闭 | 开 revolute → Pick → 关 revolute → 跨操作台移动 → 暂放 → 开 prismatic → Pick → Place → 关 prismatic | 唯一同时含源端和目标端异构关节的同房长链，用于学习状态依赖的技能编排。 |

### 4.3 跨房间组合 ×4

| ID | 完整任务 | 技能链 | 保留理由（唯一主变量） |
| --- | --- | --- | --- |
| C7 | 在房间 A 抓取物体，导航到房间 B 并放入容器 | Pick → Navigation → Place | 跨房持物导航的最小基线。 |
| C8 | 在 A 的抽屉取物并关闭，导航到 B 并放到架面 | 开 prismatic → Pick → 关 prismatic → Navigation → Place | 将平移关节源端、跨房导航和姿态稳定的架面放置结合。 |
| C9 | 在 A 抓取物体，导航到 B 暂放；在 B 的门柜中开门、重抓、放入并关门 | Pick → Navigation → 暂放 → 开 revolute → Pick → Place → 关 revolute | 唯一把跨房导航后的目标端旋转关节操作纳入课程。 |
| C10 | 从房间 A 取物并送至 C；再到房间 B 取第二件物体并送至 C 的指定位置 | Pick A → Navigation → Place A → Navigation → Pick B → Navigation → Place B | 两次独立交付、三房间路线复用与对象—目标绑定；不是单物体链的镜像扩展。 |

## 5. Stage 3：30 个 Frozen Test Tasks

测试任务在隔离的冻结测试场景中实现。测试资产、家具实例、局部布置和 seed 均不得用于 Stage 1/2；测试结果不得反向影响技能库。每个任务执行 **8 个固定 test seed**。测试按单操作台 5 项、跨操作台 10 项、跨房间 15 项安排；每项均指定一个主测变量，其他已有技能只作为完成该变量所必需的上下文。

### 5.1 单操作台冻结测试 ×5

| ID | 完整任务 | 技能链 | 保留理由（主测变量） |
| --- | --- | --- | --- |
| F1 | 新物体放入新开放容器 | Pick → Place | 新几何下的基础抓放下界。 |
| F2 | 低矮/易滚新物体放到新架面 | Pick → Place | 隔离抓取姿态、释放高度和支撑稳定性。 |
| F3 | 打开新抽屉，取物，关闭后放入容器 | 开 prismatic → Pick → 关 prismatic → Place | 未见平移关节的源端状态复原。 |
| F4 | 打开新门柜，从台面取物，放入并关门 | 开 revolute → Pick → Place → 关 revolute | 未见旋转关节的目标端状态管理。 |
| F5 | 将两件相似新物体分别放入两个指定容器 | Pick A → Place A → Pick B → Place B | 语言指代与多对象绑定，避免把单物体成功误计为组合泛化。 |

### 5.2 同房跨操作台冻结测试 ×10

| ID | 完整任务 | 技能链 | 保留理由（主测变量） |
| --- | --- | --- | --- |
| F6 | A 台取新物体，移至 B 台新容器 | Pick → 跨操作台移动 → Place | 跨操作台的基本迁移下界。 |
| F7 | A 台取新物体，移至 B 台新架面 | Pick → 跨操作台移动 → Place | 将同样移动改为远端支撑面落放，分离目标几何影响。 |
| F8 | A 台新抽屉取物并关闭，移至 B 台容器 | 开 prismatic → Pick → 关 prismatic → 跨操作台移动 → Place | 未见抽屉作为源端时的状态保持。 |
| F9 | A 台新门柜取物并关闭，移至 B 台容器 | 开 revolute → Pick → 关 revolute → 跨操作台移动 → Place | 未见门柜作为源端时的旋转关节泛化。 |
| F10 | A 台取物，在 B 台暂放后打开新抽屉、重抓、放入并关闭 | Pick → 跨操作台移动 → 暂放 → 开 prismatic → Pick → Place → 关 prismatic | 持物到达后需释放、操作目标、再抓取的目标端抽屉状态管理。 |
| F11 | A 台取物，在 B 台暂放后打开新门柜、重抓、放入并关门 | Pick → 跨操作台移动 → 暂放 → 开 revolute → Pick → Place → 关 revolute | 与 F10 对照，但隔离旋转关节的目标端操作。 |
| F12 | A 台空气炸锅篮取物并推回，移至 B 台容器 | 开 prismatic → Pick → 关 prismatic → 跨操作台移动 → Place | 非抽屉平移机构的转移，避免“prismatic=抽屉”过拟合。 |
| F13 | A 台新抽屉取物并关闭，移至 B 台暂放；打开新门柜、重抓、放入并关闭 | 开 prismatic → Pick → 关 prismatic → 跨操作台移动 → 暂放 → 开 revolute → Pick → Place → 关 revolute | 未见异构源端—目标端关节的完整编排。 |
| F14 | 从 A 台与 B 台依次各取一件相似物体，分别送入指定目标 | Pick A → Move → Place A → Pick B → Move → Place B | 两次交付中的跨台对象—目标绑定与路线回访。 |
| F15 | 从 A 台深容器取物，移至 B 台窄开口容器放置 | Pick → 跨操作台移动 → Place | 在空间迁移中同时考察遮挡抓取与精确放置几何。 |

### 5.3 跨房间冻结测试 ×15

| ID | 完整任务 | 技能链 | 保留理由（主测变量） |
| --- | --- | --- | --- |
| F16 | 房间 A 取新物体，导航到 B，放入容器 | Pick → Navigation → Place | 跨房持物导航的基本下界。 |
| F17 | 房间 A 取易倾倒新物体，导航到 B，放到架面 | Pick → Navigation → Place | 分离运输期间的姿态/稳定保持与最终支撑面放置。 |
| F18 | A 的新抽屉取物并关闭，导航到 B 放入容器 | 开 prismatic → Pick → 关 prismatic → Navigation → Place | 未见抽屉作为跨房源端的迁移。 |
| F19 | A 的新门柜取物并关闭，导航到 B 放入容器 | 开 revolute → Pick → 关 revolute → Navigation → Place | 未见门柜作为跨房源端的迁移。 |
| F20 | A 取物，到 B 暂放后打开新抽屉、重抓、放入并关闭 | Pick → Navigation → 暂放 → 开 prismatic → Pick → Place → 关 prismatic | 跨房目标端抽屉的可执行状态重排。 |
| F21 | A 取物，到 B 暂放后打开新门柜、重抓、放入并关门 | Pick → Navigation → 暂放 → 开 revolute → Pick → Place → 关 revolute | 与 F20 对照，隔离跨房目标端旋转关节。 |
| F22 | A 新抽屉取物并关闭，导航到 B 暂放；在新门柜中开门、重抓、放入并关闭 | 开 prismatic → Pick → 关 prismatic → Navigation → 暂放 → 开 revolute → Pick → Place → 关 revolute | 跨房 Drawer → Door 的异构状态链。 |
| F23 | A 新门柜取物并关闭，导航到 B 暂放；打开新抽屉、重抓、放入并关闭 | 开 revolute → Pick → 关 revolute → Navigation → 暂放 → 开 prismatic → Pick → Place → 关 prismatic | 跨房 Door → Drawer 的反向状态链。 |
| F24 | A 新空气炸锅篮取物并推回，导航到 B 放入容器 | 开 prismatic → Pick → 关 prismatic → Navigation → Place | 非抽屉平移机构与跨房运输的联合泛化。 |
| F25 | A 取物，穿过中间房导航到 C 放入容器 | Pick → 两段 Navigation → Place | 多段路线规划，而非仅端点导航。 |
| F26 | A 取竖直放置的新杯子，导航到 B 并保持朝向放到指定架面 | Pick → Navigation → orientation-preserving Place | 跨房任务的核心变量变为运输姿态约束，而非家具操作。 |
| F27 | A 取物送到 B 的临时托盘；再返回 A 取第二件物体，送到 B 的第二目标 | Pick A → Navigation → Place A → Navigation → Pick B → Navigation → Place B | 回访起点后的路线记忆、任务进度保持和两次独立交付。 |
| F28 | A 取支撑物并送至 B；再到 C 取载荷，返回 B 放到该支撑物上 | Pick support → Navigation → Place support → Navigation → Pick payload → Navigation → relational Place | 三房间的前置条件与空间关系放置；支撑物必须先到位，不能退化为两次独立交付。 |
| F29 | A 抽屉取物 A 并关闭，导航到 B 门柜取物 B 并关闭；分别送至 C 的指定目标 | 开 prismatic → Pick A → 关 prismatic → Navigation → 开 revolute → Pick B → 关 revolute → Navigation → Place A/B | 唯一双物体、双关节源端、多房间的长链整合测试。 |
| F30 | A 取物送至 C；再导航到 B 取第二件物体并送至 C 的另一目标 | Pick A → Navigation → Place A → Navigation → Pick B → Navigation → Place B | “共同终点、不同来源”的交付排序；与 F28 的前置支撑—关系放置结构不同。 |

## 6. Seed、episode 与随机化协议

| 阶段 | 每任务 seed 划分 | 任务数 | Episode 总数 | 是否可更新技能库 |
| --- | --- | ---: | ---: | --- |
| Stage 1：Single Skill | 4 dev + 6 val + 8 eval | 35 | 630 | 仅 dev/val |
| Stage 2：Multi Skill | 4 dev + 6 val + 8 eval | 10 | 180 | 仅 dev/val |
| Stage 3：Frozen Test | 8 test | 30 | 240 | 否 |
| 每个完整方法 |  | **75** | **1,080** |  |

Stage 1/2 的 development seed 用于提出候选技能或修复；validation seed 仅用于基于汇总表现决定是否推广；evaluation seed 只用于报告。所有 seed 在方法运行前确定并记录 hash。最终测试不含 development 或 validation，也不按任何“多布局”拆分。

对现有 small 单 Skill 场景，沿用既有随机化机制：物体/家具的 XY 与 yaw 扰动、开关任务的初始关节状态、导航起点和朝向，以及光照强度和色温。新增组合与测试场景使用相同类别的随机化，但每个 seed 必须通过物理 smoke test 和任务级 success checker。

## 7. 执行流程

1. **冻结任务协议。** 生成并保存 35 个单 Skill、10 个组合、30 个测试任务的场景/manifest/seed hash；确认 Task 44 的 success checker 指向厨房抽屉；将原“第二房间”统一命名为卧室。
2. **Stage 1 演化。** 按 P1–P5、K1–K5、DO1–DO5、DC1–DC5、HO1–HO5、HC1–HC5、N1–N5 执行。只用 4 个 dev seed 进行技能形成与诊断，用 6 个 val seed 决定 promotion；8 个 eval seed 只记录成绩。
3. **Stage 2 演化。** 按 C1–C10 执行相同的 dev → val → promotion → eval 流程。允许复用、组合或改进已学技能，但不允许访问 F1–F30 的任何场景、seed、资产或结果。
4. **全量冻结。** C10 evaluation 结束后，对 skill library 和运行配置创建不可变快照。冻结后不得根据 F1–F30 结果生成代码、调整参数或选择更优运行。
5. **Stage 3 测试。** 按 F1–F30，在每任务 8 个独立 reset 的 test seed 上直接运行冻结快照。允许正常的运行时感知与已冻结的技能调用，不允许持久化任何测试反馈。
6. **重复与统计。** 每个方法至少用 3 个 Agent/LLM 随机种子独立重复，所有方法使用同一场景 seed。报告任务等权 macro success rate、各空间级别 success rate、子目标成功率、平均时长/动作数/调用成本及 95% bootstrap 置信区间。

## 8. 成功标准与报告

- **Pick/Place：** 物体必须位于正确目标区域或支撑面内、稳定且夹爪已释放；容器外、掉落或碰撞后弹出的物体不计成功。
- **开/关关节：** 按关节位置或门体相对关闭位姿判定。现有 small 协议中，关闭阈值为 prismatic 距关闭位不超过 0.03 m、revolute 不超过 10°；打开阈值按相应资产行程定义。
- **Navigation：** 底盘需进入目标交互区域并满足朝向要求；跨房间任务还须保持必要的持物状态并完成后续所有子目标。
- **组合任务：** 只有所有有序子目标均完成才记为 episode success。须额外记录开关失败、抓取失败、放置失败、导航失败、状态丢失与恢复失败等类别。

主指标是 Success@1。最终总分采用 F1–F30 的任务等权 macro average；同时分别报告单操作台（F1–F5）、跨操作台（F6–F15）和跨房间（F16–F30）分数，避免较长或 seed 更多的任务主导结果。

每次实验应保存：场景和 seed hash、每次 promotion 的前后技能库快照、episode 轨迹与子目标状态、成功标签、耗时和调用成本、失败视频/关键帧，以及 Stage 3 前的冻结证明。现有 small 场景的静态/物理验证只说明场景可用，不可替代实际 Agent rollout 的任务成功评测。
