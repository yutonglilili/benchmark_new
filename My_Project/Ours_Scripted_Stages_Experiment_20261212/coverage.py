"""Report real input branch coverage independently of critic scores."""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from policies.ours.runtime import restore_public
m=json.loads((ROOT/'manifest.json').read_text());rows=[]
for arm in m['arms']:
 for p in (Path(m['output_root'])/arm).glob('*/repeat_*/chain/result_A2.json'):
  result=json.loads(p.read_text())
  if result['status']!='complete':continue
  state=json.loads(Path(result['details']['state_file']).read_text());cfg=state['preparation_capability']
  prepared=json.loads((Path(cfg['root'])/'versions'/state['preparation_version']/'prepared.json').read_text())
  complete=json.loads(Path(prepared['result']).read_text());cases=restore_public(complete)['cases'];counts=dict(cases=len(cases),two_tcp_samples=0,two_part_observations=0,command_inside_start_inclusive=0)
  for c in cases:
   inp=c['inputs']
   tcp=inp.get('tcp_samples');parts=inp.get('part_samples')
   counts['two_tcp_samples']+=int(len(tcp)>=2 if isinstance(tcp,list) else inp.get('tcp_end') is not None and (inp.get('tcp_start') or inp.get('tcp_reference')) is not None)
   counts['two_part_observations']+=int(len(parts)>=2 if isinstance(parts,list) else inp.get('part_start') is not None and inp.get('part_end') is not None)
   command=inp.get('motion_command');start=inp.get('aperture_start_gap')
   if isinstance(command,dict):
    gap=command.get('gap_public_calls')
    counts['command_inside_start_inclusive']+=int(type(start) in (int,float) and type(gap) in (int,float) and 0<=gap<=start)
  rows.append(dict(arm=arm,repeat=result['repeat'],epoch=state['epoch_id'],**counts))
(ROOT/'real_case_coverage.json').write_text(json.dumps(dict(rows=rows,limitation='Prepared outputs depend on each A2 design. Pair counts describe presence, not proof of same entity, temporal order or rigid tracking. Equal case counts do not mean equal semantic coverage. Synthetic probes separately exercise unavailable real branches.'),indent=2)+'\n')
print(rows)
