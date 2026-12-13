> 此处的“当前”及版本引用对应当时验收。现行说明见 [Ours 正式版](../../ours/README.md)。

# A1/A2 审查修复验收（2026-12-10）

基线为 `6ddcca46a24e747d6e32ca36a94a142411b79cca`；实施前工作树仅有用户提供的修复指令。F1–F8 已完成，活动规范同步到 [OURS_IMPLEMENTATION_PLAN_new.md](../../archive/ours/OURS_IMPLEMENTATION_PLAN_new.md)。运行协议仍为 `ours-tool-pool-v10-a1-a2`，材料视图升级为 `ours-rebuffer-anchor-view-v3`，原采样身份和科学评分规则保持不变。

后续实跑补记：首批 task_11 的 A1 把 Q 理解为 question，填入英文问题句后被原严格 parser 拒绝。已仅补清交付参考 Q 的 string/enum 定义及 A1 提示，不推断或改写原输出，不放宽 parser。原批次和模型收据保留；旧进程清理后启动独立 r2 批次。五个合法方向与原问题句的 parser 对照、真实 task_11 材料重新装配检查见 [增量记录](Q_metadata_live_fix.json)。下文 70 项与运行身份仍记录原 CPU 验收，不能冒称在此小改动后重新执行了全部检查。

## 修改对应关系

| 修复 | 活动文件 | 结果 |
|---|---|---|
| F1 | `rebuffer.py` | anchor 保留一份完整公共背景，按真实当前 Q effect ID 过滤已编码效果；不重复 scope，不因未被原 Q 采样命中而删效果；沿用原索引与资产裁剪 |
| F2 | `self_test.py`、`authoring.py` | current_method-only 完整检查已声明预期；只有 functional 标签要求独立 READY 并延后分数界限，原严格 pair 排序不变 |
| F3 | `self_test.py`、`validation.py` | incomplete/not_run/passed/failed 来自实际断言与 pair 完成事实；精确 fixture/行号/指针及 expected/actual；不重复执行或记 completed |
| F4 | `views.py`、`prompts/problem_discovery.md` | A1 首屏展示与 Reader 同源的完整紧凑工具目录；完整 schema、说明和实现按需读取 |
| F5 | `agent.py`、`preparation.py`、`search.py`、`trusted_checks.py`、`stage_tools.py` | 复用 Host 原交付派生关闭状态；prepare 与最终 terminal/seal 共用原锁；Native 入口先拒绝关闭请求；固定版本接受与恢复保留 |
| F6 | `delivery.py`、`views.py`、`authoring.py`、`trusted_checks.py`、`prompts/evaluation_prepare.md` | 同源规则元数据与 prepared 示例分开；清除假 motion 证据和数组 reason 示例，科学文件清单共用常量 |
| F7 | `views.py`、`prompts/a2_guides/01_design_evaluation.md` | 原样展示 selectors 定义，缺省不伪造，不把能力目录当作参考实际可用的证据 |
| F8 | `stage_tools.py`、`preparation.py`、`trusted_checks.py`、`self_test.py` | 结构化原因/位置透传；准备、critic、目标分别指向准确指南；关闭、完整性、基础设施及未知错误不误导回修 |

所有表内 Python 路径默认位于 `policies/ours/tool_pool/`，`stage_tools.py` 位于 `robolab/benchmark/`。没有修改历史实验归档里的源码副本。

## 本次验收

文档要求的 **70 个验收 ID 全部覆盖并通过**，失败 0、未执行 0：[逐项状态](case_matrix.json)。部分 ID 共用一次生产链路检查，不能把它们称为 70 个独立 unittest。没有恢复已清理的旧开发测试树，也没有引用旧 597 项日志代替本次结果。

| 范围 | 状态 |
|---|---|
| M01–M11：真实采样、效果、背景、L3、Reader 和缓存 | 全部通过 |
| C01–C10、R01–R08：预检、实际校准、排序、短表和错误位置 | 全部通过 |
| T01–T05、D01–D06、S01–S03：工具/参考目录、交付和授权 | 全部通过 |
| L01–L13、H01–H07：草稿、最终交付、恢复和错误指引 | 全部通过 |
| I01–I07：实际并行 A1→A2→A3、blocked/零问题→A4 和中断恢复 | 全部通过 |

489 个活动 Python 文件通过 AST 语法检查，`git diff --check` 通过。完整实际命令、基线、修改文件及运行身份见 [acceptance.json](acceptance.json)，执行结果见 [command_log.txt](command_log.txt)。检查脚本在 `/tmp` 临时执行，验收后按用户要求清理，不是新增的永久运行入口。

模型运输使用确定性 backend 替身；公共物理输入为封存的合成观察。生产 Reader、抽样、prepare、预检、critic/preparer、Host self_test、ProcessJobs/landlock 隔离、接受、评分、Pool/Builder 和停止/恢复路径实际执行。R07 的 interrupted/resource_limit 使用明确的运输故障注入；最终 terminal/seal、epoch 发布中断及 prepare.lock 交错也使用明确的故障注入。未请求任何模型服务，未启动 Isaac 或机器人任务。

## 关键证据

- [anchor 前后原始记录与索引](anchor_before_after.json)：40 条真实封存执行，全局和 Q 各采样 36 条；全局独有 anchor 的当前 Q effects 从 **0 恢复为 2**。重叠 anchor 的 scoped fragments 从 **4 减为 2**，两个不同 scope 均保留。公共调用的多消费者关联和独立调用仍在；大测量值经真实 Reader 读取 L3 原值，小标量精确保留，方向统计每个 effect 只计一次。
- [校准和生命周期证据](evidence.json)：同一合法 current_method 分数样例在基线被错误拒绝，修复后通过；越界仍失败。功能坏例 READY、好例 READY、同分、反序及最终 bounds 均检查。pair 失败表中对应 tagged 行均 failed，定位来自原首成员；timeout/interrupted 为 incomplete，后续项为 not_run。独立 functional example 不等待不存在的 pair。
- 同一份双方均能完整执行的校准 fixture，实际隔离调用数为 **14→14**；没有为了更新短表增加 critic/preparer 调用。基线因 current_method 缺陷提前中止的用例不用于此调用成本对比。
- accepted prepared 的关闭请求，包括切回已经缓存的旧草稿，**新 worker、before_publish、进程清理调用均为 0**，head/alias 不变。accepted blocked 即使曾有成功草稿，仍显示 prepared=false、input_contract_frozen=false。eligible terminal 已有而 seal 未完成时，恢复同一个 job，不重新请求模型。
- 两个同 Q 不同 anchor 的 A2 并行发行：p01 最终封存后，p02 仍能准备、经历失败并回修。每个问题收据、准备版本及 A3 epoch 独立；两个合成候选链均首轮 READY。
- epoch 已发布、problem_state/acceptance 未完成时注入中断；修改可变草稿后恢复，仍使用原 seal、原 passing receipt 和原版本，A2 模型调用总计一次。混合 blocked、全部 blocked 及零问题均保留原路由；后两种实际接受了经过原生检查的 A4 程序。
- 实际非空发行样本：[A1 首屏](issued_A1/brief.md)、[A1 输入](issued_A1/task_packet.json)、[A1 schema](issued_A1/native_schema.json)、[A2 首屏](issued_A2/brief.md)、[A2 输入](issued_A2/task_packet.json)、[A2 schema](issued_A2/native_schema.json)。这些是阶段输入的保存副本，生产原件未改写。

## 成本与结论边界

固定输入的视图投影对照使用同一套 documents/materials，仅切换修复前后的 `views.py`：A1 首屏 **3,099→3,458 字节**，含 1 个授权基础 API；A2 首屏 **15,086→22,269 字节**，增加 26 个 profile 的准确 selector 定义。真实并行发行样本包含两个基础 API 和一个已有生成工具。两种样本的字节数不能混用，也不能换算成模型 token。

同一真实工具查询返回 **168,204→165,526 字节**；发布的 scoped fragments 为 **74→72**，真实唯一 scope 保持 72，唯一 invocation 保持 108（均含 execution 身份）。修复后的 72 个方向效果各计一次，真实多消费者关联仍保留。此变化是消除重复发布并恢复遗漏事实，不代表减少了授权执行历史。

这些结果只完成工程验收。确定性模型运输不能验证实际模型发现目标和设计 critic 的质量；局部 READY 也不能证明整体任务成功或因果收益。本次没有真实 token、成功率或新版提升结论，仍须后续单独实验。新目录只保存小型 JSON、文本和阶段输入样本，不复制大附件。
