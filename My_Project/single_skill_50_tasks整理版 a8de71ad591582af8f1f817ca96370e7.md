# single_skill_50_tasks整理版

# 50 个单 Skill 任务设计

## 1. 任务结构总览

场景路径简写：

- `K = /root/kitchen`
- `S = /root/second_room`
- `L = /root/living_room`

| 任务组 | Task ID | 数量 | Skill 类型 | 任务形式 |
| --- | --- | --- | --- | --- |
| Independent Pick & Place | 01–10 | 10 | Pick-Place | 抓取并放置；交互物体与目标位置独立随机 |
| Correlated Pick & Place | 11–20 | 10 | Pick-Place | 抓取并放置；物体与目标关联随机，二者随家具/目标一起移动 |
| Open Prismatic | 21–25 | 5 | Drawer / Prismatic Open | 拉开抽屉、床头柜抽屉或空气炸锅篮 |
| Close Prismatic | 26–30 | 5 | Drawer / Prismatic Close | 推回抽屉、床头柜抽屉或空气炸锅篮 |
| Open Revolute | 31–35 | 5 | Door Open | 打开柜门或微波炉门 |
| Close Revolute | 36–40 | 5 | Door Close | 关闭柜门或微波炉门 |
| Navigation | 41–50 | 10 | Navigation | 导航至指定物体、家具或交互区域 |
| **总计** | **01–50** | **50** | — | — |

### 1.1 成对场景实例

以下任务属于“**同一技能 + 同一交互对象/目标 + 不同场景实例**”，主要区别是家具 root 位姿或非均匀缩放：

| Task Pair | 关系 |
| --- | --- |
| (01, 12) | banana → plate |
| (02, 11) | apple → plate |
| (10, 20) | pink bowl → opened drawer；任务本身相同，仅随机化协议不同 |
| (21, 22) | drawer A open |
| (23, 24) | drawer B open |
| (26, 27) | drawer A close |
| (28, 29) | drawer B close |
| (31, 32) | door A open |
| (33, 34) | door B open |
| (36, 37) | door A close |
| (38, 39) | door B close |

其中 Task 32 / 34 / 37 / 39 等实例包含约 `1.33 × 1.09 × 1.04` 一类的非均匀缩放。

---

# 2. Pick & Place

## 2.1 Independent Pick & Place（Task 01–10）

该组中，**交互物体与目标位置独立随机化**。

| ID | Task Name | Instruction | Object | Target | Success Criterion |
| --- | --- | --- | --- | --- | --- |
| 01 | `banana_plate` | Pick up the banana and place it on the plate. | `K/model_Banana_A_69323/E_Object002_2` | `K/model_plate/E_body_92` | 香蕉质心位于盘子开口容器内，且左右夹爪均已脱离 |
| 02 | `apple_plate` | Pick up the apple and place it on the plate. | `K/model_apple_003_69323/E_apple_001_apple_001_2` | `K/model_plate/E_body_92` | 苹果质心位于盘子开口容器内，且左右夹爪均已脱离 |
| 03 | `bowlA_shelf` | Pick up the wooden bowl and place it on the shelf. | `K/model_WoodenBowl_69323/E_Kitchen_ADTIR_Balanda_Bowl001_2` | `K/model_table1/E_Component70_1` | 物体落在台面 footprint 内，底面贴合，速度约为 0，且夹爪脱离 |
| 04 | `milk_shelf` | Pick up the milk carton and place it on the shelf. | `K/model_drink092/E_milk_1` | `K/model_table1/E_Component70_1` | 同 Task 03 |
| 05 | `coke_opened_basket` | Pick up the coke can and put it into the pink storage box. | `K/model_drink064/E_Component81_1` | `K/model_pinkstoragebox/E_body_7` | 物体位于开口盒内部，且夹爪脱离 |
| 06 | `biscuit_opeded_basket` | Pick up the biscuit box and put it into the pink storage box. | `K/model_snack032/E_snack_1` | `K/model_pinkstoragebox/E_body_7` | 同 Task 05 |
| 07 | `cup_opened_cabinet` | Put the orange cup into the open cabinet. | `K/model_Cup_B0CYL5PSR3_Orange_69323/E_Cup_B0CYL5PSR3_Orange001_2` | `K/model_sliding_door_2/E_body_1` | 物体位于柜体内部，且低于柜顶；成功判定需设置 `z` 上界 |
| 08 | `fender_opened_cabinet` | Put the drink can into the open cabinet. | `K/model_drink016/E_fanta_ca_1` | `K/model_sliding_door_2/E_body_1` | 同 Task 07 |
| 09 | `redbull_opened_drawer` | Put the energy drink can into the open drawer. | `K/model_drink065/E_Component151_1` | `K/model_drawer/E_drawer_59` | 物体位于已打开抽屉盒内部，且夹爪脱离 |
| 10 | `bowl_B_opened_drawer` | Put the pink bowl into the open drawer. | `K/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/E_Bowl_...001_2` | `K/model_drawer/E_drawer_59` | 同 Task 09 |

### 备注

当前物体语义主要根据任务名和资产内部组件名判断，例如：

- `E_fanta_ca_1` → Fanta
- `E_milk_1` → Milk
- `E_snack_1` → Biscuit
- `drink064` → Coke
- `drink065` → Red Bull

后续建议统一渲染 contact sheet 做一次人工核对，尤其确认 `drink064` 与 `drink065` 的真实外观和语义。

---

## 2.2 Correlated Pick & Place（Task 11–20）

该组中，**交互物体与目标采用关联随机化**。物体会随其所属家具或目标区域一起移动。

| ID | Task Name | Instruction | Object | Target | Success Criterion |
| --- | --- | --- | --- | --- | --- |
| 11 | `apple_plate` | Pick up the apple and place it on the plate. | `K/model_apple_003_69323/...001_2` | `K/model_plate/E_body_92` | 同 Task 02 |
| 12 | `banana_plate` | Pick up the banana and place it on the plate. | `K/model_Banana_A_69323/E_Object002_2` | `K/model_plate/E_body_92` | 同 Task 01 |
| 13 | `coke_shelf` | Pick up the coke can and place it on the shelf. | `K/model_drink064/E_Component81_1` | `K/model_table1/E_Component70_1` | 同 Task 03，采用几何落面判定 |
| 14 | `biscuit_shelf` | Pick up the biscuit box and place it on the shelf. | `K/model_snack032/E_snack_1` | `K/model_table1/E_Component70_1` | 同 Task 13 |
| 15 | `fender_opened_basket` | Put the fanta can into the pink storage box. | `K/model_drink016/E_fanta_ca_1` | `K/model_pinkstoragebox/E_body_7` | 同 Task 05 |
| 16 | `bowl_basket` | Put the wooden bowl into the pink storage box. | `K/model_WoodenBowl_69323/E_Kitchen_..._2` | `K/model_pinkstoragebox/E_body_7` | 同 Task 05 |
| 17 | `milk_opened_cabinet` | Put the milk carton into the open cabinet. | `K/model_drink092/E_milk_1` | `K/model_sliding_door_2/E_body_1` | 同 Task 07 |
| 18 | `redbull_opened_cabinet` | Put the energy drink can into the open cabinet. | `K/model_drink065/E_Component151_1` | `K/model_sliding_door_2/E_body_1` | 同 Task 07 |
| 19 | `cup_opened_drawer` | Put the cup into the open drawer. | `K/model_Cup_B0CNJP2KZF_GreenOrange_69323/..._2` | `K/model_drawer/E_drawer_59` | 同 Task 09 |
| 20 | `bowl_opened_drawer` | Put the pink bowl into the open drawer. | `K/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/..._2` | `K/model_drawer/E_drawer_59` | 同 Task 10；与 Task 10 为同题，不同随机化协议 |

---

# 3. Prismatic Joint Manipulation

## 3.1 Open Prismatic（Task 21–25）

| ID | Task Name | Instruction | Movable Part | Success Criterion |
| --- | --- | --- | --- | --- |
| 21 | `open_drawerA1` | Pull open the top drawer of the chest of drawers. | `K/model_drawer/E_drawer_59` | 相对 reset 位姿，抽屉本体位移达到阈值；总行程约 0.20 m，建议阈值 `≥ 0.10 m` |
| 22 | `open_drawerA2` | Pull open the top drawer of the chest of drawers. | 同 Task 21 | 同 Task 21；另一场景实例 |
| 23 | `open_drawerB1` | Pull open the drawer of the white bedside table. | `S/model_GULLABERG.../E_drawer_4` | 相对 reset 位姿，位移达到阈值；总行程约 0.305 m，建议阈值 `≥ 0.15 m` |
| 24 | `open_drawerB2` | Pull open the drawer of the white bedside table. | 同 Task 23 | 同 Task 23；另一场景实例，包含缩放 |
| 25 | `open_airfryerA` | Pull open the air fryer basket. | `K/model_airfryer001/E_basket_2` | 相对 reset 位姿，篮子位移达到阈值；总行程约 0.20 m，建议阈值 `≥ 0.10 m` |

---

## 3.2 Close Prismatic（Task 26–30）

关闭任务的 reset 状态为**预先打开**，成功标准相对于关节“关闭位”。

| ID | Task Name | Instruction | Movable Part | Success Criterion |
| --- | --- | --- | --- | --- |
| 26 | `close_drawerA1` | Push the top drawer of the chest of drawers closed. | `K/model_drawer/E_drawer_59` | 与关闭位姿距离 `≤ 0.03 m`；reset 为打开约 `0.35–0.85` 行程 |
| 27 | `close_drawerA2` | Push the top drawer of the chest of drawers closed. | 同 Task 26 | 同 Task 26；另一场景实例 |
| 28 | `close_drawerB1` | Push the drawer of the white bedside table closed. | `S/model_GULLABERG.../E_drawer_4` | 与关闭位姿距离 `≤ 0.03 m`；总行程约 0.30 m |
| 29 | `close_drawerB2` | Push the drawer of the white bedside table closed. | 同 Task 28 | 同 Task 28；另一场景实例 |
| 30 | `close_airfryerA` | Push the air fryer basket closed. | `K/model_airfryer001/E_basket_2` | 与关闭位姿距离 `≤ 0.03 m`；总行程约 0.20 m |

> 注：Task 26/27 的关闭位按当前任务配置定义为该 seed 下对应关节的关闭侧限位。
> 

---

# 4. Revolute Joint Manipulation

## 4.1 Open Revolute（Task 31–35）

| ID | Task Name | Instruction | Movable Part | Success Criterion |
| --- | --- | --- | --- | --- |
| 31 | `open_doorA1` | Pull open the door of the grey-green bedside table. | `S/model_OLDERDALEN.../E_door_7` | 门质点相对 reset 位移达到阈值；总行程约 90°，门宽约 0.4 m，建议位移 `≥ 0.20 m`，约对应 30° |
| 32 | `open_doorA2` | Pull open the door of the grey-green bedside table. | 同 Task 31 | 同 Task 31；另一场景实例 |
| 33 | `open_doorB1` | Pull open the door of the brown bedside table. | `K/model_MUSKEN.../E_door_7` | 同 Task 31 |
| 34 | `open_doorB2` | Pull open the door of the brown bedside table. | 同 Task 33 | 同 Task 33；另一场景实例，包含缩放 |
| 35 | `open_microwaveA` | Open the microwave door. | `K/model_microwave_3/E_door_10` | 门位移达到阈值；总行程约 110°，建议位移 `≥ 0.15 m`，约对应 25° |

---

## 4.2 Close Revolute（Task 36–40）

关闭任务的 reset 状态为**预先打开**。

| ID | Task Name | Instruction | Movable Part | Success Criterion |
| --- | --- | --- | --- | --- |
| 36 | `close_doorA1` | Push the door of the grey-green bedside table closed. | `S/model_OLDERDALEN.../E_door_7` | 回到关闭位 `≤ 10°`，或门质点与关闭位距离小于对应阈值 |
| 37 | `close_doorA2` | Push the door of the grey-green bedside table closed. | 同 Task 36 | 同 Task 36；另一场景实例 |
| 38 | `close_doorB1` | Push the door of the brown bedside table closed. | `K/model_MUSKEN.../E_door_7` | 同 Task 36；注意 Door B 的关闭侧位于 lower limit |
| 39 | `close_doorB2` | Push the door of the brown bedside table closed. | 同 Task 38 | 同 Task 38；另一场景实例 |
| 40 | `close_microwaveA` | Push the microwave door closed. | `K/model_microwave_3/E_door_10` | 回到关闭位 `≤ 10°`；门总行程约 110° |

---

# 5. Navigation（Task 41–50）

Navigation 任务只考察移动底盘导航能力，不包含抓取、开关门等后续操作。

统一成功形式：

> **底盘进入目标附近指定半径 `R` 内，并满足朝向目标的要求。**
> 

| ID | Task Name | Instruction | Navigation Target | Default Start → Target | Success Criterion |
| --- | --- | --- | --- | --- | --- |
| 41 | `nav2_microwave` | Navigate to the microwave. | `K/model_microwave_3` | 4.5 m | 距目标 `≤ R` 且朝向目标 |
| 42 | `nav2_apple` | Navigate to the apple. | `K/model_apple_003_69323`，位于厨房另一侧 | 3.5 m | 同上 |
| 43 | `nav2_dining_table_with_drawer` | Navigate to the drawer on the dining table. | `K/model_drawer` | 4.4 m | 同上 |
| 44 | `nav2_apple_in_drawer` | **Instruction 待确认** | 当前目标 prim 为 `K/model_drawer`；现有苹果实际位于 `L` 区，距起点约 5.4 m，并不在抽屉内 | 2.0 m | 同上 |
| 45 | `nav2_opened_drawer` | Navigate to the opened drawer. | `S/model_OLDERDALEN...`，门/抽屉处于打开状态 | 3.5 m | 同上 |
| 46 | `nav2_opened_door` | Navigate to the opened cabinet door. | `K/model_MUSKEN...` | 4.1 m | 同上 |
| 47 | `nav2_apple_dining_table` | Navigate to the apple on the dining table. | `K/model_apple_003_69323`，另一实例 | 8.0 m | 同上 |
| 48 | `nav2_pink_bowl_livingroom` | Navigate to the pink bowl in the living room. | `K/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323` | 7.0 m | 同上 |
| 49 | `nav2_task_bedroom_` | Navigate to the table in the bedroom. | `S/model_table_2` | 7.5 m | 同上 |
| 50 | `nav2_bed_bedroom` | Navigate to the bed in the bedroom. | `S/model_bed` | 9.6 m | 同上 |

---

# 6. 当前需要后续确认的项目

1. **Task 44**
    - Task 名称是 `nav2_apple_in_drawer`；
    - 当前 target prim 却是 `K/model_drawer`；
    - 文件记录显示苹果实际位于 living room 区域，并不在抽屉内；
    - 因此 Instruction、目标 prim 与场景实际状态需要统一。
2. **资产语义**
    - `drink064` / `drink065` 等饮料资产建议通过渲染图再次人工确认；
    - 避免任务自然语言和实际物体外观不一致。
3. **命名统一**
    - `fender_opened_cabinet` / `fender_opened_basket` 中的 `fender` 从内部组件名判断实际更像 `fanta`；
    - `biscuit_opeded_basket` 中 `opeded` 疑似为 `opened`；
    - `nav2_task_bedroom_` 任务名可后续统一重命名。

---

# 7. 数量统计

| Skill | 数量 |
| --- | --- |
| Pick & Place | 20 |
| Open Prismatic | 5 |
| Close Prismatic | 5 |
| Open Revolute | 5 |
| Close Revolute | 5 |
| Navigation | 10 |
| **Total** | **50** |

其中：

- Manipulation：40 个
- Navigation：10 个
- 总计：50 个单 Skill 任务