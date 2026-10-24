"""Open the source with a shoulder-aligned empty grasp and guarded NAV exit.

All meshes and URDF queries are read-only. Every physical action uses the
original public tools or ordinary controller settling; native gates remain.
"""
import math
import numpy as np
import trimesh
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from dual_held_body_clearance import DualHeldWorld
from live_geometry import live_triangles
from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
import tools_common as tc


def world(kin,arm,surfaces,contact=False):
    named={('source_drawer'if k=='door'and not contact else k):v for k,v in surfaces.items()}
    return DualHeldWorld(kin,1-arm,arm,named)


def chord(model,start,end,base,rotation):
    jump=float(abs(np.asarray(end)[4:16]-np.asarray(start)[4:16]).max())
    count=max(1,math.ceil(jump/.025),math.ceil(abs(float(end[3]-start[3]))/.002),math.ceil(float(abs(end[16:]-start[16:]).max())/.005))
    minimum={}
    for fraction in np.linspace(0.,1.,count+1):
        value=model.evaluate(start+(end-start)*fraction,base,rotation)
        for key,gap in value.get('minimum',{}).items():minimum[key]=min(minimum.get(key,float('inf')),gap)
        if not value['clear']:raise RuntimeError('Original full chord '+str(dict(fraction=float(fraction),check=value)))
    return dict(samples=count+1,minimum=minimum)


def split(start,end):
    count=max(1,math.ceil(float(abs(end[4:16]-start[4:16]).max())/.080),math.ceil(abs(float(end[3]-start[3]))/.010))
    return [start+(end-start)*f for f in np.linspace(1/count,1.,count)]


def approach(kin,full,base,rotation,arm,handle,inward,surfaces):
    """Actual dock -> fixed-lift pregrasp and 10 ordinary approach points."""
    sl=slice(4+6*arm,10+6*arm);axis=np.asarray(inward);yaw=math.atan2(axis[1],axis[0]);failures=[]
    strict=world(kin,arm,surfaces);touch=world(kin,arm,surfaces,True)
    for height in(.10,.15,.20,.05,.25):
        for roll in(90.,0.,-90.):
            try:
                lowered=full.copy();lowered[3]=height;lift_check=chord(strict,full,lowered,base,rotation)
                hand=Rotation.from_euler('z',yaw)*Rotation.from_euler('x',roll,degrees=True);pre=np.asarray(handle)-.110*axis
                target=np.eye(4);target[:3,:3]=(rotation.inv()*hand).as_matrix();target[:3,3]=rotation.inv().apply(pre-base)
                q=kin.solve(arm,target,lowered[sl],height,position_tolerance=.002,orientation_tolerance_degrees=3.)
                pre_full=lowered.copy();pre_full[sl]=q;pre_check=chord(strict,lowered,pre_full,base,rotation)
                current=pre_full.copy();rows=[]
                for fraction in np.linspace(.1,1.,10):
                    target[:3,3]=rotation.inv().apply(pre+.090*fraction*axis-base)
                    q=kin.solve(arm,target,current[sl],height,position_tolerance=.002,orientation_tolerance_degrees=3.)
                    goal=current.copy();goal[sl]=q
                    if float(abs(q-current[sl]).max())>.20:raise RuntimeError('Original .20rad approach jump')
                    chord(touch,current,goal,base,rotation);rows.append(goal);current=goal
            except RuntimeError as error:
                failures.append(dict(height=height,roll=roll,error=str(error)));continue
            return dict(height=height,roll=roll,arm=arm,lift_rows=split(full,lowered),pre_rows=split(lowered,pre_full),approach_rows=rows,
                        final=current,hand=hand,base=np.asarray(base),rotation=rotation,lift_check=lift_check,pre_check=pre_check,prior_rejections=failures)
    raise RuntimeError('No original guarded fixed-lift approach '+str(failures))


def empty_exit(kin,full,base,rotation,arm,inward,surfaces):
    """Whole actual empty retreat, followed by full all-link guarded NAV tuck."""
    sl=slice(4+6*arm,10+6*arm);touch=world(kin,arm,surfaces,True);strict=world(kin,arm,surfaces)
    fk=kin.forward(arm,full[sl],float(full[3]));point=np.asarray(base)+rotation.apply(fk[:3,3]);hand=rotation*Rotation.from_matrix(fk[:3,:3]);target=np.eye(4);target[:3,:3]=(rotation.inv()*hand).as_matrix()
    current=full.copy();rows=[]
    for distance in np.linspace(.01,.10,10):
        target[:3,3]=rotation.inv().apply(point-distance*np.asarray(inward)-base)
        q=kin.solve(arm,target,current[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
        goal=current.copy();goal[sl]=q
        if float(abs(q-current[sl]).max())>.20:raise RuntimeError('Original .20rad empty exit jump')
        chord(touch,current,goal,base,rotation);rows.append(goal);current=goal
    nav=current.copy();nav[sl]=LIFT2_NAVIGATION_ARM_HOME;check=chord(strict,current,nav,base,rotation)
    return dict(retreat_rows=rows,nav_rows=split(current,nav),nav=nav,nav_check=check)


def complete_tail(kin,full,base,rotation,arm,inward,surfaces,pull_m):
    """Ideal full pull/exit model; actual execution always rechecks live state."""
    axis=np.asarray(inward);model=world(kin,arm,surfaces,True);minimum={};closed=full.copy();closed[16+2*arm:18+2*arm]=0.
    chord(model,full,closed,base,rotation)
    count=max(1,math.ceil(pull_m/.005))
    for distance in np.linspace(0.,pull_m,count+1):
        for fraction in(0.,.5,1.):
            moved={k:v.copy()for k,v in surfaces.items()};moved['door'].vertices-=distance*axis;moved['snack'].vertices-=distance*fraction*axis;model.surfaces=moved
            value=model.evaluate(closed,np.asarray(base)-distance*axis,rotation)
            for key,gap in value.get('minimum',{}).items():minimum[key]=min(minimum.get(key,float('inf')),gap)
            if not value['clear']:raise RuntimeError('Original full pull model '+str(dict(distance=float(distance),cup_follow=fraction,check=value)))
    tails=[]
    for fraction in(0.,.5,1.):
        moved={k:v.copy()for k,v in surfaces.items()};moved['door'].vertices-=pull_m*axis;moved['snack'].vertices-=pull_m*fraction*axis
        opened=closed.copy();opened[16+2*arm:18+2*arm]=.044;bp=np.asarray(base)-pull_m*axis
        chord(world(kin,arm,moved,True),closed,opened,bp,rotation)
        tails.append(empty_exit(kin,opened,bp,rotation,arm,inward,moved))
    return dict(body_samples=count+1,cup_follow_hypotheses=[0.,.5,1.],minimum=minimum,exit_rows=len(tails[0]['retreat_rows']),NAV_chord_samples=[t['nav_check']['samples']for t in tails],
                scope='Pure idealprismatic/bodytranslation and three finite cup-follow hypotheses, NOT actual contact/navigation/swept cup volume proof. Actual original state/geometry rechecked at every action.')


def snapshot(policy):
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));surfaces={}
    for alias in('source_drawer','source_base','snack','target_drawer','target_base'):
        _,triangles=live_triangles((policy.task.MOVABLE|policy.task.TARGETS)[alias],policy.geometry(alias));tri=np.asarray(triangles).reshape(-1,3,3)
        if not len(tri):raise RuntimeError('Missing original source surface '+alias)
        surfaces['door'if alias=='source_drawer'else alias]=trimesh.Trimesh(vertices=tri.reshape(-1,3),faces=np.arange(tri.size//3).reshape(-1,3),process=False)
    return full,base,rotation,surfaces


def execute(policy,kin,rows,phase,arm,contact=False,snapshot_fn=None):
    """Normal bounded joints with fresh complete geometry and actual checks."""
    if not rows:return True
    capture=snapshot_fn or snapshot
    start,anchor,ar,_=capture(policy)
    for index,goal in enumerate(rows):
        now,base,rotation,surfaces=capture(policy);command=now.copy();command[3:16]=goal[3:16]
        jump=float(abs(command[4:16]-now[4:16]).max());lift_jump=abs(float(command[3]-now[3]))
        if jump>.20 or lift_jump>.015:
            policy.event('source_guarded_joint_rejected',phase=phase,step=index,jump_rad=jump,lift_jump_m=lift_jump);return False
        try:chord(world(kin,arm,surfaces,contact),now,command,base,rotation)
        except RuntimeError as error:
            policy.event('source_guarded_joint_rejected',phase=phase,step=index,error=str(error));return False
        public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
        def measured():
            actual,bp,br,fresh=capture(policy);check=world(kin,arm,fresh,contact).evaluate(actual,bp,br);errors=[];angles=[]
            for a in(0,1):
                sl=slice(4+6*a,10+6*a);expected=kin.forward(a,command[sl],float(command[3]));observed=kin.forward(a,actual[sl],float(actual[3]));errors.append(float(np.linalg.norm(bp+br.apply(observed[:3,3])-base-rotation.apply(expected[:3,3]))));angles.append(math.degrees((Rotation.from_matrix(expected[:3,:3]).inv()*rotation.inv()*br*Rotation.from_matrix(observed[:3,:3])).magnitude()))
            return dict(full_geometry=check,arm_joint_error_rad=float(abs(actual[4:16]-command[4:16]).max()),lift_error_m=abs(float(actual[3]-command[3])),body_drift_m=float(np.linalg.norm(bp-anchor)),body_rotation_deg=math.degrees((ar.inv()*br).magnitude()),TCP_errors_m=errors,TCP_angles_deg=angles)
        value=measured();extra=0
        def valid(v):return v['full_geometry']['clear']and v['arm_joint_error_rad']<=.035 and v['lift_error_m']<=.005 and v['body_drift_m']<=.012 and v['body_rotation_deg']<=1. and max(v['TCP_errors_m'])<=.005 and max(v['TCP_angles_deg'])<=5.
        if value['full_geometry']['clear']and not valid(value):policy.backend._settle_robot(12);extra=12;value=measured()
        policy.event('source_guarded_joint_actual_step',phase=phase,step=index,public_joint_reached=bool(public),additional_normal_hold_steps=extra,actual=value)
        if not valid(value):return False
    return True


def opening(policy):
    reference=policy.task.REFERENCES['source_drawer'];fixed=policy.geometry('source_base');source=policy.geometry('source_drawer');rotation=Rotation.from_quat(tc.to_xyzw(fixed['quaternion_wxyz']));local=rotation.inv().apply(source['root']-fixed['root']);axis=np.asarray(reference['axis']);offset=local-np.asarray(reference['closed_position']);travel=float(offset@axis)
    return dict(opening_m=-travel,transverse_m=float(np.linalg.norm(offset-travel*axis)),inward=rotation.apply(axis))


def handle_from_stage(stage,path,live,base,direction):
    from pxr import Usd,UsdGeom
    from oracle_motions import mesh_bounds_at_body_pose,choose_handle_mesh
    body=stage.GetPrimAtPath(path);cache=UsdGeom.XformCache();auth=np.asarray(cache.GetLocalToWorldTransform(body)).T;parts=[];named=[]
    for prim in Usd.PrimRange(body):
        if not prim.IsA(UsdGeom.Mesh):continue
        points=np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get())
        if not len(points):continue
        lo,hi=mesh_bounds_at_body_pose(points,np.asarray(cache.GetLocalToWorldTransform(prim)).T,auth,live['root'],live['quaternion_wxyz']);centre=(lo+hi)*.5
        item=(float((centre-base)@direction-(hi-lo)@abs(direction)*.5),centre,hi-lo);parts.append(item)
        if any(word in str(prim.GetPath()).lower()for word in('handle','knob')):named.append(item)
    if not parts:raise RuntimeError('Original source handle missing')
    return np.asarray((named[0]if named else choose_handle_mesh(parts))[1])


def handle(policy):
    import omni.usd
    path='/World/envs/env_0/scene'+policy.task.MOVABLE['source_drawer'].removeprefix('/root')
    return handle_from_stage(omni.usd.get_context().get_stage(),path,policy.geometry('source_drawer'),np.asarray(policy.tools['get_robot_position']()[0]),opening(policy)['inward'])


def tuck(policy):
    if policy.held or policy.support_arms():return False
    kin=FastPlanningKinematics();full,base,rotation,surfaces=snapshot(policy);goal=full.copy();goal[4:10]=LIFT2_NAVIGATION_ARM_HOME;goal[10:16]=LIFT2_NAVIGATION_ARM_HOME
    try:chord(world(kin,0,surfaces),full,goal,base,rotation)
    except RuntimeError as error:policy.event('source_NAV_tuck_rejected',error=str(error));return False
    if not execute(policy,kin,split(full,goal),'both_empty_NAV',0):return False
    policy._source_empty_NAV_prepared=True
    return True


def open_source(policy,name,spec):
    if policy.held or policy.support_arms():return False
    try:
        # This helper is scoped to the original upper-closed source slider.
        assert policy.task.TASK_KEY=='Task_32_drawer_snack_drawer'and policy.task.JOINTS['source_drawer'][2]=='upper'
        for arm in(0,1):policy.tools['open_gripper'](arm=arm)
        if not tuck(policy):return False
        kin=FastPlanningKinematics();arm=0;value=opening(policy);inward=value['inward'];inward[2]=0.;inward/=np.linalg.norm(inward);grasp=handle(policy);yaw=math.atan2(inward[1],inward[0]);lateral=np.array([-inward[1],inward[0],0.]);selected=None
        for distance in(.48,.52,.44,.56):
            full,base,rotation,surfaces=snapshot(policy);future=grasp-distance*inward-.25*lateral;future[2]=base[2];fr=Rotation.from_euler('z',yaw)
            try:
                proposal=approach(kin,full,future,fr,arm,grasp,inward,surfaces)
                complete_tail(kin,proposal['final'],future,fr,arm,inward,surfaces,max(0.,.195-value['opening_m']))
            except RuntimeError as error:
                policy.event('source_dock_complete_preflight_rejected',distance_m=distance,error=str(error));continue
            goal=[*future[:2],yaw]
            if not policy.backend.navigation_pose_is_reachable(goal,footprint_scope='body',yaw_bins=8):continue
            prepared=policy.backend._prepared_navigation_plan;route=dict(success=True,goal_pose_world_xyyaw=goal,footprint_scope='body',footprint_joint_positions=prepared['joint_positions'].tolist());result=policy.tools['navigate_to_pose'](route)
            policy.event('source_guarded_shoulder_dock',arm=arm,goal=goal,result=result)
            if not result.get('requested_goal_reached'):return False
            full,base,rotation,surfaces=snapshot(policy);grasp=handle(policy);selected=approach(kin,full,base,rotation,arm,grasp,inward,surfaces)
            tail=complete_tail(kin,selected['final'],base,rotation,arm,inward,surfaces,max(0.,.195-opening(policy)['opening_m']))
            policy.event('source_guarded_complete_preflight',arm=arm,height_m=selected['height'],roll_deg=selected['roll'],lift_check=selected['lift_check'],pregrasp_check=selected['pre_check'],approach_points=10,tail=tail,actual_dock_replanned=True);break
        if selected is None:return False
        for phase,key,contact in(('lower_empty','lift_rows',False),('pregrasp','pre_rows',False),('handle_approach','approach_rows',True)):
            if not execute(policy,kin,selected[key],phase,arm,contact):return False
        # Bounded real contact attempts, never a whole-episode repeat.
        bilateral=False
        for backoff in(.020,.010,0.):
            if backoff!=.020:
                policy.tools['open_gripper'](arm=arm);full,base,rotation,surfaces=snapshot(policy);sl=slice(4+6*arm,10+6*arm);target=np.eye(4);target[:3,:3]=(rotation.inv()*selected['hand']).as_matrix();target[:3,3]=rotation.inv().apply(handle(policy)-backoff*inward-base)
                try:
                    q=kin.solve(arm,target,full[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.);goal=full.copy();goal[sl]=q
                    if float(abs(q-full[sl]).max())>.20:raise RuntimeError('Original .20rad contact acquisition jump')
                    chord(world(kin,arm,surfaces,True),full,goal,base,rotation)
                    complete_tail(kin,goal,base,rotation,arm,inward,surfaces,max(0.,.195-opening(policy)['opening_m']))
                except RuntimeError as error:
                    policy.event('source_guarded_contact_offset_rejected',backoff_m=backoff,error=str(error));continue
                if not execute(policy,kin,split(full,goal),'handle_contact_adjustment',arm,True):return False
            policy.tools['close_gripper'](arm=arm);diagnostic=policy.backend.get_gripper_diagnostic_snapshot(arm);names=diagnostic.get('contact_object_names',[]);forces=np.asarray(diagnostic.get('force_norms_by_finger_and_object',[]));bilateral=bool(diagnostic.get('gripper_closed_command')and 'source_drawer'in names and forces.ndim==2 and np.all(forces[:,names.index('source_drawer')]>.1))
            policy.event('source_guarded_handle_grasp',handle_backoff_m=backoff,actual_bilateral=bilateral,diagnostic=diagnostic)
            if bilateral:break
        if not bilateral:return False
        for step in range(18):
            current=opening(policy)
            if current['opening_m']>=.180:break
            if not policy.contact_on(arm,'source_drawer',require_closed=True):return False
            full,base,rotation,surfaces=snapshot(policy);amount=min(.020,max(.003,.195-current['opening_m']));delta=-amount*inward
            model=world(kin,arm,surfaces,True)
            for fraction in np.linspace(0.,1.,max(1,math.ceil(amount/.003))+1):
                check=model.evaluate(full,base+fraction*delta,rotation)
                if not check['clear']:raise RuntimeError('Actual normal body-pull chord '+str(check))
            _,_,body_yaw=policy.tools['get_robot_position']();result=policy.tools['navigate_relative'](forward_m=float(delta@np.array([math.cos(body_yaw),math.sin(body_yaw),0.])),lateral_m=float(delta@np.array([-math.sin(body_yaw),math.cos(body_yaw),0.])))
            after=opening(policy);actual,ab,ar,fresh=snapshot(policy);check=world(kin,arm,fresh,True).evaluate(actual,ab,ar);contact=bool(policy.contact_on(arm,'source_drawer',require_closed=True))
            policy.event('source_guarded_actual_body_pull',step=step,result=result,opening=after,actual_geometry=check,contact=contact,arm_drift_rad=float(abs(actual[4:16]-full[4:16]).max()),lift_drift_m=abs(float(actual[3]-full[3])))
            if not result.get('success')or not check['clear']or not contact or after['transverse_m']>.020 or float(abs(actual[4:16]-full[4:16]).max())>.035 or abs(float(actual[3]-full[3]))>.005:return False
        manual_open_goal=bool(policy.motion_goal_done(name))
        full,base,rotation,surfaces=snapshot(policy);opened=full.copy();opened[16:]=.044
        chord(world(kin,arm,surfaces,True),full,opened,base,rotation);empty_exit(kin,opened,base,rotation,arm,inward,surfaces)
        policy.tools['open_gripper'](arm=arm);full,base,rotation,surfaces=snapshot(policy);tail=empty_exit(kin,full,base,rotation,arm,inward,surfaces)
        if not execute(policy,kin,tail['retreat_rows'],'empty_retreat',arm,True):return False
        if not execute(policy,kin,tail['nav_rows'],'empty_NAV_tuck',arm,False):return False
        policy.source_drawer_hold=None;policy._source_empty_NAV_prepared=True
        if not policy.done(name)and spec.get('near'):policy.redock_closed_source_guard(name,spec);policy.backend._settle_robot(6)
        accessible=policy.source_accessible(name);done=policy.done(name)
        policy.event('source_guarded_open_complete',original_open_and_near_milestone=done,actual_manual180mm_opening_goal_reached=manual_open_goal,actual_accessible_opening=accessible,opening=opening(policy),coarse_home_executed=False)
        return bool(manual_open_goal and accessible and done)
    except (RuntimeError,ValueError)as error:
        policy.event('source_guarded_open_rejected',error=str(error),coarse_home_executed=False);return False
