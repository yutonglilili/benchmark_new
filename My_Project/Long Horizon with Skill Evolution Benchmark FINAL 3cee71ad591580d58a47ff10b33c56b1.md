# Long Horizon with Skill Evolution Benchmark

## 最终实验与实现计划（ASPIRE 对齐版）

本文定义一个可复现的长程家庭机器人 benchmark，用于比较 CaP-X、ASPIRE 和 Ours。核心原则是严格区分：

1. **任务级学习（debug/evolution）**：agent 在一个任务的一组 debug seeds 上调试、修复或进行 Evolutionary Search，产出一个 task-level program 及可复用 skill finding。
2. **跨任务 Skill Evolution**：多个 source task 共享一个 Skill Library；任务完成后由 coordinator 按确定顺序审核并提交 validated skills，后续任务读取新 snapshot。
3. **冻结泛化测试**：在 held-out task 上只生成一次 program，冻结 library 和 program 后跨多个 test seeds 执行；不得在每个 test seed 上重新让 agent 修复代码。

这一定义与 ASPIRE 论文的实验语义一致。seed 是环境实例变化，不是独立的永久学习任务；积累的主要单位是 task-level validated repair，而不是单个 seed。

## 1. 研究问题与比较原则

本 benchmark 研究三个问题：

- **同任务跨 seed 泛化**：少量 debug 实例学到的 program 能否在同一任务的 held-out 实例上稳定执行？
- **跨任务技能迁移**：单技能任务学到的 skill 能否帮助组合任务，组合任务学到的 skill 能否帮助未见长程任务？
- **长程组合与记忆**：在多房间、多阶段、抽屉/门/抓取/导航连续交互中，架构能否保持中间状态、恢复失败并完成后续阶段？

CaP-X、ASPIRE、Ours 必须使用相同任务、场景、seed manifest、API、debug/test split、生成预算和超时。若某方法允许每个测试 seed 重新生成代码，必须单独报告为 **adaptive track**；不得与一次生成后冻结执行的 **frozen-program track** 混为一个分数。

## 2. 三层系统架构

```text
Deterministic Campaign Scheduler
  ├─ 任务顺序、task phase、debug/test seeds
  ├─ 并行度、wave/barrier、断点恢复
  └─ Skill Library snapshot / freeze / 结果记录

ASPIRE/CaP-X/Ours Task Runner
  ├─ 单任务内 agent 对 debug seeds 调试或 Evolutionary Search
  ├─ 生成 task-level final program
  └─ 输出 success、final code、findings、trace

Execution Runtime
  ├─ Isaac Sim 环境与 seed reset
  ├─ 可选单 GPU 单进程多环境（num_envs=N）
  └─ 每个 env 独立 agent context、tool session、artifact、partial reset
```

Claude/LLM 只负责当前 task/trial 的代码生成、trace 诊断和候选程序搜索；不负责 benchmark 的任务编排、seed 分配、library 版本切换或 GPU 资源决策。Evolutionary Search 仍保留 agent 提出候选程序的能力，但候选执行由 runner/runtime 完成。

## 3. 场景与资产划分

| Scene | 用途 |
|---|---|
| F1-A、F1-B | 16 个 source task 的训练房型/布局；大型家具固定 |
| F2-A、F2-B、F3-A、F3-B | 9 个 held-out frozen task 的新房型/布局；前 16 个任务不可见 |

大型家具位置、桌高和资产型号在 manifest 中锁定。seed 只改变经过验证的局部因素：小物体位置（工作面区域内 ±3 cm）、物体根坐标朝向小扰动（原则上 ±10°）、抽屉/门位置 ±3 cm、初始开合度、光照，以及导航机器人合法起点/朝向。不得通过改变根层级、缩放或非合同范围的旋转制造大幅位移。

资产登记表沿用 O01–O10（可抓物体）、C01–C06（开放目标）、D01–D05（prismatic/抽屉及空气炸锅抽拉仓）、H01–H05（门类资产）和 NAV01–NAV04；正式运行前必须填写真实路径、交互根 prim 和 spawn region。

## 4. Seed 与 trial 语义

每个 task 的 manifest 必须显式记录：`task_id`、`scene_id`、`asset_ids`、`debug_seed_ids`、`test_seed_ids`、`phase`、`library_snapshot`。benchmark seed 与 ASPIRE 内部 trial 编号解耦；trial id 使用：

```text
<method>__<phase>__<task_id>__seed_<NN>__attempt_<K>
```

同一 task 的 debug seeds 用于 task-level program 修复/搜索；成功的最终程序在 test seeds 上固定执行。失败重试必须记录 attempt，不得覆盖原始 artifact。

## 5. Skill Library 版本与提交规则

Skill Library 是跨 source task 共享的、版本化的只读 snapshot。每个 task runner 只读取其启动时指定的 snapshot，并输出候选 findings；不能在并行执行中直接写共享文件。

推荐提交流程：

```text
一组 source tasks 使用 snapshot L_k
    ↓
各 task 完成 debug/evolution，输出 final code + findings
    ↓
coordinator 按固定 task_id 顺序审核 API 合规性、debug 验证和可迁移性
    ↓
统一生成 snapshot L_{k+1}
```

“一组”可以是一个 task，也可以是若干并行 task；批次大小是调度参数，不是论文规定的固定数字。任何 frozen test 阶段都设置 `evolve_skill_library=false`、`library_writable=false`，并校验 snapshot hash 不变。

## 6. Stage 1：12 个 Atomic Skill Source Tasks

12 个任务共享同一个全局 library，按确定的 task 顺序依次或分批并行运行。每个任务使用一组 debug seeds（建议 12 个）和一组 task-level validation seeds（建议 6 个，用于选择/确认最终 program）；validation 不会产生新的 agent 修复。task 完成后提交 validated findings，再启动后续 task。

| 类别 | IDs | 任务覆盖 |
|---|---|---|
| Pick & Place | P1–P3 | 开放桌面、受限容器、cubby 内放置 |
| Drawer/Prismatic | D1–D3 | 抽屉开、抽屉关、空气炸锅抽拉仓 |
| Door | H1–H3 | 微波炉、柜门、冰箱门开关 |
| Navigation | N1–N3 | 单房间短距、家具绕行、跨房间 |

P1–P3、D1–D3、H1–H3、N1–N3 的资产、目标和随机项沿用原登记表；关键定义是每个 task 只在 debug split 上进行 agent/evolution，完成后形成一个 task-level final program 和 findings，而不是对每个 seed 形成独立 library 版本。

建议调度：4 个 env slot 可在同一 task 的 debug seeds 间复用；若同时运行多个 task，所有 task 必须读取同一 `L_k`，在 task barrier 后统一 admission。为了严格复现 ASPIRE，默认使用 task-level barrier，而不是让某个完成更快的 task 私自改变 library。

## 7. Stage 2：4 个 Composite Skill Source Tasks

Stage 2 从 `library_snapshot_single_12` 开始，继续向同一个全局 library 提交新 skills。它与 Stage 1 使用相同的学习机制，区别只在任务长度、技能组合和状态依赖。

| ID | 技能链 | 研究目的 |
|---|---|---|
| C1 | Drawer Open → Pick → Drawer Close → Place | 局部抽屉与抓放连续调用 |
| C2 | Door Open → Pick → Door Close → Place | 门类交互与抓放组合 |
| C3 | Prismatic Open → Pick → Close → Local Navigation → Door Open → Place → Door Close | 同房间跨工作区长程组合 |
| C4 | Door Open → Pick → Door Close → Cross-room Navigation → Drawer Open → Place → Drawer Close | 跨房间、阶段记忆与恢复 |

每个组合 task 建议使用 8 个 debug seeds 和 6 个 task-level validation seeds。C1–C4 完成后生成最终 accumulation snapshot：

```text
library_snapshot_single_12
    → library_snapshot_single_plus_composite_16 (最终冻结库)
```

## 8. Stage 3：9 个 Frozen Held-out Tasks

完成 C4 后冻结最终 library。9 个任务只使用 F2/F3 新房型和 held-out 资产；每个任务启动一次 agent/program generation，随后在多个 test seeds 上执行同一个固定 program。默认每任务 24 个 test seeds（F2-A/B、F3-A/B 各 6），如资源受限可预先锁定为 12，但不得在运行中改变。

| 类别 | IDs | 覆盖 |
|---|---|---|
| 单技能泛化 | T1–T4 | 新物体/容器、抽屉、门、导航 |
| 同房间组合 | T5–T6 | Prismatic/Door + Pick + Navigation |
| 跨房间长程 | T7–T9 | 新资产、多房间、多物体、完整组合 |

冻结阶段必须满足：

- `library_snapshot` hash 对所有 test seeds 相同；
- `evolve_skill_library=false`；
- 不读取后续任务结果；
- 不对单个 test seed 进行代码修复、候选搜索或额外 task-specific skill admission；
- 一个 task 的 final program 在该 task 全部 test seeds 上保持不变。

## 9. Evolutionary Search 的正确嵌入位置

Evolutionary Search 是 task runner 内部的搜索机制，不是 campaign 的替代品：

```text
task τ + debug seeds + library L_k
    ↓
agent 生成 K 个候选 program
    ↓
execution runtime 执行 candidate × debug seed
    ↓
汇总 reward/trace，agent 生成下一代
    ↓
达到阈值或预算耗尽
    ↓
在 validation seeds 验证最佳 program
    ↓
输出 final program + validated findings
```

一个 iteration 的 candidate jobs 必须共享固定 `L_k`，并在 generation barrier 后再生成下一代；不能因某个 env 先完成就混入下一代。若使用单 GPU 单 Isaac Sim 多环境，4 个 env slot 只是执行 candidate-seed jobs 的资源池，不改变搜索代际和 task-level library 语义。

## 10. 方法对比与实验 Track

正式报告两个 track：

### Frozen-program track（主 track）

所有方法在 debug seeds 上完成各自允许的学习/搜索后，每个 task 只保留一个 final program；在 validation/test seeds 上固定执行。该 track 直接对应 ASPIRE 的 task-level generalization 协议。

### Adaptive-agent track（补充）

允许每个 seed 重新调用 agent 或进行 retry，单独报告 token、时间和成功率。该 track 用于比较在线适应能力，不得与主 track 的 frozen 分数合并。

必须报告：task success、阶段 success、debug→held-out 泛化落差、首个失败阶段、恢复成功率、每 task token/time、以及跨任务 library size 曲线（无库、12-task 库、16-task 库）。

## 11. Ours 的可检验贡献与消融

Ours 不应只声称“总体分数更高”，而应验证具体机制：

1. **跨任务记忆/Skill retrieval**：无库、12-task library、16-task library。
2. **长程状态记忆**：移除中间状态/阶段记忆，观察 C/T 任务的级联失败。
3. **失败经验检索**：移除 trace/failure memory，比较恢复成功率和重复失败率。
4. **任务分解与阶段规划**：移除显式长程分解，比较完成子技能数量和最终成功。
5. **单环境与多环境运行一致性**：`num_envs=1/2/4` 下固定 seed 重跑，验证结果和 artifact 不变。

核心假设是：Ours 的优势应体现在组合任务的技能顺序、状态保持、失败恢复和 frozen held-out 泛化，而不是仅靠更多 test-time retry。

## 12. 并行执行方案

目标方案 B 为单 GPU、单 Isaac Sim 进程、多个独立环境槽位：

```text
Campaign Scheduler
    ├── env_0: task/seed job + AgentContext_0
    ├── env_1: task/seed job + AgentContext_1
    ├── env_2: task/seed job + AgentContext_2
    └── env_3: task/seed job + AgentContext_3
```

每个环境必须独立保存 observation、conversation、generated code、tool session、timeout/retry、video 和输出目录；支持 `reset(env_ids=[...])` 的 partial reset。波内允许槽位复用，波间必须 barrier。第一实现阶段可先用 ASPIRE 原生多 worker 验证 campaign/snapshot 语义，再抽取共享 MultiEnv Runtime，最后接 ASPIRE 与 CaP-X adapter；不得修改核心 agent prompt、tool contract 或工具实现来实现调度。

## 13. 预定实验量

若采用当前默认规模：

- Stage 1：12 × (12 debug + 6 validation) = 216 task trials；
- Stage 2：4 × (8 debug + 6 validation) = 56 task trials；
- Stage 3：9 × 24 frozen test = 216 executions；
- 每种方法主 track 合计 488 次 execution（Evolutionary Search 的 K 候选执行另按 candidate-seed job 计数）；
- 开发期 fast-dev 和 mini-evolution 不计入正式 benchmark，必须与正式输出目录隔离。

若将 frozen test 改为每任务 12 seeds，应在 manifest、统计表和所有方法中同时改动，不能只减少某一种方法的测试量。

## 14. 正式运行前锁定与验收

必须锁定：

1. F1/F2/F3 场景文件及大型家具布局；
2. O/C/D/H/N 资产真实路径、交互根 prim 和 spawn region；
3. seed manifest 与 debug/validation/test split；
4. Lighting preset、开合度范围、位置/朝向扰动范围；
5. 每个 task 的目标 predicate 与成功定义；
6. 方法的模型、API、token/time budget、retry policy；
7. library snapshot 命名、hash、admission 顺序和冻结规则。

验收测试包括：相同 seed 可复现；不同 seed 确实改变合同允许的根坐标状态；partial reset 不影响其他 env；并行完成顺序不影响 library snapshot；frozen 阶段 snapshot hash 不变；同一 task 的 test seeds 使用同一 final program；所有 artifact 按 task/seed/env/attempt 隔离。

## 15. 最终科学结论的边界

如果只实现“每个任务内部 seed 分波并更新库”，该实验可以称为 seed-level adaptation benchmark，但不能称为完整 ASPIRE reproduction。只有在多个 source task 共享、版本化并持续提交 Skill Library，随后对 held-out task 生成一次 program 并冻结跨 seed 测试时，才能声称复现 ASPIRE 的核心实验语义。

本计划因此保留 12 个单 skill、4 个组合 skill 和 9 个最终测试任务，但将它们统一定义为：

```text
12 个 atomic source tasks
    → 共享 library 持续积累
4 个 composite source tasks
    → 在前一 snapshot 上继续跨任务积累
最终冻结 library
    → 9 个 held-out long-horizon tasks
    → 每任务一次 program generation，跨 seeds 固定执行
```

这既保留你的长程家庭任务研究定位，也使与 ASPIRE 的跨任务技能演化、task-level program 泛化和 frozen transfer 结果具有可比性。
