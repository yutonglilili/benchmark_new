import json,subprocess,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
m=json.loads((HERE/'manifest_a5_provenance.json').read_text())
tree=Path('/data-training/lyt/ours_a45_worktrees_20261213/a5_effect_scope');project=tree/'My_Project'
if not tree.exists():subprocess.run(['git','worktree','add','--detach',str(tree),m['arms']['a5_provenance']['commit']],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
for name in ('policies/ours/tool_pool/scripted_stage.py','policies/ours/tool_pool/scripted_workflow.py','policies/ours/tool_pool/prompts/scripted/A4.md','policies/ours/tool_pool/prompts/scripted/A5.md','scripts/ours/tests/test_scripted_program_delivery.py'):
 shutil.copy2(ROOT/name,project/name)
subprocess.run(['git','add','My_Project/policies/ours','My_Project/scripts/ours/tests/test_scripted_program_delivery.py'],cwd=tree,check=True)
if subprocess.check_output(['git','diff','--cached','--name-only'],cwd=tree).strip():subprocess.run(['git','-c','user.name=Codex','-c','user.email=codex@local','commit','-m','Distinguish absent effect checks from absent consumer actions'],cwd=tree,check=True,stdout=subprocess.DEVNULL)
commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=tree,text=True).strip()
m['arms']['a5_effect_scope']=dict(project_root=str(project),commit=commit,stage_workflow='scripted_v1',model_overrides={})
rows=[dict(arm='a5_effect_scope',sample=s,repeat=repeat,roles='A5') for repeat in (1,2) for s in m['samples']]
m['schedule']+=rows;m['execution_schedule']=rows;m['scheduler_concurrency']=2
(HERE/'manifest_a5_effect_scope.json').write_text(json.dumps(m,indent=2))
print('new arm',commit)
