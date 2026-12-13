# 代码与统计审查（最终复核）

## 已有框架修复
- 取消续跑：agent.py 要求原 writer 已停止、取消证明绑定 job、native turn 已确认且 thread 一致；取消本身不可用于交付验收。保留单次基础设施重连上限。没有新增无限重试、静默接受或全量重新开始。
- 版本兼容：runtime_compatibility.json 仅允许具体 from/to 指纹迁移；本轮提示/协议优化使用新冻结 worktree，不扩大旧阶段迁移白名单。
- 运行失败反馈：program_diagnostics.py 的缺 self 提示仍为建议，真实异常来自 trace-bound policy_terminal。冻结 task12 缺 self/tang 和 task15 closing_status=null 缺陷不通过修改历史产物掩盖。
- 交付事务：Host 保留原 production Builder、Pool.transaction、依赖/冻结别名验证。交付目录使用原子安装和历史尝试目录；分块上传仅存内容，不颁发验收。

## 本轮修正
1. A4/A5 使用已有批量读取及结构化交付，不再要求 Agent 操作文件、分页、编号。共用原验证器，未复制一套评分/准入规则。
2. A4 helper 布局与 Builder 对齐为 helpers/*.py；shared_helpers 由 Host 复制到独立程序，避免模型遗漏共同依赖。允许 Builder 已支持的 __init__.py。
3. 大代码使用按内容哈希保存的 source parts 和一次完整程序集提交，原样拼接、不自动补全代码。模型已完整返回的片段不再因16000字符建议而被拒绝；保留<100MB限制。7个历史被拒绝片段全部离线回放字节一致。
4. A5 保留完整权威统计，不在 Agent 注释重复抄录调用计数；旧注释按需读取并显式绑定不可变版本/当前别名。A1摘要标明开发波次之前的判断，不能冒充A5新检查。没有脚本事后修改模型的错误语义或数值。
5. 实验报告将 Fraction 评分保存为明确命名的 exact 字符串和显示浮点值；加载历史 matrix/wave 时不重复发布经过 JSON 键转换的对象。task11 保留原36条执行，仅补齐报告，没有重新生成或重新执行程序。

## 自测与质量
A4不运行伪造Public/Tools或mock机器人自测；代码经过生产解析、导入、封存，再做完整12-seed真实执行。A5使用真实Pool原子事务，但事务通过不等于证据正确。各轮A5发现的计数混用、旧样本冒充新观察、未请求效果检查误读为无后续动作，均单独保留失败证据、修正提示并独立复验。

## 统计
workload.py与开始优化前的快照一致。主口径input_tokens+output_tokens，thinking包含于output，不重复相加；缓存不从主口径扣除。原型失败、连接恢复、错误交付重发和各轮优化探索均纳入探索总成本。最终配对收益与探索总成本分列。
原始token_usage_record按response_id去重，对应native responses，再对应terminal aggregate；当前41阶段/42个聚合检查无差异。额外完整性标记要求压缩计量完整，保留原报告字段和值。报告导出的评分序列化修正与token统计没有关系。

## 最终复核
所有9组执行矩阵已核验。A4 精确复用仅接受已授权且哈希一致的原文和唯一匹配，失败时返回明确错误。A5 六次最终复测通过，结果边界见 FINAL_REPORT.md。172项回归通过，见 regression_a4_reuse_full.log。
