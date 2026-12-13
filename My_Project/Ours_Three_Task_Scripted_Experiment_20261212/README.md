# 任务11/12/15完整实验（2026-12-12）

本轮已授权启动真实机器人实验。三个任务并行，每任务4 workers、最多5外轮和3内轮；任务11/12/15初始GPU为7/1/6。启用scripted_v1、128K上下文、104857压缩阈值，模型与ASPIRE Fix源沿用此前实验。

配置及PID：configuration/process.json、configuration/benchmark.yaml。
实时状态：monitor/status.json，每30秒刷新；monitor/history.jsonl保留简要轨迹。
控制器日志：monitor/controller_001.log；后续续测使用递增编号。

原始执行位置：
```text
/data-training/lyt/outputs/ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution
```

代码问题须诊断后修复，保留历史记录与已完成执行；使用本目录launch.py --resume续测原execution，不新建全量重跑。启动脚本拒绝对活着的controller重复启动。GPU重分配也通过原有resume机制留审计。监控脚本只记录状态，不擅自重试失败或改分数。

本目录保存公开配置、状态、问题修复和最终统计，单文件小于100MB；不复制私有模型转录。真实执行的大体积媒体保留原始输出目录。

## 按任务组织的实验记录

`collect_records.py` 可重复执行，增量来源为原运行已落盘的执行回执和阶段终态，不触发实验重跑。

- `results/progress.json`：当前完成数量；跨程序/重试的累计数不能当作最终成功率。
- `results/task_XX/execution_index.json`：执行键、种子、程序版本、终态和耗时索引。
- `results/task_XX/executions/`：按执行键和尝试编号保存公开执行回执、执行完整性检查与原始证据路径。
- `results/task_XX/stage_index.json`：阶段验收及用量索引。
- `results/task_XX/stages/`：已结束阶段的 terminal、acceptance、delivery、budget 和 usage；usage 仅提取计量字段，不复制模型转录。

输入 token 加输出 token 为总 token，thinking_tokens 是输出中的子项，不重复加总。完整实验结束前，阶段用量与基线结果均为过程数据。

## 续测修复进展

原 execution 已在 controller_003 下继续运行。修复了策略异常反馈缺失，以及暂停后已取消的模型阶段无法恢复的问题；通过原会话续接，未重跑第一外轮。修复及 162 项测试证据见 repairs/policy_feedback_runtime/。已验证 228 个先前完成或已签发文件的哈希保持不变。

新执行的 policy_terminal.json 已开始落盘并绑定 trace 哈希；归档在 results/task_XX/executions/ 下，同时记录 integrity_verified。新失败的异常详情及后续阶段消费仍待实际验证。任务12第一外轮生成策略的 local_class 缺少静态方法声明，历史失败保留；第二外轮 program_01 已包含修正，其他候选仍需观察。

监控 resident_workers 统计已建立的不同 worker 槽位，不累计重启代数，也不代表实时存活进程数。

修复后的 benchmark public_runtime_hash 改变，因此第二外轮对上一轮最佳程序使用新的物理缓存键执行比较；这不是重跑已完成整轮。旧结果继续保留，新增基准执行计入成本。逐种子缓存键差异见 repairs/policy_feedback_runtime/runtime_cache_identity_audit.json。

运行验证补充：任务12第二外轮维护阶段的实际 stage_context.json 已包含 6 条抽样策略异常诊断（KeyError: tang），以及历史程序的静态方法参数提示。异常收集、完整性绑定、实际阶段输入传递已贯通；证据见 repairs/policy_feedback_runtime/downstream_feedback_runtime_verification.json。第二外轮 program_01 开发集 2/12，旧最佳本轮 1/12，其他候选各 0/12，选中 program_01；尚非最终评测。

## 汇总入口

- results/rounds_and_usage.json：各轮候选成绩、选中程序、按阶段累计已知 token。用量不完整的记录单独列出，已知部分仍计入；运行中调用尚未计入。
- results/incumbent_repeatability.json：同一旧最佳程序跨运行时重复执行的逐种子变化；任务11为3/12到3/12，任务12为2/12到1/12，任务15为4/12到1/12。不能归因于单一因素，也不能据此宣称稳定改进。
- monitor/progress_checkpoint.json：最近监控检查点和文件大小审计，任务尚未全部结束。

执行 collect_records.py 后运行 summarize_progress.py 可刷新汇总。

任务12第三外轮生成的4个候选均已加入 band_get 安全读取，避免记忆字典缺 tang 字段的直接索引异常。36项辅助函数边界检查及编译通过，证据见 repairs/policy_feedback_runtime/task12_outer03_generated_fix_verification.json；完整机器人效果仍以实际矩阵为准。monitor/status.json 的 active_stages 记录已签发但尚无验收文件的准确路径；列表为空不等于任务完成，可能处于机器人测试或阶段切换。

ASPIRE 对比基线见 results/aspire_baseline.json，由 collect_aspire_baseline.py 从同源运行的任务级 Fix/Evo 逐 turn 回执提取计量字段，不复制模型文本、不重复累加 native 子调用。历史 held-out 成绩同时保留。rounds_and_usage.json 提供本轮新增成本/Evo，以及计入共同 Fix 起点成本后的全流程比值；尚在运行且部分用量未知时均不是最终达标结论。

任务12第三外轮实际验证：4个新候选各执行12个种子，共48次，策略执行失败及Python异常均为0；任务成功数依次1、1、0、0，未超过旧最佳2/12，因此仍选旧最佳。策略异常消除不等于任务性能提高，细节见 task12_outer03_generated_fix_verification.json 的 actual_robot_verification。

第三外轮矩阵全部完成后的开发集选优：任务11保留旧最佳3/12（新候选1、0、1、0、1/12）；任务12保留旧最佳2/12；任务15选择新program_01为3/12，与旧最佳同成功数，其他候选各1/12。仍待后续外轮及最终独立评测。监控已移除无用全目录统计，实测快照约2.9秒，见 monitor/monitor_refresh_verification.json。
