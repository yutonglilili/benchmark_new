# ASPIRE 多 Agent 并行与 Isaac Sim 串行队列修改指南

## 1. 文档目的

本次修改的目标是缩短多任务实验的总墙钟时间，同时保持任务之间的经验、代码、状态和产物隔离。

目标执行模型如下：

```text
Task A child campaign: Agent 推理 -> 提交仿真 Job -> 等待结果 -> 继续推理
Task B child campaign: Agent 推理 -------> 提交仿真 Job -> 等待结果 -> 继续
Task C child campaign: Agent 推理 -----------------> 提交仿真 Job -> 等待结果
                                      |
                                      v
                         SQLite FIFO simulation queue
                                      |
                                      v
                         单个 Isaac simulation worker
                                      |
                                      v
                         Job A -> Job B -> Job C 串行执行
```

Agent 推理是并行的，GPU/Isaac 仿真仍然只允许一个 active Job。不同任务不共享可变 skill library、Agent session、reasoning workspace、候选代码、controller state 或输出目录。

## 2. 当前完成状态

当前已经完成第一阶段架构改造：

- 多个任务可以由独立 child campaign 并行运行。
- 所有 Isaac 相关 native evaluation 通过一个持久化 SQLite FIFO 队列串行执行。
- Controller 和仿真执行端已经解耦。
- 队列具备 lease、heartbeat、超时恢复、retry budget、输入/输出 hash 和原子结果发布。
- 父调度器支持失败收敛、可验证 resume 和父级汇总报告。
- 路径、payload、环境变量、命令入口和 policy runtime 增加了防污染、防路径逃逸和防敏感信息泄漏措施。
- 未配置 `scheduler` 的旧 manifest 保持原来的本地串行行为。

当前尚未完成的性能优化是：Isaac `SimulationApp` 还没有跨 Job 常驻。现在的 Worker 进程是常驻的，但每个 Job 仍启动一个独立 native evaluator 子进程。因此目前已经并行化了 Agent 推理，也串行化了仿真资源，但还没有消除每个 Job 的 Isaac 启动开销。

这个边界是有意保留的。独立 evaluator 进程在 Job 结束后由操作系统回收，现阶段比同一 `SimulationApp` 内直接切换不可信候选代码和场景更不容易产生状态污染。

## 3. 已修改文件与职责

### 3.1 Manifest 契约

文件：`robolab/benchmark/campaign_manifest.py`

新增 `scheduler` 配置：

```yaml
scheduler:
  backend: sqlite
  agent_workers: 5
  queue_path: outputs/shared/my-experiment-simulation-queue.db
  poll_interval_seconds: 0.25
  lease_seconds: 300
  skill_sharing: isolated
```

默认值仍然是：

```yaml
scheduler:
  backend: local
  agent_workers: 1
  queue_path: null
  poll_interval_seconds: 0.25
  lease_seconds: 300
  skill_sharing: sequential
```

已加入的强制约束：

- `agent_workers >= 1`。
- `agent_workers > 1` 时必须使用 `backend: sqlite`。
- SQLite 或并行 Agent 模式必须使用 `skill_sharing: isolated`。
- SQLite 模式必须提供 `queue_path`。
- `queue_path` 必须位于项目根目录内，且路径不能包含 symlink。
- `execution.max_parallel_jobs >= scheduler.agent_workers`。
- 当前 Lift2 仿真仍要求一个 GPU、一个 Isaac process 和每进程一个 env。
- `task_id` 只能包含安全字符，不能通过 `..`、斜杠等方式逃逸任务目录。
- manifest、task file、scene、seed file 等输入路径拒绝 symlink。

`CampaignManifest.scheduler` 每次 load 都生成独立字典，避免不同 manifest 实例意外共享和修改同一个默认对象。

### 3.2 持久化仿真队列

文件：`robolab/benchmark/sim_queue.py`

核心对象：

- `SimulationJob`：Controller 提交的不可变仿真请求。
- `JobRecord`：SQLite 中的完整 Job 记录。
- `LeasedJob`：带 owner、lease token、过期时间和 attempt 的租约。
- `SimulationQueue`：负责入队、租约、状态转换、恢复和结果发布。

状态机：

```text
queued -> leased -> running -> succeeded
                         |--> failed
                         |--> timed_out
                         |--> queued       剩余 retry budget 时

leased/running -- lease 过期 --> queued    剩余 retry budget 时
leased/running -- lease 过期 --> timed_out retry budget 已耗尽时
```

关键行为：

- FIFO 顺序按 `created_at, job_id` 确定。
- 数据库事务保证同一时刻最多一个 `leased/running` Job。
- lease token 防止过期 Worker 提交迟到结果。
- heartbeat 延长当前 lease。
- Worker 崩溃后，过期 lease 可被下一次 claim 恢复。
- 队列现在带有 `campaign_id`、`queue_namespace`、`wave_id`、`controller_id`
  和 `worker_pool_id` namespace/ownership 元数据。Worker CLI 必须显式声明
  `--campaign-id`（可选 `--queue-namespace`），`lease_next()` 只会 claim 当前
  campaign/namespace 的 Job；同一个 SQLite 文件中的无关 campaign 不会互相取 Job。
- schema 从 v1 迁移到 v2 时会保留旧 Job，并将其放入 `default` namespace；同一
  queue namespace 下不同 campaign 可以复用 `job_key`，但同一 campaign 的
  `job_key` 仍然保持幂等冲突检查。
- `max_attempts` 同时约束显式失败、显式 timeout 和 lease 过期恢复。
- `job_key` 支持幂等提交，相同 key 但 task、scene、code、service、tool schema、payload 或 hash 不同会报冲突。
- task、candidate、scene、code、service config、tool schema 和辅助输入均记录 SHA-256 provenance。
- 入队时和执行前都会重新检查输入 hash。
- `result.json` 先写临时文件、`fsync`，再原子 replace。
- artifact 只能位于当前 Job 的 `output_dir` 下，并逐文件记录 SHA-256。
- `output_dir` 在数据库中唯一，避免两个 Job 写入同一个目录。
- `metrics()` 提供当前 campaign/namespace 的状态计数、平均 queue wait 和 runtime；
  queue depth backpressure 同样按当前 campaign/namespace 统计，不会因无关 campaign
  的 queued Job 误触发。
- `purge_terminal()` 只删除当前 campaign/namespace 的 terminal DB 记录，并支持按
  `finished_at`/`updated_at` 截止时间过滤；不会触碰 output/artifact 文件。

路径安全：

- DB、`-wal`、`-shm`、`-journal` 在每次连接前重新检查，拒绝 symlink 和非普通文件。
- DB 必须位于显式 allow roots 内。
- 输入、输出和 artifact 均检查 allow root。
- 路径保留 lexical 形式，不能因为提前 `resolve()` 而隐藏 symlink。
- 使用文件前再次检查完整父路径，防止入队后父目录被替换成 symlink。

payload 安全：

- 只接受 JSON-compatible 值。
- 拒绝 env/environment 字段。
- 拒绝 token、secret、password、API key、credential、cookie、private key 等字段。
- 拒绝 `$VAR` 和 `${VAR}` 环境变量引用。
- 普通 Agent payload 不允许随意声明路径字段。
- Controller 的 argv、工作目录、日志和辅助输入使用保留字段；辅助输入必须附带 SHA-256 并再次经过 allow-root 检查。

### 3.3 Controller 侧仿真 Executor

文件：`robolab/benchmark/simulation_executor.py`

`QueuedSimulationExecutor` 负责：

1. 识别允许排队的仿真命令。
2. 提取 task、replay code、candidate code、seed、service config、scene 和输出目录。
3. 计算所有已知输入文件的 SHA-256。
4. 构造确定性的 `job_key`。
5. 入队并轮询 Job，直到 `succeeded/failed/timed_out`。
6. 非成功状态转成 Controller 异常，由原有 phase/retry 流程处理。

Executor 不再在安全校验前创建 `output_dir`。路径创建由 Queue/Worker 在检查 allow root 和 symlink 后执行。

Tool API 契约文件 `configs/agent_tools/contracts/lift2_tool_contract.json` 作为 `tool_schema` 一并进入 Job provenance，后续修改工具契约会改变 Job 身份，不会静默复用旧结果。

### 3.4 仿真 Queue Worker

文件：`scripts/isaac_sim_worker.py`

Worker 当前是单消费者：

- claim 一个 Job。
- 标记 running。
- 启动独立 process group 执行 native evaluator。
- 定时 heartbeat。
- timeout 或停止时先 `SIGTERM`，超过 grace period 后 `SIGKILL` 整个 process group。
- 收集当前 `output_dir` 下的 artifact。
- 通过 lease token 提交成功、失败或 timeout。
- 然后处理 FIFO 队列中的下一个 Job。

Worker 安全边界：

- 不使用 shell，不解释命令字符串，只执行 argv list。
- CLI Worker 只允许当前两个 Lift2 入口：`evaluate_candidates.py` 和 `run_frozen_program.py`。
- Python executable 必须与 Worker 自身解释器一致。
- cwd、log 和 output 必须位于 Worker allow roots 内，且不能经过 symlink。
- Job 不能传入自定义环境变量。
- native child 环境会移除 `ASPIRE_*`、`CODEX_*` 以及 token、secret、password、API key 等敏感变量。
- `CUDA_VISIBLE_DEVICES`、`PYTHONPATH`、`ROBOLAB_EVAL_PYTHON` 等运行所需的非敏感变量保留。
- Worker 接收 `--parent-pid`，watchdog 发现父 Controller 消失后会停止 active process group 并退出，避免孤儿 Worker。
- Worker 可通过 `--health-file` 原子发布 `starting/idle/running/stopped` 状态、PID、owner
  和当前 Job，Controller 目录默认保存为 `simulation-worker-health.json`。

注意：Worker 本身常驻，但 `SimulationApp` 位于 native evaluator 子进程中，所以目前每个 Job 仍会重新启动 Isaac。

### 3.5 Campaign Controller 接入

文件：`scripts/run_aspire_campaign.py`

主要变化：

- 新增 `run_simulation_native()`，根据 `ASPIRE_SIM_QUEUE` 选择本地执行或队列执行。
- development replay、EvoSearch candidate evaluation、validation 和 held-out evaluation 的仿真调用已接入队列路径。
- 普通非仿真命令仍按原路径本地运行。
- `env_for()` 将 manifest 中的 queue、poll 和 lease 设置传给 Controller。
- 每个 task 执行时设置 task ID、scene 和 phase provenance。
- 单任务 SQLite campaign 可以自己启动一个 Worker。
- 多任务且 `agent_workers > 1` 时自动转发到父并行调度器。
- child campaign 设置 `ASPIRE_SIM_WORKER_EXTERNAL=1` 后不会重复启动 Worker。
- Worker 启动时携带 Controller PID，退出时由 `atexit` 清理。

默认 local manifest 不会进入新路径，因此旧实验行为保持不变。

### 3.6 父并行调度器

文件：`scripts/run_aspire_parallel_campaign.py`

父调度器把一个多任务 manifest 拆成多个单任务 child manifest，并最多同时运行 `scheduler.agent_workers` 个 child Controller。

每个 child 拥有独立目录：

```text
<campaign-root>/
  child-manifests/<task_id>.yaml
  children/<task_id>/
    controller-state.json
    skill-library/working/
    skill-library/snapshots/
    tasks/<task_id>/
    ...
  logs/<task_id>.log
  parallel-controller-state.json
  final-report.json
  final-report.md
  final-report-manifest.json
```

隔离效果：

- 不同任务不共用 child `controller-state.json`。
- 不共用 reasoning workspace 和 Agent invocation 记录。
- 不共用 working skill library 或可变 snapshot 链。
- 不共用候选代码、findings、evidence 和 evaluation artifact 目录。
- Codex private runtime home 由现有 workspace identity 机制分别创建。
- 唯一共享的可变组件是仿真队列；它只承担调度和 provenance，不承担 skill/Agent 经验共享。

失败行为：

- 一个 child 失败后不会立即杀死其他 child。
- 已经 active 的 child 和 pending child 都会继续完成。
- 全部 child 收敛后，父状态统一标记为 `complete` 或 `failed`。
- 失败 campaign 也写父级汇总，保留成功 child 的报告和失败 child 状态。

Resume 行为：

- 必须显式使用 `--resume`。
- 校验父 manifest SHA-256。
- 校验 child 集合和每个 child manifest/root/task ID 契约。
- `complete` child 必须通过 structured report、narrative report 和 report manifest hash 校验，之后才跳过。
- `failed/running/interrupted` child 重新进入 pending 队列。
- child 已存在 `controller-state.json` 时自动带 `--resume`。
- 父级失败报告可在成功 resume 后升级为 complete 报告。
- complete 父报告的 immutable provenance 发生变化时拒绝覆盖。
- `parallel-controller-state.json` 记录 queue path、schema version、campaign ID、
  namespace 和 worker pool；resume 会拒绝 namespace 或 queue provenance 变化。

### 3.7 Policy runtime 限制

文件：`policies/ASPIRE/aspire/sim/cap/envs/tasks/base.py`

生成的 candidate/frozen policy 运行时增加了受限 builtins：

- 禁止 `open/input/eval/exec/compile/breakpoint` 等直接入口。
- 禁止导入 `os/sys/subprocess/socket/pathlib/shutil/tempfile/ctypes/importlib/pickle/requests/urllib/http` 等模块。
- 保留正常数值和视觉算法所需的 import 能力。

这是一层 defense-in-depth，不应被视为完整的操作系统安全沙箱。Python 对象反射、允许导入的第三方库及其文件 API 仍可能扩大攻击面。真正需要抵御恶意生成代码时，后续必须使用独立低权限进程加 Landlock/seccomp/container，并只通过 RPC Tool API 访问仿真。

### 3.8 示例与测试

示例 manifest：`campaigns/aspire_two_task_parallel_smoke.yaml`

新增或扩展测试：

- `tests/test_campaign_manifest.py`
- `tests/test_sim_queue.py`
- `tests/test_isaac_sim_worker.py`
- `tests/test_simulation_executor.py`
- `tests/test_maintain_sim_queue.py`
- `tests/test_parallel_campaign.py`
- `tests/test_policy_isolation.py`

测试覆盖 manifest 契约、FIFO、单 active Job、lease/heartbeat、retry、超时、输入篡改、symlink、secret payload、artifact hash、Worker process group、敏感环境过滤、Controller→Queue→Worker round trip、父调度失败收敛和 resume 跳过行为。

队列维护工具：`scripts/maintain_sim_queue.py`。默认只读输出当前
campaign/namespace 的队列 metrics；`--list` 输出记录明细；只有同时提供
`--delete-terminal --confirm` 才会删除当前 namespace 的 terminal DB record。
该工具不会删除 output/artifact 目录，也不会直接删除 DB、WAL、SHM 或 journal
文件。

## 4. 当前推荐使用方式

### 4.1 为一波任务创建独立队列

不要让两个无关实验同时使用同一个固定队列文件。建议每个实验或每一波任务使用唯一 queue path，例如：

```yaml
scheduler:
  backend: sqlite
  agent_workers: 5
  queue_path: outputs/queues/single-skill-wave-01.db
  poll_interval_seconds: 0.25
  lease_seconds: 300
  skill_sharing: isolated
```

对于 50 个单-skill 任务、5 类任务，可设置 `agent_workers: 5`，并让每个 task
声明所属 category。这样每波最多有 5 个并行 Agent；使用
`strategy: one_per_category` 时，父调度器会按 `category_order` 做确定性
round-robin，且不会同时启动同一类别的两个 child。未声明 `category` 的 task 属于
隐式 `default` 类别；`strategy: fifo` 仍保留原有 FIFO 行为。

### 4.2 启动两任务 smoke

```bash
.venv/bin/python scripts/run_aspire_parallel_campaign.py \
  campaigns/aspire_two_task_parallel_smoke.yaml \
  --campaign-root outputs/two-task-parallel-smoke
```

也可以从原 Controller 启动。只要 manifest 中 `agent_workers > 1` 且包含多个任务，它会自动转到并行父调度器：

```bash
.venv/bin/python scripts/run_aspire_campaign.py \
  campaigns/aspire_two_task_parallel_smoke.yaml \
  --campaign-root outputs/two-task-parallel-smoke
```

### 4.3 Resume

```bash
.venv/bin/python scripts/run_aspire_parallel_campaign.py \
  campaigns/aspire_two_task_parallel_smoke.yaml \
  --campaign-root outputs/two-task-parallel-smoke \
  --resume
```

不要手工修改 `parallel-controller-state.json`、child state、队列 DB 或 final report。Resume 依赖这些文件的 hash 和状态机保证幂等性。

### 4.4 两任务 reduced full-run（正式流程验证）

如果要验证“最终正式实验怎么做，现在就怎么做”，使用
`campaigns/aspire_two_task_parallel_full_test.yaml`，不要把
`aspire_two_task_parallel_smoke.yaml` 当成正式流程。两份 manifest 都只有
`apple_plate` 和 `open_airfryer`，并且每个 partition 只取一个 instance；区别在于
reduced full-run 保留正式 EvoSearch 契约：8 个 candidates、5 个 iterations、
`smoke_run: false`，以及正式 Fix-loop 的每-seed 重试预算。

正式执行前先加载项目 `.env`，因为远程 SAM3 地址、SSH tunnel 和 Codex OAuth
由该文件提供。推荐使用 canonical wrapper；它也会自动把多任务 manifest 转发到
并行父调度器：

```bash
set -a
source .env
set +a
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}${REMOTE_HOST}"
export no_proxy="${no_proxy:+${no_proxy},}${REMOTE_HOST}"

bash scripts/start_aspire_campaign.sh \
  campaigns/aspire_two_task_parallel_full_test.yaml \
  --campaign-root outputs/aspire-two-task-parallel-full-test \
  --preflight-only
```

只有当 preflight 报告中的 SAM3、Contact-GraspNet、Molmo、Codex、GPU 和 Isaac
均为 `passed` 后，才启动真实 run：

```bash
bash scripts/start_aspire_campaign.sh \
  campaigns/aspire_two_task_parallel_full_test.yaml \
  --campaign-root outputs/aspire-two-task-parallel-full-test
```

该 run 可能比 smoke 长很多：一个 task 的 5 轮 EvoSearch 会在 development 阶段
生成并评估完整的 8-candidate population，随后继续 validation、promotion、冻结和
held-out evaluation。中断后只能使用同一 manifest、同一 campaign root 和显式
`--resume`：

```bash
bash scripts/start_aspire_campaign.sh \
  campaigns/aspire_two_task_parallel_full_test.yaml \
  --campaign-root outputs/aspire-two-task-parallel-full-test \
  --resume
```

如果 preflight 失败，不要绕过检查，也不要改用 `services.yaml` 冒充正式远程服务
拓扑；先启动/恢复 `scripts/start_remote_sam3.sh` 和
`scripts/start_ssh_tunnels.sh` 所对应的服务，再重新执行 preflight。

若需要在全新现场验证修复（例如外部 Agent 配额、网络或宿主机重启导致首次
run 在 Agent 阶段中断），使用独立的
`campaigns/aspire_two_task_parallel_full_test_v2.yaml`、
`outputs/aspire-two-task-parallel-full-test-v2` 和
`outputs/queues/aspire-two-task-parallel-full-test-v2.db`。它与正式 reduced
full-run 保持相同的 Fix loop、8-candidate/5-iteration EvoSearch、validation、
promotion、skill freeze、held-out evaluation 和 final report 语义，只更换了
queue/root，避免把旧现场的失败状态或历史 Job 带入验证。中断后仍必须使用同一
v2 manifest/root 显式恢复：

```bash
bash scripts/start_aspire_campaign.sh \
  campaigns/aspire_two_task_parallel_full_test_v2.yaml \
  --campaign-root outputs/aspire-two-task-parallel-full-test-v2 \
  --resume
```

不要删除或手工编辑 v2 的 `parallel-controller-state.json`、child state、queue
DB/WAL/SHM 或报告文件；如果要开始另一个独立实验，应创建新的 queue namespace
和 campaign root。

### 4.5 观察运行状态

以下命令中的 root/queue 以 smoke 示例为例；正式 reduced run 请分别替换为
`outputs/aspire-two-task-parallel-full-test` 和
`outputs/queues/aspire-two-task-parallel-full-test.db`。`campaign_id` 与
`queue_namespace` 应从该 root 的 `parallel-controller-state.json` 原样读取，不能
手工猜测。

父状态：

```bash
jq . outputs/two-task-parallel-smoke/parallel-controller-state.json
```

父报告：

```bash
jq . outputs/two-task-parallel-smoke/final-report.json
```

只读查看队列：

```bash
sqlite3 outputs/shared/simulation-queue.db \
  "select job_id,task_id,phase,status,attempt,created_at from simulation_jobs order by created_at,job_id;"
```

不要在 Worker 运行时用 SQLite 命令修改状态。不要删除 DB、WAL 或 SHM 中的任意一个文件。

也可以使用带路径和 namespace 校验的维护工具：

```bash
.venv/bin/python scripts/maintain_sim_queue.py \
  --queue outputs/shared/simulation-queue.db \
  --allowed-root . \
  --campaign-id campaign-20260909 \
  --queue-namespace lift2-wave \
  --list
```

默认不带 `--list` 或 `--delete-terminal` 时只输出 metrics。清理 terminal 记录时，
必须显式确认：

```bash
.venv/bin/python scripts/maintain_sim_queue.py \
  --queue outputs/shared/simulation-queue.db \
  --allowed-root . \
  --campaign-id campaign-20260909 \
  --queue-namespace lift2-wave \
  --delete-terminal --before 1799452800 --confirm
```

## 5. 污染与泄漏检查清单

每次继续修改时至少检查以下内容：

### 5.1 Agent 隔离

- child root 必须是 `<parent>/children/<task_id>`。
- Agent workspace 不得指向父级共享目录。
- mutable skill library 不得放到父级共享目录。
- child manifest 必须只包含一个 task。
- 不得把其他 task 的 findings、validation 或 held-out evidence 复制进当前 workspace。
- 不得复用其他 task 的 Codex session ID。

### 5.2 仿真输入隔离

- 每个 Job 必须记录 task file、scene、seed、code、service config 和 tool schema hash。
- candidate evaluation 的所有 `candidate_*/code.py` 和 manifest 必须加入辅助输入 hash。
- Worker claim 后必须再次验证输入，不能只相信入队时的 hash。
- Job 的 output directory 必须唯一且属于对应 child。

### 5.3 文件系统隔离

- 所有写路径先校验 allow root，再创建目录或文件。
- 不要对未校验路径先调用 `resolve()` 后再检查 symlink，这会隐藏 symlink 本身。
- 临时文件与目标文件必须位于同一目录，使用原子 replace。
- report、state、result 不覆盖 symlink。
- 不允许 artifact 逃出当前 Job output directory。

### 5.4 进程与环境隔离

- 不使用 `shell=True`。
- 每个 native Job 使用独立 process group。
- timeout/stop 同时终止所有 descendant。
- Worker child 不继承 Codex/OpenAI token 和 task-specific `ASPIRE_*` 环境。
- 父 Controller 异常退出时 Worker watchdog 必须终止 active evaluator。
- 不要在 argv、payload、日志或 final report 中写入凭证。

### 5.5 Resume 和 provenance

- complete 只能在所有 artifact gates 和 report hashes 通过后写入。
- Resume 必须校验 source manifest 和 child manifest hash。
- 迟到 Worker 不能凭旧 lease token 覆盖新 attempt。
- 相同 `job_key` 对应的任何不可变字段发生变化都必须报冲突。
- 失败 child 不得让成功 child 的产物被删除或重写。

## 6. 后续修改优先级

### P0：先完成真实两任务安全 smoke

在做 resident Isaac 优化前，先使用真实 Isaac Python、真实服务和 Codex 认证跑通两任务 smoke。

必须验证：

1. 两个 child Agent 确实同时处于 reasoning/running 状态。
2. SQLite 中任意时刻最多一个 `leased/running` Job。
3. Job 完成顺序与 enqueue FIFO 一致。
4. Task A 的输出目录中不存在 Task B 的 task ID、candidate、video、trace 或 skill snapshot。
5. 两个 child 的 skill-library content hash 和 snapshot lineage 相互独立。
6. Worker timeout 后没有残留 Isaac、Kit、evaluator 或服务子进程。
7. 强制 `kill -9` 父 Controller 后，Worker watchdog 能退出，lease 过期后 resume 能恢复。
8. 修改已入队 candidate code 后，Job 必须在执行前因 hash mismatch 失败。
9. 修改完成 child 的 final report 后，resume 必须因 hash mismatch 停止。

建议保存以下观测证据：

- `ps` 进程树和时间戳。
- 队列状态时间线。
- GPU 显存时间线。
- 每个 Job 的 enqueue/start/finish/duration。
- 每个 Agent invocation 的 start/finish/duration。
- 每个 child 的目录 tree 和 content hash。

### P0：增加 queue namespace 和父 Controller 所有权（已完成）

队列 schema 已加入 `campaign_id/queue_namespace` 以及 wave/controller/worker-pool
所有权字段。Worker claim、读状态和状态转换都带 namespace 条件；过期 lease 的恢复
仍在 DB 全局执行，以免某个 campaign 的 Worker 崩溃后阻塞其他 namespace。多个无关
父 campaign 即使误用同一个 DB 也不会互相 claim Job，且全局仍保持最多一个 active Job。

已实现：

```text
campaign_id
wave_id
controller_id
worker_pool_id
```

实现约束：

- `SimulationJob` 和 DB schema 增加 namespace。
- `lease_next()` 按 campaign/namespace claim。
- Worker CLI 明确 `--campaign-id`，并可指定 `--queue-namespace`。
- 父 state 记录 queue path、campaign ID、namespace、worker pool 和 DB schema version。
- resume 校验 namespace 不变。

已补充 `scripts/maintain_sim_queue.py`：它只清理当前 `campaign_id + queue_namespace`
下的 terminal Job 元数据，并支持 `--before` 时间过滤；不会删除 output/artifact
目录或 DB/WAL/SHM 文件。仍建议每个实验使用唯一 queue path，以降低运维误操作风险。

### P1：引入 category-aware wave scheduler

基础 category-aware 调度已接入：manifest task 可声明 `category`，scheduler 可使用
`strategy: one_per_category` 和 `category_order`；父 state 会记录每个 child 的
category、wave 和 pending 顺序，resume 时按 state 重建队列。`fifo` 仍是默认策略。
若未声明 category，任务属于隐式 `default` 类别。

当前 `agent_workers: 5` 只是全局并发上限。为了严格实现“50 个任务分 5 类，每波每类一个任务”，可使用以下配置：

```yaml
tasks:
  - task_id: ...
    category: category_a
```

扩展 scheduler：

```yaml
scheduler:
  agent_workers: 5
  strategy: one_per_category
  category_order: [category_a, category_b, category_c, category_d, category_e]
```

父调度器按类别确定性地交错 pending 顺序，每次只为没有 active child 的类别取一个
任务，因此 fast category 不能占用同一类别的第二个 slot。State 中记录
wave/category/pending order，resume 后按保存顺序重建队列，不会重新随机排序。

### P1：补齐监控与 backpressure

已补齐基础观测字段：

- Job `queued_at/leased_at/started_at/finished_at`。
- `queue_wait_seconds` 和 `runtime_seconds`。
- Worker `--health-file` 及默认的 `simulation-worker-health.json`。
- scheduler 可设置 `max_queue_depth` 和 `submit_timeout_seconds`；Executor 在队列
  达到深度上限时等待消费并检查 Worker health，超过提交 deadline 会明确失败。

仍建议新增：

- Agent `reasoning_seconds`、`simulation_wait_seconds`、`total_seconds`。
- 每个 child 最多允许一个 outstanding Job，防止某个 Agent 批量占满 FIFO。
- GPU 显存/利用率时间线及父报告中的汇总。
- 如需跨主机运维，可在现有原子 health 文件之外增加只读 health endpoint。

### P1：加强 policy 的 OS 级沙箱

当前 restricted builtins 不是完整安全边界。推荐架构是：

```text
untrusted policy process
  - Landlock: 只读必要代码，写当前 Job 临时目录
  - seccomp: 禁止网络、进程创建和危险 syscall
  - 清空敏感 env
  - resource limits
          |
          | typed local RPC, only Tool API calls
          v
trusted Isaac runtime process
```

不要让不可信 policy 直接获得 Isaac runtime Python 对象、stage、backend、service client 或文件路径。

### P2：将 Isaac SimulationApp 改为真正常驻

这是下一阶段主要性能工作，也是污染风险最高的部分。

不要直接在当前 `isaac_sim_worker.py` 中 import evaluator `main()` 并循环调用。现有 `policies/aspire_family/evaluate.py` 在 `main()` 内创建 `AppLauncher/SimulationApp`，其全局模块、stage、sensor、video、CuRobo 和 CUDA 状态并没有跨 Job cleanup 契约。

推荐先引入可替换 backend 接口：

```python
class SimulationBackend:
    def start(self) -> None: ...
    def execute(self, job: JobRecord) -> ExecutionResult: ...
    def reset_for_next_job(self) -> ResetReport: ...
    def health_check(self) -> HealthReport: ...
    def close(self) -> None: ...
```

保留两个实现：

- `SubprocessSimulationBackend`：当前默认实现，隔离强，可作为 fallback。
- `ResidentIsaacBackend`：实验性实现，只在 reset/health gate 全部通过后启用。

建议增加 manifest 开关：

```yaml
scheduler:
  simulation_backend: subprocess   # 默认
  # simulation_backend: resident
```

Resident backend 的执行步骤：

1. Worker 启动一次 `SimulationApp`。
2. 计算 runtime key：scene hash、task hash、tool schema hash、renderer/headless/app config hash。
3. runtime key 相同且 cleanup gate 通过时，只 reset scene 和 episode state。
4. scene/task/runtime key 不同时执行完整 teardown，再加载新 stage。
5. 为当前 Job 创建全新的 output writer、video recorder、trace logger、API registry 和 episode object。
6. 执行候选代码。
7. 关闭所有 writer/recorder/client。
8. 清理 robot、object、sensor、physics callback、timeline subscription、CuRobo world、temporary prim 和 task globals。
9. 执行若干空 step，等待 deferred destruction 完成。
10. 运行 health gate，确认 stage prim、callback、sensor、GPU allocation 和 Python object 数量回到基线。
11. health gate 失败时终止整个 resident Worker，由 lease recovery 在干净进程中重试 Job；不要继续处理下一个任务。

至少要建立以下 reset invariants：

- 当前 stage 中不存在上一个 task 的 task-specific prim path。
- callback/subscription 数量回到基线。
- camera/sensor registry 中没有上一个 Job 对象。
- video、trace 和 result writer 已关闭。
- Tool API registry 只包含当前 task allow-list。
- episode counter、seed mapping、success detector、reward state 已重建。
- CuRobo collision world 和 robot state 与当前 scene hash 一致。
- `torch.cuda.memory_allocated/reserved` 不持续单调增长。
- 当前 output root 不引用上一个 child root。
- 当前 task/scene/tool hash 与 queue record 一致。

跨 task 不建议直接走 fast reset。最保守的策略是：

- 同一 task、同一 scene、同一 runtime key 的不同 seed/candidate允许 fast reset。
- task 或 scene hash 变化时完整 teardown/reload。
- 连续 N 个 Job 或显存超过阈值后主动 recycle Worker。
- 任何 reset/health 异常立即 recycle。

### P2：重构 evaluator 以支持 resident session

为了实现上一节，需要把 `policies/aspire_family/evaluate.py` 拆成：

```text
parse/validate job spec
initialize application once
create task session
run one candidate/seed batch
finalize one job
destroy task session
shutdown application
```

`evaluate_candidates.py` 当前会为不同 candidate 调用 frozen runner，进而重复启动 evaluator。一个低风险的中间优化是先让“同一 task、同一 scene 的多个 candidate”在一个 evaluator session 内批量运行，再考虑跨 task 常驻。这样能先消除 EvoSearch 内最频繁的启动开销，同时缩小 reset 契约范围。

### P2：resident 模式的污染测试

至少增加以下真实 Isaac 集成测试：

- A→B→A 场景切换，第三次 A 与全新进程 A 的观测/hash/结果一致。
- success candidate→failing candidate，后者不能继承完成状态。
- candidate 创建临时 prim/callback 后，下一 Job 中不存在。
- candidate 修改 Python module/global 后，下一 Job 不可见。
- video on→off→on，不串帧、不复用文件句柄。
- seed 1→2→1，最后 seed 1 初始状态与首次一致。
- timeout 中止后 recycle，下一 Job 在新 Worker 中成功。
- Worker crash 后 lease recovery 不发布旧 attempt 的迟到 artifact。
- 连续 100 个 Job 的 GPU/CPU memory 不持续增长。
- 两个 child 交替 enqueue 时 artifact 始终写入各自 root。

## 7. 推荐实施顺序

建议后续严格按以下顺序推进：

1. 在真实环境跑两任务 subprocess-backend smoke，先证明并行 Agent 和串行队列正确。
2. 增加 campaign namespace，消除多个父 campaign 共用 DB 的歧义。
3. 增加 Worker liveness、queue wait、Agent wait 和 GPU 监控。
4. 增加 category-aware wave scheduler，支持 5 类任务公平并行。
5. 将 policy 执行迁移到 OS 级沙箱和 typed Tool API RPC。
6. 抽象 `SimulationBackend`，保留 subprocess fallback。
7. 先实现同 scene、同 task 的 evaluator session 复用。
8. 建立完整 reset/health gate 后，再实现跨 task resident Isaac。
9. 完成 A→B→A、timeout、crash、100 Job soak tests 后才将 resident 设为可选生产模式。
10. resident 稳定后再根据观测数据决定是否设为默认，不能只依据单次速度测试。

## 8. 验证命令

不依赖 Isaac 的核心测试：

```bash
.venv/bin/python -m pytest -q \
  tests/test_campaign_manifest.py \
  tests/test_sim_queue.py \
  tests/test_isaac_sim_worker.py \
  tests/test_simulation_executor.py \
  tests/test_parallel_campaign.py \
  tests/test_policy_isolation.py
```

现有 ASPIRE 回归测试：

```bash
.venv/bin/python -m pytest -q \
  tests/test_aspire_campaign_controller.py \
  tests/test_aspire_lift2_architecture.py \
  tests/test_aspire_experiment.py \
  tests/test_aspire_transfer.py
```

静态检查：

```bash
.venv/bin/python -m py_compile \
  robolab/benchmark/campaign_manifest.py \
  robolab/benchmark/sim_queue.py \
  robolab/benchmark/simulation_executor.py \
  scripts/isaac_sim_worker.py \
  scripts/maintain_sim_queue.py \
  scripts/run_aspire_parallel_campaign.py \
  scripts/run_aspire_campaign.py

git diff --check
```

真实 Isaac 验证需要：

- `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python` 可用且为 Python 3.11。
- Isaac Sim/Isaac Lab 能正常 headless 启动。
- Codex 认证可用。
- service config 中所有外部服务健康。
- GPU 0 没有其他不受控 Isaac 实例。

## 9. 已知限制和操作注意事项

- 当前不是 resident `SimulationApp`，每个 Job 仍有 Isaac startup cost。
- category-aware wave scheduler 已实现；`fifo` 仍是默认策略，使用
  `one_per_category` 时需在 task 中声明 `category` 或接受隐式 `default` 类别。
- queue DB 已支持 campaign/namespace 隔离；不同 campaign 可以共享 DB 但仍共享全局
  单 active GPU slot。运维清理必须使用 namespace-scoped maintenance CLI，不要直接删
  DB、WAL 或 SHM 文件。
- policy restricted builtins 不是完整安全沙箱。
- Worker 只允许 ASPIRE Lift2 的两个 native wrapper；新增 evaluator 时必须同时更新入口 allow-list、输入提取和测试。
- Worker 会清除敏感环境变量。若未来某个 native service 确实需要凭证，应通过受控 secret broker 或仅 Worker 可读的配置提供，不能重新把全部 Agent 环境透传给 Job。
- 不要把 queue path 放进 child output directory 后让 child 自己清理；队列生命周期属于父 campaign。
- 不要在还有 queued/leased/running Job 时停止父 Worker，除非正在测试 crash recovery。
- 不要仅依据 child 进程 return code 判断完成，必须通过 final report 和 hash gates。

## 10. 完成定义

第一阶段可以在以下条件满足后视为可用于批量实验：

- 两任务和五任务真实 smoke 均通过。
- 并行时只有一个 active Isaac Job。
- 强制 crash/resume 通过。
- 没有跨 child artifact、skill、Agent session 或日志污染。
- 敏感变量不出现在 Job payload、native child env、日志和报告中。
- 所有非 Isaac 单元/回归测试通过。

Resident Isaac 阶段只有在以下条件满足后才能完成：

- evaluator 已拆成可复用 session API。
- reset invariants 和 health gate 已实现。
- task/scene 切换失败时会 recycle，而不是继续污染下一 Job。
- A→B→A、timeout、crash 和长期 soak tests 全部通过。
- subprocess backend 仍可作为稳定 fallback。
