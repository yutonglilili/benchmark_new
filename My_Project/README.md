# RoboLab Lift2 Benchmark

ASPIRE 与 CAP-X 的统一评测入口。两者共用任务、seed、八副本 Qwen、感知服务、Isaac/Tool API 与 MPS；方法自身的搜索、反馈与技能库流程保留。

完整的阶段顺序、次数上限、时间限制和超时规则统一见 [ASPIRE 与 CAP-X 正式评测全流程](BENCHMARK_WORKFLOW.md)。

## 入口

```bash
# 查看完整计划，不启动模型或仿真
./scripts/benchmark.sh plan --architecture aspire
./scripts/benchmark.sh plan --architecture capx

# 检查相同八个 Qwen 端点与三个感知服务
./scripts/benchmark.sh check --architecture capx

# 单任务：一张评测卡，最多八 worker
./scripts/benchmark.sh run --architecture capx \
  --tasks task_01_banana_plate --gpus 7 --output outputs/benchmark_capx_banana

./scripts/benchmark.sh run --architecture aspire \
  --tasks task_01_banana_plate --gpus 7 --output outputs/benchmark_aspire_banana

# 全部 24 个单 skill 任务：默认使用共用配置中的评测卡
./scripts/benchmark.sh run --architecture capx
./scripts/benchmark.sh run --architecture aspire

./scripts/benchmark.sh status --output outputs/benchmark_capx_banana
```

两架构默认分开运行，共用一套八副本 Qwen 资源预算。统一入口用主机锁阻止误启动第二个正式运行；不会停止其他任务，也不会自动重新部署模型。

## 唯一配置来源

- `configs/benchmark/default.yaml`：运行环境、模型、感知服务、两种方法参数。
- `configs/benchmark/tasks.yaml`：任务资产与 seed 分区，不再按架构复制任务清单。

默认 `fast`，保留头部、左腕、右腕关键视频及 agent evidence。可统一指定 `--mode diagnostic` 或 `--mode full`；ASPIRE 的内部开发评分继续使用其协议定义的 fast，最终评测使用选择的模式。公平对比两边应选择相同模式。

模型为远端 `Qwen3.8-27B-FP8` 八副本，经 node1 的 18000–18007 转发；默认 medium、thinking budget 8192、每请求输出上限 20480、请求上限 **300 秒**。模型池每副本最多 8 个同时请求，从获配具体副本后开始计时，模型池排队不计入请求或阶段推理预算；单次排队另有 900 秒看门狗。MTP3 / context length 属于已部署服务配置；在线检查验证端点与模型标识，不冒称验证了服务端启动参数。

每任务一张卡、最多八个独立 Isaac worker，每卡独立 MPS。GPU 3/4 为感知服务保留。修改卡数使用共用配置或 `--gpus`，不需要改两套脚本。

两种架构共用 `model.finalize_fraction: 0.1`：最后 10% 有效时间停止新调查并完成交付。在途请求必要时取消，最多进入一次预算内收尾 turn；不增加阶段时限。CAP-X 在整轮剩余 10% 时结束候选等待，保留时间给 synthesis，记录实际完成候选数。

## 方法规则

CAP-X 使用一个连续场景 trial，最多 **10 轮（含首次）**，不进行外层 timeout/reset 重试：

- 首轮反馈、九候选生成与 synthesis **共用 360 秒**，后续每轮共用 600 秒（扣除模型池排队）。
- 每个模型请求从获配副本开始最多 `min(300 秒, 本轮剩余有效时间)`。
- 每份生成代码整体执行上限：单 skill 300 秒，组合 skill 600 秒，最终任务 900 秒。
- 生成/执行超时消耗本轮；可安全停止时保留场景进入下一轮。
- agent 返回 FINISH 时检查真实场景，成功/失败均结束；环境成功立即结束；最多 10 轮。
- 若超时工作无法停止，外部 watchdog 终止该 seed 并记基础设施失败，不 reset 冒充下一轮。额外 10 秒只用于退出清理，不增加请求或执行预算。
- 九候选、synthesis、图像差分为 CAP-X 方法组成，没有替换成 ASPIRE agent。

ASPIRE 保留共享四 seed Fix、三轮修复、演化搜索、技能库流程；阶段预算已按最新要求缩短，详见全流程文档。单 skill 固定 code/seed 执行上限同为 300 秒。最终评测均使用 seed 9–16；开发 1–4、验证 5–8 为 ASPIRE 方法阶段。

当前任务目录只包含 24 个单 skill 任务。600/900 秒 tier 已有配置和执行分支，但组合/最终任务目录和实测尚未建立，不能宣称已完成这些任务集。

## 结果与恢复

每次运行独立保存 `resolved.json`（完整有效配置、任务与实现哈希）、`run.json`、模型池事件、原生结果、工具证据及视频。CAP-X 另存 `capx-state.json`，每个 seed 原生输出有 `bounded_rounds.json`；阶段 watchdog 在 seed 启动目录的 `stage-status.json`。

`--resume` 要求配置和实现哈希完全一致。ASPIRE 使用原有恢复协议。CAP-X 可跳过验证过的完整结果，但拒绝把中断/异常 seed reset 后悄悄重跑；如果需要重跑，使用新运行目录并明确记为新实验。

同任务同 seed 的基础设施一致性检查：

```bash
python scripts/compare_lift2_infrastructure.py ASPIRE_RUN/agent_tool_manifest.json CAPX_RUN/agent_tool_manifest.json
```

此检查不代替方法预算和模型服务版本核对。不同硬件负载下的总耗时不能直接作为架构速度结论。

正式对比按各方法自身流程运行，不要求累计请求次数、总 token 或总运行时间相等。两边共用 Qwen 服务及 Harness 的上下文窗口声明（131072 token），统一 medium、thinking budget 8192、每请求输出上限 20480 和获配副本后的请求上限 300 秒；CAP-X 请求另受本轮剩余预算约束。上下文上限一致不要求实际 prompt、历史内容或输入长度相同，这些由各方法决定。服务端实际窗口仍以部署参数为准。CAP-X 保留九候选的原有提交并发方式，不额外降低并发数；收尾边界会取消尚未完成的候选请求，共享模型池限流保持不变。

## 历史配置

旧 campaign 与模型池配置已移到 `campaigns/archive/20260923/`、`configs/harness/archive/20260923/`，历史输出不变。归档仅用于追溯和旧测试，不作为正式配置入口。旧直接启动器默认拒绝启动；明确复现实验才设置 `ROBOLAB_ALLOW_LEGACY_LAUNCH=1`。不要将旧 GPT/Codex、node3/node4 或旧模型端口配置用于本次正式对比。
