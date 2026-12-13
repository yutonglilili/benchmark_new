"""Repair zero-travel arithmetic in a new CPU-only copy; preserve old epoch."""
from pathlib import Path
import sys,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
from scripts.ours.experiments.stagewise_replay import read,write
ROOT=Path(__file__).resolve().parent
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H1/task12_o02_p01/repeat_1/chain')
state_file=read(base/'result_A2.json')['details']['state_file'];state=read(state_file);old=state['critic_code']
code=old.replace("        elif travel <= 0.0:\n            reasons.append('achieved_displacement_unavailable')\n",'')
code=code.replace('ratio * math.sqrt((sigma_a / travel) ** 2 + (sigma_c / span) ** 2)','math.hypot(sigma_a / span, travel * sigma_c / (span * span))')
if code==old:raise ValueError('repair not applied')
dest=ROOT/'repairs/H1_r1';dest.mkdir(parents=True,exist_ok=True);(dest/'critic.py').write_text(code)
r=examine(dict(state,critic_code=code),read(ROOT/'H1_r1_probes.json'),dest/'probe_results.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/independent_cpu/H1_r1_zero_fixed')
write(dest/'provenance.json',dict(source_state=state_file,original_code_sha256=hashlib.sha256(old.encode()).hexdigest(),fixed_code_sha256=hashlib.sha256(code.encode()).hexdigest(),production_epoch_modified=False,model_calls=0,scope='Correct quotient uncertainty at measured zero numerator; scientific denominator-zero branch stays unavailable.'))
print({'passed':r['passed'],'checks':len(r['rows'])})
