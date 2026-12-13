> 历史方案，保留当时的设计、执行状态和相对路径。现行行为见 [Ours 正式版](../../ours/README.md)。

历史方案：新的 A2 两活动候选按 Ours_A2_Lightweight_Codex_Plan_20261211.md 实现并冻结测试，因成本与必要功能问题暂不进入默认。当前运行流程与采用结论以 OURS_IMPLEMENTATION_PLAN_new.md 和新实验报告为准，不叠加提示；A1/A3 本轮固定。

# Ours A1/A2/A3 简化修改方案（已落实，保留为实施输入）

本方案依据用户最新要求制定，取代前一份分析中“A3进行小样例功能调试”和过细子任务的建议。最初用于方案讨论；现已按正式规范完成代码修改与本地验收。本文件保留最初方案，不作为当前运行指令。

本方案的机制与实施要求已合入[唯一长期实现规范](OURS_IMPLEMENTATION_PLAN_new.md)：§2.10 固定真实工具效果判定和片段打包合同，§18 记录已落实的 A1/A2/A3 简化规则。本文件保留为讨论输入，不再作为另一套长期真源；实施状态以正式规范为准。

## 1. 目标与自然链路

A1看记录、找问题，提出工具能力及建议输入输出 → A2确定最终工具定义、离线评价和实际执行效果判定，少量样例确认实现可调用 → A3按照冻结定义编写候选 → Host进行正式离线评分 → A4集成与实际执行 → 使用A2提供的执行效果判定记录功能结果。

保留现有A1/A2/A3阶段，不为下面的三个步骤分别新增Agent、报告、审批门禁或状态机。

## 2. A1：固定三步

1. 看记录：任务结果、执行代码、实际调用和可观察结果；先看已有工具是否调用、参数是否正确、返回值是否被使用。
2. 找问题：把程序没接好与能力不足分清。漏传函数、忽略返回值、调用顺序错误等进入已有integration_note；可复用的估计、选择、规划、测量或恢复能力缺口进入工具问题。
3. 决定需要什么能力的tool：说明功能、消费者和使用后会改变的动作；给出建议输入、建议输出，以及实际记录中可获得的证据。

输入输出在A1阶段是建议，不是冻结契约。A2可调整字段和组织方式，必须保持能力目标与消费者需求，不能为了方便评价缩减目标。A1原始建议保留为来源；A2最终target成为A3唯一正式I/O。

工具的理解指导：有API不等于已有完整能力；代码没调用工具也不能直接证明工具能力差；已有工具可修订，不机械增加包装；一个工具应提供能改变消费者决策的功能，不只是把现有布尔量重新命名。没有合理问题时允许零问题。

## 3. A2：固定三步

1. 明确工具：读A1能力、建议I/O与实际记录，确定工具应完成的功能、可行实现方向和最终I/O。给A3留出算法选择空间，不写完A3算法再让它抄写。
2. 设计与实现评价：先确认有什么独立证据，再确定能证明该功能的测量参数、case构造方式、评分公式和READY阈值；编写输入提取器、critic及实际执行效果判定。评分不能拿工具自己报告的source/probe/residual作为真实性依据。缺证据时明确范围或缺口。
3. 检查交付：核对必要文件及接口，运行一次最多5例的实现自测；有明确错误则在原会话修正后复测，通过后交付。

A2给Agent的首屏只保留这三步和交付清单。具体接口提供一个固定、完整、可复制的最小例子；细节按需查看，不重复注入长篇规则。Host提供接口、事件和序列化骨架，Agent负责功能判断、独立参考和评分逻辑。复用已有解码入口，不让Agent手写多种编码兼容逻辑。

## 4. 自测只服务A2，最多5个样例

### 4.1 定位

自测确认critic及相关脚本能正确导入、调用、返回合法结果，典型路径不报错。自测通过只代表实现可用，不代表critic科学性已得到充分证明，也不产生候选tool的READY。

正式离线评估仍使用正式case集及冻结评分规则；不能将正式评估也缩成5例。

### 4.2 样例与固定接口

保留固定调用self_test({})，不提供Agent任意扩大数据量或选择额外检查矩阵的接口。新流程以一份简短self_test_cases.json替代旧的复杂critic_fixtures.jsonl，不同时维护两套当前格式。

最多5例，优先从已准备的真实记录中选择。每例包含必要输入/参考、示例tool输出以及需要时的执行前后观测，不能只有输入而没有critic要判断的输出。

建议内容：正常输出、同输入上的现实坏输出、合法拒绝/空结果、缺证据场景、边界或历史失败场景。按工具实际语义选取，不强迫每个工具具有同样分支。同输入的好坏输出各占一个例子；在线检查复用这些样例中的执行观测，不再扩展成另一批大fixture。

Host按固定模板组装check_effect事件，避免Agent手写subject_roles、checkpoint和包装协议。保留现有check_effect(event, api)实现入口。好坏例帮助核对评分方向，取消强制pair角色/命名、精确校准分差及聚合好坏分包围阈值等自测门禁；不再让Agent为通过自测反复制造数值答案。

### 4.3 执行范围

自测只跑所选最多5例，不遍历全部正式case，不对每个分类/评分重复运行来检查确定性，不自动组合大量变体。检查导入与签名、样例输入与输出、classify/evaluate/check_effect调用、有限评分、必需测量和缺证据处理。

离线评分仍会在正式运行时使用全部正式case。正式case plan的分类随最终评价包一次构建，复用不变结果；它不是另一套隐藏的全量fixture自测。若正式证据无法支持质量评价，明确报告缺口，不能填0或改成正确拒绝。

正常路径一次自测。失败返回短的根因摘要、位置和最小实际/预期差异；Agent修正后复测。沿用原阶段预算和既有有界修复规则，不额外增加重试层，也不硬性承诺任意生成代码都能一次正确。

浮点检查按量纲与独立预期精度给容差；离散值严格比较。取消每个诊断数值都必须提供精确预期的要求。不能从critic实际结果反填独立答案，不能给缺失指标自动补0。

## 5. 实际执行的工具功能判定

### 5.1 GitHub历史核对：沿用已有完整链路

已从GitHub读取12.2的06eabc01和12.7的5886e76e相关源码，并对照当前effects.py、runtime_public.py、monitor.py、services.py、records.py、views.py及rebuffer.py。这一机制原本就有，不新建另一套在线评判流程。

- [12.2 target_critic.md](https://github.com/yutonglilili/benchmark_new/blob/06eabc01/My_Project/policies/ours/tool_pool/prompts/target_critic.md)：同一个冻结critic同时交付evaluate与check_effect；effects声明目标、参考、checkpoint及subject角色。
- [12.2 effects.py](https://github.com/yutonglilili/benchmark_new/blob/06eabc01/My_Project/policies/ours/tool_pool/effects.py)：将真实调用及其consumer/checkpoint绑定到该工具的冻结critic，调用check_effect，保存pass/fail/unknown及测量和原因。
- [12.7 rebuffer.py](https://github.com/yutonglilili/benchmark_new/blob/5886e76e/My_Project/policies/ours/tool_pool/rebuffer.py)：按scope形成调用、消费动作、公开观测的片段，按subjects关联effect，建立effect/调用到片段的查询索引。
- [12.7 records.py](https://github.com/yutonglilili/benchmark_new/blob/5886e76e/My_Project/policies/ours/tool_pool/records.py)：方向历史抽样保留fail、unknown、pass三类；总体任务结果另存，不替代局部工具效果。

### 5.2 A2必须明确交付什么

同一份critic.py保留两个入口：evaluate(output, case, api)用于正式离线评分，check_effect(event, api)用于真实执行记录判定，返回status、measurements和reason。离线READY按正式分数与冻结阈值判断；在线状态按此次工具功能目标的实际测量与成功标准判断，两者不能互相替代。

critic.json中的effects明确声明：评价哪个功能目标、output_quality还是execution_effect、对应哪次调用/subject角色、在什么checkpoint评价、读取哪些独立参考、测量量与成功失败条件。沿用现有字段和绑定机制，不增加一层报告或Agent。

纯计算功能可在subject_output_available，用独立参考评价输出误差或决策正确性。需要后续实际动作才能验证的功能，使用execution_effect及consumer_completed或after_<公开操作名>，根据相应执行前后证据评价。比如位移建议执行后看实际位移；抓持相关判断看后续接触/保留证据。输出存在、schema合法、动作API返回或工具自报成功，都不能单独证明功能成功。

三种状态：pass是证据足够且满足该功能标准；fail是证据足够且违反该功能标准；unknown是观察点未达到、必要观测/独立参考不足或无法支持结论。未调用工具属于未覆盖，不伪造一次unknown调用。critic自身异常保留checker_error及evaluation_complete=false，不能作为工具功能失败或普通证据缺失混入质量统计。

Host提供固定event/参考装配骨架；A2只编写功能测量与判断。最多5例实现自测复用少量好/坏/缺证据例，核对check_effect可调用与三种返回路径；合成事件仅证明接口及判断实现，不证明真实物理效果。

### 5.3 实际执行到工作包的自然链路

1. A4沿用tools.effect(context)包住scope.call及消费该输出的相关动作，直到所需观察点结束。Host记录invocation_id、scope、实际使用关系、操作与观测顺序，不靠Agent事后自由解释trace归属。
2. effects.classify找到该工具版本对应的冻结critic，按声明checkpoint装配真实event与同一观察点参考，再执行check_effect。缺失观察点/必要参考时保留unknown，不挪用后续另一调用的证据。
3. effect保留subjects、scope_id、checkpoint_ref、consumer_event_ids以及goal、测量、状态和原因。一个联合目标可以关联多个真实调用，不强行将整段trace压成单次调用的因果结论。
4. rebuffer.public_trace按scope组织片段；trace_body按subjects将effect关联到包含这些调用的片段。direction_trace保留相关消费动作、观测和附件，工作包据此提供成功/失败/unknown案例与可追溯片段。
5. services.wave的success_records/failure_records只是pass/fail快捷索引；unknown仍保存在完整effects、片段及三类历史抽样中，不能因为没有unknown_records快捷字段而丢弃。整任务task_outcome与局部工具判定分开保留。

本次实验归档critic_sources.zip中共23份critic.json：15份省略effects而使用默认output_quality，8份只显式声明output_quality，0份声明execution_effect。因此当前框架链路仍在，但这次没有显式交付后续实际动作效果判定；不能把已有输出标签当作物理效果标签。输出质量本身仍可能有独立功能意义，要逐份检查其判据，不能仅凭kind断言全部无效。

简化A2时必须保留并明确上述交付和工作包链路。没有必要证据的在线规则不能靠自测样例编造“物理成功”，也不能为减少自测而删掉check_effect。

## 6. A3：读定义、写候选、交付

A3读取A2最终能力定义、I/O、可用依赖、工作包及前轮反馈，编写候选tool及简短方法说明，然后提交。沿用现有候选数量，不额外改变为其他候选策略。

A3不调用self_test，不做本地小样例功能调试，不编写测试driver，不自行重建critic评分。删除提示词中自测、修自测、通过自测收据再提交的要求。

Host接收时只检查必要文件、语法、入口与声明依赖等基本条件。之后正式离线执行候选并给出真实错误/分数反馈；不在幕后复制一套与旧self_test等量的候选预验收，也不要求A3的自测收据。

按“自测仅服务critic”的统一语义，A4/A5也不再暴露Agent主动self_test。保留它们必要的Host交付格式检查，本轮不重设计A4/A5业务流程。

## 7. 检查与门禁的去留

保留：必要文件和可调用接口；明确单位/坐标/时序；评分有限及重要测量存在；已接受的评价/输入与当前候选对应，防止混用；实际执行证据与调用对应；隔离、授权及私有评测边界；正式评分与READY计算。

删除或简化：A2自测的全量分类扫描和逐例重复执行；复杂fixture角色/组合/精确数值校准门禁；强制合成prepare分类链；A3/A4/A5的Agent自测及其收据门禁；非必要描述文本长度/形状约束；对说明文字变化使行为自测全部失效的绑定。

说明字段与执行字段分开。card普通方法说明、标题等调整不应使未变代码的执行检查失效；功能目标、评分定义、单位/坐标解释即便是文本也属于语义，不当成可忽略的说明。target/preparer/I/O/评分等执行语义变化必须更新相应结果。利用现有版本信息和固定字段集合，不新建通用哈希/迁移框架，不以额外兼容分支维持两套新旧流程。

必要字段仍须明确，不能通过忽略拼错的关键配置制造“提交成功但没有生效”。校验失败指出具体问题，不全局吞异常或伪造低分。

自测删减意味着不能保证五例覆盖所有合法运行路径。接受后遇到真实critic实现错误，继续沿现有有界原会话修复链处理；不新增无限返修、不重跑整个任务。

## 8. 必须整体修改的位置

- problem_discovery.md、delivery.py：A1三步、能力定义、建议I/O及integration_note语义。
- evaluation_prepare.md、三份a2_guides、authoring.reference：A2三步，固定接口/交付清单，5例实现自测，独立评价和实际效果规则。
- inner_propose.md、views.py：A3仅实现交付，移除自测指令及自测完成条件。
- stage_tools.py：self_test只对A2可见；同步删除其他角色schema、错误提示和调用分支中的旧要求。
- self_test.py、validation.py、test_report.py：以小例实现检查替代大fixture/校准检查链，短错误报告，不重复全量执行。
- trusted_checks.py、agent.py、delivery接收路径：取消非A2自测收据依赖；A2收据只证明对应小例实现检查，描述变化不触发无关重测。
- preparation.py、search.py：正式case plan一次构建/复用，正式候选评分保持全量；不能仍从旧自测收据取全量case plan或通过旧收据逻辑把全量自测重新带回来。
- evaluation_repair.py及授权续接：同步改用简化自测文件与收据，保留原预算、冻结科学定义和有界修复，不让旧fixture要求从返修分支重新生效。
- 在线effect解释与工作包：真实功能结果和unknown可见，结构通过不冒充功能成功。
- OURS_IMPLEMENTATION_PLAN_new.md与相关reference同步，移除失效测试，不遗留临时driver。

## 9. 局部验收，不启动完整三任务

1. A1能把同一能力的不同建议I/O交给A2；A2最终I/O成为A3权威契约，旧提示词或校验不覆盖它。
2. self_test仅在A2可见；构造大于5例时明确指出数量问题，自测不扫描全部正式case、不重复调用同一例。
3. 缺指标、接口异常、合理的浮点预期及执行证据缺失能返回短且正确的结果；不自动填0。
4. A3不调用自测、不需要自测收据即可进入正式评分；正式评分仍使用全量case并保留真实错误。
5. 动作工具使用执行后观测判断功能pass/fail；无证据unknown，纯输出结构不计物理成功。局部回放验证三类effect均关联正确调用与片段、unknown没有被快捷索引漏掉、critic异常保持错误标记、整任务失败不会覆盖局部工具成功。
6. 用这次已保存快照分别回放少量A1/A2/A3，记录token、交互、自测执行次数和独立质量。质量评价与五例实现自测分开，不把自测通过率当critic质量。

本方案实施后先做上述局部验收，再比较阶段质量和token；不自动启动完整机器人实验。
