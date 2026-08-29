# CAP-X 与 ASPIRE：面向家庭场景自进化具身 Agent Benchmark 的分析

> 本文基于目录中的两篇论文：
>
> - **CaP-X: A Framework for Benchmarking and Improving Coding Agents for Robot Manipulation**（`2603.22435v1.pdf`）
> - **ASPIRE: Agentic /Skills Discovery for Robotics**（`2607.00272v1.pdf`）
>
> 文中“论文结果”只指这两个版本报告的实验；“建议”是针对家庭场景 benchmark 的设计推论，不应当解读为论文已经验证的结论。

## 1. 先给结论

两篇工作解决的是相邻但不同的问题。

| 维度 | CaP-X | ASPIRE |
|---|---|---|
| 核心问题 | 如何系统评测、并通过推理时计算/RL 改善 Code-as-Policy agent | 如何让 coding agent 在任务之间持续积累、复用和搜索技能 |
| 主要贡献 | CaP-Gym 环境、CaP-Bench 分层 benchmark、CaP-Agent0、CaP-RL | 细粒度闭环执行引擎、开放式技能库、程序进化搜索、跨任务/跨 embodiment 迁移 |
| 自进化含义 | 主要是**单任务内**的多轮调试、候选集成和跨 trial 自动合成工具；另有模型参数 RL | 主要是**跨任务持续学习**：从失败中抽取可迁移 repair skill，写入共享库，之后的 actor 检索使用；进化搜索产生多样程序 |
| 知识形态 | 辅助 Python utility（例如坐标变换、点云处理、IK 迭代） | 带失败签名、适用条件、修复策略和可选代码片段的“失败—修复”知识 |
| 反馈 | stdout/stderr、RGB、可选视觉差分文本 | 每个 perception/planning/grasp/control primitive 的输入、输出、状态、图像/overlay、碰撞和规划日志 |
| 典型评测 | 7 个 CaP-Bench 任务；LIBERO-Pro、BEHAVIOR；100 trial/cell，零样本 Pass@1 | LIBERO-Pro、Robosuite、BEHAVIOR-1K；LIBERO-Pro Long 零样本迁移；真实机器人跨 embodiment |
| 最重要的启示 | 把抽象层级、反馈形式、交互轮数拆开，否则无法知道能力来自 agent 还是人工 API | 评测“是否越来越会做”必须有任务序列、持久库、严格 held-out 测试和学习成本，而不只是单次成功率 |

一个简洁的关系是：**CaP-X 提供了可控的“考试场”和基础代码执行接口，ASPIRE 把它扩展成了带记忆、验证和搜索的“持续学习系统”。** ASPIRE 的模拟实验明确使用 CaP-X 作为代码执行框架，因此二者的结果不能简单视为完全独立的 baseline。

---

## 2. CaP-X 做了什么

### 2.1 CaP-Gym：代码即策略的统一执行环境

CaP-Gym 基于 Gymnasium，把底层物理环境（RoboSuite、LIBERO-Pro、BEHAVIOR，也可以是真实机器人）和一个有状态的代码执行器连接起来。论文整合了 **187 个任务**。Agent 每一轮输出 Python 程序；程序在 sandbox 中执行，并可调用感知、几何和控制 primitive。一个 environment turn 对应一个完整代码程序执行，程序内部可以触发多步仿真或机器人动作。

接口大致分成三层：

1. **高层 primitive**：例如采样抓取姿态、移动到位姿、开/关夹爪等，把大量感知、几何和控制细节封装掉。
2. **低层 primitive**：直接使用 SAM3 分割、Molmo2 指点、RGB-D/相机内参、坐标变换、IK/运动规划等组件。Agent 需要自己组合这些原子能力。
3. **环境和控制服务**：感知与控制以无状态服务暴露，底层保留模拟器的真实动力学、碰撞和可达性约束。

这种设计的关键不是提供一个新的控制器，而是把“写代码—运行—观察反馈—再写代码”变成标准化、可复现的实验回路。

### 2.2 CaP-Bench：三个轴、八个 tier

CaP-Bench 在 7 个核心任务上比较 12 个闭源/开源 LLM/VLM，任务包括 Cube Lift、Cube Stack、Spill Wipe、Peg Insertion、Cube Re-stack、Two-Arm Lift、Two-Arm Handover。每个 tier 每个任务 100 次 trial。三条控制变量如下：

- **Primitive abstraction**：高层到低层；
- **Temporal interaction**：单轮一次生成，或多轮观察反馈后修复；
- **Perceptual grounding**：特权状态、噪声感知、原始图像、图像差分转文本。

| Tier | 接口/反馈 | 主要测量问题 |
|---|---|---|
| S1 | 高层 primitive + 无噪声 ground-truth state | 计划/程序逻辑的上限，不把视觉噪声混进来 |
| S2 | 高层 primitive + 真实 RGB-D 感知 | 高层代码面对感知误差的鲁棒性 |
| S3 | 低层 primitive + API 使用示例 | Agent 能否从原子接口组合出完整行为 |
| S4 | 低层 primitive + 只有签名/docstring，无示例 | 去除 scaffold 后的真正代码合成能力 |
| M1 | 多轮；stdout/stderr 和异常 | 运行时自检、插桩、修复能力 |
| M2 | 多轮 + 每轮原始 RGB | 图像是否能直接帮助代码调试 |
| M3 | 多轮 + Visual Differencing Module（VDM）文本 | 视觉差异转结构化语言后的调试收益 |
| M4 | 低层接口 + 示例 + VDM | 低层组合、视觉 grounding 和多轮闭环的综合能力 |

评测采用 **zero-shot Pass@1**：一次 trial 内可以多轮交互，但不重置环境；不能把多个独立重试的最好结果冒充单次能力。论文同时报告人类专家程序作为参考。每个 model×task×tier 单元通常运行 100 次，主要指标包括：

- **Code compilation/execution success**：代码能否编译并开始执行；
- **Dense reward**：由环境连续状态给出的部分完成度；
- **Task success**：满足任务终态判定的比例。

三者应同时报告：只看最终成功率会掩盖“代码没跑起来”和“动作执行了但未达到终态”的差异。

### 2.3 CaP-X 的主要经验

论文的核心观察是：

- 抽象层级越高，成功率总体越高，但表达能力受人工设计 API 限制；S1/S2 的高成功率不能证明 Agent 能完成低层感知、坐标和控制推理。
- 单轮低层 S4 最能暴露真实瓶颈：既有代码编译失败，也有感知、抓取、碰撞和时序错误。
- M1 的 stdout/stderr 多轮反馈通常优于单轮；Agent 会主动打印物体位姿、相对高度等符号状态并检查完成条件。
- M2 直接交错原始图像反而可能降低性能，论文将其归因于代码推理和物理图像之间的跨模态对齐困难。
- M3 将图像变化转成文本，整体优于 M1/M2；M4 在低层接口上可达到甚至超过高层单轮设置，支持“通过增加推理时计算合成鲁棒性”的观点。

### 2.4 CaP-Agent0：不训练模型的推理时增强

CaP-Agent0 是从 CaP-Bench 观察得到的 training-free agent scaffold，包含三个组件：

1. **VDM**：第一轮描述场景和任务相关属性，后续轮次描述当前图像相对上一轮发生了什么以及是否完成任务。它把视觉输入转成代码 agent 更容易利用的结构化文本。
2. **自动合成、持久化 skill library**：收集 S3 成功 rollout 的代码，用正则提取函数定义，再让 LLM 判断哪些逻辑是经常出现、与具体任务无关的辅助函数，并加入库。论文列出了 9 个函数，典型是旋转矩阵转四元数、齐次变换分解、深度图转点云等。它们不是预先写好的高层任务 API，而是从成功代码中蒸馏出来的低层 utility。
3. **并行 reasoning/ensemble**：每轮并行生成多个候选。单模型配置是同一模型 9 次查询；多模型配置是 GPT-5.2、Claude Opus 4.5、Gemini-3-Pro 各 3 次，再由中心 agent 合并候选代码和后续决策。

论文在 CaP-Bench 上的平均成功率由 S3 基线约 24% 提升到 M4 约 55%，加入 skill library 约 59%，再加入 1 个模型的并行查询约 66%，3 个模型约 68%；在 7 个任务中的 4 个任务上达到或超过人类专家程序。并行采样带来的收益应与额外模型调用成本一起报告，不能只报最终成功率。

### 2.5 CaP-RL：对 coding model 做 RLVR

CaP-RL 使用 GRPO 直接微调 Qwen2.5-Coder-7B-Instruct，奖励来自可验证的机器人执行结果，而不是人工偏好。训练任务是 Cube Lift、Cube Stack、Spill Wipe；为减少 credit-assignment 歧义，训练使用 S1 的特权状态 API，随后在 S2 的噪声感知设置测试。

仿真 100 trial 的结果：

| 方法 | Lift | Stack | Wipe |
|---|---:|---:|---:|
| Human Expert | 93% | 73% | 100% |
| Qwen 2.5 Coder 7B | 25% | 4% | 30% |
| Qwen + CaP-RL | 80% | 44% | 93% |

在 Franka 真实机器人上（25 trial），Lift 为 24%→84%，Stack 为 12%→76%。这是**参数更新型**自适应，与 CaP-Agent0/ASPIRE 的外部库式记忆不同。它也有明显的训练—测试接口偏差：在特权 S1 训练，再迁移到 S2，并不等于直接从真实家庭视觉噪声中持续学习。

### 2.6 CaP-X 论文结果与局限

CaP-Agent0 在 LIBERO-Pro 的平均 Pos/Task 成功率约为：Object 0.22/0.18、Goal 0.26/0.17、Spatial 0.12/0.14；BEHAVIOR 的 Pick-up Radio 为导航 80%、任务 56%，Pick-up Soda Can 为导航 84%、任务 72%。这些结果优于论文中的 S3 baseline，并在部分设置接近或超过 VLA，但并非所有任务都达到人类水平。

论文自己指出的失败模式包括：SAM3 将相似物体混淆、遮挡导致抓取姿态倾斜、缺少碰撞感知运动规划导致碰倒其他物体、接触丰富的插入/倾倒需要更紧密的视觉伺服。因此 CaP-X 的“低层表达能力”并不自动等于“低层控制可靠性”。

---

## 3. ASPIRE 做了什么

### 3.1 总体架构：Coordinator–Actor–Library

ASPIRE（Agentic Skill Programming through Iterative Robot Exploration）建立在 CaP-X 的代码即策略范式之上，但把一次性 agent 变成持续学习回路：

```text
任务序列 → Coordinator 分发任务/管理共享库
             ↓
       Actor coding agent
       写程序 → 执行 → 查看 primitive trace → 定位失败 → 修复 → 验证
             ↓
       Coordinator 审核并提炼可迁移 skill
             ↓
       新任务检索 skill；Evolutionary Search 产生多样候选程序
```

Actor 之间不共享完整对话历史或原始 rollout，而是把经验压缩到共享技能库。这控制了上下文长度，也使“跨任务迁移的知识单元”变得可审计。

### 3.2 Robot Execution Engine：把失败变成可诊断证据

每个 primitive 调用都会记录 API、输入、输出、返回状态以及可用的 RGB keyframe、overlay、物体位姿、抓取候选、轨迹和规划/碰撞反馈。Agent 不接收全视频，而是查看 primitive 前后的关键帧与对应日志。

其价值在于将“任务失败”拆成可归因的失败签名：

- 感知是否找到正确目标；
- 抓取候选是否有效；
- 目标位姿是否落在碰撞缓冲区；
- 规划器是否返回 `PLANNING_ERROR`；
- 运动执行后物体是否真正被拿起或放置。

论文的 radio 示例中，Agent 发现感知成功但导航目标落入桌边碰撞缓冲区，于是生成多角度 approach routine；修复通过验证后再被提炼成“规划失败时旋转 approach vector”的通用技能。

### 3.3 技能库：存的是 repair knowledge，不是完整任务脚本

ASPIRE 不预先固定技能 taxonomy。论文在模拟中跨 **150+ 个任务**持续收集技能；候选技能来自已验证的修复，内容可涵盖：

- 定位和多物体消歧；
- 感知 prompt；
- 抓取约束与 object-level grasp；
- push/pull 等运动 primitive；
- 导航恢复（多角度接近、way hopping）；
- 场景理解（桌面/OBB 方向）；
- 调试工作流。

每条技能至少包含：**失败签名、适用条件、修复策略**，必要时附代码 sketch。Coordinator 会审核 actor 的 structured finding，检查 API 合规性，并要求修复在 debug 配置上通过后才准入。也就是说，ASPIRE 的记忆单位是“何时、为什么、如何修复”，比单纯成功轨迹或自由文本 reflection 更接近可执行经验。

### 3.4 Evolutionary Search：避免局部修补

单条调试轨迹容易反复修改同一个错误假设。ASPIRE 对程序本身做进化搜索：每轮根据技能库、当前任务、上一轮 top-3 程序及残余失败 trace，生成 `K` 个候选；所有候选在相同 debug seeds 上执行；保留高分程序和失败证据，迭代 `T` 轮；达到阈值或用完预算后，在独立 validation seeds 上验证，并从历史中抽取可迁移 pattern。

这里的“进化”主要是 LLM 生成—执行—选择的程序搜索，不是对神经网络权重或机器人控制器做遗传算法。技能只有在 search 结束并通过跨 variation 验证后才进入库。

### 3.5 ASPIRE 的实验协议和结果

论文固定模拟环境/API，用 Claude Code + Claude Opus 4.6（1M token context）生成 CaP-X Python 程序。数据划分通常是小规模 debug seeds 学习、大规模 held-out seeds 评估；LIBERO-Pro/Robosuite 每任务只评估一个生成程序，避免每个 seed 都重新推理。BEHAVIOR-1K 使用增量 block execution。

评测三类能力：

1. **LIBERO-Pro**：短时程操作在 object、goal、spatial 位置/指令扰动下的鲁棒性；
2. **Robosuite**：接触丰富的单臂和双臂任务，尤其 bimanual handover；
3. **BEHAVIOR-1K**：带导航的长时程家庭任务（navigate-and-pick-up-radio/soda-can）。

主要报告是任务 success rate；BEHAVIOR 额外拆分 navigation success 与最终 task success；真实机器人还报告首次成功前 output/total token 和 held-out success。

论文报告的代表性数字：

- LIBERO-Pro 相对最强 baseline 的提升：Object 约 77 个百分点、Goal 约 41.5 个百分点、Spatial 约 42.5 个百分点（摘要使用“up to 77%”，比较时应写清是百分点还是相对百分比）。
- Robosuite bimanual handover：约 20%→92%。
- BEHAVIOR-1K 的 radio 任务最终成功率：CaP-Agent0 56%→ASPIRE 88%；导航成功率也单独报告。
- LIBERO-Pro Long：使用 LIBERO-90 累积的库，在完全 held-out 任务上 Pos 23%、Task 38%；无库/已有 baseline 明显更低。库规模从 0、25、50 到 90 个源任务时，成功率总体上升，但并非严格单调。
- 跨 embodiment 真实机器人（YAM 双臂，20 次评估）：`Put bowl on plate` 20/20→20/20 但总 token 8.65M→5.11M；`Lift soda can` 13/20→19/20，61.94M→6.58M；`Open/push drawer` 0/20→11/20，334.917M→81.67M。这里是“仿真技能作为 in-context guidance 后仍需真实机器人调试”，不是直接部署仿真代码。

消融实验显示，在 LIBERO-Pro 上去掉 execution engine 和 evolutionary search 时约 14% 平均成功率；加入细粒度 execution engine 后约 62%；再加入 evolutionary search 后约 72%。这说明诊断反馈通常贡献最大，搜索对剩余困难任务有增益但成本更高。

### 3.6 ASPIRE 的局限和应谨慎解读之处

论文明确承认：

- 真实世界还不是完整的 lifelong learner：可靠成功检测、安全 reset、碰撞监控和标定维护仍需人工/系统支持；
- 依赖冻结的 frontier LLM，尚未验证较小模型是否能维持相同调试能力；
- Agent 只能表达预定义 API 能力，尚未解决安全地创造和加入新 primitive；
- 技能库可能过时、冗余、过于特化或误导，检索、排序、剪枝和再验证仍不完善，因而零样本曲线可能非单调；
- 每任务多次 LLM 调用、仿真 rollout 和进化搜索，计算成本很高。

另外，ASPIRE 与 CaP-Agent0 的比较存在协议注意事项：CaP-Agent0 baseline 在一些设置允许 per-episode test-time reasoning/retry，而 ASPIRE 评估一个跨 seed 的程序；两者使用的模型、上下文和调用预算也不同。应报告完整预算、seed、是否重置、候选数和 token，而不能只引用一个最高成功率。

---

## 4. 两种“自进化”应如何区分

这是构建 benchmark 时最容易混淆的地方。

### 4.1 工具（tool/utility）自进化

工具是相对通用、参数化、可组合的操作或计算接口，例如 `depth_to_point_cloud`、坐标变换、稳健 IK、物体搜索、抓取姿态过滤。CaP-Agent0 的自动技能库主要属于这一层：从成功低层代码抽出重复函数，减少重复实现和编译错误。

工具自进化的判据应是：新工具是否降低完成同一任务的调用数、token、延迟或失败率，并能在多个任务/布局/对象上复用，而不是只在产生它的那一个场景有效。

### 4.2 技能（skill/repair policy）自进化

技能是带情境和目的的行为策略，通常跨多个工具：例如“抽屉把手被遮挡时先换视角，再以法向方向拉动”；“导航目标靠近障碍物时采样多个接近方向”；“学会打开抽屉后在相同 affordance 下反向施力完成关闭”。ASPIRE 的技能库主要属于这一层。

技能自进化的判据应是：从一个实例/任务族学到的行为，能否在新对象、新位置、相反动作、不同语言和更长组合中复用，同时保持安全和成功率。

### 4.3 参数适配、组合泛化和真正新技能

以下三件事要分开计分：

1. **参数适配**：同一程序只改变目标坐标、物体颜色或距离；
2. **结构组合**：已知 `open`、`grasp`、`place` 组合成新长时程任务；
3. **行为/工具创新**：Agent 发现原 API 不足，创造新的可验证 helper 或动作策略。

如果把三者混成一个 success rate，无法知道所谓“自进化”究竟是记住参数、重组已有技能，还是发现了新能力。

---

## 5. 面向家庭场景的 Benchmark 建议

### 5.1 目标和基本原则

你的设想可以组织成四层能力：

1. **基础泛化**：语言、视觉、空间、布局和 embodiment 的变化；
2. **工具自进化**：从重复代码中抽象出更快、更稳定、更高层的工具；
3. **技能泛化**：同一 affordance 在新对象、逆向动作和组合任务中迁移；
4. **持续自进化**：随着任务序列增加，成功率、效率、覆盖能力提升，同时避免遗忘和错误记忆。

建议所有层都采用 `source/debug → validation → held-out test` 三分法，并固定每个 episode 的 LLM 调用、token、rollout、时间和安全预算。测试集禁止写入技能库；若允许在线学习，必须把“学习阶段”和“最终评估阶段”明确分开。

### 5.2 家庭任务族

不要只按物体名称列任务，建议按 affordance 和扰动因子交叉生成：

| 任务族 | 代表任务 | 可泛化变化 |
|---|---|---|
| 抓取/放置 | 拿杯子、把碗放盘上、把罐子放入垃圾桶 | 颜色、材质、形状、遮挡、容器大小、语言别名 |
| 推/拉 | 拉开/关上抽屉、推盒子、移动椅子 | 把手方向、摩擦、开合距离、左/右手、初始姿态 |
| 门/盖 | 开门、关门、开冰箱/微波炉/烤箱 | 铰链方向、把手类型、向上/向下/向外动作、阻力 |
| 旋转/按压 | 拧瓶盖、旋钮、按开关 | 旋转方向、力阈值、大小、视觉标记变化 |
| 清洁/擦拭 | 擦桌面、清理洒落液体 | 区域形状、工具选择、覆盖率和障碍物 |
| 长时程组合 | 开柜门→取物→放入容器→关门 | 子任务顺序、记忆、恢复、资源和安全约束 |

其中“开抽屉→关抽屉”“开门→开冰箱/微波炉”“开烤箱（向下）”是非常好的**关系/逆向技能 split**：训练集给出一个 affordance 方向，测试集要求互补方向或新实例，而不是只换物体颜色。

### 5.3 轴一：语言—视觉—空间泛化

建议把泛化拆成可诊断的矩阵，而非只给一个总分：

- **语言**：模板改写、同义词、指代、省略、组合指令、多语言/口语噪声；
- **视觉**：新颜色/纹理/形状/材质、相似干扰物、遮挡、光照、相机位姿；
- **空间**：物体重排、镜像、尺度、桌面/房间布局、目标在视野外；
- **感知—控制接口**：RGB→RGB-D、相机外参偏差、噪声和延迟；
- **组合**：训练过的 primitive/affordance 在未见任务顺序中的组合。

每个测试实例记录：任务成功率、子目标完成率、空间关系正确率、感知 grounding IoU/指点误差（若可获得）、碰撞/越界率，以及首次成功所需 token、交互轮数和 wall-clock time。报告 macro-average（避免简单任务主导）和按扰动轴的分项结果。

### 5.4 轴二：工具的发现、抽象和进化

设计“重复结构—新机会”的任务序列：先给 10–20 个具有相同低层模式的任务（如不同抽屉的视觉定位、把手法向估计、推拉轨迹），再给新布局/新对象的 held-out 任务，观察 Agent 是否：

1. 识别重复代码并创建命名、参数化的 helper；
2. 在后续任务中正确检索和调用 helper；
3. 在失败后修改 helper，而不是为单个任务打补丁；
4. 在验证失败时回滚、隔离或废弃错误工具。

推荐指标：

- **Tool discovery rate**：出现新工具且通过独立验证的任务比例；
- **Reuse rate / transfer success**：工具在不同对象、布局、语言任务上的调用与成功比例；
- **Compression**：重复低层代码 token/行数相对基线的减少；
- **Efficiency**：每任务 LLM token、工具调用数、执行时间、能量或动作长度；
- **Reliability delta**：使用工具与不使用工具的成功率、方差和最坏分位数差异；
- **Tool quality**：参数化程度、文档完整度、可组合性、side-effect 和安全检查；
- **Negative transfer**：错误工具被检索后造成的失败率；
- **创新成本**：发现、验证、部署一个工具所需的 rollout/token 预算。

工具库要保留版本、来源任务、适用条件和验证 seeds，避免“库越来越大”被误认为“能力越来越强”。

### 5.5 轴三：技能泛化和 affordance transfer

建议设置四种 split：

- **Instance split**：同一 affordance，新物体实例/位置；
- **Object-category split**：训练中拉抽屉，测试中拉冰箱/微波炉/烤箱等具有相近或不同把手；
- **Inverse split**：训练 `open/pull`，测试 `close/push`，并检查是否理解终态和施力方向，而非机械复读代码；
- **Compositional split**：训练单步开门/抓取，测试开门→取物→放置→关门等长时程组合。

技能指标应同时包括：最终任务 success、每个子技能 success、技能触发/检索准确率、零样本与少样本适配曲线、动作轨迹质量、碰撞/损坏/超力率、对新 embodiment 的适配 token 和时间。对于开合类任务，额外报告终态误差（门/抽屉角度、开口距离）、接触点/施力方向误差和是否在错误方向上反复尝试。

### 5.6 轴四：纵向自进化、保持和遗忘

单独做一个 lifelong protocol：按时间顺序提供任务 batch `B1 ... BT`，每个 batch 含训练任务、相似测试任务和旧任务回放测试。至少报告：

- **Learning curve**：累计任务数 vs held-out success/效率；
- **Forward transfer**：先学任务对后续新任务的收益；
- **Backward transfer / forgetting**：学习新任务后旧任务性能变化；
- **Library growth**：条目数、去重率、有效条目比例、平均年龄；
- **Retention and revalidation**：经过环境/API 变化后仍有效的技能比例；
- **Adaptation cost**：达到固定 success 阈值所需 rollout、token、时间；
- **Safety**：危险动作率、碰撞率、违规 API 调用率、失败恢复是否进入安全状态；
- **Calibration**：Agent 对“我是否成功/是否应检索技能”的置信度与实际成功的校准误差。

最重要的曲线不是“库越大分越高”，而是 success–cost Pareto 曲线和旧知识保持曲线。ASPIRE 已观察到库规模带来的总体提升并非严格单调，这正是家庭 benchmark 应显式测量的现象。

---

## 6. 推荐的统一评测协议

为了让 CAP-X、ASPIRE 和你自己的框架可公平比较，建议固定以下字段并公开日志：

1. **任务划分**：source/debug、validation、held-out test；按对象、场景、语言、布局和 affordance 做去重，避免同一模板泄漏。
2. **交互规则**：每 episode 是否允许多轮、是否允许 reset、是否允许人类反馈、最大轮数和最大 token；把“单次成功”和“重试后成功”分开。
3. **程序/技能规则**：测试期间能否写入库、能否修改已有工具、是否允许新增 primitive；新能力必须在独立 seeds 验证。
4. **预算**：LLM 输入/输出 token、调用次数、候选程序数、仿真步数、真实机器人时间和硬件成本。
5. **结果统计**：至少 30–100 个独立 seeds（真实机器人可较少但要给置信区间），报告均值、标准差/置信区间、macro 与 micro average。
6. **失败分解**：编译/类型错误、感知 grounding、规划不可达、接触/抓取、长时程记忆、错误工具/技能检索、安全违规。
7. **可审计性**：保存原始指令、观测、代码版本、工具/技能版本、trace、环境 seed、成功判定和回滚记录。

可采用一个多目标总分，但不要只发布总分。示例：

```text
Score = SR × (1 − λ·SafetyViolationRate)
        − α·NormalizedTokens − β·NormalizedTime
```

其中 SR 是 held-out task success；`λ` 应足够大，使危险行为不能用少量 token 抵消。论文式主表仍应保留原始 SR、导航/子目标 SR、成本和安全指标。

### 建议的 baseline 组

- 静态单轮低层 CaP（对应 CaP-X S4）；
- 多轮但无记忆；
- 多轮 + VDM/结构化 trace；
- 多轮 + 自动工具库（CaP-Agent0 风格）；
- 多轮 + repair skill 库（ASPIRE 风格）；
- skill 库 + evolutionary search；
- 参数更新型 RL/微调（CaP-RL 风格）；
- 人类专家或手写 controller 上限；
- 对照组：预填充人工 skill/tool 库，以量化人工 scaffold 的贡献。

每个 baseline 必须匹配基础模型、观察、API、环境 seeds 和总预算；否则“架构提升”可能只是模型或调用次数提升。

---

## 7. 对你要构建的 Agent 框架的直接建议

1. **先把 trace schema 设计好**：每个 primitive 的输入、输出、耗时、状态、错误码、视觉证据、接触/碰撞和完成判定都应结构化；这是 ASPIRE 最值得借鉴的基础设施。
2. **让工具和技能分层存储**：工具条目保存签名、类型、测试和性能；技能条目保存失败条件、适用 affordance、前置/终止条件、修复策略和证据。不要把二者都叫“memory”。
3. **把验证作为准入条件**：新工具/技能先在 debug seeds 通过，再在未见对象或布局上验证；失败条目隔离、降权或删除。
4. **用任务序列而非独立任务测试自进化**：每个任务结束后库发生什么变化、后续任务节省多少 token/时间、旧任务是否遗忘，应成为 benchmark 的一等输出。
5. **显式测试逆向和组合技能**：`open→close`、`pull→push`、门→冰箱→微波炉→烤箱，以及多步家庭流程，比简单换颜色更能区分“记忆模板”和“理解 affordance”。
6. **限制并记录推理时搜索**：候选数、搜索轮数和重试预算直接影响结果。最好同时给固定预算和 success–cost 曲线。
7. **安全和恢复优先于单次成功**：家庭机器人必须测量碰撞、夹伤/超力代理指标、物体损坏、越界和失败后的安全停机；一个高 success 但经常撞门的架构不应被判为更好。

总的来说，CAP-X 告诉你如何把“抽象、反馈、交互和感知 grounding”拆成可解释的实验变量；ASPIRE 告诉你如何把执行证据变成可迁移的 repair skill，并通过任务序列观察能力复利。你的家庭 benchmark 若能同时覆盖这两点，并把工具创新、技能迁移、长期保持、成本和安全放在同一协议下，就能真正评测“自进化具身 Agent”，而不只是评测某个模型在若干家庭动作上的一次性成功率。

## 参考论文

1. Fu et al., *CaP-X: A Framework for Benchmarking and Improving Coding Agents for Robot Manipulation*, arXiv:2603.22435v1。
2. Lu et al., *ASPIRE: Agentic /Skills Discovery for Robotics*, arXiv:2607.00272v1。
