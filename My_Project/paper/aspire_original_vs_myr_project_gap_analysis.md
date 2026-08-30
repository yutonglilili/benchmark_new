# ASPIRE 原版实验流程与 My_Project 当前接入的差距审计

**审计对象**

- 原版仓库：`/home/lyt/benchmark_new/ASPIRE`
- 原版 commit：`7ba73d3 (Public release)`
- 当前工程：`/home/lyt/benchmark_new/My_Project`
- 当前工程 commit：`b5717571`（工作区有未提交修改）

本文只回答一个问题：当前 My_Project 的 `ARCHITECTURE=aspire` 是否已经实现了原版论文实验意义上的完整 ASPIRE 评测，以及还缺哪些部分。

## 结论先行

你的判断是对的：当前 My_Project 已经打通的是 **ASPIRE 的单 trial 执行适配**，不是原版论文所说的完整 ASPIRE 实验系统。

当前已经具备：

- 用 ASPIRE 原生 `aspire.sim.cap.envs.launch` 执行一段 LLM 生成的 Python robot program；
- 将 ASPIRE 的 `ApiBase` 适配到 My_Project 的 RoboLab `BoundToolPool`；
- 使用 RoboLab 端定义的 tool API、tool description、tool implementation 和返回值；
- 在 Isaac Lab/Isaac Sim 中创建 Lift2 环境并执行工具调用；
- 保存 trial code、响应、tool trace、观测、视频和 summary；
- ASPIRE 原生的同一 trial 内多轮 `REGENERATE`/`FINISH` 机制；
- 一个**可选**的“任务完成后从 final code 提取函数并写 JSON”的轻量 hook。

当前没有实现原版实验闭环中的核心部分：

- 没有中央 coordinator 进程或等价的 campaign state machine；
- 没有跨任务调度和任务状态管理；
- 没有原版 Fix Loop 的 debug-seed → repair → held-out-seed 两阶段流程；
- 没有原版 Evolutionary Search 的 K 个候选程序、代际迭代、排名、selection 和 replay；
- 没有多 GPU/多环境的 candidate-level 并行调度；
- 没有 `findings.md` → coordinator 审核 → 共享 `SKILL.md` 的跨任务晋升流程；
- 当前生成的 JSON skill library 不会自动注入后续 agent 的 prompt 或执行 namespace；
- 没有 N=0/25/50/90 这类 library-size zero-shot transfer 评测；
- 没有原版 paper 的 held-out protocol、冻结 snapshot、任务级指标和实验进度管理。

因此，当前运行：

```bash
ARCHITECTURE=aspire \
TASK_FILE=robolab/tasks/open_airfryer.py \
bash scripts/run_evaluation.sh
```

本质上是：

```text
一个任务 + 一个或少量 trial
→ ASPIRE 原生 code generation / regeneration
→ RoboLab 工具执行
→ 保存本次 trial 的结果
```

它和 CaP-X 的区别目前主要是 **上层 trial loop / API transport 使用 ASPIRE**，还没有体现 ASPIRE 论文最重要的跨 trial、跨 task、自演化实验协议。

---

## 1. 原版 ASPIRE 到底是什么系统

原版 ASPIRE 不是一个“调用一次就自动完成全部论文实验”的单一 Python 算法。它由三个运行层和一个外部 coordinator 工作流组成：

```text
Coordinator（Claude Code / 兼容 CLI agent）
    ├── 分配 task、GPU、seed 和阶段
    ├── 启动/监控 actor 或 search subagent
    ├── 审查 findings、更新长期 skill
    └── 管理 Stage 1 / Stage 2 / snapshot / resume

ASPIRE trial runner
    ├── 创建一个 simulator environment
    ├── 查询 coding agent
    ├── 执行 code block
    ├── 记录 primitive-level trace / keyframes / video
    └── 返回 reward、task_completed 和 trial artifacts

Experiment scripts / subagents
    ├── Fix Loop：同一 task 的诊断和修复
    ├── Evolutionary Search：多个程序候选竞争
    ├── Skill promotion：提炼跨任务经验
    └── Held-out / transfer：冻结程序或 library 后评测
```

原版 README 明确说明 paper experiments 是 **agent-driven** 的，不是一个 monolithic CLI command：需要启动持久 coordinator，由它读取 suite/experiment runbook，派发 per-task subagents，再调用 replay/eval 脚本。

对应证据：

- `/home/lyt/benchmark_new/ASPIRE/aspire/sim/README.md` 的 “Reproducing the Paper Experiments”；
- `/home/lyt/benchmark_new/ASPIRE/aspire/sim/.claude/libero/CLAUDE.md`；
- `/home/lyt/benchmark_new/ASPIRE/aspire/sim/.claude/libero/fix-loop/INSTRUCTIONS.md`；
- `/home/lyt/benchmark_new/ASPIRE/aspire/sim/.claude/libero/evosearch/INSTRUCTIONS.md`；
- `/home/lyt/benchmark_new/ASPIRE/aspire/sim/.claude/libero/zeroshot-transfer/INSTRUCTIONS.md`。

### 一个重要澄清：中央 coordinator 不完全等于原生 runner

原版确实有并行环境执行能力，但“中央调度”主要由 Claude Code/兼容 agent 按 runbook 执行，不是 `launch.py` 自己知道所有任务和所有演化阶段。

原生 Python runner 负责的是：

- 在一个 config 下运行多个 trial；
- 按 `num_workers` 启动 worker；
- 每个 worker 创建一个环境并动态领取 trial id；
- timeout/retry/watchdog；
- 汇总本 config 的 trial summary。

跨 task、跨阶段、跨 snapshot 的调度则由 coordinator 和 experiment scripts 负责。这一点很关键：不能仅仅把当前 `trials=1` 改成 `trials=50` 就声称实现了原版 ASPIRE。

---

## 2. 原版 runner 的真实执行层

### 2.1 `launch.py`：一个实验配置的入口

原版入口：

```text
ASPIRE/aspire/sim/cap/envs/launch.py
```

主要职责：

1. 解析 config、模型、server、trial、worker、视频和多轮选项；
2. 调用 `_load_config` 合并 YAML 与 CLI 参数；
3. 启动 YAML 中声明的 API servers；
4. 调用 `runner._run_headless_trials()`；
5. 最后写入 `aaa_done_flag`。

它没有内置“遍历所有 LIBERO task、自动更新 skill、启动下一阶段”的逻辑。

### 2.2 `runner.py`：trial-level 并行

原版：

```text
ASPIRE/aspire/sim/cap/envs/runner.py
```

当 `num_workers > 1` 时，runner 使用 `run_parallel_with_setup()`：

- 每个 worker 进程先执行一次 `setup_fn()`，创建自己的环境；
- trial id 放入共享队列；
- worker 动态领取 trial，执行 `_run_trial_with_retries()`；
- 主进程收集结果并排序；
- 结果 watchdog 会处理 worker 卡死或生成代码无限循环。

因此它支持的是：

```text
同一个 config / 同一个 task
    → 多个 trial seed 并行
```

它不是：

```text
多个 task 的 coordinator
    → 每个 task 再派发多个 actor
    → 每个 actor 生成多个 candidate
    → 每代选优并更新 library
```

### 2.3 `trial.py`：单个 trial 的多轮 code execution

原版：

```text
ASPIRE/aspire/sim/cap/envs/trial.py
```

单 trial 大致是：

```text
reset environment
→ 查询模型得到 initial code
→ 执行 code block
→ 读取 stdout/stderr/reward/termination/observation
→ 如果有 multi_turn_prompt，再让模型选择 REGENERATE 或 FINISH
→ 执行下一个 code block
→ 达到 FINISH、环境终止或 regeneration 上限后收尾
→ 保存 code、responses、summary、视频、trace
```

这就是当前 My_Project 已经实际使用的主要 ASPIRE 能力。它属于 **task-internal multi-turn regeneration**，不是原版论文实验中跨 seed 的 Fix Loop，也不是 candidate population 的 Evolutionary Search。

---

## 3. 原版的三个演化闭环

### 3.1 任务内 Fix Loop

原版 LIBERO Fix Loop 的 runbook 是：

```text
pending
  → Stage 1 subagent
  → 在 debug seeds 51–65 上探索/诊断/修复
  → 产出 fix_code.py 和 findings.md
  → coordinator 审查并更新 skill
  → Stage 2 在 held-out seeds 1–50 上一次性验证
  → done
```

关键点：

- Stage 1 不是一个 trial，而是多个 development seed 上的 replay/debug；
- agent 读取 trace、keyframes 和失败原因形成 hypothesis；
- `fix_code.py` 是当前 task 的冻结修复程序；
- Stage 2 不允许根据 held-out 失败继续修改；
- coordinator 负责阶段状态和 GPU 所有权；
- 完成一个 task 后才转向下一个 task。

原版明确使用的状态是：

```text
pending → stage1-done → done
```

当前 My_Project 没有这个状态机。当前 `TOTAL_TRIALS=1` 只产生一个 trial，不会产生 `fix_code.py`、`findings.md`、Stage 1/Stage 2 目录，也不会自动进入下一个任务。

### 3.2 任务内 Evolutionary Search

原版 LIBERO Evolutionary Search 的实际流程是：

```text
已有 baseline / fix_code.py
    ↓
第 0 代生成 K=8 个候选程序
    ↓
所有候选在同一组 debug seeds 51–65 上执行
    ↓
汇总 pass rate、trace 和失败模式
    ↓
保留 top candidates，淘汰已验证无效 hypothesis
    ↓
第 1 代再生成 K=8 个候选
    ↓
重复若干代，直到达到成功率阈值或迭代预算
    ↓
得到 evosearch_best_code.py
    ↓
Stage 2 在 held-out seeds 1–50 上一次性评测
```

原版 `evosearch/subagent-prompt.md` 明确规定：

- 每代 K=8 个候选；
- 所有迭代使用固定 debug seeds 51–65；
- seeds 1–50 是 held-out，迭代期间禁止使用；
- 最多 5 iterations，或最佳候选达到 80% 等停止条件；
- 候选 A 通常从已有 `fix_code.py` baseline 初始化；
- 下一代从 top survivors 和剩余 failure modes 产生；
- 每个候选都有自己的 `code.py`、eval 目录和 summary；
- 选择最终代码后才做 held-out Stage 2。

原版还提供：

```text
scripts/libero/evosearch_eval.py
scripts/libero/analyze_evosearch_traces.py
scripts/libero/run_validation_comparison.py
```

这些脚本负责候选评测、trace 分析和 repair-vs-evolutionary candidate 的 validation selection。

当前 My_Project 没有：

- candidate population 目录；
- K=8 候选生成器；
- generation/iteration leaderboard；
- top-k selection；
- hypothesis elimination notebook；
- candidate-level parallel evaluation；
- `evosearch_best_code.py`；
- Stage 2 validation。

所以当前 `REGENERATE` 不是 Evolutionary Search。它是单个 agent 在同一个 trial 里串行改代码，只有一个当前程序，不存在多个竞争个体。

### 3.3 跨任务 Skill Loop

原版长期演化是：

```text
当前 task 的 raw trace
    ↓
当前 task 的 hypothesis / findings
    ↓
Coordinator 判断是否 generalizable
    ↓
更新共享 .claude/<suite>/skills/*.md 或生成 skill snapshot
    ↓
下一个 task 的 actor 读取这些 skill
```

它压缩的是“解决问题的方法”，而不是把完整 raw rollout 或完整 chat history 塞给下一个任务。

典型 skill 内容包括：

- failure signature：什么错误模式触发它；
- when to apply：什么场景条件下使用；
- repair strategy：应改变定位、接近方向、抓取或运输策略；
- representative code sketch：可迁移的代码片段；
- negative constraints：哪些看似合理的方案已经验证无效。

它不应写成：

```text
radio 在 x=0.72, y=-0.31 时加 0.0342
```

而应抽象成：

```text
当目标靠近障碍边界且 planner 连续失败时，围绕目标采样多个接近方向。
```

---

## 4. 原版 Skill Library 的真实实现：不能混成一个概念

原版仓库里至少存在四种不同形态的“skill library”。它们的自动化程度和生命周期不同。

### 4.1 `.claude/<suite>/skills/*.md`：论文工作流的长期语义记忆

代表目录：

```text
ASPIRE/aspire/sim/.claude/libero/skills/
ASPIRE/aspire/sim/.claude/robosuite/*/skills/
ASPIRE/aspire/sim/.claude/behavior/skills/
```

这是原版 runbook 主要使用的长期语义 skill。它由 coordinator 根据 `findings.md` 审查后更新，随后被后续 actor 阅读。

它不是 trial runner 在每次成功后自动修改的 JSON 文件。原版 runbook 还要求记录 promotion、保留 before snapshot、必要时提交和 tag，以便形成可复现的 library snapshot。

### 4.2 `scripts/common/skill_library_compilation/`：离线批量编译器

关键文件：

```text
ASPIRE/aspire/sim/scripts/common/skill_library_compilation/parse_outputs.py
ASPIRE/aspire/sim/scripts/common/skill_library_compilation/compile_skill_library.py
```

流程是：

1. 读取已有 experiment outputs；
2. 只处理 `task_completed=1` 的 trial；
3. 从成功代码提取顶层函数；
4. 按函数名跨 trial/experiment 聚合；
5. 默认 `min_occurrences=2`；
6. 过滤太短或明显任务专用函数；
7. 让 LLM 对候选函数进行可复用性整理；
8. 保存为 `outputs/skill_library.txt`，并保留 raw function list。

这是**离线批处理**，不是“同一任务第 N 次成功后立刻触发的在线演化”。

### 4.3 `Franka*SkillLibrary`：已经编译进 API class 的静态技能

例如：

```text
ASPIRE/aspire/sim/cap/integrations/franka/control_reduced_skill_library.py
ASPIRE/aspire/sim/cap/integrations/franka/libero_reduced_skill_library.py
```

这些类将已经整理好的函数直接作为 API 暴露给 agent。它们是上一轮积累后的静态快照，不会因为一个普通 eval trial 成功就自动修改自身源码。

### 4.4 `cap/skills/SkillLibrary`：可选的 JSON runtime hook

关键文件：

```text
ASPIRE/aspire/sim/cap/skills/library.py
ASPIRE/aspire/sim/cap/skills/claude_integration.py
```

它提供：

- `extract_from_code()`；
- `save()` / `_load()`；
- occurrence 统计；
- `get_promoted_skills()`；
- `get_skill_docs()`；
- `inject_into_namespace()`；
- prompt/python 格式化辅助函数。

但原版 headless runner 不会默认把它注入新 prompt。是否使用，需要调用方显式配置和调用。

原版 `trial.py` 中的可选 hook 只在：

```python
config.get("evolve_skill_library", False)
and info_step.get("task_completed", False)
```

时，在 trial 结束阶段从 `final_code` 提取函数并 `save()`。因此即使打开开关，失败 trial 也不会自动进入这个 runtime library。

### 原版机制的严谨结论

原版并不是一个单一的“自动 skill 学习器”。论文实验的长期 skill 演化主要靠：

```text
trace → findings → coordinator audit → SKILL.md/snapshot → future actor retrieval
```

离线 compiler 和 JSON runtime hook 是辅助/兼容路径；它们不能替代 coordinator 审核、跨任务 snapshot 和后续检索。

---

## 5. 原版各实验的调度和并行方式

### 5.1 LIBERO Fix Loop

原版 runbook：

- coordinator 在持久终端中运行；
- 为每个 pending task 派发一个 Stage 1 subagent；
- subagent 使用一块独占 GPU；
- Stage 1 只使用 development seeds 51–65；
- subagent 返回后，coordinator 在同一 GPU 上启动 Stage 2；
- Stage 2 使用 held-out seeds 1–50；
- Stage 2 完成后 GPU 才释放给下一个任务；
- 每个 task 的 findings 经过 coordinator 审查后再更新 skill。

这是任务级并发：多个 task 可以同时由不同 subagent 处理，但每个 task 的状态、GPU 归属和 Stage 2 结果都要被 coordinator 跟踪。

### 5.2 LIBERO Fix Loop + Evolutionary Search

原版在一个困难 task 内：

- 一个 Evolutionary Search subagent 维护该 task 的 `task_analysis.md`；
- 每轮生成 K=8 candidates；
- 每个 candidate 在固定 debug seeds 上独立 replay；
- `evosearch_eval.py` 可以在 GPU 上并行运行多个候选/seed；
- `analyze_evosearch_traces.py` 统计失败阶段和错误模式；
- 迭代结束后选出 best code，再执行 held-out Stage 2。

因此“多个并行环境”至少有两个粒度：

```text
候选程序之间并行
同一个候选的多个 seed 之间并行
```

### 5.3 LIBERO-90 Zero-Shot Transfer

这是长期 skill accumulation 的核心 build 流程：

- LIBERO-90 共 90 个 task；
- 按每 5 个 task 一个 chunk，共 18 chunks；
- debug seeds 使用 51–80；
- 每个 chunk 由多个 subagent 并行处理；
- coordinator 在 chunk 完成后审查 findings；
- 更新并 commit/tag skill snapshot：`snapshot-N5`、`snapshot-N10` 等；
- 所有 LIBERO-90 build 完成后，再单独对 LIBERO-Long-Pro 做 transfer evaluation。

这个流程明确不是“一个 task 无限重试直到出现重复函数”，而是“任务批次完成 → 提炼跨任务模式 → 形成 snapshot → 下一批任务继承”。

### 5.4 Library-Size Scaling

原版通过冻结的 library snapshot 测试累积经验是否真的带来泛化：

```text
N=0  → 没有历史 skill
N=25 → 使用前 25 个 source tasks 的 snapshot
N=50 → 使用前 50 个 source tasks 的 snapshot
N=90 → 使用全部 LIBERO-90 snapshot
```

测试阶段：

- 使用未参与构建的 LIBERO-Pro Long 任务；
- library snapshot 冻结；
- 禁止额外 debug、task-specific update 和 library update；
- 每个测试 task 使用固定 protocol 生成和执行程序。

这才是原版对“技能积累是否有效”的直接量化，而不是普通单 trial 的成功率。

### 5.5 BEHAVIOR-1K / Robosuite

原版其他 suite 也采用相同思想的变体：

- BEHAVIOR Fix Loop 使用固定 development/eval seed 分区；
- Robosuite Fix Loop 和 Evolutionary Search 使用不同的 task 目录和 GPU 并行规则；
- 每个 suite 有独立的 `CLAUDE.md`、`INSTRUCTIONS.md`、`SKILL.md` 和输出目录；
- 不能把一个 suite 的 task runner 结果直接冒充完整 ASPIRE paper protocol。

---

## 6. My_Project 当前实现逐项盘点

### 6.1 当前已有的部分

当前实现路径：

```text
scripts/run_evaluation.sh
  → scripts/evaluate.py
      → policies/aspire_family/evaluate.py
          → aspire.sim.cap.envs.launch
              → ASPIRE runner/trial
```

已完成的能力：

| 能力 | 当前状态 | 说明 |
|---|---|---|
| ASPIRE 原生 trial loop | 已有 | 使用原版 `launch` / `runner` / `trial` |
| RoboLab Lift2 环境 | 已有 | `RoboLabLift2Env` 包装 IsaacLift2Runtime |
| RoboLab tool API | 已有 | `Lift2ToolPoolApi` 转发到 `BoundToolPool` |
| API allow-list 校验 | 已有 | `ASPIRE_LIFT2_PROFILE` 与 task literal tools 校验 |
| tool implementation | 已有 | 实现仍在 `robolab/`，不是 Aspire 自己复制一份 |
| tool trace | 已有 | 由 RoboLab registry/session 写入 run 目录 |
| headless Isaac launch | 已有 | ASPIRE evaluator 强制 `args.headless=True` |
| 视频和 trial artifacts | 已有 | 已按当前修订逻辑保存 turn/combined 视频 |
| 单 trial 多轮 regenerate | 已有 | ASPIRE 原生 `multi_turn_prompt` |
| 可选 JSON skill extraction | 部分已有 | 只在 task_completed 后运行 |

### 6.2 当前不存在的部分

| 原版能力 | 当前状态 | 具体缺口 |
|---|---|---|
| Coordinator | 缺失 | 没有 campaign manager、task queue、GPU ledger、resume state |
| 跨 task 调度 | 缺失 | `TASK_FILE` 一次只指向一个 task |
| Stage 1 / Stage 2 | 缺失 | 没有 debug/held-out seed partition 和冻结验证 |
| Fix Loop | 缺失 | 没有 trace diagnosis → `fix_code.py` → validation 的任务级流程 |
| Evolutionary Search | 缺失 | 没有 K candidates、generation、selection、leaderboard |
| 多环境搜索并行 | 缺失 | 当前 YAML `num_workers=1`，且 evaluator 没有 campaign-level worker pool |
| task_analysis.md | 缺失 | 没有记录 hypotheses/eliminated hypotheses/open questions |
| findings.md | 缺失 | 没有统一的 task-level knowledge handoff |
| coordinator skill promotion | 缺失 | 没有人工/agent 审查 generalizability 的阶段 |
| Skill prompt retrieval | 缺失 | JSON skill 没有注入 ASPIRE initial prompt |
| Skill namespace injection | 缺失 | 当前 Lift2 execution namespace 只绑定 RoboLab APIs |
| Snapshot / transfer | 缺失 | 没有 N=0/25/50/90 冻结库和 unseen-task eval |
| campaign metrics | 缺失 | 没有原版 progress、Stage success rate、candidate ranking 产物 |

### 6.3 当前 `REGENERATE` 为什么不能算 Evolutionary Search

当前 ASPIRE trial 里的 regeneration 是：

```text
一个 agent
→ 一个当前代码版本
→ 执行
→ 根据结果生成下一个代码版本
```

Evolutionary Search 需要的是：

```text
一个 task
→ P0 或 baseline
→ 同一代同时生成 P1A...P1K
→ 并行执行并排名
→ 选 top candidates
→ 生成下一代
```

当前不存在 population、fitness leaderboard、selection 或 generation，因此不能把当前最多 10 个 regeneration 解释为 Evolutionary Search。

### 6.4 当前 `trials` 为什么不能算跨任务演化

把：

```yaml
trials: 50
```

只会得到一个 config 下的 50 个 trial。它不会自动：

- 读取前一个 task 的 findings；
- 修改共享 skill；
- 让下一个 task 检索 skill；
- 在 held-out split 上冻结程序；
- 生成下一代 candidate；
- 选择不同 task 的 best program。

它只是重复运行相同 evaluation protocol。

---

## 7. 当前测试中 Skill Library 实际体现在哪里

以 run：

```text
outputs/aspire_open_airfryer/gpt-5.4/run_20260831_021034
```

为例：

- `aspire_task_config.yaml` 中存在：

  ```yaml
  evolve_skill_library: true
  skill_library_path: /home/lyt/benchmark_new/My_Project/outputs/shared/aspire_skills.json
  ```

- 但 summary 是 `Task completed: 0`；
- `outputs/shared/aspire_skills.json` 不存在；
- 输出中没有 `[SkillLibrary] Extracted ...`；
- `initial_prompt.txt` 中只有 RoboLab tool API 文档，没有历史 skill 文档；
- 当前 `CodeExecEnvBase._init_exec_globals()` 只注入 API helper，没有调用 `SkillLibrary.inject_into_namespace()`。

因此该 run 中 skill library **只体现在配置开关上，没有实际积累，也没有被 agent 使用**。

即使未来某次任务完成并写出 JSON，当前代码也不会自动把它加入下一次 agent prompt。要完成复用闭环，至少需要显式实现：

```text
load library
→ get promoted skills
→ format prompt / inject namespace
→ record library snapshot hash
→ run next task
```

---

## 8. 要达到“完整 ASPIRE 评测”，建议的目标架构

不要直接把所有逻辑塞进 `policies/aspire_family/evaluate.py`。建议在保持 CaP-X 不变的前提下，把 ASPIRE 拆成四个明确层次。

```text
policies/aspire_family/
├── evaluate.py                 # 保留：单 trial smoke / 基础 runner
├── coordinator.py              # 新增：campaign 调度和状态机
├── campaign_config.yaml        # 新增：tasks/seeds/budgets/gpus/paths
├── protocols/
│   ├── fix_loop.py             # 新增：Stage 1 → Stage 2
│   ├── evosearch.py            # 新增：K candidates × generations
│   ├── skill_build.py          # 新增：findings → promotion
│   └── transfer_eval.py        # 新增：冻结 snapshot 的 zero-shot eval
├── workers/
│   ├── trial_worker.py         # 新增：单环境/单 seed worker
│   └── candidate_worker.py     # 新增：单 candidate eval
├── skills/
│   ├── schema.py               # 新增：结构化 skill schema
│   ├── store.py                # 新增：版本化 store/snapshot
│   ├── retrieve.py             # 新增：prompt/namespace 注入
│   └── promote.py              # 新增：审核和 admission
└── manifests/
    └── ...                     # 每个 campaign/task/stage 的 manifest
```

### 8.1 Coordinator 必须管理什么

至少要有一个持久化的 campaign state，例如：

```json
{
  "campaign": "aspire_robolab_lift2_fixloop_v1",
  "tasks": {
    "open_airfryer": {
      "status": "stage1-done",
      "debug_seeds": [51, 52, 53],
      "heldout_seeds": [1, 2, 3],
      "stage1_artifact": ".../findings.md",
      "selected_code": ".../fix_code.py",
      "gpu": 0
    }
  },
  "skill_snapshot": "skills/snapshot_000.json"
}
```

Coordinator 的责任：

- 选择 suite、task 列表、模型、seed split 和预算；
- 给 task 分配 GPU/worker；
- 防止同一 GPU 被重复占用；
- 处理 worker crash/timeout/resume；
- 等 Stage 1 完成后启动 Stage 2；
- 确保 Stage 2 不反向污染 skill 或修复代码；
- 读取 findings 并执行 skill admission；
- 更新 progress 和 campaign manifest；
- 在一个 task 完成后调度下一个 task。

原版 coordinator 可以是 Claude Code agent；在你的 benchmark 里可以做成一个显式 Python coordinator，再由它调用 ASPIRE trial subprocess。关键不是一定要复制 Claude 的 UI，而是必须存在等价的持久状态机和调度协议。

### 8.2 Worker 和并行层次

推荐分三层：

```text
Coordinator
  ├── Task worker A
  │     ├── candidate A1 / seed 51
  │     ├── candidate A1 / seed 52
  │     └── ...
  ├── Task worker B
  └── Task worker C
```

实际 GPU 资源有限时可以分阶段实现：

1. 先实现同一 task 的多 seed 并行；
2. 再实现同一 task 的多 candidate 并行；
3. 最后实现多个 task 的 coordinator-level 并行。

每个 worker 必须有独立：

- simulator process/environment；
- output directory；
- tool trace namespace；
- random seed；
- model request metadata；
- timeout/watchdog；
- completion marker。

不能让多个进程同时写同一个 `tool_trace.jsonl` 或同一个视频目录。

### 8.3 Fix Loop 协议

建议严格复刻原版 split：

```text
Stage 1 / debug：51–65（或为 Lift2 明确规定的 development split）
Stage 2 / held-out：1–50
```

对于每个 task：

1. 生成初始 program；
2. 在 debug seeds 上执行；
3. 聚合 trace、视频、失败阶段和 reward；
4. 生成 `task_analysis.md`；
5. actor 修复并生成 `fix_code.py`；
6. 达到停止条件后冻结 `fix_code.py`；
7. 生成 `findings.md`；
8. coordinator 审核 generalizable pattern；
9. 只在 held-out seeds 上执行冻结代码；
10. 记录 success rate，不允许 Stage 2 反馈回改代码或 library。

### 8.4 Evolutionary Search 协议

建议配置显式包含：

```yaml
population_size: 8
max_generations: 5
debug_seeds: [51, ..., 65]
heldout_seeds: [1, ..., 50]
selection: top_k
validation_seeds: [66, ..., 80]  # 如果采用原版 validation split
```

每一代保存：

```text
iter_00/
  candidate_A/code.py
  candidate_A/eval/
  candidate_B/code.py
  ...
  iter_summary.json
  leaderboard.json
iter_01/
...
evosearch_best_code.py
```

候选生成 prompt 必须包含：

- 当前 best candidate；
- 已经失败的 hypotheses；
- 当前 task trace 摘要；
- 允许使用的 tool API；
- 当前冻结的 skill snapshot。

选择规则必须只使用允许的 debug/validation 数据，不能偷看最终 held-out 结果。

### 8.5 Skill schema 和 admission

不要只保存一个函数名和函数代码。建议至少使用：

```yaml
name: multi_angle_approach
failure_signature:
  - repeated_planning_error
  - valid_object_localization
when_to_apply:
  - target_near_obstacle_boundary
strategy: |
  Sample several approach directions around the target and retry planning.
code_sketch: |
  ...
source_tasks:
  - behavior_radio
validated_on:
  debug: "12/15"
  heldout: "38/50"
api_contract_hash: "..."
snapshot: "snapshot_0005"
```

Skill admission 至少要检查：

- 是否在多个 debug seeds 上有效；
- 是否在 held-out 上验证过；
- 是否只依赖当前 task 的绝对坐标；
- 是否使用非法/privileged simulator API；
- 是否适用于至少两个 task type，或有明确的限制；
- 是否会覆盖已有更可靠 skill；
- 是否记录来源和版本。

### 8.6 Skill retrieval 和冻结 snapshot

后续 task 开始前：

1. coordinator 选择一个固定 skill snapshot；
2. 将 snapshot hash 写入 run manifest；
3. actor prompt 中加入筛选后的 skill 文档；
4. 或显式调用 `format_skills_for_prompt()`；
5. 如果代码级 helper 可执行，再调用 `inject_into_namespace()`；
6. 评测期间禁止修改这个 snapshot；
7. task 完成后生成新的 snapshot，供下一个 task 使用。

这样才会形成：

```text
L_n → task n+1 → findings → coordinator admission → L_(n+1)
```

---

## 9. 推荐实施顺序

### Phase 0：保留当前单 trial smoke

保留当前命令作为快速检查：

```bash
ARCHITECTURE=aspire \
TASK_FILE=robolab/tasks/apple_plate.py \
EVALUATION_MODE=diagnostic \
TOTAL_TRIALS=1 \
bash scripts/run_evaluation.sh
```

这一步用于验证：Isaac headless、tool API、服务、trace、视频和单 trial 结果。

### Phase 1：实现 campaign runner

新增一个 ASPIRE 专用入口，例如：

```bash
ARCHITECTURE=aspire \
ASPIRE_PROTOCOL=fix_loop \
ASPIRE_CAMPAIGN=campaigns/lift2_fixloop.yaml \
bash scripts/run_evaluation.sh
```

第一阶段只要求：

- 多 task 列表；
- 多 seed；
- 多 worker；
- 持久 state；
- 可 resume；
- 独立输出目录。

不要在这一步同时实现自动 skill promotion，先把调度和产物做对。

### Phase 2：实现 Fix Loop

加入：

- debug/held-out split；
- trace 聚合；
- `task_analysis.md`；
- `fix_code.py`；
- `findings.md`；
- Stage 2 冻结运行；
- task status 和 progress。

### Phase 3：实现 Evolutionary Search

加入：

- K candidates；
- candidate parallel evaluation；
- generation loop；
- leaderboard；
- top-k selection；
- residual failure analysis；
- `evosearch_best_code.py`；
- validation winner selection。

### Phase 4：实现跨任务 Skill Loop

加入：

- versioned skill store；
- coordinator admission；
- skill snapshot；
- prompt retrieval；
- namespace injection；
- snapshot hash 和 provenance；
- N=0/25/50/90 transfer protocol。

### Phase 5：论文级指标和审计

最终必须能报告：

- 每个 task 的 debug success rate；
- 每个 task 的 held-out success rate；
- Fix Loop 与 Evolutionary Search 的差异；
- population size/generation/LLM token 成本；
- skill snapshot size；
- N=0/25/50/90 transfer success；
- skill admission/rejection 记录；
- API contract hash 和 simulator/tool implementation hash；
- 未使用 privileged API 的审计结果。

---

## 10. 当前实现与原版之间的边界

### 已经可以声称的内容

当前可以准确地说：

> My_Project 已经将 ASPIRE 的原生单 trial code-generation/execution loop 接入 RoboLab Lift2，并保持 RoboLab 端 tool contract、tool implementation、tool trace 和 Isaac 环境不变。

### 目前不能声称的内容

当前不能严谨地说：

- 已经复现 ASPIRE 的完整论文实验；
- 已经实现中央 coordinator；
- 已经实现多 task 持续学习；
- 已经实现 Evolutionary Search；
- 已经实现跨 task skill accumulation and retrieval；
- 已经实现 N=0/25/50/90 library-size scaling；
- 已经证明 ASPIRE 相对于 CaP-X 具有长期自进化能力。

### 最准确的当前命名

当前实现更适合称为：

```text
ASPIRE-family single-trial RoboLab adapter
```

而不是：

```text
完整 ASPIRE continual/evolutionary benchmark
```

---

## 11. 最终建议

你的下一步不应该继续在单 trial 的 `evaluate.py` 上堆更多开关，而应该先建立 ASPIRE 专用的 **campaign/coordinator 层**，同时保持现有 CaP-X 路径完全不动。

最低可行的完整闭环应是：

```text
coordinator
  → task queue
  → parallel debug trials
  → trace aggregation
  → actor repair
  → optional K-candidate search
  → frozen held-out validation
  → findings.md
  → skill admission
  → versioned skill snapshot
  → next task retrieval
```

只有当这条链路真实产出并且可以 resume、审计、隔离 held-out 数据时，才可以说已经“跑通 ASPIRE 的评测流程”。当前的单次 Lift2 trial 是这条链路的执行内核验证，不是完整 ASPIRE 评测本身。

