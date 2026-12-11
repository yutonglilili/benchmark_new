"""Archive bounded public receipts/config identities, never native reasoning logs."""
import json,hashlib,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from policies.ours.runtime import restore_public
from policies.ours.tool_pool.storage import identity
from scripts.ours.experiments.stagewise_replay import read,write
m=read(ROOT/'manifest.json');output=Path(m['output_root']);coverage=[];index=[]
def redact(value):
 if isinstance(value,dict):return {k:('REDACTED' if k.lower() in {'api_key','password','secret','access_token','refresh_token','authorization','experimental_bearer_token'} else redact(v)) for k,v in value.items()}
 if isinstance(value,list):return [redact(v) for v in value]
 return value
for base in sorted(output.glob('E*/*/repeat_*/*')):
 if not (base/'identity.json').is_file():continue
 relative=base.relative_to(output);dest=ROOT/'receipts'/relative
 for name in ['identity.json','resolved.json','result_A1.json','result_A2.json','result_A3.json','result_chain.json']:
  if (base/name).is_file():write(dest/name,redact(read(base/name)))
 for stage in base.glob('ours/tasks/*/stages/outer_*/problems/*/*'):
  if not stage.is_dir():continue
  for name in ['acceptance.json','budget.json']:
   if (stage/name).is_file():write(dest/'stages'/stage.name/name,redact(read(stage/name)))
 if (base/'result_A2.json').is_file() and read(base/'result_A2.json')['status']=='complete':
  statefile=Path(read(base/'result_A2.json')['details']['state_file']);state=read(statefile)
  write(dest/'a2_state_summary.json',{k:state[k] for k in ['epoch_id','source_submission','source_files','preparation_version','case_plan']})
  frozen=read(Path(state['preparation_capability']['root'])/'versions'/state['preparation_version']/'prepared.json');full=read(frozen['result']);assert identity(full)==frozen['result_identity'];inputs=[restore_public(c['inputs']) for c in full['cases']]
  coverage.append(dict(arm=relative.parts[0],sample=relative.parts[1],repeat=relative.parts[2],total=len(inputs),attempted=full['attempted'],exclusions=len(full['exclusions']),classification=dict(Counter(c['evaluation_status'] for c in state['case_plan'])),tcp_end_count=sum(c.get('tcp_end') is not None for c in inputs),two_part_observations=sum(c.get('part_start') is not None and c.get('part_end') is not None for c in inputs),epoch=state['epoch_id'],result_identity=frozen['result_identity']))
  index.append(dict(run=str(relative),state_file=str(statefile),state_sha256=hashlib.sha256(statefile.read_bytes()).hexdigest(),prepared_result=frozen['result'],prepared_result_identity=frozen['result_identity']))
# Exact generated nonsecret Codex settings; credentials never copied.
import tomllib
for row in read(ROOT/'summary.json')['rows']:
 data=read(ROOT/row['details']);path=Path(data['config_toml'])
 if path.exists():
  config=tomllib.loads(path.read_text());public={k:config.get(k) for k in ['model','model_provider','model_context_window','model_auto_compact_token_limit','model_reasoning_effort']}
  write(ROOT/'config_summaries'/(Path(row['details']).stem+'.json'),dict(stage=data['stage'],native_home=data['native_home'],settings=public))
write(ROOT/'independent_checks/formal_coverage.json',coverage);write(ROOT/'receipt_index.json',index)
print(json.dumps(dict(accepted_a2_count=len(index),coverage=coverage)))
