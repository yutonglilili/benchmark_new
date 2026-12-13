> 此处的“当前”及版本引用对应当时验收。现行说明见 [Ours 正式版](../../ours/README.md)。

# 分数 READY 与 A2 清理验收

2026-12-10。起点 HEAD：`2d132507f922b0c5fd66aae6a0959f48d42c30f8`；分支 `codex/score-ready-a2-cleanup-20261210`。保留了起点工作区尚未提交的 Q 枚举提示修复和原验收记录；没有覆盖历史实验、冻结材料或原测试结论。

当前架构真源：[OURS_IMPLEMENTATION_PLAN_new.md](../../archive/ours/OURS_IMPLEMENTATION_PLAN_new.md)。实施要求：本轮方案（历史文件已移出工作树，原名 `Ours_READY_A2_Cleanup_Codex_Plan_20261210.md`）。旧 A1/A2 拆分及审查方案已标注历史；与当前评分和 A2 交付冲突的规则不再生效。


## main 上的再次核验

本次起点为 main 的 `1289fa50a1419e388c1241a1793fff28ef70c7dd`。复查原方案时补齐三处遗漏，协议仍为 v11：

- paired helper 把 gate_cases 仅传给 event；output 构造器不再接收该参数，手写 output/classification 的空探针字段也明确拒绝。完整四类 effect 探针经过实际隔离 checker 执行。
- notes 使用一个共享纯 normalizer，在静态自测和最终 seal 校验中检查。最终格式错误在 receipt 前进入原 A2 最多两次修复；已登记文件缺失/改字节仍按完整性故障停止。freeze 与 summary 均只消费 manifest 登记内容，未登记旁文件和后续工作区草稿不会进入接受状态。
- AABB 距离消除无关远侧中间溢出后检查结果，保留真正不可表示距离、非法输入和倒置边界的拒绝；其他数学函数不放宽。

**本次35个测试方法通过**（29个原方法及6个新增方法，含子场景），92个源文件 AST 解析、git diff --check 通过。包含真实隔离 CPU 自测与模拟模型传输，未调用真实模型、未启动机器人实验。详见 [本次实跑输出](recheck_unittest.txt) 与 [本次源码/配置/装配记录](recheck.json)。首次实施的 acceptance.json 与统计保持原样，不覆盖历史结论。

同一真实 A2 输入重新 task_packet/render_brief：system仍4,932字符；三指南正文仍4,213字符，含生成附录17,435字符；brief为63,232字符。相对1289版新增的189个首屏字符只说明可选 notes 格式，指南附录新增185字符说明 event-only 参数位置。均为字符数，不冒充 token；无新增模型或隔离评分调用。当前首屏见 [recheck_A2_brief.md](recheck_A2_brief.md)。真实效果仍待单独实验验证。

## 实际变更

- delivery / critic_math / ours_critic_api / call_core：强制冻结 scoring，score-only 返回；没有默认 τ、自动归一化或新评分插件。旧 ready 返回、三参数 helper、无 scoring 的 critic 明确不兼容。
- scoring_core / validation / search：同一个精确 Fraction Q 用于排名和阈值比较；score_q 只展示。完整有效、没有 unscorable 且 Q≥τ 才 READY。低分继续至原上限；高分缺证据为 INSUFFICIENT_EVIDENCE。逐 case 比较不再量化。
- validation / self_test / test_report / authoring / trusted_checks：删除 quality gate、功能身份标签、逐 fixture READY、强制 boundary、功能专表及两遍 score bounds。一次完整数值断言、每对严格排序、集合阈值校准直接复用已有 score。pair 与 calibration 使用原计划/active/not_run，不再建立并列完成状态。
- agent / trusted_checks / controller：A2 只有 prepared 成功交付。最终缺文件、非法 submit、缺匹配收据在最终 seal 的纯校验入口识别；原 cleanup 完成后最多两次同会话 repair。parent_job / purpose / repair_index 与父 rejection 的确定性授权形成一条有限链；预算、原会话和工作区保持。修复耗尽不会进入 A3/A4。完整性冲突不转为科学修复。
- search / services / pool：scoring 入 epoch；评价、Top1、工具池及继承工具消费同一分数/覆盖/退出事实。新 Pool snapshot/artifact 与旧协议明确隔离；新协议为 `ours-tool-pool-v11-score-ready`。两个活动 Ours YAML 均同步。
- views / prompts：保留一次总览和三活动指南，附录由同源格式生成；design 提供准确数学/API 签名，prepare / critic 各给所属格式。删除主动位置拟合模板及其生产文件；A3 不获私有参考权限。
- critic_math：稳定归一化与距离处理，极大/极小有限方向、姿态及不可表示距离有明确结果；未新增数学原子。

留下的检查各有单一职责：固定 case 集和分类防止换分母；输出合同确认结果合法；独立数值 fixtures 和输入提取检验评分/数据绑定；同输入 pair 与 Q_bad<τ≤Q_good 检验阈值自洽；确定性/optional-reference 检查评价一致性；reference 权限和时间绑定阻止私有/未来信息进入工具输入；原 writer、seal、收据、epoch 和 prepare.lock 负责并发、恢复与版本一致性。在线 effect 仍只依据真实 checkpoint 证据返回 pass/fail/unknown。

## 首次实施的本地实跑（1289版历史记录）

命令（在 My_Project 下）：

```bash
PYTHONPATH="$PWD:$PWD/scripts/ours/tests" /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests -p 'test_*.py' -v
```

29 个测试方法通过，部分方法包含多个子场景，不把它们冒充方案中每个编号的独立测试。完整输出见 [unittest.log](unittest.log)；解释器、协议和当前 runtime revision 见 [acceptance.json](acceptance.json)。92 个当前 Python 文件 AST 解析及 git diff --check 通过。

活跃测试仅三个文件和一个共享 fixture helper，依赖当前生产源码，不导入或修改实验归档测试。临时工作区自动清理，不保留临时调试脚本。

| 范围 | 已执行的主要场景 |
|---|---|
| 分数主链 | seed 等权、0～1/0～10 尺度、阈值两侧/相等、展示同分但精确异分、真正同分冠军、个别低分但整体达标、缺行/重复/额外/错误/错误拒绝、低分进入第二轮、首轮达标、cap 用尽、高低分与 unscorable、共同 critic 故障 |
| 正式执行 | 真实 ProcessJobs 和隔离 worker 执行 CPU tool 与 score-only critic；正式评分、反馈、Top1 交接和后续 evaluation projection。没有模型或模拟器 |
| A2 自测 | 无 boundary/标签的最小 prepared 评价；旧字段/quality gate 拒绝；pair 结构/输入错误；恒分、反序、数值答案错误、阈值错误；集合校准允许单例位于 τ 另一侧；optional 仅改诊断/错误改分；真实 preparer 输入错绑；required 缺失、未来/跨 execution 绑定和私有 request 字段拒绝 |
| 冻结与材料 | 修改 τ/critic/fixtures 使当前收据失效、接受 seal 独立于草稿；阈值进入 epoch、预览/正式 reference 测量不一致拒绝；旧协议/Pool 拒绝；发布目录可 import，A1～A5 装配、准确 keyword-only 签名、模板退役 |
| A2 修复 | 初次成功；缺 submit / critic.py、旧 blocked、缺 receipt；repair1/2；耗尽后重启不产生 repair3；共享预算耗尽；repair 中基础设施续接不重置 index；原生会话缺失/cleanup 不明；分叉/index 伪造/seal 改字节拒绝；terminal 已写未 seal、纯接受中断、授权后尚未派发恢复同 job；问题失败不返回候选、合法零问题保留 |
| 适配器 | 实际 Codex constructor 执行 thread/start 与 thread/resume 分支；实际 Harness Python 适配器生成同 binding/session 的 resume=False/True/True 请求，续聊只发送短 prompt。传输/子进程为 mock，无远端服务 |

真实模型的原生历史保留效果、运行中模型进程遇系统崩溃后的端到端恢复、机器人效果/成功率/token 均未在本次验证。CPU case 使用小型人工数据，完整 A2 自测中的 prepared loader 是测试 fixture；真实 preparer、critic、effect、隔离 worker、数值断言和校准仍实际执行。不能把本验收写成新架构已经提升真实成功率。

## 首次实施的成本与实际装配（历史记录）

同五条 CPU fixture（同 inputs、outputs、数值答案、pair、可选 boundary、提取和 event），仅适配新旧返回/元数据格式：

| 隔离调用 | 原版 | 新版 |
|---|---:|---:|
| import | 1 | 1 |
| classify | 3 | 3 |
| critic | 6 | 6 |
| prepare | 1 | 1 |
| effect | 1 | 1 |
| 合计 | 12 | 12 |

其中原确定性复跑为一次 classify 和三次 critic；新增阈值聚合零调用。见 [self_test_calls.json](self_test_calls.json)。正常成功路径仍一个 business job；最多两次 repair 只针对最终失败，使用原预算，不重复注入包。

使用同一个真实 task_11 / outer_01 / p01 的授权 stage_context 和材料，在内存中替换新旧 helper 与指南后实际 task_packet/render_brief：

| 字符数（非 token） | 原版 | 新版 |
|---|---:|---:|
| common + A2 system | 7,365 | 4,932 |
| 三指南正文 | 7,698 | 4,213 |
| 三指南含生成附录 | 24,375 | 17,250 |
| 实际初始 brief（含原业务材料） | 66,030 | 63,043 |

逐指南统计与装配前后文件保存在本目录。brief 已包含首个设计指南，不将它再与三指南合计冒充单次请求 token。未使用真实 tokenizer，不报告 token 节省比例。

活跃消费者扫描只剩明确拒绝旧字段的代码和测试；A1 的 evidence_blocked 零问题理由、普通业务英文 blocked、进程 ready.json、socket readiness 与本次旧 READY 链不同，不机械改名。

旧三任务实验继续保持用户中断状态；本次未恢复实验、未调用真实模型、未运行机器人任务。下一次真实实验须使用新的 campaign/Pool，以验证分数和实际工具效果是否一致、工具是否被调用与正确消费、失败类型和总 token。独立数值校准只能检查已声明答案与阈值自洽，不替代科学正确性及真实执行证据。
