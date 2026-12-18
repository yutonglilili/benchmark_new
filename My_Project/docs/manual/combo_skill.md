# 组合 skill manual code

> 2026-12-03 复核：以下数值是原 16-seed 冻结验证记录，保留原比较范围；当前正式协议为 48 seed（12/12/24），见`docs/benchmark/BENCHMARK_WORKFLOW.md`。缺失的历史外部报告已明确标出，不声称本次重新运行。

`manual_codes/combo_skill/` 保留组合任务每个任务成功率最高的一套完整冻结程序。每个任务只有一个 active source，位于 `manual_codes/combo_skill/fixed/<task>/<version>/`；对应的 `VALIDATION.json` 固定了 16 个原始 seed、成功/失败记录、源码哈希和原始视频路径。结果不跨版本拼接成功 seed，整理过程没有重新执行仿真。

当前集合与汇总结果：

- 固定代码索引：[FIXED_PROGRAM_CATALOG.json](../../manual_codes/combo_skill/FIXED_PROGRAM_CATALOG.json)
- 源码哈希清单：[MANIFEST.json](../../manual_codes/combo_skill/MANIFEST.json)
- 组合结果记录：/data-training/lyt/outputs/manual_combo_skill_final_20261025/README.md（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_skill_final_20261025/README.md`）；该目录内含完整逐 seed report、trace、视频、HDF5 和源码，不依赖外部 artifact 路径。
- 历史逐 seed 报告和视频根目录：`/data-training/lyt/outputs/manual_combo_solvability_20261017_035125/`、`/data-training/lyt/outputs/benchmark_manual_suites/manual_combo_solvability_20261017_035125/`

| 任务 | 固定版本 | 成功率 |
|---|---|---:|
| 25 | `2725d3237dd6490d` | 5/16（31.25%） |
| 26 | `070fc7fa9fa0e4ad` | 16/16（100.00%） |
| 27 | `4f6c13f760f19d00` | 15/16（93.75%） |
| 28 | `220cb0c6a3f3c943` | 15/16（93.75%） |
| 29 | `fd04edc15e862655` | 0/16（0.00%） |
| 30 | `a5c7adc26f977810` | 0/16（0.00%） |
| 31 | `99ac295aed3915a3` | 15/16（93.75%） |
| 32 | `0f4e78c5dfa9acd2` | 5/16（31.25%） |
| 33 | `767d1c280065bc83` | 0/16（0.00%） |
| 34 | `b9076df49780be36` | 0/16（0.00%） |

达到至少 15/16 的任务为 26、27、28、31，共 4/10；其余任务的失败记录继续保留在对应验证文件中。统一校验入口：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/manual/run_fixed_combo_collection.py --verify-only
```

旧的 `verified/`、`diagnostic/`、任务 26 的低成功率版本和旧索引已移到 `/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/`，没有删除唯一执行证据。项目根目录的共享 oracle 文件仅供回归测试加载；执行固定程序时以 `fixed/` 中的任务目录为准。
