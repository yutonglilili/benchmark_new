"""Normal-tool placement near measured drawer support, with a held payload.

This is a candidate controller. Geometry/IK preflight does not prove full-arm
collision clearance; actual TCP, named contact and support are checked again.
"""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from live_geometry import live_triangles
import tools_common as tc


def segment(kin,arm,full,start,end,orientation,lift):
    previous=np.asarray(full)[4+6*arm:10+6*arm].copy()
    count=max(1,math.ceil(float(np.linalg.norm(end-start))/.015));rows=[]
    for fraction in np.linspace(1/count,1.,count):
        point=start+(end-start)*fraction
        target=np.eye(4);target[:3,3]=point;target[:3,:3]=orientation.as_matrix()
        solution=kin.solve(arm,target,previous,lift,
            position_tolerance=.004,orientation_tolerance_degrees=3.)
        change=float(np.max(np.abs(solution-previous)))
        if change>.35:raise RuntimeError('Supported descent arm branch change exceeds0.35rad')
        command=np.asarray(full).copy();command[3]=lift;command[4+6*arm:10+6*arm]=solution
        rows.append(dict(command=command,point=point,max_joint_step_rad=change))
        previous=solution
    return rows


def support(query,xy,half,lower,rim,ignored):
    """First non-payload/non-robot collision at all9opening rays must be floor."""
    heights=[];hits=[]
    for dx in(-half[0],0.,half[0]):
        for dy in(-half[1],0.,half[1]):
            origin=np.array([xy[0]+dx,xy[1]+dy,rim+.08]);found=[]
            def callback(value):
                paths=(str(value.collision),str(value.rigid_body))
                if any(path==prefix or path.startswith(prefix+'/')for path in paths for prefix in ignored):return True
                distance=float(value.distance)
                found.append((distance,float(origin[2]-distance),float(value.normal[2]),paths[0]))
                return True
            query.raycast_all(tuple(origin),(0.,0.,-1.),float(rim-lower+.15),callback,True)
            if not found:return None,dict(reason='missing_floor',offset=[dx,dy])
            first=min(found,key=lambda h:h[0]);hits.append(first)
            if not(lower-.015<=first[1]<rim-.035 and abs(first[2])>=.8):
                return None,dict(reason='blocked_or_sloping_opening',offset=[dx,dy],hit=first)
            heights.append(first[1])
    if max(heights)-min(heights)>.008:return None,dict(reason='uneven_floor',heights=heights)
    return float(max(heights)),dict(heights=heights,raw_normals_z=[h[2]for h in hits],colliders=[h[3]for h in hits],two_sided_planning_ray=True)


def snapshot(policy,obj):
    arm=policy.held[obj]['arm'];live=policy.geometry(obj)
    origin,base_q,yaw=policy.backend.get_base_pose_world()
    origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(base_q))
    tcp,q=policy.tools['get_current_eef_pose'](arm=arm);tcp=np.asarray(tcp)
    body,triangles=live_triangles(policy.task.MOVABLE[obj],live)
    points=triangles.reshape(-1,3)
    return dict(arm=arm,live=live,origin=origin,rotation=rotation,yaw=yaw,
        full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float),
        tcp=tcp,quaternion=q,local=rotation.inv().apply(tcp-origin),
        orientation=rotation.inv()*Rotation.from_quat(q),
        offset=rotation.inv().apply(live['position']-tcp),body=body,points=points,
        bottom_offset=float(live['position'][2]-points[:,2].min()))


def candidate_plan(kin,state,pose,upper,lower):
    rotation=Rotation.from_euler('z',pose[2]);origin=np.r_[pose[:2],state['origin'][2]]
    current=origin+rotation.apply(state['local']+state['offset'])
    full=state['full'].copy();initial_lift=float(full[3])
    lift1=float(np.clip(initial_lift+upper[2]-current[2],0.,.46))
    start1=state['local']+np.array([0.,0.,lift1-initial_lift])
    end1=rotation.inv().apply(upper-origin)-state['offset']
    rows1=segment(kin,state['arm'],full,start1,end1,state['orientation'],lift1)
    full=rows1[-1]['command'].copy()
    lift2=float(np.clip(lift1+lower[2]-upper[2],0.,.46))
    start2=end1+np.array([0.,0.,lift2-lift1])
    end2=rotation.inv().apply(lower-origin)-state['offset']
    rows2=segment(kin,state['arm'],full,start2,end2,state['orientation'],lift2)
    return dict(phases=[dict(lift=lift1,lift_start=initial_lift,start=state['local'],rows=rows1),
        dict(lift=lift2,lift_start=lift1,start=end1,rows=rows2)],
        rotation=rotation,origin=origin,orientation=state['orientation'])


def check_actual(policy,obj,point,orientation,lift,label,**details):
    arm=policy.held[obj]['arm'];actual,q=policy.tools['get_current_eef_pose'](arm=arm)
    distance=float(np.linalg.norm(np.asarray(actual)-point))
    angle=math.degrees((orientation.inv()*Rotation.from_quat(q)).magnitude())
    actual_lift=float(policy.tools['get_current_joint_positions']()[3]);contact=policy.payload_contact(obj)
    policy.event(label,object=obj,actual_tcp_error_m=distance,actual_orientation_error_deg=angle,
        actual_lift_m=actual_lift,commanded_lift_m=lift,payload_contact_after=contact,**details)
    return bool(contact and distance<=.010 and angle<=5. and abs(actual_lift-lift)<=.010)


def execute(policy,obj,plan):
    desired_orientation=plan['rotation']*plan['orientation']
    for phase_index,phase in enumerate(plan['phases']):
        old=phase['lift_start'];lift=phase['lift'];count=max(1,math.ceil(abs(lift-old)/.025))
        for fraction in (np.linspace(1/count,1.,count)if abs(lift-old)>.001 else []):
            if not policy.payload_contact(obj):return False
            height=old+(lift-old)*fraction
            reached=bool(policy.tools['move_lift'](height,max_steps=160))
            point=plan['origin']+plan['rotation'].apply(phase['start']+[0.,0.,height-old])
            if not check_actual(policy,obj,point,desired_orientation,height,'supported_release_lift_step',
                    phase=phase_index,public_tool_reached=reached):return False
        for index,row in enumerate(phase['rows']):
            if not policy.payload_contact(obj):return False
            # Refresh inactive joints and fingers; move only the preflighted arm.
            command=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float).copy()
            arm=policy.held[obj]['arm'];command[3]=lift
            command[4+6*arm:10+6*arm]=row['command'][4+6*arm:10+6*arm]
            reached=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
            point=plan['origin']+plan['rotation'].apply(row['point'])
            if not check_actual(policy,obj,point,desired_orientation,lift,'supported_release_arm_step',
                    phase=phase_index,step=index,public_tool_reached=reached,
                    preflight_max_joint_step_rad=row['max_joint_step_rad']):return False
    return True


def descend(policy,obj,target,desired):
    """Called after original above-rim placement, before any gripper opening."""
    from omni.physx import get_physx_scene_query_interface
    if not policy.payload_contact(obj):return False
    receiver=policy.geometry(target);lo=receiver['corners'].min(0);hi=receiver['corners'].max(0)
    kin=FastPlanningKinematics();query=get_physx_scene_query_interface();state=snapshot(policy,obj)
    arm=state['arm'];selected={};used=set();failures=[]
    # Search uses current seed geometry; these are not stored seed-specific poses.
    candidates=[np.asarray(desired)[:2],receiver['position'][:2],
        receiver['position'][:2]+np.array([0.,.20*(hi[1]-lo[1])])]
    for xy in candidates:
        state=snapshot(policy,obj)
        envelope=np.asarray([[x,y,z]for x in(-.077,.013)for y in(-.082,.082)for z in(-.031,.031)])
        relative=np.vstack((state['points']-state['live']['position'],
            state['live']['corners']-state['live']['position'],
            Rotation.from_quat(state['quaternion']).apply(envelope)+state['tcp']-state['live']['position']))
        # Recompute below at each proposed yaw: a body turn rotates the open hand.
        local_relative=state['rotation'].inv().apply(relative)
        def preflight(pose):
            key=tuple(round(float(x),4)for x in pose)
            if key in used:return False
            rotation=Rotation.from_euler('z',pose[2])
            half=np.max(np.abs(rotation.apply(local_relative)),axis=0)[:2]+.010
            if np.any(xy-half<lo[:2]+.005)or np.any(xy+half>hi[:2]-.005):return False
            floor,audit=support(query,xy,half,float(lo[2]),float(hi[2]),
                (state['body'],'/World/envs/env_0/Robot','/World/envs/env_0/robot'))
            if floor is None:
                if len(failures)<8:failures.append(audit)
                return False
            upper=np.r_[xy,float(desired[2])]
            lower=np.r_[xy,floor+state['bottom_offset']+.001]
            try:plan=candidate_plan(kin,state,pose,upper,lower)
            except RuntimeError as error:
                if len(failures)<8:failures.append(dict(reason='model_path',error=str(error)))
                return False
            selected.update(pose=np.asarray(pose),floor=floor,upper=upper,lower=lower,half=half,plan=plan,audit=audit)
            return True
        pose=[*state['origin'][:2],state['yaw']]
        at_current=preflight(pose)
        if not at_current:
            if not policy.navigate(target,shoulder_arm=arm,dock_point=xy,
                    dock_distances=(.48,.40,.56,.64,.72),pose_filter=preflight):continue
            if not policy.payload_contact(obj):return False
            pose=selected['pose']
            if not policy.refine_body_dock(pose):return False
            if not policy.payload_contact(obj):return False
            state=snapshot(policy,obj)
            # Actual navigation can differ from its hypothetical dock. Recheck all
            # rays and both complete arm segments before lowering the carriage.
            relative=np.vstack((state['points']-state['live']['position'],
                state['live']['corners']-state['live']['position'],
                Rotation.from_quat(state['quaternion']).apply(envelope)+state['tcp']-state['live']['position']))
            local_relative=state['rotation'].inv().apply(relative)
            pose=[*state['origin'][:2],state['yaw']]
            if not preflight(pose):
                used.add(tuple(round(float(x),4)for x in pose))
                policy.event('supported_release_actual_dock_rejected',object=obj,failures=failures)
                continue
        policy.event('supported_release_complete_preflight',object=obj,target=target,
            actual_support_z=selected['floor'],upper_center=selected['upper'],lower_center=selected['lower'],
            actual_body_xyyaw=pose,phase_waypoints=[len(x['rows'])for x in selected['plan']['phases']],
            model_position_tolerance_m=.004,model_orientation_tolerance_deg=3.,
            original_collisions_enabled=True,full_arm_collision_preflight=False,
            floor_query=selected['audit'])
        if not execute(policy,obj,selected['plan']):return False
        policy.backend._settle_robot(12)
        after=snapshot(policy,obj);bottom=float(after['points'][:,2].min())
        gap=bottom-selected['floor'];xy_error=float(np.linalg.norm(after['live']['position'][:2]-xy))
        retained=policy.payload_contact(obj)
        valid=bool(retained and -.005<=gap<=.008 and xy_error<=.012)
        policy.event('drawer_supported_release_ready',object=obj,target=target,actual_mesh_bottom_z=bottom,
            actual_support_z=selected['floor'],actual_mesh_support_gap_m=gap,
            actual_center_xy_error_m=xy_error,payload_contact_after=retained,
            release_allowed=valid,original_native_predicate_unchanged=True)
        return valid
    policy.event('supported_release_no_complete_path',object=obj,target=target,failures=failures)
    return False
