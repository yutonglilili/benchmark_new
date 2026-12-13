"""Replay previously rejected public source calls; no model or policy execution."""
import hashlib,json,sys,tempfile
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from policies.ours.tool_pool.scripted_workflow import execute
summary=json.loads((HERE/'results/usage_summary.json').read_text());rows=[]
with tempfile.TemporaryDirectory() as tmp:
 stage=Path(tmp);workspace=stage/'workspace';inputs=workspace/'inputs';inputs.mkdir(parents=True)
 (inputs/'task_packet.json').write_text(json.dumps({'role':'A4'}));(inputs/'stage_context.json').write_text('{}')
 (stage/'capability.json').write_text(json.dumps({key:hashlib.sha256((inputs/name).read_bytes()).hexdigest() for key,name in [('packet_sha256','task_packet.json'),('stage_context_sha256','stage_context.json')]}))
 cap=dict(role='A4',workspace=str(workspace));seen=set()
 for row in summary['rows']:
  if row['arm']!='scripted_v2' or row['role']!='A4':continue
  detail=json.loads((HERE/'results'/row['details']).read_text());calls={}
  for path in detail['raw_usage_sources']:
   with Path(path).open() as stream:
    for line in stream:
     try:e=json.loads(line)
     except ValueError:continue
     p=e.get('payload',{})
     if e.get('type')!='response_item':continue
     if p.get('type')=='function_call' and p.get('name')=='stage_deliver':
      try:args=json.loads(p.get('arguments') or '{}')
      except ValueError:continue
      if set(args)=={'arguments'}:args=json.loads(args['arguments']) if isinstance(args['arguments'],str) else args['arguments']
      calls[p['call_id']]=args
     if p.get('type')!='function_call_output' or p.get('call_id') in seen:continue
     raw=p.get('output');raw=raw if isinstance(raw,str) else json.dumps(raw)
     if 'source requires 1' not in raw or '16000' not in raw:continue
     args=calls[p['call_id']];seen.add(p['call_id'])
     content=args['payload']['content'];assert len(content)>16000
     with patch('policies.ours.tool_pool.agent.require_active_stage'):
      result=execute(workspace,cap,'stage_deliver',args)
     sha=hashlib.sha256(content.encode()).hexdigest()
     assert result['source_ref']==sha and result['ready_for_acceptance'] is False
     assert (stage/'scripted/sources'/(sha+'.txt')).read_bytes()==content.encode()
     rows.append(dict(sample=row['sample'],call_id=p['call_id'],characters=len(content),bytes=len(content.encode()),sha256=sha,stored_exactly=True,accepted=False))
result=dict(model_calls=0,policy_executions=0,rows=rows,all_preserved=all(r['stored_exactly'] for r in rows),scope='Actual public tool-call replay; does not estimate counterfactual token savings or rerun historical programs.')
(HERE/'source_chunk_replay_audit.json').write_text(json.dumps(result,indent=2))
print(json.dumps(dict(replayed=len(rows),all_preserved=result['all_preserved'])))
