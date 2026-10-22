# RoboLab Benchmark

ASPIRE 与 CAP-X 共用任务、公开 Tool API、Isaac 执行环境、感知服务和模型请求池。正式配置是 `configs/benchmark/default.yaml`；实际端点、模型名、并发、GPU 和执行时间以所选配置为准。

```bash
scripts/benchmark.sh plan --architecture aspire
scripts/benchmark.sh check --architecture aspire
scripts/benchmark.sh run --architecture aspire --output outputs/my_aspire_run
scripts/benchmark.sh run --architecture aspire --output outputs/my_aspire_run --resume
scripts/benchmark.sh run --architecture capx --output outputs/my_capx_run
scripts/benchmark.sh run --architecture ours --output outputs/my_ours_run
```

`check` 检查本地运行时与感知服务，不请求模型推理、不探测模型身份。部署模型由配置指定。`--tasks` 选择任务。`runtime.gpu_groups` 中每组承载一个任务，`workers_per_task` 均分到组内各卡；每个 worker 固定绑定一张物理 GPU，独立执行仿真代码。默认六组为 `[0]、[1]、[5]、[6]、[7]、[3,4]`，每任务八个 worker，最后一组两卡各四个。GPU 2 保留，感知服务使用配置中的远端服务。命令行 `--gpus 0 1 5 6 7 3,4` 表达相同分组，`--gpus 3,4` 只运行一个双卡任务槽。

ASPIRE 取消 Agent 阶段和模型单请求时间限制；没有诊断模式、64 次请求上限或累计 token 截止。单次 completion 容量与服务端上下文容量仍有效。模型连接重试和上下文压缩采用 Harness 原生默认。CAP-X 保留自身轮次预算；请求在拿到模型副本后计时，排队不消耗推理预算。

ASPIRE 使用四 seed 共享 Fix，最多三轮修改，每轮均回放四 seed；修改父代选历史最佳，最终取末次修订。每个任务完成 Fix 后立即晋升技能并执行原版确认。全部任务进入五代 Evo；Fix/Evo 各自执行 held-out，独立 validation 决定报告选用哪份成绩。同任务 Fix、Evo 各有一个持续会话，共享技能由一个持续 Coordinator 会话串行修改。

参见 [完整流程](BENCHMARK_WORKFLOW.md)、[模块职责](docs/execution_and_agent_architecture.md)、[Harness 部署说明](configs/harness/README.md) 和 [用户确认的重构规则](ASPIRE_REFACTOR_RULES_AND_IMPLEMENTATION_PLAN.md)。

Ours 的完整目标架构、方法决策、改造清单、运行说明与修改记录统一见 [Ours 主文档](OURS_IMPLEMENTATION_PLAN.md)；待用户确认的方法项以该文档的决策表为准。

独立冻结技能迁移使用同一入口：

```bash
scripts/benchmark.sh run --architecture aspire-transfer \
  --skill-library outputs/previous/aspire/skill-library/frozen \
  --tasks task_41_nav2_microwave --output outputs/transfer
```

迁移只生成一次程序，冻结后在 evaluation seed 上执行，不进行开发反馈、修订或晋升。三批实验入口 `scripts/aspire/run_aspire_experiment.py` 顺序调用同一正式实现；清单格式见 [campaigns/README.md](campaigns/README.md)。历史运行产物保持原样，新实现不解释旧 wave/controller 状态为可恢复的新运行。
