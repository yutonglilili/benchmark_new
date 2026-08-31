# CaP-X / ASPIRE 在 Lift2 上保留完整 Agent 架构的修改计划

版本：v1.0（2026-09-01）  
性质：实施前重审方案；本文件不代表相关代码已经完成修改  
适用项目：`/home/lyt/benchmark_new/My_Project`

## 0. 先给出结论

这次修改的目标不是测试 CaP-X 或 ASPIRE 的原版机器人环境，也不是在项目里重写一套“类似 CaP-X / ASPIRE”的简化 agent。最终必须满足：

```text
完整 CaP-X 或完整 ASPIRE Agent 架构
        -> 该架构的 Lift2 suite / ApiBase 适配层
        -> My_Project 的 Lift2ToolSession / BoundToolPool
        -> My_Project 的 robolab/agent_tools
        -> My_Project 的 IsaacLift2Runtime
        -> RoboLab / Isaac Lab 仿真环境中的 Lift2 机器人
```

需要进行的修改可以概括为三件事：

1. **CaP-X 不整仓恢复。**以当前 `policies/cap-x` 为工作基线，与 `/home/lyt/benchmark_new/cap-x` 做架构级审计。保留 Lift2 和项目 Tool API 适配；只修复有证据表明被删除、绕过或不可达的 agent 架构能力。参数和普通行为差异只登记，本阶段不改。
2. **ASPIRE 先整仓恢复。**不再沿着当前 `policies/ASPIRE` 的修改继续迭代；先用 `/home/lyt/benchmark_new/ASPIRE` 的干净原版重新建立 `policies/ASPIRE`，验证恢复后的源码基线，再以加法方式接入 Lift2 和项目 Tool API。
3. **两者只向生成代码暴露项目 Tool API。**CaP-X/ASPIRE 的原版 Franka、R1Pro、Robosuite、LIBERO、BEHAVIOR API 可以作为上游源码继续存在，但不得成为本 benchmark 中 agent 可调用的工具，也不得绕过 `BoundToolPool` 直接控制仿真。

最终成功标准不是“能调用一次原生 launcher”，而是：CaP-X 和 ASPIRE 各自完整的正式架构路径在 Lift2 上真实可达，架构中需要的候选生成、多轮修正、视觉反馈、技能库、协议阶段、快照/迁移、评测隔离等能力都由原架构负责；项目只负责环境、机器人、工具和结果桥接。

本计划不设计任务数量，不讨论 15 个任务、任务拆分比例或具体 seed 数量。任务清单和实例集合应由可配置 manifest 提供，不能写死进 agent 架构。

---

## 1. 不可协商的边界

### 1.1 固定目录结构

正式运行使用的两套源码必须位于：

```text
/home/lyt/benchmark_new/My_Project/policies/cap-x
/home/lyt/benchmark_new/My_Project/policies/ASPIRE
```

外部原版目录只作为校准源：

```text
/home/lyt/benchmark_new/cap-x
/home/lyt/benchmark_new/ASPIRE
```

不得把正式方案改回“运行 My_Project 之外的 ASPIRE/CaP-X checkout”。也不得只在 `policies/capx_family` 或 `policies/aspire_family` 中重新实现原架构，然后把 vendored 原版当作装饰性依赖。

### 1.2 机器人和环境边界

- 正式 benchmark 只运行 Lift2。
- 环境由 My_Project 的 RoboLab / Isaac Lab 代码创建。
- 机器人动作 schema、相机、坐标系、TCP、任务 reset/success、实例映射由 My_Project 拥有。
- 不要求 Franka、R1Pro、LIBERO、Robosuite 或 BEHAVIOR 环境能在本 benchmark 中运行。
- 原版机器人/模拟器代码是否可安装，必须与“agent 架构是否完整”分开记录。

### 1.3 Tool API 边界

生成代码可见的工具必须来自：

```text
task.agent_tools
  -> robolab.agent_tools.resolve_tool_selection(...)
  -> robolab.agent_tools.BoundToolPool
  -> Lift2ToolSession
  -> family-specific ApiBase adapter
  -> 生成代码中的公开函数
```

必须禁止：

- 向 agent 注册原版 Franka/R1Pro/LIBERO/BEHAVIOR 控制 API；
- 在 CaP-X 或 ASPIRE 内复制一套感知、抓取、IK、导航或底层控制实现；
- 通过 `env`、`APIS`、`low_level_env`、runtime 对象或 `__getattr__` 泄漏后端控制能力；
- 让两个 family adapter 自己决定一套与任务 `agent_tools` 不一致的工具集合；
- 为了省依赖而替换原生 agent loop、协议状态机或技能逻辑。

### 1.4 Agent 架构边界

“允许适配”与“禁止修改”的分界如下：

| 类型 | 是否允许 | 说明 |
| --- | --- | --- |
| 仿真环境创建、Lift2 reset/step/render | 允许 | 属于环境适配 |
| `ApiBase` 到 `BoundToolPool` 的薄转换 | 允许 | 只转换接口，不实现工具语义 |
| 相机帧格式、录像、artifact 路径转换 | 允许 | 不改变 agent 决策 |
| task/instance 到 reset 参数的映射 | 允许 | 必须真实消费 manifest 中的实例 |
| 原架构默认不支持外部 suite 时增加通用注册点 | 有条件允许 | 默认行为必须保持原样，并有上游回归测试 |
| 多轮、ensemble、VDM、skill、RL 的控制流 | 禁止重写或简化 | 必须使用 CaP-X 原生实现 |
| Coordinator/Actor、Fix Loop、EvoSearch、promotion、snapshot/transfer | 禁止重写或简化 | 必须使用 ASPIRE 官方协议与脚本语义 |
| 为适配 Lift2 改变重试、轮数、timeout、worker 数 | 当前禁止 | 先登记为参数差异，不在本阶段修改 |
| 删除不适用于 Lift2 的原版 agent 能力 | 禁止 | 可以不默认开启，但必须仍可达或明确给出依赖状态 |

完整架构不等于一次运行同时打开所有互斥开关。正确要求是：每个官方架构组件都有独立、可配置、可验证的 Lift2 路径；不能因为默认配置关闭某项功能，就把该功能的源码、入口或协议删掉。

---

## 2. 正确的所有权和依赖方向

```text
policies/cap-x                       policies/ASPIRE
CaP-X 原生架构                       ASPIRE 原生架构
├── CaP-Gym/Bench 接口语义           ├── native launch/runner/trial
├── CaP-Agent0                       ├── Coordinator / Actor runbooks
│   ├── multi-turn                   ├── Fix Loop
│   ├── image/video differencing     ├── Evolutionary Search
│   ├── parallel ensemble            ├── skill review / promotion
│   └── skill libraries              ├── snapshot / transfer
├── CaP-RL / GRPO                    └── debug / validation / frozen eval
└── runner/serving/web/artifacts
          |                                      |
          | 原生架构调用各自的 Lift2 适配点       |
          +-------------------+------------------+
                              v
             policies/capx_family 或 policies/aspire_family
             ├── Isaac App 启动和 suite 注册
             ├── task / instance / output 桥接
             └── family-specific ApiBase 薄适配
                              |
                              v
                     robolab/eval/tool_session.py
                              |
                              v
                    robolab/agent_tools/BoundToolPool
                              |
                              v
          My_Project 的 perception / navigation / grasp / motion tools
                              |
                              v
                    IsaacLift2Runtime -> Lift2 仿真
```

反向依赖也必须受控：

- `robolab` 不得 import CaP-X/ASPIRE 的 agent 状态机；
- 两套 agent 不得拥有 My_Project 工具的真实实现；
- 两个 family adapter 不得互相 import；
- CaP-X 不得借用 ASPIRE 的协议，ASPIRE 不得借用 CaP-X 的 launcher；
- benchmark 汇总可以读取两者标准化结果，但不能替代它们的原生 trial/protocol recorder。

---

## 3. 当前基线和本次重审发现

### 3.1 原版来源

| 项目 | 校准源 | 当前可记录的来源信息 |
| --- | --- | --- |
| CaP-X | `/home/lyt/benchmark_new/cap-x` | 该目录属于父仓库 `/home/lyt/benchmark_new`，当前父仓库 HEAD 为 `db88bd6d2af5c8761735eb4994412388fc3f1a0a`；实施时还要记录 cap-x 子树内容 manifest |
| ASPIRE | `/home/lyt/benchmark_new/ASPIRE` | 独立 Git checkout，当前 HEAD 为 `7ba73d3bcac8f6b6d4a7d67ed4040988f768d282` |

不能只写一个 commit 就认为比较可复现。实施前应对参与比较的源码文件生成 SHA-256 manifest，并单独记录 submodule、空目录、软链接、未安装依赖和忽略项。

### 3.2 当前 CaP-X 的初步差异范围

排除 `.git`、缓存、`uv.lock` 和第三方目录内容后，当前 `policies/cap-x` 相对校准源的差异集中在：

```text
capx/envs/runner.py
capx/envs/tasks/base.py
capx/envs/trial.py
capx/integrations/__init__.py
capx/integrations/franka/control.py
capx/utils/launch_utils.py
capx/utils/parallel_eval.py
capx/web/session_manager.py
```

Lift2 新增内容为：

```text
capx/envs/simulators/lift2_robolab.py
capx/envs/tasks/lift2/
capx/integrations/lift2/
```

这些差异不能被整体判定为错误。录像保存、环境关闭、项目结果输出、Lift2 注册、禁止后端全局变量等属于适配候选；多轮上限、重试次数、Web timeout 属于参数差异；只有让原生 agent 组件被删除、替换或在 Lift2 正式入口中不可达的差异，才属于本轮需要修复的架构损失。

### 3.3 当前 ASPIRE 的初步差异范围

当前 `policies/ASPIRE` 相对干净原版只有以下两个源码文件不同：

```text
aspire/sim/cap/envs/launch.py
aspire/sim/cap/envs/trial.py
```

但真正严重的问题不只在 vendored 树内部。项目当前还有：

```text
policies/aspire_family/coordinator.py
```

它自行实现了 `skill_build`、`fix_loop`、`evosearch`、snapshot/transfer 和 winner selection。它不是原版 ASPIRE 的 Coordinator/Actor 工作流，不能继续作为正式 ASPIRE 评测入口。当前 `scripts/run_evaluation.sh` 和 `policies/aspire_family/README.md` 仍把它接入正式流程，也必须随 ASPIRE 重建一起修正。

当前 coordinator 写入的 `ASPIRE_INSTANCE_IDS` 没有任何下游代码消费；原生 runner 仍按 trial index/reset seed 运行。因此，现有 campaign 文件中写了实例列表，并不等于实际运行了这些实例。

---

## 4. CaP-X：只做架构审计，不整仓回退

### 4.1 CaP-X 本阶段目标

本阶段先回答一个严格的问题：

> 与 `/home/lyt/benchmark_new/cap-x` 相比，当前 `policies/cap-x` 是否删除、替换、绕过或封死了任何 CaP-X agent 架构组件？

本阶段不做以下事情：

- 不把 `policies/cap-x` 整体替换成原版；
- 不恢复原版 Franka/R1Pro 工具作为 benchmark agent API；
- 不因数值不同就修改 timeout、重试、多轮上限或 worker 数；
- 不因某功能在默认 YAML 中关闭，就直接认定它已被删除；
- 不在审计结论出来前重构当前 Lift2 launcher。

### 4.2 必须建立的组件清单

组件清单至少覆盖：

| 上游组件 | 审计问题 | Lift2 上要求的证据 |
| --- | --- | --- |
| CaP-Gym code-execution 环境接口 | 原生 reset/observation/code execution/reward 是否仍被使用 | Lift2 env 通过原生 `CodeExecutionEnvBase` 跑通 |
| CaP-Bench 的单轮/多轮和视觉 grounding 配置面 | 配置能力是否仍存在且未被入口硬编码抹除 | 各代表模式能解析并进入原生 trial |
| CaP-Agent0 multi-turn | `REGENERATE`/`FINISH` 和多 code block 是否仍由原生逻辑处理 | 至少一次真实多轮 trace |
| image differencing | 前后图像和 VDM feedback 是否进入原生决策 prompt | 生成对应 feedback/artifact |
| video differencing | turn frame range 和 video VDM 是否在 Lift2 多相机上可用 | 独立配置运行和非空反馈 |
| visual feedback | 原始视觉反馈分支是否仍可选择 | 独立配置到达该分支 |
| 单模型 parallel ensemble | 候选生成和 synthesis 是否仍由原生 ensemble 逻辑负责 | 候选数、响应和 synthesis artifact |
| 多模型 ensemble | 3-model 路径是否可配置，是否被 wrapper 降级成单模型 | 3 组模型配置解析及原生调用证据 |
| auto-synthesized/evolving skill library | skill 注入、提取、保存是否在 Lift2 路径可达 | skill 前后快照和成功代码提取证据 |
| offline skill-library compilation | 官方脚本是否仍保留并能读取 Lift2 artifacts | dry-run/fixture 产出 |
| native launch/runner/trial | wrapper 是否真正调用原生入口 | 调用栈/测试 sentinel 和原生 summary |
| batch/parallel worker | namespace workaround 是否让 worker/setup/teardown 不可达 | 多 worker 兼容性测试；资源受限时至少进程级 fixture |
| model/perception serving launchers | 是否被删除或被 wrapper 永久绕过 | import/config/dry-run 能力清单 |
| Web UI / async runner | 是否仍存在，参数差异是否仅为配置 | import 和静态路由测试 |
| CaP-RL / VeRL / GRPO | 训练入口、reward adapter、rollout 数据接口是否仍存在 | 依赖可用性报告及最小 Lift2 rollout/reward smoke |

CaP-RL 是 CaP-X 官方四个顶层组件之一，不能因为正式 inference 入口暂时不训练就从“完整架构”审计中消失。若训练依赖尚未安装，状态应记录为“源码存在、依赖未满足”，而不是错误地写成“已验证完整”。

### 4.3 组件可达性矩阵

每个组件只能落入以下一种状态，并附源码路径、入口、配置和测试证据：

```text
A. 在 Lift2 正式路径中存在且可达
B. 源码存在，但当前 Lift2 入口未暴露/被硬编码关闭
C. 源码和入口存在，但当前机器缺少可选依赖
D. 只属于原版机器人/模拟器实现，与 Lift2 agent 架构无关
E. 确实被删除、替换、短路或改变了 agent 架构语义
```

处理规则：

- `A`：保留，不改。
- `B`：先判断它是否是完整架构要求；若是，增加 Lift2 可配置入口，不能重新实现功能。
- `C`：保留源码并给出安装/隔离方案；不能以 import 失败为由删功能。
- `D`：记录但不恢复到 agent 可见 API。
- `E`：才进入 CaP-X 代码修复清单，修复必须以最小 diff 恢复原生路径。

### 4.4 当前差异的初步分类和参数账本

下表是实施前的初步分类，不是最终修复决定：

| 文件/位置 | 当前差异 | 初步类别 | 本阶段动作 |
| --- | --- | --- | --- |
| `capx/envs/trial.py` | `MULTITURN_LIMIT`：原版 `10`，当前 `5` | 参数差异，可能影响评测预算 | 记录，不修改 |
| `capx/envs/runner.py` | `MAX_TRIAL_RETRIES`：原版 `3`，当前 `1` | 参数差异，可能影响鲁棒性 | 记录，不修改 |
| `capx/web/session_manager.py` | code block timeout：原版 `180s`，当前 `120s` | Web 参数差异 | 记录，不修改 |
| `policies/capx_family/evaluate_lift2.py` | 正式入口固定 `num_workers=1` | 运行参数/Isaac 资源约束 | 记录，不修改 |
| `lift2_capx.yaml` | ensemble 开、image diff 开、visual/video feedback 关、multimodel 默认关 | 默认 feature profile | 记录；分别检查各能力是否仍可配置 |
| `capx/envs/trial.py` | task complete/terminated/reward=1 后提前退出 | 控制流行为差异 | 重点审计是否只避免成功后的无效轮次；暂不修改 |
| `capx/envs/tasks/base.py` | 增加 `expose_backend_globals`，Lift2 设为 false | Tool API 安全边界适配 | 默认值保持上游语义时可保留；增加负向测试 |
| `capx/envs/runner.py`、`trial.py` | 多相机录像、失败录像、close/teardown | 生命周期和 artifact 适配 | 证明不改变 agent 决策后保留 |
| `capx/utils/parallel_eval.py` | worker teardown hook | 资源释放适配 | 运行回归后保留 |
| `capx/utils/launch_utils.py` | benchmark 结果 JSON | 项目结果桥接 | 确认不替代原生 summary 后保留 |
| `capx/integrations/__init__.py` | 注册 `Lift2ToolPoolApi` | 加法适配 | 保留；验证正式配置只暴露该 API |
| `capx/integrations/franka/control.py` | 移除 PyRoKi import | 原版机器人实现差异 | 记录潜在 Franka 回归；不因其与 Lift2 无关而冒充 agent 架构损失 |
| `evaluate_lift2.py` 顶部 | 注入最小 `capx.envs.simulators`/`capx.integrations` namespace | 依赖隔离，存在遮蔽组件风险 | 专项检查它只跳过原版机器人 eager import，没有遮蔽 Agent0/skill/RL/serving |
| manual code mode | 主动关闭 ensemble 和 differencing | 手写程序模式语义 | 记录，不将 manual smoke 当完整 Agent0 验证 |

参数账本应扩展为机器可读文件，至少包含：

```text
parameter
upstream_value
current_value
source_file
effective_entrypoint
reason_if_known
architecture_impact
decision = frozen_for_now
```

除非后续单独确认评测参数，否则本轮架构修复不得顺手把账本中的值改回原版。

### 4.5 什么才算 CaP-X 架构损失

满足以下任一条件才归类为架构级问题：

- 原版实现文件、class、函数或正式入口被删除；
- wrapper 用自定义推理/技能/ensemble 实现替代了原生实现；
- Lift2 正式入口硬编码关闭某组件，且没有独立配置方式重新启用；
- namespace/package 注入导致原生 agent 模块错误解析或不可 import；
- 原生 runner/trial 的状态、prompt、trace、skill 或 reward 数据在 adapter 中被截断，导致下游组件不能工作；
- 原生组件看似存在，但没有任何 Lift2 entrypoint 能到达；
- 为适配 Tool API 修改了候选选择、对话轮次状态机、skill admission 或 RL 算法语义。

以下情况本身不算架构损失：

- 工具函数名称和实现换成项目 Tool API；
- 原版机器人 API 在 Lift2 配置中不注册；
- Lift2 坐标/图像/录像格式转换；
- 为避免生成代码绕过 Tool API 而隐藏 backend globals；
- 某可选组件因依赖未安装而暂时不能执行，但源码、入口和依赖说明完整；
- 某互斥功能在默认配置中关闭，但可以通过正式配置单独运行。

### 4.6 CaP-X 审计阶段的停检门槛

在组件矩阵、参数账本和 source/dependency inventory 完成前，不改 `policies/cap-x` 的上游文件。审计完成后，只为状态 `E` 或必须从 `B` 恢复可达性的项目提出逐文件补丁；每个补丁必须说明恢复了哪个上游组件，并有失败前/成功后的测试。

---

## 5. ASPIRE：先恢复干净原版，再做加法适配

### 5.1 为什么不能继续修改当前 vendored ASPIRE

当前 `policies/ASPIRE` 已经在核心 `launch.py` 和 `trial.py` 上产生分叉，而外层 `policies/aspire_family/coordinator.py` 又复制了一套简化协议。如果继续打补丁，很容易得到：

```text
ASPIRE native trial runner
  + My_Project 自定义 coordinator
  + 部分官方 runbook 名称
  != 完整原版 ASPIRE
```

因此 ASPIRE 的第一步必须是建立可证明的干净基线，而不是保留当前两个核心文件的修改。

### 5.2 恢复前只提取适配知识，不继承架构修改

恢复前记录以下当前有效信息，供恢复后重新实现最小适配：

- Isaac App 必须先于 RoboLab/ASPIRE 环境 import 启动；
- task 文件中的 `agent_tools` 需要在 Isaac 启动前静态校验；
- `Lift2ToolSession` 的创建、episode begin/termination/close 生命周期；
- 多相机录像接口和统一 artifact 路径；
- `Lift2ToolPoolApi` 如何从 `BoundToolPool` 导出函数和文档；
- Lift2 task instruction、action schema、renderer、device 配置；
- 当前 `RoboLabLift2Env.__getattr__` 会泄漏完整 backend，不能照搬；
- `ASPIRE_INSTANCE_IDS` 当前未生效，不能照搬其表面接口。

只提取这些环境事实，不复制当前自定义 coordinator 的状态机、winner selection、skill promotion 或 snapshot 规则。

### 5.3 干净恢复步骤

实施时按以下顺序恢复：

1. 生成当前 `policies/ASPIRE` 的文件清单、SHA-256 manifest 和 diff 报告，作为可追溯证据。
2. 确认 `/home/lyt/benchmark_new/ASPIRE` 位于预期 commit，记录其 Git 状态和 submodule 状态。
3. 在临时目录从干净原版建立 staging tree；复制时排除 `.git`、`__pycache__`、`*.pyc`、本地输出和运行时缓存，但不排除源码、runbook、脚本、license、配置或正常第三方占位内容。
4. 用 staging tree 替换 `policies/ASPIRE` 的源码内容，不从旧树覆盖任何同名 `launch.py`、`trial.py` 或协议文件。
5. 对干净源和 vendored 基线生成同规则 manifest；要求逐文件 hash 一致、文件集合一致。
6. 在增加 Lift2 文件前，先运行原版 ASPIRE 的静态测试/import 测试，证明恢复基线本身成立。
7. 将这个状态标记为 `ASPIRE_UPSTREAM_BASELINE`，后续所有 Lift2 修改必须出现在单独的 additive-delta 清单中。

验收不能只依靠 `diff -qr` 的空输出，因为缓存、软链接和 submodule 可能被忽略。至少同时保存：文件 manifest、Git 来源、忽略规则、submodule 状态和测试结果。

### 5.4 恢复后允许增加的 Lift2 suite

建议的 vendored ASPIRE 内部结构为：

```text
policies/ASPIRE/aspire/sim/
├── cap/envs/simulators/lift2_robolab.py
├── cap/envs/tasks/lift2/
│   ├── __init__.py
│   └── lift2_behavior.py
├── cap/integrations/lift2/
│   ├── __init__.py
│   └── control.py
├── env_configs/lift2/
│   ├── lift2_baseline.yaml
│   └── lift2_agent.yaml
├── .claude/lift2/
│   ├── CLAUDE.md
│   ├── api-reference.md
│   ├── run-baseline.md
│   ├── fix-loop/
│   ├── evosearch/
│   ├── zeroshot-transfer/
│   ├── inference-time-scaling/
│   ├── library-size-scaling/
│   └── skills/
└── scripts/lift2/
```

准确文件名应服从恢复后的官方 registry 和目录惯例。上面的结构表达所有权，不授权复制不适用于 Lift2 的硬编码命令。

Lift2 suite 中的 Python 代码只负责：

- 注册 Lift2 low-level env 和 `CodeExecutionEnvBase` 子类；
- 注册唯一的 `Lift2ToolPoolApi`；
- 将 task/instance/config 转换给 `IsaacLift2Runtime`；
- 适配 observation、reward、termination、相机帧和 recorder；
- 保持 ASPIRE 原生 launch/runner/trial 调用链。

它不得实现 Coordinator、Actor、Fix Loop、EvoSearch、skill promotion 或 snapshot 协议。

### 5.5 ASPIRE 的“完整架构”必须包含什么

ASPIRE 的完整执行不等于只调用：

```python
from aspire.sim.cap.envs.launch import main
```

原生 launcher 只覆盖 trial execution layer；完整协议还分布在 `.claude/<suite>/` 的 coordinator/actor runbook 和 `scripts/<suite>/` 的 replay、validation、promotion、progress、evaluation 脚本中。

Lift2 正式 suite 必须为下列能力建立官方风格路径：

| ASPIRE 能力 | 保留要求 |
| --- | --- |
| native launch/runner/trial | 原样负责代码生成、多轮、timeout/retry、trace、video、summary |
| Baseline | 使用官方 baseline 语义，不经过自定义 campaign coordinator |
| Coordinator / Actor | 保留任务分派、actor 工作目录、findings/task analysis、回收结果等职责 |
| Fix Loop | 保留失败诊断、候选修复、开发阶段和冻结评测阶段 |
| Evolutionary Search | 保留候选群体、代际 barrier、差异化候选、评价和 winner 选择语义 |
| Skill admission/promotion | 保留语义审查、通用性要求、promotion 记录，而非“成功代码自动全部提取” |
| Snapshot / zero-shot transfer | 保留冻结快照、只读消费和 source/target 隔离 |
| Inference-time scaling | 若官方 registry 提供该模式，Lift2 路径必须能按官方职责运行 |
| Library-size scaling | 保留不同冻结快照的隔离评测，不允许评测中修改 library |
| Progress/resume | 使用官方状态和 artifact 约定，不能用简化 `campaign_state.json` 冒充 |
| Debug/validation/frozen evaluation | 数据集合来自 manifest，但阶段隔离语义必须保留 |

每个 Lift2 runbook 或脚本必须在文件头记录它适配自哪个官方 suite/协议文件。不能把 LIBERO、BEHAVIOR 和 Robosuite 中互不兼容的 seed、相机、场景命令拼成一套新协议。应先选择语义最匹配的官方来源，再只替换以下环境相关内容：

```text
suite 名称
task/instance manifest 读取方式
Lift2 launcher 命令
Tool API 文档
artifact 路径
RoboLab success/replay 接口
```

Coordinator/Actor 分工、阶段转换、candidate evolution、skill review、冻结评测等 agent 语义不得改写。

### 5.6 当前自定义 coordinator 的处理

`policies/aspire_family/coordinator.py` 不再作为正式入口。实施时应：

- 从 `scripts/run_evaluation.sh` 删除对 `python -m policies.aspire_family.coordinator` 的正式分支；
- 更新 `policies/aspire_family/README.md`，把完整实验入口指向 vendored ASPIRE 的 Lift2 runbook/官方风格 scripts；
- 删除该 coordinator，或在过渡期改成明确报错的 legacy stub；不得静默继续运行；
- 停止把 `campaigns/aspire_lift2_*.yaml` 解释成 ASPIRE 官方协议；如仍需 manifest，只保留 task/instance 数据，不保留自定义 agent 状态机字段；
- 更新所有分析文档，不能再把 `skill_build`、`fix_loop`、`evosearch` 字符串分支当作完整 ASPIRE 的证据。

### 5.7 生成代码只暴露项目 Tool API

原版 `CodeExecutionEnvBase` 默认把 `env` 和 `APIS` 放进生成代码全局命名空间；当前 `RoboLabLift2Env.__getattr__` 又把任意属性转发给完整 backend。这与“agent 只能使用项目 Tool API”冲突。

恢复后采用默认兼容、Lift2 显式收紧的方式：

1. 为 ASPIRE code-execution config 增加一个默认保持原版行为的 namespace policy，或增加等价的最小 hook。
2. 原版 suite 的默认行为不变；Lift2 suite 显式关闭 `env` 和 `APIS` backend globals。
3. 公开工具函数仍由原生 executor 绑定，但函数集合只能来自 `Lift2ToolPoolApi.functions()`。
4. 移除 `RoboLabLift2Env.__getattr__` 的无限转发，改为 ASPIRE recorder 和 env protocol 所需的显式方法。
5. 增加负向测试，证明生成代码不能访问 backend、sim、scene、ground truth、直接 joint/action 接口。

这是 Tool API 暴露边界适配，不是对 ASPIRE 推理或协议架构的修改。新增开关必须默认保持上游语义，并对原版 suite 做回归测试。

### 5.8 task instance 必须真实映射

不再使用“写环境变量但无人消费”的做法。应增加正式 adapter contract：

```text
protocol manifest 中的 instance id
  -> Lift2 suite job descriptor
  -> ASPIRE trial id 与 instance id 的显式映射
  -> RoboLab reset(options={instance...}) 或等价公开接口
  -> trial artifact 中同时记录 trial id 和真实 instance id
```

映射测试必须用非连续、非从 0/1 开始的 instance id，以防实现只是把 trial index 当 seed。这里不规定实例数量。

---

## 6. 两套 agent 共用的项目 Tool API 设计

### 6.1 唯一工具语义来源

以下项目代码是工具语义和生命周期的唯一来源：

```text
robolab/agent_tools/
robolab/eval/tool_session.py
configs/agent_tools/
robolab/core/runtime/isaac_lift2.py
```

CaP-X/ASPIRE 侧只保留极薄适配：

```python
class Lift2ToolPoolApi(FamilyApiBase):
    def __init__(self, env):
        self._pool = env.get_tool_session().bound_tools

    def functions(self):
        return dict(self._pool.functions())

    def combined_doc(self):
        return render_from_bound_tool_specs(self._pool)
```

具体实现要复用项目已有的公共文档渲染能力；若当前没有，应在 `robolab/agent_tools` 增加一次，而不是让两个 adapter 各自维护格式化逻辑。

### 6.2 两个 agent 的工具集合一致性

同一个 task/instance/config 下，CaP-X 与 ASPIRE 必须得到相同的：

- canonical tool ids；
- 公开函数名；
- Python signature；
- doc/summary；
- privilege 标记；
- service 依赖；
- episode lifecycle；
- termination 后调用行为。

family profile 只能验证该 agent family 支持这些项目工具，不能悄悄删工具或替换实现。若两者因原生执行器限制确实需要不同包装，差异必须只在 transport 层，并有合同测试证明工具语义等价。

### 6.3 Tool API 与 agent 架构能力不能混淆

视觉 differencing、ensemble、multi-turn、skill library、Fix Loop 或 EvoSearch 都是 agent 架构能力，不是机器人 Tool API。它们可以读取项目工具产生的 observation/artifact，但不能被塞进 `robolab/agent_tools`。

相反，移动、感知、抓取、IK、放置、相机采集等是项目工具能力，不应在 CaP-X/ASPIRE 的 agent 模块中重写。

---

## 7. 逐文件修改方案

下面是预计修改面。CaP-X 上游文件只有在架构审计证明必要时才修改，因此该部分不是预授权的批量改动清单。

### 7.1 CaP-X 及其项目入口

| 路径 | 计划动作 |
| --- | --- |
| `policies/cap-x/**` | 先生成完整 upstream diff、组件矩阵、参数账本和依赖 inventory；禁止整仓覆盖 |
| `policies/cap-x/capx/envs/runner.py` | 审核 retry、teardown、失败录像；只保留不改变 agent 语义的生命周期适配 |
| `policies/cap-x/capx/envs/tasks/base.py` | 审核 backend globals 开关；保持上游默认，Lift2 设置为仅工具暴露 |
| `policies/cap-x/capx/envs/trial.py` | 审核 multi-turn 上限、提前结束、多相机和 skill hook；参数不改，确认原生 Agent0 分支仍完整 |
| `policies/cap-x/capx/integrations/**` | 保留 Lift2 注册；原版 robot API 不进入 Lift2 config；记录 Franka 源码差异 |
| `policies/cap-x/capx/utils/parallel_eval.py` | 验证 teardown 不改变调度/结果后保留 |
| `policies/cap-x/capx/utils/launch_utils.py` | 将项目 benchmark JSON 保持为附加输出，不替代官方 summary |
| `policies/cap-x/capx/web/session_manager.py` | timeout 只进入参数账本，不改 |
| `policies/capx_family/evaluate_lift2.py` | 审核最小 namespace 注入；保留 Isaac 启动、task 注册和原生 `run_capx` 调用；为被证明不可达的官方组件增加配置透传 |
| `policies/capx_family/lift2_capx.yaml` | 作为默认 profile；另建代表性 feature configs/tests，而非把全部互斥功能强行同时打开 |
| `policies/capx_family/tool_adapter.py` | 保持为 `ApiBase` 到 `BoundToolPool` 的薄适配；统一文档渲染 |
| `policies/capx_family/bridge.py` | 只提供 Lift2 runtime 桥接，不承载 agent 逻辑 |

### 7.2 ASPIRE vendored 树

| 路径 | 计划动作 |
| --- | --- |
| `policies/ASPIRE/**` | 先从干净原版整体恢复并做 hash identity 验证 |
| `policies/ASPIRE/aspire/sim/cap/envs/tasks/base.py` | 恢复后只增加默认兼容的 execution namespace hook/policy；原版 suite 行为不变 |
| `policies/ASPIRE/aspire/sim/cap/envs/simulators/lift2_robolab.py` | 新增 Lift2 low-level adapter，只调用项目 runtime/session |
| `policies/ASPIRE/aspire/sim/cap/envs/tasks/lift2/` | 新增原生 `CodeExecutionEnvBase` suite 注册和明确的 instance 映射 |
| `policies/ASPIRE/aspire/sim/cap/integrations/lift2/` | 新增唯一 `Lift2ToolPoolApi` 注册，不复制工具实现 |
| `policies/ASPIRE/aspire/sim/env_configs/lift2/` | 新增 Lift2 原生配置，API 列表只能包含项目 adapter |
| `policies/ASPIRE/aspire/sim/.claude/lift2/` | 按明确的官方来源适配 Coordinator/Actor、Fix Loop、EvoSearch、transfer/scaling runbooks |
| `policies/ASPIRE/aspire/sim/scripts/lift2/` | 按官方脚本职责增加 replay、validation、promotion、progress、frozen eval 等 Lift2 版本 |
| `policies/ASPIRE/aspire/sim/tests/` | 增加 Lift2 registration、namespace、protocol artifact 和 upstream-default 回归测试 |

### 7.3 项目外层 ASPIRE 入口

| 路径 | 计划动作 |
| --- | --- |
| `policies/aspire_family/evaluate.py` | 收缩为 Isaac 启动、task/config 解析、suite 注册和原生 launcher 调用；不实现完整实验协议 |
| `policies/aspire_family/bridge.py` | 删除无限 `__getattr__`；显式实现 ASPIRE env/recorder 所需接口；消费真实 instance mapping |
| `policies/aspire_family/tool_adapter.py` | 薄适配 `BoundToolPool`；若 vendored suite 已拥有唯一实现，则这里只做稳定 import/re-export，避免双实现 |
| `policies/aspire_family/tool_profile.py` | 只做项目工具兼容校验，不自行决定 protocol 能力 |
| `policies/aspire_family/aspire_lift2.yaml` | 迁移或收缩为 vendored Lift2 config 的入口；避免形成第二套配置真相 |
| `policies/aspire_family/coordinator.py` | 从正式路径移除；最终删除或改为明确失败的 legacy stub |
| `policies/aspire_family/README.md` | 重写运行说明，区分单 trial smoke 和完整官方 ASPIRE 协议 |
| `scripts/run_evaluation.sh` | 移除自定义 coordinator 分支；路由到单 trial 或 vendored 官方 Lift2 workflow |
| `campaigns/aspire_lift2_*.yaml` | 不再承载自定义协议状态机；必要时只保留通用 task/instance manifest |
| `paper/aspire_original_vs_myr_project_gap_analysis.md` | 修正把自定义 campaign 当完整 ASPIRE 的结论，或标注为历史分析 |

### 7.4 共享项目代码和测试

| 路径 | 计划动作 |
| --- | --- |
| `robolab/agent_tools/` | 保持唯一工具 registry；必要时增加共享 API 文档渲染/contract introspection |
| `robolab/eval/tool_session.py` | 明确 episode、termination、close 和 artifact 生命周期，供两套 adapter 共用 |
| `robolab/core/runtime/isaac_lift2.py` | 只修环境协议缺口，不引入 agent-specific 分支 |
| `tests/` | 增加架构 reachability、工具等价、权限负测、instance mapping 和真实 Lift2 smoke |
| 新增审计 artifacts | 保存 CaP-X 矩阵、参数账本、ASPIRE upstream/additive manifests 和验收报告 |

---

## 8. 验证方案和验收测试

### 8.1 源码完整性

- ASPIRE 干净恢复点与原版 source manifest 完全一致。
- Lift2 适配后生成 additive-delta manifest；每个改动都能归属到 suite、Tool API、安全或 artifact 适配。
- CaP-X 生成 upstream/current 分类 diff；所有差异均有 `architecture`、`integration`、`parameter`、`original-platform` 或 `dependency` 标签。
- 对 CaP-X/ASPIRE 的原生测试分别运行，确保默认上游行为没有因 Lift2 开关改变。

### 8.2 Tool API 合同测试

对同一个 task 建立两个 agent session，断言：

```text
CaP-X exposed function names == ASPIRE exposed function names
CaP-X signatures            == ASPIRE signatures
CaP-X canonical tool ids    == ASPIRE canonical tool ids
CaP-X docs                  == ASPIRE docs（允许纯格式差异时需规范化）
```

还必须断言：

- resolved API config 中没有 Franka/R1Pro/LIBERO/BEHAVIOR API；
- tool callable 的最终绑定对象来自同一 `BoundToolPool`；
- task 未声明工具、声明重复工具或越权工具时 fail closed；
- episode 结束后继续调用工具会被拒绝；
- adapter 不包含感知/IK/抓取/导航实现。

### 8.3 后端权限负向测试

在两套生成代码环境中尝试访问：

```text
env
APIS
low_level_env
_backend
sim
scene
joint/action manager
ground-truth object pose
```

正式 Lift2 配置必须失败，且正常项目工具仍可调用。该测试验证 API 暴露边界，不宣称 Python `exec` 已成为系统级安全沙箱。

### 8.4 CaP-X 架构测试

按互斥 feature 分开测试，至少包括：

1. 原生 single-turn trial。
2. 原生 multi-turn `REGENERATE`/`FINISH`，产生多 code block trace。
3. image differencing。
4. video differencing，多相机 frame range 非空。
5. visual feedback。
6. 单模型 parallel ensemble 的候选和 synthesis。
7. 多模型 ensemble 的各模型候选和 synthesis。
8. skill library 注入、成功后提取、保存和下次消费。
9. offline skill compilation fixture。
10. native batch/worker setup/teardown。
11. serving/Web/async 入口的 import/config smoke。
12. CaP-RL 的 Lift2 rollout/reward 最小 smoke；若依赖缺失，输出明确的 dependency-blocked 报告，不能记为通过。

每项测试都要证明进入的是 `policies/cap-x` 原生实现，而不是 family wrapper 的替代实现。可以在测试中对原生函数设置 sentinel/spy，或检查原生独有 artifact。

### 8.5 ASPIRE 架构测试

测试分两层：

**Execution layer：**

- vendored 原生 launch/runner/trial 调用链；
- 多轮、timeout/retry、trace、video、summary；
- Lift2 reset/reward/termination/instance mapping；
- 只暴露项目 Tool API。

**Protocol layer：**

- Baseline 不经过自定义 coordinator；
- Coordinator 能按官方职责分派 Actor，并读取真实 findings/task analysis；
- Fix Loop 保留开发、诊断、修复和冻结评测阶段；
- EvoSearch 产生多候选、代际记录、评价和 winner artifact；
- skill promotion 有 review/admission 记录，不是成功代码无条件进入库；
- snapshot/transfer 对快照只读，source/target 阶段不串写；
- resume/progress 从官方 artifact/state 恢复；
- library/inference scaling 读取明确的冻结输入并输出可追溯结果。

协议测试先使用小型 fixture 验证状态转换和 artifact，再至少选取一个真实 Lift2 task 做端到端 smoke。测试规模不写死进架构。

### 8.6 instance mapping 测试

使用例如 `instance_ids = [7, 42, 105]` 这样的非连续 fixture，检查：

- 每个 trial 实际 reset 的 instance 与 manifest 一致；
- retry 仍使用同一 instance；
- resume 不重复已完成 instance；
- artifact 同时记录 protocol job、trial id 和 instance id；
- CaP-X 与 ASPIRE 使用同一 mapping contract。

### 8.7 真实 Lift2 端到端验收

对两套 agent 分别保存：

```text
resolved config
source revision/manifests
task + instance identity
tool ids/signatures/docs
agent prompts/responses
candidate/ensemble/protocol artifacts
executed code blocks
tool trace
reward/success/termination
videos
native summary
project benchmark result
```

只要 native summary 和项目 result 不一致，就视为桥接失败，不能用项目汇总覆盖原生证据。

---

## 9. 最容易改错的地方

### 9.1 把“完整架构”误解为“必须暴露原版机器人 API”

这是最需要避免的反向误解。完整的是 CaP-X/ASPIRE 的 agent 决策和实验协议；机器人能力必须替换为 My_Project 的 Lift2 Tool API。恢复 Franka/R1Pro API 到 agent prompt 反而违反要求。

### 9.2 把“调用原生 launcher”误认为“完整 ASPIRE”

ASPIRE 的 Coordinator/Actor 和实验协议大量存在于 `.claude` runbook 与 suite scripts 中。只复用 `launch.py` 仍然只是 execution layer。

### 9.3 保留自定义 coordinator，只换名字或 import

如果正式入口最后仍进入 `policies/aspire_family/coordinator.py` 的 `skill_build/fix_loop/evosearch` 分支，就仍是简化重实现，不是原版 ASPIRE。

### 9.4 ASPIRE 恢复时把旧修改重新覆盖回去

不能先复制原版，再为了“保留功能”把当前 `launch.py`、`trial.py` 覆盖回去。有效的 Lift2 事实要以新 suite/adapter 重新接入，架构文件以原版为基准逐项增加最小 hook。

### 9.5 CaP-X 看到 diff 就整仓恢复

当前 CaP-X 已有必要的 Lift2、Tool API、安全、录像和 Isaac 生命周期适配。整仓恢复会重新暴露后端、失去多相机和资源清理，并破坏 Lift2 正式路径。

### 9.6 在架构审计中顺手改参数

`10 -> 5`、`3 -> 1`、`180 -> 120`、`num_workers=1` 和默认 feature flags 都会影响结果，但用户要求先记录不改。参数决策必须与架构修复分开提交。

### 9.7 把默认关闭等同于组件不存在

visual feedback、video differencing、multimodel 等可以默认关闭；关键是有正式配置可以到达原生实现，并通过独立测试。反过来，YAML 中写 `true` 也不能证明实现真实可达。

### 9.8 namespace 依赖隔离遮蔽了原生组件

CaP-X 当前通过最小 namespace 避免 eager import 原版模拟器/API。这可能是合理隔离，也可能意外改变 package 初始化和注册。必须用模块解析、入口和实际 feature trace 验证，不能凭注释判断。

### 9.9 ASPIRE backend 泄漏

仅把配置中的 `apis` 改成 `Lift2ToolPoolApi` 不够；若生成代码仍有 `env` 或可无限转发的 wrapper，它仍可能绕过项目工具。

### 9.10 在 agent repo 中复制项目工具

一旦 CaP-X 和 ASPIRE 各有一份 `move_hand`、`grasp_object` 或 perception wrapper 的真实语义，两个 agent 就不再面对同一 API，也会产生难以追踪的 benchmark 偏差。

### 9.11 把 task 数量、split 或 seed 写入协议实现

ASPIRE 官方 runbook 的固定数字是原 suite 实验设计，不应未经分析照搬；也不能发明新的固定数字。Lift2 适配应从 manifest 读取集合，同时保留 debug/validation/frozen evaluation 的隔离语义。

### 9.12 把不同官方 suite 的协议片段随意拼接

LIBERO、BEHAVIOR、Robosuite 的命令和环境事实不同。每个 Lift2 workflow 必须注明主要上游来源，保留该协议职责，只替换环境依赖。

### 9.13 只验证 import，不验证真实可达

源码存在、模块能 import、YAML 有开关，都不足以证明完整架构。必须产生该组件独有的状态转换、调用 trace 或 artifact。

### 9.14 把缺少第三方依赖写成组件被删除

CaP-X 的 LIBERO-PRO、B1K、Contact-GraspNet、Curobo、Robosuite、VeRL 等第三方目录/依赖状态需要单独盘点。空 submodule、未安装 extra 和源码被删是三种不同情况；只有与 Lift2 架构能力相关的依赖缺口才进入修复。

---

## 10. 实施顺序和 Stop/Go Gate

### Phase 0：冻结证据和边界

产物：

- 两个原版来源的 revision/status/submodule 记录；
- 当前两个 vendored tree 的 hash manifest；
- 当前项目工作树状态；
- 明确的忽略规则；
- 本文档作为修改边界。

**Gate 0：**任何人都能从记录中复现“原版 vs 当前”的文件集合，才能继续。

### Phase 1：CaP-X 纯审计

产物：

- 组件清单；
- A/B/C/D/E reachability matrix；
- 参数账本；
- source/dependency/submodule inventory；
- 每个疑似架构损失的最小复现。

**Gate 1：**没有证据归类为 `E` 的文件不允许因“看起来不同”而修改；参数保持冻结。

### Phase 2：ASPIRE 干净恢复

产物：

- 恢复前 diff/manifest；
- 原版 staging tree；
- 恢复后的 byte-identity 报告；
- 原版静态/import 测试结果。

**Gate 2：**`policies/ASPIRE` 在任何 Lift2 增量前必须与干净源一致。

### Phase 3：共享 Lift2 / Tool API contract 固化

产物：

- task -> tool ids -> `BoundToolPool` 的单一解析路径；
- 两个 adapter 的等价合同测试；
- backend privilege 负测；
- instance mapping contract；
- runtime/session 生命周期测试。

**Gate 3：**两个 agent 对同一 task 暴露相同项目工具，且都不能绕过工具层。

### Phase 4：CaP-X 架构损失修复

只修 Phase 1 中确认的 `E`，以及完整架构要求下必须从 `B` 变为 `A` 的条目。每个补丁单独验证，不触碰参数账本。

**Gate 4：**CaP-X 所有要求组件为 `A`，或有诚实的 `C` 依赖阻塞记录；不能残留未经处理的 `E`。

### Phase 5：ASPIRE 加法式 Lift2 execution suite

产物：

- Lift2 simulator/task/integration/config；
- 原生 launch/runner/trial 端到端运行；
- namespace 收紧；
- 多相机/artifact/instance 适配；
- additive-delta manifest。

**Gate 5：**单 trial 使用完整原生 execution layer，只暴露项目工具，原版 suite 默认行为仍通过回归。

### Phase 6：ASPIRE 官方风格完整 protocol suite

产物：

- Lift2 Coordinator/Actor runbook；
- baseline、Fix Loop、EvoSearch、promotion、snapshot/transfer、scaling 路径；
- 对应 scripts、fixture、resume/progress 和 artifact tests；
- 自定义 coordinator 从正式路径移除。

**Gate 6：**每项能力均能追溯到官方协议来源，并产生原协议要求的状态/artifact；不能由 family wrapper 冒充。

### Phase 7：双 agent 真实 Lift2 验收

产物：

- CaP-X 完整能力分项运行报告；
- ASPIRE execution/protocol 分项运行报告；
- Tool API 等价和 privilege 报告；
- native/project 结果一致性报告；
- 未安装可选依赖清单。

**Gate 7：**满足下一节全部最终标准后，才能声明代码库已经改好。

---

## 11. 最终验收标准

只有同时满足以下条件，才可以称为完成：

1. 正式源码仍位于 `policies/cap-x` 和 `policies/ASPIRE`。
2. 两者正式运行都只使用 Lift2、RoboLab/Isaac 环境和项目 `BoundToolPool`。
3. 生成代码可见的函数全部来自 task-selected `robolab/agent_tools`，不存在 backend/ground-truth 绕过。
4. CaP-X 没有未经处理的架构级删除、替换或不可达组件；参数差异保持原值并有完整账本。
5. CaP-X 的多轮、视觉/视频 differencing、ensemble、skill、batch/serving/Web 及 CaP-RL 等能力均有可达性证据或明确依赖状态。
6. ASPIRE 从指定干净原版恢复，所有后续差异都有 additive 适配理由。
7. ASPIRE 正式路径使用官方 native execution layer 和官方风格 Coordinator/Actor 协议，不再使用项目自定义简化 coordinator。
8. ASPIRE 的 Fix Loop、EvoSearch、skill review/promotion、snapshot/transfer、阶段隔离和 resume/progress 均在 Lift2 上有运行证据。
9. task/instance 由 manifest 提供并真实进入环境 reset，不依赖无人消费的环境变量。
10. 两个 agent 对同一 task 的工具名称、签名、文档、权限和生命周期一致。
11. 原生 summary、trace、video、skill/protocol artifacts 和项目 benchmark result 全部保留且相互一致。
12. 所有无法运行的能力都明确标记为源码缺失、依赖缺失或环境限制，不能用 import 成功或配置存在冒充完成。

本方案的核心约束可以压缩成一句话：

> **替换的是机器人、仿真环境和 Tool API；保留并真实运行的是 CaP-X 与 ASPIRE 各自完整的 Agent 架构。**
