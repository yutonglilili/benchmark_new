# 最新 Ours 三任务完整测试验收报告（2026-12-07）

三个任务已完成五外轮、独立验证、held-out、三分支合并及原进程/MPS清理。该结论是已运行范围的工程验收；物理任务成功率仍低，不表示方法效果改善或所有工具调用成功。全部改动仅本地，无推送、合并远程分支或重写旧成绩。

完整有效实验：`/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253`。北京时间 `2026-12-07T04:45:49+08:00` 至 `2026-12-07T10:48:45+08:00`，墙钟 **21776.221 秒（6小时2分56秒）**。使用HEAD `7a9273654305e519b9f8ce4ad370fc16851705ca` 的已修复工作树；469运行文件及95项CPU验收源码/测试文件最终SHA一致。task15/GPU4、task12/GPU3、task11/GPU6，各六真实worker；外轮5、内轮3、开发1–12、validation13–24、held-out25–48。原Fix来源、问题/候选规则、Q/Rebuffer、完整context→case采样、指标/fixture、冻结绑定和验证选择均保持。

|任务|W0|各外轮赢家开发成功数/12|独立验证|held-out|
|---|---:|---|---|---|
|task15 抓杯|2/12|2、2、3、3、3|初始1/12、冻结1/12；按原规则选择冻结程序|1/24（seed26）|
|task12 开门|2/12|2、2、2、2、2|0/12|4/24（seeds30、37、45、47）|
|task11 开抽屉|0/12|0、0、0、0、0|0/12|1/24（seed38）|

正式72条held-out共6成功、66失败，micro/macro均8.33%。抓杯并列验证选择记录于 `final/selection.json`，未按开发成绩直接跳过验证。两个原部分/取消实验保留在旧目录，不混入本报告，也不改其UNKNOWN、取消或拒收记录。

**实际根因修复与回归。** campaign仅在当前全局取消Event置位时传播InterruptedError，历史局部取消保留原interruption记录且不阻断健康任务；工作区唯一工具环境默认PYTHONDONTWRITEBYTECODE=1，避免普通导入写pyc后删除导致最终收据失配。原完整文件集/冻结/收据门禁未放宽，无补签、兼容层、新Agent阶段、科学默认策略、奖励数据库或新重试。当前清理新增删除文件为零。[独立最小代码差异](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/local_changes.patch)（112行）及[规范文档差异](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/canonical_document_diff.patch)保留；既有R1–R6和用户清理未回滚。

416 CPU回归全部通过：0失败/错误/跳过，unittest395.361秒、墙钟396.522秒。[原CPU结果](/data-training/lyt/outputs/ours_three_tasks_latest_o5_i3_6workers_20261207_024730/repairs/bytecode_environment/full_result.json)与[原完整日志](/data-training/lyt/outputs/ours_three_tasks_latest_o5_i3_6workers_20261207_024730/repairs/bytecode_environment/full.log)。前次413项墙钟392.256秒与本次用例数/负载不同，不据其差值声称性能收益。中性Bash回归在修复前产生pyc并失败，修复后连续导入保持同输出与文件集；新批76阶段全接受、0拒收、最终封存无pyc。

**机制验收。** 十五外轮各一次A12，25问题、31内轮、93新候选；十个多问题外轮的首内轮有实际native活跃区间重叠。每轮三唯一新版本、每问题最多三轮、固定epoch与完整case分母、每问题一Top1、READY早停均无违规。实际退出20 READY、3 MAX_ROUNDS、2 INSUFFICIENT_EVIDENCE；未把不可评当通过。十五开发矩阵768行=588鲜执行+180复用，另W0的36条形成624条开发物理执行；逐程序十二seed和任务成功优先选择均有效。[搜索证明](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/monitoring/all_fifteen_a12_and_problem_search_acceptance.json)、[矩阵证明](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/monitoring/all_fifteen_development_matrices_acceptance.json)。

744条原生记录逐条验证实际执行文件SHA=冻结代码SHA=执行记录SHA，程序/seed/phase/原oracle成绩一致，均trusted且无execution_error/UNKNOWN。开发624、validation48、held-out72，共432个MP4；原媒体、模型会话、事实和收据全保留。[逐执行表](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/all_trials.csv)、[代码与原生验收](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/native_execution_verification.json)。

工具级调用另计：task15/12/11分别286/75/887次raised，共1248；全部对应既有IK拒绝、终止运动保护、关节硬限位、原规划超时或不足/退化点云等显式路径，无未分类错误。这些可被策略处理，不等于框架中断，也不能按次数作失败因果归因。Agent内部173次is_error工具反馈与最终76次接受分开统计，不能把它们都称为框架bug。[全部原文和分类](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/final_public_call_errors.json)；SAM3/CGN/Molmo健康检查和revision原记录均保留。

**耗时与token。** 以下Agent活跃时长包含模型及其内部工具，跨并行阶段求和；不是任务墙钟或纯模型延迟。工具时长和也可能重叠。原生时长包含原定义的setup/执行/收尾，六worker并行，不能与墙钟直接相加。初始历史Fix模型费用不计入本次；原部分实验和本监控助手会话也不计入下表。

|角色|阶段|模型响应|输入token|输出token（含thinking）|活跃时长和/分|显式工具/错误|最大单响应输入|
|---|---:|---:|---:|---:|---:|---:|---:|
|A12|15|1738|117,405,326|1,865,190|183.05|1831/101|106561|
|A3|31|903|47,062,480|699,531|56.71|1038/25|104429|
|A4|15|1082|67,221,341|1,220,518|89.26|1140/33|144298|
|A5|15|356|23,436,258|247,417|22.68|371/14|124091|

按唯一规范§1.4原生单响应去重，共4079响应、76控制turn：输入255,125,405=命中237,441,152+未命中17,684,253；输出4,032,656内含thinking2,421,764，其他输出1,610,892；总259,158,061。thinking不重复加入总量。0冲突/隔离ID，76作业usage均reported；提供方价目、账单及独立HTTP覆盖计数未提供，4079响应未定价，不以零费用或完整账单保证替代未知。

|任务|阶段|原生条数|中位/秒|P95/秒|最大/秒|原生墙钟和/小时|
|---|---|---:|---:|---:|---:|---:|
|task_15|development|216|257.33|511.01|783.81|16.975|
|task_15|validation|24|215.58|269.05|270.27|1.424|
|task_15|heldout|24|215.39|324.14|326.59|1.555|
|task_12|development|192|226.96|299.59|666.55|12.576|
|task_12|validation|12|233.72|292.30|306.07|0.789|
|task_12|heldout|24|206.59|263.40|268.60|1.390|
|task_11|development|216|98.56|208.41|623.05|6.934|
|task_11|validation|12|185.03|255.00|278.80|0.650|
|task_11|heldout|24|176.08|232.48|237.07|1.216|

[4079条响应及native_file/line](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/model_responses.csv)、[76阶段](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/agent_stages.csv)、[十五外轮用量](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/outer_tokens.csv)、[角色统计](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/agent_roles.csv)、[各任务用量](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/task_tokens.csv)。read_file仅指显式工具次数，不包括Bash内读文件；本表没有从响应数推断重复阅读或无效探索。原始JSONL可进一步离线分析。

**进程与资源。** 11,538份原始ProcessJobs请求指纹/job_id/stop_scope及停止证明有效，23,130个记录身份无同身份存活，缺失终态/inspection error均0；三个MPS daemon作业停止、owner释放，原cleanup.stopped=true，无quarantine，三个观测server PID均实际不存在。控制器和观测器自然退出；三任务私有分支无冲突合并到 `740a5a7bfbb59780c217ef3f5f4c275e76c9775e89b085b42560c8033f08790b`。[全部原停止证明核对](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/monitoring/final_original_owner_and_stop_proof.json)、[MPS owner](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/monitoring/final_mps_owner_proof.json)、[server PID核对](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/monitoring/final_mps_observed_server_absence.json)。

资源1888样本，GPU查询缺测21、进程查询缺测8，原观测器异常产生282.114秒缺口，未插值。所选GPU观测显存峰值为3=61235MiB、4=57815MiB、6=63074MiB（均含外部工作负载）；不是无遗漏绝对峰值。最低MemAvailable约513.1GiB，CPU/内存PSI有波动；没有本实验OOM/限额事件，但等待原因和耗时影响未完全定位，不能仅据有限样本保证没有任何泄漏。[资源汇总与限制](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/resource_summary.json)，全部原始样本仍在monitoring/。

**范围与未解决问题。** 物理效果低，没有同工作量/同资源条件的严格前后对照，不能宣称架构优化带来确定token/时长或成功率收益。三问题外轮、开发全成功外轮早停及600秒收尾失败后的两次恢复在新批没有触发，只能引用相关CPU覆盖，不能冒称本次GPU触发验收。仍有上述资源观测缺口和PSI原因未定；本次不能保证未来Agent不犯错或所有新任务无错误。原方法、权限、冻结、case及历史证据未变；项目outputs没有新增实验输出。完整文件索引与机器可检验结论见[acceptance.json](/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis/acceptance.json)。
