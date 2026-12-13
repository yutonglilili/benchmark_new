> 后续真实模型接入与测试已移至相邻 `Ours_Scripted_Stages_Experiment_20261212/`；本目录保留最初CPU原型记录，不把原型回放当成模型降耗实验。

# Ours：脚本编排与低往返阶段原型（2026-12-12）

这轮已完成实测归因、实际 ASPIRE 对照、可运行的读取/交付适配层及 CPU 回放。**尚未接入正式阶段模型循环，也未得到新的模型 token 降幅。** 没有启动模型或机器人实验。

全部记录位于：

```text
/home/lyt/benchmark_new/My_Project/Ours_Scripted_Stage_Design_20261212/
```

## 64K 为什么更贵

固定 S0 代码、同一 Task12 A2 输入，各配置一次：

| 容量 / 压缩阈值 | 总 token | 平均单次输入 | 模型响应数（含压缩） | 压缩次数 |
|---|---:|---:|---:|---:|
| 128K / 104857 | 10,124,770 | 66,377 | 150 | 4 |
| 128K / 49152 | 10,929,713 | 40,346 | 265 | 28 |
| 64K / 49152 | 12,719,335 | 39,877 | 312 | 32 |

64K 的单次输入下降 39.92%，响应数增加 108%，总 token 增加 25.63%。压缩本身从 325,419 增至 1,569,087 token，增加的压缩费用占总增量约 47.9%；其余增量来自普通业务请求。首次写实现前的响应从 34 次变成 185 次。128K 只降低压缩阈值也变贵，说明这次问题涉及压缩策略与阶段工作流程，不能得出“64K 本身必然更贵”的结论。

这里统计的是 provider 的 input + output，包括重复输入、缓存命中输入、压缩和失败。金额应另按缓存价格计算。公开调用可以说明模型在哪些工作环节反复花费，不能证明内部“忘记了什么”或恢复模型的私有思考。各臂只有一次，这些是描述性结果。

32K 的旧探索没有完成，不能当作省 token 的成功实验。相关收据摘录在 `analysis/`。

## 这轮实际做成了什么

- 新增 `policies/ours/tool_pool/scripted_stage.py`：模型一次请求多个登记资料；Host 复用原 Reader 的授权、哈希及业务读取，再直接取完整结果，绕过仅用于显示的分页。原始单位、schema、枚举和证据值不截断；重复内容只展示一次，来源留在审计记录。
- 模型输出业务对象及代码内容，由 Host 编译成原 A2 六文件或 A3 三候选目录。模型不指定写入路径。评分方向和聚合方式这两个固定值由 Host 补齐；阈值、量纲、缺值语义、测量及预期不自动补写。
- 支持 A2 的 target/preparer 设计批次，供后续脚本接管 prepare → critic → self_test。当前适配层只落盘和静态检查，不伪造 prepared/self_test/acceptance 收据；`accepted` 始终为 false。
- 新尝试目录原子发布，拒绝覆盖、间接目录、非法字段、缺字段及错误样例绑定；写失败不留下半份交付。

验证结果：

| 检查 | 结果 | 能说明什么 |
|---|---|---|
| 适配层 CPU 回归 | 17/17 | 批量读取、边界、完整性、固定字段恢复、原子写入及角色绑定 |
| S5 A2 两次、A3 一次交付回放 | 3/3 等价 | Python 字节一致，JSON 值一致，文件集合一致 |
| 缺少 direction/aggregation 的两份 A2 回放 | 2/2 恢复为原交付 | 这类固定字段错误可由脚本消除，无需问模型 |
| 重新落盘的 S5 r1 A2 critic 独立探针 | 23/23 | 传输/落盘没有破坏这些已知功能；通过原隔离 worker 执行 |

回放使用历史模型答案，**不是新模型生成**。等价回放也保留历史缺陷：S5 r2 的可测半径 null 漏洞、S5 r1 第二候选的单位/原因问题，不能因文件回放通过便说它们消失了；既有修复在上一轮 `code_repairs/` 中。本轮未重跑 A3 评分。

输入装配示例把完整问题、证据映射、坐标定义、参考能力、设计指南、相关完整工具合同及六个消费者函数一次给出：选中内容 76,447 bytes，示例请求 79,947 bytes；原 brief 为 82,849 bytes。资料选择不同，原 brief/新请求也都不是完整 provider 输入，**不能把字节差当作 token 节省或信息等价证明**。这首先验证“一次给齐有关资料”的可行性。

## ASPIRE 的实际对照

核对的是预算台账选中的 Task12 ASPIRE Evo 历史运行。第一轮实际有 read_file 16、glob_files 3、bash 55、write_file 3、edit_file 2 次。因此，ASPIRE 也让 Agent 查资料、执行命令和写文件；“权限更少、一次输出完成”并不符合这份记录。

可借鉴的是脚本推进业务阶段：组装 baseline/parents/评测反馈 → Agent 输出候选 → Host 冻结、调度评测、筛选、组织下一轮。Ours 应把协议、分页、目录、固定字段和验收流程进一步收进 Host。物理写文件本来也是工具完成；真正要省的是模型管理这些步骤的决策和往返，代码内容本身仍需要生成。

## 文件入口

```text
README.md                         本文件：结果与限制
DESIGN_AND_NEXT_EXPERIMENT.md       精简职责、接入步骤及下一轮对照设计
analysis/                         历史上下文/调用计量、ASPIRE 实际工具统计及来源哈希
replay/input/                     批量读取请求、装配后的输入和审计
replay/payloads/                  作为回放输入的历史业务对象
replay/deliveries/                脚本重新落盘的 A2/A3 交付
replay/fixed_field_recovery/       固定字段自动补齐后的交付
replay/validation/                等价对比、23 个独立探针和隔离 worker 记录
validation/                      17 项 CPU 回归日志、最终文件大小/哈希审计
source/                          本轮适配层、回放脚本和测试快照
replay_attempt_01..03/failure.json 离线回放脚本调试失败与修复，不是模型实验
```

三个离线调试失败分别是 case_ref 与 case_id/重复批次的绑定混用、把 Host 追加的身份字段当作原提交字段、把隔离 worker 工作目录放在不支持的位置。都已修复；失败记录保留。CPU worker 临时执行位于其要求的 `/data-training/lyt/outputs/`，复核记录已复制回本目录。

复现实验时使用新的输出目录，避免覆盖历史记录：

```bash
cd /home/lyt/benchmark_new/My_Project
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests -p test_scripted_stage.py -v
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B scripts/ours/experiments/scripted_stage_replay.py --output /home/lyt/benchmark_new/My_Project/Ours_Scripted_Stage_Design_20261212/replay_new
```

当前真实限制：正式 `Stages.run` 仍使用原流程。新适配层尚未连接模型传输、完整短业务格式说明、prepare/self_test 自动推进及可信收据绑定。下一步必须在新的阶段实验路径接好并验证，再测 token。当前没有依据宣布达到 ASPIRE 的 2–3 倍，也没有放行完整任务测试。
