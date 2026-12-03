# 手写任务程序

> 2026-12-03 复核：以下数值是原 16-seed 冻结验证记录，保留原比较范围；当前正式协议为 48 seed（12/12/24），见根目录 BENCHMARK_WORKFLOW.md。缺失的历史外部报告已明确标出，不声称本次重新运行。

当前 active manual code 只有两套 canonical 集合：

- 单 skill：[manual_codes/single_skill](single_skill/README.md)，24 个任务，370/384（21 个任务达到至少 15/16）；结果记录为 /data-training/lyt/outputs/manual_single_skill_final_20261020/README.md（历史路径当前缺失：`/data-training/lyt/outputs/manual_single_skill_final_20261020/README.md`）。
- 组合 skill：[manual_codes/combo_skill](combo_skill/README.md)，10 个任务，71/160（4 个任务达到至少 15/16）；结果记录为 /data-training/lyt/outputs/manual_combo_skill_final_20261025/README.md（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_skill_final_20261025/README.md`）。

两套集合都对每个任务保留一份完整固定程序，成功和失败 seed 都计入，不跨版本拼接成功率。整理没有重新启动仿真。

`combo_skill_formal/` 是保留给已有回归测试的未验收基线，不属于 active 结果集合；其旧 campaign 和 resume probe 已归档到 `/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/`。重复源码、诊断源码和旧版本也在同一归档中，唯一执行证据没有删除。
