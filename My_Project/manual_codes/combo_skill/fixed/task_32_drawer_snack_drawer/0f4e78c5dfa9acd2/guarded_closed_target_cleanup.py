"""Withdraw empty fingers from a closed loaded drawer before guarded NAV."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from guarded_empty_source_open import snapshot as source_snapshot,empty_exit,world,chord,split,execute
from fast_planning_ik import FastPlanningKinematics
from bounded_triangle_distance_query import capped_closest_point
from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
import tools_common as tc


def mapped_surfaces(original):
    # Keep BOTH physical drawers under distinct names, including when world()
    # changes its door contact exemption into the strict source_drawer alias.
    surfaces={k:v for k,v in original.items()if k not in('door','target_drawer')}
    surfaces['other_source_drawer']=original['door']
    surfaces['door']=original['target_drawer']
    return surfaces


def snapshot(policy):
    if policy.held or not policy.done('place_snack'):
        raise RuntimeError('Original current snack placement must remain true during closed-target cleanup')
    if any(policy.contact_on(a,'snack')for a in(0,1)):
        raise RuntimeError('Original released snack must have no named finger contact')
    full,base,rotation,surfaces=source_snapshot(policy)
    return full,base,rotation,mapped_surfaces(surfaces)


def choose(kin,full,base,rotation,surfaces,closing_direction):
    candidates=[]
    for arm in(0,1):
        sl=slice(4+6*arm,10+6*arm);fk=kin.forward(arm,full[sl],float(full[3]));point=np.asarray(base)+rotation.apply(fk[:3,3]);_,distance,_=capped_closest_point(surfaces['door'],np.asarray([point]),cap=2.)
        candidates.append((float(distance[0]),arm,point,rotation*Rotation.from_matrix(fk[:3,:3])))
    rejected=[]
    for _,arm,point,hand in sorted(candidates,key=lambda row:row[0]):
        forward=hand.apply([1.,0.,0.]);forward[2]=0.;norm=float(np.linalg.norm(forward));away=point-np.asarray(base);away[2]=0.;anorm=float(np.linalg.norm(away));directions=[('native_closing_axis',np.asarray(closing_direction))]
        if norm>1e-6:directions.append(('actual_wrist_forward',forward/norm))
        if anorm>1e-6:directions.append(('base_to_hand',away/anorm))
        for label,direction in directions:
            try:plan=empty_exit(kin,full,base,rotation,arm,direction,surfaces)
            except RuntimeError as error:rejected.append(dict(arm=arm,direction=label,error=str(error)));continue
            return dict(arm=arm,direction=label,inward=direction,plan=plan,rejected=rejected)
    raise RuntimeError('No full original closed-target retreat+NAV path '+str(rejected))


def tuck(policy):
    kin=FastPlanningKinematics();full,base,rotation,surfaces=snapshot(policy);goal=full.copy();goal[4:10]=LIFT2_NAVIGATION_ARM_HOME;goal[10:16]=LIFT2_NAVIGATION_ARM_HOME
    check=chord(world(kin,0,surfaces),full,goal,base,rotation)
    if abs(full[4:16]-goal[4:16]).max()<=.003:return True
    return execute(policy,kin,split(full,goal),'closed_target_both_empty_NAV',0,snapshot_fn=snapshot)


def cleanup(policy,name,spec):
    try:
        assert policy.task.TASK_KEY=='Task_32_drawer_snack_drawer'and spec['object']=='target_drawer'and policy.task.JOINTS['target_drawer'][2]=='lower'
        if not policy.motion_goal_done(name):return False
        # Original opening commands; never home an arm beside the loaded lip.
        for arm in(0,1):policy.tools['open_gripper'](arm=arm)
        kin=FastPlanningKinematics();full,base,rotation,surfaces=snapshot(policy);fixed=policy.geometry('target_base');direction=-Rotation.from_quat(tc.to_xyzw(fixed['quaternion_wxyz'])).apply(policy.task.REFERENCES['target_drawer']['axis']);direction[2]=0.;direction/=np.linalg.norm(direction)
        selected=choose(kin,full,base,rotation,surfaces,direction);arm=selected['arm'];plan=selected['plan']
        policy.event('closed_target_empty_cleanup_preflight',arm=arm,direction=selected['direction'],inward=selected['inward'],retreat_rows=len(plan['retreat_rows']),NAV_chord=plan['nav_check'],prior_rejections=selected['rejected'],actual_snack_geometry=policy.geometry('snack'),
                     scope='Actual closed loaded target: original10cm fixed-lift/wrist retreat and full NAV chord, original self/noncontactnamed5mm; contact exemption only emptied gripper to targetdrawer. Other physical source drawer remains distinct. Native current placement/released contacts required on every fresh snapshot. No coarsehome or state/property writes.')
        if not execute(policy,kin,plan['retreat_rows'],'closed_target_empty_retreat',arm,True,snapshot_fn=snapshot):return False
        if not execute(policy,kin,plan['nav_rows'],'closed_target_empty_NAV',arm,False,snapshot_fn=snapshot):return False
        if not tuck(policy):return False
        policy.receiver_door_hold=None;policy._closed_target_NAV_prepared=True
        if not policy.done(name)and spec.get('near'):
            guard=policy.task.STAGES[spec['near']]
            if not policy.navigate(guard['object'],anchor=guard.get('anchor')):return False
            policy.backend._settle_robot(6)
        snapshot(policy)
        valid=bool(policy.motion_goal_done(name)and policy.done(name))
        policy.event('closed_target_empty_cleanup_completed',original_closed_and_near_milestone=valid,original_current_snack_placement=policy.done('place_snack'),coarse_home_executed=False,normal_navigation_and_native_conditions_unchanged=True)
        return valid
    except (RuntimeError,ValueError)as error:
        policy.event('closed_target_empty_cleanup_rejected',error=str(error),coarse_home_executed=False)
        return False
