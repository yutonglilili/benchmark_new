# A1 / A2 拆分验收（2026-12-10）

2026-12-10 清理说明：开发自测、成本对照及材料生成脚本已按用户要求移除。下文命令、方法名和源码路径记录的是清理前的验收；日志、发行快照和测量数据保留，不作为当前可运行入口。

已实现并通过 CPU 验收。新协议为 `ours-tool-pool-v10-a1-a2`。A1 每外轮只提出 0–3 个完整目标；每问题独立 A2 准备、回修和接受，然后进入该问题的 A3。A2→A3 链并行，A4 等全部链结束。零问题、部分 blocked、全部 blocked 均保留原有程序集成路线。

本次没有启动真实模型、机器人或仿真任务实验。模型和物理运输使用确定性替身；准备、原生自测、引用绑定、正式接受、版本恢复、评分、程序构建和进程隔离实际执行。工程通过不代表科学条件已被自动证明充分，也不代表真实成功率已提高。

## 实际检查结果

| 检查 | 结果 | 日志 |
|---|---|---|
| 文档指定专项命令 | 290 项通过，357.333 秒 | [专项日志](targeted_acceptance.txt) |
| 全量 unittest discover | 597 项通过，543.912 秒 | [全量日志](full_acceptance.txt) |
| 拆分专项单独复验 | 22 项通过，59.921 秒 | [逐项日志](split_acceptance.txt) |
| `git diff --check` | 通过 | [验收清单](acceptance.json) |
| 实际 CPU 材料/装配/读取成本 | 完成 5 个样本、每样本 3 个 A2 | [测量数据](cpu_cost.json) |

上述三组 unittest 有覆盖重叠，不能相加作为独立测试数。日志中的负例异常和模拟 MPS 不可用输出属于测试覆盖；各命令真实退出码为 0，汇总为 OK。

65 个规范用例与当时方法/脚本逐项对应：[可读映射](case_matrix.md)、[机器映射](case_matrix.json)。当时的完整命令、修改文件和未验证范围见 [acceptance.json](acceptance.json)。验收使用项目解释器，测试工厂当时使用 `sys.executable`。

## 修改对应关系

| 文件 / 函数 | 结果 |
|---|---|
| `delivery.py`；`agent.py::PROMPTS/Stages.run/conversation_turn` | 完整 A1 目标和证据 parser；A1/A2 新角色及真实路径；平铺 A2 交付；旧 runtime 拒绝静默迁移 |
| `controller.py::_search_problems/delivery_summaries`；`search.py::Analysis/ProblemSearch` | 一次 A1、每问题 A2→A3 并行；prepared/blocked 路由；先完整校验再发布；固定原 seal/version 恢复；接受来源派生短反馈 |
| `services.py::problem_packet`；`rebuffer.py::get_packet`；`context_index.py::subset_contexts`；`records.py` | A1 anchors 加原 Q 选集、execution 去重和真实成员映射；受限 context 子索引；保留早期公共背景；原 global RNG、Q effects 和 36 条上限不变 |
| `preparation.py`；`trusted_checks.py`；`case_data.py` | 草稿可回修；不可变版本和原子 alias/head；当前字节收据绑定 submit/notes/问题/来源/版本；兄弟问题隔离；最终交付使用原通过收据固定版本 |
| `stage_tools.py`；`packet_reader.py`；`views.py` | A1 仅公共读取；A2 无参数准备/自测；Reader 拒绝外传问题选择；A3 公共材料 allow-list；三指南、合并读和完整分页身份 |
| `authoring.py`；`validation.py`；`self_test.py`；`test_report.py` | 正常合法输出的功能正反校准；实际 READY 和严格分数顺序；精确错误码、位置和未运行项；保留 prepare→classify 和 output_quality 独立链 |
| `facts.py`；`reference_bindings.py`；`reference_core.py`；`published_references.py` | 小索引 inventory；缺 private index 正常 unavailable；完整性错误传播；formal/published 按 reference subject 的相机帧绑定 |
| `prompts/`；`defaults.json`；活动 benchmark YAML；`OURS_IMPLEMENTATION_PLAN_new.md` | 新提示正文和三指南；清除旧活动 A12 发布入口；新协议；同步唯一规范 |
| `scripts/ours/benchmark_r2_cpu.py`；`scripts/reporting/codex_cost.py` | 测量真实 A1/A2 装配和查询；原生响应去重账本新增 A1、各 A2、A1+ΣA2，历史 A12 保留原标签 |
| 新 `test_a1_a2_split.py`、`split_fixtures.py` 与原回归工厂 | 使用新 A2 角色、平铺目录和真实 native 检查；没有 A12 兼容角色；固定机器解释器改为测试解释器 |

没有新增科学审批 Agent、修复状态机、最低内轮数或统一 score cutoff。A3 仍可首轮真正 READY；A4/A5、程序选优、validation/held-out 规则保持原协议。旧提示从活动源码移除，历史实验归档未重写。工作区已有的历史文件删除没有被恢复或改写。

## 可核对的执行材料

- [完整单问题链](chain.json)：实际坏 critic 的 `functional_ready_mismatch`、同 A2 修复通过、接受收据、固定 epoch 和 A3 READY。A3 card 的问题也进入下一外轮的派生反馈。
- [准备版本与发布中断](versions.json)：V1 通过→修改后 stale→V2 和新收据；alias 切换后、head 提交前中断；读操作不修复，显式 prepare 复用已完成结果恢复。
- [非法 prepared 交付](rejected_deliveries.json)：无 Host 收据、缺科学文件、通过后修改，均在冻结/A3 前拒绝；不把不可信的 `passed` 文本当收据。
- [混合三问题](mixed.json)：p01/p03 prepared、p02 blocked，保留原 ID，各自进入 A3。
- [全部 blocked 后的 A4](all_blocked.json)：无 epoch/A3，仍实际接受一个经过 native 检查的 A4 程序。
- 实际发行的 [A1 brief](issued_A1/brief.md)、[A1 system prompt](issued_A1/system_prompt.md)、[A1 schema](issued_A1/native_schema.json)、[A1 输入清单](issued_A1/input_files.json)。
- 实际发行的 [A2 brief](issued_A2/brief.md)、[A2 system prompt](issued_A2/system_prompt.md)、[A2 schema](issued_A2/native_schema.json)、[A2 输入清单](issued_A2/input_files.json)。
- [指南与 case 一次合并读取](merged_read.json)。材料只保存分析需要的元数据和小例子，未复制大附件。

这些材料由清理前的验收脚本生成；本目录保留小型验收材料，临时实际 CPU 工作区位于实验数据盘。

## 成本与未验证范围

同类 scalar CPU 发行样本的 A1 brief/system prompt 分别为 7,646 / 7,413 字节，合计 15,059 字节；单个 A2 为 18,171 / 6,986 字节，合计 25,157 字节。样本和来源见发行文件，不能按字节换算实际 token。

成本脚本的独立多源码 fixture 中，A1 brief 为 13,770 字符，每个 A2 为 23,237 字符，A1+三个 A2 brief 合计 83,481 字符。A2 的合并诊断每次读取 3 个已授权 context，一次返回，数组加载数为 0，未启动 preparer。源码/附件读取计数只覆盖脚本登记的原始 fixture 文件，缓存对象和运行时代码读取不计入该字节桶；逻辑文件大小不等于物理新增占用或模型输入用量。详见 `cpu_cost.json::io_scope`。

真实实验后应比较 A1+ΣA2 的原生 token、目标质量、critic 区分能力、候选实际使用和成功率。历史 A12 不重新标记为 A1，不只比较较小的 A1，也不以增加内轮数替代效果证据。
