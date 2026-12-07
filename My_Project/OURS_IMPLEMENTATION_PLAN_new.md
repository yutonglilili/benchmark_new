# Ours 实现规范：执行、记录工作包与阶段包

更新：2026-12-07。当前协议 `ours-tool-pool-v7-execution-content-packages`。

本文是仓库唯一实现规范。外部任务材料中已确认的定义合并于此；旧实验、冻结包、会话、成绩和选集不迁移。此版按用户要求只进行本地 CPU 验证，不运行真实模型或机器人任务。

## 1. 本版准确采用的要求

本版按用户最新说明，将“执行记录工作包”和“Agent 阶段包”作为两个独立对象。后文的工作包、材料包、Rebuffer 包均专指执行记录包，不再泛指 Agent 工作区内的所有文件。

| 对象 | 包含内容 | 使用方式 |
| --- | --- | --- |
| 执行记录工作包 | 已完成真实执行的 trace、工具调用、输入输出、状态、对应评价、附件、来源、覆盖、统计及自身内容结构 | 通用、不可变、可复用；A12/A4/A5 使用全局包，A3 使用对应方向包 |
| Agent 阶段包 | 阶段职责、工作顺序、交付格式、约束、提示词、本次任务上下文、当前参考程序、工具合同，以及本阶段合法专属资源 | 每次进入阶段时签发；提示和必要阶段上下文一次直接给 Agent，再引用执行记录工作包 |
| Agent 工作区 | 阶段包、只读工作包挂载、本阶段资源、输出和运行辅助 | 运行容器；工作区不是工作包 |

执行记录包内不得出现“本阶段应完成什么”“当前该参考哪个程序”“本轮要交几个候选”等阶段指令，也不得放当前 Pool 目录、待实现候选合同、交付清单、问题定义、fixture 或阶段提示词。记录里的 program/tool version、原 problem/epoch、历史任务指令或合同身份可以作为来源事实保留，但不得转换成当前阶段任务。

程序选择规则保持上一版已纠正的定义：evolution_best 初始为空；非空参考它，为空参考 Fix。本轮候选比较成功率、平均进度，完全同分取候选序号靠前者；本轮优胜与 evolution_best 也比较成功率、平均进度，完全同分换成本轮新程序。终局 validation 仍仅比较成功率，同率选演化历史最优，再由唯一胜者跑 24 个 held-out seeds。

记录工作包本身保存有正文的分级内容：批次事实、trace 正文、工具调用片段及必要附件。阶段提示说明包的用法，阶段启动时可同时展示从工作包直接读取的摘要数据，不能将阶段说明回写进工作包。

原 Rebuffer 的来源窗口、fresh 资格、数量上限、Q 判定与分层采样算法保留。本次因“同一记录快照共用通用包”的要求，将选集从按消费者阶段重新抽取改为按记录快照统一签发；随机键不含消费者 role、problem 或进入阶段时的外轮编号。这个身份变化必须显式版本化，不宣称新选集与旧 role 相关选集逐条一致，旧冻结包不重算。

## 2. 程序演化状态与选择

### 2.1 只需要两个长期程序身份

| 状态 | 含义 | 初始化及更新 |
| --- | --- | --- |
| fix | 本任务冻结的 Fix 程序 | 初始化后不变 |
| evolution_best | 已完成外轮中按开发指标选择的演化历史最优 | 初始为空；每轮正式执行后更新 |

reference 是当前阶段读取这两个状态得到的临时值。本轮 round_best 是一次选择结果；两者不构成额外演化轨道。

程序身份必须指向完整冻结 bundle，包括业务代码、工具准确版本及依赖。A5 修改活动 Pool 后，历史最佳程序已经冻结的依赖仍须可加载，不能把其 alias 重新解释为最新工具。

### 2.2 精确伪代码

~~~python
fix = freeze_fix()
evolution_best = None

# 保留既有 W0：执行 Fix，产生第一批可信开发记录。
w0 = execute_fix_on_development_seeds(fix)

for outer in configured_outer_rounds:
    if existing_stop_condition_is_met():
        break

    reference = evolution_best if evolution_best is not None else fix

    # 原阶段骨架：A12 -> 各问题 A3 -> A4。
    candidates = produce_and_accept_programs(reference)
    if not candidates:
        fail_outer("A4 has no legal candidate")

    # candidates 中的 index 来自已冻结的本轮提交顺序。
    # 可信缓存仍可复用；参考程序原完整 cohort 可继续作比较事实。
    wave = execute_development_matrix(candidates, reference)
    require_complete_official_cohorts(wave)

    def dev_score(program):
        return (
            official_success_rate(program),
            official_mean_progress(program),
        )

    round_best = max(
        candidates,
        key=lambda c: (*dev_score(c), -c.candidate_index),
    )

    best_before = evolution_best
    if evolution_best is None or dev_score(round_best) >= dev_score(evolution_best):
        evolution_best = round_best

    persist_existing_wave_receipt(
        round_best=round_best,
        best_before=best_before,
        best_after=evolution_best,
    )
    run_existing_A5_and_commit_outer()
~~~

两次开发比较都用相同的官方完整开发 seed 集合。成功率和平均进度从原可信终态计算，不能从工作包抽样 trace、工具 pass 比例或 A3 分数计算。

平均进度保留官方已记录值的精度，统一用 Fraction 对已保存十进制值求平均并比较；不加隐含 epsilon，不因为展示四舍五入而判同分，不沿用旧 winner 的 quantize 将不同进度压成相等。A3 的量化 score_q 规则保持原样。官方进度缺失或非法时明确失败，不补零、不忽略该指标。

| 对照 | 结果 |
| --- | --- |
| Fix 2/12；首轮新最佳 0/12 | 首轮新最佳成为 evolution_best |
| best 3/12、平均进度 0.4；本轮 2/12、0.9 | 保留 best |
| best 3/12、0.4；本轮 3/12、0.5 | 更新为本轮 |
| best 3/12、0.5；本轮 3/12、0.4 | 保留 best |
| best 3/12、0.5；本轮 3/12、0.5 | 更新为本轮 |
| 本轮候选 1、2、3 的两项分数都一样 | 本轮选候选 1 |

### 2.3 候选序号必须被保存

候选顺序由 deployment_manifest.program_order 显式保存，不能依赖按 JSON key 排序后的 programs 映射。实现规则：

1. A4 继续交付现有程序目录，不增加 submit.json、计划或排序报告。
2. 提示统一使用 program_01 到 program_05 的目录名；首次验收按目录名排序，给全部目录生成 candidate_index。
3. self_test 和构建共用同一个目录枚举函数。
4. 先编号再过滤不合法程序，拒绝的候选保留原编号，后续候选不重编号。
5. 原 deployment_manifest 增加有序 program_order 数组；保留原 programs 映射。
6. 恢复读取 program_order，检查 index、name、program_id 唯一且与 programs 集合一致。不能缺少顺序时偷偷按 ID 重建。
7. candidate_index 只属于提交和选择元数据，不进入程序 bundle hash，不破坏物理执行缓存。

~~~json
{
  "program_order": [
    {"index": 1, "name": "program_01", "program_id": "EXACT_ID_A"},
    {"index": 3, "name": "program_03", "program_id": "EXACT_ID_C"}
  ]
}
~~~

本轮参选集合由这个合法提交清单确定，不由 wave.fresh 确定。跨轮重复提交相同冻结程序可以复用原可信执行；更新的是本轮选择记录，不需要伪造一个新程序 hash。

### 2.4 恢复和终局

wave 与 outer_receipt 同时保存 round_best、best_before、best_after、选择规则版本及绑定的 deployment manifest 身份。两个恢复入口都恢复 best_after，并核对这些字段在两份记录中一致，不能误恢复成本轮优胜。A12/A3/A4 的“当前程序”等于轮初 reference；A5 入场重新读取更新后的 evolution_best 作为当前程序，旧 reference 仅作本轮对照。每次进入推理都遵守“best 非空用 best，否则用 Fix”。

保留既有无合法候选、UNKNOWN 或 cohort 不完整时的明确失败路径，不加入跳过失败轮或自动补写保底代码。

W0 全成功等既有早停导致未产生演化程序时，evolution_best 仍为空，明确记录“未进入演化”，终局仅有 Fix；不能给 Fix 伪造演化身份。

~~~python
validation_candidates = deduplicate_programs(
    [fix] + ([evolution_best] if evolution_best is not None else [])
)
validation = evaluate_validation(validation_candidates)
require_complete_validation(validation)

if evolution_best is None:
    final_code = fix  # 没有演化程序只免比较，不跳过原单 Fix validation。
else:
    final_code = (
        evolution_best
        if success_rate(validation, evolution_best)
           >= success_rate(validation, fix)
        else fix
    )

persist_selection_before_heldout(final_code)
evaluate_heldout(final_code, original_24_heldout_seeds)
~~~

当前实验 seed 划分为开发 1–12、validation 13–24、held-out 25–48；配置仍是权威，不另造一套 seed 列表。共享评估函数增加明确选择模式，让 Ours 使用以上规则，不能顺带改变 ASPIRE；对比报告记录各自规则版本。

## 3. 完整 Ours 执行架构

~~~mermaid
flowchart TD
    F["Fix 与 W0"] --> R["可信执行记录"]
    R --> B["Rebuffer 内容包"]
    B --> A12["A12 定义问题与评价"]
    A12 --> A3["A3 按问题演化工具"]
    A3 --> A4["A4 生成完整程序"]
    E["演化历史最优或 Fix"] --> A12
    E --> A4
    A4 --> X["真实开发执行"]
    X --> R
    X --> S["本轮选优与更新 best"]
    S --> A5["A5 维护工具池"]
    A5 --> D{"继续外轮"}
    D -->|继续| E
    A5 --> P["正式工具池"]
    P --> A12
    D -->|结束| V["Fix 与 best 做 validation"]
    V --> H["唯一胜者执行 24 seeds"]
~~~

图中 Rebuffer 只生成可复用的执行记录工作包。另由阶段装配器从对应提示模板、控制器状态及合法专属资源生成 Agent 阶段包；二者在 Agent 工作区并列挂载。进入阶段先直接给出阶段提示和必要上下文，再让 Agent 使用所绑定的记录工作包。阶段包可以附带该工作包摘要的原样数据副本，但不修改工作包本体。

下一外轮不继承模型对话。各阶段继续使用独立会话，同方向不同问题的冻结合同、case、critic、epoch 和搜索状态保持独立，这些状态属于阶段包或本阶段资源，不属于方向工作包。

~~~mermaid
flowchart TD
    R["执行记录快照"] --> W["通用全局或方向工作包"]
    T["阶段模板与控制器状态"] --> S["Agent 阶段包"]
    P["问题合同与阶段专属资源"] --> S
    S --> A["Agent 阶段"]
    W --> A
    A --> O["阶段交付"]
~~~

同一记录快照的全局包可先被 A5 使用，再被下一轮 A12/A4 使用；提示、当前参考程序或 Pool 变化不会改变它。产生新的可信执行记录后，签发新的记录快照和工作包。

| 环节 | Agent 做什么 | Host 做什么 | 主要输出 |
| --- | --- | --- | --- |
| W0 | 无新增 Agent 阶段 | 执行 Fix、确认终态、封存记录 | 初始化经验与官方成绩 |
| A12 | 从事实定位能力缺口、明确输出消费者和评价原理；准备必要 target/preparer/critic/fixtures | 授权读取、正式 prepare、冻结 case 与评价绑定、执行原自测 | 1–3 个问题及冻结评价问题 |
| A3 | 在本问题合同内生成三个可区分的新工具实现 | 固定 smoke 自测、完整 case 正式评分、更新原冠军与 READY 状态 | 每问题一个 Top1 |
| A4 | 参考 reference、正式 Pool 与 Top1，生成 1–5 个完整程序 | 结构/导入/合同自测，冻结程序及候选顺序 | 本轮合法程序清单 |
| 真实执行 | 冻结程序使用公开接口与冻结工具 | 按开发 seeds 执行、监控、采证、封存、原 checker 评价 | 原始记录、调用事实与 wave |
| 程序选择 | 无模型决策 | 按第 2 节规则更新 evolution_best | 本轮优胜及历史最优 |
| A5 | 根据实际调用、局部质量、已有效果和任务结果维护 Pool | 执行原子发布事务，保留工具历史版本与原 notes | 下一轮 Pool |
| 终局 | 无新增推理阶段 | 冻结 Fix/best、validation 选择、唯一胜者 held-out | 最终程序和成绩 |

A4 self_test 不执行完整 run_task，不跑 seed，也不把 mock 输入当真实测试。A3 smoke 不输出正式质量排名。A12、A3 的离线结果与完整程序真实执行结果继续区分。

执行端继续沿用现有分工：controller/TaskServices 控制阶段与状态；Stages/ModelCalls 经现有 Codex 或 DeepSeek 后端调用模型；Builder 冻结业务程序、工具与依赖；ExecutionCache/execute_wave 判断完整 cohort 并复用可信执行；NativeTrials/ResidentSlots 将缺少的真实任务分配给现有 GPU workers；Monitor 记录公开调用，原 native scorer 给出任务成绩，原采证与停止收据确认可信终态。此次不改 GPU 调度、resident 生命周期、工具时限、进程 owner 或收尾判定，也不增加一层执行调度平台。

## 4. 执行后的记录怎么保存

### 4.1 按事实性质与包归属保存

| 对象 | 内容 | 权威来源 | 包归属 |
| --- | --- | --- | --- |
| 物理执行事实 | 程序/seed/终态、公开调用顺序、输入输出、异常、scope、capture、附件 | native executor、Monitor、原封存 trace | 通用记录工作包 |
| 真实执行评价 | output_quality、execution_effect、pass/fail/unknown、checker/epoch、measurements | 原 effects.classify | 随对应真实调用进入记录工作包 |
| 离线准备与评测 | 固定case、候选离线输出、正式比较、诊断、历史离线评分 | 原 prepare 与 A3 scorer | 已授权阶段资源 |
| 业务状态 | 本轮参选集、当前参考关系、本轮优胜、best、Pool版本、退出原因 | controller/wave/原事务收据 | 阶段上下文；官方执行成绩本身可作为记录事实 |

工具正常返回不等于输出质量通过；输出质量通过不等于物理目标达成；任务成功也不证明某个工具的独立贡献。

物理记录不可变。质量解释绑定工具版本、registry、epoch、contract 与 interpretation_revision；不能把某次解释永久写成 raw trace 自带的科学真值。

### 4.2 原始公开内容对象

在 native.py 已读取 monitor、但尚未计算最终文件清单和封存 trace 的位置，生成一个确定性的公开内容对象 public_trace.json。复用已在内存中的公开调用和 context，不增加模拟器查询，不运行 checker，不扫描大附件像素。

公开内容对象直接具有下面的结构：

~~~json
{
  "schema_version": "DECLARED_VERSION",
  "execution": {
    "execution_id": "EXACT_ID",
    "source_program_hash": "EXACT_SOURCE_ID",
    "seed": 1,
    "terminal_status": "complete",
    "task_outcome": "failure",
    "progress": 0.0
  },
  "summary": {
    "public_call_count": 0,
    "generated_tool_call_count": 0,
    "call_status_counts": {},
    "recorded_error_counts": {}
  },
  "timeline": [],
  "fragments": [
    {
      "fragment_id": "EXACT_LOCAL_ID",
      "scope_id": "RECORDED_SCOPE_OR_NULL",
      "calls": [],
      "operations": [],
      "public_observations": [],
      "attachments": []
    }
  ],
  "source_binding": {
    "monitor_sha256": "EXACT_MONITOR_SHA"
  }
}
~~~

示意数字不代表实际实验数据。执行头只能在可信终态成立后发布；UNKNOWN、收尾未确认和中断记录继续走原状态路径。

每条 call 保存原 invocation_id、call_no、tool_call_no、call_site、tool version、parent invocation、输入、输出或错误、状态及原 capture 关联。小对象直接是内容，大对象保留准确描述与已授权附件身份。

fragment 的组织单位优先采用已有 consumer scope：共同使用的多个工具输出与该区间操作放在一起，避免把共同效果拆成每个工具的独立收益。无 scope 的公开调用按原调用记录组织。只复用已记录关联，不增加因果推断或新事件分类器。

该文件纳入原 trace 的 files/SHA 封存。它内部绑定 monitor SHA，不嵌入包含自己的最终 trace SHA，避免循环哈希；最终 trace SHA 由外层执行记录携带。

### 4.3 评价结果在原评价出口保存

TaskServices.wave 已调用 effects.classify，并按执行、registry、trace SHA 和解释版本复用 classification。继续在这里保存工具评价，不在 Monitor 中提前评判。

classification 附带适合展示的小事实：准确 subject invocation、goal_kind、状态、reason_code、已有 measurements、checkpoint 和版本绑定。工作包保存其公开记录事实；私有参考值仍留在原受限存储。包内容按固定公开数据边界生成，不随 A12/A4/A5 改写。个别阶段原本有权读取的额外资源由阶段包单独授权，不能借“通用包”扩大其他阶段权限。

物理公开内容与评价对象通过准确 ID 拼接。未记录的关联保持 not_recorded，不能按 seed 相同或数组顺序猜测。

### 4.4 大数据与去重

图像、点云、大数组和快照继续放在原不可变对象/附件存储，通过现有 store_object、link_object 与公共 codec 复用。内容对象内保留 dtype、shape、坐标/单位（仅当原合同有定义）、完整性、来源及直接读取入口。

不为生成摘要反复恢复大数组，不复制多份大附件，不把所有普通标量也拆成 hash 文件。编码、解码、tuple、非有限值与缺失语义保持不变。

同一 execution_id 在多个 wave 被复用，不因此制造第二次物理执行。source_program_hash 与当前合法 view_program_id 分开保存，避免因为缓存视图不同而篡改原执行身份。

同一调用可能同时出现在 timeline 和 fragment，或随共同 scope 展示多处；调用统计按 (execution_id, invocation_id) 去重，effect 按 effect_id 去重，不能把展示位置数或片段数当作真实调用次数。

## 5. Rebuffer 的职责、快照与选择范围

### 5.1 通用包按记录快照生成

Rebuffer 保存可用执行经验，按既定范围选取记录并生成全局/方向工作包。它不读取 Agent 提示词、不接收当前阶段交付目标，也不自动决定下一轮优化哪个工具。

定义记录快照为：用于本次 Rebuffer 构建的已完成 wave/执行记录及其冻结解释身份的有序集合。snapshot_id 来源于这些输入的内容身份，不包含消费者 role、当前 problem、当前参考程序、当前 Pool 活动目录或阶段进入时间。

同一 sampling_seed、task_id、snapshot_id 和 scope 对应唯一选集；scope 为 global 或 direction/Q。复用现有 rng_for 与采样函数，随机键使用这些稳定参数，不再使用消费阶段的 role 或 self.outer。快照内原执行波次当然仍属于来源身份。

采样版本为 `ours-rebuffer-snapshot-scope-v1`。随机键采用 sampling_seed、task_id、snapshot_id 和 global/direction 范围；消费者 role 与进入阶段时的 self.outer 不参与。

| 时点 | 使用什么工作包 |
| --- | --- |
| W0 完成后的 A12/A3/A4 | 使用包含 W0 的记录快照；全局和各 Q 包分别绑定该快照 |
| 第 t 轮真实执行完成并发布正式 wave 后的 A5 | 使用该 wave 发布后实际记录窗口对应的快照全局包 |
| 后续 A12/A4，所绑定的记录窗口和解释身份未变 | 复用该快照同一全局包，不能因 role/外轮入口变化重新抽样 |
| A3 进入某问题或下一个内轮 | 使用所绑定快照对应 Q 的方向包；本问题反馈变化只更新阶段包 |
| A5 修改 Pool 或阶段提示调整 | 只更新阶段状态或阶段包，不修改记录包 |

候选工具离线搜索的新反馈不自动刷新本外轮 Rebuffer 快照；继续沿用原 Rebuffer 的历史纳入时点。同一已冻结快照不重新抽样，缓存命中本身、阶段重连和阶段包重签发不触发重抽样。但正式新 wave 发布若改变近三波窗口、fresh 集合或解释绑定，即使没有新增物理执行，也应形成新快照及对应工作包，不能为复用而冻结原窗口。

### 5.2 保留来源窗口与采样算法

| 来源 | 保留的规则 | 归属 |
| --- | --- | --- |
| 全局 trace | 最近三波 fresh，按原结果/程序均衡方法选取，最多 36 条 | 全局记录工作包 |
| 方向 trace | 原 Q/effect 判定与采样，最多 36 条 | 对应 Q 的方向记录工作包 |
| 方向关联的历史离线评测 | 原关联与采样，最多 72 条 | 已授权阶段的历史评测资源；保留原证据，但移出通用方向记录包 |
| A12 prepare 来源 | 近三波完整允许的 wave.rows/context，包含可信复用 | A12 阶段包授权的 ContextIndex 与准备资源；不并入代表 trace 包 |
| A3 当前问题的固定 case | 原 prepare 后冻结的完整集合 | 本问题 A3 阶段资源，不能放进通用方向包 |

严格采用本次包边界：Rebuffer 工作包只装真实执行记录及其评价；A3 历史离线评测也作为阶段评测资源提供，不再放在 directions/Q/results 中。原 history 函数可以继续返回已选 trace 和关联评测两部分，由 services 分别发布到记录包与阶段资源，不必重写采样算法或删除历史评测。

这次保留的是采样算法、输入资格、窗口与容量；统一随机身份后，新版首次选中的具体 ID 可能与旧版按 role/outer 选择不同。验收要求新版同一快照同一 scope 只有一个固定选集，并由所有消费者复用，不要求新旧不同随机命名空间的选集完全相同。

全局包与方向包分别按原方法选取，方向包不必是全局包选集的子集。五 Q 仍是方向标签，A12 选择 1–3 个问题，A3 使用对应 Q 包；同 Q 多问题共享方向包字节，但不共享问题合同、case、critic 或模型历史。

### 5.3 记录统计与阶段状态分开

工作包可保存由冻结执行来源直接产生的官方成绩、包内抽样统计和历史统计，各自注明范围及分母。不得在工作包标记“当前 incumbent”“本阶段应采用的 best”或“本轮待使用候选”。这些选择关系来自控制器，由阶段包表达。

某版本在包中没有片段不自动意味着未调用。记录包显示其已知调用与本包覆盖；阶段包再将这些事实与当前候选集合关联，不向记录包补造“未测试候选”条目。

代表 trace 包不替代完整 prepare 来源，包内成功比例不替代官方完整 cohort 成功率。

## 6. 执行记录工作包的实体结构

### 6.1 summary 是记录摘要，不是阶段任务书

每份工作包的 summary.json 保存：

1. packet_id、snapshot_id、global/Q 范围、来源波次及记录数量。
2. 来源记录的任务结果和进度统计，明确分子、分母及统计范围。
3. 已记录工具版本的调用、异常、质量/效果状态及覆盖。
4. trace 短表：包内编号、原 execution/program/seed、结果、进度、相关调用/效果数量。
5. 包自身的实际目录、内容完整性、trace/fragment/附件的准确位置。

这里没有阶段目标、执行步骤、交付格式、当前 reference、当前 Pool 目录或候选设计要求。目录和字段语义属于记录的结构说明；如何根据它完成 A12/A3/A4/A5 任务，写在阶段提示中。

summary 不依赖 Agent 对话而独立可读；trace 文件和片段本身都有实际内容，不产生“目录→索引→payload”的额外阅读链。阶段启动时可将 summary 原样作为单独数据块展示，已展示内容不要求重复读取。

### 6.2 全局记录包

记录包在 Rebuffer 中以不可变身份发布，再在 Agent 工作区只读挂载。以下是包自身的相对布局；阶段挂载前缀统一为 inputs/rebuffer/global/。

| 包内路径 | 实际内容 |
| --- | --- |
| manifest.json | packet/snapshot/schema、冻结选集、内容与附件 SHA、来源绑定；只含数据身份，不含阶段能力或提示 |
| summary.json | 整批执行结果、统计范围、工具调用概况、trace 表及实际结构 |
| traces/T01.json | 第一个 trace 的执行头、时间顺序、工具统计、调用输入输出、关联片段与评价 |
| traces/T02.json | 第二个 trace 的同构正文 |
| assets/… | 该通用公开记录包的大附件 |

工作包中不放 brief.md、system prompt、stage_context、当前程序源码目录、当前工具接口目录或阶段交付合同。记录保留原 program/tool/contract 身份，阶段需要源码和完整接口时，由阶段资源按原权限提供。

T01 等短编号在冻结包内一一绑定原 execution_id，跨 A12/A4/A5 复用同一包时编号与正文均不改变；恢复不重编。记录 ID 必须与 packet_id 一起解析，不能把新快照的 T01 当成旧 T01。

一个 trace 通常是一个有完整小值正文的 JSON 文件，按 execution、summary、timeline、tool_summary、fragments 嵌套。fragment 直接包含相关输入输出、公开观察、同 scope 操作、原评价与错误，仅大型附件外置。Reader 可直接投影其中某个 fragment，不要求先读父级文件。

超大 trace 沿用完整导出与分页，尽量按业务片段分页，明确完整性；不能把“导出完整”写成“模型已经看全”。

### 6.3 方向记录包

方向包在工作区挂载为 inputs/rebuffer/directions/Q/，采用相同数据身份和 trace schema。

| 包内路径 | 实际内容 |
| --- | --- |
| manifest.json | 记录快照、方向 Q、原方向选集、内容来源和 SHA |
| summary.json | 方向批次的记录结果、局部效果、工具统计、覆盖及结构 |
| traces/T01.json | 原方向选中的 trace 及对应工具调用/关联操作片段 |
| assets/… | 原方向闭包允许的公开记录附件 |

方向正文沿用 direction_trace 原闭包：effect subjects、consumer event、uses、operations、capture 和嵌套调用。合并现有 trace 结果与 observations 小值内容，不删除工具输入输出，不额外塞入无关 global trace。

方向包不设历史离线 results 目录。原最多72条关联离线评测移到已授权阶段的 historical_evaluations 资源，保留原 epoch 与来源；当前 A3 问题定义、固定 case 集、critic、fixtures、冠军和内轮反馈同样属于阶段包/阶段资源。真实工具执行之后由原 checker 产生的对应质量/效果记录仍随原调用保留在方向 trace 中，不能把这类执行评价一起删掉。

同一方向包不得包含消费者 problem_id 的专属任务指令。记录本身的原 problem/epoch 可作来源身份保留；它们不意味着包被绑定给某一个新的 A3 问题。

### 6.4 工具片段保留，当前候选关联移到阶段包

记录包的工具表覆盖记录中实际出现的准确版本及其片段；首屏不枚举几百个 fragment ID。共同 effect 保留 subjects，任务失败不把所有调用改记为 fail。

阶段包负责把当前候选与已有事实关联：

- 问题来源片段：指向工作包中的原执行，解释能力缺口的证据来源。
- 当前候选合同与用法：属于阶段包，来自冻结工具交付。
- 当前问题正式反馈：属于该问题阶段资源，来源于原正式结果。
- 该候选准确版本的历史真实调用：若已存在，则指向记录包内片段；不存在则明确未有相应记录。

关联只用准确 version、problem/epoch、invocation 和 packet 身份，不按同名 alias 猜测。阶段包可以引用记录包内容，不能为每个候选复制或改写一个“专属全局包”。

## 7. Agent 阶段包与阶段启动

### 7.1 每个阶段有自己的阶段包

阶段包回答“本次做什么、依据哪些阶段状态、交付什么、可以读什么”。记录工作包回答“此前实际发生了什么”。二者由不同生产函数负责，使用不同身份。

| 阶段包部分 | 内容 | 给 Agent 的方式 |
| --- | --- | --- |
| 阶段规则 | 职责、工作顺序、交付格式、限制、科学边界、工作包用法 | common＋对应角色模板组成 system prompt，一次完整给出 |
| 本次阶段上下文 | 当前任务、reference、轮次、问题身份、必要合同、比较和交接 | 渲染为 brief/user prompt，一次给出必要内容 |
| 阶段专属资源 | 合法源码、完整工具接口、context/case、prepared 状态、critic/fixture、反馈等 | 在阶段资源目录按权限发布；大内容不必全塞初始上下文 |
| 工作包绑定 | packet_id、snapshot_id、global/Q、挂载位置、准确读取示例 | 随阶段提示提供直接入口；正文仍属于独立记录包 |
| 内部能力与状态 | 原 capability、stage_context、task_packet、运行时和自测绑定 | Host 使用，不作为另一套必读导航 |

阶段包主要是 Host 的签发单元，不要求 Agent 写新报告或提交新文件。common 与角色模板直接进入 system prompt；brief、A4 必需完整业务源码、A3 必需冻结合同与正式比较直接进入本次初始上下文。大型 case、源码附件及动态状态继续按需读取，不能为“一次给提示词”把所有大数据硬塞上下文。

### 7.2 四阶段固定绑定

| 阶段 | 阶段包里的专属内容 | 使用的记录工作包 |
| --- | --- | --- |
| A12 | 能力问题定义任务、当前参考程序身份/成绩、当前 Pool 短目录、前轮维护事实、合法 ContextIndex/参考能力、交付与准备规则 | 当前记录快照的全局包 |
| A3 | 本问题完整冻结合同、评价定义、固定 smoke、三个候选交付要求、冠军与正式比较、本问题 case，以及原授权历史离线评测 | 同一记录快照中对应 Q 的方向包 |
| A4 | 完整参考程序业务源码、正式工具与候选合同、短交接、程序生成要求、候选编号与自测规则 | 当前记录快照的全局包 |
| A5 | 当前 Pool、待维护候选、程序选择结果、本轮真实统计、原 notes、维护权限与交付格式 | 最新已完成记录快照的全局包 |

A12/A4/A5 的提示与阶段资源不同，但同一快照绑定的是同一份全局记录包。A5 使用正式 wave 发布后的实际快照；后续 A12/A4 若记录窗口与解释绑定未变就复用它。A3 同 Q 多问题复用方向包，问题合同、case、critic、反馈及会话各自独立。

A12/A4 的 lightweight_packet 已使用统一记录包挂载，不生成带不同角色内容的全局包。A3/A5 既有历史源码或特殊附件权限通过各自阶段资源保留；不因此给 A12/A4 扩大权限。A3 case 仍 api=None，A4/A5 不获得离线 case 或私有参考。

### 7.3 阶段工作区的并列布局

以下目录明确属于阶段工作区，不能整体称作工作包：

| 工作区位置 | 所属对象 |
| --- | --- |
| inputs/stage/system_prompt.md | 阶段包：本次冻结的阶段规则文本，直接注入而非要求 Agent 再读 |
| inputs/brief.md | 阶段包：本次任务上下文、交付和工作包绑定 |
| inputs/stage/resources/… | 阶段资源：源码、合同、prepared/cases、feedback 等；可保留现有物理位置，只须归属与注册明确 |
| inputs/task_packet.json、inputs/stage_context.json | 阶段包内部注册、动态绑定和自测信息 |
| inputs/rebuffer/global/… | 独立全局记录包的只读挂载，供 A12/A4/A5 使用 |
| inputs/rebuffer/directions/Q/… | 独立方向记录包的只读挂载，供 A3 使用 |
| outputs/submission/… | Agent 本阶段交付，既不属于记录包也不是初始阶段包 |

不为目录整齐搬动冻结记录或运行中缓存。上述 stage/resources 是逻辑归属，现有 cases/source/helper 的合法物理路径可以继续用；提示、注册与实际路径必须由同一发布结果生成。

### 7.4 阶段启动的具体顺序

1. Controller 确定当前阶段状态，并按 best 非空/为空规则确定需要参考的程序。
2. 按已完成记录快照取得 global 或 Q 工作包；存在就验证复用，不因进入新阶段重新抽样。
3. 组装本阶段提示、必要上下文和合法专属资源，绑定工作包 ID/版本与权限。
4. 一次发送阶段 system prompt 与必要 user context。为保留首屏批次事实，可另附工作包 summary 的原样数据块，明确标为执行记录摘要；这只是读取展示，不把阶段信息写入记录包。
5. Agent 按阶段任务直接批量读取相关 trace/fragment 或阶段资源，完成交付。
6. 阶段动态 prepared 状态和正式反馈进入阶段资源；只有按原记录纳入时点产生新的经验快照，才签发新的 Rebuffer 工作包。

阶段提示中的通用读法保持简短，例如：“本次任务见本阶段要求；绑定的记录工作包包含历史执行事实。先利用已给批次摘要定位相关 trace，需要细节时批量读取正文或片段；不要重复读取已给提示与摘要。当前候选合同/问题反馈见本阶段上下文，不将历史记录当作当前指令。”

### 7.5 A12 顺序与 A3 反馈归属

A12 的短提示规定：先从当前任务和执行事实定位能力缺口与输出消费者，明确输入输出和评价原理，再批量补必要证据；完成 target/preparer，正式 prepare，完成 critic/fixtures，自测后提交。判断写入已有交付，不新增长推理报告。这段工作顺序只在 A12 阶段包中出现。

A3 首屏比较和 feedback 从正式 result_rows/candidate_summary 生成，保留版本、inner、eligible、score_q、READY、完整分母、拒绝/缺证据及合同错误。它们绑定当前问题/epoch，存于 A3 阶段包或资源，不放进通用方向包。

不使用 summaries[-3:] 作为正式候选表；三实现整组通过后才登记版本，交付尝试状态和已正式评分候选分别展示。原已授权诊断的小值直接内联到阶段 feedback 正文，保留原抽样，仍不能用诊断样本推算总体。

### 7.6 简短交接与维护归属

Top1 给 A4 的版本、用途、输入来源、覆盖/退出原因与 known_issues，由 Host 组成本阶段交接上下文。A5 的 Pool 变更、已有 notes 和观察/假设区分，进入下一 A12 阶段包。它们不写回全局工作包，避免同一记录包随维护决策或提示变化而变化。

## 8. 统一读取工具，保持两类数据归属

继续复用 packet_read，不因“两个包”新增两套工具。名称不决定归属：该工具可读取当前阶段授权的记录包和阶段资源，但注册表明确每项来自哪一类对象。

| 查询类别 | 数据来源 |
| --- | --- |
| records：trace/fragment | 已绑定的 global 或 Q 记录包正文 |
| 批次记录摘要 | 记录包 summary.json |
| sections：contract/feedback/交付等 | 当前阶段包或阶段资源 |
| tools/source | 阶段包授权的准确接口、源码及依赖 |
| cases/materials/prepared/stage_status | 原阶段特有授权与动态状态，不属于通用 Rebuffer 包 |

统一 Reader 示例：

~~~python
# A12/A4/A5：读取当前绑定的同一全局包内两条记录。
packet_read({"records": ["global:T01", "global:T04"]})

# A3：直接读取对应方向包的某个工具片段。
packet_read({"records": ["direction:manipulation:T02:F03"]})

# A3：这是阶段资源查询，不是在读方向工作包的任务指令。
packet_read({"sections": ["contract", "feedback"]})
~~~

records 通过阶段绑定解析到准确 packet_id，映射到已发布文件/fragment；不能接受任意 Host 路径或查询表达式。文件直接可读，工具只是批量和有限投影入口。

trace/fragment 小输入、输出、操作、measurement 与错误在记录正文里已组装；阶段 feedback 也在其本体中组装已授权诊断。两者都不让模型追逐内部 payload 链，但不能因此合并成一个混合工作包。

角色授权放在阶段 capability 中。记录包有自己的不可变数据身份，阶段包有自己的提示/上下文/资源身份，阶段能力绑定二者。可以复用现有 identity/publish，不新增独立版本服务。更换提示只改变阶段身份；更换记录包使其消费者的输入绑定变化。summary/full、next_query、source/export版本与完整导出语义继续保持。

删除 overview、outer_facts 等重复业务导航前，先迁移所有调用者；真正有用的执行统计归记录包，阶段任务/当前程序/交付要求归阶段包。历史冻结工作区不重写。

## 9. 从生产到使用的两条链

### 9.1 执行记录链：只生产通用事实

| 时点 | 生成内容 | 去向 |
| --- | --- | --- |
| 可信物理执行完成 | public_trace、公开调用/片段关系、附件描述及原终态 | 不可变执行记录 |
| 原 wave 评价完成 | 绑定准确工具/epoch 的 effect、小指标、官方程序成绩 | 不可变评价记录 |
| 形成已完成记录快照 | 冻结来源集合与解释身份 | Rebuffer snapshot |
| 按快照/global或Q选择 | 选中记录、固定短编号、批次事实、trace正文与附件 | 通用记录工作包 |
| 任一合法消费者进入 | 验证 packet_id 并只读挂载 | 复用同一包，不重算、不改写 |

生产端的 execution/timeline/fragments/calls/operations/effects 字段与工作包一致。global 组织选中 trace 的公开正文；direction 按原 Q 闭包组织相关片段。构建过程不读取阶段提示、当前 reference、当前候选目标或交付格式。

### 9.2 阶段链：组装提示与本次上下文

| 时点 | 生成内容 | 去向 |
| --- | --- | --- |
| 进入阶段 | 角色模板、职责、阶段状态、参考程序、工具目录/合同、工作包绑定 | 本次 Agent 阶段包 |
| prepare 成功 | 本问题固定 case、合同、来源、覆盖与动态状态 | A12/A3 的原合法阶段资源 |
| A3 正式评分完成 | 当前问题正式比较表、冠军、原诊断正文 | 下一 A3 内轮阶段上下文及交接资源 |
| 读取原方向关联历史评测 | 原规则选出的最多72条离线结果及来源 | 已授权阶段的 historical_evaluations 资源；不进入方向记录包 |
| Top1 交接 | 原版本、用途、覆盖/退出原因和 known_issues | A4/A5 阶段包 |
| A5 发布事务 | Pool 活动状态、已有 notes、维护事实 | 下一 A12 阶段上下文 |

真实执行中的工具调用及其对应质量/效果评价进入记录链；离线候选搜索、准备 case、问题合同、fixtures、正式比较和历史离线评测进入阶段资源链。二者都保留原数据与来源，但不把整个阶段目录归档成通用工作包。

### 9.3 存储与发布

沿用现有 objects、SHA、publish、link_object 和冻结绑定。Rebuffer 发布不可变包，阶段装配器挂载包并组装自身资源；不需要数据库、缓存服务、模型摘要器或新的调度平台。

通用公开包正文不随消费者裁剪或改写。额外敏感资源、历史源码或问题特权能力保留在阶段授权资源中；不因复用包而扩大读取权限。阶段目录里的只读链接可以不同，工作包内容身份和内部相对路径保持一致。

复用旧物理执行时，可从已验证原 monitor 一次生成独立公开派生对象，绑定原 trace SHA 和展示版本；不改旧 trace、旧包或旧 winner。历史只读查看仍使用原签发内容，不按新版规则重算历史选集。

## 10. 实现入口

| 职责 | 代码 |
| --- | --- |
| 两层开发选择与恢复 | `controller.py`、`records.development_scores/select_evolution` |
| 原目录编号与顺序恢复 | `delivery.program_folders/program_order`、`services.programs` |
| 原生公开内容 | `native.py` → `rebuffer.public_trace/externalize`，封存到原 trace.files |
| 快照、选集、内容发布 | `rebuffer.snapshot_identity/get_packet`；沿用 `records.history` |
| 阶段资源装配 | `TaskServices.record_packet/packet/analysis_packet` |
| 提示与初始上下文 | `agent.Stages`、`views.task_packet/render_brief`、角色 prompts |
| 统一批量读取 | `packet_reader.Reader`、`robolab/benchmark/stage_tools.py` |
| 正式候选反馈 | `search.ProblemSearch.score_all`；交付错误与正式候选分列 |
| 终局独立评测 | `evaluation_selection.py` 的显式 `selection_mode="success_only"` |

执行内容 schema 为 `ours-public-execution-v1`，开发选择版本为
`ours-dev-success-progress-new-on-tie-v1`，Ours 终局选择版本为
`ours-validation-success-only-tie-evolution-v1`。ASPIRE 继续用原终局模式。

记录包实际发布在任务目录 `rebuffer/<稳定身份>/`，manifest 最后发布；
`TaskServices` 将同一组已发布文件映射到工作区的 `inputs/rebuffer/...`。
发布与挂载边界使用现有 SHA、不可变 publish 和对象硬链接；阶段与 Reader
复用既有 capability，无额外验证服务、兜底程序、评分器或调度层。

`inputs/overview.json` 与 `inputs/outer_facts.json` 不再生成，当前入口集中在
已直接注入的 brief、task_packet 注册和记录包 summary。

## 11. 本地验证与运行边界

CPU 回归入口：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests
```

`test_execution_packages.py` 覆盖可空 best、两层比较、精确进度、候选原编号、
缓存选集、validation 模式隔离、先保存选择再派发唯一 held-out 程序、
快照稳定复用、cache-only wave 推进、共同 scope/嵌套调用/操作闭包、
原始零值与缺失语义、批量 trace/fragment 读取、权限与内容篡改拒绝、
大 codec 附件在不恢复数组时发布。

已有 CPU 测试继续覆盖 A12 准备与动态状态、A3 固定分母与 READY、
A4 结构/导入自测、Pool 发布与历史依赖、原生执行可信终态与恢复。
模型传输、物理环境和 GPU 在测试中使用既有 fixture；本次不启动真实任务。
测试结果属于工程验证，不作为新的真实任务成绩或运行效率收益。

本次完整 CPU 回归 **442 项通过**，最终代码的相关复验 **53 项通过**；
静态编译与 `git diff --check` 通过。验证记录位于
`/data-training/lyt/outputs/ours_execution_packages_cpu_92a1edf4db/validation/`，
夹具装配与读取测量位于同目录的 `metrics/metrics.json`。未执行真实任务。

## 12. 保留的项目统计与模型边界

### 1.4 项目唯一的 token 与费用统计口径

本节适用于项目内 Ours、ASPIRE、CAP-X 的新增用量报告及比较。历史表保留原数值，并注明是否已按本节复核。金额同时标明计量范围和凭据。

| 账目 | 统计规则 |
|---|---|
| 计数单位 | 分列逻辑阶段、控制器发起的 turn、提供方模型响应。修订、重连或压缩产生的新模型响应按实际收据归属原任务和阶段；一次读文件或一次 HTTP 事件本身没有可入账的 token 数。 |
| 去重与归属 | 先对整个统计范围的原生响应去重，再按模型、任务、阶段、turn 汇总。在同一提供方的同一实验账本里，每个 response_id 只取一次单响应 usage。跨目录、拷贝、恢复记录或跨报告合并前先核对是否共享原收据。同号不同用量隔离核查。读取 Codex 的 token_usage_record.payload.usage；turn/thread 累计值、阶段和作业封装仅用于归属与对账。其他运行时优先使用等价的逐请求提供方收据；只有累计数时单列其覆盖范围。 |
| 输入 | 已知总输入中，命中输入 = cached_input_tokens，未命中输入 = input_tokens 减命中输入。缺少命中明细则保留输入总量、单列未拆分量。另有缓存写入收费的提供方须按其账单划分对应桶。 |
| 输出 | 已知总输出包含 reasoning_output_tokens；其他输出 = output_tokens 减推理部分。缺少明细单列未拆分输出。含工具调用参数的生成内容也可能在其他输出中。总 token 只加 input_tokens 和 output_tokens。 |
| 金额 | 对 DeepSeek 三档费率，分别用命中输入、未命中输入、全部输出乘对应的每百万 token 单价，再除以一百万。按提供方、实际模型或部署别名、账户适用费率、币种和响应发生时的有效期匹配。附价目来源。只合计同币种金额；已计量费用、小计覆盖的响应数和未定价响应分列，未知单价留空。实付金额单列提供方账单，反映折扣、赠额等账户结算。 |
| 缺口与比较 | 中断、缺收据、冲突、未归属、缺费率或提供方账单有差额时，给出已知部分和缺口，避免用零代替未知。报告清楚标明任务、种子、是否包含 Fix、演化、评估与协调器开销，及是否跑完。共享作业只分摊一次，无法可靠归属的保留在“未归属”。 |

项目的 Codex 复算入口为 `python scripts/reporting/codex_cost.py RUN`，其中 RUN 包含 `runtime-storage/codex`。可传 `--tariffs FILE`；每条价目含 `model`、带时区的 `from`/ `until`（左闭右开）、`currency`、`source` 和每百万的 `cache_hit`、`cache_miss`、`output`。统一使用本次部署的费率。工具返回实验、任务、阶段及 turn 的已知用量，以及有依据的费用小计。ASPIRE 共用协调器的 turn 需用其任务收据另行归属；缺乏证据时保留为未归属。

Codex Host 工具计时记录所有已进入回调的尝试，包括抛出异常及取消，单列 is_error/error_type；开始前已经取消而未准入的调用不算执行。工具错误不是新增模型响应或第二份 token 账单。旧日志没有记录的工具耗时保持未知，不从当前修复补造历史值。


当前 A12 阶段归属为 `outer_XX/analysis`，A3 为 `outer_XX/problems/pXX/inner_0N`；准备和 self_test 的工具时间归入同一 A12，计量收据仍按 response_id 去重。准备子任务的资源期限不另计一份逻辑阶段或 3000 秒预算；连接恢复只消耗原剩余预算。物理时间分开保留首次 resident 启动、每 trial 程序准备/reset/活动策略/采证收尾与服务退役；常驻服务总寿命不能重复摊入每 trial，也不能把并行工作时间之和称作任务墙钟。native-response.json 的 resident_metrics 记录请求边界和 prepare_program 耗时，既有原生事件及 facts.collection 仍保留。本次 v5 开门单任务的实际 token、耗时及缓存用量见 §15.3–§15.4；未提供适用费率，不给出费用金额或新版节省收益结论。


### 1.5 当前模型入口与依赖边界

本次选定 Codex CLI + DeepSeek API。模型参数唯一默认来源为 configs/models/codex_deepseek.yaml：deepseek-flash、https://api.deepseek.com、DEEPSEEK_API_KEY、Codex 0.170.0；上下文、推理、预算及工具期限维持现值。优先级仍为 profile 默认 < 该 profile overrides < model 直接字段。Ours 无 --config 时选择普通静态 configs/benchmark/ours_default.yaml，任务/GPU/workers/视觉服务/导航缓存/部署资源与通用 default.yaml 相同；其他方法仍用通用默认，显式 --config 优先，status 不解析配置。node4 preset 仅改为 codex_deepseek 并移除 Qwen 模型覆盖，不改变其资源。start_ours_campaign.sh 只转发 run --architecture ours，不再叠加模型默认或新参数。

实际链路是 ModelCalls → model_job → model_runtime → run_codex_task → Codex app-server → 所选 DeepSeek endpoint；无 Harness 包装或自动回退。prepare_cases/self_test 保留 Codex 动态工具返回格式。model_runtime 集中维护选中后端的源码/环境分支；递归收集后再过滤未选后端文件。Codex 的解析、plan、环境、preflight 和退出不读取 DSH/npm/Qwen 安装，不导入未选 Harness；共享 harness_model_pool 和端点租约/排队/亲和变量保留，感知/机器人/预算仍共享。选中后端必要文件缺失直接报错。两后端隔离命令统一复用现有 configs/harness/native/coreutils/ls 及其 manifest；这是共享的静态 GNU 工具，均进入源码、阶段与物理指纹，不要求 Harness JS/npm/Qwen 安装，不依赖本机异常的 /usr/bin/ls。退出只清理当前已导入且选中的模型运行时。resolved.json 保存实际模型/源码配置，run.json、invocations 和模型响应保留不含密钥的 model_route（profile/provider/name/endpoints/版本）。Harness 旧实验不能自动续接 Codex。

新运行的根 resolved.json 记录初始生效配置；恢复保留该历史原件，将本次生效的源码/资源配置另存 invocations/<本次身份>/resolved.json，并由 run.json 和 invocations.jsonl 的 resolved_config 指向它。两者均是运行收据，不是第二个默认配置来源。资源占用统一由 benchmark.read_effective_run_config 跟随 run.resolved_config，在 run 状态和 flock owner 验证后读取。仅字段缺失的 legacy run 使用根配置并应用原 GPU 覆盖；显式空值、越界、丢失、结构错误或 allocation 矛盾均报错，不回退 frozen 配置。历史实验身份消费者仍读原文件，不重算其 config_sha256。

当前 Ours Codex requested/effective：context_window=131072、自动压缩阈值 104857 确实写入私有 Codex 配置；远端实际容量尚未实测。max_tokens=20480、temperature=1.0 和 request_seconds=300 保留配置声明，但本路径 enforce_output_budget=False，既无适配器软提示也无原生 output cap，temperature/thinking cap 未应用，300 秒不是新 RPC 硬截止。三个 applied/enforced 标记仍为 false，阶段 3000 秒和现行工具期限不变。native/stage/job envelope 仍是不同层级，每个最终 response 路径只有一个发布者；RPC、usage baseline/checkpoint、原始 rollout 和逐响应收据保留。异常结算与正常结算共用当前 call/thread/turn 去重，保留已知增量与未知窗口，不补造执行结束时间，不叠加 checkpoint/wrapper 账单。
