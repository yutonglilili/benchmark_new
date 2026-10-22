# Single-skill manual code

只保留正式24项任务的一套固定代码。每个 `task_*.py` 是对应任务实际执行过的完整自包含程序，与测试记录中的执行代码 SHA-256 一致。不同任务采用各自完整验证的版本；不合并不同版本的成功 seed。

统一条件：公开30个 Tool API、真实感知、正式 ASPIRE/Ours TrialExecutor、fast 模式、原始 seed 1—16、策略执行300秒、每张GPU最多4个worker。机器人本体状态属于公开观测；策略不读取私有任务真值。编译器直接加载并校验这些固定代码，不重新生成策略。

用户已决定停止优化，接受当前成功率。24项共 370/384 成功，21项达到至少15/16；其余3项均14/16（87.5%）。这是各任务固定程序的汇总，不是一次共享新源码的全量评测。

上述成绩冻结于 2026-10-21 共享导航/几何修复之前。代码与历史记录不改写；
它们尚未在新运行时重新验证，不能作为新工具版本的已测成绩。

[完整测试记录与视频](/data-training/lyt/outputs/manual_single_skill_final_20261020/README.md) · [逐seed结果表](/data-training/lyt/outputs/manual_single_skill_final_20261020/results.csv) · [代码哈希与任务清单](MANIFEST.json)

原始失败、日志、公开工具轨迹及三路视频均保留。视频为记录帧合成，不代表连续完整的物理执行录像。耗时表区分公开工具耗时代理和包含初始化的控制器总耗时；后者不能与300秒策略预算直接比较。

需要重新运行时使用 `bash manual_codes/single_skill/run_all.sh`，输出默认位于数据盘的新目录；整理操作本身不再启动评测。`runner.py` 只是旧诊断入口的宿主加载适配器，不属于部署策略。旧 oracle、共享开发策略和非正式24项任务入口已移除。

| 任务 | 成功数 | 成功率 |
|---|---:|---:|
| [task_01_banana_plate](task_01_banana_plate.py) | 16/16 | 100.00% |
| [task_05_coke_opened_basket](task_05_coke_opened_basket.py) | 16/16 | 100.00% |
| [task_07_cup_opened_cabinet](task_07_cup_opened_cabinet.py) | 14/16 | 87.50% |
| [task_15_fender_opened_basket](task_15_fender_opened_basket.py) | 16/16 | 100.00% |
| [task_16_bowl_basket](task_16_bowl_basket.py) | 15/16 | 93.75% |
| [task_19_cup_opened_drawer](task_19_cup_opened_drawer.py) | 14/16 | 87.50% |
| [task_21_open_drawerA1](task_21_open_drawerA1.py) | 16/16 | 100.00% |
| [task_23_open_drawerB1](task_23_open_drawerB1.py) | 15/16 | 93.75% |
| [task_25_open_airfryerA](task_25_open_airfryerA.py) | 16/16 | 100.00% |
| [task_26_close_drawerA1](task_26_close_drawerA1.py) | 16/16 | 100.00% |
| [task_28_close_drawerB1](task_28_close_drawerB1.py) | 16/16 | 100.00% |
| [task_30_close_airfryerA](task_30_close_airfryerA.py) | 15/16 | 93.75% |
| [task_31_open_doorA1](task_31_open_doorA1.py) | 14/16 | 87.50% |
| [task_33_open_doorB1](task_33_open_doorB1.py) | 16/16 | 100.00% |
| [task_35_open_microwaveA](task_35_open_microwaveA.py) | 15/16 | 93.75% |
| [task_36_close_doorA1](task_36_close_doorA1.py) | 15/16 | 93.75% |
| [task_38_close_doorB1](task_38_close_doorB1.py) | 15/16 | 93.75% |
| [task_40_close_microwaveA](task_40_close_microwaveA.py) | 15/16 | 93.75% |
| [task_41_nav2_microwave](task_41_nav2_microwave.py) | 16/16 | 100.00% |
| [task_42_nav2_apple](task_42_nav2_apple.py) | 16/16 | 100.00% |
| [task_43_nav2_dining_table_with_drawer](task_43_nav2_dining_table_with_drawer.py) | 16/16 | 100.00% |
| [task_44_nav2_apple_in_drawer](task_44_nav2_apple_in_drawer.py) | 16/16 | 100.00% |
| [task_47_nav2_apple_dining_table](task_47_nav2_apple_dining_table.py) | 15/16 | 93.75% |
| [task_48_nav2_pink_bowl_livingroom](task_48_nav2_pink_bowl_livingroom.py) | 16/16 | 100.00% |
