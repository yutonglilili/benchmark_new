"""Deliver a precisely turned held apple without another body navigation."""
import math
import numpy as np
import trimesh
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from precision_facet_roll import plan,solve
from coupled_held_body_world import CoupledHeldWorld
from live_collision_triangles import live_triangles
import tools_common as tc


def choose(kin,full,arm,base,rotation,tcp,hand,live,receiver,surfaces,desired):
    """Try the original high target, then checked higher transport approaches."""
    direction=np.asarray(base)[:2]-np.asarray(receiver['position'])[:2]
    direction/=max(float(np.linalg.norm(direction)),1e-8)
    target_rotation=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv()
    bounds=target_rotation.apply(np.asarray(receiver['corners'])-receiver['position'])
    failures=[]
    world=CoupledHeldWorld(kin,arm,1-arm,surfaces,full,base,rotation,np.vstack((live['corners'],surfaces['payload'].vertices)))
    for extra_height in(0.,.010,.020,.040,.060):
        for distance in(0.,.015,.030,.045):
            goal=np.asarray(desired).copy()
            goal[:2]+=distance*direction
            goal[2]+=extra_height
            shift=goal-live['position']
            local=target_rotation.apply(np.asarray(live['corners'])+shift-receiver['position'])
            if not(np.all(local[:,:2].min(0)>=bounds[:,:2].min(0)+.005)and np.all(local[:,:2].max(0)<=bounds[:,:2].max(0)-.005)):
                failures.append(dict(offset_toward_body_m=distance,extra_high_approach_m=extra_height,error='Original target-frame footprint5mm inward reserve'));continue
            try:
                result=plan(kin,full,arm,base,rotation,tcp,hand,live['root'],Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz'])),[0.,0.,-1.],shift,world,roll_axis_body=[1.,0.,0.],roll_degrees=0.,endpoint_guidance=True)
            except RuntimeError as error:
                failures.append(dict(offset_toward_body_m=distance,extra_high_approach_m=extra_height,error=str(error)));continue
            result.update(desired_native_center=goal,offset_toward_body_m=distance,extra_high_approach_m=extra_height,prior_rejections=failures)
            return result
    raise RuntimeError('No whole fixed-body precise apple delivery '+str(failures))


def place(policy,name,obj,target):
    """Ordinary held delivery, original support descent and real jaw release."""
    hold=policy.held[obj];arm=hold['arm'];sl=slice(4+6*arm,10+6*arm);kin=FastPlanningKinematics()
    if not hold.get('apple_rest_oriented')or not hold.get('precise_rest_attempted')or hold.get('precise_rest_motion_failed',True)or not policy.payload_contact(obj):return False
    def snapshot():
        full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);bp,bq,_=policy.backend.get_base_pose_world();bp=np.asarray(bp);br=Rotation.from_quat(tc.to_xyzw(bq));surfaces={}
        for alias in ('drawer','drawer_base','plate',obj):
            _,triangles=live_triangles((policy.task.MOVABLE|policy.task.TARGETS)[alias],policy.geometry(alias),collision_only=(alias==obj));tri=np.asarray(triangles).reshape(-1,3,3)
            if not len(tri):raise RuntimeError('Missing original delivery mesh '+alias)
            surfaces['payload'if alias==obj else alias]=trimesh.Trimesh(vertices=tri.reshape(-1,3),faces=np.arange(tri.size//3).reshape(-1,3),process=False)
        return full,bp,br,surfaces,policy.geometry(obj)
    try:
        full,base,rotation,surfaces,live=snapshot();initial_body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']));tcp,q=policy.tools['get_current_eef_pose'](arm=arm);hand=Rotation.from_quat(q);desired=policy.placement_target(obj,target,'tray')
        if desired is None:return False
        result=choose(kin,full,arm,base,rotation,np.asarray(tcp),hand,live,policy.geometry(target),surfaces,np.asarray(desired))
        policy.event('apple_fixed_body_delivery_preflight',rows=len(result['rows']),desired_native_center=result['desired_native_center'],offset_toward_body_m=result['offset_toward_body_m'],extra_high_approach_m=result['extra_high_approach_m'],minimum_proxy_gaps_m=result['minimum_proxy_gaps_m'],prior_rejections=result['prior_rejections'],scope='Original high tray target or5mm-inward target-frame alternative; fixed body/world wrist, original2mm0.3deg7DOF/.20rad15mmlift/.025rad2mmlift chords/self/3fixture+carried5mm. Not full room/cooked/physical contact proof. Original support descent/pose hold/explicit release/native follow.')
        for index,row in enumerate(result['rows']):
            if not policy.payload_contact(obj):return False
            now,bp,br,fresh,state=snapshot();matrix=np.eye(4);matrix[:3,3]=br.inv().apply(row['point']-bp);matrix[:3,:3]=(br.inv()*row['orientation']).as_matrix();solution,lift,ik=solve(kin,arm,matrix,now[sl],float(now[3]),guide=np.r_[row['command'][sl],row['command'][3]]);command=now.copy();command[3]=lift;command[sl]=solution
            world=CoupledHeldWorld(kin,arm,1-arm,fresh,now,bp,br,np.vstack((state['corners'],fresh['payload'].vertices)));count=max(1,math.ceil(float(abs(command[sl]-now[sl]).max())/.025),math.ceil(abs(lift-float(now[3]))/.002))
            for fraction in np.linspace(0.,1.,count+1):
                check=world.evaluate(now+(command-now)*fraction,bp,br)
                if not check['clear']:
                    policy.event('apple_fixed_body_delivery_actual_guard_rejected',step=index,check=check);return False
            public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
            def measured():
                after,ab,ar,current,geometry=snapshot();point,qq=policy.tools['get_current_eef_pose'](arm=arm);check=CoupledHeldWorld(kin,arm,1-arm,current,after,ab,ar,np.vstack((geometry['corners'],current['payload'].vertices))).evaluate(after,ab,ar)
                return dict(position_error_m=float(np.linalg.norm(np.asarray(point)-row['point'])),orientation_error_deg=math.degrees((row['orientation'].inv()*Rotation.from_quat(qq)).magnitude()),full_arm_joint_error_rad=float(abs(after[4:16]-command[4:16]).max()),lift_error_m=abs(float(after[3]-lift)),body_drift_m=float(np.linalg.norm(ab-base)),body_angle_deg=math.degrees((rotation.inv()*ar).magnitude()),actor_root_error_m=float(np.linalg.norm(geometry['root']-row['root'])),actor_rotation_from_start_deg=math.degrees((initial_body.inv()*Rotation.from_quat(tc.to_xyzw(geometry['quaternion_wxyz']))).magnitude()),contact=bool(policy.payload_contact(obj)),full_geometry=check)
            def okay(a):return a['contact']and a['full_geometry']['clear']and a['position_error_m']<=.005 and a['orientation_error_deg']<=5. and a['full_arm_joint_error_rad']<=.035 and a['lift_error_m']<=.005 and a['body_drift_m']<=.012 and a['body_angle_deg']<=1. and a['actor_root_error_m']<=.005 and a['actor_rotation_from_start_deg']<=5.
            actual=measured();extra=0
            if actual['contact']and actual['full_geometry']['clear']and not okay(actual):policy.backend._settle_robot(12);extra=12;actual=measured()
            policy.event('apple_fixed_body_delivery_actual_step',step=index,public_joint_reached=bool(public),original_ik=ik,additional_normal_hold_steps=extra,actual=actual)
            if not okay(actual):return False
        if not policy.payload_contact(obj):return False
        from guarded_apple_above_plate_release import prepare,recheck
        if not prepare(policy,obj,target,result['rows'][-1]['orientation']):return False
        from held_apple_release_settle import settle
        if not settle(policy,obj):return False
        if not policy.payload_contact(obj):return False
        if not recheck(policy,obj,target):return False
        policy.event('apple_fixed_body_explicit_release',object=obj,arm=arm,actual_gripper=policy.backend.get_gripper_diagnostic_snapshot(arm),original_native_predicate_unchanged=True)
        def original_release():
            policy.tools['open_gripper'](arm=arm);hold['release_attempted']=True
            policy.backend._settle_robot(45);point,q=policy.tools['get_current_eef_pose'](arm=arm);policy.move_tcp(np.asarray(point)+[0.,0.,.10],arm);policy.backend._settle_robot(60);return policy.done(name)
        from held_payload_raw_substeps import observe
        reached=observe(policy,obj,original_release)
        policy.event('placement_result',stage=name,object=obj,target=target,milestone_reached=reached,geometry=policy.geometry(obj),fixed_body_precise_delivery=True)
        policy.finish_verified_release(obj,reached);return bool(reached)
    except(RuntimeError,ValueError)as error:
        policy.event('apple_fixed_body_delivery_rejected',error=str(error),normal_public_tools_only=True);return False
