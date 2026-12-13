from pathlib import Path
import json,subprocess as sp,shutil,sys
D=Path(__file__).resolve().parent;P=D.parent
prev=P/'Ours_A4_A5_Optimization_20261213'
m=json.loads((prev/'manifest_a4_reuse.json').read_text())
tree=Path('/data-training/lyt/ours_quality_1213/My_Project')
if not tree.exists():sp.run(['git','worktree','add','--detach',str(tree.parent),m['arms']['a4_reuse']['commit']],check=True)
for f in json.loads((P/'Ours_A1_A4_Quality_Changes_20261213/manifest.json').read_text()):
 shutil.copyfile(P/f,tree/f)
def git(*args):return sp.check_output(['git',*args],cwd=tree,text=True).strip()
git('add','policies/ours/tool_pool','scripts/ours/tests')
if git('diff','--cached','--name-only'):git('-c','user.name=Codex','-c','user.email=codex@local','commit','-m','Freeze quality diagnostics and stage guidance')
sys.path.insert(0,str(tree))
from scripts.ours.experiments.stagewise_replay import source_inputs
m['arms']=dict(quality=dict(commit=git('rev-parse','HEAD'),project_root=str(tree),stage_workflow='scripted_v1',model_overrides={}))
m.pop('execution_schedule',None)
m['output_root']='/data-training/lyt/outputs/ours_quality_1213'
for sid,s in m['samples'].items():s['stages'].pop('A5')
def write(name,roles):
 m['schedule']=[dict(arm='quality',sample=k,repeat=1,roles=roles) for k in m['samples']]
 m['source_inputs']=source_inputs(m)
 (D/name).write_text(json.dumps(m,indent=2))
for f in ['run_pairs.py','run_behavior.py']:shutil.copyfile(prev/f,D/f)
write('manifest.json','A4')
m['output_root']+='_early'
m['samples']={}
for task,n,p in [(11,1,2),(12,3,2),(15,5,1)]:
 base=f'ours/tasks/task_{task}/stages/outer_{n:02d}/';problem=f'p{p:02d}'
 m['samples'][f'task{task}_o{n:02d}']=dict(task=task,outer=n,problem_id=problem,stages=dict(A1=base+'analysis',A2=base+'problems/'+problem+'/target_critic',A3=base+'problems/'+problem+'/inner_01'))
write('early.json','A2')
