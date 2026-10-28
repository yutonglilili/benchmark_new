# RoboLab Benchmark

CAP-X、ASPIRE 和 Ours 在同一 Benchmark 上评测，共用任务、公开 Tool API、Isaac 执行器、感知服务和模型基础设施。三种方法分别运行、保存独立实验结果。Ours 的特权事实只用于 development，不进入 validation 或 held-out。

当前任务表是 `configs/benchmark/single_skill_tasks.yaml`（24 项）和 `configs/benchmark/combo_tasks.yaml`（10 项）；均使用 48 个 seed：development 1–12、validation 13–24、evaluation／held-out 25–48。任务 ID 直接取任务表。默认配置只选择单技能任务；组合任务须选择引用组合任务表的配置，不能把两个表当成默认同时运行。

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

"$PY" scripts/ours/run_fix_continuation.py \
  --source /data-training/lyt/outputs/shared_fix \
  --config configs/benchmark/ours24_single_skill_fix_node4.yaml \
  --output /data-training/lyt/outputs/ours_evolution

scripts/benchmark.sh run --architecture capx \
  --config configs/benchmark/default.yaml --output /data-training/lyt/outputs/capx_evaluation
```

两种演化仅接收成功完成并冻结的 Fix，失败来源明确记录并跳过，不阻塞其他任务。复用冻结代码和来源证据；旧运行成绩不替代新运行时、新 seed cohort 所需的实际评测。两种演化不共享运行目录、会话或预算。

ASPIRE／Ours 最终都先用 validation 比较初始与最终冻结版：平均进度优先、整任务成功率次之、完全平分选最终版；随后仅对赢家执行 held-out。完整开发集全成功即可早停。ASPIRE 每代目标八候选，允许部分交付，记录实际数量；Ours 允许只修主程序，有明确可行数值目标才进入内循环。

默认每任务四个 seed worker，GPU 分组与保留卡以所选配置为准。任务级代码／框架失败落盘后，槽位继续领取下一任务。ASPIRE／Ours progressive 阶段总限额 3000 秒，全程保留工具，不在第 30 分钟切换权限；Qwen low／4096 思考，单请求总输出 20480。无模型请求次数上限。CAP-X 保留自身较短的生成轮次预算。

新输出、日志、模型会话和缓存统一放在 `/data-training/lyt/outputs/<实验名>/`；项目 `outputs/` 保持为空。历史不同 seed、相机或运行时版本的成绩不能混算。

## 原生环境与部署

当前使用宿主机 Conda／Isaac 环境，Docker 构建和启动入口已移除。首次安装使用 `scripts/deployment/setup_environment.sh [环境名] --accept-eula`，远端模型环境使用 `scripts/deployment/setup_remote_environment.sh`；SSH 隧道入口是 `scripts/deployment/start_ssh_tunnels.sh`。安装和部署会修改环境，应按实际机器需求执行，评测入口不会自动重新部署模型。

参见 [共同评测流程](BENCHMARK_WORKFLOW.md)、[模块职责](docs/execution_and_agent_architecture.md)、[Harness 配置](configs/harness/README.md)、[ASPIRE 规则](ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md)及 [Ours 唯一架构文档](OURS_IMPLEMENTATION_PLAN.md)。根目录测试已按用户要求删除，旧验收数字仅表示历史执行证据。
