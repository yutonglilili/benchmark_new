# RoboLab 文档导航

[环境部署](#原生环境与部署) · [模型选择](#选择模型后端) · [运行命令](#实验入口) · [性能排查](architecture.md#performance) · [项目首页](../README.md)

运行前按方法选择配置，使用 `plan` 查看实际任务集合和资源。历史验收数字仅适用于对应的代码与输入。

## 文档维护分工

项目维护的说明统一放在 `docs/`。根目录 README 保留文档与启动入口。修改功能时直接改下表对应正文，同一次修改涉及多处时，其余页面用链接指向主管页面。不要再为一次修复另开计划、总结或修订说明。命令默认从项目根目录执行。

| 改动内容 | 维护位置 | 记录什么 |
|---|---|---|
| 任务内容 | [任务清单](benchmark/TASK_CATALOG.md) | 编号、指令、场景、目标部件、公开计分项 |
| 计分规则 | [成功与进度规范](benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md) · [组合任务](benchmark/combo_tasks.md) | 统一阈值、稳定窗口、真值来源、回填逻辑。组合页只细化各任务的分支 |
| 评测与复现 | [共同流程](benchmark/BENCHMARK_WORKFLOW.md) | 分区、可比性、版本切换、时间预算、启动和恢复 |
| 性能与并发 | [架构和性能排查](architecture.md#performance) · [执行职责](execution_and_agent_architecture.md) | 性能数据、资源预算、优化优先级、进程生命周期与故障定位 |
| 公开工具与服务 | [Tool API](runtime/AGENT_TOOL_API.md) · [感知服务](runtime/REMOTE_SERVICES.md) · [Harness](runtime/harness.md) | 工具输入输出、观测时机、服务配置与排队 |
| 资产与 seed | [新增任务](adding_tasks_and_scenes.md) · [资产问题](assets/SIM_ASSET_ISSUES.md) · [优化方案](assets/USD_SCENE_OPTIMIZATION_PLAN.md) | 生成与校验、碰撞异常、复现方法、修复状态 |
| 资产来源 | [单技能源场景](assets/single_sources.md) · [组合场景](assets/combo_scenes.md) · [材质](assets/materials.md) | USD 与材质来源、依赖和生成入口 |
| 方法与操作 | [方法入口](methods/README.md) · [Ours](ours/README.md) · [手写程序](manual/README.md) · [遥操作](runtime/teleop.md) · [调试](runtime/debug.md) | 各方法独有规则、实际命令和排障 |

`docs/validation/` 仅存既有验收记录与证据索引，`docs/archive/` 保留历史设计。`main_results/` 保留实验成绩及原始数据。随资产或冻结程序生成的清单、许可证、第三方说明、运行时提示词和快照随原件保留，避免破坏生成流程和实验指纹。

## 运行和评价

| 需要做的事 | 入口 |
|---|---|
| 运行 Ours 正式版 | [方法与 A1–A5](ours/README.md) · [启动、并行与恢复](ours/operations.md) · [结果与计量](ours/accounting.md) |
| 运行其他方法 | [ASPIRE 适配](methods/aspire.md) · [CAP-X 上游说明](../policies/cap-x/README.md) · [手写程序](manual/README.md) |
| 选择任务、核对公平性 | [共同评测流程](benchmark/BENCHMARK_WORKFLOW.md) · [任务、成功判定与资产](benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md) |
| 配置服务和模型 | [感知服务](runtime/REMOTE_SERVICES.md) · [Codex 配置](../configs/models/codex_deepseek.yaml) · [Harness 部署](runtime/harness.md) |
| 诊断执行失败或修改框架 | [架构与路径](architecture.md) · [执行与 Agent 职责](execution_and_agent_architecture.md) · [公共 Tool API](runtime/AGENT_TOOL_API.md) |
| 添加任务或资产 | [新增场景与任务](adding_tasks_and_scenes.md) · [场景优化方案](assets/USD_SCENE_OPTIMIZATION_PLAN.md) |

## 版本与记录

- [单技能修订验收](validation/single_skill_audit_20261218/README.md)保留原审计与复测，现行判定和性能分析分别由任务规范和架构页维护。

- [Ours 设计归档与实验索引](archive/ours/README.md)记录版本变化、旧方案和可追溯的实验位置。
- [历史结果](../main_results/)和[验证存档](validation/)按生成时的任务表、协议和计量范围解读。其中的提示词副本只用于追溯。
- [ASPIRE 重构记录](archive/ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md)、[仿真资产问题](assets/SIM_ASSET_ISSUES.md)和[导航与手写程序验收](archive/navigation_and_manual_202610.md)保留历史背景。

修改方法行为时更新对应方法说明，变更公共判据时更新任务索引和评测流程。原始实验输出保留在对应结果目录，修复结论在原页面就地更新。

## 选择模型后端

三个正式方法以及两个 Fix continuation 入口共用 `model_runtime.py`。在所选 `configs/benchmark/*.yaml` 中选择：

```yaml
model:
  profile: codex_deepseek
```

Ours 的 `scripted_v1` 要求 Codex CLI 后端，正式配置选择 `codex_deepseek`。如需使用 Harness/Qwen，请选择 `files` 工作流。两套完整配置分别位于 `configs/models/harness_qwen.yaml` 和 `configs/models/codex_deepseek.yaml`；实验配置不再重复整段模型设置。`model.overrides.<profile>` 只覆盖对应后端，例如原有 Qwen 副本分配不会覆盖 Codex 的官方地址。通用 `default.yaml` 仍保留 Harness／Qwen，显式配置优先；不会切换已运行实验。

在项目 `.env` 中填写 `DEEPSEEK_API_KEY=你的密钥`。统一配置解析会加载它，环境变量中已有的值优先；密钥不进入 YAML、resolved.json 或 Agent 工作区。Codex 使用实验私有的模型目录和认证环境，不继承个人 OAuth，也不修改个人 `~/.codex`。该 profile 指定 Codex 0.170.0、`deepseek-flash`、`https://api.deepseek.com`，保留图像能力；默认绕过环境代理，修改 `use_environment_proxy` 可显式选择继承代理。

ASPIRE 保留每任务 Fix／Evo 各自延续的会话；Ours 的阶段交付见[方法说明](ours/README.md)。CAP-X 使用同一公共运行时的独立无工具 completion。模型选择不替换 SAM3、Molmo 或 Contact-GraspNet。更换后端须新建实验目录，不继续旧模型会话或混算旧成绩。

两套后端均执行阶段硬截止和公共交付检查。Harness／Qwen 保留 4096 thinking、单请求 20480 输出及精确 tokenize 检查。原生 Codex 使用自己的上下文压缩和 DeepSeek reasoning effort；当前 CLI 没有原生逐请求输出容量或 Qwen thinking-budget 配置，因此 Codex profile 的 `max_tokens` 是请求目标，不能声称线上强制生效，报告明确记录 `max_tokens_enforced=false`、`thinking_token_budget_applied=false`。阶段 3000 秒截止仍强制执行；CAP-X 较短预算继续生效。原生会话的 admission 单位为 Codex turn，内部 HTTP 请求由 CLI 管理，不能把 turn 数冒充模型请求数。

可先运行 `plan` 查看实际展开的模型配置。`check` 检查所选运行时、凭据是否已配置及感知服务，不调用模型推理。需要真实连通性检查时，使用所选实验配置执行一次独立、无仿真的短请求：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/maintenance/check_model_delivery.py \
  --config configs/benchmark/default.yaml --architecture capx --seconds 60 \
  --output /data-training/lyt/outputs/model_connection_check
```

该命令使用配置选定的后端，会请求真实模型；输出目录必须是新的。模型诊断也可检查多文件交付；它与方法正式实验分开保存。

## 实验入口

比较演化方法时先独立完成共享 Fix，再分别启动 ASPIRE 和 Ours 演化。以下为命令格式，实际配置、Fix 来源及实验目录须显式指定。`PY` 使用现有 Isaac Python 环境：

```bash
PY=/home/lyt/miniconda3/envs/lyt_isaac50/bin/python
scripts/benchmark.sh plan --architecture aspire --config configs/benchmark/default.yaml
scripts/benchmark.sh check --architecture aspire --config configs/benchmark/default.yaml
scripts/benchmark.sh run --architecture aspire --phases fix \
  --config configs/benchmark/default.yaml --output /data-training/lyt/outputs/shared_fix

"$PY" scripts/aspire/run_fix_continuation.py run \
  --source /data-training/lyt/outputs/shared_fix \
  --config configs/benchmark/default.yaml --output /data-training/lyt/outputs/aspire_evolution

"$PY" scripts/benchmark.py run --architecture ours \
  --ours-fix-source /data-training/lyt/outputs/shared_fix \
  --config configs/benchmark/ours_scripted.yaml \
  --output /data-training/lyt/outputs/ours_evolution

scripts/benchmark.sh run --architecture capx \
  --config configs/benchmark/default.yaml --output /data-training/lyt/outputs/capx_evaluation
```

两种演化接收完成并冻结的 Fix；此处完成指源 Fix 流程已结束，不要求所有开发 seed 成功。Ours 仅导入冻结代码和实际依赖，在当前任务上重新执行 W₀；历史 Fix 成绩保留为来源记录。两种演化不共享运行目录、会话或预算。

ASPIRE 用 validation 按平均进度、整任务成功率比较初始与最终冻结版，同分取最终版；Ours 仅按成功率比较 Fix 与演化历史最优，同率取演化最优。二者随后都仅对赢家执行 held-out。ASPIRE 每代目标八候选，允许部分交付，记录实际数量。

默认每任务四个 seed worker，GPU 分组与保留卡以所选配置为准。Ours 按批次并行，整批完成后合并工具池。ASPIRE／Ours progressive 阶段总限额 3000 秒，全程保留工具，不在第 30 分钟切换权限；后端各自支持的参数及差异见上方模型选择。无模型请求次数上限。CAP-X 保留自身较短的生成轮次预算。

新输出、日志、模型会话和缓存统一放在 `/data-training/lyt/outputs/<实验名>/`；项目 `outputs/` 保持为空。历史不同 seed、相机或运行时版本的成绩不能混算。

## 原生环境与部署

当前使用宿主机 Conda／Isaac 环境，Docker 构建和启动入口已移除。首次安装使用 `scripts/deployment/setup_environment.sh [环境名] --accept-eula`，远端模型环境使用 `scripts/deployment/setup_remote_environment.sh`；SSH 隧道入口是 `scripts/deployment/start_ssh_tunnels.sh`。安装和部署会修改环境，应按实际机器需求执行，评测入口不会自动重新部署模型。

人工 Tool 验收需显式 `--task-file`、`--output-dir` 和 `--yes`：`scripts/validation/acceptance_test_all_tools.py`；组合任务集成检查需显式 `--report`：`scripts/validation/check_combo_tasks_isaac.py`。两者依赖 Isaac 环境。组合检查加 `--live` 后才执行真实 reset 和 step。
