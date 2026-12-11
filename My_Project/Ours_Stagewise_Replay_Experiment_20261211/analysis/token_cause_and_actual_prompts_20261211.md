# Token增长归因、实际提示内容与Task12协议修复

本补充基于已结束实验的原生回执和实际输入核对，没有启动新的模型或机器人测试。历史代码快照、旧交付和失败状态保持不变。代码修复仅修A1交付说明；没有偷偷替换本次A2生成的critic或重算其成绩。

## 1. 先统一统计口径

上次完整实验含23个A2阶段，累计97次Host self_test；本次只抽3个A2阶段。对应旧3阶段的自测次数是Task11=5、Task12=5、Task15=3，共13次；本次7、3、4，共14次。不能用97和14证明自测次数大幅下降。旧阶段token均由原始native session重新汇总，与原CSV完全一致。

模型响应数是同一Agent会话内向模型发出的计量响应数，不是把A1/A2重新启动了这么多次。bash/packet_read/self_test是模型可发起的工具动作；一次响应可以包含多个动作，工具次数与模型响应数不是同一指标。

| 场景 | 模型响应旧→新 | 平均input千token旧→新 | bash旧→新 | Host self_test旧→新 |
|---|---:|---:|---:|---:|
| task_11_A1 | 44 → 117 | 67.98 → 64.71 | 24 → 110 | 0 → 0 |
| task_11_A2 | 182 → 334 | 70.00 → 68.00 | 158 → 313 | 5 → 7 |
| task_12_A1 | 51 → 134 | 68.47 → 71.33 | 52 → 130 | 0 → 0 |
| task_12_A2 | 188 → 127 | 67.13 → 66.52 | 174 → 119 | 5 → 3 |
| task_15_A1 | 34 → 103 | 73.22 → 65.97 | 30 → 91 | 0 → 0 |
| task_15_A2 | 253 → 312 | 66.59 → 69.58 | 232 → 280 | 3 → 4 |

A1对应3阶段模型响应129→354；提示词并没有变得更长：system_prompt从8000字节缩到5250字节，初始业务prompt仅比原来增加193字节。增长主要是Agent自主读取/分析的轮次，而非一次性注入量。Task11 bash24→110，Task12为52→130，Task15为30→91；实际命令包括目录调查、逐段读程序、写解码脚本、反复汇总多条trace/fragment。旧A1五条工作流改成三条短指令后，仍保留几乎相同的大记录包和目录，未使探索变成一个更短的确定路线。

以上能定位增长发生在哪里；每快照只跑一次，不能据此把增长全归因于某句提示词，也不能证明模型偶然性占多少。当前提示没有实现稳定缩短阅读路径，这是实测结论。

## 2. A2为什么没有省下来

| 场景 | 旧首次自测前M | 新首次自测前M | 旧从首次自测起至结束M | 新从首次自测起至结束M |
|---|---:|---:|---:|---:|
| Task11 | 11.887 | 14.944 | 0.980 | 8.073 |
| Task12 | 10.842 | 6.538 | 1.968 | 2.037 |
| Task15 | 15.061 | 18.216 | 2.035 | 3.781 |

划分按首个self_test工具请求的时间戳；之后的消耗包括围绕错误的读写、再设计和交付，不是“本地测试计算本身花了8M”。精确响应、输入/输出、时间及失败见cost_cause_comparison.json。

- Task11首次Host自测之前已完成221个模型响应，调用过245个工具动作；Task15为255个响应、273个动作。省掉后面的某次self_test解决不了这些前置开销。
- A2模型响应总数623→773。Task12确实188→127且token减少33.1%；Task11为182→334、Task15为253→312，总体仍增长。
- “最多5例”仅限制Host self_test文件。Agent还通过bash写了自己的调试程序。Task15的fuzz.py遍历48个prepared输入×12种输出×6种调用路径，真实stdout是`checked 3456 failures 0`；另有6条bash命令执行verify_all.py。Task11有8条命令执行check_selftest.py。人工脚本结果没有记入7/3/4的Host次数；相关完整工具调用与stdout保存在manual_debug_runs.json。
- 初始A2业务prompt较旧版仅减少335字节，system_prompt反而增加59字节。流程压短并没有显著减少实际背景输入，后续仍要自主阅读接口、解析字段、写提取器、组装样例和调试。
- 自测实现仍要求synthetic样例重新跑preparer并复现inputs；与正式方案中取消强制合成提取链不一致。Task11/12确实因此报错。这是上轮实现没有删干净，不能归因成模型不理解。

## 3. Agent到底拿到了什么

A2并非只收到“三句话”。实际输入包括：

1. system_prompt：common.md + evaluation_prepare.md，同一会话内列三步，没有Host为三步另建强制状态机、逐步验收或三个Agent。
2. 初始业务brief：objective（本快照原A1问题、tool_goal能力与建议I/O）、当前程序及函数位置、执行包绑定/批次结果、上下文目录和数据字段、证据映射/public_background、旧工具池与工具目录、公共坐标、场景实体、reference能力目录、交付清单。
3. 首屏直接展示01_design_evaluation；另两份指南通过packet_read或已挂载文件读取。每份指南不是只有Markdown，末尾拼入Authoritative format reference：设计、prepare选择器和I/O、critic签名及返回值、自测结构和例子。
4. 按需可读材料：程序源码、具体历史trace/tool fragment、旧工具实现与合同、旧评价、public observations/bindings、A2授权的私有参考与历史IK模型等。A2私有评估参考不能交给候选tool作为输入。
5. 现成接口模块：authoring.py、case_data.py、ours_public_api.py、ours_critic_api.py、critic_math.py等。prepare_cases产生正式prepared索引与样例；self_test消费Agent自己写的最多5例实现样例。不是Host提供独立金标准case或自动审查科学方案。

三个A2分别使用原历史A1目标，不是本次新A1目标：Task11要求真实IK测量支撑的停靠帧/有测量的无接受；Task12要求改进夹爪接触等级并返回能测的铰接运动量、对不能测的量明确说明；Task15要求携杯移动/插入各候选步的可行性、保持风险和修正。它们的具体问题文件仍在对应阶段的原workspace/inputs/problem.json。

交付六文件：submit.json、target.json、prepare_inputs.py、critic.json、critic.py、self_test_cases.json。

## 4. 实际三步提示原文

以下来自本次测试的evaluation_prepare.md；本次跟进没有改A2提示词：

```text
# A2 — Define one tool and its evaluation

For this A1 problem, work in three steps in this conversation:
1. Define the tool: read the proposed capability, suggested I/O, consumer and relevant
   records; settle useful final I/O while leaving algorithm choices to A3.
2. Define and implement evaluation: identify independent evidence, measurable functional
   quality, case construction, score and READY threshold. Prepare real inputs, implement
   the critic's offline score AND real-call pass/fail/unknown rules.
3. Check delivery: use the fixed self_test({}) on 1–5 examples to find implementation
   mistakes. Correct a specific error, retest, then deliver the required files.

The design guide is supplied initially. Prepare and critic guides are available through
issued packet_read queries when needed. Reuse facts already in context; no extra plan,
calibration report, dataset or Agent stage. A1 I/O is suggested, not frozen; preserve the
capability and consumer when finalizing target. Do not shrink the goal to make scoring easy.

A passing implementation self-test is not tool quality or READY. Host classifies the full
formal case set and evaluates candidates after delivery, using the frozen score/threshold.
Real execution effects must stay attached to their actual calls and trace fragments.
Only A2 has self_test; A3 implements candidates without local execution.

Deliver submit.json {"status":"prepared"}, target.json, prepare_inputs.py, critic.json,
critic.py and self_test_cases.json. Use the issued format reference for fixed interfaces.
Existing final-delivery/runtime technical repairs share two same-session continuations
and the original budget. A runtime repair preserves target, preparer, critic.json, formal
cases/classification and full contract. Fix critic.py, include the exact failing output
among at most five examples, and preserve independent expectations on retained examples.
Low scores and ties do not justify changing the evaluation or restarting the task.
```

## 5. 如何指导设计critic：完整设计指南原文

```text
Define the useful tool and how independent evidence can establish its function.

Read A1's capability, suggested inputs/outputs, consumer and a representative record.
Finalize the I/O that can actually be obtained and consumed online, preserving units,
frames and normal/rejection meaning. A1 field suggestions are not an executable contract.
A3 chooses the implementation; do not write its full algorithm here.

Identify independent measurements before inventing cases or scores. Measure the function
that changes the consumer decision. Candidate confidence, source/probe/residual claims,
nonempty output and formatting cannot prove that function. A geometric approximation
is not an actual IK result; a predicted pose is not measured contact or completed motion.

Define a functional score and minimum useful READY threshold in scoring.description.
Choose a scale where a realistic substantive defect lowers score. Independent good/bad
examples can check direction without mandatory pair IDs, exact gaps or threshold calibration.
Correct discrete answers may tie. Do not tune the threshold around convenient examples.

Define real-call judging as part of this same critic. Pure output functions use independent
output_quality at subject_output_available. A function requiring action evidence declares
execution_effect at consumer_completed or after_<authorized public operation>. State useful
success/failure criteria and the references needed at that observation point. Missing
checkpoint/evidence means unknown; no local label proves whole-task success or causality.
Use the existing effects fields and check_effect, not another online Agent or report.
```

prepare指南要求从实际公共字段写target和preparer，用prepare_cases看输入和参考可用性；必要独立证据缺失要unscorable，不能因为输出拒绝就把困难例分类为expected_rejection。critic指南要求共享纯测量、独立预期、少量好坏/缺证据样例、真实执行观察和pass/fail/unknown，接口错误修正后再测。三份实际带接口附录的指南完整保存在actual_a2_instructions/，不是事后重写的理想提示。

## 6. 实际评分机制及为何写不好

critic.py的固定入口：

```python
prepare_inputs(context)             # 另一个文件，公共上下文到tool输入
classify_case(case, api)            # quality / expected_rejection / unscorable
evaluate(output, case, api)        # score、measurements；不直接返回READY
check_effect(event, api)            # pass / fail / unknown、measurements、reason
```

api.parameters是Agent冻结的参数，api.resolve(name)读取授权独立参考；api.evaluate_ik调用历史只读IK，返回FOUND/NOT_FOUND/UNAVAILABLE。Host使用冻结critic正式评分、按seed聚合，与Agent指定ready_threshold比较；必要合同/证据不满足时不能把空分数变成READY。

当前三步是指导顺序，科学设计仍由Agent自行做完：选择功能量和证据、写公式、定权重、定阈值、写提取器、写样例、写线上效果逻辑。没有额外Agent验证每个必要能力是否真的进入score，没有独立金标准在自测后再审一次科学质量。少量实现自测解决的是接口/样例可运行，不能承担这个保证。

提示中明确写了“candidate confidence, source/probe/residual claims ... cannot prove that function”和“a realistic substantive defect lowers score”，并非完全没讲。但是说明偏原则化，固定接口示例也不够完整：example_files缺target.json/submit.json，没有正式operation.output的动作示例；指南只说actual-shaped operations。Agent仍要翻源码，容易搭出与真实事件不一致的自测世界。

本次具体失配：

- Task11将来源字符串/自报measured当证据，独立IK可选，缺失时剩余分项仍给满分；未实际证明真实测量。A2有历史独立IK通道，而候选离线任意新查询不一定可用，需求、输入和可执行计算边界没有对齐。
- Task12计算joint_rotation_quality却只作为diagnostic，没有进入总分；两个部件时间绑定选到同capture，测不到转角，最后主要在评价夹爪解码。自测通过没有发现功能项漏评分。
- Task15编写了execution_effect声明，但读operation.observation而不是Host的operation.output；它自己构造的事件也沿用错误字段，自己写更多测试不等于验证了生产协议。预测残差误差被记录却没有影响最终pass/fail。

所以当前问题同时包括提示的具体程度、输入定位和接口示例、未删干净的自测执行链、功能指标到最终分数的遗漏；不能只说是随机性，也不能只数self_test。

## 7. Task12 A1已经怎样修复

Host要求对象而Agent交付数组，拒绝本身正确；Ours发布的格式参考没有完整顶层示例、A1提示也只列行字段，是我们协议说明的缺口。

已在problem_manifest_reference中提供root_type=object、有问题和零问题完整例子；同一参考自动进入首屏brief/task_packet，并在problem_discovery中明确`{"problems":[...]}`、禁止裸数组。没有给解析器加数组兼容，没有自动包裹错误交付或新增重试。

验收：新增一个现有suite内的跨生成/消费回归，验证首屏实际注入的例子能由生产analysis_manifest解析、裸数组继续拒绝。另将本次Task12原始两条问题仅在内存中放进文档要求的外层对象，两条均通过实际解析器；原始失败文件和实验状态未改。未为此额外调用模型。
