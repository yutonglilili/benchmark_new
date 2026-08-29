# ASPIRE 论文实验逐图逐表分析：如何评测自进化 Agent

论文：`2607.00272v1.pdf`（ASPIRE: Agentic Skills Discovery for Robotics）  
代码：`/home/lyt/benchmark_new/ASPIRE` 及其依赖的 CaP-X 执行框架。

本文只讨论 ASPIRE 论文中的实验设计、图表和“自进化能力”证据，不把论文里的定性 skill 草图误认为固定的底层控制 primitive。

## 1. 统一实验设置

### 1.1 仿真设置

所有仿真 benchmark 使用 Claude Code + Claude Opus 4.6（1M-token context window）。agent 在 CaP-X code-as-policy 框架中生成可执行 Python robot program；agent、环境和 API set 固定。每个 environment seed 固定一个任务实例，包括物体位姿、干扰物和机器人/物体初始状态。执行引擎记录每个 perception、planning、grasping、IK、motion、gripper 和 navigation primitive 的 API、输入、输出、状态、耗时、图像和错误 trace。

### 1.2 Debug 与评测 seed

| Benchmark | skill/debug seeds | held-out evaluation |
|---|---:|---:|
| LIBERO-Pro | 51–65 | 1–50，每 task/轴 50 个 |
| Robosuite | 101–125 | 1–100，每 task 100 个 |
| BEHAVIOR-1K | 26–35 | 1–25 |
| LIBERO-Pro Long transfer | LIBERO-90 上累积 | 新任务 seeds 1–50 |

LIBERO-Pro 和 Robosuite 中，ASPIRE 通常为每个 task 生成一个程序，然后在 held-out seeds 上重复执行；CaP-Agent0 则为每个 seed 重新生成程序，并允许 test-time reasoning/retries。因此 ASPIRE 更强调单个程序的跨实例泛化，比较不是完全相同的测试预算。

真实机器人实验使用双臂 YAM 平台和 OpenAI Codex GPT-5.5 reasoning-xhigh；仿真 skill 作为上下文提供给真实 agent，但真实 agent 仍需重新感知、标定、执行和调试。

## 2. 图 1：系统结构图

图 1 是方法结构图，不是性能实验。coordinator 管理共享 skill library，并为不同 task 派发 actor coding agent；actor 生成、执行、分析和修复 Python 程序。robot execution engine 记录逐 primitive 的输入、输出、返回状态和多模态证据。验证过的修复由 coordinator 审核后写入共享库。evolutionary search 在同一任务上产生多个候选程序，依据执行结果和失败 trace 生成下一代。

## 3. 图 2：BEHAVIOR-1K Radio 的 trace-guided debugging

这是定性案例，不是总体统计。R1Pro 需要找到并拾取 radio。初始程序已经通过视觉找到 radio，但把底盘目标放在桌边 collision-avoidance buffer 内，`navigate_to_pose` 多次返回 `PLANNING_ERROR`。trace 显示 perception 和 radio pose 成功，故障集中在 navigation；agent 随后生成 Multi-Angle Approach，尝试 180°、±90°、±45° 等接近方向，从可行侧重新观察、抓取并抬升，最终 reward=1。

案例展示的闭环是：

```text
失败 trace → failure attribution → 定向 repair → debug 验证 → skill admission
```

它不是平均成功率证明。

## 4. 图 3：Skill library 定性展示

图 3 不是固定原语清单，也没有独立成功率。展示的类别包括：

- localization：多对象 front/back/left/right 消歧、SAM prompt、置信度过滤；
- navigation：Multi-Angle Approach、Waypoint Hopping、Exploration-Based Search；
- motion primitives：平面 push、knob turning、drawer opening；
- strategic grasping：OBB 轴对齐、瓶子抓取、post-close/air-grasp 检查；
- scene reasoning/debugging：容器消歧、失败 trace 模式。

图中的 `push_object`、`move_to`、`set_gripper_width` 等是代表性 skill sketch，具体可执行函数仍受机器人 API 约束；bowl-on-plate、drawer push/pull、can 等例子用于说明仿真 skill 可作为另一 embodiment 的 in-context guidance。

## 5. 图 4(a) / 表 2：LIBERO-Pro

### 5.1 实验目的和设置

测试短时域程序在物体位置、目标/指令和空间关系扰动下的泛化。三个 suite 为 `libero-object`、`libero-goal`、`libero-spatial`，每 suite 10 个 task。ASPIRE 在 seeds 51–65 上学习/修复，在 seeds 1–50 上评测；每 task 生成一个程序并在 50 个 held-out seeds 上运行。

### 5.2 结果

| 方法 | Object Pos | Object Task | Goal Pos | Goal Task | Spatial Pos | Spatial Task | Overall Pos | Overall Task | All |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| OpenVLA | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| π0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| π0.5 | 0.17 | 0.01 | 0.38 | 0.00 | 0.20 | 0.01 | 0.25 | 0.01 | 0.13 |
| CaP-Agent0 | 0.22 | 0.18 | 0.26 | 0.17 | 0.12 | 0.14 | 0.20 | 0.16 | 0.18 |
| ASPIRE | 0.98 | 0.95 | 0.81 | 0.45 | 0.51 | 0.60 | 0.77 | 0.67 | 0.72 |

ASPIRE 总体 All=72%。object 为 98%/95%，goal 为 81%/45%，spatial 为 51%/60%（Pos/Task）。该实验主要测 debug 后一个程序能否跨随机实例泛化；跨任务 library 累积由图 5/表 5–6 更直接地测试。

## 6. 图 4(b) / 表 3：Robosuite 接触丰富操控

### 6.1 设置

任务为：

```text
cube_lift
cube_stack
cube_restack
spill_wipe
two_arm_handover
two_arm_lift
nut_assembly
```

ASPIRE 在 seeds 101–125 上学习，在 seeds 1–100 上评测；每 task 100 个 held-out trials；two-arm 任务使用双臂机器人。

### 6.2 结果

| Task | CaP-Agent0 | ASPIRE |
|---|---:|---:|
| cube_lift | 0.97 | 0.97 |
| cube_stack | 0.98 | 0.99 |
| cube_restack | 0.89 | 1.00 |
| spill_wipe | 1.00 | 0.99 |
| two_arm_handover | 0.20 | 0.92 |
| two_arm_lift | 0.74 | 0.71 |
| nut_assembly | 0.00 | 0.09 |
| Mean | 0.68 | 0.81 |

ASPIRE 对 lift/stack/restack/wipe 接近饱和，对 handover 从 20% 提升到 92%；但 two-arm lift 略低于 CaP-Agent0，nut assembly 只有 9%。因此自进化没有自动解决所有精密接触、双臂协调和装配问题。

## 7. 图 4(c) / 表 4：BEHAVIOR-1K

### 7.1 设置

任务为 `navigate-and-pick-up-soda-can` 和 `navigate-and-pick-up-radio`。ASPIRE 在 seeds 26–35 上累积 skill，在 seeds 1–25 上评测；采用 incremental block-by-block code generation，后续 code block 根据当前多模态 trace 生成；分别报告 Navigation success 和最终 Task success。

### 7.2 结果

| Task | Human Nav | Human Task | CaP-Agent0 Nav | CaP-Agent0 Task | ASPIRE Nav | ASPIRE Task |
|---|---:|---:|---:|---:|---:|---:|
| Soda Can pick-up | 0.80 | 0.72 | 0.84 | 0.72 | 0.92 | 0.88 |
| Radio pick-up | 0.88 | 0.36 | 0.80 | 0.56 | 1.00 | 0.88 |

Radio 上 ASPIRE 的 Nav=100%、Task=88%；Soda Can 上 Nav=92%、Task=88%。Nav 与 Task 分开可以区分移动失败和后续抓取/验证失败。

## 8. 图 5 / 表 5–6：跨任务 zero-shot skill transfer

这是论文中最直接测试“自进化”的实验。

### 8.1 设置

1. 在 LIBERO-90 上积累 repair skills；
2. 建立 N=0、25、50、90 个源 task 的 library snapshot；
3. 将 snapshot 提供给未参与修复的 LIBERO-Pro Long task；
4. 每个测试 task 只生成一个程序；
5. 测试阶段禁止 additional debugging、retry、task-specific skill update 和 library update。

### 8.2 表 5 结果

| Library/方法 | Pos | Task | Overall |
|---|---:|---:|---:|
| OpenVLA | 0.000 | 0.000 | 0.000 |
| π0 | 0.000 | 0.000 | 0.000 |
| π0.5 | 0.080 | 0.010 | 0.050 |
| CaP-Agent0 | 0.052 | 0.024 | 0.038 |
| ASPIRE N=0 | 0.000 | 0.094 | 0.047 |
| ASPIRE N=25 | 0.056 | 0.218 | 0.137 |
| ASPIRE N=50 | 0.138 | 0.292 | 0.215 |
| ASPIRE N=90 | 0.226 | 0.383 | 0.305 |

完整 N=90 library 的 Overall=30.5%，论文正文约写成 31%；CaP-Agent0 为 3.8%，π0.5 为 5%。

### 8.3 表 6 的重要细节

总体成功率随 library size 增大而上升，但逐 task 并不总是单调：有些任务 N=50 好于 N=90，有些任务所有 snapshot 都失败。这说明 skill retrieval 仍可能选到不匹配条目，library 可能包含冗余、过时或过于 task-specific 的知识；论文也承认长期 memory management 尚未解决。

这组实验最接近持续学习意义上的评测，因为学习/修复任务和测试任务分开，并且测试时不允许再次修复。

## 9. 表 1：真实机器人跨 embodiment transfer

### 9.1 设置

平台是双臂 YAM，agent 使用 Codex GPT-5.5。选取三个仿真发现的 skill：`soda-can pickup`、`bowl-on-plate placement`、`drawer push/pull`。对每个任务比较不提供对应仿真 skill和提供 skill 作为上下文两组，每 task 20 次评测；统计首次成功前 token 和最终成功次数。

真实 agent 仍然需要自己的感知、标定、控制 API 和执行反馈，因此这是 transfer guidance，不是仿真程序直接部署。

### 9.2 结果

| Task | Total tokens 无 skill (M) | Total tokens 有 skill (M) | Success 无 skill | Success 有 skill |
|---|---:|---:|---:|---:|
| Put bowl on plate | 8.65 | 5.11 | 20/20 | 20/20 |
| Lift soda can | 61.94 | 6.58 | 13/20 | 19/20 |
| Open/push drawer | 334.917 | 81.67 | 0/20 | 11/20 |

有 skill 时三项任务的调试成本均下降；soda-can 成功率从 13/20 提升到 19/20；drawer 从 0/20 到 11/20。该结果支持 skill 是可迁移的 failure-recovery knowledge，但不证明仿真控制代码无需重新感知、标定和适配。

## 10. 图 6 / 表 7–8：组件消融

### 10.1 三种系统

1. **w/o Engine & Evo**：没有 robot execution engine 和 evolutionary search，使用 zero-shot Claude Opus 4.6 + 15 个 example programs；
2. **w/o Evo**：加入 execution-engine trace debugging 和 skill library，但不做 evolutionary search；
3. **ASPIRE**：再加入 evolutionary search。

### 10.2 图 6 总体趋势

论文报告的宏平均趋势为：

```text
无 engine / 无 evo          ≈14%
加入 robot execution engine ≈62%
再加入 evolutionary search  ≈72%
```

最大收益来自 primitive-level trace、failure attribution 和 repair validation；evolutionary search 在此基础上帮助剩余难例。

### 10.3 表 7：Position perturbation

总体行：

```text
w/o Engine & Evo : 0.20
w/o Evo          : 0.62
Evo search       : 0.68
Aspire           : 0.77
```

最终 ASPIRE 列不是简单等于 raw evolutionary-search 结果。论文在 validation seeds 66–80 上于修复程序和 evo 候选之间选择，再到 seeds 1–50 评测。

### 10.4 表 8：Task/instruction perturbation

总体行：

```text
w/o Engine & Evo : 0.09
w/o Evo          : 0.61
Evo search       : 0.59
Aspire           : 0.67
```

raw evo 的平均值在该轴上略低于 w/o Evo，但最终 Aspire 通过 validation winner selection 达到 0.67，说明 evolutionary search 不是保证每个 task 都增益的单调算法。

## 11. 图 6(c) / 表 9：Evolutionary search 迭代

每轮流程是：

```text
top candidates + residual traces + skill library
→ 生成多个候选程序
→ 在相同 debug seeds 执行
→ 选出高分候选
→ 下一轮继续生成
```

代表性结果：

| Task | Iter 0 | Iter 1 | Iter 2 | Iter 3 | Iter 4 |
|---|---:|---:|---:|---:|---:|
| Bowl → plate | 0.62 | 0.60 | 0.60 | 0.18 | 0.86 |
| Wine bottle → rack | 0.40 | 0.76 | 0.74 | — | — |
| Bowl → stove | 0.62 | 0.82 | — | — | — |
| Push plate → stove | 0.00 | 0.80 | — | — | — |
| Bowl on cabinet → plate | 0.16 | 0.38 | 0.38 | 0.46 | 0.30 |
| Bowl on cookie → plate | 0.16 | 0.20 | 0.04 | 0.04 | 0.40 |

搜索能够从单一路径失败中找到结构不同的 push/transport 方案，但候选性能可能波动，未必随迭代单调上升。表 9 的数值标注为 seeds 1–50 的 held-out success，用于报告每轮候选的泛化进展；最终候选选择使用 validation seeds 66–80，不能把每轮 held-out 数值理解为 agent 当时可直接看到的反馈。

## 12. 附录图 7–12 的作用

这些图不是额外的总体性能表，而是把 skill library 条目具体展开：

- 图 7：debugging，重复 failure signature、适用条件和 negative constraint；
- 图 8：localization，多对象消歧、SAM prompting、低置信度过滤；
- 图 9：navigation，多角度接近、waypoint hopping、探索式搜索；
- 图 10：strategic grasping，OBB 对齐、瓶子抓取、air-grasp 检查；
- 图 11：motion primitives，push、knob turning、drawer opening；
- 图 12：scene reasoning，OBB 轴语义和容器消歧。

附录条目的表示通常包含：触发失败的问题、when-to-apply 条件、validated repair snippet 和来源任务。代码草图说明的是策略表示，不是脱离 API 的新控制器。

## 13. ASPIRE 如何评测“自进化能力”

论文使用四类互补证据。

### 13.1 同 task 跨 seed 泛化

在少量 debug seeds 上修复，在 50/100 个 held-out seeds 上运行同一程序，测试修复是否过拟合单个场景。

### 13.2 跨 task library-size scaling

使用 N=0/25/50/90 的历史 skill library，zero-shot 解决全新的 LIBERO-Pro Long task，测试时禁止 debug/retry/update。Overall 从 4.7% 上升到 30.5%，这是最直接的经验累积证据。

### 13.3 机制消融

去掉 execution engine 和 evolutionary search，再逐步加回，约得到 14%→62%→72% 的总体变化，说明提升与 trace-guided debugging、skill library 和 program search 有关，而不只是更换模型。

### 13.4 跨 embodiment 真实迁移

仿真 skill 只作为上下文，在不同机器人和不同 API 上比较 token cost 与 20 次成功率，检验学到的是 repair pattern 而不是固定仿真坐标。

## 14. 证据边界

ASPIRE 的 self-improving/continual learning 不是端到端神经网络持续训练：

- 仿真使用冻结的 Claude Opus 4.6，真实实验使用 Codex GPT-5.5，没有更新 LLM 权重；
- 持续积累的是程序、failure trace 摘要、repair pattern 和 skill library；
- 行为表达能力受预定义 perception/planning/control API 限制；
- 如果任务需要 API 外的新传感器或控制能力，agent 不能凭空创造，只能近似或由人扩展 API；
- 真实实验不是完整自主 lifelong loop，reset、成功检测、安全监控和标定维护仍需额外系统；
- library 增长可能带来 stale、冗余或误导 skill，逐 task transfer 并不单调；
- evolutionary search 需要大量 LLM calls 和 simulator/robot rollouts，计算成本高；
- 论文尚未证明 agent 可以安全地自动发明、验证和部署新的底层机器人 primitive。

## 15. 总结

ASPIRE 真正证明的是：

```text
逐 primitive execution trace 的失败归因
→ LLM 生成和验证 robot-program repair
→ 将可迁移修复写入 skill library
→ 在新 seed、新 task 和另一 embodiment 中复用
→ 用 evolutionary search 探索多个程序候选
```

它证明了在固定 perception/planning/control API 内，程序级经验可以累积并迁移；没有证明 agent 可以脱离预定义 API、IK、关节/末端控制器、夹爪控制、仿真碰撞模型或真实安全基础设施，自主发明任意新的底层机器人控制能力。

## 16. Seed、Pos/Task 与 LIBERO-Pro suite 的准确含义

### 16.1 Seed 是什么

这里的 seed 是环境 reset 时传给伪随机数生成器的整数。相同 `(suite, task, seed)` 应重建同一个、可复现的任务实例；不同 seed 重建同一语义 task 的不同实例。论文明确写道：environment seed 固定任务实例中的 object poses、distractors、initial robot/object states。因而 seed 不是不同语言 task 的编号，也不是不同 LLM 随机采样，而是仿真初始条件的可复现索引。

对同一 task 改 seed，通常变化包括：

- 物体的初始位置；
- 物体朝向（论文用 object poses，包含 position 与 orientation）；
- 多个物体之间的相对布局；
- distractor 的布局；
- 机器人/物体初始状态。

具体改变哪些变量由 suite 的 initial-state generator 决定，并非每个 suite 完全相同。对 `_swap`/Pos 变体，仓库和论文特别说明会按 seed 随机化或交换场景中物体的初始位置；CaP-X 论文举例为 frypan 与 moka pot 的初始位置互换。

不同 seed 的作用是将 success rate 从“一个固定场景是否成功”变为“同一程序对一个初始状态分布的成功频率估计”。例如一个 task 在 seeds 1–50 成功 40 次，报告 success=0.80；这可测出 agent 是否偷记固定坐标、是否能重新视觉定位、几何计算和规划，而不是只适用于 debug 时看过的布局。它不能单独测语言泛化；语言/目标改变由 Task 轴测试。

### 16.2 论文的 split 不是“学习 50 个 seed，再测试 50 个 seed”

对 Figure 4 的 LIBERO-Pro 主实验，准确 split 是：

```text
debug / repair / skill collection: seeds 51–65（15 个）
model selection validation（evo 消融）：seeds 66–80（15 个）
final held-out evaluation: seeds 1–50（50 个）
```

流程是：actor 在 15 个 debug instances 上查看 trace、修改程序并验证；coordinator 从成功且可泛化的 repair 中保留 skill；完成后固定一个通用 `fix_code.py`（evo 情况在 66–80 上从 repair 与 evo candidate 选择）；然后对 seeds 1–50 的每一个实例只 replay 这份已固定代码，不能根据该 evaluation seed 再写代码、retry 或写入 skill。LLM 权重也不更新。

因此“学习”有两个不同对象：

1. **task program**：为当前 task 写出的、随后在 50 个 eval seeds 上固定执行的程序；
2. **shared skill library**：从成功 repair 中压缩的通用知识，能够保留给后续 task 的 actor 使用。

主实验主要验证第 1 项是否跨初始状态泛化；LIBERO-90→LIBERO-Pro Long 的 N=0/25/50/90 zero-shot 实验才更直接验证第 2 项的跨 task 累积。

### 16.3 `Object Pos`、`Object Task` 中的 Object/Pos/Task 分别是什么

表 2 的列名应拆成两层，不应读成“obj pos 是一种任务”：

```text
libero-object / libero-goal / libero-spatial  = 三个任务族
Pos / Task                                    = 对每个任务族施加的两种扰动轴
```

`Pos` 对应仓库中的 `_swap` suite：初始物体位置按 seed 被随机化/互换，语义任务类别不变。例如仍是“把 X 放到 Y”，但 X、Y 与其他物体不再出现在开发时的固定位置。这测试重新感知、定位、几何变换和路径/接近策略。

`Task` 对应仓库中的 `_task` suite：运行时语言目标被 remap。它不只是同义改写；论文以“Put the moka pot on the stove”变为“Put the frypan on the stove”为例，目标对象/目标关系会改变。代码仓库明确警告 `_task` 的 BDDL 文件名可能误导，agent 必须读取 `env.handle.task_language` 才能得到真正的执行目标。这测试语言 grounding、目标选择和任务规划，而非只测试位置鲁棒性。

### 16.4 `libero-object`、`libero-goal`、`libero-spatial` 分别测什么

这三个名字是 LIBERO 的任务族，不是三种 robot 或三种控制器：

| 任务族 | 核心难点 | 论文表中的代表任务标签 |
|---|---|---|
| `libero-object` | 识别和操作正确的物体；物体属性/身份相关的变化更突出 | Alphabet soup、BBQ sauce、Butter、Chocolate pudding、Cream cheese、Ketchup、Milk、Orange juice、Salad dressing、Tomato sauce |
| `libero-goal` | 目标状态和接触/物件操作逻辑；包含 drawer、push、stove、container/rack 等 | Open middle drawer、Open top drawer+bowl、Push plate to stove、Bowl on plate/stove/cabinet、Wine on rack/cabinet、Turn on stove |
| `libero-spatial` | 空间关系 grounding 与精确放置；“between / next to / on / in”等关系决定成功 | Between plate+ramekin、From table center、In top drawer、Next to cookie box/plate/ramekin、On cookie box/ramekin/stove/wooden cabinet |

这些是论文表 7–8 的简略任务标签；实际执行 instruction 应以运行时 `task_language` 为准。每个族都有同一组 10 个 task 的 `_swap`（Pos）和 `_task`（Task）版本，所以论文对每个族都报告 Pos 与 Task 两列。

## 17. CaP-X 是否保留经验：结论是“保留，但机制和评测更弱/不同”

“CaP-X 没有保留经验”并不准确。CaP-X 论文的 CaP-Agent0 专门包含 **auto-synthesized and persistent skill library**：从成功的低层代码 rollout 中提取顶层函数，筛选频繁出现、task-agnostic 的 utility，持久化后供后续 agent 复用。论文称当时使用了 9 个 synthesized functions；当前源码的 `capx/skills/library.py` 也实现了从成功代码抽取函数、记录 occurrence/source task、默认两次出现后 promote、保存为 `.capx_skills.json`、并向后续执行 namespace 注入的机制。

不过两者的差别很大：

| 维度 | CaP-X / CaP-Agent0 | ASPIRE |
|---|---|---|
| skill 的主要内容 | 论文强调坐标变换、点云、mask、几何等 task-agnostic 辅助 utility；当前实现也以函数抽取/复用为中心 | 失败签名、适用条件、修复策略、代码草图；覆盖定位、导航、抓取、接触动作、scene reasoning 与 debugging |
| 产生方式 | 成功 rollout 代码→正则提取函数→LLM/筛选识别常见 utility；论文称当前实现为单次 synthesis pass | actor 从 trace 做 failure attribution→repair→debug validation→coordinator 审核 admission；可结合 evolutionary search |
| 持久化 | 有，论文称跨 trials persistent；源码使用 `.capx_skills.json` | 有，共享 library/skill 文档或函数库由后续 actor 检索 |
| 主实验的评测重点 | 视觉差分、多轮 reasoning、并行 query、skill library 的消融；每 seed 可重新生成和 retry | 一个固定 task program 跨 held-out seeds；library-size 的跨 task zero-shot transfer；engine/evo 消融；真实 embodiment transfer |
| 是否直接量化“经验越积越多→新 task 越强” | 原论文没有 ASPIRE 的 N=0/25/50/90 这种独立 library-size transfer 曲线 | 有 Figure 5 / Table 5–6 |

因此正确比较应为：CaP-X 已经有“经验以可复用 utility function 形式持久化”的能力；ASPIRE 将它扩展为 trace 驱动的 repair knowledge、coordinator admission、evolutionary program search，并且专门用冻结 library snapshot 在未见长时域任务上的 N=0/25/50/90 曲线来量化经验累积和 transfer。两者都没有在训练 LLM 权重。
