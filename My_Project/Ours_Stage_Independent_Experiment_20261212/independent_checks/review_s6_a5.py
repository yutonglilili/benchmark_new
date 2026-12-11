"""Recount explicitly scoped public A5 claims and inspect named fragment citations."""
from collections import Counter
import hashlib,json,math
from pathlib import Path
from review_recorded_claims import stage,trace_calls,read,OLD,NEW
OUT=Path(__file__).resolve().parent

def main():
    root=stage('S6','A5','maintenance');inputs=root/'workspace/inputs'
    packet=read(inputs/'task_packet.json');e={x['alias']:x for x in packet['facts']['maintenance_evidence']['value']}
    proposal=read(root/'sealed_submission/pool_update.json');new,sources=trace_calls(root,NEW);old,_=trace_calls(root,OLD)
    records={p.stem:read(p) for p in (inputs/'rebuffer/global/traces').glob('*.json')}
    def outcome(cs):return dict(Counter(records[k]['execution']['task_outcome'] for k in {c['record'] for c in cs}))
    equal=[c for c in new if c['inputs']['aperture_start_gap']==c['inputs']['motion_command']['gap_public_calls']]
    counts=dict(Counter(c['output']['engagement'] for c in new));reasons=dict(Counter(c['output'].get('not_decided_reason') for c in old if c['output'].get('not_decided_reason')))
    opens=Counter()
    for c in new:
        ops=[o for co in c['consumers'] for o in co['operations']]
        if any('open_gripper' in str(o) for o in ops):opens[c['output']['engagement']]+=1
    def fragment(n):return next(f for f in records['T13']['fragments'] if f['fragment_id']==n)['calls'][0]
    f1,f2=fragment('F01'),fragment('F02');before,after=f2['inputs']['aperture_start_rad'],f2['inputs']['aperture_end_rad']
    facts=dict(sample_new_calls=len(new)==109,wave_new_calls=e['trial_w02_p01']['current_wave']['runtime']['attempted']==148,
        new_labels=counts==dict(engaged_on_part=58,empty_closed=42,one_pad_only=9),sample_old_calls=len(old)==33,
        old_refusals=reasons==dict(no_motion_commanded=19,aperture_unavailable=2),new_sample_outcomes=outcome(new)==dict(success=8,failure=20),old_sample_outcomes=outcome(old)==dict(success=1,failure=7),
        command_at_window_start=len(equal)==70 and all(c['output']['engagement']!='insufficient_evidence' for c in equal),
        command_equal_grades=dict(Counter(c['output']['engagement'] for c in equal))==dict(engaged_on_part=36,empty_closed=29,one_pad_only=5),
        associated_opens=opens==dict(empty_closed=33,one_pad_only=4),
        unmeasured_travel=all(c['output'][k] is None for c in new for k in ('achieved_displacement_m','displacement_ratio','joint_rotation_deg','hinge_radius_m')),
        parts_absent=all(c['inputs'][k] is None for c in new for k in ('part_start','part_end')),
        engaged_small_aperture=sum(c['output']['engagement']=='engaged_on_part' and max(c['inputs']['aperture_end_rad'])<.015 for c in new)==55,
        citation_T13_F01_gaps=[f1['inputs'][k]['gap_public_calls'] for k in ('tcp_reference','motion_command')]==[11,11] and f1['inputs']['aperture_start_gap']==11,
        citation_T13_F01_distance=math.isclose(f1['output']['commanded_displacement_m'],.078021,abs_tol=5e-7),
        citation_T13_F01_apertures=all(abs(a-b)<5e-6 for a,b in zip(f1['inputs']['aperture_end_rad'],[.00521,.00674])),
        citation_T13_F02_change=all(abs((b-a)-expected)<5e-6 for a,b,expected in zip(before,after,[-.00005,.0013])),
        citation_T13_F02_grade=f2['output']['engagement']=='engaged_on_part',
        old_unverified_T04_reference_removed='T04:F05' not in '\n'.join(proposal['notes'].values()),
        replacement=proposal['replace']==[dict(old=['pool_tool_01'],new=['trial_w02_p01'])] and not proposal['remove'])
    report=dict(arm='S6',role='A5',formal_delivery_accepted=True,scoped_claims_passed=all(facts.values()),assertions=facts,
        counted=dict(new_labels=counts,new_sample_outcomes=outcome(new),old_sample_outcomes=outcome(old),associated_opens=dict(opens)),
        proposal_sha256=hashlib.sha256((root/'sealed_submission/pool_update.json').read_bytes()).hexdigest(),evidence_sources=sources,
        whole_role_quality_certified=False,limits='Selected numeric, citation and replacement-provenance checks only. Notes now separate card limitations from observed incidents, avoid the old unverified T04 reference and explicitly deny causal task-benefit attribution. Every prose assertion, uncertainty calibration, repeat stability and robot benefit are not certified.')
    (OUT/'S6_r1_A5_review.json').write_text(json.dumps(report,indent=2)+'\n');print(facts)
if __name__=='__main__':main()
