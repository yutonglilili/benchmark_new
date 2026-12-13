"""H9 same-contract follow-up after H8 observed read loops; no edits to old results."""
from pathlib import Path
import json
R=Path(__file__).resolve().parent
read=lambda p:json.loads(Path(p).read_text())
rows=[]
for n in (1,2):
 m=read(R/f'r{n}/manifest.json');u=read(R/f'r{n}/usage_summary.json')['rows'];assert len(u)==1 and u[0]['usage_complete'] and u[0]['delivery']=='accepted';u=u[0]
 run=read(Path(m['output_root'])/'H9/task12_o02_p01/repeat_1/independent_A3/result_A3.json');assert run['status']=='complete';fb=run['details']['feedback']
 probes=read(R.parent/f'independent_checks/H9_r{n}_candidates.json')['rows'];candidates=[]
 for c in fb['candidate_summaries']:
  p=[x for x in probes if x['version']==c['version']];assert p
  candidates.append(dict(**{k:c.get(k) for k in ['version','order','case_count','score_exact','hard_contract_pass_rate','ready']},champion=c['version']==fb['U_ref'],independent_checks=len(p),independent_passed=sum(x['passed'] for x in p),independent_all_passed=all(x['passed'] for x in p)))
 champions=[c for c in candidates if c['champion']];assert len(champions)==1
 actions=[]
 for p in (R/f'r{n}/stage_records').rglob('public_actions/*.json'):
  d=read(p);call=d['function_call']['payload']
  raw=d.get('function_call_output',{}).get('payload',{}).get('output','')
  try:reply=json.loads(raw) if isinstance(raw,str) else raw
  except (ValueError,TypeError):reply={}
  actions.append(dict(name=call['name'],ok=reply.get('ok'),error=reply.get('error')))
 previous=read(R.parent/f'final_A3_verification/r{n}/usage_summary.json')['rows'][0]
 rows.append(dict(source_contract=f'H7 A2 repeat {n}',commit=m['arms']['H9']['commit'],tokens=u['total_tokens'],responses=u['responses'],compactions=u['compactions'],reads=u['tool_calls'].get('stage_read',0),read_errors=sum(a['name']=='stage_read' and a['ok'] is False for a in actions),
  H8_tokens=previous['total_tokens'],H8_descriptive_reduction=1-u['total_tokens']/previous['total_tokens'],formal_candidates=candidates,
  independent_checks=len(probes),independent_passed=sum(p['passed'] for p in probes),
  champion_passed=all(c['ready'] and c['hard_contract_pass_rate']==1 and c['independent_all_passed'] for c in champions),
  all_ready_candidates_independent_passed=all(c['independent_all_passed'] for c in candidates if c['ready']),
  all_candidates_passed=all(c['ready'] and c['hard_contract_pass_rate']==1 and c['independent_all_passed'] for c in candidates)))
grid=read(R.parent/'independent_checks/H9_r2_state_grid.json')['rows']
assert len(grid)==243
result=dict(state_grid=dict(checks=len(grid),passed=sum(x['passed'] for x in grid),all_passed=all(x['passed'] for x in grid)),rows=rows,all_passed=all(r['all_candidates_passed'] for r in rows),all_champions_passed=all(r['champion_passed'] for r in rows),all_ready_candidates_independent_passed=all(r['all_ready_candidates_independent_passed'] for r in rows),robot_trials=0,
 limitations=['One H9 generation on each of two different frozen H7 contracts; H8-to-H9 same-contract descriptive comparison, not repeated randomized causal proof.','A2 latest reason-precedence prompt and Host comparison repair not rerun as a complete A2 model phase.','Original r1 contract retains its reason-precedence ambiguity; the separate clarification copy is not used to change formal scores.'])
(R/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
table='\n'.join(f"| {r['source_contract']} | {r['tokens']:,} | {r['H8_descriptive_reduction']:.1%} | {r['reads']} / {r['read_errors']} / {r['compactions']} | {r['independent_passed']}/{r['independent_checks']} |" for r in rows)
formal='\n'.join(f"| {r['source_contract']} / {c['order']+1} | {c['score_exact']} | {c['ready']} | {c['champion']} | {c['independent_passed']}/{c['independent_checks']} |" for r in rows for c in r['formal_candidates'])
(R/'README.md').write_text('''# H9读取指导与状态表示定向复测

主代码冻结3682be20f，针对H8公开记录中的读取失败/重复读取及状态查表错误，明确样本字段层级、历史result_id用途，提供可直接使用的批量inputs读取例子；提示按具体疑点读取，状态类别从目标状态生成。未修改原合同、critic、案例或原分数，未启动机器人。15项调度回归与两份真实case读取已通过。

| 来源 | provider总token | 相比同合同H8下降 | 读取 / 读取错误 / 压缩 | 全部候选独立探针 |
|---|---:|---:|---:|---:|
'''+table+'''

| 来源 / 候选 | 正式score | READY | 选中 | 独立探针 |
|---|---:|---|---|---:|
'''+formal+f'''

第二份合同另将两个指垫的起止状态遍历81种组合，三个新候选补测{result['state_grid']['passed']}/{result['state_grid']['checks']}，实际执行原生成代码。

第一份合同的第三候选正式29/48，仍是旧合同未规定多重不可测原因优先级导致的分歧，几何探针20/20；本轮未修改旧合同。第二份合同三个候选正式48/48且独立全过。两个最终选中候选均通过。

全部候选通过：{result['all_passed']}；选中候选通过：{result['all_champions_passed']}；所有READY候选独立通过：{result['all_ready_candidates_independent_passed']}。正式每候选48例；独立探针包括等价正/负缩放与零范数四元数等，直接执行本轮新生成代码。

第二份合同有一次中间占位交付，随后同会话提交完整三个实现；最终接收及评分使用完整实现，两次交付与全部费用均保留。

H8与H9各在两份相同来源合同上各运行一次，能做描述性费用对照；模型生成有随机性，不能单凭各一次把全部下降归因于读取说明。此前H7更低费用和质量缺陷、H8费用回升和失败也保留。A2最新原因优先级指导与Host比较参数复用没有完整A2模型复验，CPU/实际payload回放与模型成功分开报告。
''')
print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False))
