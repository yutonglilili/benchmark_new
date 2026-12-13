"""Build the failed public A4 delivery after only helper transport/import repair."""
import copy,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from scripts.ours.experiments.stagewise_replay import build_service,read
from policies.ours.tool_pool.scripted_stage import materialize_delivery
from policies.ours.tool_pool.builder import Builder
m=read(HERE/'manifest.json');m=copy.deepcopy(m)
m['output_root']='/data-training/lyt/outputs/ours_a45_helper_repair_check_20261213'
base,svc,packet,materials,_=build_service(m,'scripted','task11_o04',1,'A4','independent')
old=Path('/data-training/lyt/outputs/ours_a45_paired_20261213/scripted/task11_o04/repeat_1/independent_A4/ours/tasks/task_11/stages/outer_04/programs/workspace/outputs/submission')
helper=(old/'program_01/pull_core.py').read_text()
programs=[dict(code=(p/'policy.py').read_text().replace('import pull_core','from helpers import pull_core'),aliases=read(p/'tool_requirements.json')['aliases']) for p in sorted(old.iterdir()) if p.is_dir()]
target=base/'transport_repair'
if not target.exists():materialize_delivery('A4',dict(programs=programs,shared_helpers={'pull_core.py':helper}),target)
source=Path(m['source_execution']['path'])/'ours/tasks/task_11'
incumbent=Builder.verify(read(source/'programs'/packet['current_program']['program_id']/'bundle.json'))
svc.builder=Builder(svc.root,svc.pool,svc.manifest,python=svc.config['deployment']['python'])
built,errors=svc._build_programs(target,packet['formal_tools']|packet['candidates'],packet['candidates'],incumbent)
result=dict(accepted_program_count=len(built),errors=errors,model_calls=0,robot_trials=0,
 change='Move helper into helpers package, copy shared helper into both programs, change only import binding; no policy algorithm repair.')
(HERE/'helper_repair_build_verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
assert len(built)==2 and not errors
