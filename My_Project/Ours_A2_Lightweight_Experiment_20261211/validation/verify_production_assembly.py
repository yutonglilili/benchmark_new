import sys,json,tempfile,threading,hashlib
from pathlib import Path
project=Path(sys.argv[1]);sys.path.insert(0,str(project))
from scripts.ours.experiments.stagewise_replay import freeze_material,read,write
from policies.ours.tool_pool.agent import Stages
from robolab.benchmark.stage_tools import StageTools
from policies.ours.tool_pool.packet_reader import Reader
class Assembled(BaseException):pass
source=Path('/data-training/lyt/outputs/ours_three_tasks_a2_stability_o5_i3_w4_20261211_015335/execution');config=read(source/'resolved.json');results=[]
from robolab.benchmark.storage import OUTPUT_ROOT
with tempfile.TemporaryDirectory(dir=OUTPUT_ROOT,prefix='integrated-assembly-') as tmp:
 for task,outer in [(11,4),(12,2),(15,3)]:
  root=Path(tmp)/'ours/tasks'/('task_'+str(task));shared=root.parent.parent/'library'
  manifest=read(source/'ours/tasks'/('task_'+str(task))/'task_manifest.json')
  stages=Stages(root,config['model'],3000,threading.Event(),assets=(manifest['agent_assets'],config['deployment']['python']))
  def stopped(*a,**kw):raise Assembled()
  stages.backend.run=stopped
  for role,suffix in [('A1','analysis'),('A2','problems/p01/target_critic'),('A3','problems/p01/inner_01'),('A4','programs'),('A5','maintenance')]:
   stage=f'outer_{outer:02d}/'+suffix;old=source/'ours/tasks'/('task_'+str(task))/'stages'/stage
   packet,material,cap=freeze_material(old,shared)
   workspace=root/'stages'/stage/'workspace'
   host=dict(cap['host_tools'],workspace=str(workspace))
   try:stages.run(stage,role,packet,material,accept=lambda _:None,host_tools=host)
   except Assembled:pass
   else:raise AssertionError('unexpected model path')
   issued=read(workspace/'inputs/task_packet.json');tools=StageTools(workspace,host)
   assert tools.handles('self_test')==(role=='A2')
   if role=='A2':
    assert 'a2_guide_prepare' in issued['facts']
    if 'design' not in __import__('policies.ours.tool_pool.views',fromlist=['A2_GUIDES']).A2_GUIDES:
     assert 'a2_guide_design' not in issued['facts']
     assert 'reader' not in issued['examples']
     assert read(workspace/'outputs/submission/submit.json')=={'status':'prepared'}
     assert not (workspace.parent/'host_checks').exists()
     assert not (workspace.parent/'acceptance.json').exists()
     assert (workspace.parent/'system_prompt.txt').read_text()==(project/'policies/ours/tool_pool/prompts/evaluation_prepare.md').read_text()
   if role in ('A4','A5'):
    assert 'cases' not in next(s for s in tools.schemas if s['name']=='packet_read')['parameters']['properties']
   if role=='A4':
    source_texts=[e['source'] for e in issued['facts']['program_source']['value']['files'].values() if 'source' in e]
    assert all(s in (workspace/'inputs/brief.md').read_text() for s in source_texts)
   results.append(dict(task=task,role=role,brief_bytes=(workspace/'inputs/brief.md').stat().st_size,packet_bytes=(workspace/'inputs/task_packet.json').stat().st_size,system_prompt_bytes=(workspace.parent/'system_prompt.txt').stat().st_size,grant_count=len(read(workspace.parent/'capability.json')['files']),source_version=issued['source_version']))
write(sys.argv[2],dict(model_calls=0,production_assembly=True,results=results));print('PASS',len(results))
