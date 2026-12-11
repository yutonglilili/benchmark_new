# 集成修复与离线阶段实验（2026-12-11）

查看全部测试记录请从 [文件索引 INDEX.md](INDEX.md) 进入，包含生成代码、逐条评分、独立检查、token 统计及测试日志。

**结论：强制正确性修复 F 保留；P/W/V 已实现并完成首轮实验，但生成 critic 均未完整通过独立功能验收，未设为生产默认。压缩阈值保持 104857。** 四次 A2 模型筛查已完成；E0 新 A2→A3 联调已完成，两轮后达到其冻结 critic 的 READY。没有启动机器人、五外轮或全任务实验。

## 代码与环境

原始 HEAD：`c5d12b05d2950dfe7d80b097897ea906a9524260`。原工作区仅有用户的实施说明未跟踪，已保留。默认选择提交：`14eb25ad`（撤回可选 P/W/V，生产源码与 F 相同）；实验版本不改写。

| 臂 | 内容 | 冻结提交 | worktree 项目路径 |
|---|---|---|---|
| E0 | F | 2922925fa00776affdcf9c0f937b4ecf9d7ad563 | /data-training/lyt/ours_integrated_worktrees/E0/My_Project |
| E1 | F+P | e4ef62ef9aef4840914f5f12f59c9db85527e928 | /data-training/lyt/ours_integrated_worktrees/E1/My_Project |
| E2 | F+P+W | 25b8aea44b6691497e56d4992c7f23c9c9ff7a4c | /data-training/lyt/ours_integrated_worktrees/E2/My_Project |
| E3 | F+P+W+V | 4166c63daee56ed921c3404e32bfb1cfad394f27 | /data-training/lyt/ours_integrated_worktrees/E3/My_Project |

F 删除 self_test 中重复 preparer 执行，补齐可执行六文件示例、统一 effect output/status、修正 Reader 协议与离线能力描述，增加参数化 replay 和默认不变的压缩配置支持。真实 prepare→native self_test 验证来源、schema、InputUnavailable、target/preparer 版本失效及 critic-only 准备复用。

P 使用实施说明第 8 节提示；W 实现 A2 批量写入、静态错误汇总、完整指南分页；V 实现展示投影。这三项实现和测试保存在冻结版本，当前生产默认未启用。F 必须保留；没有把科学质量问题转换为技术续接、修改阈值或删减正式 case。

部署 Python：`/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`；固定 Codex CLI **0.170.0**（绝对路径见 manifest，未使用 PATH 上的 0.173.0），DeepSeek Flash / low，context 131072，自动压缩 104857，GPU 6，并发最多 2。每阶段原 3000 秒及 A2 累计两次技术返修规则不变，使用原生会话连续性。

## 本轮验收与结果

- 初始版本 56 项测试通过；完整 FPWV 版本 72 项通过；最终 F 默认 **64 项通过**。
- 六臂 manifest check 通过，各装配三个样本的 A1/A2/A3。实际生产 Stages.run 额外完成 E0/E2/E3 × 三样本 × A1–A5 共 45 次零模型装配，A4 完整源码和角色权限检查通过。
- Task11 长反馈 88,007→9,523 字节，候选比较字段完全一致；这是 CPU 验收，没有宣称完成冻结续轮模型对照。
- 历史 targeted 40 项：37 通过、3 errors（旧 scoring fixture 和已删除 A12 imports 不兼容）。没有恢复旧协议，也没有算作通过。另装载 4 项未修改的历史数值方法，全部通过；脚本明确排除了旧模块的无关过期 imports。
- 已接受 E0 A2 的恢复检查：0 个新增模型请求，acceptance/budget 身份未变。四个冻结 worktree 的 commit 和 tracked files 均核验无变化。

| Task12 A2，repeat_1 | 总 token（含压缩） | 响应数 | 独立质量结论 |
|---|---:|---:|---|
| E0 | 10,764,419 | 167 | 分数排序合理，但错误／虚构实测仍获 effect pass |
| E1 | 7,558,995 | 116 | 必要功能错误仍过冻结阈值及 effect |
| E2 | 6,433,147 | 94 | 时间顺序反读，错误输出可高于正确输出 |
| E3 | 6,476,949 | 102 | 错误实测位移与比例仍满分且 effect pass |

四次 A2 均被生产流程接受，无 Host 技术续接。含两轮 A3 的全实验共 6 个模型阶段、587 次去重响应、15 次压缩，input 37,931,710、output 697,831、total 38,629,541 token，所有阶段的原生 usage 均完整。接受/self_test 通过不等于科学质量合格。每个合同使用合法、独立数学可判断的探针；未从 critic 输出反填预期。未提供任何隐藏机器人标准。正式分母均为 48，但 E0/E1 为 48 quality，E2/E3 为 42 quality + 6 expected_rejection；观测与提取覆盖详见 [comparison.md](comparison.md)。

没有选出质量合格的优胜方案，故未扩展 C64/C48、跨样本模型确认或重复稳定性实验，也没有最终候选可用于 A1/A3 成对模型对照。A4/A5 新提示未采纳，因此未做模型对照。此停止条件不证明 P/W/V 普遍无效；本轮单次样本没有支持默认采纳的质量证据。不能宣称同质量 token 减半或机器人成功率提高。

## 新 A2→A3 联调

复用已接受 E0 A2，原 epoch 全程不变、A2 未重新生成、无技术返修。两轮每轮恰好 3 个候选，每个候选完整评价 48 个 case，共 288 条正式评分；第 1 轮最高 0.9125 < 0.92，正常继续；第 2 轮最高 1.0，提前 READY，未强制跑满三轮。原生 A3 总 token 为 7,396,031，联调总耗时 977.69 秒。

六个接受候选 × 三份独立几何输入，共 18 个检查通过，覆盖命令位移、两次观测旋转、实测位移／比例及缺测返回；这不是全面有效性证明，两个观测的合成输入超出正式采样覆盖。E0 critic 的 effect 假阳性仍存在，READY 不等于质量缺陷消失或机器人成功。链路入口/收据证明使用本次新 A2 合同，而非旧 A2。

收据归档核验通过；后续反馈仅按生产发布规则在文件引用前增加 `inputs/`，其他内容逐字段一致，带哈希的发布文件也已校验。归档脚本最初的路径前缀全等断言及只读文件重复复制失败已修正，原始日志保留；两次均为离线报告脚本问题，没有重跑模型或更改正式结果。

## 复现与证据

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -m unittest discover -s scripts/ours/tests -p 'test_*.py'
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/ours/experiments/stagewise_replay.py check --manifest Ours_Integrated_Repair_Experiment_20261211/manifest.json
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/ours/experiments/stagewise_replay.py run --manifest Ours_Integrated_Repair_Experiment_20261211/manifest.json --arm E0 --sample task12_o02_p01 --mode independent --roles A2 --repeat 1
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/ours/experiments/stagewise_replay.py run --manifest Ours_Integrated_Repair_Experiment_20261211/manifest.json --arm E0 --sample task12_o02_p01 --mode chain-from-a2 --repeat 1
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python Ours_Integrated_Repair_Experiment_20261211/refresh_report.py
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python Ours_Integrated_Repair_Experiment_20261211/archive_receipts.py
```

筛查按预登记顺序 E0/E2、E1/E3 发出（并发 2）。E0 联调在 E3 结束后复用已接受 A2 启动，没有重新生成 A2。repeat 是独立会话编号，不是随机种子。完整输出根：`/data-training/lyt/outputs/ours_integrated_repair_20261211`。

- [manifest.json](manifest.json)：源配置身份、代码/部署、预登记顺序与停止决策。
- [runs.csv](runs.csv)、[summary.json](summary.json)：包含失败成本的原生 numeric usage、cache hit/miss、业务/压缩响应、耗时、读取与写入动作；reasoning token 是 output 子集，没有重复累加。
- `analysis/`：公开动作元数据、去重 usage、首次实现/自测/交付前后成本、原生日志入口；不复制私有思维正文。
- `accepted/`、`independent_checks/`：接受工件、独立功能脚本及结果、正式覆盖与质量标签。
- `receipts/`、`receipt_index.json`、`config_summaries/`：每次实际 resolved 配置、版本、接受/预算/退出记录，以及生成的非敏感 Codex 设置。
- `validation/`：实际 CPU/隔离验收日志、历史不兼容原因和恢复验证。

`refresh_report.py` / `archive_receipts.py` 是只读实验后处理，未修改冻结运行时。未计量的字段标 unknown；没有可靠费率，未计算账单。所有提交仅在本地，未推送。

时长口径：`wall_seconds` 是单阶段预算累计耗时；`runner_wall_seconds` 是独立运行含 Host 处理的耗时；`chain_wall_seconds` 是整条联调耗时，在各内轮行重复列出，不得跨行累加。
