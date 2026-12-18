# 单技能修订与组合进度复测

2026-12-18，规则版本 `stable-state-2026-12-18`。本页是该次验收的存档，现行规则请查正式规范。[原审计](#before-revision)保留修改前的观察。[逐 seed 复核](../../../main_results/single_skill_audit_20261218/revised_seeds.csv)和[仿真摘录](../../../main_results/single_skill_audit_20261218/revised_probes.txt)对应本次检查。[正式规则](../../benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)和[任务清单](../../benchmark/TASK_CATALOG.md)已同步。

## 结论与适用范围

24 项单技能各 48 个 seed，共 1,152 项。逐项检查 YAML 分区、场景哈希、目标路径、初态几何和成功回调，在静态初态保持完整稳定时间后仍无一项直接成功。实测 576 个开关初态与清单开度偏差均小于 0.00006° 或 0.001 mm。10 项组合任务加载全部 480 个 seed，在基础场景和各任务的 1、9 号 seed 运行受控状态回调。10 项 CPU 回归通过。已验证分区检查拒绝把开发 seed 1 当作评测 seed。

对 21 项含动态刚体的任务逐 seed 运行独立 PhysX 无操作仿真，共 1,008 场，每场 240 步，步长 1/120 秒。读取物理刚体变换，对比起点、第 1 秒和第 2 秒。第 1 秒到第 2 秒的端点位移按输出精度均为 0 mm，旋转读数小于 0.09°。端点比较无法排除中途小幅振动。01、07、13 的 144 场没有启用的动态刚体，做静态检查。以上检查没有运行机器人策略。另用真实 Lift2 仿真场景做下述抽测。

## 初态改动

只按初态规则和实际几何筛选。47 个 seed 的 USD 内容发生改变，开发 10、验证 11、留出 26。其他 1,105 个入口内容未变，清单元数据已更新。新场景沿用原 seed 编号和分区，拒绝不合格样本后重新采样，相关物体布局和光照可能随之变化。05、11、16、17 的正式 YAML 改用 `seeds_clearance_v2`。原目录和历史成绩保留。13 补登记茶几抽屉，重建核实 48 个 USD 均未变。

| 任务 | 原因 | 发生改变的 seed |
|---|---|---|
| 05 | 抽屉起点超过 2 cm | 1、15、18、24、26、33、35、36 |
| 11 | 抽屉起点超过 2 cm | 1、9、17、23、28、34、35、37、38、45 |
| 16 | 杯子距顶板边缘或抽屉内壁过近 | 1、3、8、12、17、20、21、25、29、39、40、41、42、43、44、46、47 |
| 17 | 炸篮起点超过 2 cm | 8、11、12、16、19、22、26、36、43、44、47、48 |

16 的第一轮只检查顶板，重新采样的 seed 1 出现杯子穿入左壁，2 秒内移动 79.66 mm、倾转约 45°。原 seed 20 的杯子水平投影也越过左侧内壁。最终在抽屉坐标系按网格顶点检查顶板前沿、左右内壁和前板。48 场中四个方向的最小余量依次为 20.06、25.81、78.27、57.05 mm。2 cm 是给夹取留出的几何余量，不能保证所有机械臂姿势都可达。

开门从 0–8° 内采样，开抽屉或炸篮的有效初态为 0–2 cm。关任务从行程的 35%–85% 采样，23 为 35%–68%。原审计所谓“与反向任务不统一”包含两件事。30 个开抽屉或炸篮起点超出关好区间，现已修正。关任务另有 148/288 个起点在开、关阈值之间，仍然需要关，保留这些半开起点。门的开和关分别为 ≥60° 和 ≤10°，抽屉的开和关分别为沿开启轴 ≥12 cm 和绝对值 ≤2 cm。全部以完全关闭为基准。已验证门从 25° 到 60° 即满足开度条件，抽屉从 2.5 cm 到 12 cm 同理。

## 目标真值、碰撞与终止

- 02、14、19 的苹果或碗是自由刚体。静置前两秒水平净位移最大依次约 7.89、0.04、9.70 mm，主要运动是重力落座。原审计的大幅位移为人工干预。旧判定读的是 USD 配置位姿，现改用实时刚体。三个任务各在 seed 25 受控移动目标，读数与 PhysX 一致。导航只看水平距离与稳定状态。取物点明确设为 initial 的组合阶段保留初始地点。
- 单技能和组合最终条件均连续满足至少 0.5 秒才成功。线速度 ≤2 cm/s，角速度 ≤0.2 rad/s，15 Hz 下跨 8 个完整步间隔。程序返回后，评测适配器最多再推进 1 秒仿真，仍受正常终止及超时约束。相机预热不计入进度。同帧查询不重复计时，提前失效重新计时。23 的 seed 42 用强制布尔值验证首步、单独超时和成功同时超时，结果依次为成功、失败、成功。
- 03 的 seed 25 直接把香蕉置于盘子上方，无抓取记录，稳定后第 25 步成功。08 的 seed 26 与 15 的 seed 25 用相同场景先让物体滑出，再放稳。滑出的样本均未记成功，稳定的样本分别在第 38、36 步成功。这些是受控状态测试，不能据此判定所有历史失败都是动作问题。
- 15 的下层有可见前挡板。上层入口三个横向位置的射线抽测未发现空气墙。上层板碰撞面约 0.9915 m，杯底静置约 0.9908 m。成功要求同时位于柜内并在开放层板上。30 改用书桌面板，消除了按整件家具最高点计分带来的约 6.3 cm 高度偏差。03、08、15、26、28、29、30、34 做了投放或内部落座抽测。26、29 直接测内部承托，不能说明穿过门口的全部路径都畅通。
- 盘、箱、桌面与柜内判定使用目标局部水平包围矩形的覆盖比例和相应高度关系。04、09、16 同时排除仍在原容器中的状态。没有加入抓取、松手、接触力或运动路线限制。矩形近似在圆盘边缘和异形容器角落仍有误差。静止夹持且几何达标也允许通过。
- 组合任务以最终状态为准。已放好的物体回填本分支漏记的前序进度。带物到达直接检查底盘和对应物体是否都在目标 1 m 内。关闭初态不能凭空取得放置进度。不同物体或门的独立最终要求仍须同时满足，全部满足即 100%。终局 score 扣除已失效的最终项。

## 旧成绩与覆盖范围

汇总 Ours 20261213、ASPIRE 20261110、CAP-X 20261120 主实验中可读取的 13,667 条记录，覆盖全部 1,152 个任务与 seed 组合。含开发候选、验证和留出，尝试次数不等。留出部分 Ours 为 355/576，ASPIRE 为 375/576，CAP-X 在 25–36 中有 263 条可读取结果，其中成功 140 条。旧成绩没有按新判定重打。268 组未检出成功记录。02、14、19 各 48 个均无成功，15 留出合计 2/53，06、12、24 分别有 24、20、19 个 seed 未检出成功。难度信号用于排查，不据此删换 seed。仅靠毫米级导航偏差不能解释整项零成功。

导航仍主要变化起点、朝向和光照，六项目标各自固定。04 的碗与盒子基本同步移动，09 的罐与盒子相对距离变化也小。扩大抖动范围不等于增加房间布局、遮挡、目标实例或抓取方向的变化。本次保留原难度分布和分区，未对其他 seed 整体扩大随机范围。新旧实验比较应区分版本，尤其要单列发生变更的 26 个留出场景。

表中 success 为新初态是否已成功，historical 开头的列为原运行统计，changed 表示 USD 内容变化。opening 按 unit 读取，净空和物理位移列用 mm，空白表示不适用。物理列取同场所有动态刚体的最大值。摘录中的 DROP 末尾为瞬时几何值，PROBE 和 PASS 用于核验真实终止结果。

---

<a id="before-revision"></a>

## 修订前记录 · 单 skill 评测审计 · 2026-12-18

审计对象为当前工作区 [24 项正式清单](../../../configs/benchmark/single_skill_tasks.yaml) 和 [geometry-2026-12-18 规则](../../benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)。[逐 seed 数据](../../../main_results/single_skill_audit_20261218/seeds.csv) · [Isaac 实测摘录](../../../main_results/single_skill_audit_20261218/probes.txt)

**建议先处理动态导航目标的读数，再决定评测要衡量“到过目标状态”还是“完成并稳定保持”。** 前者存在可复现的实现偏差，后者属于评测语义选择。当前分数可以解释为首次命中几何条件的成功率。若将它解释为完成抓放、稳定停靠、关好后保持，就会高估能力。

## 1. 两类会改变判分的现象

### 动态目标在移动，导航判定仍读初始位置

02、14、19 的苹果或碗是启用物理的刚体，三个任务都将其列入 TARGETS，MOVABLE 为空。[场景绑定](../../../robolab/tasks/single_skill_tasks/common.py#L147) 把它们注册成 AssetBaseCfg。[WorldState](../../../robolab/core/world/world_state.py#L410) 对物理对象读取 root_pos_w，对 extras 通过 [USD 变换](../../../robolab/core/scenes/utils.py#L79) 读位姿。在本次 Isaac 环境中，后者跟不上 PhysX。

- 02 seed 25，预热并静置 10 步后，PhysX 根位置约为 (−0.4514, −0.3652, 0.3940) m，判定读取 (−0.4449, −0.3694, 0.4211) m。前两轴只差约 8 mm，高度不参与导航。受控平移后 PhysX 的 x 到 −0.2536 m，判定仍读 −0.4449 m。
- 14 seed 25，在 fast 模式将碗移到底盘侧方 0.65 m，下一步 PhysX 确认位置 (5.5741, −4.8466)，判定仍取 (−0.3914, −0.3984)，回调返回假。当前规则只看 XY，此时本应为真。
- 19 seed 25，fast 模式下同样移到距底盘 0.65 m，PhysX 的 XY 为 (−0.5292, −6.0985)，回调仍取 (4.6979, −0.9418)，返回假。
- 这解释了移动目标可能发生的漏判和误判。自然静置漂移的量级小得多，不能用这个实验解释 02 历史全败，也不能推算其他方法应补几分。

**修复建议**　若目标按当前位置计分，让目标通过物理刚体视图提供位姿，并检查跨 reset 恢复和导航障碍过滤。若只考查固定地点，明确采用初始锚点并固定物体。回归测试让刚体跨越 1 m 边界再移回，正反两个方向都核对。现有 [静态检查](../../../scripts/validation/check_skill_target_poses.py#L21) 用 USD 对照 USD，无法发现这个问题。

### 物体还在空中时就能得分

下表是受控反例。在真实 seed 场景预热 30 步、保持 10 步后，直接设置测试物体位姿和速度，再让 PhysX 推进一步。未改成功回调。为查看后果，另行绕过运行时冻结，调用底层环境继续步进。该分支使用环境的冻结动作处理，只用于诊断。这些样本不代表策略自然触发频率。

| 任务 | 第 11 步已记成功 | 诊断续跑 |
|---|---|---|
| 08 seed 25 | 罐底仍高于盒沿 5.48 mm，向下 0.654 m/s | 再过 8 步落在盒内，几何仍真。说明提前命中也可能对应有效结果 |
| 08 seed 26 | 罐底高于盒沿 15.48 mm，横向速度 1.70 m/s | 20 步后罐中心高度 6.61 cm，已落到地面。重新计算为假，task_completed 仍真 |
| 15 seed 25 | 杯中心仅越过柜体前沿约 2 mm，杯底仍高于中层板 | 20 步后杯中心高度 6.36 cm，已在柜外。重新计算为假，task_completed 仍真 |

[判定代码](../../../robolab/tasks/benchmark_geometry.py#L43) 明确允许仍在手中且运动的物体通过。03、08 的 tray 要求水平外接矩形覆盖至少一半，物底介于容器底下 1 cm 与上沿上 2 cm。15 的 inside 分别检查水平覆盖和高度重叠至少一半，两项刚好过线只相当于外接盒体积约四分之一重叠。04、09、16 要求原容器 tray 为假且桌面覆盖至少一半，物底可在桌顶下 6 cm 到上 2 cm。物体仅擦过有效区域就可能触发。桌面 −6 cm 是现有视觉与碰撞高度补偿，收紧前应逐资产实测静置误差。

**建议**　保留既有几何分用于历史比较，另记放手后稳定分。可先试验连续 0.5 s 满足、无夹持且低速，再用自然正例和边界反例校准。稳定窗口必须放在冻结之前，不能在冻结后重复读取同一帧。03 若确实要求 pick up，增加抬离支撑面并随手移动的证据，仅有指间相交仍不足以证明抓取。

## 2. 判定时间与终止边界

- [默认注册](../../../robolab/registrations/full_scene.py#L108) 物理步为 1/120 s，8 步一次环境更新，实测 15 Hz。[任务时限](../../../robolab/tasks/single_skill_tasks/common.py#L68) 为导航 300 s、放置 240 s、关节 180 s，对应 4500、3600、2700 次环境更新。墙钟超时另算，例如 [默认配置](../../../configs/benchmark/default.yaml) 的执行预算 300 s 与 CAP-X trial 1800 s 覆盖不同层次。报告应分开记录仿真步数、程序超时和整轮超时。
- [相机预热](../../../robolab/core/runtime/isaac_lift2.py#L1050) 默认推进 30 次环境更新，即约 2 s，然后清空计数和评测记录，物理位置保留。08 seed 25 的罐中心由 USD 的 1.02206 m 降至 1.00444 m。判定初态应保存预热后快照，不能仅看清单。
- [DoneTerm](../../../robolab/tasks/single_skill_tasks/common.py#L253) 每环境步检查 success 和 time_out。[环境](../../../robolab/core/environments/env.py#L91) 正常在首次终止时记住结果，[运行时](../../../robolab/core/runtime/isaac_lift2.py#L1276) 停止常规步进，[task_completed](../../../robolab/core/runtime/isaac_lift2.py#L4262) 优先读记录。导航可在停稳确认前结束，见[底盘逻辑](../../../robolab/core/runtime/isaac_lift2.py#L3923)。开门越过 60° 后回弹、关抽屉瞬间压到 2 cm 内再弹出的风险也来自这里，尚未量化实际发生率。
- 前两步被视为异常时，_reset_idx 在循环内执行一次父类 reset，随后同一环境仍属于 active_ids，循环后再 reset 一次。另有同一步满足成功和超时的情况，环境只存 terminated，而导航工具的提前成功要求没有 truncated。建议把异常初态、正常成功、超时、两者同帧分别设为回归用例，统一判分与工具返回的优先级。
- 在 23 seed 42 独立进程里，先确认真实开度为 60.8959°，静置 10 步不变。随后仅为测试边界，将成功项替换为常真并重设计数。第 1 步出现 episode_length_buf=0、环境 success=None、运行时 task_completed=True。强制从第 2699 步推进时，terminated、truncated、task_completed 同时为真。前者印证了异常重置后仍可能回退到旧终止信号，后者说明当前以压线成功计。此处没有自然达标的关门操作。

## 3. 指令、资产和状态逐类核对

| 任务 | 观察 | 建议 |
|---|---|---|
| 01、07、13 | 01 指向整台微波炉。07 指向整个桌上抽屉柜，13 指向客厅茶几实际拉开的 E_drawer1_22，苹果是定位线索。三者均可从侧后方进入 1 m 区域。13 的 task_manifest 未列出目标，任务文件显式指向正确抽屉 | 若只考查靠近目标，维持距离分即可。若要求可操作，加独立的正面停靠、可见性和停稳指标。07 明确是桌上的抽屉柜，13 补资产索引 |
| 02、14、19 | 02 苹果实际位于客厅茶几，14 粉碗也在茶几区域，19 苹果在餐桌。02 仅说 apple，14、19 给了房间或支撑面。14 的父资产标为 Pink，子名含 Green，不能仅靠子名判颜色 | 若考相同导航能力，02 可改为 “Navigate to the apple on the living-room coffee table.” 若保留搜索难度，应将是否提供位置线索列成任务属性 |
| 03、08 | 03 明说 pick up，现有回调没有抓取或抬升历史。盘子用外接矩形近似，盘边和矩形角部的有效支持面积可能较小。08 只要求放入，仍允许飞过盒口 | 03 可明确只考结果，或独立考抓起与放稳。08 先增加稳定观测。收集盘边、夹持悬停和空中穿越负例 |
| 04、09、16 | 144 个初态均满足原容器 tray。09 全部 48 个初态还满足 on_table，罐底 0.9724 m，桌面 0.9534 m，差 1.90 cm。当前靠原容器排除项正确拦住。04、16 静态均未满足 on_table。16 的抽屉可动 | 保留原容器排除并测试原容器移动、物体压在边缘和掉落。若要求“取出”，同时记录物体相对原容器和桌面的运动 |
| 05、07、10 | 05 要求 top drawer of the chest of drawers，05、10 的 model_drawer 只有一个可交互抽屉 E_drawer_59，位于餐桌上。07 已使用 dining table 线索 | 05 可改为 “Pull open the drawer of the small unit on the dining table.” 10 使用同一定位描述。说明是否计入无需抓把手的推拉 |
| 06、12、18、22、23、24 | 灰绿床头柜、棕色床头柜和微波炉分别成对。以固定体坐标系下相对关姿的最短夹角判断，开 ≥60°，关 ≤10°。绕非铰链轴的异常旋转也能增大夹角。specific 中有 grasp 或 all the way，但当前只看开合程度 | 保留统一角度线，另记轴向转角、非轴偏转和回弹。异常物理单列。若没有动作过程要求，弱化 specific 的强制动作 |
| 11、17、20、21 | 白床头柜抽屉和炸锅抽篮均按沿轴开度开 ≥12 cm、关绝对值 ≤2 cm。11 行程约 30.51 cm，17 为 20 cm，达到阈值时分别约 39% 和 60% 行程。20 行程约 30.03 cm | 公共阈值保持可比性，补报行程占比、剩余推拉距离和横向异常。配对资产行程差异宜记录 |
| 15 | 橙杯进入开放柜。柜有中间层板，判定覆盖整个 E_body_1。源场景中一扇门已禁用，另一扇 E_door_2_15 的唯一 Mesh 也被禁用，仍保留关节与刚体。与[资产记录 A-005](../../assets/SIM_ASSET_ISSUES.md#a-005) 相符 | 作为开放柜可以成立。明确可用的层板和有效内腔，测试前缘、侧壁和柜顶。无几何门体不宜用于开关能力评测 |

### 16 的夹取空间

对 48 个场景把杯子和抽屉柜顶板 E_part01_46 的网格顶点变换到柜体坐标系，比较杯子最后缘和顶板前缘的 Y 间隙。没有发现初态投影越过前缘。最小 0.37 mm（47），最大 57.05 mm（23）。1、3、8、17、40、41、43、44、46、47 共 10 个 seed 小于 10 mm，其中 6 个在留出集。该量描述垂直提取时的水平余量，不能直接推断手指碰撞或任务无解。建议在 47、44、3 与 23 上对比夹指扫掠体和可行抓取数。25 的实测杯中心从 1.0260 m 沉至 1.0114 m，静置后仍未成功。

## 4. Seed 分布与公平性

**没有查到零操作静态成功。** 24 个基础场景及 1,152 份 seed 入口文件的 SHA-256 与清单相符，每项都有 48 个不同入口，分区与编号一致。576 组关节开度按实际 seed 关节重建后，与清单最大绝对差小于 0.00006° 或 0.000001 m。主要风险来自初态分布和成功语义。

- [生成配置](../../../configs/benchmark/single_skill_seed_pipeline_24.json) 允许开抽屉任务从 0–2.5 cm 开始，[校验器](../../../scripts/assets/validate_single_skill_seeds.py#L401) 仍用 3 cm 排除线，正式关闭阈值为 2 cm。05、11、17 分别有 8、10、12 个初态高于 2 cm，留出共 16 个。它们仍需拉到 12 cm。若只要求起点未达标，可以保留并标为微开。若要求从关闭开始，新版本应联动生成器和校验器。
- 关任务 148/288 个初态达不到反向任务的打开线，留出 70/144。23 单独限制在 35%–68% 行程，只有 42 达到 60°。[任务注释](../../../robolab/tasks/single_skill_tasks/task_23_close_doorB1.py#L4) 仍写 35%–85%。允许半开起步合理，报告应将半开和已开分层。22 开度均值从开发 47.58° 到留出 59.01°，相差 11.43°。这是所需运动量差异，无法直接推出成功率差异。
- 导航 6 项各自的目标位置固定，主要变化为起点约 ±10 cm、朝向 ±30° 和灯光。04 碗与盒中心距离几乎固定在 2.16 cm，09 也只在 3.88–4.09 cm 间变化。48 个 seed 更能反映局部扰动鲁棒性。若要测泛化，另建跨位置、跨布局或跨实例分区，并用路径长度、可见性、关节行程和夹取空间分层抽样。
- 20 个 manifest 的 task_catalog_sha256 对应 Git 733d3a391。核对变更发现当前目录表仅为 06、12、22、23 增加 seeds_joint_frames_v2，这四项使用新哈希。未发现这 20 项实际绑定错误。建议对各任务有效配置与 USD 依赖分层记录哈希。启动时额外比对正式分区与 manifest，避免仅校验正整数和不重复就接受意外换组，见 [unified.py](../../../robolab/benchmark/unified.py#L150)。

### 每项任务的极值与分区均值

导航列为初始底盘中心到目标水平矩形的最短距离。放置列为物体与容器包围盒中心的水平距离，04、09、16 使用原容器，不代表搬运路程。关节列为相对完全关闭的开度。三组数字依次为开发、验证、留出。末列统计开任务未从已关开始、关任务未从已开开始的数量。表中数值经过四舍五入，精确值在 CSV。

| ID | 默认指令 | 范围 | 最小 / 最大 seed | 三组均值 | 未满足反向条件数 |
|---|---|---:|---:|---:|---:|
| [01](../../../robolab/tasks/single_skill_tasks/task_01_nav2_microwave.py) | Navigate to the microwave. | 3.809–4.003 m | 38 / 14 | 3.904 / 3.924 / 3.918 | — |
| [02](../../../robolab/tasks/single_skill_tasks/task_02_nav2_apple.py) | Navigate to the apple. | 3.362–3.631 m | 11 / 29 | 3.505 / 3.502 / 3.513 | — |
| [03](../../../robolab/tasks/single_skill_tasks/task_03_banana_plate.py) | Pick up the banana and place it on the plate. | 0.325–0.507 m | 48 / 3 | 0.407 / 0.426 / 0.408 | — |
| [04](../../../robolab/tasks/single_skill_tasks/task_04_bowl_basket.py) | Take the wooden bowl out of the pink storage box and put it on the table. | 0.022–0.022 m | 46 / 12 | 0.022 / 0.022 / 0.022 | — |
| [05](../../../robolab/tasks/single_skill_tasks/task_05_open_drawerA1.py) | Pull open the top drawer of the chest of drawers. | 0.00–2.42 cm | 27 / 18 | 1.11 / 1.12 / 1.13 | 1 / 3 / 4 |
| [06](../../../robolab/tasks/single_skill_tasks/task_06_open_doorA1.py) | Pull open the door of the grey-green bedside table. | 0.00–7.76 ° | 45 / 3 | 4.28 / 4.39 / 3.11 | 0 / 0 / 0 |
| [07](../../../robolab/tasks/single_skill_tasks/task_07_nav2_dining_table_with_drawer.py) | Navigate to the drawer on the dining table. | 3.915–4.131 m | 22 / 7 | 4.005 / 3.980 / 4.020 | — |
| [08](../../../robolab/tasks/single_skill_tasks/task_08_coke_opened_basket.py) | Put the coke can into the pink storage box. | 0.326–0.537 m | 15 / 32 | 0.427 / 0.433 / 0.430 | — |
| [09](../../../robolab/tasks/single_skill_tasks/task_09_fender_opened_basket.py) | Take the drink can out of the pink storage box and put it on the table. | 0.039–0.041 m | 48 / 13 | 0.039 / 0.040 / 0.040 | — |
| [10](../../../robolab/tasks/single_skill_tasks/task_10_close_drawerA1.py) | Push the drawer of the chest of drawers closed. | 7.05–16.95 cm | 2 / 38 | 12.34 / 13.30 / 12.14 | 5 / 4 / 12 |
| [11](../../../robolab/tasks/single_skill_tasks/task_11_open_drawerB1.py) | Pull open the drawer of the white bedside table. | 0.02–2.47 cm | 46 / 1 | 1.20 / 1.14 / 1.28 | 2 / 2 / 6 |
| [12](../../../robolab/tasks/single_skill_tasks/task_12_open_doorB1.py) | Pull open the door of the brown bedside table. | 0.41–7.96 ° | 18 / 30 | 4.66 / 3.29 / 4.48 | 0 / 0 / 0 |
| [13](../../../robolab/tasks/single_skill_tasks/task_13_nav2_apple_in_drawer.py) | Navigate to the open drawer with the apple in the living room. | 4.898–5.133 m | 29 / 14 | 4.987 / 5.039 / 5.018 | — |
| [14](../../../robolab/tasks/single_skill_tasks/task_14_nav2_pink_bowl_livingroom.py) | Navigate to the pink bowl in the living room. | 6.736–6.989 m | 5 / 4 | 6.865 / 6.854 / 6.850 | — |
| [15](../../../robolab/tasks/single_skill_tasks/task_15_cup_opened_cabinet.py) | Put the orange cup into the open cabinet. | 0.301–0.494 m | 33 / 35 | 0.382 / 0.400 / 0.399 | — |
| [16](../../../robolab/tasks/single_skill_tasks/task_16_cup_opened_drawer.py) | Take the cup out of the open drawer and put it on the table. | 0.004–0.129 m | 13 / 20 | 0.059 / 0.052 / 0.050 | — |
| [17](../../../robolab/tasks/single_skill_tasks/task_17_open_airfryerA.py) | Pull open the air fryer basket. | 0.04–2.45 cm | 42 / 11 | 1.32 / 1.19 / 1.12 | 3 / 3 / 6 |
| [18](../../../robolab/tasks/single_skill_tasks/task_18_open_microwaveA.py) | Open the microwave door. | 0.21–7.97 ° | 18 / 31 | 5.47 / 4.17 / 4.31 | 0 / 0 / 0 |
| [19](../../../robolab/tasks/single_skill_tasks/task_19_nav2_apple_dining_table.py) | Navigate to the apple on the dining table. | 7.703–7.928 m | 37 / 8 | 7.821 / 7.798 / 7.804 | — |
| [20](../../../robolab/tasks/single_skill_tasks/task_20_close_drawerB1.py) | Push the drawer of the white bedside table closed. | 10.55–24.48 cm | 23 / 41 | 17.02 / 18.42 / 17.59 | 4 / 2 / 4 |
| [21](../../../robolab/tasks/single_skill_tasks/task_21_close_airfryerA.py) | Push the air fryer basket closed. | 7.10–16.91 cm | 5 / 21 | 11.20 / 12.17 / 12.89 | 7 / 6 / 8 |
| [22](../../../robolab/tasks/single_skill_tasks/task_22_close_doorA1.py) | Push the door of the grey-green bedside table closed. | 32.17–76.36 ° | 5 / 32 | 47.58 / 55.77 / 59.01 | 9 / 7 / 13 |
| [23](../../../robolab/tasks/single_skill_tasks/task_23_close_doorB1.py) | Push the door of the brown bedside table closed. | 31.81–60.90 ° | 16 / 42 | 47.13 / 45.13 / 47.49 | 12 / 12 / 23 |
| [24](../../../robolab/tasks/single_skill_tasks/task_24_close_microwaveA.py) | Push the microwave door closed. | 39.21–92.51 ° | 41 / 11 | 63.98 / 64.66 / 62.69 | 6 / 4 / 10 |

## 5. 证据范围和复核方法

1. 使用工作区当时的任务定义和 [WorldState](../../../robolab/core/world/world_state.py)，按 YAML 逐一打开合成后的 USD。沿用 [目标位姿检查](../../../scripts/validation/check_skill_target_poses.py) 的 Extra 适配，将目标和物体的初始位姿从 USD 读出，以 lift2_mount_bbox 的 XY 作为底盘初始 XY。关节用每份 seed 的 joint 与任务声明的关闭端重建 [closed_reference](../../../robolab/tasks/single_skill_tasks/joint_opening.py#L40)，随后用正式 success 及其参数判定。另运行 [几何回归](../../../scripts/validation/check_benchmark_geometry.py)，6 项通过。
2. CSV 中 success 仅指静态初态，hash_ok 仅指 seed 入口。坐标及尺寸默认单位为 m，obj 为目标或被操纵物的盒中心，size 为盒角点沿世界轴的跨度，start_z 是挂载标记高度。rigid 表示 prim 有刚体 API。关节量按 unit，remaining_to_threshold 是距阈值的几何差，光照和偏航扰动取自 manifest。in_tray 是辅助检查，15 的正式回调用 inside。留空代表不适用。
3. Isaac 只抽测 02、08、14、15、16、19、23 共 8 组任务与 seed。每组独立进程、单环境、真实机器人 reset，随后静置及按需干预。[日志摘录](../../../main_results/single_skill_audit_20261218/probes.txt) 中 PROBE 依次给出步号、步长、环境记录、task_completed、当前回调值、各资产的根位置与盒中心、机器人位置。PHYS 和 MOVED 为直接读取的 PhysX 变换。EARLY 与 TIMEOUT 使用注入的回调。原始日志与一次性诊断脚本保存在本机 `/data-training/lyt/outputs/single_audit_1218_tnBv/`，包括 scan.py、access、live.py、fly.py、fast.py、joint.py。
4. 未跑全部 seed 的机器人策略或逐帧视觉识别，未对历史视频重新打分。没有用受控反例估计误判率。若切换规则，应保留旧版结果，新实验同时写入任务、seed、规则版本、首次命中步、连续满足时长、实际判定量、终止原因及最后有效帧。优先回归 08/26、15/25、14/25、19/25 和前两步异常，随后再做全量复测。
