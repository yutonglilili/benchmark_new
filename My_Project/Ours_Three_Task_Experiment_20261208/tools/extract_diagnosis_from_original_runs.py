"""Post-hoc read-only analysis of already executed programs and public traces."""
from pathlib import Path
from collections import Counter
import json,csv
import numpy as np
from policies.ours.runtime import restore_public
B=Path('/data-training/lyt/outputs');OUT=Path(__file__).resolve().parent
N=B/'ours_three_tasks_v9_api_o5_i3_w6_20261208_015515/execution/ours/tasks'
O=B/'ours_three_tasks_codex_6gpu_3workers_20261202_0724/run/ours/tasks'

def load(p):return json.loads(p.read_text())
def unit(a):
 a=np.asarray(a,dtype=float);n=np.linalg.norm(a);return a/n if n>1e-10 else None
def local_normal(pts,point):
 ix=np.argsort(np.linalg.norm(pts-point,axis=1));patch=pts[ix[:max(6,min(14,len(pts)))]]
 if len(patch)<6:return None
 centre=patch.mean(axis=0);n=unit(np.linalg.svd(patch-centre,full_matrices=False)[2][2]);return -n if np.dot(n,centre-pts.mean(axis=0))<0 else n

def guard(pads,closing,approach,pts):
 a,b=[local_normal(pts,p) for p in pads]
 if a is None or b is None:return 'no_local_normal',None
 dot=float(a@b)
 if dot>-.30:return 'same_facing_surface_normals',dot
 span=unit(pads[1]-pads[0])
 if span is None:return 'coincident_pads',dot
 if abs(float(span@unit(closing)))<.80:return 'closing_axis_off_line',dot
 if float(unit(approach)@(a+b))<-.20:return 'approach_rejected',dot
 return 'accepted',dot

summaries=[];drawer_rows=[];pinch_rows=[];problem_rows=[];identity=[];cup_grasps=[]
for label,root in [('current',N),('dec02',O)]:
 for tid in ('task_15','task_12','task_11'):
  t=root/tid;freeze=load(t/'freeze.json');sel=load(t/'final/selection.json');public=Counter();gen=Counter();codes=Counter();casecodes=Counter();durations=[];dev=Counter()
  for f in t.glob('executions/*/attempts/*/native-response.json'):
   d=load(f)
   if freeze['final'] in d['trial']['artifact_dir']:dev['trials']+=1;dev['successes']+=d['trial']['task_completed']
  for f in (t/'final/heldout/executions_store').glob('executions/*/attempts/*/native-response.json'):
   d=load(f);a=Path(d['trial']['artifact_dir']);m=load(f.parent/'monitor.json');trace=load(a/'trace.json');durations.append(d['trial']['execution_wall_seconds']);cc=set()
   for op in (a.parent/'tool_trace').glob('*.json'):
    x=load(op)
    if x.get('failure_code'):codes[x['failure_code']]+=1;cc.add(x['failure_code'])
   casecodes.update(cc)
   for c in m['calls']:
    (public if c['version'].startswith('lift2.') else gen)[c['call_site']]+=1
   if tid!='task_11':continue
   jaw=[];residuals=[];target=None
   for call in m['calls']:
    fn=call['call_site'];v=restore_public(call['output']) if 'output' in call else None
    if fn=='move_hand':
     args=restore_public(call['inputs'])['args'];target=np.asarray(args[0][0],float)
    elif fn=='get_current_eef_pose' and target is not None:
     if isinstance(v,(tuple,list)) and len(v)==2:residuals.append(float(np.linalg.norm(np.asarray(v[0])-target)))
     target=None
    if fn=='get_current_joint_positions' and isinstance(v,(np.ndarray,list,tuple)) and len(v)==20:jaw.append(float(v[16]+v[17]))
   row=dict(version=label,seed=d['trial_finish']['seed'],task_success=d['trial']['task_completed'],joint_aperture_reads=len(jaw),min_aperture_m=min(jaw) if jaw else None,max_aperture_m=max(jaw) if jaw else None,any_aperture_in_policy_band=any(.01<=x<=.08 for x in jaw),measured_reach_pairs=len(residuals),reach_residual_over_4cm=sum(x>.04 for x in residuals),median_reach_residual_m=float(np.median(residuals)) if residuals else None,close_calls=sum(x['function']=='close_gripper' for x in trace),object_in_hand_checks=sum(x['function']=='check_object_in_hand' for x in trace),wall_seconds=d['trial']['execution_wall_seconds'])
   drawer_rows.append(row)
   if label!='current':continue
   pts=None
   for c in m['calls']:
    if c['call_site']=='get_object_pose':
     v=restore_public(c['output'])
     if isinstance(v,(list,tuple)) and len(v)>=4 and v[3] is not None:
      raw=np.asarray(v[3],float);pts=raw[np.isfinite(raw).all(axis=1)]
    if c['version']=='72d8eb1eb756ff67a33c4dcbade3a39bf8f670c79b9bb8b2b45b2f1eb5775f42':
     out=restore_public(c['output']);reason,dot=guard(np.asarray(out['pad_points_world_m']),out['closing_axis_world'],out['approach_axis_world'],np.asarray(pts))
     pinch_rows.append(dict(seed=d['trial_finish']['seed'],pinch_declared=out['pinch_declared'],policy_consumer_guard=reason,normal_dot=dot,source_monitor=str(f.parent/'monitor.json')))
  summaries.append(dict(version=label,task=tid,final_program=freeze['final'],selected_program=sel['winner'],final_development=dict(dev),public_calls=dict(public),generated_calls=dict(gen),generated_call_count=sum(gen.values()),failure_code_operations=dict(codes),cases_with_failure_code=dict(casecodes),mean_execution_wall_seconds=float(np.mean(durations))))
for tid in ('task_15','task_12','task_11'):
 t=N/tid;a=load(t/'task_manifest.json');b=load(O/tid/'task_manifest.json');identity.append(dict(task=tid,identical_imported_fix=(t/'imported_fix/fix_code.py').read_bytes()==(O/tid/'imported_fix/fix_code.py').read_bytes(),same_task_inputs=a['task_inputs']==b['task_inputs'],same_assets=a['asset_checksums']==b['asset_checksums'],same_simulator_version=a['simulator_version']==b['simulator_version']))
 for p in sorted(t.glob('outer_*/problems/*/problem_state.json')):
  d=load(p);e=load(p.parent/'search_exit.json');problem_rows.append(dict(task=tid,outer=p.parents[2].name,problem=p.parent.name,Q=d['problem']['Q'],description=d['problem']['problem'],use_plan=d['problem']['use_plan'],stop_reason=e['stop_reason'],inner_used=e['inner_used']))
# Compare the current cup evolutionary candidate on development and validation,
# without executing the unselected program on held-out seeds.
t=N/'task_15';final=load(t/'freeze.json')['final']
for phase,root in [('development',t),('validation',t/'final/validation/executions_store')]:
 for p in root.glob('executions/*/attempts/*/native-response.json'):
  d=load(p)
  if final not in d['trial']['artifact_dir']:continue
  for c in load(p.parent/'monitor.json')['calls']:
   if c['call_site']!='grasp_object':continue
   cup_grasps.append(dict(phase=phase,seed=d['trial_finish']['seed'],task_completed=d['trial']['task_completed'],input_keys=list(c['inputs']),inputs=c['inputs'],status=c['status'],output=c.get('output')))
summary=dict(scope='Existing executions only. Geometry guard values are recomputed from saved inputs with the frozen policy formula; no policy or tool or simulator is run. Post-hoc heldout evidence is diagnostic, not training input.',summaries=summaries,initial_identity=identity,drawer_pinch_guard= dict(Counter(r['policy_consumer_guard'] for r in pinch_rows)),drawer_public_trace_summary={v:dict(trials=sum(x['version']==v for x in drawer_rows),trials_with_aperture_reads=sum(x['version']==v and x['joint_aperture_reads']>0 for x in drawer_rows),observed_aperture_never_in_policy_band=sum(x['version']==v and x['joint_aperture_reads']>0 and not x['any_aperture_in_policy_band'] for x in drawer_rows),reach_pairs=sum(x['measured_reach_pairs'] for x in drawer_rows if x['version']==v),reach_pairs_over_4cm=sum(x['reach_residual_over_4cm'] for x in drawer_rows if x['version']==v)) for v in ('current','dec02')})
(OUT/'evidence.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');(OUT/'cup_evolution_grasp_calls.json').write_text(json.dumps(cup_grasps,indent=2)+'\n')
for name,rows in [('drawer_trials.csv',drawer_rows),('drawer_pinch_guard.csv',pinch_rows),('problems.csv',problem_rows)]:
 with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print('pinch_guard',summary['drawer_pinch_guard']);print('drawer_trace',summary['drawer_public_trace_summary']);print('initial_identity',identity)
for r in summaries:print(r['version'],r['task'],'dev_final',r['final_development'],'generated',r['generated_call_count'],'failure_cases',r['cases_with_failure_code'])
print('cup_grasps',len(cup_grasps),'first_input_keys',cup_grasps[0]['input_keys'] if cup_grasps else [])
