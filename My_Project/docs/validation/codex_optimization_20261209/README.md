> 此处的“当前”及版本引用对应当时验收。现行说明见 [Ours 正式版](../../ours/README.md)。

# 12/09 优化实施与 CPU 验收

实施输入：`Ours_20261209_Codex_Optimization_Spec.md`（历史文件已移出工作树）。长期实现说明已合并至 [OURS_IMPLEMENTATION_PLAN_new.md §2.7](../../archive/ours/OURS_IMPLEMENTATION_PLAN_new.md#27-1209-证据对齐与可选组合输入)。

实际测试命令、解释器、最终计数和完整修改文件清单见 [acceptance.json](acceptance.json)，最终全量输出见 [full_cpu_tests.log](full_cpu_tests.log)。最终计数只记录对交付代码完成的一次全量运行，不累计中间调试次数。

## 已接入生产路径的变化

| 变化 | 主要实现 |
| --- | --- |
| 按实际执行程序统计调用，保持完整 cohort 分母，区分 fresh / reused / 不在最新 cohort；独立摘要版本不改变采样 | `rebuffer.py::record_statistics/record_summary/get_packet` |
| 根据已发布样本挂载真实业务源码，保留 incumbent 和任意历史源码的权限边界 | `services.py::TaskServices.packet/mount_current_program`、`views.py::task_packet`、`packet_reader.py::Reader.source` |
| 首屏按目标、当前事实、Agent 判断、合同、A4 完整源码、直接入口排列 | `views.py::render_brief` |
| 可选 context_bindings 的共享格式校验与完整公共目录传递 | `validation.py::context_binding_contract`、`search.py::Analysis.capability`、`authoring.py` |
| 从 sealed monitor / context index 派生公开顺序，按同 execution 最近历史 capture 绑定 | `context_index.py::merge_contexts/ContextIndex.resolve_bindings` |
| 组合准备、来源 manifest、冻结与中断恢复；已完成但尚未冻结的缓存也核对来源 | `preparation.py::draft/bound_context/prepare/load_prepared` |
| 来源 manifest 不进入候选业务输入，私有参考仍只绑定 anchor | `ours_critic_api.py::public_case`、`case_data.py::public_case` |
| input_delivery 从准备合同进入工具、Pool、Builder registry、A12/A4，并在线强制显式传参 | `validation.py::io_contract`、`search.py`、`runtime_public.py::Scope.call`；Builder 复用原 io_contract |
| available 绑定来源进入现有 source_contexts，候选仍通过原 associations 查询片段 | `search.py::ProblemSearch.freeze_state`；`services.py::candidate_associations` 保持原采样边界 |
| 通用主动 XYZW 向量旋转、独立方向与 confidence / 退化反例 | `critic_math.py::rotate_vector_xyzw`、`authoring.py::reference/reference_for_step`、原生 self_test 回归 |
| A12 能力诊断、A3 公共语义、A4 有用比较、A5 notes 与实际接口一致 | `prompts/target_critic.md`、四指南、`inner_propose.md`、`program_compose.md`、`pool_maintain.md` |

以上路径均相对 `policies/ours/tool_pool/`。没有新增 Agent 阶段、科学审批器、问题配额、报告格式、读取工具或在线历史采集器。

## 重点回归覆盖

- 样本 A 无调用、B 有调用时显示 A0/B2，B 读取真实业务源码及 helpers；未选 C 不可读。物理 source 与当前 view 分别保存。
- 跨 fragment 重复调用去重，嵌套调用单独计数；未声明效果保持 not_requested。incumbent 未覆盖显示 outside_sample。
- SUMMARY_REVISION 升级只改变新发行身份，已选 execution 和 T 编号及旧包字节不变；原阶段恢复测试保留。
- 前轮 Agent 判断原文与来源保留；当前调用事实先展示，不将旧文字改写为 Host 结论。
- 同执行、严格过去、最近匹配、精确 entity、公共调用间隔、失效动作（含 raised/interrupted/重叠）和 reset / 旧无序数据。
- required 与 optional 不可用分支、dtype/shape/tuple、大数组多角色复用、输入字段冲突、不改变困难有效 case 的接受资格。
- 原始索引和已选 payload 篡改、声明冻结、中断恢复、完成缓存尚未写入冻结标记的恢复分支。
- 新组合工具的 input_delivery 贯穿 A3→A4→Pool→下一 A12；缺省调用被拒绝，显式输入沿原 schema/dispatch/monitor 路径运行，旧工具保留 preparer 默认调用。
- 额外绑定不扩大 offline_bindings / recorded_read。两处 public_case 隐藏内部来源 manifest，candidate_associations 包外来源仍是 outside_sample。
- 主动旋转与独立基向量、混合旋转、SciPy 参照、q/-q、极大极小尺度、非法值和零向量。真实 native self_test 接受正确 critic，拒绝 transpose、退化方向抬分及自报 confidence 加分的错误 critic。

`test_context_bindings.ProductionChain` 使用实际生产函数贯通 Monitor / sealed source、merged order index、prepare_cases、冻结 case、原生 critic self_test、A3 工具输入、Pool / Builder registry、显式 Scope.call、stage packet / Reader 和候选来源片段。模型传输与公开观测使用 CPU fixture，没有执行机器人或仿真任务。

## 验证边界

仅进行了本地 CPU 工程验证。未调用真实模型、未运行 GPU / 物理任务，未验证新成功率或 token 收益。未改 benchmark 成功判定、历史实验归档或旧冻结工件，未推送仓库。新代码用于新运行；旧冻结收据继续要求匹配其原运行时。
