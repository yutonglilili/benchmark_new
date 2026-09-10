# ASPIRE Lift2 协议实现审计

更新时间：2026-09-07（GPT-5.5 Responses 迁移）

目标协议：`ASPIRE_EXPERIMENT_PROTOCOL_BASELINE.md`
原版参考：`/home/lyt/benchmark_new/ASPIRE`（只读）
正式入口：

- Fix/Evo source campaign：`bash scripts/start_aspire_campaign.sh <manifest>`
- frozen transfer：`bash scripts/start_aspire_transfer.sh <manifest>`
- 三批实验：`bash scripts/start_aspire_experiment.sh <manifest>`

## 结论

当前代码已经完成控制链路修正、故障注入测试、Fix/Evo/三批 fake 全流程测试、真实单任务 Fix smoke、K=8 EvoSearch smoke，以及一次真实 frozen-transfer smoke。完整 benchmark 的任务与 seed 资产尚未齐全，完整 seed campaign 尚未运行；**现在仍不应启动正式 campaign**。

原版 ASPIRE 的职责语义保持不变：Task/Evo Agent 编写 policy、分析 development trace、生成 candidates 和 findings；Promotion Agent 做语义审核并编写 skill 内容；Report Agent 写叙述报告。Python Controller 只执行确定性流程、native replay、gate、promotion 应用、freeze、resume 和结构化报告。

## 与原版 ASPIRE 的有意差异

| 项目 | 原版 ASPIRE | 当前 Lift2 目标 |
| --- | --- | --- |
| 环境/API | LIBERO/Robosuite 等原版环境 API | Isaac Sim Lift2 和 benchmark 提供的 Tool API |
| 顶层调度 | Claude Coordinator 读取 runbook 并调度 | 固定阶段由 Python Controller 调度，需要推理时调用隔离 Agent |
| seed | 文档/脚本中的固定 seed 范围 | manifest 中互斥的 development/validation/evaluation IDs |
| 隔离 | 主要依赖 prompt | filesystem-confined workspace 和 development-only evidence |
| 审计/恢复 | 目录约定和人工进度 | hash、attempt manifest、状态机、lock、原子发布和 resume gate |

这些差异来自 benchmark 适配和实验可控性要求，不是对 ASPIRE policy/search 方法的替换。

## 已实现并测试

### Controller 与协议

- 统一 Fix/Evo 的 development、validation、held-out protocol 名称。
- 修复 winner 自复制、空 evaluation 假完成和 resume 状态回退。
- manifest 强制三个 partition 非空、唯一、互斥，并执行 GPU、timeout、retry、model、reasoning effort 和每次 Agent invocation 的累计 output token 预算。
- 删除未执行的 `server_url`、`temperature` 伪配置；未知 protocol 字段直接拒绝。
- 当前只允许 1 GPU、1 Isaac process、1 env、1 job，避免声明并发但实际串行。
- campaign lock、immutable manifest/protocol/preflight 对比已实现。
- preflight 使用运行时同一个 `ServiceSpec` loader 和语义 health 合约，对 external 服务逐项做 2 秒快速探测，在启动 Isaac 前失败关闭。
- 正式 launcher 默认使用 `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`，校验 Python 3.11，并把内网 `REMOTE_HOST` 加入 `NO_PROXY/no_proxy`，保证服务请求不经过本机 HTTP proxy。
- preflight、freeze 和 final report 共用同一份协议关键源码清单；清单显式覆盖 Lift2 traced API adapter、CaP trace/runner、Tool API registry/adapter、service contracts/supervisor 以及 controller/evaluator/promotion/freeze 源码。
- held-out replay 现在真正执行 manifest 的 infrastructure retry 数量，每次 retry 使用独立 append-only attempt。

### Agent 边界

- policy 生成 Actor 继续使用受限 GPT-5.5 Responses API，因为它需要由
  Controller 驱动的 Tool API 回合；findings、EvoSearch 分析/总结、promotion
  review 和 final report 等只处理已落盘 evidence 的语义角色使用本机
  `codex app-server`。每个 role workspace 只启动一个常驻 app-server，Controller
  通过 JSON-RPC 显式触发 `turn/start`，不会让 CLI 自主推进阶段；进程重启时用
  已记录的 thread ID 恢复。它使用独立临时 `CODEX_HOME`，并由 Landlock 限制在
  当前 role workspace 和私有 runtime home；不启动 Claude CLI，也不读取 Claude
  settings、hooks 或 Anthropic 环境变量。本机不能创建 bubblewrap 所需的
  unprivileged user namespace，所以 Codex 内层设为 `danger-full-access`；实际文件
  系统边界由 app-server 启动前安装、且由 command tool 子进程继承的 Landlock
  policy 强制执行。
- Controller 自己提供受控 read/image/write/edit/glob/grep function tools；路径
  必须位于 task workspace，写操作进一步限制在 `outputs/`，无 Web、MCP 或项目
  目录访问。逐路径 resolve 检查同时拒绝 `..` 和符号链接逃逸。语义 CLI 的
  command execution 也只允许访问该 role workspace，子命令不继承 CODEX_HOME、
  服务 URL 或 campaign 凭据。
- 每次重建 `inputs/` 和 `evidence/`，清除 resume 时可能残留的未知文件；仅保留 task-local `outputs/` 用于恢复。
- policy Actor 只获得公开 task instruction、选中的 ToolSpec、skill snapshot 和脱敏 development evidence；语义 CLI role 只获得其阶段所需的已发布 evidence。inputs/evidence 在调用前封存为只读，只有 outputs/ 可写。
- task Python、USD、success predicate、service config、validation/evaluation IDs 和 artifacts 不进入 workspace。
- 每个 Agent turn 保存 prompt、结构化 response、hash、session、provider response IDs、model、effort、token budget、timeout、return code 和实际 usage；CLI response 也以原子 JSON 落盘，可在 Controller 中断后恢复。
- Controller 直接把剩余 output token 预算传给每次 Responses 请求，并按 invocation 累计 `usage.output_tokens` fail closed；最终报告从 invocation records 重算 input/output/cache/reasoning tokens。API 不返回金额时 cost 明确标为 unavailable/`null`。
- schema-v3 running invocation 只有在原子 `response.json` 完整存在、usage 可解析且未超预算时才允许恢复；缺失 response 时阻断，不重复调用 Agent。
- `store=false` 下完整保存并回传 response output（包括加密 reasoning item）、function call/output 和历史 turn；若 response 已完成但 Controller state 尚未写入，resume 会从 invocation 对账 turn 计数，避免覆盖或重复调用。

### Fix Loop 与 EvoSearch

- `initial_code.py` 先生成，P0 首次 replay 必须使用其精确 hash。
- P0、Fix revision 和每个 Evo candidate 在 native replay 前执行静态
  execution contract：Tool API 必须作为直接全局函数调用，模块入口必须
  可达至少一个 task-selected tool，拒绝不存在的 `tools` 对象、仅定义不
  执行的 policy，以及会被 ASPIRE 记作 sandbox failure 的进程退出调用。
- Fix 对每个 development seed 保存 append-only attempt，最终 `fix_code.py` 在全部 development IDs 上重新 replay。
- Fix 完成后立即执行独立 Fix gate；P0/final replay、hash、trace 或
  ToolSpec 任一不完整时，禁止启动 EvoSearch。
- Fix progress journal 保存 seed、current policy、pending revision 和 outcome；P0 输出、revision 和 findings 均可在崩溃后接管，避免重复 Agent 调用。
- EvoSearch 固定 K=8、最多 5 轮；`iter_00/candidate_A` 必须是 `fix_code.py` 原样副本。
- candidate 保存 parent、iteration、hypothesis、primary change 和 code hash。
- 每轮使用同一组有序 development IDs，按原排序规则选择 best。
- 候选批量 replay 固定为 `fast + no-record-video`；最终代表性候选额外执行一次
  `diagnostic + record-video` development replay，保存三路观测视频、native trace
  和 attempt provenance，并交给 findings Agent。
- Evo progress journal 防止 candidate generation、evaluation 和 diagnosis 在恢复时重复。
- EvoSearch/validation native wrapper 按 manifest retry 预算运行，逐候选 hard timeout，保存 retry journal；损坏或不完整的 aggregate summary 不会被当作完成。

### Native artifact gate

- candidate evaluator 不再从目录名伪造完整结果，改为读取 native `benchmark_results.json`。
- candidate replay 使用 append-only `evaluation_attempts/attempt_NNN`，绑定 code/task/service/seed/protocol 输入 hash。
- partial running attempt 会标为 `abandoned` 并新建 attempt；完整 running attempt可被核验后接管。
- development、Evo、validation、evaluation gate 校验：唯一 attempt/result/trial、protocol、有序 instance mapping、policy/executed code hash、`instance_map.json`、Tool manifest、passed Tool contract、ToolSpec hash、runner log、Tool trace、trial trace、summary、keyframe 和视频。

### Promotion、snapshot、freeze、report

- Promotion Agent 负责 promote/reject 判断和完整 skill 文本，Controller 只验证 evidence、路径和应用结果。
- decision 记录 before/content/after hash 和 applying/applied 状态；中途写入可恢复。
- promotion verify 会拒绝 working library 在 record 后漂移。
- skill snapshot 保存 parent/source/next task、content/ToolSpec/promotion/frozen contract hash，并原子发布和恢复。
- frozen skill tree 支持 staging 发布以及“tree 已发布、manifest 未写入”的恢复。
- `final-report.json` 包含 code/library/service/source hash、validation candidates 和每个 held-out seed 的完整 artifact manifest与失败原因。
- Report Agent 只根据冻结后的结构化 evidence 编写 `final-report.md`；最终 gate 校验 report hash 和全部引用 artifact 未被修改。

### 跨批与 Zero-Shot Transfer

- 普通 Fix/Evo campaign 可通过经过双 hash 校验的 `initial_skill_snapshot` 从上一批继续；snapshot manifest 只作 provenance，skill 内容复制为可写 working library。
- 独立 transfer manifest 强制任务只有 evaluation IDs，并在启动前验证 source snapshot、scene USD、seed file 和所有 seed IDs。
- zero-shot Agent workspace 只有 task instruction、允许的 Tool API 和冻结 skill snapshot，没有 development evidence。
- 每个 transfer task 只允许一个 codegen Agent invocation；Controller 在 Agent 写完、记账前崩溃时会收养首次输出，绝不发起第二次生成。
- 首次 policy 通过执行契约后冻结；全部 evaluation seeds 必须执行相同 SHA256。结果不会触发 debug、candidate、findings、promotion 或 library 更新。
- 三批 Controller 固定执行 `single_skill → multi_skill → zero_shot`，自动将前一批最终 snapshot 的 path/manifest hash/content hash 写入下一批 resolved manifest。
- 跨批中断后 resume 跳过已完成批次；模板、resolved manifest、input/output snapshot 或 child report 漂移都会 fail closed。

## 自动化验证结果

2026-09-08 最近一次完整相关测试为 `345 passed, 45 warnings`：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -m pytest -q \
  tests/test_campaign_manifest.py \
  tests/test_aspire_campaign_controller.py \
  tests/test_aspire_experiment.py \
  tests/test_aspire_transfer.py \
  tests/test_openai_workspace_agent.py \
  tests/agent_tools/test_contracts.py \
  tests/test_aspire_lift2_protocol_helpers.py \
  tests/test_aspire_structured_results.py \
  tests/test_aspire_lift2_architecture.py \
  tests/services/test_supervisor.py
```

已覆盖的故障点：

- held-out `running` attempt 的接管或 abandoned；
- candidate evaluator 中断后 append 新 attempt；
- P0 输出写入但尚未归档；
- Fix revision 已生成但 replay 中断；
- Evo candidates 已生成但 evaluator 中断；
- promotion skill 已写入但 applied record 尚未落盘；
- snapshot/freeze 发布窗口；
- final report 引用 artifact 被篡改。
- 只有函数定义或依赖 `tools` 对象的 policy 在 replay 前被拒绝；直接
  Tool API 调用和被模块入口调用的 `main()` 被接受。
- `exit()`/`sys.exit()` 等进程退出调用在 replay 前被拒绝。
- Fix gate 失败时 EvoSearch 不会被调用。

fake E2E 已覆盖 Fix、Evo、zero-shot transfer 和三批跨 campaign 状态流。
新增故障注入覆盖第二批中断恢复、zero-shot 首次输出收养、禁止第二次
codegen、snapshot 篡改和 held-out retry。

新增的 GPT-5.5 Responses 回归覆盖：目录穿越和符号链接边界、只允许
`outputs/` 写入、function-call 循环、跨 turn 历史恢复、token 超限、缺失认证，
以及所选模型实际不可用时 preflight 必须失败。

### 真实 preflight 与 Fix smoke

最新两任务 launcher preflight 已确认 RTX 5090、Isaac Sim 5.0、两个 task
public contract、ToolSpec、优化场景 hash、seed manifest、SAM3、
Contact-GraspNet 和 Molmo 均可用。当前服务拓扑为：

- SAM3：`http://172.28.102.11:8114`
- Contact-GraspNet：`http://127.0.0.1:8115`（SSH tunnel）
- Molmo：`http://127.0.0.1:8123/v1`（SSH tunnel）

Fix/Evo/transfer Controller 使用 `.env` 的 OpenAI-compatible endpoint 直接调用
GPT-5.5 Responses API，不访问 `127.0.0.1:8110`；后者只供 CaP-X 和 ASPIRE
native baseline。2026-09-07 迁移期间，旧 GPT-5.4 endpoint 曾短暂返回
502/503/429；一次两任务 preflight 和独立受限工具 smoke 曾在 GPT-5.4 上通过，
随后重复请求持续发生上游 timeout。更新 Key 并切换模型后，GPT-5.5 最小
Responses probe 在约 3 秒内完成；完整两任务 preflight 也确认 GPT-5.5、三个
外部模型服务、GPU、Isaac、场景、seed 和任务合约全部通过。真实受限工具 smoke
完成 3 个 Responses 轮次，并通过 `write_file` 精确写入 workspace 的 `outputs/`。
Controller 会在任何 task artifact 或 Isaac replay 前执行无任务信息的 model probe
并 fail closed。

两任务真实 EvoSearch smoke manifest 为
`campaigns/aspire_two_task_evo_smoke.yaml`，固定按 `apple_plate -> open_airfryer`
执行，两者均使用正确的优化场景和 18-seed manifest，smoke 分区为 1/2/3。
首次启动保留在
`outputs/aspire_two_task_evo_smoke_haiku_20260907-1317`：旧 preflight 通过后，
第一个 policy Agent 请求因上述 404 fail closed；没有产生任何 native replay，
也没有进入第二个任务。由于随后强化了 Controller 边界和 preflight，该旧 root
的 source hash 已过期且模型不同，不得 resume；后续运行必须从新的 GPT-5.5
root 启动。

真实 Fix smoke 的保留目录：

- `/tmp/aspire-apple-plate-fix-smoke-v4`：native structured-result 目录映射错误，保留为失败证据，不得 resume。
- `/tmp/aspire-apple-plate-fix-smoke-v5`：缺少 trial trace/keyframes，且 annotated code hash 与实际 policy 不一致，保留为失败证据，不得 resume。
- `/tmp/aspire-apple-plate-fix-smoke-v6`：修复后完整闭环，Controller 和 task 状态均为 `complete`。

v6 的可核验结果：

- development replay 2 次、validation replay 1 次、held-out replay 1 次；Agent 共 4 turns。
- `fix_loop_development_gate`、`evaluation_gate`、`final_report_gate` 均无 issue。
- `--resume` 幂等检查通过，未增加 native attempt 或 Agent turn。
- `fix_code.py`、frozen winner 和 held-out `executed_code.py` 的 SHA256 完全一致：`a48670f6fe5e299f2049755ec8aabda2780fad8a07a48606cdba3267a87ae75a`。
- held-out seed 3 的任务结果为 `0/1`，失败原因是 `execution_failed:sandbox_rc=1`；这是真实 policy 执行失败，不是 Controller、服务、artifact 或 gate 失败。
- held-out attempt 包含 native benchmark result、runner log、Tool manifest、Tool contract validation、Tool trace、trial trace、keyframes 和多视角视频。
- 全流程约 38 分钟；SAM3 单次调用约 40-50 秒，旋转搜索约 315 秒，是当前主要耗时。

在进一步增加 promotion/snapshot/completed-task resume gate 后又执行了两轮 Fix
smoke：`/tmp/aspire-apple-plate-fix-smoke-v7` 因旧的 JSON 字节比较触发 promotion
gate，作为失败证据保留；修正为结构化 JSON 比较后，
`/tmp/aspire-apple-plate-fix-smoke-v8` 完整通过。v8 的 development/validation/
evaluation replay 数为 `2/1/1`，Agent 共 4 turns；winner、Fix、P0 hash 均为
`ea5f8155940fb657ae5f9571d02f4db497afa16d38a3300baf8426398b4e90b8`。held-out
seed 3 正常执行但未完成任务，原因是 SAM3 低置信度，不是基础设施失败。首次
resume 未调用 Agent 或 Isaac，并暴露、修复了顶层 `finished_at` 被重写的问题。
Controller 源码随后已更新，因此 v7/v8 都不得再 resume。

加入实际 usage/cost 和 budget gate 后，新建
`/tmp/aspire-apple-plate-fix-smoke-v9` 再次完成完整 Fix smoke：

- development/validation/evaluation native replay 为 `2/1/1`，四个 Agent
  invocation 均为 schema v2、usage 可测且 `within_budget`。
- 四次 Agent invocation 的 output tokens 为 `1882/4278/1345/3410`；任务
  报告汇总 output `10915`、input `69086`、cost `$0.2084398`，无 unavailable
  或 budget-exceeded invocation。
- P0、Fix、winner 和 held-out `executed_code.py` 的 SHA256 均为
  `d2172635d9fb6bf4199047da429dec0924753bb4e545bf0f4ec265e29af9596e`。
- held-out seed 3 为 `execution_success=true`、`task_completed=false`、
  `failure_reason=task_not_completed`；SAM3 低置信度是任务失败原因。
- `completed_task_gate` 返回空；resume 返回 0，未增加 native attempt 或 Agent
  invocation，state、structured/narrative report 和 report manifest 字节均未变化。

### 真实 EvoSearch smoke

真实 Evo smoke 的保留目录均不得互相 resume：

- `/tmp/aspire-apple-plate-evo-smoke-v1`：8 个 candidate replay 完成，但
  diagnosis Agent 错误声称 evidence 不存在且未更新 `task_analysis.md`；
  Controller fail-closed。此后补全准确 evidence 路径和同 session 重试。
- `/tmp/aspire-apple-plate-evo-smoke-v2`：Agent 把 candidate identity 写成
  `A` 而不是 `candidate_A`；在任何 replay 前被 gate 拒绝。此后增加精确
  schema 提示和一次 metadata 纠错 turn。
- `/tmp/aspire-apple-plate-evo-smoke-v3`：A-H metadata/hash/parent 正确，
  但代码只定义 `run_policy(tools)` 且入口 `pass`，导致零 Tool API 调用；
  native gate 拒绝。此后增加 policy execution contract。
- `/tmp/aspire-apple-plate-evo-smoke-v4`：P0 已直接调用 Tool API，但末尾
  使用 `exit(...)`，会被 ASPIRE 的 `BaseException` handler 记作 sandbox
  failure；人工中断并保留证据。此后在 replay 前拒绝所有进程退出路径。
- `/tmp/aspire-apple-plate-evo-smoke-v5`：修复后完整闭环，Controller 和
  task 状态均为 `complete`。

v5 的可核验结果：

- partitions 为 development `[1]`、validation `[2]`、evaluation `[3]`；
  Fix replay 2 次、Evo development 8 次、validation 2 次、held-out 1 次，
  共 13 次 native replay。
- P0 和 Fix final verification 都实际调用 Tool API 并生成 trace；Fix gate
  通过后才启动 EvoSearch。
- iteration 0 恰好包含 A-H 八个唯一结果，每个 `trial_count=1`、
  `execution_error_count=0`；所有 candidate 的 task success 都是 0/1。
- `candidate_A` 是 `fix_code.py` 的原样副本，SHA256 均为
  `5d989397dfdc8bd1875c0792e8738fe2603f37841eb6a17bcb6bb5fa51ac173d`。
- 固定 development tie-break 选择 `candidate_A`；validation 对 Fix 和 Evo
  两个冻结候选都独立执行 seed 2，固定排序最终选择
  `candidate_evosearch`。winner、Evo best 和实际 held-out
  `executed_code.py` hash 完全一致。
- promotion reviewer 返回空 decisions；working library 未变化，snapshot
  记录 source/parent/next task、ToolSpec、promotion 和 frozen contract hash。
- held-out seed 3 为正常执行但任务未完成：`execution_success=true`、
  `task_completed=false`、失败原因 `task_not_completed`，不是基础设施失败。
- held-out 包含唯一 structured result、Tool trace、trial trace、summary、
  keyframe 和多视角视频；Fix/Evo/development/evaluation/final-report gates
  全部无 issue。
- `--resume` 幂等：attempt 35→35、candidate result 8→8、Agent invocation
  8→8、Agent turn 8→8。
- Agent 的 diagnosis/findings 属于原版 ASPIRE 保留的语义推理输出；本次
  观察到个别自然语言结论与 trace 不完全一致。Controller 只验证来源
  partition 和 artifact 链，不增加会改变原版方法的内容评分器。

### 真实 Frozen-Transfer Smoke

后端迁移前，正式 transfer launcher 的 preflight 曾通过旧 Agent 认证、RTX
5090、Isaac Sim、三个模型服务、task ToolSpec、seed contract 和 source
snapshot 双 hash。真实 smoke 保留目录：

- `/tmp/aspire-apple-transfer-smoke-v1`

这次复用 apple task 和之前 Evo smoke 的 `library_001`，只验证协议实现，
不是未见任务上的科学 zero-shot 结果。可核验结果：

- Controller/task 状态均为 `complete`；codegen Agent 恰好 1 turn，report
  Agent 恰好 1 turn，evaluation seed 3 恰好 1 个 attempt。
- source snapshot content SHA256 为
  `e81165bf834a378180d1f9e6d3dcf759a017a3f449059898c56a3b3c079c523c`。
- frozen policy 与 native `executed_code.py` SHA256 完全一致：
  `b1f56bf3da5b0f5917cf9d8cf2f711e3490d059548a058517b84cbdcaf3f692d`。
- policy 正常执行，`execution_success=true`、`task_completed=false`、
  `failure_reason=task_not_completed`；直接原因是 apple 的 SAM3 score 低于
  threshold，不是 Controller、服务或 artifact 失败。
- structured result、Tool trace、trial trace、summary、keyframes 和五路视频
  均存在；`transfer_report_gate` 返回空。
- `--resume` 后 attempt/codegen/report invocation 计数仍为 `1/1/1`，没有
  新 Agent 调用或 Isaac replay。

## 仍未完成

1. **正式任务资产未齐全**：独立库存核对只找到 7 个顶层 task Python，其中 3 个明确是 scripted baseline；只有 `apple_plate` 和 `open_airfryer` 同时具备 Agent task、优化 scene 和 18-seed manifest。仓库没有 single-skill/multi-skill/held-out 的正式任务清单，因而不能确认或生成预期的 12 atomic、4 composite、9 held-out 分母。其余任务的 task file、优化 scene、success predicate 和 seed manifest 尚未完整配对。
2. **完整 seeds 未运行**：不能报告正式成功率、成本或长时间运行稳定性。
3. **远端服务代码身份**：campaign 已记录本地 service config、client/supervisor 源码、protocol version 和 model revision；当前远端 health contract 不返回远端 server commit/source hash。如果正式复现要求逐字节锁定远端 server 源码，需要扩展 health/provenance contract 并重启服务。
4. **Controller 可维护性**：`run_aspire_campaign.py` 仍较大；应在协议行为稳定后再拆模块，避免此时重构改变协议。

## 下一步顺序

1. 完成并验收 12 atomic、4 composite、9 held-out 的任务、场景、success predicate 和 seed manifests。
2. 用这些真实任务填写三份 child manifest 和一份 experiment manifest，锁定每批分母与模型预算。
3. 根据是否要求远端 server 源码级复现，决定是否扩展 service health provenance。
4. 对真实三批各做最小 smoke；全部 gate、usage budget 和 resume 通过后才运行完整 seeds。

在正式任务资产和每批最小 smoke 完成前，不启动正式完整 campaign。
