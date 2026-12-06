"""Launch latest-tree task15 full acceptance, preserving the confirmed protocol."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.request import build_opener,ProxyHandler
import json,os,sys,time,hashlib,subprocess,shutil,yaml
REPO=Path('/home/lyt/benchmark_new/My_Project');sys.path.insert(0,str(REPO))
from robolab.benchmark.unified import resolve,environment,source_manifest_sha256
from robolab.benchmark.process_job import _process_identity
from robolab.benchmark.model_runtime import check_model_runtime,verified_codex
from robolab.benchmark.aspire_execution import _POLICY_RESULT_GRACE_SECONDS
BASE=Path('/data-training/lyt/outputs')
previous=BASE/'ours_task15_v6_mpsfix_i1_o1_2gpu3workers_full_20261205_235108'
fix_root=previous/'retry_fix'
cpu=json.loads((fix_root/'regression_result.json').read_text())
assert cpu['returncode']==0 and '\nOK\n' in (fix_root/'regression.log').read_text()
proof=json.loads((previous/'before_retry_fix/real_owner_proof.json').read_text())
assert proof['run_status']=='interrupted' and not proof['live_matching_owners']
assert all(x['stopped'] is True for x in proof['mps_cleanup'])
assert proof['unconfirmed_supervisor_results'], 'Retain original false proof; never resume this run'
for item in proof['owner_identities']:
    assert _process_identity(item['owner']['pid']) != item['owner'], 'Prior recorded owner still alive'
stamp=datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d_%H%M%S')
root=BASE/('ours_task15_v6_grace600_retry2_i1_o1_2gpu3workers_full_'+stamp);root.mkdir()
launch=root/'launch';launch.mkdir();shutil.copy2(__file__,launch/'reproducer.py');run=root/'execution'
source=BASE/'ours_task15_evidence_cleanup_fix_20261205_150638/task15_full_grace300_gpu2_4_20261205_204327/launch/benchmark.yaml'
config=yaml.safe_load(source.read_text());config['ours']['pool_scope_id']='ours_task15_v6_grace600_retry2_full_'+stamp
config['ours'].update(max_inner_rounds=1,max_outer_rounds=1)
path=launch/'benchmark.yaml';path.write_text(yaml.safe_dump(config,sort_keys=False));cfg=resolve(path,'ours',tasks=['task_15'])
assert cfg['runtime']['gpu_groups']==[[2,4]] and cfg['runtime']['workers_per_task']==6
assert _POLICY_RESULT_GRACE_SECONDS==600 and cfg['ours']['agent_stage_seconds']==3000
gold=json.loads((fix_root/'source.sha256.json').read_text())
assert cfg['source_sha256']==gold,'Current source differs from the CPU-regressed production snapshot; inspect before launch'
env=environment(cfg,run);env['HOME']=str(root/'runtime-home');Path(env['HOME']).mkdir()
check_model_runtime(cfg['model'],env);_,version=verified_codex(cfg['model'],env)
opener=build_opener(ProxyHandler({}));services=[]
for url in ('http://127.0.0.1:8114/health','http://127.0.0.1:8115/health','http://127.0.0.1:8122/health'):
    with opener.open(url,timeout=10) as response:
        data=json.load(response);assert data['status']=='ok';services.append(dict(url=url,result=data))
samples=[]
for index in range(6):
    result=subprocess.run(['nvidia-smi','--query-gpu=index,uuid,memory.used,memory.free,utilization.gpu','--format=csv,noheader'],capture_output=True,text=True,timeout=10)
    assert result.returncode==0;samples.append(dict(at=time.time(),csv=result.stdout))
    if index<5:time.sleep(.5)
(launch/'gpu_selection.json').write_text(json.dumps(dict(chosen=[2,4],workers_per_gpu=3,samples=samples,reason='Same validated placement; GPU2/4 have room for three SDK workers. Shared host/GPU load is recorded; no foreign process is altered.'),indent=2))
for name,digest in cfg['source_sha256'].items():
    src=REPO/name;assert hashlib.sha256(src.read_bytes()).hexdigest()==digest
    dst=launch/'frozen_runtime'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
(launch/'frozen_runtime.sha256.json').write_text(json.dumps(cfg['source_sha256'],indent=2,sort_keys=True))
for task in cfg['selected_tasks']:
    for key in ('task_file','seed_file'):
        p=REPO/task[key];dst=launch/'task_assets'/task[key];dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst)
for filename,args in [('starting_worktree.diff',['git','diff','--binary']),('starting_status.txt',['git','status','--short']),('starting_head.txt',['git','rev-parse','HEAD'])]:
    result=subprocess.run(args,cwd=REPO,capture_output=True,text=True,check=True);(launch/filename).write_text(result.stdout)
(launch/'preflight.json').write_text(json.dumps(dict(cpu=cpu,cpu_log=str(fix_root/'regression.log'),previous_stopped_run=str(previous),previous_unconfirmed_proof_retained=True,services=services,codex_version=version,source_files=len(gold),source_manifest_sha256=source_manifest_sha256(cfg),gpus=[2,4],workers_per_gpu=3,inner_rounds=1,outer_rounds=1,seeds=cfg['seeds'],result_grace_seconds=600,finalization_retries=2,policy_seconds=300,agent_stage_seconds=3000,scope='Uninstrumented latest-tree complete method acceptance: W0, A12, A3, A4, real development, A5, validation, held-out, cleanup. Existing method/Case/Rebuffer/proof gates unchanged.'),indent=2))
fix=BASE/'aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full'
assert fix.is_dir()
args=[cfg['deployment']['python'],'-B','scripts/benchmark.py','run','--architecture','ours','--config',str(path),'--tasks','task_15','--ours-fix-source',str(fix),'--output',str(run)]
from policies.ours.tool_pool.execution import FINALIZATION_RETRIES
assert FINALIZATION_RETRIES==2
assert not run.exists(),'Benchmark creates its own fresh execution directory'
with (launch/'controller.log').open('xb') as log:
    child=subprocess.Popen(args,cwd=REPO,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
record=dict(argv=args,cwd=str(REPO),owner=_process_identity(child.pid),launched_at=time.time(),log=str(launch/'controller.log'),output=str(run),source_manifest_sha256=source_manifest_sha256(cfg),source_files=len(gold),storage_environment={k:env[k] for k in ('HOME','TMPDIR','ROBOLAB_EXPERIMENT_STORAGE_DIR','LYT_NAVIGATION_MAP_CACHE_DIR')})
(launch/'process.json').write_text(json.dumps(record,indent=2))
(BASE/'ours_task15_latest_full_active.json').write_text(json.dumps(dict(root=str(root),execution=str(run),launch_process=str(launch/'process.json')),indent=2))
print(json.dumps(dict(root=str(root),owner=record['owner'],source_files=len(gold),codex_version=version)))
