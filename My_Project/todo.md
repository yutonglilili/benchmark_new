# Ours v5 最终运行时问题修复与验收

## 0. 任务背景

仓库：

https://github.com/yutonglilili/benchmark_new

审计基线：

`6811578c666a91f785050fc9116c916587bc9e4e`

工作目录：`My_Project/`

请先检查当前 Git HEAD、`git status` 和实际代码。如果存在更新的提交，以最新代码为准，不回滚已完成的有效修复。

**本次不是重新设计 Ours，而是修复上一轮工程审计发现的少量问题，使其达到能够稳定进行真实 GPU 实验的状态。**

当前已经正确实现的以下机制必须保留：

- 每外轮一次 A12，选择 1–3 个问题。
- 每问题最多三轮 A3，每轮三个新候选，Top1 与 READY 提前退出。
- A12 后按选中的 Q 去重准备方向工作包。
- 全局工作包、五方向 Rebuffer 和原始 trace 筛选保持不变。
- Case 从历史 context index 准备，原采样、隔离、冻结保持不变。
- A4 自主生成最多五个完整程序，优先尝试有价值的新候选工具。
- A5 根据真实结果自主维护工具池，不设置脚本化质量门槛。
- 原始 Tool API 锁定，工具版本不可变。
- Resident/MPS/ProcessJobs/PolicyProcess 的原进程所有权与停止证明保持不变。

本次重点完成四项修复：

1. 简化并修正 Builder 的工具依赖识别。
2. 验证生成工具 Worker 预检及实际运行时间边界。
3. 修复 ProcessJobs 的 waiter 诊断竞态。
4. 清理残留的一次性任务文档，并更新唯一架构规范。

不允许增加 Agent 阶段、复杂进程管理器、额外调度系统或大量特殊兜底分支。

---

## 1. 修复 Builder 的工具依赖识别

### 1.1 当前根本问题

检查：

- `policies/ours/tool_pool/builder.py`
- `policies/ours/tool_pool/runtime_public.py`
- `policies/ours/tool_pool/monitor.py`
- `scripts/ours/tests/test_worker_preflight.py`

目前 `required_tool_sites()` 使用一套较复杂的 Python AST 分析：

- 推断变量值。
- 解析字符串拼接。
- 尝试处理作用域。
- 识别 `.call()`。
- 推算本次程序需要的工具版本。

但任意 Python 代码不可能通过这种有限规则准确确定所有运行时工具调用。

存在两个方向的问题。

**第一，漏掉实际生成工具调用。**

例如：

```python
def run_task(public, tools):
    with tools.effect({}) as scope:
        invoke = getattr(scope, "call")
        result = invoke("trial_w01_p01", {"value": 1})
```

代码实际调用了生成工具，但静态分析可能没有识别，导致没有预先启动 Tool Worker。

**第二，误判无关 `.call()`。**

例如：

```python
client.call("ordinary_operation")
```

这可能只是普通 Python 对象的方法，但当前实现会尝试将它当成工具调用。

此外，现有分析器已经超过一百行，并包含较多复杂分支。继续增加 AST 特例只会使行为更难预测和维护。

### 1.2 修改目标

实现一个简单、明确、可验证的约定：

> A4 程序显式声明本次可能使用哪些生成工具。宿主负责解析和冻结版本，在 policy 执行前预加载这些工具，运行时核对实际调用是否属于声明集合。

不再试图通过复杂 AST 准确预测任意 Python 程序的执行路径。

### 1.3 建议采用显式工具需求声明

每个 A4 程序目录增加一个非常简单的文件：

`tool_requirements.json`

例如：

```json
{
  "aliases": [
    "trial_w01_p01",
    "pool_tool_02"
  ]
}
```

完全不使用生成工具的程序：

```json
{
  "aliases": []
}
```

这不是 `program_plan.json`，不涉及消融、奖励、程序比较、工具接纳或方法论判断。

它只用于**声明当前程序执行期间可能使用的生成工具**。

为避免遗漏，建议新 A4 提交必须包含该文件，即使工具列表为空。

原始 Fix/W0 程序由宿主自动使用空工具需求，不需要修改原始 Fix 源码。

### 1.4 Builder 应如何处理

在 `Builder.build()` 中：

1. 读取该程序目录的 `tool_requirements.json`。
2. 校验其格式为一个字符串列表。
3. 校验 alias 没有重复。
4. 校验所有 alias 都存在于当前冻结的可用工具目录中。
5. 将 alias 解析为确切工具版本。
6. 生成 `required_tool_sites`。
7. 将它与 registry 一起封存。

`required_tool_sites` 应当保存**确切版本**，不能只保存可能跨轮变化的名字。

`Builder.verify()` 检查：

- 声明与封存的版本集合一致。
- 版本都属于本程序允许访问的工具。
- 原始依赖闭包和不可变封存完整。
- 没有静默重新绑定工具版本。

继续使用当前的程序文件摘要和执行身份机制，不能在运行时改写已冻结声明。

### 1.5 删除复杂 AST 推导

删除现有 `required_tool_sites()` 中不必要的：

- 变量传播。
- 字符串拼接推理。
- `zfill` 特例。
- 复杂函数/类作用域推断。
- 对所有 `.call()` 的不加区分扫描。
- 基于静态源码猜测运行时分支是否可达的逻辑。

不要保留旧 AST 分析器作为另一条平行判定链。

如果确实需要检查明显的交付错误，可以保留非常简单的语法/格式校验，但**工具预检的唯一权威来源应是明确提交并冻结的需求声明**。

### 1.6 运行时必须有对应的核对

仅有显式声明还不够。

需要在现有工具调用入口核对真正请求的版本是否属于封存的 `required_tool_sites`。

重点检查：

- `Scope.call()`
- `Runtime.invoke()`
- `Monitor.invoke(op="tool", ...)`

不要只在 `Scope.call()` 检查，因为最终必须由宿主的真实 dispatch 边界维护这个约束。

要求：

- 已声明的 alias 可以正常调用。
- 声明过的工具可以通过变量选择。
- 声明过的工具可以在不同控制分支中使用。
- 未声明版本不能偷偷在真实运行时启动一个新 Worker。
- 未声明版本调用应明确报告程序依赖声明错误。
- 不得把此类错误解释为仿真器故障或工具离线效果失败。

这属于程序执行合同，不是缩减 A4 可以选择哪些工具。

**完整工具 catalog 仍然提供给 A4，Agent 可以自由选择任何可用生成工具，只需在交付时声明实际可能调用的工具。**

需要明确一个科学边界：显式声明的是“可能调用”，而不是“实际调用”。真实使用仍然必须由 Monitor 记录，不能把声明数量当成工具使用数量。

### 1.7 修改 A4 提示词

更新：

`policies/ours/tool_pool/prompts/program_compose.md`

要求每个程序目录同时提供：

- `policy.py`
- 可选 `helpers/*.py`
- `tool_requirements.json`

明确告诉 Agent：

1. 先根据当前程序真实计划使用的生成工具填写 aliases。
2. 动态控制分支允许使用不同的已声明工具。
3. 不使用生成工具时填写空列表。
4. 不要为了保险把整个工具池全部声明进去。
5. 使用工具仍应真正消费其输出，服务于任务完成。
6. 不强制所有候选工具都必须使用。
7. 不改变 A4 最多五个程序的规则。

修改 A4 `self_test` 的格式验证，使其能检查工具需求声明。

不增加一个额外 Agent 阶段，也不增加新的自测工作流。

### 1.8 特别注意旧程序兼容和冻结身份

本次修改会改变程序交付合同与冻结 registry。

请核对：

- `Builder.initial()`
- `Builder.build()`
- `Builder.seal()`
- `Builder.verify()`
- `bundle_execution_manifest()`
- `runtime_registry()`
- 所有直接构造 Builder fixture 的测试
- 已有阶段和程序恢复规则

不能默默使用新声明覆盖旧封存程序。

如果新执行合同与当前协议不兼容，应按仓库已有协议版本和 `stage_runtime_revision` 规则更新身份。旧实验必须用原运行时恢复，不能伪称新协议能够无损恢复旧阶段。

不要加入大量“旧版缺少字段就猜一个默认值”的兼容分支。

---

## 2. 验证 Tool Worker 预检与真实执行边界

### 2.1 当前已经正确的部分

当前 `Monitor.bind()` 已经：

- 根据 required set 判断是否需要 Tool Worker。
- 在 policy 代码开始执行前创建 Worker。
- 调用 `PolicyProcess.prepare()`。
- 使用 `runtime.dispatch(..., prepare_only=True)` 预加载工具及依赖。
- 预加载期间禁止调用真实公开 API。
- 在真实 dispatch 中复用已经准备好的 Worker。
- 继续使用 Monitor 原有进程注册、清理和停止证明。

这些设计保留，不重新实现。

### 2.2 本次需要检查什么

请完整核对：

- `monitor.py`
- `runtime_public.py`
- `robolab/benchmark/policy_execution.py`
- `policies/ours/resident.py`
- `policies/ours/tool_pool/robot_job.py`
- `robolab/benchmark/aspire_execution.py`
- `resident_slots.py`

要求确认真实时序为：

```text
创建本次仿真运行环境
    ↓
准备 PolicyProcess
    ↓
采集初始公开观测
    ↓
绑定公开 API
    ↓
检查冻结工具需求
    ↓
需要时启动 Tool Worker
    ↓
工具模块与依赖预加载完成
    ↓
开始执行 policy
    ↓
真正调用生成工具时直接使用已有 Worker
    ↓
policy 执行结束
    ↓
原有 Monitor / Resident 机制清理进程
```

### 2.3 必须重点验证的边界

**无生成工具需求：**

- 完全不创建 Tool Worker。
- 不执行预加载。
- 仍然正常执行原始公开 API。
- 不因 registry 中存在大量可用工具就创建 Worker。

**有生成工具需求：**

- 在任何 policy 动作执行前 Worker 已准备好。
- 一个 trial 内只创建一个 Worker。
- 多次工具调用复用同一 Worker。
- 嵌套生成工具依赖可以正常加载。
- 预加载不能执行 `run()` 或改变机器人状态。

**预检失败：**

- 任何机器人 policy 动作尚未发生。
- 工具 Worker 的已创建进程仍然由原 owner 清理。
- 未确认停止时保留原错误和停止证明。
- 不能把该 trial 记作可信的任务失败 S/F。

### 2.4 检查启动超时是否覆盖预检

重点确认当前 Resident 启动 watchdog 和 policy execution deadline 如何处理 Tool Worker 的 `prepare()` / preload。

必须明确：

- 预检发生在正式 policy 动作计时开始前还是之后。
- 现有哪个 deadline 覆盖预检。
- 是否可能在没有任何有效 deadline 的情况下无限等待。
- 预检失败是否能够触发原 Supervisor 的清理。

优先复用现有启动 watchdog，不新增第二套 timeout。

不要擅自改变正式 benchmark 的任务执行预算。

### 2.5 性能统计

继续使用当前已有的：

- `worker_needed`
- `required_tool_count`
- `prepare_seconds`
- `preload_seconds`
- `actual_calls`

实际记录并比较：

| 场景 | Worker 数 | Prepare | Preload | 首次调用额外启动 |
|---|---:|---:|---:|---|
| 无生成工具 | 0 | 0 | 0 | 无 |
| 一个生成工具 | 1 | 实测 | 实测 | 无 |
| 多个生成工具 | 1 | 实测 | 实测 | 无 |
| 工具存在嵌套依赖 | 1 | 实测 | 实测 | 无 |

区分 CPU fixture、真实 GPU trial 和完整 Agent 实验。

不能拿 CPU bind 时间代替真实 Isaac 启动耗时。

---

## 3. 修复 ProcessJobs waiter 身份记录竞态

涉及：

`robolab/benchmark/process_job.py`

### 3.1 当前问题

`ProcessJobs.submit()` 中大致存在以下顺序：

```python
owner = None
waiter.start()
owner = _process_identity(process.pid)
```

waiter 可能在 owner 赋值之前完成 `process.wait()`，导致 `supervisor_reaped.json` 中 owner 为 None。

这是诊断记录竞态，不是原有 Supervisor 进程树停止证明错误。

### 3.2 正确修复

调整为：

1. 创建 Supervisor 进程。
2. 获取其真实 owner identity。
3. 发布 `launch.json`。
4. 创建并启动 waiter。
5. waiter 使用已经确定的 owner identity 写入回收记录。

同时处理一个必要的异常边界：

如果 Supervisor 启动后，owner identity 采集或 launch 记录发布发生异常，也必须确保这个已启动子进程最终得到 wait/reap，不允许因为诊断初始化失败留下僵尸进程。

使用原有最简单的 `try/finally` 资源管理即可。

不要引入新的 Condition、Event、线程池或 SupervisorManager。

### 3.3 验收

覆盖：

- 正常 Supervisor 结束。
- 立即退出的短命 Supervisor。
- owner identity 获取异常。
- `launch.json` 发布失败。
- waiter 完成后句柄从 `_waiters` 移除。
- `supervisor_reaped.json` 的 PID、owner 和 returncode 对应同一个原始进程。

继续明确：

`supervisor_reaped.json` 只是 wait/reap 诊断，不替代 `subreaper_owned_descendants_v2` 整树停止证明。

---

## 4. 清理残留的临时文档

当前仓库新增：

`OURS_RUNTIME_LIFECYCLE_AND_REPOSITORY_CLEANUP_CODEX_TASK.md`

这是一份给 Codex 的一次性任务书，不应作为第二份长期架构规范。

仓库现有：

`OURS_IMPLEMENTATION_PLAN_new.md`

已经记录了本轮实现、进程审计、测试、性能数据和未完成验收范围。

请执行：

1. 对照两份文件，检查临时任务书有没有尚未迁移的有效方法约束或验收要求。
2. 将仍有实际价值且未在主规范体现的内容补入 `OURS_IMPLEMENTATION_PLAN_new.md`。
3. 删除仓库根目录中的一次性任务书。
4. 清理 README 或其他文件中对该任务书的引用。
5. 不再建立额外的 vNext、R3、R4 或审计版本文档。

保留历史实验数据及其原始证据，不删除真实实验结果。

同时检查 `AGENTS.md`：唯一架构规范仍然应是 `OURS_IMPLEMENTATION_PLAN_new.md`。

---

## 5. 需要补充的测试

重点新增或更新以下测试：

| 编号 | 场景 | 预期 |
|---|---|---|
| T01 | 没有声明生成工具 | 不创建 Tool Worker |
| T02 | 声明一个生成工具 | policy 执行前预加载一个 Worker |
| T03 | 声明多个生成工具 | 共用一个 Worker |
| T04 | 工具只在某些条件分支使用 | 预检仍能正常覆盖声明的可能工具 |
| T05 | 使用 `getattr(scope, "call")` 动态取得调用接口 | 声明过的工具正常使用，不出现预检漏报 |
| T06 | 普通对象 `client.call()` | 不被当作 Tool Pool 调用拒绝 |
| T07 | 声明了不存在的 alias | Builder 在真实执行前拒绝 |
| T08 | 实际调用未声明的版本 | 明确的依赖合同错误，不临时启动 Worker |
| T09 | 注册了很多工具但声明为空 | 不创建 Worker |
| T10 | 生成工具包含嵌套依赖 | 预加载和真实调用正确 |
| T11 | 工具预加载异常 | policy 动作未执行，清理正确 |
| T12 | policy 执行异常或取消 | 原停止证明保持完整 |
| T13 | 冻结程序被篡改 | Builder.verify 拒绝 |
| T14 | 跨轮候选工具别名 | 不会静默绑定到其他版本 |
| T15 | 短命 Supervisor | waiter 记录 owner 身份正确 |
| T16 | Supervisor 诊断初始化失败 | 仍然正确 wait/reap |
| T17 | A12→A3→A4→A5 CPU 流程 | 新程序交付合同和旧方法流程衔接正常 |

特别注意：这些测试应当修改现有测试文件并删除旧 AST 规则的过时断言，不要另建多个一次性测试模块。

不允许通过删除失败测试、跳过异常或把模拟结果冒充真实仿真来完成验收。

---

## 6. 实际 GPU/Isaac 小规模验证

CPU 测试通过后，需要进行一次范围受控的真实执行验证。

不需要完整五外轮，也不需要重新跑完整 24 个任务。

如果当前服务器具有可用的实验资源和正式运行权限，优先在开发 seed 上做小规模测试。

至少覆盖：

1. 不使用生成工具的程序。
2. 使用一个生成工具的程序。
3. 使用带嵌套依赖生成工具的程序。
4. 一次正常的 Trial 退出。
5. 一次有界的取消及清理。

必须检查：

- 原始 `execution_id`。
- 冻结程序摘要。
- Worker 启动数量。
- `tool_preflight` 实际计时。
- policy 动作前后的顺序。
- 实际生成工具调用。
- Monitor 记录。
- PolicyProcess 停止证明。
- Resident 和 MPS 资源清理。
- 是否存在超出 owner 生命周期的进程。

不要为此运行新的付费模型推理，也不要访问 held-out 作为调试集。

如果无法运行真实 Isaac/GPU 验证，明确标记未完成，给出实际阻碍和后续验收命令，不得声称完整验收通过。

---

## 7. 必须保持不变的模块

除修复所需的最小范围外，不得修改：

- `records.history()` 和五方向筛选；
- `context_index.ordered_entries()`；
- `preparation.py` 的 case 来源、采样和冻结；
- `search.py` 的三候选、Top1 和 READY；
- `pool.py` 的 A5 自主维护规则；
- 原始公开 Tool API；
- validation / held-out；
- 任务成功标准；
- GPU worker/Resident/MPS 的原有运行时预算；
- Codex CLI + DeepSeek 配置；
- 现有 Agent 阶段数量和会话隔离。

不要引入新的奖励机制、强制消融、额外 Agent 或复杂兜底。

---

## 8. 修改顺序与最终验收

按以下顺序执行：

1. 确认实际 HEAD 与工作区状态。
2. 删除复杂 AST 依赖推断，接入简单显式需求声明。
3. 修改 Builder 封存及 Runtime/Monitor 的声明核对。
4. 更新 A4 提示词和 self_test。
5. 补 Worker 预检和动态调用测试。
6. 修复 ProcessJobs waiter 竞态。
7. 清理一次性任务书并同步主架构规范。
8. 执行完整 CPU 回归。
9. 完成 Python 编译和 `git diff --check`。
10. 在环境允许时完成真实 GPU 小规模验证。
11. 审核最终 diff，删除被替换的旧代码和无用测试。

完整 CPU 回归使用仓库已有环境与命令：

```bash
python -m unittest discover -s scripts/ours/tests
```

实际执行时按照 `AGENTS.md` 的要求，将 TMPDIR、测试输出、日志和所有实验文件写入 `/data-training/lyt/outputs/` 下本次独立目录。

最终必须报告：

- 修改前 HEAD、修改后 HEAD；
- 修改文件和删除文件；
- Builder 新的工具声明与冻结接口；
- Runtime 如何保证只调用已准备的工具；
- Worker 预检与实际调用时间；
- ProcessJobs waiter 修复；
- 关键回归和完整回归结果；
- 源码/Case/Rebuffer 不变性结果；
- 真实 GPU 验收是否完成；
- 仍存在的风险与原因。

**这次要求实际修改代码并完成可执行验证，不是再写一份新的架构设计报告。**

### 工程原则

从根因解决问题，不继续对当前复杂 AST 分析器打补丁；每个状态只保留一个权威来源；各进程继续使用现有 owner 和清理机制；不增加 Agent 阶段；不引入没有实际收益的抽象层；不改变已经稳定的核心实验协议。

目标是形成一个简单、可靠、可维护的 Ours 运行时，使每次仿真只准备确实可能使用的生成工具，并能够在真正执行前完成必要的资源初始化。