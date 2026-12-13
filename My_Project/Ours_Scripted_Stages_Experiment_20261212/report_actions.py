"""Explain public workflow and measured costs without claiming internal reasoning access."""
from pathlib import Path
from statistics import mean
import json
R=Path(__file__).resolve().parent
data=json.loads((R/'cost_breakdown.json').read_text())['rows']
extra=[]
for folder in ['final_A3_verification','final_A3_read_guide_verification']:
 for n in [1,2]:
  p=R/f'{folder}/r{n}/cost_breakdown.json'
  if p.exists():extra += [dict(row,repeat=f'contract_{n}') for row in json.loads(p.read_text())['rows']]
data += extra
rows=[r for r in data if (r['arm']=='H4' and r['role']=='A1') or (r['arm']=='H7' and (r['role']=='A2' or not extra)) or r['arm'] in ('H8','H9')]
table='\n'.join('| '+ ' | '.join([r['arm']+' '+r['role']+' '+r['repeat'],str(r['responses']),f"{r['total_tokens']/1e6:.3f}",f"{r['input_fraction']:.1%}",str(r['public_action_counts'])])+' |' for r in rows)
stages=[]
for role in ['A1','A2','A3']:
 a=[r['total_tokens'] for r in data if r['arm']=='H0' and r['role']==role and r['complete']]
 b=[r['total_tokens'] for r in rows if r['role']==role and r['complete'] and (role!='A3' or r['arm']==('H9' if any(x['arm']=='H9' for x in rows) else 'H8'))]
 if a and b:stages.append(f"| {role} | {mean(a)/1e6:.3f} | {mean(b)/1e6:.3f} |")
text='''# 调用与费用分析

这里统计公开工具动作和provider input+output，不读取、导出或声称恢复模型私有思考。一次响应可能含多个动作，也可能没有可关联的公开动作；按时间归属的费用桶只是近似关联。缓存input和reasoning output是子项，不重复加总，token总量也不等于按缓存价格折算的金额。

## 最新阶段公开记录

| 阶段/重复 | 响应数（含压缩） | 总token M | 输入占比 | 公开动作计数 |
|---|---:|---:|---:|---|
'''+table+'''

H9在H8相同两份合同上定向复测：总token 298,855/293,289，相比H8下降74.6%/63.1%；公开读取16/9次降为3/2次，无效读取各3次降为0，压缩2/1次降为1/0次。H8中case ID重复选择分别56/12次，H9均0；不同字段的同ID读取也计入该数，不能当作完全相同字节的重复。详见 `public_read_review.json`。各版本每份合同只有一次，不能将全部下降严格归因于提示。H7更低的消耗及其质量问题也保留。

`cost_breakdown.json`还给出首次请求、平均/最大输入、压缩费用、交付里程碑和相同接口请求计数。接口查询分类根据公开参数做启发式判断；批量读取中可能同时有合同、证据与函数，不能把整笔费用严格归因于某一个目的。

## 哪些工作已经交给脚本

- A1：装配初始上下文和相关API；按模型批量请求返回完整授权资料；对实际已读调用去重并汇总次数、空值、枚举和gap关系。模型负责选择瓶颈与核实消费者后果。
- A2：固定文件名、目录、编号、schema/引用检查、历史输入准备、1–5例自测调度和成功收据由Host处理。确定性critic只写独立expected_output和科学容差；Host完成完整字段比较和output_quality事件模板。公共比例/圆弧不确定度函数减少重复推导。
- A3：模型交三个代码/说明对象；Host落盘并执行原正式评分。不给模型再加本地测试循环。原评分失败反馈仍能驱动下一内轮。

模型仍需完成的主要工作是证据与消费者关系、公开I/O设计、可测性和物理假设、独立期望、候选实现。H6 r2说明：机械比较可以完全正确，科学期望仍可能错。继续增加通用接口文档或取消自测，都不能解决这一点；本轮把测量覆盖、实际原因字段和物理假设移到设计步骤，减少提示前后跳转。

## 哪些改动没有证明进一步省token

H0已经启用最初的脚本工作流；下表是开发迭代的描述性对照，不是同版本随机配对，也不把A3不同合同当等难度。

| 阶段 | H0均值 M | 最新均值 M |
|---|---:|---:|
'''+ '\n'.join(stages)+'''

A1 H4增加实际已读样本统计，核心事实抽查改善，但相对H2没有进一步降低消耗。A2的Host比较模板主要消除漏比较和自写比较器错误，独立期望仍有工作量，不能承诺每次比H0更便宜。与旧files阶段的明显降幅及所有失败消耗，见README和budget_projection.json；不只选最高旧费用与最低新费用比较。

## 自测取舍

保留A2的少量可信自测，交给脚本运行。已有真实失败包括直接output误读为.output和position_world/target_position_world混用；取消自测会把这些可立即发现的实现错误推到A3。1–5例无法代替科学评审或完整分支验证，历史零位移、未承载边界、半角导数与缺原因字段均有漏检。A1不做模型自测；A3使用现有正式全case评分。独立探针是本轮实验的外部质量检查，不是在每个生产Agent内重复增加一个模型审查环节。

## ASPIRE与小上下文

此前已核对真实ASPIRE Evo首轮：read_file 16、glob_files 3、bash 55、write_file 3、edit_file 2次。因此不能把其低费用解释为“完全不给工具权限”。可借鉴的是Host组织候选、冻结、评测与下一轮；来源及统计保存在相邻Ours_Scripted_Stage_Design_20261212/analysis/。

旧同源A2对照：128K/104857为10,124,770 token、150响应、4压缩；64K/49152为12,719,335 token、312响应、32压缩。单次输入更短，但响应数和压缩费增加，总量+25.63%。压缩费用增加解释约47.9%的增量，其余来自普通请求。128K只降低压缩阈值也增费；不能从各一次观察得出64K必然更差。本轮固定128K隔离编排效果，未重新做64K/32K矩阵。
'''
(R/'ANALYSIS.md').write_text(text)
print('wrote ANALYSIS.md')
