# Ours 正式版

本版采用 `ours-tool-pool-v11-score-ready` 协议和 `scripted_v1` 工作流。单技能 24 任务四路并行请使用 [ours24_scripted_4x4.yaml](../../configs/benchmark/ours24_scripted_4x4.yaml)，三路并行使用 [ours_scripted.yaml](../../configs/benchmark/ours_scripted.yaml)。省略配置会加载兼容旧实验的 `ours_default.yaml`，其工作流为 `files`。复现实验时请核对协议、工作流、任务顺序、批宽和[批末合并规则](operations.md#单技能-24-任务的并行实验)。

| 使用目的 | 阅读入口 |
|---|---|
| 首次运行、配置 GPU、恢复、查找失败记录 | [运行与排障](operations.md) |
| 比较分数、核对用量、解释缺失 | [结果与计量](accounting.md) |
| 理解公共环境、种子和成功判定 | [评测流程](../benchmark/BENCHMARK_WORKFLOW.md) · [任务标准](../benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md) |
| 修改 Agent 或 Host | 下文的阶段表、[实际提示词](../../policies/ours/tool_pool/prompts/scripted/)和[阶段接口](../../policies/ours/tool_pool/scripted_workflow.py) |
| 查阅旧版设计与验收 | [历史索引](../archive/ours/README.md) |

## 从 Fix 到最终程序

Ours 导入已完成并冻结的 ASPIRE Fix 代码和依赖，在当前环境重新执行开发集，生成 `wave_00.json`。历史成绩只用于溯源。开发程序可调用公开 API 和授权的工具，不能直接读取仿真内部状态。开发期的特权参考只供授权评价使用，验证集和留出集均不参与工具设计、候选筛选或工具池维护。

每个任务最多运行配置指定的外轮数。每外轮先做一次 A1。同轮不同问题可并行，每个问题内部按 A2 → A3 顺序执行。汇合后由 A4 编写程序，Host 在开发集上运行，再由 A5 维护工具池。基线或外轮选中的程序在完整开发集上全成功时可提前结束开发。

| 阶段 | Agent 的决定与交付 | Host 的工作 |
|---|---|---|
| [A1 问题发现](../../policies/ours/tool_pool/prompts/scripted/A1.md) | 从真实执行中定位影响决策的偏差，提出 0–3 个能力问题和集成建议。零问题时给出具体集成建议 | 分配问题编号，校验结构和证据引用 |
| [A2 评价设计](../../policies/ours/tool_pool/prompts/scripted/A2.md) | 先交 `design`，定义输入提取和目标。查看实际覆盖后交 `critic`，给出独立评价、阈值和 1–5 个自测样例 | 提取真实案例，执行隔离自测，核验回执并冻结评价版本 |
| [A3 工具候选](../../policies/ours/tool_pool/prompts/scripted/A3.md) | 每内轮交 3 个不同实现和说明卡，入口为 `run(inputs)`。后续内轮使用同一评价下的正式反馈 | 按冻结的案例、接口和评分规则评测，保留精确分数与覆盖数据，每问题最多交接 1 个合格候选 |
| [A4 程序集成](../../policies/ours/tool_pool/prompts/scripted/A4.md) | 交 1–5 个完整程序，入口为 `run_task(public, tools)`。声明全部可能使用的生成工具别名。公开 API 通过 `public` 调用 | 写入策略、依赖清单和辅助模块，检查导入和构建，按开发集矩阵评测可用程序 |
| [A5 工具池维护](../../policies/ours/tool_pool/prompts/scripted/A5.md) | 根据真实使用、效果、覆盖及局限提出增删、替换、注释和分组 | 校验并提交事务。新增和替换目标只能取自当轮提供的候选，公开 API 锁定，旧版仍可供冻结程序解析 |

## 读取、交付与评价

脚本化阶段只向模型提供 `stage_read` 和 `stage_deliver`。前者批量读取已授权的记录、接口、源码或样例，后者接收结构化内容。Host 负责文件、编号、检查和回执。A4 可用 `source` 分块上传源码，也可引用已签发的文件并按顺序做唯一字面替换，最后仍须 `complete` 提交完整集合。其余阶段除 A2 外均直接 `complete`。写入成功、通过阶段验收、策略执行成功和任务达成是四个不同事件。

读执行记录时，先看概况和分母，再按执行、调用和工具版本定位片段，必要时才取原始大值。一个片段可能与其他片段包含相同调用，按调用身份去重。追踪工具输出、消费分支、实际动作和后续观测，区分以下证据。

- 离线质量判断候选在已准备输入上的表现。有唯一答案时可用 `expected_code` 和 `comparison`，非唯一答案或需要部分得分时用 `critic_code`。
- 运行效果依赖实际调用及对应动作窗口。未调用表示未测试，`not_requested` 表示未要求效果检查，`unknown` 和 `checker_error` 都不能推出成功或功能失败。
- 整任务结果由环境判定。一次工具达到 READY 不保证 A4 使用了它，也不保证任务成功。

### 内轮停止与交接

A2 在验收前可以修正实现。验收后 A3 不回传候选给 A2 改题或改分。若正式评分确认 critic 无效，记录 `critic_failed.json` 并关闭该问题。其他问题可继续。读取历史修复回执的兼容代码不会授权新任务重开 A2。

[候选判定](../../policies/ours/tool_pool/validation.py)要求案例齐全、至少一个质量案例、无错误、全部硬合同通过、质量案例均得分且预期拒绝正确。质量分只对共同的 `quality` 集计算。[聚合规则](../../policies/ours/tool_pool/scoring_core.py)先在每个 seed 内取平均，再对有质量案例的 seed 等权平均。按精确分数降序选取，同分优先保留原冠军，再按版本标识排序。

| 停止原因 | 含义 |
|---|---|
| `READY` | 候选满足上述条件、达到冻结阈值，且计划内无不可评分案例 |
| `INSUFFICIENT_EVIDENCE` | 达到阈值但仍有 `unscorable` 案例，提前停止 |
| `MAX_ROUNDS` | 已用完内轮，未满足前两项 |

三种退出都可能交接可排名的第一名。没有可排名候选时交接为空。若 A1 提出了问题但所有问题都没有候选，控制器记录 `PROBLEM_OPTIMIZATION_FAILED`，保留原池和程序并进入下一外轮。若 A1 提出零个问题，A4 可以直接做集成改进。

## 修改时从哪里读代码

以下模块位于 [tool_pool](../../policies/ours/tool_pool/)，任务间调度见 [campaign.py](../../policies/ours/campaign.py)。

| 修改范围 | 主要模块 |
|---|---|
| 外轮、并行问题、程序选优 | `controller.py`、`search.py`、`records.py` |
| 已授权材料、工作包与读接口 | `views.py`、`stage_evidence.py`、`rebuffer.py`、`packet_reader.py` |
| 交付与接续 | `agent.py`、`scripted_workflow.py`、`scripted_stage.py`、`delivery.py` |
| 准备、自测、评分、实际效果 | `preparation.py`、`trusted_checks.py`、`self_test.py`、`validation.py`、`scoring_core.py`、`effects.py` |
| 程序构建、机器人执行、池事务、最终评价 | `builder.py`、`native.py`、`pool.py`、`batch.py`、`services.py` |

运行提示词也参与源码身份校验。解释性文档放在本目录，避免改变运行指纹。修改评分、交付或恢复逻辑后，按[运行与排障](operations.md)执行对应回归。
