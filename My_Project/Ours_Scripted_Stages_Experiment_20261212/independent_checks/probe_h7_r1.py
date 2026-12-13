"""Adapt independent planar geometry to H7 r1's explicit public constants/schema."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H7/task12_o02_p01/repeat_1/chain')
rows=[]
for row in copy.deepcopy(json.loads((ROOT/'H7_r2_probes.json').read_text())):
 name=row['name']
 if name in ['missing_one_pad','different_tracked_points']:continue
 x=row['inputs'];o=row['output'];tcp=x.pop('tcp_samples');parts=x.pop('part_samples')
 x.update(tcp_reference=tcp[0] if tcp else None,tcp_end=tcp[1] if len(tcp)>1 else None,
          part_start=parts[0] if parts else None,part_end=parts[1] if len(parts)>1 else None)
 for p in [x['part_start'],x['part_end']]:
  if p is not None:p['handle_point_world']=p.pop('tracked_point_world');p.pop('tracked_feature_id')
 old=o.pop('unavailable_reason')
 mapping={'aperture_change_left':'aperture_change_rad','commanded_displacement':'commanded_displacement_m','achieved_displacement':'achieved_displacement_m','displacement_ratio':'displacement_ratio','joint_rotation':'joint_rotation_deg','hinge_radius':'hinge_radius_m'}
 o['unavailable_reason']={new:old[key] for key,new in mapping.items()}
 for key,val in list(o['unavailable_reason'].items()):
  o['unavailable_reason'][key]={'no_part_sample':'part_not_observable','single_tcp_sample':'no_end_tcp_pose'}.get(val,val)
 for key in ['commanded_displacement_uncertainty_m','achieved_displacement_uncertainty_m','displacement_ratio_uncertainty']:
  if o[key] not in (None,0):o[key]*=.002/.005
 for key in ['left','right']:
  if o['aperture_change_uncertainty_rad'][key] not in (None,0):o['aperture_change_uncertainty_rad'][key]*=.0001/.001
 if o['hinge_radius_uncertainty_m'] not in (None,0):
  theta=math.radians(abs(o['joint_rotation_deg']));chord=2*math.sin(theta/2)
  o['hinge_radius_uncertainty_m']=math.hypot(math.sqrt(2)*.005/(2*math.sin(theta/2)),chord*math.cos(theta/2)/(4*math.sin(theta/2)**2)*math.radians(math.sqrt(2)*1.5))
 if name=='command_at_start':
  # This public contract permits a coincident measured reference/command.
  x['tcp_reference']['gap_public_calls']=15
  o.update(commanded_displacement_m=.05,commanded_displacement_uncertainty_m=math.sqrt(2)*.002,displacement_ratio=0.,displacement_ratio_uncertainty=math.sqrt(2)*.002/.05)
  o['unavailable_reason'].update(commanded_displacement_m=None,displacement_ratio=None)
  row['basis']='H7 r1 explicitly accepts reference/command/window-start equality, for both engagement and commanded magnitude.'
 if name=='stays_open':o['not_decided_reason']='no_closure_commanded'
 row.pop('effects',None);row['basis']+=' H7 r1 published sigmas: aperture .0001 rad/reading, TCP and command .002m, tracked handle point .005m, orientation1.5deg.'
 rows.append(row)
r=copy.deepcopy(rows[0]);r['name']='missing_aperture_pair';r['inputs']['aperture_start_rad']=None;r['output'].update(engagement='insufficient_evidence',not_decided_reason='aperture_unavailable',aperture_change_rad={'left':None,'right':None},aperture_change_uncertainty_rad={'left':None,'right':None});r['output']['unavailable_reason']['aperture_change_rad']='aperture_unavailable';r['basis']='Missing whole aperture reading is allowed by this schema; measured displacement fields are independent.';rows.append(r)
r=copy.deepcopy(rows[0]);r['name']='near_open_deadband';r['inputs']['aperture_end_rad']=[.0425,.0425];r['output'].update(engagement='insufficient_evidence',not_decided_reason='no_closure_commanded',aperture_change_rad={'left':-.0015,'right':-.0015});r['basis']='Public critic.parameters sets open threshold .0435-.0015=.042, so .0425 is already open.';rows.append(r)
r=copy.deepcopy(rows[0]);r['name']='loaded_to_closed_loss';r['inputs'].update(aperture_start_rad=[.02,.02],aperture_end_rad=[0,.02]);r['output'].update(engagement='slipping',aperture_change_rad={'left':-.02,'right':0.});r['basis']='This contract recognizes a previously loaded pad becoming unloaded at either mechanical limit.';rows.append(r)
(ROOT/'H7_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
p=BASE/'result_A2.json'
if not p.exists() or json.loads(p.read_text())['status']!='complete':print('prepared',len(rows));sys.exit()
state=json.loads(Path(json.loads(p.read_text())['details']['state_file']).read_text())
for row in rows:row['effects']={c['name']:'pass' if row['useful'] else 'fail' for c in state['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}
(ROOT/'H7_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
r=examine(state,rows,ROOT/'H7_r1.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H7_r1');print(sum(x['passed'] for x in r['rows']),len(rows),flush=True)
