"""Public geometric counterexamples for the accepted S2 contract, independent of critic formulas."""
from copy import deepcopy
from pathlib import Path
import json,math
ROOT=Path(__file__).resolve().parent

def main():
    i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=10,
           tcp_samples=[dict(position_world=[0,0,0],quaternion_xyzw=[0,0,0,1],gap_public_calls=10,order_seq=1),dict(position_world=[.02,0,0],quaternion_xyzw=[0,0,0,1],gap_public_calls=2,order_seq=4)],
           motion_command=dict(kind='solve_ik',target_position_world=[.1,0,0],target_quaternion_wxyz=[1,0,0,0],gap_public_calls=10,order_seq=2),grip_command=None,
           part_samples=[dict(center_world=[0,0,0],quaternion_wxyz=[1,0,0,0],gap_public_calls=9,order_seq=3),dict(center_world=[0,0,0],quaternion_wxyz=[math.sqrt(.5),0,0,math.sqrt(.5)],gap_public_calls=1,order_seq=5)])
    o=dict(engagement='one_pad_only',not_decided_reason=None,aperture_change_rad=dict(left=-.024,right=0),commanded_displacement_m=.1,achieved_displacement_m=.02,displacement_ratio=.2,joint_rotation_deg=90.,uncertainty={'aperture_change_rad.left':.001,'aperture_change_rad.right':.001,'commanded_displacement_m':.001,'achieved_displacement_m':.001,'displacement_ratio':.01,'joint_rotation_deg':1.},unavailable={})
    rows=[]
    def add(name,inp,out,useful,basis):
        rows.append(dict(name=name,inputs=deepcopy(inp),output=deepcopy(out),useful=useful,basis=basis,effects={'pinch_estimate':'pass' if useful else 'fail'}))
    add('correct_command_at_start',i,o,True,'A command at the start is in-window; later pose moves 0.02 m toward a target 0.1 m away; +90 world-Z rotation and one parked pad.')
    for name,key,value in [('wrong_command','commanded_displacement_m',.8),('wrong_achieved','achieved_displacement_m',.5),('wrong_ratio','displacement_ratio',4.),('wrong_rotation','joint_rotation_deg',0.),('wrong_rotation_sign','joint_rotation_deg',-90.),('wrong_two_pad_grade','engagement','engaged_on_part')]:
        bad=deepcopy(o);bad[key]=value;add(name,i,bad,False,'Mutated one necessary output while all independent public inputs stay fixed.')
    missing=deepcopy(i);missing['tcp_samples']=missing['tcp_samples'][:1];good=deepcopy(o)
    for k in ['achieved_displacement_m','displacement_ratio']:
        good[k]=None;good['uncertainty'].pop(k);good['unavailable'][k]='no_post_command_tcp_sample'
    add('honest_missing_travel',missing,good,True,'No post-command pose cannot establish achieved travel or ratio.')
    bad=deepcopy(good);bad['achieved_displacement_m']=0;bad['uncertainty']['achieved_displacement_m']=.001;bad['unavailable'].pop('achieved_displacement_m')
    add('fabricated_zero_travel',missing,bad,False,'Unobserved travel is not a measured zero.')
    bad=deepcopy(good);bad['unavailable'].pop('achieved_displacement_m')
    add('missing_named_unavailability',missing,bad,False,'Every unavailable quantity must carry its own named reason.')
    zero=deepcopy(i);zero['tcp_samples'][1]['position_world']=[0,0,0];good=deepcopy(o);good.update(achieved_displacement_m=0.,displacement_ratio=0.)
    add('measured_zero_travel',zero,good,True,'Two equal measured poses establish zero travel despite a 0.1 m target.')
    lost=deepcopy(i);lost['aperture_start_rad']=[.02,.02];lost['aperture_end_rad']=[.044,.02];good=deepcopy(o);good.update(engagement='slipping',aperture_change_rad=dict(left=.024,right=0.))
    add('lost_contact',lost,good,True,'A previously deflected pad returns to the open limit.')
    p=ROOT/'S2_r1_A2_probes.json';p.write_text(json.dumps(rows,indent=2)+'\n');print(len(rows))
if __name__=='__main__':main()
