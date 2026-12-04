"""Offline comparison only; no model, GPU, task success or token claims."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

source=Path(sys.argv[1]);output=Path(sys.argv[2]);mode=sys.argv[3]
sys.path[:]=[str(source),str(source/'scripts/ours/tests'),*[p for p in sys.path if p and not p.startswith('/home/lyt/benchmark_new')]]
from robolab.benchmark.storage import storage_environment,prepare_storage
env=storage_environment(output);prepare_storage(env);os.environ.update(env)
os.environ.update(OURS_TEST_OUTPUT=str(output/'cases'),HOME=str(output/'home'),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
Path(os.environ['HOME']).mkdir(parents=True,exist_ok=True)
from test_offline_scoring import batch_workspace
from policies.ours.tool_pool.storage import read_json
workspace=batch_workspace({n:f'def run(x): return {{"score":x["value"]+{i}}}' for i,n in enumerate(('a','b','c'))},
                          values=[(seed,value) for seed in range(1,13) for value in range(4)])
args=[sys.executable,'-B','inputs/self_test.py','A3','outputs/submission','--out','outputs/self_test/bench']
if mode=='baseline':args+=['--cases','all']
t=time.perf_counter();response=subprocess.run(args,cwd=workspace,capture_output=True,text=True,timeout=180)
elapsed=time.perf_counter()-t
(output/'stdout.log').write_text(response.stdout);(output/'stderr.log').write_text(response.stderr)
calls=[]
for path in (workspace/'outputs/self_test/bench/calls').glob('*/input/request.json'):
 request=read_json(path);calls.append(dict(mode=request['mode'],inputs=request.get('inputs')))
from collections import Counter
summary=read_json(workspace/'outputs/self_test/bench/summary.json')
result=dict(source=str(source),workspace=str(workspace),returncode=response.returncode,wall_seconds=elapsed,
            case_count=48,candidate_count=3,isolated_calls=dict(Counter(r['mode'] for r in calls)),state=summary['state'])
(output/'metrics.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
raise SystemExit(response.returncode)
