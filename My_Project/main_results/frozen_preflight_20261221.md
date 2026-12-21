# Frozen 35–64 测试前检查 · 2026-12-21

> 本文保留修复前的检查记录。修复后 720 个实例的检查结果见 [Frozen 任务与验证](../docs/benchmark/FROZEN_TASKS.md#验证范围)。

**修复前暂不能正式评测。** 按每项 24 个随机 seed 计算，30 项需要 720 个任务与 seed 组合。当前项目中可供评测加载的组合为 **0/720**。未生成新 seed，未启动 Isaac 或策略测试。下表的复核点是建议，尚未成为评分规则。

## 检查范围和结果

- 逐项比对[任务清单](../docs/benchmark/TASK_CATALOG.md#最终-frozen30-项)和优化目录。30 条中文指令齐全，进度栏全部为 `-`。30 个目录各只有一份 `scene.usda`，没有随机场景、seed 清单或验证报告。
- 搜索项目内任务代码和配置，并检查 [单技能任务表](../configs/benchmark/single_skill_tasks.yaml)和[组合任务表](../configs/benchmark/combo_tasks.yaml)。正式表及缩减版只覆盖 24 个单技能和 10 个组合任务。没有找到 Frozen 的可执行指令、计分阶段、依赖关系、成功回调或 seed 生成配置。[正式评测规范](../docs/benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#最终评测协议)也明确排除 Frozen。外部输出目录中名称含 `frozen_evo` 的两次 24 seed 实验只包含 task_11、task_12、task_15。
- 使用 OpenUSD 逐一加载 30 个优化场景，均无 USD 组合错误，均有机器人起点 `/root/lift2_mount_bbox`。清单中 178 处路径均可解析，含 27 个启用的关节，均绑定到启用的运动学基座与动态部件。其余 151 处路径在自身或子树中能找到启用的碰撞体。路径可解析不保证物品身份、碰撞几何或可操作性正确。
- 通过项目的 [关节位姿计算函数](../scripts/assets/optimize_single_skill_tasks.py#L407)检查初始姿态。**49** 冰箱下门约 110.82°，上限 100°。**52** 抽屉约 −0.03938 m，上限 −0.05000 m，超出约 10.62 mm。需复核关节坐标、限位、仿真复位后的跳变。**59** 上屉约 0.358/0.400 m，符合指令中“开着”的描述。
- 8 个基础场景没有显式 PhysicsScene，21 个使用 USD 默认重力属性，仅 47 显式设置向下重力 9.81 m/s²。12 个场景合计还有 23 个已启用但清单未单列的关节，包括旋钮及其他抽屉。生成 seed 时需核对实际物理设置和可动部件范围。这些静态差异不能直接判为仿真失败。

## 逐项检查

每行的 seed 数均指已找到的随机实例。路径数按清单逐项统计。额外关节指清单未单独列出路径的启用关节。

| 编号 | 任务 | seed | 有效路径 | 额外关节 | 基础场景重力 | 建议复核点 |
|---|---|---:|---:|---:|---|---|
| [35](../assets/optimized_frozen_tasks/Task_35_stapler_knife_basket/scene.usda) | 文具入盒 | 0/24 | 4/4 | 0 | 默认 | 两件物品都在盒内且已释放，避免只入盒一件就成功。 |
| [36](../assets/optimized_frozen_tasks/Task_36_potato_airfryer/scene.usda) | 土豆入炸锅 | 0/24 | 4/4 | 2 | 无显式物理场景 | 区分炸篮内腔和整机外框，明确是否要求推回炸篮。 |
| [37](../assets/optimized_frozen_tasks/Task_37_cup_table/scene.usda) | 杯架取杯 | 0/24 | 3/3 | 0 | 默认 | 需要验证杯子脱离杯架且受桌面支撑。 |
| [38](../assets/optimized_frozen_tasks/Task_38_open_fridge_door/scene.usda) | 开冰箱上门 | 0/24 | 3/3 | 0 | 默认 | 以冰箱上门为目标，明确是否单独给导航计分。 |
| [39](../assets/optimized_frozen_tasks/Task_39_drawer_changer/scene.usda) | 充电器入屉 | 0/24 | 4/4 | 2 | 默认 | 确认目标抽屉内腔以及是否需要关屉。 |
| [40](../assets/optimized_frozen_tasks/Task_40_apple_beverages_fridge/scene.usda) | 苹果燕麦冷藏 | 0/24 | 7/7 | 3 | 默认 | 上门初始约 93.43°，明确双物入柜和最终关门的判定范围。 |
| [41](../assets/optimized_frozen_tasks/Task_41_remote_control_plate/scene.usda) | 遥控器送茶几 | 0/24 | 4/4 | 0 | 默认 | 量化“花篮旁边”，同时检查茶几支撑。 |
| [42](../assets/optimized_frozen_tasks/Task_42_cube_drawer_table/scene.usda) | 魔方上书架 | 0/24 | 5/5 | 1 | 默认 | 确认书架有效层板范围与魔方取出条件。 |
| [43](../assets/optimized_frozen_tasks/Task_43_bread_microwave/scene.usda) | 面包入微波炉 | 0/24 | 4/4 | 1 | 默认 | 定义微波炉内腔，明确是否需要关门。 |
| [44](../assets/optimized_frozen_tasks/Task_44_2can_cabinet/scene.usda) | 罐头上二层 | 0/24 | 4/4 | 0 | 默认 | 两罐都应由第二层层板支撑，避免计入相邻层。 |
| [45](../assets/optimized_frozen_tasks/Task_45_cube_box_drawer/scene.usda) | 魔方湿巾入屉 | 0/24 | 9/9 | 0 | 默认 | 明确上下屉是否均可、两物能否分屉。 |
| [46](../assets/optimized_frozen_tasks/Task_46_apple_plate/scene.usda) | 炸锅取苹果 | 0/24 | 5/5 | 2 | 默认 | 区分离开炸篮和稳定落在绿色盘中。 |
| [47](../assets/optimized_frozen_tasks/Task_47_corn_kitchenware/scene.usda) | 玉米入锅上灶 | 0/24 | 6/6 | 0 | 显式设置 | 验证玉米先入锅，锅上灶后玉米仍在锅内。 |
| [48](../assets/optimized_frozen_tasks/Task_48_2toy_basket/scene.usda) | 双玩偶入框 | 0/24 | 5/5 | 0 | 无显式物理场景 | 两只玩偶均应进入指定的橙色框。 |
| [49](../assets/optimized_frozen_tasks/Task_49_milk_cup/scene.usda) | 取牛奶放咖啡杯 | 0/24 | 8/8 | 2 | 无显式物理场景 | 冰箱下门初始角超上限。区分咖啡机旁与杯托上。 |
| [50](../assets/optimized_frozen_tasks/Task_50_apple_pear_bowl/scene.usda) | 苹果梨入碗 | 0/24 | 4/4 | 0 | 无显式物理场景 | 清单把苹果、梨标为推定，需确认两个网格的实际身份。 |
| [51](../assets/optimized_frozen_tasks/Task_51_juice_table/scene.usda) | 果汁送书桌 | 0/24 | 4/4 | 0 | 无显式物理场景 | 量化鼠标旁的范围，检查书桌支撑和跨房间可达性。 |
| [52](../assets/optimized_frozen_tasks/Task_52_drawer_shoe_box/scene.usda) | 烛台上餐桌 | 0/24 | 5/5 | 0 | 无显式物理场景 | 抽屉滑轨初始位置超上限。确认烛台能从抽屉中取出。 |
| [53](../assets/optimized_frozen_tasks/Task_53_washer_machine_plate/scene.usda) | 洗碗机取碟 | 0/24 | 7/7 | 1 | 默认 | 区分洗碗机门和下层碗架，核对取碟空间。 |
| [54](../assets/optimized_frozen_tasks/Task_54_cup_boal_wash_machine/scene.usda) | 杯碗入洗碗机 | 0/24 | 9/9 | 0 | 默认 | 指令已改为客厅取碗，明确可计分的洗碗抽屉。 |
| [55](../assets/optimized_frozen_tasks/Task_55_clock_chair_cube/scene.usda) | 归置闹钟椅子魔方 | 0/24 | 6/6 | 3 | 默认 | 定义椅子推入深度和朝向，检查三项结果是否同时保持。 |
| [56](../assets/optimized_frozen_tasks/Task_56_trush_computer_container/scene.usda) | 丢罐合电脑收遥控 | 0/24 | 8/8 | 0 | 默认 | 确定笔记本合盖基准角，并区分垃圾桶和收纳框。 |
| [57](../assets/optimized_frozen_tasks/Task_57_apple_fridge_coke/scene.usda) | 存苹果送可乐 | 0/24 | 8/8 | 3 | 默认 | 分别记录苹果入冰箱、可乐上书桌的顺序及终态。 |
| [58](../assets/optimized_frozen_tasks/Task_58_3cup_3plate/scene.usda) | 三杯分放三盘 | 0/24 | 8/8 | 0 | 默认 | 三杯三盘应一一对应，避免同一盘重复得分。 |
| [59](../assets/optimized_frozen_tasks/Task_59_ball_basket_can/scene.usda) | 收球关屉丢双罐 | 0/24 | 8/8 | 0 | 默认 | 上屉初始约 0.358 m，检查取球、关屉、入框和两罐入桶。 |
| [60](../assets/optimized_frozen_tasks/Task_60_cup_microwave_desk/scene.usda) | 转旋钮送杯 | 0/24 | 8/8 | 0 | 默认 | 记录杯子入炉、旋钮转 90°、取杯送桌的过程和容差。 |
| [61](../assets/optimized_frozen_tasks/Task_61_detergent_brush_toy/scene.usda) | 水池旁归置三物 | 0/24 | 9/9 | 1 | 无显式物理场景 | 区分水池旁与水池内，明确三个动作的先后。 |
| [62](../assets/optimized_frozen_tasks/Task_62_apple_airfryer_plate/scene.usda) | 端苹果到茶几 | 0/24 | 6/6 | 2 | 默认 | 检查苹果先入盘，移动后苹果仍在盘中且盘在茶几上。 |
| [63](../assets/optimized_frozen_tasks/Task_63_bowl_drawer_banana/scene.usda) | 取碗盛香蕉 | 0/24 | 6/6 | 0 | 默认 | 核对第二层抽屉，确认碗先到茶几再装香蕉。 |
| [64](../assets/optimized_frozen_tasks/Task_64_cup_remote_control/scene.usda) | 挂杯收遥控 | 0/24 | 7/7 | 0 | 无显式物理场景 | 定义挂杯的支撑、释放与稳定条件，避免靠近杯架就成功。 |

## 正式测试前建议按顺序完成

1. **确定评测分区。** [统一入口](../robolab/benchmark/unified.py#L197)要求 development、validation、evaluation 三组非空且互斥。若 24 个全是最终测试 seed，需支持纯评测流程，或另配独立开发和验证集。现有 01–34 的 25–48 编号不能自动套用。
2. **接入任务和评分。** 为每项绑定指令、可动物体、目标、关节、计分阶段、先后关系、成功回调和超时。可参考[组合任务](../robolab/tasks/combo_skill_tasks/progress_recording.py#L136)，用有效完成阶段数除以计分阶段总数，要求终态阶段当前仍满足。成功另查全部必要终态同时稳定、物体已释放及必要的历史顺序。为每项测试初始未成功、部分完成、错误对象、错误顺序、终态丢失和正确完成。
3. **生成和核验 720 组实例。** 明确位置、姿态、关节、机器人起点、光照等随机化范围及联动约束，保存可复现的清单和场景。逐项核对 24 个唯一 ID、实际布局差异、[场景归属和哈希](../robolab/benchmark/seed_manifest.py#L64)、碰撞、支撑、关节限位和初始条件。
4. **验证仿真和可解性。** 逐 seed 做 Isaac 加载、复位和静置检查，排除掉落、穿模、异常漂移和初始误判。核对 25 项导航任务的起点、路线、停靠和操作可达性。用正反例验证进度与最终成功记录，保存每个 seed 的验证结果和失败原因，补齐不合格实例后再开始正式评测。
