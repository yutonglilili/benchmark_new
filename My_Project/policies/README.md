# 评测方法

正式评测使用 `scripts/benchmark.sh`，通过 `--architecture capx`、`--architecture aspire` 或 `--architecture ours` 选择方法，配置位于 `configs/benchmark/`。

- `cap-x/` 与 `ASPIRE/`：对应方法的源码及 Lift2 集成。
- `capx_family/` 与 `aspire_family/`：本项目的评测适配入口。
- `ours/`：Ours 方法实现；`ours_family/`：共用执行器的薄适配层，见 [Ours 主文档](../docs/ours/README.md)和[运行说明](../docs/ours/operations.md)。
- 手写代码执行参见 [手写代码](../manual_codes/README.md)。

任务、种子、服务和模型设置统一以正式评测配置为准。
