"""Read existing receipts and traces only; no model, candidate, policy or physics execution."""
from pathlib import Path
from collections import Counter, defaultdict
import ast
import csv
import json
import numpy as np
from scipy.spatial.transform import Rotation
from policies.ours.runtime import restore_public

BASE=Path('/data-training/lyt/outputs')
NEW=BASE/'ours_three_tasks_latest_o5_i3_w4_20261208_194623'
TASKS=NEW/'execution/ours/tasks'
OLD=BASE/'ours_three_tasks_codex_6gpu_3workers_20261202_0724/run/ours/tasks'
ARCHIVE=Path('/home/lyt/benchmark_new/My_Project/Ours_Three_Task_Experiment_20261208')
OUT=Path(__file__).resolve().parent
def load(p): return json.loads(p.read_text())
def save(name,data): (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
def table(name,rows):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)

# Keep receipt incompleteness flags from the earlier native-ledger extraction.
with (BASE/'ours_token_comparison_20261208/ours_task_totals.csv').open(encoding='utf-8-sig') as f:
    token_rows=list(csv.DictReader(f))
versions={'current':'12-08_early','previous':'12-07','older':'12-02'}
for row in token_rows:
    row['version']=versions[row['version']]
    for k in list(row):
        if k not in ['version','task','usage_incomplete']:row[k]=int(row[k])
cost=load(NEW/'monitoring/token_by_agent_stage.json')
for tid,roles in cost['tasks'].items():
    counts={k:sum(x[k] for x in roles.values()) for k in next(iter(roles.values()))}
    token_rows.append(dict(version='12-08_latest',task=tid,stages=sum(k.startswith(tid+'/') for k in load(NEW/'monitoring/token_snapshot.json')['stages']),usage_incomplete='False',**counts))
table('token_tasks.csv',token_rows)
with (BASE/'ours_token_comparison_20261208/aspire_task_totals.csv').open(encoding='utf-8-sig') as f:aspire=list(csv.DictReader(f))
for r in aspire:
    for k in r:
        if k!='task':r[k]=int(r[k])
summary=[]
for v in ['12-02','12-07','12-08_early','12-08_latest']:
    rows=[r for r in token_rows if r['version']==v]
    summary.append(dict(version=v,total_tokens=sum(r['total_tokens'] for r in rows),input_tokens=sum(r['input_tokens'] for r in rows),output_tokens=sum(r['output_tokens'] for r in rows),cache_miss_input_tokens=sum(r['cache_miss_input_tokens'] for r in rows),responses=sum(r['responses'] for r in rows),usage_is_lower_bound=any(r['usage_incomplete']=='True' for r in rows),tasks={r['task']:r['total_tokens'] for r in rows}))
summary.append(dict(version='ASPIRE_evolution',total_tokens=sum(r['evo_total'] for r in aspire),tasks={r['task']:r['evo_total'] for r in aspire},scope='evolution actor + attributable evolution coordinator; historical Fix excluded'))
save('token_comparison.json',{'versions':summary,'latest_roles':cost,'aspire':aspire,'scope':'Native response receipts, input+output including cached input; reasoning is already part of output. Historical shared Fix generation excluded from all main comparisons.'})

records={};gen=[];programs=[];analyses=[]
for tid in ['task_12','task_15']:
    t=TASKS/tid
    for p in (t/'executions').glob('*/attempts/*/record.json'):
        v=load(p)
        if v.get('trusted_terminal'):records[(tid,v['execution_id'])]=p.parent
    waves=[t/'wave_00.json',*sorted(t.glob('outer_*/wave.json'))]
    seen=set()
    for p in waves:
        for r in load(p)['rows']:
            if r['execution_id'] in seen:continue
            seen.add(r['execution_id'])
            cc=Counter(c['version'] for c in r['calls'] if not c['version'].startswith('lift2.'))
            gen.append(dict(task=tid,execution_id=r['execution_id'],program=r['program_id'],task_outcome=r['task_outcome'],generated_calls=sum(cc.values()),versions=dict(cc)))
    for p in sorted(t.glob('outer_*/deployment_manifest.json')):
        m=load(p)
        for r in m['program_order']:
            source=t/'programs'/r['program_id']/'workspace/outputs/package/policy.py'
            tree=ast.parse(source.read_text());constants={}
            for node in tree.body:
                if isinstance(node,ast.Assign):
                    for n in node.targets:
                        if isinstance(n,ast.Name) and n.id in ['CONFIG','MODE','PHI_TARGET_DEG']:
                            try:constants[n.id]=ast.literal_eval(node.value)
                            except (ValueError,TypeError):pass
            programs.append(dict(task=tid,outer=p.parent.name,**r,policy_file=str(source),policy_bytes=source.stat().st_size,constants=constants))
    for p in sorted(t.glob('stages/outer_*/analysis/workspace/inputs/task_packet.json')):
        d=load(p);tr=d['facts']['record_summary']['value']['traces'];eids=[r['execution_id'] for r in tr];counts=Counter();calls=Counter()
        for eid in eids:
            for c in load(records[(tid,eid)]/'monitor.json')['calls']:
                calls[c['call_site']]+=1
                if c['call_site']=='grasp_object':
                    v=restore_public(c.get('output'))
                    if isinstance(v,dict):counts[v.get('failure_code') or 'no_failure_code']+=1
        analyses.append(dict(task=tid,outer=p.parents[3].name,execution_ids=eids,program_counts=dict(Counter(r['source_program_hash'] for r in tr)),public_call_counts=dict(calls),grasp_failure_codes=dict(counts),source_packet=str(p)))
save('generated_tool_development_usage.json',gen);save('program_inventory.json',programs);save('analysis_sample_measurements.json',analyses)

# Actual execution measurements, including unselected evolution validation; no new rollout.
trace_rows=[];grasp_rows=[];math_rows=[]
for label,root in [('latest',TASKS),('dec02',OLD)]:
    for tid in ['task_12','task_15']:
        t=root/tid;freeze=load(t/'freeze.json');selection=load(t/'final/selection.json')
        jobs=[('heldout_selected',t/'final/heldout/executions_store',selection['winner'])]
        if label=='latest':jobs += [('validation_evolution',t/'final/validation/executions_store',freeze['final']),('development_evolution',t,freeze['final'])]
        for phase,folder,program in jobs:
            for p in folder.glob('executions/*/attempts/*/native-response.json'):
                v=load(p);tr=v['trial']
                if program not in tr['artifact_dir']:continue
                m=load(p.parent/'monitor.json');pc=Counter();gc=Counter();errors=Counter();grasps=0;gok=0
                for c in m['calls']:
                    (pc if c['version'].startswith('lift2.') else gc)[c['call_site']]+=1
                    if c['call_site']!='grasp_object':continue
                    args=restore_public(c['inputs'])['args'];out=restore_public(c.get('output'));q=np.asarray(args[1][1],float);R=Rotation.from_quat(q).as_matrix();down=float(-R[2,0]);grasps+=1
                    if isinstance(out,dict):errors[out.get('failure_code') or 'none']+=1;gok+=bool(out.get('success'))
                    grasp_rows.append(dict(version=label,task=tid,phase=phase,seed=tr['instance_id'],task_completed=tr['task_completed'],down=down,horizontal=abs(down)<.3,near_vertical=abs(down)>.7,z=float(args[1][0][2]),grasp_success=isinstance(out,dict) and bool(out.get('success')),failure_code=out.get('failure_code') if isinstance(out,dict) else 'non_dict'))
                text=Path(tr['summary_path']).read_text(errors='replace')
                trace_rows.append(dict(version=label,task=tid,phase=phase,seed=tr['instance_id'],task_completed=tr['task_completed'],execution_success=tr['execution_success'],seconds=tr['execution_wall_seconds'],grasp_calls=grasps,grasp_successes=gok,grasp_failure_codes=dict(errors),public_calls=dict(pc),generated_calls=dict(gc),has_empty_grip='empty' in text.lower(),has_post_termination_motion='Robot motion is disabled after termination' in text,summary_path=tr['summary_path']))
                if label=='latest' and tid=='task_15' and phase=='development_evolution':
                    for c in m['calls']:
                        if c['call_site']!='sample_grasp_pose':continue
                        val=restore_public(c.get('output'))
                        if not isinstance(val,(list,tuple)) or len(val)!=2 or val[1] is None:continue
                        for i,pair in enumerate(val[1]):
                            q=np.asarray(pair[1],float);q=q/np.linalg.norm(q);x,y,z,w=q;true=float(-Rotation.from_quat(q).as_matrix()[2,0]);critic=round(float(-2*(x*z+y*w)),6);consumer=float(2*(w*y-x*z))
                            math_rows.append(dict(seed=tr['instance_id'],candidate_index=i,true_world_down=true,frozen_critic_down=critic,consumer_down=consumer,critic_absolute_error=abs(true-critic),consumer_absolute_error=abs(true-consumer),critic_gate=critic>=.95,physical_direction_gate=true>=.95))
save('execution_measurements.json',trace_rows);table('executed_grasps.csv',grasp_rows);table('quaternion_metric_audit.csv',math_rows)
aggregates=[]
for key in sorted(set((r['version'],r['task'],r['phase']) for r in trace_rows)):
    rr=[r for r in trace_rows if (r['version'],r['task'],r['phase'])==key];gg=[r for r in grasp_rows if (r['version'],r['task'],r['phase'])==key];fc=Counter();pc=Counter();gc=Counter()
    for r in rr:fc.update(r['grasp_failure_codes']);pc.update(r['public_calls']);gc.update(r['generated_calls'])
    aggregates.append(dict(version=key[0],task=key[1],phase=key[2],trials=len(rr),task_successes=sum(r['task_completed'] for r in rr),grasp_calls=len(gg),grasp_successes=sum(r['grasp_success'] for r in gg),horizontal_grasps=sum(r['horizontal'] for r in gg),near_vertical_grasps=sum(r['near_vertical'] for r in gg),grasp_z_range=[min(r['z'] for r in gg),max(r['z'] for r in gg)] if gg else None,grasp_failure_codes=dict(fc),public_calls=dict(pc),generated_calls=dict(gc),post_termination_motion_trials=sum(r['has_post_termination_motion'] for r in rr)))
save('execution_aggregates.json',aggregates)
save('quaternion_metric_summary.json',dict(candidates=len(math_rows),critic_mismatch_over_1e_5=sum(r['critic_absolute_error']>1e-5 for r in math_rows),gate_disagreements=sum(r['critic_gate']!=r['physical_direction_gate'] for r in math_rows),max_critic_error=max(r['critic_absolute_error'] for r in math_rows),max_consumer_error=max(r['consumer_absolute_error'] for r in math_rows),scope='Saved real sample_grasp_pose candidates; scipy active XYZW rotation verified against runtime _pregrasp_from_grasp. No candidate or policy execution.'))
print('token totals',[(r['version'],r['total_tokens']) for r in summary]);print('trace groups',[(r['version'],r['task'],r['phase'],r['trials'],r['task_successes']) for r in aggregates]);print('quaternion',load(OUT/'quaternion_metric_summary.json'))
