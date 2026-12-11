# RoboLab Benchmark

2026-12-12 当前执行：用户已授权在goal下开展A1–A5独立阶段及A2→A3连续实验、问题修复与复测。方案和实时记录见 `Ours_Stage_Independent_Experiment_20261212/README.md`；优先检验稳定交付与完整任务token预算，不启动完整机器人任务。

2026-12-12 当前工作：优先保证 A2/A3 交付稳定，critic 聚焦必要功能、独立证据与真实效果边界；按完整任务预计 token 为 ASPIRE 的 2–3 倍分摊阶段预算。已补充修复容差保护、双必要结果示例和离线预算/64K、32K 上下文对照准备；本次只做代码、文档与 CPU 验证，不启动模型或机器人实验。执行范围见 `Ours_Stage_Stability_Token_Budget_Plan_20261212.md`，记录入口 `Ours_Stage_Stability_Budget_20261211/README.md`。

前次 P2/W2 五次 A2 与两条联调见 `Ours_A2_Lightweight_Experiment_20261211/README.md`。E2 两次总 token 比 E0 增加 9.77%，存在必要功能缺陷，整体流程未采用为默认；保留 F+S 内容校验、配置绑定、完整计量和 accepted/attempted 统计。当前核心示例/指导修正不恢复 P2/W2 的批量工具、自动模板或两活动流程。

CAP-X、ASPIRE 和 Ours 在同一 Benchmark 上评测，共用任务、公开 Tool API、Isaac 执行器、感知服务和模型基础设施。三种方法分别运行、保存独立实验结果。Ours 的方向、信息权限和验收状态见 [唯一架构文档](OURS_IMPLEMENTATION_PLAN_new.md)。

当前任务表是 `configs/benchmark/single_skill_tasks.yaml`（24 项）和 `configs/benchmark/combo_tasks.yaml`（10 项）；均使用 48 个 seed：development 1–12、validation 13–24、evaluation／held-out 25–48。任务 ID 直接取任务表。默认配置只选择单技能任务；组合任务须选择引用组合任务表的配置，不能把两个表当成默认同时运行。

## 选择模型后端

三个正式方法以及两个 Fix continuation 入口共用 `model_runtime.py`。在本次实验使用的 `configs/benchmark/*.yaml` 中选择：

```yaml
model:
  profile: codex_deepseek
```

Ours 默认使用 Codex CLI＋DeepSeek 官方 Responses API（`configs/benchmark/ours_default.yaml`）；`harness_qwen` 为可选后端。两套完整配置分别位于 `configs/models/harness_qwen.yaml` 和 `configs/models/codex_deepseek.yaml`；实验配置不再重复整段模型设置。`model.overrides.<profile>` 只覆盖对应后端，例如原有 Qwen 副本分配不会覆盖 Codex 的官方地址。通用 `default.yaml` 仍保留 Harness／Qwen，显式配置优先；不会切换已运行实验。

在项目 `.env` 中填写 `DEEPSEEK_API_KEY=你的密钥`。统一配置解析会加载它，环境变量中已有的值优先；密钥不进入 YAML、resolved.json 或 Agent 工作区。Codex 使用实验私有的模型目录和认证环境，不继承个人 OAuth，也不修改个人 `~/.codex`。该 profile 固定本次验收的 Codex 0.170.0、`deepseek-flash`、`https://api.deepseek.com`，保留图像能力；默认绕过本机故障代理，修改 `use_environment_proxy` 可显式选择继承代理。

ASPIRE 保留每任务 Fix／Evo 各自延续的会话；Ours 的持久会话及阶段交付规则见[唯一架构文档](OURS_IMPLEMENTATION_PLAN_new.md)。CAP-X 使用同一公共运行时的独立无工具 completion。模型选择不替换 SAM3、Molmo 或 Contact-GraspNet。更换后端须新建实验目录，不继续旧模型会话或混算旧成绩。

两套后端均执行阶段硬截止和公共交付检查。Harness／Qwen 保留 4096 thinking、单请求 20480 输出及精确 tokenize 检查。原生 Codex 使用自己的上下文压缩和 DeepSeek reasoning effort；当前 CLI 没有原生逐请求输出容量或 Qwen thinking-budget 配置，因此 Codex profile 的 `max_tokens` 是请求目标，不能声称线上强制生效，报告明确记录 `max_tokens_enforced=false`、`thinking_token_budget_applied=false`。阶段 3000 秒截止仍强制执行；CAP-X 较短预算继续生效。原生会话的 admission 单位为 Codex turn，内部 HTTP 请求由 CLI 管理，不能把 turn 数冒充模型请求数。

可先运行 `plan` 查看实际展开的模型配置。`check` 检查所选运行时、凭据是否已配置及感知服务，不调用模型推理。需要真实连通性检查时，使用所选实验配置执行一次独立、无仿真的短请求：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/maintenance/check_model_delivery.py \
  --config configs/benchmark/default.yaml --architecture capx --seconds 60 \
  --output /data-training/lyt/outputs/model_connection_check
```

该命令使用配置选定的后端，会请求真实模型；输出目录必须是新的。模型诊断也可检查多文件交付；它与方法正式实验分开保存。

## 当前实验入口

本次实验先独立完成共享 Fix，再分别启动 ASPIRE 和 Ours 演化。以下为命令格式，实际配置、Fix 来源及实验目录须显式指定。`PY` 使用现有 Isaac Python 环境：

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
  --config configs/benchmark/ours24_single_skill_fix_node4.yaml \
  --output /data-training/lyt/outputs/ours_evolution

scripts/benchmark.sh run --architecture capx \
  --config configs/benchmark/default.yaml --output /data-training/lyt/outputs/capx_evaluation
```

两种演化接收完成并冻结的 Fix；此处完成指源 Fix 流程已结束，不要求所有开发 seed 成功。Ours 仅导入冻结代码和实际依赖，在当前任务上重新执行 W₀；历史 Fix 成绩保留为来源记录。两种演化不共享运行目录、会话或预算。

ASPIRE 用 validation 按平均进度、整任务成功率比较初始与最终冻结版，同分取最终版；Ours 仅按成功率比较 Fix 与演化历史最优，同率取演化最优。二者随后都仅对赢家执行 held-out。ASPIRE 每代目标八候选，允许部分交付，记录实际数量。Ours 当前协议、完整阶段链路和验收结果以其[唯一架构文档](OURS_IMPLEMENTATION_PLAN_new.md)为准。

默认每任务四个 seed worker，GPU 分组与保留卡以所选配置为准。任务级代码／框架失败落盘后，槽位继续领取下一任务。ASPIRE／Ours progressive 阶段总限额 3000 秒，全程保留工具，不在第 30 分钟切换权限；后端各自支持的参数及差异见上方模型选择。无模型请求次数上限。CAP-X 保留自身较短的生成轮次预算。

新输出、日志、模型会话和缓存统一放在 `/data-training/lyt/outputs/<实验名>/`；项目 `outputs/` 保持为空。历史不同 seed、相机或运行时版本的成绩不能混算。

## 原生环境与部署

当前使用宿主机 Conda／Isaac 环境，Docker 构建和启动入口已移除。首次安装使用 `scripts/deployment/setup_environment.sh [环境名] --accept-eula`，远端模型环境使用 `scripts/deployment/setup_remote_environment.sh`；SSH 隧道入口是 `scripts/deployment/start_ssh_tunnels.sh`。安装和部署会修改环境，应按实际机器需求执行，评测入口不会自动重新部署模型。

参见 [共同评测流程](BENCHMARK_WORKFLOW.md)、[模块职责](docs/execution_and_agent_architecture.md)、[Harness 配置](configs/harness/README.md)、[ASPIRE 规则](ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md)及 [Ours 唯一架构文档](OURS_IMPLEMENTATION_PLAN_new.md)。历次修改新增的开发回归、CPU 成本对照及一次性验收脚本已按要求清理；历史验收数字和日志保留为当时的执行证据。Ours 原生 `self_test` 仅供 A2 用最多 5 例检查 critic 实现；A3/A4/A5 直接交付，由 Host 做必要接收与正式评测。正式离线评分使用完整 case 集，真实工具效果与片段打包机制继续保留。

人工 Tool 验收需显式 `--task-file`、`--output-dir` 和 `--yes`：`scripts/validation/acceptance_test_all_tools.py`；组合任务集成检查需显式 `--report`：`scripts/validation/check_combo_tasks_isaac.py`。这些入口启动真实 Isaac／运动，不属于 CPU 回归。

历史集成修复及离线 token 实验见 [报告目录](Ours_Integrated_Repair_Experiment_20261211/README.md)。可参数化入口为 `scripts/ours/experiments/stagewise_replay.py`；模型实验必须先运行 manifest check，再运行指定 arm/sample/repeat。新增 `context-check` 只做 CPU 装配，不授权模型执行。`scripts/ours/experiments/token_budget.py` 离线核对 ASPIRE 参考及阶段投影；默认容量/压缩阈值仍为 131072/104857，当前没有新的模型 token 收益结论。
