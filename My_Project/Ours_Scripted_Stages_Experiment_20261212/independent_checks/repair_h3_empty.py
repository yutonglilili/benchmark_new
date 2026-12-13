"""Explicitly labelled design correction in a new copy; never alter accepted epochs."""
from pathlib import Path
import json,copy,hashlib,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H3/task12_o02_p01/repeat_2/chain');r=json.loads((base/'result_A2.json').read_text());old=json.loads(Path(r['details']['state_file']).read_text());new=copy.deepcopy(old)
oldcode=new['critic_code'];phrase='holding = [s[p] < OPEN_RAD - MATERIAL_MARGIN_RAD for p in (0, 1)]';assert oldcode.count(phrase)==1
new['critic_code']=oldcode.replace(phrase,'holding = [CLOSED_RAD < s[p] < OPEN_RAD - MATERIAL_MARGIN_RAD for p in (0, 1)]')
t=new['target']['output_description'];oldphrase='holding_start(p) = s_p < 0.0435 - 0.0010';assert oldphrase in t;new['target']['output_description']=t.replace(oldphrase,'holding_start(p) = 0.0015 < s_p < 0.0435 - 0.0010')
new['epoch_id']='manual-design-copy:'+hashlib.sha256(new['critic_code'].encode()).hexdigest();out=ROOT/'repairs/H3_r2';out.mkdir(parents=True,exist_ok=True)
(out/'critic.py').write_text(new['critic_code']);(out/'target.json').write_text(json.dumps(new['target'],indent=2)+'\n')
result=examine(new,json.loads((ROOT/'H3_r2_probes.json').read_text()),out/'independent_check.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H3_r2_corrected')
(out/'provenance.json').write_text(json.dumps(dict(original_epoch=old['epoch_id'],original_modified=False,kind='manual design correction; not an accepted runtime repair or autonomous model result',correction='Exclude mechanical closed empty start from prior loaded contact',critic_sha256=hashlib.sha256(new['critic_code'].encode()).hexdigest(),probe_sha256=hashlib.sha256((ROOT/'H3_r2_probes.json').read_bytes()).hexdigest()),indent=2)+'\n')
print(sum(x['passed'] for x in result['rows']),len(result['rows']),flush=True)
