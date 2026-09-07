# ASPIRE 实验流程基准（当前唯一方案）

## 一、目标架构

整体结构应当是：

```text
实验启动入口
  │
  ├─ 读取 manifest
  ├─ 解析任务顺序、任务类型、seed 分区、EvoSearch 参数、模型和服务
  ├─ 创建新的 timestamp campaign root
  ├─ 做 preflight 和 contract 检查
  │
  └─ Python Campaign Controller
       │
       ├─ Task 1: development/search
       │    └─ 启动原版 ASPIRE task Coordinator/Actor
       ├─ Task 1: findings handoff
       │    └─ Actor 依据 development evidence 生成 findings.md
       ├─ Task 1: Coordinator review
       │    ├─ 审核 findings
       │    ├─ promotion / rejection
       │    ├─ 更新 working skill library
       │    └─ 冻结 library 和 contract
       ├─ Task 1: validation
       │    ├─ Fix candidate
       │    ├─ EvoSearch candidate（如果启用）
       │    └─ native evaluator 比较候选
       ├─ Task 1: winner freeze
       ├─ Task 1: held-out/final evaluation
       │    └─ native evaluator 执行 frozen winner
       ├─ Task 1 final report
       ├─ 更新跨任务 skill library
       └─ 按 manifest 顺序启动 Task 2
```

Controller 只负责 manifest、campaign root、provenance、阶段启动、等待、artifact gate、状态、promotion 和跨任务顺序；不负责写 task policy、场景推理、trace 分析、candidate 生成，也不让 task agent 自己决定阶段切换。

## 二、单任务原版 ASPIRE 语义

```text
Task Coordinator
  ↓ 启动 Task Actor/Subagent
  ↓ Actor 读取 task instruction、API、skills、library、runbook
  ↓ 生成 P0 / initial policy
  ↓ development evaluation
  ↓ 读取 development traces
  ↓ EvoSearch candidate generation
  ↓ 继续 development/search
  ↓ 选择 best development candidate
  ↓ 生成 findings.md
  ↓ Coordinator review findings
  ↓ promotion / rejection
  ↓ freeze skill library + ToolSpec + config + model + prompt + budget
  ↓ validation candidate comparison
  ↓ winner freeze
  ↓ held-out/final evaluation
  ↓ final report
```

不能把全部阶段压缩成一个 Claude prompt，也不能用 Python evaluator 替代原版 Actor。

## 三、seed 语义和映射

原始 LIBERO EvoSearch 使用 `51–65` 做 development/search，`66–80` 做 Fix-vs-Evo validation comparison，`1–50` 做 held-out evaluation。Lift2 的 manifest `development`、`validation`、`evaluation` 分区分别承担这些语义；数字可以不同，不能硬编码。

- development：Actor 可见完整 trace、reward、错误、keyframe、视频和 stdout/stderr，可修改 code、生成下一代 candidate。
- validation：冻结 Fix/Evo candidates，由 Coordinator/native evaluator 在相同 seeds 上比较；不反馈给 Actor，不修改 candidate，不更新 library。
- evaluation：winner、library、ToolSpec、model、budget 和 config 全部冻结，只运行 winner，所有 seed 进入最终分母。

当前 Lift2 `1–8/9–12/13–18` 只是 manifest 数据，对应 development/validation/evaluation。

## 四、findings 与 skill library

`findings.md` 由 development/search Actor 根据 development evidence 生成，记录根因、有效和失败 candidate、演化过程、公开 API 合规性、跨 seed 模式、限制、counterexample 和 promotion 建议。不能依据 reward 文件由 controller 猜测生成，也不能使用 validation/evaluation evidence。

任务边界更新 library：

```text
Task N Actor 完成 → findings.md → Coordinator review → promote/reject
→ library snapshot → Task N+1 使用新 snapshot
```

每个 snapshot 保存来源 task、development evidence 路径、decision、前后 hash、skill diff 和 contract hash。evaluation 结果不得反向修改 library。

## 五、阶段文档注入

Controller 按阶段建立 allowlist，把原版对应 runbook/prompt 的允许内容直接注入当前 prompt，不让 agent 遍历整个 `.claude` 目录。development Actor 只能看到当前任务和 development evidence；validation Coordinator 只看到 frozen candidates、validation aggregate 和 winner rule；final evaluator 只看到 frozen winner、contract 和 evaluation IDs。

## 六、当前必须修正或删除的冲突

1. `scripts/run_aspire_campaign.py` 的单 task 全流程 `agent_prompt()` 必须拆为原版阶段边界调用。
2. 项目后加的 `policies/ASPIRE/aspire/sim/.claude/lift2/task-agent/full-task-INSTRUCTIONS.md` 与原版职责冲突，已删除；不能重新引入单 agent 全流程设计。
3. `lift2/fix-loop/INSTRUCTIONS.md` 和 `lift2/evosearch/INSTRUCTIONS.md` 中要求读取 full-task、由一个 agent 继续 validation/final 的兼容段落必须删除。
4. 不得使用 `run_stage2_*.py` 等 ad-hoc runner 伪造 ASPIRE；validation/final 必须调用 native Lift2 replay/evaluator。
5. `task_handoff_ok()` 必须按 manifest 逐 seed、逐 candidate、逐阶段验证 native attempt、trace、video、stdout/stderr、reward、hash、candidate mapping 和 partition 隔离。
6. 统一 canonical task layout；不能同时把 `stage1/`、`stage2/`、`tasks/<task>/...` 当作正式结果路径。
7. promotion review 只输出结构化 promote/reject decision；controller 验证并应用 diff、记录 evidence 和生成 immutable snapshot。
8. `/home/lyt/benchmark_new/ASPIRE` 原始源码只读，不通过修改原版协议迁就项目 controller；项目代码只保留必要 Lift2、Tool API 和远端服务适配。

## 七、推荐状态机

```text
PENDING → PREFLIGHTED → DEVELOPMENT_RUNNING → DEVELOPMENT_COMPLETE
→ FINDINGS_READY → COORDINATOR_REVIEW → PROMOTION_RECORDED
→ LIBRARY_FROZEN → VALIDATION_RUNNING → VALIDATION_COMPLETE
→ WINNER_SELECTED → WINNER_FROZEN → EVALUATION_RUNNING
→ FINAL_REPORT_READY → TASK_COMPLETE
```

EvoSearch 关闭时不伪造 Evo candidate；只验证唯一 frozen Fix policy。validation 结束后不能回到 development，除非新建 campaign。

## 八、结果目录

```text
<campaign-root>/
  manifest.yaml
  protocol-manifest.json
  controller-state.json
  skill-library/{working,snapshots/library_NNN/}
  tasks/<task-id>/
    development/iterations/iter_NN/
    development/seed_<id>/attempts/attempt_NNN/
    development/findings.md
    validation/candidate_fix/
    validation/candidate_evosearch/
    validation/summary.json
    validation/winner-record.json
    frozen/winner-policy.py
    frozen/frozen-manifest.json
    frozen/contract-hashes.json
    evaluation/seed_<id>/attempts/attempt_NNN/
    final-report.md
```

原生 attempt 目录必须保留完整 stdout/stderr、trace、benchmark result、视频、keyframe、tool manifest 和错误，不复制成伪原生结果。

## 九、修改顺序

1. 删除单 agent 全流程语义；
2. 以原始 ASPIRE 文档恢复 Coordinator/Actor 边界；
3. 重写 Lift2 runbook 适配；
4. 删除 full-task 兼容层；
5. 把 controller 改成阶段状态机；
6. 实现 phase-specific 文档 allowlist；
7. 统一路径；
8. 重写 artifact gates；
9. 接入 native validation/evaluation；
10. 接入 promotion、library snapshot、freeze 和 resume；
11. 先用 mock Claude/native dry-run 验证 `development → findings → review/freeze → validation → winner freeze → final`；
12. dry-run 通过后才启动 Isaac，最后再扩大到多任务。

最终目标是：Python Controller 严格决定阶段，原版 ASPIRE Coordinator/Actor 完成阶段工作，native evaluator 产生真实结果，Controller 在边界处审计、冻结和推进。
