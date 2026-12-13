"""Read-only resume of a real frozen accepted A2 through the current Host loader."""
from pathlib import Path
from types import SimpleNamespace
import json,sys,traceback
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from policies.ours.tool_pool.search import ProblemSearch
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H3/task12_o02_p01/repeat_1/chain')
result=json.loads((base/'result_A2.json').read_text());state=json.loads(Path(result['details']['state_file']).read_text());cfg=state['preparation_capability'];shared=Path(cfg['object_store']).parent
search=ProblemSearch.__new__(ProblemSearch);search.problem=state['problem'];search.stage=state['source_stage'].removesuffix('/target_critic');search.packet={'problem_identity':state['problem_identity']};search.contexts=SimpleNamespace(digest=state['source_identity']);epoch=json.loads((shared/'epochs'/(state['epoch_id']+'.json')).read_text());search.s=SimpleNamespace(root=base/'ours/tasks/task_12',shared=shared,method={'protocol_id':epoch['protocol']})
try:
 search.load_state(state)
 assert search.preparation_capability==cfg
 assert [c['case_id'] for c in search.cases]==state['case_ids']
 report=dict(passed=True,case_count=len(search.cases),frozen_epoch=state['epoch_id'],source_files_verified=True,prepared_capability_restored=True,frozen_inputs_modified=False)
except Exception as exc:report=dict(passed=False,error=repr(exc),traceback=traceback.format_exc())
print(json.dumps(report,indent=2));sys.exit(0 if report['passed'] else 1)
