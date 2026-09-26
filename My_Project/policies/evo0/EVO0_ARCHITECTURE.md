# Evo-0：基于 ASPIRE 副本的双循环工具演化设计

状态：设计草案；2026-09-24。本次已复制 `policies/ASPIRE` 到
`policies/evo0`、`policies/aspire_family` 到 `policies/evo0_family`。
复制的源码暂时保持原样，以下新增模块和行为均为待实现，不代表实验已运行。

## 1. 当前代码的实际边界

当前工程里的 ASPIRE 不只在两个 policy 目录里：

| 现有位置 | 职责 | Evo-0 接入方案 |
| --- | --- | --- |
| `scripts/run_aspire_campaign.py` | Fix Loop、EvoSearch、候选评测、validation、报告等编排 | 新建 Evo-0 控制器；保留 Fix Loop 语义，用双循环替换 EvoSearch |
| `policies/aspire_family/evaluate.py` | Isaac 启动、任务 Tool API、native trial 接入 | 从复制的 evaluator 建立 Evo-0 独立入口 |
| `policies/ASPIRE/aspire/sim/cap/integrations/lift2/control.py` | 将公共 Tool API 暴露给生成程序 | 公共工具权限保持相同；另外记录 policy 内部 helper 调用 |
| `robolab/agent_tools/agent_evidence.py` | 公共工具调用的非特权执行证据 | 复用证据格式，通过调用 ID 关联 helper；补充无损重放输入 |
| `robolab/eval/tool_session.py` | 工具与环境的会话边界 | 外循环接入点；离线 worker 不建立该会话 |
| `robolab/benchmark/aspire_workspace.py` | 向推理 agent 发布开发证据 | 参考其隔离方式；特权快照仅放在 evaluator 私有侧 |
| `aspire/sim/cap/skills/extractor.py` | 用正则提取顶层函数 | 演化对象改用显式注册和 AST 检查，避免依赖不完整的函数提取 |

复制不等于完成方法注册。副本仍包含 `aspire` Python 包名、ASPIRE 环境变量、
原目录路径及 `architecture="aspire"`。统一 benchmark 也尚未支持 Evo-0。
接入时必须一起处理路径、协议标签、结果 schema、worker 启动与配置；不能仅把
命令里的 architecture 改名，也不能把原 ASPIRE 的结果当成 Evo-0 结果。
初期可以保留内部 `aspire` 包名，但每个进程只能加载一个源码根目录，并校验
模块 `__file__` 指向 Evo-0 副本，防止 Python 模块缓存混用两个实现。

## 2. 演化对象：把计算和环境动作拆开

第一版只演化 policy 内显式注册的 helper，例如：

```python
def choose_grasp_pose(points, candidate_grasps, robot_pose, constraints):
    # 只计算，不访问 env，不执行动作，不读取特权状态。
    return grasp_pose

pose = choose_grasp_pose(points, candidate_grasps, robot_pose, constraints)
# 原有公共 Tool API 负责执行动作。
```

注册项包含函数名、输入输出 schema、依赖版本、坐标系/单位、可修改范围和
evaluator ID。状态相关计算必须把所需状态显式传入；不允许隐式读取当前环境。
缺失输入的旧日志可以用于诊断，但不能宣称支持精确重放。

第一批建议支持坐标变换、点云过滤、候选抓取排序、导航目标点选择。
其中导航目标点选择必须有冻结的地图或候选点作为输入；抓取排序必须有保存的
候选集合。`grasp_object`、导航执行和整段任务策略不直接放进离线内循环。
SAM、GraspNet、CuRobo 作为公共基础工具保持相同权限。

如果初始 policy 把计算和动作混在一起，先做一次结构化拆分，再在开发 seed 上
验证等价性。该次仿真与重构成本计入方法成本，不能算作免费准备。

## 3. 双循环与模块职责

```text
初始 policy + Fix Loop 开发证据
  → helper 注册与调用级采集
  → 失败定位，选择一个 helper
  → 冻结本轮 replay 集、基线和 evaluator
  → [生成局部补丁 → 离线运行 → ECE / CRE → 反馈] × 最多 3 轮
  → CRE 门槛过滤，按 ECE 选少量候选
  → 嵌回完整 policy，执行开发 seed
  → 根据真实结果接受/拒绝候选
  → PKS 更新经验、下一轮定位线索
  → 下一轮外循环，最多 3 轮
  → validation 选择冻结版本 → held-out / zero-shot 测试
```

建议新增以下模块；这些是拟定路径，尚未创建：

```text
policies/evo0_family/
  replay/schema.py          # ReplayCase、ToolSpec、EvalResult
  replay/buffer.py          # 不可变样本、数据划分、来源校验
  replay/recorder.py        # helper 输入输出、调用链和公共工具关联
  replay/worker.py          # 无仿真子进程执行、资源限制
  evaluation/contracts.py  # 固定版本的输出契约和判据
  evaluation/geometry.py   # 具体工具的几何检查器
  evaluation/ece_cre.py    # 配对比较、覆盖率、门槛与候选排序
  evolution/localize.py    # 失败归因与目标选择
  evolution/patches.py     # 只允许修改注册 helper
  evolution/inner_loop.py # 局部生成、回放、反馈与候选档案
  evolution/outer_loop.py # 环境验证与 incumbent 更新
  evolution/pks.py        # 带证据引用的知识更新
scripts/run_evo0_campaign.py
```

控制器拥有轮数、预算、选择和恢复状态；LLM 负责定位建议、局部代码生成、
证据总结，不能修改评估器、标签、seed 分区或候选准入规则。
轮数是上限：没有合格候选或没有可评估证据时应提前结束，保留当前基线。

## 4. Replay Buffer：调用级、输入无损、证据分层

每条 ReplayCase 至少包含：

| 字段 | 含义 |
| --- | --- |
| case_id / episode_id / call_id / parent_call_id | 唯一身份和调用链 |
| stage / split / task / seed / scene | atomic、compositional、开发或测试来源 |
| helper_id / code_hash / dependency_hash | 实际调用的代码及依赖 |
| args_ref / kwargs_ref / rng_state | 无损输入、dtype、shape、随机状态 |
| old_output_ref / exception | 原输出或异常 |
| preconditions / local_goal | 本次调用应解决的问题 |
| evidence_refs | 后续真实执行证据及关联的公共工具调用 |
| privileged_snapshot_ref | 调用时刻的 evaluator 私有状态 |
| attribution / confidence / label | 局部成功、局部失败或未知及理由 |
| evaluator_id / evaluator_version | 判据、容差和版本 |

数组按内容哈希存为 `.npy` 等无损文件，保留类型、shape、单位与坐标系；
LLM 提示只读取有界摘要。helper 调用要单独插桩：现有公共 Tool 记录不能自动
覆盖普通 Python helper。调用前复制输入，避免可变对象被后续动作污染。

信息通道分开：候选程序只能得到历史可见输入；evaluator 才能读取特权快照；
生成 agent 默认只得到规则违反、误差摘要和公开证据，不得到真值位姿或隐藏目标。
如果实验要允许特权监督指导代码修改，必须显式定义成训练条件，报告基线信息权限。
测试数据不能进入 buffer、PKS 或修改提示。

## 5. ECE 与 CRE：同一评估器，不同样本职责

### 5.1 先区分真实局部标签和代理检查结果

历史 episode 失败不等于其中每次工具调用失败。按目标 helper 分出：

- F：有证据归因到该 helper 的局部失败。
- S：有证据支持该 helper 曾完成局部职责的成功调用。
- U：前置条件不满足、原因不明、输入不足或证据冲突。

U 用于定位和补采，不进入 ECE/CRE 成功率分母。每轮固定 F/S/U，并将当前
incumbent f0 在全部可重放案例上重新执行，避免把旧版本输出当成当前基线。
历史成功标签不能被离线评分覆盖。

对于每个样本，固定 evaluator 返回：

```text
status: pass | fail | unknown
hard_checks: 接口、有限数值、几何/任务必要约束及违反原因
quality: [0, 1] 的工具内归一化质量（有定义时才提供）
metrics: 带单位的原始误差、间隙、距离等
evidence_refs / unsupported_checks / evaluator_version
```

`unknown` 表示检查器不能作出判断。worker 超时、崩溃、非法输出属于候选失败，
不能借此跳过难例。缺失关键快照的案例在冻结数据集时就标明不可评估；候选运行后
不得通过缩小分母提高分数。检查器版本变化时重算基线与所有待比较候选。

### 5.2 ECE：修好了多少，改善在哪里

F_eval 是 F 中输入完整、f0 可评估且在当前代理判据下失败的固定集合。
对于候选 f，定义：

```text
ECE_repair(f) = count(i in F_eval: evaluator(f, i) == pass) / |F_eval|
ECE_delta(f)  = mean(q(f, i) - q(f0, i)), i in F_eval
ECE_coverage = |F_eval| / |F|
```

其中 q 只有在质量尺度预先定义时才参与排名；运行错误记为 0。不同工具的质量
分数不直接混合。优先按 seed/场景或失败类型分组统计，避免同一 episode 的重复
调用支配结果；若采用组等权平均，必须在所有候选上保持同一规则。

历史真实失败但 f0 已通过全部离线检查，说明当前 evaluator 看不到失败机制。
这类样本单独报告为代理盲区，不能记为候选修复。需要补充判据或外循环验证。
F_eval 为空时 ECE 为 N/A，不能写成 100%。

### 5.3 CRE：保持可用性，不要求输出完全一致

S_eval 是 S 中输入完整且 f0 通过当前代理检查的固定集合：

```text
CRE_retain(f) = count(i in S_eval: evaluator(f, i) == pass) / |S_eval|
CRE_regressions(f) = {i in S_eval: evaluator(f, i) != pass}
CRE_drop(f, i) = max(0, q(f0, i) - q(f, i))
CRE_coverage = |S_eval| / |S|
```

首版建议固定准入规则：S_eval 中没有硬约束回归；若某工具定义了质量保持要求，
每例质量下降不超过预设容差。容差来自工具契约和开发校准，不能由候选自行调节。
不应要求抓取位姿逐元素等于旧值：不同位姿可能同样满足有效抓取的必要条件。

S 中 f0 无法通过代理检查的记录保留为标签/检查器冲突，单独排查。
S 为空或覆盖不足时 CRE 必须标为 insufficient_evidence，不能宣称能力保持。
允许在预设预算中把候选送去补采开发证据，但不能把它算作 CRE 通过。

### 5.4 候选选择

固定比较次序：合法补丁与可执行性 → CRE 门槛 → ECE 修复率 → ECE 改善量 →
成本。始终保留 f0 作为回退。可保留修复不同失败簇的少量候选，但每个都必须
单独通过 CRE；不能未经评估就把多个候选的修改合并。

反复向生成 agent 反馈的 replay 数据会被适应。开发数据足够时，按 episode/seed
分成 refinement 和 replay-selection 两部分，后者仅用于轮末筛选，不发布逐例反馈。
二者均不使用正式 held-out seed。数据太少时报告局限，由外循环验证承担确认职责。

## 6. 具体判据如何落地

| helper | 硬检查示例 | 质量指标示例 | 无法据此保证的结果 |
| --- | --- | --- | --- |
| 坐标变换 | shape、有限值、旋转正交性、齐次矩阵、坐标系契约 | 与可信变换链的平移/旋转误差 | 后续抓取成功 |
| 点云过滤 | 输出非空、点来源合法、保留点数/目标覆盖下限 | 有真值分割时的 precision/recall；没有则 unknown | 可操作抓取一定存在 |
| 抓取候选排序 | 位姿与夹爪范围、目标接近、静态碰撞、可用时的 IK | 几何间隙、目标接触代理、IK 残差 | 摩擦、闭合和搬运稳定性 |
| 导航目标点 | 冻结地图中的占用、机器人 footprint、连通性、朝向 | 静态路径距离、操作距离误差 | 动态避障和实际控制成功 |

IK/碰撞只在有独立模型和冻结场景快照时离线计算；如果现有服务会读取实时环境，
不能直接用于内循环。没有该能力时标记未检查，不能靠 LLM 补一个“通过”。

示例：某抓取 helper 有 10 个 F_eval、20 个 S_eval。候选 A 修复 6 例，但使 2 个
成功案例违反硬约束；候选 B 修复 4 例，20 个成功案例均保持。首版选择 B 进入
外循环，A 收到两条明确回归反馈继续修改。4/10 是离线代理修复率，不是任务成功率。

## 7. 离线执行约束

worker 只加载目标 helper 和显式依赖，不 import 完整任务入口，也不执行模块顶层
任务代码。禁止连接仿真和执行动作；不得把历史后续观测伪装成新动作产生的观测。
按注册 schema 重建输入，固定随机状态、依赖和服务版本，检查输入是否被意外修改。

AST 校验限制修改范围、函数签名和依赖；运行时采用独立进程、超时、内存/CPU
限制、只读输入挂载及受限网络。AST 和普通子进程都不能单独当作安全隔离。
评估私有状态由另一个可信进程读取，候选进程没有其文件或对象访问权限。

## 8. 外循环与 PKS

外循环先测历史失败 seed 作为快速淘汰，再对幸存候选执行固定 development 集，
其中必须包含成功保持案例。快速筛选的结果不能代替完整开发集分数。
候选和 incumbent 使用相同 seed、环境条件与预算；环境/代码版本变化时基线重测。
是否接受候选依据配对真实任务结果及预先定义的保持约束，不能只依据 ECE 排名。

PKS 输出结构化 evidence-backed facts 和待验证 hypotheses：关联失败类型、
helper 版本、适用条件、成功/失败调用、修复建议和证据路径。
候选未被接受，其环境执行证据仍可进入开发 buffer，但必须保留版本和条件，
不能把失败候选里的成功事实归到 incumbent。离线改善只存候选评测档案，
不能标成真实成功样本。下一轮重新定位，可以继续改 A，也可以转向 B。

阶段协议分别冻结：atomic 演化产出版本 → compositional 阶段按授权继续演化 →
zero-shot 阶段冻结代码、工具、知识、检索配置和数据快照。测试日志单独存放，
不进入本次方法的自我改进路径。

## 9. 实现顺序与验证

1. 独立接入 Evo-0 名称、源码路径、协议和结果目录，复用原 native trial；验证
   ASPIRE 与 Evo-0 不混用包路径、不污染基线结果。
2. 选一个确定性 helper（优先坐标变换或抓取候选排序），完成调用采集、无损
   replay 和固定 evaluator。先确认基线重放一致，再做真实改进和回归样本。
3. 实现 ECE/CRE 和候选档案。覆盖零样本、unknown、超时、硬约束回归、质量容差、
   重复调用分组、缺少特权快照、数据划分泄漏等关键情况。
4. 接入三轮内循环，生成 agent 每轮只看到局部代码、公开输入摘要和结构化反馈。
5. 接外循环与 PKS，检查候选应用范围、预算恢复和冻结测试边界，再扩展 helper 类型。

每次选择保存 buffer_snapshot_hash、baseline_hash、candidate_hash、evaluator_hash、
逐例报告和准入原因。成本分开统计生成 token/费用、回放 CPU/GPU 时间、检查器/
感知服务费用、仿真次数与耗时、总墙钟时间及补采/重构成本。

实验重点：离线修复与真实改善的对应率、CRE 通过后真实回归率、抽样复核被筛除
候选、不同失败类型覆盖率；另做无 CRE、无 ECE、无 PKS、直接仿真筛选的消融。
摘要中的成功率增益和成本下降需以实际实验结果为准，本设计不验证这些数值。
