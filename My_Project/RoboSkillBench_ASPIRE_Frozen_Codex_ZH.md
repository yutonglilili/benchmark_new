# RoboSkillBench 实验代码一次性交付任务书

**交给 Codex 的指令**　请直接在 `My_Project/` 内完成本文全部代码、配置、测试和运行说明。三类实验一起开发、一起验收。交付后，操作者只需按顺序启动实验、查看状态或恢复运行。请勿在交付过程中启动正式实验、调用付费模型、更改历史实验目录或推送远端。

核查基线为 [yutonglilili/benchmark_new · ae604573](https://github.com/yutonglilili/benchmark_new/tree/ae6045738f26a2ed95159fa61860286d04daf443/My_Project)。开始时检查当前分支、工作区改动与本地指引。若代码已有更新，按下列行为和验收用例查缺补漏，保留已有实现和用户改动。下文所有路径相对 `My_Project/`。标注“新增”的命令和文件需要本次实现。

## 1. 交付边界

交付两套可以直接运行的 ASPIRE 配置和一套共用的 Frozen 执行器。**本次做到实验原始数据完整、能串联、可校验。** 技能演化图、自动语义判定、A/E/T 分数、综合排名及论文统计留给离线分析程序。保留环境原生的成功判定、进度、验证选版和结果报告。分析脚本缺席时实验必须正常工作。

| 运行单元 | 初始经验 | 允许写入的经验 | 结束时应留下 |
|---|---|---|---|
| 单技能 `task_01…24` | 所有 Fix 读同一份仅标题模板。Evo 从同一模板起步 | 只允许 Evo 根据开发结果滚动发布 | 24 份共享 Fix、各题候选和试次、逐次入库记录、单技能终库 S |
| 组合技能 `combo_25…34` | 所有 Fix 仍读仅标题模板。首个 Evo 从 S 起步 | 在 S 上继续发布，允许新增、修订和复用 | 10 份共享 Fix、相同粒度的记录、继承 S 的最终库 C |
| Frozen `frozen_35…64` | `none` 只给公共接口，`aspire` 加载 C，`ours` 加载 Ours 组合任务最终已合并工具池 | 回合内可以临时编程，跨回合零写回 | 每个条件 720 份独立结果，以及可配对的初态、交互、程序、技能访问和成本记录 |

单技能和组合技能都可能出现首次提炼、原样复用、引用改写、组合与合并，使用同一记录方式。**不得为确认某条技能再做一次仿真、单独消融、额外回放或请求模型判分。** 保留算法本身已有的诊断、验证和留出测试。Ours 本次只涉及共享 Fix 兼容性校验和 Frozen 导入执行，不改 A1–A5、工具筛选或学习过程，不强制重跑 Ours。

## 2. 操作者最终只用这一组命令

新增 `scripts/aspire/skill_series.sh` 和对应的 Python 入口。Shell 采用 `scripts/benchmark.sh` 相同的项目根目录和 Python 选择逻辑。Python 只编排路径、绑定、校验和导出，实际运行复用 `scripts/benchmark.py` 的配置解析、服务预检、锁、GPU、MPS 和退出清理。每个命令只运行指定单元，正常结束自动核验并封存产物，不自动启动下一组。

以下是**实现后的命令约定**。在 `My_Project/` 下执行，`ROOT` 指向本轮全新的输出根。首轮按下面的顺序逐行启动。换终端后重新设置同一个 `ROOT`。

```bash
export ROOT=/data-training/lyt/outputs/roboskill_aspire_r01
bash scripts/aspire/skill_series.sh preflight --root "$ROOT"
bash scripts/aspire/skill_series.sh single --root "$ROOT"
bash scripts/aspire/skill_series.sh combo --root "$ROOT"
bash scripts/aspire/skill_series.sh frozen-none --root "$ROOT"
bash scripts/aspire/skill_series.sh frozen-aspire --root "$ROOT"
```

Ours 已有合格的组合实验时，再执行下列命令。`OURS_COMBO_RUN` 由操作者设为含 `ours/` 的真实运行根目录，脚本不得猜测“最新一次”或挑最高分的目录。

```bash
bash scripts/aspire/skill_series.sh frozen-ours --root "$ROOT" --ours-source "${OURS_COMBO_RUN:?请设置已有的组合实验根目录}"
bash scripts/aspire/skill_series.sh audit --root "$ROOT" --scope all
```

```bash
# 运维命令示例，按需单独执行
bash scripts/aspire/skill_series.sh status --root "$ROOT"
bash scripts/aspire/skill_series.sh combo --root "$ROOT" --resume
bash scripts/aspire/skill_series.sh audit --root "$ROOT" --scope aspire
```

- `preflight` 生成 `series.json`、`preflight.json` 和实际启动参数清单。一次核验三套任务、模型、地图目录、依赖和全部代码路径，包括三个 Frozen 条件。用临时样例走通尚未产生的 S、C 和 Ours 快照，真实输入显示 `pending_source`。不伪造正式产物，不要求实验前已有未来库。各单元启动时再次检查真实输入、当前服务及资源。预检不得占用正式子目录。
- `single` 与 `combo` 分别完整执行原生 `fix,evo`，不要求操作者拆开启动。`combo` 自动检查并继承本轮 S。`frozen-aspire` 自动打包本轮 C。`frozen-ours` 按指定来源自动打包，首次绑定后恢复只能使用同一快照。打包、审计和恢复不产生额外模型请求。
- `status` 逐组显示已完成、待运行、超时、基础设施失败、缺失证据、最后封存库和下一条可执行命令。`audit --scope aspire` 检查两套 ASPIRE 和 none/aspire 两组 Frozen，`all` 另含 ours。Ours 尚无源库不阻断前四组。重复启动非空目录必须显式 `--resume`，已完成单元只校验。
- 退出码区分正常完成、上游未就绪和数据不完整。操作者无需手改 YAML、移动库文件、替换符号链接或手动拼接历史实验。

## 3. 固定协议与启动入口

| 使用的现有配置，均在 `configs/benchmark/` | 必须核对的运行协议 |
|---|---|
| `aspire24_single_skill_deepseek_v4_1_flash_20261110.yaml` | `single_skill_tasks.yaml`，24 项，默认 4 个任务槽，每题 4 workers |
| `aspire10_combo_deepseek_v4_1_flash_20261112.yaml` | `combo_tasks.yaml`，10 项，默认 3 个任务槽，每题 4 workers |
| `frozen_eval.yaml` | `frozen_tasks.yaml`，30 项，`evaluation_only: true`，读取现有 `capx_protocol()` |

两套 ASPIRE 各题 development 1–12、validation 13–24、evaluation 25–48。Frozen 只允许 evaluation 25–48。按 YAML 中的真实任务 ID 和清单校验覆盖范围、分区、顺序及唯一性。禁止缺题后缩小清单。沿用单技能 300 秒、组合 600 秒的原生程序执行限制和模型配置中的时间策略。训练期任务清单的 `evaluation` 对应程序留出测试，须与 Frozen 未见任务分开标识。

本轮默认沿用上述三个预设共同指定的 `codex_deepseek`，目前解析为 `codex_cli / deepseek-flash`。`default.yaml` 的模型为 `harness_qwen`，只从它读取共用 CaP-X 协议，不能顺手换模型。核对实际 CLI、模型名、请求参数、上下文、超时及环境变量覆盖。单技能、组合和 Frozen 预设的端口、地图及 GPU 分配并不完全相同。分别检查对应配置，服务记录版本和路由，密钥不落盘。预检区分静态配置错误与当前机器尚未部署的服务，不能为了通过检查偷偷改端口、卡号或模型。正式单元只要求本次将用的服务在线。

**新增参数与约束**　修改 `scripts/benchmark.py`、`robolab/benchmark/unified.py` 及相关 plan/check/run/resume 分支。建议将下列参数解析成同一份正式实验配置，先校验再计算 `config_sha256`。不影响未开启本协议的旧命令。

| 参数 | 约束 |
|---|---|
| `--series-manifest PATH` | 绑定实验清单及协议版本。由上面的脚本传入，正式单元不得静默降级到旧模式 |
| `--evo-skill-library DIR` | 仅用于 ASPIRE 的 Evo 起点。组合必传 `$ROOT/single/aspire/skill-library/frozen`，单技能不传。正式运行禁止同时使用原 `--skill-library` 或 YAML `initial_skills` |
| `--frozen-condition` | 取值为 `none`、`aspire` 或 `ours`，仅搭配 `--architecture capx` 和正式 Frozen 清单。三个条件用同一执行路径 |
| `--frozen-bundle DIR` | none 禁传，另两组必传。校验类型、内容、接口与来源，拒绝错库、回写目录或缺失时退成空库 |

`series.json` 固定组别、任务顺序、种子、采集协议版本、模型、预算、公共 API、调度、提示模板和评测源码摘要。另存每题指令、任务实现、实际场景及依赖资产清单、seed 清单与具体 seed 记录、判定规则、工具说明、导航地图版本的摘要。优先使用项目已有资产清单，补齐 `task_assets` 仅含任务和种子文件时遗漏的场景身份。新模块、脚本、适配器、提示词都应纳入源码指纹。未来库的实值登记在各自不可变绑定文件，不改写已完成单元的清单。

重复预检只做比对。跨单元或断点恢复时，结果相关配置变化必须明确报错。机器路径、物理卡号等部署差异单独记录，保持逻辑槽数和协议不变。后续新增的纯离线画图和评分文件不应改变实验指纹。

## 4. 修正 ASPIRE 的初始化、交接与恢复

**已复现的风险。** 当前 `independent_fix` 关闭了 Fix 入库，但传入的初始库仍可被 Fix 读取。普通入口用 `--skill-library S` 会让组合 Fix 读取 S。`AspireFixContinuation` 会先把导入 Fix 的技能复制进 `working`，父类看到目录已存在就跳过另一个初始库，Evo 可能仍读空库。两条路径必须共用以下准备逻辑。

### 4.1 Fix 与 Evo 各自绑定输入

改 `robolab/benchmark/aspire.py` 的 `AspireCampaign.__init__ / run / workspace / _task_library / refresh_inputs`、`robolab/benchmark/aspire_workspace.py`、`robolab/benchmark/fix_import.py` 及 `scripts/aspire/run_fix_continuation.py`。

1. 从 `policies/ASPIRE/aspire/sim/.claude/lift2/skills/` 校验并封存模板 B。当前共 8 份仅标题文件，记录相对路径及逐文件哈希。保留公共接口与既有格式说明，禁止从旧实验复制经验、工作区、会话或代码。模板文件不算新技能。
2. 单技能和组合技能分别在新目录启动。所有 Fix 显式绑定 B，校验每题 `actors/fix/turn_001/input-manifest.json` 实际哈希。Fix 不晋升。即使组合配置已登记 S，Fix 的可读目录、工具返回、临时文件和输入中也不能出现 S 的内容。
3. 复用 `run()` 中全任务 Fix 完成检查。在它通过后、创建任何 Evo worker 和工作区之前，调用同一个 `ensure_evo_origin()`。在锁内一次性绑定单技能的 B 或组合的 S。导入路径同样执行。写 `aspire/skill-library/evo-origin.json`，包含来源运行、源文件清单、源条目索引、预期及实际版本、起始发布序号。先校验临时副本，再原子切换可写副本与只读发布指针。S 始终只读。
4. 恢复时，已绑定则校验起点、当前发布链、未完成晋升和首轮快照。不得重新用 B 或 S 覆盖 `working`。存在半完成切换时依据事务记录恢复，出现无法解释的差异就报错。尤其检查 `__init__` 与 `run()` 开头现有的自动 publish，避免在恢复前发布错误库。
5. 所有任务保留 `development/fix_code.py`、`fix-development.json`、实际 `.context.json` 和依赖源码，生成逐题 Fix 清单。沿用当前最终 Fix 的选择逻辑。用 `policies/ours/tool_pool/manifest.py` 的 `_selected_fix_program / frozen_fix` 只读检查可导入性，后续 Ours 的 `--ours-fix-source` 可指向对应 `single` 或 `combo` 原生根目录。只共享同题 Fix 及其依赖，不共享 ASPIRE 经验。
6. 兼容独立 Fix 续跑。限制正式来源为同协议、模板相符、任务与种子一致的完整 Fix，`completed_fix_selection` 不能静默跳题。保留原生 Fix 根和依赖来源，导入记录不得冒充原生结果。已有续跑入口的开发基线重放不加入推荐主流程。修正组合 YAML 注释、`docs/benchmark/BENCHMARK_WORKFLOW.md` 和仍提示用旧参数传库的示例。

### 4.2 保留当前搜索和验证方式

不改 Fix 两轮修订、Evo 每代目标 8 个候选、最多 5 代、全开发初态成功早停、超时回退和原有父代选择。保留按空闲槽领取任务、同一任务锁定首次输入、Coordinator 串行发布的行为。原始记录要能区分以下情况。

- 首代 `candidate_A` 实际由控制器替换为冻结 Fix。存提交版与实评版身份、原角色、代次、开发排名、后续定稿来源、`selected_code_is_fix` 和依赖摘要。区分已交付、部分交付、因早停跳过、实际执行和程序出错。不要为跳过的候选补 12 次评测。
- 顺序固定为开发选定程序 → `final_diagnosis` → 开发经验晋升 → 双提交验证 → 赢家留出。晋升只读取开发证据。现有验证后的 `findings.md` 只作报告，不回写技能库，不传给下一任务。验证和留出结果不得改变已发布的条目或对应的来源声明。
- 复用 `robolab/benchmark/evaluation_selection.py`。Fix 与 Evo 各自保存 12 个验证结果，按整题成功率、平均进度、完全相同时选 Evo 的顺序确定赢家。仅赢家执行 24 个留出初态。保留 `evo/selection.json` 和任务根 `selection.json` 的不同含义。两种标签对应相同程序和依赖时保留两套原始行并标注相同身份，不能拼成 24 个不同验证初态。
- S 和 C 使用现有 `freeze_snapshot`，保存 `aspire/skill-library/frozen/` 和同级 `snapshot-manifest.json`。另外封存条目位置与版本索引。跨运行按规范化相对路径和逐文件 SHA-256 核对。`frozen_tree_sha256` 和 `library_sha256` 算法不同，不能直接判等。C 来自 S 的完整后续发布链，保留修订、删除和未改变项，不把 S 再拼接一遍。

## 5. 实验当时必须留下的证据

新增 Host 侧记录模块，例如 `robolab/benchmark/skill_evidence.py`。每个运行根下设 `private_evidence/`，由评测器写入，不挂到 Actor、Coordinator、策略解释器或技能库。原始产物继续保留，能以相对路径和内容摘要引用的，避免复制视频和大数组。结构化文件统一带 `schema_version、series_id、run_id、suite、task_id`。并发采用每事件单文件或单写者队列，原子提交，索引可以从独立记录重建。

| 未来想分析的问题 | 现在必须保存的原始数据 | 建议位置，相对 `private_evidence/` |
|---|---|---|
| 开始做题时，哪些经验已可用 | 任务角色、首次绑定时刻、逻辑槽、发布序号、可见来源任务、快照和条目版本 | `bindings/<task>/<role>.json` |
| 哪些经验得到阅读或引用，即使最后没有入库改动 | 读操作、实际返回范围、输入快照、引用声明、使用的候选及代码位置 | `references/<task>/` |
| 哪条经验发生了变化 | 每次晋升的原始返回、补丁引用、条目新旧位置、父版本候选、开发出处 | `promotions/<promotion_id>/skill-changes.json` |
| 实际运行了哪个程序、哪段代码 | 原文、执行文本、依赖、位置映射、各试次命中位置与 API 事件 | `programs/<program_id>/`、`trials/<trial_id>/<attempt_id>/` |
| 使用发生在哪个初态，结果和代价怎样 | 真实结果、进度、终止原因、动作与模型请求时序、用量和完整性 | 各试次目录及 `requests/`，索引关联原生文件 |

### 5.1 任务绑定与文档入库

在 `aspire.py` 的 `workspace / promote` 和 `policies/ASPIRE/aspire/sim/scripts/lift2/record_skill_promotion.py` 接入记录。沿用 `aspire/promotions/lift2/skill_promotions/<id>/` 内的 `before/、begin.json、changes.patch、record.json` 和既有账本。保留每次发布后的不可变全文，确保清理运行目录后仍能还原。

**首轮绑定、合并前、合并后要分别存。** 首轮绑定与读取发布序号在同一把锁内完成，再与 `turn_001/input-manifest.json` 对账。每次发布都有唯一事件键 `(run_id, promotion_id)`，无变更也保留序号和原因。组合起点引用 S 的发布历史，不能仅靠本次序号推断可见范围。

例如 T05、T06 同时从 B 启动，T05 先发布，随后 Coordinator 把 T06 的发现合入该条。保存 T06 的输入 B、合并前的 T05 版本和合并结果。不能自动记成 T06 在编程时参考过 T05。原条目被原样复用且本题无晋升改动时，也要有独立引用与执行记录。

**只给已有两次输出增加短小的来源说明。** 不增加模型轮次，不要求模型给自己打分或维护版本号。

- `policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/prompts/iterate.md` 只调整末次 `final_diagnosis`。在现有 `outputs/development-findings.md` 末尾加结构块。逐项写本次发现或参考过的历史小节、来源候选或定稿、文件与可定位的原始语句、发生改写时的关键新语句、开发 seed。允许空数组和未知。原样使用也可记录，不能只列计划入库的条目。保留原始文件和 `actor-summary.json`。
- `policies/ASPIRE/aspire/sim/.claude/lift2/skill-promotion.md` 保留原有自由 Markdown、表格与代码片段。Coordinator 在同一次 `payload.result` 附上每处修改的新旧文档定位和发现编号，原解释继续保留。只允许其编辑 `working/`。Host 在 `finish_promotion` 前保存原始返回，核对实际补丁后落私有记录。保留 `TaskActor.request_policy` 权限，不让模型在技能文档中写追踪字段。
- Host 按真实小节或独立表格行定位条目，存相对路径、标题链、原文片段、内容哈希、行区间和同名出现序号。稳定 `skill_id` 表示一项经验，`version_id` 表示具体版本，已确认的修订沿用身份，改名和移动保留映射。父项允许多个。补丁中未被声明的变化仍保存为待核对片段。无法唯一匹配就存原文、候选定位和 `unresolved`，不得凭相似性编造父项，也不因此多调模型或丢弃真实文档。
- 区分 `actor_references`、`coordinator_merge_sources`、`runtime_dependencies`。模型自报、可见、实际返回、源码命中分别存放。仅发生文字整理、无更新、合并、删除等事实可以登记，是否构成实质演化留给后续分析。已确认的身份和未解析片段随 S 一起交接，私有索引不进入工作库。
- `robolab/benchmark/codex_runtime.py` 的 `run_codex_task.tool` 或实际工具返回边界补录读证据。仅对技能目录记录请求路径、可辨认的行或片段、返回摘要、成功、截断及所属 turn。Bash 结果无法还原读取范围时记未知。仅出现文件名不等于读过。沿用现有后端日志，无法采集的字段明确标识，禁止把不支持伪装成零次。

可在两份现有提示末尾约定下列最小 JSON 结构。示例仅说明格式，测试使用虚构数据，正式提示中不放任何机器人解题经验。

```json
{
  "findings": [
    {
      "ref": "f1",
      "candidate": "iter_01/candidate_B",
      "file": "code.py",
      "anchor": "example_action(value)",
      "changed_anchor": "if example_check(value):",
      "prior": [{"file": "example.md", "section": "Example", "quote": "example_check"}],
      "dev_seeds": [2, 5]
    }
  ]
}
```

```json
{
  "changes": [
    {
      "before": ["example.md#Example"],
      "after": ["example.md#Example revised"],
      "refs": ["f1"]
    }
  ]
}
```

上面两个块分别来自 Actor 和 Coordinator。Host 通过快照、候选目录和源文件反查，保存校验状态。即使来源段落已泛化，也应保留原始代码锚点。先固定来源再开始验证，不能看完成功记录再改来源。若某段逻辑仅在未入选的开发候选中出现，保留其开发证据。即使本题最后成功，也不能挂上其他程序的验证或留出结果。

### 5.2 代码执行证据

ASPIRE 经常在代码定稿后才把经验写进文档。以后需要回答的是“这条经验来自的关键操作是否真实执行过”，不能要求当时的程序调用尚未生成的文档。因此需要给程序、实际执行位置和回合结果建立可核对的对应关系。

| 修改位置 | 落地要求 |
|---|---|
| `robolab/benchmark/aspire_execution.py` 的 `freeze / TrialExecutor._run / evaluate` | 为正式交付和实际执行分别登记主程序摘要、依赖清单与内容、上下文、候选、代次及来源。沿用 `manifest.json`、`trial-result.json`、`iter_summary.json` 和 attempts。标明最终采用哪个 attempt |
| `policies/aspire_family/evaluate.py`、`persistent_evaluate.py`、`policies/ASPIRE/aspire/sim/cap/envs/trial.py` 与 `cap/utils/launch_utils.py` | 将每个 job 的唯一身份传到真实执行处，常驻 worker 换题或换 seed 必须清空记录器。保留原始程序摘要及提取代码围栏、去空白后的实际文本摘要和行号映射 |
| `robolab/benchmark/policy_execution.py` 的 `PublicPolicyExecutionMixin / PolicyProcess.execute` 及子进程的 `proxy / exec` | 在隔离进程内只跟踪提交代码及其自带模块。给代码块稳定的虚拟文件名，保存去重的执行行和分支跳转、API 调用点及其来源。只在本协议开启。每次调用随现有消息携带增量，结束或异常补尾，Host 持久化 |
| `robolab/benchmark/aspire_workspace.py` 的 `publish_development_evidence` 与工作区只读绑定 | 公开证据使用允许清单。私有字段、程序命中记录、未公开的判定与跨任务统计均不可进入 Actor 可读工作区或公开 trace |

覆盖正常 Fix/Evo 开发执行、两份验证、赢家留出、Frozen 每个实际执行的代码块。已有诊断回放和场景探测单独标记，不混作正常候选。可用限定文件的 Python 行跟踪或等价低开销方案，按块和模块去重，避免对 Isaac、NumPy 和第三方库逐行写日志。不要通过额外机器人查询获取证据。

- `program_id` 由实际源码和本地依赖相对路径、内容摘要共同确定。不同运行位置的相同内容可识别，依赖不同则不可混同。`trial_id` 还要含任务、角色、细分阶段、代次或诊断编号、候选、seed 和条件。同一试次重试另分 `attempt_id`。Frozen 每轮增设 `block_id`，跨轮调用先前定义的函数保留定义块和本次调用块。
- 每次试次写 `execution-hits.json` 和按序的 `calls.jsonl`。记录命中文件及执行行集合（按连续区间压缩）、分支边、调用位置、公共 API 名称、调用序号、父调用、参数摘要、返回或异常、起止时间、相关动作及观测引用。区分环境调用、读库和工具封装，嵌套的真实机器人调用只记一次。定义行、打印、未进入的恢复分支可以从原始记录辨别。此处不推断因果。
- 宿主可能在最后一次 API 返回后发现任务完成，直接关闭子进程。先接收并落下该次调用的命中，再判断终止。崩溃或超时保存已接收部分，区分 `complete / partial / missing` 和“记录完整但未命中”。不依赖子进程退出时一次性写文件。原始代码与证据写盘失败不能静默继续整批运行。

### 5.3 结果、时间与 token

1. 关联原生结果中的 `task_completed`、`execution_success`、终止原因、超时类型、稳定成功时刻、进度和原生文件。组合与 Frozen 同时保留 `progress.score`、有记录的各子项完成状态、权重和时序、`subtask_progress.json`。整题按原生稳定终态判定，程序无异常、`FINISH` 或进度 100% 均不能代替成功。未提供的值用 null。
2. 沿用 `aspire_reports.usage_report`，保留 Fix、Evo、诊断、Coordinator、报告各自的阶段和调用身份。Frozen 从 `robolab/benchmark/model_completion.py` 的真实请求目录关联 `CAPX_MODEL_ROOT` 下的响应。逐请求登记 `request_id、attempt、role、round、sample_id`、时间、状态、已知输入输出 token、缓存读、推理 token 和完整性。候选、合成、图像差分、重新生成、静默请求重发和取消均留记录。按真实请求去重，不能再加一次汇总值。缓存和推理子项不重复相加，未知用量不得填零。
3. 分别记录试次总墙钟、有效执行、模型请求区间、仿真时间或步数、实际执行代码块数、环境接口调用数、动作次数及读库开销。并行请求有各自耗时，整体延迟按墙钟保存。保留首次成功时间和当时可确定的累计用量，若无法精确定位则保留时间区间及缺失标记。不要为作图改变现有预算或提前终止逻辑。

### 5.4 留给离线分析程序的最小接口

每组封存时生成 `private_evidence/index/` 下的四份 JSONL。只做原始记录关联，不计算能力分数。保留可重建索引的原文件和字段说明。下列各行均带本组身份字段，列表字段允许为空。

| 文件 | 一行对应什么 | 关键关联字段 |
|---|---|---|
| `entries.jsonl` | 一次发布中的一处文档变化，包括待核对项 | `event_id, change_id, skill_id, version_id, before_ref, after_ref, parent_refs, finding_refs, status`。无修改事件留一条 `no_op`，条目标识为空 |
| `sources.jsonl` | 一个发现或历史引用与一个程序位置的联系，允许一对多 | `finding_id, binding_id, prior_refs, program_id, candidate, file_sha256, anchor_lines, changed_lines, match_status, raw_ref`。原样复用不依赖 `change_id` |
| `trials.jsonl` | 一个实际尝试，包括失败与中断 | `trial_id, attempt_id, selected_attempt, phase, seed, submission, program_ids, result_ref, hits_ref, calls_ref, evidence_status`。Frozen 另带 `pair_id, condition, bundle_sha256` |
| `requests.jsonl` | 一次真实推理请求或原生可核验的最细粒度记录 | `request_id, role, turn, sample_id, attempt, trial_id, raw_ref, usage_status, granularity`。开发请求可产出多个候选，保留任务和交付物引用，无对应单个试次时不重复摊到每个 seed |

例如审计一条 T25 修订时，先用 `prior_refs` 找到 T25 开始时可见的单技能版本，再由 `finding_id` 取得本次程序和改动位置。只连接同任务、同提交和程序身份一致的验证试次，逐个初态可读取改动是否命中、整题是否成功和当时的进度。若留出赢家是另一个程序，应能明确查出该修订没有对应的留出记录。整个查询不需要再启动仿真。

## 6. Frozen 的三组统一执行

### 6.1 沿用现有连续执行循环

`robolab/benchmark/aspire.py` 的 `AspireTransfer` 每题只写一次程序再跑全部种子，保留其旧零样本用途。正式 Frozen 三组都走下表同一条 CaP-X 路径，不让 ASPIRE 自己跑 Evo，不让 Ours 在测试时再启动工具优化，也不拿历史 CaP-X 成绩充当本轮无库条件。

| 现有代码 | 本次修改 |
|---|---|
| `scripts/benchmark.py::run_capx`、`scripts/capx/run_capx_qwen_pilot_parallel.py::_run_job` | 按 seed 传递条件、只读包引用和预期摘要，子进程校验真实加载值并回执。使用独立 job 环境，避免并发篡改全局变量 |
| `policies/capx_family/evaluate_lift2.py`、`policies/cap-x/capx/integrations/lift2/control.py` | 在 `Lift2ToolPoolApi.combined_doc / functions` 或等价的受限绑定处添加只读技能接口。公共 API 的定义、说明、权限和原生校验保持一致。技能扩展单独算摘要 |
| `policies/cap-x/capx/envs/bounded_trial.py`、同目录 `trial.py` 和 `tasks/lift2/lift2_behavior.py` | 保留单次 reset、反馈修订、同一解释器与物理状态。记录轮次、可见技能上下文、实际执行代码、异常和结束原因。复用 `PublicPolicyExecutionMixin` |
| `policies/cap-x/capx/llm/client.py`、`robolab/benchmark/model_completion.py` | 将请求身份贯穿并行候选、合成、反馈和重发。保留现有 system/user 两消息约定、原图像输入和独立请求会话，不为读库开放模型的任意文件访问 |

**同一个回合**只在开始 reset 一次。按当前配置共享 1,800 秒总预算、最多 10 轮、1 次物理试次、9 候选、合成及图像差分，200 秒是请求无进展超时。沿用 `capx_protocol()`，不另叠加 `final_task: 900` 或为每轮重新计时。九个候选只参与生成与合成，不能执行九次物理试验。保留第一次操作产生的状态，后续代码能用先前的变量和函数。不要调用每次 step 后都关闭解释器的 ASPIRE 单程序环境。

**不同回合**即便同题也重新建立模型上下文、策略解释器、临时目录、工具进程和环境初态。仅复用不可变技能包与已有静态资源。禁止携带上一 seed 的程序、对话、缓存检索结果或调试材料。相同题目和 seed 的三组独立启动，不共享已执行过的场景。读取英文任务指令、公共接口和允许的观测，禁止开放 task 文件、隐藏判定条件、目标坐标、子项分数、评测器内部对象和旧轨迹。

### 6.2 把两种库变成可用的只读输入

新增 `robolab/benchmark/frozen_bundle.py` 和 `frozen_skills.py`，或项目内等价模块。每种库导出公开索引、允许读取的内容、必要实现和私有来源清单。包内记录格式版本、输入和输出摘要、条目数量、导出规则、依赖清单和排除原因。只按封存时已知的事实导出，不能根据验证、留出或 Frozen 成绩筛选条目。

**ASPIRE。** 从 C 的 `frozen/` 和 `snapshot-manifest.json` 读取最终有效的 Markdown。按小节和独立查表行建立索引，保留标题层级、触发条件、方法、代码片段、必要上下文和原始出处引用。纯模板不列为经验。来源不明确但真实存在的内容可按原文档区块提供，标为未解析，不能丢弃。对模型只展示可交付经验，不附加开发程序目录、运行路径、旧成绩、隐藏标签和追踪批注。保留原文与展示内容的私有映射。允许模型据此直接编写、改写代码，不把文档强制变成可执行函数。

**Ours。** 从 `<ours-run>/ours/library/campaign.json` 和最后实际完成的 `batches/batch_NN/merge.json` 读取 `after` 快照。校验全部批次、分支、合并链、完成状态、快照协议和内容身份，确认该组合库的单技能来源。核对双方共享 Fix 及依赖、任务版本和获取模型。对来源不同但协议兼容的历史库明确标注 `acquisition_mismatch`，可用同一 Frozen 执行器测整库，不得标为共享同一 Fix 的全程对照。工具协议不兼容或无法核验来源时单独报告。没有这套库不影响 ASPIRE 两组对照。

- 以快照中 `locked=False` 的活跃工具为公开根，读取快照中的最终 card。按 `policies/ours/tool_pool/dependency_core.py::dependency_closure` 追踪 `public_dependencies`，核验 `identity(implementation) == version`，包括仍被依赖的旧版本。组合目录缺失时只从有明确来源的上游库查找同一版本。错哈希、循环或缺依赖应阻止该包运行。已撤下的依赖只允许嵌套调用。锁定的公共 API 不计为新技能。
- 参考同目录 `builder.py、runtime_public.py、monitor.py`。打包 `tool_<version>.py`、`prepare_<version>.py`、I/O 契约、别名、必要的 runtime、public API、codec 和 validation。按当前任务 `read_literal_agent_tools` 及传递依赖校验可用性，不能借工具绕开公共接口限制。排除不适用的根需留下原因。禁止整体导入旧策略、checker、critic、回放数据或评测统计。
- 实现只读执行桥，在受限进程内复用 `Runtime / Scope / dispatch` 等价行为，用本回合的公开观测和合法接口，支持显式输入及 `context_preparer`，处理嵌套调用、异常和公共动作。按允许的根重建 `required_tool_sites`，不让生成代码直接访问宿主或任意导入。工具事件连回相应代码块、公开动作、实际版本和父调用。不能只展示工具名却无法调用。

### 6.3 统一提供经验，分开记录阅读和调用

以下为本次**建议实现的默认接入策略**，不属于仓库现成功能。目标是让两种经验在首次生成时就能被看到，避免一组被迫先用一整轮翻文件。把策略写入版本化配置，三组共同锁定，不按任务或成绩调参。

1. 两个有库组都从同一入口生成只读视图。条目有稳定引用、标题、简短用途和正文。ASPIRE 正文为原经验与片段，Ours 正文为最终工具卡、调用方式及输入约束。使用原有内容，不调用模型另写摘要。无库组只使用相同基础提示、公共接口和空视图。
2. 一个可复现的默认值是每次代码提示最多追加 8,192 个 Unicode 字符的经验内容。按公开英文指令与条目标题、用途的去重英文词交集数降序，平分按稳定引用排序。放得下就展示全部，放不下按完整条目装入，超长条目给标题和读取入口。该上限是可配置的展示策略，实际推理成本按原生 token 记录。不要裁掉任务、公共 API、前轮反馈或强行给空库填充内容。
3. 两个有库组均可在控制代码中通过 `list_skills` 和 `read_skill` 分页查到当前允许的完整内容。Ours 的可执行条目另支持 `call_skill`。接口名与公共 API 冲突时拒绝启动。只接受索引中的引用，不接受任意路径。选择不用库时允许直接写代码。模型侧没有额外的规划轮次。检索在试次预算内进行，调用与展示都计时。
4. 对首次生成、后续修改、并行候选与合成的实际请求检查经验视图，避免只修改首次 `obs` 的副本，避免同一请求重复拼接。纯视觉差分不注入技能。保存 `shown / read / invoked / returned / raised` 的独立事件、内容摘要和对应程序。ASPIRE 阅读后是否实际采用由后续源码与命中分析判断。整组都没读库时也要能证明包加载和提示注入是否正常。空库、合法但无适用条目、加载失败三者分开。

## 7. 配对、恢复与封存

### 7.1 每次实验目录都能独立核验

| 路径，相对 `$ROOT` | 内容 |
|---|---|
| `series.json`、`preflight.json` | 预登记清单、输入摘要、版本与预检结果 |
| `single/`、`combo/` | 各自 `resolved.json`、`aspire/`、`private_evidence/`、`seal.json` |
| `bundles/aspire/`、`bundles/ours/` | 最终只读包和索引，私有追溯信息分离保存 |
| `frozen/<condition>/` | 独立的 `resolved.json`、`capx-state.json`、`capx/`、`private_evidence/` 和 `seal.json` |
| `audit/` | 只读核对报告、原始记录索引、缺项与未决项清单、Frozen 配对键清单。不得调用模型或仿真 |

Frozen 条件目录放在 `capx/` **上层**。保留 `capx/<task>/seed_N/` 的启动记录和 `capx/<task>/<model>/seed_N/benchmark_results.json` 的原生结果。`capx_launch_gate.py` 依赖原层级。保存 `bounded_rounds.json`、进度、请求、代码、动作与计时记录。原生结果的 ASPIRE 路径为 `architectures → 实际架构 → protocols → phase → tasks`，CaP-X 则是顶层 `tasks`。分别读取，再统一键名。不要依靠遍历全部同名文件找结果。

- `pair_id` 用任务、seed、初态内容、英文指令、场景和共同测试协议生成，不含条件、库、时间和输出路径。另存 `condition、bundle_sha256、trial_id、attempt_id`。优先从已有 reset 日志记录实际初态身份和可稳定核对的物理量，避免浮点噪声造成误判。不把隐藏初态交给模型。相同 seed 数字、不同场景或初态不可配对。
- 无库 720 个实例只运行一次。ASPIRE 与无库合计 1,440 个回合，三组齐备共 2,160 个。每个库分别对应同一批 720 个无库实例。包含未使用技能、任务失败与预算耗尽的回合。若旧基线与当前协议、资产或日志不一致，不得混用。
- 每题验证完成、每个 Frozen seed 结束时自动对账。首个完整任务和首个有晋升的任务立即检查字段贯通，发现系统性写入失败就停止派发新工作，保留已完成记录。没有新技能、没有读库、技能出处暂时未解析属于合法情况，不能触发重跑。

### 7.2 恢复规则要在调度器和读缓存处同时生效

1. `scripts/benchmark.py::validate_resume_config` 现有逻辑允许部分源文件、资产变化只留审计。本协议增加严格身份校验，覆盖条件、输入库和证据版本。`TrialExecutor._run` 命中完成缓存时验证本次 attempt 的证据引用及摘要。已有结果缺证据则标记缺失并停止错误封存，能从现存记录确定性重建索引就重建，绝不自动重跑或填零。
2. 晋升保存顺序应允许从任一中断点恢复。保留原始响应、前后版本与补丁，补齐条目私有记录和账本后才向下一个 Actor 公开。恢复路径和正常提交共用同一幂等函数，包含 `completed_record` 直接返回和启动时扫描未完成晋升的分支。同一事件不能重复调用 Coordinator、重复分配身份或重复发布。版本、账本与证据不一致时阻止新绑定。
3. 同时修改 `robolab/benchmark/capx_resume.py::prepare_resume`、`scripts/benchmark.py::run_capx` 的终态判断、`_validate_finished_job` 与状态查询。正式 Frozen 的 `trial_timeout` 在确认为总预算耗尽后是有效终态，记录失败并保留最后进度和成本，即使原生完整文件未来得及生成也需有宿主终态凭据。区分轮内请求超时、程序报错、主动结束、真实成功、预算耗尽和基础设施故障。禁止仅凭返回码 124 推断全部情形。
4. 有成功终态证据但控制器未更新状态时恢复原记录。仅明确的基础设施故障或中断且没有有效终态时允许按既有规则归档并恢复，保留原 attempt、费用和恢复原因。禁止在同一有效试次内重置场景，也禁止重跑真实失败或挑最好的一次。状态不明的单列待核对。缓存和日志必须绑定实际条件、模型、程序、依赖、资产与种子，跨组复用仅允许按配对键引用基线。
5. `seal.json` 最后原子写入，包含任务和 seed 预期/实有集合、终态、证据完整性、快照与索引摘要。只靠进程退出码、`scheduled_complete` 或最高任务编号不得判定整组完成。原始文件和依赖按内容保留，清理临时目录后审计仍应通过。未完成状态不得发布为合格终库。

## 8. 一次性交付验收

新增独立 CPU 回归测试并接入 `scripts/validation/check_benchmark_runtime.py` 或项目现有测试入口。固定假模型、临时文件、模拟环境与小程序，通过实际控制器、打包器、受限策略执行边界、调度和恢复分支。只 mock 外部服务、模型与仿真，不得把待验证逻辑整段替换成自定成功值。**在第一次正式 single 前就要验证完整链路，包括尚无真实技能库时的 Frozen。**

| 用例 | 必须验证的结果 |
|---|---|
| 1. 配置全量解析 | 三套正式清单为 24/10/30，模型和协议解析正确。错误 seed、隐藏旧库路径、任务缺失、错场景、错模型和不合法参数组合被发现 |
| 2. 传库回归 | S 放唯一测试标记。普通和续跑两条入口的组合 Fix 均看不到，组合首个 Evo 均读到。无 S 不能启动组合。后续发布再恢复不回滚，源 S 字节不变 |
| 3. 共享 Fix | 按 Ours 真实导入代码检查 Fix 程序及本地依赖。相同主程序替换依赖时能识别。`skipped_tasks` 非空不能宣称全量 |
| 4. 并发与内容 | 两个任务从同一版本启动并逆序提交。同一文档新增两项、只改其中一项、原样引用但无改动、改名、删除、多来源合并、不可解析条目均可回查。无改动时内容哈希不变、发布事件仍独立 |
| 5. 断点恢复 | 分别在 Evo 起点切换、Coordinator 已返回、record 已写、私有记录落盘、发布指针切换及终态写入前后模拟中断。恢复后无重复调用、错误快照或漏记 |
| 6. 真实命中 | 两条分支调用同名 API、未调用函数、异常恢复、围栏/空行、本地模块、成功后立即关进程、超时及常驻 worker 换 seed。能区分执行分支，最后一次调用不丢，旧 seed 命中不残留 |
| 7. 验证和留出 | 首代替换 A、早停、Fix 回退、同程序双标签、验证平分、Fix 获胜、进度满而未稳定成功。两份验证各 12 条，只有赢家有 24 条留出。开发入库早于验证 |
| 8. Frozen 连续性 | 模拟首轮定义函数并移动物体，第二轮调用原函数、读取移动后的状态。只发生一次 reset。下个 seed 无前轮变量、物体状态或技能写回。首次与多轮实际请求的经验视图可核对 |
| 9. 三组实接 | none 无额外经验，ASPIRE 能读到并改写样例片段，Ours 显式输入、自动准备输入、嵌套依赖都能执行。错库、越权 API、缺依赖、版本篡改、跨库读取失败。检查私有证据和隐藏规则均未暴露 |
| 10. 计费及恢复 | 并行请求、合成、差分、重发、未知 token、正常失败、总超时、基础设施损坏分别处理。恢复不重试有效超时。模拟全部 720 个键，检查漏项、重复、错组、伪配对和两组共用基线 |
| 11. 端到端与开销 | 用小型单技能 → 组合 → 三组 Frozen 样例实际贯通命令、产物和审计。比较开关记录前后的动作、调用数、选择结果、运行时间和磁盘开销。无额外模型调用或仿真回合，不为记录器扩大时间预算 |

**数量复核只做完整性检查。** 两个提交分别验证时，单技能共 576 条验证、576 条留出，组合共 240 条验证、240 条留出。开发记录按实际发生的候选和初态核对，不能硬凑满 5 代。每个 Frozen 条件 720 条有效终态。每条记录都能回到对应程序和实际 attempt。无操作的合法终态可以没有执行块，需注明原因。

### Codex 最终交付

- 一次性交付本地修改、配置、适配器、记录器、自动检查、测试和 `docs/benchmark/ASPIRE_FROZEN_RUNBOOK.md`。更新相互冲突的旧说明。保留旧命令可读性与历史目录兼容性。
- 返回实际修改文件、执行过的测试命令和结果、未验证项、最终可复制的启动及恢复命令。明确真实硬件、地图、模型服务与真实库是否已验证。不得把样例预检写成正式实验已通过。
- 用最后一项自查结束交付。假设接下来再也不改实验代码，只拿封存目录，能否定位任一条经验形成时的源程序、当时可见的父版本、真实执行位置、验证与留出结果，以及任一 Frozen 回合的配对对象、耗时和 token？缺少运行时才能取得的原始证据就继续补齐。需要离线判断的关联保留原始材料与未知状态即可。
