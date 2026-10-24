"""Normal public joint motion of the empty carrier before releasing the door."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
from held_path_weighted_continuity_ik import WeightedContinuityKinematics
from retained_door_close_world import CloseWorld
from held_outside_joint_path import connect
import tools_common as tc

def home(policy,name,spec):
    from passive_door_drive_close import snapshot
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or policy.held or not policy.done('place_drink'):return False
    holder=int(hold['arm']);arm=1-holder;sl=slice(4+6*arm,10+6*arm)
    if any(policy.contact_on(a,'drink')for a in(0,1)):return False
    diagnostic=policy.backend.get_gripper_diagnostic_snapshot(holder)
    if not(diagnostic['gripper_closed_command']and hold['object']in diagnostic['bilateral_contact_objects']):return False
    kin=WeightedContinuityKinematics();full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));holder_point,holder_q=policy.tools['get_current_eef_pose'](arm=holder);holder_point=np.asarray(holder_point);holder_rotation=Rotation.from_quat(holder_q)
    anchor,axis,_,surfaces=snapshot(policy,spec);world=CloseWorld(kin,holder,anchor,axis,surfaces)
    class Guard:
        def __init__(self):self.kin=kin;self.arm=arm;self.evaluations=0;self.cache={}
        def evaluate(self,q):
            q=np.asarray(q);key=q.tobytes()
            if key not in self.cache:
                self.evaluations+=1;lo,hi=kin._limits[arm]
                if np.any(q<lo)or np.any(q>hi):self.cache[key]=dict(clear=False,reason='Original joint limits')
                else:
                    command=full.copy();command[sl]=q;self.cache[key]=world.evaluate(command,base,rotation,0.)
            return self.cache[key]
        def edge(self,a,b):
            count=max(1,math.ceil(float(abs(np.asarray(b)-a).max())/.025))
            return all(self.evaluate(np.asarray(a)+(np.asarray(b)-a)*f)['clear']for f in np.linspace(0.,1.,count+1))
    guard=Guard();goal=np.asarray(LIFT2_NAVIGATION_ARM_HOME)
    try:path,audit=connect(guard,full[sl],goal,max_iterations=1200,poll=policy.tools['get_current_joint_positions'])
    except RuntimeError as error:
        policy.event('empty_carrier_before_door_release_preflight_rejected',stage=name,arm=arm,error=str(error),physical_motion_performed=False);return False
    rows=[]
    for a,b in zip(path,path[1:]):
        count=max(1,math.ceil(float(abs(np.asarray(b)-a).max())/.05))
        rows.extend(np.asarray(a)+(np.asarray(b)-a)*f for f in np.linspace(1/count,1.,count))
    policy.event('empty_carrier_before_door_release_complete_preflight',stage=name,arm=arm,holder_arm=holder,joint_rows=len(rows),original_full_world_evaluations=guard.evaluations,rrt=audit,maximum_joint_target_step_rad=.05,whole_chord_sample_rad=.025,required_world_reserve_m=.005,original_self_spheres_preserved=True,source='Fresh live actual CAD of door/drink/cabinet; saved CPU path is not replayed')
    for index,joints in enumerate(rows):
        if not policy.done('place_drink')or any(policy.contact_on(a,'drink')for a in(0,1))or not policy.contact_on(holder,hold['object'],require_closed=True):return False
        now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);bp,bq,_=policy.backend.get_base_pose_world();bp=np.asarray(bp);br=Rotation.from_quat(tc.to_xyzw(bq));aa,ax,_,fresh=snapshot(policy,spec);current=CloseWorld(kin,holder,aa,ax,fresh);command=now.copy();command[sl]=joints;command[3]=full[3];command[4+6*holder:10+6*holder]=full[4+6*holder:10+6*holder]
        jump=float(abs(command[4:16]-now[4:16]).max())
        if jump>.20:return False
        for fraction in np.linspace(0.,1.,max(1,math.ceil(jump/.025))+1):
            check=current.evaluate(now+(command-now)*fraction,bp,br,0.)
            if not check['clear']:policy.event('empty_carrier_before_door_release_actual_chord_rejected',stage=name,step=index,check=check);return False
        public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
        def measured():
            after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);ab,aq,_=policy.backend.get_base_pose_world();ab=np.asarray(ab);ar=Rotation.from_quat(tc.to_xyzw(aq));hp,hq=policy.tools['get_current_eef_pose'](arm=holder);aa,ax,_,fresh=snapshot(policy,spec);check=CloseWorld(kin,holder,aa,ax,fresh).evaluate(after,ab,ar,0.)
            desired=kin.forward(arm,command[sl],float(command[3]));actual,actual_q=policy.tools['get_current_eef_pose'](arm=arm);wanted=bp+br.apply(desired[:3,3]);wanted_rotation=br*Rotation.from_matrix(desired[:3,:3])
            return dict(full_geometry=check,empty_hand_tcp_error_m=float(np.linalg.norm(np.asarray(actual)-wanted)),empty_hand_angle_deg=math.degrees((wanted_rotation.inv()*Rotation.from_quat(actual_q)).magnitude()),both_arm_joint_error_rad=float(abs(after[4:16]-command[4:16]).max()),holder_tcp_error_m=float(np.linalg.norm(np.asarray(hp)-holder_point)),holder_angle_deg=math.degrees((holder_rotation.inv()*Rotation.from_quat(hq)).magnitude()),lift_error_m=abs(float(after[3]-full[3])),body_drift_m=float(np.linalg.norm(ab-base)),body_angle_deg=math.degrees((rotation.inv()*ar).magnitude()),holder_contact=bool(policy.contact_on(holder,hold['object'],require_closed=True)),native_placement=bool(policy.done('place_drink')),drink_fingers_clear=not any(policy.contact_on(a,'drink')for a in(0,1)))
        def okay(a):return bool(a['full_geometry']['clear']and a['empty_hand_tcp_error_m']<=.005 and a['empty_hand_angle_deg']<=5. and a['both_arm_joint_error_rad']<=.035 and a['holder_tcp_error_m']<=.010 and a['holder_angle_deg']<=5. and a['lift_error_m']<=.005 and a['body_drift_m']<=.012 and a['body_angle_deg']<=1. and a['holder_contact']and a['native_placement']and a['drink_fingers_clear'])
        actual=measured();extra=0
        if not okay(actual)and actual['full_geometry']['clear']and actual['holder_contact']and actual['native_placement']and actual['drink_fingers_clear']:
            policy.backend._settle_robot(12);extra=12;actual=measured()
        policy.event('empty_carrier_before_door_release_actual_step',stage=name,arm=arm,step=index,public_joint_reached=bool(public),additional_normal_hold_steps=extra,actual=actual)
        if not okay(actual):return False
    policy.event('empty_carrier_before_door_release_completed',stage=name,arm=arm,original_door_opening_macro_and_passive_retreat_still_required=True)
    return True
