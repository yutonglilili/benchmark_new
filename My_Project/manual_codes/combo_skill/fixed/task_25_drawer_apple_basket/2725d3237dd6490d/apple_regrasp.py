"""A real side regrasp between two apple placements; native verdicts stay intact."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
import tools_common as tc
import oracle_motions

# Facet normals of the authored162-vertex apple collision proxy. These are
# body-local asset geometry, not per-seed poses or altered collision shapes.
REST_NORMALS_BODY=(
    (.9831382526195244,.18286381882764083,0.),
    (-.9831382526195244,.18286381882764083,0.),
    (-.9831382526195244,-.18286381882764083,0.),
    (.9802970714903693,.09803624390203541,-.1714833709401195),
    (.9802970714903693,-.09803624390203547,-.17148337094011945),
    (-.1370315800354668,.9828130055680022,.12369697716344524),
    (.13703158003546678,.982813005568002,.12369697716344535),
)


def rest_orientation(body,normal):
    direction=body.apply(np.asarray(normal,dtype=float))
    direction/=np.linalg.norm(direction)
    turn=Rotation.align_vectors([[0.,0.,-1.]],[direction])[0]
    return turn*body


def side_frame(body,normal=REST_NORMALS_BODY[5],downward_tilt_degrees=None):
    direction=body.apply(np.asarray(normal,dtype=float));direction/=np.linalg.norm(direction)
    approach=direction.copy()
    if downward_tilt_degrees is not None:
        # Enter above the basket rim instead of approaching the fruit's
        # lower side from below. The resting turn still leaves the palm up.
        bearing=math.atan2(direction[1],direction[0])
        elevation=min(math.asin(float(np.clip(direction[2],-1.,1.))),
                      -math.radians(downward_tilt_degrees))
        approach=np.array([math.cos(elevation)*math.cos(bearing),
                           math.cos(elevation)*math.sin(bearing),math.sin(elevation)])
        if approach@direction<.5:return None
    jaw=np.cross([0.,0.,1.],approach)
    length=float(np.linalg.norm(jaw))
    if length<.2:return None
    jaw/=length
    return Rotation.from_matrix(np.column_stack((approach,jaw,np.cross(approach,jaw))))


def upper_side_center(points,center):
    """Stay inside the apple, with more room above the receiving plate rim."""
    points=np.asarray(points);result=np.asarray(center,dtype=float).copy()
    height=float(np.ptp(points[:,2]))
    upper=min(float(points[:,2].max())-.015,result[2]+min(.012,.2*height))
    result[2]=max(result[2],upper)
    return result


def plan_at_dock(kin,goal,base_z,center,root,body,hand,top,normal=REST_NORMALS_BODY[5],arm=0):
    rb=Rotation.from_euler('z',goal[2]);origin=np.r_[goal[:2],base_z]
    approach=hand.apply([1.,0.,0.]);far=center-.18*approach
    staging=far.copy();staging[2]=max(staging[2],top+.05)
    pre=center-.10*approach
    desired=rest_orientation(body,normal)
    delta=desired*body.inv()
    for lift in (.15,.10,.05,.20,0.):
        previous=np.asarray(LIFT2_NAVIGATION_ARM_HOME).copy()
        try:
            for point in (staging,far,pre,center):
                target=np.eye(4);target[:3,3]=rb.inv().apply(point-origin)
                target[:3,:3]=(rb.inv()*hand).as_matrix()
                previous=kin.solve(arm,target,previous,lift,
                    position_tolerance=.002,orientation_tolerance_degrees=3.)
        except RuntimeError:continue
        pickup_solution=previous.copy()
        outward=-np.r_[approach[:2],0.];outward/=np.linalg.norm(outward)
        for retreat in (.08,0.,.12):
            previous=pickup_solution.copy();shift=retreat*outward
            try:
                # A nominal public10cm lift followed by a short closed-hand
                # retraction makes room to turn without a fully extended arm.
                for fraction in np.linspace(0.,1.,max(2,math.ceil(retreat/.02)+1)):
                    target=np.eye(4);target[:3,3]=rb.inv().apply(center+[0.,0.,.10]+shift*fraction-origin)
                    target[:3,:3]=(rb.inv()*hand).as_matrix()
                    previous=kin.solve(arm,target,previous,lift+.10,
                        position_tolerance=.002,orientation_tolerance_degrees=3.)
                pivot=np.asarray(root)+[0.,0.,.10]+shift
                for fraction in np.linspace(0.,1.,max(2,math.ceil(delta.magnitude()/math.radians(8.))+1))[1:]:
                    turn=Rotation.from_rotvec(delta.as_rotvec()*fraction)
                    point=pivot+turn.apply(center-np.asarray(root))
                    target=np.eye(4);target[:3,3]=rb.inv().apply(point-origin)
                    target[:3,:3]=(rb.inv()*turn*hand).as_matrix()
                    solution=kin.solve(arm,target,previous,lift+.10,
                        position_tolerance=.002,orientation_tolerance_degrees=3.)
                    if np.max(np.abs(solution-previous))>.35:raise RuntimeError('Rest turn branch jump>.35rad')
                    previous=solution
            except RuntimeError:continue
            return dict(lift=lift,goal=list(goal),pregrasp=pre,grasp=center.copy(),
                        quaternion_xyzw=hand.as_quat(),rest_normal_body=np.asarray(normal),
                        pre_turn_shift_world=shift,nominal_turn_checked=True)
    return None


def regrasp(policy):
    obj='apple';arm=0
    if policy.held or any(policy.contact_on(a,obj) for a in (0,1)):return False
    policy.prepare()
    place=next(n for n,s in policy.task.STAGES.items()if s['kind']=='place'and s['object']==obj)
    # Another recovery iteration may have closed the source drawer and
    # installed its aliases. Bind apple geometry afresh before every attempt.
    policy.motion_policy(1,{obj:policy.task.MOVABLE[obj]},dict(policy.task.TARGETS),place)
    live=policy.geometry(obj)
    _,q=policy.world.get_pose(obj,env_id=0)
    body=Rotation.from_quat(tc.to_xyzw(np.asarray(q.detach().cpu())))
    points=tc.geometry_of(obj)['points']
    center,_,_,_=policy.mesh_box_grasp_frame(points)
    original_center=np.asarray(center).copy();center=upper_side_center(points,center)
    policy.event('apple_side_regrasp_contact_height',mesh_equator_center=original_center,
        chosen_grasp=center,actual_mesh_bottom_z=float(points[:,2].min()),
        actual_mesh_top_z=float(points[:,2].max()),height_increase_m=float(center[2]-original_center[2]))
    base_z=float(policy.backend.get_base_pose_world()[0][2])
    kin=FastPlanningKinematics();chosen={}
    toward=center[:2]-np.asarray(policy.backend.get_base_pose_world()[0])[:2]
    toward/=max(float(np.linalg.norm(toward)),1e-9)
    # A matching broad support face leaves the palm above the fruit and
    # the jaw axis parallel to the plate after the normal retained turn.
    normals=sorted(REST_NORMALS_BODY[:3],key=lambda n:float(body.apply(n)[:2]@toward),reverse=True)
    normals+=sorted(REST_NORMALS_BODY[3:],key=lambda n:float(body.apply(n)[:2]@toward),reverse=True)
    selected=False
    for normal in normals:
        hand=side_frame(body,normal,downward_tilt_degrees=15.)
        if hand is None:continue
        approach=hand.apply([1.,0.,0.]);heading=math.atan2(approach[1],approach[0])
        for arm in (0,1):
            def acceptable(goal):
                for roll in (0.,math.pi):
                    variant=hand*Rotation.from_euler('x',roll)
                    plan=plan_at_dock(kin,goal,base_z,center,live['root'],body,variant,
                                      float(live['corners'][:,2].max()),normal=normal,arm=arm)
                    if plan is None:continue
                    chosen.clear();chosen.update(plan);chosen['jaw_roll_rad']=roll
                    chosen['arm']=arm
                    return True
                return False
            reached=policy.navigate(obj,dock_point=center,shoulder_arm=arm,approach_heading=heading,
                dock_distances=(.56,.60,.48,.40,.64),angle_offsets=(0.,.26,-.26,.52,-.52),pose_filter=acceptable)
            policy.event('apple_side_regrasp_access',rest_normal_body=normal,arm=arm,navigation_reached=bool(reached))
            if not reached:continue
            planned=chosen['goal'];policy.refine_body_dock(planned)
            base,_,yaw=policy.tools['get_robot_position']()
            if acceptable([float(base[0]),float(base[1]),float(yaw)]):
                selected=True;break
        if selected:break
    if not selected:return False
    if not policy.tools['move_lift'](chosen['lift']):return False
    policy.event('apple_side_regrasp_plan',**chosen,normal_public_tools_only=True)
    tools=dict(policy.tools)
    tools['move_hand']=lambda pose,arm=arm,**kw:policy.tools['move_hand'](pose,arm=arm,allow_lift=False)
    def measured(key):
        p,q=policy.world.get_pose(key,env_id=0)
        return np.asarray(p.detach().cpu()),np.asarray(q.detach().cpu())
    def finish(pre,grasp,key,selected_arm):
        before=policy.geometry(key)['root'].copy()
        if not policy.precise_open_hand_approach(grasp[0],grasp[1],selected_arm):
            return dict(success=False,failure_code='APPLE_SIDE_CONTACT_POSE_UNREACHED')
        policy.tools['close_gripper'](arm=selected_arm);policy.backend._settle_robot(6)
        contact=policy.contact_on(selected_arm,key,require_closed=True)
        lifted=bool(contact and policy.tools['lift_arm'](arm=selected_arm))
        policy.backend._settle_robot(6)
        rise=float(policy.geometry(key)['root'][2]-before[2])
        retained=policy.contact_on(selected_arm,key,require_closed=True)
        verified=bool(contact and retained and rise>.035)
        policy.event('apple_side_regrasp_physical_lift',actual_object_rise_m=rise,
                     contact_before=contact,contact_after=retained,public_lift_reached=lifted,
                     physical_hold_verified=verified)
        return dict(success=verified,object_retained=verified,verified_actual_lift_m=rise)
    result=oracle_motions.staged_cup_grasp((chosen['pregrasp'],chosen['quaternion_xyzw']),
        (chosen['grasp'],chosen['quaternion_xyzw']),obj,arm,tools,policy.geometry,measured,
        lambda point,q,selected:policy.precise_open_hand_pose(point,q,selected),policy.record,
        finish_grasp=finish,staging_extra_height=0.,
        staging_fallback=lambda pose,selected:policy.precise_open_hand_pose(pose[0],pose[1],selected))
    if not result.get('success') or not policy.contact_on(arm,obj,require_closed=True):
        policy.tools['open_gripper'](arm=arm)
        policy.event('apple_side_regrasp_result',result=result,physical_hold_verified=False)
        return False
    policy.held[obj]=dict(arm=arm,result=result,source_cleared=True,apple_rest_grasp=True,
                          apple_rest_normal_body=chosen['rest_normal_body'].copy(),
                          apple_pre_turn_shift_world=chosen['pre_turn_shift_world'].copy())
    policy.remember_carrier_orientation(obj)
    policy.event('apple_side_regrasp_result',result=result,physical_hold_verified=True)
    return True


def recover(policy,failures):
    if not getattr(policy,'_apple_regrasp_pending',False) or policy.held:return False
    place=next(n for n,s in policy.task.STAGES.items()if s['kind']=='place'and s['object']=='apple')
    if policy.done(place):policy._apple_regrasp_pending=False;return False
    attempts=getattr(policy,'_apple_regrasp_attempts',0)
    if attempts>=2:return False
    policy._apple_regrasp_attempts=attempts+1
    held=regrasp(policy)
    policy.event('apple_side_regrasp_attempt',attempt=attempts+1,physical_hold_verified=held)
    if held:
        failures[place]=0;policy._apple_regrasp_pending=False
    elif attempts+1>=2:
        policy._apple_regrasp_pending=False;failures[place]=2
    return True
