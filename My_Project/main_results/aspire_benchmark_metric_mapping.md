# ASPIRE 与 Benchmark 指标可观测性映射

本文档只判断原始 ASPIRE 实验记录能否支持 Benchmark 中的指标，不修改 Benchmark 的定义，也不为 ASPIRE 补造技能调用记录。

## 结论

ASPIRE 可以直接提供任务级的物理结果、token 消耗、Agent/tool 交互量、Evo 搜索代数，以及 Fix 与 Evo 的任务级性能差异。

ASPIRE 不能直接提供单个技能的稳定身份、版本谱系、调用事件和局部功能归因。因此，技能生成和技能演化中的部分指标只能报告为代理量，或者标记为不可观测。缺失指标使用 `N/A`，不能写成 0。

这体现的是 ASPIRE 的技能库表示方式限制。Benchmark 的定义保持不变，Ours 通过显式的技能版本、调用和物理效果记录来完整支持这些指标。

## 原始记录能够提供的字段

| Benchmark 需要的事实 | ASPIRE 现有记录 | 可支持的粒度 |
|---|---|---|
| 任务成功与失败 | `aspire/report.json`、`tasks/*/report.json`、`validation/*/trial-result.json`、`heldout/*/trial-result.json` | 任务、seed |
| 组合任务的物理子步骤 | `trial-result.json` 中的 `progress.stages`，以及组合任务的 `subtask_progress.json`、`subtask_events.jsonl` | 子步骤、seed |
| 全流程 token | `aspire/report.json.usage`、各次 `response.json.usage` | 阶段、任务、全流程 |
| Agent 和 tool 交互量 | `usage.agent_invocations`、`usage.tool_calls`、`response.json.tool_calls` | 阶段、任务、全流程 |
| 全局技能库快照 | `actors/*/turn_*/input-manifest.json` 中的 `skill_version`、`skill_files_sha256` | 整个技能库 |
| 技能库更新事件 | `promotions/lift2/skill_promotions.jsonl`、对应的 `changes.patch` | 整库修订、文件改动 |
| Evo 搜索代数 | `tasks/*/evo/search-state.json` | 任务、搜索过程 |
| Fix/Evo 代码差异 | `development/fix_code.py` 与 `evo/evosearch_best_code.py` | 任务级程序 |

现有记录没有稳定的 `skill_id`，也没有 `skill_id -> version -> call -> physical subgoal` 的完整链路。

## 9 个 Benchmark 指标的处理方式

下表中的迁移类三项沿用当前设计中的成功率、token 消耗和交互次数。

| 能力 | 指标 | ASPIRE 状态 | ASPIRE 可以报告的内容 | 最终表示 |
|---|---|---|---|---|
| 技能生成 | G1 SY 技能产出量 | 代理可测 | promotion 次数、非空库更新次数、changed file 数量、patch 增量 | 报告为“库更新事件/任务”，不能称为技能数量 |
| 技能生成 | G2 SAR 跨任务采用率 | 不可观测 | 只能知道后续任务加载了哪个整库 SHA，不能知道某个条目是否被采用 | `N/A` |
| 技能生成 | G3 SUS 技能使用成功率 | 技能级不可观测，子步骤级可测 | 单任务成功率、组合任务各 physical stage 完成率 | 报告为“任务/子步骤成功率”，不能归因成 SUS |
| 技能演化 | E1 SER 技能演化率 | 技能级不可观测，整库修订可测 | 非空 promotion 比例、整库 SHA 变化比例、选中 Evo 程序与 Fix 的 hash 差异率 | 报告为“库修订率”或“选中程序变异率”，不能称为 SER |
| 技能演化 | E2 演化深度或多代推进率 | 技能谱系不可观测，搜索深度可测 | `completed_generations`、`max_generations`、停止原因 | 报告为“Evo 搜索代数”，不能称为技能代际深度 |
| 技能演化 | E3 EFG 演化功能增益 | 技能级不可观测，任务级可测 | Fix 与 Evo 在验证集的任务成功率和组合任务进度差异 | 报告为“Fix→Evo 任务级增益”，不能称为技能 EFG |
| 技能迁移 | M1 迁移成功率 | 任务级可测，技能级不可归因 | 后续任务的成功率、加权子步骤进度、物理阶段成功率 | 作为统一黑盒结果直接比较，避免命名为单技能迁移成功率 |
| 技能迁移 | M2 token 消耗 | 可测，但要注明范围 | Agent invocation、Fix/Evo 阶段和全流程 token | 报告阶段级或任务级 token，保留缺失计量说明 |
| 技能迁移 | M3 交互次数 | 可测，但要注明定义 | Agent 调用数、模型 tool call 数、策略环境工具调用数 | 先固定交互定义，再报告对应层级，不能混用 |

## 每个代理量的具体口径

### G1 的库更新量

可以计算：

\[
\text{promotion rate} = \frac{\text{非空 promotion 事件数}}{\text{已处理任务数}}
\]

它衡量 Coordinator 是否修改了全局 Markdown 库。它不衡量产生了多少独立技能，因为一次 promotion 可以修改多个主题文件，也可以只增加解释、负例或未验证假设。

现有单技能 24 项记录中有 24 次非空 promotion，发生 115 次文件级改动。这个结果应写成“24 次整库更新，115 次文件改动”，不能写成生成了 24 个或 115 个技能。

### G2 的跨任务采用

`input-manifest.json` 中的 `skill_version` 只能证明某个任务看到了某个完整技能库快照。所有 Markdown 条目被整体提供给 Agent，因此这不是某个技能被采用的证据。

ASPIRE 当前记录缺少以下任一字段：

- 被引用的技能条目或 section ID
- 具体技能版本
- 技能调用或代码引用事件
- 技能调用对应的物理子目标

因此 G2 直接写 `N/A`。不能把整库 SHA 在后续任务中出现的次数当作 SAR。

对于 Ours，SAR 仍可按此前方案使用后续全部可用任务作为主口径，操作类别过滤作为补充分析。对于 ASPIRE，A 或 B 都不能解决缺少技能身份和调用事件的问题，因此不为 ASPIRE 选择一个伪造的 SAR 分母。

### G3 的局部功能成功

单技能任务可以从任务终态得到原子目标是否完成。组合任务可以从 `progress.stages` 得到开门、抓取、放置、关门等物理子步骤是否完成。

这些结果能支持：

- 单任务原子目标完成率
- 每类物理子步骤完成率
- 加权子步骤进度

它们不能支持“某个 Markdown 技能被调用后是否成功”，因为策略是整体生成和执行的，日志没有技能边界。结果表中应使用“Task Success”或“Stage Success”，不要命名为 SUS。

### E1 的演化率

整库 promotion 的比例可以统计。它只表示库文件发生了变化。

另一个较有信息量的代理量是选中 Evo 程序相对于 Fix 程序的 hash 差异率：

\[
\text{selected-policy mutation rate}
= \frac{\#(hash(Evo) \ne hash(Fix))}{\text{任务数}}
\]

单技能 24 项中这个比例是 9/24。它和选中 Evo 的 22/24 不同，说明“Evo 被选中”不能直接等价为“发生了实质演化”。

### E2 的深度

`search-state.json` 可以直接统计 Evo 搜索完成了多少代。单技能 24 项平均完成 2.33 代，19 项因开发集全成功停止，5 项达到 5 代上限。

这个数值是程序搜索深度。ASPIRE 的全局技能库没有单技能父子图，因此不能称为平均技能演化深度，也不能计算某个技能继续推进到下一代的比例。

### E3 的功能增益

可以公平计算同一任务内 Fix 与 Evo 的验证集差异。单技能 24 项中，Fix 为 204/288，Evo 为 237/288，任务成功率提升 11.46 个百分点。

这个结果衡量的是“Evo 搜索得到的整段策略程序是否更好”。它不能证明某个技能版本的局部 SUS 提升，因此在表中命名为“Fix→Evo task-level gain”。

### 迁移类指标

如果迁移类指标定义为目标任务的外部表现和成本，ASPIRE 可以直接参与统一比较：

- 成功率使用统一物理评测器的 `task_completed`
- 组合任务额外报告 `progress.stages` 和加权进度
- token 使用 `report.json.usage` 和原生 `response.json.usage`
- 交互次数区分 Agent invocation、模型 tool call 和环境 tool call

如果迁移类指标要求“某个来源技能被目标任务调用后的成功率”，ASPIRE 仍然无法计算。这时应把任务级成功率作为公共黑盒结果，把技能级迁移率标记为 `N/A`。

## 表格中的推荐写法

主结果表保留所有方法都能得到的指标：

| 方法 | 任务成功率 | 子步骤完成率 | token/任务 | 交互/任务 | 墙钟时间 |
|---|---:|---:|---:|---:|---:|
| ASPIRE | 直接值 | 直接值 | 直接值 | 直接值 | 直接值 |
| Ours | 直接值 | 直接值 | 直接值 | 直接值 | 直接值 |

技能生命周期表单独列出可观测性：

| 方法 | SY | SAR | SUS | SER | 深度 | EFG |
|---|---:|---:|---:|---:|---:|---:|
| ASPIRE | 代理值† | N/A‡ | 子步骤代理† | 整库/程序代理† | 搜索代数† | 任务级增益† |
| Ours | 直接值 | 直接值 | 直接值 | 直接值 | 直接值 | 直接值 |

表下注释统一说明：

> ASPIRE 的 `N/A` 表示原始实现没有提供技能级身份、调用和归因记录，不表示该能力为零。带 † 的结果是整库或任务级代理量，不能解释为单技能结果。带 ‡ 的指标需要技能级引用或调用事件，现有日志无法恢复。

## 当前实验的边界

- 单技能 24 项实验从预置经验库开始，SY 只能统计相对于初始快照的增量，而且仍然缺少独立技能单元。
- 组合 Evo 当前目录中 combo25–31 已有完整 promotion 记录，combo32–34 的实验报告尚未完整，不纳入最终汇总。
- 单技能全流程 token 记录包含 33 次缺失计量，使用时应写成已知计量或下界，并保留缺失数。
- ASPIRE 的 promotion 记录和 Evo 候选记录不能合并成一条技能谱系。两者分别描述整库编辑和策略程序搜索。
