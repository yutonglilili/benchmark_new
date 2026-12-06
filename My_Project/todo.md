你现在负责修改本仓库的 Ours 系统，统一公开坐标合同，并减少 A12 阶段不必要的材料读取、格式探索和交付返工。

直接检查代码、实施修改并完成测试，不要只提交分析或建议。所有改动只保留在本地，不上传、不推送、不合并远程分支。

一、总体目标与不可改变的边界

1. 先读取仓库 AGENTS.md 和 OURS_IMPLEMENTATION_PLAN_new.md，核实当前实际实现。
   下文中的路径均相对 My_Project。
   如果某项已经实现，检查其完整性并补齐测试，不再创建第二套机制。

2. 本次解决的是普遍存在的系统问题：
   - 公开接口合同不完整、不同入口约定不一致；
   - 材料编码、展示、字段选择和重复内容导致上下文膨胀；
   - Agent 为了解交付格式而反复阅读框架实现；
   - Agent 重复编写机械封装代码；
   - 多处参数定义、阶段进度不清导致返工。

3. 历史实验只能作为发现系统缺陷的证据，不能成为新规则的直接来源。
   禁止加入针对特定任务、物体、房间、seed、候选工具或历史程序的特判。
   禁止把某次 Agent 选择的抓取方向、角度、距离、重试次数、目标位置、
   评分阈值写成系统默认策略。

4. 区分机器人接口约定与任务策略：
   Lift2 TCP 的实际坐标轴属于机器人接口合同，可以明确规定；
   某任务应该从什么方向抓取、容许多少角度误差，属于任务决策，
   不得写成通用坐标规则。
   不得把 Lift2 的坐标定义应用到其他机器人或原始模型坐标系。

5. 保持现行研究方法：
   - 不新增 Agent 阶段或独立模型会话；
   - 不增加模型响应次数、工具调用次数等硬预算；
   - 不修改配置中的问题数、候选数、内外轮上限；
   - 不改变真实 case 的选择、分类、完整分母、seed balancing、
     正式评分、READY、Top1、验证集和 held-out 规则；
   - 不减少独立 fixture、必需覆盖和最终可信自测；
   - 不把 output_quality 通过解释成物理执行成功；
   - 不修改历史 target、critic、fixture、执行记录或报告。

6. 保留科学判断与机械处理的边界：
   Agent 负责能力问题、输入输出语义、指标、阈值、分类规则、
   评分逻辑、独立预期答案和效果判断。
   Host 负责准确提供事实、转换公开数据表示、生成确定性封装、
   校验格式和维护已有冻结及收据机制。
   不通过 Host 自动补全缺失的科学判断。


二、先核查并统一公开坐标合同

涉及：
configs/agent_tools/contracts/lift2_tool_contract.json
robolab/agent_tools/contracts.py
robolab/agent_tools/tools/perception.py
robolab/eval/lift2_prompt.py
robolab/benchmark/aspire_workspace.py
policies/ours/tool_pool/manifest.py
policies/ours/tool_pool/critic_template.py
policies/ours/tool_pool/prompts/
policies/ours/tool_pool/agent.py

1. 对照真实物理实现核实公共合同。
   当前 Lift2 的实际约定为：
   - TCP 原点：gripper_center；
   - 局部 +X：approach；
   - 局部 +Y：夹爪开合轴；
   - 局部 +Z：binormal；
   - R 将 TCP 局部向量映射到该接口声明的参考系；
   - 预抓取位移沿接近轴反方向，保持原姿态。

   不能因为 Agent 曾误用某根轴，就修改底层物理定义。
   原始抓取模型、相机、机器人基座和公开 TCP 的坐标系必须分开。

2. 在公共合同 JSON 中维护唯一的结构化 TCP 定义。
   相关工具引用它，不在各提示词中独立手写定义。
   每个接口仍明确自己的：
   frame、quaternion 顺序、单位、参考点、offset 含义。

   保留实际存在的 XYZW/WXYZ、world/base 差异，
   不进行全局统一替换。

3. 在 robolab/agent_tools/contracts.py 中提供公共合同读取、
   坐标引用展开和简短说明渲染。
   只解析专门的坐标引用槽，不干扰普通 JSON Schema 的 $ref。
   返回独立副本，未知或循环引用明确失败。

4. public_tool_catalog 必须保留上述元数据。
   逐层验证：
   JSON → resolver → catalog → Pool/工作包 → brief → packet_read。
   不能只修改源 JSON，却在字段白名单中丢失。

5. Ours、ASPIRE、CAP-X 的 Lift2 入口使用同一份定义。
   不扩大任务允许调用的 API 集合。

6. 角色提示只要求遵守所用接口的参考系、单位和四元数顺序。
   “完整复制来源 pose”的检查，只适用于输出合同明确要求复制的任务；
   不得要求所有生成工具都原样复制输入 pose。
   若合同允许计算新姿态或转换坐标，应按其声明验证。

7. 复用已有 orientation_error_xyzw 等通用数值函数。
   q 与 -q 表示同一旋转；零值、非有限值、错误形状明确报错。
   不把这些错误自动吞成零分、unknown 或通过。

8. 将公共合同、resolver 和投影实现纳入已有运行时身份。
   合同变化后不得静默恢复使用旧语义的阶段。


三、优化 Reader：分开原始证据、解码值与模型展示

重点修改：
policies/ours/tool_pool/packet_reader.py
policies/ours/tool_pool/case_data.py
policies/ours/tool_pool/context_index.py
robolab/benchmark/stage_tools.py

1. 明确三层数据：
   A. 冻结的原始证据字节；
   B. 解码后的 Python 公共值；
   C. 返回模型的展示表示。

   展示优化只改变 C。
   不改变 A，不改变正式 preparer 使用的 B，不改变授权范围或采样。

2. 修复 materials() 的读取路径。
   从 ContextIndex 取得公开 context 后，使用既有 public codec
   正确恢复 ndarray、tuple 等值，再生成可读展示。
   不把内部 npy/base64 编码字典直接作为业务内容交给模型。
   不让 Agent 为普通读取自行编写解码器。

3. 保留 dtype、shape、tuple 身份、数值精度和非有限值语义。
   不做舍入、不填默认值、不把 NaN/缺失/null/空列表合并。
   解码错误必须定位到对应记录，不能静默退回一份看似成功的数据。

4. 复用既有 summary/full 两种读取模式：
   - summary：结构、必要的小值、数组摘要和明确的完整读取入口；
   - full：所选字段的完整值，较大结果继续使用现有导出和分页。

   图像、大点云不能在默认摘要中展开为完整像素/点列表。
   full 结果不得偷偷变成摘要后仍声称 complete=true。
   保持 exported_complete 与 displayed_complete 的区别。

5. 增加显式字段投影：
   - cases 支持选择 inputs、context 等允许公开的字段；
   - materials 支持选择公开 context 的顶层字段；
   - 复用现有 sections/fields，不改变其含义。

   首版只实现清晰的字段选择，不引入任意 JSONPath 表达式语言。
   未知字段、非法组合明确返回结构化错误。
   投影不能绕过现有 case、problem、role 和来源身份检查。

6. 批量读取多个 case 时：
   同版本的共同合同、准备版本等元数据只展示一次；
   各 case 保留稳定身份和明确引用；
   仍可请求完整单 case 详情。

7. 可对完全相同的公开输入做展示去重：
   使用实际内容身份识别相同数据，保留全部关联 case。
   不得只按结构相同、长度相同或摘要相同去重。
   不得因此合并正式 case、context、私有参考或评测分母。
   先完成字段投影和批次共同元数据去重，不建立跨会话缓存平台。

8. prepared 页面先展示：
   版本、case 索引、公开合同和必要覆盖信息；
   大型材料文件清单放在后面。
   精确读取示例使用现有 fields 功能，避免默认返回大量文件名。

9. 原始证据、来源校验、读取权限和完整数据入口保持可追溯。
   展示去重不能被解释为模型已经阅读了全部内容。


四、优化初始 brief 和轻量事实

重点修改：
policies/ours/tool_pool/summaries.py
policies/ours/tool_pool/views.py
policies/ours/tool_pool/services.py

1. 初始执行摘要提供问题选择所需的真实公共事实：
   - 任务结局与覆盖；
   - 调用 returned/raised 等执行状态；
   - 返回值中的布尔/空值频数；
   - 公共合同明确的失败阶段、失败代码等结果字段；
   - 缺失、未记录及无法投影的数量；
   - 对应详细记录的读取入口。

   returned 不能被解释成动作成功。
   布尔 False、数值 0、null、缺字段、没有输出必须区分。
   不强迫所有工具具备 success 或 failure_code 字段。
   不从任务失败反推某个工具失败，不生成因果归因。

2. 从已有授权 monitor 生成这些事实。
   不为了初始摘要加载所有原始附件、图像或历史大载荷。
   当前波和历史范围沿用既有去重与授权规则。

3. 初始 brief 不展开每个操作的深层输出结构。
   完整结构仍保留在工作包，选定相关材料后再读取。

4. 精简 A12 初始工具目录。
   保留稳定 alias/version、签名、现有公开用途摘要、
   副作用、依赖、关键坐标/单位提示和完整合同查询入口。
   去掉 purpose/returns 等完全重复的展示。
   共同坐标定义明确展示一次，并保留可解析关联。

5. 只优化目录展示，不删工具、不改变 allow-list，
   不根据“看起来无关”移除可用能力。
   不用模型重新撰写一份可能失真的合同摘要。
   完整接口仍由原合同决定。

6. A3/A4 的展示按其职责处理，不能跟随 A12 一起过度裁剪。
   A4 已提供的完整当前程序及必要接口不得因目录精简丢失。

7. 阶段提示明确：
   初始 brief 已是 Host 注入的材料，可以直接使用；
   不要求为了证明阅读而再次调用 packet_read；
   只有缺少具体事实时才读取，并批量获取同一决策所需的独立材料。
   不新增阅读凭证或“必须调用某工具一次”的形式要求。


五、提供准确的 authoring 接口，减少阅读框架实现

重点修改：
policies/ours/tool_pool/validation.py
policies/ours/tool_pool/delivery.py
policies/ours/tool_pool/critic_template.py
policies/ours/tool_pool/agent.py
policies/ours/tool_pool/views.py

可新增一个小型公共模块：
policies/ours/tool_pool/authoring.py

1. 提供一份短而完整的 A12 authoring reference，包含：
   - 各交付文件的必要字段；
   - 函数签名及准确返回格式；
   - 数据进入函数前是否已解码；
   - case loader 用法；
   - fixture 的类型、字段位置和最小合法结构；
   - 引用、事件、检查结果和冻结状态的含义。

2. 字段、枚举、必填项等机械规范必须与 validator 共用定义。
   将现有散落常量适度提取为共享元数据，
   再生成公开说明和示例。
   不另写一份与 validator 独立维护的第三套规范，
   不重写整个验证引擎或引入新的 schema DSL。

3. 最小示例使用中性、任务无关的数据。
   示例演示格式，不给出特定任务解法或默认成功阈值。
   示例必须由测试验证合法，不能仅作为未经执行的文档。

4. 明确 prepare_inputs 的真实约定：
   Host 已按现有调用链恢复公共值；
   prepare_inputs 直接返回匹配 input_schema 的字典；
   Host 负责绑定 context，不要求返回 inputs/context 包装。
   准备器只抽取或转换一个真实公共 context，
   不造数据、不实现候选算法、不选择性排除困难有效案例。

5. 复用已有 load_prepared_case 等入口处理定位、校验与解码。
   必要时提供任务无关的公开值转普通 JSON 容器函数，
   但不能重新发明另一套传输编码。

6. 新 helper 只向需要它的角色发布，尤其 fixture authoring 只给 A12。
   不扩大 A3/A4 的执行权限。
   已发布实现仍可供必要调试，不通过隐藏文件强制模型服从。

7. 优先让公开接口规范足以完成普通交付。
   若确实需要符号级实现读取，仅注册已有授权 helper 的只读源码，
   复用现有 source/functions reader；不得开放整个 Host 仓库。


六、减少交付物的机械生成工作，保留现有最终格式

1. 在 authoring.py 提供小型 fixture 构造与写出函数，
   支持现有 output、classification、event 三类记录。

2. 可以自动完成：
   - 确定性的 ID 和显式关联的 pair_id；
   - JSONL 外壳、字段布局、顶层 atol；
   - 从明确 case_ref 取得已经授权的输入/context；
   - 已声明 checker 的固定元数据；
   - 对显式提供的 subject/output/checkpoint 做机械封装；
   - 当前声明与 fixture 的覆盖摘要。

3. 必须由调用方明确提供：
   - 测试输入变更和候选输出；
   - expected；
   - answer_source 及独立推导依据；
   - 事件是否 reached；
   - 所需参考证据及其可用状态；
   - 期望分类、分数范围、READY 或事件结果。

   缺失时明确失败，不能自动补成通过、可用或已到达。
   helper 不读取或执行 critic/candidate 来生成 expected。
   不能自动声明物理效果，也不能将 READY 映射成物理 pass。

4. helper 最终仍输出当前 canonical critic_fixtures.jsonl。
   原 fixture_preflight、独立性要求、完整 case 自测和 receipt 保持。
   不新增强制提交的 authoring 计划文件。
   Agent 仍可直接写合法的现有格式。

5. 对引用取得的数据使用独立副本，防止一个 fixture 的修改污染其他 fixture。
   不能只因为两个事件使用相同 case_ref，就共享可变输入对象。

6. 不以“减少文件数量”为由合并 target 与 critic 的冻结边界。
   保留现有最终交付文件及其职责。


七、阈值单源与通用数值复用

1. 提供显式参数绑定的 authoring convenience：
   Agent 明确指定参数名及其对应 metric；
   从同一个值生成 parameters 和当前协议要求的 literal threshold。

2. 不凭名称相似或数值相等自动合并参数。
   不自动选择阈值、单位、operator、scope 或 ranking。
   显式绑定出现冲突时失败，不能静默覆盖。

3. 模板通过 api.parameters 读取参数。
   不再鼓励复制另一套 Python DEFAULTS。
   不自动重写任意 Agent 代码或历史 critic。

4. 复用 critic_math.py 已有的数值函数。
   只有存在明确通用缺口时才补充纯数值 primitive。
   新函数必须显式接收坐标轴、四元数顺序等必要参数，
   不内置任务偏好或成功阈值。

5. 必要 gate 通过不等于充分 READY。
   Agent 声明的复杂判据、评分与效果逻辑继续保留。

6. 本次不修改边界相等、数值容差或 READY 的验证规则。
   fixture 的断言容差不能被用于放宽正式成功门槛。


八、提供轻量阶段状态，支持压缩后的可靠恢复

重点修改：
policies/ours/tool_pool/packet_reader.py
policies/ours/tool_pool/trusted_checks.py
policies/ours/tool_pool/preparation.py
policies/ours/tool_pool/views.py

1. 在既有 packet_read sections 中提供 A12 stage_status。
   不新增独立工具、Agent、数据库或可独立推进的状态机。

2. stage_status 从已有声明、prepared 记录、当前文件身份、
   检查结果和 receipt 绑定派生，至少区分：
   - 尚未声明/尚未准备；
   - 已准备且输入合同冻结；
   - 尚无最终有效检查；
   - 当前字节检查通过；
   - 检查通过后文件已改变；
   - 检查失败或结果不完整。

3. 返回短摘要：
   problem_id、冻结版本、当前有效收据状态、
   必要的未覆盖项和准确读取入口。
   不返回私有路径、隐藏参考内容或庞大文件清单。

4. 不能因为某个 receipt 文件存在就报告通过。
   复用现有 binding/身份校验，检查是否对应当前字节。
   一个问题的合法变更不应无故使另一个问题失效。

5. 状态在读取时派生，不修改已经冻结的 task_packet 字节。
   按现有机制维护 source/export version，避免分页混入不同状态。

6. common 提示明确：
   压缩恢复后先查看短状态、当前交付与缺失事实；
   不默认重新扫描目录、重读全部规范或重建整段历史。
   但不能禁止有真实需要的复读，也不能声称“读过文件就永远不必再读”。


九、重写通用阶段引导，避免任务特化

保留当前角色数量、配置上限和执行边界。
每份角色提示都包含：
目标、已提供输入、交付物、编号工作步骤、约束、完成条件。
提示保持简洁；详细格式引用同一 authoring reference，
不把完整规范复制到每个提示中。

A12：
1. 使用轻量事实识别可复用能力缺口，必要时做少量定向诊断。
2. 核查现有 API/工具能提供什么，区分缺失能力与程序集成问题。
3. 形成简短问题意向，再批量读取相关公共材料和完整接口。
4. 完成 target/preparer，调用原 prepare_cases，核对覆盖及排除原因。
5. 在冻结输入上完成 critic、独立 fixtures 和效果声明。
6. 使用原 native self_test 检查最终字节，按具体错误修复，完成后停止。

补充要求：
- 不必先写完整 target/preparer 才允许诊断读取；
- 不为填满数量上限而增加问题；
- 不把调用次数或整个任务失败直接当作局部能力失败；
- 不一刀切禁止查表、确定性计算或简单工具；
- 是否值得形成问题，由可复用性、已有能力和实际证据决定；
- 支持同一会话内逐问题完成闭环，避免无必要往返。

A3：
- 根据当前问题的冻结合同与允许材料编写规定数量的候选；
- 保持当前允许的硬 smoke 边界；
- 不自行执行正式全案例质量排序或替代 Host 评分；
- 不访问其他方向、其他阶段或 held-out 的未授权材料。

A4：
- 基于已提供的当前完整程序、正式工具和候选工具设计程序；
- 必要时批量补齐相关接口，不重新定义冻结工具语义；
- 输出配置允许数量的完整候选程序；
- 通过原 native self_test 后提交；
- 不增加模拟完整机器人执行的替代测试链或额外分析报告。

A5：
- 使用现有实际调用、质量、效果及任务结局证据维护工具池；
- 保持当前维护权限和候选来源限制；
- 未调用、缺证据、联合效果和独立收益分别表达；
- 不把 unknown 自动变成 pass，不增加脚本化的新准入阈值。

共同要求：
不要求提交思维链、长篇分析计划、阅读收据或额外总结文件。
用可观察的工作步骤引导 Agent，不规定具体任务解法。


十、改善已有静态诊断，不新增一套检查流程

重点修改：
policies/ours/tool_pool/validation.py
policies/ours/tool_pool/self_test.py
policies/ours/tool_pool/test_report.py
policies/ours/tool_pool/trusted_checks.py

1. 在现有 self_test 的静态预检中，汇总可独立判断的错误：
   JSON/Python 语法、必填字段、枚举、函数签名、
   引用、fixture 结构和显式参数绑定。

2. 每项错误给出 file、line 或 JSON pointer、
   期望格式、实际问题及详细报告入口。
   终端摘要保持有界，完整错误保存在详情文件。

3. 某文件无法解析时，跳过依赖其解析结果的后续检查，
   不制造大量连带假错误；其他独立文件仍可检查。

4. 静态检查不得执行未隔离的提交代码。
   未运行、失败、不完整和通过保持明确区分。

5. 展示现有 fixture 覆盖缺口，但不自动改变哪些覆盖是必需的，
   不强迫缺少物理证据的问题伪造 execution_effect。

6. 保留已有整包检查缓存。
   本次不引入复杂的分阶段分类缓存、额外 finalize 状态机
   或新的强制预检工具。


十一、冻结、身份、权限和数据保存

1. 保持原冻结顺序：
   prepare_cases 首次成功冻结 problem/use_plan、target、preparer、真实 cases；
   随后完成 critic/fixtures；
   最终 self_test 产生对应当前字节的可信收据；
   原 accept_critic 路径完成 epoch 冻结。

2. 不为“一次最终提交”延迟第一次 prepare 的冻结。
   不允许看到评分后重新采样、自动解冻或偷偷替换问题。

3. 将新 helper、公开规范、展示逻辑和相关合同变化纳入已有身份机制。
   旧运行必须使用原运行时，不能混合恢复或误复用缓存。
   展示层版本与科学评价身份按当前架构分离，不无故扩大耦合。

4. 不扩大 A12/A3/A4/A5 的读取授权。
   新功能只能使用当前角色已有材料。
   路径、引用、内容身份、符号链接和阶段绑定检查继续生效。

5. 所有新测试输出、日志、缓存和临时数据遵守 AGENTS.md 的数据盘要求。
   历史记录保持原字节，不覆盖、不改写、不清理。


十二、必须完成的测试与验收

A. 坐标
- 非平凡旋转能够区分 +X 与 +Z；
- 原始抓取模型到公开 TCP 的转换正确；
- world/base 与 XYZW/WXYZ 不被混用；
- q/-q 等价，零/非有限/错误形状明确失败；
- 真实公共 JSON 经 catalog、A12/A3/A4 brief、reader 后保持一致；
- ASPIRE/CAP-X 说明同源，非 Lift2 接口不被错误注入 Lift2 约定。

B. Reader
- 编码值到可读值保持 dtype、shape、tuple、精度和非有限语义；
- 字段投影正确，未知字段失败；
- 缺失/null/空值/读取失败区分；
- 默认摘要不意外展开大型载荷；
- full 导出与分页能完整恢复所选数据；
- 批次去重保留全部 case 关联；
- 角色权限、原始证据和正式输入不变。

C. Authoring
- 生成的 output/classification/event fixtures 通过现有 validator；
- 缺 expected/answer_source、错误枚举、重复 ID、错误引用、
  错位 atol 被准确定位；
- helper 不导入或执行被测 critic/candidate；
- 多 fixture 不共享可变数据；
- 显式阈值绑定正确，冲突失败，未绑定参数保持原值；
- 最终 canonical 交付格式仍符合现有协议。

D. 状态与冻结
- 未准备、已冻结、通过、通过后修改、失败、不完整均正确区分；
- 修改当前问题字节使其收据失效；
- 不相关问题的合法变更不无故使其他问题失效；
- 新 helper/合同改变时运行时身份变化；
- 原 prepare 冻结和正式采样规则不变。

E. 通用性
- 使用中性、不同结构的合成问题验证，而非只复刻某个历史任务；
- 没有固定物体、地点、seed、抓取方向或业务阈值特判；
- 纯数值工具、结构化输出工具和含参考/事件的工具均能使用；
- 角色提示没有增加权限、强制交付物或新的方法门槛。

F. 效率与语义对照
- 在相同输入和声明下比较修改前后的 brief 字符数、
  reader 返回字节、重复合同数量、编码载荷量、
  fixture authoring 代码量及格式修复往返；
- 核对解析后的 I/O、源记录选择、分类、评分及覆盖保持一致；
- 运行时版本引起的身份变化单独解释，不强求旧 hash 复用；
- 字符/字节下降只能作为静态证据，不能宣称实际模型 token 已下降；
- 若未运行新模型实验，明确说明，不估算成确定节省率。

先完成相关 CPU 测试及独立 diff 检查。
不得自行启动大规模 GPU/LLM 实验。
环境阻塞时保留错误，区分基线已有问题与新回归，
不能绕过隔离、删测试或将未执行测试报告为通过。


十三、完成时的交付

1. 提交实际代码修改，不只写方案。
2. 更新唯一规范 OURS_IMPLEMENTATION_PLAN_new.md，
   按 AGENTS.md 保存修改前文档及校验信息。
3. 提供：
   - 修改文件与关键函数；
   - 每项修改解决的通用问题；
   - 测试结果、未完成项和环境限制；
   - 静态材料/交付体积对照；
   - 科学协议、权限和冻结机制保持情况；
   - 尚需新模型实验验证的效果。

不要修改历史成绩来展示优化，不写“保证 Agent 不再犯错”。
本次完成标准是：系统提供的信息准确一致，
读取与机械交付更直接，已有科学验证和职责边界完整保留。