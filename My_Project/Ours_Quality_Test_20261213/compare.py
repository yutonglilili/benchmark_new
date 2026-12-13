import json,pathlib
from pathlib import Path
D=Path(__file__).parent
u=json.load(open(D.parent/'Ours_Three_Task_Scripted_Experiment_20261212/results/rounds_and_usage.json'))['tasks']
m=json.load(open('early.json'))
for key,s in m['samples'].items():
 t='task_'+str(s['task']);a=u[t];p='outer_%02d'%s['outer'];q=p+'/problems/'+s['problem_id']
 print(key,[(n,x['total_tokens'],n in a['terminal_records_with_missing_usage']) for n,x in a['recorded_stage_usage'].items() if n==p+'/analysis' or n.startswith(q+'/')])
 path=Path(m['source_execution']['path'])/'ours/tasks'/t/q
 print([[(z['score_q']) for z in json.load(open(f))['candidate_summaries'] if z['inner']==int(f.parent.name[-1])] for f in sorted(path.glob('inner_*/feedback.json'))])
 f=next((D/'deliveries/quality'/key).rglob('problems.json'));print([i['tool_goal']['function'][:102] for i in json.load(open(f))['problems']])
