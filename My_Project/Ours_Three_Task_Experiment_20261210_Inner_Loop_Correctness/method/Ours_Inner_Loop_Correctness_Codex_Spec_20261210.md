# Ours 内循环有效性与跨阶段一致性修复：Codex 执行规范

日期：2026-12-10（北京时间）  
审查基线：6671de28a8e957e51392ab20769076b54d7c4d57  
本次实验运行代码：8434fd0a438319da57742e93a18fdbd3905b4da0  
仓库：https://github.com/yutonglilili/benchmark_new  
文内源码路径均相对 My_Project/。本文件是实施指令，运行代码尚未按本文修改。

## 0. 执行任务与不可改变的边界

执行本规范，修复四个普遍问题：

1. 开发、validation、heldout 的公开业务上下文不一致。
2. 合同合法、必要可用条件与局部功能完成被混为 READY。
3. preparer 提前排除合法困难输入，甚至截断 critic 声明的拒绝分支。
4. 同一局部输出质量目标在离线 evaluate 与在线 check_effect 中采用不同判定。

同时同步 A12/A3/A4/A5 指引、工作包展示及验收，避免代码和提示词再出现两套语义。

必须保持：

- 不增加 Agent 阶段、科学审批 Agent、响应硬预算、第二评分平台或自动反例搜索器。
- 不强制内循环跑满三轮；真正首轮解决问题仍然首轮结束。
- 不修改候选数、原内外轮上限、正式 seed、评分聚合/量化、冠军排序、程序演化与 validation/heldout 选择规则。
- 不向 Agent 提供任务私有成功阈值，不用 benchmark 私有任务完成规则充当工具业务目标。
- 不开启 validation/heldout 的私有事实采集，不增加这些阶段的 Agent 访问权限。
- 不修改历史归档、冻结程序、冻结 critic、旧收据或已完成结果；历史问题只用于证明缺陷。
- 不把任务名称、实验程序 ID、实验中的点数/距离/角度写进通用提示词、生产分支或新的默认门槛。
- 不把增加内轮数、增加问题数、READY 比例下降当作优化成功。
- 本轮不实现自动抽取当前程序、自动适配任意旧工具的离线 baseline 平台。原方法对照按第7节在现有候选与反馈内处理。

先读当前 AGENTS.md、唯一实现规范和相关源码。若实施时 HEAD 已变化，逐项确认问题是否仍存在，保留已正确的实现；按本文列出的行为与测试验收，不机械套用旧行号。不重写无关模块。

## 1. 已确认的证据与问题定位

归档根目录：Ours_Three_Task_Experiment_20261210/。

| 编号 | 证据 | 普遍问题 |
| --- | --- | --- |
| E1 | 14个问题全部 inner_cap=3；13个首轮 READY，抽屉外轮4用了2轮 | 不是误配一轮；停止取决于 critic 的 READY 语义 |
| E2 | 门外轮3的 critic 对自身规则下错误动作返回 score=0、ready=True | 核心功能指标仅参与排名，未参与完成判定 |
| E3 | 杯子外轮5的 critic 对姿态不变、位置平移10米且自报 tilt_shift 的独立反例返回100分、READY；仅改标签就降到75分 | 文字标签代替实际功能测量，奖励截断被误当作行为边界 |
| E4 | 抽屉外轮5 preparer 先排除支撑不足的输入，而 classifier 对同条件声明 expected_rejection | preparer 让应测试的拒绝分支不可达 |
| E5 | 门外轮3离线/在线必要条件不一致；杯子外轮3线上只看输出能否计算，未执行离线功能门槛 | output_quality pass 含义漂移 |
| E6 | 抽屉同一最终程序在开发调用外轮4新工具16次，validation/heldout 却只调用外轮1旧工具23/41次；同观测CPU复现与之吻合 | input_frame 由开发期 collector 补入；最终评测缺字段，消费者绕过新工具 |

反例是独立构造的 CPU 测试，不表示真实候选执行了10米动作。正式归档缺少完整模型会话和全部原始点云，不能声称已重建全部推理过程或逐失败物理原因。

证据文件：

- contracts/task_12/outer_03/analysis/problems/p01/critic.py
- contracts/task_15/outer_05/analysis/problems/p01/critic.py
- contracts/task_11/outer_05/analysis/problems/p01/prepare_inputs.py
- contracts/task_11/outer_05/analysis/problems/p01/critic.py
- contracts/task_15/outer_03/analysis/problems/p01/critic.py
- programs/latest_best_evolution/task_11/package/policy.py
- analysis/generated_tool_execution_usage.json

修复验收使用通用合成输入和生产函数，不把这些归档文件当作要打补丁的运行源码。

## 2. 目标架构：同一事实、两个用途，四种判定各司其职

### 2.1 业务上下文与 Host 证据分开

同一次公开 API 调用形成：

- 公开业务上下文：真实公开返回值、调用参数、公开目标/相机语义、捕获标识，以及已授权历史绑定的公开内容。在线工具、离线 preparer、公开 case、Agent 材料使用同一投影。
- Host 原始证据：完整 sealed context、采集 stamp、采集相机帧、来源身份、snapshot、binding manifest。继续用于冻结验真和参考绑定。

公开业务内容不得因为是否开启私有 recorder 而改变。Host 原始证据不得为实现一致性而删掉。不得通过把 Host 字段换一个名字搬回业务输入来规避。

当前公共相机 API 没有直接提供这里的 input_frame。不得在函数执行完后临时读取 sensor.frame，冒充原观测帧；动作可能已改变时间。

### 2.2 合法、可用、完成、实际效果分开

| 层面 | 由什么表达 | 含义 |
| --- | --- | --- |
| 合同合法 | 现有 schema、validate_input/validate_output、hard_contract_ok | 输入输出形状、类型、分支合法 |
| 必要可用条件 | 现有 gate metrics | 输出有资格交给声明的消费者 |
| 局部功能完成 | 现有 ready + 功能条件 gate | 已达到 A12 预先声明的本工具局部功能目标 |
| 比较质量 | 现有 score/ranking metrics | 同一冻结目标下候选谁更好 |
| 实际动作效果 | 现有 execution_effect 与正式执行结果 | 关联动作实际发生了什么；不由局部 READY 推断 |

不新增 ready_type、functional_ready、统一分数阈值或新的状态机。原 ready 字段承担明确的“局部功能完成”语义。

### 2.3 正式 case 与自测 fixture 分开

正式 case 仍只来自原授权执行来源和原采样。合成 fixture 只验证提取、分类、数学和功能边界，不加入正式评分分母，不伪装成真实执行证据。

## 3. 修复一：跨阶段公开输入一致性

### 3.1 在现有公开助手中实现唯一投影函数

文件：policies/ours/tool_pool/ours_public_api.py  
新增函数：public_context(context)

要求：

1. 是纯数据投影；不访问 env、文件、网络、clock、recorder 或私有 reference。
2. 不就地修改传入对象。
3. 从上下文运输层移除 Host 专用 capture_stamp、采集器补入的顶层 input_frame，以及仅由参考绑定器注入的 _reference_entity。
4. 保留真实公开 observation、args、kwargs、operation、target_entity、input_camera、capture_id 和已有合法业务扩展字段。
5. 对 public_bindings[role].context 执行相同投影；保留 status、缺失原因、公开顺序/间隔信息。None 仍为 None。
6. 不递归删除 observation/args/kwargs 内同名的业务字段。例如公开 API 的原始 observation 中确有 input_frame，保留原值；不得用采集器帧替代它。
7. 保持数组 dtype/shape/数值、tuple、空集合、None 和 codec 语义。不转列表、不截断、不重新估计数据。
8. 保持幂等：public_context(public_context(x)) 与 public_context(x) 等价。
9. Host binding_manifest/source_ref 等继续由已有 public_case 隐藏机制隔离，不借此新增业务字段。
10. 纯投影不需要深复制每个大数组；复制必要字典容器且不修改叶子，避免反复复制点云。

明确说明：当前顶层 input_frame 是 Host 运输/绑定字段，不是可以从每个运行阶段获得的业务字段。未来如公共 API 明确提供帧号，其接口必须独立设计；本次不新造该接口。

### 3.2 在线路径

文件：policies/ours/tool_pool/monitor.py

**Monitor.save_context()**

- 保留原始完整 context、collector 调用、stamp/frame 记录与封存逻辑。
- 不在这里删原证据，不改变采集顺序或真实事件顺序。
- 注明采集器补入的字段仅供 Host 绑定。

**Monitor.invoke() 的 observation 分支**

- 返回 public_context(restore_public(self.contexts[-1]))。
- 不能再直接把原完整 context 返回给 policy。

**Monitor.invoke() 的 scope 分支**

保留现有自构上下文能力；在 Host 内部建立业务上下文与来源绑定上下文的区别：

- 无 capture_id：允许原有纯工具调用；不猜测最近 capture，不补出 stamp/frame。需要这些来源的 reference 保持不可用。
- 有 capture_id：只能关联当前 Monitor 已登记的捕获。未知或无效 ID 明确报绑定错误。
- 使用该捕获的真实 Host 元数据供内部 reference 解析，绝不能采信调用者伪造的 stamp/frame。
- 允许 arm 等合法业务扩展字段，不要求 payload 全部字段与原 context 完全相等。
- payload 与真实 Host 保留字段发生冲突时明确报错；不能静默用另一个来源覆盖冲突。
- 不新增跨 execution 检索，不用相同 seed 或相似内容猜测来源。
- 调用业务 inputs 不因绑定而被补入 Host 字段。

说明：capture_id 在单次 Monitor 内解释，不能把它当跨执行的全局授权凭据。

来源关联必须跨封存保存：Monitor.seal()不会保存self.scopes，因此不能只把host_context放在内存scope状态。复用calls[].context中的公开capture_id，调用context本身保持公共投影；原完整捕获继续保存在现有context-index。effects.classify()重载后通过同一次execution已验真的contexts按capture_id恢复原anchor，用于内部reference绑定。不新增raw context副本或新索引服务。

文件：policies/ours/resident.py  
函数：PrivilegedResident.run() 内 collect()

- 保留非 ours_development 不采集私有事实的分支。
- 不为公开字段齐全而在 validation/heldout 初始化 FactRecorder。
- 公开输入一致性由公共投影实现，不改变私有采集边界。

文件：policies/ours/tool_pool/effects.py  
函数：classify()

- reference resolve 使用 Host 来源绑定上下文：从load_monitor()已验真的contexts按调用context.capture_id取原anchor，不能依赖已经消失的self.scopes，也不能用当前consumer checkpoint冒充anchor。缺合法anchor不猜测、不回退最近capture。
- 发给 checker 的 args.public_context 使用 public_context()。
- 保留 checkpoint、subject role、真实动作关联、同一时刻 reference 子集及缺证据 unknown 规则。
- 不能把 Host metadata 塞进 subjects[].inputs 或 output。
- 不能把 output_quality 的通过复制成 execution_effect 的通过。

### 3.3 离线准备与公开 case 发布

文件：policies/ours/tool_pool/preparation.py  
函数：prepare()、bound_context()、verify_binding_cases()

- bound_context 和来源核验仍在 Host 持有完整原上下文。
- 调用隔离 preparer 前，对 context["context"] 执行唯一公共投影。
- Host progress/complete/frozen result 中需要的完整来源身份保留，原 SHA、manifest、严格过去和有效性检查不弱化。
- 公开 case 的 context_ref 必须以投影后的值创建；不能先发布 raw 对象，再只在 Reader 返回时隐藏。
- inputs_ref 仍来自实际 preparer 返回值，不由 Host 自动填入被去掉的字段。
- 公开投影改变准备语义，因此新 runtime/preparation identity 必须变化；复用现有 semantic_identity/preparation_revision，不额外建缓存服务。
- 原 sampler、顺序、seed 配额、来源范围保持。

文件：policies/ours/tool_pool/search.py  
函数：ProblemSearch.case_record()、public()

- 对 A3 发布的 context_ref 使用相同投影。
- self.cases 中 Host 原始 context 继续保留给正式 reference 解析。
- public() 继续走共用 public_case，不另写第三种隐藏规则。

文件：

- policies/ours/tool_pool/ours_critic_api.py::public_case()
- policies/ours/tool_pool/case_data.py::public_case()、load_case()

对返回的 case.context 使用相同投影，原隐藏字段列表继续生效。

### 3.4 不能因去掉业务字段而破坏相机 reference

文件：

- policies/ours/tool_pool/case_data.py::load_prepared_case()
- policies/ours/tool_pool/published_references.py::resolve_published()
- policies/ours/tool_pool/reference_bindings.py::resolve()、reference_catalog()

公开 context_ref 不再含 Host frame，因此 A12 preview/self-test 的参考绑定必须改为：

1. 验证当前 case 的 execution_id/capture_id 与已经授权的 snapshot 相同。
2. 使用这个捕获 snapshot 中原 after.camera_frames 与 stamp，构造仅用于 resolve 的绑定上下文。
3. 这里的 after 是原 anchor 捕获的记录来源；不得为了通过匹配而改成任意最新 sample 或消费者结束帧。
4. 再执行原 spec.sample_phase、camera/frame/unit 和参考授权检查。
5. 将结果通过原 API 的 references 返回；返回的 case.context 仍是公共投影。
6. snapshot/绑定证据缺失则按原 unavailable/unknown 处理，不伪造帧号。
7. 公开观测若本身带有需要校验的时间声明，发生不匹配仍报原绑定错误，不得用补入的 Host 值掩盖。
8. A12发布参考与正式 search 解析同一来源时，结果和错误语义必须一致。

参考绑定的小型共用函数放在现有 reference_core.py 中，由正式与published解析复用，不各写一套补帧规则。自动补充只针对保留的 context.input_frame 绑定选择器：camera_state 使用该spec按原规则解析出的camera subject；visible_geometry/mask使用原camera_binding。任意自定义time_binding不得自动补成某帧，未知选择器仍保持原missing/binding error。选择Host元数据时必须使用原anchor capture的已验证sample，而非当前consumer checkpoint；无合法anchor不能推断。已有值有冲突时不覆盖。

不要新增一个 raw_context.json 挂在普通材料目录供 Agent 读取。复用已有 A12 授权 snapshot，不把 snapshot 扩展给 A3/A4/A5。参考说明中把 context.input_frame 标清为 Host 参考绑定字段，不能继续称其为工具必填公开输入。

### 3.5 全局/方向工作包与直接文件读取必须一起修

修改这些真实出版入口：

| 文件/函数 | 必须处理 |
| --- | --- |
| rebuffer.py::public_trace() | public_observations、calls[].context 在 externalize/project_record 前投影 |
| views.py::bootstrap_summary() | ctx、context_fields、编码示例都来自同一公共投影 |
| preparation.py::prepare() 发布循环 | prepared case 的 context_ref 落盘即为公共值 |
| search.py::ProblemSearch.case_record() | A3 case 的 context_ref 落盘即为公共值 |
| packet_reader.py::Reader.materials() | 摘要、available_fields、full export 与公开落盘值一致 |
| context_index.py::catalog()/public_entry() 的公开展示 | 不把 Host frame/stamp 列为业务字段；原始 Host index 不修改 |
| reference_bindings.py::reference_catalog()、delivery.py 的接口说明 | 区分业务输入与授权参考绑定选择器 |

递归检查新包引用到的公开 L3/context 附件，不能只检查首屏 JSON。材料包继续仅包含执行记录，不把本阶段任务和提示词塞进去。

公开 trace 可以保留原有明确标识的来源信息；它必须属于 provenance，不混入可送给工具的 business context，也不能把其有无解释成业务输入可用性。

同时把 rebuffer.py 的既有 SCHEMA 更新为 ours-public-execution-v4-public-context，让 get_packet() 的内容缓存身份发生变化。不得修改 SAMPLING、select() 的 snapshot identity 或随机种子；相同来源必须选择相同 execution 和 T 编号，只重新生成新的公开内容。旧包及其manifest字节保持原样。不能改了 public_trace 却复用旧的含raw字段缓存。

### 3.6 兼容规则

- 原 trace、monitor、context index、snapshot 及历史包字节不改。
- 新阶段使用新 helper 和新身份；旧冻结阶段继续要求原运行时，不静默重解释。
- 已有不可变工具如果错误地把 Host 元数据作为 required 输入，不能自动改写合同、填0、猜帧或删除池项。后续需要按原工具版本机制明确修订其业务合同。
- A12在新投影下应能在冻结前发现 required 输入不可获得，修订未冻结设计；不能把该问题拖到最终评测再依赖 fallback。
- 核对 agent.py、sandbox.py、Builder/自测发布路径中 ours_public_api.py 的版本一致。它已在现有分发/身份路径中，复用，不新增发布平台。

## 4. 修复二：READY 必须表示声明的局部功能完成

### 4.1 不改原搜索停止算法

文件：

- search.py::ProblemSearch.run()
- validation.py::candidate_summary()
- scoring_core.py::aggregate()
- critic_math.py::score_result()

保留：

- 同一问题冻结 case、critic、epoch。
- 原评分聚合、量化、排序、同分处理。
- quality case 全部满足 READY、拒绝正确且无原规则下未验证 case，才整体 READY。
- 真正 READY 时立即结束；未 READY 按原上限继续。
- INSUFFICIENT_EVIDENCE/MAX_ROUNDS 等原退出语义。

不要在这些函数中加 min_inner_rounds=2/3、随机延迟停止、失败任务强制内循环或全局 score>=某常数。

### 4.2 A12 设计输出必须说清功能完成条件

修改：

- prompts/a12_guides/02_contract_evaluation.md
- prompts/a12_guides/04_critic_verify.md
- prompts/target_critic.md 的概览
- authoring.py::reference()/reference_for_step()

写入通用规则：

- 先定义消费者要做出的决策、合法输入域和预期行为，再定义测量与完成条件。
- 核心功能正确性如果不可缺少，必须参与 ready。不能仅放进 ranking 或 diagnostic。
- 必要条件通过但功能目标尚未达到时，输出可以合法，但 ready=False。
- 对连续优化，使用有单位、有依据、冻结前确定的局部完成条件；使用现有 gate 表达。不能因为当前候选容易做到就放宽目标。
- 对精确计算，正确完成允许首轮 READY；不要把同一公式的三种写法当三种功能方法。
- score 的数值尺度属于该 critic，不预设0到1，不跨不同问题直接比较。
- 不从“累计任务失败”推导某个工具一定有错；也不从工具 READY 推导任务一定成功。
- 排序指标必须测量实际数值输出及独立证据。文本标签、解释和未经独立校准的自报 confidence 不得凭自身抬高功能分数。
- 当某标签确有合同语义时，必须核验对应的实际行为/几何关系，而不是只查标签是否位于偏好列表。
- 评价只支持几何性质时，局部目标如实限定在该性质，不声称已验证碰撞、可达性、保持接触或任务完成。

### 4.3 使用现有 gate 与独立 fixture 验收

不增加功能门槛配置语言。沿用 metrics 的 gate/ranking/diagnostic、参数、ready、score。

A12必须在现有 fixture 文件中给出：

- 达到功能目标的正常正例。
- 合同合法但功能不正确或未达功能目标的正常反例，expected.ready=False。
- 同输入下更好/更差输出的独立排序依据。
- 当前目标适用的退化、边界、缺证据与正确拒绝。

反例必须真的触及功能，而不只是“少一个字段所以schema报错”。若精确合同已经穷尽合法输出、功能错误必然属于合同错误，则沿用 contract_error 反例，不能为凑合法反例放宽合同。Host不增加一个识别所有科学语义的审批器；这些要求通过明确指引、独立答案和通用回归落实。

保留 validation.validate_metrics() 对 ready=True 与声明 gate 一致性的检查。不要用 score_result() 自动推导 READY，它不知道各工具的功能含义。

### 4.4 通用反例要求

在适用时用现有 fixture 表达：

| 反例 | 应验证 |
| --- | --- |
| 合法但选择错误 | 核心决策错误不能 READY |
| 数值输出不变，只改解释/标签 | 无独立功能变化时不能加分 |
| 自洽但明显离开声明目标域 | 不能仅因满足最小位移或数量就通过 |
| 固定输出或回显输入 | 不能伪装成依赖当前输入的有效决策 |
| 永远拒绝 | 在正常可处理输入上应判错 |
| 所有必要条件过了但功能尚不充分 | 不应提前结束 |
| 确实完成全部功能条件 | 应允许提前结束，不能永远 READY=False |

不把本次实验的动作名、目标名或10米数值写入生产规则；通用测试可以用任意明确越界的合成值。

## 5. 修复三：preparer 不得提前清空困难输入与拒绝分支

### 5.1 InputUnavailable 的统一语义

修改 ours_public_api.py::InputUnavailable 的文档、A12设计/准备子指引及 authoring 参考。

| 情况 | 处理 |
| --- | --- |
| 必需字段真缺失、无法解码、必需历史绑定不可用，不能构造声明输入 | InputUnavailable，保留原排除理由 |
| 明确在冻结前声明且与消费者一致的适用域之外 | 可 InputUnavailable；不能为了让分数好看而缩域 |
| 数据存在且可解释，但稀疏、遮挡、支撑不足、没有合适动作 | 保留合法输入，由 classify_case 判 quality/expected_rejection/unscorable |
| 实现bug、未声明异常或错误计算 | 原错误传播，不包装成 InputUnavailable |
| 冻结后发现设计不成立 | 原失败路径；不改case、不解冻、不删除已准备问题绕过验收 |

不笼统禁止任何点数、尺度或类型约束。禁止的是把“能否轻易产生合格输出”作为未声明的筛选条件。输入 schema 必须能表示工具声明需要处理的合法不足证据状态。

保持 preparation.prepare() 原规则：只有 input_unavailable 可作为缺输入排除；其他执行/基础设施错误不能变成可接受缺失。

### 5.2 新增最小的 prepare→classify 自测连接

现有 classification fixture 只检查人工写好的 inputs，无法证明 preparer 会保留相应原始输入。解决此断链只增加一个可选布尔字段，不新增 fixture 类型。

文件：authoring.py  
函数：classification_fixture()

新增关键字参数 prepare_from_context=False：

- 真正 bool 类型；不接受整数1、字符串。
- 为 True 时在原 classification fixture 写入 prepare_from_context。
- 原 case 仍为 {inputs, context}。
- context 是独立构造的公开原始上下文。
- inputs 是独立写明的预期提取结果。
- expected.evaluation_status 继续使用原枚举。
- helper仅构造数据，不能 import/执行提交的 preparer。
- 无标记/False 的旧记录保持原解析含义，但不算经过 preparer 的覆盖。

同步 reference()、reference_for_step() 的格式说明与调用示例。

文件：validation.py  
函数：fixture_preflight()、a12_static_diagnostics()

- 该字段只允许在 classification fixture 使用。
- True 时必须存在能送给 preparer 的 context；沿用已有 case/case_ref 权限，不接受任意路径。
- case_ref 路径必须来自当前问题已发布集合；内联 synthetic case 仍只有 inputs/context。
- 检查 expected inputs 符合原输入 schema；不得因为有该标记就跳过类型和reference校验。
- 新A12完整交付要求至少一个标记为True、预期quality的独立内联synthetic链路fixture，case.inputs与case.context均独立写明。
- 如果声明了业务 rejection 输出分支，再要求至少一个标记为True、预期expected_rejection的独立内联synthetic链路fixture。
- 带case_ref的prepare回放仍可支持，但其inputs来自原preparer输出，不计入上述独立提取答案覆盖，不能用自证替代边界验收。
- 这是合成测试覆盖，不要求正式case里必须有拒绝比例。
- 只有无法构造业务输入时才发生的拒绝属于 InputUnavailable；不能声明一个从任何合法输入都不可达的业务 rejection 分支。设计必须在冻结前解决这一矛盾。
- 静态诊断定位 fixture ID、行号和字段；不新增模型审批。

旧格式仍能读取；新提交的完整覆盖校验可以要求新增测试。不要为了兼容旧测试而把缺覆盖静默算通过。旧冻结运行匹配原runtime，不按新规则重判。

文件：self_test.py  
函数：run_critic_self_test()

在原 preparer SHA 与冻结合同核验之后，处理带标记 fixture：

~~~python
# 示意顺序；复用现有 isolated_call / codec / report，不照抄新接口。
prepared = isolated_call(
    "prepare",
    frozen_prepare_source,
    {"inputs": public_context(fixture_case.context)},
    existing_self_test_directory,
)
~~~

具体行为：

1. 仍在原隔离 worker 执行，不在 Host 进程导入 Agent 代码。
2. 返回 input_unavailable：该fixture失败，错误原因标为 preparer_filtered_declared_case，不能当作成功拒绝。
3. 其他错误：保留原执行错误域，不能吞掉。
4. 返回成功：验证实际输出 schema，并与 fixture 独立写明的 inputs 作结构及数值核对。
5. 核对使用现有 validation.canonical_value(actual_inputs) == validation.canonical_value(expected_inputs)，保持数组shape/dtype、tuple/list、null/empty等语义；不能只比摘要、shape或打印字符串，也不能用直接ndarray比较或忽略类型的runtime_public.same_value。独立提取fixture采用可精确表达的字面量，不新增容差协议。
6. 将实际提取结果送入 classify，而不是继续使用人工 inputs 绕过提取错误。
7. 用原 check_fixture 检查分类答案，写入原报告。
8. 不添加正式case，不改变采样、case ID、评分分母或seed覆盖。
9. 仅对少量标记边界fixture执行；不把全部正式case额外准备一遍，不新建持久缓存。

冻结前，Agent在原会话/执行环境中用计划的正常与拒绝上下文普通自查 preparer；这不是新的可信收据。冻结后的 native self_test 仍是验收入口。任何自测失败都不自动解冻。

### 5.3 准备摘要展示

复用 prepare() 已有 attempted、case_count、exclusion_counts、seed_counts、binding_counts、errors_path：

- A12准备结果首屏同时展示尝试数、接受数、排除数和直接错误入口。
- 不能只显示“已收集48条”。
- 沿用已有排除记录定位原因，不增加一轮扫描原始点云。
- 分类完成后的 quality/expected_rejection/unscorable 分布使用原case_plan。
- 不强制拒绝比例，不按任务结果挑容易case，不改变每seed采样顺序。
- 不把大量同种错误全文注入上下文；保留计数和准确明细入口。

具体修改 packet_reader.py::Reader.sections() 的 prepared 分支，把字段顺序调整为 version、summary、preview、preparation_contract、target，再接原剩余字段，防止大preview把摘要挤到后页。robolab/benchmark/stage_tools.py::StageTools.execute("prepare_cases") 已返回完整summary，保持与bundle.summary同源，不增加第二次准备或计算。

## 6. 修复四：同一局部功能的离线与在线输出质量判定一致

### 6.1 统一生成 critic 的组织方式

修改 A12 critic 指引、authoring 的示例；新生成 critic 采用一个共享的纯 assessment 函数。

~~~python
def assess(inputs, output, parameters, authorized_evidence):
    # 统一计算实际测量、可用性、该局部功能完成条件与排序质量。
    # 不执行机器人，不读取未授权来源，不根据调用入口改变标准。
    ...
~~~

- evaluate(output, case, api) 调用它并组装现有 score_result。
- 对同一局部功能的 check_effect(output_quality) 调用同一个函数，按该goal的判定组装 effect_result。
- 不要求所有工具实现一个新的正式函数签名；这是代码组织方式，不由Host AST检查函数名。
- 不允许仅因输出存在、是字典、measure未抛异常，就判功能pass。
- 拒绝分支必须结合输入证据判断拒绝是否正确，不能无条件pass。
- execution_effect继续依据真实关联动作和检查点证据，不能用该纯函数替代物理测量。
- 缺参考、数学异常、绑定冲突、合法拒绝保留原不同语义，不能catch-all转换成0分或pass。

### 6.2 增加一个纯构造便利函数，复用两种现有 fixture

文件：authoring.py  
新增：paired_output_quality_fixtures(...)

功能：

- 接受同一业务case、output、单subject的已归一化output_quality checker、授权references。
- 接受独立显式 output_expected、event_expected 和 answer_source。
- 用原 output_fixture()、event_fixture()生成两条现有格式记录。
- inputs/output/context来自同一份业务值，但各记录独立复制，修改一份不得污染另一份。
- 使用原codec、ID和fixture文件，不增加pair存储层或新record类型。
- output_fixture接收配置声明的完整离线references；event_fixture只接收checker.reference_ids允许的子集。不能先统一裁剪再给两个入口，否则合法离线参考会丢失；也不能把完整离线参考全部交给在线checker。
- 只为subject_output_available、单subject的局部输出质量做这个便利构造；从subject_role或长度为1的subject_roles按现有规范取角色。多subject/其他checkpoint明确报参数不适用，继续用原event_fixture构造，不默选第一个subject。
- 不执行critic，不从实际返回值推算expected，不自动把ready映射成pass。
- expected保持独立提供，不能用“两个实现返回相同”代替正确性答案。
- 参数继续来自同一冻结critic配置，不让fixture自行换一套参数。

把该helper加入reference()/reference_for_step()及原自测说明。保持纯数据工具，不增加新native tool。

### 6.3 沿用自测执行路径并检查实际覆盖

文件：

- validation.py::fixture_preflight()
- self_test.py::run_critic_self_test()
- authoring.py::coverage_summary()

执行原output和event两条fixture即可分别核对独立答案。第一版不建立自动扫描所有case的跨目标等价系统，不增加新的事件配对ID。

新A12交付对每个声明的 output_quality checker 提供真正执行checker的独立功能fixture，使用原expected.status/gate_cases。功能通过和失败均可从合法输出到达时，两类都必须测试；不能把这条原则变成要求所有数学合同凭空存在合法失败输出的统一规则：

- checkpoint必须达到，subject roles正确，必要references可用，才算该checker被测试。
- 仅有Host预条件unknown的fixture不能声称checker已覆盖。
- 失败fixture应触及该goal声明的功能条件，而非仅靠缺subject阻止checker运行。
- 若schema已穷尽合法输出并保证某个精确子目标，其不合格输出通过原contract_error fixture验证；该记录不算checker已执行，但也不能因此要求扩大合同、伪造可达失败事件或拒收合法精确工具。仍须有真正执行该checker的独立正常fixture。
- 对仅证明“输出存在”的检查，如实标明其证据范围，不能当作某个未测功能的通过；新设计不要用它代替局部功能评价。Host不自动判断所有goal的科学充分性。
- 复用executed_effect_checkers和原not_tested记录；新交付的声明输出质量checker如果没有任何真正执行的独立fixture，明确自测失败。适用的功能正反覆盖由独立fixture及本规范回归验证，不新增Host科学判断器，也不无条件要求每个checker都出现pass/fail两个值。
- 不扩大这条要求到所有execution_effect的全部真实情形；现有物理效果边界和缺证据规则保留。

### 6.4 必须保留的非等价情况

以下情况不能机械要求 ready == (status=="pass")：

| 情况 | 正确行为 |
| --- | --- |
| 工具有多个局部子目标 | 一个子目标pass不表示整体READY |
| 正确拒绝 | 单输出evaluate可能ready=False，拒绝行为检查可以pass；正式expected_rejection仍走原分类规则 |
| output_quality完成但真实动作失败 | 两者可以同时成立，不伪造物理成功 |
| checkpoint未到达、角色不匹配或参考不可用 | Host unknown，checker未执行；不能当功能失败或通过 |
| 在线checker只获离线reference子集 | 只使用授权子集；需要更多证据的目标不得假装已测 |
| 联合多subject效果 | 按原subject_roles与真实作用域判断，不套单输出便利函数 |

因此，两入口使用相同业务输入和共享判定函数，并用独立预期分别验收；不把所有goal强制缩成一个布尔值。

## 7. 问题选择、原方法对照与反馈：不再演化同一个空洞代理

### 7.1 A12选择顺序

修改 prompts/a12_guides/01_diagnose_route.md、02_contract_evaluation.md：

1. 从实际执行与实际源码确定消费者的失败决策。
2. 区分局部调用/参数/控制流bug，与需要改进的可复用决策。
3. 明确当前方法、输入取得方式、适用域及失败边界。
4. 区分精确计算与可优化方法空间。
5. 先确认可比较的独立证据，再设计目标与critic。
6. 预先说明什么合法输出仍不够好，什么输出才算完成。
7. 最后准备完整原授权case与适用的边界fixture。

继续允许0至3个问题。没有可辨识的离线目标时，不制造“更分散/更像某公式”的弱问题凑数；在原integration_note说明证据限制和A4可做的工作。

不得把当前reference程序的偶然静态偏好一律固化成新工具的科学真值。对消费者的真实接口约束要遵守；对消费者本身可修改的策略选择，要判断其是否正是问题来源。

### 7.2 U_ref 的含义必须准确

文件：

- search.py::ProblemSearch.score_all() 现有U_ref产生处
- views.py::feedback_brief()
- prompts/inner_propose.md
- OURS_IMPLEMENTATION_PLAN_new.md

保留U_ref现有定义，不偷偷改其分母和诊断标签。明确写出：

“U_ref是本问题新候选中的诊断参照；improve/regress/tie只针对它，不代表相对原工具、当前程序或真实任务成功率的改进。”

若已有真实原方法在相同合同和相同case上的正式结果，可以并列展示其准确来源。没有则明确没有，不能制造一列baseline或拿不同epoch分数相减。

本轮不新增自动baseline抽取/适配/执行管线。对真实任务收益的原方法对照，复用A4现有候选名额：在确有比较价值时保留一份原决策与一份新决策的尽量同构程序，保持其他改变可解释；不增加候选数量、不强制每轮消融、不因没有可比旧合同而阻止新能力探索。无同构对照时，反馈只能报告观察关联，不能宣称因果增益。

### 7.3 A3与A4/A5交接

A3收到同一份现有反馈中的：

- 各候选合同状态、功能READY、原score、具体失败条件及直接case入口。
- 冠军与U_ref的区别。
- 合同合法但功能未完成时，继续修改方法，而非只改标签/格式。
- 冻结critic若出现明确科学冲突，沿原失败路径说明，不修改阈值迎合候选，不新增自动重开会话。

A4：

- 确认所有required业务输入来自实际公开接口或程序明确保存的公开历史，不能依赖开发专用provenance。
- 正常/拒绝输出必须实际改变消费者控制流程，保留原合法fallback。
- 不把“声明工具依赖”“函数returned”描述为“工具发挥作用”。

A5：

- 在已有notes中区分output_quality、execution_effect、消费者实际采用/拒绝、fallback和任务结果。
- 对“输出质量全过但相关动作持续失败”的情况，给出同一作用域下的现有事实与具体未覆盖能力。
- 不新增成功率入池门槛或自动归因结论，不因为任务失败就直接判工具失败。
- 不创建新报告或平台；下一A12按已有入口获得这些事实。

## 8. 文件与函数实施清单

按功能修改实际需要的行；标记“核对”的文件不要求为制造diff而修改。

| 范围 | 文件/函数 | 动作 |
| --- | --- | --- |
| 公共上下文 | ours_public_api.py::public_context / InputUnavailable | 新增唯一投影；定义缺输入边界 |
| 在线上下文 | monitor.py::save_context / invoke | 内部保留完整证据；公开返回投影；scope来源绑定 |
| 执行phase | resident.py::PrivilegedResident.run.collect | 保留私有采集边界，核对无业务依赖 |
| 效果检查 | effects.py::classify | Host绑定与checker公开上下文分离 |
| 正式准备 | preparation.py::prepare / bound_context / verify_binding_cases | worker入口与公开context_ref投影；保持完整冻结来源 |
| 发布case | search.py::ProblemSearch.case_record / public | 公开case投影，Host原case不丢 |
| case读取 | case_data.py::public_case / load_case / load_prepared_case | 同一公开结构；参考解析使用授权snapshot绑定 |
| checker case | ours_critic_api.py::public_case | 与case_data投影一致 |
| 参考绑定 | reference_core.py共用绑定函数、published_references.py::resolve_published、reference_bindings.py | 正确恢复Host绑定；更新目录说明 |
| 记录出版 | rebuffer.py::public_trace / SCHEMA / get_packet、views.py::bootstrap_summary | 公开L2/L3一致；新内容身份不改变采样 |
| 读取展示 | packet_reader.py::Reader.materials、context_index.py公开catalog | 不再宣传Host字段为业务输入 |
| 测试构造 | authoring.py的classification_fixture、paired_output_quality_fixtures、reference、coverage_summary | 一个可选提取标记、一个纯构造便利函数 |
| 静态验收 | validation.py::fixture_preflight / a12_static_diagnostics | 类型、合法字段、完整覆盖与位置错误 |
| 原生自测 | self_test.py::run_critic_self_test | 实际prepare→classify；检查output_quality有效正反覆盖 |
| 搜索逻辑 | search.py::run / score_all、validation.py::candidate_summary | 保持停止与聚合；说明U_ref实际含义 |
| 首屏反馈 | views.py::feedback_brief / render_brief | 准备覆盖与功能失败易读；不重复灌全文 |
| 提示词 | target_critic、四个a12_guides、inner_propose、program_compose、pool_maintain | 同步第4至7节的通用语义 |
| 发布身份 | sandbox.py::semantic_identity、agent.py、builder.py | 核对所有helper发布和身份覆盖，必要时修复 |
| 文档 | OURS_IMPLEMENTATION_PLAN_new.md、docs/validation/ | 唯一规范同步，保存真实验收证据 |

以上tool_pool文件默认位于policies/ours/tool_pool/；agent.py、builder.py具体入口以当前仓库实际函数为准，不创建平行实现。

## 9. 必须完成的验收用例

使用现有unittest框架。用通用合成目标与生产函数，不复制本次任务名和实验常数作为生产分支。测试名称可调整以适合现有类，但断言不能删。

### 9.1 跨阶段输入与来源边界

| 用例 | 建议测试模块 | 必须断言 |
| --- | --- | --- |
| P01 同公开观测、不同collector | test_resident_protocol / test_runtime_ownership | collector返回stamp/frame、None、缺frame时，业务context结构和值相同 |
| P02 一致性到实际工具调用 | test_runtime_ownership | 同输入在三种phase选择同一工具版本和同一参数，不因缺Host元数据走fallback |
| P03 Host参考仍可用 | test_reference_boundaries | 业务case不含Hostframe/stamp；原授权相机reference仍available |
| P04 preview与正式解析一致 | test_a12_critic_self_test / test_reference_boundaries | 同源同spec的available/value/reason一致 |
| P05 不掩盖来源冲突 | test_reference_boundaries | 时间/相机/unit/来源冲突仍失败，不被“补正确值”修掉 |
| P06 自构scope兼容 | test_effect_intervals | 无ID可跑纯工具；合法ID+arm可用；未知ID或保留字段冲突明确失败 |
| P07 公开附件落盘清理 | test_execution_packages / test_three_level_records | A12/A3case、bootstrap、全局/方向包及公开L3不残留Host业务字段；不是只验Reader返回 |
| P08 组合历史输入 | test_context_bindings | 各binding.context相同投影；来源SHA、严格过去、失效动作、不回退旧观测仍有效 |
| P09 codec与幂等 | test_public_authoring | dtype/shape/tuple/None保留，输入不被修改，投影幂等；observation内部合法同名字段不误删 |
| P10 原证据与恢复 | test_capture_budget_resume | 原trace/index/snapshot字节不变；新runtime恢复一致，旧冻结不会静默迁移 |
| P11 内容缓存升级 | test_execution_packages / test_three_level_records | 相同来源发行净化后的新包，execution/T编号不变，旧包字节不变；不会命中旧raw内容缓存 |
| P12 scope来源跨封存 | test_effect_intervals / test_runtime_ownership | 正常关闭与强停未关闭两种scope，seal→reload→classify都能恢复同一anchor；公开call context干净；无anchor不猜测。效果仍遵守真实reached/completed，不伪造成功 |

P02必须贯通消费者构造输入与Scope.call/dispatch，不只比较两个字典。用通用工具桩，不依赖本次抽屉policy才能通过。P07只检查公开业务上下文及其附件；A12原授权snapshot/reference中的Host元数据必须保留，不得为了让扫描全绿把合法证据一并清空。

### 9.2 READY与内循环

| 用例 | 建议测试模块 | 必须断言 |
| --- | --- | --- |
| R01 合法错误决策 | test_a12_critic_self_test | 合同合法但功能错，正确critic为ready=False；错误critic自测失败 |
| R02 合法但未完成→第二轮完成 | test_problem_evolution | 第一轮不提前停，第二轮READY；case/critic/epoch不变 |
| R03 真正首轮完成 | test_problem_evolution | 首轮立即结束，绝无强制最小轮数 |
| R04 标签不代替功能 | test_a12_critic_self_test | 无功能变化的文本标签变化不加分；靠标签加分的坏critic被独立答案拒绝 |
| R05 自洽但越出目标域 | test_a12_critic_self_test | 不能因达到最小扰动或奖励上限就判完成 |
| R06 分数尺度不被重写 | test_offline_scoring | 原非负分数尺度、seed等权、量化、同分规则保持 |
| R07 全部未达标 | test_problem_evolution | 保持原MAX_ROUNDS，不能为了成功记录降低条件 |
| R08 拒绝与未知 | test_offline_scoring / test_reference_boundaries | 正确拒绝、unscorable、candidate error及critic error不混淆 |

R02不能写一个测试专用的停止器；必须调用实际ProblemSearch.run或其原测试替身基础设施。

### 9.3 prepare→classify与筛选

| 用例 | 建议测试模块 | 必须断言 |
| --- | --- | --- |
| C01 标记格式 | test_public_authoring | 仅classification、真正bool；helper不执行提交代码 |
| C02 拒绝域未被过滤 | test_a12_critic_self_test | 同一合法不足输入：坏preparer抛InputUnavailable导致失败；正确preparer保留后expected_rejection通过 |
| C03 实际提取结果参与分类 | test_a12_critic_self_test | preparer错值/丢字段/伪造默认值不能被fixture人工inputs掩盖 |
| C04 原采样接受困难输入 | test_a12_demand_protocol | 合法困难输入占原采样名额，不被后续容易样本替换 |
| C05 真缺失与bug分离 | test_a12_demand_protocol | 真缺字段排除有理由；实现异常仍中止 |
| C06 正式与合成分离 | test_problem_evolution | 合成fixture不改变case ID、分母、seed、ranking |
| C07 不自动解冻 | test_a12_demand_protocol / test_capture_budget_resume | 新链路fixture失败不改冻结target/preparer，不删除已准备问题切零问题 |
| C08 新交付覆盖 | test_public_authoring | 缺独立synthetic quality链路fixture或声明拒绝却无拒绝链路fixture时明确失败；case_ref回放不替代独立覆盖；不是要求正式拒绝比例 |
| C09 大数据与绑定 | test_context_bindings | tuple/ndarray及public_bindings往返正确，不扩大recorded_read权限 |
| C10 准备摘要首屏 | test_interface_review | 大preview时summary仍先展示；native prepare返回与bundle.summary的attempted/case_count/exclusion_counts/seed_counts一致，不额外扫描 |

### 9.4 离线与在线输出质量

| 用例 | 建议测试模块 | 必须断言 |
| --- | --- | --- |
| Q01 同业务值构造两条fixture | test_public_authoring | 深复制互不污染；原codec/ID/preflight有效；expected由调用者提供 |
| Q02 不能只看输出存在 | test_a12_critic_self_test | 可计算但功能失败的输出：错误在线checker被测出；共享assessment版本通过 |
| Q03 同一功能正反例 | test_a12_critic_self_test | evaluate/check_effect分别满足独立答案，不能复制同一错误充当正确 |
| Q04 正确与错误拒绝 | test_a12_critic_self_test | 应拒绝时拒绝检查pass；可处理时永远拒绝失败 |
| Q05 子目标与整体 | test_a12_critic_self_test | 子目标pass、整体未READY是合法情况 |
| Q06 局部质量与真实动作 | test_effect_intervals | 输出质量通过但实际动作失败可以同时存在 |
| Q07 Host unknown边界 | test_a12_critic_self_test | checkpoint未到/缺role/缺reference时checker未执行，不计已测覆盖 |
| Q08 reference子集 | test_reference_boundaries | checker不能通过成对helper获得额外离线参考 |
| Q09 有效覆盖 | test_a12_critic_self_test | 无checker实际执行的unknown-only fixture不能通过；在本测试确有合法功能失败输出的目标上，仅测存在不能通过独立功能反例 |
| Q10 中止与收据 | test_runtime_ownership / test_capture_budget_resume | 失败/超时保留已完成记录，不能产生passed；原强制停止scope记录不回归 |
| Q11 精确合同例外 | test_public_authoring / test_a12_critic_self_test | schema已保证某子goal时，用contract_error验证不合格值并执行正常checker，不强制构造合法失败或扩大合同 |

测试报告必须区分“框架能拒绝所提供的坏critic反例”与“Host自动发现任何科学缺陷”。本规范不宣称后者。

## 10. 实施顺序与验证命令

按以下顺序完成，不并行改同一关键模块：

1. 增加公共投影与Host绑定分离，贯通在线、离线、公开落盘和参考解析。
2. 完成P组与原reference/恢复回归，确认没有为了清理业务字段丢失Host证据。
3. 增加prepare_from_context与paired_output_quality_fixtures，复用原隔离自测。
4. 同步READY/筛选/一致性指引和authoring参考；补齐R/C/Q组测试。
5. 同步反馈、U_ref说明、A4实际输入取得和A5短事实。
6. 更新唯一实现规范与验收文档。
7. 定向测试通过后跑一次全量CPU回归；有新失败先定位，禁止吞异常或跳过相关测试。
8. CPU通过后再用新运行验证模型行为与正式执行收益，不改旧归档。

在My_Project目录、项目认可的Python环境执行：

~~~bash
PYTHONPATH=scripts/ours/tests OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B -m unittest \
  test_public_authoring test_a12_critic_self_test test_a12_demand_protocol \
  test_context_bindings test_reference_boundaries test_effect_intervals test_interface_review \
  test_execution_packages test_three_level_records test_problem_evolution \
  test_runtime_ownership test_resident_protocol test_capture_budget_resume

OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B -m unittest discover -s scripts/ours/tests

git diff --check
~~~

若执行环境缺少项目隔离能力（如Landlock不可用），明确记录环境阻塞，在具备原能力的环境补跑。不能把环境错误说成代码回归，也不能把未执行集成用例记为通过。

模型/真实执行验收继续使用既有预算和seed设计。检查：

- 原来“合法但功能错”的候选是否被拒绝READY。
- 后续内轮是否依据相同冻结case的具体功能失败修改方法。
- 真正首轮完成是否仍能结束。
- 正式case是否覆盖声明适用域，拒绝边界是否可从preparer到达。
- 同一公开输入在开发与最终评测是否可使用同一工具。
- output_quality、execution_effect和任务结果是否分别准确报告。
- 新工具相对原决策是否有可解释的收益证据。

不以“三轮更多”“问题更多”“READY更少”作为成功指标，也不预承诺成功率提升。修复普遍工程/评价漏洞与证明真实收益是两个验收层面。

## 11. Codex交付物与禁止的省事做法

交付：

1. 修改代码、通用提示词、测试与唯一实现规范。
2. docs/validation/下本次实际命令、环境、HEAD/工作树状态、通过/失败/未执行项及完整日志。
3. 简短变更说明：四条主链分别改了什么，如何验收，有哪些剩余证据限制。
4. 明确记录是否调用模型/仿真、是否变更历史工件。本任务默认只实施与CPU验收，不能自行重判旧结果。

禁止：

- 只修改实验生成的critic.py、preparer.py或冻结policy，就宣布系统问题解决。
- 只改提示词，不接通公开投影与prepare→classify测试路径。
- 只在Reader隐藏字段，实际公开文件仍暴露同一raw上下文。
- 删除Hostframe后让相机reference全面unknown，再称权限更严格。
- 为填齐业务字段开启heldout私有采集、猜帧号或填默认0。
- 为增加内轮而把ready恒设False，或增加最小内轮数。
- 把所有合法输出/所有拒绝输出/所有可计算输出都判pass。
- 让preparer先求解“是否能通过”，再只保留可通过输入。
- 强制所有正式case集合都有固定拒绝比例，或混入合成fixture补数量。
- 为实现离线在线一致性而把所有子goal、物理效果和整体READY硬绑成同一布尔值。
- 从被测试的critic生成预期答案，或以两个相同错误实现互相验证。
- 重新解释U_ref、跨epoch分数或观察性任务关联为原方法的因果改进。
- 新增自动科学审批/归因平台、自动解冻重试状态机或额外Agent报告。

完成标准：公开业务输入跨阶段一致且Host证据完整；合法困难/拒绝输入能经过真实preparer到达原分类器；READY覆盖声明的局部功能；相同局部输出质量在两个入口按独立答案验收；原搜索、权限、冻结和恢复规则仍然成立。
