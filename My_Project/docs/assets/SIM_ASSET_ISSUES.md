# 单 skill 仿真资产与参数问题记录

<a id="stable-assets"></a>

## 单技能与放置资产复核 · 2026-12-18

| 任务 | 已确认现象与处理 | 后续复测 |
|---|---|---|
| 02、14、19 | 自由刚体会落座。改从 PhysX 当前位姿测距，静置两秒水平净位移最大约 7.89、0.04、9.70 mm | 移动目标，对比刚体位置、回调和 reset 后读数 |
| 05、11、17 | 原有 30 个初态超出关闭线，已按绝对开度重采样 | 验证限位侧、滑轨投影和随机区间 |
| 15 | 下层有前挡板。上层三个横向位置未检出空气墙，实测层板约 0.9915 m，杯底稳定约 0.9908 m。要求在柜内且在该层板上 | 保留柜顶、前缘滑出、内部静置对照。抽测不能覆盖全部进柜姿态 |
| 16 | 顶板与内壁净空检查后共调整 17 个 seed。只检查顶板时曾出现杯子被侧壁弹起。修订后 48 场最小净空 20.06 mm | 核验夹取空间和两秒静置，净空不能替代实际抓取 |
| 30 | 家具整体最高点高于桌面约 6.3 cm，已改用桌面板 E_part2_4 | 桌面中心、边缘及悬空反例 |

[逐 seed 复核](../../main_results/single_skill_audit_20261218/revised_seeds.csv) · [仿真摘录](../../main_results/single_skill_audit_20261218/revised_probes.txt) · [当前判定规则](../benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)


> 2026-12-03 复核：本文件记录历史资产疑点和独立修复证据，不将旧“当前”字样视为实时运行状态。下文 `outputs/ours_single_skill24_privileged_20261014_0058/` 属于顶部归档内历史路径；正文已标缺失的证据保持缺失，未重新测量。已修复的接口项、待排查的资产项及未决定的判定提案保持各自状态，不能互相替代验收。

2026-11-25 归档位置。下文提及的 2026-10-14 旧 Ours 单技能实验已从历史隔离区移出，归档内保留了清理时仍存在的原始目录结构。旧路径可按同名实验目录在压缩包内查找。[历史实验归档](/data-training/lyt/outputs/retired_runs_20261125_TIbBPQ/20_ours_single_skill24_privileged_20261014_0058.tar.zst)

更新：2026-10-22（新增组合任务只读诊断；2026-10-17现存证据与引用复核保留原范围）。用于后续单独修复仿真端；原资产、主评测路径、共享物理配置及成功判据未改。独立优化候选的验收结果与原资产疑点分开记录。

记录保留说明：按要求一次性清理废弃 Ours 运行后，本文部分旧实验路径已不再存在。历史测量数值和归因范围保留于本文，选中代码、实现及部分结果摘要压缩保存在 `outputs/ours_single_skill24_privileged_20261014_0058/audit/retired_ours_compact_outcomes_20261016.tar.gz`；该压缩包不包含全部旧原生轨迹，不能据此声称仍可完整回放旧诊断。后续修复应重新采样确认。当前033和资产优化目录的证据保留。

2026-10-17逐项核对了原有23条路径引用：9条存在、4条是路径模板，另10条历史具体路径已清理且不在压缩包中。后10条仅作历史摘要，不能当成仍可独立复核的原始证据。清单、现存033日志、接触不可用记录及腕关节新案例的原文件SHA见 当前证据复核（历史路径当前缺失：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/audit/asset_issue_evidence_current.json`）。本次没有重新运行已删除的历史对照。

## 归因规则

资产/仿真问题、策略问题、接口问题分别记录。成功率低、抓取失败、单侧接触、动作没有进展，都不足以直接认定资产有问题。

- **已确认资产问题**：独立于候选策略的物理对照可重复复现，并定位到碰撞形状、关节、质量/重力、摩擦或驱动配置。记录原始读数、资产路径、种子和对照。
- **待排查**：有异常现象，但尚未排除错误抓取姿态、机器人碰撞、释放时残留运动等原因。不能算作资产故障。
- **策略问题**：定位、姿态、停靠、路径或停止条件有明确错误。留在策略验证记录，不要求资产配合错误策略。
- **接口问题**：陈旧读数、数据来源误标、推算冒充真值等。修复接口，不能记到资产头上。

“卡住”在此前日志中的含义是连续接触动作没有明显关节进展；它可能来自错误作用点、受限的手臂姿态、碰撞或资产约束，不能单凭这个现象归因。

“回弹”必须区分碰撞冲量/释放后的惯性与无接触静置后的自动回位。后者若可重复且任务不应有自动回位，应检查关节 drive、限位、重力耦合等资产/仿真设置。此前任务验证**没有证实**无接触自动回位；“回弹”是待检验假设，不是已观察到的结论。

## 已确认的资产故障

目前没有足够对照证据确认任何资产故障。不能把下面待排查项当作已确认问题。

## 已确认的仿真设置/后端能力限制

这些是本次实际 IsaacSim 日志给出的设置限制；尚未证明它们造成某次任务失败。

### S-001：独立刚体关节的 joint friction 属性不生效

- Task31 的 `E_door_7/RevoluteJoint`：PhysX 日志明确提示 joint friction 只应用于 articulation 中的关节。
- 当前可核对证据：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/ours/tasks/task_06_open_doorA1/executions/validation/initial_000/seed_05/attempts/001/runner.log` 第158行，时间 `2026-10-16T03:21:41Z`；seed5–8均有同类原生警告。上述复核JSON保存四份日志SHA。旧 `outputs/ours_privileged_truth_hardening_20261013/door.log` 已清理。
- 结论范围：不能把该 USD 属性直接当成此独立关节的有效运行时摩擦。尚未核定其非零配置值，也没有据此认定门会回位或操作失败。
- 后续修复：若任务依赖这种摩擦设置，应核对资产组织方式和受支持的阻尼/摩擦实现；本轮不修改。

### S-002：当前 GPU 运行忽略 CCD 开启请求

- 同次启动日志明确提示 `CCD is not supported on GPU, ignoring request to enable it`。
- 共享环境配置 `robolab/core/environments/base.py` 请求 `enable_ccd=True`；本轮未修改。
- 当前可核对证据：S-001所列033的seed5日志第143行，时间 `2026-10-16T03:21:39Z`；seed5–8均有该警告。原先引用的旧 `door.log` 已清理。
- 结论范围：不能声称此次运行已有有效连续碰撞检测；尚未观察到穿透，也没有将滑落归因于此设置。
- 后续修复：核对该 IsaacSim/PhysX GPU 模式支持的碰撞检测设置与步长；由用户另行处理。

### S-003：Task01 静态盘子的 GPU 接触过滤读数受后端限制

- 资产 prim：`/World/envs/env_0/scene/kitchen/model_plate/E_body_92`；四个开发 seed 的真实运行都出现 `GPU contact filter for collider ... is not supported` 警告。
- 证据：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/023_full_development_seeds_and_evolution_stop/diagnostics/four_seed_native/ours/tasks/task_03_banana_plate/executions/initial/initial_000/seed_01/attempts/001/runner.log`，其余 seed 对应同级文件。四份 `oracle/run/ours_privileged/index.json` 的盘子配对力矩阵均为零。
- 资产设置：任务的优化场景明确移除该盘子的 `PhysicsRigidBodyAPI`，物理报告将其列为静态目标。这本身符合任务设计，不能认定盘子损坏；也没有证据证明该警告导致抓取或放置失败。
- 接口风险：当前配对力读取只核对配置与张量尺寸。对于原生后端报告不支持的 filter，零值不能作为无接触证据；需要核对运行时原生 filter 绑定。官方 [RigidContactView API](https://docs.omniverse.nvidia.com/kit/docs/omni_physics/107.3/extensions/runtime/source/omni.physics.tensors/docs/api/python.html#omni.physics.tensors.impl.api.RigidContactView.get_contact_force_matrix) 要求有效的 filter prim。
- 独立核对：`outputs/ours_single_skill24_privileged_20261014_0058/diagnostics/contact_filter_binding/`，在 GPU 5 的独立环境被动读取盘子与香蕉的 USD 刚体属性、原生对象类型、原生 filter 路径和力矩阵；原生对象类型实测：盘子为 `ObjectType.Invalid`，香蕉为 `ObjectType.RigidBody`；原生 filter 路径存在且张量尺寸正常仍不能保证 GPU 静态配对受支持。
- 归因状态：已确认后端警告，接口已按原生 GPU 对象类型加可用性检查，独立真实仿真 `diagnostics/contact_filter_binding_hardened/report.json` 验证盘子的 force/points 明确不可用，香蕉的两类读数保留。此对照没有主动制造正接触，不是接触力全场景准确性的证明。资产保持不变；不能把此项归为夹持姿态失败或资产不可操作。
- 2026-10-15 Task16 补充：GPU 接触过滤同样报告粉色盒子的 `model_pinkstoragebox/E_body_7` 和餐桌 `furnished_living_and_dining/dining_table` 不受支持。新接口对夹爪与 `box`、`table` 的 force/points 查询返回 `contact_filter_unavailable`，没有将零张量当成已认证的无接触。证据为 `outputs/ours_single_skill24_privileged_20261014_0058/revisions/028_navigation_model_preload/ours/tasks/task_04_bowl_basket/executions/initial/initial_000/seed_01/attempts/001/runner.log` 及同次 `oracle/run/ours_privileged/index.json`。这是同类后端读取限制；未据此认定盒子、餐桌或抓取策略失效。
- 现存033边界读取复核：Task01第一轮骨架seed1的终态记录中，`left_gripper/plate` 的forces与points都明确返回 `contact_filter_unavailable`，未返回已认证的零接触。现存原生index路径、两条原始查询及SHA见上述当前证据复核JSON。旧023/028及独立hardened对照路径只保留为历史来源，不冒称其原始文件仍在。

## 待排查项

### 2026-10-22：组合30的主要桌面与放置判定参考不一致

当前共享几何代码下，任务30原seed1主要向上桌面约在0.79784m。
v434原生记录中，Fanta已释放并直立于桌面；第1000步保存的物体底部约0.797m、
线速度约0.00073m/s。按现有目标坐标系重算，XY与速度条件通过，高度条件失败，
最低接受位置仍高约4.35cm。记录截至第1000步，原生终态第1019步；没有将这条
中间记录冒充精确终态，也没有以未保存的接触力断言释放条件。

这是判定参考与正常桌面放置的差异证据，不能直接归为碰撞资产损坏。
当前正式任务仍保留原判定，旧结果0/2不改标。独立候选只让任务30改用自动提取的
主要桌面参考，保留原2cm高度容差、XY、速度、释放和依赖条件；需用户决定后再统一
应用并重新评测。隔离检查不代表已经部署或获得任务成功。

证据：记录因素核对（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_formal_600s_20261021_0015/diagnostics/desk_support_current_runtime/native_recorded_factors.json`）、
独立补丁（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_formal_600s_20261021_0015/proposed_task30_support_reference/review.patch`）、
隔离检查（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_formal_600s_20261021_0015/proposed_task30_support_reference/validation.json`）。
宿主诊断数据和参考提取均不提供给manual或agent。

### 2026-10-22：组合29与单skill35微波炉的只读对照

已核对两次正式原生运行实际加载的原始 seed2 场景。微波炉角向驱动阻尼均为2、
最大力均为5；组合场景刚度为0.1、单skill为0，单skill另显式设置门体角阻尼10，
组合场景未写该属性。两场景的关节局部旋转和上下限读数不同，但活动范围均为110°，
不能把 seed 坐标系差异直接当作限位故障。单skill额外写出的 joint friction 是否有效，
仍受下述独立刚体后端限制约束。

这些是配置差异，尚未证明导致失败。组合29当前原seed2在把手定位/接触阶段未开门，
之后实际耗尽600s策略预算；不能用单skill旧15/16成绩证明相同代码在组合场景也已
验证可行，也不能只凭此对照修改资产。当前优先修正初始公开视野的裁切问题。
正式资产、物理和判定均未因这次检查改变，宿主诊断数据不传给manual程序。

完整对照含 `drive:*` 属性，以
comparison_v2.json（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_formal_600s_20261021_0015/diagnostics/microwave_single_combo_assets/comparison_v2.json`）
为准；同目录初版仅覆盖physics/physx属性，缺少drive字段，保留但不作为完整驱动对照。
这次检查未比较完整网格顶点，也不证明接触求解行为相同。

### 2026-10-22：组合33柜门驱动与单skill对照（尚未确认资产故障）

只读核对原seed1：组合33和单skill33均加载MUSKEN模型，但角向驱动分别为
阻尼30/刚度1与阻尼2/刚度0，最大力均为5，限位行程均为90°。单skill31的
OLDERDALEN模型同样为阻尼2/刚度0。局部参考旋转与限位端点的差异须考虑
各seed坐标系，不能解释成53°处有硬限位；静态属性也不能单独证明滑脱原因。
组合manual按公开蓝色柜子观测复用了green策略，语义名称不代表底层资产相同。

原生job366/v443与job370/v447分别为正常失败和600s超时；门相对首次记录的
最大旋转约53°和35°，不是独立重建的闭合参考角。后者将开门采样弦长减半，
但两次各6次navigate_to_pose调用分别合计约117s和255s，存在明显耗时波动，
不能将差异全归给采样，也不能称已经测得纯代码省时或资产故障。

证据见只读资产及调用耗时审计（历史路径当前缺失：`/data-training/lyt/outputs/manual_combo_formal_600s_20261021_0015/diagnostics/combo33_asset_and_timing/audit.json`）。
资产、公开工具和成功判定未改，宿主数据不提供给manual程序。同v447代码另排
900s时间诊断，单独记录、不计入600s正式验收，见同目录time_budget_control_queue.json。

后续900s诊断正常返回失败，最大相对首次记录旋转约49°；没有证明加时解决开门。
已定位一个独立的代码衔接遗漏：组合旧observe_door会调用公开门板正面提取，
独立green组件的适配器却直接返回整柜点云。对已记录原seed1公开观测使用同一
生产正面函数，估计门轴到记录门轴的距离约54mm降至5.5mm，详见同目录
front_face_replay.json。记录真值仅用于宿主诊断；v452仅补公共点云处理调用，
资产与判定未改，原生完整任务效果待测。此项明确属于代码路径遗漏，不能记为
已经确认的资产故障，也不代表驱动参数差异已被完整排除。

### P-001：碗、苹果的高密度表面网格与重复证据保存开销

- 2026-10-15 只读检查：029 实验的 527 份原始 `ours_privileged/index.json`（排除 agent 工作区发布副本，运行中统计会继续增长）。完整表面查询发生 `evidence_budget` 的目标为 Task16 的 `bowl`（16 次）、Task48 的 `target`（44 次）、Task42 的 `target`（14 次）；这些目标在同批记录中也有成功读取。此统计不代表尚未执行任务的覆盖情况。
- 碗源网格：`assets/extwin/pnp_objects/Bowl_B07YZ5XG5T_Green/resource/v_69323/link_0.usd`，`/root/E_Bowl_B07YZ5XG5T_Green001_2/P_29173F0CFBDC4D85`。748,629 个顶点、249,543 个三角面，精确相同坐标去重后为 125,376 个位置。一次接口返回的主要数组约 47.60 MiB。资产入口检查其碰撞启用、近似为 `convexDecomposition`；任务 override 后的运行时物理仍需另行核对。
- 苹果源网格：`assets/extwin/pnp_objects/apple_003/resource/v_69323/link_0.usd`，`/root/E_apple_001_apple_001_2/P_C31E69E5340BCBE6`。1,499,982 个顶点、499,994 个三角面，精确相同坐标去重后为 249,999 个位置。一次主要数组约 95.37 MiB。资产入口中该视觉网格碰撞关闭；另有 162 顶点、320 面的 `apple_collision`，碰撞启用、近似为 `convexHull`。
- 预算含义：`FactRecorder.max_bytes` 默认 256 MiB，是整份执行记录累计预算；准入比较已保存文件字节数与本次未压缩数据大小之和。不是单个资产超过 256 MiB，也不是 agent 文本上下文过长。反复保存刚性资产的完整表面会消耗预算；此问题兼有资产复杂度与代码保存方式两个来源。
- 建议：复制为独立资产版本/override 后先优化苹果视觉网格；碗需要保留内外表面、碗口与夹持部位并验证碰撞。仅焊接同坐标顶点不一定能保留法线、UV 接缝和材质分组；必须配套重映射。真正减面会改变几何，须按误差验证，不可把近似网格冒充原网格的精确真值。接口仍应返回当前加载资产的真实网格。保存侧可另外考虑局部静态网格只保存一次，各时刻保留真实变换；尚未实施。
- 结论范围：已确认源网格规模和预算拒绝，未测量其单独造成的仿真帧率下降比例，也未认定抓取失败由该问题导致。本次没有修改任何资产或当前运行代码。
- 原始统计：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/029_aggregate_selection_generation_fallback/audit/surface_geometry_budget_inventory.json`；只读 USD 检查：同目录 `surface_geometry_source_asset_inspection.json`。

### P-002：单 skill24 共享视觉/碰撞几何过重及离线准备方案

- 033 全24场景最终USD组合只读审计完成，包括active prim、instance proxy、继承visibility/purpose和启用碰撞；源文件检查前后大小/mtime未变。每场景视觉原网格约90.5万–146.6万三角面，启用碰撞的输入原网格约90.1万–120.5万；不能把后者当作最终PhysX凸包面数/SDF内存。
- 新增重点：Task07杯249,614面、Task19杯249,595面，均共用视觉mesh做凸分解；碗在Task16/48最终场景同样共用249,543面mesh做凸分解。两杯的主要完整表面接口数组也约47.6 MiB；尚未由本项证明两杯发生过预算拒绝。
- 全24场景共享茶几 `assets/extwin/tea table009/resource/v_0/link_0.usd`：26个mesh共273,022三角面，均启用SDF；六个把手各44,611面，合计267,666面。单把手128,078个点仅11,300或11,633种精确坐标，需属性感知去冗余，不能直接焊接UV/法线接缝。沙发 `settee007` 共169,964面/12个SDF；客厅灯 `light_living` 共124,860面/5个凸包输入。全场景共同开销比只优化一个任务目标更值得优先评估。
- **修正源配置与最终配置的区别**：苹果仍是独立162点/320面collider；源入口是convexHull，但Task42/47 override后为convexDecomposition，Task44保持convexHull。当前没有同一配置重复加载生成不同凸包的证据，不能把任务间配置差异叫随机碰撞。
- 当前安装omni.physx 107.3.18，官方107.3文档确认存在本地cooking缓存；未命中才需计算。项目没有显式配置相关选项，本次未读取活进程最终缓存设置或命中率，不能说每次重算。少量源mesh带physxCookedData buffer属性不证明当前版本可复用；重点碗、杯、苹果collider未见该属性，也不排除本机缓存已经存在。
- 建议建立独立新资产版本：离线生成显式低面数碰撞mesh/凸包集合、记录参数/版本/缩放指纹并预热缓存，再独立做视觉减面；不要把旧版“Save cooked data to USD”作为唯一保证，Fabric和版本有兼容限制。明确凸包集合可避免每次对整件高面网格重新做凹形分解，但引擎基础cooking或缓存加载仍存在。静态家具可评估低面三角代理，碗/杯/把手必须保留开口、薄壁和夹爪空间，不能一律单凸包或包围盒。
- 减面是近似，尚未验证“仿真完全不受影响”。需分别核对最终碰撞形状、质量/惯量、接触偏移、相机RGB/深度、抓取保持/释放、关节运动、容器放置与导航障碍，并测加载/仿真耗时。此项是复杂度优化机会，不是已确认导致任务失败的资产故障。当前评测仍使用原资产，未热替换。
- 完整逐任务、逐mesh、共享源文件及优化顺序：SCENE_MESH_AUDIT.md（历史路径当前缺失：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/audit/SCENE_MESH_AUDIT.md`）；同目录 `scene_mesh_inventory.json` 和 `scene_mesh_summary.json`。审计不含另行生成的机器人和各seed运行时修改。

### P-003：独立几何优化的原生碰撞复用与拒绝项

- 用户于2026-10-15授权优化单skill24及组合10资产。独立版本：`assets/geometry_optimized_20261015`；原资产未覆盖，当前033评测仍使用原场景。456项当前原任务/seed清单/base与seed场景SHA核对全部一致，外部重网格源文件SHA也在构建前后核对。
- 视觉候选：苹果499,994→20,000面，碗249,543→19,999面，两杯249,614/249,595→40,000/39,999面，组合任务洗发水410,576→20,000面、红薯229,138→20,000面。保留纹理坐标、法线及材质引用；双向表面采样通过误差限制，不宣称为严格Hausdorff上界。
- 茶几六把手未强行减面：坐标拓扑中存在较多非流形连接，QEM未通过保持拓扑的检查。采用逐面位置/法线/UV保持不变的索引压缩，单把手点数128,078→约24,700，面数44,611保留；这不是将模型操作失败归因为资产故障。
- 真实IsaacSim原生读取16组凸表示，其中14组在优化场景中重新cooking后通过1微米世界尺度的凸平面误差检查。碗32个凸包/638顶点、杯子各32个凸包/479或578顶点，替代其约25万面碰撞输入；其形状来源是原资产已有PhysX表示，不是新算法猜出的作用点/碰撞答案。
- 拒绝项：组合任务的`model_drink065/.../P_a3ef22e3f5948dd5`和`model_snack025/.../P_1ccf1c4d73551ec9`，重新凸包cooking丢掉少量顶点，最大差异分别约0.675毫米、0.488毫米。未采用这些显式凸包替换，保留原碰撞points/indices及配置。原始16组检查报告保留，不将排除后14组通过冒充16组通过。
- 经验：即使表面几何完全相同，points去重/索引重排也可能影响近似cooking。当前未烘焙碰撞保留原始输入缓冲，包括SDF；仅优化视觉，不能把坐标等价当成物理等价。
- 已完成全部34场景、544个seed的组合静态校验，另行检查全部34场景的法线/UV数量、索引、继承物理材质与碰撞关系，无新增结构问题。最终烘焙版碗的真实机器人环境对照：reset+120控制步、三路RGB/深度均正常，最终位置差约0.036毫米、朝向差约0.090°（归一化记录的float32四元数后比较旋转）；Task07杯的静置位姿与原版相同。此前未烘焙的试验版碗位姿差较大，该试验记录单独保留，不能混入最终版本验收。
- 组合29红薯一次对照的静置终态相差约1.267毫米、1.529°。仅凭一次对照不能判定是优化导致还是仿真重复波动；已排入同一卡上两轮原版/优化版重复检查，期间该版本仍不发布替换。这个观察不构成原资产故障结论。
- 归因状态：这是优化候选及其拒绝条件，不是已确认原资产故障。全部34任务真实环境队列仍在执行，后续需补代表性交互验证；尚不能宣称全任务成功率不受影响或已测出稳定帧率提升。
- 证据：`outputs/ours_asset_optimization_20261015/native_collision/reload_report.json`、`approved_reload_report.json`、`composition_verification.json`、`native_validation_queue.json`；构建清单和独立benchmark任务目录位于新资产版本内。

### P-004：优化候选改变自动推导的质心/惯量，未发布

- 范围：独立几何优化候选 `assets/geometry_optimized_20261015`，不是原资产缺陷，也没有进入当前033主评测。34/34原版/候选真实环境加载、步进、相机检查通过，只代表smoke通过。
- 原生复测：组合29红薯原版和候选质量均为0.1699204147 kg；候选惯量张量最大绝对差约2.19e-7 kg·m²，原生质心位置也发生变化。两次配对静置位置差均约1.2666毫米，因此不能把该差异直接归为随机波动。
- 原因范围：把单个自动分解碰撞网格换成显式多凸包，即使重加载凸表面误差在1微米内、原USD物理属性未改，也不足以保证引擎自动推导的质量分布一致。当前已确认候选的原生质量分布变化；尚不能认定它是全部终态差异的唯一原因。
- 隔离修正探针：从原版真实环境读取质量、完整惯量张量及质心/主轴；转换为显式MassAPI后单独重加载。红薯原生质量、质心读数相同，惯量张量差降到1.46e-11 kg·m²；静置位置差约0.043毫米，但朝向仍差约1.362°，不能宣称轨迹逐位相同或完成行为验收。
- 后续第二版使用原始PhysX属性查询直接返回的主惯量与主轴，不从float32完整惯量矩阵反推。组合29真实环境核对的质量/质心一致，红薯位置和旋转终态与原版都相同；初次探针的数值反推和第二版直接导出不能混为同一种处理。第二版保留45条动态刚体原生质量分布记录；20条kinematic记录保持原配置，不用其tensor默认质量做动态质量分布验收。
- 处理：已停止资产控制队列后续公开策略测试，候选不得默认替换；保留全部原始测量，新增原生质量分布导出及其运行时核对。后续版本必须先通过质量分布和碰撞检查，再重新进行交互对照。若无法可靠保持，保留该碰撞的原始表示。
- 证据：`outputs/ours_asset_optimization_20261015/settling_repeats/combo_29/repeat_1/{baseline,optimized}/report.json`、`mass_preservation_prototype/{combo29.usda,native/report.json}`、`public_policy_controls_before_dynamics_review.json`。

### P-005：v3优化候选仍为纯视觉父网格分配额外原生shape

- 这是独立资产优化候选的问题，不是原资产缺陷，主033未使用该候选。
- Task16同GPU真实环境原版碗的 `RigidBodyView.max_shapes=32`，v3为64；烘焙文件本身只有32个凸包。两侧每个shape的摩擦/恢复系数均为 `(0.5,0.5,0)`，contact offset均为 `0.0013625002466 m`，rest offset均为0；机器人41个shape及其接触参数完全相同。
- v3视觉父mesh仍保留CollisionAPI，只把collisionEnabled写为false，下面又添加32个显式烘焙shape。额外shape是否参与接触尚未单独证明，不能直接写成“双倍接触力”；但不能仅凭质量、射线和扫掠通过就认定接触表示已保持一致。
- 已暂停后续接触参数队列，不发布v3。隔离探针对纯视觉父mesh彻底移除CollisionAPI，保留原32个烘焙凸包，再检查原生shape数、接触参数、质量和固定射线/球扫掠。不修改原资产、仿真端或主评测。
- 隔离探针 `_02` 真实通过：碗恢复32个shape、机器人仍41个，全部原生接触参数与原版逐项一致，质量、静置状态和射线/球扫掠仍通过。第一次探针缺少USD default prim，在创建环境前失败，原记录保留；第二次显式保留原default prim和单位。修正已进入独立v4，其34场景/544seed静态检查通过；v4首个完整碗原生对照也已通过，其余场景继续。该结果仍不证明v3额外shape必然参与接触或产生双倍力。
- 证据：`outputs/ours_asset_optimization_20261015/v3/contact_property_acceptance.json`、`native_contact_parameters/task_04_bowl_basket/{baseline,optimized}/native_contact_properties.json`、`probes/bowl_visual_without_collision_api*`。

### P-006：烘焙凸包改变自动contact offset，形状一致不足以保证接触参数一致

- 这是独立优化候选v4的问题，主033仍用原资产。Task07杯子原版/候选均32个shape，摩擦/恢复系数均为 `(1.5,1.2000000477,0)`，rest offset均0，但原生contact offset从 `0.0016210856847465038 m` 变为 `0.0013625002466142178 m`；机器人41个shape参数未变。质量、射线和球扫掠通过不能覆盖此问题。
- 原因范围：原USD未显式给出该contact offset。NVIDIA说明默认值会按几何尺寸、重力和仿真步长自动生成；把一个分解mesh换成多个独立凸包后，不能只复制原USD已写出的参数就认定有效参数保持一致。官方说明：<https://docs.omniverse.nvidia.com/kit/docs/omni_physics/latest/dev_guide/rigid_bodies_articulations/collision.html>。
- 隔离修正真实通过：直接读取原版的原生contact/rest offset，给32个凸包显式写入相同值并应用PhysxCollisionAPI；杯子和机器人全部原生接触参数与原版逐项一致，质量/表面检查仍通过。不从几何经验公式反推这个值。
- 后续构建只接受带有原版原生参数来源、单碰撞mesh及shape数核对的烘焙结果。静态物体等当前无法得到可靠原生参数的表示保留原碰撞prim/数组/设置，只简化视觉；不猜测参数，也不调宽容差。原生参数保真独立于原生凸几何与质量分布保真。
- 证据：`outputs/ours_asset_optimization_20261015/v4/native/task_15_cup_opened_cabinet/{baseline_contact,optimized}/native_contact_properties.json`、`v4/probes/cup_original_native_offsets_native/`、`v4/native_bake_body_coverage.json`。当前v4队列已停止并保留失败，剩余原版参数采集单独运行。

### P-007：视觉简化会改变部分任务谓词使用的凸包顶点均值

- 独立v5使用生产 `_read_local_mesh_points` 的实际函数代码，对34个基础场景69个MOVABLE/TARGETS实体做完整组合检查。21个实体的凸包顶点均值变化超过0.1微米；最大为Task07杯子约8.951 mm。该杯子的AABB坐标最大只变化约0.0234 mm，说明形状近似误差小不代表顶点均值稳定。
- 这是优化候选的评测兼容性风险，不是原资产物理故障。任务使用的谓词不同：Task07用 `into_container_below_rim` 的OBB检查，不能把其8.951 mm凸包均值变化直接当成成功判据已变化；Task01的 `into_container`、Task19/16等 `out_of_container_onto_surface` 会经过凸包判断，需要分别核对。未证明某条实际轨迹因此改变最终任务结果。
- 原生质量、接触参数、固定射线/球扫掠检查与此项独立；即使它们全部通过，也不能声称优化资产对评测语义完全等价。没有修改共享谓词、原资产或主033路径，没有通过放宽判定来掩盖差异。
- 状态：需解决或明确验证谓词几何兼容性后才能替换默认资产。当前优化版仅独立测试。完整实体数据：`outputs/ours_asset_optimization_20261015/v5/task_predicate_geometry_review.json`；记录生产读取代码SHA、完整实体凸包均值/体积/AABB变化。它覆盖基础场景的局部几何，不代替所有动作状态下的谓词对照。
- 2026-10-16 v6改进：使用MeshLab选中面QEM，只简化非保护区域并禁止引入新顶点位置，验证原始局部凸包顶点坐标集合保持完全相同；未添加伪造的判定专用孤立顶点或修改共享谓词。杯子隔离探针249614→51584面，拓扑一致，实际生产读取后的AABB无变化，均值差约7.45 nm。
- v6全部34场景/544seed静态检查通过。69个完整实体的AABB坐标差均为0；超过0.1微米的凸包均值差异从21项降至4项，最大6.9203微米（碗），其余为两处苹果和另一杯子。对应凸包相对体积差约2.2e-10至1.15e-9。实际世界尺度重建后的Qhull仍选到少量未保留点：原版凸包顶点中有1–7个在候选点表里没有相同坐标，这与近共面点的选择敏感性相符，但未单独证明具体数值原因。不能把局部凸包集合保持等同于所有姿态下的谓词逐位等价。
- v5原生物理34/34、45条动态质量分布及11组固定射线/球扫掠已通过，但其毫米级谓词均值问题使它仍不适合直接替换默认资产。v6复用相同碰撞表示，正在另跑全部34个真实环境；没有与v5队列同时占用额外资产worker。v6这4项微米级差异仍明示保留，未放宽任何原生碰撞验收标准。证据：`outputs/ours_asset_optimization_20261015/v6/{composition_verification,task_predicate_geometry_review,physical_acceptance}.json`。
- 后续完整检查：v6真实34/34通过，全部544个seed、1104个完整实体的实际生产几何读取比较也已完成。AABB坐标仍全部相同，凸包相对体积差最大1.775e-9；但顶点均值差最大0.117294 mm（combo34 seed4红牛罐），不能把仅基础场景的6.9203微米结论推广到所有seed。其原始/优化点坐标集合逐项完全相同（8170个唯一坐标），Qhull各换选了1个顶点，说明重索引会影响此判据；未证明实际任务结果改变。证据：`v6/seed_geometry_review.json`、`v6/indexing_sensitive_predicate_counterexample.json`。
- 当前清理方案：v7保留没有实际减少面数的资产原始表示，复用v6中19组有减面收益的几何及原生碰撞/质量数据。总视觉面数仍29509335、碰撞输入仍32606422，没有为规避判定问题牺牲已取得的减面量。v7的34场景/544seed静态组合检查通过；全seed几何与全部34个真实原生对照正在运行。原资产及主033仍未切换。
- v7全seed几何已完成：544个seed、1104个实体，AABB坐标差全为0，顶点均值最大差降至17.4968微米（Task19 seed3杯子），凸包相对体积差最大1.775e-9；原始凸包顶点相对优化凸包支撑面的最大正向越界约0.289微米。v6红牛罐的0.117294mm重索引反例已消除；仍不宣称所有姿态下的谓词逐位等价。原生34场景对照继续，记录在`v7/physical_acceptance.json`。
- v7原生物理验收已完成：34/34场景、45条动态质量分布、99组场景刚体/机器人原生接触参数比较通过；11组固定射线/3mm与30mm球扫掠无新增命中/未命中差异，射线最大距离变化0.076361mm、球扫掠距离变化0，已覆盖的注册物体静置位姿差为0。原578个场景/seed文件哈希未变。静态无刚体碰撞仍保留原几何/属性，未冒称其原生材质参数均有独立getter验证；有限探针也不是任意抓取力或所有内部通路的穷尽证明。资产以“物理检查通过、谓词精度差单独记录”的独立候选保留，主033与默认路径未替换。

### A-001：Task31 小把手的碰撞表示与夹持空间

- 资产：`assets/optimized_single_skill_tasks/Task_06_open_doorA1`，灰绿床头柜门；把手位于门体 `E_door_7/E_handle_11` 下。
- 现象：早期开发种子 1 有单侧接触、约 5 cm TCP 跟踪误差和预抓取碰撞规划失败。见 `outputs/ours_privileged_task_pilot_20261013/v07/door_seed1/report.json` 及 v05/v09/v13 对应日志。
- 归因：**未确定**。这些现象同样可能由夹爪朝向、深度、停靠和手臂约束造成。其他版本/种子有成功，不能据此宣称资产不可操作。
- 资产侧检查：把手/门板的启用碰撞 prim、凸包近似是否封住夹持间隙、接触偏移和摩擦设置。USD 碰撞源不等于最终 PhysX cooked 形状。
- 策略侧对照：相同资产和种子，改变夹爪朝向/深度，记录两指真实接触点与法向、TCP 实际位姿及门体变化。无需寻找唯一“最优”抓取姿态。
- 状态：待排查；未建议修改参数。

2026-10-14 主实验补充：Task31 第二轮拉动候选的转腕请求，两个种子的失败类别不同。seed 1 为 `CUROBO_IK_INFEASIBLE`，没有生成轨迹；seed 3 已生成 38×13 轨迹并执行 24 个下采样路点，但最终关节误差 0.0681 rad 超过 0.02 rad 容差，报告 `TRAJECTORY_EXECUTION_FAILED`，TCP 位置误差约 2.42 cm、朝向误差约 7.08°。agent 将两者都写成 IK 不可达/90°误差，属于诊断错误。

这仍不足以确认资产或驱动参数故障：seed 3 执行诊断没有接触采样，姿态受阻、碰撞及控制跟踪参数均未排除。后续可对同一转腕动作做空旷位置与把手附近的对照，核对真实关节目标/位置、接触及碰撞记录。本次不修改仿真端。原生操作 manifest 与分类审计见 `outputs/ours_single_skill24_privileged_20261014_0058/revisions/006_available_target_preflight/audit/actual_door_second_round_action_failure_classification.json`。

### A-002：抽屉/门无接触静置是否自动回位

- 资产范围：抽屉 Task21–30，门 Task31–40。
- 现象：此前无独立、无接触静置证据。不能写成“已经发现自动回弹”。
- 所需对照：打开到限位内的中间位置，移除测试外力和保持约束，排除机器人及环境碰撞，消除释放残留速度；记录多个时刻的真实刚体位姿和关节两端坐标系，重复试验。关节位置推算需单独标为分析结果。
- 若仍回位：记录原始 joint drive/刚度/阻尼/目标、轴与重力关系、相关碰撞；由用户后续判断是否修复。
- 历史实测摘要（原始样本已清理，需复测）：Task21 开发种子 1，测试打开约 14.73 cm 后移除外力并清零初始速度，记录 1 秒、7 个静态状态，关节两端坐标系推算的位移没有变化，双指原生接触点数均为零。原来源 `outputs/ours_privileged_truth_hardening_20261013/drawer_two_env/asset_free_response.json` 不在当前压缩归档中，不能据此独立重放该对照。
- 结论范围：此样本未显示自动回位；未完全排除所有机器人/环境接触，且未测试其余门/抽屉，不能推广为全部资产正常。
- 2026-10-14 主实验 Task35 补充：seed 3 两个原生快照（仿真时刻 29.550 s、36.883 s）之间，门体朝向向较早的关闭姿态移动约 13.10°。期间执行了重新接近的手臂轨迹，后一个快照有右夹爪单指接触门体；不能归因为无接触自动回位。四份接触读数中，接触点法向力的矢量和与独立记录的合力相符（浮点舍入范围内），但没有碰撞 shape 身份，不能据此认定接触的是把手或门板。仍需独立静置对照。证据：`outputs/ours_single_skill24_privileged_20261014_0058/audit/microwave_contact_pose_attribution.json`。
- 状态：没有确认自动回位；其他资产仍待独立验证。


### A-003：Task16/Task40 操作后腕关节越过规划限位，后续运动被拒绝

- 任务/种子：Task16 bowl_basket，029 版 outer_001_policy_001，development seed 2；机器人 `left_joint16`，不是碗或盒子的几何损坏结论。
- 原始实测：抓取前该关节约 0.00000049 rad；接近阶段已到规划上限附近，夹爪闭合后为 1.5711187124 rad，而 CuRobo 记录的上限为 1.5700000525 rad，超出约 0.00111866 rad（约 0.064°）。随后 post-grasp lift 与多次重试被起始状态限位校验拒绝。
- 时序区别：出现在本次接近/闭合动作之后，不能写成“场景 reset 就错了”。选择接近限位的抓取姿态也是策略因素；尚不能单独归因为资产或 PD 参数。
- 参数/控制疑点：现有规划器只在私有规划副本中容忍不超过 0.001 rad 的边界漂移；本例略超此值。物理限位与规划限位的一致性、夹持负载下跟踪误差、增益/限位设置及换用远离边界姿态的对照均未测。此处不建议直接放宽阈值，也没有修改共享控制代码或仿真参数。
- 历史证据来源：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/029_aggregate_selection_generation_fallback/audit/bowl_seed2_joint_limit_drift_review.json`；其中曾引用原生 grasp_object_000014 manifest 的 before/during/after 状态。029目录已清理，该报告不在压缩归档中；以上Task16数值是历史摘要，尚未重新独立复测。
- 状态：**待复现的边界姿态/控制参数耦合疑点**，不是已确认资产故障；当前交由策略阶段处理并保留证据，后续可独立检查仿真端。

2026-10-17复核的现存案例：033的Task40关微波炉、validation seed6、`outer_001_t001_actor_002`，原生 `lift_arm_000016` 因起始关节超限被拒绝。按完整机器人关节顺序核对，`left_joint15` 在操作前为1.6734873056rad，操作后为1.6766716242rad；当前URDF上限为1.671rad，差值分别为0.0024873056rad、0.0056716242rad，后者与规划器报出的0.00567162一致。原始manifest、URDF的SHA和逐项数值均保存在上述当前证据复核JSON。

本例在lift之前就已越界，不能写成reset错误；也没有证明是微波炉几何、PD参数或策略姿态中的某个单独原因。后续应对照物理/规划限位、此前动作的关节目标和实际位置及接触情况。本次仅复核存量原生证据，未放宽限位或修改共享控制代码。

### A-004：原版香蕉碰撞近似与视觉表面的采样偏差，待确认影响

- 范围：Task01 原版香蕉，`/World/envs/env_0/scene/kitchen/model_Banana_A_69323/E_Object002_2`；原生配置为 `convexDecomposition`。没有修改原资产或主评测。
- 原版真实环境的 1452 条固定射线中，828 条命中该物体的原生碰撞形状；这些命中点到视觉三角面的最近距离最大约 14.606 mm、99 分位约 13.818 mm。该值是采样距离，不是全表面误差上界，也未独立证明碰撞缺失或空气墙。
- 沿同一射线的两种首个交点距离最大相差约 174.9 mm；掠射可能放大该指标，不能把这个数直接当成空气墙厚度。另算的最近表面距离才是上述 14.606 mm。
- v2 对照的香蕉刚体采样前后位姿与原版完全相同，射线命中/未命中集合没有变化，但最大沿射线距离变化为 0.103891 mm，略超过预设 0.1 mm 检查线。因此仍列待审查，没有放宽标准或发布替换。
- 固定公开策略第一轮为原版 3/4、v2 2/4；差异 seed4 在放置移动前仍持物、移动后检测掉物。随后同 seed 重复的首对原版/v2 均成功。暂不能归因为资产故障或优化导致，原版偏差与策略抓取/运动选择须分别分析。
- 证据：`outputs/ours_asset_optimization_20261015/v2/native_ray_alignment_banana/`、`native_ray_alignment_banana_repeat/`、`public_policy_controls/task_03_banana_plate/`、`banana_seed4_repeats/`。重复测试继续，保留全部失败记录。
- 后续碰撞回退探针也被拒绝：仅把完全相同的原 points/indices 与参数移到新碰撞子节点，香蕉重置轨迹仍发生变化，固定射线出现 28 项命中/未命中差异。该探针不是默认资产，也没有进入主评测；它说明仅校验源数组相同不足以保证物理等价，不能据此证明未修改原资产的两次 cooking 本身随机。下一探针保留原碰撞 prim 路径/几何/参数，仅把优化视觉放到 render-purpose 子网格，正在真实复测。证据：`banana_collision_source_fallback/`、`banana_collision_prim_preserved/`。
- 2026-10-16：v3香蕉保留原碰撞prim路径/数组/参数，优化视觉子网格显式使用原default purpose（早先render子网格不能用于现有default-purpose任务判据，已拒绝）。原版/v3同GPU真实环境中，香蕉及盘子的固定射线、3mm和30mm球扫掠命中集合与距离完全相同，刚体静置位姿相同。此结果消除了本轮香蕉碰撞替换的采样回归，不消除原版已有近似偏差，也不构成任意抓取都稳定的证明。证据：`outputs/ours_asset_optimization_20261015/v3/native_contact_pairs/task_03_banana_plate/`。

<a id="a-005"></a>

### A-005：Task07原版滑门刚体没有原生shape，需核对碰撞归属

- 原版场景 `/root/kitchen/model_sliding_door_2/E_door_2_15` 有启用的RigidBodyAPI及可读取的原生刚体视图，但 `max_shapes=0`；相邻 `E_body_1` 为8个shape。不是优化候选新增的差异。
- 不能仅凭此断言门板碰撞缺失：碰撞可能由相邻/父刚体承担，或者该门在此开放柜任务中有意不参与碰撞。尚未核对门板可见面与实际shape归属，也没有改变原资产。
- 诊断侧已区分原生shape数为0与读数失败；0个shape记录为空参数集合，不调用SDK不支持的空shape参数读取。导航目标即使未注册为IsaacLab RigidObject，也按真实场景RigidBodyAPI枚举，避免漏测。
- 状态：原资产碰撞归属疑点，留待单独核查。证据：`outputs/ours_asset_optimization_20261015/v5/native/task_15_cup_opened_cabinet/baseline_contact/native_contact_properties.json`。此前只枚举注册RigidObjects的旧参数检查，不能用来证明这些隐藏刚体的接触参数已验证。

### A-006：原版苹果、碗、抽屉和微波炉门的碰撞/视觉采样偏差

- 这是原资产已有的采样现象，未证明资产不可操作，也不是v7新增的问题。本次只记录，未改仿真端或正式评测资产。
- 原版固定射线命中点到相应视觉三角面的最近距离最大值：Task42苹果约24.859mm、Task16碗约28.191mm、Task21抽屉约15.339mm、Task35微波炉门约35.445mm。这里是有限采样的最大值，既不是全表面误差上界，也不是空气墙厚度；单独的最近距离没有判定偏差方向，不能直接认定碰撞缺失或内部被封住。
- 可能涉及已有凸包/凸分解近似以及局部接触结构，具体原因尚未逐面核对。不能仅凭这些值把掉物或开门失败归因于资产；仍要结合接触位置、夹爪姿态和运动轨迹。
- v7与原版在这些场景的固定射线命中/未命中集合相同，3mm/30mm球扫掠集合相同。11组对照中射线距离变化最大0.076361mm，球扫掠距离变化0。这支持“未发现优化新增的采样碰撞回归”，不等于原版碰撞近似已经足够准确。
- 证据：`outputs/ours_asset_optimization_20261015/v3/native_contact_pairs/<task>/baseline/collision_scan.json`和`v7/native/<task>/optimized/collision_scan.json`；汇总及文件SHA见`v7/final_asset_review.json`。资产最终复核见`v7/ASSET_REVIEW.md`，保留0.0174968mm凸包顶点均值差的评测兼容限制，未切换默认资产。

### A-007：Task36原始seed关节零位与关门判据参考存在几何不一致

- 范围：Task36开发seed1–4的原版灰绿床头柜门；未修改原资产、关节、成功判据或主评测记录。
- 已确认的配置读数：USD `state:angular:physics:position`均为0。用USD去除尺度后的刚体旋转与原始`localRot0/1`组合，两端关节坐标系绕Z的初始相对角分别约7.411°、7.450°、7.121°、8.232°。这是明确标注的几何分析，不是原生关节坐标getter读数。真实环境最早门体姿态与原始USD姿态相差小于0.000006°；录制的live frame0朝向也与独立USD计算相符。
- 判据参考：`_usd_joint.joint_reference`以“上限减声明的0”给出关门旋转量，`common.closed_revolute`再把该完整旋转量施加到首次观察的门姿态。由于上面的非零坐标系夹角，它与按关节坐标系组合的上限目标相差约7–8°。不能把声明的0直接当作已验证的物理零位。
- 具体记录：seed1门体46.191°→87.689°，任务失败；由最早录制姿态计算的判据目标约102.156°、残差14.467°。seed4为44.516°→77.932°，任务成功；对应目标约85.967°、残差8.035°。原判据容差是10°。未保存精确的predicate reset anchor，因此这些是由最早录制姿态计算的参考残差，未冒称直接读到了评测缓存。
- 尚未证明：没有独立推到实际PhysX限位并读取原生标量角度，不能认定seed1的87.7°已经“卡在上限”。Agent此前如此解释，证据不足。生成器`_apply_rebased_joint_pose`对带尺度的矩阵直接`ExtractRotationQuat()`再归一化，单独与去尺度旋转比较可出现数度差异，是需要排查的位置；尚未完整复现seed生成链，不能直接断言它是唯一根因。
- 归因：**原seed关节零位/判据参考一致性疑点**，不是已确认的自动回弹、碰撞损坏或Ours框架故障。感知误检和动作规划失败仍独立存在，不能据此解释所有失败。用户后续修复仿真/任务配置时可单独处理；当前继续沿用原始评分，不重跑已完成任务。
- 证据：`outputs/ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission/audit/doorA_close_original_reference_consistency.json`，含原seed及实现文件SHA、实际execution ID、最早/终态真实姿态和独立计算值。仅诊断者读取；未把此审计文件注入内外循环Agent。

## 已有反例与策略问题，避免误记为资产故障

- **Task33 停在约 79.3°**：旧工具目标余量和停止阈值过早，官方要求 80°。修正控制代码后开发种子 1 和验证种子 5 成功，是已有策略问题证据。
- **Task08 芬达放置**：罐高约 14.9 cm，下层空间约 10 cm，不能容纳；上层约 20.5 cm 可以容纳。应选合适支撑面和入口路径，不能把下层放不进去归因于资产损坏。
- **Task31 验证种子 5**：按轴工具失败，直拉并重抓工具成功。说明名义轨迹不满足刚性固定抓持模型也可能有效，不能用模型一致性直接给策略判失败。
- **公开抓取保持机制**：`robolab/core/runtime/isaac_lift2.py` 在抬升验证后用 FixedJoint 辅助保持。它是现有评测行为说明，不是本轮确认的资产缺陷；不能把这种携物成功推广为任意纯摩擦抓取都稳定。

原始任务验证及组件对照：`outputs/ours_privileged_task_pilot_20261013/acceptance/REPORT.md`。

## 后续记录模板

每项记录：任务/资产 prim/种子、异常现象、原始位姿与接触数据、是否有外力或保持约束、策略对照、资产参数来源、复现次数、已排除和未排除的原因、归因状态、证据文件。没有证据的字段写“未测/未知”，不得补猜测值。
