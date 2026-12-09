# Ours de4e92cd：四项问题的最小修复执行规格

日期：2026-12-08。仓库：[yutonglilili/benchmark_new](https://github.com/yutonglilili/benchmark_new)。

**把本文交给项目 Codex 执行。本文是修改规格，运行代码尚未按本文修复。**

基线：[de4e92cd27a7c0894ff264be5c61e527755e3d58](https://github.com/yutonglilili/benchmark_new/commit/de4e92cd27a7c0894ff264be5c61e527755e3d58)（12.8Ours更新3）。所有源码路径相对于仓库 `My_Project/`。实施时先核对当前 HEAD 与工作区；若已有后续修复，按下列行为要求核验，保留正确实现，不按旧行号盲改。

## 0．目标、范围与不变项

本轮一次修完四个已经确认的问题：

| 编号 | 问题 | 修复后的行为 |
|---|---|---|
| A | execution_effect 错走输出检查；未知 checkpoint 被当作 scope 完成 | 声明按 kind/checkpoint 明确校验和分派；没有有效下游消费的执行效果不调用 checker、不记 pass |
| B | 嵌套异常遗留 active 栈，fallback 挂到已结束父调用 | 各调用入口恢复进入前栈前缀；真实结束与未完成调用分别保留；后续动作关系正确 |
| C | 强停时未 close 的 scope 消费关联未封存 | writer 已停止后，封存真实已发生的 uses/operations；仍为未正常完成，不补 close、不取新证据 |
| D | helper 把 operations={} 或空字符串转成 [] | 缺字段补默认；明确提供错误类型立即拒绝；helper 与直接 JSON 的语义一致 |

本轮保持以下设定：

1. 不增加 Agent 阶段、模型会话、阅读打卡、额外报告、自动重试平台、数据库或后台恢复服务。
2. 不改 A12 单会话四指南、0–3 问题分支、冻结问题不可删除、A3/A4/A5 职责及候选数量。
3. 不改程序选优、历史最优、Fix 使用、validation/held-out、任务判定标准、seed 和预算。
4. 不把任务私有成功阈值、评分源码或 Host 参考权限发给 Agent。
5. 保留已有正确的时间窗口：subject 返回早于消费操作开始；checker 不看未来操作；原始执行记录完整保留。
6. 不把缺观测、未执行或未完成调用记为成功，不为使测试通过而删掉严格完整性校验。
7. 不原地迁移旧 wave、旧 monitor、旧收据、冻结 critic 或归档成绩。旧版本按原运行时使用；新版本继续原哈希隔离。
8. 历史 Fix 迁移功能不属于本文。上版条件项 C 与本文编号 C 无关；本文 C 专指未关闭 scope 封存。

“不增加复杂机制”的落实方式：复用现有声明校验、active 栈、calls.consumers、seal、Reader、对象存储与测试入口。允许少量局部纯函数消除重复规则，不创建另一套状态机或协议。

### 0.1 文件范围

| 文件 / 函数 | 修改目的 |
|---|---|
| `policies/ours/tool_pool/delivery.py::critic_config/normalize_critic` | A：共享 kind/checkpoint 契约及缺省行为 |
| `policies/ours/tool_pool/effects.py::checkpoint_views/classify` | A：明确合法分派、正式解释防御，保留既有时间裁剪 |
| `policies/ours/tool_pool/search.py::ProblemSearch.accept_critic`、`self_test.py::run_critic_self_test/check`、`validation.py::a12_static_diagnostics`（后两者同目录） | A：使用现有公开 API 目录验证动作名称；具体接线见 A 节 |
| `policies/ours/tool_pool/builder.py::Builder.build` | A：构建前验证本程序声明使用工具的全部 checker，含空 references |
| `policies/ours/tool_pool/monitor.py::Monitor.bind/invoke/seal` | B、C：栈恢复、真实事件封存投影 |
| `policies/ours/tool_pool/runtime_public.py::dispatch` 内依赖 wrapper | B：已抛出的异常完整报告后原样传播 |
| `policies/ours/tool_pool/ours_critic_api.py::normalize_effect_checkpoint` | D：先检查 operations 类型，再补默认和复制 |
| `policies/ours/tool_pool/authoring.py::event_fixture/reference` | 沿用共享 helper，公开附录同步准确契约 |
| `policies/ours/tool_pool/validation.py::fixture_preflight` | 保持独立校验；不因 helper 修复引入 critic API 依赖 |
| `policies/ours/resident.py`、`policies/ours/tool_pool/rebuffer.py`、`policies/ours/tool_pool/views.py`、`policies/ours/tool_pool/interpretation.py` 及本目录缓存/统计入口 | 以集成验证为主；已有逻辑满足要求则不改实现 |
| `policies/ours/tool_pool/prompts/a12_guides/04_critic_verify.md`、`scripts/ours/tests/` 与 `OURS_IMPLEMENTATION_PLAN_new.md` | 加行为回归，同步唯一规范与实际验收结果 |

不要为了表中出现某个文件就机械地修改它。对不需要变更的集成模块，用下文要求的真实行为测试证明兼容即可。

## A．Effect kind/checkpoint：最小合法契约与完整接线

### A.1 修复对象

`delivery.critic_config()` 目前只检查 checkpoint 是字符串；`normalize_critic()` 对任何 kind 都默认 `subject_output_available`。`effects.checkpoint_views()` 把除 `subject_output_available`、`after_*` 之外的任何字符串都走 scope-close 分支，因此 `consumer_complete` 之类拼写错误可以被当成 `consumer_completed` 执行。`monitor.checkpoints()` 对同样错字则返回空列表，和分类路径含义不一致。必须在共享合同入口拒绝无效声明，不能把它们变成未知物理效果或默认为另一个事件。

### A.2 唯一合法组合

| 原始 kind | 原始 checkpoint | 接受结果 |
|---|---|---|
| 缺省或 `output_quality` | 缺省 | 保持原默认 `subject_output_available` |
| `output_quality` | `subject_output_available` | 接受 |
| `output_quality` | `consumer_completed`、任何 `after_*` | 拒绝：下游执行结果不能命名为独立输出质量 |
| `execution_effect` | `consumer_completed` | 接受 |
| `execution_effect` | `after_<public operation name>` | 合法语法且在已知公开目录中时接受 |
| `execution_effect` | 缺省、`subject_output_available` | 拒绝；必须显式选择实际消费后的检查点 |
| 任意 kind | 空串、首尾空白、`consumer_complete`、`after_`、点号/斜杠路径、非字符串 | 拒绝，不纠错、不 strip、不猜测 |

`after_` 的后缀是 **公开函数 name**，例如 `move`，不是 version/tool_id、生成工具 alias、私有机器人方法、capture ID 或现场已经出现过的调用名。允许全部已授权公开函数，包括用于后验测量的公开读取；不要另造“动作工具”硬编码白名单，也不要因某条 trace 暂未调用它就把声明判成非法。合法但实际未发生的检查点仍是 `unknown`。

保留现有多角色 `subject_roles` 和单角色规则，不用本项修改角色分组、采样、科学 reference 权限或 checker 结论。

### A.3 一处共享纯函数

在已经同时发布为 `ours_delivery.py` 的 `policies/ours/tool_pool/delivery.py` 增加：

```python
_MISSING_CHECKPOINT = object()

def effect_checkpoint(kind, checkpoint=_MISSING_CHECKPOINT, *, public_operations=None):
    """Return the canonical declared checkpoint or raise ValueError.

    public_operations=None means no complete operation catalog was supplied.
    An empty collection is a supplied complete catalog with zero operations.
    """
```

函数只依赖本模块已有的 `re` 与 Python 内置类型，不读取文件、不 import 仿真环境、不访问全局工具池、不扫描仓库。

执行规则：

1. kind 只能为 `output_quality`、`execution_effect`。Agent critic 的 kind 缺省由调用方传 `output_quality`；None 也必须拒绝，不能提供绕过配对检查的弱模式。
2. 缺省 checkpoint 只有 output_quality 可以返回 `subject_output_available`。显式 null 不等于缺省，必须拒绝。
3. 名称只允许两个固定字面值或正则 `after_[A-Za-z_][A-Za-z0-9_]*` 的完整匹配。
4. 按 A.2 检查 kind/checkpoint 配对。
5. 对 `after_...`，如果 public_operations 不是 None，后缀必须精确属于该集合。集合是调用方提供的完整已授权目录，不能使用从当前 trace 推断的子集。
6. 返回原有效 checkpoint 文本。函数只报告非法 kind/checkpoint 值及违反的规则，它并不知道 effects 列表序号。由 `critic_config()` 在 `enumerate(effects)` 的逐条检查处捕获 ValueError 并补上 `effects[<index>]`、可用的 effect name 和字段上下文后重新抛出。沿用现有诊断格式：`a12_static_diagnostics.attempt()` 已记录 `file="critic.json"` 和异常 message，但这里当前 `json_pointer` 默认为空；不要把消息中的字段位置宣称为现有结构化 JSON pointer。本项直接把明确位置写入错误消息即可，不新增错误类型或位置框架。

不存在第二套宽松运行时语法。`consumer_complete` 必须在本函数被拒绝。不要引入别名表、自动迁移、checkpoint 注册器或新的 schema 服务。

### A.4 critic 配置与所有 normalization 调用

扩充两个既有函数的 keyword-only 可选参数，不破坏现有前三/四个位置参数：

```python
def critic_config(value, *, public_operations=None): ...

def normalize_critic(value, catalog, direction, scene_entity_binding=None,
                     *, public_operations=None): ...
```

`critic_config` 的每个 effect 都调用共享函数做合法组合校验。`normalize_critic` 将参数传下去，并用同一函数取得最终 checkpoint，删除现有对 execution_effect 也套用 output 默认的 `spec.get("checkpoint", "subject_output_available")`。无需原地改写 Agent 草稿，也不能修复/重写旧冻结 JSON。

| 现有入口 | 必须接线 |
|---|---|
| `search.py:275,279` / `ProblemSearch.accept_critic()` | 从已有 `self.s.manifest['public_api']` 取完整 `name` 集合，传给正式 normalization；这是最终冻结前强制精确检查。之前单独 critic_config 可以保留，但不要重新读取/构造另一份 API 目录。 |
| `self_test.py:84` / `check('A12', ...)` | 纯配置基础检查天然获得 kind/checkpoint 语法与配对规则。 |
| `self_test.py:233,255` / `run_critic_self_test()` | 在现有 stage_context 下通过已发行 `formal_tools_file` 读取现有字典目录，取 `entry.get('locked') is True` 条目的 `entry['name']`，形成完整集合，只读一次，传给 static diagnostics 和后续 normalization。路径仍使用现有受约束输入解析；已声明目录缺失、不是对象、条目不是对象或公共条目 name 缺失/非法属于固定材料错误，不静默降级成 None。 |
| `validation.py:366,401` / `a12_static_diagnostics()` | 增加可选 keyword `public_operations=None` 并传给 normalize_critic。函数本身仍不发现/读取其他目录。既有 standalone 用法不提供目录时仅做语法和 kind 配对，明确不是最终授权名校验。 |
| `case_data.py:123` / `load_prepared_case()` | 继续调用共享 normalization，至少获得语法与配对校验。此函数主要加载单 case 的 reference，可保持 public_operations=None；不要为了每次 case 加载重复读一遍完整工具目录。若调用方已经持有完整名称集合才可显式传递，但本修复不要求为此扩张 case API。 |
| `authoring.reference()` 提示的 `normalize_critic(config, profiles, primary_Q)` | 保持可用：这是无需 task 目录的纯格式工具，不需要导入 Host manifest。提示清楚：已知目录时可传 public_operations；正式自测与冻结另做精确公开名称校验。 |

`formal_tools` 的结构是以版本/tool_id 为 key 的字典，不是 list。`manifest.public_tool_catalog()` 在每个公开条目中保存 `name=spec.public_name`；`Pool.__init__()` 仅增加 `locked=True`，`TaskServices.offered_tools()` 按 task manifest public_api 过滤，`describe()` 原样发行这些 locked 条目。因此名称取 value['name']，不能取字典 key。不得用 target.context_operations 替代该目录，后者只是本问题准备输入的操作集合，不是完整公开动作允许集合。

### A.5 冻结工具、真实分类与缓存入口不得各自解释

#### A.5.1 Builder 与 classify

`builder.py:149–154` 目前从 offered checker 生成 capture_requirements，但 registry.sites 会包含全部可用 aliases，不能在这里无条件校验整个 offered/Pool。在 Builder 已读出 `tool_requirements.json` 并完成提交格式检查后，复用现有 `tool_requirements(json.loads(files['tool_requirements.json']), aliases)` 得到本程序显式声明会调用的版本集合（即稍后 seal 固定的 required_tool_sites）。只对这个集合中 `offered[version]['checkers']` 的每个 checker 调用共享函数；public_operations 使用 **`registry['api'].values()`**。不改变既有 registry、依赖装配或 required_tool_sites 内容，不因未声明使用的 Pool 工具存在旧/坏 checker 而阻断本程序。

这样实际声明使用的坏 checker 在 A4 构建、物理执行前失败。对这些工具，无 references 的 checker 也必须验证，不能只遍历最终 capture_requirements，否则空 references 的拼错 checkpoint 会漏过。坏声明错误消息包含对应 version/checker_id，正常抛出到已有候选拒绝路径。

`effects.classify()` 读取已冻结 epoch 后，对待解释的 checker 使用同一函数，公开名称使用 bundle registry.api.values()。这是 Host 封存合同的完整性检查，失败应抛明确错误，不产出 tool-fail/unknown，不调用 checker，不解析 reference。不要给 registry.api 缺失补一个空字典以继续运行；正常 Builder 固定含该字段，纯测试夹具相应写全。

`checkpoint_views()` 在分支前调用同一函数做 kind/名称语法验证，避免直接 CPU/内部调用绕过；已由 classify 提供完整目录时不必在逐个窗口重新读取目录。分支写清楚 `subject_output_available` / `consumer_completed` / `after_*`，删除“任何非 after 字符串均视为 consumer_completed”的语义。可以在纯函数入口校验后使用 else，但必须是经过已验证的有限分支。

#### A.5.2 missing_new_capture

`execution.py:228` 的 capture requirement 只有 checkpoint/reference，没有 goal_kind。它是 Builder 从 checker 派生的内部对象，不是另一个 Agent 声明入口；本程序声明使用的版本须先通过 A.5.1 校验，未声明条目不作为实际调用处理。保持 `missing_new_capture(record, manifest)` 参数，不为了本项添加 public_operations、kind=None、额外目录读取或新的 capture schema。

缓存接线只需核实：本程序显式声明使用工具的 requirements 确实由 A.5.1 中已验证的完整 checker 生成，references=[] 的 checker 也不漏过。`previous == current` 的快速返回只说明不需要新增取证，**不能代替后续 classify 对实际调用对应冻结 checker 的合法性校验**。即使通过了缓存快速返回，坏冻结 kind/checkpoint 也必须在 classify 被拒绝，不能产生有效 effect。旧 requirements 保持原字节。

沿用现有分类缓存身份：delivery/effects 源码已进入 interpretation revision，修复后不能命中旧解释产生的 classification；不要为保留命中而删去这层身份或复用旧分类内容。

`monitor.checkpoints()` 的既有 ID 查询接口保留，不承担完整 critic 合同检查；它返回空 ID 不构成接受声明。本节不修改缓存时间窗口选择算法。必须删除的是 effects 中把任意拼错字符串当 scope-close 的兜底，而不是给每一层都增加 API 目录校验。

这条方案不新增名称专用 helper，也不把共享 kind 校验函数扩成 kind=None。

### A.6 fixture、提示词和历史兼容

`authoring.py` 的现有双导入都要补同一个函数：`if __package__` 分支从 `.delivery` 导入 `effect_checkpoint`，else 分支从 `ours_delivery` 导入。`event_fixture()` 通过它校验传入 checker.goal_kind/checkpoint，不做文件发现。不能只修改仓库包导入分支，使发行到 Agent 的独立 helper 缺名字。`fixture_preflight` 仍按 normalized effect_checkers 精确匹配事件 kind/checkpoint；不能仅修改 helper 而让手写 JSON 绕过正式配置校验。共享 validation 继续独立发布，不新增对 simulator、service 或仓库根的依赖。

04 critic 指南与 authoring 格式参考只增加 A.2 这组短规则及“after 后缀来自当前公开工具 name”的解释。不要把规则塞入通用执行记录包，不新增第五指南或报告。

本仓库可读的两份实际归档 critic（drawer_pinch、cup_grasp_plan）均为 output_quality/subject_output_available；现有 CPU 效应测试使用的 execution_effect/after_move、consumer_completed 以及多角色 output_quality 也都保留。`effects` 缺省生成原输出质量 checker 的行为保留。本次不声称检查了未归档的历史全部 epoch。

旧宽松解析器曾接受 output_quality/after_X、execution_effect/subject_output_available，并不意味着这些混搭要作为新的有效协议保留。按原规则运行的历史冻结 epoch/receipt/wave 保持原字节，使用其原 runtime；在新运行中声明使用这种 Pool 合同时明确拒绝，不能自动改 kind、checkpoint 或重写旧分数，也不主动扫描、删除或拒绝未使用的 Pool 工具。delivery/effects 已处于 interpretation revision 输入集合，新合同检查自然隔离旧正式解释。

### A.7 必须通过的回归

1. 纯共享函数矩阵覆盖 A.2 全部合法/非法组合；显式 None、空串、布尔、`consumer_complete`、`after_`、`after_move.typo` 拒绝。
2. 缺省 `{}` 仍生成 output_quality/subject_output_available；execution_effect 缺 checkpoint 拒绝。
3. `after_move` 在目录包含 move 时通过，在已知空目录或只有 move_arm 时拒绝；没有目录的 standalone 格式校验通过，但正式 Host 接受仍拒绝未知名。
4. 目录包含 move，但当前 trace 没有 move：声明合法、效果 unknown，不是配置错误，也不调用 checker。
5. 已有多角色 output_quality 与 execution_effect 时间窗口回归继续通过，不扩充这里的角色选择范围。
6. A12 static diagnostics、自测、正式 accept_critic 对拼写与混搭给相同错误；对现有完整公开目录中不存在的 `after_typo` 在模型自测时即失败，不等到物理执行。
7. Builder 拦截本程序 required_tool_sites 中 references=[] 的坏 checker；同一坏工具仅在 offered/Pool 中但未声明使用时不影响本程序。classify 拦截实际调用对应的坏冻结 checker，reference resolver/checker 调用次数均为零。
8. cache current requirements 与 previous 完全相同时保留快速返回；通过正常 wave/classify 集成入口喂入坏冻结 checker 仍拒绝，不能因物理缓存命中而绕过本次合法合同检查。有效但未发生的 checkpoint 不因其不在 event.operations 中被误判为未知 API。
9. standalone `ours_delivery`、authoring、validation 在只含已发行 helper 的目录中可导入；不需要访问源码根、私有评测标准或 Isaac。
10. 第 N 个 effect 出错时 critic_config 的消息带准确零基序号和非法值；A12 static diagnostics 继续使用原 file/message 结构，不伪称原本已提供 `/effects/N/checkpoint` 的结构化 json_pointer。

测试可放入现有 `test_reference_boundaries.py` / `test_effect_intervals.py` / `test_public_authoring.py` 及缓存回归模块，不新增通用验证框架。全部测试通过后仍只证明合同与调用路径正确，不能宣称 execution_effect 指标已经能代表物理任务完成。

## B．active 栈：只撤销当前 frame 的后缀

修改 `policies/ours/tool_pool/monitor.py::Monitor.bind()` 内 `nested()`，以及 `Monitor.invoke()` 的 `op == 'tool'` 分支。

### B.1 顶层 tool dispatch 保存并恢复进入前的栈

当前 finally 的单次 `self.active.pop()` 错误地假定所有 nested 回调都已配对。worker 中断时可能仍有 child/grandchild，弹一次只删除最内层，已结束的 parent 留在栈里。改成保存进入前的**准确前缀**，在 finally 删除属于本次 frame 的全部后缀。

在 `Monitor` 类中新增一个很小的内部方法 `Monitor._restore_active_frame(self, prefix, frame_id)`，语义固定为：

```python
def _restore_active_frame(self, prefix, frame_id):
    n = len(prefix)
    if tuple(self.active[:n]) != prefix or self.active[n:n+1] != [frame_id]:
        raise RuntimeError('monitor active frame identity mismatch')
    del self.active[n:]
```

这个检查防止拿清理之名掩盖错误嵌套。不能 `self.active.clear()`，不能不验身份就直接替换成备份；两者都会破坏真实外层 frame。

在 `invoke('tool')` 中，保留现有 require_declared、begin、uses 登记、before collect 的顺序；进入 dispatch 前执行：

```python
prefix = tuple(self.active)
self.active.append(ref)
try:
    value = self.dispatch(site, payload['inputs'])
except Exception as exc:
    # 保持原来的真实顶层终态及完成序号，只写一次。
    row.update(status='raised', error=str(exc), finished_seq=self._next_seq())
    raise
finally:
    self._restore_active_frame(prefix, ref)
# 保持原正常 returned/output/after collect 路径。
```

无论 dispatch 正常返回、抛 Exception、抛 BaseException，均恢复栈。没有收到 terminal 回调的 nested child 保持原 `interrupted`、`finished_seq=None`；不能为了使验证通过而给它伪造 raised/returned、完成序号或 output。顶层 BaseException 没有走原 Exception 分支时，也保持原 interrupted 语义。

### B.2 nested enter 的 before collect 失败必须在回调内部立即清理

仅修改顶层 finally 不够：父工具可能在自己的 Python 函数内部捕获 nested enter 的异常，随后继续动作；此时还没到顶层 finally。

`nested('enter', version, payload)` 在追加 child 前保存 `prefix=tuple(self.active)`，并验证存在有效未终结 parent。按原逻辑 begin、登记原 scope 的 uses、push child。只把 before collect 包在下列小范围中：

```python
self.active.append(child_ref)
try:
    self.collect(child_ref, version, row['call_site'], 'before')
except BaseException:
    self._restore_active_frame(prefix, child_ref)
    raise
return child_ref
```

before collect 失败表明这次进入协议未完成，不代表候选子工具函数已经运行并抛错。保留 child 的真实 begun/interrupted 记录和原异常；不改成虚构候选函数 raised，不生成 after capture，不把失败记录从 uses/calls 删除。父工具若捕获异常继续，其公共动作仍归属于真实 active parent。

### B.3 nested return/raise 必须先验 key，后改状态/弹栈

当前回调忽略 `key`、直接 pop，可能结束错误 frame。按以下顺序处理：

1. op 只允许 enter、return、raise。未知 op 明确报 Host 协议错误，不能默认当 raise。
2. return/raise 的 key 必须是已存在的 invocation ID；`len(active) >= 2` 且 `active[-1] == key`。
3. 该行必须是实际 nested 记录（有已登记 parent，且是现有 `dependency.<version>` 调用），其 `parent_invocation` 必须恰等于 `active[-2]`，并指向仍未终结的真实 parent；child 自身也必须仍未写入终态/finished_seq。不能仅因 key 恰在栈顶就允许陌生 parent 的记录结束，不能用 nested 回调结束顶层工具，不能重复结束已完成 child。
4. 以上检查全部通过后，才 pop 这一条、按实际回调写 returned 或 raised、分配唯一 finished_seq，并执行原 payload 编码与 after collect。
5. after collect 失败时 child 已真实结束，栈已恢复 parent；保留其终态和完成序号，原异常继续传播，不二次分配序号、不重新 push child。

错 key、重复 terminal、错层返回、未知 op 一律在修改前失败；不得通过“找到 key 后把中间 frame 都弹掉”修复不合法协议。记录完整性问题仍是错误，不能吞掉后报告工具成功。

### B.4 依赖 wrapper 报告真实 BaseException 后原样重抛

同时修改 `policies/ours/tool_pool/runtime_public.py::dispatch()` 内对依赖模块 `run()` 的既有包装器（基线35–43行）：把这里的 `except Exception as exc` 改为 `except BaseException as exc`，继续调用原 `nested('raise', ref, str(exc))`，然后使用裸 `raise` 原样重抛。

这是覆盖已真实抛出的子工具终态，不是全局异常转换。如果子工具抛 KeyboardInterrupt/SystemExit 而父工具内部 catch BaseException 后继续，Host 必须已收到真实 nested raise 回调、弹出 child；否则父工具的后续动作仍会被挂到未结束 child。没有回调的 kill/worker abrupt exit 仍是 interrupted，不能由顶层 Host 一律补 raised/finished_seq。不要扩大到其他全局 except、重试或替换异常类别。nested enter 仍在这个 try 之前，由 B.2 的 Host 回调负责清理其取证失败。

## C．未关闭 scope：只补现有 consumers，不建立新协议

修改 `monitor.py::Monitor.seal()`。修复范围是：有真实工具 uses 的 scope 已记录输出和公共动作，但 policy 被停止而没能执行 `Runtime.effect` 的 close 回调。已有真实 after_X 不能因没有 close 而丢失。

### C.1 只在序列化副本补关联

保留正常 `invoke('close')` 路径；不要在 seal 调用 close，不要补 collect，不修改原 self.scopes/self.calls 终态。构造用于发布的 calls 副本，每行浅复制call字典并复制consumers列表；不deepcopy大型inputs/output。以 scope 内实际 `event['uses']` 为权威关联，不从时间邻近或 parent 自动推断 subjects。

伪代码：

```python
def append_consumer(consumers, event):
    # 仅用于本次 seal 的副本，稳定保留第一次出现的位置。
    for previous in consumers:
        if previous['checkpoint'] == event['checkpoint']:
            if previous != event:
                raise RuntimeError('conflicting scope event identity')
            return  # 同一 checkpoint 的相同内容不再追加。
    consumers.append(event)

calls = []
for original in self.calls.values():
    row = dict(original, consumers=[])  # 浅复制，不复制大型输入/输出。
    for event in original.get('consumers', []):
        append_consumer(row['consumers'], event)
    calls.append(row)
actual = {row['invocation_id']: row for row in calls}
for scope_id, state in self.scopes.items():
    event = state['event']
    for invocation_id in event['uses']:
        row = actual[invocation_id]  # 不存在是完整性错误，不跳过。
        if row.get('scope') != scope_id:
            raise RuntimeError('scope subject identity mismatch')
        append_consumer(row['consumers'], event)
record = dict(event_order_version=EVENT_ORDER_VERSION, calls=calls)
validate_event_order(record, (s['event'] for s in self.scopes.values()))
# 按原路径写 contexts_index 与 immutable monitor.json。
```

以上局部规则同时处理已有消费者列表中的相同重复条目和本次补入的 event：同一 scope/call 内按 checkpoint 稳定保留第一个完全一致条目，不同内容立即报错。重复 seal 的同一事实必须得到同一 bytes。不能通过每次修改 self.calls.consumers 追加一轮实现封存，也不能把同名但不同内容的 event 后写覆盖前写。这个 helper 仅用于 seal 副本，不扩展成新的事件聚合服务。

### C.2 原终态和证据含义完全保留

| 实际事件 | 封存值 | 可评价范围 |
|---|---|---|
| 正常 close | 原 completed=true、真实 closed_seq | 已合法到达的 after_X；有下游操作时原 consumer_completed |
| 异常 close(false) | 原 completed=false、真实 closed_seq | 已合法到达的 after_X；consumer_completed 不到达 |
| 根本没有 close | 原 completed=false、closed_seq=None | 已完成且有真实 capture 的 after_X；consumer_completed 不到达 |
| 公共动作未返回/无已登记 capture | 原调用状态和现有信息 | 不补 operation、不补 after_X、不制造 reference |
| 工具未返回 | interrupted/raised 等真实状态 | 原 unknown/错误原因，不伪造可用输出 |

不要把 `completed=false` 一律当“未 close”；异常 close 本来就有真实 closed_seq。seal 不增加任何 `_next_seq()`，不采集 scope_end 状态，不把最后一次公共 capture 冒充 scope capture。same-checkpoint reference 仍由原 resolver 校验；原有缺参考继续 unknown。

仅有 public 动作而没有 uses 的 scope 无可归属的 generated output：其公共调用、capture、contexts 已按现有 unscoped/timeline 保存，本次保持即可。不要新增 `scope_events` 根字段或空 subject 的 effect；不声称本次保存了一套所有空 scope 边界数据库。真正要修的是有工具输出时丢失的消费关系，现有字段足够。

### C.3 保持发布、读取与封存边界

- `load_monitor()` 读取发布 calls 中已有 consumers，无需新格式、修复旧档或猜测历史事件。
- `rebuffer.public_trace()` 按工具 scope 和 consumers 构造原 fragments；补入的未关闭 event 自动保留完整 uses/operations。
- `views.direction_trace()` 继续依据相关 subjects 的 consumers 扩展实际调用及 capture；不可在这里丢掉 completed=false/closed_seq=None 的事件。
- `rebuffer.public_monitor()`、全局包、方向包均用现有结构回读。新增行为测试验证，不为凑清单修改已能透传的生产函数。
- effect 投影仍按工具完成早于动作开始以及目标 checkpoint 上界过滤。保留真实 partial event 不是放宽时间边界，不得把未来动作送给较早 checker。

#### C.3.1 封存时机、幂等与失败身份

生产封存必须仍在 `policies/ours/resident.py::PrivilegedResident.run()` 的 writer 停止确认之后：保留 `monitor.close_processes()`、`process_tree_stopped` 检查、原 FactRecorder.finalize 与最后 monitor.seal 的顺序。`Monitor.finish()` 同样先确认所有 writer 停止。不要在 policy 超时回调中提前封存并继续让 writer 写记录。

复用现有 `storage.publish/publish_bytes` 的不可变发布：同一状态、同一 trial_finish 二次 seal 必须字节一致；不同状态、不同 receipt 向已发布路径封存必须明确拒绝，不删文件、不覆盖旧记录。不得靠重置序号、补当前时间或每次新增消费者让二次 seal 变化。

真正 simulator/Host 进程被 kill -9，未执行 finally/seal 时，本修复不保证恢复其内存记录。不要为此新增 WAL 或另一个后台补偿流程。

**保持 receipt、任务终态与缓存判定不变。** 已逐段核对的路径是：

- `resident.py` 的 `execution_complete/evidence_complete/process_tree_stopped/reusable`；
- `robot_job.py::finalized_trial`；
- `native.py::NativeTrials.run` 对 receipt、trial.status 的验真；
- `execution.py::cache_match/earliest_trusted` 的 S/F、trusted_terminal 与 trace 身份条件。

未 close 的 scope 不等于整条试验不能成为科学上有效的失败样本。若原执行协议正常完成并正式给出 F，原 reusable=true 的 F 仍可缓存；若候选自行捕获失败、恢复动作且正式成功，原合法 S 也不因保留 interrupted child 变为 UNKNOWN。相反，原基础设施失败/进程未停/证据不完整/无可信终态仍为 UNKNOWN 或原错误，不能因 monitor.json 现在存在就提升为 reusable 或 trusted S/F。

封存只是保存观察，不改变成功率、不重命名旧结果，也不把仅用于诊断的 UNKNOWN partial monitor 自动塞进已完成 cohort 或 Rebuffer 采样。若上游原路径不发布 UNKNOWN 为正式 trace，保持该边界；本次没有新增一条失败样本混入正式波次的路线。

### C.4 B/C 修复必须运行的正反回归

扩展 `scripts/ours/tests/test_effect_intervals.py`，必要时复用 `test_worker_preflight.py`、原 trial ownership/cache 测试。至少以下用例走真正 Monitor 回调、seal、加载、classify/包发布；纯手写列表测试不能替代。

| 范围 | 用例 | 必须断言 |
|---|---|---|
| B | nested child before collect 抛错，父工具内部 catch 后调用 public 并正常返回 | public.parent_invocation 为父工具，不是失败 child；child 保持 interrupted；父状态及序号真实；seal 成功 |
| B | nested child before collect 抛错，顶层 policy catch 后 fallback | 顶层 active 恢复进入前前缀；fallback 不属于已结束 parent；seal 成功 |
| B | worker 在 child/grandchild 中断，没有 return/raise 回调 | 所有未完成 child 保持 interrupted；顶层原异常保留；fallback 不误挂；无伪造 child finished_seq |
| B | 正常两层嵌套 return/raise | 精确 LIFO，完整父子 seq；结果与原正常逻辑相同 |
| B | 子工具抛 BaseException，父工具内部 catch 后继续 | 实际依赖 wrapper 发送真实 nested raise 后原样重抛；父可捕获原类别，后续动作属于父；区别于无回调的 worker kill |
| B | return key 为兄弟/父/未知 ID、重复 terminal、未知 op；或 key 在栈顶但记录 parent 不等于 active[-2] | 修改前明确报错；不 pop 别的 frame、不重复 finished_seq、不接受陌生 parent |
| B | child 返回后 after collect 失败，父内部 catch 后继续 | child 保持 returned 及原完成序号；active 已为父；后续动作正确 |
| C | scope→tool返回→move返回→停止，未 close | seal 后 consumers 含原 event；completed=false、closed_seq=None；after_move 可按原证据评价；consumer_completed unknown |
| C | 相同 partial event 的引用字段读取 | 使用 move 自己的 capture/ref；不调用 scope-after collect，不制造 scope_end reference |
| C | scope 未 close 且最后 public 调用 interrupted/raised/无 capture | 原失败调用保留；不凭它建立可通过 after_X |
| C | 未 close 的 scope 无动作或工具内部动作早于自身输出 | 仍 unknown，不因补 event 获得物理 pass |
| C | 正常 close(true)、异常 close(false) | 原 after_X 保留；仅前者可能有 consumer_completed；各 event 无重复 |
| C | 已有同 checkpoint 重复一致消费者；已有同 checkpoint 内容冲突 | 前者在副本稳定去重且不改原列表；后者明确拒绝，不合并、不覆盖 |
| C | 重复 seal 同一状态与 receipt | monitor/context bytes 相同，consumers 不增，序号不变；改变后再次 seal 拒绝覆盖 |
| C | 全局与方向记录包读取 partial event | 保留原工具/公共调用、capture、scope event、seq；L2/L3和权限不变 |
| C | 没有 uses 的 scope 只有 public 动作 | 原 unscoped/timeline/captures 完整，无虚构 subject/effect；不要求新增 scope 根字段 |
| C | 正式 F 完成 + partial scope、基础设施 UNKNOWN + partial monitor | 前者沿原身份可缓存，后者不晋级；score、receipt、cohort 规则未变 |
| C | writer 尚未停止或 Host 无机会执行 seal | 不提前发布完整封存，不声称恢复不可得内存记录 |

交付仅报告实际测试结果与上述证据差异。未运行的真实隔离/模型/物理实验明确标未运行；不能把 checker 替身结果当物理成功率提升。

## D．checkpoint helper 类型修复：先验证，再补缺省和复制

### D.1 修复目标与准确位置

当前 `policies/ours/tool_pool/ours_critic_api.py:58–60` 的 `list(value.get("operations", []))` 会把错误的 `operations={}`、`operations=""` 静默改成 `[]`。`authoring.event_fixture()` 经该函数输出 fixture 后，`fixture_preflight()` 只能看到合法空列表，无法报告原输入错误。

修复后：**缺少 operations 可补空列表；明确提供 operations 时必须已经是字典列表，不能用构造函数替作者转换类型。**

文件修改范围：

| 文件 / 入口 | 实施要求 |
|---|---|
| `ours_critic_api.py::normalize_effect_checkpoint` | 必须修改：先校验 operations 的原值类型，再创建返回副本 |
| `authoring.py::event_fixture` | 继续调用同一 normalizer；不新增另一套转换或校验器，除非实际代码已偏离基线 |
| `validation.py::fixture_preflight` | 已有 operations 类型校验正确，保留；补经原始 JSON 入口的行为测试，不要求为此次修复改实现 |
| `authoring.py::reference`、发行的 critic 指南附录 | 现有“operations 为 list of dictionaries”说明正确，保持其语义；无需重写引导路线 |
| `scripts/ours/tests/test_public_authoring.py` | 增加真正通过 helper 的负例，保留现有直接篡改 fixture 的独立验证 |

### D.2 normalizer 的精确行为

保持此函数轻量、自包含，不导入 `authoring`、`validation`、提交的 critic 或其他业务模块。函数对 checkpoint 字典的既有调用前提不变，不顺便扩展为整个 checkpoint 协议验证框架。

按以下实现修改，错误信息可采用这里的原文：

```python
def normalize_effect_checkpoint(value):
    operations = value.get("operations", [])
    if (not isinstance(operations, list)
            or any(not isinstance(operation, dict) for operation in operations)):
        raise ValueError("checkpoint operations must be a list of dictionaries")
    return {
        "ref": None,
        "seq": None,
        "operation_invocation_id": None,
        **value,
        "operations": list(operations),
    }
```

具体边界：

1. 字段不存在：补一个本次调用独有的 `[]`。
2. 字段存在且为 `[]` 或字典列表：接受，返回新的列表，顺序不变，字典内容不被改写。
3. 显式 `None`、字典、字符串、数字、bool、tuple、generator 等非 list：抛 `ValueError`，不能将它们等同于缺失。
4. list 中存在非 dict 项：抛 `ValueError`。不丢弃非法项、不做过滤、不改成空列表。
5. 仍用现有 `isinstance(..., list/dict)` 语义，不引入另一种只接受精确内置类型的限制。
6. 保留原 `reached`、`event`、ref/seq 等已提供字段和值；仍只给缺失 metadata 补现有默认。不要因修 operations 而覆盖已提供字段。
7. normalizer 不负责证明时序、scope、物理效果，不把手写 fixture metadata 变成 Host 证据；真实 Host 时序完整性继续由执行解释路径验证。

### D.3 复制与输入不变的明确选择

normalizer **浅复制返回字典和 operations 外层列表**，不对每条操作的 inputs/output 等整个数据树再次 deep-copy。

- 函数执行不得修改传入 checkpoint、原 operations 列表或任何 operation 字典。
- 返回值的 `operations is not input_operations`。对返回列表 append/pop 不得改变输入列表；两次缺省调用也不得共享同一个列表。
- operation 元素仍然是原格式的字典，不递归转为 `SimpleNamespace`，不筛选或删除字段。
- 浅复制不承诺调用者随后任意修改某个共享嵌套字典时具有递归隔离。这不是本函数的新功能；不要为此增加整棵 trace 的 deep-copy。
- `authoring._record()` / `_codec()` 已对最终 fixture 做 deep-copy 和公开 codec 编码，保留这一既有边界。因此 helper 生成 fixture 后，调用者再修改原 checkpoint_details 的嵌套数据，不得改变已经生成的 fixture。为此补行为断言即可，不新增第二套深复制。

这样既修复类型问题，又保持真实 event 转换的原数据形状与复制成本。

### D.4 authoring 与独立 preflight 各自的职责

`authoring.event_fixture()` 保留当前字段白名单检查。合法 details 继续通过 normalizer；上述 operations 错误的 `ValueError` 原样向调用方传播，不 catch 后改成空列表，不改成警告，不返回部分 fixture。

`validation.fixture_preflight()` 必须继续独立检查手写/已序列化 fixture：

- operations 缺失可接受；提供时必须是 list，元素必须为 dict。
- 类型错误仍走现有 `fail(...)`，返回带 `/event/checkpoint/operations` 位置的 `FixtureError`。
- 原新字段的 seq、ref、operation_invocation_id 与显式 operation 边界检查保持现有行为。
- 不改成“先调用 normalizer，然后只检查结果”，避免再次发生类型先被转换再验证的问题。
- 不为复用这几行校验，给独立 validator 新增对 public critic API、authoring 或提交 critic 的依赖。

不要求 helper 和 preflight 的错误类完全一样：helper 的调用参数错误为 `ValueError`；正式 fixture 诊断沿用含位置的 `FixtureError`。两条路径都必须拒绝错误，且前者不能改变错误值后让后者接纳。

### D.5 必须通过的行为测试

使用 `test_public_authoring.AuthoringConveniences` 现有构造器和样本。不要只搜索错误字符串；不要只在 helper 输出后手工篡改数据来声称覆盖 helper。

| 测试入口 | 输入 | 必须观察到的结果 |
|---|---|---|
| `normalize_effect_checkpoint` | 缺 operations | 返回独立空列表，ref/seq/operation_invocation_id 原默认不变 |
| 同上 | `[]`、`[{}]`、包含合法操作字典的列表 | 接受；元素仍为 dict，顺序和内容不变；返回外层列表不与输入同一对象 |
| 同上 | `{}`、`""`、None、0、False、tuple、`[None]`、`[1]`、`["x"]` | 全部 `ValueError`；函数调用前后的输入内容相同 |
| `authoring.event_fixture(..., checkpoint_details=...)` | 上述非法 operations | 在生成 fixture 时直接 `ValueError`，尤其覆盖已复现 `{}` 和 `""` |
| 同上 | 未传 checkpoint_details、传 `{}`、合法 operations 列表 | 旧写法继续成功，生成 fixture 仍过完整原 preflight |
| `fixture_preflight` | 手写/序列化 fixture 的非法 operations | 仍独立拒绝，错误位置准确，不能依赖 helper 替它拦截 |
| `effect_event` | 合法旧 checkpoint，未含 metadata | 老 reached/event 可读，新可选字段有默认；operations 为字典列表 |
| `effect_event` | operations 为错误类型 | 经共享 normalizer 明确 `ValueError`，不把错误转换成空列表 |
| 浅复制 | 修改规范化后列表的长度 | 原列表不变；不新增对嵌套数据 deep-copy 的断言 |
| authoring 成品独立性 | 生成 fixture 后修改原 details 的嵌套 operation 数据 | 已生成 fixture 不变，继续使用原 `_record` / codec 边界 |
| 独立发布 | 按 `published_runtime_files('A12')` 发布后导入 authoring | 导入成功，正常 fixture 与仓库内入口一致，非法 operations 同样被拒绝 |

最后重跑已有真实 Monitor→effect 输入与等价 fixture 的公开对象对照，证明这次检查没有改变合法 effect 的字段形状。使用项目实际测试环境；环境缺少固定 Python 或部署目录时记录受阻范围，不能修改生产路径规则以制造通过结果。

### D.6 与其他修复合并时的交叉审查清单

1. 其他 effect/checkpoint 修复不得依赖 normalizer 为 Host 轨迹补造 seq、ref、operation 身份或完成状态；此函数只处理公开对象缺省和 operations 类型。
2. 其他修复若要求新 Host 轨迹字段完整，必须在 Host 解释路径落实；不能因此强迫旧合成 fixture 增加全部 Host metadata。
3. 不因为新增合法 checkpoint 类型而允许 authoring 的 details 覆盖 reached/event/checker_id/goal_kind。
4. 不把 operations 改成对象列表，否则现有 critic 的 `op['name']`、`op['output']` 等字典访问会失效。
5. 合并后必须同时覆盖 helper 正常入口与独立 preflight；两者只测其中之一会遗漏本次已经复现的故障。

## E．四项修复的集成与验收

### E.1 按这个顺序实施

1. 加入修复前会失败的行为回归：错误 effect 搭配、未知 checkpoint、两种 nested 异常后 fallback、未 close scope 的已发生动作、helper 错误 operations。先记录真实失败点，不能把生产逻辑 mock 掉。
2. 实施 A：先共享声明契约，再接解释器和现有 A12 入口。确认合法输出评价及合法执行检查均保持正常。
3. 实施 B、C：先恢复正确 active 栈，再封存未关闭事件。两者一起验证，避免将错误父子关系作为“完整历史”保存，也避免用删校验掩盖错误。
4. 实施 D：只修错误类型转换，保持合法数据形状与旧 fixture 默认。
5. 同步必要的机器附录/提示短句和唯一规范。不要重写 A12 路线，也不要把 Host 顺序计数器和异常实现细节变成 Agent 的新交付任务。
6. 完成各节局部回归与下面的组合验收；再跑项目原 CPU 测试集。只有新变更、失败或未解决风险需要扩大检查，不反复运行相同测试凑次数。

### E.2 必须跑的组合场景

| 场景 | 同时断言的结果 |
|---|---|
| A输出→动作1→B输出→动作2→正常close | B不能关联动作1；动作1 checker不见动作2；A在动作2窗口仍可见合法较早动作；原scope保持完整历史 |
| 工具输出→动作完成→policy被停止，来不及close | seal保留consumers及准确capture；after_X可按已有证据评价；consumer_completed不可达；没有新closed_seq或新采样 |
| 子工具的 worker 中断/取证异常返回给仍存活 policy→policy 捕获后 fallback→之后停止，来不及 close | active恢复正确；fallback不挂到已结束父调用；未完成子调用仍interrupted；封存保留真实记录；失败输出不能因fallback成功变成执行效果pass |
| 子工具enter前取证失败，被父工具内部捕获→后续公共动作→父返回 | 公共动作属于正确的仍活动父调用；未进入/未返回子调用不伪造完成；最终seal通过原完整性检查 |
| 未关闭scope内含多个工具/同名动作 | 仍按finished/start边界解释每个checkpoint；不因seal补关联而把最后一个动作结果用于所有工具 |
| 无生成工具的普通Fix | 保持原调用事实和空effects；不被新checkpoint规则拦住；公共调用与context仍可读取 |
| 合法checkpoint但从未实际执行对应操作 | unknown、不调用checker；不能因为名称合法就声称reached |
| 错误kind/checkpoint和错误operations | 在各自原验证入口明确拒绝；不能经过helper/默认值/缓存变成合法记录 |
| 记录包生成与重建 | 含tool的未关闭scope出现在全局包和对应方向片段；calls、operations、capture与顺序版本不丢；L2/L3及权限仍沿用原规则 |
| 缓存与恢复 | 新interpretation/物理runtime身份隔离旧结果；旧已封存wave拒绝跨版；未完成scope记录不会修改原trial可复用判定 |

解释 effect 时的 checker 可以用固定返回值观察“是否调用及收到什么”，但这种测试只能证明 Host 调度。至少保留一个通过真实隔离 checker 的对象/契约测试；部署环境不可用时标注未运行，不替换生产隔离实现。

### E.3 准确处理强停与结果身份

本轮 C 的边界是：**policy/tool writer 已确认停止，Host/Simulator 仍活着并进入原有 finally/seal。**

- 不承诺 Host 本身被 SIGKILL、机器断电或磁盘不可写时仍能补出 monitor。那需要另一类持久化机制，不在本轮范围内。
- 保存了未关闭 scope，不等于任务成功，也不等于整个 trial 必须不可复用。正式任务判定、执行完整性、证据完整性和 scope.completed 是不同事实。
- 原流程已产生完整正式失败结果的 policy timeout，仍按原规则保存/复用；本轮不能因 scope 未关闭一律删除合法失败样本。
- 原本属于基础设施失败、writer未停或证据不完整的 trial，不能因补了 consumers 就变成 reusable，更不能进入已接受 wave。
- seal 不调用 public API、不做 collect、不补 scope 完成、不重新读取场景、不补成功返回，不改变已保存的官方分数或 result。

这几条必须在现有 resident/执行收据/缓存测试中覆盖，不能只测试 Monitor 的内存字典。

### E.4 版本、发行与提示词

1. `interpretation.DEPENDENCIES` 已包含本轮相关 delivery、effects、monitor、runtime_public、validation、ours_critic_api。逐项核对实际改动仍在既有身份范围内；若没有新增模块，不增加第二个版本平台。
2. Monitor 已进入 physical runtime identity，runtime_public 字节也在生成程序包身份中。用原测试证明修改后身份变化；不全局禁用缓存。
3. `event_order_version` 及现有 record layout 的字段语义不因本次修复改变；本轮沿用它们。未关闭事件仍使用现有 consumers/event 字段，不新增scope_events根数据库或新的Reader工具。
4. `authoring.reference()` 给出准确 kind/checkpoint 配对、execution_effect 必须显式声明下游检查点、after_ 后缀使用当前公开函数名。第四指南通过现有 `reference_for_step("critic")` 取得同源附录；04 是文件编号，不能改为传入字符串"04"。
5. 03/04/首屏不重复展开完整Host实现。Agent不写started_seq/finished_seq，不负责运行时栈清理，不负责补强停scope。
6. 继续保留 `integration_note`、stage_status动态派生和最终严格验收；本轮不改这些已经正确的修复。
7. 旧输入包、旧critic、旧wave及旧回归归档保持原身份。新验收另建目录，不能覆盖之前的“通过”记录使其看起来验证了当前修改。

### E.5 测试执行与结果记录

使用项目部署 Python、原允许的测试输出根及原隔离机制。先跑本次新增和相邻测试，再跑原 CPU 发现路径一次：

```bash
PYTHONPATH="$PWD:$PWD/scripts/ours/tests" \
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python -B -m unittest discover -s scripts/ours/tests -v
```

命令中的 python 必须是该项目实际部署环境；输出目录沿用现有 `OURS_TEST_OUTPUT` 约束。不要为适配审查机环境修改生产路径校验、CPU/GPU数学实现或OS隔离。

验收至少包含：`test_effect_intervals`、`test_public_authoring`、`test_worker_preflight`、`test_reference_boundaries`、原 resident/finalization、record/package 和零问题最终流程的相关用例。新的测试名和数量按实际实施记录，不预先宣称全部通过。

如果新增契约使旧测试暴露非法声明，应把该测试改为明确验证“非法声明被拒绝”，或把本来要测合法路径的fixture补成合法显式声明。不能删掉失败用例、把所有执行效果改成output_quality，或放宽新校验来恢复绿色。

代码层验收结束后再决定是否启动真实实验。本轮不要求增加模型调用来证明Host逻辑；没有模型/物理运行就不声明成功率或token收益。

### E.6 Codex 的最终交付

交付一份简短变更说明及真实测试记录，包含：

- 实际修改的文件/函数，以及A–D各自的修复前后行为。
- 非法checkpoint不再进入checker的证据；合法checkpoint和正常时间窗口仍成立。
- 两种嵌套异常及父工具内部恢复的active/parent关系；未完成调用仍未完成。
- 未close scope封存后的consumer event、全局/方向包片段及after_X/consumer_completed对照。
- helper与直接JSON对错误operations都拒绝，合法旧fixture和独立发行导入仍通过。
- 实际测试命令、通过/失败/未运行项及环境原因。区分确定性调度测试、真实隔离checker和模型/物理实验。
- 未改程序选优、任务阈值、科学权限、Agent阶段/预算及旧归档。

更新唯一规范的相关段落。本轮不增加Agent报告，不新增一般性故障恢复平台，不自动commit或push。

## 交给 Codex 的执行指令

> 按本文A–D完成四项修复，并执行E节验收。修改对象是Host契约、记录生产和封存链路，保持0节不变项。先核对当前HEAD与已有修改，不覆盖用户工作。使用现有函数和数据结构，避免增加状态机/缓存/Reader层级。错误checkpoint不得被隐式解释，active按进入前前缀恢复，未close scope仅保存真实已发生关联，helper先验证类型再复制。所有改动都要有修复前失败、修复后通过的行为证据及相邻正常路径回归。遇到环境限制如实记录，不通过删检查、伪造完成、替换隔离或修改旧记录来获得通过。完成后给出真实验收结果；未经用户进一步指令，不提交或推送仓库。
