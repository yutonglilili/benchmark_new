"""Normal guarded lowering before the original32-step release, immutable goals."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
import tools_common as tc
from fast_planning_ik import FastPlanningKinematics
from guarded_fixed_body_cup_delivery import Scene,world,opening,inside_margin,physical_floor9
from carrier_surface_clearance import CarrierSurfacesClearance


def choose(kin,full,arm,holder,base,rotation,surfaces,live,receiver,reference,holder_target,floor_check):
    """Complete nominal lowered paths; a rejection leaves the old release usable."""
    sl=slice(4+6*arm,10+6*arm)
    floor=floor_check(np.asarray(live['corners']),surfaces['payload'].vertices)
    if not floor['clear']:raise RuntimeError('Original actual physical floor9 unavailable')
    bottom=float(surfaces['payload'].vertices[:,2].min())
    minimum_drop=bottom-max(hit['support_z']for hit in floor['original_PhysX_hits'])
    maximum=max(0.,min(.025,minimum_drop-.008))
    options=list(dict.fromkeys([maximum,*[x for x in (.020,.015,.010,.005)if x<=maximum]]))
    model=world(kin,arm,holder,surfaces,full,base,rotation,live['corners'],.005)
    actual_hand=model.hand(full,base,rotation)
    environment={name:surface for name,surface in surfaces.items()if name!='payload'}
    rejected=[]
    for down in options:
        if down<.002:continue
        try:
            previous=np.asarray(full).copy();rows=[]
            for index,fraction in enumerate(np.linspace(0.,1.,max(1,math.ceil(down/.005))+1)[1:]):
                point=np.asarray(reference['nominal_tcp_point'])-np.array([0.,0.,down*fraction])
                hand=Rotation.from_quat(reference['nominal_tcp_quaternion_xyzw'])
                target=np.eye(4);target[:3,3]=rotation.inv().apply(point-base);target[:3,:3]=(rotation.inv()*hand).as_matrix()
                q=kin.solve(arm,target,previous[sl],reference['lift'],position_tolerance=.0005,orientation_tolerance_degrees=.5)
                command=previous.copy();command[sl]=q;command[3]=reference['lift'];command[4+6*holder:10+6*holder]=holder_target
                jump=float(abs(command[4:16]-previous[4:16]).max())
                if jump>.20:raise RuntimeError('Original .20rad command bound')
                for amount in np.linspace(0.,1.,max(1,math.ceil(jump/.025),math.ceil(abs(float(command[3]-previous[3]))/.002))+1):
                    check=model.evaluate(previous+amount*(command-previous),base,rotation)
                    if not check['clear']:raise RuntimeError('Original fullworld/self5mm '+str(check))
                rows.append(dict(joints=q,point=point,quaternion=hand.as_quat(),original_path_row=index,
                                 expected_root=np.asarray(reference['nominal_actor_root'])-[0.,0.,down*fraction],
                                 expected_rotation_xyzw=reference['nominal_actor_rotation_xyzw']))
                previous=command
            exact=CarrierSurfacesClearance(kin,full,arm,base,rotation,environment).verify_full(rows)
            if not exact['clear']:raise RuntimeError('Original unbounded carrier15mm '+str(exact))
            delta=model.hand(previous,base,rotation)@np.linalg.inv(actual_hand)
            corners=np.asarray(live['corners'])@delta[:3,:3].T+delta[:3,3]
            vertices=surfaces['payload'].vertices@delta[:3,:3].T+delta[:3,3]
            if inside_margin(corners,receiver)<.005:raise RuntimeError('Original native5mm inside reserve')
            envelope=opening(model,previous,base,rotation,arm)
            if not envelope['clear']:raise RuntimeError('Original9 fingeropening5mm envelope')
            supported=floor_check(corners,vertices)
            if not supported['clear']:raise RuntimeError('Original prospective physical floor9')
            return dict(rows=rows,lowering_m=down,original_carrier15mm=exact,original_opening9=envelope,
                        original_physical_floor9=supported,rejected=rejected,initial_minimum_floor_drop_m=minimum_drop)
        except(RuntimeError,ValueError)as error:rejected.append(dict(lowering_m=down,error=str(error)))
    return dict(rows=[],lowering_m=0.,rejected=rejected,initial_minimum_floor_drop_m=minimum_drop)


def lower(policy,obj,target):
    from bounded_measured_cup_pose_feedback import correct
    held=policy.held[obj];anchor=held.get('guarded_entry_anchor');hold=policy.receiver_door_hold
    if anchor is None or 'nominal_actor_root'not in anchor:return False
    arm=held['arm'];holder=hold['arm'];sl=slice(4+6*arm,10+6*arm)
    opening_stage=next(n for n,s in policy.task.STAGES.items()if s['kind']=='open'and s['fixed']==target)
    retained=lambda:bool(policy.payload_contact(obj)and policy.contact_on(holder,hold['object'],require_closed=True)and policy.receiver_live_open(opening_stage))
    kin=FastPlanningKinematics();scene=Scene(policy,obj,target);reference=dict(anchor)
    monitor=policy._guarded_cup_contact_monitor
    def measure(row,command):
        full,base,rotation,surfaces,live,_=scene.capture(policy,obj,target)
        point,q=policy.tools['get_current_eef_pose'](arm=arm);hp,hq=policy.tools['get_current_eef_pose'](arm=holder)
        return dict(position_error_m=float(np.linalg.norm(np.asarray(point)-row['point'])),orientation_error_deg=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(q)).magnitude()),
                    actor_root_error_m=float(np.linalg.norm(np.asarray(live['root'])-row['expected_root'])),actor_rotation_error_deg=math.degrees((Rotation.from_quat(row['expected_rotation_xyzw']).inv()*Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))).magnitude()),
                    full_arm_joint_error_rad=float(abs(full[4:16]-command[4:16]).max()),lift_error_m=abs(float(full[3]-reference['lift'])),
                    body_drift_m=float(np.linalg.norm(base-reference['base'])),body_angle_deg=math.degrees((Rotation.from_quat(reference['base_quaternion_xyzw']).inv()*rotation).magnitude()),
                    holder_error_m=float(np.linalg.norm(np.asarray(hp)-reference['holder_point'])),holder_angle_deg=math.degrees((Rotation.from_quat(reference['holder_quaternion_xyzw']).inv()*Rotation.from_quat(hq)).magnitude()),
                    retained=retained(),full_geometry=world(kin,arm,holder,surfaces,full,base,rotation,live['corners'],.005).evaluate(full,base,rotation),original_fixture_contact=monitor.read())
    def safe(a):return bool(a['retained']and a['full_geometry']['clear']and a['full_arm_joint_error_rad']<=.035 and a['lift_error_m']<=.005 and a['body_drift_m']<=.012 and a['body_angle_deg']<=1. and a['holder_error_m']<=.010 and a['holder_angle_deg']<=5. and a['original_fixture_contact']['maximum_original_carrier_fixture_force_N']<=5.)
    def okay(a):return bool(safe(a)and a['position_error_m']<=.005 and a['orientation_error_deg']<=5. and a['actor_root_error_m']<=.005 and a['actor_rotation_error_deg']<=5.)
    try:
        full,base,rotation,surfaces,live,receiver=scene.capture(policy,obj,target)
        original_command=full.copy();original_command[3]=reference['lift'];original_command[sl]=reference['carrier_final_command'];original_command[4+6*holder:10+6*holder]=reference['holder_joint_target']
        original_row=dict(point=reference['nominal_tcp_point'],quaternion=reference['nominal_tcp_quaternion_xyzw'],expected_root=reference['nominal_actor_root'],expected_rotation_xyzw=reference['nominal_actor_rotation_xyzw'],original_path_row=-1)
        initial=measure(original_row,original_command)
        if safe(initial)and not okay(initial):
            initial=correct(policy,obj,target,arm,holder,kin,scene,original_row,original_command,reference['lift'],retained,lambda:measure(original_row,original_command),okay,safe,world)
        if not okay(initial):policy.event('supported_cup_lowering_original_reference_rejected',actual=initial,original_entry_reference_preserved=True);return False
        full,base,rotation,surfaces,live,receiver=scene.capture(policy,obj,target)
        plan=choose(kin,full,arm,holder,base,rotation,surfaces,live,receiver,reference,reference['holder_joint_target'],lambda corners,vertices:physical_floor9(policy,target,corners,vertices))
        policy.event('supported_cup_lowering_complete_preflight',lowering_m=plan['lowering_m'],rows=len(plan['rows']),original_entry_reference_preserved=True,details={k:v for k,v in plan.items()if k!='rows'})
        if not plan['rows']:return True
        for index,row in enumerate(plan['rows']):
            now,bp,br,fresh,g,_=scene.capture(policy,obj,target);command=now.copy();command[3]=reference['lift'];command[sl]=row['joints'];command[4+6*holder:10+6*holder]=reference['holder_joint_target']
            jump=float(abs(command[4:16]-now[4:16]).max())
            if jump>.20 or not retained():return False
            model=world(kin,arm,holder,fresh,now,bp,br,g['corners'],.005)
            for fraction in np.linspace(0.,1.,max(1,math.ceil(jump/.025),math.ceil(abs(float(command[3]-now[3]))/.002))+1):
                check=model.evaluate(now+fraction*(command-now),bp,br)
                if not check['clear']:policy.event('supported_cup_lowering_actual_chord_rejected',step=index,geometry=check);return False
            exact=CarrierSurfacesClearance(kin,now,arm,bp,br,{k:v for k,v in fresh.items()if k!='payload'}).verify_full([dict(joints=command[sl])])
            if not exact['clear']:policy.event('supported_cup_lowering_actual_carrier_rejected',step=index,geometry=exact);return False
            public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
            measured=lambda:measure(row,command)
            actual=measured();extra=0
            if safe(actual)and not okay(actual):policy.backend._settle_robot(12);extra=12;actual=measured()
            if safe(actual)and not okay(actual):actual=correct(policy,obj,target,arm,holder,kin,scene,row,command,reference['lift'],retained,measured,okay,safe,world)
            policy.event('supported_cup_lowering_actual_step',step=index,public_joint_reached=bool(public),additional_normal_hold_steps=extra,actual=actual)
            if not okay(actual):return False
        # New nominal goal is the explicit commanded lowering, never the actual
        # measured payload position. Keep the original entry reference as well.
        held['original_pre_lowering_nominal_reference']=reference
        anchor.update(nominal_tcp_point=np.asarray(plan['rows'][-1]['point']).copy(),nominal_actor_root=np.asarray(plan['rows'][-1]['expected_root']).copy(),carrier_final_command=command[sl].copy())
        policy.event('supported_cup_lowering_completed',lowering_m=plan['lowering_m'],original_public_gripper_macro_still_required=True,immutable_original_entry_reference=reference)
        return True
    except(RuntimeError,ValueError)as error:policy.event('supported_cup_lowering_rejected',error=str(error));return False
