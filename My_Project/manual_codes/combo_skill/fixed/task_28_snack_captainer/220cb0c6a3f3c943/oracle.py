"""Composed physical manipulation using the verified single-skill motion policy.

Simulator state supplies geometry only. Every motion uses the public tool API;
original task predicates, assets, frozen seeds and 600s episode limit are intact.
"""
import importlib
import math
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

import tools_common as tc
import oracle_motions


def install(backend, task_module, tools, record):
    import runner
    runner._POLICY = ComboPolicy(backend, task_module, tools, record)


class StageBackend:
    """Let a reused motion stop on its real milestone, rather than the full task.

This never changes backend.task_completed or the framework's final verdict.
"""
    def __init__(self, policy, milestone):
        self.policy, self.milestone = policy, milestone
    def __getattr__(self, name):
        return getattr(self.policy.backend, name)
    def task_completed(self):
        return (self.policy.motion_goal_done(self.milestone)
                if hasattr(self.policy,'motion_goal_done') else self.policy.done(self.milestone))


class ComboPolicy:
    def __init__(self, backend, task, tools, record):
        from robolab.core.world.world_state import get_world
        self.backend, self.task, self.tools, self.record = backend, task, dict(tools), record
        self.world = get_world(backend.env)
        self.held = {}
        self.actions = []

    def status(self):
        from robolab.tasks.combo_skill_tasks import common
        done, success = common.evaluate(self.backend.env, task_key=self.task.TASK_KEY,
            stages=self.task.STAGES, references=self.task.REFERENCES,
            score_stages=self.task.SCORED_STAGES)
        return {name:bool(value[0]) for name,value in done.items()}, bool(success[0])

    def done(self, name):
        return self.status()[0].get(name, False)

    def motion_goal_done(self, name):
        # A door-following motion may temporarily move the base beyond the
        # task's arrival radius. Stop on the original geometric predicate,
        # then release and redock to acquire the guarded milestone normally.
        from robolab.tasks.combo_skill_tasks import evaluation as ev
        spec=self.task.STAGES[name]
        if spec['kind'] not in ('open','close'): return self.done(name)
        args=(self.world,spec['object'],spec['fixed'],self.task.REFERENCES[spec['object']])
        threshold=spec.get('threshold')
        if (spec['kind']=='open' and getattr(self.task,'TASK_KEY',None) in
                ('Task_29_potato_plate_microwave','Task_33_table_drink_snack_door')
                and self.task.REFERENCES[spec['object']]['revolute']):
            # Leave time to acquire the original60deg/near milestone after
            # the hinge-following base motion. These joints have>=90deg travel.
            threshold=max(float(threshold),75.)
        if (spec['kind']=='open' and not self.task.REFERENCES[spec['object']]['revolute']
                and any(s['kind']=='grasp' and name in s.get('after',()) for s in self.task.STAGES.values())):
            # These source drawers have exactly20cm total authored travel.
            # Expose contents without asking the physical joint to reach22cm.
            threshold=max(float(threshold),.18)
        value=(ev.joint_open(*args,threshold) if spec['kind']=='open'
               else ev.joint_closed(*args,spec['tolerance']))
        reached=bool(value[0])
        support=getattr(self,'_joint_support_goal',None)
        if reached and support and support['stage']==name:
            return any(self.contact_on(arm,support['object'],require_closed=True) for arm in support['arms'])
        return reached

    def event(self, name, **values):
        def plain(value):
            if isinstance(value,np.ndarray): return value.tolist()
            if isinstance(value,np.generic): return value.item()
            if isinstance(value,dict): return {k:plain(v) for k,v in value.items()}
            if isinstance(value,(list,tuple)): return [plain(v) for v in value]
            return value
        self.record('combo_'+name, plain(values))

    def geometry(self, name):
        corners, center = self.world.get_bbox(name, env_id=0)
        pos, quat = self.world.get_pose(name, env_id=0)
        origin = self.backend.env.scene.env_origins[0].detach().cpu().numpy()
        points = np.asarray(corners) + origin
        return {'name':name, 'position':np.asarray(center)+origin,
                'corners':points, 'points':points,
                'quaternion_wxyz':np.asarray(quat.detach().cpu()),
                'root':np.asarray(pos.detach().cpu())+origin}

    def support_arms(self):
        return {hold['arm'] for hold in (getattr(self,'receiver_door_hold',None),
                getattr(self,'source_drawer_hold',None)) if hold}

    def contact_on(self,arm,obj,require_closed=False):
        snapshot=self.backend.get_gripper_diagnostic_snapshot(arm)
        if require_closed and not snapshot.get('gripper_closed_command',False):return False
        forces=np.asarray(snapshot.get('force_norms_by_finger_and_object',[]))
        return bool(forces.ndim==2 and any(name==obj and np.any(forces[:,i]>.1)
                    for i,name in enumerate(snapshot.get('contact_object_names',[]))))

    def motion_policy(self, number, movable, targets, milestone, aliases=None, reference=None, keep_handle=False):
        # Reinstall from a clean module so sequential skills cannot retain
        # task-specific closures or stale candidate poses from an earlier skill.
        importlib.reload(tc)
        tc.bind(self.tools)
        module = SimpleNamespace(__name__=f'manual_task_{number:02d}_combo_adapter',
            MOVABLE=movable, TARGETS=targets, WORLD_ALIASES=aliases or {},
            FREE_ARMS=tuple(a for a in (0,1) if a not in {h['arm'] for h in self.held.values()}|self.support_arms()),
            KEEP_HANDLE_AFTER_OPEN=keep_handle,
            HORIZONTAL_ALONG_OBJECT=number==0 and 'potato' in movable)
        if reference is not None:
            module.REFERENCE = reference
        oracle_motions.install(StageBackend(self,milestone),module,self.tools,self.record)
        tc.ALLOWED_GRASP_ARMS=module.FREE_ARMS

    def prepare(self, preserve=()):
        preserve=set(preserve)|self.support_arms()
        for arm in (0,1):
            if arm not in preserve:
                self.tools['open_gripper'](arm=arm)
                self.tools['goto_home_joint_position'](arm=arm,max_steps=300,settle_steps=10)

    def near(self, name, anchor=None):
        from robolab.tasks.combo_skill_tasks.evaluation import navigation_near
        return bool(navigation_near(self.world,name,anchor=anchor)[0])

    def navigate(self, name, anchor=None, shoulder_arm=None,approach_heading=None,dock_distances=None,angle_offsets=None):
        obj = self.geometry(name)
        predicate_anchor=None
        if anchor=='initial':
            predicate_anchor=self.task.REFERENCES['navigation_anchors'][name]
            points=np.asarray(predicate_anchor['corners'])+self.backend.env.scene.env_origins[0].detach().cpu().numpy()
            obj=dict(obj,position=points.mean(0),corners=points,
                     quaternion_wxyz=np.asarray(predicate_anchor['quaternion']))
        base,_,yaw = self.tools['get_robot_position']()
        base=np.asarray(base)
        from robolab.core.navigation.agent_tool.room_graph import classify_room,load_room_config
        config=load_room_config()
        origin=self.backend.env.scene.env_origins[0].detach().cpu().numpy()[:2]
        source_room=classify_room(base[:2]-origin,config)
        target_room=classify_room(obj['position'][:2]-origin,config)
        if target_room and target_room!=source_room:
            destinations=[target_room+'.transfer']
            if source_room=='bedroom' and target_room in ('living_room','dining_room'):
                destinations=['bedroom.transfer','living_room.transfer']
                if target_room=='dining_room': destinations.append('dining_room.transfer')
            for destination in destinations:
                route=self.tools['get_room_navigation_route'](destination)
                self.event('room_route',object=name,destination=destination,route=route)
                if not route.get('success'): return False
                result=self.tools['navigate_to_pose'](route)
                self.event('room_route_execution',destination=destination,result=result)
                if not result.get('requested_goal_reached'): return False
            base,_,yaw=self.tools['get_robot_position']()
            base=np.asarray(base)
        angle=(float(approach_heading)+math.pi if approach_heading is not None
               else math.atan2(base[1]-obj['position'][1],base[0]-obj['position'][0]))
        inside_delivery=bool(self.held) and any(s['kind']=='place' and s['target']==name and s['mode']=='inside' and s['object'] in self.held for s in self.task.STAGES.values())
        distances=dock_distances or ((.70,.66,.74,.60,.54,.48) if inside_delivery else (.48,.54,.60,.68,.76,.90))
        for distance in distances:
            for offset in (angle_offsets if angle_offsets is not None else (0.,.26,-.26,.52,-.52,1.05,-1.05,math.pi/2,-math.pi/2,math.pi)):
                theta=angle+offset
                xy=obj['position'][:2]+distance*np.array([math.cos(theta),math.sin(theta)])
                heading=math.atan2(obj['position'][1]-xy[1],obj['position'][0]-xy[0])
                if shoulder_arm is not None:
                    left=np.array([-math.sin(heading),math.cos(heading)])
                    xy-= (.22 if shoulder_arm==0 else -.22)*left
                goal=[*xy,heading]
                if not self.backend.navigation_pose_is_reachable(goal,footprint_scope='body',yaw_bins=8):
                    continue
                prepared=self.backend._prepared_navigation_plan
                route={'success':True,'goal_pose_world_xyyaw':goal,'footprint_scope':'body',
                       'footprint_joint_positions':prepared['joint_positions'].tolist()}
                result=self.tools['navigate_to_pose'](route)
                self.event('navigate',object=name,goal=goal,result=result,
                           held_objects=list(self.held))
                if result.get('requested_goal_reached'):
                    self.backend._settle_robot(3)
                    return self.near(name,anchor=predicate_anchor)
                if result.get('distance_from_requested_goal_m',1.)<.10:
                    result=self.tools['navigate_to_pose'](goal)
                    return bool(result.get('requested_goal_reached')) and self.near(name,anchor=predicate_anchor)
                return False
        self.event('navigation_failure',object=name,reason='no_reachable_dock')
        return False

    def navigate_stage(self, name, spec):
        deliveries={s['object'] for s in self.task.STAGES.values() if s['kind']=='place'
                    and s['target']==spec['object'] and s['object'] in self.held}
        if deliveries:
            for obj in deliveries:
                held=self.held[obj]
                if not held.get('source_cleared'):
                    result=self.tools['navigate_relative'](forward_m=-.18)
                    self.event('source_clearance',object=obj,result=result)
                    if not result.get('success'): return False
                    held['source_cleared']=True
                if not self.prepare_delivery(obj,spec['object']): return False
        ok=self.navigate(spec['object'],anchor=spec.get('anchor'))
        self.backend._settle_robot(3)
        return ok and self.done(name)

    def joint_stage(self, name, spec):
        from robolab.tasks.single_skill_tasks.common import joint_reference
        obj=spec['object']; fixed,path,closed=self.task.JOINTS[obj]
        ref=joint_reference(self.task.SCENE_PATH,path,closed)
        is_open=spec['kind']=='open'
        keep_source=(is_open and not ref.revolute and self.task.TASK_KEY in
                     ('Task_25_drawer_apple_basket','Task_32_drawer_snack_drawer')
                     and any(s['kind']=='grasp' and name in s.get('after',()) for s in self.task.STAGES.values()))
        receiver_task=self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door')
        keep_receiver=is_open and receiver_task and bool(self.held)
        if is_open and receiver_task and self.held:
            self.receiver_door_hold=None
            for payload,held in self.held.items():
                if not held.get('source_cleared'):
                    result=self.tools['navigate_relative'](forward_m=-.18)
                    if not result.get('success'):return False
                    held['source_cleared']=True
                if not self.prepare_delivery(payload,fixed):return False
        number=(35 if is_open else 40) if 'microwave' in path.lower() else (33 if is_open else 38) if ref.revolute else ((23 if is_open else 28) if 'coffee_table' in path else (21 if is_open else 26))
        generic='door' if ref.revolute else 'drawer'
        aliases={generic:obj,'cabinet':fixed}
        self.motion_policy(number,{generic:self.task.MOVABLE[obj]}, {'cabinet':self.task.TARGETS[fixed]},name,aliases,ref,
                           keep_handle=keep_source or keep_receiver)
        self.prepare(preserve=[h['arm'] for h in self.held.values()])
        if not tc.navigate_to(generic): return False
        # Preserve lift headroom; the single-skill policies use these heights.
        if not self.held:
            self.tools['move_lift'](.34 if ref.revolute else .05 if number in (23,28) else .30)
        amount=(float(spec['threshold'])+7. if ref.revolute else max(.24,float(spec['threshold'])+.05)) if is_open else abs(float(ref.delta))
        if keep_source:amount=.19
        if is_open and self.task.TASK_KEY in ('Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):amount=80.
        # Closing references are seed-authored. Recompute actual remaining
        # travel after an earlier open operation, without touching the asset.
        if not is_open:
            from robolab.tasks.combo_skill_tasks import evaluation as ev
            from robolab.tasks.single_skill_tasks import _usd_joint
            current=self.geometry(obj)
            fixed_g=self.geometry(fixed)
            reference=self.task.REFERENCES[obj]
            closed_pos=np.asarray(reference['closed_position'])
            fixed_r=Rotation.from_quat(tc.to_xyzw(fixed_g['quaternion_wxyz']))
            if ref.revolute:
                closed_q=fixed_r*Rotation.from_quat(tc.to_xyzw(reference['closed_quaternion']))
                current_r=Rotation.from_quat(tc.to_xyzw(current['quaternion_wxyz']))
                axis=np.asarray(ref.axis_world)
                delta=math.degrees(float(np.dot((closed_q*current_r.inv()).as_rotvec(),axis)))
            else:
                closed_world=fixed_g['root']+fixed_r.apply(closed_pos)
                delta=float(np.dot(closed_world-current['root'],np.asarray(ref.axis_world)))
            ref=SimpleNamespace(delta=delta)
            amount=abs(delta)
            self.motion_policy(number,{generic:self.task.MOVABLE[obj]},{'cabinet':self.task.TARGETS[fixed]},name,aliases,ref)
        arm=1 if any(h['arm']==0 for h in self.held.values()) else 0
        self._joint_support_goal=(dict(stage=name,object=obj,arms=tuple(a for a in (0,1)
            if a not in {h['arm'] for h in self.held.values()})) if keep_source or keep_receiver else None)
        try:
            if number in (33,35,38,40):
                reached=tc.swing_door(generic,amount,arm=arm,direction=1. if is_open else -1.)
            elif is_open: reached=tc.pull_open(generic,amount,arm=arm)
            else: reached=tc.push_closed(generic,amount,arm=arm)
        finally:
            self._joint_support_goal=None
        self.backend._settle_robot(12)
        physical=self.motion_goal_done(name)
        # The reused policy may select either free arm. Release every free
        # hand, rather than assuming it kept the requested arm throughout.
        support_arm=next((a for a in (0,1) if a not in {h['arm'] for h in self.held.values()}
                          and self.contact_on(a,obj,require_closed=True)),None) if (keep_source or keep_receiver) and physical else None
        if support_arm is not None:
            if keep_source:self.source_drawer_hold={'object':obj,'arm':support_arm,'stage':name}
            else:self.receiver_door_hold={'object':obj,'arm':support_arm}
            self.event('source_drawer_supported' if keep_source else 'receiver_door_supported',object=obj,arm=support_arm)
        else:
            self.prepare(preserve=[h['arm'] for h in self.held.values()])
        if physical and not self.done(name) and spec.get('near'):
            self.navigate(self.task.STAGES[spec['near']]['object'])
            self.backend._settle_robot(6)
        self.event('joint_result',stage=name,object=obj,motion_reached=bool(reached),
                   physical_goal_reached=physical,milestone_reached=self.done(name))
        return bool(physical and self.done(name) and support_arm is not None) if keep_source or keep_receiver else self.done(name)

    def grasp_stage(self, name, spec):
        obj=spec['object']
        source_stage=next((n for n in spec.get('after',()) if self.task.STAGES[n]['kind']=='open'
                          and not self.task.REFERENCES[self.task.STAGES[n]['object']]['revolute']),None)
        if source_stage and self.task.TASK_KEY in ('Task_25_drawer_apple_basket','Task_32_drawer_snack_drawer'):
            hold=getattr(self,'source_drawer_hold',None)
            if not hold or not self.motion_goal_done(source_stage) or not self.contact_on(hold['arm'],hold['object'],require_closed=True):
                if hold:
                    self.tools['open_gripper'](arm=hold['arm']);self.source_drawer_hold=None
                if not self.joint_stage(source_stage,self.task.STAGES[source_stage]):return False
        source_held=bool(getattr(self,'source_drawer_hold',None))
        self.prepare(preserve=[h['arm'] for h in self.held.values()])
        floor_pickup=float(self.geometry(obj)['corners'][:,2].min())<.25
        floor_potato=floor_pickup and obj=='potato'
        low_table=(self.task.TASK_KEY=='Task_33_table_drink_snack_door'
                   and float(self.geometry(obj)['position'][2])<.60)
        pickup_lift=.05 if floor_pickup or low_table else .30
        preferred_arm=1 if floor_potato else 0
        if not source_held:
            self.tools['move_lift'](pickup_lift)
            if floor_potato:
                self.motion_policy(0,{obj:self.task.MOVABLE[obj]},dict(self.task.TARGETS),name)
                _,candidates=tc.grasp_candidates(obj)
                if not candidates:
                    self.event('grasp_failure',stage=name,object=obj,reason='no_mesh_floor_axis')
                    return False
                axis=Rotation.from_quat(tc.to_xyzw(candidates[0][1])).apply([1.,0.,0.])
                if not self.navigate(obj,shoulder_arm=preferred_arm,approach_heading=math.atan2(axis[1],axis[0]),
                                     dock_distances=(.48,.56,.40),angle_offsets=(0.,math.pi)):return False
            elif not self.navigate(obj,shoulder_arm=preferred_arm): return False
        placement=next(s for s in self.task.STAGES.values() if s['kind']=='place' and s['object']==obj)
        side_entry=placement['mode']=='inside' and not self.top_entry(placement['target'])
        number=0 if side_entry else 1 if obj in ('banana','potato','apple') else 5
        self.motion_policy(number,{obj:self.task.MOVABLE[obj]},dict(self.task.TARGETS),name)
        tc.RECOVER_GRASP_FAILURE=True
        tc.RECOVER_GRASP_LIFT_HEIGHT=None if source_held else pickup_lift
        if low_table:tc.grasp_candidates=self.low_table_candidates
        if floor_potato:
            original_candidates=tc.grasp_candidates
            tc.grasp_candidates=lambda key:self.floor_potato_candidates(key,original_candidates)
        if side_entry:
            tc.MAX_GRASP_CANDIDATES=2
        def measured_pose(key):
            position,quaternion=self.world.get_pose(key,env_id=0)
            return position.detach().cpu().numpy(),quaternion.detach().cpu().numpy()
        def linear_move(point,q,arm):
            return tc.try_move_to(point,tc.to_wxyz(q),arm=arm,max_steps=80,settle_steps=6,include_lift=False)
        def safe_manual_grasp(pregrasp,grasp,key,arm=0):
            point,q=grasp;forward=Rotation.from_quat(q).apply([1.,0.,0.])
            clearance=.10 if side_entry else max(.08,float(self.geometry(key)['points'][:,2].max())-float(point[2])+.04)
            pregrasp=(np.asarray(point)-clearance*forward,q)
            staged_tools=self.tools
            finish=None
            if source_held:
                staged_tools=dict(self.tools)
                staged_tools['move_hand']=lambda pose,arm=arm,**kw:self.tools['move_hand'](pose,arm=arm,allow_lift=False)
                finish=lambda pre,grasp,key,arm:self.grasp_with_fixed_support(pre,grasp,key,arm)
            return oracle_motions.staged_cup_grasp(pregrasp,grasp,key,arm,staged_tools,
                self.geometry,measured_pose,linear_move,self.record,finish_grasp=finish)
        tc.grasp_object=safe_manual_grasp
        held=(self.corner_grasp_box(obj) or self.edge_grasp_box(obj)) if obj=='biscuit' else None
        if held is None:
            free_arm=next(a for a in (preferred_arm,1-preferred_arm) if a not in self.support_arms())
            held=tc._execute_grasp(obj,free_arm,prefer_top_down=not side_entry or low_table or floor_potato)
        if held is None and side_entry:
            for offset in (.05,-.10):
                recovery_lift=pickup_lift if floor_pickup or low_table else .26
                self.prepare();self.tools['move_lift'](recovery_lift)
                tc.RECOVER_GRASP_LIFT_HEIGHT=recovery_lift
                result=self.tools['navigate_relative'](lateral_m=offset)
                if result.get('success'):
                    held=tc._execute_grasp(obj,preferred_arm,prefer_top_down=low_table or floor_potato)
                    if held is not None:break
        if held is None:
            self.event('grasp_failure',stage=name,object=obj)
            return False
        self.held[obj]=held
        # Pickup predicates use the scene-authored centre. Objects that settle
        # lower at reset may need more than the SDK's ordinary10cm TCP lift.
        # Measure the actual object and lift normally to the unmodified goal.
        live=self.geometry(obj)
        required=float(self.task.REFERENCES['initial_centers'][obj][2])+.045
        if not self.done(name) and live['position'][2]<required:
            desired=live['position'].copy();desired[2]=required
            raised=self.object_center_to(obj,desired)
            self.event('pickup_height_correction',object=obj,required_center_z=required,
                       center_before=live['position'].tolist(),motion_reached=raised,
                       center_after=self.geometry(obj)['position'].tolist())
        if source_held:
            hold=self.source_drawer_hold
            self.tools['open_gripper'](arm=hold['arm']);self.source_drawer_hold=None
            self.prepare(preserve=[h['arm'] for h in self.held.values()])
        if not self.done(name) and spec.get('near') and self.tools['check_object_in_hand'](arm=held['arm']):
            guard=self.task.STAGES[spec['near']]
            redocked=self.navigate(guard['object'],anchor=guard.get('anchor'))
            self.event('pickup_source_guard_recovery',object=obj,source_guard=spec['near'],navigation_reached=redocked)
        self.backend._settle_robot(3)
        self.event('grasp_result',stage=name,object=obj,held=held,milestone_reached=self.done(name),geometry=self.geometry(obj))
        return self.done(name)

    def low_table_candidates(self,obj):
        """Reach the low coffee table with a shoulder-aligned downward wrist.

        The original project IK accepted all five approach/lift poses at45deg
        and a0.05m carriage on the recorded failing dock. Flat radial poses
        missed it even at zero carriage height. Physical tools still decide.
        """
        position=self.geometry(obj)['position'].copy()
        _,_,yaw=self.tools['get_robot_position']()
        forward=np.array([math.cos(yaw),math.sin(yaw),0.])
        left=np.array([-forward[1],forward[0],0.])
        pregrasps=[];grasps=[]
        for tilt in (45.,30.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),left,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            grasps.append((position.copy(),q));pregrasps.append((position-.10*approach,q))
        return pregrasps,grasps

    def floor_potato_candidates(self,obj,original_candidates):
        # Preserve the source mesh-derived contact height and its long-axis
        # direction, instead of grasping across the wide projected body.
        _,original=original_candidates(obj)
        point=np.asarray(original[0][0]).copy()
        forward=tc.normalize_xy(Rotation.from_quat(tc.to_xyzw(original[0][1])).apply([1.,0.,0.])[:2])
        _,_,yaw=self.tools['get_robot_position']()
        if forward[:2]@np.array([math.cos(yaw),math.sin(yaw)])<0:forward=-forward
        left=np.array([-forward[1],forward[0],0.]);pregrasps=[];grasps=[]
        for tilt in (60.,45.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),left,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            grasps.append((point.copy(),q));pregrasps.append((point-.10*approach,q))
        return pregrasps,grasps

    def grasp_with_fixed_support(self,pregrasp,grasp,obj,arm):
        """Normal contact grasp while the other arm keeps a spring drawer open."""
        before=self.geometry(obj)['position'].copy()
        if not self.move_tcp(grasp[0],arm,step=.015):
            return dict(success=False,gripper_closed=False,failure_code='FIXED_LIFT_CONTACT_POSE_UNREACHED')
        self.tools['close_gripper'](arm=arm)
        self.backend._settle_robot(6)
        touching=self.contact_on(arm,obj)
        current,_=self.tools['get_current_eef_pose'](arm=arm)
        lifted=touching and self.move_tcp(np.asarray(current)+[0.,0.,.10],arm,step=.015)
        retained=self.contact_on(arm,obj)
        rise=float(self.geometry(obj)['position'][2]-before[2])
        held=bool(lifted and retained and rise>.035)
        self.event('supported_drawer_pickup',object=obj,arm=arm,actual_object_rise_m=rise,
                   contact_before=touching,contact_after=retained,lift_reached=bool(lifted),physical_hold_verified=held)
        return dict(success=held,gripper_closed=True,postgrasp_lift_reached=bool(lifted),
                    object_retained=bool(retained),retention_established=False,
                    failure_code=None if held else 'FIXED_SUPPORT_PHYSICAL_LIFT_FAILED')

    def box_corner_candidates(self,obj):
        live=self.geometry(obj);base=np.asarray(self.tools['get_robot_position']()[0])
        rotation=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
        local=rotation.inv().apply(live['corners']-live['position'])
        lower,upper=local.min(0),local.max(0)
        choices=[]
        for x in (lower[0],upper[0]):
            for y in (lower[1],upper[1]):
                corner=live['position']+rotation.apply([x,y,0.])
                forward=tc.normalize_xy(live['position'][:2]-corner[:2])
                grasp=corner+.015*forward
                choices.append((float(np.linalg.norm(grasp[:2]-base[:2])),grasp,forward))
        return [(grasp,forward) for _,grasp,forward in sorted(choices,key=lambda item:item[0])]

    def corner_grasp_box(self,obj):
        """Pinch a vertical box corner, whose local wedge fits the88mm jaws.

        The box's100mm minimum full thickness cannot fit between both pads.
        A shallow corner pinch contacts adjacent faces; all closure, friction
        and retention are verified by the ordinary physical grasp tool.
        """
        def measured(key):
            p,q=self.world.get_pose(key,env_id=0)
            return p.detach().cpu().numpy(),q.detach().cpu().numpy()
        def linear(point,q,arm):
            return tc.try_move_to(point,tc.to_wxyz(q),arm=arm,max_steps=80,settle_steps=6,include_lift=False)
        for corner_index in (0,1):
            for arm in (0,1):
                for roll in (0.,math.pi):
                    point,forward=self.box_corner_candidates(obj)[corner_index]
                    q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),forward,roll)
                    pre=point-.10*forward
                    self.tools['open_gripper'](arm=arm)
                    self.event('box_corner_grasp_candidate',object=obj,arm=arm,corner_index=corner_index,
                               grasp=point,approach=forward,quaternion_wxyz=q,corner_inset_m=.015)
                    result=oracle_motions.staged_cup_grasp((pre,tc.to_xyzw(q)),(point,tc.to_xyzw(q)),obj,
                        arm,self.tools,self.geometry,measured,linear,self.record)
                    self.event('box_corner_grasp_result',object=obj,arm=arm,result=result)
                    if result.get('success'):
                        return dict(arm=arm,index=f'corner_{corner_index}',grasp=(point,q),lift_done=True,result=result)
                    self.tools['open_gripper'](arm=arm)
                    self.tools['goto_home_joint_position'](arm=arm,max_steps=300,settle_steps=8)
        return None

    def edge_grasp_box(self,obj):
        """Drag an oversized rigid box to a supported overhang, then pinch
        its exposed top/bottom edge. No body poses or contacts are fabricated.
        """
        import carb
        from omni.physx import get_physx_scene_query_interface
        query=get_physx_scene_query_interface();live=self.geometry(obj)
        base=np.asarray(self.tools['get_robot_position']()[0]);center=live['position']
        pull=tc.normalize_xy(base[:2]-center[:2]);forward=-pull
        bottom=float(live['corners'][:,2].min());top=float(live['corners'][:,2].max())
        front=float((live['corners']@pull).max())
        edge_distance=None
        for distance in np.arange(.015,.32,.015):
            p=center+(front-center@pull+distance)*pull;p[2]=bottom+.025
            hit=query.raycast_closest(carb.Float3(*map(float,p)),carb.Float3(0.,0.,-1.),.15)
            if not hit.get('hit') or float(hit['position'][2])<bottom-.045:
                edge_distance=float(distance);break
        if edge_distance is None:
            self.event('edge_grasp_unavailable',object=obj,reason='support_edge_not_found_within32cm');return None
        drag=edge_distance+.045
        above=center.copy();above[2]=top+.08
        _,poses=tc.grasp_candidates(obj)
        horizontal=tc.horizontal_wxyz(forward)
        lateral=np.array([-forward[1],forward[0],0.])
        inclined=tc.rotate_wxyz(horizontal,lateral,math.radians(15))
        # The box is high on the counter. A vertical TCP orientation puts
        # the wrist above its reach limit; the underside of a horizontal
        # closed gripper can press the same top surface at a lower wrist Z.
        press_orientations=[horizontal,tc.rotate_wxyz(horizontal,forward,math.pi),
                            inclined,tc.rotate_wxyz(inclined,forward,math.pi)]
        press_orientations += [q for _,q in poses[:6]]
        arm=None
        for candidate_arm in (0,1):
            for quaternion in press_orientations:
                if tc.try_move_to(above,quaternion,arm=candidate_arm,max_steps=100,settle_steps=8):
                    arm=candidate_arm;break
            if arm is not None:break
        if arm is None:
            self.event('edge_grasp_unavailable',object=obj,reason='above_box_pose_not_reachable');return None
        self.tools['close_gripper'](arm=arm)
        _,actual_q=self.tools['get_current_eef_pose'](arm=arm)
        envelope=np.array([[x,y,z] for x in (-.077,.013) for y in (-.082,.082) for z in (-.031,.031)])
        lowest=float(Rotation.from_quat(actual_q).apply(envelope)[:,2].min())
        press=center.copy();press[2]=top-lowest-.002
        self.event('edge_grasp_top_press',object=obj,arm=arm,object_top_z=top,
                   actual_quaternion_xyzw=actual_q,gripper_envelope_lowest_offset_z=lowest,
                   requested_tcp=press,requested_contact_compression_m=.002)
        if not self.move_tcp(press,arm):
            self.event('edge_grasp_unavailable',object=obj,reason='top_contact_not_reached');return None
        # Bbox/envelope extrema do not locate an actual finger collision
        # face. v08 reached its nominal press pose with exactly zero force
        # and dragged through free space. Descend gently until the real
        # finger sensor reports this box, keeping the original physics.
        contacted=False
        press_start=np.asarray(self.tools['get_current_eef_pose'](arm=arm)[0])
        for depth in np.arange(0.,.046,.003):
            if depth and not self.move_tcp(press_start-[0.,0.,float(depth)],arm,step=.003):break
            self.backend._settle_robot(3)
            snapshot=self.backend.get_gripper_diagnostic_snapshot(arm)
            names=snapshot.get('contact_object_names',[])
            forces=np.asarray(snapshot.get('force_norms_by_finger_and_object',[]))
            contact=(forces.ndim==2 and any(name==obj and bool(np.any(forces[:,i]>.1))
                                         for i,name in enumerate(names)))
            self.event('edge_grasp_press_contact',object=obj,arm=arm,descent_m=float(depth),
                       box_contact=bool(contact),snapshot=snapshot)
            if contact:
                contacted=True;break
        if not contacted:
            current,_=self.tools['get_current_eef_pose'](arm=arm)
            self.move_tcp(np.asarray(current)+[0.,0.,.10],arm)
            self.tools['open_gripper'](arm=arm)
            self.event('edge_grasp_unavailable',object=obj,reason='no_measured_box_contact_for_drag')
            return None
        old_center=center.copy();press_start=np.asarray(self.tools['get_current_eef_pose'](arm=arm)[0])
        moved=True
        for distance in np.arange(.02,drag+.019,.02):
            if not self.move_tcp(press_start+min(float(distance),drag)*pull,arm,step=.02):
                moved=False;break
        current,_=self.tools['get_current_eef_pose'](arm=arm)
        self.move_tcp(np.asarray(current)+[0.,0.,.12],arm)
        self.tools['open_gripper'](arm=arm)
        live=self.geometry(obj);travel=float((live['position']-old_center)@pull)
        self.event('edge_grasp_drag',object=obj,support_edge_distance_m=edge_distance,
                   commanded_drag_m=drag,actual_object_drag_m=travel,motion_reached=moved)
        if travel<edge_distance+.015:return None
        q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),forward,math.pi/2)
        projection=live['corners']@pull
        grasp=live['position']+(float(projection.max())-live['position']@pull-.006)*pull
        grasp[2]=float(live['position'][2]);pre=grasp-.15*forward
        staging=pre.copy();staging[2]=float(live['corners'][:,2].max())+.12
        if not self.tools['move_hand']((staging,tc.to_xyzw(q)),arm=arm,allow_lift=True):return None
        if not self.move_tcp(pre,arm):return None
        result=self.tools['grasp_object']((pre,tc.to_xyzw(q)),(grasp,tc.to_xyzw(q)),obj,arm=arm)
        self.event('edge_grasp_result',object=obj,result=result)
        if result.get('success'):
            return {'arm':arm,'index':'supported_edge_pinch','grasp':(grasp,q),'lift_done':True,'result':result}
        self.tools['open_gripper'](arm=arm)
        return None

    def move_tcp(self, target, arm, step=.025):
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        current=np.asarray(current);target=np.asarray(target)
        count=max(1,int(math.ceil(np.linalg.norm(target-current)/step)))
        for f in np.linspace(1/count,1.,count):
            if not tc.try_move_to(current+(target-current)*f,tc.to_wxyz(q),arm=arm,max_steps=80,settle_steps=6,
                                  include_lift=not bool(self.support_arms())): return False
        return True

    def object_center_to(self, obj, desired):
        held=self.held[obj];arm=held['arm'];desired=np.asarray(desired)
        live=self.geometry(obj);before=live['position']
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        delta=desired-before
        lift=float(np.asarray(self.tools['get_current_joint_positions']())[3])
        lift_to=float(np.clip(lift+delta[2],0.,.46))
        if abs(lift_to-lift)>.006 and not self.support_arms():
            if not self.tools['move_lift'](lift_to): return False
        live=self.geometry(obj);current,q=self.tools['get_current_eef_pose'](arm=arm)
        target=np.asarray(current)+desired-live['position']
        return np.linalg.norm(target-np.asarray(current))<.012 or self.move_tcp(target,arm)

    def prepare_delivery(self,obj,target):
        held=self.held[obj]
        if held.get('delivery_prepared')==target: return True
        placement=next(s for s in self.task.STAGES.values() if s['kind']=='place' and s['object']==obj and s['target']==target)
        live=self.geometry(obj);receiver=self.geometry(target)
        half_height=np.ptp(live['corners'][:,2])*.5
        desired=live['position'].copy()
        if placement['mode'] in ('surface','tray') or self.top_entry(target):
            desired[2]=max(desired[2],float(receiver['corners'][:,2].max())+half_height+.055)
        else:
            desired[2]=max(desired[2],float(receiver['position'][2])+.015)
        raised=self.object_center_to(obj,desired)
        contact=bool(self.tools['check_object_in_hand'](arm=held['arm']))
        self.event('transport_clearance',object=obj,target=target,
                   desired_center=desired,motion_reached=raised,contact_after=contact)
        if raised and contact: held['delivery_prepared']=target
        return bool(raised and contact)

    def top_entry(self,target):
        return target=='trashcan' or 'drawer' in target

    def audit_trashcan(self):
        import carb
        from omni.physx import get_physx_scene_query_interface
        query=get_physx_scene_query_interface();target=self.geometry('trashcan')
        lo,hi=target['corners'].min(0),target['corners'].max(0)
        probes=[]
        for height in (.2,.5,.75):
            point=target['position'].copy();point[2]=lo[2]+height*(hi[2]-lo[2])
            for direction in ([1.,0.,0.],[-1.,0.,0.],[0.,1.,0.],[0.,-1.,0.],[0.,0.,1.]):
                hit=query.raycast_closest(carb.Float3(*map(float,point)),carb.Float3(*direction),1.)
                probes.append({'origin':point.tolist(),'direction':direction,'hit':bool(hit.get('hit')),
                    'distance':float(hit['distance']) if hit.get('hit') else None,
                    'position':list(hit['position']) if hit.get('hit') else None,
                    'collider':str(hit.get('collision',hit.get('rigidBody','')))})
        self.event('trashcan_interior_collision_audit',probes=probes,
                   zero_distance_hits=sum(p['hit'] and p['distance']<.001 for p in probes),
                   scope='Read-only PhysX rays from intended interior; no asset, pose or collision changes.')

    def placement_target(self, obj, target, mode):
        source=self.geometry(obj);receiver=self.geometry(target)
        points=receiver['corners'];lo,hi=points.min(0),points.max(0)
        half=np.ptp(source['corners'],axis=0)*.5
        tcp,_=self.tools['get_current_eef_pose'](arm=self.held[obj]['arm'])
        if mode=='surface':
            import carb
            from omni.physx import get_physx_scene_query_interface
            query=get_physx_scene_query_interface()
            rotation=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz']))
            local=rotation.inv().apply(receiver['corners']-receiver['position'])
            lower,upper=local.min(0),local.max(0)
            source_half=np.max(np.abs(rotation.inv().apply(source['corners']-source['position'])),axis=0)
            near=rotation.inv().apply(np.asarray(tcp)-receiver['position'])
            near[:2]=np.clip(near[:2],lower[:2]+source_half[:2]+.035,upper[:2]-source_half[:2]-.035)
            points=[near[:2]]+[np.array([x,y]) for x in np.linspace(lower[0]+source_half[0]+.035,upper[0]-source_half[0]-.035,9)
                    for y in np.linspace(lower[1]+source_half[1]+.035,upper[1]-source_half[1]-.035,13)]
            candidates=[];observed=[]
            for xy in points:
                support=[]
                for dx in (-source_half[0],0.,source_half[0]):
                    for dy in (-source_half[1],0.,source_half[1]):
                        start=receiver['position']+rotation.apply([xy[0]+dx,xy[1]+dy,upper[2]+.035])
                        hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),float(hi[2]-lo[2]+.15))
                        if not hit.get('hit'): break
                        local_hit=rotation.inv().apply(np.asarray(hit['position'])-receiver['position'])
                        observed.append(float(local_hit[2]));support.append(float(local_hit[2]))
                    if len(support)%3:break
                if len(support)==9 and max(support)-min(support)<.012 and min(support)>=upper[2]-.014 and max(support)<=upper[2]+.014:
                    p=receiver['position']+rotation.apply([xy[0],xy[1],float(np.median(support))+source_half[2]+.010])
                    candidates.append(p)
            self.event('surface_support_audit',target=target,native_local_top_z=float(upper[2]),
                       actual_local_support_min_z=min(observed) if observed else None,
                       actual_local_support_max_z=max(observed) if observed else None,
                       compatible_supported_candidates=len(candidates))
            if not candidates:
                self.event('asset_or_access_suspicion',object=obj,target=target,reason='no_supported_surface_matching_original_height_predicate')
                return None
            return min(candidates,key=lambda p:np.linalg.norm(p-np.asarray(tcp)))
        if mode=='tray':
            return np.array([*receiver['position'][:2],hi[2]+half[2]+.025])
        # Inside containers must have an actual collision-free side opening.
        import carb
        from omni.physx import get_physx_scene_query_interface
        query=get_physx_scene_query_interface();base,_,yaw=self.tools['get_robot_position']()
        forward=np.array([math.cos(yaw),math.sin(yaw),0.]);left=np.array([-forward[1],forward[0],0.])
        candidates=[]
        if self.top_entry(target):
            # Drawers and the trashcan receive from above. A downward ray
            # must reach below the rim; a closed lid/roof is not an opening.
            for x in np.linspace(lo[0]+half[0]+.025,hi[0]-half[0]-.025,5):
                for y in np.linspace(lo[1]+half[1]+.025,hi[1]-half[1]-.025,5):
                    start=np.array([x,y,hi[2]+.08])
                    hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),float(hi[2]-lo[2]+.15))
                    if hit.get('hit') and float(hit['position'][2])<hi[2]-.035:
                        candidates.append(np.array([x,y,hi[2]+half[2]+.025]))
            if candidates: return min(candidates,key=lambda p:np.linalg.norm(p-np.asarray(tcp)))
            self.event('asset_or_access_suspicion',object=obj,target=target,reason='no_open_top_corridor_or_lid_closed')
            return None
        supported=0
        for x in np.linspace(lo[0]+half[0]+.045,hi[0]-half[0]-.045,5):
            for y in np.linspace(lo[1]+half[1]+.045,hi[1]-half[1]-.045,5):
                for z in np.linspace(lo[2]+half[2]+.025,hi[2]-half[2]-.025,7):
                    point=np.array([x,y,z]);depth=max(.02,float(point@forward-(points@forward).min()))+.08
                    clear=True
                    for side in (-max(half[0],half[1],.06),0.,max(half[0],half[1],.06)):
                        for dz in (-half[2],0.,half[2]):
                            end=point+side*left+[0.,0.,dz]; start=end-depth*forward
                            if query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(*map(float,forward)),depth).get('hit'):
                                clear=False;break
                        if not clear: break
                    if not clear: continue
                    hit=query.raycast_closest(carb.Float3(*map(float,point)),carb.Float3(0.,0.,-1.),float(point[2]-lo[2]+.05))
                    if hit.get('hit'):
                        floor=float(hit['position'][2])
                        support=self.side_support(query,point,half,floor)
                        if support is None:continue
                        supported+=1
                        point[2]=support+half[2]+.006
                        if point[2]+half[2]<=hi[2]+.005: candidates.append(point)
        self.event('side_support_audit',object=obj,target=target,fully_supported_candidates=supported)
        if not candidates:
            self.event('asset_or_access_suspicion',object=obj,target=target,reason='no_free_supported_insertion_corridor',object_extent=(2*half).tolist(),target_extent=(hi-lo).tolist())
            return None
        return min(candidates,key=lambda p:np.linalg.norm(p-np.asarray(tcp)))

    @staticmethod
    def side_support(query,point,half,floor):
        """A centre ray can hit a shelf lip while the payload overhangs it."""
        import carb
        heights=[]
        for dx in (-half[0]-.010,0.,half[0]+.010):
            for dy in (-half[1]-.010,0.,half[1]+.010):
                start=[point[0]+dx,point[1]+dy,floor+.020]
                hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),.060)
                if not hit.get('hit') or float(hit.get('normal',[0.,0.,1.])[2])<.8:return None
                heights.append(float(hit['position'][2]))
        if max(heights)-min(heights)>.008:return None
        return float(np.median(heights))

    def supported_redbull_release(self,obj,target):
        """Rest the small can on its real tray support before opening jaws.

        A suspended tilted pinch can flick this can beyond the shallow rim
        during jaw opening. Read the support below the held can, then descend
        at the existing wrist orientation using ordinary tool motions.
        """
        import carb
        from omni.physx import get_physx_scene_query_interface
        live=self.geometry(obj);receiver=self.geometry(target)
        bottom=float(live['corners'][:,2].min())
        start=live['position'].copy();start[2]=bottom-.02
        floor=float(receiver['corners'][:,2].min())
        if start[2]<=floor:return True
        hit=get_physx_scene_query_interface().raycast_closest(
            carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),float(start[2]-floor+.06))
        if not hit.get('hit'):
            self.event('tray_release_support_unavailable',object=obj,target=target)
            return False
        support=float(hit['position'][2])
        if support<floor-.02 or support>float(receiver['corners'][:,2].max())+.015:
            self.event('tray_release_support_unavailable',object=obj,target=target,queried_support_z=support)
            return False
        desired=live['position'].copy();desired[2]-=max(0.,bottom-support-.006)
        reached=self.object_center_to(obj,desired)
        self.backend._settle_robot(15)
        after=self.geometry(obj)
        after_bottom=float(after['corners'][:,2].min())
        inside_xy=bool(np.all(after['corners'][:,:2].min(0)>=receiver['corners'][:,:2].min(0)-.005)
                       and np.all(after['corners'][:,:2].max(0)<=receiver['corners'][:,:2].max(0)+.005))
        # Contact can stop the descent before the IK target: native bbox and
        # collision support differ by centimetres for these meshes. Release
        # only after a measured descent into the tray's valid low region;
        # the unmodified native predicate still decides success after opening.
        contact_limited_release=bool(inside_xy and bottom-after_bottom>.01
            and -.005<=after_bottom-support<=.035
            and after_bottom<=float(receiver['corners'][:,2].max())+.01)
        self.event('tray_supported_release',object=obj,target=target,actual_support_z=support,
                   bottom_before_z=bottom,bottom_after_z=after_bottom,
                   motion_reached=bool(reached),contact_limited_release=contact_limited_release)
        return bool(reached or contact_limited_release)

    def clear_released_fingers(self,obj,target,arm):
        """Unhook an opened finger before withdrawing from a side cabinet."""
        if not self.contact_on(arm,obj):return True
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        current=np.asarray(current);rotation=Rotation.from_quat(q)
        live=self.geometry(obj);jaw=rotation.apply([0.,1.,0.])
        shift=float(np.clip((live['position']-current)@jaw,-.03,.03))
        if abs(shift)>.003:
            reached=self.move_tcp(current+shift*jaw,arm,step=.01)
            self.backend._settle_robot(15)
            self.event('release_jaw_centering',object=obj,arm=arm,shift_m=shift,
                       motion_reached=bool(reached),contact_after=self.contact_on(arm,obj))
        if not self.contact_on(arm,obj):return True
        current,q=self.tools['get_current_eef_pose'](arm=arm);current=np.asarray(current)
        live=self.geometry(obj);receiver=self.geometry(target)
        envelope=np.array([[x,y,z] for x in (-.077,.013) for y in (-.082,.082) for z in (-.031,.031)])
        finger_top=float(Rotation.from_quat(q).apply(envelope)[:,2].max())+current[2]
        headroom=float(receiver['corners'][:,2].max())-.025-finger_top
        rise=min(.08,max(0.,headroom),max(0.,float(live['corners'][:,2].max())+.04-current[2]))
        if rise>.005:
            reached=self.move_tcp(current+[0.,0.,rise],arm,step=.01)
            self.backend._settle_robot(15)
            self.event('release_rim_unhook',object=obj,arm=arm,raise_m=rise,
                       motion_reached=bool(reached),contact_after=self.contact_on(arm,obj))
        clear=not self.contact_on(arm,obj)
        self.event('release_fingers_clear',object=obj,arm=arm,clear=clear)
        return clear

    def finish_placement(self,obj):
        self.held.pop(obj)
        door_hold=getattr(self,'receiver_door_hold',None)
        if door_hold:
            self.tools['open_gripper'](arm=door_hold['arm'])
            self.receiver_door_hold=None
        self.prepare(preserve=[h['arm'] for h in self.held.values()])

    def place_stage(self, name, spec):
        obj,target,mode=spec['object'],spec['target'],spec['mode']
        if obj not in self.held: return False
        arm=self.held[obj]['arm']
        if self.held[obj].get('release_attempted'):
            if mode=='inside' and not self.top_entry(target) and not self.clear_released_fingers(obj,target,arm):return False
            self.backend._settle_robot(45)
            reached=self.done(name)
            if reached:self.finish_placement(obj)
            self.event('placement_release_retry',object=obj,target=target,milestone_reached=reached)
            return reached
        if not self.tools['check_object_in_hand'](arm=arm):
            self.event('lost_grasp',object=obj,before='destination_navigation');return False
        # A held object is backed clear of its source before a room-scale turn.
        if not self.held[obj].get('source_cleared'):
            result=self.tools['navigate_relative'](forward_m=-.18)
            if not result.get('success'): return False
            self.held[obj]['source_cleared']=True
        if not self.prepare_delivery(obj,target): return False
        if not getattr(self,'receiver_door_hold',None) and not self.navigate(target): return False
        if not self.tools['check_object_in_hand'](arm=arm):
            self.event('lost_grasp',object=obj,before='placement');return False
        if self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):
            opening=next(n for n,s in self.task.STAGES.items() if s['kind']=='open' and s['fixed']==target)
            hold=getattr(self,'receiver_door_hold',None)
            if not hold or not self.contact_on(hold['arm'],hold['object'],require_closed=True) or not self.motion_goal_done(opening):
                if not self.joint_stage(opening,self.task.STAGES[opening]):return False
        desired=self.placement_target(obj,target,mode)
        self.event('placement_target',object=obj,target=target,mode=mode,desired=desired)
        if desired is None: return False
        # Raise above a receiving rim before horizontal translation.
        if mode in ('surface','tray') or self.top_entry(target):
            receiver=self.geometry(target);live=self.geometry(obj)
            clearance=float(receiver['corners'][:,2].max())+np.ptp(live['corners'][:,2])*.5+.05
            raised=live['position'].copy();raised[2]=max(raised[2],clearance)
            if not self.object_center_to(obj,raised): return False
        else:
            # Align the payload with the measured opening while still in
            # front of the cabinet; advancing at travel height hits shelves.
            outside=self.geometry(obj)['position'].copy();outside[2]=desired[2]
            if not self.object_center_to(obj,outside): return False
        for step in range(14):
            if getattr(self,'receiver_door_hold',None):break
            live=self.geometry(obj);shift=desired[:2]-live['position'][:2]
            if np.linalg.norm(shift)<.018: break
            base,_,yaw=self.tools['get_robot_position']();limited=shift*min(1.,.08/max(float(np.linalg.norm(shift)),1e-9))
            if mode=='inside' and not self.top_entry(target):
                left=np.array([-math.sin(yaw),math.cos(yaw)])
                sideways=float(shift@left)
                if abs(sideways)>.012:
                    limited=np.clip(sideways,-.06,.06)*left
            goal=np.asarray(base)[:2]+limited
            if not self.backend.navigation_pose_is_free([*goal,float(yaw)],footprint_scope='body'):
                break
            result=self.tools['navigate_relative'](forward_m=float(limited@np.array([math.cos(yaw),math.sin(yaw)])),lateral_m=float(limited@np.array([-math.sin(yaw),math.cos(yaw)])))
            self.event('placement_base_alignment',object=obj,step=step,result=result)
            if not result.get('success'): break
        if not self.object_center_to(obj,desired): return False
        if self.task.TASK_KEY=='Task_27_banana_redbull_plate_basket' and obj=='redbull':
            if not self.supported_redbull_release(obj,target): return False
        # The measured IK tolerance can be reached while the payload is still
        # moving. Let the closed grasp settle before changing jaw contact.
        self.backend._settle_robot(24)
        self.tools['open_gripper'](arm=arm)
        self.held[obj]['release_attempted']=True
        if mode=='inside' and not self.top_entry(target) and not self.clear_released_fingers(obj,target,arm):return False
        self.backend._settle_robot(45)
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        retreat=np.asarray(current)+([0.,0.,.10] if mode in ('surface','tray') or self.top_entry(target) else -.12*Rotation.from_quat(q).apply([1.,0.,0.]))
        self.move_tcp(retreat,arm)
        self.backend._settle_robot(60)
        reached=self.done(name)
        self.event('placement_result',stage=name,object=obj,target=target,milestone_reached=reached,geometry=self.geometry(obj))
        if reached:
            self.finish_placement(obj)
        return reached

    def run(self):
        self.prepare();self.tools['move_lift'](.30)
        self.event('policy_start',task=self.task.TASK_KEY,original_episode_seconds=float(self.backend.env.cfg.episode_length_s))
        if 'trashcan' in self.task.TARGETS:self.audit_trashcan()
        for obj in {s['object'] for s in self.task.STAGES.values() if s['kind']=='grasp'}:
            authored=np.asarray(self.task.REFERENCES['initial_centers'][obj])
            runtime=self.geometry(obj)['position']
            self.event('initial_center_audit',object=obj,scene_authored_center=authored,
                       runtime_center=runtime,center_shift_m=float(np.linalg.norm(runtime-authored)))
        # Execute dependent operations on each object before fetching another.
        # This keeps one arm free for doors and avoids unnecessary simultaneous holds.
        failures={}
        for iteration in range(40):
            done,success=self.status()
            self.event('progress',iteration=iteration,completed=[n for n,v in done.items() if v],held=list(self.held))
            if success: return True
            pending=[(n,s) for n,s in self.task.STAGES.items() if not done[n] and all(done.get(d,False) for d in s.get('after',()))]
            if self.held:
                preferred=[(n,s) for n,s in pending if s['kind']=='place' and s['object'] in self.held]
                preferred += [(n,s) for n,s in pending if s['kind']=='navigate' and any(s['object']==p['target'] for p in self.task.STAGES.values() if p['kind']=='place' and p['object'] in self.held)]
                preferred += [(n,s) for n,s in pending if s['kind']=='close']
            else:
                preferred=[(n,s) for n,s in pending if s['kind'] in ('open','close')]
                if self.task.TASK_KEY=='Task_26_door_bbottle':
                    preferred=[(n,s) for n,s in pending if s['kind']=='grasp']+preferred
                elif self.task.TASK_KEY in ('Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):
                    pickup_objects={s['object'] for s in self.task.STAGES.values() if s['kind']=='grasp'}
                    preferred=[(n,s) for n,s in pending if s['kind']=='grasp']+[
                        (n,s) for n,s in pending if s['kind']=='navigate' and s['object'] in pickup_objects]+preferred
            ordered=preferred+[(n,s) for n,s in pending if (n,s) not in preferred]
            ordered=[(n,s) for n,s in ordered if failures.get(n,0)<2 and not (s['kind']=='grasp' and self.held)]
            if not ordered: break
            name,spec=ordered[0]
            self.event('stage_start',stage=name,kind=spec['kind'],object=spec['object'])
            reached=(self.navigate_stage(name,spec) if spec['kind']=='navigate' else self.joint_stage(name,spec) if spec['kind'] in ('open','close') else self.grasp_stage(name,spec) if spec['kind']=='grasp' else self.place_stage(name,spec))
            if not reached: failures[name]=failures.get(name,0)+1
            self.backend._settle_robot(3)
            self.event('stage_end',stage=name,reached=bool(reached),failures=failures)
        self.event('policy_stopped',completed=self.status()[0],failures=failures)
        return self.status()[1]
