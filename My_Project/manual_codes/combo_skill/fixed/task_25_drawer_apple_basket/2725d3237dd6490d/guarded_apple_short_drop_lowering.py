"""Original guarded precise arm/lift translation to a shorter gravity drop."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from precision_facet_roll import plan,solve
from coupled_held_body_world import CoupledHeldWorld
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc

def choose(kin,full,arm,base,rotation,tcp,hand,live,receiver,surfaces,visual,floors,poll=None):
    body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']));bottom=float(np.asarray(visual)[:,2].min());support=max(float(x['support_z'])for x in floors);direction=np.asarray(base)[:2]-np.asarray(live['position'])[:2];direction/=max(np.linalg.norm(direction),1e-9);tangent=np.array([-direction[1],direction[0]]);rr=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv();bounds=rr.apply(np.asarray(receiver['corners'])-receiver['position']);world=CoupledHeldWorld(kin,arm,1-arm,surfaces,full,base,rotation,np.vstack((live['corners'],surfaces['payload'].vertices)));failures=[]
    for gap in(.015,.020,.030):
        for distance in(0.,.015,.030,.045):
            for side in(0.,.020,-.020):
                if poll is not None:poll()
                shift=np.r_[distance*direction+side*tangent,support+gap-bottom];local=rr.apply(np.vstack((visual,live['corners'],surfaces['payload'].vertices))+shift-receiver['position']);margin=float(min((local[:,:2].min(0)-bounds[:,:2].min(0)).min(),(bounds[:,:2].max(0)-local[:,:2].max(0)).min()))
                if margin<.005:continue
                if shift[2]>.005:continue
                try:
                    result=plan(kin,full,arm,base,rotation,tcp,hand,live['root'],body,[0.,0.,-1.],shift,world,roll_axis_body=[1.,0.,0.],roll_degrees=0.,endpoint_guidance=True);end=result['rows'][-1]['command'];opened=[]
                    for f in np.linspace(0.,1.,9):
                        q=end.copy();sl=slice(16+2*arm,18+2*arm);q[sl]=end[sl]+f*(.044-end[sl]);opened.append(world.evaluate(q,base,rotation))
                    if not all(x['clear']for x in opened):raise RuntimeError('Complete9openinggeometryrejects')
                    result.update(visual_gap_m=gap,offset_toward_body_m=distance,tangent_shift_m=side,xy_inward_reserve_m=margin,whole_opening9=opened,prior_rejections=failures);return result
                except RuntimeError as error:failures.append(dict(gap_m=gap,offset_m=distance,side_m=side,error=str(error)))
    raise RuntimeError('Nooriginalfullyguardedshorterdrop '+str(failures))

def lower(policy,obj,target,preflight):
    from guarded_apple_above_plate_release import capture,inspect
    held=policy.held[obj];arm=held['arm'];sl=slice(4+6*arm,10+6*arm);kin=FastPlanningKinematics()
    try:
        full,base,rotation,surfaces,live,receiver,visual,_=capture(policy,obj,target);root=np.asarray(live['root']).copy();body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']));tcp,q=policy.tools['get_current_eef_pose'](arm=arm);hand=Rotation.from_quat(q);result=choose(kin,full,arm,base,rotation,np.asarray(tcp),hand,live,receiver,surfaces,visual,preflight['original_physical_floor_hits'],poll=policy.tools['get_current_joint_positions']);policy.event('apple_short_drop_complete_preflight',rows=len(result['rows']),visual_gap_m=result['visual_gap_m'],offset_toward_body_m=result['offset_toward_body_m'],tangent_shift_m=result['tangent_shift_m'],minimum_proxy_gaps_m=result['minimum_proxy_gaps_m'],opening9=result['whole_opening9'],prior_rejections=result['prior_rejections'],scope='Original2mm.3deg7DOF/.20rad15mmlift/whole.025rad2mmliftchords/fullself/allrobot/3fixtures/held5mm. IndependentoriginalPhysX9floors beforemovement; newfresh9raysandfacet<=1deg stillrequiredbeforerelease.')
        for index,row in enumerate(result['rows']):
            if not policy.payload_contact(obj):return False
            now,bp,br,fresh,state,_,_,_=capture(policy,obj,target);matrix=np.eye(4);matrix[:3,3]=br.inv().apply(row['point']-bp);matrix[:3,:3]=(br.inv()*row['orientation']).as_matrix();joints,lift,ik=solve(kin,arm,matrix,now[sl],float(now[3]),guide=np.r_[row['command'][sl],row['command'][3]]);command=now.copy();command[3]=lift;command[sl]=joints;model=CoupledHeldWorld(kin,arm,1-arm,fresh,now,bp,br,np.vstack((state['corners'],fresh['payload'].vertices)));samples=max(1,math.ceil(float(abs(joints-now[sl]).max())/.025),math.ceil(abs(lift-float(now[3]))/.002))
            for f in np.linspace(0.,1.,samples+1):
                check=model.evaluate(now+(command-now)*f,bp,br)
                if not check['clear']:policy.event('apple_short_drop_actual_chord_rejected',step=index,check=check);return False
            public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
            def measured():
                after,ab,ar,current,actual,_,_,_=capture(policy,obj,target);point,qq=policy.tools['get_current_eef_pose'](arm=arm);check=CoupledHeldWorld(kin,arm,1-arm,current,after,ab,ar,np.vstack((actual['corners'],current['payload'].vertices))).evaluate(after,ab,ar)
                return dict(position_error_m=float(np.linalg.norm(np.asarray(point)-row['point'])),orientation_error_deg=math.degrees((row['orientation'].inv()*Rotation.from_quat(qq)).magnitude()),full_arm_joint_error_rad=float(abs(after[4:16]-command[4:16]).max()),lift_error_m=abs(float(after[3]-lift)),body_drift_m=float(np.linalg.norm(ab-base)),body_angle_deg=math.degrees((rotation.inv()*ar).magnitude()),actor_root_error_m=float(np.linalg.norm(actual['root']-row['root'])),actor_rotation_from_start_deg=math.degrees((body.inv()*Rotation.from_quat(tc.to_xyzw(actual['quaternion_wxyz']))).magnitude()),contact=bool(policy.payload_contact(obj)),full_geometry=check)
            def okay(a):return bool(a['contact']and a['full_geometry']['clear']and a['position_error_m']<=.005 and a['orientation_error_deg']<=5. and a['full_arm_joint_error_rad']<=.035 and a['lift_error_m']<=.005 and a['body_drift_m']<=.012 and a['body_angle_deg']<=1. and a['actor_root_error_m']<=.005 and a['actor_rotation_from_start_deg']<=5.)
            actual=measured();extra=0
            if actual['contact']and actual['full_geometry']['clear']and not okay(actual):policy.backend._settle_robot(12);extra=12;actual=measured()
            policy.event('apple_short_drop_actual_step',step=index,public_joint_reached=bool(public),original_ik=ik,additional_normal_hold_steps=extra,actual=actual)
            if not okay(actual):return False
        fresh=inspect(policy,obj,target);ready=bool(fresh['physical_release_preflight_clear']and fresh['maximum_actual_mesh_gravity_drop_m']<=.035);policy.event('apple_short_drop_fresh_9ray_endpoint',ready=ready,preflight=fresh,maximum_actual_drop_m=.035);return ready
    except(RuntimeError,ValueError)as error:policy.event('apple_short_drop_rejected',error=str(error));return False
