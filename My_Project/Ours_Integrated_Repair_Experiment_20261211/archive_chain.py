"""Archive and verify actual new-A2 production-chain receipts after completion."""
from pathlib import Path
import json,hashlib,shutil,sys
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from scripts.ours.experiments.stagewise_replay import read,write
m=read(ROOT/'manifest.json');base=Path(m['output_root'])/'E0/task12_o02_p01/repeat_1/chain';result=read(base/'result_chain.json')
assert result['status']=='complete',result
state=read(read(base/'result_A2.json')['details']['state_file']);epoch=state['epoch_id'];assert result['details']['a2_epoch']==epoch==result['details']['final_epoch']
task=base/'ours/tasks/task_12';problem=task/'outer_02/problems/p01';dest=ROOT/'chain/E0_task12_repeat1';rounds=[]
for folder in sorted(problem.glob('inner_*')):
 if not (folder/'receipt.json').exists():continue
 receipt=read(folder/'receipt.json');feedback=read(folder/'feedback.json');assert receipt['epoch_id']==feedback['epoch_id']==epoch
 stage=task/'stages/outer_02/problems/p01'/folder.name;packet=read(stage/'workspace/inputs/task_packet.json')
 assert packet['facts']['contract']['value']==state['facts']['final_contract']
 assert packet['facts']['evaluation']['value']['scoring']==state['critic']['scoring']
 assert packet['facts']['evaluation']['value']['parameters']==state['critic']['parameters']
 if folder.name=='inner_01':assert packet['facts']['feedback']['value'] is None
 else:
  previous=problem/f"inner_{int(folder.name[-2:])-1:02d}"/'feedback.json'
  def unpublish(value):
   if isinstance(value,list):return [unpublish(v) for v in value]
   if not isinstance(value,dict):return value
   result={k:unpublish(v) for k,v in value.items()}
   name=result.get('file')
   if isinstance(name,str) and name.startswith('inputs/'):
    published=stage/'workspace'/name;assert published.is_file()
    if result.get('sha256'):assert hashlib.sha256(published.read_bytes()).hexdigest()==result['sha256']
    result['file']=name.removeprefix('inputs/')
   return result
  assert unpublish(packet['facts']['feedback']['value'])==read(previous)
 for name in ['receipt.json','candidate_bindings.json']:write(dest/folder.name/name,read(folder/name))
 write(dest/folder.name/'feedback_summary.json',{k:feedback[k] for k in ['epoch_id','candidate_summaries','errors','scoring','top3','delivery_attempts']})
 source=stage/'sealed_submission';target=ROOT/'accepted'/('E0_task12_repeat1_'+folder.name)
 if source.exists():
  for file in source.rglob('*'):
   if not file.is_file():continue
   saved=target/file.relative_to(source)
   if saved.exists():assert saved.read_bytes()==file.read_bytes()
   else:
    saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,saved)
 rounds.append(dict(inner=folder.name,receipt=receipt,accepted_stage=str(stage),formal_feedback=str(folder/'feedback.json'),formal_feedback_sha256=hashlib.sha256((folder/'feedback.json').read_bytes()).hexdigest(),contract_verified=True,previous_feedback_verified=True))
measurements=[read(p) for p in sorted((problem/'measurements'/epoch).glob('*.json'))]
write(dest/'formal_measurements.json',measurements);write(dest/'result_chain.json',result)
write(dest/'verification.json',dict(epoch=epoch,final_epoch=result['details']['final_epoch'],a2_regenerated=False,technical_repairs=0,rounds=rounds,measurement_count=len(measurements),formal_case_count=len(state['case_plan']),limitations=['READY is this frozen critic’s production verdict; independent critic defects remain.','No quality-qualified optimization winner was available for a second chain.']))
print(json.dumps(dict(rounds=len(rounds),measurement_count=len(measurements),final=result)))
