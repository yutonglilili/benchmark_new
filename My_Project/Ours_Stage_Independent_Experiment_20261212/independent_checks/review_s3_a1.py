"""Independent public cloud/count checks for S3 A1; no simulator or hidden task state."""
import hashlib,json,math
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
STAGE=Path('/data-training/lyt/outputs/ours_stage_independent_20261212/S3/task12_o02_p01/repeat_1/independent_A1/ours/tasks/task_12/stages/outer_02/analysis')

def dec(value):
    if isinstance(value,dict) and value.get('__ours_array__'):return np.asarray(value['items']).reshape(value['shape'])
    if isinstance(value,list):return [dec(v) for v in value]
    return value

def main():
    rows=[];sources=[];records={}
    for rec,nums in {'T04':[15,23,84],'T01':[15,27],'T17':[15,60],'T27':[18,30],'T31':[10,22]}.items():
        file=STAGE/f'workspace/inputs/rebuffer/global/traces/{rec}.json';data=json.loads(file.read_text());records[rec]={f['fragment_id']:f for f in data['fragments']};sources.append(dict(file=str(file),sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
        for num in nums:
            obs=records[rec][f'F{num}']['public_observations'][0];value=dec(obs['observation']);points=np.asarray(value[3]);_,_,vt=np.linalg.svd(points-points.mean(0),full_matrices=False)
            rows.append(dict(record=f'{rec}:F{num}',count=len(points),span_m=np.ptp(points,axis=0).tolist(),pca_angle_to_vertical_deg=math.degrees(math.acos(abs(vt[0,2]))),api_center_m=np.asarray(value[0]).tolist(),point_mean_m=points.mean(0).tolist()))
    t04=records['T04'];null_rows=[]
    for num in list(range(143,150))+list(range(160,167)):
        obs=t04[f'F{num}']['public_observations'][0];null_rows.append(dict(fragment=f'T04:F{num}',operation=obs['operation'],all_five_null=obs['observation']==[None]*5))
    tcp=dec(t04['F42']['public_observations'][0]['observation'])[0];gap=float(np.linalg.norm(tcp-np.asarray(rows[0]['point_mean_m'])))
    pad=dec(t04['F45']['public_observations'][0]['observation'])[16:18]
    proposal=json.loads((STAGE/'sealed_submission/problems.json').read_text());text=json.dumps(proposal)
    assertions=dict(cloud_counts_21_to_84=min(r['count'] for r in rows)==21 and max(r['count'] for r in rows)==84,
        near_vertical_pca=max(r['pca_angle_to_vertical_deg'] for r in rows)<9.01,
        fourteen_missing_observations=all(r['all_five_null'] for r in null_rows),first_close_at_mechanical_limit=bool(np.all(np.abs(pad)<1e-5)),
        reported_tcp_to_point_mean_approximately_4_7_mm=abs(gap-.0047)<.0002,
        occlusion_explicitly_a_hypothesis='self-occlusion reading is a hypothesis' in text,
        prior_success_terminated_navigation_not_used_as_failed_motion='under-delivery' not in text and 'task_success_terminated' not in text)
    report=dict(arm='S3',role='A1',scoped_claims_passed=all(assertions.values()),whole_role_quality_certified=False,assertions=assertions,cloud_checks=rows,null_observations=null_rows,tcp_to_point_mean_m=gap,first_close_pad_rad=pad.tolist(),evidence_sources=sources,
        precision_notes=['The cited centre [4.5537,-0.5227,1.1365] is the point-cloud arithmetic mean, not the API returned OBB centre.','TCP is measured at T04:F42; F44 is close_gripper. Both fragments are in the delivered evidence_refs.','Maximum checked PCA angle is approximately 9.002 degrees, consistent with a rounded 9-degree description.'],
        limits='Selected geometry, missing-observation facts and removal of the earlier navigation interpretation only. New capability usefulness, camera-visibility causation, all prose claims and robot task outcomes remain unverified. A1 now proposes different problems; its cost is not an identical-output comparison.')
    (ROOT/'S3_r1_A1_review.json').write_text(json.dumps(report,indent=2)+'\n');print(assertions)
if __name__=='__main__':main()
