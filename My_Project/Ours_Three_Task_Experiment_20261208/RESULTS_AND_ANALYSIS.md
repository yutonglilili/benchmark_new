# 三任务结果、成本与失败原因

整理日期：2026-12-08。分析对象为本次已完成 Ours 实验，以及 12 月 7 日、12 月 2 日两次已完成 Ours 和 ASPIRE 的相同三个任务。中断的试启动不混入本次结果或 token 主表。

## 1. 成功率差在哪里

| 方法 | task_15 放杯入已打开橱柜 | task_12 开门 | task_11 开抽屉 | 总成功率 |
| --- | ---: | ---: | ---: | ---: |
| 本次 Ours（12/08） | 4/24，16.67% | 11/24，45.83% | 0/24，0% | 15/72，20.83% |
| 上次 Ours（12/07） | 1/24，4.17% | 4/24，16.67% | 1/24，4.17% | 6/72，8.33% |
| 旧版 Ours（12/02） | 15/24，62.50% | 6/24，25.00% | 23/24，95.83% | 44/72，61.11% |
| ASPIRE | 0/24，0% | 6/24，25.00% | 21/24，87.50% | 27/72，37.50% |

本次比 12/07 多成功 9 次，比 12/02 少 29 次，比 ASPIRE 少 12 次。相对于 12/02，三个任务分别变化 −11、+5、−23；相对于 ASPIRE 分别为 +4、+5、−21。**整体退化主要来自抽屉，抓杯相对 12/02 也明显退化，开门则有改善。**

四种方法每任务 heldout 均使用 seed 25–48，但这里每个版本只有一次搜索实验。相同 seed 不保证逐帧物理过程、服务时延或搜索随机性完全相同，不能把分数差全部归因到某一处架构修改。

依据：[汇总表](results/success_rate_comparison.csv)、[288 条逐 seed 结果](results/heldout_per_seed_all_methods.csv)。

## 2. 先区分进化候选和最终选中策略

| 本次任务 | 各外轮 best development（分母 12） | 初始策略 validation | 最终进化策略 validation | 选中策略及 heldout |
| --- | --- | ---: | ---: | --- |
| task_15 | 3、4、4、4、8 | 2/12 | 1/12 | 初始 Fix；4/24 |
| task_12 | 3、3、6、6、6 | 1/12 | 4/12 | 进化策略；11/24 |
| task_11 | 0、0、0、0、0 | 0/12 | 0/12 | 平局按规则选进化策略；0/24 |

task_15 的最终进化策略在 development 达到 8/12，却在 validation 只有 1/12，因此没有进入 heldout。不能把最终 4/24 写成该进化策略的 heldout 成绩。task_11 的选择遵循原有平局规则，没有因为分析结果更换策略。

依据：[15 个外轮记录](results/current_rounds.csv)、[候选得分](results/current_program_scores.csv)、[验证选择表](results/current_validation_selection.csv)、[冻结策略索引](programs/inventory.json)。

## 3. Token 对比与统计口径

统计采用原生 provider `token_usage_record`，按 `response_id` 去重，`total = input + output`。缓存命中计入 input，reasoning 已包含在 output，不能再次相加。这里比较 token 使用量，不推算货币账单。

| 任务 | 本次 Ours 已知量 | 12/07 Ours | 12/02 Ours | ASPIRE Evo，含 coordinator |
| --- | ---: | ---: | ---: | ---: |
| task_15 | ≥71,262,243 | 80,465,775 | 221,478,151 | 43,964,659 |
| task_12 | ≥89,366,329 | 83,081,708 | 255,674,575 | 29,462,859 |
| task_11 | ≥102,698,049 | 95,610,578 | 109,888,119 | 37,753,198 |
| 合计 | **≥263,326,621** | **259,158,061** | **587,040,845** | **111,180,716** |

本次已知量比 12/07 高 1.61%，比 12/02 低 55.14%，至少是 ASPIRE Evo 的 2.37 倍。由于本次 4 个阶段 usage 不完整，55.14% 只是按已知记录计算的差值，不能作为完整账单的最终节省率。缺失阶段为三个任务的首外轮 A12，以及 task_11 首外轮 A4；已记录消耗保留，未知部分没有估算或填零。

本次 input 259,519,554，其中 cache hit 242,425,856、cache miss 17,093,698；output 3,807,067，其中 reasoning 2,166,369。完整拆分见 [comparison.json](tokens/comparison.json)。

本次各角色消耗如下。A12 为问题分析与 target / critic 定义，A3 为局部能力候选，A4 为完整策略组合，A5 为执行后分析。单位为 token，`≥` 表示该角色有不完整阶段。

| 任务 | A12 | A3 | A4 | A5 |
| --- | ---: | ---: | ---: | ---: |
| task_15 | ≥35,181,103 | 11,401,922 | 18,987,625 | 5,691,593 |
| task_12 | ≥33,451,385 | 24,953,357 | 23,680,985 | 7,280,602 |
| task_11 | ≥38,425,455 | 21,425,447 | ≥32,790,317 | 10,056,830 |

跨三版逐角色对比见 [role_comparison.csv](tokens/role_comparison.csv)，每一个 agent 阶段见 [ours_agent_stages.csv](tokens/ours_agent_stages.csv)，外轮汇总见 [ours_outer_rounds.csv](tokens/ours_outer_rounds.csv)。

Ours 三版主表均从共享 Fix 之后计量。ASPIRE 主表使用对应三任务的 Evo actor + coordinator，包括 final diagnosis 和 findings；共享历史 Fix 为 130,161,143，单列保留。ASPIRE Fix + Evo 为 241,341,859；给本次 Ours 分摊同一 Fix 后为已知 ≥393,487,764，这不是本次重新执行了 Fix。ASPIRE 原整批实验包含其他任务的失败，本表只取阶段完整的目标三任务。

各版搜索工作量不同：本次 81 个阶段，12/07 为 76 个，12/02 为 128 个。已消耗 token 的拒收阶段也计入成本；ASPIRE 阶段不能与 Ours agent 一一等同。依据：[scope.csv](tokens/scope.csv)、[ASPIRE 阶段表](tokens/aspire_agent_stages.csv)、[对账记录](tokens/validation.json)。

## 4. 抽屉：局部判据通过，完整动作仍然失败

### 4.1 局部成功没有转化成任务成功

抽屉 12 个局部问题全部以 `READY` 结束，但全部 216 次 development 的任务成功数为 0。最终选中策略 heldout 调用了 159 次生成工具，其中夹持工具 24 次、导航工具 135 次，任务仍为 0/24。工具被调用、局部 critic 通过，均不能替代完整任务结果。

最后一版 pinch critic 检查接触点贴合点云、夹爪宽度、中点和正交关系；实际策略消费者额外要求两接触面的局部法线相向。对原记录点云和候选输出套用冻结消费者公式，24 组输出中有 **20 组被 `same_facing_surface_normals` 拒绝，只有 4 组通过该项 guard**。通过该 guard 也不等于物理夹持成功。

这是数据输出的可用性定义与消费者判定不一致的直接证据。该审计只重算已记录输入上的几何公式，没有执行候选工具、策略或仿真。点云大附件没有复制，归档保留逐 seed 审计结果、公式来源及对应 critic。

依据：[问题记录](analysis/problems.csv)、[24 组 pinch 审计](analysis/drawer_pinch_guard.csv)、[critic](contracts/drawer_pinch/critic.py)、[消费者策略](programs/ours_20261208/task_11/policy.py)、[提取脚本源文](tools/extract_diagnosis_from_original_runs.py)。

### 4.2 控制策略的停止目标与完成目标有差距

本次最终策略默认 `arm_first`，`enough_m = 0.09`，机械臂拉动累计 TCP 位移达到该值便停止；该位移不是抽屉实际打开距离。底盘补拉只在测得抽屉位移小于 0.020 m 时触发，而正式任务要求抽屉打开至少 0.18 m。中间可能出现“已经拉动一点、尚未完成、也不触发底盘补拉”的区域。

最后几种候选虽然切换了 arm / base / cycle 顺序，仍共享较短的停止目标。策略 `reach()` 两次尝试后可以带残差返回，夹持流程没有使用最后一次落位返回值决定是否继续闭爪。heldout 中可配对的 190 次 `move_hand` 请求与实测位置，有 45 次残差超过 4 cm；这是动作次数，不能解释为 45 个独立失败任务。

旧版 12/02 抽屉策略使用较直接的观察、靠近、夹持、底盘拉动链路，目标为 0.19 m，development 12/12、validation 11/12、heldout 23/24。ASPIRE 的实际生效拉动目标为 0.24 m，并为导航、落位和拉动分配阶段时间预算；它从 development 中“已打开约 0.154–0.158 m、仍无任务奖励”的反馈继续延长拉动，最终 heldout 为 21/24。

这些材料支持优先修正完整动作链、完成条件及时间分配。它们不能证明只改 9 cm 参数就能恢复全部成功；正式任务阈值属于事后审计材料，不应直接作为新的训练输入调参。

依据：[本次策略](programs/ours_20261208/task_11/policy.py)、[12/02 策略](programs/ours_20261202/task_11/policy.py)、[ASPIRE 策略](programs/aspire/task_11_evolution.py)、[成功定义](contracts/task_11_success_definition.py)、[逐 trial 动作统计](analysis/drawer_trials.csv)。

### 4.3 超时降低了搜索有效性，但不能解释全部失败

抽屉 216 次 development 中，93 次达到固定 300 秒策略执行上限，占 43.06%，均已计失败。它们有完整回执，不是结果丢失。最终 validation 和 heldout 的抽屉执行全部正常结束，成功数仍为 0，因此不能把全部失败归因到 GPU 压力或超时。

本次真实部署的新增完整策略数量依次为 18、16、17；12/02 为 25、25、10；ASPIRE 每任务 40。抽屉本次候选多于 12/02，仍全部失败，说明候选数量本身不足以解释差距。

依据：[93 次超时表](evidence/task11_development_timeouts.csv)、[原 summary 终止文本摘录](evidence/task11_timeout_summary_excerpts.json)、[完成审计](evidence/completion_audit.json)、[机器可读结论](analysis/findings.json)。

## 5. 抓杯：开发集改善没有泛化，策略族也发生偏移

12/02 最终进化策略的 development 为 7/12，validation 为 7/12，heldout 为 15/24。本次进化策略 development 为 8/12，validation 却只有 1/12，最终回到初始 Fix，heldout 为 4/24。提高开发集 best 分数没有对应到稳定的验证收益。

旧版成功策略采用侧向抓取、较短搬运和分段插入。本次首外轮 grasp target / critic 将向下接近写入局部要求；最终进化策略 validation 中的 31 次抓取调用，没有水平接近，21 次接近竖直方向，18 次出现 `OBJECT_NOT_RETAINED_AFTER_LIFT`。这些计数单位是调用，同一 trial 可有多次调用，不能把 18/31 当作任务失败率。

这表明局部几何条件把搜索集中到了较窄的抓取方式，且与真实保留物体的结果存在落差。最终进化策略 development 的 27 次抓取调用中，API 报告抓取成功仅 4 次，但整任务有 8 个成功 seed，再次说明局部 API 代理信号与任务评分不能混用。现有材料支持检查抓取策略约束和开发到验证的泛化，不能单凭一次搜索认定向下接近约束是全部退化原因。

依据：[抓取逐调用表](analysis/cup_evolution_grasp_calls.csv)、[抓取汇总](analysis/cup_evolution_grasp_summary.json)、[本次局部 target](contracts/cup_grasp_plan/target.json)、[critic](contracts/cup_grasp_plan/critic.py)、[本次未选中进化策略](programs/ours_20261208/task_15/policy.py)、[旧版选中策略](programs/ours_20261202/task_15/policy.py)。

## 6. 架构层面的判断边界

三任务初始 Fix 的业务代码相同；核对的 task inputs、资产和模拟器版本相同。这排除了明显的初始策略或任务资产替换，但不等于证明运行时延和逐帧物理过程完全一致。

12/02 最终选中策略在三个任务 heldout 中的生成工具调用次数均为 0；本次为 0、154、159。旧版高成功率主要由完整普通控制策略实现，不能将其归功于旧版 A3 工具更好，也不能凭新架构接入了工具就认定任务能力提高。

本次 81 个逻辑阶段使用 81 个原生会话；ASPIRE 的 24 个 Evo 逻辑阶段分布在 4 个原生会话中，包含三个 actor 和 coordinator。会话连续性、问题切分方式和交接材料都是值得检查的机制差异，但没有独立消融证据，不能将“记录包架构导致成功率下降”写成已被证明的结论。

依据：[evidence.json](analysis/evidence.json)、[findings.json](analysis/findings.json)、[原生 usage 摘要](tokens/native_usage_current.json)。[历史 12/02 与 12/07 诊断](analysis/historical_dec02_vs_dec07_diagnosis.md)只描述那两次实验，不能替代本次证据。

## 7. 后续工作的优先顺序

1. 让 target / critic / use plan 与实际消费者的接受条件一致；点云几何合法不能表述为已验证的物理夹持。
2. 优先恢复完整任务闭环：靠近、落位、夹持、拉动或放置，以及达到实际完成状态的时间预算。已有有效动作段应保留。
3. 外轮任务零成功时，即使内轮全部 READY，也要让下一轮根据完整任务失败修正策略。增加 token、格式校验或更多候选不能代替这一步。
4. 若要判断架构因果，先在相同运行环境和资源下回放冻结新旧策略，再进行预算匹配的重复搜索。已经用于事后诊断的 heldout 应与后续调参分离。

本次归档只整理事实与分析，以上是后续实验建议，尚未执行对应修改或新增真实任务实验。
