# 复核入口

运行环境：`/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B`；实验代码按 manifest 各臂的 commit/worktree 冻结；模型、容量、压缩阈值和所有历史输入身份均在 manifest.json。最多两个模型阶段并行。输入来自已完成的 Task12 outer02 p01，不启动机器人。

关键CPU验证（无模型）：

```bash
PYTHONPATH=.:scripts/ours/tests /home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B -m unittest scripts.ours.tests.test_scripted_stage scripts.ours.tests.test_scripted_workflow scripts.ours.tests.test_expected_critic scripts.ours.tests.test_scripted_resume scripts.ours.tests.test_a2_authoring scripts.ours.tests.test_stagewise_replay scripts.ours.tests.test_a2_runtime_repair -v
```

模型实验必须先 check 对应冻结臂，然后 run。已完成repeat会复用结果；新增独立重复需先加入schedule并使用新repeat，不覆盖已有结果。下列命令会调用模型，列作复现入口；本文件本身不执行它们。

```bash
python -B scripts/ours/experiments/stagewise_replay.py check --manifest Ours_Scripted_Stages_Experiment_20261212/manifest.json --arm H7
python -B scripts/ours/experiments/stagewise_replay.py run --manifest Ours_Scripted_Stages_Experiment_20261212/manifest.json --arm H7 --sample task12_o02_p01 --repeat 1 --roles A2
python -B scripts/ours/experiments/stagewise_replay.py run --manifest Ours_Scripted_Stages_Experiment_20261212/manifest.json --arm H7 --sample task12_o02_p01 --repeat 1 --mode chain-from-a2
```

归档刷新与费用分析（不调用模型）：

```bash
python -B Ours_Scripted_Stages_Experiment_20261212/archive_public.py
python -B Ours_Scripted_Stages_Experiment_20261212/analyze_costs.py
python -B Ours_Scripted_Stages_Experiment_20261212/coverage.py
```

`stage_records/` 是公开工具请求/返回、Host读审计、每次交付尝试和检查；`deliveries/` 是接受后的交付；`results/` 是运行终态及正式评分；`self_test_receipts/` 是可信检查结果；`independent_checks/` 是按各自合同写出的独立期望、检查器和纠错副本；`source/` 是版本patch/源码；`validation/` 保留成功与失败日志。`usage_summary.json`/`cost_breakdown.json` 保留完整输入输出账及公开动作分类。

不归档私有思考或完整原生转录。所有token来源只提取数字usage和公开工具动作；动作与费用的关联不等于对内部思考内容的因果测量。单文件必须严格小于100,000,000 bytes，`file_audit.json`包含大小和SHA256。执行数据仍在 `/data-training/lyt/outputs/ours_scripted_stages_20261212/`，用户可查阅的记录均在本文件夹。

最新模型阶段完成后生成最终汇总（无模型）：

```bash
python -B Ours_Scripted_Stages_Experiment_20261212/report_results.py
```

`report_results.py`保留所有版本费用，按最终版本全部重复给出均值和已观察最大值；发现不合格的A2不强行启动A3凑齐矩阵，也不会把修正副本当自主模型成功。最终资格需要两个A2和两条连续链及独立检查均有成功证据。H6 r2原设计因已知问题没有A3链，这不是缺失费用。

最后A3定向复验分别在 `final_A3_verification/`（H8）与 `final_A3_read_guide_verification/`（H9）。各自r1/r2是两份不同的原H7合同，各一轮；不能叫作同合同的两个重复。H8/H9之间同一r编号使用相同原合同，可做描述性对照。源快照及全部身份见各manifest/source_provenance。

```bash
python -B scripts/ours/experiments/stagewise_replay.py check --manifest Ours_Scripted_Stages_Experiment_20261212/final_A3_read_guide_verification/r1/manifest.json --arm H9
python -B scripts/ours/experiments/stagewise_replay.py run --manifest Ours_Scripted_Stages_Experiment_20261212/final_A3_read_guide_verification/r1/manifest.json --arm H9 --sample task12_o02_p01 --repeat 1 --roles A3
```

r2使用对应r2/manifest.json。已完成repeat只复用原结果，不覆盖。各r目录的archive_public.py与analyze_costs.py只刷新该子目录费用；随后运行对应父目录report.py、主report_results.py、report_actions.py、analyze_public_reads.py。主 `combined_usage_summary.json` 合并H0–H9全部原始费用，只计一次，不能只看主usage_summary.json遗漏后续复验。

`independent_checks/repair_h8_candidates.py`只生成明确标注的新副本：r1澄清合同原因优先级，r2从目标状态生成类别。它们不是原正式评分或新的模型成功。阶段是否成功须分别看接收/可执行、选中候选功能、全部候选功能和全任务物理表现，不能将合理被淘汰的探索候选与交付格式失败混为一谈。
