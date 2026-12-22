# ASPIRE 与 Frozen 系列实验

在 My_Project 下运行。每条启动命令只运行一个单元，等它完成封存后再启动下一条。实验输出使用 /data-training/lyt/outputs 下的新目录。换终端时重新设置 ROOT。不要把旧实验目录作为 ROOT。

## 启动顺序

```bash
export ROOT=/data-training/lyt/outputs/roboskill_aspire_r01
bash scripts/aspire/skill_series.sh preflight --root "$ROOT"
bash scripts/aspire/skill_series.sh single --root "$ROOT"
bash scripts/aspire/skill_series.sh combo --root "$ROOT"
bash scripts/aspire/skill_series.sh frozen-none --root "$ROOT"
bash scripts/aspire/skill_series.sh frozen-aspire --root "$ROOT"
bash scripts/aspire/skill_series.sh audit --root "$ROOT" --scope aspire
```

已有 Ours 组合库时，将 OURS_COMBO_RUN 设为含 resolved.json 和 ours/ 的真实组合运行根。该目录的单技能来源和共享 Fix 来源必须可追溯。脚本不搜索最近的实验。

```bash
bash scripts/aspire/skill_series.sh frozen-ours --root "$ROOT" --ours-source "${OURS_COMBO_RUN:?请设置已有的组合实验根目录}"
bash scripts/aspire/skill_series.sh audit --root "$ROOT" --scope all
```

## 预检与运行条件

- 入口沿用 scripts/benchmark.sh 的 ROBOLAB_EVAL_PYTHON。独立 USD 依赖检查默认用 /home/lyt/miniconda3/bin/python，可用 ROBOLAB_USD_PYTHON 指定装有 pxr 的解释器。所有密钥通过现有环境配置。不要将密钥填入参数或清单。
- preflight 校验正式配置、任务、场景、地图、模板、源码、Codex CLI 和本地服务。临时样例只调用假模型和模拟环境。S、C 和 Ours 在首次预检时为 pending_source。重复预检比对协议，当前部署检查打印到终端，保留最初 preflight.json。远程或内置材质只记录引用，见 series.json 的 protocol.deps.external_or_builtin。
- 返回 0 表示命令成功，2 表示上游或部署待就绪，3 表示证据、配置或运行错误。预检出现 not_deployed 时，检查对应单元的服务。只要已生成清单且目标单元部署正常，可以先运行该单元。每次启动重新检查配置、地图和服务。预检不预订 GPU，启动前仍需确认机器负载和剩余存储。
- 单技能和组合使用 8114、8115、8122，Frozen 默认 28114、28115、28123。端口依次对应 SAM3、Contact-GraspNet、Molmo。三套配置均采用 codex_deepseek，预期 Codex CLI 0.170.0 和 deepseek-flash。查看 series.json 的 commands 获取原生参数。预检不发起计费请求，无法检验额度。
- 运行中请勿修改源码、指令、API、评测规则、模型、预算、任务、场景或地图内容。部署记录与协议分开保存。遇到指纹变化，恢复原环境或新开系列。

| 单元 | 调度 | 输入和产物 |
|---|---|---|
| single | 4 个任务槽，每槽 4 workers | 24 题，程序 300 秒，Fix 和首个 Evo 都从标题模板 B 开始，最终封存 S |
| combo | 3 个任务槽，每槽 4 workers | 10 题，程序 600 秒，Fix 仍使用 B，全部 Fix 完成后才在副本中继承 S，最终封存 C |
| frozen-none、frozen-aspire、frozen-ours | 各用 frozen_eval.yaml 的 6 个任务槽，每槽 4 workers | 30 题，分别用公共 API、C、最终合并工具池，每组 720 回合 |

ASPIRE 每题开发 1–12、验证 13–24、程序留出 25–48。Fix 初版后至多修订两次，达到 8/12 可停止。Evo 每代目标 8 个候选，最多 5 代，首代 A 实评为 Fix，全开发初态成功可早停。每题绑定首个可见版本，Coordinator 串行晋升开发经验。evo/selection.json 记录开发定稿，任务根 selection.json 记录独立验证选版。先比较成功率，再比较平均进度，完全相同选 Evo。只有赢家运行留出集。单技能验证和留出各 576 条，组合各 240 条。

### Frozen 三组对照

三个条件都使用 CaP-X 的原生连续执行循环。每组独立运行 frozen_35–64，每题使用全部 24 个 evaluation seed（25–48），每个 seed 只做一次物理试次。无库基线只跑一次。三组合计 2160 个回合，按 720 个共同初态配对。每个回合重建执行环境和模型上下文，回合之间不写回经验。

| 命令 | CaP-X 可见的经验 |
|---|---|
| frozen-none | 原始 CaP-X 提示和公共接口，不提供技能库或读库工具 |
| frozen-aspire | 额外提供 ASPIRE 在单技能和组合技能上积累的最终冻结文档库 C |
| frozen-ours | 额外提供 Ours 组合阶段最终合并的工具池，按当前任务的公共接口权限限制调用 |

三个条件与组合技能共用 [default.yaml](../../configs/benchmark/default.yaml) 的 `composed_skill_trial_timeout_seconds`。每个 trial 在 reset 后开始计时，总预算 **3600 秒**，最多 10 轮，首轮和后续改写每轮只生成一份答复，关闭候选合成，单请求连续无进展上限 200 秒。回合内共享解释器和物理场景。生成、视觉反馈、执行和修订共用预算。没有每轮 900 秒限制。遇到输出截断时，允许在原会话剩余时间内续写一次。截止后父进程给子进程 15 秒收尾时间，任务截止时间不变。

三组均使用 `capx.frozen.parallel_samples=1`、`synthesis=false`。worker 启动参数为 `--ensemble-mode off`，结果中的 `ensemble_mode` 为 `single_sample`。每轮最多一份独立的 `code` 答复，连续静默后重发沿用同一个 `sample_id`。请求记录中不应出现 `candidate`、`synthesis` 或 `visual`。

三组均使用 [CaP-X 直接图像输入](../../policies/cap-x/capx/envs/trial.py)，配置为 `visual_feedback=true`、`image_differencing=false`。每轮按 `head_camera`、`left_wrist_camera`、`right_wrist_camera` 的顺序直接发送三张带视角标签的 RGB 图像。首轮复用 reset 后的公开观测，后续轮次复用上一次代码执行结束后的最新观测，附带已执行代码与控制台输出。三张图来自同一仿真步，不额外渲染。正常每轮只发送一次 `code` 请求，记录应为 `image_count=3`，`feedback_cameras` 列出三个相机名。缺图、顺序错误和额外的差分请求都会触发报错。生成的 Python 仍可通过 `get_env_observation` 读取各视角的 RGB、深度与标定信息。任务成功由仿真评测器判定。

Codex CLI + DeepSeek 使用服务端默认采样设置。CaP-X 单次生成声明的 `requested_temperature=1.0` 仅用于记录。当前 Codex 通道返回 `temperature_applied=false`，不能据此推断服务端实际温度。

旧 1800 秒、九候选、图像差分和半批次结果不能并入新协议。新系列使用全新 ROOT。只有相同协议和清单的系列可按下文恢复。

经验按英文指令与标题、用途的去重词交集排序，平分按引用排序，默认上限 8192 个 Unicode 字符。有库组的代码请求附带技能视图。有库组可以 list_skills 和 read_skill，Ours 可用 call_skill。包和来源分开存放，来源不一致检查见 bundles/ours-source.json 的 private.acquisition_mismatch。

## 状态与恢复

```bash
bash scripts/aspire/skill_series.sh status --root "$ROOT"
bash scripts/aspire/skill_series.sh combo --root "$ROOT" --resume
bash scripts/aspire/skill_series.sh frozen-ours --root "$ROOT" --resume
```

只恢复实际中断的单元。首次绑定 Ours 之前仍需传来源，绑定后不允许换源。封存完成后再次执行只做核验。原生入口的 --skill-library 用于历史模式，正式组合入口自动指定 --evo-skill-library。后续 Ours 的 --ours-fix-source 指向 "$ROOT/single" 或 "$ROOT/combo"。

- 查看 run.json、aspire/state.json 或 capx-state.json。有效失败保留。总时间耗尽需要原生截止时间或宿主 watchdog 证据。基础设施错误或中断的未完成尝试归档至 history。无法解释的终态先核查，不要删除记录后重跑。
- 封存写入 seal.json，核验快照、原始记录、索引和配对。单元未封存不能用作正式上游。保留整套目录，尤其是运行根的 private_evidence、程序上下文、版本树、原生报告、模型返回和依赖。不要移动正在执行的工作区。
- audit 在 audit/ 写入核验结果。aspire 范围共用一份 720 个无库基线，与有库组组成 1440 个回合。all 增至 2160 个回合。pair_id 绑定任务、seed、场景、初态清单、指令和共同协议，实际 reset 回执另存。配对没有证明物理求解器逐帧确定性。

## 从封存数据回查

每个运行根的 private_evidence/index/ 提供四个 JSONL。证据为 Host 私有，不可挂给 Actor、Coordinator 或策略解释器。

| 文件 | 回查方式 |
|---|---|
| entries.jsonl | 按 run_id 和 event_id 取晋升记录，结合 chain、bindings、promotions、aspire/skill-library/versions 和原生补丁区分首次可见版本、合并前版本与合并后版本。no_op 表示一次独立的无修改晋升 |
| sources.jsonl | 按任务、发现引用和 candidate 查程序及行号。prior_refs 保留引用声明和可能匹配项。unresolved 需要离线核查。读取、声明与命中分别记录 |
| trials.jsonl | 按 trial_id 和 attempt_id 查实际程序、execution-hits.json、calls.jsonl、结果与进度。按 program_id 关联同一程序及其依赖。Frozen 按 condition 和 pair_id 对齐。保留未选中的尝试 |
| requests.jsonl | 按 request_id 查返回、调用角色、重发和已知用量。按原生调用计一次。capx_continuation 标注截断续写，原生用量已包含续写，不能再次累加父级汇总。缺失用量保持未知 |

使用 references 目录检查文件读取范围。Bash 访问范围可能未知。execution-hits 的行号以实际执行文本为准，raw_first_line 对应可定位的原文起始行。partial 表示仅有退出前已经持久化的命中。成功以 task_completed 为准，不能用执行无异常或进度满分替代。原始证据不提供语义采用、因果归因或论文分数。

### 时间与计数口径

- ASPIRE 的 execution_seconds 是程序执行预算。active_execution_seconds 汇总已完整记录的代码块起止时间，缺尾时为 null。wall_seconds 包含本次尝试的准备和收尾。Frozen 的 bounded_rounds.json 保存回合计时，不能把并发模型请求耗时直接相加作为整轮耗时。
- action_calls 统计实际发给机器人运控 API 的调用次数。技能包装和读库分别计数。调用点用 block_id、location、call_id 和 parent 串联。line_ranges 的每对行号是含首尾的区间。
- first_success_observed_at 是 Host 在调用边界得到成功信号的时间。精确时间缺失时只参考 success_interval。按请求结束时间核对当时已有的用量，缺失或跨越区间的请求单独列出。Codex 内部的 HTTP 次数不可由 CLI 调用次数反推。

## 实现位置

| 用途 | 主要文件 |
|---|---|
| 注册和单元命令 | scripts/aspire/skill_series.sh、skill_series.py、series_usd.py，scripts/benchmark.py，robolab/benchmark 下的 unified.py 和 skill_series.py |
| Fix、晋升与交接 | robolab/benchmark 下的 aspire.py、aspire_workspace.py、aspire_execution.py、fix_import.py，scripts/aspire/run_fix_continuation.py，组合预设 aspire10_combo_deepseek_v4_1_flash_20261112.yaml，Lift2 的 iterate.md 和 skill-promotion.md |
| 请求和执行记录 | robolab/benchmark 下的 agent_session.py、codex_runtime.py、model_completion.py、policy_execution.py、policy_trace.py、skill_evidence.py |
| Frozen 运行与封存 | robolab/benchmark 下的 frozen_bundle.py、frozen_skills.py、frozen_trials.py、capx_resume.py、series_audit.py，scripts/capx/run_capx_qwen_pilot_parallel.py，policies/capx_family/evaluate_lift2.py，以及 policies/cap-x/capx 下的 envs/bounded_trial.py、envs/trial.py 和 llm/client.py |
| 相关说明 | BENCHMARK_WORKFLOW.md 和 FROZEN_TASKS.md |

## 离线回归

```bash
PY=/home/lyt/miniconda3/envs/lyt_isaac50/bin/python
"$PY" scripts/validation/check_skill_series.py
"$PY" scripts/validation/check_benchmark_runtime.py
```

回归覆盖受限解释器、模拟服务与原生控制器。正式仿真、真实技能库和计费模型需在另行授权的实验中确认。
