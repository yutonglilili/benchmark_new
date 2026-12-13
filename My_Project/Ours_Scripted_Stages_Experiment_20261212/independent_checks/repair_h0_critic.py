"""Reproduce narrow H0 critic fixes in a NEW CPU-only copy; never alter the accepted epoch."""
from pathlib import Path
import sys,re,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
from scripts.ours.experiments.stagewise_replay import read,write
ROOT=Path(__file__).resolve().parent
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H0/task12_o02_p01/repeat_1/chain')
state=read(read(base/'result_A2.json')['details']['state_file']);original=state['critic_code']
code=original.replace("if field in expected_null:\n            scores.append", "if field in expected_null:\n            if output.get(field) is not None:\n                return 0.0\n            scores.append")
code=re.sub(r'def _reason_ok\(field, expected_reason, reason\):.*?(?=\n\ndef _unavailable_quality)',"def _reason_ok(field, expected_reason, reason):\n    # This target publishes closed reason enums; preserve exact semantics.\n    return reason == expected_reason\n",code,flags=re.S)
code=code.replace("if expected_uncertainty is None or field == 'hinge_radius_m':", "if expected_uncertainty is None:")
if code==original:raise RuntimeError('repair did not apply')
fixed=dict(state,critic_code=code);dest=ROOT/'repairs/H0_r1';dest.mkdir(parents=True,exist_ok=True)
(dest/'critic.py').write_text(code)
result=examine(fixed,read(ROOT/'H0_r1_probes.json'),dest/'probe_results.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/independent_cpu/H0_r1_fixed_critic')
write(dest/'provenance.json',dict(original_code_sha256=hashlib.sha256(original.encode()).hexdigest(),fixed_code_sha256=hashlib.sha256(code.encode()).hexdigest(),original_state_file=read(base/'result_A2.json')['details']['state_file'],production_epoch_modified=False,model_calls=0,
 limitation='Critic implementation fixes only. The original preparer still conflates door and handle observations; this copied critic does not make that epoch production-ready.'))
print({'passed':result['passed'],'checks':len(result['rows'])})
