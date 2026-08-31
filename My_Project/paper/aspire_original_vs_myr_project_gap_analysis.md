# 原版 ASPIRE 与 My_Project：完整评测闭环、当前差距与统一架构方案

**审计日期**：2026-08-31
**原版仓库**：`/home/lyt/benchmark_new/ASPIRE`（commit `7ba73d3`, Public release）
**当前工程**：`/home/lyt/benchmark_new/My_Project`（commit `b5717571`，工作区可能有未提交修改）

本文是对原版代码、原版 runbook 和当前 My_Project 接入状态的重新整理。它修正此前容易混淆的几件事：

1. 原版 Python runner、论文级 coordinator 和 LLM subagent 不是同一个东西；
2. 单 trial 内的 `REGENERATE` 不等于 Evolutionary Search；
3. “成功后提取函数”不等于已经完成跨任务 Skill Loop；
4. 原版的并行环境数量由阶段和资源配置决定，不存在一个对所有实验固定的数字；
5. 当前 15 个 RoboLab task 没有正式随机 seed，因此不能直接宣称实现了原版的 held-out seed 泛化；
6. 要同时评测 CaP-X 和 ASPIRE，应统一外层 campaign/manifest，而不是把两套内部实现重新拷贝成一套。

## 结论先行

当前 `ARCHITECTURE=aspire` 已经打通的是 **ASPIRE 原生单 trial 执行内核在 RoboLab Lift2 上的适配**，不是原版论文实验意义上的完整 ASPIRE continual/evolutionary benchmark。

当前已经有：

- 复用原版 `aspire.sim.cap.envs.launch`、`runner`、`trial` 的单 trial code-generation/execution loop；
- Isaac Lab/Isaac Sim headless 环境和 RoboLab Lift2 runtime；
- RoboLab 端定义的 tool API、tool 描述、tool implementation、tool 返回和 tool trace；
- 单 trial 内多轮 `REGENERATE`/`FINISH`；
- trial code、响应、trace、观测、视频和 summary 的保存（以当前接入代码为准）；
- 一个可选的、在 `task_completed=True` 时从最终代码提取函数并写 JSON 的轻量 hook。

当前已补上了一个可运行的 campaign 编排层，但与原版论文 runbook 仍有明确差距。当前还缺少或仅有简化实现的部分：

- 原版由 coordinator/actor 完成的 findings 语义审查和人工/LLM 决策（当前有确定性编排替代层）；
- 完全复刻原版 actor 根据 trace 迭代生成 `fix_code.py` 的 prompt/runbook 交互；
- Evolutionary Search 中基于每代失败假设生成真正差异化候选的完整 LLM search（当前已有候选、代际 barrier、leaderboard 和上下文传递骨架）；
- candidate-level、seed/instance-level 以及 task-level 的资源调度在大规模 campaign 上的 watchdog/失败恢复细节；
- `task_analysis.md`、`findings.md` 和失败假设淘汰记录；
- 原版 coordinator 的 generalizability/API/privileged-access 审核（当前 extraction/promotion 是确定性 runtime 路径）；
- 后续 task 对冻结 skill snapshot 的完整 repository skill 注入（当前 JSON promoted skill 已可追加到 prompt，namespace 注入仍需显式安全配置）；
- library-size/zero-shot transfer 评测和可审计的阶段指标。

因此下面这条命令：

```bash
ARCHITECTURE=aspire \
TASK_FILE=robolab/tasks/open_airfryer.py \
bash scripts/run_evaluation.sh
```

目前准确的含义是：

```text
一个 task file
→ 一个（或配置指定数量的）ASPIRE trial
→ 单个 agent 的多轮代码生成/重生成
→ RoboLab tool 执行
→ 保存本次 trial artifacts
```

它不是：

```text
15-task campaign
→ 中央 coordinator
→ debug/repair/held-out 阶段
→ 多候选 Evolutionary Search
→ findings 审核与 skill snapshot
→ 后续 task 检索并继承 skill
```

## 1. 原版 ASPIRE 的边界：runner、coordinator、subagent

原版 ASPIRE 不是一个调用一次 CLI 就自动完成论文全部实验的单体算法。原版仓库把运行时组件和实验工作流分开：

```text
论文/套件级 coordinator（原版主要由 Claude Code/兼容 CLI agent 按 runbook 执行）
  ├── 维护 task、阶段、GPU、进度和快照
  ├── 启动或恢复各 task 的 actor/search subagent
  ├── 审核 findings，决定是否 promotion
  └── 安排后续 task 或 transfer evaluation

原生 Python launch/runner/trial
  ├── 创建 simulator environment
  ├── 查询 coding agent
  ├── 执行 code block 和 multi-turn regeneration
  ├── 保存 trace/keyframes/video/summary
  └── 在一个 config 内并行运行 trial

实验脚本和 subagent
  ├── Fix Loop
  ├── Evolutionary Search
  ├── validation/transfer
  └── findings/skill 编译
```

### 1.1 coordinator 管理的范围

原版 coordinator 的范围不是“某一个 `launch.py` 进程里的一个 trial”，而是一个 suite/experiment campaign。它可以覆盖一批 task，并跟踪每个 task 的状态；但它也不是让所有 task 在同一个 simulator 环境里混合执行。

更准确地说：

- **逻辑上**，coordinator 管理整个 campaign（例如 LIBERO-90 的 task 批次、Fix Loop/Evolutionary Search 阶段、skill snapshot 和 transfer evaluation）；
- **执行上**，每个 task 仍有独立的 actor/search 工作流和独立 simulator worker；
- 多个 task 是否同时跑，取决于 GPU、worker 和 runbook 的资源安排；资源不足时可以串行；
- task 完成 Stage 1/Stage 2 后，coordinator 才决定是否释放资源、审查 findings、更新 snapshot、调度后续 task。

所以“原版是一个任务一个任务测，还是多个任务一起测”的严谨答案是：**coordinator 管理多个任务的 campaign；单个 task 的执行环境隔离；不同 task 可以并行，也可以在资源受限时串行。并不存在把多个 task 塞进同一个 trial 的做法。**

### 1.2 原生 runner 能做什么、不能做什么

`ASPIRE/aspire/sim/cap/envs/launch.py` 负责加载一个实验配置、启动 API server 并调用 runner；它没有内置“遍历所有 task、自动分析 findings、自动更新共享 skill、再启动下一个 task”的完整 coordinator 逻辑。

`runner.py` 的 `num_workers` 是 config/task 级的 trial 并行：worker 各自创建环境，从共享队列领取 trial id，处理 timeout/retry/watchdog，最后汇总该 config 的结果。把 `trials` 从 1 改成 50，只是重复该 config 的 50 个 trial，不会自动产生 Fix Loop、Evolutionary Search 或跨 task skill transfer。

`trial.py` 是单 trial 的多轮执行器：模型生成代码，执行 code block，根据返回结果选择下一轮 `REGENERATE` 或 `FINISH`，直到完成、超时或达到 regeneration 上限。它是 ASPIRE 的执行内核，但不是论文级自演化闭环。

## 2. 原版的三个闭环

### 2.1 任务内 Fix Loop：失败到冻结修复

原版 Fix Loop 的抽象流程是：

```text
baseline program
→ development/debug instances
→ 读取 trace、keyframes、错误阶段
→ failure attribution / hypothesis
→ 修改程序，重复 debug replay
→ 产出 fix_code.py 和 findings.md
→ 冻结代码
→ held-out instances 一次性验证
```

以原版 LIBERO runbook 为例，debug seeds 和 held-out seeds 有明确分区（常见配置为 debug 51–65、held-out 1–50；具体 suite/runbook 可能不同）。重要的不是数字本身，而是以下协议：

- Stage 1 可以观察 debug 结果并修复；
- Stage 2 使用冻结的最终程序；
- Stage 2 失败不能反向修改代码或 skill；
- 每个 task 都要留下可审计的阶段产物和 success rate。

当前 My_Project 没有这套 task-level 状态机，也没有自动生成并冻结 `fix_code.py`、`findings.md` 和 Stage 2 结果。单 trial 的多轮重生成不能替代它。

### 2.2 任务内 Evolutionary Search：多个程序个体竞争

原版 Evolutionary Search 的核心不是“一个程序失败后再改一次”，而是 population：

```text
baseline/fix candidate
→ 第 g 代生成 K 个候选程序（LIBERO runbook 常见 K=8）
→ candidate × debug instance 独立执行
→ 汇总 pass rate、trace 和失败模式
→ leaderboard / top-k selection / hypothesis elimination
→ 下一代从 survivors 和剩余 failure modes 生成
→ 达到预算或成功率阈值
→ 选出 evosearch_best_code.py
→ held-out validation（代码冻结）
```

原版提供的 `scripts/libero/evosearch_eval.py`、`analyze_evosearch_traces.py`、`run_validation_comparison.py` 分别支持候选 replay、trace 分析和最终验证比较。

当前 My_Project 的 `REGENERATE` 是：

```text
一个 agent
→ 一个当前 code version
→ 执行
→ 串行生成下一个 code version
```

当前没有 population、generation、leaderboard、selection、`task_analysis.md`、候选目录或 `evosearch_best_code.py`，因此不能把最多 10 次 regeneration 称为 Evolutionary Search。

### 2.3 跨任务 Skill Loop：经验压缩、审核、继承

原版长期演化的真实信息流是：

```text
task traces
→ task_analysis / findings
→ coordinator 审核 generalizability 和 API 合法性
→ 更新 .claude/<suite>/skills/*.md 或生成可复现 snapshot
→ 后续 task actor 显式检索并使用该 snapshot
```

skill 保存的是可迁移的方法，而不是某个 task 的绝对坐标或完整 rollout。例如：

```text
failure signature：目标定位有效，但靠近障碍边界时 planner 连续失败
strategy：围绕目标采样多个接近方向并重试
negative constraint：不要把某个 seed 的固定坐标偏移当成通用修复
```

“任务成功”是提炼经验的必要输入之一，但不是“成功一次就自动成为共享 skill”。通常还需要：验证、泛化判断、API/权限审计、版本化 snapshot，以及后续任务的显式 retrieval。

## 3. 原版 Skill Library 的四种形态（不能混为一谈）

### 3.1 `.claude/<suite>/skills/*.md`

这是论文工作流中的长期语义记忆。它由 coordinator 根据 task findings 审核后更新，供后续 actor 阅读。它不是 runner 每次成功后自动修改的文件。

### 3.2 离线 skill compiler

`ASPIRE/aspire/sim/scripts/common/skill_library_compilation/parse_outputs.py` 和 `compile_skill_library.py` 是离线批处理路径。其典型行为是：

1. 扫描既有 outputs；
2. 只纳入 `task_completed=1` 的 trial；
3. 提取成功代码中的顶层函数；
4. 跨 trial/experiment 聚合，默认要求至少出现多次（常见 `min_occurrences=2`）；
5. 过滤短函数和明显 task-specific 函数；
6. 用 LLM 整理可复用描述；
7. 写出 `skill_library.txt` 及 raw function list。

这不是“同一 task 第三次成功后立即在线进化”，也不是自动完成 coordinator 审核。

### 3.3 `Franka*SkillLibrary` 等静态 API class

这些是已经整理后编译进 API class 的静态技能快照。普通 eval 成功不会修改这些 Python 源文件。

### 3.4 `cap/skills/SkillLibrary` JSON runtime hook

`cap/skills/library.py` 和 `claude_integration.py` 提供 JSON 存储、occurrence、promotion、prompt formatting、namespace injection 等能力，但调用方必须显式接入。headless runner 不会因为配置里出现一个路径就自动完成“保存 → 下一个 task 注入”。

原版 trial 中的可选 hook 只在类似下面的条件同时成立时运行：

```python
config.get("evolve_skill_library", False) \
and info_step.get("task_completed", False)
```

因此失败 trial 不会通过该 hook 自动进入 runtime library；即使成功写出 JSON，也必须有后续 retrieval 才会影响新 task。

## 4. 原版各阶段需要多少并行环境

原版没有一个固定的“ASPIRE 总共开 N 个环境”的答案。并行度由阶段、候选数、实例数、GPU 和 `num_workers` 决定。应区分以下粒度：

| 阶段 | 并行对象 | 每个环境做什么 | 典型数量/约束 |
|---|---|---|---|
| 单 trial smoke | trial | 一个 agent program 的多轮执行 | 通常 1 |
| Fix Loop Stage 1 | debug instance/trial | 在 development instance 上执行当前修复候选，收集 trace | 可按 worker/GPU 并行；不是固定数字 |
| Fix Loop Stage 2 | held-out instance/trial | 执行冻结的 `fix_code.py`，只验证不修复 | 每个 instance 通常一次；结果不得回流 |
| Evolutionary Search | candidate × debug instance | 执行一个候选程序并记录 fitness/trace | 候选之间和实例之间都可并行；K 常见为 8 |
| Skill build | task worker | 每个 task 独立完成其 Stage 1/2，再交 findings | 不同 task 可由不同 GPU 并行，也可串行 |
| Transfer evaluation | task × held-out instance | 使用冻结 library snapshot 生成/执行程序 | 禁止更新 library |

原版 LIBERO Evolutionary Search 的一个示例配置是 4 张 GPU、每张 2 个 worker，即 8 个 simulator worker；这是该实验资源配置，不是 ASPIRE 算法要求，也不能直接套到 Lift2。

对于一个 task、K 个 candidate、D 个 debug instance，理想的 replay 工作量是 `K×D`；实际同时运行多少个环境取决于可用 GPU 和 worker 数。并行 worker 必须隔离 simulator process、输出目录、trace namespace、视频目录、随机实例和 watchdog，不能共享同一个写入文件。

## 5. My_Project 当前真实状态

当前接入路径：

```text
scripts/run_evaluation.sh
  → scripts/evaluate.py
      → policies/aspire_family/evaluate.py
          → ASPIRE launch/runner/trial
              → RoboLab Lift2 tool adapter
                  → robolab/agent_tools + robolab/core
```

### 5.1 已经具备

| 能力 | 状态 | 准确边界 |
|---|---|---|
| ASPIRE 原生 trial loop | 已有 | 单 config/trial 的 launch、runner、trial |
| RoboLab Lift2 环境 | 已有 | Isaac Lab/Isaac Sim headless runtime |
| tool contract | 已有 | 描述、参数、实现、返回仍由 `robolab/` 定义 |
| tool trace | 已有 | 由 RoboLab registry/session 记录诊断信息 |
| 视频/代码/summary | 已有 | 保存当前 trial 的 artifacts；不代表已经有 campaign 级合并产物 |
| 单 trial multi-turn | 已有 | `REGENERATE`/`FINISH`，单个程序串行演化 |
| 可选 JSON extraction | 部分已有 | 仅在任务完成 hook 条件满足时提取最终代码函数 |

### 5.2 已新增的 campaign 能力与仍有差距

| 原版能力 | 当前状态 | 缺口 |
|---|---|---|
| Campaign coordinator | 已有（新增） | `policies/aspire_family/coordinator.py` 持久化 state/manifest，支持 resume |
| 多 task 调度 | 已有（campaign 模式） | `ASPIRE_CAMPAIGN_FILE` 管理多个 task；`TASK_FILE` 仍是单 task smoke |
| Debug/held-out protocol | 已有基础版 | 支持 debug、冻结 replay 和 held-out 输出；instance 由 manifest 映射到 trial index |
| Fix Loop | 部分已有 | 有 task barrier 和冻结 code replay；trace-driven actor 修复交互尚未完全复刻 |
| Evolutionary Search | 部分已有 | 有 K candidate、generation barrier、leaderboard 和可选并行；候选 mutation/selection 仍是简化骨架 |
| Candidate/instance 并行 | 已有可选实现 | `parallelism`/`gpu_ids` 启动独立 simulator subprocess；大规模 watchdog 仍需加强 |
| Task notebook | 部分已有 | campaign state/leaderboard 已有；统一 `task_analysis.md`/eliminated hypotheses 尚未完整产出 |
| Findings handoff | 部分已有 | 保存 job metadata；原版格式的 findings 语义总结和审查尚未完整自动化 |
| Skill admission/snapshot | 已有基础版 | 成功代码 extraction、JSON library、chunk/task snapshot；语义审核仍是简化规则 |
| Skill retrieval | 已有基础版 | frozen JSON promoted skills 会追加到后续 prompt；namespace 注入仍需显式安全配置 |
| Transfer/scaling eval | 部分已有 | 支持 frozen transfer；N=0/25/50/90 等论文级对照需按 15-task manifest 运行 |

### 5.3 当前 skill 开关在测试中代表什么

在类似 `outputs/aspire_open_airfryer/gpt-5.4/run_20260831_021034` 的运行中，即使 YAML 有：

```yaml
evolve_skill_library: true
skill_library_path: /home/lyt/benchmark_new/My_Project/outputs/shared/aspire_skills.json
```

如果 summary 是 `Task completed: 0`，则不会有成功 trial 的提取结果。单 trial smoke 仍不会自动启动跨 task campaign；只有通过 `ASPIRE_CAMPAIGN_FILE` 的 coordinator 模式，才会在阶段 barrier 提取成功代码、写 snapshot，并把冻结 snapshot 中已 promoted 的 skill 追加到后续 task 的 `initial_prompt`。namespace 注入仍需显式安全配置。因此“配置了 skill path”本身不能被解释为“本次评测已经使用或演化了 skill”。

## 6. 当前 15 个 task 没有 seed 时，哪些结论可以成立

原版 Fix Loop 和 transfer protocol 依赖可复现的 development/held-out instance。当前 RoboLab task 没有正式随机 seed 时，必须先定义统一的 **task instance** 概念，否则不能严谨地声称泛化。

### 6.1 推荐的 instance protocol

为每个 task 建立 manifest，例如：

```yaml
task_id: open_airfryer
task_file: robolab/tasks/open_airfryer.py
instances:
  debug: [open_airfryer__d01, open_airfryer__d02, open_airfryer__d03]
  validation: [open_airfryer__v01]
  heldout: [open_airfryer__h01, open_airfryer__h02]
instance_source: explicit_scene_config
```

instance 可以通过以下方式获得：

- 如果环境支持随机初始化：把 `instance_id` 映射为稳定 seed，并在 reset 时记录；
- 如果任务完全固定：显式保存物体位姿、机器人初始位姿、distractor 和场景版本；
- 如果暂时没有任何变化：允许重复同一个固定 instance，但指标只能叫 **repeated-instance robustness**，不能叫 held-out seed generalization。

每个 instance 必须记录：场景/任务版本、seed 或显式初始状态、tool/API contract hash、skill snapshot hash 和模型版本。

### 6.2 对 15 个 task 的现实路线

在尚未完成场景随机化时，最小可行路线是先做跨 task skill transfer，而不是伪造 seed 泛化：

```text
task_01–task_10：允许 Fix Loop/Evolutionary Search，产生 findings
→ coordinator 审核并生成冻结 snapshot L10

task_11–task_15：读取冻结 L10，只评测，不回写 L10
```

这可以回答“前 10 个任务发现的 skill 是否帮助后 5 个任务”。但它不能替代原版多 seed 泛化实验。后续应为每个 task 增加至少 debug、validation、held-out 三类可复现实例。

## 7. 同时评测 CaP-X 与 ASPIRE 的正确架构

不要在 `policies/aspire_family` 里重新复制 ASPIRE 的 trial、runner、Evolutionary Search 和 skill library。那会产生第二套难以验证的实现，并破坏“tool/API 由 RoboLab 评测系统定义”的边界。

推荐采用“统一外层、独立内部 backend”：

```text
scripts/run_evaluation.sh
  → scripts/evaluate.py
      → Unified Campaign Coordinator
          ├── architecture=capx
          │     → policies/capx_family/evaluate_lift2.py（原有核心逻辑）
          └── architecture=aspire
                → 原版 ASPIRE launch/runner/trial
                → 新增的 campaign/fix/evo/skill orchestration
```

统一层只负责：

- 读取 campaign YAML；
- 解析 architecture/protocol/task/instance/model；
- 为每个 job 分配独立输出目录和资源；
- 持久化 manifest、状态、时间戳、resume 信息；
- 统一汇总任务级和 campaign 级指标。

CaP-X backend 保持现有评测核心不动。ASPIRE backend 复用 `/home/lyt/benchmark_new/ASPIRE/aspire/sim/` 的 trial/runner，并在其外面增加等价的 coordinator 协议。这样不是“重写一套 ASPIRE”，而是把原版已有执行器嵌入你的 benchmark campaign。

建议入口仍然只有一个：

```bash
ARCHITECTURE=capx|aspire \
PROTOCOL=baseline|fix_loop|evosearch|skill_build|transfer \
CAMPAIGN_FILE=campaigns/lift2_15tasks.yaml \
bash scripts/run_evaluation.sh
```

单 task smoke 仍保留 `TASK_FILE=...`，用于快速验证 Isaac、tool、trace、视频和模型服务；它不能冒充完整 campaign。

当前三个真实 Lift2 task 的最小可运行 manifest 已提供在：
`campaigns/aspire_lift2_3tasks.yaml`。它使用 `chunk_size: 1`、`parallelism: 1`，先按
`apple_plate → open_airfryer` 构建并生成 `snapshot-N1/N2`，再用冻结的
`snapshot-N2` 评测 `open_drawer`。这适合先验证 coordinator、状态、输出、提取和
prompt 传递；由于每个 task 只有固定 trial index 1，不能把该运行解释为严格的
held-out seed 泛化或统计意义上的 skill transfer。

## 8. 建议的 ASPIRE campaign 状态和产物

### 8.1 coordinator 状态

最少要有一个可恢复的状态文件，例如：

```json
{
  "campaign": "aspire_robolab_lift2_v1",
  "architecture": "aspire",
  "protocol": "fix_loop",
  "tasks": {
    "open_airfryer": {
      "status": "stage1_done",
      "debug_instances": ["open_airfryer__d01"],
      "heldout_instances": ["open_airfryer__h01"],
      "selected_code": ".../fix_code.py",
      "findings": ".../findings.md",
      "skill_snapshot_in": "snapshot_0000",
      "skill_snapshot_out": "snapshot_0001"
    }
  }
}
```

状态至少覆盖：`pending → stage1_running → stage1_done → stage2_running → done/failed/blocked`。Stage 2 和 skill snapshot 必须有明确冻结标记，避免 held-out 结果污染修复或 library。

### 8.2 推荐目录

```text
outputs/<campaign>/<model>/<run_timestamp>/
  campaign.yaml
  campaign_state.json
  manifest.json
  task_001_open_airfryer/
    stage1_debug/
      instance_*/trial_*/...
      task_analysis.md
      findings.md
      fix_code.py
    stage2_heldout/
      instance_*/trial_*/...
      summary.json
    skill_admission.json
  skills/
    snapshot_0000.json
    snapshot_0001.json
  campaign_summary.json
```

每个 trial/worker 还应拥有独立的 trace、视频和 completion marker；最终可以在 campaign 层生成 combined summary/video，但不能让不同 worker 直接写同一文件。

## 9. 分阶段实现顺序（避免一次性重写）

### Phase 0：保留并验证单 trial smoke

继续使用现有单 task 命令，确认 headless、RoboLab tool contract、trace、视频和输出路径稳定。此阶段只验证执行内核。

### Phase 1：统一 campaign 外层（已接入基础版）

当前已实现基础版：

- 15-task manifest；
- instance ID/seed 记录；
- 独立输出目录；
- task queue、状态和 resume；
- CaP-X/ASPIRE backend 选择；
- 资源/GPU/worker 分配和 watchdog。

仍需在真实 15-task 运行中验证大规模 watchdog、失败恢复和资源回收。

### Phase 2：Fix Loop（当前为简化编排，待补齐）

当前 coordinator 已支持一次生成、development replay、冻结 code 和 held-out replay；还需加入原版 actor 的 trace-driven hypothesis、完整 `task_analysis.md`、结构化 `findings.md` 和 coordinator 审核。

### Phase 3：Evolutionary Search（当前为可运行骨架，待补齐原版 search）

当前 coordinator 已加入 K candidates、generation barrier、candidate × instance replay、leaderboard、可选 GPU 并行和上一代 best context；还需补齐原版的失败假设淘汰、真正差异化候选生成、top-k selection 和完整 Stage 2 选择规则。只允许 debug/validation 数据影响搜索，held-out 必须最后一次性使用。

### Phase 4：Skill Loop

当前已支持 JSON library、occurrence-based promotion、snapshot 和后续 prompt retrieval；还需加入原版 findings 驱动的结构化 admission、来源/版本/哈希审计，以及按工具安全策略决定的 namespace injection。

### Phase 5：Transfer 与论文级指标

实现冻结 snapshot 的后续 task evaluation，以及在有足够实例后进行 library-size scaling（可以使用 N=0/25/50/90 的原版形式；若只有 15 task，应明确报告为 N=0/5/10/15 或其他实际设计）。

## 10. 必须保留的审计边界

### 可以准确声称

> My_Project 已将原版 ASPIRE 的单 trial code-generation/execution loop 接入 RoboLab Lift2；tool contract、tool implementation、tool return 和 trace 仍由 RoboLab 评测系统定义，并且 CaP-X 核心评测路径保持独立。

### 目前不能声称

- 已复现原版论文完整 ASPIRE campaign；
- 已经完全复刻原版 coordinator 管理 15 个 task 和阶段；
- 已经完全复刻 Fix Loop 的 trace-driven debug/held-out 泛化协议；
- 已经完全复刻 Evolutionary Search 的 population/selection；
- 已经完成原版语义层面的跨 task skill accumulation、审核、snapshot 和 retrieval；
- 已经证明 ASPIRE 相对于 CaP-X 具有长期自进化能力。

### 最准确的当前命名

```text
ASPIRE-family RoboLab adapter + campaign orchestration (partial paper protocol)
```

目标完成后再称为：

```text
RoboLab unified CaP-X/ASPIRE campaign benchmark
```

## 11. 最终判断

只跑一次 `TOTAL_TRIALS=1`，或者把单 trial regeneration 上限调到 10，都没有跑通原版 ASPIRE 的完整评测；那只是执行内核 smoke。现在新增的 campaign 模式已经把 task-level 编排、阶段隔离、冻结 replay 和 snapshot 生命周期接起来，但确定性 coordinator 骨架还不能称为原版论文 runbook 的完全复刻。

但这不意味着需要把 ASPIRE 原代码库整个重写进 `aspire_family`。正确做法是：

```text
保留原版 ASPIRE trial/runner 作为执行内核
  + RoboLab adapter（已经存在）
  + 统一 campaign coordinator（新增）
  + Fix Loop protocol（新增）
  + Evolutionary Search orchestration（新增）
  + skill admission/snapshot/retrieval（新增）
  + 15-task instance protocol（新增）
```

这样既能保留 CaP-X 原有逻辑，又能在同一套任务、工具和输出审计体系下逐步补齐 ASPIRE 的任务级、候选级和跨任务闭环。只有当 campaign 能够真实地产生并恢复这些状态、隔离 debug/held-out 数据、调度并行环境、冻结和检索 skill snapshot 时，才可以称为完整 ASPIRE 评测。
