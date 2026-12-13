import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ours.experiments.stagewise_replay import digest,source_inputs
A=Path(__file__).resolve().parent
source=Path('/data-training/lyt/outputs/ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution')
m=dict(source_execution=dict(path=str(source),resolved_sha256=digest(source/'resolved.json')),
 output_root='/data-training/lyt/outputs/ours_a45_paired_20261213',samples={},arms=json.loads((A/'arms.json').read_text()),
 execution=dict(python='/home/lyt/miniconda3/envs/lyt_isaac50/bin/python',offline_gpu=1,concurrency=3,stage_seconds=3000,inner_cap=3,environment_file=str(ROOT/'.env')),schedule=[])
for task,outer in ((11,4),(12,3),(15,5)):
 sid=f'task{task}_o{outer:02d}'
 m['samples'][sid]=dict(task=task,outer=outer,problem_id='p01',stages={r:f'ours/tasks/task_{task}/stages/outer_{outer:02d}/{n}' for r,n in [('A4','programs'),('A5','maintenance')]})
 for arm in m['arms']:m['schedule'].append(dict(arm=arm,sample=sid,repeat=1))
m['source_inputs']=source_inputs(m)
(A/'manifest.json').write_text(json.dumps(m,indent=2))
print('Frozen source closure:',m['source_inputs']['file_count'],'files')
