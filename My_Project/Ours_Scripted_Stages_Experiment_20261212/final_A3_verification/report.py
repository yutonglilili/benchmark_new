"""Report original A3 model results and labelled corrections separately."""
from pathlib import Path
import json
R=Path(__file__).resolve().parent
read=lambda p:json.loads(Path(p).read_text())
rows=[]
for n in [1,2]:
 m=read(R/f'r{n}/manifest.json')
 run=read(Path(m['output_root'])/'H8/task12_o02_p01/repeat_1/independent_A3/result_A3.json')
 assert run['status']=='complete'
 usage=read(R/f'r{n}/usage_summary.json')['rows']
 assert len(usage)==1 and usage[0]['usage_complete'] and usage[0]['delivery']=='accepted'
 probes=read(R.parent/f'independent_checks/H8_r{n}_candidates.json')['rows']
 feedback=run['details']['feedback'];formal=feedback['candidate_summaries'];candidates=[]
 for f in formal:
  checks=[p for p in probes if p['version']==f['version']];assert checks
  candidates.append(dict(**{k:f.get(k) for k in ['version','order','case_count','score_exact','hard_contract_pass_rate','ready']},
   champion=f['version']==feedback['U_ref'],independent_checks=len(checks),independent_passed=sum(p['passed'] for p in checks),independent_all_passed=all(p['passed'] for p in checks)))
 champions=[c for c in candidates if c['champion']];assert len(champions)==1
 repair=read(R.parent/f'independent_checks/repairs/H8_r{n}_candidate_03/independent_check.json')
 rows.append(dict(source_contract=f'H7 A2 repeat {n}',commit=m['arms']['H8']['commit'],tokens=usage[0]['total_tokens'],responses=usage[0]['responses'],compactions=usage[0]['compactions'],
  formal_candidates=candidates,independent_checks=len(probes),independent_passed=sum(p['passed'] for p in probes),
  champion_passed=all(c['ready'] and c['hard_contract_pass_rate']==1 and c['independent_all_passed'] for c in champions),
  all_ready_candidates_independent_passed=all(c['independent_all_passed'] for c in candidates if c['ready']),
  all_candidates_passed=all(c['ready'] and c['hard_contract_pass_rate']==1 and c['independent_all_passed'] for c in candidates),
  correction_copy=dict(autonomous_model_result=False,checks=len(repair['rows']),passed=sum(p['passed'] for p in repair['rows']),kind=repair['kind'])))
result=dict(rows=rows,all_passed=all(r['all_candidates_passed'] for r in rows),all_champions_passed=all(r['champion_passed'] for r in rows),all_ready_candidates_independent_passed=all(r['all_ready_candidates_independent_passed'] for r in rows),robot_trials=0,
 limitations=['One new A3 generation on each of two different accepted H7 contracts; not two repetitions of an identical contract.','Input grants, A2 targets, critics and historical cases retained; isolated source snapshot has explicit original hashes.','A2 final Host comparison-reuse change has 22 CPU checks and actual-code 39/39 replay; no fresh complete A2 model stage after that change.','Later read-guide, reason-precedence and state-table guidance is CPU/copy verified, without a fresh model stage.'])
(R/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
table='\n'.join(f"| {r['source_contract']} | {r['tokens']:,} | {r['responses']} / {r['compactions']} | {r['independent_passed']}/{r['independent_checks']} | {next(c for c in r['formal_candidates'] if c['champion'])['independent_passed']}/{next(c for c in r['formal_candidates'] if c['champion'])['independent_checks']} |" for r in rows)
(R/'README.md').write_text('''# 最后四元数提示修改后的A3模型验证

H8冻结598b868ab，在H7两份已接受A2合同上各重新运行一次A3。source_provenance.json保存原始来源hash；未修改旧stage、A2 epoch、critic或历史分数，未启动机器人。

| 冻结来源 | 完整provider token | 响应 / 压缩 | 全部候选独立检查 | 最终选中候选独立检查 |
|---|---:|---:|---:|---:|
'''+table+'''

两个选中候选各48/48正式case通过并READY；各自另一个候选也全部通过。6个新候选的四元数归一化问题均已修正，但两个第三候选被正式评分降级：

- 合同1：candidate_03正式29/48、非READY，独立几何20/20。窗口外命令与参考时序错误同时成立时，公开合同没有明确原因优先级，critic却精确要求sample_outside_window。候选先报tcp_pose_after_command有合理依据，归类为合同说明不足。新合同澄清副本加明确优先级，配套代码21/21，未回写原合同或评分。
- 合同2：candidate_03正式37/48、非READY，独立4/19。三条状态查表映射确实错误；修正副本从目标状态直接生成类别，19个原探针加81种两指起止状态组合，共100/100。

全部候选通过为false，选中候选与所有READY候选独立通过为true；不能合成一个“全通过”。修正副本不是模型自主成功，路径为independent_checks/repairs/H8_r1_candidate_03和H8_r2_candidate_03。

H8费用高于H7 A3的226,798/166,094：公开stage_read从2/0次升到16/9次，各有3次错误请求，出现重新读取和2/1次压缩。相同合同的brief大小分别相同，增加不能归因于初始合同变大或只归因于四元数提示。已经补充输入字段层级、历史ID用途和按具体需要批量读取的说明；这项末尾修复尚无新模型token收益数据。

两份A2公开I/O与数值常量不同，因此不冒充同合同的两个重复。A2最后的Host参数复用小修只有CPU及真实原expected_code回放39/39，没有新增完整A2模型阶段。完整任务成本为工程估计，机器人成功率未实测。
''')
print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False))
