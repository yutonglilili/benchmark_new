# Benchmark 系统与 Agent Family 解耦重构方案

## 1. 目标与边界

本方案将项目重构为“Benchmark 系统负责实验，Agent Family 负责适配”的架构。

Benchmark 系统拥有以下职责：

- 统一任务定义、任务发现和任务选择；
- 统一场景注册、环境启动、reset 和 episode 生命周期；
- 统一观测采集、动作/工具执行和成功判定；
- 统一视频、轨迹、工具调用、错误和性能数据记录；
- 统一多任务、多 trial、断点恢复、汇总和比较；
- 通过稳定的 Family 接口接入 CaP-X、ASPIRE、Pi0 以及未来架构。

Agent Family 不拥有 Benchmark 任务，不直接决定环境启动流程，也不定义最终的成功率统计协议。Family 只负责将某一种 Agent 架构接入 Benchmark。

目标调用形式：

```bash
python -m robolab.benchmark \
  --architecture capx \
  --task-file robolab/tasks/apple_plate.py \
  --num-runs 3

python -m robolab.benchmark \
  --architecture aspire \
  --task-file robolab/tasks/apple_plate.py \
               robolab/tasks/open_drawer.py \
  --num-runs 3
```

同一个 Benchmark task 必须能够在多个 family 上运行。切换 `--architecture` 只改变 Agent 适配层，不改变任务、环境、成功判定和结果协议。

## 2. 当前状态与需要纠正的问题

当前仓库已经完成 ASPIRE 代码并入主仓库的工作：

- `policies/ASPIRE` 已不再是独立 Git 仓库；
- 主仓库索引中已将原 ASPIRE gitlink 替换为普通文件；
- CaP-X 原代码位于 `policies/cap-x`；
- 现有 CaP-X Lift2 入口位于 `policies/capx_family/evaluate_lift2.py`；
- 现有 Pi0 入口位于 `policies/pi0_family/evaluate_lift2.py`；
- 项目自身的 Tool Pool、任务文件和 Lift2 runtime 位于 `robolab/`。

当前仍存在的架构问题：

1. CaP-X evaluator 自己负责较多环境注册、runtime 初始化和配置生成逻辑。
2. ASPIRE 原生代码使用自己的 YAML 作为任务入口，无法直接复用 `robolab/tasks/*.py`。
3. 不同 family 的 evaluator 生命周期不一致。
4. Benchmark 核心、Agent 适配层和 Agent 原生 runtime 之间没有稳定的公共协议。
5. 输出目录、结果字段和多任务调度方式尚未完全统一。

本方案不要求删除或重写 ASPIRE/CaP-X 原始实现。它们应被封装为 backend，由统一 Benchmark Runner 调用。

## 3. 目标架构

```text
robolab/benchmark/
├── task.py              # 统一任务协议
├── task_loader.py       # 从 task 文件加载任务
├── registry.py          # task/family 注册
├── context.py           # episode 和 agent 上下文
├── observation.py       # 统一观测协议
├── action.py            # 统一动作/工具调用协议
├── family.py            # AgentFamilyAdapter 抽象接口
├── runner.py            # 统一 Benchmark 生命周期
├── results.py           # 统一结果文档和汇总
└── cli.py               # 统一命令行入口

policies/
├── capx_family/
│   ├── adapter.py       # CaP-X Family 实现
│   ├── config_bridge.py # BenchmarkTask -> CaP-X config
│   ├── runtime.py       # CaP-X 生命周期封装
│   └── tool_adapter.py  # CaP-X API 适配
├── aspire_family/
│   ├── adapter.py       # ASPIRE Family 实现
│   ├── config_bridge.py # BenchmarkTask -> ASPIRE 内部 config
│   ├── runtime.py       # ASPIRE skill/repair/search 封装
│   └── tool_adapter.py  # ASPIRE API 适配
└── pi0_family/
    └── adapter.py       # Pi0 Family 实现

policies/ASPIRE/          # ASPIRE 原始代码，作为隔离 backend
policies/cap-x/           # CaP-X 原始代码，作为隔离 backend
```

依赖方向必须保持为：

```text
Benchmark Core  --->  Family Adapter  --->  Agent Backend
      │                    │                  │
      └── RoboLab runtime  └── tool bridge    └── CaP-X / ASPIRE / Pi0
```

禁止以下反向依赖：

```text
Benchmark Core -> capx
Benchmark Core -> aspire.sim.cap
Task file      -> capx_family
Task file      -> aspire_family
RoboLab core   -> policies.*
```

## 4. 统一任务协议

### 4.1 `BenchmarkTask`

现有 `robolab/tasks/*.py` 继续作为用户层任务入口。建议逐步规范为显式的任务对象或满足协议的模块：

```python
class BenchmarkTask:
    task_id: str
    instruction: str | dict[str, str]
    scene_id: str
    agent_tools: tuple[str, ...]
    action_mode: str
    success_condition: str
    episode_config: EpisodeConfig
    metadata: dict[str, object]
```

任务文件只声明任务，不引用任何 Agent family。示例：

```python
task_id = "apple_plate"
scene_id = "apple_plate"
instruction = "把苹果放到盘子里。"
agent_tools = (
    "lift2.get_env_observation@1",
    "lift2.segment_sam3_text_prompt@1",
    "lift2.sample_grasp_pose@1",
    "lift2.grasp_object@1",
    "lift2.navigate_to_pose@1",
)
success_condition = "apple_on_target_plate"
```

### 4.2 任务协议的约束

- `agent_tools` 必须是任务拥有的显式 allowlist；
- 任务不得通过 family 名称裁剪工具；
- 未知工具、重复工具和空工具列表必须 fail closed；
- 成功判定必须属于 Benchmark/环境侧；
- instruction 可以有多个 variant，但 variant 由统一 Runner 选择；
- 任务元数据可描述 suite、难度、对象、场景和随机种子策略；
- 任务文件不能导入 `capx`、`aspire` 或任意 Agent 实现。

### 4.3 任务与 backend 的映射

ASPIRE 或 CaP-X 如需内部配置，必须由 Family 的 `config_bridge.py` 在运行时生成：

```text
BenchmarkTask
    -> FamilyConfigBridge
    -> backend-specific runtime config
```

backend 配置是内部实现细节，不是用户传给 Benchmark CLI 的任务入口。

## 5. 统一 Family 接口

建议在 `robolab/benchmark/family.py` 定义如下协议：

```python
class AgentFamilyAdapter(Protocol):
    family_id: str

    def supported_tool_ids(self) -> frozenset[str]:
        ...

    def validate_task(self, task: BenchmarkTask) -> None:
        ...

    def create_agent(self, context: AgentContext) -> AgentHandle:
        ...

    def reset_episode(self, agent: AgentHandle, context: EpisodeContext) -> None:
        ...

    def act(
        self,
        agent: AgentHandle,
        observation: Observation,
    ) -> AgentOutput:
        ...

    def close(self, agent: AgentHandle) -> None:
        ...
```

实际实现可将 `act` 拆分为 `observe`, `plan`, `execute`，但对 Benchmark Runner 暴露的行为必须稳定。

### 5.1 `AgentContext`

```python
@dataclass(frozen=True)
class AgentContext:
    task: BenchmarkTask
    episode_id: str
    tool_session: BoundToolPool
    output_dir: Path
    instruction: str
    device: str
    seed: int
```

Family 可从 context 获取项目工具和任务上下文，但不能自行替换任务成功判定或环境生命周期。

### 5.2 `AgentOutput`

统一输出至少支持以下几类：

```python
@dataclass
class AgentOutput:
    kind: Literal["tool_call", "action_chunk", "done", "failure"]
    tool_call: ToolCall | None = None
    action_chunk: np.ndarray | None = None
    done: bool = False
    error: str | None = None
    raw: object | None = None
```

CaP-X 的代码执行和 ASPIRE 的 skill/repair 执行最终必须能够转换成 Benchmark 可记录的 tool call、动作或终止状态。

## 6. 统一 Benchmark Runner

`robolab/benchmark/runner.py` 是整个系统唯一的实验生命周期拥有者。

每个 episode 的标准流程：

```text
load BenchmarkTask
       │
validate task and family tool support
       │
register scene / create environment
       │
create project ToolSession
       │
create AgentFamily context and agent
       │
reset environment and agent
       │
┌──────┴──────────────────────────────┐
│ collect observation                  │
│ family.act(...)                      │
│ execute tool call/action             │
│ record trace/video/metrics            │
│ check success/timeout/safety          │
└───────────────┬─────────────────────┘
                │
        finalize episode result
                │
        close agent and environment
```

Runner 需要统一处理：

- task 文件列表；
- task/tag 过滤；
- `num_envs`、`num_runs`、adaptive sampling；
- 随机种子和 episode ID；
- headless、renderer、camera 和 recording 设置；
- timeout、异常、重试和中断恢复；
- 每 episode 与每 task 的结果汇总；
- family 和 backend 版本记录。

Family 不得再自行启动第二套 Benchmark 主循环。Family 的 native runner 如必须使用，应由 adapter 封装成 Runner 可控制的 backend session，并将生命周期回调交还给统一 Runner。

## 7. CaP-X Family 改造方案

### 7.1 保留内容

- `policies/cap-x/capx` 原始实现；
- CaP-X 的代码生成、ensemble、skill library 和 API 机制；
- 现有 Lift2 Tool Pool adapter 的工具映射语义。

### 7.2 必须迁移的内容

将 `policies/capx_family/evaluate_lift2.py` 中的职责拆开：

- 环境注册、RoboLab runtime、ToolSession 创建：迁移到 Benchmark Core；
- CaP-X 参数和模型请求：迁移到 `CapXFamilyAdapter`；
- CaP-X config 生成：迁移到 `capx_family/config_bridge.py`；
- 输出目录和结果归档：由统一 Runner 控制；
- 原脚本保留为兼容 wrapper，最终只负责调用统一 CLI。

CaP-X 只能通过项目生成的 Tool Pool 和统一 task allowlist 工作，不能直接读取项目内部 backend 状态。

## 8. ASPIRE Family 改造方案

### 8.1 保留内容

- `policies/ASPIRE/aspire/sim/cap` 原始代码；
- ASPIRE 的 coordinator/actor、trace、repair、skill library 和 evolution 机制；
- ASPIRE 自己的第三方依赖和 suite backend。

### 8.2 用户入口改为 Benchmark task

ASPIRE family 不应要求用户传入 ASPIRE 原生 YAML。用户只传：

```text
robolab/tasks/<task>.py
```

ASPIRE 原生配置由 `AspireConfigBridge` 根据统一任务生成或选择。映射至少包括：

- instruction；
- scene/backend 类型；
- 可用 API/tool allowlist；
- seed 和 trial 数量；
- output directory；
- perception/motion 服务地址；
- visual feedback 和 video 设置；
- skill library snapshot 或 replay 模式。

### 8.3 ASPIRE 与 RoboLab 环境的边界

需要先明确两种可行模式：

1. **RoboLab-native 模式**：ASPIRE actor 直接使用 RoboLab Tool Pool 和 RoboLab environment，由 ASPIRE 只提供 memory/repair/search。
2. **ASPIRE-backend 模式**：Benchmark Runner 仍拥有 task/episode/结果协议，但该 episode 的底层环境由 ASPIRE backend 创建。此时必须实现统一 observation、trace 和 success result bridge。

第一阶段建议先实现 RoboLab-native 模式，以确保 CaP-X 与 ASPIRE 在同一 Lift2 任务上的比较公平；ASPIRE 原生 Robosuite/LIBERO/BEHAVIOR 支持作为额外 suite backend 接入，不改变 Benchmark task 层协议。

## 9. Family 注册与 CLI

新增 family registry：

```python
register_family("capx", CapXFamilyAdapter)
register_family("aspire", AspireFamilyAdapter)
register_family("pi0", Pi0FamilyAdapter)
```

CLI 只解析 Benchmark 参数：

```bash
python -m robolab.benchmark \
  --architecture aspire \
  --task-file robolab/tasks/apple_plate.py \
  --num-runs 5 \
  --output-dir outputs/apple_plate/aspire
```

family-specific 参数使用命名空间，避免污染公共 CLI：

```bash
--family-config configs/agent_families/aspire.yaml
--family-arg model=gpt-5.4
--family-arg use_memory=true
```

或者使用结构化配置：

```text
configs/agent_families/capx.yaml
configs/agent_families/aspire.yaml
configs/agent_families/pi0.yaml
```

不建议让统一 Runner 直接暴露某个 backend 的所有原生参数。

## 10. 统一结果协议

每个 episode 至少写出：

```json
{
  "schema_version": "1.0",
  "task_id": "apple_plate",
  "episode_id": "apple_plate_seed_0001_trial_0001",
  "family_id": "aspire",
  "agent_backend": "aspire",
  "seed": 1,
  "success": true,
  "termination_reason": "task_success",
  "elapsed_seconds": 123.4,
  "tool_calls": 17,
  "action_steps": 845,
  "tokens": 12000,
  "safety_violations": 0,
  "artifacts": {
    "trace": "trace.jsonl",
    "video": "episode.mp4"
  }
}
```

结果中必须区分：

- Benchmark 判定的 `success`；
- Agent 自己报告的完成状态；
- backend 原生返回值；
- timeout、异常、碰撞和安全失败。

统一汇总字段至少包括：

- success rate；
- per-task success rate；
- confidence interval；
- 平均/中位 episode 时间；
- token、模型请求和工具调用成本；
- retry 次数；
- skill/library snapshot；
- family/backend/version 信息。

## 11. 输出目录规范

建议目录结构：

```text
outputs/
└── <benchmark_run>/
    ├── manifest.json
    ├── tasks/
    │   └── apple_plate/
    │       ├── capx/
    │       │   ├── episode_0001/
    │       │   └── summary.json
    │       └── aspire/
    │           ├── episode_0001/
    │           └── summary.json
    └── summary.json
```

`manifest.json` 应记录：

- Git commit；
- task 文件和任务版本 hash；
- family ID 与配置 hash；
- simulator/runtime 版本；
- 随机种子；
- 模型和服务 endpoint（不得写入 secret）；
- 评测时间和主机信息。

## 12. 分阶段实施计划

### 阶段一：冻结协议，暂不改变行为

- 新增 `BenchmarkTask`、`AgentFamilyAdapter`、`AgentContext`、`AgentOutput` 数据结构；
- 为现有 task 文件补充显式 metadata 和 success condition；
- 为现有 CaP-X/Pi0 入口添加 contract tests；
- 确定统一 result schema 和输出目录规范。

验收标准：旧 CaP-X/Pi0 评测结果行为不变，新增协议单元测试通过。

### 阶段二：抽取统一 Runner

- 从 `policies/capx_family/evaluate_lift2.py` 抽取环境注册、runtime、ToolSession 和输出处理；
- 将 `robolab.eval.runner` 重命名/扩展为 policy-agnostic Benchmark Runner；
- 统一多任务、episode、timeout、结果和视频逻辑；
- 保留旧脚本作为兼容入口。

验收标准：CaP-X 和 Pi0 通过同一 Runner 运行，并产生兼容的统一结果文档。

### 阶段三：完成 CaP-X Family 适配

- 实现 `CapXFamilyAdapter`；
- 将 CaP-X config 变成内部 bridge；
- CaP-X 不再拥有 Benchmark 主循环；
- 验证同一任务在旧入口和新入口上的结果一致。

验收标准：CaP-X 只依赖 Family context 和 Tool Pool，不直接控制任务选择和环境生命周期。

### 阶段四：实现 ASPIRE Family

- 实现 `AspireFamilyAdapter`；
- 先接 RoboLab-native 模式；
- 将 ASPIRE memory、repair、skill library、coordinator 和 actor 封装在 family runtime；
- 通过 config bridge 生成内部 ASPIRE 配置，不暴露 ASPIRE YAML 为用户任务入口；
- 接入统一 trace/result schema。

验收标准：同一 `robolab/tasks/*.py` 可分别用 `capx` 和 `aspire` 运行，环境、任务和成功判定一致。

### 阶段五：迁移脚本和文档

- `scripts/run_evaluation.sh` 改为统一 CLI wrapper；
- 增加架构列表、任务列表和 family 参数帮助；
- 更新 Quick Start、architecture docs 和 task authoring 文档；
- 标记旧 evaluator 为 deprecated，并保留迁移周期。

### 阶段六：未来架构接入模板

新增模板：

```text
policies/_family_template/
├── __init__.py
├── adapter.py
├── config_bridge.py
├── runtime.py
├── tool_profile.py
└── README.md
```

新增架构只需实现模板和注册，不修改 Benchmark Runner。

## 13. 测试与隔离要求

### 13.1 单元测试

- task loader 能加载所有任务；
- task allowlist 的未知/重复/空值 fail closed；
- family registry 能发现和实例化 family；
- 每个 family 的 `supported_tool_ids` 覆盖检查；
- observation/action/result schema 序列化；
- output path 不发生 family 间覆盖。

### 13.2 架构边界测试

使用 AST/import 检查保证：

- `robolab/` 不导入 `capx`、`aspire` 或 `policies.*`；
- task 文件不导入任何 family；
- `capx_family` 不导入 `aspire.sim.cap`；
- `aspire_family` 不导入 `capx`；
- Runner 不出现 family-specific 分支之外的 backend 逻辑。

### 13.3 集成测试

至少准备一个轻量任务：

```text
task: apple_plate
family: capx
family: aspire
trials: 1
```

检查：

- 任务和场景注册一致；
- 工具 allowlist 一致；
- episode 生命周期一致；
- 成功判定来自 Benchmark；
- 结果 schema 一致；
- 失败时正确记录 timeout/error/safety reason。

需要 simulator、GPU、模型服务的测试标记为 `integration`，不得阻塞纯 Python 单元测试。

## 14. 迁移期间的兼容策略

迁移期间允许保留：

- `policies/capx_family/evaluate_lift2.py`；
- `policies/pi0_family/evaluate_lift2.py`；
- ASPIRE 原生 `aspire.sim.cap.envs.launch`；

但这些入口应逐步变成兼容 wrapper。文档中的推荐入口只能使用统一 Benchmark CLI。

禁止在迁移期间新增第二套任务定义。任何新任务必须先加入 `robolab/tasks/`，再由各 family 实现 bridge。

## 15. 完成定义

只有满足以下条件，才能宣称完成 Benchmark/Agent 解耦：

1. 同一个 `robolab/tasks/*.py` 可被至少 CaP-X 和 ASPIRE 两个 family 选择；
2. 任务文件不感知 family；
3. 环境启动和成功判定只由 Benchmark Core 控制；
4. Family 不实现自己的主评测循环；
5. CaP-X 和 ASPIRE 代码不会互相 import；
6. 两个 family 使用统一的 observation、tool/action、episode 和 result schema；
7. 多任务、多 trial、断点恢复和汇总行为一致；
8. 增加第三个 family 不需要修改 Benchmark Runner 的核心逻辑；
9. 旧入口有明确兼容策略和弃用时间表；
10. 架构边界测试、单元测试和最小集成测试全部通过。

## 16. Tool API 的所有权与统一契约

Tool API 必须由 Benchmark 系统定义和维护。Agent Family 只能适配和调用这些工具，不能为同一能力重新定义一套 public API，也不能根据 Agent 名称偷偷裁剪或替换工具语义。

建议将工具规范提升为独立的项目层：

```text
robolab/agent_tools/
├── contracts.py       # ToolSpec、参数/返回值和错误契约
├── registry.py        # 全局工具注册表
├── session.py         # task allowlist 绑定和 BoundToolPool
├── adapters/          # 项目 backend 到工具的实现适配
└── schemas/           # 可版本化的 JSON schema / 文档
```

### 16.1 ToolSpec

每个工具必须有稳定、版本化的 canonical ID 和明确的行为契约：

```python
@dataclass(frozen=True)
class ToolSpec:
    tool_id: str                 # 例如 lift2.get_object_pose@1
    public_name: str             # 暴露给 agent 的函数名
    summary: str
    input_schema: dict[str, object]
    output_schema: dict[str, object]
    error_schema: dict[str, object]
    side_effect: Literal["read", "actuate", "record"]
    timeout_s: float | None
    safety_class: str
```

Tool contract 至少需要定义：

- 参数名称、类型、单位、坐标系和 quaternion 顺序；
- 返回值结构、成功/失败语义和空结果语义；
- timeout、可重试性和幂等性；
- 是否改变环境状态；
- 允许的 arm、对象、场景和动作范围；
- 安全约束、碰撞约束和失败原因；
- 观测数据是否包含图像、深度、mask 或状态快照；
- contract 版本和兼容策略。

### 16.2 Tool Pool 生命周期

统一 Benchmark Runner 根据任务 allowlist 创建 `BoundToolPool`：

```text
ToolRegistry
    -> validate(task.agent_tools)
    -> create BoundToolPool
    -> AgentContext.tool_session
    -> Family adapter namespace/protocol
```

工具实现可以调用 RoboLab runtime、感知服务或运动规划器，但这些实现归 Benchmark/项目平台所有，不归 CaP-X 或 ASPIRE 所有。Family adapter 只做协议转换、序列化和调用日志绑定。

### 16.3 Family 对 Tool API 的约束

- Family 必须声明自己支持的 canonical tool IDs；
- 任务要求的工具若不受支持，必须在环境启动前 fail closed；
- Family 不得对不支持的工具做静默交集、fallback 或降级；
- 同一个工具在不同 family 中必须保留相同的输入输出语义；
- family-specific native API 只能作为内部实现，不能暴露为新的 Benchmark public tool，除非先加入项目 Tool Registry 和 contract tests；
- 所有 tool call 必须由统一 ToolSession 记录，不能绕过 Benchmark trace。

## 17. Skill Library 的平台级设计

Skill Library 也属于 Benchmark 系统，而不是 ASPIRE 或某个 Agent 的私有目录。ASPIRE 可以产生和检索 skill，未来自研架构也可以使用同一个 Skill Registry；CaP-X 当前不使用 skill 也不影响该平台能力。

建议新增：

```text
robolab/skills/
├── models.py          # Skill、SkillVersion、SkillEvidence
├── registry.py        # skill 查询、版本和作用域
├── store.py           # 持久化存储
├── admission.py       # 验证、准入、晋级和淘汰
├── retrieval.py       # 按任务/工具/场景检索
└── serialization.py   # JSON/JSONL schema
```

### 17.1 Skill 数据模型

Skill 不应只保存一段不可审计的自然语言文本。建议至少保存：

```python
@dataclass
class SkillVersion:
    skill_id: str
    version: int
    name: str
    description: str
    procedure: str | dict[str, object]
    required_tool_ids: tuple[str, ...]
    preconditions: dict[str, object]
    postconditions: dict[str, object]
    task_families: tuple[str, ...]
    source_episodes: tuple[str, ...]
    evidence: tuple[SkillEvidence, ...]
    status: Literal["candidate", "validated", "promoted", "deprecated"]
    created_at: str
    parent_skill_id: str | None
```

`SkillEvidence` 至少记录：

- 来源 task、scene、seed 和 episode；
- 使用的 Tool API contract 版本；
- 产生该 skill 的 family/backend；
- 执行成功、失败、碰撞和安全统计；
- 是否跨任务或跨 seed 验证；
- 生成时使用的模型和 prompt 版本；
- trace、代码、视频和诊断 artifact 的相对路径。

### 17.2 Skill 状态机

Skill 必须经过明确的准入流程，不能因为一次成功就自动污染共享库：

```text
candidate
   │  单次 episode 产生
   ▼
validated
   │  独立 seed / 重放验证通过
   ▼
promoted
   │  跨任务或长期回归有效
   ▼
deprecated
```

准入策略由 Benchmark 系统统一执行，建议包括：

- 最低成功次数和独立 seed 数；
- 工具调用和安全违规检查；
- 与已有 skill 的去重和冲突检测；
- 任务特定 skill 与通用 skill 的作用域标记；
- Tool API 版本变化后的重新验证；
- 失败率升高或环境变化后的自动降级。

### 17.3 存储布局

Skill Library 应存放在 Benchmark 输出/数据根目录中，而不是写入 `policies/ASPIRE` 或 `policies/cap-x`：

```text
benchmark_data/
└── skills/
    ├── registry.json
    ├── skills.jsonl
    ├── versions/
    │   └── <skill_id>/v0001.json
    ├── evidence/
    │   └── <episode_id>/...
    └── snapshots/
        ├── snapshot_000025.json
        └── snapshot_000090.json
```

每次评测必须记录使用的 `skill_snapshot_id`。这样同一任务可以严格比较：

```text
N=0   无历史 skill
N=25  使用第 25 个 episode 之前的冻结 snapshot
N=50  使用第 50 个 episode 之前的冻结 snapshot
```

评测阶段默认只读 snapshot，不允许当前 held-out episode 修改共享库，避免 evaluation leakage。

### 17.4 Skill Provider 接口

Benchmark Core 提供统一接口：

```python
class SkillStore(Protocol):
    def begin_episode(self, snapshot_id: str | None = None) -> "SkillSession":
        ...

class SkillSession(Protocol):
    def retrieve(self, query: SkillQuery) -> list[SkillVersion]:
        ...

    def propose(self, candidate: SkillCandidate) -> str:
        ...

    def validate(self, skill_id: str, evidence: SkillEvidence) -> None:
        ...

    def promote(self, skill_id: str) -> None:
        ...

    def snapshot_id(self) -> str:
        ...
```

Family 通过 `AgentContext.skill_session` 使用 skill：

```python
context = AgentContext(
    task=task,
    episode_id=episode_id,
    tool_session=tool_session,
    skill_session=skill_store.begin_episode(snapshot_id),
    ...,
)
```

Family 可以决定如何把检索到的 skill 注入 Agent prompt、namespace、program library 或 planner，但 skill 的持久化、版本、证据和准入由 Benchmark 系统掌控。

### 17.5 各架构的使用方式

**ASPIRE**：

- 从统一 `SkillSession.retrieve()` 获取历史 skill；
- 将 ASPIRE actor/coordinator 生成的 repair/skill 转换为 `SkillCandidate`；
- 将 ASPIRE trace 和 replay 结果写为 `SkillEvidence`；
- 由 Benchmark admission 层决定是否 validated/promoted；
- 后续任务通过冻结 snapshot 检索，而不是直接读取 ASPIRE 私有文件。

**CaP-X**：

- 当前可以只使用 Tool API，不启用 skill；
- 如果后续启用 CaP-X skill library，必须通过同一个 `SkillStore`；
- 原生 `.capx_skills.json` 只能作为迁移/导入格式，不能成为第二个长期存储系统。

**未来架构**：

- 只需实现 skill 查询结果到其上下文/提示词/规划器的转换；
- 不需要重新实现持久化、版本、准入和 snapshot 机制。

## 18. Tool 与 Skill 的统一注入顺序

每个 episode 的 Agent context 构造顺序固定为：

```text
load task
  -> validate ToolSpec allowlist
  -> bind ToolSession
  -> select frozen SkillSnapshot
  -> create SkillSession
  -> family adapter builds agent namespace/protocol
  -> agent receives instruction + tools + retrieved skills
```

推荐 Agent 可见内容分成三个明确区段：

```text
1. Task instruction / current observation
2. Benchmark Tool API documentation and callable namespace
3. Retrieved validated skills from the selected snapshot
```

Skill 不能覆盖或修改 Tool contract。Skill 中引用的工具如果版本不存在或不在当前任务 allowlist 中，必须标记为不可用并由 Family 明确处理，不能静默调用其他工具替代。

## 19. 额外验收标准

在原有完成定义之外，还必须满足：

11. 所有暴露给 Agent 的 public tool 都来自 Benchmark Tool Registry；
12. ToolSpec 包含版本化输入、输出、错误和安全契约；
13. CaP-X、ASPIRE 和未来 family 不拥有平行的 public tool 定义；
14. Skill Library 存放在 Benchmark 数据根目录，不写入任一 family 源码目录；
15. Skill 有 candidate/validated/promoted/deprecated 状态和可审计 evidence；
16. 每次评测记录 skill snapshot，held-out evaluation 默认只读；
17. Tool API 或环境版本变化会触发相关 skill 的重新验证；
18. 同一个 validated skill 可以被多个 family 检索，但由 family 自己决定注入形式；
19. Tool trace、skill trace 和 episode result 可以通过 episode ID 关联；
20. 未来新增 family 不需要新增第二套 Tool Registry 或 Skill Store。
