# Ours 运行时资源、方向工作包、Critic、Case 与文档/测试清理实施任务

> **交给 Codex 执行的工程任务书**
>
> 审计基线：`yutonglilili/benchmark_new`，`main@b9d7acfcd773b1e98df1f79057b6a39ee9234049`（2026-12-03，`12.3 Ours 架构修改2`）。
>
> 执行前必须重新读取当前 Git HEAD 和工作区状态。若仓库已有后续提交，以当前代码为准；保留不冲突的后续修复，禁止回滚。
>
> 本任务不是重新设计 Ours。目标是把现有架构中不必要的进程启动、方向包重复装配、Critic 可靠性、Case 准备耗时、过时文档和零散测试整理好。**从根因修复，不叠加平行架构，不引入复杂进程管理器，不重构 Rebuffer，不改变实验方法和评分协议。**

---

# 0. 不可改变的当前方法边界

以下内容全部保留，不得在本次修改中重新设计：

1. Ours 使用 Codex CLI + DeepSeek API 作为默认模型组合；其他已支持后端继续可选。
2. 每个外轮只运行一次 A12。
3. A12 选择 1–3 个独立问题，每个问题属于五个既有 Q 方向之一；多个问题可以属于同一个 Q。
4. 每个问题最多三轮 A3；每轮生成三个新候选，按固定离线 case 和 critic 评分选择 Top1。
5. 当前 Top1 达到现有 READY 标准后，允许提前结束内循环；READY 判断继续由宿主完成。
6. 每个问题最多向 A4 交付一个最终候选工具。
7. A4 自主生成 1–5 个完整任务程序，优先考虑有效使用本轮候选工具，但不强制生成基线、消融或固定组合。
8. A5 根据真实执行结果自主判断工具池如何增删改、替换、合并和拆分。不得恢复脚本化质量准入门槛。
9. 原始工具保持锁定；生成工具和候选工具使用现有版本及绑定机制。
10. Rebuffer 继续保留一个全局工作包、五个方向工作包、完整 trace 筛选和五方向 Q 标签。
11. 离线 Case 继续从现有历史真实 context index 准备，不改成从全局/方向工作包直接抽样。
12. 保留现有 case 采样、每 seed 配额、`InputUnavailable`、独立隔离执行、300 秒单次隔离调用限制、progress 恢复和成功后冻结。
13. 保留 Codex 会话恢复、原生 trial ownership、Resident、MPS、进程树停止证明、UNKNOWN 对账、原始工具权限和正式评分规则。

本次只修改下文明确指出的工程问题。

---

# 1. 运行时资源与进程生命周期：先建立真实所有权，再修复不必要启动

## 1.1 先区分进程，不要把所有 PolicyProcess 混为一谈

当前 Ours 至少涉及以下不同执行实体：

| 执行实体 | 作用 | 预期生命周期 |
|---|---|---|
| Campaign 主进程 | 调度任务、外轮和阶段 | 整个 campaign |
| Campaign task worker/thread | 多任务批次并行 | 一个 task batch，批次结束必须 join |
| Resident Isaac 服务 | 在一个 GPU slot 上串行执行多个 native trial，复用 Isaac 环境 | 当前 task/phase/slot 的既定服务周期 |
| MPS daemon | GPU 的实验私有 MPS 服务 | 由对应 MPS owner 创建和关闭 |
| ProcessJobs supervisor | 监督一个 native/offline/model 子任务并清理整棵子进程树 | 一个 job |
| Native worker | 实际运行一个 native trial 或 resident 服务 | 由对应 supervisor 管理 |
| PolicyProcess（policy） | 隔离执行 A4 提交的机器人控制程序 | 一次 trial 中的一次 policy 执行 |
| PolicyProcess（tool worker） | 隔离执行生成工具及其嵌套依赖 | 仅在本次程序确实使用生成工具时创建；一次 trial 共用一个 |
| Offline isolated worker | 执行 prepare、tool、critic、effect 等不可信代码 | 一次隔离调用 |
| Self-test worker | 执行 Agent 自测 | 一次 self-test |
| Model job / Codex CLI 子进程 | 执行一个 Agent 阶段的模型请求 | 一个阶段 turn/job |
| Model lease renewer thread | 续租模型服务 lease | 一个 lease，结束时 join |
| Process reaper / cleanup thread | 在进程退出较慢时完成最终 wait 和资源释放 | 仅在异步清理需要时存在，必须可观测 |

必须检查真实调用链，确认每个实体由谁创建、谁持有句柄、在哪个边界关闭、如何证明停止。不能只凭类名或文件名判断生命周期。

## 1.2 当前已确认的工具 Worker 启动问题

重点检查：

- `policies/ours/tool_pool/monitor.py`
- `policies/ours/tool_pool/builder.py`
- `policies/ours/tool_pool/runtime_public.py`
- `robolab/benchmark/policy_execution.py`
- `policies/ours/resident.py`

当前 `Monitor.bind()` 在 `self.sites` 非空时创建工具 `PolicyProcess` 并调用 `prepare()`。

但 `self.sites` 当前来自冻结 registry 中所有可用生成工具的 sites。它表示“程序有权调用这些工具”，不等于“当前 policy 实际会调用这些工具”。

因此，即使 A4 程序完全不使用生成工具，也可能额外创建并准备一个工具 Worker。

**不要简单改成第一次调用工具时才启动。** 这会把进程初始化、隔离环境建立和依赖加载延迟到机器人执行路径中，第一次调用可能明显变慢，甚至让本次动作等待 Worker 启动。

## 1.3 正确目标：仿真环境准备完成后、policy 动作开始前做工具预检

正确的准备边界是：

1. native trial 已创建当前 Isaac 环境。
2. policy 执行环境及其 `execution_directory`、`import_directory`、`task_tmp`、`_check_policy_execution` 已可用。
3. 公开 API 已绑定。
4. **提交的 policy 代码尚未开始执行。**
5. 在这个边界检查本次冻结程序实际需要的生成工具；如需要，提前启动并准备一个工具 Worker。
6. 完成后才开始执行提交的 policy 代码。

不要求在 Isaac 进程创建之前启动 Worker，因为 `PolicyProcess` 需要当前 trial 的真实运行目录、隔离挂载和执行检查回调。不要为了提前启动而复制一套环境路径或预算逻辑。

## 1.4 怎样准确确定本次程序实际需要哪些生成工具

当前 `Builder.build()` 已经同时拿到：

- `policy.py`
- `helpers/*.py`
- 本次允许使用的 aliases
- 工具依赖闭包

应在程序封存时，从**冻结的 policy/helper 源码**得到一份精确的 `required_tool_sites`（或语义等价字段），并随 registry/bundle 一起封存。

优先使用 Python AST 分析 `scope.call(...)` 的工具调用：

- 只把当前程序实际声明调用的生成工具 alias 计入 required set。
- 验证每个 alias 确实存在于本程序冻结 registry。
- 对动态工具名要有明确处理：如果当前代码可以通过静态源码确认，则正确提取；如果不能可靠确认，不允许用正则猜测或静默漏掉依赖。优先要求 A4 使用明确的工具 alias 调用，并在交付校验中给出可理解的错误。
- 不要扫描任意字符串后把出现过的 alias 都当成依赖。
- 不要把全部允许工具都当成实际依赖。
- 不要通过 AST 静态分析限制工具的可调用权限。

`registry["aliases"]`、`registry["sites"]` 和完整可用工具目录继续保持现有含义，不能为了减少 Worker 启动而删除 A4 的工具调用权限。新增的 required set 只用于运行前资源准备，不用于授权。

`Builder.verify()` 必须验证 required set 与冻结源码/registry 一致，确保它属于本次不可变程序身份，不能在运行时被替换。

如果当前程序确实不使用任何生成工具，required set 为空。

## 1.5 Worker 准备规则

在 `Monitor.bind()` 或与其等价的 policy 执行前准备入口中：

- required set 为空：不创建工具 Worker。
- required set 非空：创建并准备一个工具 Worker。
- 一个 trial 内不论使用几个生成工具，都只创建一个工具 Worker。
- Worker 的依赖闭包由现有 Builder/registry 提供。
- 允许在 policy 动作开始前预加载本次所需的工具模块及其依赖，但只能导入/准备，不能调用 `run()`、不能调用物理 API、不能改变机器人状态。
- 如果当前工具模块的 import 需要公开 API namespace，按现有 `runtime_public.dispatch()` 的加载顺序复用同一套初始化逻辑，不另造一套工具加载器。
- 第一次实际工具调用时只做正常 dispatch，不再创建进程、不再执行隔离环境 bootstrap。
- Worker 初始化或预加载失败时，在 policy 动作开始前报基础设施错误；不得让机器人先执行部分动作后才发现 Worker 不可用。

记录少量准备计时：
- 是否需要工具 Worker；
- required tool 数量；
- Worker 启动/prepare 时间；
- required module/dependency preload 时间（如果实现了 preload）；
- 实际工具调用次数。

这些是运行诊断，不进入任务评分、程序身份之外的研究奖励或 Rebuffer 分类。

## 1.6 Worker 生命周期必须继续复用现有所有权机制

`PolicyProcess.__init__()` 当前会通过 `trial_monitor.get()` 注册到 Monitor。

必须继续沿用：

- `Monitor.register_process()`
- `Monitor.close_processes()`
- `PolicyProcess.close()`
- `wait_stopped()` / `stop_receipt()`
- 原有 reaper 和 finalization deadline
- trial finish receipt 与资源保留规则

不得重复注册，不得创建另一个 WorkerManager，不得使用 daemon thread 代替原有停止证明。

Worker 预检成功后，即使 policy 在第一次工具调用前异常退出，也必须由原 Monitor 正常清理。

## 1.7 对整个 My_Project 做进程/线程所有权审计

全仓搜索并追踪至少以下创建入口：

```bash
rg -n \
  'subprocess\.Popen|Popen\(|multiprocessing|Process\(|Thread\(|ThreadPoolExecutor|ProcessPoolExecutor|ProcessJobs\(|PolicyProcess\(|MpsPool\(|ResidentSlots\(|atexit\.register|signal\.signal|\.start\(\)|\.join\(\)|\.close\(\)' \
  My_Project \
  --glob '!third_party/**' \
  --glob '!policies/ASPIRE/**'
```

以上只是初筛，必须继续追踪实际调用者和 owner，不能只做文本统计。

重点核对：

### A. Resident Isaac 服务

- `policies/ours/tool_pool/resident_slots.py`
- `policies/ours/tool_pool/robot_job.py`
- `policies/ours/tool_pool/execution.py`
- `policies/ours/campaign.py`
- `policies/ours/resident.py`
- `robolab/benchmark/aspire_execution.py`

当前 Resident 服务通过 `robot_job.py --serve` 持有 `OursTrialExecutor`，串行处理 slot 请求，并在没有请求时轮询。

这是为避免每个 seed 重启昂贵 Isaac 环境而设计的持久服务，不能直接删除，也不能因为它在 A12/A3 推理期间暂时没有请求就认定为泄漏。

需要确认：
- 它的实际 owner 是哪个 task/slot/phase。
- task 完成、异常、取消和 campaign 中断时是否都会调用 `native.close()`。
- `ResidentSlots.close()` 是否等待 ProcessJobs 的整树停止证明。
- 服务是否可能在 owner 结束后继续运行。
- 它在 Agent 推理期间的 idle 时间和 GPU 占用是多少。

记录服务启动、最后请求结束、停止请求、最终停止时间。**先测量 idle 成本与重启 Isaac 的实际代价，再决定是否缩短 Resident 生命周期。** 不要为了减少进程数量，直接改成每个 seed 重启 Isaac。

### B. MPS 服务

检查 `robolab/benchmark/cuda_mps.py` 及其所有创建方：

- 一个 GPU 是否只由当前 owner 创建一个 MPS 服务。
- MPS daemon 的 owner 是否与 Resident/TrialExecutor 生命周期一致。
- 正常结束是否调用 `MpsPool.close()`。
- 取消和异常是否执行相同清理。
- 清理无法确认时是否保留 owner 记录并 quarantine GPU。
- 不得在未确认旧服务停止时启动新服务。

MPS 是 GPU 资源服务，不是可以随意删掉的冗余子进程。

### C. ProcessJobs supervisor 与 waiter thread

检查 `robolab/benchmark/process_job.py`：

- 每个 job 一个 supervisor、一个受其管理的 worker tree。
- supervisor 负责 subreaper 和整树清理。
- `submit()` 中 `threading.Thread(process.wait, daemon=True)` 是 supervisor 子进程的 wait/reap 线程，不是业务 worker。
- 验证 supervisor terminal 后 waiter thread 能结束，不留下无主线程或僵尸进程。
- 如需要跟踪 waiter，采用每个 ProcessJobs 实例内的小型句柄记录，不要增加全局线程池或常驻监控线程。

不得删除 supervisor/subreaper 来换取表面上的进程数量下降。

### D. PolicyProcess reaper

检查 `robolab/benchmark/policy_execution.py`：

- 正常 close 是否同步完成。
- namespace teardown 慢时 `_reaper` 是否继续持有资源，直到 process wait 和临时目录清理完成。
- `Monitor.close_processes()` 是否等待原有 finalization deadline。
- 未确认停止时 trial 是否保持不可复用，资源是否不会被提前删除。
- reaper pending 必须进入 stop receipt，不能静默遗留。

这是必要的异步清理机制，不要删除。

### E. Resident cleanup thread

检查 `robolab/benchmark/aspire_execution.py` 中 `_defer_resident_cleanup()`：

- 只在同步清理无法及时完成时启动。
- 必须继续等待 process、关闭 pipes、释放 runtime。
- 资源必须保持到进程确实退出。
- 线程是否有可追踪的 owner、pending 状态和最终完成证据。
- 不能因为它是 daemon thread 就把它当成无需清理。

### F. 模型 lease renewer

检查 `robolab/benchmark/codex_runtime.py`：

- renewer 只在 lease 存续期间运行。
- finally 中设置 done 并 join。
- `renewer_stopped=False` 必须保留为明确清理失败，不可当作正常完成。
- 不得让旧 renewer 在下一阶段继续续租。

### G. ThreadPoolExecutor

分别检查：

- `policies/ours/campaign.py`：跨 task batch 并行，只有配置允许且 GPU group 不重叠时才需要，保留。
- `policies/ours/tool_pool/execution.py::run_native_slots()`：当前 `ExecutionCache.workers` 默认是 1。全仓检查是否有其他赋值。如果始终固定为 1，当前每个 wave 创建 `ThreadPoolExecutor(max_workers=1)` 没有并行收益，可直接改为同步执行 `run_slot(0)`，删除无意义线程层；如果实际有合法多 worker 配置，则保留。
- A12/A3 多问题并行如果已存在，确认它只在问题之间并行，不创建不受控后台线程。

### H. Workspace jobs 与 self-test 子进程

检查：
- `robolab/benchmark/stage_tools.py`
- `robolab/benchmark/workspace_tools.py`
- `policies/ours/tool_pool/self_test.py`
- `policies/ours/tool_pool/self_test_worker.py`

确认 stage job 在阶段发布前被完成/取消；self-test 结束时不遗留 worker、子进程或 mount namespace。

## 1.8 进程审计交付

Codex 必须提供一张真实表格：

| 进程/线程 | 创建位置 | owner | 生命周期范围 | 正常关闭位置 | 停止证明 | 是否需要保留 | 实际问题/修改 |
|---|---|---|---|---|---|---|---|

区分：
- 正常的短期子进程；
- 有意持久复用的 Resident/MPS；
- 条件触发的 cleanup/reaper；
- 真正没有 owner 或停止证明的泄漏；
- 只在每个 wave 创建、但只有一个 worker 的冗余线程层。

**不允许仅凭“进程活着”就判定泄漏。必须证明它已超出 owner 生命周期，或没有实际用途。**

---

# 2. 方向工作包：A12 结束后再整理选中方向，每个 Q 只整理一次

涉及：

- `policies/ours/tool_pool/controller.py`
- `policies/ours/tool_pool/services.py`
- `policies/ours/tool_pool/records.py`
- 相关 A12/A3 prompt
- `scripts/ours/tests/test_problem_evolution.py`
- `scripts/ours/tests/test_r2_io.py`

## 2.1 当前问题

当前 A12 的材料准备会构建全局和五方向历史材料；A12 选出问题后，`_search_problems()` 又按每个问题调用 `s.packet(..., Q, "A3", ...)`。

这有两个不必要的成本：

1. A12 尚未决定方向时，已经准备了不一定会使用的方向包。
2. 两个问题属于同一个 Q 时，A3 方向包会重复整理。

## 2.2 正确时序

### A12 启动前

只准备：
- 现有全局工作包；
- 五方向的轻量级统计/目录信息（如果 A12 选择问题确实需要这些统计）。

不要预先完整装配五份方向工作包。

A12 仍然可以通过全局工作包分析完整 trace、任务表现和所有工具调用；它只需要在提交问题时给出 Q 标签。

### A12 交付 problems.json 后

宿主先校验 1–3 个问题的 manifest，然后：

```text
problems.json
    ↓
提取所有问题 Q
    ↓
去重得到本轮实际需要的 Q
    ↓
每个唯一 Q 整理一次现有方向工作包
    ↓
建立本轮局部只读 packet_by_q
    ↓
进入各问题独立 A3
```

例如：
- p01 manipulation
- p02 manipulation
- p03 navigation

只整理两份方向工作包：
- manipulation 一份
- navigation 一份

p01 和 p02 共享 manipulation 的只读材料，但它们的 target、preparer、bundle、critic、epoch、搜索状态和 Agent 会话完全独立。

## 2.3 实施要求

- 复用现有 `records.history()`、`records.sample()`、`services.packet()` 和现有 Q 筛选逻辑。
- 不改变 trace 的选择规则、数量、成功/失败标签、工具效果筛选和方向包内容语义。
- 不新增 Rebuffer 数据库、缓存服务或新的工作包类型。
- 方向包只在当前外轮内缓存；不跨外轮持久化。
- 每个问题收到独立的外层 packet/material 字典，底层不可变文件内容可以共享引用。
- 不同 Q 的包可以按当前简单执行方式准备；不要为了最多三个问题引入复杂任务调度器。
- A12 prompt 改为先分析全局工作包和轻量方向统计，选择问题后由宿主准备对应方向包。
- A3 仍然只看到自己的问题材料和对应 Q 的方向包。

## 2.4 验收

三个问题 p01/p02/p03，Q 分别为 manipulation/manipulation/navigation：

- A12 阶段不完整构建全部五方向包。
- A12 结束后只构建两个方向包。
- `s.packet(..., "A3", ...)` 对 manipulation 调用一次、navigation 调用一次。
- A3 仍然启动三个独立问题阶段。
- p01/p02 的 case、critic、epoch、workspace、champion 不共享。
- 修改 p01 的材料不会改变 p02。
- 全局包和五方向包的原有 trace 筛选结果不因本次时序修改改变。

---

# 3. Critic：加强质量与接口，但不增加 Agent 阶段

涉及：

- `policies/ours/tool_pool/prompts/target_critic.md`
- `policies/ours/tool_pool/critic_template.py`
- `policies/ours/tool_pool/ours_critic_api.py`
- `policies/ours/tool_pool/critic_math.py`
- `policies/ours/tool_pool/search.py`
- `policies/ours/tool_pool/self_test.py`
- A12 critic tests

## 3.1 当前需要修正的风险

当前 `ours_critic_api.assessment()` 对 score 的检查较严格，但对 `ready` 和 `measurements` 的完整合同检查不足；`self_test.py` 对缺少或非 bool READY 的处理也不够明确。

A12 可能写出：
- 只有“函数运行成功”含义的 score；
- 没有对应目标指标的固定分数；
- 无意义的 READY；
- 依赖缺失参考却返回 pass 的 checker；
- measurements 类型错误。

这些可能导致候选排名和 READY 结果失去研究意义。

## 3.2 统一正式返回合同

`evaluate(output, case, api)` 必须返回：

```python
{
    "score": finite_nonnegative_number,
    "ready": bool,
    "measurements": dict
}
```

中央校验必须严格要求：
- score 是有限、非负的数值；
- ready 必须是严格 bool，不能接受 `"true"`、`1`、None 或缺失；
- measurements 必须是 dict；
- 不符合合同应作为 critic 错误记录，不得静默替换成 0 或 False。

优先复用 `critic_math.score_result()`，不要复制一套校验。

`check_effect()` 继续使用：
- `pass`
- `fail`
- `unknown`

缺少同一检查点的物理参考或观测时返回 unknown，不伪造 pass。

## 3.3 打磨 A12 critic 提示词

A12 必须：
1. 先确定本问题真正希望改善的功能和可观测量。
2. score 必须反映这个目标，不得仅奖励函数运行成功、输出存在或格式正确。
3. 分数方向必须明确：更好输出得到更高分。
4. measurements 必须保存能解释 score 的关键指标。
5. READY 必须是预先定义的合格条件，不等于 score 非零，也不等于 Agent 认为已完成。
6. READY 条件应当能从冻结 case 和当前 critic 实际获得的参考中判断。
7. 不能把离线输出质量说成真实机器人成功。
8. 真实物理效果缺失时使用 unknown。
9. 相同输入、参考、参数和 critic 应得到确定性结果。
10. 只声明实际会使用的 references，不猜单位、坐标系和语义。

`prepare_inputs.py` 只做真实 context 的字段提取、必要数值转换、单位规范化和输入检查；不在里面实现候选工具算法，不扫描 trace，不启动仿真，不读取大量外部文件。

## 3.4 A12 自测

复用现有 self_test：
- 每个问题至少选少量代表 case。
- 提供能区分好坏输出的 fixtures。
- 验证 score 排序、measurements、READY 和 reference binding。
- 对缺失物理证据验证 unknown。
- 没有 event fixture 时明确标记 effect 未经样例验证，不伪造物理效果通过。

不增加 Critic Agent、不增加奖励模型、不改变正式 scorer。

---

# 4. Case 准备：保留现有来源和隔离，只做有数据支持的简化

涉及：

- `policies/ours/tool_pool/context_index.py`
- `policies/ours/tool_pool/preparation.py`
- `policies/ours/tool_pool/records.py`
- `policies/ours/tool_pool/sandbox.py`
- `policies/ours/tool_pool/views.py`
- `policies/ours/tool_pool/prompts/target_critic.md`
- `scripts/ours/benchmark_r2_cpu.py`

## 4.1 当前来源必须保持不变

全局工作包和五方向工作包仍用于 Agent 分析。

Case 的来源仍是：
1. 允许历史窗口中的真实 trace；
2. 由 `context_index.merge_contexts()` 建立的 context index；
3. 通过 target 的 `context_operations` 精确预筛；
4. `prepare_inputs(context)` 逐条判断适用性；
5. `ordered_entries()` 进行现有成功/失败、seed 和 program 均衡采样；
6. 固定有效 case 集合并冻结。

不要改成从工作包中的代表 trace 直接抽 case。

## 4.2 已有优化继续保留

- 原始 trace 身份和 checksum。
- 只验证当前索引实际消费的 monitor/index/context/参考证据。
- `context_operations` 精确 operation 预筛。
- 每 seed 最多四个有效 case。
- `InputUnavailable` 不占有效 case 配额。
- 失败/成功均衡采样。
- 每条不可信 preparer 独立隔离执行。
- progress 恢复和成功后冻结。
- case、target、preparer、critic 的现有身份关系。

## 4.3 只允许以下简单优化

### A. A12 提示词减少无效 operation

要求 A12：
- 优先选择最少的必要 operation。
- 不因为 Q 是 manipulation 就列出所有 manipulation operation。
- `context_operations` 必须来自真实发布的 operation 名称。
- 每个 context 独立提供所需输入；不拼接不同 capture 伪造一个状态。
- 预期有效 case 数不足时，在 A12 阶段就说明，而不是让 A3 盲目开始。

### B. Preparer 保持轻量

只做字段提取、格式校验、必要转换和缺失字段报告。核心算法放候选 tool，不放 preparer。

### C. 测量真实耗时和尝试量

在现有 prepare summary 增加少量诊断：
- 总 elapsed seconds；
- operation 预筛后的候选 context 数；
- 实际 preparer 尝试数；
- 有效 case 数；
- 各类排除数量；
- 实际隔离调用数；
- 隔离调用累计 wall time。

这些诊断不进入 preparation identity、case_id、critic score 或程序选优。

### D. 不预先引入新的执行框架

禁止：
- 常驻 prepare worker；
- 批量执行不可信 Agent 代码；
- 放弃每 context 独立隔离；
- 任意限制尝试数量；
- 改变每 seed 配额或成功/失败采样；
- 为了性能跳过未知 context；
- 新建并行任务池、数据库或复杂缓存层。

如果真实运行测量表明主要成本是隔离进程启动，先报告数据和影响，再提出最小方案；本次不要擅自改变隔离语义。

## 4.4 性能验收

复用现有 `benchmark_r2_cpu.py`，在相同 fixture 和输入上比较：
- context index 时间；
- 全局包和选中方向包准备时间；
- 1/2/3 个问题的 case 准备总时间；
- context 候选数、隔离调用数、有效 case 数；
- 输入内容和 critic 分数一致性。

R2 名称如果保留，必须明确它是固定性能基准，不是运行时入口。若代码已经不再使用它，可改成通用名称，但不要保留两份相同 benchmark。

---

# 5. 四个 Agent 阶段提示词与角色职责统一检查

涉及：
- `prompts/common.md`
- `prompts/target_critic.md`
- `prompts/inner_propose.md`
- `prompts/program_compose.md`
- `prompts/pool_maintain.md`
- `agent.py`
- `views.py`
- `stage_tools.py`
- `self_test.py`

逐份阅读完整提示词，检查当前文件路径、工具名称、交付 schema、阶段权限、职责和前后引用。

必须保持：

### A12
负责全局任务分析、提出 1–3 个问题、赋予 Q、定义功能目标、输入准备和 critic。A12 不写候选工具，不写完整机器人程序，不修改正式池。

A12 在问题提交前主要使用全局工作包和轻量统计；方向包由宿主在问题确定后准备。

### A3
只优化当前问题。每轮三个候选、最多三轮、固定 case/critic、Top1 和 READY 由宿主决定。不得修改 target/preparer/case/critic，不更新正式池，不写完整任务程序。

### A4
以完成当前任务为最高目标。优先认真阅读本轮候选工具的功能、输入输出和使用方案，尽可能在程序中有效使用候选工具：
- 先确认候选输入从哪里获得；
- 在合适的任务步骤调用；
- 将工具输出实际用于后续控制决策或动作参数；
- 可以组合正式工具和本轮候选；
- 可以改进完整控制流程、动作顺序、参数、重试和恢复；
- 不为提高工具调用率而添加无效调用；
- 不强制生成基线或消融；
- 可以生成 1–5 个有实质意义的完整程序；
- 不得把“工具已注册/可见”描述为“已经实际调用”。

### A5
直接阅读真实执行结果、工具调用状态、局部效果、完整任务结果和当前工具池，自主决定维护操作。不得出现脚本质量阈值、eligibility、正向 reward 准入等已删除机制。

所有提示词都要删除：
- 已废弃 A1/A2 生产角色；
- 已删除 program_plan/trial_report/eligibility 的说明；
- 强制 B/消融；
- 错误的阶段自测命令；
- 不属于当前角色的职责；
- 过时路径和字段。

不要为了“提示词更全面”不断加字。优先删除矛盾和重复说明。

---

# 6. My_Project 文档：形成一套各司其职的文档，不再增加竞争规范

先生成内部审计清单（不必作为新长期文档提交），逐份核对文档是否对应当前代码、是否仍有实际用途、是否引用已删除路径。

## 6.1 必须保留的核心文档及职责

| 文档 | 职责 | 修改要求 |
|---|---|---|
| `AGENTS.md` | Agent/Codex 工作规则、输出路径和唯一规范约束 | 保留；更新过时约束，但继续规定 Ours 唯一规范 |
| `README.md` | 项目入口、方法选择、模型默认和常用命令 | 修正默认后端为 Codex CLI + DeepSeek；Harness/Qwen 说明为可选后端 |
| `OURS_IMPLEMENTATION_PLAN_new.md` | Ours 唯一架构、方法、实现和验收规范 | 更新当前 HEAD、现行 v5 机制、资源生命周期和本次修改记录 |
| `BENCHMARK_WORKFLOW.md` | 三方法共同评测协议、seed、预算、结果目录 | 保留；只记录跨方法共用规则，不重复展开 Ours 内部机制 |
| `AGENT_TOOL_API.md` | 公开 Agent Tool API 唯一人工说明 | 对照 ToolSpec/白名单/实际绑定，更新过时日期、字段和路径 |
| `TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md` | 任务指令、成功条件、场景和 seed 索引 | 对照当前 task 表与 Python task 实现更新 |
| `USD_SCENE_OPTIMIZATION_PLAN.md` | 场景优化唯一规范 | 对照现行资产和生成脚本检查，保留有效规则 |
| `SIM_ASSET_ISSUES.md` | 仿真资产问题及历史证据 | 将已解决、未解决、证据已归档的条目分清；不可把失效路径写成当前可复核证据 |
| `docs/architecture.md` | 项目整体架构 | 按当前代码重写过时模块和路径 |
| `docs/execution_and_agent_architecture.md` | 公开执行语义、方法责任和边界 | 保留独立价值；与 architecture.md 分工清楚，不重复整段架构 |
| `docs/adding_tasks_and_scenes.md` | 新增任务和场景的开发指南 | 修正实际目录、任务表、seed 和验证命令 |
| `policies/README.md` | 方法目录和入口 | 保留并核对路径 |

## 6.2 Ours 重复文档必须清理

当前存在：

- `OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN.md`
- `OURS_VNEXT_ARCHITECTURE_AND_CODE_MODIFICATION_PLAN_R2.md`

两份内容完全相同，并且违反 `AGENTS.md` 中 Ours 只有 `OURS_IMPLEMENTATION_PLAN_new.md` 一个长期规范的要求。

处理：
1. 先把仍然有效的当前信息迁移到 `OURS_IMPLEMENTATION_PLAN_new.md`。
2. 检查全仓链接和引用。
3. 删除两份重复的 vNext 文件。
4. 不再新增 `v3/v4/R3/next` 等并行长期规范。

当前 `OURS_IMPLEMENTATION_PLAN_new.md` 顶部基线仍写 `3178d28`，必须更新到实际 HEAD，并明确当前协议状态。历史记录保留在历史章节，不得把旧方案伪装成当前规则。

## 6.3 其他文档逐份处理

### `ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md`
这是 ASPIRE 的大型历史/实现文档，不是 Ours 当前规范。检查它是否仍有未迁移的有效 ASPIRE 规则：
- 当前规则进入 `BENCHMARK_WORKFLOW.md` 或对应 ASPIRE 文档；
- 已结束的重构过程可标为历史记录；
- 不要把 190 KB 历史内容继续当作当前三方法总规范；
- 不因它很长就直接删除独有的历史证据。

### `main_results/*.md`
这些是正式实验结果报告，作为不可变结果保留，不改写数值。可以在 README 增加简短目录，标清日期和比较范围。

### `configs/agent_tools/REMOTE_SERVICES.md`
检查服务配置和实际环境变量，保留仍在使用的远程服务说明。

### `configs/harness/README.md`
Harness 仍是可选后端时保留，但明确它不是当前默认后端。

### `policies/aspire_family/README.md`、`policies/cap-x/README.md` 和 CAP-X docs
属于其他方法的使用/开发说明，核对当前入口后保留，不与 Ours 规范合并。

### `tools/debug/README.md`
确认对应 debug 工具仍存在；不存在的入口删除或更新。

### `robolab/tasks/combo_skill_tasks/README.md`
对照当前组合任务代码检查，保留有效任务开发说明。

### `assets/**/README.md`、NOTICE、LICENSE、模型/场景日志、manual_codes 各任务 README
这些可能是资产来源、许可、手写程序或任务工件说明，不属于 Ours 架构规范。保留仍对应真实资产的说明，不进行无差别删除。

### Vendored 内容
`policies/ASPIRE/`、`policies/cap-x/` 的上游文档、许可证、第三方说明，以及 `third_party/` 内文档，不做项目级批量清理。除非是本项目自己的明确修改，否则不要改动上游文件。

## 6.4 文档验收

- 所有 Markdown 内部链接有效，或明确标为历史归档。
- 所有命令、路径、配置字段在当前代码中存在。
- 默认模型描述与配置一致。
- Ours 现行规则只有一个权威来源。
- 实验结果报告不被改写。
- 历史文档明确区分当前规则与当时记录。
- 不新增重复架构文档。

---

# 7. Test 脚本清理：保留必要回归能力，合并一次性验证文件

**重要原则：测试脚本本来就不应在正式实验运行时执行。它们是 Codex/开发人员修改代码后的回归保护，不因“不在实验中调用”就全部删除。**

当前重点检查：

- `scripts/ours/tests/` 中的 Ours 回归测试；
- `scripts/ours/test_deferred_facts_isaac.py`；
- `scripts/ours/test_privileged_isaac.py`；
- `scripts/ours/accept_resident.py`；
- `scripts/ours/benchmark_r2_cpu.py`；
- `scripts/validation/` 中的人工验收脚本；
- `third_party/` 上游测试（禁止删除）。

## 7.1 先分类

将现有测试分成：

1. 核心回归测试：保护协议、评分、工具池、数据边界、trace、恢复和生命周期。
2. 一次性修复测试：文件名带 followup、commit hash、R2、codex_fixes 等，通常可以将断言合并到所属模块。
3. 手工 Isaac/GPU 验收：不是自动单元测试，但有真实硬件验收价值。
4. 性能基准：用于比较耗时和读取量，不属于正式实验入口。
5. 已无代码消费者、无独有断言、无可复现输入的废弃测试。

## 7.2 必须保留的回归覆盖

至少保留以下行为的测试：
- A12/A3 多问题隔离、三候选、READY、Top1；
- critic 返回值和自测；
- tool registry、依赖闭包和原始工具锁定；
- trace checksum、原执行身份、数据边界；
- monitor effects 和调用关联；
- ProcessJobs/subreaper；
- PolicyProcess 停止、reaper 和资源保留；
- Resident slot 启动、复用、取消、退休；
- MPS owner、quarantine 和 cleanup；
- stage budget、resume、Codex 会话；
- 真实结果复用和 final flow。

## 7.3 合并一次性测试

逐个阅读所有 `scripts/ours/tests/test_*.py`，不能仅凭文件名删除。

将一次性修复文件中有独立价值的断言合并到对应长期测试模块。确认断言已经在统一测试中覆盖后，再删除原文件。

禁止：
- 删除失败测试来获得全绿；
- 仅保留 happy path；
- 删除进程/恢复/清理安全测试；
- 将测试代码导入生产模块；
- 把测试执行加入正式 experiment launcher。

## 7.4 手工硬件测试与性能基准

- `test_privileged_isaac.py`、`test_deferred_facts_isaac.py` 等如果仍有真实硬件验收价值，移到清晰的 validation 目录并改成明确的 acceptance 命名，不要混在普通单元测试里。
- `accept_resident.py` 如果仍是 Native/Resident 实际验收入口，保留并说明用途。
- `benchmark_r2_cpu.py` 如果仍用于比较 context/package/case 准备性能，保留为一个统一性能基准；不要留下多个版本副本。
- `scripts/validation/` 中的脚本逐个检查引用和用途，只有确认不可复现、无独有价值、无调用者后才删除。

## 7.5 测试入口

保留一个明确的 Ours 回归命令，例如：

```bash
python -m unittest discover -s scripts/ours/tests
```

如果测试合并或移动，更新唯一测试入口和相关文档。

正式实验脚本不得自动运行开发回归测试。

---

# 8. 实施顺序

按以下顺序完成，避免多处同时改动导致难以定位问题。

1. **建立当前基线和审计表**：HEAD、工作区、进程/线程创建点、owner、关闭点、文档与测试清单。
2. **修复工具 Worker 预检**：精确计算当前冻结程序需要的生成工具；在 policy 动作开始前准备；无生成工具则不创建 Worker。
3. **调整方向包时序**：A12 前只准备全局材料和必要轻量统计；A12 选择 Q 后，每个唯一 Q 整理一次方向包；同 Q 问题共享只读包。
4. **完善 Critic**：严格返回合同、自测样例、A12 提示词。
5. **测量并精简 Case 准备**：保持现有数据来源和隔离语义，先测再改。
6. **进程/线程生命周期验收**：逐 owner 验证正常、异常、取消和 resume 路径。
7. **文档统一**：迁移现行信息、删除重复 vNext、修正 README 和过时路径。
8. **测试清理**：合并一次性测试，保留关键回归和人工硬件验收。
9. **完整回归和 diff 审计**。

---

# 9. 必须新增或更新的验收测试

## 9.1 Tool Worker preflight

- bundle 有多个可用生成工具，但 policy 未引用任何生成工具：Worker 创建数为 0。
- policy 引用一个生成工具：policy 动作开始前 Worker 已准备好。
- policy 引用多个生成工具：仍然只有一个 Worker。
- 生成工具有嵌套依赖：依赖闭包可用，实际嵌套调用正常。
- 第一次真实工具调用时不再启动 Worker。
- required alias 与冻结 registry 不一致：Builder 在 trial 启动前拒绝。
- Worker prepare/preload 失败：任何机器人动作开始前终止，原有清理机制有效。
- trial 正常/异常/取消：PolicyProcess 和 Tool Worker 都有停止证明。
- 只调用原始 API：行为不变，不创建 Tool Worker。

## 9.2 方向工作包时序

- A12 前不完整构建五个方向包。
- A12 选择 p01/p02 同 Q、p03 不同 Q。
- 每个唯一 Q 只构建一次 A3 包。
- 同 Q 的问题共享只读材料。
- 不同问题的 target/case/critic/epoch/workspace 完全隔离。
- 原 `records.history()` 和 Q 筛选结果不变。

## 9.3 Critic

- 缺少 score、ready 或 measurements。
- ready 是字符串、整数、None。
- score 是 NaN、Infinity、负数或非数值。
- measurements 不是 dict。
- 好坏样例排序符合目标。
- READY 只在明确条件满足时为 True。
- 缺失真实物理参考时 effect=unknown。

## 9.4 Case

- 相同历史输入、相同 target/preparer、相同 seed 下 case 实质内容一致。
- operation 不存在时在启动隔离调用前拒绝。
- InputUnavailable 不占有效 case 配额。
- progress 恢复不重复执行已完成的 prepare。
- context/trace/monitor/index 被篡改时仍能发现。
- 每 seed 配额和成功/失败均衡采样不变。
- 统计耗时不改变 case identity 和排名。

## 9.5 Process lifecycle

对每种 owner 路径至少覆盖：
- 正常完成；
- policy exception；
- Worker bootstrap failure；
- native timeout；
- cancellation；
- controller interruption/resume；
- process tree stop unconfirmed。

检查：
- 该 owner 创建的子进程全部有归属；
- 正常完成后无仍运行的 owned process；
- reaper pending 必须有明确 receipt；
- stop 未确认时不删除仍被使用的临时目录；
- 不把 UNKNOWN 或基础设施错误伪装成任务失败；
- MPS 无法确认停止时仍 quarantine。

---

# 10. 不允许的修改

本次禁止：

- 重构 Rebuffer 数据模型、全局包或五方向包的筛选算法；
- 把 case 来源改成工作包；
- 增加新的 Agent 阶段；
- 增加全局进程管理器、常驻 worker 池或复杂动态调度器；
- 用“第一次工具调用时才启动 Worker”代替预检；
- 静态删除 A4 的工具调用权限；
- 通过 AST 分析限制 Agent 可用的工具集合；
- 修改原始 API 的实现和权限；
- 修改正式评分、seed 分区、成功标准和执行预算；
- 修改 Codex/DeepSeek 配置以外的模型协议；
- 删除 Resident/MPS/subreaper 等有明确资源所有权的基础设施；
- 为了让测试全绿删除安全测试；
- 删除 third_party 或 vendored 上游文档/测试；
- 为每份文档再生成一份新版本文档。

---

# 11. 最终交付

Codex 完成后必须提供：

1. 实际 HEAD 和工作区基线。
2. 进程/线程生命周期审计表。
3. Tool Worker preflight 的实际实现和调用链。
4. A12 后按唯一 Q 准备方向包的实现。
5. Critic 合同和提示词修改。
6. Case 准备前后耗时及内容一致性报告。
7. 文档清单：保留、更新、合并、归档、删除及理由。
8. 测试脚本清单：保留、合并、移动、删除及理由。
9. 全部测试结果、编译检查和 `git diff --check`。
10. 未完成项和真实 GPU/模型验收要求。

**不要只给计划，必须完成代码修改和离线验证。**

如果某项进程的生命周期或某份文档是否废弃无法从代码和调用关系确认，不要猜测删除；保留并明确列出待确认原因。

最终目标是：实验只启动本次实际需要的资源，所有长生命周期进程都有明确 owner 和关闭证明；A12 选定方向后才准备对应方向包；Critic 和 Case 保持可信；My_Project 的规范、文档和测试各司其职，没有互相矛盾或无消费者的重复内容。
