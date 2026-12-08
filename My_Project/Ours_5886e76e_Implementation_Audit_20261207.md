# Ours 最新实现审计：5886e76e

审计日期：2026-12-07（北京时间）。

审计对象：[5886e76e7705ff682d73c4c3a62c11739428a18e — 12.7Ours更新4](https://github.com/yutonglilili/benchmark_new/commit/5886e76e7705ff682d73c4c3a62c11739428a18e)。结束前再次查询，main 仍指向该提交。父提交为 c917a8625e12f9ea9184df30765281f73ad06c51。

对照要求：用户提供的 `Ours_Three_Level_Record_Package_Implementation_Plan_20261207.md`，以及用户最后确认的程序选择、工作包与阶段包分离规则。

本次只审查代码、运行 CPU 回归和构造复现；没有修改或上传仓库代码，没有运行模型或机器人任务。下文合成记录中的版本、分数、数组是复现输入，不是实际实验结果。

## 1. 结论与处理顺序

**三级材料包的主干已经实现，程序选择规则也保持正确，但还不能认定“每个细节都已落实且稳定”。** 当前首先要修复材料的附件归属、路径和来源；随后修复 A3 反馈参照缺失、字段投影去重以及特殊数值类型处理。它们都有具体代码位置和复现结果，无须新增 Agent 阶段或复杂工作流。

| 编号 | 性质 | 问题 | 影响 | 顺序 |
| --- | --- | --- | --- | --- |
| F1 | 已复现缺陷 | 资产绑定原地修改共享描述 | L2 路径重复前缀、来源被后一次出现覆盖 | 首先修 |
| F2 | 已复现缺陷 | fragment 获得整批附件 | 无关观测被挂到当前片段，证据归属失真 | 与 F1 一起修 |
| F3 | 已复现缺陷 | SHA 改名后 manifest 内路径失效 | 图片仍在，但模型需反查原路径与资产的关系 | 与 F1/F2 一起修 |
| F4 | 已复现缺陷 | A3 首屏遗漏 U_ref | improve/regress/tie 的比较对象不清楚 | 第二批 |
| F5 | 已复现缺陷 | record_fields 绕过部分 fragment 去重 | 精选字段反而扩大返回体并增加分页 | 第二批 |
| F6 | 边界类型缺陷 | 扩展浮点降精度、扩展复数抛错 | 某些原 codec 合法数据不能可靠经过新投影链 | 第二批 |
| G1 | 未完成的优化 | direction 仍完整加载 monitor/context | producer 到方向包的数据复用尚未完成 | 正确性修复后 |
| G2 | 重复展示 | A4 use_plan 可重复出现四次 | 增加首屏 token | 顺手收敛 |
| G3–G6 | 边界与维护 | 极大均值溢出、超长 dtype 描述、错误定位提示不全、文档引用过期 | 稳定性与可维护性 | 小范围补齐 |

**准确界定 F1：损坏的是 L2 的直接文件路径和出现位置来源，不是所有 L3 读取。** 端到端复现中，按 `record_assets` ID 读取仍全部成功，SHA 正确，大 measurement 原值完整。

## 2. 已经落实、应当保持不动的部分

### 2.1 程序演化选择符合最后确认的规则

当前实现保留以下语义，本次未发现回归：

1. `evolution_best` 初始为空；非空就参考它，否则使用 Fix。
2. 本轮仅从合法提交候选中选优，先成功率、再平均进度，完全相同取原候选序号靠前者。
3. 首轮本轮优胜直接建立演化 best，即使它弱于 Fix；Fix 不参与演化 best 的竞争。
4. 本轮优胜与已有 best 比成功率、平均进度；完全同分换成本轮新程序。
5. 候选资格来自提交清单，缓存命中的候选仍能参选，不把 `fresh` 当作提交资格。
6. 恢复流程保留 best 和已发布维护事务，不能重复执行已完成阶段。
7. 终局 validation 比成功率，同率选演化 best，再由唯一胜者进入 held-out；不把开发平均进度混入终局判定。

CPU 控制器复现覆盖了 best 更新、Pool 变更、维护失败以及恢复：参考程序序列为 Fix → b → c；已完成恢复没有重复调用阶段，部分完成恢复保留对应 delta。

### 2.2 工作包与阶段包边界正确

- A12/A4/A5 在同快照复用 global；A3 使用对应 Q 包。
- 当前任务、职责、交付、候选合同、准备 case 与离线反馈继续属于阶段资源。
- 通用执行记录包保存执行事实、调用、评价解释、来源与附件。
- 当前候选与已有记录的关联已作为阶段信息接入，没有为了候选改写通用记录事实。
- `known_issues`、`search_exit`、历史源码入口、Pool delta、拒绝编号等已经接入，不能继续按“这些功能完全缺失”描述当前代码。

### 2.3 三级内容主干已工作

- L1 使用紧凑 trace/tool 简表，详细条件和进度明细不再挤入首屏。
- 常见 float32/float64 的小向量、矩阵可在 L2 直接读到数值；小 tuple、0、false、null 等已有处理。
- 8 KiB、256 元素、L3 文本 64 KiB 等策略已经集中实现。
- `records` 的默认/full 不隐式跨到 L3；`record_assets` 是明确的资产读取入口。
- 精确工具版本、统计、记录字段 JSON Pointer 等入口已接通。
- 不带字段投影的常见重叠查询已经能去重；缺陷集中在 F5 的投影分支。
- 发布后的独立 Reader 能运行：四个阶段的 Reader CLI 启动检查通过，A4 的真实发布工作区记录查询通过。

### 2.4 抽样、统计和验真没有发现本次回归

- 对父提交与当前提交做了 **300 组**历史采样对照；trace 集、最多 72 条历史离线结果及最终 RNG 状态一致。
- trace-only 路径不再额外读取离线评价。
- 轻 timeline 没有被拿来代替完整 calls/effects 的统计依据；维护统计和完整事实对照一致。
- 资产与包身份仍受 SHA 校验；本次未发现通过 mtime/size 跳过跨阶段验真的实现。
- 纯冻结记录续页可复用已生成导出；动态或混合查询不套用该缓存。
- `record_content.py` 已进入运行时身份与发布白名单。
- global 已优先使用 producer 的公开内容；native 内部共用已读取 monitor，同次重复大值已有去重。

这些是本次覆盖范围内的确认，不代表所有输入或所有任务均无问题。

## 3. F1–F3：先修复材料的附件关系和路径

### 3.1 F1：共享描述被重复绑定，路径和 source 被改坏

位置：[rebuffer.py:223](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/rebuffer.py#L223)，重点是 253–260 行；共享数据来源见 146–164 行。

`bind_assets()` 先收集 descriptor 的对象引用，然后逐项原地执行：

```python
relative = d["file"]
d.update(file=workspace + relative, source=source, ...)
```

同一个字典可出现在多个位置：两个 fragment 共用 attachment_refs；一个 effect 同时出现在 trace.effects 与 fragment.effects。第一次绑定后 `d["file"]` 已带工作区前缀，第二次绑定又加一次。后一次 `source` 还覆盖前一次的来源。

复现得到：

```text
inputs/rebuffer/global/inputs/rebuffer/global/assets/<sha>.json
```

真实 `get_packet → 挂载 → Reader` 路径中，4 个附件和 1 个大 measurement 的 L2 路径均无法直接打开。F01 中出现的附件还会被标成 F02 来源；大 measurement 的片段来源可被 trace 顶层来源覆盖。

注册表保留的首次相对路径正确，因此同一资产 ID 的 `full_query` 仍可读。这种“双入口结果不一致”本身就会导致 Agent 走错路径、重试和误解来源。

**具体修改：**

1. 将“内容资产身份”和“出现位置描述”分开处理；资产仍按原 SHA/encoding 去重，不增加新服务。
2. 保留不可变的包内相对路径。绑定时只从它生成一次工作区路径，不从已经展示过的 `file` 再拼前缀。
3. 遍历返回新的描述对象，每个出现位置有独立 `source`；禁止对原共享 descriptor 原地更新。
4. 注册表保存去重后的完整 `sources`；L2 描述保存当前这个位置的来源。
5. 最终可达资产集合从不可变相对路径生成，避免修改路径后误判可达性。

**验收：**同一 Python 对象重复出现、值相同但不同对象、effect 顶层与片段共享、多 fragment 共享资产都要覆盖；每个 L2 路径与 ID 查询指向同一份字节，各出现位置来源正确，SHA 不变。

### 3.2 F2：匹配到一个 operation 就挂入全部附件

位置：[rebuffer.py:149](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/rebuffer.py#L149)，关键为 164 行。

当前先把整批选中附件汇总成 `attachment_refs`，之后只要某个 operation 命中当前 fragment，就把整个列表赋给它。

复现构造两个独立公开操作，各自拥有一个 manifest 和一张 RGB 图。预期 F01/F02 各有自己的两个文件；实际两个片段各得到全部四个文件。

这是片段与证据的关系错误。此次复现未证明越过角色权限泄漏，但会让 Agent 把另一次观测当成当前调用的证据，也扩大读取范围。

**具体修改：**

1. `direction_attachments()` 在原附件发现流程保留 operation → manifest → 实际引用附件的关系；不要汇总后丢掉这层关系。
2. 对每个 fragment，按其 invocation/capture 匹配 operation，再取这些 operation 的附件闭包并集。
3. 允许真正共享的图片被多个片段引用；不允许“一条命中就使用全部附件”的回退。
4. 当前片段保留短小的 operation/capture 与附件 ID 关系，让 Agent 知道附件属于哪次观测。
5. global 和 direction 使用同一套关联方法；不改变原方向 closure 和授权范围。

**验收：**两个独立操作＋一个真实共享附件；分别核对 F01/F02 的精确集合，嵌套调用和同 capture 情况不漏、不扩大。

### 3.3 F3：原 manifest 内路径没有跟随 SHA 存储得到可执行入口

位置：[rebuffer.py:151](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/rebuffer.py#L151)，附件发现相关代码在 `views.direction_attachments()`。

附件被统一保存为 `assets/<sha>.<suffix>`，原 manifest 字节仍写着 `observations/o1/rgb.png`。该路径既没有按原位置挂载，也不相对于新的 SHA 文件存在。图片资产本身存在，但需要从 `original_file` 人工反查。

**具体修改：**

1. 保持原 manifest 字节和 SHA 不变，继续作为原证据。
2. 在 F2 的附件关联结果中保存 manifest 原始引用 → 准确资产 ID、实际挂载路径、SHA 的映射；随 operation 的 L2 描述一次给出。
3. 明确原路径是来源字段，不把未挂载原路径当成可执行入口展示。
4. 映射由 Host 在打包时完成，使用已有 manifest 解析结果；Agent 不负责搜索文件表或拼路径。
5. 每个展示为可读取的路径实际可打开。不要改写原 manifest 后仍声称其 SHA 是原文件的 SHA。

这只补齐已有记录之间的关系，不新增第四层材料目录。

**验收：**从 F01 直接取得自己的 manifest/图片入口；读取原 manifest 时每个原引用都有准确映射；无须读取另一层索引来猜文件。

## 4. F4：A3 的精简反馈必须保留比较参照

位置：[views.py:528](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/views.py#L528)；标签产生逻辑见 [search.py:379](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/search.py#L379)。

`feedback_brief()` 保留 diagnostics，遗漏原反馈中的 `U_ref`。而 improve/regress/tie 是相对当前有效版本中的最早参照计算，未必相对当前冠军。首屏仅展示上轮候选与冠军时，参照版本可能完全不在表里。

复现示例：U_ref=v1，分数 0.2；冠军 v4，分数 0.8；新候选 v7，分数 0.5。首屏出现 v4、v7，以及 v7 的 improve 标签，却没有 U_ref。这个“改善”是相对 v1，不能解读成超过 v4。

**具体修改：**

1. 在 brief 中保留原 `U_ref` 的准确版本身份。
2. 增加一条固定说明：诊断标签相对 U_ref；champion 是正式候选选优结果，两者不等同。
3. 有标签必须能确认参照；没有参照就显式标记不存在，不猜当前冠军。
4. 保持原标签计算、score_q、READY、冠军判定与样本选择不变。
5. 不为这次修复重新展示全部历史候选；保留版本 ID 和必要短说明即可。

**验收：**参照=冠军、参照≠冠军、首轮无结果、参照不在上一内轮候选中四种情况；首屏含义与完整反馈一致。

## 5. F5：字段投影之后仍要按 fragment 身份去重

位置：[packet_reader.py:289](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/packet_reader.py#L289)，重点 313–323 行。

带 `record_fields` 时，目前去重只特殊处理直接 `Txx:Fxx` 选择及 `/fragment` 前缀。工具选择器、trace 选择器的 `/fragments` 投影落入 `continue`，没有执行后面的片段合并。

用两个共同关联 F01 的准确工具版本做真实包/Reader 复现：

| 查询 | F01 完整正文次数 | 输出体积（本合成样例） | 首次返回完整 |
| --- | ---: | ---: | --- |
| 两个 tool 选择器，无字段投影 | 1 | 13,486 bytes | 是 |
| 同样选择器，`record_fields=["/fragments"]` | 2 | 20,493 bytes | 否，需要续页 |

这是实际返回大小和分页结果，不是 token 计数，也不能换算成真实实验节省比例。但它证明“精确读取”存在反而增加模型往返的路径。

**具体修改：**

1. 记录解析时保留所选子树的原 fragment 身份；不要只根据最终 selector 字符串形状识别。
2. 先按每个选择对象解释 JSON Pointer，再对重叠片段正文去重。
3. 同一响应中重复正文用 `selection_ref` 指向已返回内容；引用目标必须在该次完整导出内，不能指向另一份未读取文件。
4. 支持工具 `/fragments`、trace `/fragments`、直接 fragment、根投影以及混合查询。
5. 保持投影完整性字段和原查询语义；不能为了去重返回没有请求的整份巨大记录。
6. 分页保存同一逻辑导出与稳定引用；不靠截断正文减少体积。

**验收：**两工具共用一个片段、trace＋其中片段＋工具、两片段部分重叠字段；分别改变请求顺序、使用分页并验证引用可解析。修复后上述样例不得出现两份完整 F01。

## 6. F6：不能把“可恢复的 ndarray”都当作“可无损 JSON 文本化”

位置：[record_content.py:47](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/record_content.py#L47)；L3 展开复用位置：[packet_reader.py:352](https://github.com/yutonglilili/benchmark_new/blob/5886e76e7705ff682d73c4c3a62c11739428a18e/My_Project/policies/ours/tool_pool/packet_reader.py#L352)。

普通 float32/float64 路径已通过，本问题是原公共 codec 支持的扩展 dtype。

| 输入 | 原 codec encode→restore | 当前可读投影 |
| --- | --- | --- |
| float128/longdouble，值 `1.0000000000000000001` | 精度保留、array_equal=True | 标注 dtype=float128，却显示 items=[1.0]，精度丢失 |
| complex256/clongdouble 小数组 | array_equal=True | 抛出 `TypeError: unsupported replay type: clongdouble` |

根因是 `.tolist()` 对这些 dtype 仍产生 NumPy 标量；后续 encode 不能保证原精度或不支持对应类型。新 producer 将可读投影放到必经链路，因此不能只把它当作显示上的小问题。

本次没有证据表明当前机器人任务常用这些扩展类型，优先级低于普通附件问题，但通用编码接口必须保持成立。

**具体修改：**

1. 在共享 `record_content` 中建立确定的“可无损文本化”判定，覆盖 dtype 与实际递归标量类型。
2. 支持的常见类型继续在 L2 展开；不能保证无损的类型使用原 codec 进入 L3。
3. 不通过强制 float64、字符串预览冒充完整数值，或修改 dtype 标签来绕过校验。
4. `record_assets full` 复用同一判定；不因原文件小于 64 KiB 又调用有损 readable。此类资产返回经过 SHA 核验的完整文件及准确说明。
5. 原文件身份、dtype、shape 和 codec 不变；producer 与 Reader 必须同判定，防止只修一端。

**验收：**普通 float32/64、longdouble、clongdouble、structured dtype、空数组、时间类型、非有限值，分别检查“完整可读且无损”或“明确文件交付且原值无损”。扩展类型不存在的平台跳过对应测试并说明原因。

## 7. 尚未完成的优化与小范围稳定性修正

### 7.1 G1：方向包还没有完成 producer 关系复用

位置：`rebuffer.py:107–108,287`。

global 已免于重新构建完整 monitor；但只要 q 非空，就仍调用 `load_monitor()`，随后走原 `direction_trace()`。这意味着实施计划 §13.3 第 3 项“等价验证后复用 producer 关系表”尚未完成。

这是 Host 读取/解码和构包成本问题，不能直接说它增加了多少模型 token。

**修改方式：**先用原方向 closure 作为对照，逐字段比较调用、parent、consumer、operation、capture、effects 和附件集合；验证等价后从 producer 已封存公开关系投影。保留旧记录的原兼容路径。不得只按 tool 标签取片段，也不得为了性能遗漏嵌套调用。与 F2 的附件关系修复共用一份关系事实，不另造一套筛选系统。

### 7.2 G2：A4 use_plan 仍可在首屏重复四次

位置：`views.task_packet()`、`views.render_brief()`，以及 `services.candidate_associations()`。

当前可能同时出现在：

1. `problem_summaries.problem.use_plan`；
2. `problem_summaries.use_plan`；
3. `candidate_contracts.use_plan`；
4. `candidate_associations.use_plan`。

合成 3,000 字符合法 use_plan，brief 中完整出现四次，总首屏 14,897 字符。

**修改方式：**完整 use_plan 在首屏的候选合同中保留一次；问题摘要和候选关联仅保留版本、用途短句与同一首屏内的准确引用。不要删掉完整合同，也不要把去重变成必须再调工具才能看到 use_plan。保持 A4 候选相关片段入口。

### 7.3 G3：metric 平均值可因有限大数相加而溢出

位置：`validation.py:210–221`。

`sum(values)/len(values)` 在 `[1e308, 1e308]` 上产生 inf；后续严格 JSON 编码失败。它是边界输入稳定性问题，未证明真实任务触发。

**修改方式：**用不会先生成超范围总和的均值实现，并对最终结果做有限性检查。保留原 count、missing、scope、score_q 和 READY 语义；不把无法计算的统计静默写成零。覆盖同号大值、异号抵消、普通值和空集合。只改显示统计，不改正式评分。

### 7.4 G4：structured dtype 的单个描述仍可能过大

位置：`record_content.array_layout()` / `metadata()`。

200 字段 structured dtype 的 `str(dtype)` 达到 10,090 字符，单个 L2 资产描述达到 10,312 bytes。正文外置后，类型元数据仍能撑大 L2。

**修改方式：**超长 dtype 描述使用 kind、itemsize、field_count 等准确短事实，并明确完整 dtype 在原文件头；可以给有完整性标记的短预览，但不能把截断字符串伪装成完整 dtype。原 dtype 和数据留在完整资产中。

大量独立资产描述构成的 L2 列表可以分页，这一点是计划明确允许的。本次构造的 3,000 个重复资产描述留在 L2，**不作为“必须整体搬到 L3”的问题**。修的是单个描述膨胀，不改变正常列表层级。

### 7.5 G5：错误字段定位只返回前 12 个键

位置：`packet_reader.py` 的 `ProjectionError`。

25 个可选键只返回前 12 个，虽然有总数，但没有完整性标记及准确的父节点定位。用户想要的键在后半部分时容易再试错。

**修改方式：**给出父 JSON Pointer、`available_complete=false` 和可继续查看该父节点或剩余键的准确查询。小集合直接给全；大集合继续分页，不能把巨大父正文全部塞回错误。这个修正复用原 Reader，不新增工具。

### 7.6 G6：规范中的过期编号与验证状态要清理

`OURS_IMPLEMENTATION_PLAN_new.md:579` 仍指向不存在的 `§15.3–§15.4`；第 16 节附近出现 `### 1.4`、`### 1.5` 旧编号。

**修改方式：**修正锚点与章节编号；明确新复制进仓库的实施计划属于历史输入还是当前待办，以唯一实现规范为权威。将本审计中的“尚未完成/待修复”写清楚，不用“已落实模块职责”的总述掩盖局部缺口。

规范声称的 459 项通过和最终 41 项复验，当前引用的是另一环境的绝对日志路径；本次无法独立查看这些日志。保留其原执行声明，同时补可访问的摘要、被测提交和环境身份；不要将其与本次 50 项通过合并计数。

## 8. Codex 实施清单与验证范围

### 8.1 按这个顺序修改

| 批次 | 修改文件/入口 | 必须交付 |
| --- | --- | --- |
| 1 | `rebuffer.trace_body/bind_assets`、`views.direction_attachments` | F1/F2/F3：正确的独立出现位置描述、附件闭包及原引用映射 |
| 2 | `views.feedback_brief`、`packet_reader.read_records` | F4/F5：参照明确、字段投影去重与稳定分页 |
| 3 | `record_content`、`packet_reader.read_record_assets`、`validation.metric_statistics` | F6/G3/G4：无损类型处理、受控元数据与安全统计 |
| 4 | `views.render_brief/task_packet`、`services.candidate_associations` | G2/G5：首屏去重、错误定位信息完整 |
| 5 | producer 公开关系与方向包路径 | G1：先 closure 等价验收，再减少 direction 重读 |
| 6 | 唯一规范、针对性测试、CPU 对照 | 当前实现状态、复现已关闭证据、仍未覆盖项目 |

保持现有公开工具和阶段数量。不得新增阅读回执、计划文件、科学审批、额外评估轮次或模型硬预算。所有提示继续采用通用说明，不写本次合成示例的任务细节。

### 8.2 包身份和历史兼容

修复会改变 L2 descriptor、附件集合或关联结构。更新相应内容/布局身份，使新包不会误复用已缓存的旧字节；**不要修改抽样 RNG 命名空间或选择语义**。旧冻结包、旧实验成绩和旧收据不原地重写，使用匹配版本查看。

对同一冻结执行输入做前后对照：选集一致、官方分数和统计一致；变化仅来自指定修复后的材料结构与展示。阶段代码变化照常进入 runtime 身份。

### 8.3 本次实际完成的验证

| 项目 | 结果 | 解释 |
| --- | --- | --- |
| 根审查针对性测试 | 46 项：45 通过、1 error | 无断言失败；下述环境错误未完成 |
| 选择审查测试 | 7 项通过，其中 2 项与上项重复 | 只计 5 项新增 |
| **去重后总计** | **51 项执行：50 通过、1 环境错误** | 不把重复测试算两次 |
| 父提交/当前提交 history 对照 | 300 组一致 | trace、离线结果及 RNG 状态 |
| 控制器与维护恢复复现 | 通过 | best/Pool delta/恢复不重跑 |
| 新缺陷复现 | F1–F6 及部分边界项确认 | 合成输入调用真实生产/Reader 函数 |
| 实际 LLM/GPU/机器人任务 | 未运行 | 不能推断真实成功率或 token 变化 |

环境错误项：`test_three_level_records.StageIntegration.test_rejected_program_receipt_keeps_original_index`，隔离子进程报告 `RuntimeError: old worker tree not isolated`。本次把测试夹具的 Python 解释器在内存中指向当前解释器以运行 CPU 测试，没有修改测试源码。不能把这项算通过，也不能仅凭该错误认定候选序号业务逻辑有回归。应在项目原受支持隔离环境重跑。

关键本地复现文件位于审计输出目录，供本会话追溯：

- `targeted_tests.json` / `targeted_tests.log`；
- `selection/history_probe.json` / `controller_pool_probe.json`；
- `producer/a3/reader_e2e_probe.json`、`attachments_probe.json`、`shared_effect_probe.json`；
- `reader/probe_case/result.json`；
- `producer/projection_results.json`；
- `stage/stage_probe.json` / `stage_brief_redundancy.json`。

审计输出根目录：`/data-training/lyt/outputs/ours_5886e76e_audit_20261207/`。这些是审查环境的证据位置，不是用户仓库中已有的文件。本文件已经记载复现输入、关键输出和修改要求，项目 Codex 可据此在自己的环境补回归。

### 8.4 关闭这些问题的验收条件

1. 同一资产任意多处出现，L2 路径均可直接读取，来源精确到当前出现位置，按 ID 读取完全一致。
2. 每个 fragment 只包含自己的附件闭包；原 manifest 引用能直接解析到合法包内资产。
3. A3 首屏明确 U_ref 与冠军差异，不改变正式评分和标签算法。
4. 字段投影后共用片段只返回一次，分页引用完整，不能比未投影多出重复正文。
5. 原 codec 合法数值经过新链路不丢精度、不因显示转换中断发布；无法文本化时明确交付完整文件。
6. 普通小值仍在 L2；没有为修复边界问题把所有内容都搬到 L3。
7. direction 优化通过原 closure 等价对照；统计、抽样、权限和程序选优规则不变。
8. 先通过 CPU 回归，再用真实运行分别报告成功率、response_id 去重后的输入/缓存/输出/推理 token、调用次数和墙钟。不能把返回字节减少直接当成实验成功率提升。
