> 此处的“当前”及版本引用对应当时验收。现行说明见 [Ours 正式版](../../ours/README.md)。

# A1/A2/A3 简化验收（2026-12-11）

当前正式规范：[OURS_IMPLEMENTATION_PLAN_new.md](../../archive/ours/OURS_IMPLEMENTATION_PLAN_new.md) §2.10、§18。本次直接替换旧逻辑，没有增加 Agent、在线评审、自测重试层、自动兜底或新哈希平台。

已落实：

- A1 按“看记录→找问题→建议能力及 I/O”工作，区分程序集成缺陷和能力缺口；A2 最终定义成为 A3 合同。
- A2 按“定义工具→实现评价→检查交付”工作，接口、示例和渐进指南一致；明确独立测量、正式分数与真实执行效果。
- self_test 只对 A2 开放，唯一文件 self_test_cases.json，最多 5 例。同一 prepared 输入只提取／分类一次，每个示例输出评分一次；旧全量扫描、确定性重复调用、pair 校准、探针矩阵和强制完整诊断期望已删除。
- Host 正式接受时分类全部正式 case，冻结 case_plan；不从小例收据取分类。正式候选评分、精确阈值 READY、最多 3 内轮保持完整。
- A3 直接实现、提交候选，无 Agent 自测、smoke 或自测收据。A4/A5 也不主动自测；A4 由 Host 构建做必要结构与隔离导入检查，随后才正式执行。
- A2 的实现检查不依赖 submit.json 或普通 notes；最终 seal 独立验证交付。说明变动不要求科学文件重新自测，执行定义变动仍使检查失效。
- 技术返修继续共用原会话、两次续接与原预算。正式分类沿用冻结结果；最多 5 例中纳入准确失败输出，保留样例的独立期望不偷改；全部候选在新 epoch 统一重评，未变工具调用缓存复用。
- effects 必须显式交付非空列表；纯输出与真实动作效果按功能区分。check_effect、实际 scope/checkpoint、三态、错误标记和片段关联保留，没有用整任务结果覆盖局部判断。
- 自测错误只返回短消息、位置及小型实际／预期摘要，完整数据留在详情文件；未生成报告属于明确基础设施错误，不伪造检查结论。

实际执行命令：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest discover -s scripts/ours/tests -v
```

最终结果：**55 项通过，用时 15.150 秒**。原始输出：[unittest.txt](unittest.txt)。另外已对 53 个生产 Python 文件完成语法解析，git diff --check 通过。

关键行为使用当前生产函数与真实隔离子进程验证：

- 在含 100 多个 preview 条目的输入包上，仅加载选中的真实输入；2 个输出例子的调用数为 import 1、prepare 1、classify 1、evaluate 2、check_effect 2。
- 原生 Host ProcessJobs／隔离调度实际运行小例文件并生成通过收据，未变实现复用原收据；没有以本地 CLI 日志冒充 Host 接受。
- 7 个正式 case 全部完成分类，不受自测的 5 例上限影响；技术返修不重新分类。
- A3 接受候选和 A4 Builder 冻结程序不要求 Agent 自测收据；A4 真实隔离导入检查仍执行。
- effects.classify → direction_trace → Rebuffer trace_body → fragment → statistics/history 链路覆盖 pass、fail、缺观察点 unknown、checker_error。整任务 failure 与局部 pass 同时保留；调用、动作、前后观测及三态抽样关系可追溯。
- 小例事件由 Host 正确装配多个 subject 的角色及动作证据。公开历史绑定、精确分数、内轮上限、两次返修、恢复与缓存语义继续通过回归。

边界：采样公开输入、模型传输与部分阶段控制使用 CPU 夹具／受控替身；隔离调用、Host 自测调度、正式分类和上述组包函数是真实生产入口。本次没有模型推理或机器人／GPU 任务，没有新的 token、功能质量或成功率实验结论。未运行真实附件采集；原附件机制未更改。本次更新现有回归套件，没有新增一次性测试 driver，临时进程与目录由测试收尾清理。


12/11 阶段回放后的A1交付协议修复：`problem_manifest_reference()`现在提供顶层对象及完整有问题／零问题示例，由同一生成入口注入首屏；`problem_discovery.md`明确禁止顶层数组。没有放宽生产解析器或增加自动包裹／重试。新增的`test_a1_injected_examples_match_the_actual_manifest_parser`单项回归通过；本次Task12原始两条问题在内存中加上正式文档要求的对象外层后，通过实际`analysis_manifest`。原始封存失败未改，无新增模型调用。
