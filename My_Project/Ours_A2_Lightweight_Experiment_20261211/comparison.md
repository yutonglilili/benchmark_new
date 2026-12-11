# A2 轻量化实验结果（2026-12-11）

结论：保留所有臂共同的 S 内容校验、配置/运行绑定、完整计量和 accepted/attempted 统计修复；P2/W2 暂不采用为生产默认。生产恢复原 F 作者流程。候选实现、冻结提交和测试证据全部保留。

五次独立 A2 均正式接收。E0 两次总量 13,020,689 token，E2 两次 14,292,729 token，候选相对变化 +9.77%。这是两个独立会话编号的描述性结果，不是显著性结论，也不能代表同等科学质量。

| 臂 | 执行编号 | 全部 token | 响应 | 压缩 | prepare/self_test | 零case准备 | 首自测通过 | 阶段秒 | Host续接 |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| E0 | repeat_1 | 4,773,187 | 73 | 2 | 1/2 | 0 | True | 565.7 | 0 |
| E1 | repeat_1 | 9,303,725 | 140 | 5 | 2/1 | 0 | True | 1099.4 | 0 |
| E2 | repeat_1 | 8,092,275 | 123 | 4 | 3/1 | 1 | True | 1243.8 | 0 |
| E0 | repeat_2 | 8,247,502 | 123 | 4 | 2/2 | 0 | True | 840.4 | 0 |
| E2 | repeat_2 | 6,200,454 | 90 | 2 | 2/2 | 0 | False | 620.5 | 0 |

逐次对照：

- repeat_1：E2 相对 E0 +69.54%。
- repeat_2：E2 相对 E0 -24.82%。

| A2 | 首写前token | 首次有效准备前token | 首自测前响应/token | 首自测成功后token |
|---|---:|---:|---:|---:|
| E0 repeat_1 | 2,023,614 | 2,966,821 | 61/3,902,864 | 803,031 |
| E1 repeat_1 | 2,753,799 | 5,794,685 | 135/8,875,206 | 345,885 |
| E2 repeat_1 | 1,209,444 | 1,483,442 | 103/7,332,720 | 729,118 |
| E0 repeat_2 | 1,480,567 | 3,070,908 | 111/7,459,958 | 689,307 |
| E2 repeat_2 | 715,776 | 994,858 | 65/4,287,388 | 352,579 |

全部 provider input+output、cache hit/miss（cache 为 input 子项）、压缩与业务分段、工具类型和返回字节、首写文件/首prepare/首self_test前后量、失败及续接成本见 runs.csv、summary.json 和 analysis/。reasoning 若包含于 output 不重复加；无可靠费率，不虚构货币费用。首次写入是公开动作，不解释为思考完成时间。

原生响应按身份去重；所有运行保留缺失计量标记。报表阶段额外修正了多个初始/repair文件按非时间顺序读取时的首次里程碑，修正只影响分析器，不改冻结实验代码或模型输入。原失败/修复日志见 validation/。

| 独立 A2 检查 | 符合预期/总数 | 状态 |
|---|---:|---|
| E0_task12_o02_p01_repeat_1 | 5/9 | necessary_function_false_positives |
| E1_task12_o02_p01_repeat_1 | 8/12 | necessary_function_omissions_and_contract_inconsistency |
| E2_task12_o02_p01_repeat_1 | 10/11 | measurable_command_can_be_omitted_and_input_scope_loss |
| E2_task12_o02_p01_repeat_2 | 12/12 | independent_geometry_passed |
| E0_task12_o02_p01_repeat_2 | 5/13 | necessary_function_false_positives |

各合同使用不同的独立 fixture，上表比例不能当跨臂质量排名。具体数学输入、错误输出、score 与同义 effect 均在 independent_checks/；所用期望来自公开关系，未改冻结 critic、参数、阈值或分母。

E0 首轮的指令距离、实际位移/比例、旋转错误及无第二TCP却伪造位移仍过线，属于新共同基线本身的科学缺陷。E0 复测也有必要项漏评：错误指令距离得0.88、错误实际位移或比例得0.94，均高于其0.85阈值；错误旋转/铰链半径甚至得1。部分score与同义effect不一致，不能笼统称所有科学测试通过。E1 首轮漏评指令/实际位移/比例，且无命令分支与 target 文字不一致。E2 首轮能拦截错误数值，但可测指令距离被改成有名字的空值仍满分，并取消第二TCP输入，缩减了可表达能力。E2 复测恢复双TCP并通过本轮12项独立几何检查；不能用这次较好结果抹去首轮缺陷。

E2 首轮第二次prepare为0 case，1217次全部排除；第三次恢复48例。E2复测首self_test失败，修改critic.py而未改样例期望后通过。E0首轮两次self_test之间样例确实变化，不能称为无变化重测；E0复测第二次是同字节缓存自测，相关模型/工具调用成本仍计入。实际错误类别、各次checked_sources与准备版本见 analysis/；成功及被替代准备均见 preparations/*/history.json。

| 正式覆盖 | case | 分类 | 有序输入位姿对 | 同采集角色 |
|---|---:|---|---|---|
| E0_task12_o02_p01_repeat_1 | 48 | {"quality": 42, "unscorable": 6} | {"part_start>part_end": 0, "tcp_reference>tcp_end": 0, "tcp_pre_command>tcp_post_command": null, "tcp_start>tcp_end": null} | {"part_later+part_panel": 48, "tcp_later+tcp_reference": 42} |
| E0_task12_o02_p01_repeat_2 | 48 | {"quality": 48} | {"part_start>part_end": 15, "tcp_reference>tcp_end": 0, "tcp_pre_command>tcp_post_command": null, "tcp_start>tcp_end": null} | {"tcp_latest+tcp_reference": 42} |
| E1_task12_o02_p01_repeat_1 | 48 | {"quality": 48} | {"part_start>part_end": null, "tcp_reference>tcp_end": null, "tcp_pre_command>tcp_post_command": 0, "tcp_start>tcp_end": null} | {} |
| E2_task12_o02_p01_repeat_1 | 48 | {"quality": 48} | {"part_start>part_end": 0, "tcp_reference>tcp_end": null, "tcp_pre_command>tcp_post_command": null, "tcp_start>tcp_end": null} | {"part_end+part_start": 48} |
| E2_task12_o02_p01_repeat_2 | 48 | {"quality": 48} | {"part_start>part_end": 0, "tcp_reference>tcp_end": null, "tcp_pre_command>tcp_post_command": null, "tcp_start>tcp_end": 0} | {"joints_end+joints_start": 48, "part_end+part_start": 39, "tcp_end+tcp_start": 42} |

null 表示该合同没有相应字段，0表示合同有字段但本批没有严格有序输入对。字段非空、selector存在和合成例均不建立真实功能覆盖；同采集值不能冒充双时刻。完整 accepted/attempted 统计及原始输入已归档。

跨臂或跨repeat的完整I/O不同，固定输出/固定候选直接复用标为 incompatible；没有强行适配科学语义、没有将不兼容记作零分。独立旧合同A3未冒充本次新A2的候选测试。

| 新A2→A3链 | A3阶段数 | A3全部token | 正式候选 | 内轮 | 原停止原因 | 正式逐case行 |
|---|---:|---:|---:|---:|---|---:|
| E0 repeat_1 | 1 | 2,305,780 | 3 | 1 | INSUFFICIENT_EVIDENCE | 144 |
| E2 repeat_1 | 1 | 4,109,524 | 3 | 1 | READY | 144 |

| 链 | 内轮 | 新候选 | Q（展示小数） | eligible | 正式READY | quality/unscorable |
|---|---|---|---:|---|---|---:|
| E0 | 1 | round_01_tool_01 | unknown | False | False | 42/6 |
| E0 | 1 | round_01_tool_02 | 0.990833 | True | False | 42/6 |
| E0 | 1 | round_01_tool_03 | 0.990833 | True | False | 42/6 |
| E2 | 1 | round_01_tool_01 | 1.000000 | True | True | 48/0 |
| E2 | 1 | round_01_tool_02 | 0.979167 | True | True | 48/0 |
| E2 | 1 | round_01_tool_03 | 1.000000 | True | True | 48/0 |

| 链 | 候选 | 独立正例/边界符合预期 |
|---|---|---:|
| E0 | inner1 tool1 | 0/4 |
| E0 | inner1 tool2 | 4/4 |
| E0 | inner1 tool3 | 4/4 |
| E2 | inner1 tool1 | 4/4 |
| E2 | inner1 tool2 | 4/4 |
| E2 | inner1 tool3 | 4/4 |

E0 的tool1在正式执行与独立检查均发生真实执行错误（ValueError: too many values to unpack），资格不满足，Q保持unknown，不能记成零分；tool2/3可评分，但6个unscorable使原规则停在INSUFFICIENT_EVIDENCE。E2三个候选均满足本臂正式READY，冠军Q=1；本臂输入没有第二TCP，正式旋转输入也都为同capture，因此不表示实际位移、比例或真实旋转能力已在正式case验证。

两条链直接恢复本臂已接受A2，走原 prepare_evaluation→load_state→ProblemSearch；未重新生成A2，未强制三内轮、未降低READY/证据规则。本批五次A2和两次A3的Host技术续接均为0，没有新增A2修复成本。E2为探索性确认候选，初筛没有可宣布的生产胜者；仍用这对链检验完整续接及正式评分的含义。每内轮receipt、全部候选/源码、原始分数及逐case结果见 chains/、formal_scores.csv 和 chain_index.json。不同critic的原始总分不跨臂比较。

联调候选的独立功能检查与正式READY分开，见 independent_checks/*_chain_repeat1_candidates.json；正例/边界由同一公开数学 fixture 提供，实际输出由隔离生产tool入口执行。合成边界通过不代表机器人任务成功，声明的噪声/分辨率控制也不验证传感器标定。

CPU：初始基线64项、冻结E0 67项、E1 70项、E2 77项；扩展候选80项、最终默认70项均通过。三臂共45次实际Stages.run零模型装配，三臂内容SHA/配置绑定check通过；检查器由正确双结果与故意漏掉必要测量夹具自验证。验证日志及开发夹具修正见 validation/；80项附加测试补丁单独保留。

未扩展其他任务：首批未满足第11.2节跨任务扩展条件。材料V、压缩C和容量L也未运行，但不能用上述条件解释其缺测；第13节要求另用固定代码、提示和材料做对照，并未要求P2/W2先取得收益。执行时误把跨任务门槛套用到第13节，提前结束了工作。因此本目录只完成A2重构首批与联调，尚未完成上下文实验；不能依据本批判断降低上下文容量是否有效。后续应固定当前F+S，先做R128/C64；探索L64前补齐同版本C48，C32/L48则按实际价值决定。没有运行完整三任务五外轮或真实机器人任务。不引用历史token作为新基线，不声称机器人成功率提升。

源resolved SHA、实际输入内容清单、冻结提交、CLI/model/context/compaction/预算与先后顺序见 manifest.json 和 manifests/。131072容量、104857压缩、3000秒阶段、最多3内轮、并发1及评分协议保持不变。所有冻结worktree保持原样；本目录每文件≤100 MB。
