# 被动门／抽屉：保留编辑姿态，不自动回位

适用：需要机器人或鼠标推动的门、抽屉；不适用于自由抓取物或需要自动闭合的机构。
本流程只修改指定任务层，不修改 extwin 共享源资产，不自动提交 Git。

## 当前用户指定的手感标准（优先于下方历史方案）

用户于 2026-09-24 指定任务 40 的微波炉门和空气炸锅抽篮为后续参照。
机器可读参数保存在 `configs/passive_interaction_standard.json`。

**任务 40 冰箱上门的最终尺寸适配值：damping=10、maxForce=60、stiffness=0。**
下表是小型参照机构，不应将 maxForce=5 原样套到大门上。冰箱上门运行时质量约 35.90 kg，
微波炉门约 3.64 kg；要匹配按质量施力的鼠标拖动，还需匹配阻尼力矩容量和实际停止距离。
2026-09-24 同样的 -80 N·m、0.2 秒关闭脉冲测试，撤力后余动：
原 damping=20/maxForce=5 约 71.87°；10/30 约 20.52°；10/50 约 4.17°；
10/60 约 1.49°，最后一组在撤力后 0.3 秒以内停稳。采用 10/60，保留用户初始视觉姿态，
不加回位弹簧、不改质量／碰撞几何、不改其他资产。
后续以“可推动、短余动、无回弹”为验收标准，不以数值复制作为完成标准。
保存后新进程验收：短推停在约 86.22405°、完整关闭停在 0°，各两轮 Stop/Play、
每轮 15 秒，均通过初始开度保持、撤力后稳定及零刚度检查。
日志位于 `/tmp/fridge3840.9zNbQR/final_tuning_acceptance.log` 和 `final_tuning_close.log`。
用户确认上述手感合适后，任务 38 上门同步为相同配置（10/60/0、禁用重力、
刚体角阻尼 0.05、原始铰链坐标和 0–100° 限位、屏蔽 JointState）。
任务 38 上门自动关门节点单独禁用并清空其控制逻辑；保留整个冰箱图 inactive。
保留任务 38 原始门姿态，不复制任务 40 的开门角度，不修改下门。

| 类型 | 参照 | Drive | 刚度 | 阻尼 | 目标速度 | maxForce |
| --- | --- | --- | --- | --- | --- | --- |
| 门 | microwave004 的 E_door_1 | angular / acceleration | 0 | 10 | 0 | 5 |
| 抽屉／抽篮 | airfryer002 的 E_basket_3 | linear / acceleration | 0 | 10 | 0 | inf |

门刚体 angularDamping=0.05，抽篮刚体 linearDamping=0，与参照一致。
此处 Drive 只用于速度阻尼，不提供位置弹簧：目标位置不产生恢复力，因为 stiffness=0。
**默认不再采用“删除所有 Drive，仅用刚体阻尼 2”的历史方案**，用户反馈它过于灵活。
空气炸锅旋钮 stiffness=2，不属于此标准；不修改两个参照资产。

冰箱上门沿用禁用重力、禁用／清空关门图、原始限位和当前视觉姿态，只替换为以上角阻尼配置。
不恢复固定开度 JointState，不改下门。不同门质量、惯量和把手力臂不同，数值一致不保证手感完全一致，
因此把此配置作为默认起点，必须比较同输入响应，并由用户确认 GUI 手感。
后续接到指定资产时先读此节和 JSON，再按下方诊断／验收步骤执行；不得批量套到旋钮、自由抓取物或所有家具。

任务 40 上门采用参照配置后的对照记录：相同 -5 N·m、0.2 秒关闭力矩，旧刚体阻尼方案
从 93.43° 移到 71.31°，新配置只移到 93.34°。该输入未达到测试原定的“至少移动 5°”
条件，因而不能用它验收大幅推拉；改用 -20 N·m、0.2 秒，门可转到 77.94°，
撤力后迅速停稳而不回初始开度。不要为通过测试而降低用户指定的参照阻尼。
日志：`/tmp/fridge3840.9zNbQR/reference_acceptance.log`（小输入对照）、
`/tmp/fridge3840.9zNbQR/reference_strong.log`（较大输入验收）。

## 现有 single-skill 实现依据

- `scripts/optimize_single_skill_tasks.py::_author_optimization`：底座 kinematic，活动件 dynamic，活动件禁用重力；仅保留目标关节。
- 同文件 `_joint_position`：用两个刚体和关节局部坐标系计算相对开度，不能用世界 yaw 代替。
- 同文件 `_author_initial_joint_states`：重定位关节锚点／零位，初始位置与速度为 0，同时平移上下限。
- `scripts/build_single_skill_seeds.py::_apply_rebased_joint_pose` 和 `_sample_joint_states`：按关节轴设置刚体姿态，同步关节坐标系、限位与初始状态。
- `assets/optimized_sinle_skill_tasks_small/Task_36_close_doorA1/scene.usda` 可见活动件 disableGravity、angular stiffness=0、JointState 和 localRot0 覆盖。

这是一套离线姿态准备流程，不是“以后在 GUI 随意旋转任意子网格都能自动修复”的机制。

## 每次必须先做的诊断

1. 确认实际打开文件、编辑层、是否保存；记录文件哈希与备份。加载完整引用后的 stage，不仅搜索顶层 USDA。
   **先看用户正在运行的 GUI 进程日志。** 新 headless 进程读到的磁盘参数不能代表旧 GUI 的内存层／图节点状态。若磁盘禁用脚本而 GUI 仍输出脚本日志，先处理运行态差异，不能继续调整关节去抵消脚本。
2. 确认用户编辑的 Prim 是关节 body1 对应的刚体。只旋转门板 mesh 不等于设置物理门的初始姿态；旋转整个柜子也不等于开门。
3. 列出 body0/body1、关节类型、轴、两端局部位置／旋转、限位、Drive、JointState、祖先 articulation，以及活动 ScriptNode。
4. 检查角度是否超限、旋转是否绕铰链轴。转动关节的两端锚点应重合；滑动关节允许沿滑动轴分离，但不应存在横向错位。
5. 检查非均匀／负缩放、倾斜铰链、初始速度、重叠碰撞和多个约束控制同一刚体。不能把它们统称为“自动关门”。

只读审计（使用安装 Isaac Sim 的 Python）：

```bash
python scripts/audit_passive_joints.py assets/frozen_tasks/Task_40_apple_beverages_fridge.usda --asset /root/kitchen/model_fridge_1
```

输出 `PASSIVE_JOINT_AUDIT` JSON。该工具不播放、不修复、不保存。
其中 anchor_distance 对滑动关节不代表错误，需要再分解轴向／横向距离；工具不是完整的约束有效性检查器。

## 按诊断修复，不盲目套参数

- 自动回位：禁用已确认负责闭合的脚本／图，stiffness=0、targetVelocity=0，保留适当 damping。只改刚度但保留写回刚度的图无效。
- 对“拖到哪停到哪”的纯被动门，优先移除对应 DriveAPI，屏蔽不需要的 JointState，使用刚体角阻尼而非目标角度驱动；保留原始合法铰链坐标系和限位。stiffness=0 的 drive 理论上不提供位置弹簧，但移除 drive 可以直接排除该控制路径。JointState 是初始化状态，不能仅凭它存在就断定它产生回位力。
- 底座固定、门可推：底座 kinematic；活动刚体 dynamic，目标关节 enabled。不靠禁用关节或锁死活动件假装解决。
- 与 small 行为对齐时，门／抽屉可禁用重力；这改变重力响应，不能用于自由抓取物。
- 合法的现有姿态、锚点对齐且无 articulation 初始状态覆盖时，不必强制改零位。
- 若采用 small 的“当前姿态为零位”方式：先算原开度 q，再重定位局部关节框架，设置 JointState position=0、velocity=0，并将限位改为 `[原下限-q, 原上限-q]`。不能只写 state=0，不能重定位零位却不改限位。
- 超限、错误轴、锚点大幅错位必须先确认用户意图。现有 helper 会扩展范围包含 0，不能不加检查直接对未知资产调用；也不能用重新锚定掩盖错误的视觉编辑。
- 门在 GUI 中再次编辑后，要重新审计；涉及 articulation／JointState 时重新同步初始状态。不要每帧写姿态来保持开度，那会妨碍物理交互。
- 保留容器内腔和有效碰撞，不因为关节问题改成整体凸包。

## 验收与证据

1. 重新加载保存后的任务，断言目标 Prim 存在；不要对空 stage 测试。
2. 记录 Play 前、第一物理步、约 1 秒、至少 10 秒的实际关节开度与锚点误差，并确认物理时间确实推进。不能只凭 app.update 次数断言模拟时长。
3. 分别测试用户原姿态、至少两个合法开度；门和抽屉分别检查角度／位移。
4. 加一次外力或实际拖动，松手后验证不主动回位，确保不是因仿真未运行或刚体被锁死而“保持”。
5. Stop 后再 Play，以及保存、关闭、重开再 Play。必要时使用与用户一致的 GPU／CPU 和 GUI 设置。
6. 检查 ScriptNode、关节错位、无效 transform、CUDA 错误；记录未覆盖的环境条件。
7. 对比修改范围：仅指定任务、指定资产；世界视觉姿态及有效开合范围不被意外改变。

## 2026-09-24：frozen 38 / 40 当前结论

已在前一轮禁用冰箱 ActionGraph、将两门 stiffness 设为 0。磁盘复查仍生效。
此前 headless 360 次 app.update 测试中，38 的 45°/60°、40 的约 93.43°保持，但这不是完整 GUI 拖动／保存重开验收。
用户随后报告重新编辑仍闭合；目前磁盘门姿态与此前相同，尚缺实际编辑 Prim、编辑层和触发步骤，不能断言根因已经查明。
与 small 的差异包括未采用禁用重力及统一零位／JointState 准备流程；差异本身不证明它就是本次回位原因。

### 用户确认上门刚体后的处理

用户确认目标为任务 40 的 `/root/kitchen/model_fridge_1/E_door_1`。
仅该门增加 disableGravity，angular damping=2、stiffness=0、targetVelocity=0；
按现有约 93.42817° 姿态重设 localRot0、JointState=0，并将关节限位平移为
[-93.42817°, 6.5718293°]，对应原来的物理 0–100°。未改视觉矩阵、下门或共享资产。

固定步长 1/120 秒、1200 步的 headless PhysX 检查：

- 修改前磁盘版本的 93.42817° 同样保持，故没有复现用户 GUI 中回位的根因。
- 修改保存后重新加载，先保持 93.42817°；第 1–2 秒施加 -1 N·m 的 Z 向力矩，
  门转到约 92.54581°，撤力后在约 92.51901° 停稳至第 10 秒，证明并未锁死。
- 在 session 中重新编辑到 45°，不用再次重设关节零位，10 秒后仍为约 45.00001°。

日志与备份：`/tmp/fridge3840.9zNbQR/`。这些是固定步长 headless 检查，不等于
用户 GUI 拖动流程的完全复现。重新打开场景时应丢弃旧内存层，避免旧窗口保存覆盖修复。

### 后续纠正：验收必须覆盖大幅关闭后松手

用户反馈小幅力矩测试通过仍不能代表 GUI 关闭后无回弹。因此任务 40 上门改为纯被动结构：
移除上门关节的 DriveAPI 和 JointStateAPI、阻断 state 属性，drive maxForce=0，
恢复资产原始 localRot0 与 0–100° 限位；保留 disableGravity，设置刚体 angularDamping=2。
不修改视觉姿态。此配置不以任务初始开度为驱动目标。
今后的测试需要覆盖明显关小、撤力、稳定等待，不能用小角度变化代替完整验收。

本次重新加载后的固定步长验证记录：
- 关闭测试：约 93.43° → 0.04°，第 3 秒撤力，至第 10 秒保持关闭。
- 中间位置测试：短暂 -1 N·m 力矩后约 86.62° 停稳，第 4–10 秒保持，没有返回 93.43°。
- 较大中途关闭：-5 N·m 施加 0.2 秒后撤力，约 74.98° → 62.26° → 54.50° → 45.77°，
  运动随阻尼衰减，没有反向回位。该配置有物理惯性，不代表松手瞬间速度强制归零。
- 运行时上门关节 appliedSchemas=[]，确实无 DriveAPI 或 JointStateAPI；铰链本身仍是 RevoluteJoint。

### 查到实际 GUI 的回位脚本仍在运行

2026-09-24 再次收到 GUI 自动闭合反馈后，检查仍在运行的 Isaac Sim PID 25847 的日志：
`/home/lyt/.nvidia-omniverse/logs/Kit/Isaac-Sim Full/5.0/kit_20260924_175905.log`。
该进程 10:19:20 UTC 打开／转入任务 40，11:03:04 UTC（北京时间 19:03:04）仍反复输出：
`yaw=0.03 deg -> damping=1.00, stiffness=10.00`。
这直接证明旧 GUI 运行态仍执行关门脚本，和磁盘禁用图、零刚度配置不一致；
此前只测试新进程而未核对现有 GUI 运行态，是验收遗漏。

修复防护：任务 40 的冰箱图保持 inactive，tick/up/down 各自也 inactive，
up/down 的任务层脚本覆盖为无副作用 compute，禁用外部脚本路径。共享 extwin 不变。
旧进程必须完全退出后新开，不仅 Stop/Play；不能用旧内存场景覆盖新文件。
如果有未保存布局，先另存备份而非覆盖修复文件。不得擅自终止用户进程。

最终新进程验收开启 ScriptNode opt_in，用 timeline Play 和真实 physics-step 回调计时，
连续两轮 Stop/Play，每轮 900 步／15 秒：前 3 秒保持 93.42817°，
3–3.2 秒施加关闭力矩，随后在 71.30852° 停稳并保持至 15 秒。
每步检查 stiffness 仍为 0，无旧 yaw 脚本输出；两轮均 ACCEPTANCE_PASS。
日志：`/tmp/fridge3840.9zNbQR/timeline_acceptance.log`。
这验证了新加载文件，未代替用户旧 GUI 进程的退出／重新启动操作。
