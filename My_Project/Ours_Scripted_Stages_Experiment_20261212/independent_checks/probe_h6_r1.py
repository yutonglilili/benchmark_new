"""Reuse independent geometry fixtures, adapting explicitly to H6 r1's public contract."""
from pathlib import Path
import copy,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
rows=copy.deepcopy(json.loads((ROOT/'H5_r1_probes.json').read_text()))
for row in rows:
 o=row['output'];name=row['name'];old=o.pop('unavailable_reason');old.pop('aperture_change_left');old.pop('aperture_change_right');old['aperture_change_rad']=None
 if old['commanded_displacement_m']=='no_commanded_target':old['commanded_displacement_m']='no_tcp_reference'
 if old['displacement_ratio']=='single_tcp_sample':old['displacement_ratio']='achieved_displacement_unavailable'
 if old['joint_rotation_deg'] is not None:old['joint_rotation_deg']='single_part_observation'
 old['hinge_radius_m']='part_center_not_tracked_point';o['unavailable_reason']=old;o['hinge_radius_uncertainty_m']=None
 if o['commanded_displacement_uncertainty_m'] is not None and name!='wrong_commanded_displacement_uncertainty_m':o['commanded_displacement_uncertainty_m']=.002
 if name=='open_stays_open_no_closure':o['not_decided_reason']='gripper_open_no_closure'
 if name=='same_call_window_start_command':
  # The grade is inclusive; this contract separately declares strict reference
  # ordering for the commanded magnitude. Test that conservative null explicitly.
  o.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None)
  old.update(commanded_displacement_m='reference_not_before_command',displacement_ratio='commanded_displacement_unavailable')
  row['basis']='Equal-gap command must still grade engaged. This contract explicitly requires strict pose-before-command for the magnitude, so it is null with its declared ordering reason.'
 row['basis']=row['basis'].replace('both commanded and achieved sigmas explicitly sqrt(2)*.002','commanded sigma .002 for one measured pose; achieved sigma sqrt(2)*.002')
 row.pop('effects',None)
(ROOT/'H6_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H6/task12_o02_p01/repeat_1/chain');p=base/'result_A2.json'
if not p.exists() or json.loads(p.read_text())['status']!='complete':print('prepared',len(rows));sys.exit()
s=json.loads(Path(json.loads(p.read_text())['details']['state_file']).read_text())
for row in rows:row['effects']={c['name']:'pass' if row['useful'] else 'fail' for c in s['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}
(ROOT/'H6_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n');r=examine(s,rows,ROOT/'H6_r1.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H6_r1');print(sum(x['passed'] for x in r['rows']),len(rows),flush=True)
