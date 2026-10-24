"""Normal retained potato turn toward a jaw orientation supporting gravity."""
import math
import numpy as np
from scipy.spatial.transform import Rotation,Slerp
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def plan(kin,arm,full,origin,base_rotation,yaw,tcp,hand,pivot):
    local=hand.inv().apply(tcp-pivot);start=4+6*arm;failures=[]
    for offset in(0.,20.,-20.,40.,-40.,90.,-90.):
        for pitch in(0.,-15.,15.):
            angle=yaw+math.radians(offset);p=math.radians(pitch)
            x=np.array([math.cos(angle)*math.cos(p),math.sin(angle)*math.cos(p),math.sin(p)])
            y=np.array([0.,0.,1.])-x*x[2];y/=np.linalg.norm(y)
            for flip in(1.,-1.):
                goal=Rotation.from_matrix(np.column_stack((x,flip*y,np.cross(x,flip*y))))
                count=max(1,math.ceil((goal*hand.inv()).magnitude()/math.radians(5.)))
                interpolate=Slerp([0.,1.],Rotation.from_quat([hand.as_quat(),goal.as_quat()]))
                previous=full[start:start+6].copy();rows=[];error=None;achieved=False
                for fraction in np.linspace(1/count,1.,count):
                    orientation=interpolate(float(fraction));point=pivot+orientation.apply(local)
                    target=np.eye(4);target[:3,3]=base_rotation.inv().apply(point-origin)
                    target[:3,:3]=(base_rotation.inv()*orientation).as_matrix()
                    try:
                        solution=kin.solve(arm,target,previous,float(full[3]),position_tolerance=.004,orientation_tolerance_degrees=3.)
                        jump=float(np.max(abs(solution-previous)))
                        if jump>.30:raise RuntimeError('Retained turn arm step>.30rad')
                    except RuntimeError as failure:error=str(failure);break
                    rows.append(dict(point=point,quaternion=orientation.as_quat(),joints=solution,joint_step_rad=jump))
                    previous=solution
                    if abs(orientation.apply([0.,1.,0.])[2])>=.93 and abs(orientation.apply([1.,0.,0.])[2])<=.37:
                        achieved=True;break
                if achieved:
                    return dict(rows=rows,pivot=pivot,yaw_offset_deg=offset,pitch_deg=pitch,
                        nominal_exact_orientation_fraction=float(fraction),
                        goal_jaw_vertical_component=float(orientation.apply([0.,1.,0.])[2]))
                failures.append(error or'Outside gravity-support orientation region')
    raise RuntimeError('No retained supporting-jaw turn: '+str(failures[-3:]))


def prepare(policy,obj):
    if not policy.payload_contact(obj):return False
    held=policy.held[obj];arm=held['arm'];body=policy.world.get_body(obj)
    def com():return body.data.root_com_pos_w[0].detach().cpu().numpy().copy()
    tcp,q=policy.tools['get_current_eef_pose'](arm=arm);hand=Rotation.from_quat(q)
    if abs(hand.apply([0.,1.,0.])[2])>=.93 and abs(hand.apply([1.,0.,0.])[2])<=.37:return True
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    origin,bq,yaw=policy.backend.get_base_pose_world();base_rotation=Rotation.from_quat(tc.to_xyzw(bq))
    pivot=com()
    try:chosen=plan(FastPlanningKinematics(),arm,full,np.asarray(origin),base_rotation,yaw,np.asarray(tcp),hand,pivot)
    except RuntimeError as error:
        policy.event('potato_supporting_jaw_unavailable',error=str(error));return False
    policy.event('potato_supporting_jaw_complete_preflight',object=obj,actual_com_pivot=pivot,
        waypoints=len(chosen['rows']),maximum_arm_joint_step_rad=max(x['joint_step_rad']for x in chosen['rows']),
        original_held_potato_model_precision_m=.004,original_actual_tcp_gate_m=.005,
        chosen_yaw_offset_deg=chosen['yaw_offset_deg'],chosen_pitch_deg=chosen['pitch_deg'],
        nominal_exact_orientation_fraction=chosen['nominal_exact_orientation_fraction'],
        orientation_region_jaw_vertical_component_abs_min=.93,full_arm_collision_preflight=False)
    start=4+6*arm;lift=float(full[3])
    for index,row in enumerate(chosen['rows']):
        if not policy.payload_contact(obj):return False
        command=full.copy();command[start:start+6]=row['joints']
        public=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
        actual,aq=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(actual)-row['point']))
        angle=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(aq)).magnitude())
        actual_lift=float(policy.tools['get_current_joint_positions']()[3]);contact=policy.payload_contact(obj)
        com_error=float(np.linalg.norm(com()-pivot))
        policy.event('potato_supporting_jaw_turn_step',object=obj,step=index,public_tool_reached=public,
            actual_tcp_error_m=distance,actual_wrist_error_deg=angle,actual_com_pivot_error_m=com_error,
            actual_lift_m=actual_lift,commanded_lift_m=lift,payload_contact_after=contact)
        if not contact or distance>.005 or angle>5. or abs(actual_lift-lift)>.005 or com_error>.015:return False
    _,q=policy.tools['get_current_eef_pose'](arm=arm);actual=Rotation.from_quat(q)
    valid=bool(policy.payload_contact(obj)and abs(actual.apply([0.,1.,0.])[2])>=.88
        and abs(actual.apply([1.,0.,0.])[2])<=.45)
    policy.event('potato_supporting_jaw_ready',object=obj,actual_jaw_vertical_component=float(actual.apply([0.,1.,0.])[2]),
        actual_approach_vertical_component=float(actual.apply([1.,0.,0.])[2]),payload_contact_after=policy.payload_contact(obj),
        real_turn_completed=valid,actual_gravity_stability_not_yet_proven=True)
    if valid:policy.remember_carrier_orientation(obj)
    return valid
