# 已接入的脚本编排

配置 `ours.stage_workflow=scripted_v1`，当前支持 codex_cli 的 A1/A2/A3；A4/A5 保持原路径。代码已在真实模型阶段使用，旧 `files` 方式仍可选。生产 defaults 目前保留 files，实验 manifest 显式启用新方式；完整测试应使用明确的实验配置，不能忘记该开关。

模型只有两个工具：

- `stage_read`：批量选取已授权事实、确切接口、源函数、片段或真实输入。Host 装配完整选中内容、保留来源、合并重复项；不让模型翻页。大索引默认摘要并明确列出省略字段，明确请求字段仍可完整读取。
- `stage_deliver`：提交业务对象和代码字符串。Host 编号、写固定文件、做结构及引用校验、原子安装、准备真实 case、调用原可信检查和正式接收。

A1 收到问题/程序/结果摘要和相关接口。读取后，Host 对实际返回的完整 call 对象累计去重，汇总次数、输出空值/类别和 gap 的数值关系。它不是全体执行统计，不从数值关系推断时间或因果。A1 负责提出有证据的能力缺口，Host 分配问题编号、验证引用。保留原单位，不手工抄长串数值；无模型自测。

A2 只有两个交付步骤：design 给 target 和 prepare_inputs；Host 准备历史输入并一次返回覆盖与预览；critic 给独立判断和必要自测样例。默认推荐确定性输出的轻量方式：

```python
def classify_case(case, api):
    return {"evaluation_status": "quality", "reason": "independent public evidence"}

def expected_output(case, api):
    return {"first": case.inputs["x"], "second": case.inputs["y"]}
```

模型另给明确的 atol/rtol、逐字段 JSON Pointer 覆盖、effect_min_quality 和科学配置。Host 生成 evaluate/check_effect，递归比较完整对象；空值、布尔、闭合原因枚举、键集合和数组长度精确比较；数值使用 `abs(error)<=atol+rtol*abs(expected)`。所有必要字段均通过时分数为1，否则0，不能互相补偿。独立期望也必须符合完整输出 schema。比较参数写入冻结 critic.json；Host 不编造科学容差、阈值或业务期望。

此方式适合有唯一完整期望的确定性输出。允许多个合理输出、需要连续质量评分或动作后证据的任务仍用原自定义 critic_code；execution_effect 不被改成纯输出检查。公共 `ratio_uncertainty` 使用零分子安全的一阶不确定度公式，不推断测量独立性或校准。

A2 保留1–5例必要功能自测，由脚本自动执行并保存原可信收据。失败在原阶段预算内修复，成功相同内容复用收据。自测不是完整质量验收：独立反例和正式全case分类仍单独核验。新模板接管机械比较，不能替代对独立期望、实体一致性和物理分支的审查。

A3 一次交恰好三份 code/card，Host 写目录/submit并沿原正式执行评分路径处理，不增加Agent本地自测。代码修复不修改旧冻结critic、历史评分或原已接受交付。

已修复的工程问题包括：证据ID必须按确切映射解析；完整tool返回不被客户端默认短截断；空可选绑定规范化；唯一role列表无损转对象；critic代码修复复用已有配置；冻结JSON仅允许语义相同的重排并恢复原字节；唯一arguments包装无损解包；错误反馈引用实际可用工具；A2恢复时剔除workflow展示元数据而继续检查所有科学来源/路径/hash。

旧合同、旧运行和失败都保留。修改生产代码后重新冻结worktree，禁止在已经签发的旧实验目录里偷偷替换实现。手工修正生成交付的副本明确标为设计纠错，不冒充模型自主成功或合法的冻结运行时修复。

H7将A2提示按设计与critic两个步骤排列，设计先明确每个必要量的可测条件、单位和输出原因字段；公开常量供A3使用。无需新增协议对象或模型审核阶段。确定性字段比较能够拦住漏比较、null/数值矛盾和错误原因，但不能自动证明独立期望的物理正确性。H6 r2的反例和新设计修正有完整记录。

末轮发现并修正：已有expected-output recipe返修可省略comparison，由Host从已保存critic.parameters.host_comparison复用；带此配置的custom critic_code不能悄悄接管比较。需要改变科学方法时须在未冻结阶段显式交完整critic，冻结修改仍拒绝。A3提示补充非零四元数归一化和零范数不可测。Host返修小修以CPU/真实交付回放验证；A3四元数提示经H8两份原合同模型复测，结果见final_A3_verification。后续H9补充case_fields层级、历史ID用途与按需批量读取，不改权限或新增工具；同时要求A2公开多重不可测原因优先级、A3从目标状态生成状态表类别。仍不新增agent自测循环。
