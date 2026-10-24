"""Screen a held-door approach and, if necessary, repark the carrying arm."""
import math
import numpy as np
import trimesh
import yaml
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES,resolve_lift2_urdf


class WorldClearance:
    def __init__(self,kin,full,carrier,origin,rotation,surfaces):
        self.kin=kin;self.carrier=carrier;self.origin=np.asarray(origin);self.rotation=rotation
        self.surfaces=surfaces
        self.reference_tcp=kin.forward(carrier,np.asarray(full)[4+6*carrier:10+6*carrier],float(full[3]))
        self.spheres=yaml.safe_load((resolve_lift2_urdf().parents[1]/'curobo/robot.yaml').read_text())['robot_cfg']['kinematics']['collision_spheres']

    def gaps(self,full,origin,rotation):
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link,items in self.spheres.items():
            if not link.startswith(('left_','right_')):continue
            matrix=self.kin.link_transform(link,cfg)
            for item in items:
                points.append(origin+rotation.apply(matrix[:3,:3]@np.asarray(item['center'])+matrix[:3,3]));radii.append(item['radius']);names.append(link)
        points=np.asarray(points);radii=np.asarray(radii);prefix='left_'if self.carrier==0 else'right_'
        carrier=np.array([name.startswith(prefix)for name in names]);holder=~carrier;out={}
        for name in ('door','cabinet'):
            _,distance,_=trimesh.proximity.closest_point(self.surfaces[name],points[carrier]);gaps=distance-radii[carrier]
            if not np.isfinite(gaps).all():raise RuntimeError('Nonfinite carrier-world geometry query')
            i=int(gaps.argmin());out['carrier_to_'+name]=dict(gap_m=float(gaps[i]),link=np.asarray(names)[carrier][i])
        current=self.kin.forward(self.carrier,np.asarray(full)[4+6*self.carrier:10+6*self.carrier],float(full[3]))
        delta=current@np.linalg.inv(self.reference_tcp)
        local=rotation.inv().apply(points[holder]-origin)
        original_local=(local-delta[:3,3])@delta[:3,:3]
        original=self.origin+self.rotation.apply(original_local)
        _,distance,_=trimesh.proximity.closest_point(self.surfaces['payload'],original);gaps=distance-radii[holder]
        if not np.isfinite(gaps).all():raise RuntimeError('Nonfinite holder-payload geometry query')
        i=int(gaps.argmin());out['holder_to_payload']=dict(gap_m=float(gaps[i]),link=np.asarray(names)[holder][i])
        return out


def merge_minimum(total,value):
    for name,row in value.items():total[name]=min(total.get(name,float('inf')),row['gap_m'])


def clear_segment(world,start,end,origin,rotation,margin=.015):
    count=max(1,math.ceil(float(abs(end[4:16]-start[4:16]).max())/.04));minimum={}
    for fraction in np.linspace(0.,1.,count+1):
        value=world.gaps(start+(end-start)*fraction,origin,rotation);merge_minimum(minimum,value)
        if any(row['gap_m']<margin for row in value.values()):return False,minimum
    return True,minimum


def park_plan(kin,world,full,carrier,origin,rotation,tcp,orientation,offset):
    previous=full.copy();rows=[];count=max(1,math.ceil(float(np.linalg.norm(offset))/.015))
    for fraction in np.linspace(1/count,1.,count):
        matrix=np.eye(4);matrix[:3,3]=rotation.inv().apply(tcp-origin)+offset*fraction
        matrix[:3,:3]=(rotation.inv()*orientation).as_matrix()
        arm=slice(4+6*carrier,10+6*carrier)
        solution=kin.solve(carrier,matrix,previous[arm],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
        if float(abs(solution-previous[arm]).max())>.20:raise RuntimeError('Carrier repark branch step>.20rad')
        lower,upper=kin._limits[carrier]
        if min(float((solution-lower).min()),float((upper-solution).min()))<.060:
            raise RuntimeError('Carrier repark hardware limit reserve<.060rad')
        command=full.copy();command[arm]=solution
        clear,minimum=clear_segment(world,previous,command,origin,rotation)
        if not clear:raise RuntimeError('Carrier repark sampled world proxy clearance<15mm')
        rows.append(dict(command=command,point=tcp+rotation.apply(offset*fraction),clearance=minimum));previous=command
    return rows


def screen(policy,world,full,proposal,origin,rotation,yaw,payload_corners,receiver_lower):
    previous=full.copy();minimum={}
    for index,row in enumerate(proposal['rows']):
        future=row['base_world'];future_rotation=Rotation.from_euler('z',row['relative_yaw_rad'])*rotation
        if not policy([*future[:2],yaw+row['relative_yaw_rad']]):return False,dict(reason='original body map',row=index)
        # Original payload-height planning condition remains mandatory.
        moved=Rotation.from_euler('z',row['relative_yaw_rad']).apply(payload_corners-origin)+future
        if float(moved[:,2].min())<receiver_lower+.010:return False,dict(reason='original payload floor reserve',row=index)
        value=world.gaps(previous,future,future_rotation);merge_minimum(minimum,value)
        if any(v['gap_m']<.015 for v in value.values()):return False,dict(reason='body-first proxy clearance',row=index,minimum=minimum)
        command=full.copy();holder=1-world.carrier;command[4+6*holder:10+6*holder]=row['holder_joints']
        clear,value=clear_segment(world,previous,command,future,future_rotation);merge_minimum(minimum,{k:dict(gap_m=v)for k,v in value.items()})
        if not clear:return False,dict(reason='holder correction proxy clearance',row=index,minimum=minimum)
        previous=command
    return True,dict(minimum=minimum,waypoints=len(proposal['rows']),joint_sampling_max_step_rad=.04,planning_proxy_margin_m=.015)


def surfaces(policy,obj):
    from live_geometry import live_triangles
    result={}
    for name,key in (('door','door'),('cabinet','cabinet'),('payload',obj)):
        path=(policy.task.MOVABLE|policy.task.TARGETS)[key];_,triangles=live_triangles(path,policy.geometry(key))
        triangles=np.asarray(triangles).reshape(-1,3,3)
        if not len(triangles):raise RuntimeError('Missing original live triangle geometry: '+key)
        result[name]=trimesh.Trimesh(vertices=triangles.reshape(-1,3),faces=np.arange(triangles.size//3).reshape(-1,3),process=False)
    return result


def actual_clear(policy,obj,carrier,kin):
    import tools_common as tc
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    origin,bq,_=policy.backend.get_base_pose_world();origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(bq))
    world=WorldClearance(kin,full,carrier,origin,rotation,surfaces(policy,obj));gaps=world.gaps(full,origin,rotation)
    diagnostic=policy.backend.get_gripper_diagnostic_snapshot(carrier);names=diagnostic['contact_object_names'];index=names.index('door')
    finger_forces=[row[index]for row in diagnostic['force_norms_by_finger_and_object']]
    clear=bool(all(row['gap_m']>=.005 for row in gaps.values())and max(finger_forces)<=.1)
    if not clear:policy.event('near_carrier_actual_clearance_rejected',gaps=gaps,actual_carrier_finger_door_forces_N=finger_forces,minimum_actual_model_reserve_m=.005)
    return clear


def choose(policy,name,obj,holder,carrier,hand,hand_rotation,kin,strict_retry=False):
    from door_near_yaw_path import plan
    import tools_common as tc
    origin,bq,yaw=policy.backend.get_base_pose_world();origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(bq))
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);lift=float(full[3]);receiver=policy.geometry('cabinet');payload=policy.geometry(obj)
    world=WorldClearance(kin,full,carrier,origin,rotation,surfaces(policy,obj));tcp,q=policy.tools['get_current_eef_pose'](arm=carrier);tcp=np.asarray(tcp);orientation=Rotation.from_quat(q)
    attempts=[];selected=None;sign=1. if carrier==0 else-1.
    offsets=((0.,0.,0.),(0.,sign*.04,0.),(0.,sign*.04,.02),(0.,sign*.04,.04),(-.04,sign*.04,.02),(-.04,sign*.04,.04),(-.04,0.,0.),(-.04,sign*.04,0.),(0.,sign*.08,0.),(-.08,0.,0.),(-.08,sign*.04,0.),(-.08,sign*.08,0.),(-.12,sign*.04,0.),(-.12,sign*.08,0.))
    if strict_retry:
        offsets=((0.,0.,.08),(0.,0.,.06),(0.,0.,.10),(0.,0.,.04),(-.04,0.,.04),(-.08,0.,.04),(0.,.02,0.),(0.,-.02,0.))+offsets
        policy.event('near_carrier_world_strict_retry_snapshot',stage=name,actual_base_world=origin,actual_base_quaternion_xyzw=rotation.as_quat(),actual_full_joints=full,original_cached_holder_point=hand,original_cached_holder_quaternion_xyzw=hand_rotation.as_quat(),actual_original_receiver=receiver,actual_original_payload=payload,actual_holder_gripper=policy.backend.get_gripper_diagnostic_snapshot(holder),actual_carrier_gripper=policy.backend.get_gripper_diagnostic_snapshot(carrier),scope='Read-only fresh runtime inputs for strict fallback preflight, no extra physics or geometry/predicate/controller edit.')
    free=lambda pose:policy.backend.navigation_pose_is_free(pose,footprint_scope='body')
    for offset in offsets:
        try:park=[]if np.linalg.norm(offset)==0 else park_plan(kin,world,full,carrier,origin,rotation,tcp,orientation,np.asarray(offset))
        except RuntimeError as error:attempts.append(dict(offset=offset,error=str(error)));continue
        future=park[-1]['command']if park else full
        for degrees in (0.,-15.,15.,-30.,30.,-45.,45.,-60.,60.,-90.,90.,-120.,120.):
            try:proposal=plan(kin,future,holder,origin,rotation,hand,hand_rotation,receiver['corners'],tc.to_xyzw(receiver['quaternion_wxyz']),math.radians(degrees),planning_distance=.575,angle_step_degrees=.5,translation_step_m=.003)
            except RuntimeError:continue
            clear,audit=screen(free,world,future,proposal,origin,rotation,yaw,payload['corners'],float(receiver['corners'][:,2].min()))
            if not clear:attempts.append(dict(offset=offset,degrees=degrees,rejection=audit));continue
            selected=dict(offset=offset,park=park,proposal=proposal,audit=audit);break
        if selected:break
    if selected is None:
        policy.event('near_carrier_world_whole_path_unavailable',stage=name,attempts=attempts,strict_weighted_retry=strict_retry)
        if not strict_retry:
            from held_path_weighted_continuity_ik import WeightedContinuityKinematics
            policy.event('near_carrier_world_strict_weighted_retry',stage=name,reason='All original preflight families failed before any repark motion; try additional bounded IK solutions and ordinary carrier parks under identical model/world/body/hardware limits.')
            return choose(policy,name,obj,holder,carrier,hand,hand_rotation,WeightedContinuityKinematics(),strict_retry=True)
        return None
    policy.event('near_carrier_world_complete_preflight',stage=name,carrier_offset_body_m=selected['offset'],repark_points=len(selected['park']),near_path=selected['audit'],rejected_paths=attempts,
        scope='Original15mm carrier spheres to live original door/cabinet and holder spheres to rigid-bound actual payload triangles; <=.04rad joint sampling, original body map,2mm/3degree carrier/3mm/3degree holder/fixed lift. Discrete modeled body-first/correction states, no full payload-world cooked collision or grip proof.')
    for index,row in enumerate(selected['park']):
        if not policy.payload_contact(obj)or not policy.contact_on(holder,'door',require_closed=True)or not policy.receiver_live_open(name):return None
        reached=policy.tools['move_to_joint_positions'](row['command'],max_steps=100,settle_steps=8)
        actual,aq=policy.tools['get_current_eef_pose'](arm=carrier);held,hq=policy.tools['get_current_eef_pose'](arm=holder);actual_full=np.asarray(policy.tools['get_current_joint_positions']())
        error=float(np.linalg.norm(np.asarray(actual)-row['point']));angle=math.degrees((orientation.inv()*Rotation.from_quat(aq)).magnitude());holder_error=float(np.linalg.norm(np.asarray(held)-hand));holder_angle=math.degrees((hand_rotation.inv()*Rotation.from_quat(hq)).magnitude())
        contact=bool(policy.payload_contact(obj)and policy.contact_on(holder,'door',require_closed=True)and policy.receiver_live_open(name))
        policy.event('near_carrier_repark_actual_step',stage=name,step=index,public_tool_reached=reached,actual_carrier_tcp_error_m=error,actual_carrier_orientation_error_deg=angle,actual_holder_global_error_m=holder_error,actual_holder_orientation_error_deg=holder_angle,actual_lift_error_m=abs(float(actual_full[3]-lift)),original_payload_door_open_contact=contact)
        if not contact or error>.010 or angle>5. or holder_error>.010 or holder_angle>5. or abs(float(actual_full[3]-lift))>.005:return None
    # Measured post-repark binding and body pose are fresh inputs to a complete
    # second preflight. Saved hypothetical joints are never used after drift.
    origin,bq,yaw=policy.backend.get_base_pose_world();origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(bq));full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);full[3]=lift
    receiver=policy.geometry('cabinet');payload=policy.geometry(obj);world=WorldClearance(kin,full,carrier,origin,rotation,surfaces(policy,obj))
    lower,upper=kin._limits[carrier];actual_margin=min(float((full[4+6*carrier:10+6*carrier]-lower).min()),float((upper-full[4+6*carrier:10+6*carrier]).min()))
    if actual_margin<.040:
        policy.event('near_carrier_after_park_joint_reserve_rejected',actual_limit_margin_rad=actual_margin,required_actual_margin_rad=.040);return None
    degrees=math.degrees(selected['proposal']['delta_yaw_rad'])
    try:proposal=plan(kin,full,holder,origin,rotation,hand,hand_rotation,receiver['corners'],tc.to_xyzw(receiver['quaternion_wxyz']),math.radians(degrees),planning_distance=.575,angle_step_degrees=.5,translation_step_m=.003)
    except RuntimeError as error:policy.event('near_carrier_after_park_rejected',error=str(error));return None
    clear,audit=screen(free,world,full,proposal,origin,rotation,yaw,payload['corners'],float(receiver['corners'][:,2].min()))
    policy.event('near_carrier_after_park_rechecked',clear=clear,audit=audit)
    if not clear:return None
    return dict(selected=proposal,full=full,origin=origin,rotation=rotation,yaw=yaw,kin=kin)
