# Ours：统一分数 READY、精简历史补丁与 A2 原会话修复实施规范

日期：2026-12-10。实施基线：[`2d132507f922b0c5fd66aae6a0959f48d42c30f8`](https://github.com/yutonglilili/benchmark_new/commit/2d132507f922b0c5fd66aae6a0959f48d42c30f8)（GitHub 最新提交，12.10 Ours 更新3）。

**实施状态：2026-12-10 已按本方案完成本地代码修改与 CPU/模拟传输回归，记录见 docs/validation/score_ready_a2_cleanup_20261210/README.md；真实模型/机器人效果待验证，原实验保持中断。本文替代此前相冲突的 READY、A2 校准和 blocked 方案；当前运行架构真源为 OURS_IMPLEMENTATION_PLAN_new.md。**

除另有说明，源码路径相对仓库的 `My_Project/`；`T/` 表示 `policies/ours/tool_pool/`。本文中的新字段、函数和协议版本是实施目标，不能描述成当前代码已具备。

## 1. 最终要得到的系统

A1 从已有程序、执行记录和工具池中提出问题，明确工具目标、消费者和输入输出。每个问题的 A2 用其方向工作包设计评价：核对真实数据 → 设计功能测量和评分 → 准备固定 case → 编写 critic → 自测并修正 → 冻结。A3 只实现候选工具，在同一批固定 case 上执行工具和冻结 critic，以正式离线功能分数选择工具。

**READY 的唯一质量条件改成：正式聚合分数 Q 达到 A2 冻结的阈值 τ。** 完整执行、输出合同、正确拒绝和证据完整性用于确认评价是否有效，不再并存一个由 critic 任意返回的 `ready=True`。

本轮执行六项变更：

1. 用 `score → 同一聚合 Q → Q ≥ τ` 替换逐 case READY 布尔链，排名与退出使用同一个精确 Q。
2. 删除旧布尔链衍生的 quality gate、功能身份标签、强制 boundary 和并列校准状态表。
3. 保留数学原子、独立数值预期、同输入好坏对照、真实输入抽取和冻结绑定；复用已有自测结果完成一次阈值校准。
4. A2 正常交付只有 `prepared`。删除“评价准备受阻被接受，然后跳过 A3 进入 A4”的成功旁路；可修复错误在原 A2 会话中最多续接两次。
5. A2 保持“一次概览、三份短指南”。删除重复附录和带具体位置拟合偏向的模板资源，保留准确接口与可直接读取的材料。
6. 同步交付校验、正式评分、自测、恢复、反馈、提示词和测试。新协议单独启动，不修改正在运行的旧实验。

不增加 Agent 阶段、问题数、候选数、最低内轮数、新奖励模型、critic 训练平台、额外真实执行批次或响应预算。A3 首轮确实达标就结束；低分就按原上限继续。内循环跑了几轮不是其有效性的指标。

## 2. 历史核验：可以删什么，不能直接回退什么

### 2.1 历史事实

| 版本 | 核验到的机制 | 本轮处理含义 |
|---|---|---|
| [`85ea7f04`，11/1](https://github.com/yutonglilili/benchmark_new/commit/85ea7f04) | 旧 `policies/ours/inner` 默认 privileged/coordinated；`inner/search.py` 由 Agent 的 `continue/deliver/return_to_outer` 决定继续。`candidate_ready` 只是存在可保留候选。旧 `CriticManager` 的 coverage/CRE/ECE 阈值是校准及晋级条件，不是统一的工具 Q 阈值 READY | 不能从早期“跑了多轮”推断当时已经实现用户现在要求的 READY；不恢复旧校准平台 |
| [`0525d29a`，11/29](https://github.com/yutonglilili/benchmark_new/commit/0525d29a) | 新 tool_pool 的 `search.py` 已经 score 排名、`all(row.ready)` 提前退出；seed 均衡均值也已存在 | 根因早于最近 A1/A2 拆分，直接回退不能解决 |
| [`fe01b0d1`，12/1](https://github.com/yutonglilili/benchmark_new/commit/fe01b0d1) 与 12/2 | 引入 `critic_math.py`，明确无任务阈值和成功规则；但 `score_result(score, ready=False, measurements=None)` 继承双轨返回。12/2 已使用这套数学原子 | 保留数学能力，替换返回协议；不能把数学原子视为近期低效原因 |
| [`46668e8c`，12/4](https://github.com/yutonglilili/benchmark_new/commit/46668e8c) | 增加 quality/rejection/unscorable 固定分类、候选有效性、收据与缺证据区分；加入 better/worse/boundary，自测要求 boundary.ready | 保留固定分母与有效性；删除独立 READY 和强制 boundary |
| [`2644e482`，12/6](https://github.com/yutonglilili/benchmark_new/commit/2644e482) | 增加 quality/effect metric gates 与探针；把早期跨 case 好坏比较改为同输入 `pair_id` 比较 | 保留同输入绑定；删除 quality gate；在线 effect 的证据检查单独保留 |
| [`7a927365`，12/7](https://github.com/yutonglilili/benchmark_new/commit/7a927365) | 引入统一 authoring 格式、批量静态诊断；删除旧模板 `0.001` 示例默认值 | 保留格式真源与一次性诊断，不恢复示例阈值 |
| [`8434fd0a`，12/9](https://github.com/yutonglilili/benchmark_new/commit/8434fd0a) | 数学库增加 `rotate_vector_xyzw`；score/ready 协议未变 | 保留坐标与旋转修正 |
| [`d72b6d1d`，12/10](https://github.com/yutonglilili/benchmark_new/commit/d72b6d1d) | 增加实际运行 preparer、比对独立预期 inputs 的 fixture | 保留，能检查跨阶段输入错绑及困难输入被过滤 |
| [`6ddcca46`，12/10](https://github.com/yutonglilili/benchmark_new/commit/6ddcca46) | 新增 `calibration_roles=current_method/functional_failure/functional_success`，功能正负样本绑定 expected.ready，另建 functional_calibration 短表 | 整层删除，复用原角色、数值断言和 pair |
| [`2d132507`，12/10](https://github.com/yutonglilili/benchmark_new/commit/2d132507) | 为上一层增加 current_method 豁免、两遍断言和完成状态修补；同时修正通用错误定位/not_run | 删除依赖功能标签的特殊分支；保留通用诊断正确性修复 |

早期 `critic_template.py` 中的 `0.001` 是示例参数，不是数学原子内置的任务成功标准；12/7 已删除。不要把恢复此值当作解决 READY。

### 2.2 逐项裁决

| 机制 | 决定 | 依据 |
|---|---|---|
| critic 独立 ready、每 case ready 汇总 | 删除 | 与新唯一分数条件重复且可能脱节 |
| quality gate 及其四类强制探针 | 删除 | 质量缺陷应进入 score；不保留另一条质量通关链 |
| calibration_roles、functional 专表、两遍 score bounds | 删除 | 已有数值预期和同输入 pair 可以承担校准，不需额外身份与状态机 |
| 必交 boundary、必交 current_method 身份 | 删除 | 可选数值边界/当前方法例子足够，不能强迫当前方法必须失败 |
| 具体位置拟合 critic_template 默认资源 | 退出新 A2 主动资源 | 只是示例，不是运行依赖，容易被当作通用评分目标 |
| 三指南中反复展开的生命周期和全量 schema | 合并 | 固定说明重复，不增加事实 |
| A2 blocked 接受、计数、交接和跳 A3 分支 | 删除 | 用户明确改为同会话修复，失败不能伪装成成功流程 |
| 数学原子、准确 API 目录、同源 schema、批量静态错误 | 保留 | 提供真实计算能力、减少格式重试 |
| 固定 case_plan、合法困难输入、reference 权限与解码 | 保留 | 防止挑容易样本、参考泄漏和评分分母变化 |
| 独立数值答案、同输入 pair、真实 preparer 抽取 | 保留 | 可以实际检出恒分、反序、字段/坐标错绑 |
| 在线 effect scope、真实 checkpoint、pass/fail/unknown | 保留 | 记录真实发生的效果，与离线预测不同；READY 修改不能取代 |
| 原确定性检查、optional-reference 遮蔽检查 | 保留 | 不增加模型阶段，约束评价一致性 |
| writer 停止证明、原会话身份、prepare lock、current-byte receipt、epoch | 保留并适配修复 | 防并发写入、假恢复、旧输入/旧自测冒充新提交 |

这里的“保留”表示有明确工程职责及可执行验收；不表示已经证明它提升真实任务成功率。本文不承诺“删完必然成功率提高”，也不把历史相关性当因果结论。

## 3. A2 的职责、可见内容与顺序

### 3.1 输入边界

A2 接收：固定的 A1 单个问题、工具功能目标与 I/O、消费者/use_plan、该问题的方向工作包、经授权的 A1 证据 anchors、已有工具合同和允许的参考能力。A2 不能悄悄换问题、降低工具目标来迁就数据，也不能读取 benchmark 隐藏任务成功阈值。

执行工作包只包含执行记录。A2 总览、步骤指南、交付格式和运行权限属于阶段包，不写进全局/方向工作包。沿用 L1 结果与结构、L2 正常大小业务内容、L3 大数组/附件的读取，不新增“先查索引再逐层找文件”的导航。

候选工具片段、关联动作、失败/未知状态和实际效果继续保留在方向工作包。A1 引用的证据通过现有映射交给 A2，不能因重打包丢失或变成另一个 execution。

### 3.2 三个活动，仍是一个 A2 会话

| 活动 | Agent 做什么 | 落入现有交付 |
|---|---|---|
| 1. 理解功能并设计评价 | 看 A1 目标和有代表性的真实输入/输出；核对工具在线能拿到的输入、离线能独立验证的性质；确定 measurement、score 公式/尺度和聚合阈值依据 | target/critic 现有说明、parameters、metrics、references 与新增 scoring；不交新计划报告 |
| 2. 准备数据 | 根据上述需求编写 target/preparer，正式 prepare；检查输入、覆盖、排除原因和每个参考的实际可用性；必要时修正提取及评价实现 | target.json、prepare_inputs.py、Host 现有 prepared bundle |
| 3. 实现并验证 critic | 写 classify/evaluate/check_effect；准备独立输入抽取和数值校准样本；运行已有 self_test；修正明确错误，提交当前字节的 prepared | critic.json、critic.py、critic_fixtures.jsonl、submit.json 与 Host receipt |

先看少量代表性源数据再设计指标，不是先批量处理所有材料。正式 prepare 也不要求先写完 critic；继续使用现有 target/preparer 准备入口。设计与实际参考不匹配时在同一会话调整，不能盲目往后走。

阶段只有开始、交付和 Host 必要修复；这三个活动不建立三套状态机，不新开模型会话，不要求额外写逐步思考报告。用户所说的步骤指导写成操作顺序与检查点即可。

### 3.3 数据与证据的三种身份必须分清

| 数据 | 用途 | 禁止事项 |
|---|---|---|
| 工具公开 inputs | A3 离线与 A4 在线调用共同使用的真实输入 | 不塞入只有评分器可见的私有参考、未来帧或其他 execution 的状态 |
| 独立 reference / 可计算约束 | critic 对实际输出进行测量 | 不把候选自报 residual/confidence 当作独立正确性证据 |
| A2 手工 fixture output / 历史 output | 检查 critic、观察旧方法 | 不冒充 A3 新候选真实输出，不当作全量正式 case 成绩 |

不是每个工具都存在唯一标准输出。路径、策略、多个可行解应评价合法性和功能性质，不强制等于历史 output。对于预测型工具，离线验证只能覆盖有独立证据支持的能力，不能把“预测成功”写成“真实动作已经成功”。

## 4. 数学原子与可用能力

保留 `T/critic_math.py` 的七个通用原子；数学库不包含任务成功标准、不选指标、不产生真值：

| 函数 | 语义 |
|---|---|
| finite_array(value, shape=None) | 形状/有限实数检查，返回独立数组 |
| distance3(a, b) | 同坐标系三维距离，保留输入单位 |
| rotate_vector_xyzw(quaternion, vector) | XYZW 右手主动旋转 |
| direction_error(a, b, unoriented=False) | 方向夹角，单位 rad |
| orientation_error_xyzw(a, b) | 姿态最短夹角，单位 rad，q 与 -q 等价 |
| axial_transverse(point, origin, axis) | 轴向有符号距离和横向距离 |
| boundary_distance(point, bounds) | 到 AABB 的有符号距离 |

`score_result` 只封装 score/measurements；`effect_result` 保持在线三态结果封装。方向、单位、坐标系和四元数顺序继续由合同明确，不对本次任务写特例。

在设计指南的生成附录中提供一次紧凑能力表：上述函数准确签名、`api.resolve`、`api.parameters`、`api.evaluate_ik`。实现源码按函数直接读，不默认全文注入。

特别写清：历史 IK 的新 pose 求解是只读能力；其输入使用 `position_world`、`quaternion_wxyz_world` 等原接口，不能与数学函数 XYZW 混用；FOUND/NOT_FOUND/UNAVAILABLE 含义及 `collision_checked=False` 必须准确。NOT_FOUND 不等于数学上证明无解。公开依赖的离线 replay 只匹配已记录 op/args/kwargs，不能充当任意新姿态、新场景查询器。

本轮不新增数学评价平台。极大/极小数值稳定性与 READY 根因分开，见第 13 节。

## 5. 分数协议：唯一配置、精确排名、统一退出

### 5.1 冻结配置

修改 `T/delivery.py::critic_config/normalize_critic`，要求 critic.json 有以下 `scoring` 对象：

```json
{
  "scoring": {
    "direction": "higher_is_better",
    "aggregation": "seed_balanced_mean",
    "ready_threshold": 0.9,
    "description": "本工具分数的公式含义、尺度、功能达标含义与阈值依据；0.9仅是格式示例"
  }
}
```

四个字段必须齐全；不接受额外表达式或聚合插件。阈值为有限正数、不能是 bool；description 为非空且不超过现有问题文本上限的字符串。**没有默认 0.9/0.95，不强制所有 critic 使用 0～1。** τ 属于该工具功能评价，不能来自隐藏任务评判标准。

`normalize_critic` 必须保留该对象；`accept_critic` 的 epoch 身份、freeze/load、自测 binding 均覆盖它。A3 可读不可改。修改 τ、公式、参考或 fixtures 后，原自测 receipt 失效；是否重 prepare 仅由 target/preparer 与其现有输入绑定决定。

### 5.2 score-only 返回

修改 `T/critic_math.py::score_result` 为 `score_result(score, measurements=None)`；修改 `T/ours_critic_api.py::assessment`，只接受：

```python
{"score": finite_nonnegative_number, "measurements": {...}}
```

新协议返回 `ready` 或使用旧三参数 helper 调用，明确报旧协议错误，不静默忽略。保留非负、finite、非 bool 与 measurements 对象校验。`call_core.py::run_call` 的 evaluate 签名保持 `evaluate(output, case, api)`；候选执行后仍由真实 critic 调用得到分数，不增加一次模型评价。

质量条件通过 score 公式表达。必要功能缺陷应产生足够低的分数，不能仅检查结构合法、输出字段存在、查询次数满足或自报误差很小。需要独立依据的 measurement 必须从实际 output 与合法 reference/可验证约束计算；`output_pointer` 一致性不等于独立验证。

### 5.3 保持原数学聚合，统一判断精度

正式集合中，对每个有 quality case 的 seed 先平均，再对这些 seed 等权平均：

\[
Q=\frac{1}{|S|}\sum_{s\in S}\frac{1}{|C_s|}\sum_{c\in C_s}q_c
\]

在 `T/scoring_core.py` 从现有 aggregate 抽出 `aggregate_exact(rows) -> Fraction`。原 aggregate 返回量化展示值 `quantize(aggregate_exact(rows))`。新增一个共用阈值比较函数，使用 `Fraction(str(τ))`；不写第二套 float mean、epsilon 或自动归一化。

`T/search.py::ranked` 按精确 Q 排名；真正精确同分时保持原 champion 优先、再稳定版本 ID 的规则。逐 case improve/regress/tie 也按精确数值比较。`score_q` 继续展示，但不决定排名或 READY。原因：0.8999998 与 0.9000002 可能量化同分，却分处 τ=0.9 两侧，不能继续用量化 tie 保留未达标冠军。

### 5.4 候选汇总与退出

`T/validation.py::candidate_summary(rows, case_plan, scoring)` 显式接收冻结 scoring，不设置旧行为默认值。先验证 case ID 集、无重复和行数，再索引固定分类，避免未知 ID 在未检查完整性前触发错误索引。

保留原 eligible 条件：全量固定行完整、quality 非空且正式 scored、无候选错误、expected_rejection 全部正确。错误不是低分；不能把工具崩溃或 critic 错误补成 0 分。

| 汇总字段 | 规定 |
|---|---|
| eligible | 评价可进行有效比较；可有明确 unscorable |
| score_exact / score_q | eligible 时分别为 Fraction 字符串和量化展示值，否则 null |
| score_threshold_met | eligible 时由精确 Q ≥ τ 推导，否则 null |
| evidence_complete | 固定 case_plan 中没有 unscorable |
| ready | `eligible and evidence_complete and score_threshold_met is True` |
| 覆盖与计数 | 保留 quality/rejection/unscorable、seed 覆盖、硬合同通过率等原事实 |

删除 `evaluable_cases_ready`、`all_fixed_cases_verified` 及逐 case `ready`。保留 Host 派生的候选级 ready，并在界面明确来源。

| 当前冠军状态 | 行为 |
|---|---|
| 有效、Q ≥ τ、证据完整 | READY，允许第一内轮退出 |
| 有效、Q < τ | 继续下一内轮，直到现有 cap；不强制满三轮 |
| 有效、Q ≥ τ、有固定 unscorable | 保留 INSUFFICIENT_EVIDENCE，明确不是 READY |
| 有效、Q < τ、有固定 unscorable | 继续优化可评部分，不能仅因缺证据首轮退出 |
| 无有效候选或评价发生错误 | 按原错误/上限处理，不产生 READY |

上表的 A3 缺证据退出与本轮删除的 **A2 blocked 成功旁路**不同；它不能被统计成工具达标。此轮不增加 A3→A2 自动返工环。A3 开始后若共用 critic 本身失效，当前 epoch 不能继续产生可比较成绩，更不能把它记成某个工具低分或悄悄换阈值。

聚合达标允许个别 case 较低，不暗加“每 case 都 ≥ τ”、最低通过比例或另一套 quality gate。若某种缺陷必须受到更重惩罚，A2 在原评分函数及权重中表达并说明，而非 Host 增设隐藏门槛。

## 6. 自测精简：保留独立校准，删除 READY 补丁层

### 6.1 新的最小规则

复用现有 fixtures 文件、role/pair_id、独立 expected 和 TestReport。删除 `calibration_roles` 及功能标签专用处理，不创建新格式或文件。

- 至少一对 better/worse，**每对恰好一条 better、一条 worse**，绑定同输入/context/references，两个都是符合 normal 输出合同的不同输出。
- 新语义：better 是有独立依据的功能达标例子；worse 是合法但功能不足的例子。不能用坏 schema、异常、拒绝输出或只改自报 confidence 充当功能反例。
- 两侧保留独立数值区间/非空 measurement 预期、answer_source 等原说明。纯相对优劣、当前方法、边界观察使用 `role=example` 或可选 boundary，不参与阈值校准。不能预设当前方法一定失败。
- 删除强制 boundary、output.expected.ready 和所有功能正负标签。旧字段在新协议明确拒绝，避免旧教程继续隐式生效。
- 独立输入抽取 fixture 继续实际运行 preparer，比对独立 expected inputs，再 classify。只重放 prepared_case 不能替代此检查。

### 6.2 同一条自测流水线

`T/self_test.py::run_critic_self_test` 按以下顺序执行：

1. 一次批量静态校验、prepare 与当前输入字节绑定校验。
2. 原真实 prepared 集完整分类、参考可用性和确定性检查，形成固定 case_plan。
3. 执行原 fixture 调用；每条输出做一次完整 `check_fixture` 数值/measurement/invariant 断言。原确定性复跑与 optional-reference 检查保留，它们是已有 CPU 检查，不是新增模型轮次。
4. 对每个 pair 验证实际 `score_better > score_worse`；case/input/reference 必须已通过绑定校验。
5. 复用已得到的 score，分别聚合全部 better 和 worse，校验 `Q_bad < τ ≤ Q_good`。
6. 保留适用的实际 event、提取和分类覆盖检查；全部完成后签发原 current-byte receipt。

第 5 步调用同一个 `aggregate_exact`。每对一好一坏，Host 在这次**合成校准**中用 pair_id 作为分组键，两侧相同 pair 集且等权；不让 Agent填写 seed。它只检验公式/独立例子/阈值自洽，不声称等于真实 seed 分布或证明线上成功，不写入正式 case_plan。正式 seed 均衡另用 CPU 用例验证。

不得为第 5 步再次运行 critic，不自动取好坏均值中点当 τ，不通过反复下调 τ 迎合错误评价。分数不符时检查目标、量纲、独立预期、公式和阈值依据；修正哪一项取决于证据。

不要求每条 fixture 都跨过 τ；τ 是集合聚合阈值。每条的数值预期、每对的严格排序及集合校准分别检查，不能恢复逐 case READY。

### 6.3 必须同步删除的实现

| 文件/函数 | 修改 |
|---|---|
| `T/validation.py::FIXTURE_EXPECTATIONS/fixture_expectation/check_fixture` | 删除 output.expected.ready；保留 score bounds、非空 measurements、invariants、contract_error；event.status 和 classification 不改 |
| `fixture_preflight` | 删除 calibration_roles、functional 覆盖、mandatory boundary；在原 pair 处验证上述二元 normal 输出与同输入规则 |
| `metric_contract/validate_metrics` | 禁止 scopes 含 quality 的 gate；quality 仅 ranking/diagnostic，保留 finite、missing、output_pointer 校验 |
| `validate_gate_probes` | 仅保留 effect scopes 对应探针；不再要求 quality 探针 |
| `T/self_test.py::run_critic_self_test` | 删除 tags/is_functional、functional_ready 分支、延后 bounds 的第二遍、calibration_rows/assertions_done/pair_ordering_done 专门状态；改用原 fixture_results/pairs 和一次完整断言 |
| `T/test_report.py::plan/add/save/finish` 及短反馈 | 保留通用错误行/字段和 not_run；在 add/save 删除 fixture ready 与 ready_true/false 计数及 A3 的旧字段特判；summary 仅新增一条小 scoring_calibration，含实际 Q_bad/τ/Q_good、pair_ids、状态，不复制每条样本第二份表 |
| `T/authoring.py::output_fixture/paired_output_quality_fixtures/coverage_summary/reference/reference_for_step` | 删除标签参数与传播、旧返回格式和 functional 表；构造器仍不能从被测输出生成独立答案 |
| `T/trusted_checks.py` | 删除 functional_calibration 转发；沿同一 summary 输出阈值校准。改变公式/阈值使旧 receipt stale |
| `robolab/benchmark/stage_tools.py::failure_hint` | 删除 functional_ready 路由；fixture_ordering/scoring_threshold 错误指向 critic 指南，输入提取错误指向 prepare 指南 |

fixture 的 completed 只能在该条独立断言完成后记录。pair 或聚合失败在其自己的检查行记录，不能把错误归给最后一条无关 fixture；尚未运行仍为 not_run，失败不能留下 passed 专表。

具体做法：在原 `TestReport.plan` 中同时登记每个 pair 和唯一 scoring_calibration 检查项；执行时设置对应 active，完成后 add，提前失败由 finish 输出 not_run。不再另建一套完成标志。

`self_test.py` 的 optional-reference 对照目前直接访问 `(score, ready)`，必须改为只比较 score，允许仅诊断性的 measurements 随 optional reference 改变；不能留下删除字段后的 KeyError。原完整结果确定性复跑仍保留。

### 6.4 在线检查保持独立

在线 `check_effect` 仍使用实际 subject、checkpoint、关联动作和参考输出 pass/fail/unknown。保留已声明 effect gate 的必要探针/事件验证，不要求每个离线输出复制一套在线 fixture。原 paired helper 可保留为可选便利。

缺证据就是 unknown；动作失败不能因离线高分变成 pass。保留 effect scope、强制停止记录保存、恢复后状态更新等已修正链路，本次不借删除 quality gate 回滚这些逻辑。

## 7. 删除 A2 受阻退出，接通原会话最多两次修复

### 7.1 唯一成功交付及失败边界

`T/delivery.py::a2_submission/a2_submission_reference` 只接受、只展示 `{"status":"prepared"}`，必需文件沿用 `A2_PREPARED_FILES`：submit.json、target.json、prepare_inputs.py、critic.json、critic.py、critic_fixtures.jsonl；direction_notes.json 仍是原可选文件。

删除 `A2_BLOCKED_REASONS`、blocked 四字段成功格式及其解析分支，不新增 needs_repair/failed 报告格式。旧 blocked 提交在新协议中是无效交付，进入与缺文件同类的 A2 修复；具体困难已在该原会话和已有工具诊断中，不需要再维护一套兼容诊断协议。

**计数定义：一次初始 business job，加最多两次 Host 授权的 repair 续聊。** 活跃 job 内正常 prepare/self_test/修改不单独消耗一次 Host 重试；最终交付被拒绝后，每派生一个新的 repair job 消耗一次。不是每个子步骤两次，也不是每次重启再给两次。

同一 stage、工作区、conversation、原生 session、capability、方向材料和 BudgetHandle 不变。总时间沿用原配置（当前默认 3000 秒），两次修复共享剩余预算；不新增“修复阶段”或重新发现问题。基础设施重连沿原独立上限，不算业务修复，也不因 repair 重置。

修复耗尽或预算不足时，明确记录 **A2 评价准备未完成，当前任务流程失败**，不启动该问题 A3，不让当前外轮进入 A4。其他已完成问题的不可变工件保留，不能拿它们掩盖此问题失败。独立其他任务沿原调度行为继续/收尾，不新加全局取消机制。

A1 根据材料合法提出零问题的既有路径仍保留；它与“A1 已提出问题、A2 失败后跳过”不同。本轮不改变问题发现策略。

### 7.2 哪些错误能修，哪些必须停止

| 错误 | 行为 |
|---|---|
| 活跃 job 中 prepare/self_test 失败 | 同会话正常修改，工具返回准确错误；不新增 Host job |
| 最终缺交付文件、格式错误、无当前字节有效 receipt、明确 target/preparer/critic/fixture 缺陷 | 确认旧 writer 停止后，原会话短修复，最多两次 |
| 最终提交旧 blocked、缺证据后交付未完成 | 不接受；要求核查可修复的数据提取、引用、评价实现。不得编造缺失数据或削弱 A1 目标 |
| 用户取消、预算耗尽、writer 未停、原生会话无法确认 | 停止或暂停，不派生 repair、不新建会话假装保留记忆 |
| SHA/原收据/版本绑定矛盾、隔离或权限损坏 | 按完整性/基础设施错误停止，不要求 Agent 改科学内容掩盖 |
| 纯校验已完成、epoch/state 发布中断 | 对原 seal 幂等补发布，不重叫模型、不换评价 |
| A3 已开始后共用 critic 失效 | 保留 invalid_evaluation 并停止该比较；不在同一 epoch 改 critic，也不新增 A3→A2 返工链 |

新增一个小的 Host 异常类型 `A2RepairableError(DeliveryError)`，携带 reason_code/error_domain 和既有错误位置。只在 A2 接受的**纯验证部分**转换明确可修复错误。不要 `except Exception: retry`，也不要把所有 ValueError/RuntimeError 统一重试。

`trusted_checks.delivery_capability` 的“找不到匹配 receipt”和“出现多个矛盾匹配”要分开：前者可修，后者是绑定异常。冻结输入被篡改、旧 receipt 损坏仍不能修成一次新的科学提交。

当前 `Stages.run` 先 require_receipts，再 accept_evaluation。因此必须在 **Stages 的 A2 最终 seal 纯验证入口**，先对 seal manifest 检查 A2_PREPARED_FILES 与 submit 格式，再检查 receipt：确定是 Agent 未交的文件、非法 submit、零个匹配 receipt，转为 A2RepairableError。不能只在 accept_evaluation 内包装；否则缺 submit.json 会先抛 FileNotFoundError，缺 critic.py 可能先抛 KeyError，绕开修复。已登记的 seal 文件消失/字节不符、Host receipt 损坏属于完整性错误，不能 blanket catch 文件异常。

### 7.3 复用已有工件，保存有限修复关系

不增加数据库或独立流程文件。扩展 A2 现有 terminal/request 元数据：`parent_job`、`purpose`、`repair_index`。初始为 null/business/0；业务修复为失败 job/repair/1 或 2；基础设施续接维持父 repair_index。

在原失败 attempt 的 rejection.json 中保存以下授权信息，沿原发布机制落盘：

```json
{
  "job": "failed-job-id",
  "error": "准确简短错误",
  "reason_code": "a2_evaluation_incomplete",
  "error_domain": "critic",
  "repair_index": 0,
  "repair": {
    "index": 1,
    "next_job": "deterministic-job-id",
    "prompt": "固定的短修复消息"
  }
}
```

next_job 用原根 job、失败 job、purpose、index、固定 prompt 的 identity 计算。保存后恢复使用原值；prompt 不包含随重启变化的剩余秒数。额度耗尽/预算不足保存 `repair=null` 和明确 final_reason，仍是 rejection，不是 acceptance。计数从原 job 链与授权恢复，不仅存 Python 局部变量。

`Stages.run` 保持现有一个循环，依次处理 business/repair/infrastructure_recovery：

1. 原调用返回，确认 writer 及其工具子进程已停止。
2. 在原 prepare.lock 的短临界区写 terminal、封存该 job 的提交；不持锁调用模型或执行自测。
3. 对 seal 做纯校验。成功则沿原顺序发布 epoch/cases/state，再写唯一 acceptance。
4. 可修复失败先完成原轮次 cleanup；Codex 必须通过 `continue_stage`。未结算不发新模型调用。
5. 核对额度、原预算、取消状态、无 acceptance、尚未进入科学工件发布；在同一 prepare.lock 下保存 rejection 与唯一下一 repair 授权。
6. 释放锁，通过原 ModelCalls/ProcessJobs 发授权 job；复用原 workspace 与会话，只追加短反馈。
7. 无额度/时间则写最终 rejection 并上抛明确失败。controller 不得吞异常后继续 A4。

当前非 Codex provider 遇 rejection 直接抛出的分支，要对合法 A2 repair 改为读取授权续接；其他阶段行为不变。`BudgetHandle.reserve` 已支持 purpose=repair，不放开多次 business，不新建预算引擎。

### 7.4 final guard 必须识别合法修复，而非全部放开

修改 `T/agent.py::final_stage_delivery/require_active_stage`。目前“任何 eligible final 都关闭阶段、多个 final 就冲突”的规则不能直接用于修复；也不能直接删掉保护。仅对新协议 A2 解析现有工件中的有限单链：

- 初始 job 对应原根预算；每个后继只有一个父节点，不允许分叉、循环或孤立最终 attempt。
- repair 必须由父 rejection.repair 授权，next_job 一致、index 严格加一且 ≤2。基础设施续接必须符合原恢复条件，index 不变。
- 只有被合法授权续接的旧 rejected seal 退出“当前关闭状态”；未授权拒绝仍然关闭。
- 授权已落盘但下一 job 尚未启动时，恢复同一个授权 job。不能按目录 mtime 猜新阶段，也不能人工创建 attempt 重新打开。
- 当前叶一旦 eligible final，哪怕 seal 尚未写完，也关闭 prepare/self_test；后续只能接受或由 Host 授权下一修复。
- acceptance 只能指向最终合法叶的合格 seal。前面最多两个失败 seal 不再误报多 final；非法并行分支仍报错。
- accepted_only、accepted_submission、stage_status 共同使用这套权威解析。StageTools/prepare/self_test 不各写一次独立计数规则。

原 prepare.lock 同时保护准备发布和最终关闭；不能先开放新写者，再去验证旧写者是否停止。已接受后，即使命中已有准备缓存，也不允许重新切换 prepared head。

### 7.5 原生记忆与短消息

`ModelCalls.conversation_turn/run` 保持同 stage 的 conversation、role_root 与原 session/thread。Codex 使用原 thread/resume，Harness 使用原 binding/session 和 agents.resume；不创建 `target_critic_retry_1` 新阶段，不删除绑定，不把整个历史文本复制进新 prompt。

同一系统配置继续由原适配器传递；新增 user 消息只包含固定短反馈，例如：

```text
A2 delivery was not accepted. Continue this same conversation and workspace.
Repair 1 of 2. Keep the issued A1 goal, direction and authorized evidence.
Issue: <concise structured error and exact location>
Details: <existing authorized report/query locator, only if needed>
Repair the existing files. Re-prepare only if target/preparer changed.
Run native self_test on the final bytes and submit prepared with its passing receipt.
An unresolved evaluation cannot skip A3 or count as a completed preparation.
```

反馈由 Host 模板生成，不再调用模型生成反馈。错误栈、全量报告、brief、三份指南、工作包不重复注入。承诺是沿用原生会话及其保留历史，不承诺 provider 永不压缩历史。

### 7.6 删除与修改的控制流位置

| 文件/函数 | 具体动作 |
|---|---|
| `T/delivery.py::a2_submission/a2_submission_reference` | 只允许 prepared；删除 blocked 枚举、格式、说明和成功解析 |
| `T/search.py::accept_evaluation/prepare_evaluation` | 删除 blocked 返回/恢复；成功只读 accepted prepared；纯校验失败进入有限 repair |
| `accept_prepared` | 清晰划分纯验证与不可变发布；只在前段产生业务修复，后段故障恢复原 seal |
| `T/controller.py::_search_problems` | 删除 blocked→`{},False`；任何已发问题 A2 最终失败上抛，不进入 A4 |
| `controller.delivery_summaries`、`search.preparation_summary` | 删除 accepted blocked 业务行和成功计数；只聚合真正 prepared/search 结果，未完成由原任务错误记录 |
| `T/trusted_checks.py::require_receipts` | 删除 blocked 免 receipt 返回；新 A2 成功一律要求当前字节 receipt |
| `binding/delivery_capability/receipt_for/stage_status` | 正确识别修复期和最终接受 seal；去 accepted_blocked；缺有效 receipt 与完整性冲突分开 |
| `T/agent.py::Stages.run/ModelCalls/final_stage_delivery/require_active_stage` | 按上述原会话、原预算、两次修复、单链 guard 实施 |
| `T/preparation.py`、`robolab/benchmark/stage_tools.py` | 沿原锁和同一权威 guard 放行活跃 repair；工具自身不调模型、不给新额度 |

## 8. 提示词与实际装配：一次概览、三份短指南

### 8.1 文本去重目标

当前实际装配的三指南正文约 7,698 字符，附录后约 24,375 字符；加 common 与 A2 系统提示合计约 31,739 字符。这是字符统计，不是 token 计费。math 源码并非默认全文注入，不能把删模板字节数夸大为每次节省 token。

`authoring.reference` 保持准确字段/签名/枚举的唯一来源；`reference_for_step` 仅投影该活动需要的格式。流程引导只写在对应指南，不在所有附录重复生命周期、输入边界和完整 fixture 教程。

同时改掉 `authoring.reference` 的 loading 说明：当前 prepared_case 只是已准备 inputs/context 的深拷贝，不能描述为“independent decoded inputs/context”。准确写为 `deep-copy of already prepared inputs/context; replay is not an independent expected answer`。

| 位置 | 保留内容 |
|---|---|
| common + A2 总览 | 阶段责任、三活动地图、唯一交付、读取/预算/权限总则；不放全量 schema |
| design 指南及附录 | 目标→证据→测量→评分/τ；准确数学/API 小目录；不重复完整 target/fixture 格式 |
| prepare 指南及附录 | target I/O/context_bindings、prepare_inputs 签名、准备结果、重准备条件与排除规则 |
| critic 指南及附录 | classify/evaluate/check_effect、critic/scoring/metrics/reference 格式、最小独立 fixtures、自测与冻结 |
| 按需 authoring section | 精确格式词典，可一次批量读取；不要求各步全文重读 |

`views.py::a2_guide_files/task_packet/render_brief` 发布同一份字节；首屏保留总览和设计指南，进入后续活动时分别直接读取准备/critic 指南。已有内容不强制重读；不新增阅读回执、阶段路由 Agent 或“已读才放行”门槛。

把新格式一次给到所属活动，不能为减字数删到需要 Agent 再追三层文件。继续允许知道具体 ID 时直接访问材料、case、工具源码或已授权证据。

### 8.2 可直接替换的 A2 总览正文

路径：`T/prompts/evaluation_prepare.md`。以下正文与 common、由 schema 生成的交付表配合使用；不要再附一版旧说明。

```text
You are A2, the evaluation author for one issued A1 problem.
Keep its tool goal, consumer, direction and input/output meaning. Use the issued
direction records and authorized evidence to build a useful offline evaluation.

Work in three activities in this same conversation:
1. Design: inspect representative real data; define independent measurements,
   the functional score and its aggregate READY threshold.
2. Prepare: implement the public input extractor, call prepare_cases, and inspect
   actual coverage, inputs and reference availability.
3. Verify: implement critic and independent fixtures; call native self_test;
   correct specific defects and finish the checked submission.

The design guide is provided initially. Read the prepare and critic guides when
entering those activities through their direct packet_read queries. Reuse guides
already in context. Read only the records and large assets needed for the decision.

Only a prepared submission with a passing current-byte self-test receipt completes
this problem. The required files and exact interfaces are supplied by the stage
format reference. Do not write a separate plan, calibration report or failure report.

If Host rejects a final delivery, continue this conversation and workspace using
its short repair feedback. At most two Host repair continuations share the original
stage budget. A preparation difficulty does not authorize skipping this problem.
Do not fabricate missing evidence or weaken the issued goal to make checks pass.
```

### 8.3 三份指南正文

路径：`T/prompts/a2_guides/01_design_evaluation.md`。

```text
Design the evaluation for the issued tool goal.
1. Identify what the consumer needs the tool to compute or decide. Inspect a few
   relevant real input/output records and the available reference capabilities.
   Historical outputs are observations, not automatically correct target answers.
2. Separate public tool inputs from evaluator-only evidence. For each important
   functional property, identify an independently measurable quantity and its source.
   A field copied from the candidate is not independent verification of its truth.
3. Define a higher-is-better score with a clear formula, units/scale and meaningful
   penalties for functional defects. Use the supplied numerical primitives where
   applicable. Do not replace the tool goal with schema compliance or self-reports.
4. Set and justify ready_threshold for the seed-balanced aggregate score. This is
   a tool-function standard, not the benchmark's hidden task-success threshold.
   Put the explanation in critic.json.scoring.description and existing declarations.
5. Identify representative functionally adequate and inadequate normal outputs
   with independent expected measurements/scores for later paired self-tests.

Use only evaluation claims supported by the available evidence. If source inspection
exposes a gap, correct the extraction or evaluation design within the same goal.
Do not bulk-prepare unrelated material or add a separate design document.
```

路径：`T/prompts/a2_guides/02_prepare_cases.md`。

```text
Prepare the data needed by the chosen tool inputs and score.
1. Implement target.json and prepare_inputs.py using the issued public context
   fields and authorized bindings. Preserve frames, units, quaternion order and
   the online consumer's input meaning. Never put private references into tool inputs.
2. Call native prepare_cases. It uses the fixed Host source selection; do not run
   another preparation CLI or hand-pick easy examples.
3. Inspect coverage, exclusions, representative decoded inputs and actual reference
   availability. A reference catalog entry alone does not prove a case has that data.
4. Keep valid difficult inputs. Use InputUnavailable only for genuinely unavailable
   or out-of-domain public input, not failed execution or an inconvenient answer.
5. If target or preparer changes, prepare again. Critic/fixture/threshold-only changes
   reuse the existing input preparation but require a fresh final self-test receipt.

Actual candidate outputs will be produced by A3. Do not prepare them as gold labels.
Use the existing prepared bundle; do not copy a second evaluation dataset.
```

路径：`T/prompts/a2_guides/03_critic_verify.md`。

```text
Implement and test the evaluation that Host will freeze on acceptance.
1. Implement classify_case, evaluate and applicable check_effect using the exact
   supplied interfaces. evaluate returns only score and measurements. Host aggregates
   formal quality scores and derives READY from the frozen ready_threshold.
2. Preserve quality, expected_rejection and unscorable distinctions. Missing evidence
   is not success; candidate errors are not ordinary zero scores.
3. Provide at least one same-input pair: exactly one adequate better output and one
   inadequate worse output, both valid normal outputs, with independent expectations.
   Use ordinary examples for current-method or optional boundary observations.
   Do not copy the tested critic's result into its expected answer.
4. Keep the required actual input-extraction checks and applicable event checks.
   Offline score and online pass/fail/unknown use their respective evidence; do not
   generate an online verdict solely from the offline READY threshold.
5. Write submit.json as prepared, then call native self_test on all final files.
   The self-test checks independent values, pair ordering and whether the aggregate
   bad/good examples distinguish the chosen threshold. This does not score an A3 tool.
6. Repair the reported defect, reuse unchanged prepared inputs, and recheck the final
   bytes. Finish only with a passing current-byte receipt. Host-requested repairs
   continue this same conversation within the original budget.

Do not lower the threshold, remove difficult cases or invent answers merely to pass.
Do not return a separate ready boolean or create an extra calibration report.
```

生成附录须完整给出真实参数名、可用字段与新增 scoring，不把本文自然语言示例当成可以自由扩展的 JSON schema。尤其 `direction_error` 的 unoriented 是 keyword-only；附录从代码签名生成准确形式。

### 8.4 其他阶段同步

- A1 提示只清理“A2 可以 blocked 跳过”的旧交接说明；问题识别、目标/I/O、消费者与证据规则保持，不新加报告。
- A3 `prompts/inner_propose.md` 改为读取冻结公式/τ和 Host 候选比较：Q、τ、差距、错误/覆盖、measurements。删除逐 case ready 数量与独立 gate 教程；A3不能修改评价标准。
- A4/A5 只看到原需要的 Top1 版本、目标、输入来源、覆盖、精确分数展示、τ、是否 READY 与 stop_reason；不注入 A2 校准过程、repair 对话或完整 fixtures。
- `views.py` 的 stage overview、self_test_applicability、stop_condition 与 `authoring.py` lifecycle 必须同步；不能只改静态 Markdown，生成首屏仍教 blocked/quality gates。

## 9. 剩余文件范围、发布与恢复一致性

| 文件/函数 | 本轮必须落实 |
|---|---|
| `T/search.py::score_all` | 每 case 只存 score/measurements/error；所有 candidate_summary 显式传同一 scoring；共同 critic 错误不能当候选零分 |
| `search.py::ranked/run/final` | 精确 Q 排名及退出表；逐 case 比较、候选首屏、最终 Top1 使用同源数据。原上限未 READY仍可交付最佳 eligible Top1及真实未达标状态 |
| `search.py::accept_critic/freeze_state/load_state` | scoring 与新协议入冻结身份；恢复取 accepted seal，不读可变草稿；改阈值不能沿用旧 epoch |
| `T/views.py`、`T/services.py` 的 evaluation/offered tool/交接投影 | 相同 scoring、版本与覆盖；删除旧逐 case READY 和 blocked 成功语义，禁止跨协议 checker 混用 |
| `T/agent.py::checker_runtime_files/published_runtime_files/stage_runtime_revision` | 从新 A2 发布及相应依赖名单移除 critic_template.py；保留数学/authoring/API。新摘要覆盖所有评分、交付和修复语义改动 |
| `T/critic_template.py` | 删除生产目录中的位置拟合模板，或移入明确的开发示例；不得留在新 A2 推荐资源中。历史冻结副本不改 |
| `T/defaults.json`、`T/config.py`、`configs/benchmark/ours_default.yaml` 的协议引用 | 新运行使用 `ours-tool-pool-v11-score-ready`；旧配置显式拒绝混入，而非自动补 scoring |
| `robolab/benchmark` 的 model adapters、BudgetHandle/ProcessJobs | 保持既有原生续接与一次派发；只补必要元数据/透传，不重构运行平台 |

共享的 validation/authoring 文件也会发布到 A2 隔离环境。新增 Host 聚合引用采用既有惰性导入模式或发布最小纯数学依赖，不能让 A2 import authoring 时因顶层引用未挂载的 scoring_core 崩溃，更不能为修 import 把私有 reference API 开放给 A3。

冻结/迁移规定：

1. 新 protocol、runtime revision、epoch、receipt 共同区分新旧语义；没有 scoring 的旧 critic 明确不兼容，不猜默认 τ。
2. 新实验使用新的 campaign/Pool 作用域。旧池中依赖旧 helper 签名的 checker 不能直接在新 runtime 执行；本轮不开发旧池转换平台。
3. 旧实验、归档、已签发阶段输入及正在运行的任务保持原字节、原 runtime；不热更新。历史结果可作为标明版本的记录阅读，不能混入同一正式候选排名。
4. 修复只作用于 A2 接受前。旧 accepted blocked 不由新代码重新解释成 active repair；需要新运行。
5. 物理 execution identity 不因文字阈值任意变化；新评价身份仍通过 epoch/result 绑定，不为此重跑全部历史物理执行。
6. 阈值变更使自测过期，但不重复处理未变输入；target/preparer 变更按原规则重新 prepare。未变大附件继续对象存储复用。

本轮不改变外轮程序选择：初始无演化历史最优时参考 Fix；之后按既定成功率/平均进度选演化历史最优，同分按用户已定规则。validation 和最终 24 seed 路径也保持，不借 READY 迁移改动这部分科学口径。

## 10. case 筛选和离线/在线一致性不得在清理时退化

这些是原系统的数据正确性约束，不新建一套审核机制：

1. 保留当前方向 trace/工具片段选择和确定性 case sampler。现有每 seed 最多 4 个接受 case、总上限 48、覆盖/失败平衡规则不因 READY 改变；不能让 A2 手选容易通过的正式测试集。
2. `prepare_inputs` 只读当前公开 context 及授权的同 execution 有效前驱绑定；保留时间/身份约束，不用执行后结果伪造在线输入。
3. InputUnavailable 只表示确实缺必要公开输入或明确不在工具输入域。提取异常、困难负例、真实执行失败不能被自动改成排除。
4. case 的 quality/expected_rejection/unscorable 在候选出现前由同一冻结 classifier 确定。候选输出差不能反向把该 case 变成不计分；候选执行错误不能变成 unscorable。
5. 所有候选使用同一 case ID 集、同一输入字节、参考解析与冻结参数。至少存在 quality；零 quality 不得形成 prepared 的有效评价，应在 A2 修复。
6. reference_inventory 是可发现性信息，不是“这条 case 必有真值”；正式 resolver 与发布预览复用原 reference_core/codec 并核验一致性。required/optional 的规则不回退。
7. A3 的 tool.run 只得到工具合同规定的公开输入和依赖；私有 reference 只给 critic。A4 运行时输入来源、形状、单位、坐标语义必须与同一合同一致。
8. 自测 fixtures、A3 smoke、正式离线评分和实际机器人执行分别标识。A3 smoke 不产生正式分数或 READY；A2 手写好输出的分数不能用作工具质量成绩。
9. 离线评价验证一个工具输出的功能性质，真实执行评价其集成后的结果。A4 仍需正确使用工具输出并按拒绝/失败分支处理；A5 仍依据实际调用和效果，不凭离线 READY 自动判定入池价值。

本轮不增加归因平台，也不向 Agent 透露任务的具体打开/关闭判定门槛。目标仍是按自然任务要求尽量完成动作，工具级评分由可验证功能设计。

## 11. 实施顺序与代码清理方式

按以下依赖顺序完成；每步提交到同一工作变更中，不能中间部署一个半新半旧协议：

1. **固定基线与测试入口。** 记录实际起点 SHA、当前运行 protocol，建立独立工作分支/工作区；保留旧实验。若 GitHub 已出现更新，先将对应新实现与本规范比对，不能覆盖新增修复。
2. **打通评分主链。** scoring schema、score-only API、精确聚合、candidate_summary、ranked/run/final、冻结与反馈一起改。先用小型 CPU case 集证明 Q/τ 行为。
3. **移除旧补丁。** fixtures 构造器、校验、自测、报告、错误路由同批删除旧 READY/功能标签逻辑，接上复用现有结果的阈值校准。只清文本、不清 validator 不算完成。
4. **接通 A2 修复。** 只 prepared，原会话两次 repair、原预算、合法修复链 guard、accepted seal 与发布中断恢复一并实现。先用 mock provider 验证，不通过真实模型烧 token 调试控制流。
5. **精简阶段材料。** 三指南与生成附录同步，新首屏/工具 schema/交接实际装配验收；移除模板主动资源，不重构工作包底层。
6. **升级协议并清理消费者。** 新 defaults、runtime hash、测试 fixture、报告读取与规范全文统一；旧实验仍用原代码。
7. **完成 CPU 和适配层回归，再新建小规模真实实验。** 真实实验只评价新规则效果，不用固定三内轮或降低阈值制造“优化成功”。

不要大范围 revert 历史提交，也不要为每条旧字段再写一个兼容转换层。逐函数删除其生产者和消费者，必要参数只保留一种真源。与本轮无关的死代码/架构重写不夹带。

### 测试目录的实际情况

本次 GitHub 树能看到的整套相关测试位于归档：

`My_Project/Ours_Three_Task_Experiment_20261210_Inner_Loop_Correctness/method/source/scripts/ours/tests/`

其中含 test_offline_scoring.py、test_inner_loop_correctness.py、test_a12_critic_self_test.py、test_public_authoring.py、test_context_bindings.py、test_reference_boundaries.py、test_stage_sessions.py、test_finalization_retry.py、test_native_finalization.py 等，但部分 fixture 仍是旧 A12/旧 score-ready 格式。**不能改这份实验快照，不能直接把它的旧通过数量当新版本已通过。**

执行端如已有未归档的工作测试入口，使用并更新该入口；否则建立 `My_Project/scripts/ours/tests/` 作为活跃测试目录，从上述归档复用需要的 fixture/测试，明确改成当前 A1/A2 与新评分协议。测试依赖当前生产源码，不依赖归档源码；不拷贝实验数据、模型会话和大附件。使用当前测试 Python 或显式环境配置，不能依赖快照中某台机器的硬编码 Python 路径。

最少组织为三个新协议测试文件，复用相同 fixture helper：`test_score_ready.py`、`test_a2_repair.py`、`test_a2_authoring.py`。其余受影响的活跃测试一起更新。若需启动命令，在 My_Project 目录设置 `PYTHONPATH` 为当前 My_Project 和活跃测试目录后运行 unittest discovery；输出必须记录实际解释器、源码 SHA 和 protocol。

## 12. 验收用例与通过标准

### 12.1 分数、冻结与正式内循环

| ID | 用例 | 必须结果 |
|---|---|---|
| S01 | evaluate 仅 score/measurements | 合法；旧 ready 字段、旧三参数 helper 调用明确拒绝 |
| S02 | NaN、Inf、bool、负 score；非法/缺失/零/负 τ | 拒绝；无隐式归一化或默认阈值 |
| S03 | 合法 0～1 与 0～10 两种评分 | 各按自己冻结 τ 判断，不误把百万倍 score_q 与 τ 比较 |
| S04 | seed A 两个分数 0、1，seed B 一个分数 1 | Q=0.75，不能按三 case 均值得 2/3 |
| S05 | Q 小于、等于、大于 τ | 分别不达标、达标、达标；使用精确比较 |
| S06 | 两候选 score_q 相同，Q 分处 τ 两侧 | 达标且更高 Q 者排名在前；真正 Q 同分才用原 tie 规则 |
| S07 | 有个别低分 case、整体 Q 达标、评价完整 | READY；不得残留逐 case gate 或 all-case cutoff |
| S08 | 高 Q 但缺行、重复/额外 case、执行错误、错误拒绝 | 不 eligible，不 READY；不补零或丢行 |
| S09 | 高 Q + unscorable | INSUFFICIENT_EVIDENCE，明确不是 READY；低 Q + unscorable 继续到原 cap |
| S10 | 第 1 轮低分，第 2 轮提升过 τ | 实际进入第 2 轮并 READY；首轮高分则首轮结束 |
| S11 | cap 用尽仍低分但有有效候选 | 原 Top1 交付保留真实 Q、未达标和 stop_reason，不伪造 READY |
| S12 | 共用 critic 运行失败 | invalid_evaluation，停止当前比较；不记单个工具 0 分、不同 epoch 偷换规则 |
| S13 | 只改 τ/critic/fixtures | 旧 receipt stale、输入 prepare 复用；重测接受后新 epoch |
| S14 | 改 target/preparer；恢复 accepted 状态 | 前者必须重 prepare；后者只恢复接受的固定版本，不读可变 head |
| S15 | 旧 protocol、无 scoring 的旧状态/Pool checker | 明确不兼容；不能默默补字段继续 |

### 12.2 校准、自测与材料

| ID | 用例 | 必须结果 |
|---|---|---|
| C01 | 一对 normal better/worse、独立预期、必要抽取/event，无 boundary/标签 | 可以通过最小新协议，无旧隐藏必填 |
| C02 | 返回 expected.ready/calibration_roles/quality gate | 新协议明确拒绝；构造器/validator/提示词一致 |
| C03 | pair 不同 input/reference，或 worse 为坏 schema/rejection | 拒绝，不以接口失败替代功能负例 |
| C04 | 每 pair 多于一好/一坏，或两侧 pair 集不一致 | 结构拒绝；两侧必须使用相同二元配对结构 |
| C05 | 恒分、反序、独立 measurement/score bounds 错 | 自测失败且定位到对应 fixture/pair；不绕过最后一遍数值断言 |
| C06 | 实际 Q_bad < τ ≤ Q_good 成立/不成立 | 相应通过/失败；复用已执行 score，阈值聚合零额外 critic 调用 |
| C07 | 个别 bad 或 good 在 τ 的另一侧，但独立断言、pair 排序和集合校准成立 | 不添加逐 case READY；阈值按集合判断 |
| C08 | 当前方法本身已好，作为普通 example | 不强制失败或低分，不进入合成校准集合 |
| C09 | preparer 错读坐标/字段、过滤应 quality/rejection 的困难输入 | 实际提取与独立 inputs 比对失败；不能被 prepared_case 重放替代 |
| C10 | 公开输入引用未来/其他 execution；私有 reference进入工具 inputs | 原权限和绑定检查仍失败 |
| C11 | reference 预览与正式解析不一致、required 缺失、optional影响质量分；另测合法 optional-reference score-only critic | 前三者原检查继续发现；合法样本通过且无 ready KeyError，optional 只改变诊断 measurements 可接受 |
| C12 | 离线高分但在线证据缺失；在线 pass 与 effect gate 矛盾 | 前者 unknown，后者原检查失败；不拿 τ 自动产生 pass |
| C13 | 自测中途失败/强停 | 无假的 passed 表；已完成、失败、not_run 准确；原 scope/停止记录仍保存 |
| C14 | 新 A2 实际输入包 import authoring/validation/critic_math | 所有依赖可用，无发布路径/签名错误；A3不增加私有权限 |
| C15 | 装配 A1～A5 首屏、三指南、Reader 查询与错误提示 | 无生效的 blocked 成功路线、逐 case READY、功能标签；接口字段真实、可直接读，不强制重读 |

保留现有 fixture ID 与绑定校验；不为合成校准建立跨样本语义去重模型或新数据平台。

### 12.3 A2 修复与恢复

| ID | 用例 | 必须结果 |
|---|---|---|
| R01 | 初次交付成功 | 1 个 business，无 repair，启动 A3 |
| R02 | 旧 blocked/缺文件提交→第一次修复成功；分别测缺 submit、缺 critic.py、完整文件无匹配 receipt | 三种缺项均进入修复而非提前异常退出；初次不 accepted；同 session 追加短反馈；接受 repair1 seal 后启动 A3 |
| R03 | 初次失败、repair1失败、repair2成功 | 恰好 3 次业务交付，index=0/1/2，失败 seal 留存，final guard不误报冲突 |
| R04 | 三次均失败，再重启 | a2_repair_exhausted；无 repair3，无 A3/A4，计数不重置 |
| R05 | 首次失败后预算已尽 | 不派发 repair，预算 identity/limit/used 不清零 |
| R06 | repair1 中连接故障 | 原 session 恢复、index仍1；独立 reconnect 上限不重置 |
| R07 | Codex 与 Harness 两个适配器 | 分别实际走原 thread/resume 或 agents.resume；第二/三次 user prompt无整包重注入 |
| R08 | 原 session缺失、cleanup未结算、writer未停、SHA冲突 | 无新模型调用，明确停止/暂停；不偷换新会话 |
| R09 | 旧拒绝未授权 / 合法授权 / 当前叶已final / 已accepted | prepare/self_test分别关闭/开放/关闭/关闭；同缓存prepare不能绕过 |
| R10 | 手工新增 attempt、分叉、循环、伪造index或next_job | integrity错误；不接受“最新mtime”猜测 |
| R11 | terminal已写seal未齐；rejection授权后未dispatch；已运行未terminal | 分别补原seal、用原next_job派发、附着原job；不重复模型调用或计数 |
| R12 | 已纯校验后epoch/state部分发布 | 原seal幂等完成，无新的科学repair；不能换critic再发布 |
| R13 | 一个问题A2最终失败，兄弟问题成功 | 当前task不进A4；工件保留。A1合法零问题原路径不受影响 |
| R14 | 初次与repair usage及断点恢复 | 归同A2阶段，可区分job；不重复累计原生响应和包装响应 |

### 12.4 成本与清洁度

必须生成一份短的开发验收结果（给用户/开发者，不是新 Agent 交付）：

- 列出实际改动文件及删除机制，说明每项留下来的检查负责什么。
- 对同一 fixture 集记录新旧自测隔离调用次数；新增阈值聚合不能增加调用，保留原确定性检查的次数单独说明。
- 用实际 `a2_guide_files` 与首屏装配统计 system/brief/三指南字符数；能用真实 tokenizer 时再报 token。不能用源码行数代替模型消耗。
- 说明新 A2 修复最多新增两次短续聊；正常成功路径不增加模型调用，材料包没有额外索引层。
- 搜索并人工检查旧字段的活跃消费者。历史归档、通用进程 ready.json、socket readiness 不属于本次语义，不能全仓库机械替换 `ready`。

CPU 回归通过说明控制流和约定可执行；小规模模型/真实执行要另外报告 Q 与真实工具效果是否相符、候选是否被 code 使用、失败类型与总 token。没有新实验数据时，只能写“待验证”，不能把单轮/多轮数量或旧测试通过数当作功能改善证明。

## 13. 数学数值边界与最终交付要求

本次还发现现有 direction_error/orientation_error/axial_transverse 对极大有限值的归一化可能失真，distance3 溢出可能返回 inf。这与本次实验一轮 READY 没有已知因果证据。它属于小型数值正确性修复，不扩展评价机制：

- 同文件内复用一个私有稳定归一化 helper，先按 max-abs 缩放再求范数；零向量、非有限值仍明确失败。
- 距离/残差使用稳定范数，差值与最终结果 finite 检查；数学结果超过可表示范围时抛 ValueError，不回落成 0 分或成功。
- 保持原 frame/unit、XYZW、q/-q、轴向符号与 AABB 内外符号语义，不新增公开原子。
- 验证普通尺度结果不变、1e308 同向量夹角0、同姿态角0、极小非零方向不误当零；不可表示的两点距离明确失败。若单独提交此修复，单独列测试，不用它解释 READY 改善。

执行 Codex 最终交付应包含：代码变更、活跃测试与实跑结果、实际装配文本对比，以及同步后的架构规范。保留一个最新权威说明，旧修改文档标为历史或被取代；不要继续把每轮补丁说明当成运行时指导叠加。

验收结论必须区分：已经改码、CPU已验证、适配器已验证、模型/真实执行已验证、尚未验证。不得声称所有保留机制已经带来实验收益。最终系统应当能从源码和一份新规范直接读出同一条清楚链路：

**A1 定义工具目标 → A2 设计有独立依据的分数与 τ、准备和验证数据 → 失败在原会话最多修复两次 → 接受后冻结 → A3 正式执行并计算 Q → 有效完整且 Q ≥ τ 才 READY → A4/A5 用真实执行检验集成与工具价值。**


