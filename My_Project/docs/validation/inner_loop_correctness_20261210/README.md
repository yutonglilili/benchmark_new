# 12/10 内循环有效性与跨阶段一致性验收

2026-12-10 清理说明：历次修改新增的开发自测脚本已按用户要求移除。本文命令和方法名保留当时验收记录，相关日志及实验结果未改写；旧命令不再作为当前运行入口。

实施输入：`Ours_Inner_Loop_Correctness_Codex_Spec_20261210.md`。基线 HEAD 为 `6671de28a8e957e51392ab20769076b54d7c4d57`，在工作树上修改；完整环境与修改状态见 [environment.json](environment.json)。唯一长期实现规范已同步到 `OURS_IMPLEMENTATION_PLAN_new.md` §2.8。

## 四条修改链

1. `ours_public_api.public_context` 成为在线、preparer、公开 case、Reader 与记录包共用的纯投影。Scope 原 ID 绑定与 Host 原始 context/index 保留；seal→reload 后按原 capture_id 找回 anchor，checker 的业务上下文保持净化。公开 schema 升为 `ours-public-execution-v4-public-context`，抽样身份不改。保留帧选择器的参考绑定由正式/published 路径共用，来自原 anchor 的 after sample；不读取当前 sensor，不覆盖已有时间冲突。
2. A12 指引明确 READY 是局部功能完成，核心功能条件进入现有 gates；合法、可用、排名和实际动作效果分开。未修改停止器、评分聚合、量化、候选数或程序/终局选择规则。
3. 新 classification 布尔标记 `prepare_from_context` 接通真实隔离 preparer→精确独立提取答案→classify。新交付要求独立 quality 链路，声明业务 rejection 时还需独立 rejection 链路。过滤已声明可提取输入明确记 `preparer_filtered_declared_case`，其他错误保留原响应；合成夹具不加入正式 case 分母。准备 summary 先于大 preview。
4. `paired_output_quality_fixtures` 只构造两种现有记录，分别使用调用者独立答案、深复制、完整离线与授权在线 reference 子集。声明 output_quality checker 缺少实际执行的独立夹具时自测失败；不机械要求子目标 pass、整体 READY 和真实动作成功等价。A3 U_ref、A4 消费与 A5 原 notes 说明同步。

`agent.py`、`sandbox.py`、Builder 原分发/身份路径已经覆盖 `ours_public_api.py`；保持原机制，没有新建缓存、发布平台或审批阶段。旧 trace/index/snapshot/冻结运行及历史归档未改写。

## CPU 命令与日志

项目 Python：`/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`。工作目录为 My_Project，设置 `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`，使用 `-B`。

定向命令（含规范十三模块、新回归及受影响 gate 夹具）：

```bash
PYTHONPATH=scripts/ours/tests OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest \
  test_public_authoring test_a12_critic_self_test test_a12_demand_protocol \
  test_context_bindings test_reference_boundaries test_effect_intervals test_interface_review \
  test_execution_packages test_three_level_records test_problem_evolution \
  test_runtime_ownership test_resident_protocol test_capture_budget_resume \
  test_inner_loop_correctness \
  test_v6_followup.Followup.test_t13_declared_gate_acceptance_includes_boundary_and_missing_hard_negative
```

[最终定向日志](targeted_cpu_final.log)：307 项通过，330.340 秒。随后新增的两个专项用例在 [effect_display_final.log](effect_display_final.log) 通过，0.602 秒。41 个规范用例到实际测试方法的对应关系见 [case_matrix.csv](case_matrix.csv)。全量发现路径包含这些专项用例。

全量命令：

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests
git diff --check
```

[最终全量日志](full_cpu.log)：575 项全部通过，531.805 秒，无失败、错误或跳过；[acceptance.json](acceptance.json) 保存结论。额外 JSON 整数合同边界在 [exact_contract_edge.log](exact_contract_edge.log) 通过（1 项，4.224 秒）；仅补充测试对积分浮点的独立答案，生产代码未再变动。日志中的预期中断、假 MPS 控制器失败及 NumPy 格式警告须结合 unittest 最终汇总解释。

开发中间失败日志保留，未列作通过：最初旧夹具缺少新必需覆盖；新夹具调试中修正了 codec 解码、context-index 重载和材料路径；首轮 306 项定向检查仅剩旧测试硬编码 JSON 行号失败，改为按实际夹具长度核对后重跑通过。首次全量 575 项还发现旧夹具编辑器误改新增记录类型，以及 critic 指南重复说明超过原 12000 字节检查；修正夹具与压缩重复文字后，7 项专项通过（full_failure_regressions_verified.log），重新全量通过。没有跳过失败项、放宽原大小检查或降低生产验收条件。

## 证据范围与后续实验

CPU 验证实际调用生产函数、Reader/准备/搜索/封存路径和 OS 隔离的 preparer/critic/tool worker。模型提供者、机器人环境、部分 collector/reference/action 采用测试中明确的替身。反例证明框架能拒绝所提供的坏 critic，不表示 Host 会自动发现任意科学缺陷，也不预承诺任务成功率提升。

实现/CPU 验收期间未调用真实模型、未运行仿真。用户随后明确授权在 CPU 全部通过后，直接启动 task_11/task_12/task_15 新实验；这项授权替代初始任务的默认仅 CPU 范围。新实验沿用每任务 4 workers、最多 5 外轮/每问题 3 内轮、原 seed、模型与评测标准；同任务同外轮多问题由原 ThreadPoolExecutor 并行搜索。启动与监控记录保存在新的运行目录，不重判历史结果。

## 已授权真实实验最终结果

有效运行 `ours_three_tasks_inner_correctness_o5_i3_w4_r2_20261210_042830` 于 2026-12-10 04:28–10:45 完成，三个任务均执行 5 外轮。GPU 分配为 task_15→1、task_12→5、task_11→6/7，每任务合计 4 workers。

| 任务 | 验证初始方案 | 验证进化方案 | 最终留出集 |
|---|---:|---:|---:|
| task_11 | 3/12 | 9/12 | 13/24（54.2%） |
| task_12 | 0/12 | 1/12 | 5/24（20.8%） |
| task_15 | 2/12 | 3/12 | 3/24（12.5%） |

留出集合计 **21/72（29.2%）**。共 816 次真实执行，5 次开发候选超过原定 300 秒策略时限；正式验证与留出无执行级错误。144 次正式评测均无私有事实索引；36 个阶段 worker、控制器及监控进程全部退出，批次合并无冲突。748 次资源采样最大间隔 30.7 秒，本轮未发现服务读取超时、OOM 或新增框架 bug。生产代码及新增回归测试与启动快照一致。

有效运行 Agent 原生 token 为 **123,683,504**（含缓存输入，47 个结束阶段、1946 条唯一响应收据）；此前中断尝试另有至少 **39,716,163**，与有效运行结果分列。实际只有 task_12/task_15 各 1 个问题，均首内轮 READY、各生成 3 个候选工具版本；同外轮多问题并行由生产实现与 CPU 回归覆盖，本次真实运行未触发该场景。

新工具在开发及最终评测均实际被调用，但不能由调用或局部质量通过推出任务成功或因果收益。冻结目标的充分性仍有限制：task_12 是精确指位移分类，task_15 的部分偏移/方向误差仅参与排名。未改写冻结目标或增加旧/新决策干预实验。

详细结果、逐阶段 token、失败分类与实际工具调用证据见[本轮实验汇总](/data-training/lyt/outputs/ours_three_tasks_inner_correctness_o5_i3_w4_r2_20261210_042830/monitoring/EXPERIMENT_SUMMARY.md)及[结构化数据](/data-training/lyt/outputs/ours_three_tasks_inner_correctness_o5_i3_w4_r2_20261210_042830/monitoring/final_experiment_summary.json)。这里只保存小体积说明；原始模型日志、仿真记录和大文件保留在输出目录。
