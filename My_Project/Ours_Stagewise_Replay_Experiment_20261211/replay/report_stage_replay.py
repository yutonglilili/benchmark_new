"""Read-only receipts and observable stage actions; excludes private reasoning."""
import json,os,sys,hashlib,csv
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent
PROJECT=Path('/home/lyt/benchmark_new/My_Project')
sys.path.insert(0,str(PROJECT))
from dotenv import load_dotenv
from scripts.reporting.codex_cost import split_usage
load_dotenv(PROJECT/'.env',override=False)
def load(p):return json.loads(p.read_text())
def save(p,x):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2))
def brief_result(x):
 fields=('ok','passed','state','sample_count','case_count','cached','reason_code','error_domain','error_type','error','preparation_version')
 out={k:x[k] for k in fields if k in x}
 if 'error' in out:out['error']=str(out['error'])[:500]
 if 'failures' in x:out['failures']=[{k:f[k] for k in ('step','case_ref','reason_code','message','expected','actual') if k in f} for f in x['failures']]
 return out
rows=[];homes={};all_receipts=[];global_ids=set()
base={r['task']+'_'+r['role']:r for r in load(ROOT/'baseline_tokens.json')}
for req in sorted(ROOT.glob('A*/ours/tasks/task_*/model/calls/*/request.json')):
 request=load(req);m=request['model'];workspace=Path(request['workspace']);parts=workspace.parts
 task=parts[parts.index('tasks')+1];role=load(workspace.parent/'capability.json')['role']
 stage='/'.join(parts[parts.index('stages')+1:-1]);ident=task+'_'+role
 if stage.endswith('inner_02'):ident+='_inner02'
 home=Path(os.environ.get('ROBOLAB_CODEX_RUNTIME_DIR','/data-training/lyt/outputs/.runtime/codex'))/hashlib.sha256((request['conversation_root']+json.dumps(m,sort_keys=True)+os.environ[m['api_key_env']]).encode()).hexdigest()[:24]
 files=sorted(home.glob('sessions/*/*/*/*.jsonl'));homes[ident]=dict(home=str(home),files=list(map(str,files)),workspace=str(workspace),request=str(req))
 seen={};counts=Counter();tools=Counter();events=[];calls={};conflicts=[];bash_local_tests=[]
 for file in files:
  for line in file.open():
   try:e=json.loads(line)
   except ValueError:continue
   p=e.get('payload',{});kind=e.get('type');ts=e.get('timestamp')
   if kind=='token_usage_record':
    rid=p['response_id'];c=dict(split_usage(p['usage']))
    if rid in seen:
     if seen[rid]!=c:conflicts.append(rid)
     continue
    if rid in global_ids:raise RuntimeError('cross-stage duplicate receipt')
    seen[rid]=c;global_ids.add(rid);counts.update(c)
    all_receipts.append(dict(stage_id=ident,timestamp=ts,response_id=rid,usage=p['usage'],source=str(file)))
   elif kind=='response_item' and p.get('type')=='function_call':
    name=p['name'];tools[name]+=1;calls[p['call_id']]=name
    try:a=json.loads(p.get('arguments') or '{}')
    except ValueError:a={}
    ev=dict(timestamp=ts,kind='call',name=name,call_id=p['call_id'])
    if name in ('prepare_cases','self_test'):ev['arguments']=a
    elif name in ('write_file','edit_file','read_file'):ev['paths']={k:v for k,v in a.items() if k in ('path','file','filename')}
    if name=='bash':
     cmd=a.get('command','');ev['command_preview']=cmd[:220]
     if any(t in cmd for t in ('self_test','run_critic_self_test','evaluate(','check_effect(','prepare_inputs(')):
      bash_local_tests.append(ev)
    events.append(ev)
   elif kind=='response_item' and p.get('type')=='function_call_output':
    name=calls.get(p.get('call_id'))
    if name in ('self_test','prepare_cases'):
     try:x=json.loads(p['output'])
     except (ValueError,TypeError):continue
     events.append(dict(timestamp=ts,kind='result',name=name,call_id=p['call_id'],result=brief_result(x)))
 budget=load(workspace.parent/'budget.json');bseconds=budget.get('used_seconds',0)
 live=sum(max(0,datetime.now(timezone.utc).timestamp()-j['started_at']) for j in budget.get('jobs',{}).values() if j['status']=='running')
 wrapper=req.with_name('response.json');terminal=load(wrapper).get('payload',{}) if wrapper.is_file() else {}
 old=base.get(ident);row=dict(id=ident,task=task,role=role,stage=stage,**dict(counts),native_files=len(files),receipt_conflicts=len(conflicts),wrapper_present=wrapper.is_file(),usage_unknown=terminal.get('usage_unknown'),budget_used_seconds=bseconds,live_job_seconds=live,tool_calls=dict(tools),local_test_command_count=len(bash_local_tests))
 if old:
  row['old_total_tokens']=int(old['total_tokens']);row['token_change_pct']=(counts['total_tokens']/int(old['total_tokens'])-1)*100
 rows.append(row)
 save(ROOT/'analysis/tool_events'/f'{ident}.json',dict(id=ident,events=events,local_test_command_candidates=bash_local_tests))
save(ROOT/'native_homes.json',homes)
save(ROOT/'analysis/token_receipts.json',all_receipts)
save(ROOT/'analysis/stage_metrics.json',dict(created=datetime.now(timezone.utc).isoformat(),rows=rows,totals=dict(sum((Counter({k:r.get(k,0) for k in ('input_tokens','output_tokens','total_tokens','responses','cache_hit_input_tokens','cache_miss_input_tokens','reasoning_output_tokens','other_output_tokens')}) for r in rows),Counter()))))
cols=['id','stage','total_tokens','input_tokens','output_tokens','cache_hit_input_tokens','cache_miss_input_tokens','reasoning_output_tokens','other_output_tokens','responses','old_total_tokens','token_change_pct','budget_used_seconds','live_job_seconds','wrapper_present','usage_unknown','local_test_command_count']
with (ROOT/'analysis/token_comparison.csv').open('w') as f:
 w=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore');w.writeheader();w.writerows(rows)
for r in rows:print(r['id'],r['total_tokens'],r['responses'],'delta',round(r.get('token_change_pct',0),1),'tools',sum(r['tool_calls'].values()),'closed',r['wrapper_present'])
