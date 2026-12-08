# Ours 三级执行记录工作包：结构、读取与实施方案

日期：2026-12-07  
代码基线：[c917a8625e12f9ea9184df30765281f73ad06c51 / 12.7Ours更新3](https://github.com/yutonglilili/benchmark_new/commit/c917a8625e12f9ea9184df30765281f73ad06c51)；本轮重新查询 GitHub，HEAD 未变。  
状态：交给项目 Codex 的修改规格，**尚未实施**。本轮只检查代码、进行针对性 CPU 形态复现并编写本文件，没有修改或推送运行代码。  
适用范围：补齐当前实现缺口，并按用户最新要求完善材料的三级组织；实施后同步仓库唯一规范 `OURS_IMPLEMENTATION_PLAN_new.md`，不在仓库建立另一套长期规范。

## 1. 本次确定的设计

**工作包保持三个清楚的内容层级：L1 看整体并定位，L2 看具体执行及常规数值，L3 按需读取大内容。每层都是实际材料，不是要求 Agent 逐层穿过的索引。**

| 层级 | 回答的问题 | 保存什么 | 默认展示方式 |
| --- | --- | --- | --- |
| L1 批次概况与定位 | 这批记录整体怎样，应该看哪条记录／哪个工具？ | 真实总体结果、统计范围、trace 简表、准确工具版本简表、直接查询 | 阶段初始直接给出紧凑事实和定位表 |
| L2 执行业务正文 | 这次执行或工具调用到底发生了什么？ | trace／fragment、普通输入输出、常规向量和矩阵、状态、错误、观察、消费操作、原评价 | Agent 选择记录后，一次返回相关正文；大值只显示描述和 L3 直达入口 |
| L3 完整大内容 | 我要核对的具体大数组、图像或长文本是什么？ | 完整点云、大数组、大对象、图像、长文本等原始公开值／附件 | 仅在明确选中资产时读取；不因读取父记录自动展开 |

需要同时遵守以下定义：

1. **读取 L2 不等于把 L2 全部塞进初始 prompt。**只有 L1 的紧凑内容初始展示，L2 在需要时读取。
2. **正常小数据在 L2 显示完整值。**三维位置、四元数、小矩阵、普通参数等不应只剩 shape、min/max 或 base64。
3. **大内容放 L3，但保留身份与上下文。**L2 必须说明它是什么、来自哪次调用、类型／大小及准确读法。
4. **trace 和 fragment 都属于 L2。**已知 fragment ID 可直接读，不必先读 trace、再读 fragment 目录。
5. **JSON 字段嵌套不是额外阅读层。**小型嵌套对象保持结构，不因字段深度而制造新的文件层级。
6. **分页不是材料层级。**记录过长可以运输分页，但不要求模型追踪对象存储的 manifest→payload→下一份索引。
7. **`full` 不隐式跨层。**读取某条 trace 的完整 L2，仍不展开其所有 L3 资产。只有明确选择 L3 资产才读取原值。

本方案修正上一轮审计中容易引起误解的一点：records 的 summary/full 在某些查询上返回相同内容，**本身不必被视为错误**。必须修复的是小值不可读，以及“full 会给出所需原值”的文案与实际行为不一致；不要为了让两个视图不同，故意隐藏小值或递归展开全部大附件。

## 2. 不改变的系统边界

### 2.1 执行记录包与阶段包继续分开

| 对象 | 内容归属 |
| --- | --- |
| 通用执行记录包 | 已完成真实执行、公开调用、输入输出、原真实执行评价、来源、统计、附件 |
| Agent 阶段包 | 阶段职责、提示、任务、当前参考程序、活动 Pool、候选合同、交付要求、问题定义、case／critic／fixture、正式离线反馈及原授权资源 |

A12/A4/A5 在相同记录快照使用同一 global 包；A3 使用相同快照的对应 Q 包。同 Q 不同问题可以复用方向包，问题合同和 case 仍各自独立。

当前候选→已有记录的关联属于阶段包；历史记录中的准确 tool version→执行片段的关系属于通用包。不能为了当前候选改写记录包正文。

### 2.2 已经正确的规则保持不变

- `evolution_best` 初始为空；非空参考 best，否则参考 Fix。
- 本轮从合法提交中按成功率、平均进度、候选序号选优；与历史 best 两项完全同分时换新。
- Fix 不参与演化 best 选拔；终局 validation 只比成功率，同率选演化 best，唯一胜者运行原 24 个 held-out seeds。
- 原最近三波、fresh 资格、36 trace／72 历史离线结果、Q 判定和采样算法不改。
- A12 prepare 的完整允许来源不缩减成抽样 trace；A3 固定 case 和历史离线结果继续是阶段资源。
- 原真实评分、A3 score_q／READY、私有参考权限、A4/A5 无离线 case 的限制不变。
- 不新增 Agent 阶段、阅读回执、计划报告、交接验收、额外评价或模型响应硬预算。

## 3. 本次修改覆盖的问题

“实测”指合成输入调用真实生产函数或 Reader 路径，不代表真实任务成绩。

| 编号 | 当前问题 | 证据性质 | 本方案处理 |
| --- | --- | --- | --- |
| R1 | 小 ndarray 在 records 中仍为 npy/base64 | 已端到端复现 | 小值在 L2 可读且完整，保留 dtype／shape |
| R2 | 很多小值拼成的大对象绕过 externalize | 本轮 CPU 复现 | 同时检查单值与累计业务对象的 UTF-8 字节数 |
| R3 | timeline 与 fragment 重复携带完整 I/O；长 error 被当成摘要 key | 源码＋长 error 复现 | timeline 改成轻序列；错误正文不作为统计 key |
| R4 | 首屏注入整个 record_summary，包含细粒度统计与逐 seed 值 | 源码确认 | 精简 L1；完整统计下放 L2，不截断必要入口 |
| R5 | 工具、候选与具体片段缺少可执行关联 | 上轮已核实 | 准确版本选择器和候选来源关联 |
| R6 | A3→A4/A5 漏 known_issues／退出原因 | 已复现 | Host 从原工件补齐短交接 |
| R7 | A3 缺逐 metric 有效／缺测统计；首屏累积全历史候选 | 复现＋源码 | 正式出口生成小统计；首屏只放必要比较 |
| R8 | A3/A5 历史代码已挂载但无 source ID | 已复现 | 保留挂载元数据并登记准确历史源码 |
| R9 | monitor 重读、同资产重复处理、每次挂载全量 SHA I/O | 已量化复现 | 单次处理去重、流式校验；不引入不可信跨阶段缓存 |
| R10 | A5→A12 没有具体 Pool delta | 源码确认 | 原维护收据增加已有事务的简短变化 |
| R11 | 拒绝候选收据缺原 index | 源码确认 | 记录 index/name/error，不改变合法选优 |
| R12 | 续页重新生成完整结果、序列化与分块 | 源码确认 | 先缩小读取范围；复用已绑定导出，保持验真 |
| R13 | A4 候选合同与目录重复；提示对 full／summary 的说法过宽 | 源码确认 | 必要信息只展示一次，同步所有说明 |

本轮对 `rebuffer.externalize()` 的新增复现：

| 输入形态 | 当前仍留在正文的大小 | 当前附件数 |
| --- | ---: | ---: |
| 2048 项、每项约 2000 字符的 output list | 4,102,156 bytes | 0 |
| 2048 键、每值约 200 字符的字典 | 438,284 bytes | 0 |
| public codec 的 2048 项 tuple | 4,102,190 bytes | 0 |
| 深层嵌套、叶子不大的对象 | 517,888 bytes | 0 |

另外，当前逻辑按字符串字符数判断，10000 个汉字的约 30 KB 正文也可能不外置；完整长错误文本被用作字典 key 时，外置 value 不能消除这个大 key。这些是材料分层规则本身的问题，不能靠缩短 Agent 提示解决。

## 4. 工作包的实体结构

继续使用现有对象存储和只读挂载，不新增数据库或搜索服务。

| 包内文件 | 层级 | 实际内容 |
| --- | --- | --- |
| `manifest.json` | Host 身份与登记 | packet／snapshot／schema、冻结选集、内容 SHA、记录／资产登记；不要求模型先读 |
| `summary.json` | L1 | 批次事实、范围、trace／工具简表、结构与准确查询 |
| `statistics.json` | L2 | 原完整执行统计、按程序／seed 事实、工具 goal／condition 等详细统计；只含记录事实 |
| `traces/T01.json` 等 | L2 | 执行头、轻 timeline、实际 fragment 正文、普通数值、原 effects、L3 资产描述 |
| `assets/<content-sha>.<suffix>` | L3 | 原完整公开大值或附件；不再引用另一层资产索引 |

global 与 direction 使用相同结构。物理路径可复用现有 execution 前缀，但模型使用登记 ID，无须拼路径。

`statistics.json` 是完整统计正文，不是导航文件。它与 trace 同属 L2，可直接查到；不要求 Agent 先打开它才能读 trace。

```mermaid
flowchart TD
    L1["L1 批次事实与定位"] --> T["L2 trace 或工具片段"]
    L1 --> S["L2 详细执行统计"]
    T --> A["L3 明确选中的大值"]
    K["已知准确 ID 或工具版本"] --> T
    K --> A
```

L1→L2→L3 是内容粒度关系，不是固定阅读流程。Host 可以一次解析多条准确引用，模型不需要按目录逐层查询。

## 5. L1：有事实的概况，并能直接定位

### 5.1 summary.json 的固定内容

保留以下紧凑字段：

1. packet_id、snapshot_id、scope、schema、来源波次和采样覆盖说明。
2. 官方完整 cohort 的程序级结果、去重历史结果、包内样本结果；三种范围分开，明确分母。
3. trace 简表：Txx、execution／program 身份、seed、任务结果、进度、调用／错误／效果计数、直接 records 查询。
4. 准确工具版本简表：实际调用数、运行状态、原质量／效果状态计数和覆盖；给出直接工具证据查询。
5. 三层结构的一句说明、直接读取示例和详细统计入口。

从 L1 移出：逐 seed `recorded_progress` 列表、完整 goal conditions、长错误文本、所有 measurement 值、全部 fragment ID 展开、大附件列表。它们进入 L2 的相关正文或统计，不能删除。

首屏可以直接看到“哪些 trace 失败、哪个准确工具版本有异常及去哪里读”。不要求再读一个纯索引才能回答这些问题。

### 5.2 阶段首屏如何使用 L1

`render_brief()` 按固定字段渲染 L1 的批次事实、trace 简表、工具简表和结构说明，不再对任意整个 record_summary 递归 JSON dump。首屏不注入详细统计和 L2／L3。

这些字段直接来自保存的 `summary.json`，不能由另一套计算逻辑重算。需要更完整来源信息时，原 `sections:["record_summary"]` 仍返回这份 L1。

不要另建 overview 文件。不要把几十个 trace 压成一个没有具体记录入口的总分。不能为达到固定字符数而静默丢弃 trace、工具或候选；内容异常多时保留完整导出／明确分页，记录实际首屏大小，再调整展示冗余。

### 5.3 工具定位不是按别名猜版本

L1 的工具表每行保留准确 version 和一个可执行请求，例如：

```json
{"records":["global:tool:EXACT_VERSION"]}
```

Host 内部按 manifest 中的准确版本→record/fragment 映射解开；返回实际统计及相关 L2 正文，不先返回“请再读索引”。完整映射不在首屏展开成几百个 ID。

全局包中没有某版本片段，只能说明本包覆盖情况。阶段包再结合原授权历史统计，区分未调用与未抽中。

## 6. L2：以一次判断需要的业务片段组织正文

### 6.1 trace 与 fragment 的内容

一个完整 fragment 请求同时返回：

- 执行身份、seed、任务结果、program 来源与合法视图身份。
- 准确工具版本、invocation_id、原调用顺序和 scope。
- 普通 inputs、output、状态、错误及记录到的公开 observation。
- 同 scope 的消费操作、checkpoint、原 effect 及完整 subjects。
- 已有 measurements 和明确的质量／效果状态；共同 effect 不拆成独立工具收益。
- 大值描述、包内资产 ID、来源字段和可直接执行的 L3 查询。

不要把 input、output、measurement、consumer 分成四个必须逐个追踪的文件。源码、冻结接口和 case 仍由阶段资源提供，不放入执行包。

### 6.2 timeline 只保存轻量顺序事实

当前 timeline 与 fragments 都携带完整 calls，重复 I/O 和 consumer 结构。修改为：

- timeline 保留 call_no／invocation_id／准确 version／status、原时序信息、所属 fragment ID。
- 完整调用正文保留在 fragment。
- 无 scope 的调用仍有自身完整 fragment；一个操作因共同 scope 在多处出现时保留关系，不改写物理调用身份。
- 统计继续按 execution＋invocation、effect_id 去重。

统计输入继续来自原完整 calls／effects，不能改为对轻 timeline 重新统计。当前 `record_summary()` 使用 `body["timeline"]` 组装统计输入，实施时必须一并改为明确的完整事实输入，防止减少展示字段后损坏计数或重复执行一致性检查。

整个 trace 文件仍有完整 L2 内容：timeline 与 fragments 在同一个材料对象中。模型不必为 timeline 中一个调用再追一层文件。

### 6.3 常规数值完整展示

三维位置、四元数、3×3／4×4 矩阵、小范围列表、参数字典和已记录指标，满足下节规则时直接显示全部数值。

可读 ndarray 形式复用现有 `data_value()` 语义，例如：

```json
{
  "__ours_array__": true,
  "dtype": "float32",
  "shape": [3],
  "items": [0.125, -0.5, 1.75]
}
```

这是示意格式，不是某次真实实验值。保留原 dtype、shape 和数值精度，不四舍五入替代原数据。tuple、复数、非有限值、空数组、0、false、null 和缺失继续可区分。

不能直接将普通小数组交给当前 `compact(full=False)`：它会变成 sample／min／max，而本方案要求正常小数组完整可读。复用 `data_value` 的小值转换逻辑，不复用它对大值的无条件递归展开。

frame、单位和四元数顺序仅来自原合同／原记录；未记录就标未记录，不添加任务特定坐标假设。

## 7. 大小判断：按实际内容，而不是只看列表长度

### 7.1 单一实现和明确初始参数

新增一个内部纯函数模块 `record_content.py`，集中维护投影、字节计数和阈值；producer、组包和 Reader 共用，不能各自写不同规则。它不依赖 controller、阶段角色或私有 reference。

本轮采用以下**工程初始值**，以后只能通过带版本的统一配置修改：

| 参数 | 初始值 | 含义 |
| --- | ---: | --- |
| `L2_VALUE_MAX_BYTES` | 8192 UTF-8 bytes | 单个可读业务值／剩余业务对象的正文上限 |
| `L2_ARRAY_MAX_ITEMS` | 256 元素 | ndarray 可在 L2 完整展示的元素数上限，同时还必须满足字节条件 |
| `L3_TEXT_MAX_BYTES` | 65536 UTF-8 bytes | 显式读取 L3 时，允许转为分页文本的原编码及可读表示大小上限；超出则返回完整验真文件 |
| `DESCRIPTION_PREVIEW_MAX_CHARS` | 160 字符 | 已有文本的短预览长度；不是原值截断或科学筛选 |

这些数值是展示载体的确定规则，不是 Agent 响应预算，不改变采样、评价、数据值或权限。没有声称 8 KiB／256 是实验最优阈值；实施后用真实冻结记录测量，再决定是否调整版本。

### 7.2 判断顺序

1. **先分清记录关系结构与业务 payload。**调用表、fragment 表、subjects、顺序、operation 关联和 provenance 不能整体消失成一个不透明 L3 附件。
2. 对 inputs／output／observation／context 的业务值、measurements 和错误正文，计算实际 UTF-8 编码大小。字典、list、tuple-codec、混合对象和深层对象均计算累计大小。
3. 对 ndarray 先检查原编码大小、dtype／shape 和元素数。只有原编码也不超过 8 KiB、元素数不超过 256，才允许恢复数组生成可读值；可读值展开后仍需不超过 8 KiB。
4. 明确的大子值先在内存中规划为 L3 描述，保留其他正常小字段。若剩余普通业务值累计仍超过 8 KiB，再将这个业务对象作为一个完整 L3 资产；不把每个普通标量拆成文件。若体积主要来自众多已登记资产描述或关系外壳，则保留 L2 结构并分页，不能仅因描述数量多就把全部大数组重新合成一个巨型原值附件。
5. 所有外置决策完成后，只发布最终引用可达的资产。父对象整体外置后，不发布仅由被替换子投影引用的孤立资产；同一 SHA 仍被其他位置引用的必须保留。
6. L3 保存**完整原公开 codec 值**，不是包含其他 asset marker 的投影。不能出现 L3→另一个 L3 索引→payload。
7. 小型深树只要总量不大就保留原树。不能只因为嵌套超过几层就强行外置。
8. 若体积主要来自大量真实调用／操作，而非某个业务值，则保留 L2 业务结构并按 fragment 运输分页，不把整个 trace 扔进 L3。

context 的关系外壳也属于结构：capture_id、operation、来源和原坐标绑定保持在 L2；对 observation、args、kwargs 等业务子值应用大小规则，不能把整个 context 连同关联身份一起外置。长 source 名称等数据性字段可以有短描述，但准确身份映射仍由 manifest 保留。

字节计数／投影采用一次遍历的大小信息，避免对每个祖先节点反复完整 encode。不能为了判断大值先 `numpy.load` 整批点云。已有 `value_schema()` 的 npy 头解析可复用。

图像、原始二进制和大点云默认作为 L3 资产。已有便宜描述可以保留；不为了生成预览新增像素扫描、全点云 min/max、模拟器查询或科学评价。

### 7.3 错误摘要不能把全文作为 key

`public_trace()` 当前 `recorded_error_counts` 使用完整错误字符串作 key，必须改掉：

- 有原 error type／reason_code／error_domain 时用原记录字段分类。
- 没有类别时，用完整错误文本的准确 SHA 标识不同错误，并附最多 160 字符预览；不自行推断错误类别。
- 完整错误仍在对应调用的 L2 或 L3，短预览标明不完整。
- 摘要键不能含整段 traceback、SQL、长输入或其他大文本。

验收必须覆盖大字典、2048 项边界、tuple-codec、中文、深树和长错误 key，不能只测一个大 ndarray。

## 8. L3：完整大值及明确可用的入口

每个 L2 大值描述至少包含：

| 字段 | 要求 |
| --- | --- |
| `asset_id` | 当前包内稳定 ID，如 `global:A07` 或 `direction:perception:A07` |
| `type`、`encoding` | 原数据类型和现有 public codec／文件格式 |
| `encoded_nbytes` | 已保存资产的准确字节数 |
| `dtype`、`shape`／`length` | 有依据时提供；拿不到则明确 unavailable，不猜测 |
| `sha256` | 原完整资产身份 |
| `file` | 已授权材料包内的直接文件位置，不是 Host 任意路径 |
| `source` | execution／invocation／capture／原字段关系 |
| `full_query` | 直接可执行的资产请求，无需再读资产索引 |

示意：

```json
{
  "__ours_record_asset__": true,
  "asset_id": "global:A07",
  "type": "ndarray",
  "encoding": "public_codec_json",
  "dtype": "float32",
  "shape": [500000, 3],
  "encoded_nbytes": 8000208,
  "sha256": "EXACT_CONTENT_SHA",
  "file": "inputs/rebuffer/global/assets/EXACT_CONTENT_SHA.json",
  "source": {"record": "global:T01:F03", "field": "public_observations/point_cloud"},
  "value_inlined": false,
  "full_query": {"record_assets": ["global:A07"], "view": "full"}
}
```

这里的路径和字段只是格式示意，正式输出全部由 Host 按真实登记生成。坐标／单位不是每个 ndarray 都强行附加的字段。

资产描述本身也必须保持短小：只描述根类型、大小、shape/dtype、长度及必要来源，不对大字典再次展开完整递归 `fields`，不把大字段名或全部子对象 schema 塞回描述。现有 `value_schema()` 可复用数组头读取，但不能无条件将它的大字典递归输出整个内联，否则外置正文后仍会通过元数据膨胀。

资产登记在 manifest 内；同一内容多处引用复用一个对象。资产 ID 根据包内最终可达的 `(SHA, encoding)` 集合稳定生成，恢复不重新随遍历顺序编号。不同 scope 的授权登记独立，不能凭同 SHA 自动获得另一个包的资产。

大对象原值完整保存，但模型不必把全部像素或点坐标都读进上下文。`record_assets + full` 的返回由类型和统一阈值决定，不新增第三个模式参数：图片、二进制和原编码超过64 KiB的对象返回验真的完整文件及格式；其他可文本化对象只有在原编码与可读展开都不超过64 KiB时才返回完整可读值并分页。若小编码展开后超限，也返回完整文件，不截断值。文件型响应明确 `delivery=file`、原值可完整取得、未在文本中展开；文本型明确 `delivery=text` 和分页状态。full表示取得所选资产的完整内容，不承诺所有内容都转成模型文本。

需要处理文件型内容时，复用当前阶段已有文件／Python／图像查看能力；不假设某个阶段拥有未提供的视觉工具。该64 KiB规则是读取呈现规则，不改变L3原资产、授权或科学数据，也不是模型硬预算。

本轮不新增数组切片语言、通用搜索表达式或专门文件服务。若后续真实调用证明某种切片频繁且确有收益，再单独增加有边界的结构化选择；不要预先增加推理负担。

## 9. Reader：一个工具，直接选择明确内容

继续使用 `packet_read`。保留旧 records 字符串数组，增加两类参数 `record_fields` 和 `record_assets`；不增加新的模型工具。

### 9.1 records 的选择语法

| 选择项 | 返回的实际内容 |
| --- | --- |
| `global:T01` | T01 的完整 L2 正文；大值仍为 L3 描述 |
| `global:T01:F03` | 自包含 fragment 正文和必要执行头 |
| `global:tool:EXACT_VERSION` | 该准确版本的包内完整统计及关联 fragment 正文，去重后分页 |
| `global:statistics` | 包内详细执行统计正文 |
| `direction:EXACT_Q:T01:F03` | 对应方向的准确片段 |
| `direction:EXACT_Q:tool:EXACT_VERSION` | 对应方向、准确版本的统计与片段 |
| `direction:EXACT_Q:statistics` | 对应方向包的详细记录统计，明确所用方向及分母 |

Host 解析版本选择时只匹配 manifest 已登记的完整 version 字符串，不按 alias 查“最新工具”，不扫描磁盘找相似名称。没有匹配时返回匹配数 0、准确 scope 和覆盖说明，不能扩大到其他包。

工具版本选择只在当前已冻结选集内检索，不产生新的采样或新的诊断证据。若多个选择命中相同 fragment，正文只返回一次，保留各选择到结果的关联。

工具选择的逻辑 `value` 固定为 `statistics`、`fragments`、`selection_matches`、`coverage` 四部分：statistics是该版本在当前包内的完整统计，fragments是带record_id/execution/fragment的正文，selection_matches说明选择项匹配了什么，coverage明确样本范围。`statistics`入口的各子集合分别注明官方完整cohort、授权历史或本包样本，不把“完整输出”写成“全历史统计”。

混合请求trace、其fragment和工具版本时，先按各选择的逻辑对象解释record_fields，再按准确fragment身份合并重叠正文；selection_matches可用同一响应内的JSON Pointer指向已返回内容。所有被引用正文必须在同一响应的完整导出中，无须模型再调用工具。保持旧单一选择的返回兼容，不用这种内部去重制造新的文件索引层。

### 9.2 调用示例

```python
# 一次获取两个与当前判断相关的 L2 片段。
packet_read({"records": ["global:T01:F03", "global:T02:F01"]})

# 只知道准确工具版本，也可一次直接获得统计及关联正文。
packet_read({"records": ["global:tool:EXACT_VERSION"]})

# 已知字段，只看这一部分。路径相对该 record 返回的 value。
packet_read({
    "records": ["global:T01:F03"],
    "record_fields": ["/fragment/calls/0/inputs", "/fragment/calls/0/output", "/fragment/effects"]
})

# 仅检查具体 L3 资产描述；不加载像素或整个数组。
packet_read({"record_assets": ["global:A07"]})

# 明确读取这个 L3 资产；只处理它，不展开相邻资产。
packet_read({"record_assets": ["global:A07"], "view": "full"})

# 可以将彼此独立的记录需求和阶段接口需求合并为一次调用。
packet_read({"records": ["global:T01:F03"], "tools": ["EXACT_ALIAS"]})
```

`record_fields` 使用已有分页采用的 JSON Pointer 规则，支持精确键和数组索引，正确处理 `/` 与 `~` 转义。禁止通配符、递归表达式和文件路径。只有存在 records 时可用；批量选择的返回结构不同、字段并非共同存在时，拆为准确记录请求，不猜测或静默跳过。

字段不存在时返回该父节点的可用键和具体记录身份，不返回全目录。投影响应标明原 pointer 和 `projection_complete`，不能伪装成看完了整个 trace。大量字段名只分页展示，不变成一条超长错误消息。

### 9.3 视图语义必须写死

| 查询类型 | 默认／summary | full |
| --- | --- | --- |
| records | 完整所选 L2 正文，常规小值完整，大值引用 | 同样不跨到 L3；保证所选 L2 内容可完整导出 |
| record_assets | 已选资产的描述与直接读取入口 | 读取且验证明确选中的原资产；按内容类型返回可读值或已授权完整文件 |
| cases/materials | 保留当前阶段资源的原语义 | 保留当前语义，不因本次改 records 暗改 |
| sections/tools/source | 保留原语义及权限 | 不扩大授权 |

同时选择 records 和 record_assets 并使用 full 时，只展开显式 record_assets 指定的资产。没有显式选择的 L3 都保持描述。

这里允许 records 的 summary/full 在内容上相同。关键是文案、格式和完整性准确，不要求人为制造差别。

### 9.4 完整性与分页

保留原 `source_version`、`export_version`、`next_query`、`exported_complete`、`displayed_complete`，新增或明确记录以下含义：

- 包选集完整，不代表包含全部历史执行。
- L2 完整，不代表其 L3 已展开。
- L3 描述完整，不代表原值已展示。
- 完整导出已生成，不代表模型已看完全部页。

默认页按完整请求对象／fragment／字段分块，尽量保留一次判断的上下文。同一个超大片段必须拆页时，每页带 record、fragment、invocation／pointer 身份；不能只返回一段脱离来源的数组。

`next_query` 原样携带所有选择、投影和视图；改选择就开始新查询。保持原运输容量，不通过提高上下文预算解决布局问题。

当前 `response()` 每次续页先重建 value、序列化和 fragments，应改为：首次生成绑定当前 stage/source/query 的导出与分块信息；同一查询续页复用它。复用只限当前阶段及该冻结查询，不缓存 prepare 后会改变的动态状态。

优先使用现有导出机制，在 Host 的阶段对象中保留很小的查询→导出身份映射，传给新建 Reader；不建立跨阶段数据库。CLI 没有 Host 内存状态时允许按原路径重新计算，不信任模型可写的 receipt。导出文件被修改、源绑定改变、请求参数不一致时拒绝或从权威来源重建；不能只因为某个 export 文件存在就跳过验证。

本轮只对纯immutable records／record_assets查询复用导出；混合sections、prepared、stage_status、materials、cases、tools或source等阶段资源时整体按原路径重新计算，避免初始source_version不能反映prepare动态变化的问题。Host映射只保存查询身份、源绑定、导出校验身份和分块位置，不另存一份完整业务数据。

## 10. 工具片段与当前候选的关联

### 10.1 通用记录包建立准确映射

组包时根据已有 invocation/version/scope/context 生成：

- accurate version → 当前包内 record／fragment。
- 原统计 condition／effect → 对应 fragment。
- execution／capture／invocation → 当前包内记录位置。

manifest 可以保存完整机器映射；L1 给能直接执行的工具选择请求，L2 含实际正文。模型不先读取 manifest。不能把原 `execution_stats/<version>/<goal>/<condition>` 逻辑标签继续伪装成可打开的文件路径。

### 10.2 阶段包关联当前候选

每个当前候选的阶段信息补充：准确 version、problem/epoch、已有 use_plan、问题来源记录入口、同版本历史真实调用入口、覆盖状态。

Host 从现有 `source_contexts`、冻结候选和记录映射生成，不让 Agent 写新来源报告。必须区分：

| 状态 | 意义 |
| --- | --- |
| `in_packet` | 当前包内有准确关联，可直接读取 |
| `outside_sample` | 原授权历史有来源／调用，本包未抽中 |
| `no_recorded_calls` | 在明确的完整授权历史范围内无调用记录 |
| `not_recorded` | 原始关联未记录，不能据此判断是否调用 |

问题来源不在本包时，保留原合法阶段资源入口或明确缺口，不为了“补链接”改变采样范围。多个工具共同产生一个 effect 时，链接指向共同片段，不能生成各工具独立因果结论。

## 11. 各阶段按什么顺序看材料

以下是现有阶段步骤内的普适引导，不增加新阶段或强制阅读次数。

| 阶段 | 初始已提供 | 需要补材料时 | L3 何时读 |
| --- | --- | --- | --- |
| A12 | 当前参考程序身份／官方结果、L1、短能力目录、完整来源目录概况、方向覆盖、前轮 Pool delta/notes | 先确定能力缺口、消费者和评价原理，再批量取相关片段／接口／公开 context；prepare 仍使用完整允许来源 | 具体输入形态、感知证据或数值疑问确实无法由 L2 解决时 |
| A3 | 完整冻结合同、评价说明、case 概况、上轮三个正式候选及必要冠军、短诊断 | 直接取相关 case、诊断、实现或方向片段，不每个内轮重读整个方向包 | 具体 case 的大输入或某次真实记录的附件确有必要时 |
| A4 | 完整当前业务源码、必要接口、候选完整合同／use_plan、短交接、候选证据关联 | 围绕具体集成／输入／消费／失败问题读片段；已有事实足够就直接设计程序 | 需要核对某个具体大值时；不要求每候选都读附件 |
| A5 | 原官方维护统计、当前波／历史范围、活动 Pool／候选、程序选择、已有 notes 和 L1 | 针对矛盾、共同 effect、缺证据查具体调用／实现 | 确有具体争议而正文不足时 |

A4 全业务源码、A3 完整冻结合同不会因分层又被藏起来。超大源码的现有显式不完整提示与准确完整读取入口保留；不能截断后仍写 complete=true。

A5 计数依据仍是原完整去重维护统计，不用抽样记录包重新估算。A12 不在确定问题前批量整理所有素材。任何阶段都不要求为了证明“看过包”而强制调用 packet_read。

## 12. 一并补齐已有反馈与交接缺口

### 12.1 Top1 短交接

修改 `controller.delivery_summaries()`：从已有 problem_state 和 search_exit 取 `known_issues`、`stop_reason`，和已有 version、use_plan、coverage 一起传给 A4/A5。已有判断标明来源，不能冒充正式测量。缺值明确未记录，不让 Agent 新写报告。

### 12.2 A3 指标与首屏

1. 在正式评分出口，从原完整 scored-quality 集合保存各 metric 的 present_n、missing_n 和已有有效数值统计。
2. 保留合法 0，缺失不补 0；不从抽样 diagnostics 推总体，不根据自然语言 applicability 缩分母。
3. 完整正式反馈保留在阶段资源。
4. 首屏只展示上一内轮三个已经正式评分的候选，以及需要比较的当前冠军；相同版本去重。失败提交单列，不能填成 0 分候选。初轮没有正式结果就明确没有。
5. 整组回滚时同时撤销该组展示统计，正式 score_q、READY、冠军选择不变。

### 12.3 历史源码

`services.packet()` 保留 `mount_current_program()` 的返回元数据；`views.task_packet()` 为原已授权 A3/A5 历史程序注册准确 program_id 对应 source ID，按程序去重。不因同名 policy.py 覆盖当前源码，不扩大 A12/A4 权限。

### 12.4 Pool 变化与拒绝候选

- 在原 maintenance_receipt 中追加 Host 从成功事务产生的简短 add/remove/replace 版本变化；下一 A12 直接收到。notes 现有传递继续保留，失败发布不能生成成功 delta。
- 被拒候选收据保存 candidate_index、candidate_name、error；合法 program_order 与物理 hash 不变。

### 12.5 A4 接口去重

首屏候选完整合同只展示一次。工具能力目录保留 alias/version、用途、签名和准确合同入口，不再重复整份候选输入输出。共同坐标定义统一显示一次；接口声明与完整合同依然可直接读取，不能靠删除必要接口节省 token。

## 13. 生产、存储、转移与验真的完整链

### 13.1 producer 出口

1. 可信终态成立后读取 monitor／context 一次，供 call_index 与公开内容生成共用。
2. 构造执行头、轻 timeline、原 scope/capture 关系和 L2 公开片段。
3. 通过统一 `record_content` 规划小值可读投影和 L3 资产；不运行新 checker，不作任务因果推断。
4. 最终可达资产按内容身份保存一次，public_trace 绑定 monitor SHA。
5. public_trace、资产和原证据纳入最终 trace 文件清单及 SHA。public_trace 不内嵌包含自己的最终 trace SHA。

producer 此时只登记与消费scope无关的原资产SHA、encoding、大小和物理来源。`global:Axx`、包内T/F映射、workspace路径在Rebuffer确定选集与scope后生成，不能让这些展示身份反向进入原资产SHA。

### 13.2 原评价出口

继续由原 effects.classify 产生准确 registry/epoch/contract/interpretation 绑定的公开效果；物理数据和评价解释分开。包只挂接已有评价，不新增科学测量。私有参考仍留受限存储。

评价阶段后来附加的 measurements、reason／error 和公开诊断值，同样经过统一大小规则；不能因为它们产生在 producer 之后就绕过分层。effect 身份、subjects、状态与来源关系仍留在 L2，大的业务测量值进入 L3。

A3 离线评分出口保存正式比较、metric 小统计与原诊断，进入阶段资源；不混入通用执行包。

### 13.3 Rebuffer 组包

1. 按原快照、scope 和稳定 RNG 选集。
2. global 优先使用已封存的公开内容和必要的小附件关系，不重新完整重建 monitor。
3. direction 按原 closure 选择调用、consumer、operation、capture 和 effects；先逐字段验证等价，再改成复用 producer 的关系表，不能为了复用丢失嵌套调用。
4. 生成固定 T/F 身份、工具映射和最终可达资产登记；生成 L1、L2 统计和正文。
5. 内容先发布，manifest 最后发布。所有消费者共用相同文件字节。
6. trace 选择与历史离线结果加载分开调用，避免只需要执行包时仍解码之后会丢弃的 offline results；保持原 RNG 选择语义。

当前history先抽trace，再用同一个RNG抽历史离线结果。拆分时必须传递trace采样之后的RNG状态或按原顺序执行共同选择函数；不能重新seed后直接抽results，否则72条离线结果集合会发生非预期变化。

### 13.4 I/O 优化的明确边界

当前 `checksums.py` 明确只允许一次 publication 内去重，不提供可信跨阶段验证缓存。因此，**不采用上一轮审计中笼统提出的“复用已有跨阶段 SHA 缓存”说法，也不新增仅凭 mtime/size 的跳过校验。**

本轮实施这些确定且简单的优化：

- 一次处理内按原资产身份去重 native.read、store_object、哈希及重复编码。
- 对同一个已验真字节缓冲直接计算并沿用本次操作的摘要，避免同一操作重新读同文件。
- 需要读取文件哈希时使用流式 hashing，避免 `read_bytes()` 将整附件再复制到内存。
- producer 已有公共内容时不重建全部 monitor；默认 records 不恢复任何 L3 数组。
- 保留跨阶段挂载／恢复的原可信验证边界。进入 L3 读取时仍按现有可信规则验证所选资产。

“默认 records 不读 L3”指 Reader 的业务加载／解码；阶段挂载的完整性验证可能仍读取 L3 原始字节。性能报告必须把两者分开，不能写成整个系统零附件 I/O。

本轮不承诺消除跨阶段全部 SHA 读取。先消除已证实的重复构造、重复解码与同一次处理重复资产；后续只有实测表明挂载验证是主要瓶颈时，才单独设计有明确可信保证的延迟验证。不能用弱化科学证据完整性换速度。

### 13.5 版本与恢复

- 记录内容 schema／layout revision 升级，阈值与投影实现进入身份。
- 采样规则本身不变，不为排版升级再改 sampling RNG 命名空间。
- 同快照新版包与旧包可有不同 packet_id，但冻结选集应在相同采样身份下保持一致。
- 更新运行协议和 stage runtime 源码身份；旧冻结包、旧阶段和旧收据不原地改写，也不静默续跑成新格式。
- 保留原 Reader 编码类型与权限；公共 RPC codec 本身不改语义。

## 14. 文件级实施清单

路径均相对于 `My_Project/`。新函数名称可按现有风格调整，但职责和接口行为不能遗漏。

| 文件／模块 | 必须执行的修改 |
| --- | --- |
| `policies/ours/tool_pool/record_content.py`（新增内部纯函数模块） | 单一字节阈值与布局版本；小值可读投影、累计大小、资产规划、类型与完整性描述；无阶段角色／Host 私有依赖 |
| `policies/ours/tool_pool/rebuffer.py` | L1/L2/L3实体输出；轻timeline；正确处理大字典/tuple/中文/长错误key；工具映射、资产登记；同次操作去重；只发布最终可达资产 |
| `policies/ours/tool_pool/native.py` | 单次 monitor 加载；复用统一投影；封存 public_trace 与资产，保持无循环 SHA |
| `policies/ours/tool_pool/views.py` | 紧凑L1首屏；候选来源关联；历史source注册；A4接口去重；直接L3查询；保留 direction closure 与原权限 |
| `policies/ours/tool_pool/packet_reader.py` | 新records选择语法、record_fields、record_assets；完整L2默认读取；显式L3；身份化分页；续页复用；同步CLI参数和help |
| `robolab/benchmark/stage_tools.py` | 同步两个参数及选择语法schema、描述、错误提示；当前阶段导出身份复用；两后端统一调用同一Reader |
| `policies/ours/tool_pool/agent.py` | 新纯函数依赖加入 runtime revision 和 standalone发布；首屏渲染；确保published Reader独立可用，不意外导入Host私有模块 |
| `policies/ours/tool_pool/services.py` | 记录包与阶段资源分流不变；保存历史源码元数据；当前候选映射；拒绝序号；分别请求trace与offline资源 |
| `policies/ours/tool_pool/records.py` | 原统计/抽样语义不变；为精确证据映射暴露原身份；旧evidence_ref不再充当可读文件入口 |
| `policies/ours/tool_pool/search.py` | 正式metric小统计；完整反馈与首屏比较分开；回滚同步；短交接已有状态可取得 |
| `policies/ours/tool_pool/validation.py` | 复用原候选合法性和固定分母；展示metric统计不改变aggregate/READY |
| `policies/ours/tool_pool/controller.py` | 补short handoff、Pool delta；保留已正确的best选择和恢复 |
| `policies/ours/tool_pool/pool.py` | 复用已有成功事务与前后版本，供Host生成delta；notes语义不改 |
| `policies/ours/tool_pool/checksums.py`、`storage.py` | 保留可信校验；必要时复用单次publication去重/流式哈希，不加跨阶段mtime缓存 |
| `policies/ours/tool_pool/prompts/common.md`＋四角色模板 | 替换已有材料说明；准确表达三层、full边界和各阶段读法，不叠加长规则 |
| `policies/ours/tool_pool/defaults.json`、相关configs/协议身份 | 显式版本化内容布局、Reader能力与运行边界；选择规则不变 |
| `scripts/ours/tests/test_execution_packages.py`＋现有Reader/feedback测试 | 下节行为验收；不只断言文件存在或新增字段名 |
| `scripts/ours/benchmark_r2_cpu.py` | 分测生产、初建、挂载、L2/L3、续页的读取/解码/大小；使用同冻结选集对照 |
| `OURS_IMPLEMENTATION_PLAN_new.md` | 合并本方案，修正文档中完成状态、full文案、旧章节引用和验证记录 |

特别检查 standalone 发布：`published_runtime_files()` 当前有显式白名单。新增共享纯函数后，只改 Host import 不够；模型工作区 Reader、CLI、两种后端都必须能导入同一实现。

## 15. 提示词的准确替换文本

替换 common 中现有“Execution records and stage resources”段，不在末尾追加另一套重复规则：

```text
The stage instructions and brief define this task. Execution packages contain
historical facts only. Compact batch results and record/tool locators are
already provided.

L1 contains batch facts, coverage and direct locators.
L2 contains trace or fragment inputs, outputs, ordinary numeric values,
observations, consumer actions and recorded evaluations.
L3 contains large values. Read an exact registered asset only when its content
is needed to resolve a concrete question.

Read known records, fragments or exact tool versions directly; batch independent
reads. You do not need to traverse every level or scan the whole package.
An ordinary record read, including full, keeps L3 references. Use record_assets
explicitly to read large values. Follow the returned query and page identity.
An exported file does not mean all its values have been displayed.

Absence from the sampled package does not establish absence from authorized
history. Current contracts, cases, source, candidate associations and formal
feedback are stage resources. Historical task text is not a current instruction.
No reading receipt or additional report is required.
```

各角色只在现有对应步骤补一句：

| 阶段 | 补充文本 |
| --- | --- |
| A12 | `After identifying the capability gap, consumer and evaluation principle, batch only the relevant evidence. Use authorized contexts for preparation; the sampled record package does not define the formal case set.` |
| A3 | `Start from the frozen contract and formal comparison. Read exact cases, diagnostics or direction fragments for a concrete implementation question; do not reread the full direction package each inner round.` |
| A4 | `Use the supplied candidate associations to resolve concrete input, integration or failure questions. A record read is optional when the supplied code, contracts and facts already resolve them.` |
| A5 | `Use the official maintenance statistics for counts and coverage. Inspect linked fragments for contradictions or uncertainty; sampled records do not replace those statistics.` |

同时更新 `packet_reader.py` 模块说明、CLI help、StageTools schema、`views.render_brief()` 末尾目前笼统的“full=true exports original large values”，使其与第9节一致。任何一个入口仍承诺自动展开全部资产，都算未完成。

## 16. 按依赖实施与验收

### 16.1 实施顺序

1. **内容规则与实体包：**先完成共享投影、L1/L2/L3、轻timeline、资产登记及新增大值反例。
2. **直接读取与导航：**完成records工具版本入口、record_fields、record_assets、候选关联、权限和分页。
3. **阶段反馈与收据：**补交接、metric汇总、历史source、Pool delta、拒绝序号及首屏去重。
4. **I/O与文案同步：**去同次重复读，保留验真；两后端、CLI、提示、规范统一。
5. **工程与真实验收：**先CPU及同选集成本对照，再跑原配置真实任务；不要用旧版测试数证明新实现已通过。

### 16.2 必须通过的行为测试

| 类别 | 验收要求 |
| --- | --- |
| 小值 | 位置、四元数、4×4矩阵默认完整可读；无npy base64，无强制sample |
| 类型 | float32/64、tuple、复数、非有限值、空数组、0/false/null/缺失保持语义 |
| 阈值边界 | 8192 bytes和256元素边界稳定；可读展开变大时进入L3；不同role不能改变分层 |
| 累计大值 | 大字典、2048项list/tuple、混合对象、深树和中文按字节正确外置 |
| 大key | 长error不成为L1/L2统计大key，完整error仍可读取 |
| 父子资产 | 父整体外置不产生L3套L3；只去掉无其他引用的子资产 |
| 关系结构 | timeline变轻后调用、嵌套、scope、operations、capture、subjects和效果逐字段对账 |
| 同次去重 | 同资产20次出现只发布一次、同次源字节只读取一次；统计不随展示次数增加 |
| 首屏 | 无原始大值、逐seed长列表、全部goal conditions；保留实际批次事实和准确定位 |
| L2直达 | 已知fragment一次返回完整常规I/O、观察、操作和effects，不需先读trace目录 |
| 版本入口 | 准确version一次返回包内匹配正文；共同fragment去重；不按alias猜测 |
| 字段投影 | JSON Pointer转义、索引、缺键错误、空值正确；不支持任意表达式或路径 |
| L3按需 | records默认与full都不业务加载L3；asset描述不解码；full只处理明确选择的资产 |
| 大文件呈现 | 图像/巨大点云不转成首屏base64；完整文件可授权取得，预览不冒充原值 |
| scope与SHA | 跨scope、未登记ID、路径穿越、symlink、篡改拒绝；同SHA不自动授权 |
| 分页 | 无丢失/重复，每页有来源身份，next_query保留全部参数；更改查询不复用旧页 |
| 导出复用 | 当前查询续页不重复解码/重建完整业务结果；源或导出变更仍被检测 |
| 动态混合查询 | 混合阶段资源时绕过导出复用；prepare前后状态正确，不命中旧导出 |
| 重叠选择 | trace、fragment、工具选择重叠时正文不重复；selection_matches和字段来源完整 |
| 兼容入口 | 原sections/tools/source/cases/materials及旧records调用仍可用；CLI与两后端同义 |
| 快照复用 | 相同snapshot/scope/seed跨阶段内容一致；新布局不改变原采样选择 |
| stage独立 | prompt、best、Pool、feedback变化不改包；方向包不混问题私有case |
| Top1交接 | 原known_issues/stop_reason准确传递，缺失明确，不新增Agent报告 |
| A3反馈 | 固定分母、0/null、缺测统计、回滚、上一内轮三候选及冠军去重准确 |
| 历史源码 | 授权历史program准确可查，同名文件不碰撞，不扩权限 |
| Pool/拒绝收据 | 成功事务delta准确、失败不伪造；拒绝候选编号保留且不进入bundle hash |
| 选择回归 | 保留本轮序号决胜、跨轮同分换新、缓存参选、双恢复、success-only validation、唯一held-out |

### 16.3 效率测量必须分开

使用同一冻结选集比较旧布局与新布局，至少测：

- producer 新增整理耗时、CPU和峰值内存。
- 首次组包／已有包挂载的文件读取数、字节、哈希字节与数组恢复次数。
- L1首屏字符／实际模型输入token；不得用文件字节直接换算token。
- 两个失败片段、一个工具版本、一项字段、一个L3资产、下一页的实际请求与返回体积。
- 普通L2请求不因点云体积增加而解码点云；完整性验证I/O另列。
- A3首屏是否只随本轮必要比较增长，不随全部内轮历史重复膨胀。

最后用真实实验统计 response_id 去重后的输入、命中／未命中、输出、推理、调用次数、墙钟和成功率。修复材料读取不自动等于策略成功率提升；两者分别报告。

上轮审计实际是41项针对性测试中40通过、1项隔离环境错误，本文件的新设计没有因此获得“已测试通过”资格。实施后在项目支持环境重跑，包括原未完成的Builder隔离路径。

## 17. 完成标准

这轮的完成标准是：Agent 初始能知道整体结果与准确入口；选择某条记录后直接看见常规业务数值；只有确实需要大内容时才进入L3；工具／候选证据不需要猜路径，关系和科学身份不因展示优化改变。

Codex 实施时逐项交付代码、相关行为测试、同选集成本对照和唯一规范更新。保留已经正确的程序演化选择与科学验证，不把本次工作扩大成新的Agent架构重构。
