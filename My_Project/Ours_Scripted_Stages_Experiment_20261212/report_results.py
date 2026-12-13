"""Finalize numeric reports only after the selected independent runs are complete."""
from pathlib import Path
from statistics import mean
import csv,json,subprocess
ROOT=Path(__file__).resolve().parent
read=lambda p:json.loads(Path(p).read_text())
def save(name,value):(ROOT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def main():
 manifest=read(ROOT/'manifest.json');execution=Path(manifest['output_root']);usage=read(ROOT/'usage_summary.json')['rows']
 extra_usage=[]
 for folder in ['final_A3_verification','final_A3_read_guide_verification']:
  for n in [1,2]:
   f=ROOT/f'{folder}/r{n}/usage_summary.json'
   if f.exists():
    for row in read(f)['rows']:
     extra_usage.append(dict(row,native_repeat=row['repeat'],repeat=f'contract_{n}',source_archive=str(f.parent.relative_to(ROOT))))
 usage=usage+extra_usage
 save('combined_usage_summary.json',dict(rows=usage,total_tokens=sum(r['total_tokens'] or 0 for r in usage),note='Main H0-H7 archive plus nested H8/H9 archives; all experiments included once.'))
 a3_arm='H9' if sum(r['arm']=='H9' for r in extra_usage)==2 else 'H8' if sum(r['arm']=='H8' for r in extra_usage)==2 else 'H7' if any(r['arm']=='H7' and r['role']=='A3' for r in usage) else 'H6'
 latest_dir='final_A3_read_guide_verification' if a3_arm=='H9' else 'final_A3_verification'
 selected={role:[r for r in usage if r['arm']==arm and r['role']==role] for role,arm in [('A1','H4'),('A2','H7'),('A3',a3_arm)]}
 for role,rows in selected.items():
  assert len({r['repeat'] for r in rows})>=(1 if role=='A3' else 2),(role,'independent repeats missing')
  assert all(r['usage_complete'] for r in rows),(role,'incomplete usage')
 chain_states={str(n):read(p)['status'] if p.exists() else 'not_run' for n in [1,2] for p in [execution/f'H7/task12_o02_p01/repeat_{n}/chain/result_chain.json']}
 assert not any(v=='running' for v in chain_states.values()),chain_states
 summaries={role:dict(arm=rows[0]['arm'],stages=len(rows),independent_repeats=len({r['repeat'] for r in rows}),
  tokens=[r['total_tokens'] for r in rows],mean=mean(r['total_tokens'] for r in rows),maximum=max(r['total_tokens'] for r in rows),
  total=sum(r['total_tokens'] for r in rows),responses=[r['responses'] for r in rows]) for role,rows in selected.items()}
 old_a1=[8220533,4815541,6736648,7939529];old_a2=[3398373,9998666]
 historical=dict(A1=dict(tokens=old_a1,mean=mean(old_a1),descriptive_reduction=1-summaries['A1']['mean']/mean(old_a1)),A2=dict(tokens=old_a2,mean=mean(old_a2),descriptive_reduction=1-summaries['A2']['mean']/mean(old_a2)),A3=dict(old_contract_H0=94686,different_new_contract_S5=4267997,strict_paired_reduction=None))
 fix=41327313;aspire_evo=29462859;aspire=fix+aspire_evo;reserve=.1*(3*aspire-fix)
 references={'A4':3392319,'A5':1595528};projections=[]
 for scenario,counts in [('historical',dict(A1=5,A2=7,A3=8,A4=5,A5=5)),('default_ceiling',dict(A1=5,A2=15,A3=45,A4=5,A5=5))]:
  for estimate in ['mean','maximum']:
   per={k:v[estimate] for k,v in summaries.items()}|references;stages={k:per[k]*n for k,n in counts.items()};evo=sum(stages.values());full=fix+evo
   projections.append(dict(scenario=scenario,estimate=estimate,role_calls=counts,projected_stage_tokens=stages,evolution_tokens=evo,total_tokens=full,ratio_to_aspire_full=full/aspire,ratio_evolution_only=evo/aspire_evo,planning_repair_reserve=reserve,total_with_planning_reserve=full+reserve,ratio_with_planning_reserve=(full+reserve)/aspire))
 budgets={r:[(multiple*aspire-fix)*share/calls for multiple in (2,3)] for r,share,calls in [('A1',.1,5),('A2',.3,15),('A3',.3,45)]}
 budget=dict(baseline=dict(task=12,common_fix=fix,aspire_evolution=aspire_evo,aspire_full=aspire),roles=summaries,default_ceiling_stage_targets=budgets,historical_stage_comparison=historical,unretested_references=references,projections=projections,
  all_experiment_stage_tokens=sum(r['total_tokens'] or 0 for r in usage),all_experiment_rows=len(usage),
  limitations=['Descriptive same-source historical comparison; code/prompts differ, not a randomized paired causal estimate.','A1 H4, A2 H7 and latest A3 are separate phase versions; A1 behavior unchanged after H4. H8 A3 replays two different H7 contracts once each; final Host repair change has CPU and actual-code replay validation, not fresh A2 model-stage repetition. Earlier successful and failed H6 repeats are preserved, not pooled as final-version repeats.','A4/A5 costs are single historical references, not newly measured.','Observed maximum is not a future upper bound. Fixed/repaired reserve is planning, not billed usage.','Only Task12 outer02 p01 was replayed. Full physical task success and cross-task costs remain unmeasured.'])
 budget['stage_budget_qualification']={role:dict(mean_within_2x_allocation=v['mean']<=budgets[role][0],maximum_within_2x_allocation=v['maximum']<=budgets[role][0],maximum_within_3x_allocation=v['maximum']<=budgets[role][1]) for role,v in summaries.items()}
 save('budget_projection.json',budget)
 qa=[]
 for arm,role,n,path in [('H4','A1',n,f'independent_checks/A1/H4_r{n}_review.json') for n in [1,2]]+[(arm,'A2',n,f'independent_checks/{arm}_r{n}.json') for arm in ['H0','H1','H2','H3','H5','H6','H7'] for n in [1,2]]+[(arm,'A3',1,f'independent_checks/{arm}_chain_r1_candidates.json') for arm in ['H5','H6']]+[('H6','A3',2,'independent_checks/H6_chain_r2_candidates.json')]+[('H7','A3',n,f'independent_checks/H7_chain_r{n}_candidates.json') for n in [1,2]]+[(arm,'A3',n,f'independent_checks/{arm}_r{n}_candidates.json') for arm in ['H8','H9'] for n in [1,2]]:
  if not (ROOT/path).exists() and arm in ('H0','H1') and role=='A2':path=path.replace('.json','_a2.json')
  if not (ROOT/path).exists():continue
  d=read(ROOT/path);rows=d.get('rows',d.get('checks',[]));qa.append(dict(arm=arm,role=role,repeat=n,passed=sum(bool(r['passed']) for r in rows),checks=len(rows),all_passed=all(r['passed'] for r in rows),record=path))
 final=[r for r in qa if (r['role']=='A1' and r['arm']=='H4') or (r['arm']=='H7' and r['role']=='A2') or (r['arm']==a3_arm and r['role']=='A3')]
 design_reviews=[]
 for arm in ['H6','H7']:
  for n in [1,2]:
   p=ROOT/f'independent_checks/{arm}_r{n}_design_review.json'
   if p.exists():design_reviews.append(dict(arm=arm,repeat=n,**read(p)))
 formal=[]
 for n in [1,2]:
  for p in (execution/f'H7/task12_o02_p01/repeat_{n}/chain/ours/tasks/task_12/outer_02/problems/p01/evaluations').glob('*/inner_*/feedback.json'):
   for s in read(p)['candidate_summaries']:
    formal.append(dict(repeat=n,**{k:s.get(k) for k in ['version','inner','order','case_count','hard_contract_pass_rate','score_exact','ready','quality_count']}))
 if a3_arm in ('H8','H9'):
  formal=[]
  for n in [1,2]:
   extra_manifest=read(ROOT/f'{latest_dir}/r{n}/manifest.json')
   result=read(Path(extra_manifest['output_root'])/f'{a3_arm}/task12_o02_p01/repeat_1/independent_A3/result_A3.json')
   assert result['status']=='complete'
   for row in result['details']['feedback']['candidate_summaries']:
    formal.append(dict(source_contract_repeat=n,**{k:row.get(k) for k in ['version','inner','order','case_count','hard_contract_pass_rate','score_exact','ready','quality_count']}))
 final_ok=(len(final)==6 and all(r['all_passed'] for r in final) and all(v=='complete' for v in chain_states.values()) and all(r['delivery']=='accepted' for rows in selected.values() for r in rows) and all(c['passed'] for d in design_reviews if d['arm']=='H7' for c in d['checks']))
 corrections=[]
 for label,path in [('H6 A2 r2','repairs/H6_r2/independent_check.json'),('H7 A2 r1 comparator','repairs/H7_r1_comparison/independent_check.json'),('H7 A3 r1','repairs/H7_r1_candidates/independent_check.json'),('H7 A3 r2','repairs/H7_r2_candidates/independent_check.json'),('H8 A3 r1 contract clarification','repairs/H8_r1_candidate_03/independent_check.json'),('H8 A3 r2 state table','repairs/H8_r2_candidate_03/independent_check.json')]:
  p=ROOT/'independent_checks'/path
  if p.exists():
   d=read(p);rs=d['rows'];corrections.append(dict(label=label,record=str(p.relative_to(ROOT)),passed=sum(bool(x['passed']) for x in rs),checks=len(rs),all_passed=all(x['passed'] for x in rs),autonomous_model_result=False))
 latest_a3_ok=a3_arm in ('H8','H9') and len([r for r in final if r['role']=='A3'])==2 and all(r['all_passed'] for r in final if r['role']=='A3')
 repaired_check_ok=all(c['all_passed'] for c in corrections) and len(corrections)==6
 h8=read(ROOT/latest_dir/'summary.json') if a3_arm in ('H8','H9') else {}
 quality=dict(all_selected_stage_deliveries_accepted=all(r['delivery']=='accepted' for rs in selected.values() for r in rs),all_latest_A3_candidates_hard_contract_passed=bool(formal) and all(r['hard_contract_pass_rate']==1 for r in formal),latest_A3_supplemental_state_grid=h8.get('state_grid'),latest_A3_champions_verified=h8.get('all_champions_passed',False),latest_A3_ready_candidates_verified=h8.get('all_ready_candidates_independent_passed',False),latest_A3_model_verified=latest_a3_ok,deterministic_repairs_verified=repaired_check_ok,targeted_checks=qa,final_selected_checks_passed=final_ok,formal_candidates=formal,chain_states=chain_states,design_reviews=design_reviews,correction_copies=corrections,final_host_fix_model_retested=False,quaternion_A3_prompt_model_retested=a3_arm in ('H8','H9'),final_A3_read_guide_model_retested=a3_arm=='H9',final_A2_precedence_prompt_model_retested=False,
  current_sample_stage_qualification=final_ok and len(formal)>=6 and all(r['hard_contract_pass_rate']==1 and r['ready'] for r in formal),
  original_historical_failures_preserved=True,manual_correction_copies_are_not_model_results=True,
  limitations=['A1 factual spot checks do not prove every proposed causal explanation.','Prepared historical cases lack paired TCP/part observations; analytic probes test those branches separately.','READY and formal scores do not prove physical robot success.','Deterministic recipes do not replace scientific expectation/identifiability review.'])
 save('quality_summary.json',quality)
 table='\n'.join(f"| {role}（{v['arm']}） | {', '.join(f'{t/1e6:.3f}' for t in v['tokens'])} | {v['mean']/1e6:.3f} | {v['maximum']/1e6:.3f} |" for role,v in summaries.items())
 ptable='\n'.join(f"| {p['scenario']} / {p['estimate']} | {p['total_tokens']/1e6:.2f} M | {p['ratio_to_aspire_full']:.3f}× | {p['ratio_with_planning_reserve']:.3f}× |" for p in projections)
 postfix_summary=('H8随后直接复用H7两份已接受A2合同，各做一次独立A3模型回放，完整输入与原critic保持冻结；新生成候选的定向检查'+('全部通过' if read(ROOT/'final_A3_verification/summary.json')['all_passed'] else '并非全部通过；两个选中候选和四个READY候选均独立通过，两个第三候选被正式评分降级')+'。具体见final_A3_verification/README.md。这两个A3来自不同的公开I/O合同，不冒充同一合同的重复。A2最后的Host参数复用小修以22项CPU和实际代码39/39回放验证，未再做新的完整A2模型阶段。') if a3_arm in ('H8','H9') else '最后两处小修未再运行新一轮模型。'
 if a3_arm=='H9':
  postfix_summary+=' H9在同样两份冻结合同上复测读取指导及状态表示修改，选中候选独立检查'+('通过' if h8['all_champions_passed'] else '有失败')+'，全部候选'+('通过' if h8['all_passed'] else '未全部通过')+'；见final_A3_read_guide_verification/README.md。成本表使用H9，H8费用仍计入开发总账。'
 ctable='\n'.join(f"| {r['label']} | {r['passed']}/{r['checks']} | {r['record']} |" for r in corrections)
 qtable='\n'.join(f"| {r['arm']} {r['role']} r{r['repeat']} | {r['passed']}/{r['checks']} | {r['record']} |" for r in final)
 text=f'''# A1/A2/A3 脚本编排实验结果

本轮已修改生产代码并完成真实模型阶段回放，未启动完整机器人测试。费用预测进入目标范围；最新A3选中候选的正式评分和独立检查均通过。严格的全流程自主质量尚不能宣布完全达标：旧A2合同仍有原因优先级歧义，A2最后修复只有CPU/真实代码回放验证。发现的问题已做针对性修正与回放，修正副本不等于模型自主成功。归档根目录：

```text
/home/lyt/benchmark_new/My_Project/Ours_Scripted_Stages_Experiment_20261212/
```

## Token 与完整任务预算

所有数值均为 provider input+output，包含失败、修复、压缩；cache和reasoning是子项，不重复计费。下表单位为百万token，每个A3阶段含三个候选。

| 阶段/版本 | 各次阶段消耗 M | 均值 M | 已观察最大值 M |
|---|---:|---:|---:|
{table}

与同源历史记录的描述性比较：A1下降约{historical['A1']['descriptive_reduction']:.1%}，A2下降约{historical['A2']['descriptive_reduction']:.1%}。代码/提示有变，这不是同版本随机配对结果；A3合同不同，不计算严格配对降幅。旧H0原合同A3的9.47万token单独留档，不拿它冒充最新合同的消耗。所有版本开发阶段合计 {budget['all_experiment_stage_tokens']/1e6:.3f} M token，详见 combined_usage_summary.json（合并主目录和H8/H9子目录），包含失败与返修；不是只有最后表格中的运行费用。

以 Task12 ASPIRE完整任务70.790M为参考，双方共同计入历史Fix41.327M。A4/A5仅沿用历史单次3.392M/1.596M，不冒充新测。使用历史调用数与默认上限两种情景，分别给均值和已观察最大值投影：

| 调用情景/估计 | 完整任务预计token | 相对ASPIRE完整任务 | 加17.104M规划修复余量后 |
|---|---:|---:|---:|
{ptable}

目标为2–3倍，低于2倍同样符合降耗目标。上述是跨阶段工程预测，不能代替完整任务实测，也不能把单样本最大值当未来严格上界。完整计算及预算口径见 `budget_projection.json`。

## 质量与稳定性

| 最新验证 | 通过数 | 具体记录 |
|---|---:|---|
{qtable}

两条H7链各3个候选均通过48个正式case（score1/READY），但独立检查分别51/54和48/51：6个候选都漏做四元数归一化。另有H7 A2r1在返修时退回custom critic，比较容差和已保存设置略有差异；37个一般探针通过，补充的严格容差边界仅1/2。这些失败都计入质量结论。

修正副本/实际payload回放结果（不是新的接受epoch或自主模型成功）：

| 修正 | 通过数 | 记录 |
|---|---:|---|
{ctable}

最新H9的6候选独立检查共117/117，第二份合同另有81种起止状态组合×3候选=243/243。五个候选正式48/48；第一份第三候选正式29/48，属于旧合同原因优先级歧义，未被选中。两个最终选中候选均正式48/48且独立通过。读取调用从H8的16/9次降为3/2次，读取错误从各3次降为0，压缩从2/1次降为1/0次。

主代码已支持原比较参数自动复用并阻止悄悄切换比较实现，22项CPU回归通过；A3提示明确归一化与零范数处理。{postfix_summary}

H8 A3的全部候选独立检查为60/60和42/57；最终选中候选分别20/20、19/19，正式均48/48。第一份第三候选的正式29/48源于未公开的原因优先级，属于合同说明不足；第二份第三候选正式37/48、独立4/19为状态映射错误。新合同澄清副本21/21、状态映射修正副本100/100均单独留档。

H8 A3费用明显回升，响应数20/12、压缩2/1；前轮H7为4/2响应且无压缩。每轮各3次无效读取请求，加上重复读取使成本上升；初始brief字节相同，不能仅归因于提示修改。当前已补充样本字段层级、历史ID用途、按需批量读取，以及A2原因优先级、A3从目标状态生成查表类别的指导。读取指导与状态表示的模型复测见H9；A2原因优先级说明未重跑完整A2模型阶段，合同澄清副本另行验证。

H8 A3均值约0.987M，超过2倍预算的阶段优选0.668M；最高1.178M略超3倍阶段分配1.140M。该轮整任务投影仍在2–3倍范围，但不能声称每个阶段所有观测均达标。最终预算使用上表最新版本。

H9两次完整A3均低于2倍预算的阶段分配；A1/A2均值也低于对应优选分配。A2最高2.008M略高于2倍优选2.005M，但仍低于3倍分配3.421M。按默认调用上限并加入规划余量，最终预计为ASPIRE完整任务的1.748–1.850倍。

本轮费用和针对性修复验证均有记录；原始H7失败继续保留，不能把本轮局部通过当成完整机器人成功率。

A1用脚本汇总实际已读样本并保留单位；抽查不把消费者收益假说当成已证明物理原因。A2由Host负责递归数值/null/枚举/结构比较，模型保留独立期望、适用范围和科学容差。A3沿真实A2合同交付三候选，正式48例评分与独立几何/边界探针分开记录。完整正式结果及所有候选见 `quality_summary.json` 和 `results/`。

H6第二次虽通过自测与接收，独立检查仅25/28，并遗漏每个量的原因字段、缺少物理半径可识别依据；没有接续这份原设计的A3。修正副本与H7新模型复验分开保留。

A2自测保留，由脚本自动运行1–5例并保存可信收据；A1只做结构/引用检查，A3使用正式执行评分，不新增Agent自测。实际自测拦住过直接输出解包错误和 `position_world`/`target_position_world` 混用；取消它会把可立即发现的错误推迟到A3。少量自测也确实漏过零位移、闭合空夹爪与半角导数问题，因此独立检查必不可少。失败和修复副本没有覆盖原交付。

工程恢复修复：展示用的stage_workflow不再造成科学准备能力错拒；load_state同时恢复原准备绑定，正式评分发现critic错误时可进入既有修复路径。源文件hash、输入身份、工作区/root绑定和冻结运行时检查继续保留。真实旧状态只读恢复48case验证见 `validation/resume_real_after_restore.json`。

## 文件夹内容

- `ANALYSIS.md`：公开调用、输入占比、自测取舍及ASPIRE/上下文解释。
- `DESIGN.md`：两个工具、Host落盘/准备/比较、自测保留范围及兼容模式。
- `REPRODUCE.md`、`manifest.json`、`checks/`：冻结版本、输入身份、运行命令和检查凭据。
- `deliveries/`、`stage_records/`、`self_test_receipts/`：接受交付、所有公开工具动作、失败尝试和可信自测。
- `independent_checks/`、`QUALITY.md`：独立期望、质量缺陷、修复副本及检查器纠错。
- `combined_usage_summary.json`、各目录的`usage_summary.json`/`cost_breakdown.json`、`context_comparison.csv`：完整费用、调用/压缩与公开动作关联。
- `source/`、`validation/`：源码patch及CPU/实际运行成功和失败日志。
- `file_audit.json`：文件大小和SHA256；单文件严格小于100MB。

本轮固定128K/104857验证编排收益。此前64K对照从150次调用/4次压缩变为312次/32次，总token反而增加25.63%；降低容量不等于总量下降。64K/32K后续应在这套流程上做配对，不能把本轮结果当成已验证的小上下文收益。

新流程配置为 `ours.stage_workflow=scripted_v1`，本轮所有模型臂已显式启用；生产defaults保留files兼容路径。最新主代码为 `{subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT.parent,text=True).strip()}`。全任务测试尚未启动。
'''
 (ROOT/'README.md').write_text(text)
 print(json.dumps(dict(roles=summaries,final_checks_passed=final_ok,projections=projections),ensure_ascii=False))
if __name__=='__main__':main()
