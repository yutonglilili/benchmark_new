# ASPIRE 独立三批实验

正式单次评测使用 `scripts/benchmark.sh` 与 `configs/benchmark/*.yaml`。旧 wave manifest 不再是正式入口；历史记录无需转换或覆写。

三批实验清单直接引用正式配置和任务 ID：

```yaml
config: configs/benchmark/default.yaml
batches:
  single_skill: [task_01_banana_plate]
  multi_skill: [task_16_bowl_basket]
  zero_shot: [task_41_nav2_microwave]
```

示例仅展示格式；真实批次划分按实验选择，不由程序推断。

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/aspire/run_aspire_experiment.py experiment.yaml --output outputs/three_batches
```

前两批执行完整 ASPIRE，下一批初始化技能来自上一批冻结库。第三批只执行一次生成后的冻结程序，不开发、不晋升。任何一批未完成时停止后续批次；`--resume` 恢复相同配置和实际未完成工作。
