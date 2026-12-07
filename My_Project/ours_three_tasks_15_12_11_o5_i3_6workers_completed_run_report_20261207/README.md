# Ours 三任务完整实验记录（2026-12-07）

针对44/72与6/72的最终代码、失败原因、随机性和模型响应机制，新增 **[深入诊断](analysis/program_and_variance_diagnosis_20261207/DIAGNOSIS.md)**。含六程序冻结包、源码差异、实际抓取参数、492条执行审计及原生工具操作明细；没有新发模型/GPU实验。

新增逐Agent／逐问题内轮／耗时／成功率与旧Ours、ASPIRE横向分析：**[完整分析](analysis/comparison_20261207/ANALYSIS.md)**；**[15张表Excel](analysis/comparison_20261207/three_methods_detailed_comparison.xlsx)**。包含本次76阶段、25问题/31内轮、旧Ours128阶段、ASPIRE按任务绑定的Evo及独立收尾，均已按原生收据复核。

本文件夹对应已完成的最新 Ours 三任务实验，和先前部分/取消批次分开统计。完整报告见 [REPORT.md](REPORT.md)，机器汇总见 [summary.json](summary.json)。本次仅整理记录，没有启动新实验或改写历史成绩。

|任务|GPU / worker|W0|第1–5外轮赢家 /12|独立 validation|held-out|
|---|---|---:|---|---|---:|
|task15 抓杯|GPU4 / 6|2/12|2、2、3、3、3|初始1/12；冻结1/12，按原并列规则选择冻结程序|1/24（4.17%）|
|task12 开门|GPU3 / 6|2/12|2、2、2、2、2|0/12，初始/冻结为同一程序，只实际评一次|4/24（16.67%）|
|task11 开抽屉|GPU6 / 6|0/12|0、0、0、0、0|0/12，初始/冻结为同一程序，只实际评一次|1/24（4.17%）|

总 held-out **6/72（8.33%）**。北京时间04:45:49–10:48:45，运行墙钟6小时2分56秒。三个任务各最多5外轮/3内轮、每问题每内轮3新候选；多个问题实际并行。76个Agent阶段全部接受；744条可信真实执行（开发624、validation48、held-out72）；416项CPU测试通过。工程链路与退出清理验收完成，物理成功率仍低，没有受控前后性能收益结论。

模型4079次响应：输入255,125,405，输出4,032,656（内含reasoning），合计259,158,061 token。计数遵循[唯一规范§1.4](../OURS_IMPLEMENTATION_PLAN_new.md#token-cost)；没有价目/账单，费用未知。各阶段活跃时长和包含内部工具与并行，不是纯模型耗时或任务墙钟。

|资料|入口/用途|
|---|---|
|完整报告、限制、修复及验收|[REPORT.md](REPORT.md)|
|任务成绩/选定程序|[task_results.csv](analysis/task_results.csv)|
|15外轮成绩、问题数、候选数及token|[outer_results.csv](analysis/outer_results.csv)、[outer_tokens.csv](analysis/outer_tokens.csv)|
|76阶段、4角色、3任务模型用量及工具次数|[agent_stages.csv](analysis/agent_stages.csv)、[agent_roles.csv](analysis/agent_roles.csv)、[task_tokens.csv](analysis/task_tokens.csv)|
|4079次模型响应|[model_responses.csv](analysis/model_responses.csv)，保留native_file/line|
|744条实际执行及9类任务/phase耗时|[all_trials.csv](analysis/all_trials.csv)、[phase_execution_times.csv](analysis/phase_execution_times.csv)|
|64行逐外轮程序集成绩|[development_program_scores.csv](analysis/development_program_scores.csv)，复用/新执行分列|
|实际源代码/规范差异和删除清单|[local_changes.patch](analysis/local_changes.patch)、[canonical_document_diff.patch](analysis/canonical_document_diff.patch)、[deleted_files.json](analysis/deleted_files.json)|
|配置、HEAD、启动工作树与运行身份|[configuration/](configuration/)|
|CPU原日志及结果|[evidence/cpu/](evidence/cpu/)|
|工程/科学机制和进程/MPS停止证明|[evidence/monitoring/](evidence/monitoring/)|
|官方结果、每外轮收据、case索引和冻结选择|[results/](results/)|
|原生会话、程序及交付档案|[archives/](archives/)，见下面的说明|
|原始资源观测|[resources.jsonl.gz](evidence/monitoring/resources.jsonl.gz)，解压后为原始字节|
|资源汇总和缺测限制|[resource_summary.json](analysis/resource_summary.json)|
|原始位置、SHA及包校验|[source_index.json](source_index.json)、[indexes/](indexes/)、[package_manifest.json](package_manifest.json)、[SHA256SUMS](SHA256SUMS)|

## 离线分析档案

- `archives/codex_native_sessions.tar.gz`：76份原生Codex JSONL，能够进一步分析具体命令、读取行为和工具返回；[会话索引](indexes/native_sessions_index.csv)将model_responses.csv中的原路径映射到归档成员。本报告的响应计数本身不证明重复阅读或无效探索。
- `archives/native_trial_records.tar.gz`：744组原始record/monitor/trace/native-response/dispatch，以及实际executed_code；[执行索引](indexes/native_trials_index.csv)提供对应关系。保留原工具错误和任务失败，不将returned或output_quality解释为物理成功。
- `archives/program_bundles.tar.gz`：52个冻结开发程序的code/registry/bundle和已有package；[程序索引](indexes/programs_index.csv)区分task及版本。
- `archives/agent_deliveries_and_metadata.tar.gz`：76阶段的最终封存交付、原提示、验收/冻结/预算收据和模型response元数据；没有复制完整Agent工作区或请求环境。

所有tar成员相对原 `execution/`；[archive_members.csv](indexes/archive_members.csv)记录每项原路径、成员路径、长度、SHA256。需要展开时请使用数据盘上的新分析目录，不要覆盖仓库工作树或原实验。归档全部重新读取核对成员字节，没有增加修改用临时脚本。

原完整实验：
`/data-training/lyt/outputs/ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253`

432个MP4、图像/点云、完整context材料、模型和simulator缓存继续保存在原数据盘路径；[video_sources.csv](indexes/video_sources.csv)列出视频身份和SHA。本包是分析副本，不是独立可重放环境，未复制所有大载荷。之前中断批次只作为根因修复证据引用，不混入本轮成绩/token。

## 解释边界

三问题外轮、开发全成功早停、收尾失败重试在本批未触发。GPU观测存在21次查询缺测、8次进程查询缺测和282.114秒缺口；峰值含外部负载，不是完整无遗漏峰值。CPU/内存PSI波动的原因及其耗时影响未完全定位。173次Agent工具错误和1248次机器人接口raised另表保留，不能把最终交付接受解释成全部工具无错误。没有价目/账单、受控前后性能对照或未来新任务无错误保证。Q/Rebuffer、context→case、原分母/seed、fixture、正式评分、Top1/READY、validation/held-out、权限和冻结机制未改。
