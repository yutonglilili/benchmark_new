# 12/11 A2 稳定性与 critic 功能区分度验收

实施依据：项目根目录 `Ours_A2_Stability_Critic_Quality_Review_20261211.md`。当前架构真源已同步到 `OURS_IMPLEMENTATION_PLAN_new.md` §2.4、§2.8、§2.9。

## 修改范围

- 自测以已完成分类的正式 case_id 绑定 case_ref：至少一对正式 quality 对照，所有引用正式输入的 pair 都必须是 quality。声明拒绝分支时必须测正式 quality 输入上的合法拒绝，并独立约束低功能分。
- 三份实际发行 guide、authoring.reference 和反馈明确功能测量、合理负例、阈值依据、必需指标返回义务、三类 case 语义与覆盖边界。
- 在已有 coverage/calibration 摘要中公开质量独立 seed、三类计数、简短理由及详情入口、pair 分数/差和正式 quality 对照，不增加数据集或报告阶段。
- 原 A2 attempts 链支持明确 critic 实现错误的有界原会话技术返修，与最终交付修复共用两次额度和原预算；只改 critic.py、追加精确失败组合的独立回归，保留旧接受事实与全部冻结设计。
- 新 epoch 全候选重评；保留工具版本、复用真实 IsolatedCalls 输出缓存。候选生成历史和当前 epoch 回执可恢复，不重新派发 A3，不混用旧分数/冠军。
- controller 只处理经过原授权链核验的业务失败。合法其他问题继续；全问题无工具交付以绑定 A1/失败摘要/Pool/演化最优的 PROBLEM_OPTIMIZATION_FAILED 终态推进外轮，不伪造 wave/A5。

## 验证

命令：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -m unittest discover -s scripts/ours/tests -q
python -m py_compile policies/ours/tool_pool/*.py scripts/ours/tests/*.py
git diff --check
```

本轮整套 **54 项测试通过**，原始结果见 `unittest.txt`。测试使用受控小数据，没有机器人任务执行。新增测试维护在既有三份测试及 focused `test_a2_runtime_repair.py` 中，没有遗留临时测试 driver。

| 文档用例 | 主要证据 |
|---|---|
| A01–A04 | test_formal_quality_pair_and_rejection_coverage；真实 self_test 既有分类复用调用计数 |
| A05–A06、A08 | test_quality_refusal_really_executes_and_catches_missing_metrics：真实子进程执行拒绝分支，缺指标失败、明确合法测量通过，applicability 文本不绕过检查 |
| A07 | test_legal_empty_normal_path_is_evaluated_not_hidden_as_contract_failure |
| Q01–Q05、O01–O02 | 受控独立标量功能例及实际 guide 装配检查；自报字段不改善质量、合理退化扣分、功能等价允许同分、同证据测量一致、无执行证据 unknown |
| C01–C03 | coverage 分布和真实 classify/validate_plan 检查；3 quality/29 rejection 如实显示，不增加任意数量门槛 |
| R01–R04 | 原 native session（Harness/Codex 适配边界）、共用 index 0/1/2、预算耗尽、完整 critic.json/target/preparer/旧 fixture 和分类/完整 contract 冻结 |
| R05、R07 | 真实隔离工具/critic 进程验证全候选重评与缓存恢复；新接受交付恢复不再派发模型；同一 epoch 的候选/反馈可确定性恢复 |
| R06 | 授权后未派发崩溃，恢复原 job，不双派发或重置额度 |
| R08–R10 | 问题失败与合法结果并存；连续五轮失败；失败轮→成功轮→恢复；正常零新问题仍走 A4 |
| R11–R12 | 附件/state 身份篡改、取消和基础设施异常继续停止；旧格式只读，不授权新技术返修；已完成阶段/物理结果复用 |
| 前轮失败反馈 | test_previous_preparation_failure_reaches_actual_A1_brief，验证已有 previous_preparation 实际出现在 A1 brief |

## 边界

- 模型调度/收据边界使用可控 stub；原会话和授权恢复的模拟验证不等于在线模型服务已复验。工具/critic 执行和缓存用真实隔离子进程验证，未关闭隔离来通过测试。
- Q 类只验证受控功能例及提示词装配，不能证明任意 Agent critic 都有科学区分度。小 quality 子集仍可能按当前规则 READY，摘要如实说明范围。
- 不把旧实验拼接到新协议；旧未完成签发阶段使用其原冻结运行时，若采用新协议需专项后继 attempt 验收。未删掉原运行时、输入/来源/SHA、隔离、原生会话或 epoch 检查。
- 单元测试通过不代表任务成功率提高。按用户后续授权，代码验收后另建 11/12/15 三任务实验，运行记录与旧尝试分别统计。

## 本轮真实实验

三任务均完成 5 外轮、validation 和 held-out；结果与局限见 [experiment_summary.md](experiment_summary.md)，现有记录导出见 [experiment_summary.json](experiment_summary.json)。详细运行数据保留在文中列出的独立运行目录。
