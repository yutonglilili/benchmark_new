"""Adapt independent geometry to repeat 2's public contract, without using critic code."""
from copy import deepcopy
import json, math
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    rows=[]
    reasons={'commanded_displacement':'commanded_displacement_m','achieved_displacement':'achieved_displacement_m','displacement_ratio':'displacement_ratio','joint_rotation':'joint_rotation_deg','hinge_radius':'hinge_radius_m'}
    enum={'no_motion_command':'no_motion_command','no_tcp_reference':'no_tcp_reference','reference_after_command':'tcp_reference_after_command','no_second_tcp_sample':'no_end_tcp_sample','unordered_tcp_samples':'no_end_tcp_sample','commanded_zero':'zero_commanded_displacement','part_not_observable':'fewer_than_two_part_observations','part_not_ordered':'part_estimates_not_ordered','rotation_not_measured':'hinge_radius_not_identifiable','commanded_unavailable':'no_motion_command','achieved_unavailable':'no_end_tcp_sample'}
    rejects={'no_command':'no_motion_commanded','out_of_range':'contradictory_evidence','zero_interval':'contradictory_evidence','no_closure_under_command':'no_closure_recorded'}
    for src in json.loads((ROOT/'S5_r1_A2_probes.json').read_text()):
        row=deepcopy(src);o=row['output'];old=o.pop('unavailable_reasons');o.pop('hinge_radius_uncertainty_m');o['unavailability']={reasons[k]:enum[v] for k,v in old.items() if v is not None}
        if row['name'] in rejects:
            row['output']={'engagement':'insufficient_evidence','not_decided_reason':rejects[row['name']]};row['expected_status']='expected_rejection';row['exercise_rejection']=True
        else:
            # This contract ties radius to measured TCP travel. Keep tests of that
            # explicit approximation distinct from exact rigid-part geometry.
            if o['achieved_displacement_m'] is None:
                o['hinge_radius_m']=None
                if row['name']!='missing_hinge_radius_reason':o['unavailability']['hinge_radius_m']='hinge_radius_not_identifiable'
            if row['name'] in ('unit_hinge_radius','wrong_hinge_radius'):
                i=row['inputs'];i['tcp_reference']['position_world']=[1,0,0];i['tcp_end']={'position_world':[0,1,0],'quaternion_xyzw':[0,0,math.sqrt(.5),math.sqrt(.5)],'gap_public_calls':0};i['motion_command']['target_position_world']=[0,1,0]
                o.update(commanded_displacement_m=math.sqrt(2),achieved_displacement_m=math.sqrt(2),achieved_displacement_uncertainty_m=.001,displacement_ratio=1.,displacement_ratio_uncertainty=.01,hinge_radius_m=1. if row['name']=='unit_hinge_radius' else 10.)
                o['unavailability']={}
                row['basis']+=' The TCP follows the same rigid point; the exact 1m radius is within this contract\'s stated approximation tolerance.'
        row['effects']={'goal_1':'pass' if row['useful'] else 'fail'};rows.append(row)
    positive=deepcopy(next(r for r in rows if r['name']=='unit_hinge_radius'))
    row=deepcopy(positive);row.update(name='null_measurable_hinge_radius',useful=False,basis='The coherent ordered unit circle supplies displacement and rotation; silently refusing this required capability must not earn full quality.');row['output']['hinge_radius_m']=None;row['output']['unavailability']['hinge_radius_m']='hinge_radius_not_identifiable';row['effects']={'goal_1':'fail'};rows.append(row)
    (ROOT/'S5_r2_A2_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
    print(len(rows))
if __name__=='__main__':main()
