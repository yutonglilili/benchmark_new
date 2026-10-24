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
import apple_regrasp
from live_geometry import LiveDoorQuery,live_triangles


class QueryAudit:
    """Record the existing collision queries without adding physics or rays."""
    def __init__(self,query):
        self.query=query;self.phase='corridor';self.counts={};self.examples=[]

    def raycast_closest(self,*args):
        hit=self.query.raycast_closest(*args)
        if hit.get('hit'):
            collider=str(hit.get('collision',hit.get('rigidBody','')))
            key=self.phase+' | '+collider
            self.counts[key]=self.counts.get(key,0)+1
            if len(self.examples)<100:
                self.examples.append(dict(phase=self.phase,origin=list(args[0]),direction=list(args[1]),
                    length=float(args[2]),position=list(hit['position']),distance=float(hit['distance']),
                    normal=list(hit.get('normal',[])),collider=collider))
        return hit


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
        self.actual_desktop_witness=task.TASK_KEY=='Task_30_fenda_desk'

    def status(self):
        from robolab.tasks.combo_skill_tasks import common
        from robolab.tasks.combo_skill_tasks import evaluation as ev
        from robolab.tasks.single_skill_tasks import common as single
        done, success = common.evaluate(self.backend.env, task_key=self.task.TASK_KEY,
            stages=self.task.STAGES, references=self.task.REFERENCES,
            score_stages=self.task.SCORED_STAGES)
        planning={name:bool(value[0]) for name,value in done.items()}
        # Native milestones latch, but final conditions must coexist live.
        # A falling object can briefly acquire a placement milestone before
        # settling outside its original bounds. Keep planning from that exact
        # live predicate; the framework's historical state is never changed.
        for name,spec in self.task.STAGES.items():
            if not spec.get('final') or not planning[name]:continue
            if spec['kind']=='place':
                held=~single.released(self.backend.env,object=spec['object'])
                planning[name]=bool(ev.placement(self.world,spec['object'],spec['target'],spec['mode'],held)[0])
            elif spec['kind']=='close':
                planning[name]=bool(ev.joint_closed(self.world,spec['object'],spec['fixed'],
                    self.task.REFERENCES[spec['object']],spec['tolerance'])[0])
        return planning, bool(success[0])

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
                ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door')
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

    def payload_arms(self):
        return {arm for hold in self.held.values() for arm in hold.get('arms',[hold['arm']])}

    def payload_contact(self,obj):
        hold=self.held[obj]
        return all(self.contact_on(a,obj,require_closed=True) for a in hold.get('arms',[hold['arm']]))

    def remember_carrier_orientation(self,obj):
        held=self.held[obj];_,q=self.tools['get_current_eef_pose'](arm=held['arm'])
        _,base_q,_=self.backend.get_base_pose_world()
        held['carrier_orientation_in_base_xyzw']=(Rotation.from_quat(tc.to_xyzw(base_q)).inv()
                                                 *Rotation.from_quat(q)).as_quat()

    def source_accessible(self,name):
        from robolab.tasks.combo_skill_tasks import evaluation as ev
        spec=self.task.STAGES[name]
        return bool(ev.joint_open(self.world,spec['object'],spec['fixed'],
                    self.task.REFERENCES[spec['object']],.14)[0])

    def receiver_live_open(self,name):
        """The75deg planning margin must not replace the original60deg guard."""
        from robolab.tasks.combo_skill_tasks import evaluation as ev
        spec=self.task.STAGES[name]
        return bool(ev.joint_open(self.world,spec['object'],spec['fixed'],
            self.task.REFERENCES[spec['object']],spec['threshold'])[0])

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
        motion_tools=dict(self.tools)
        if self.held:
            motion_tools['goto_home_joint_position']=lambda arm=0,**kwargs:self.safe_free_home(arm)
        tc.bind(motion_tools)
        module = SimpleNamespace(__name__=f'manual_task_{number:02d}_combo_adapter',
            MOVABLE=movable, TARGETS=targets, WORLD_ALIASES=aliases or {},
            FREE_ARMS=tuple(a for a in (0,1) if a not in self.payload_arms()|self.support_arms()),
            KEEP_HANDLE_AFTER_OPEN=keep_handle,
            KEEP_SLIDER_HANDLE_AFTER_CLOSE=(number==28
                and self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                and getattr(self,'_hold_released_target_drawer',False)),
            CHASSIS_PULL_OPEN=keep_handle and number in (21,23),
            PRESERVE_SHARED_LIFT=bool(self.held),
            HINGE_BASE_ORBIT=(self.task.TASK_KEY=='Task_26_door_bbottle' and number==33 and bool(self.held)),
            HINGE_ORBIT_STEP_DEG=3.,
            HANDLE_FOLLOW_MOVE=(lambda point,q,arm:self.precise_hand_pose(point,q,arm,open_fingers=False)),
            PRESERVED_PAYLOAD_CONTACT=(lambda:all(self.payload_contact(obj) for obj in self.held)),
            HANDLE_DOCK=(self.dock_receiver_handle if self.held and (
                         (self.task.TASK_KEY=='Task_26_door_bbottle' and number==33)
                         or (self.task.TASK_KEY=='Task_32_drawer_snack_drawer' and number==26)) else None),
            HORIZONTAL_ALONG_OBJECT=number==0 and 'potato' in movable)
        if reference is not None:
            module.REFERENCE = reference
        oracle_motions.install(StageBackend(self,milestone),module,motion_tools,self.record)
        tc.ALLOWED_GRASP_ARMS=module.FREE_ARMS

    def dock_receiver_handle(self,obj,point,angle_offset=0.,axis=None):
        """Keep the payload on its side while aligning the free shoulder."""
        free=tuple(a for a in (0,1) if a not in self.payload_arms())
        if len(free)!=1:return False
        base=np.asarray(self.tools['get_robot_position']()[0])
        point=np.asarray(point)
        heading=math.atan2(point[1]-base[1],point[0]-base[0])+angle_offset
        if (getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_32_drawer_snack_drawer'
                and axis is not None):
            heading=math.atan2(float(axis[1]),float(axis[0]))
        return self.navigate(obj,shoulder_arm=free[0],dock_point=point,
                             approach_heading=heading,dock_distances=(.48,.54,.60,.68))

    def prepare(self, preserve=()):
        if (self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                and getattr(self,'_closed_target_NAV_prepared',False)
                and not self.held and not self.support_arms()
                and self.motion_goal_done('close_target')):
            from guarded_closed_target_cleanup import tuck
            if not tuck(self):raise RuntimeError('Actual closed-target guarded NAV preparation failed')
            return
        if (self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                and getattr(self,'_source_empty_NAV_prepared',False)
                and not self.held and not self.support_arms()
                and self.source_accessible('open_source')):
            from guarded_empty_source_open import tuck
            for arm in(0,1):self.tools['open_gripper'](arm=arm)
            if not tuck(self):raise RuntimeError('Actual guarded source NAV preparation failed')
            return
        preserve=set(preserve)|self.support_arms()|self.payload_arms()
        for arm in (0,1):
            if arm not in preserve:
                self.tools['open_gripper'](arm=arm)
                if self.held:self.safe_free_home(arm)
                else:self.tools['goto_home_joint_position'](arm=arm,max_steps=300,settle_steps=10)

    def safe_free_home(self,arm):
        """Plan the free arm home around the other hand's actual payload."""
        if arm in self.payload_arms()|self.support_arms():return False
        from robolab.core.motion.lift2_model import Lift2Kinematics,LIFT2_NAVIGATION_ARM_HOME
        if not all(self.payload_contact(obj) for obj in self.held):return False
        joints=self.tools['get_current_joint_positions']()
        pose=Lift2Kinematics().forward(arm,np.asarray(LIFT2_NAVIGATION_ARM_HOME),float(joints[3]))
        position,quaternion,_=self.backend.get_base_pose_world()
        base=Rotation.from_quat(tc.to_xyzw(quaternion))
        point=np.asarray(position)+base.apply(pose[:3,3])
        orientation=(base*Rotation.from_matrix(pose[:3,:3])).as_quat()
        reached=bool(self.tools['move_hand']((point,orientation),arm=arm,allow_lift=False))
        if not reached and self.unhook_closed_source(arm):
            reached=bool(self.tools['move_hand']((point,orientation),arm=arm,allow_lift=False))
        contact=all(self.payload_contact(obj) for obj in self.held)
        self.event('free_arm_planned_home',arm=arm,planner_reached=reached,
                   payload_contact_after=contact,shared_lift_fixed=True)
        return reached and contact

    def unhook_closed_source(self,arm):
        """Back the opened free hand out of a closed drawer before moving base."""
        if (getattr(getattr(self,'task',None),'TASK_KEY',None)!='Task_32_drawer_snack_drawer'
                or not self.held or arm in self.payload_arms()|self.support_arms()):return False
        closing=next((n for n,s in self.task.STAGES.items()if s['kind']=='close'
                      and s['object']=='source_drawer'),None)
        if closing is None or not self.motion_goal_done(closing):return False
        self.tools['open_gripper'](arm=arm)
        if not all(self.payload_contact(obj) for obj in self.held):return False
        current,q=self.tools['get_current_eef_pose'](arm=arm);current=np.asarray(current)
        direction=-Rotation.from_quat(q).apply([1.,0.,0.])
        for step in range(1,8):
            if not all(self.payload_contact(obj) for obj in self.held):return False
            reached=self.precise_open_hand_pose(current+.14*step/7*direction,q,arm)
            contact=all(self.payload_contact(obj) for obj in self.held)
            self.event('closed_source_free_hand_unhook',arm=arm,step=step,segments=7,
                       motion_reached=bool(reached),payload_contact_after=contact,shared_lift_fixed=True)
            if not reached or not contact:return False
        actual,_=self.tools['get_current_eef_pose'](arm=arm)
        return float((np.asarray(actual)-current)@direction)>=.12

    def near(self, name, anchor=None):
        from robolab.tasks.combo_skill_tasks.evaluation import navigation_near
        return bool(navigation_near(self.world,name,anchor=anchor)[0])

    def tuck_box_for_transport(self):
        """Carry the end-pinched long box with a compact, closed hand."""
        return self.tuck_payload('biscuit')

    def tuck_payload(self,obj):
        """Retract a held payload without changing the carriage or fingers."""
        from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
        if obj not in self.held:return False
        arm=self.held[obj]['arm'];start=4+6*arm
        current=np.asarray(self.tools['get_current_joint_positions'](),dtype=float)
        initial=current[start:start+6].copy();goal=np.asarray(LIFT2_NAVIGATION_ARM_HOME)
        segments=max(1,math.ceil(float(np.max(np.abs(goal-initial)))/.12))
        before=self.geometry(obj)['position'].copy()
        for step in range(1,segments+1):
            if not self.payload_contact(obj):return False
            command=current.copy();command[start:start+6]=initial+(goal-initial)*step/segments
            reached=bool(self.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=6))
            actual=np.asarray(self.tools['get_current_joint_positions'](),dtype=float)
            error=float(np.max(np.abs(actual[start:start+6]-command[start:start+6])))
            contact=self.payload_contact(obj)
            self.event('box_transport_tuck_step' if obj=='biscuit' else 'fixture_payload_tuck_step',object=obj,arm=arm,step=step,segments=segments,
                       tool_reached=reached,actual_arm_error_rad=error,payload_contact_after=contact,
                       shared_lift_target_m=float(command[3]),shared_lift_actual_m=float(actual[3]))
            if not contact or error>.035:return False
        self.event('box_transport_tucked' if obj=='biscuit' else 'fixture_payload_tucked',object=obj,arm=arm,before_center=before,
                   after_center=self.geometry(obj)['position'],fingers_opened=False)
        return True

    def compact_payload_for_drawer_closure(self,obj):
        """Clear the source before lowering the carriage for the free hand."""
        held=self.held[obj]
        if held.get('drawer_closure_compact'):return self.payload_contact(obj)
        if not held.get('source_cleared'):
            result=self.tools['navigate_relative'](forward_m=-.18)
            contact=self.payload_contact(obj)
            self.event('drawer_closure_source_clearance',object=obj,result=result,contact_after=contact)
            if not result.get('success') or not contact:return False
            held['source_cleared']=True
        if not self.tuck_payload(obj):return False
        initial=float(self.tools['get_current_joint_positions']()[3]);target=min(initial,.10)
        segments=max(1,math.ceil((initial-target)/.025))
        for step in range(1,segments+1):
            if not self.payload_contact(obj):return False
            desired=initial+(target-initial)*step/segments
            reached=bool(self.tools['move_lift'](desired))
            actual=float(self.tools['get_current_joint_positions']()[3])
            contact=self.payload_contact(obj)
            self.event('drawer_closure_carriage_step',object=obj,target_m=desired,actual_m=actual,
                       tool_reached=reached,contact_after=contact)
            if not contact or abs(actual-desired)>.01:return False
        held['drawer_closure_compact']=True
        held.pop('delivery_prepared',None)
        return True

    def compact_payload_without_rotation(self,obj):
        """Retract a vertical pinch along a checked, fixed-orientation path."""
        from fast_planning_ik import FastPlanningKinematics
        hold=self.held[obj];arm=hold['arm']
        if not self.payload_contact(obj):return False
        if not hold.get('receiver_clearance_retreated'):
            result=self.tools['navigate_relative'](forward_m=-.15)
            contact=self.payload_contact(obj)
            self.event('receiver_parking_clearance',object=obj,result=result,contact_after=contact)
            if not result.get('success') or not contact:return False
            hold['receiver_clearance_retreated']=True
        origin,base_q,_=self.backend.get_base_pose_world()
        rotation=Rotation.from_quat(tc.to_xyzw(base_q))
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        local=rotation.inv().apply(np.asarray(current)-np.asarray(origin))
        canonical=hold.get('carrier_orientation_in_base_xyzw')
        if canonical is None:
            self.remember_carrier_orientation(obj)
            canonical=hold['carrier_orientation_in_base_xyzw']
        orientation=Rotation.from_quat(canonical)
        full=np.asarray(self.tools['get_current_joint_positions'](),dtype=float)
        kin=FastPlanningKinematics();start=4+6*arm;side=1. if arm==0 else -1.
        for forward,lateral,rise in ((.30,.35,0.),(.30,.40,0.),(.35,.35,.04),(.35,.40,0.)):
            goal=np.array([forward,side*lateral,local[2]+rise])
            count=max(1,math.ceil(float(np.linalg.norm(goal-local))/.015))
            previous=full[start:start+6].copy();failure=None
            for fraction in np.linspace(1/count,1.,count):
                target=np.eye(4);target[:3,:3]=orientation.as_matrix()
                target[:3,3]=local+(goal-local)*fraction
                try:
                    solution=kin.solve(arm,target,previous,float(full[3]),
                        position_tolerance=.002,orientation_tolerance_degrees=3.)
                except RuntimeError as error:
                    failure=str(error);break
                if np.max(np.abs(solution-previous))>.4:
                    failure='Arm branch jump exceeds0.4rad';break
                previous=solution
            self.event('receiver_compact_path_probe',object=obj,target_tcp_in_base=goal,
                       all_waypoints_feasible=failure is None,failure=failure,
                       fixed_lift_m=float(full[3]),collision_checked=False)
            if failure is not None:continue
            reached=self.move_tcp(np.asarray(origin)+rotation.apply(goal),arm,step=.015,payload=obj)
            contact=self.payload_contact(obj)
            self.event('receiver_compact_translation',object=obj,motion_reached=bool(reached),
                       contact_after=contact,orientation_changed=False)
            # A failed physical move invalidates this preflight's initial pose.
            return bool(reached and contact)
        return False

    def lower_receiver_working_height(self,height):
        """Lower parked payloads while keeping both arm postures and contact."""
        if not self.held:return False
        initial=float(self.tools['get_current_joint_positions']()[3]);target=min(initial,float(height))
        segments=max(1,math.ceil((initial-target)/.025))
        for step in range(1,segments+1):
            if not all(self.payload_contact(obj) for obj in self.held):return False
            desired=initial+(target-initial)*step/segments
            reached=bool(self.tools['move_lift'](desired))
            actual=float(self.tools['get_current_joint_positions']()[3])
            contact=all(self.payload_contact(obj) for obj in self.held)
            self.event('receiver_working_height',target_m=desired,actual_m=actual,
                       tool_reached=reached,payload_contact_after=contact)
            if not contact or abs(actual-desired)>.01:return False
        return True

    def navigate(self, name, anchor=None, shoulder_arm=None,approach_heading=None,dock_distances=None,angle_offsets=None,dock_point=None,
                 heading_offsets=(0.,),pose_filter=None):
        obj = self.geometry(name)
        if dock_point is not None:obj=dict(obj,position=np.asarray(dock_point))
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
            if (self.task.TASK_KEY=='Task_31_biscuit_table' and self.held
                    and not self.tuck_box_for_transport()):return False
            if self.task.TASK_KEY=='Task_33_table_drink_snack_door' and 'drink' in self.held:
                if not self.tuck_payload('drink'):return False
                held=self.held['drink'];held.pop('delivery_prepared',None)
                self.remember_carrier_orientation('drink')
                self.event('room_transport_orientation',object='drink',
                           carrier_orientation_in_base_xyzw=held['carrier_orientation_in_base_xyzw'])
            destinations=[target_room+'.transfer']
            if (self.task.TASK_KEY=='Task_34_fenda_redbull_trashcan'
                    and target_room=='bedroom' and source_room=='dining_room'):
                destinations=['living_room.transfer','bedroom.transfer']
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
                if (self.task.TASK_KEY=='Task_33_table_drink_snack_door' and 'drink' in self.held
                        and not self.payload_contact('drink')):
                    self.event('room_route_payload_contact_lost',object='drink',destination=destination)
                    return False
            base,_,yaw=self.tools['get_robot_position']()
            base=np.asarray(base)
        angle=(float(approach_heading)+math.pi if approach_heading is not None
               else math.atan2(base[1]-obj['position'][1],base[0]-obj['position'][0]))
        inside_delivery=bool(self.held) and any(s['kind']=='place' and s['target']==name and s['mode']=='inside' and s['object'] in self.held for s in self.task.STAGES.values())
        distances=dock_distances or ((.70,.66,.74,.60,.54,.48) if inside_delivery else (.48,.54,.60,.68,.76,.90))
        for distance in distances:
            for offset in (angle_offsets if angle_offsets is not None else (0.,.26,-.26,.52,-.52,1.05,-1.05,math.pi/2,-math.pi/2,math.pi)):
                for heading_offset in heading_offsets:
                    theta=angle+offset
                    xy=obj['position'][:2]+distance*np.array([math.cos(theta),math.sin(theta)])
                    heading=math.atan2(obj['position'][1]-xy[1],obj['position'][0]-xy[0])+heading_offset
                    if shoulder_arm is not None:
                        left=np.array([-math.sin(heading),math.cos(heading)])
                        xy-= (.22 if shoulder_arm==0 else -.22)*left
                    goal=[*xy,heading]
                    if not self.backend.navigation_pose_is_reachable(goal,footprint_scope='body',yaw_bins=8):continue
                    if pose_filter is not None and not pose_filter(goal):continue
                    prepared=self.backend._prepared_navigation_plan
                    route={'success':True,'goal_pose_world_xyyaw':goal,'footprint_scope':'body',
                           'footprint_joint_positions':prepared['joint_positions'].tolist()}
                    result=self.tools['navigate_to_pose'](route)
                    self.event('navigate',object=name,goal=goal,result=result,held_objects=list(self.held))
                    if result.get('requested_goal_reached'):
                        self.backend._settle_robot(3)
                        return self.near(name,anchor=predicate_anchor)
                    if result.get('distance_from_requested_goal_m',1.)<.10:
                        result=self.tools['navigate_to_pose'](goal)
                        return bool(result.get('requested_goal_reached')) and self.near(name,anchor=predicate_anchor)
                    return False
        self.event('navigation_failure',object=name,reason='no_reachable_dock')
        return False

    def alternate_box_source_retreat(self,obj):
        """Leave an angled pickup dock when straight backing is obstructed."""
        if not self.payload_contact(obj):return False
        base,_,_=self.tools['get_robot_position']()
        radial=np.asarray(base)[:2]-self.geometry(obj)['position'][:2]
        norm=float(np.linalg.norm(radial))
        if norm<.05:return False
        radial/=norm
        for angle in (0.,30.,-30.,60.,-60.):
            if not self.payload_contact(obj):return False
            theta=math.radians(angle);c,s=math.cos(theta),math.sin(theta)
            direction=np.array([c*radial[0]-s*radial[1],s*radial[0]+c*radial[1]])
            base,_,yaw=self.tools['get_robot_position']();base=np.asarray(base)
            delta=.18*direction;goal=[*(base[:2]+delta),float(yaw)]
            free=bool(self.backend.navigation_pose_is_free(goal,footprint_scope='body'))
            self.event('box_source_retreat_probe',object=obj,angle_from_outward_deg=angle,
                       goal=goal,body_goal_free=free)
            if not free:continue
            result=self.tools['navigate_relative'](
                forward_m=float(delta@np.array([math.cos(yaw),math.sin(yaw)])),
                lateral_m=float(delta@np.array([-math.sin(yaw),math.cos(yaw)])))
            contact=self.payload_contact(obj)
            self.event('box_source_retreat_alternative',object=obj,result=result,
                       angle_from_outward_deg=angle,payload_contact_after=contact,
                       heading_changed=False)
            if not contact:return False
            if result.get('success'):return True
        return False

    def navigate_stage(self, name, spec):
        deliveries={s['object'] for s in self.task.STAGES.values() if s['kind']=='place'
                    and s['target']==spec['object'] and s['object'] in self.held}
        if deliveries:
            for obj in deliveries:
                held=self.held[obj]
                if not self.prepare_delivery(obj,spec['object']): return False
                if not held.get('source_cleared'):
                    result=self.tools['navigate_relative'](forward_m=-.18)
                    self.event('source_clearance',object=obj,result=result)
                    if not result.get('success'):
                        if (getattr(self.task,'TASK_KEY',None)!='Task_31_biscuit_table'
                                or not self.alternate_box_source_retreat(obj)):return False
                    held['source_cleared']=True
        aligned_arm=None
        if len(deliveries)==1:
            payload=next(iter(deliveries));hold=self.held[payload]
            mode=next(s['mode'] for s in self.task.STAGES.values() if s['kind']=='place' and s['object']==payload)
            top_drawer=(getattr(self.task,'TASK_KEY',None)=='Task_32_drawer_snack_drawer'
                        and mode=='inside' and self.top_entry(spec['object']))
            if (mode in ('surface','tray')or top_drawer)and not hold.get('bimanual'):aligned_arm=hold['arm']
        ok=self.navigate(spec['object'],anchor=spec.get('anchor'),shoulder_arm=aligned_arm)
        self.backend._settle_robot(3)
        return ok and self.done(name)

    def joint_stage(self, name, spec):
        from robolab.tasks.single_skill_tasks.common import joint_reference
        obj=spec['object']; fixed,path,closed=self.task.JOINTS[obj]
        ref=joint_reference(self.task.SCENE_PATH,path,closed)
        is_open=spec['kind']=='open'
        if (self.task.TASK_KEY=='Task_32_drawer_snack_drawer' and obj=='source_drawer'
                and is_open and not self.held):
            from guarded_empty_source_open import open_source
            return open_source(self,name,spec)
        keep_source=(is_open and not ref.revolute and self.task.TASK_KEY in
                     ('Task_25_drawer_apple_basket','Task_32_drawer_snack_drawer')
                     and any(s['kind']=='grasp' and name in s.get('after',()) for s in self.task.STAGES.values()))
        receiver_task=self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door')
        keep_receiver=is_open and receiver_task and bool(self.held)
        keep_target=(not is_open and self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
            and obj=='target_drawer' and getattr(self,'_hold_released_target_drawer',False))
        previous=getattr(self,'receiver_door_hold',None)
        if not is_open:
            # Closing a source drawer must not sweep its front panel through
            # a payload that only cleared the native3cm pickup milestone.
            for payload in list(self.held):
                pickup=next(s for s in self.task.STAGES.values() if s['kind']=='grasp' and s['object']==payload)
                if any(self.task.STAGES[n]['kind']=='open' and self.task.STAGES[n]['object']==obj
                       for n in pickup.get('after',())):
                    destination=next(s['target'] for s in self.task.STAGES.values() if s['kind']=='place' and s['object']==payload)
                    if not self.prepare_delivery(payload,destination):return False
                    if (self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                            and not self.compact_payload_for_drawer_closure(payload)):return False
        if keep_receiver and previous and previous['object']==obj and self.contact_on(previous['arm'],obj,require_closed=True) and self.receiver_live_open(name):
            self.redock_receiver_guard(name,spec)
            self.backend._settle_robot(6)
            self.event('receiver_support_reused',stage=name,milestone_reached=self.done(name))
            return self.done(name)
        if is_open and receiver_task and self.held:
            self.receiver_door_hold=None
            for payload,held in self.held.items():
                if not self.prepare_delivery(payload,fixed):return False
                if not held.get('source_cleared'):
                    result=self.tools['navigate_relative'](forward_m=-.18)
                    if not result.get('success'):return False
                    held['source_cleared']=True
                if not held.get('receiver_parked') and not self.park_receiver_payload(payload,fixed):return False
            if (self.task.TASK_KEY=='Task_26_door_bbottle'
                    and not self.lower_receiver_working_height(.30)):return False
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
        if is_open and self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):amount=80.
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
            if a not in self.payload_arms())) if (keep_receiver or keep_target) else None)
        try:
            if number in (33,35,38,40):
                reached=tc.swing_door(generic,amount,arm=arm,direction=1. if is_open else -1.)
            elif is_open: reached=tc.pull_open(generic,amount,arm=arm)
            else: reached=tc.push_closed(generic,amount,arm=arm)
        finally:
            self._joint_support_goal=None
        self.backend._settle_robot(12)
        physical=self.motion_goal_done(name)
        if (physical and not is_open and self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                and obj=='target_drawer' and not self.held):
            from guarded_closed_target_cleanup import cleanup
            return cleanup(self,name,spec)
        if keep_source:
            # These source sliders have zero authored drive stiffness. A
            # closed hand is unnecessary once the real opening is exposed;
            # retract the open fingers before homing across the drawer lip.
            self.source_drawer_hold=None
            for free in (a for a in (0,1) if a not in self.payload_arms()):
                if self.contact_on(free,obj,require_closed=True):
                    self.tools['open_gripper'](arm=free)
                    point,q=self.tools['get_current_eef_pose'](arm=free)
                    self.move_tcp(np.asarray(point)-.12*Rotation.from_quat(q).apply([1.,0.,0.]),free)
            self.prepare()
            physical=self.source_accessible(name)
            self.event('source_drawer_released',object=obj,actual_accessible_opening=physical,
                       drive_stiffness=0.,manual_access_threshold_m=.14)
            if (physical and self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                    and not self.done(name) and spec.get('near')):
                guard_reached=self.redock_closed_source_guard(name,spec)
                self.backend._settle_robot(6)
                physical=self.source_accessible(name)
                self.event('source_open_guard_redock',stage=name,guard_reached=bool(guard_reached),
                    actual_accessible_opening=physical,original_milestone_reached=self.done(name),
                    free_hands_released_and_prepared=True,original_near_guard_unchanged=True)
            self.event('joint_result',stage=name,object=obj,motion_reached=bool(reached),
                       physical_goal_reached=physical,milestone_reached=self.done(name))
            return bool(physical and self.done(name))
        # The reused policy may select either free arm. Release every free
        # hand, rather than assuming it kept the requested arm throughout.
        support_arm=next((a for a in (0,1) if a not in {h['arm'] for h in self.held.values()}
                          and self.contact_on(a,obj,require_closed=True)),None) if (
                              (keep_source or keep_receiver) and physical or keep_target) else None
        if support_arm is not None:
            if keep_source:self.source_drawer_hold={'object':obj,'arm':support_arm,'stage':name}
            else:self.receiver_door_hold={'object':obj,'arm':support_arm}
            self.event('source_drawer_supported' if keep_source else 'receiver_door_supported',object=obj,arm=support_arm)
        else:
            self.prepare(preserve=[h['arm'] for h in self.held.values()])
        if physical and not self.done(name) and spec.get('near'):
            if keep_target:
                # Placement can still be pending while closing has physically
                # finished. Do not move the chassis against a real handle grip.
                self.event('closed_target_guard_while_held',stage=name,
                    original_near=self.near(self.task.STAGES[spec['near']]['object']),
                    original_milestone_reached=self.done(name))
            elif getattr(self,'receiver_door_hold',None):self.redock_receiver_guard(name,spec)
            elif (self.task.TASK_KEY=='Task_32_drawer_snack_drawer'
                  and not is_open and self.held):self.redock_closed_source_guard(name,spec)
            else:self.navigate(self.task.STAGES[spec['near']]['object'])
            self.backend._settle_robot(6)
        self.event('joint_result',stage=name,object=obj,motion_reached=bool(reached),
                   physical_goal_reached=physical,milestone_reached=self.done(name))
        if keep_target:
            self.event('closed_target_actual_handle_hold',object=obj,arm=support_arm,
                physical_close=physical,original_native_close=self.done(name),
                fixture_contact_observed=support_arm is not None)
            return bool(physical and support_arm is not None)
        return bool(physical and self.done(name) and support_arm is not None) if keep_source or keep_receiver else self.done(name)

    def redock_closed_source_guard(self,name,spec):
        """Acquire the native arrival radius with minimal closed-hand motion."""
        visit=self.task.STAGES[spec['near']];target=visit['object']
        anchor=(self.task.REFERENCES['navigation_anchors'][target]
                if visit.get('anchor')=='initial' else None)
        for step in range(20):
            if not all(self.payload_contact(obj) for obj in self.held):return False
            if self.near(target,anchor=anchor):return True
            base,_,yaw=self.tools['get_robot_position']();base=np.asarray(base)
            delta=self.geometry(target)['position'][:2]-base[:2]
            delta*=min(1.,.025/max(float(np.linalg.norm(delta)),1e-9))
            if not self.backend.navigation_pose_is_free([*(base[:2]+delta),float(yaw)],footprint_scope='body'):return False
            result=self.tools['navigate_relative'](
                forward_m=float(delta@np.array([math.cos(yaw),math.sin(yaw)])),
                lateral_m=float(delta@np.array([-math.sin(yaw),math.cos(yaw)])))
            contact=all(self.payload_contact(obj) for obj in self.held)
            self.event('source_close_guard_redock',stage=name,step=step+1,result=result,
                       payload_contact_after=contact,heading_changed=False,
                       original_near_guard_reached=self.near(target,anchor=anchor))
            if not result.get('success') or not contact:return False
        return self.near(target,anchor=anchor)

    def redock_receiver_guard(self,name,spec):
        """Acquire the original near guard without releasing an opened door."""
        if not spec.get('near'):return self.done(name)
        target=self.task.STAGES[spec['near']]['object'];hold=self.receiver_door_hold
        point,q=self.receiver_support_pose()
        from robolab.core.motion.lift2_model import Lift2Kinematics
        kin=Lift2Kinematics()
        for _ in range(36):
            if not self.contact_on(hold['arm'],hold['object'],require_closed=True):return False
            if not self.receiver_live_open(name):return False
            if self.near(target):return True
            base,_,yaw=self.tools['get_robot_position']();base=np.asarray(base).copy()
            toward=self.geometry(target)['position'][:2]-base[:2]
            toward*=min(1.,.025/max(float(np.linalg.norm(toward)),1e-9))
            full=np.asarray(self.tools['get_current_joint_positions']()).copy()
            origin,base_q,_=self.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(base_q))
            chosen=None
            for turn in (0.,math.pi/6,-math.pi/6,math.pi/3,-math.pi/3,math.pi/2,-math.pi/2):
                c,s=math.cos(turn),math.sin(turn)
                direction=np.array([[c,-s],[s,c]])@toward
                goal=base[:2]+direction
                if not self.backend.navigation_pose_is_free([*goal,yaw],footprint_scope='body'):continue
                frame=np.asarray(origin).copy();frame[:2]=goal
                pose=np.eye(4);pose[:3,3]=rotation.inv().apply(point-frame)
                pose[:3,:3]=(rotation.inv()*Rotation.from_quat(q)).as_matrix()
                try:
                    kin.solve(hold['arm'],pose,full[4+6*hold['arm']:10+6*hold['arm']],float(full[3]),
                              position_tolerance=.003,orientation_tolerance_degrees=3.)
                except RuntimeError:continue
                chosen=direction;break
            if chosen is None:
                self.event('receiver_guard_no_reachable_support_step',stage=name,world_handle_anchor=point)
                return False
            direction=chosen
            result=self.tools['navigate_relative'](forward_m=float(direction@np.array([math.cos(yaw),math.sin(yaw)])),
                       lateral_m=float(direction@np.array([-math.sin(yaw),math.cos(yaw)])))
            reached=self.precise_hand_pose(point,q,hold['arm'],open_fingers=False,position_limit=.010)
            after,_,_=self.tools['get_robot_position']()
            moved=float(np.linalg.norm(np.asarray(after)[:2]-np.asarray(base)[:2]))
            self.event('receiver_guard_redock',stage=name,navigation_reached=bool(result.get('success')),
                       fixed_handle_tcp_reached=bool(reached),actual_base_translation_m=moved,
                       original_near_guard_reached=self.near(target),world_handle_anchor=point,
                       named_handle_contact_after=self.contact_on(hold['arm'],hold['object'],require_closed=True))
            if not result.get('success') or not reached:return False
            if moved<.003 and not self.near(target):return False
        return (self.near(target) and self.contact_on(hold['arm'],hold['object'],require_closed=True)
                and self.receiver_live_open(name))

    def receiver_support_pose(self):
        hold=self.receiver_door_hold
        if 'world_handle_anchor' not in hold:
            point,q=self.tools['get_current_eef_pose'](arm=hold['arm'])
            hold['world_handle_anchor']=(np.asarray(point).copy(),np.asarray(q).copy())
        point,q=hold['world_handle_anchor']
        return np.asarray(point).copy(),np.asarray(q).copy()

    @staticmethod
    def closed_receiver_inward(receiver,door,reference):
        fixed_r=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz']))
        live_r=Rotation.from_quat(tc.to_xyzw(door['quaternion_wxyz']))
        closed_r=fixed_r*Rotation.from_quat(tc.to_xyzw(reference['closed_quaternion']))
        offset=live_r.inv().apply(door['position']-door['root'])
        closed_center=receiver['root']+fixed_r.apply(reference['closed_position'])+closed_r.apply(offset)
        inward=receiver['position']-closed_center;inward[2]=0.
        length=float(np.linalg.norm(inward))
        return inward/length if length>.02 else None

    def park_receiver_payload(self,obj,target):
        hold=self.held[obj]
        if (getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_29_potato_plate_microwave'
                and obj=='potato'):
            if not hold.get('receiver_compact'):
                if not self.compact_payload_without_rotation(obj):return False
                hold['receiver_compact']=True
            contact=self.payload_contact(obj)
            self.event('receiver_payload_parking',object=obj,target=target,motion_reached=contact,
                       strategy='fixed_orientation_translation',actual_center=self.geometry(obj)['position'])
            if contact:hold['receiver_parked']=True
            return contact
        if 'receiver_parking_goals' not in hold:
            live=self.geometry(obj);receiver=self.geometry(target)
            _,_,yaw=self.tools['get_robot_position']()
            left=np.array([-math.sin(yaw),math.cos(yaw),0.])
            goals=[]
            # A vertical floor grasp may not reach the original high park.
            # Lower alternatives add lateral separation from the free hand.
            for rise,side in ((.20,.08),(.14,.12),(.08,.16)):
                point=live['position'].copy();point[2]=max(point[2],receiver['position'][2]+rise)
                point+=(side if hold['arm']==0 else -side)*left
                goals.append(point)
            hold['receiver_parking_goals']=goals
        for point in hold['receiver_parking_goals']:
            if not self.payload_contact(obj):return False
            parked=self.object_center_to(obj,point)
            self.event('receiver_payload_parking',object=obj,target=target,motion_reached=parked,desired_center=point)
            if parked:
                hold['receiver_parked']=True
                return True
        return False

    def receiver_inward(self,target):
        opening=next((s for s in self.task.STAGES.values() if s['kind']=='open' and s['fixed']==target),None)
        if opening is None:return None
        return self.closed_receiver_inward(self.geometry(target),self.geometry(opening['object']),
                                          self.task.REFERENCES[opening['object']])

    def redock_for_insertion(self,obj,desired):
        """Keep the door's real TCP while bringing the payload target into reach."""
        hold=getattr(self,'receiver_door_hold',None)
        if not hold:return True
        from fast_planning_ik import FastPlanningKinematics
        kin=FastPlanningKinematics()
        arm=self.held[obj]['arm']
        tolerance=.004 if self.task.TASK_KEY=='Task_29_potato_plate_microwave' else .002
        for attempt in range(17):
            if not self.payload_contact(obj) or not self.contact_on(hold['arm'],hold['object'],require_closed=True):return False
            current,q=self.tools['get_current_eef_pose'](arm=arm)
            target=np.asarray(current)+np.asarray(desired)-self.geometry(obj)['position']
            origin,base_q,_=self.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(base_q))
            canonical=self.held[obj].get('carrier_orientation_in_base_xyzw')
            orientation=(rotation*Rotation.from_quat(canonical))if canonical is not None else Rotation.from_quat(q)
            full=np.asarray(self.tools['get_current_joint_positions'](),dtype=float)
            pose=np.eye(4);pose[:3,3]=rotation.inv().apply(target-np.asarray(origin))
            pose[:3,:3]=(rotation.inv()*orientation).as_matrix()
            try:
                kin.solve(arm,pose,full[4+6*arm:10+6*arm],float(full[3]),
                          position_tolerance=tolerance,orientation_tolerance_degrees=3.)
                self.event('receiver_insertion_dock',object=obj,steps=attempt,target_ik_feasible=True,
                           original_model_position_tolerance_m=tolerance,fixed_lift_m=float(full[3]))
                return True
            except RuntimeError as error:
                self.event('receiver_insertion_ik_probe',object=obj,step=attempt,error=str(error))
            if attempt==16:return False
            fixed_point,fixed_q=self.receiver_support_pose()
            base,_,yaw=self.tools['get_robot_position']()
            direction=np.asarray(desired)[:2]-np.asarray(base)[:2]
            direction*=min(1.,.025/max(float(np.linalg.norm(direction)),1e-9))
            chosen=None
            for angle in (0.,30.,-30.,60.,-60.):
                theta=math.radians(angle);c,s=math.cos(theta),math.sin(theta)
                delta=np.array([c*direction[0]-s*direction[1],s*direction[0]+c*direction[1]])
                goal=np.asarray(base)[:2]+delta
                if not self.backend.navigation_pose_is_free([*goal,float(yaw)],footprint_scope='body'):continue
                frame=np.asarray(origin).copy();frame[:2]=goal
                fixture=np.eye(4);fixture[:3,3]=rotation.inv().apply(np.asarray(fixed_point)-frame)
                fixture[:3,:3]=(rotation.inv()*Rotation.from_quat(fixed_q)).as_matrix()
                try:
                    kin.solve(hold['arm'],fixture,full[4+6*hold['arm']:10+6*hold['arm']],float(full[3]),
                              position_tolerance=.003,orientation_tolerance_degrees=3.)
                except RuntimeError:continue
                chosen=delta;break
            if chosen is None:
                self.event('receiver_insertion_no_support_step',object=obj,step=attempt)
                return False
            direction=chosen
            result=self.tools['navigate_relative'](forward_m=float(direction@np.array([math.cos(yaw),math.sin(yaw)])),
                       lateral_m=float(direction@np.array([-math.sin(yaw),math.cos(yaw)])))
            reached=self.precise_hand_pose(fixed_point,fixed_q,hold['arm'],open_fingers=False,position_limit=.010)
            contact=self.payload_contact(obj)
            fixture_contact=self.contact_on(hold['arm'],hold['object'],require_closed=True)
            self.event('receiver_insertion_base_step',object=obj,navigation_reached=bool(result.get('success')),
                       fixed_handle_tcp_reached=bool(reached),payload_contact_after=contact,
                       named_handle_contact_after=fixture_contact)
            if not result.get('success') or not reached or not contact or not fixture_contact:return False
        return False

    def grasp_stage(self, name, spec):
        obj=spec['object']
        source_stage=next((n for n in spec.get('after',()) if self.task.STAGES[n]['kind']=='open'
                          and not self.task.REFERENCES[self.task.STAGES[n]['object']]['revolute']),None)
        if source_stage and self.task.TASK_KEY in ('Task_25_drawer_apple_basket','Task_32_drawer_snack_drawer'):
            if not self.source_accessible(source_stage):
                if not self.joint_stage(source_stage,self.task.STAGES[source_stage]):return False
        source_held=bool(getattr(self,'source_drawer_hold',None))
        self.prepare(preserve=[h['arm'] for h in self.held.values()])
        floor_pickup=float(self.geometry(obj)['corners'][:,2].min())<.25
        floor_potato=floor_pickup and obj=='potato'
        low_table=(self.task.TASK_KEY in ('Task_33_table_drink_snack_door','Task_34_fenda_redbull_trashcan')
                   and float(self.geometry(obj)['position'][2])<.60)
        pickup_lift=.05 if floor_pickup or low_table else .40 if obj=='biscuit' else .30
        if source_stage and self.task.TASK_KEY=='Task_32_drawer_snack_drawer':
            # The exposed contents have35mm clearance from a vertical open
            # hand to the roof. Horizontal fingers intersect the front panel.
            pickup_lift=.30
        preferred_arm=1 if floor_potato else 0
        if not source_held:
            self.tools['move_lift'](pickup_lift)
            if floor_potato:
                self.motion_policy(0,{obj:self.task.MOVABLE[obj]},dict(self.task.TARGETS),name)
                center,jaw,axis,width=self.mesh_box_grasp_frame(tc.geometry_of(obj)['points'])
                self.event('floor_mesh_grasp_frame',object=obj,center=center,jaw=jaw,long_axis=axis,width_m=width)
                if not self.navigate(obj,shoulder_arm=preferred_arm,approach_heading=math.atan2(axis[1],axis[0]),
                                     dock_distances=(.48,.56,.40),angle_offsets=(0.,math.pi)):return False
            elif not (obj=='biscuit' and self.task.TASK_KEY=='Task_31_biscuit_table'):
                if not self.navigate(obj,shoulder_arm=preferred_arm):return False
        placement=next(s for s in self.task.STAGES.values() if s['kind']=='place' and s['object']==obj)
        side_entry=placement['mode']=='inside' and not self.top_entry(placement['target'])
        number=0 if side_entry else 1 if obj in ('banana','potato','apple') else 5
        self.motion_policy(number,{obj:self.task.MOVABLE[obj]},dict(self.task.TARGETS),name)
        if self.task.TASK_KEY=='Task_26_door_bbottle':tc.ALLOWED_GRASP_ARMS=(0,)
        tc.RECOVER_GRASP_FAILURE=True
        tc.RECOVER_GRASP_LIFT_HEIGHT=None if source_held else pickup_lift
        if obj=='biscuit':
            _,_,forward,width=self.mesh_box_grasp_frame(tc.geometry_of(obj)['points'])
            if width<.085:
                if not self.dock_box_grasp(obj,forward):return False
                preferred_arm=self._box_dock['arm']
                pickup_lift=self._box_dock['lift']
                self.tools['move_lift'](pickup_lift)
                tc.RECOVER_GRASP_LIFT_HEIGHT=pickup_lift
                tc.ALLOWED_GRASP_ARMS=(preferred_arm,)
                tc.PREFERRED_GRASP_TILT_DEG=90.-(0.,15.,30.,45.,60.,75.,90.)[self._box_dock['candidate']//2]
                tc.grasp_candidates=self.validated_box_candidates
                tc.MAX_GRASP_CANDIDATES=1
            self.event('box_actual_mesh_width',object=obj,minimum_horizontal_width_m=width,
                       nominal_pad_opening_m=.087996)
        if low_table:tc.grasp_candidates=self.low_table_candidates
        if obj=='banana':tc.grasp_candidates=self.banana_level_jaw_candidates
        if self.task.TASK_KEY=='Task_25_drawer_apple_basket' and obj=='apple':
            original_fruit_candidates=tc.grasp_candidates
            tc.grasp_candidates=lambda key:self.mesh_centered_candidates(key,original_fruit_candidates)
        drawer_contents=bool(source_stage and self.task.TASK_KEY=='Task_32_drawer_snack_drawer')
        if drawer_contents:tc.grasp_candidates=self.drawer_top_candidates
        if not low_table and ((self.task.TASK_KEY=='Task_27_banana_redbull_plate_basket' and obj=='redbull') or
                (self.task.TASK_KEY=='Task_26_door_bbottle' and obj=='drink') or
                (self.task.TASK_KEY=='Task_30_fenda_desk' and obj=='fanta') or
                (self.task.TASK_KEY=='Task_34_fenda_redbull_trashcan' and obj in ('fanta','redbull'))):
            original_can_candidates=tc.grasp_candidates
            tc.grasp_candidates=lambda key:self.upright_can_candidates(key,original_can_candidates)
        if floor_potato:
            tc.grasp_candidates=self.floor_potato_candidates
        if side_entry:
            tc.MAX_GRASP_CANDIDATES=4 if self.task.TASK_KEY=='Task_26_door_bbottle' else 2
        def measured_pose(key):
            position,quaternion=self.world.get_pose(key,env_id=0)
            return position.detach().cpu().numpy(),quaternion.detach().cpu().numpy()
        def linear_move(point,q,arm):
            if obj=='biscuit' or drawer_contents:return self.precise_open_hand_pose(point,q,arm)
            return tc.try_move_to(point,tc.to_wxyz(q),arm=arm,max_steps=80,settle_steps=6,include_lift=False)
        def safe_manual_grasp(pregrasp,grasp,key,arm=0):
            point,q=grasp;forward=Rotation.from_quat(q).apply([1.,0.,0.])
            clearance=.10 if side_entry else max(.08,float(self.geometry(key)['points'][:,2].max())-float(point[2])+.04)
            pregrasp=(np.asarray(point)-clearance*forward,q)
            staged_tools=self.tools
            finish=None
            if source_held or key=='biscuit' or drawer_contents:
                staged_tools=dict(self.tools)
                staged_tools['move_hand']=lambda pose,arm=arm,**kw:self.tools['move_hand'](pose,arm=arm,allow_lift=False)
            if source_held:
                finish=lambda pre,grasp,key,arm:self.grasp_with_fixed_support(pre,grasp,key,arm)
            elif key=='biscuit':
                finish=self.grasp_box_end
            return oracle_motions.staged_cup_grasp(pregrasp,grasp,key,arm,staged_tools,
                self.geometry,measured_pose,linear_move,self.record,finish_grasp=finish,
                staging_extra_height=0. if key in ('biscuit','banana') or drawer_contents or (
                    key=='apple' and self.task.TASK_KEY=='Task_25_drawer_apple_basket') else .08,
                staging_fallback=(lambda pose,selected:self.precise_open_hand_pose(pose[0],pose[1],selected)) if key=='biscuit' or drawer_contents
                    else (lambda pose,selected:tc.try_move_to(pose[0],tc.to_wxyz(pose[1]),
                        arm=selected,max_steps=100,settle_steps=8,include_lift=True)) if key=='banana' else None)
        tc.grasp_object=safe_manual_grasp
        if obj=='biscuit':
            if width<.085:held=None
            else:
                from bimanual import grasp_box
                held=grasp_box(self,obj,tc)
                if held is None:
                    self.event('grasp_failure',stage=name,object=obj,method='opposing_finger_tips')
                    return False
        else:held=None
        if held is None:
            free_arm=next(a for a in (preferred_arm,1-preferred_arm) if a not in self.support_arms())
            if obj=='banana':tc.MAX_GRASP_CANDIDATES=2
            held=tc._execute_grasp(obj,free_arm,prefer_top_down=not side_entry or low_table or floor_potato)
            if held is None and obj=='banana':
                tc.MAX_GRASP_CANDIDATES=4
                held=tc._execute_grasp(obj,free_arm,prefer_top_down=True)
        if held is None and obj=='biscuit' and width<.085:
            # A collision can defeat a kinematically valid dock. Try distinct
            # body poses, using only the precise pose actually screened there.
            # Other wrist tilts/rolls at the failed dock were never validated.
            for _ in range(2):
                self.prepare()
                if not self.dock_box_grasp(obj,forward):break
                preferred_arm=self._box_dock['arm'];pickup_lift=self._box_dock['lift']
                self.tools['move_lift'](pickup_lift)
                tc.RECOVER_GRASP_LIFT_HEIGHT=pickup_lift
                tc.ALLOWED_GRASP_ARMS=(preferred_arm,)
                held=tc._execute_grasp(obj,preferred_arm,prefer_top_down=True)
                if held is not None:break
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
        if self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):
            self.remember_carrier_orientation(obj)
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
        if not self.payload_contact(obj):
            self.event('lost_grasp',object=obj,before='pickup_height_verification')
            self.held.pop(obj)
            return False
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

    def mesh_centered_candidates(self,obj,fallback):
        """Keep grasp orientations while removing a cached-box centre bias."""
        pres,grasps=fallback(obj)
        center,_,_,_=self.mesh_box_grasp_frame(tc.geometry_of(obj)['points'])
        native=self.geometry(obj)['position'];shift=center-native
        self.event('mesh_centered_grasp',object=obj,actual_mesh_center=center,
                   native_bbox_center=native,translation_m=shift)
        return ([(np.asarray(p)+shift,q) for p,q in pres],
                [(np.asarray(p)+shift,q) for p,q in grasps])

    def drawer_contents_candidates(self,obj):
        """Enter under the fixed roof, then slide contents into the exposed part."""
        center,_,_,_=self.mesh_box_grasp_frame(tc.geometry_of(obj)['points'])
        opening=next(n for n,s in self.task.STAGES.items() if s['kind']=='grasp' and s['object']==obj)
        source=next(self.task.STAGES[n] for n in self.task.STAGES[opening].get('after',())
                    if self.task.STAGES[n]['kind']=='open')
        receiver=self.geometry(source['fixed'])
        forward=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).apply(
            self.task.REFERENCES[source['object']]['axis'])
        # The body centre lies inward of its actual opened drawer centre.
        if forward@(receiver['position']-self.geometry(source['object'])['position'])<0:forward=-forward
        forward[2]=0.;forward/=np.linalg.norm(forward)
        jaw=np.array([-forward[1],forward[0],0.]);pres=[];grasps=[]
        for tilt in (0.,15.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),jaw,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            for roll in (0.,math.pi):
                rolled=tc.rotate_wxyz(q,approach,roll)
                pres.append((center-.10*approach,rolled));grasps.append((center.copy(),rolled))
        return pres,grasps

    def drawer_top_candidates(self,obj):
        """Descend through the exposed opening instead of the front panel."""
        center,_,_,_=self.mesh_box_grasp_frame(tc.geometry_of(obj)['points'])
        grasp_stage=next(s for s in self.task.STAGES.values() if s['kind']=='grasp' and s['object']==obj)
        source=next(self.task.STAGES[n] for n in grasp_stage.get('after',()) if self.task.STAGES[n]['kind']=='open')
        receiver=self.geometry(source['fixed'])
        forward=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).apply(self.task.REFERENCES[source['object']]['axis'])
        forward[2]=0.;forward/=np.linalg.norm(forward)
        jaw=np.array([-forward[1],forward[0],0.]);pres=[];grasps=[]
        for tilt in (90.,75.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),jaw,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            for roll in (0.,math.pi):
                rolled=tc.rotate_wxyz(q,approach,roll)
                pres.append((center-.10*approach,rolled));grasps.append((center.copy(),rolled))
        self.event('drawer_top_grasp_geometry',object=obj,actual_mesh_center=center,
                   top_clearance_strategy='vertical approach above front panel; original source opening retained')
        return pres,grasps

    def extract_drawer_payload(self,pregrasp,grasp,obj,arm,source_stage):
        """Real finger grasp, horizontal extraction from the roof, then lift."""
        before=self.geometry(obj)['root'].copy()
        if not self.precise_open_hand_approach(grasp[0],grasp[1],arm):
            return dict(success=False,gripper_closed=False,failure_code='DRAWER_CONTACT_POSE_UNREACHED')
        self.tools['close_gripper'](arm=arm);self.backend._settle_robot(6)
        contact=self.contact_on(arm,obj,require_closed=True)
        forward=Rotation.from_quat(grasp[1]).apply([1.,0.,0.]);forward[2]=0.;forward/=np.linalg.norm(forward)
        source=self.task.STAGES[source_stage]
        roof=self.geometry(source['fixed'])['corners']
        payload=tc.geometry_of(obj)['points']
        required=max(0.,float((payload@forward).max()-(roof@forward).min())+.02)
        current,_=self.tools['get_current_eef_pose'](arm=arm)
        pulled=contact and (required<.008 or self.move_tcp(np.asarray(current)-min(.14,required)*forward,arm,step=.015))
        slide=float((before-self.geometry(obj)['root'])@forward)
        current,_=self.tools['get_current_eef_pose'](arm=arm)
        lifted=bool(pulled and slide>=required-.015 and self.contact_on(arm,obj,require_closed=True)
            and self.move_tcp(np.asarray(current)+[0.,0.,.10],arm,step=.015))
        rise=float(self.geometry(obj)['root'][2]-before[2])
        retained=self.contact_on(arm,obj,require_closed=True)
        verified=bool(lifted and retained and rise>.035)
        self.event('drawer_payload_extraction',object=obj,arm=arm,source_stage=source_stage,
                   actual_slide_m=slide,required_roof_clearance_slide_m=required,
                   actual_rise_m=rise,contact_before=contact,contact_after=retained,
                   pull_reached=bool(pulled),lift_reached=lifted,physical_hold_verified=verified)
        return dict(success=verified,gripper_closed=True,postgrasp_lift_reached=lifted,
                    object_retained=retained,retention_established=False,
                    failure_code=None if verified else 'DRAWER_PHYSICAL_EXTRACTION_FAILED')

    def precise_open_hand_pose(self,point,quaternion,arm):
        """Refine a narrow grasp before closing, with a fixed real carriage."""
        return self.precise_hand_pose(point,quaternion,arm,open_fingers=True)

    def precise_hand_pose(self,point,quaternion,arm,open_fingers,position_limit=.005):
        label='precise_contact_pose' if open_fingers else 'precise_payload_pose'
        actual,actual_q=self.tools['get_current_eef_pose'](arm=arm)
        desired_r=Rotation.from_quat(quaternion)
        def errors(p,q):
            return (float(np.linalg.norm(np.asarray(p)-point)),
                    math.degrees((desired_r.inv()*Rotation.from_quat(q)).magnitude()))
        distance,angle=errors(actual,actual_q)
        if distance<=.004 and angle<=3.:return True
        from robolab.core.motion.lift2_model import Lift2Kinematics
        full=np.asarray(self.tools['get_current_joint_positions']()).copy()
        base,q,_=self.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(q))
        target=np.eye(4);target[:3,3]=rotation.inv().apply(np.asarray(point)-base)
        target[:3,:3]=(rotation.inv()*desired_r).as_matrix()
        start=4+6*arm
        narrow_drawer=getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_32_drawer_snack_drawer'
        held_potato=(not open_fingers and getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_29_potato_plate_microwave'
                     and arm in self.payload_arms())
        fixture_hold=not open_fingers and position_limit>=.010
        ik_tolerance=.003 if fixture_hold else .004 if narrow_drawer or held_potato else .002
        try:
            full[start:start+6]=Lift2Kinematics().solve(arm,target,full[start:start+6],float(full[3]),
                position_tolerance=ik_tolerance,orientation_tolerance_degrees=3.)
        except RuntimeError as error:
            self.event(label,arm=arm,ik_feasible=False,error=str(error),position_error_m=distance)
            return False
        if open_fingers:full[16+2*arm:18+2*arm]=.044
        self.tools['move_to_joint_positions'](full,max_steps=100,settle_steps=8)
        actual,actual_q=self.tools['get_current_eef_pose'](arm=arm);distance,angle=errors(actual,actual_q)
        if (open_fingers and getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_31_biscuit_table'
                and .005<distance<=.012 and angle<=5.):
            # The measured free wrist can sag5--6mm below a feasible model
            # target. Refine the normal position command using actual TCP
            # feedback; retain the same5mm acceptance gate and joint limits.
            correction=np.zeros(3)
            for attempt in range(2):
                residual=np.asarray(point)-np.asarray(actual)
                correction+=residual
                if np.linalg.norm(correction)>.015:break
                corrected=target.copy();corrected[:3,3]+=rotation.inv().apply(correction)
                command=np.asarray(self.tools['get_current_joint_positions']()).copy()
                try:
                    command[start:start+6]=Lift2Kinematics().solve(arm,corrected,command[start:start+6],float(command[3]),
                        position_tolerance=.002,orientation_tolerance_degrees=3.)
                except RuntimeError:break
                self.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8)
                actual,actual_q=self.tools['get_current_eef_pose'](arm=arm);distance,angle=errors(actual,actual_q)
                self.event('contact_pose_feedback',arm=arm,attempt=attempt+1,world_command_correction_m=correction,
                           actual_position_error_m=distance,actual_orientation_error_deg=angle,
                           acceptance_position_m=.005,shared_lift_fixed=True)
                if distance<=.005 or angle>5. or distance>.012:break
        if (open_fingers and getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_31_biscuit_table'
                and 'move_hand' in self.tools and .005<distance<=.04 and angle<=15.):
            planned=bool(self.tools['move_hand']((np.asarray(point),np.asarray(quaternion)),arm=arm,allow_lift=False))
            actual,actual_q=self.tools['get_current_eef_pose'](arm=arm);distance,angle=errors(actual,actual_q)
            if planned and (distance>.005 or angle>5.):
                command=np.asarray(self.tools['get_current_joint_positions']()).copy()
                try:
                    command[start:start+6]=Lift2Kinematics().solve(arm,target,command[start:start+6],float(command[3]),
                        position_tolerance=.002,orientation_tolerance_degrees=3.)
                    self.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8)
                    actual,actual_q=self.tools['get_current_eef_pose'](arm=arm);distance,angle=errors(actual,actual_q)
                except RuntimeError:pass
            self.event('contact_pose_collision_planner',arm=arm,planner_reached=planned,
                       actual_position_error_m=distance,actual_orientation_error_deg=angle,
                       acceptance_position_m=.005,shared_lift_fixed=True)
        self.event(label,arm=arm,ik_feasible=True,position_error_m=distance,
                   orientation_error_deg=angle,shared_lift_fixed=True,fingers_opened_for_motion=open_fingers,
                   acceptance_position_m=position_limit)
        return distance<=position_limit and angle<=5.

    def grasp_box_end(self,pregrasp,grasp,obj,arm):
        """Close at the true end pinch, then verify a real public-tool lift."""
        before=self.geometry(obj)['root'].copy()
        if not self.precise_open_hand_approach(grasp[0],grasp[1],arm):
            return dict(success=False,gripper_closed=False,failure_code='BOX_END_CONTACT_POSE_UNREACHED')
        self.tools['close_gripper'](arm=arm);self.backend._settle_robot(6)
        contact=self.contact_on(arm,obj,require_closed=True)
        lifted=bool(contact and self.tools['lift_arm'](arm=arm))
        self.backend._settle_robot(6)
        after=self.geometry(obj)['root'];rise=float(after[2]-before[2])
        retained=self.contact_on(arm,obj,require_closed=True)
        held=bool(contact and retained and rise>.035)
        self.event('box_end_physical_grasp',object=obj,arm=arm,root_before=before,root_after=after,
            actual_object_rise_m=rise,contact_before=contact,contact_after=retained,
            public_lift_reached=lifted,physical_hold_verified=held)
        return dict(success=held,gripper_closed=True,object_retained=bool(retained and rise>.035),
            postgrasp_lift_reached=lifted,retention_established=False,verified_actual_lift_m=rise,
            failure_code=None if held else 'BOX_END_PHYSICAL_LIFT_FAILED')

    def precise_open_hand_approach(self,point,quaternion,arm):
        current,_=self.tools['get_current_eef_pose'](arm=arm);current=np.asarray(current)
        count=max(1,math.ceil(float(np.linalg.norm(np.asarray(point)-current))/.01))
        return all(self.precise_open_hand_pose(current+(np.asarray(point)-current)*f,quaternion,arm)
                   for f in np.linspace(1/count,1.,count))

    def refine_body_dock(self,goal):
        """Use the public fine-docking tool before a sensitive wrist motion."""
        goal=np.asarray(goal)
        for attempt in range(3):
            base,_,yaw=self.tools['get_robot_position']()
            shift=goal[:2]-np.asarray(base)[:2]
            turn=math.atan2(math.sin(goal[2]-yaw),math.cos(goal[2]-yaw))
            if np.linalg.norm(shift)<=.012 and abs(turn)<=math.radians(3.):return True
            forward=np.array([math.cos(yaw),math.sin(yaw)]);left=np.array([-forward[1],forward[0]])
            result=self.tools['navigate_relative'](forward_m=float(shift@forward),lateral_m=float(shift@left),
                delta_yaw=float(np.clip(turn,-math.pi/4,math.pi/4)))
            self.event('fine_manipulation_dock',attempt=attempt,translation_error_before_m=float(np.linalg.norm(shift)),
                yaw_error_before_deg=math.degrees(turn),navigation_reached=bool(result.get('success')))
            if not result.get('success'):return False
        base,_,yaw=self.tools['get_robot_position']()
        return bool(np.linalg.norm(goal[:2]-np.asarray(base)[:2])<=.015
            and abs(math.atan2(math.sin(goal[2]-yaw),math.cos(goal[2]-yaw)))<=math.radians(3.))

    def floor_potato_candidates(self,obj):
        # The first generic candidate points straight down: projecting its
        # approach onto XY gives numerical noise, not the object's long axis.
        # Native cached bbox centre also differs from the real mesh by~24mm
        # on seed01. Centre both jaws on the measured mesh, at its equator.
        point,left,forward,width=self.mesh_box_grasp_frame(tc.geometry_of(obj)['points'])
        _,_,yaw=self.tools['get_robot_position']()
        if forward[:2]@np.array([math.cos(yaw),math.sin(yaw)])<0:forward=-forward
        left=np.array([-forward[1],forward[0],0.]);pregrasps=[];grasps=[]
        for tilt in (90.,75.,60.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),left,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            grasps.append((point.copy(),q));pregrasps.append((point-.10*approach,q))
        return pregrasps,grasps

    def upright_can_candidates(self,obj,original_candidates):
        # A circular can has an unstable PCA jaw axis. Projecting a nearly
        # radial axis onto a tilted approach produces a jaw with a vertical
        # component; it tips the can and can eject it during base transport.
        _,original=original_candidates(obj)
        point=np.asarray(original[0][0]).copy()
        _,_,yaw=self.tools['get_robot_position']()
        forward=np.array([math.cos(yaw),math.sin(yaw),0.])
        left=np.array([-forward[1],forward[0],0.])
        pregrasps=[];grasps=[]
        for tilt in (60.,45.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),left,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            for roll in (0.,math.pi):
                rolled=tc.rotate_wxyz(q,approach,roll)
                grasps.append((point.copy(),rolled));pregrasps.append((point-.10*approach,rolled))
        return pregrasps,grasps

    def banana_level_jaw_candidates(self,obj):
        points=tc.geometry_of(obj)['points'];xy=points[:,:2]-points[:,:2].mean(0)
        _,vectors=np.linalg.eigh(xy.T@xy)
        along=xy@vectors[:,-1]
        band=points[(along>=np.percentile(along,40))&(along<=np.percentile(along,60))]
        center=np.median(band,axis=0)
        jaw=np.array([*vectors[:,0],0.]);forward=np.array([-jaw[1],jaw[0],0.])
        base=np.asarray(self.tools['get_robot_position']()[0])
        if forward[:2]@(center-base)[:2]<0:forward=-forward;jaw=-jaw
        pregrasps=[];grasps=[]
        for tilt in (0.,15.,30.):
            angle=math.radians(tilt)
            approach=math.sin(angle)*forward+[0.,0.,-math.cos(angle)]
            q=tc._quat_wxyz_from_matrix(np.column_stack((approach,jaw,np.cross(approach,jaw))))
            for roll in (0.,math.pi):
                rolled=tc.rotate_wxyz(q,approach,roll)
                grasps.append((center.copy(),rolled));pregrasps.append((center-.10*approach,rolled))
        return pregrasps,grasps

    @staticmethod
    def mesh_box_grasp_frame(points):
        from scipy.spatial import ConvexHull
        points=np.asarray(points);polygon=points[ConvexHull(points[:,:2]).vertices,:2]
        choices=[]
        for edge in np.roll(polygon,-1,axis=0)-polygon:
            length=np.linalg.norm(edge)
            if length<1e-7:continue
            forward=np.array([*(edge/length),0.]);jaw=np.array([-forward[1],forward[0],0.])
            width=float(np.ptp(points@jaw));choices.append((width,forward,jaw))
        width,forward,jaw=min(choices,key=lambda row:row[0])
        center=forward*float((min(points@forward)+max(points@forward))*.5)+jaw*float((min(points@jaw)+max(points@jaw))*.5)
        center[2]=float((points[:,2].min()+points[:,2].max())*.5)
        return center,jaw,forward,width

    def narrow_box_candidates(self,obj):
        points=tc.geometry_of(obj)['points']
        center,jaw,forward,width=self.mesh_box_grasp_frame(points)
        base,_,yaw=self.tools['get_robot_position']()
        half_length=float(np.ptp(points@forward))*.5
        result=self.box_grasp_poses(center,jaw,forward,yaw,half_length=half_length,towards=center-np.asarray(base))
        self.event('box_end_grasp_plan',object=obj,actual_mesh_length_m=2*half_length,
                   end_inset_m=.025,first_grasp=result[1][0][0],mesh_center=center)
        return result

    @staticmethod
    def box_grasp_poses(center,jaw,forward,yaw,half_length=0.,towards=None):
        direction=np.array([math.cos(yaw),math.sin(yaw)]) if towards is None else np.asarray(towards)[:2]
        if forward[:2]@direction<0:forward=-forward;jaw=-jaw
        # The thin box is~23cm long. Driving the TCP to its centre puts the
        # palm's rear crossbar through the box. Pinch the same thin sides25mm
        # inside the nearer end so that the palm stays outside the body.
        center=center-max(0.,half_length-.025)*forward
        pregrasps=[];grasps=[]
        for tilt in (0.,15.,30.,45.,60.,75.,90.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(forward),jaw,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            for roll in (0.,math.pi):
                rolled=tc.rotate_wxyz(q,approach,roll)
                grasps.append((center.copy(),rolled));pregrasps.append((center-.10*approach,rolled))
        return pregrasps,grasps

    @staticmethod
    def frontal_box_grasp_poses(points,yaw):
        """Pinch the exposed narrow end through the source cabinet's front.

        The full box may be wide across the doorway, while the short portion
        between the pads fits. Clip the actual convex footprint to the pad's
        forward extent; reject candidates without measured jaw clearance.
        This is only a grasp hypothesis, checked by real closure and lift.
        """
        from scipy.spatial import ConvexHull,QhullError
        points=np.asarray(points)
        if len(points)<3:return None
        inward=np.array([math.cos(yaw),math.sin(yaw),0.])
        jaw=np.array([-inward[1],inward[0],0.])
        local=np.column_stack((points@inward,points@jaw))
        try:polygon=local[ConvexHull(local).vertices]
        except QhullError:return None
        front=float(local[:,0].min());selected=None
        for inset in (.020,.015,.010):
            limit=front+inset+.013
            clipped=[]
            for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
                inside_a=a[0]<=limit;inside_b=b[0]<=limit
                if inside_a:clipped.append(a)
                if inside_a!=inside_b:
                    clipped.append(a+(b-a)*(limit-a[0])/(b[0]-a[0]))
            if len(clipped)<3:continue
            clipped=np.asarray(clipped);width=float(np.ptp(clipped[:,1]));section=[]
            grasp_u=front+inset
            for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
                if min(a[0],b[0])-1e-10<=grasp_u<=max(a[0],b[0])+1e-10 and abs(b[0]-a[0])>1e-10:
                    section.append(float(a[1]+(b[1]-a[1])*(grasp_u-a[0])/(b[0]-a[0])))
            if len(section)<2:continue
            lateral=(min(section)+max(section))*.5
            reach=float(np.max(np.abs(clipped[:,1]-lateral)))
            if .005<width<=.078 and reach<=.039:
                selected=(inset,width,lateral,reach);break
        if selected is None:return None
        inset,width,lateral,reach=selected
        point=inward*(front+inset)+jaw*lateral
        point[2]=float((points[:,2].min()+points[:,2].max())*.5)
        pregrasps=[];grasps=[]
        for tilt in (0.,15.,30.):
            q=tc.rotate_wxyz(tc.horizontal_wxyz(inward),jaw,math.radians(tilt))
            approach=Rotation.from_quat(tc.to_xyzw(q)).apply([1.,0.,0.])
            for roll in (0.,math.pi):
                rolled=tc.rotate_wxyz(q,approach,roll)
                grasps.append((point.copy(),rolled));pregrasps.append((point-.10*approach,rolled))
        return pregrasps,grasps,dict(front_inset_m=inset,pad_forward_extent_m=.013,
            clipped_footprint_width_m=width,nominal_opening_m=.088,
            minimum_planned_jaw_clearance_m=.044-reach,
            full_transverse_box_extent_m=float(np.ptp(local[:,1])),inward=inward)

    def validated_box_candidates(self,obj):
        if self._box_dock.get('grasp_family')=='frontal':
            _,_,yaw=self.tools['get_robot_position']()
            result=self.frontal_box_grasp_poses(tc.geometry_of(obj)['points'],yaw)
            if result is None:raise RuntimeError('Front box pinch no longer fits the open jaws')
            pregrasps,grasps,details=result
            index=self._box_dock['candidate']
            self.event('box_frontal_grasp_plan',object=obj,candidate=index,**details)
            return [pregrasps[index]],[grasps[index]]
        pregrasps,grasps=self.narrow_box_candidates(obj)
        index=self._box_dock['candidate']
        return [pregrasps[index]],[grasps[index]]

    def dock_box_grasp(self,obj,forward):
        """Check both arm reach and body access before selecting a box dock.

        A body-safe dock can face90deg away from the only narrow grasp axis.
        Read-only original URDF IK rejects those docks before any arm motion.
        Every actual movement still goes through the normal public tools.
        """
        from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
        from fast_planning_ik import FastPlanningKinematics
        kin=FastPlanningKinematics()
        points=tc.geometry_of(obj)['points']
        center,jaw,axis,width=self.mesh_box_grasp_frame(points)
        top=float(points[:,2].max());half_length=float(np.ptp(points@axis))*.5
        base=np.asarray(self.backend.get_base_pose_world()[0])
        previous=getattr(self,'_box_docks_used',[])
        used=getattr(self,'_box_grasps_used',[])
        def same_pose(a,b):
            return (np.linalg.norm(np.asarray(a[:2])-np.asarray(b[:2]))<.08
                    and abs(math.atan2(math.sin(a[2]-b[2]),math.cos(a[2]-b[2])))<.15)
        def acceptable(goal,reuse_current=False,only_family=None):
            if not reuse_current and any(same_pose(goal,g)for g in previous):return False
            rb=Rotation.from_euler('z',goal[2]);origin=np.array([goal[0],goal[1],base[2]])
            _,aligned=self.box_grasp_poses(center,jaw,axis,goal[2],half_length=half_length,towards=center-origin)
            families=[];frontal=self.frontal_box_grasp_poses(points,goal[2])
            if frontal is not None:
                _,grasps,_=frontal
                preferred=0 if rb.inv().apply(grasps[0][0]-origin)[1]>=0 else 1
                families.append(('frontal',grasps,range(len(grasps)),(preferred,1-preferred)))
            families.append(('aligned',aligned,(8,9,6,7,10,11,4,5,12,13,2,3,0,1),(0,1)))
            for family,grasps,indices,arms in families:
                if only_family is not None and family!=only_family:continue
                for arm in arms:
                    for index in indices:
                        if any(x.get('grasp_family','aligned')==family and x['arm']==arm and x['candidate']==index and same_pose(goal,x['goal'])for x in used):continue
                        point,q=grasps[index]
                        rotation=Rotation.from_quat(tc.to_xyzw(q));approach=rotation.apply([1.,0.,0.])
                        far=point-.18*approach;staging=far.copy();staging[2]=max(staging[2],top+.05)
                        pre=point-max(.08,top-point[2]+.04)*approach
                        for lift in (.40,.46,.43,.35):
                            initial=np.asarray(LIFT2_NAVIGATION_ARM_HOME).copy()
                            try:
                                for waypoint in (staging,far,pre,point,point+[0.,0.,.10]):
                                    target=np.eye(4);target[:3,:3]=(rb.inv()*rotation).as_matrix();target[:3,3]=rb.inv().apply(waypoint-origin)
                                    initial=kin.solve(arm,target,initial,lift,position_tolerance=.002,orientation_tolerance_degrees=3.)
                            except RuntimeError:continue
                            self._box_dock=dict(goal=goal,arm=arm,lift=lift,candidate=index,grasp_family=family)
                            self.event('box_dock_kinematics',**self._box_dock,all_five_grasp_waypoints_feasible=True)
                            return True
            return False
        position,_,yaw=self.tools['get_robot_position']()
        frontal=self.frontal_box_grasp_poses(points,float(yaw))
        if frontal is not None:
            goal=[float(position[0]),float(position[1]),float(yaw)]
            if acceptable(goal,reuse_current=True,only_family='frontal'):
                previous.append(goal);self._box_docks_used=previous
                used.append(dict(self._box_dock));self._box_grasps_used=used
                self.event('box_current_pose_reused',goal=goal,grasp_family='frontal',
                           all_five_grasp_waypoints_feasible=True,body_navigation_performed=False)
                return True
            point=frontal[1][0][0];heading=float(yaw)
            for shoulder in (0,1):
                reached=self.navigate(obj,dock_point=point,shoulder_arm=shoulder,
                    approach_heading=heading,dock_distances=(.56,.64,.60,.48),
                    angle_offsets=(0.,.12,-.12),
                    pose_filter=lambda goal:acceptable(goal,only_family='frontal'))
                if not reached:continue
                planned=list(self._box_dock['goal']);refined=self.refine_body_dock(planned)
                position,_,yaw=self.tools['get_robot_position']()
                valid=refined and acceptable([float(position[0]),float(position[1]),float(yaw)],only_family='frontal')
                previous.append(planned);self._box_docks_used=previous
                if valid:
                    used.append(dict(self._box_dock));self._box_grasps_used=used
                    return True
        position,_,yaw=self.tools['get_robot_position']()
        current_goal=[float(position[0]),float(position[1]),float(yaw)]
        if acceptable(current_goal,reuse_current=True):
            previous.append(current_goal);self._box_docks_used=previous
            used.append(dict(self._box_dock));self._box_grasps_used=used
            self.event('box_current_pose_reused',goal=current_goal,
                       all_five_grasp_waypoints_feasible=True,body_navigation_performed=False)
            return True
        for _ in range(3):
            reached=self.navigate(obj,approach_heading=math.atan2(forward[1],forward[0]),
                dock_distances=(.64,.56,.72,.48),
                angle_offsets=(0.,math.pi,math.pi/2,-math.pi/2,.52,-.52,1.05,-1.05),
                heading_offsets=(0.,math.pi/2,-math.pi/2,math.pi),pose_filter=acceptable)
            if not reached:return False
            planned=list(self._box_dock['goal'])
            refined=self.refine_body_dock(planned)
            position,_,yaw=self.tools['get_robot_position']()
            valid=refined and acceptable([float(position[0]),float(position[1]),float(yaw)])
            previous.append(planned);self._box_docks_used=previous
            if valid:
                used.append(dict(self._box_dock));self._box_grasps_used=used
                return True
        return False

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

    def move_tcp(self, target, arm, step=.025, payload=None):
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        current=np.asarray(current);target=np.asarray(target)
        canonical=None if payload is None else self.held[payload].get('carrier_orientation_in_base_xyzw')
        if canonical is not None:
            _,base_q,_=self.backend.get_base_pose_world()
            q=(Rotation.from_quat(tc.to_xyzw(base_q))*Rotation.from_quat(canonical)).as_quat()
        count=max(1,int(math.ceil(np.linalg.norm(target-current)/step)))
        for f in np.linspace(1/count,1.,count):
            point=current+(target-current)*f
            if canonical is not None:
                if not self.precise_hand_pose(point,q,arm,open_fingers=False):return False
            elif not tc.try_move_to(point,tc.to_wxyz(q),arm=arm,max_steps=80,settle_steps=6,
                                   include_lift=not bool(self.support_arms()) and payload is None):return False
            if payload is not None and not self.payload_contact(payload):
                self.event('lost_grasp',object=payload,before='cartesian_motion_complete')
                return False
        return True

    def object_center_to(self, obj, desired):
        held=self.held[obj];arm=held['arm'];desired=np.asarray(desired)
        if not self.payload_contact(obj):return False
        live=self.geometry(obj);before=live['position']
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        delta=desired-before
        lift=float(np.asarray(self.tools['get_current_joint_positions']())[3])
        receiver=any(s['kind']=='place' and s['object']==obj and s['mode']=='inside'
                     and not self.top_entry(s['target']) for s in self.task.STAGES.values())
        # The receiver headroom preference must not lower an already raised
        # carriage during a purely horizontal move. That consumed6cm of arm
        # reach and made the floor-picked potato's later parking unreachable.
        ceiling=max(lift,.40) if receiver else .46
        lift_to=float(np.clip(lift+delta[2],0.,ceiling))
        if receiver and lift>.406 and delta[2]>=-.001:
            self.event('raised_carriage_preserved',object=obj,actual_lift_m=lift,
                       requested_vertical_object_change_m=float(delta[2]),
                       commanded_lift_m=lift_to,original_hardware_limit_m=.46)
        if abs(lift_to-lift)>.006 and not self.support_arms():
            count=max(1,int(math.ceil(abs(lift_to-lift)/.025)))
            for height in np.linspace(lift,lift_to,count+1)[1:]:
                if not self.tools['move_lift'](float(height)):return False
                if not self.payload_contact(obj):
                    self.event('lost_grasp',object=obj,before='shared_lift_complete',commanded_lift_m=float(height))
                    return False
        live=self.geometry(obj);current,q=self.tools['get_current_eef_pose'](arm=arm)
        if (self.task.TASK_KEY=='Task_32_drawer_snack_drawer' and obj=='snack'
                and held.get('radial_rest_attempted') and not held.get('radial_rest_motion_failed')
                and desired[2]<live['position'][2]-.010):
            from rolled_drawer_joint_delivery import deliver
            return deliver(self,obj,'target_drawer',desired)
        target=np.asarray(current)+desired-live['position']
        if held.get('bimanual'):
            from bimanual import translate
            reached=np.linalg.norm(target-np.asarray(current))<.012 or translate(self,target-np.asarray(current))
        else:reached=np.linalg.norm(target-np.asarray(current))<.012 or self.move_tcp(target,arm,payload=obj)
        error=float(np.linalg.norm(desired-self.geometry(obj)['position']))
        contact=self.payload_contact(obj)
        self.event('payload_position_verification',object=obj,motion_reached=bool(reached),object_error_m=error,contact_after=contact)
        return bool(reached and contact and error<.025)

    def prepare_delivery(self,obj,target):
        held=self.held[obj]
        if held.get('delivery_prepared')==target: return True
        placement=next(s for s in self.task.STAGES.values() if s['kind']=='place' and s['object']==obj and s['target']==target)
        live=self.geometry(obj);receiver=self.geometry(target)
        half_height=np.ptp(live['corners'][:,2])*.5
        desired=live['position'].copy()
        if placement['mode'] in ('surface','tray') or self.top_entry(target):
            desired[2]=max(desired[2],float(receiver['corners'][:,2].max())+half_height+.055)
            pickup=next(s for s in self.task.STAGES.values() if s['kind']=='grasp' and s['object']==obj)
            for predecessor in (() if held.get('source_cleared') else pickup.get('after',())):
                source=self.task.STAGES[predecessor]
                if source['kind']=='open' and not self.task.REFERENCES[source['object']]['revolute']:
                    roof=float(self.geometry(source['fixed'])['corners'][:,2].max())
                    desired[2]=max(desired[2],roof+half_height+.055)
        else:
            desired[2]=max(desired[2],float(receiver['position'][2])+.015)
        raised=self.object_center_to(obj,desired)
        contact=bool(self.tools['check_object_in_hand'](arm=held['arm']))
        if raised and contact and obj=='banana' and self.task.TASK_KEY=='Task_27_banana_redbull_plate_basket':
            if not held.get('rest_orientation_attempted'):
                held['rest_orientation_attempted']=True
                contact=self.orient_banana_for_rest(obj)
        self.event('transport_clearance',object=obj,target=target,
                   desired_center=desired,motion_reached=raised,contact_after=contact)
        if raised and contact: held['delivery_prepared']=target
        return bool(raised and contact)

    def orient_banana_for_rest(self,obj):
        """Turn the held fruit onto its alternate stable face using real joints.

        Recorded successful physical rests have local roll near90/180deg; the
        other stable face rests on the basket floor but its cached bound can
        extend15mm below it. Both are real placements. Check the entire wrist
        path with original IK before executing, and retain native verdicts.
        """
        live=self.geometry(obj);body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
        yaw=float(body.as_euler('xyz')[2])
        arm=self.held[obj]['arm'];tcp,q=self.tools['get_current_eef_pose'](arm=arm)
        pivot=live['root'].copy();tcp=np.asarray(tcp);hand=Rotation.from_quat(q)
        rejected=[];selected=None;modes=[False]
        if len(self.held)==1 and not self.support_arms() and 'get_current_joint_positions' in self.tools:modes.append(True)
        arm_slice=slice(4+6*arm,10+6*arm)
        for coupled in modes:
            for rest_roll in (90.,180.):
                desired=Rotation.from_euler('xyz',[math.radians(rest_roll),0.,yaw])
                delta=desired*body.inv();angle=float(delta.magnitude())
                if angle<math.radians(15.):return self.payload_contact(obj)
                waypoints=[];joint_goals=[]
                for fraction in np.linspace(0.,1.,max(2,math.ceil(angle/math.radians(10.))+1))[1:]:
                    turn=Rotation.from_rotvec(delta.as_rotvec()*fraction)
                    waypoints.append((pivot+turn.apply(tcp-pivot),(turn*hand).as_quat()))
                previous=np.asarray(self.tools['get_current_joint_positions']()) if coupled else None
                try:
                    for point,quaternion in waypoints:
                        goal=np.asarray(self.tools['solve_ik'](point,tc.to_wxyz(quaternion),arm=arm,include_lift=coupled))
                        if coupled:
                            if abs(goal[3]-previous[3])>.025 or np.max(np.abs(goal[arm_slice]-previous[arm_slice]))>.35:
                                raise RuntimeError('Coupled wrist path needs an excessive carriage/arm step')
                            previous=goal;joint_goals.append(goal)
                except Exception as error:
                    rejected.append(dict(rest_roll_deg=rest_roll,coupled_lift=coupled,error=str(error)))
                    continue
                selected=(rest_roll,desired,waypoints,joint_goals,coupled)
                break
            if selected is not None:break
        if selected is None:
            self.event('banana_rest_orientation',preflight_feasible=False,rejected=rejected,physical_motion_performed=False)
            return self.payload_contact(obj)
        rest_roll,desired,waypoints,joint_goals,coupled=selected
        executed=0
        for index,(point,quaternion) in enumerate(waypoints):
            if not self.payload_contact(obj):return False
            if coupled:
                command=np.asarray(self.tools['get_current_joint_positions']()).copy()
                if abs(command[3]-joint_goals[index][3])>.03:break
                command[3]=joint_goals[index][3];command[arm_slice]=joint_goals[index][arm_slice]
                reached=bool(self.tools['move_to_joint_positions'](command,max_steps=80,settle_steps=6))
                if not reached:
                    actual,actual_q=self.tools['get_current_eef_pose'](arm=arm)
                    reached=(np.linalg.norm(np.asarray(actual)-point)<.015 and
                        (Rotation.from_quat(quaternion).inv()*Rotation.from_quat(actual_q)).magnitude()<math.radians(7.))
            else:reached=tc.try_move_to(point,tc.to_wxyz(quaternion),arm=arm,include_lift=False,max_steps=80,settle_steps=6)
            executed+=1
            if not reached or not self.payload_contact(obj):break
        actual=Rotation.from_quat(tc.to_xyzw(self.geometry(obj)['quaternion_wxyz']))
        error=math.degrees((desired.inv()*actual).magnitude())
        self.event('banana_rest_orientation',preflight_feasible=True,physical_motion_performed=True,
                   desired_body_roll_deg=rest_roll,
                   coupled_lift=coupled,max_planned_carriage_step_m=.025 if coupled else 0.,
                   executed_waypoints=executed,total_waypoints=len(waypoints),actual_body_orientation_error_deg=error,
                   contact_after=self.payload_contact(obj))
        return self.payload_contact(obj)

    def orient_apple_for_rest(self,obj):
        """Try supported faces of the authored collision proxy before release."""
        from fast_planning_ik import FastPlanningKinematics
        held=self.held[obj]
        if held.get('apple_rest_oriented'):return self.payload_contact(obj)
        if not self.payload_contact(obj):return False
        if held.get('apple_pre_turn_shift_world')is not None:
            arm=held['arm']
            if 'apple_pre_turn_goal_world'not in held:
                current,_=self.tools['get_current_eef_pose'](arm=arm)
                held['apple_pre_turn_goal_world']=np.asarray(current)+held['apple_pre_turn_shift_world']
            reached=self.move_tcp(held['apple_pre_turn_goal_world'],arm,step=.02,payload=obj)
            self.event('apple_pre_turn_retraction',motion_reached=bool(reached),contact_after=self.payload_contact(obj))
            if not reached:return False
            held.pop('apple_pre_turn_shift_world');held.pop('apple_pre_turn_goal_world')
        live=self.geometry(obj);body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
        pivot=live['root'].copy();arm=held['arm']
        tcp,q=self.tools['get_current_eef_pose'](arm=arm);tcp=np.asarray(tcp);hand=Rotation.from_quat(q)
        origin,base_q,yaw=self.backend.get_base_pose_world();base_r=Rotation.from_quat(tc.to_xyzw(base_q))
        full=np.asarray(self.tools['get_current_joint_positions'](),dtype=float)
        arm_slice=slice(4+6*arm,10+6*arm);kin=FastPlanningKinematics();selected=None;rejected=[]
        # These roll/pitch pairs put genuine proxy facets downwards. They
        # are asset geometry, shared across seeds, not successful-seed poses.
        # Their homogeneous support estimate is only1.29mm; real gravity and
        # contacts still decide whether this is a stable resting face.
        choices=[]
        if held.get('apple_rest_normal_body')is not None:
            aligned=apple_regrasp.rest_orientation(body,held['apple_rest_normal_body'])
            choices=[(None,spin,Rotation.from_euler('z',spin,degrees=True)*aligned)
                     for spin in (0.,15.,-15.,30.,-30.)]
        else:
            for pitch in (-7.8761127721,7.8761127721):
                headings=([body.as_euler('xyz',degrees=True)[2]] if held.get('apple_rest_grasp') else [])
                headings += [math.degrees(yaw)+offset for offset in (30.,0.,-30.,60.,90.)]
                for heading in headings:
                    desired=Rotation.from_euler('xyz',[-97.1735350973,pitch,
                        heading],degrees=True)
                    choices.append((pitch,heading,desired))
        for pitch,heading,desired in choices:
            delta=desired*body.inv();count=max(1,math.ceil(delta.magnitude()/math.radians(8.)))
            previous=full[arm_slice].copy();waypoints=[];failure=None
            for fraction in np.linspace(1/count,1.,count):
                turn=Rotation.from_rotvec(delta.as_rotvec()*fraction)
                point=pivot+turn.apply(tcp-pivot);quaternion=(turn*hand).as_quat()
                target=np.eye(4);target[:3,3]=base_r.inv().apply(point-np.asarray(origin))
                target[:3,:3]=(base_r.inv()*Rotation.from_quat(quaternion)).as_matrix()
                try:
                    solution=kin.solve(arm,target,previous,float(full[3]),
                        position_tolerance=.002,orientation_tolerance_degrees=3.)
                except RuntimeError as error:
                    failure=str(error);break
                if np.max(np.abs(solution-previous))>.35:
                    failure='Arm branch jump exceeds0.35rad';break
                previous=solution;waypoints.append((point,quaternion,solution))
            if failure is not None:
                rejected.append(dict(pitch_deg=pitch,heading_deg=heading,error=failure));continue
            selected=(desired,waypoints);break
        if selected is None:
            self.event('apple_rest_orientation',preflight_feasible=False,rejected=rejected,physical_motion_performed=False)
            return False
        desired,waypoints=selected
        for index,(point,quaternion,solution) in enumerate(waypoints):
            if not self.payload_contact(obj):return False
            command=np.asarray(self.tools['get_current_joint_positions'](),dtype=float).copy()
            if abs(command[3]-full[3])>.01:return False
            command[arm_slice]=solution
            result=self.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8)
            actual,actual_q=self.tools['get_current_eef_pose'](arm=arm)
            error=float(np.linalg.norm(np.asarray(actual)-point))
            angle=math.degrees((Rotation.from_quat(quaternion).inv()*Rotation.from_quat(actual_q)).magnitude())
            contact=self.payload_contact(obj)
            self.event('apple_rest_wrist_step',step=index+1,segments=len(waypoints),tool_reached=bool(result),
                       actual_tcp_error_m=error,actual_wrist_error_deg=angle,contact_after=contact,
                       shared_lift_fixed=True,fingers_opened=False)
            if not contact or error>.01 or angle>5.:return False
        actual=Rotation.from_quat(tc.to_xyzw(self.geometry(obj)['quaternion_wxyz']))
        error=math.degrees((desired.inv()*actual).magnitude());contact=self.payload_contact(obj)
        self.event('apple_rest_orientation',preflight_feasible=True,physical_motion_performed=True,
                   desired_body_quaternion_wxyz=tc.to_wxyz(desired.as_quat()),
                   actual_body_orientation_error_deg=error,contact_after=contact,
                   support_stability_proven=False)
        if not contact or error>8.:return False
        self.remember_carrier_orientation(obj);held['apple_rest_oriented']=True
        return True

    def top_entry(self,target):
        return target=='trashcan' or 'drawer' in target

    @staticmethod
    def top_entry_clearance_half(source,tcp,quaternion):
        """Cover the held object and an approximate open-finger envelope."""
        half=np.ptp(source['corners'],axis=0)*.5
        envelope=np.array([[x,y,z]for x in(-.077,.013)for y in(-.082,.082)for z in(-.031,.031)])
        offset=np.asarray(tcp)-source['position']
        hand_half=np.max(np.abs(Rotation.from_quat(quaternion).apply(envelope)+offset),axis=0)
        return np.maximum(half[:2],hand_half[:2])+.010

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
        tcp,tcp_q=self.tools['get_current_eef_pose'](arm=self.held[obj]['arm'])
        if mode=='surface':
            import carb
            from omni.physx import get_physx_scene_query_interface
            query=QueryAudit(get_physx_scene_query_interface());query.phase='surface_support'
            rotation=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz']))
            local=rotation.inv().apply(receiver['corners']-receiver['position'])
            lower,upper=local.min(0),local.max(0)
            source_half=np.max(np.abs(rotation.inv().apply(source['corners']-source['position'])),axis=0)
            near=rotation.inv().apply(np.asarray(tcp)-receiver['position'])
            near[:2]=np.clip(near[:2],lower[:2]+source_half[:2]+.035,upper[:2]-source_half[:2]-.035)
            points=[near[:2]]+[np.array([x,y]) for x in np.linspace(lower[0]+source_half[0]+.035,upper[0]-source_half[0]-.035,9)
                    for y in np.linspace(lower[1]+source_half[1]+.035,upper[1]-source_half[1]-.035,13)]
            candidates=[];observed=[];desktop_candidates=[]
            witness=bool(getattr(self,'actual_desktop_witness',False))
            target_suffix=('/scene/'+self.task.TARGETS[target].removeprefix('/root/')) if witness else None
            for xy in points:
                support=[];colliders=[]
                for dx in (-source_half[0],0.,source_half[0]):
                    for dy in (-source_half[1],0.,source_half[1]):
                        start=receiver['position']+rotation.apply([xy[0]+dx,xy[1]+dy,upper[2]+.035])
                        hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),float(hi[2]-lo[2]+.15))
                        if not hit.get('hit') or float(hit.get('normal',[0.,0.,1.])[2])<.85:break
                        local_hit=rotation.inv().apply(np.asarray(hit['position'])-receiver['position'])
                        observed.append(float(local_hit[2]));support.append(float(local_hit[2]))
                        colliders.append(str(hit.get('collision',hit.get('rigidBody',''))))
                    if len(support)%3:break
                if len(support)==9 and max(support)-min(support)<.012 and min(support)>=upper[2]-.014 and max(support)<=upper[2]+.014:
                    p=receiver['position']+rotation.apply([xy[0],xy[1],float(np.median(support))+source_half[2]+.010])
                    candidates.append(p)
                elif (witness and len(support)==9 and max(support)-min(support)<.012
                      and min(support)>=upper[2]-.12
                      and all(target_suffix+'/' in path or path.endswith(target_suffix) for path in colliders)):
                    level=float(np.median(support))
                    p=receiver['position']+rotation.apply([xy[0],xy[1],level+source_half[2]+.030])
                    desktop_candidates.append((p,level))
            self.event('surface_support_audit',target=target,native_local_top_z=float(upper[2]),
                       actual_local_support_min_z=min(observed) if observed else None,
                       actual_local_support_max_z=max(observed) if observed else None,
                       compatible_supported_candidates=len(candidates))
            if not candidates:
                if self.task.TASK_KEY=='Task_30_fenda_desk':
                    query.phase='upper_support_grid'
                    supported=self.rail_support_target(query,receiver,source_half,lower,upper,tcp)
                    self.event('surface_support_query_colliders',target=target,
                        hit_counts=query.counts,examples=query.examples,
                        scope='CPU queries only. Collider identity and original triangles require separate physical support verification.')
                    if supported is not None:return supported
                    if desktop_candidates:
                        highest=max(level for _,level in desktop_candidates)
                        p,level=min((row for row in desktop_candidates if row[1]>=highest-.008),
                                    key=lambda row:np.linalg.norm(row[0]-np.asarray(tcp)))
                        self.event('semantic_desktop_fallback',object=obj,target=target,desired=p,
                                   actual_support_local_z=level,original_native_top_local_z=float(upper[2]),
                                   height_disagreement_m=float(upper[2]-level),
                                   native_height_compatible=False,
                                   scope='Actual desk-surface physical witness only; original native predicate remains unchanged and may report failure.')
                        return p
                self.event('asset_or_access_suspicion',object=obj,target=target,reason='no_supported_surface_matching_original_height_predicate')
                return None
            return min(candidates,key=lambda p:np.linalg.norm(p-np.asarray(tcp)))
        if mode=='tray':
            return np.array([*receiver['position'][:2],hi[2]+half[2]+.025])
        # Inside containers must have an actual collision-free side opening.
        import carb
        from omni.physx import get_physx_scene_query_interface
        query=get_physx_scene_query_interface();base,_,yaw=self.tools['get_robot_position']()
        live_query=None
        if self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):
            opening=next(s for s in self.task.STAGES.values() if s['kind']=='open' and s['fixed']==target)
            path,triangles=live_triangles(self.task.MOVABLE[opening['object']],self.geometry(opening['object']))
            query=live_query=LiveDoorQuery(query,path,triangles)
        forward=np.array([math.cos(yaw),math.sin(yaw),0.]);left=np.array([-forward[1],forward[0],0.])
        inward=self.receiver_inward(target)
        if inward is not None:
            self.event('receiver_insertion_normal',target=target,base_forward=forward,actual_opening_inward=inward)
            forward=inward;left=np.array([-forward[1],forward[0],0.])
        candidates=[]
        def corridor_clear(point):
            return self.side_corridor_clear(query,point,points,forward,left,half)
        if self.top_entry(target):
            # Drawers and the trashcan receive from above. A downward ray
            # must reach below the rim; a closed lid/roof is not an opening.
            whole_hand=(self.task.TASK_KEY=='Task_32_drawer_snack_drawer'and target=='target_drawer')
            clearance=self.top_entry_clearance_half(source,tcp,tcp_q)if whole_hand else half[:2]
            margin=.005 if whole_hand else .025
            lower=lo[:2]+clearance+margin;upper=hi[:2]-clearance-margin
            grids=[np.linspace(a,b,max(2,math.ceil((b-a)/.015)+1)if whole_hand else 5)
                   if b>=a else []for a,b in zip(lower,upper)]
            offsets=([(dx,dy)for dx in(-clearance[0],0.,clearance[0])
                      for dy in(-clearance[1],0.,clearance[1])]if whole_hand else [(0.,0.)])
            rejected=[]
            for x in grids[0]:
                for y in grids[1]:
                    heights=[]
                    for dx,dy in offsets:
                        start=np.array([x+dx,y+dy,hi[2]+.08])
                        hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),float(hi[2]-lo[2]+.15))
                        height=float(hit['position'][2])if hit.get('hit')else None
                        valid=height is not None and height<hi[2]-.035
                        if whole_hand:
                            valid=valid and height>=lo[2]-.015 and float(hit.get('normal',[0.,0.,1.])[2])>=.8
                        if not valid:
                            if len(rejected)<5:rejected.append(dict(candidate=[x,y],ray_origin=start,
                                hit_z=height,collider=str(hit.get('collision',hit.get('rigidBody','')))))
                            break
                        heights.append(height)
                    if len(heights)==len(offsets)and(not whole_hand or max(heights)-min(heights)<=.008):
                        candidates.append(np.array([x,y,hi[2]+half[2]+.025]))
            if whole_hand:self.event('top_entry_opening_audit',object=obj,target=target,
                payload_and_gripper_clearance_half_xy=clearance,rays_per_candidate=len(offsets),
                grid_shape=[len(g)for g in grids],supported_candidates=len(candidates),rejected_examples=rejected,
                scope='Original scene queries; approximate open-gripper footprint, not a full-arm collision proof.')
            if candidates: return min(candidates,key=lambda p:np.linalg.norm(p-np.asarray(tcp)))
            if target=='trashcan':
                # Confirm an opaque CPU-query interior with a real release
                # above its visual mouth. The actual original collision
                # solver decides whether the can enters or rests on top.
                # Nothing is placed directly inside or through a collider.
                point=np.array([*receiver['position'][:2],hi[2]+half[2]+.025])
                self.event('opaque_container_drop_witness',object=obj,target=target,desired_above_rim=point,
                    reason='CPU_queries_find_no_open_top; verify_with_real_grasp_and_above_rim_release',
                    original_collisions_enabled=True)
                return point
            self.event('asset_or_access_suspicion',object=obj,target=target,reason='no_open_top_corridor_or_lid_closed')
            return None
        query=QueryAudit(query)
        supported=0;occupied_rejections=0
        other_payloads=[self.geometry(s['object']) for s in self.task.STAGES.values()
                        if s['kind']=='place' and s['target']==target and s['object']!=obj]
        for x in np.linspace(lo[0]+half[0]+.045,hi[0]-half[0]-.045,5):
            for y in np.linspace(lo[1]+half[1]+.045,hi[1]-half[1]-.045,5):
                for z in np.linspace(lo[2]+half[2]+.025,hi[2]-half[2]-.025,7):
                    point=np.array([x,y,z])
                    query.phase='initial_corridor'
                    if not corridor_clear(point):continue
                    query.phase='floor_and_footprint'
                    hit=query.raycast_closest(carb.Float3(*map(float,point)),carb.Float3(0.,0.,-1.),float(point[2]-lo[2]+.05))
                    if hit.get('hit'):
                        floor=float(hit['position'][2])
                        support=self.side_support(query,point,half,floor)
                        if support is None:continue
                        supported+=1
                        point[2]=support+half[2]+.006
                        # Support can be on another shelf below the sampled
                        # opening. Recheck at the actual commanded height.
                        query.phase='supported_height_corridor'
                        if (point[2]+half[2]<=hi[2]+.005 and corridor_clear(point)
                                and self.inside_bounds(source,receiver,point)):
                            if self.destination_clears_payloads(source,point,other_payloads):candidates.append(point)
                            else:occupied_rejections+=1
        self.event('side_support_audit',object=obj,target=target,fully_supported_candidates=supported,
                   occupied_live_payload_rejections=occupied_rejections)
        if live_query is not None:
            self.event('live_door_query_audit',door=live_query.body_path,
                ignored_authored_door_hits=live_query.ignored_authored_door_hits,
                actual_pose_triangle_hits=live_query.live_door_hits,valid_candidates=len(candidates),
                scope='Planning observation only. Original native collision shapes, physics and task predicates unchanged.')
        if not candidates:
            self.event('receiver_blocking_query_audit',object=obj,target=target,
                       hit_counts=query.counts,examples=query.examples)
            self.event('asset_or_access_suspicion',object=obj,target=target,reason='no_free_supported_insertion_corridor',object_extent=(2*half).tolist(),target_extent=(hi-lo).tolist())
            return None
        return min(candidates,key=lambda p:np.linalg.norm(p-np.asarray(tcp)))

    @staticmethod
    def destination_clears_payloads(source,point,others):
        """Leave space for objects already delivered to this receiver."""
        translated=source['corners']+np.asarray(point)-source['position']
        lo,hi=translated.min(0)-.01,translated.max(0)+.01
        return all(np.any(hi<other['corners'].min(0)) or np.any(lo>other['corners'].max(0))
                   for other in others)

    @staticmethod
    def inside_bounds(source,receiver,point):
        rotation=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv()
        bounds=rotation.apply(receiver['corners']-receiver['position'])
        payload=rotation.apply(source['corners']+np.asarray(point)-source['position']-receiver['position'])
        return bool(np.all(payload.min(0)>=bounds.min(0)+.005) and np.all(payload.max(0)<=bounds.max(0)-.005))

    @staticmethod
    def side_corridor_clear(query,point,target_points,forward,left,half):
        import carb
        depth=max(.02,float(point@forward-(target_points@forward).min()))+.08
        for side in (-max(half[0],half[1],.06),0.,max(half[0],half[1],.06)):
            for dz in (-half[2],0.,half[2]):
                end=point+side*left+[0.,0.,dz];start=end-depth*forward
                if query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(*map(float,forward)),depth).get('hit'):return False
        return True

    @staticmethod
    def contact_support_margin(points):
        """Projected centre must lie inside a genuine area of support."""
        from scipy.spatial import ConvexHull,QhullError
        if len(points)<3:return None
        try:hull=ConvexHull(np.asarray(points))
        except QhullError:return None
        return float(np.min(-hull.equations[:,2]/np.linalg.norm(hull.equations[:,:2],axis=1)))

    def rail_support_target(self,query,receiver,half,lower,upper,tcp):
        """Try real upper rails before concluding a desktop predicate conflicts.

        A can can rest on a strip narrower than its base if the centre of
        mass is inside an area of support. Requiring all footprint corners to
        touch rejected these legitimate configurations. No predicate changes.
        """
        import carb
        rotation=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz']))
        candidates=[];best_margin=None;hits=0;sloping_hits=0
        def support(x,y):
            nonlocal sloping_hits
            start=receiver['position']+rotation.apply([x,y,upper[2]+.035])
            hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),float(upper[2]-lower[2]+.15))
            if not hit.get('hit'):return None
            if float(hit.get('normal',[0.,0.,1.])[2])<.85:
                sloping_hits+=1;return None
            p=rotation.inv().apply(np.asarray(hit['position'])-receiver['position'])
            return float(p[2]) if abs(p[2]-upper[2])<=.014 else None
        # Retain6mm of the native10mm footprint tolerance as clearance.
        ranges=[(lower[i]+half[i]-.004,upper[i]-half[i]+.004) for i in (0,1)]
        grids=[np.linspace(a,b,max(2,min(401,math.ceil(max(0.,b-a)/.004)+1))) for a,b in ranges]
        for x in grids[0]:
            for y in grids[1]:
                height=support(x,y)
                if height is None:continue
                hits+=1;points=[];heights=[]
                for dx in np.asarray([-1.,-.5,-.25,0.,.25,.5,1.])*half[0]:
                    for dy in np.asarray([-1.,-.5,-.25,0.,.25,.5,1.])*half[1]:
                        h=support(x+dx,y+dy)
                        if h is not None and abs(h-height)<=.008:points.append([dx,dy]);heights.append(h)
                margin=self.contact_support_margin(points)
                if margin is not None:best_margin=margin if best_margin is None else max(best_margin,margin)
                if margin is not None and margin>=.004:
                    world=receiver['position']+rotation.apply([x,y,float(np.median(heights))+half[2]+.006])
                    candidates.append((world,margin))
        self.event('rail_supported_surface_audit',target=receiver['name'],native_height_hits=hits,
                   rejected_sloping_query_hits=sloping_hits,
                   supported_candidates=len(candidates),best_contact_margin_m=best_margin,
                   candidate_points=[dict(point=point,margin_m=margin) for point,margin in candidates],
                   support_grid_shape=[len(grid) for grid in grids],requested_grid_spacing_m=.004,
                   required_margin_m=.004,note='Actual PhysX support and centre containment, not full footprint support; physical outcome still decides.')
        if not candidates:return None
        point,margin=min(candidates,key=lambda row:np.linalg.norm(row[0]-np.asarray(tcp)))
        query.phase='selected_upper_support'
        probes=[]
        for dx,dy in ((0.,0.),(.015,0.),(-.015,0.),(0.,.015),(0.,-.015)):
            start=point+[dx,dy,.05]
            hit=query.raycast_closest(carb.Float3(*map(float,start)),carb.Float3(0.,0.,-1.),.25)
            position=hit.get('position');normal=hit.get('normal')
            probes.append(dict(origin=start,hit=bool(hit.get('hit')),
                               position=None if position is None else [float(v) for v in position],
                               collider=str(hit.get('collision',hit.get('rigidBody',''))),
                               distance=None if hit.get('distance') is None else float(hit['distance']),
                               normal=None if normal is None else [float(v) for v in normal]))
        self.event('selected_upper_support_queries',target=receiver['name'],probes=probes,
                   scope='Original CPU queries, not physical contact or authored triangle support proof.')
        self.event('rail_supported_surface_selected',target=receiver['name'],desired=point,contact_margin_m=margin)
        return point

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
        native_bottom=float(live['corners'][:,2].min())
        mesh_bottom=obj in ('banana','apple')
        bottom=float(tc.geometry_of(obj)['points'][:,2].min()) if mesh_bottom else native_bottom
        start=live['position'].copy();start[2]=bottom-(.002 if mesh_bottom else .02)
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
        release_gap=.001 if mesh_bottom else .006
        desired=live['position'].copy();desired[2]-=max(0.,bottom-support-release_gap)
        reached=self.object_center_to(obj,desired)
        self.backend._settle_robot(15)
        after=self.geometry(obj)
        after_bottom=float(tc.geometry_of(obj)['points'][:,2].min()) if mesh_bottom else float(after['corners'][:,2].min())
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
                   descent_geometry='actual_mesh' if mesh_bottom else 'native_bbox',
                   native_bbox_bottom_before_z=native_bottom,
                   native_bbox_bottom_after_z=float(after['corners'][:,2].min()),
                   requested_mesh_support_gap_m=release_gap,
                   motion_reached=bool(reached),contact_limited_release=contact_limited_release)
        return bool(reached or contact_limited_release)

    def clear_released_fingers(self,obj,target,arm):
        """Unhook an opened finger before withdrawing from a side cabinet."""
        if not self.contact_on(arm,obj):return True
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        current=np.asarray(current);rotation=Rotation.from_quat(q)
        live=self.geometry(obj);jaw=rotation.apply([0.,1.,0.])
        top_drawer=(getattr(getattr(self,'task',None),'TASK_KEY',None)=='Task_32_drawer_snack_drawer'
                    and target=='target_drawer')
        center=live['position']
        if top_drawer:
            # The last articulation policy binds 'drawer', so the shared
            # geometry alias can no longer identify this cup. Use its exact
            # task path and current body pose, independent of that adapter.
            _,triangles=live_triangles(self.task.MOVABLE[obj],live)
            points=triangles.reshape(-1,3)
            center=(points.min(0)+points.max(0))*.5
        shift=float(np.clip((center-current)@jaw,-.03,.03))
        if abs(shift)>.003:
            reached=self.move_tcp(current+shift*jaw,arm,step=.01)
            self.backend._settle_robot(15)
            self.event('release_jaw_centering',object=obj,arm=arm,shift_m=shift,
                       motion_reached=bool(reached),contact_after=self.contact_on(arm,obj))
        if not self.contact_on(arm,obj):return True
        if top_drawer:
            # A nominally open finger lifted the cup out of this shallow
            # drawer. Keep the native failure and stop before an upward
            # withdrawal while named contact remains.
            self.event('release_fingers_clear',object=obj,arm=arm,clear=False,
                       upward_withdrawal_blocked=True)
            return False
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
        if self.task.TASK_KEY=='Task_27_banana_redbull_plate_basket':
            # Leave the receiving rim before homing the now-empty hand. The
            # second pickup must not sweep the first delivered object away.
            result=self.tools['navigate_relative'](forward_m=-.18)
            self.event('released_payload_clearance',object=obj,result=result)
        self.prepare(preserve=[h['arm'] for h in self.held.values()])

    def finish_verified_release(self,obj,native_reached):
        if native_reached:
            self.finish_placement(obj)
            return
        if self.task.TASK_KEY not in ('Task_25_drawer_apple_basket','Task_34_fenda_redbull_trashcan'):return
        # A failed placement predicate does not mean the object remains in
        # the hand. Retaining a ghost payload blocks the independent drawer
        # close and the other can's genuine pickup. Keep all native failures.
        if any(self.contact_on(a,obj) for a in (0,1)):return
        intermediate=(self.task.TASK_KEY=='Task_25_drawer_apple_basket' and obj=='apple'
                      and not self.held[obj].get('apple_rest_grasp'))
        self.event('released_payload_failed_native_placement',object=obj,
                   original_native_placement_reached=False,actual_finger_contacts=False)
        self.finish_placement(obj)
        if intermediate:
            self._apple_regrasp_pending=True
            self.event('apple_intermediate_released',original_native_placement_reached=False,
                       side_regrasp_pending=True)

    def place_stage(self, name, spec):
        obj,target,mode=spec['object'],spec['target'],spec['mode']
        check_release_contacts=(mode=='inside' and (not self.top_entry(target)
            or (self.task.TASK_KEY=='Task_32_drawer_snack_drawer' and target=='target_drawer')))
        if obj not in self.held: return False
        arm=self.held[obj]['arm']
        if self.held[obj].get('release_attempted'):
            if check_release_contacts and not self.clear_released_fingers(obj,target,arm):return False
            self.backend._settle_robot(45)
            reached=self.done(name)
            self.finish_verified_release(obj,reached)
            self.event('placement_release_retry',object=obj,target=target,milestone_reached=reached)
            return reached
        if not self.tools['check_object_in_hand'](arm=arm):
            self.event('lost_grasp',object=obj,before='destination_navigation');return False
        if not self.prepare_delivery(obj,target): return False
        # A held object is backed clear of its source before a room-scale turn.
        if not self.held[obj].get('source_cleared'):
            result=self.tools['navigate_relative'](forward_m=-.18)
            if not result.get('success'):
                if (self.task.TASK_KEY!='Task_31_biscuit_table'
                        or not self.alternate_box_source_retreat(obj)):return False
            self.held[obj]['source_cleared']=True
        top_drawer=(getattr(self.task,'TASK_KEY',None)=='Task_32_drawer_snack_drawer'
                    and mode=='inside'and self.top_entry(target))
        aligned_arm=arm if(mode in('surface','tray')or top_drawer)and not self.held[obj].get('bimanual')else None
        apple_rest_grasp=(self.task.TASK_KEY=='Task_25_drawer_apple_basket'
                          and obj=='apple' and self.held[obj].get('apple_rest_grasp'))
        if (not getattr(self,'receiver_door_hold',None) and not apple_rest_grasp
                and not self.navigate(target,shoulder_arm=aligned_arm)):return False
        if not self.tools['check_object_in_hand'](arm=arm):
            self.event('lost_grasp',object=obj,before='placement');return False
        if apple_rest_grasp and not self.orient_apple_for_rest(obj):return False
        if apple_rest_grasp and not self.held[obj].get('apple_rest_place_docked'):
            if not self.navigate(target,shoulder_arm=arm):return False
            self.held[obj]['apple_rest_place_docked']=True
        if self.task.TASK_KEY in ('Task_26_door_bbottle','Task_29_potato_plate_microwave','Task_33_table_drink_snack_door'):
            opening=next(n for n,s in self.task.STAGES.items() if s['kind']=='open' and s['fixed']==target)
            hold=getattr(self,'receiver_door_hold',None)
            if not hold or not self.contact_on(hold['arm'],hold['object'],require_closed=True) or not self.receiver_live_open(opening):
                if not self.joint_stage(opening,self.task.STAGES[opening]):return False
        if top_drawer:
            from cup_radial_rest_motion import orient
            if not orient(self,obj):return False
        desired=self.placement_target(obj,target,mode)
        self.event('placement_target',object=obj,target=target,mode=mode,desired=desired)
        if desired is None: return False
        # Raise above a receiving rim before horizontal translation.
        if mode in ('surface','tray') or self.top_entry(target):
            receiver=self.geometry(target);live=self.geometry(obj)
            clearance=float(receiver['corners'][:,2].max())+np.ptp(live['corners'][:,2])*.5+.05
            raised=live['position'].copy();raised[2]=max(raised[2],clearance)
            if not self.object_center_to(obj,raised): return False
            if mode=='surface':
                # A narrow valid rail may be near a far corner of the desk.
                # Dock relative to the real support point before extending
                # the arm, rather than keeping a desk-centre dock.
                if not self.navigate(target,shoulder_arm=arm,dock_point=desired,
                                     dock_distances=(.48,.56,.64,.72,.80,.88,.96)):return False
        else:
            # Align the payload with the measured opening while still in
            # front of the cabinet; advancing at travel height hits shelves.
            if not self.redock_for_insertion(obj,desired):return False
            outside=self.geometry(obj)['position'].copy();outside[2]=desired[2]
            if not self.object_center_to(obj,outside): return False
            forward=self.receiver_inward(target)
            if forward is not None:
                receiver=self.geometry(target)
                depth=max(.02,float(desired@forward-(receiver['corners']@forward).min()))+.10
                entry=desired-depth*forward
                self.event('receiver_entry_waypoint',object=obj,target=target,entry=entry,inward=forward)
                if not self.object_center_to(obj,entry):return False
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
        if top_drawer:
            desired=np.asarray(self.held[obj].pop('_selected_supported_drawer_centre',desired))
        if ((mode=='tray' and obj in ('redbull','banana','biscuit','apple'))
                or (mode=='surface' and getattr(self,'actual_desktop_witness',False))):
            if not self.supported_redbull_release(obj,target): return False
        if top_drawer:
            from above_rim_drawer_release import ready
            if not ready(self,obj,target,desired):return False
        # The measured IK tolerance can be reached while the payload is still
        # moving. Let the closed grasp settle before changing jaw contact.
        if mode=='inside' and not self.top_entry(target):self.backend._settle_robot(24)
        if self.held[obj].get('bimanual'):
            from bimanual import release
            release(self,obj)
        else:self.tools['open_gripper'](arm=arm)
        self.held[obj]['release_attempted']=True
        if check_release_contacts and not self.clear_released_fingers(obj,target,arm):return False
        self.backend._settle_robot(45)
        current,q=self.tools['get_current_eef_pose'](arm=arm)
        retreat=np.asarray(current)+([0.,0.,.10] if mode in ('surface','tray') or self.top_entry(target) else -.12*Rotation.from_quat(q).apply([1.,0.,0.]))
        self.move_tcp(retreat,arm)
        self.backend._settle_robot(60)
        if top_drawer:
            from release_clearance_and_sampling import clear_and_settle
            if not clear_and_settle(self,name,obj,target):
                from close_released_receiver import close_and_recheck
                return close_and_recheck(self,name,obj,target)
        reached=self.done(name)
        self.event('placement_result',stage=name,object=obj,target=target,milestone_reached=reached,geometry=self.geometry(obj))
        self.finish_verified_release(obj,reached)
        return reached

    def recover_tray_payloads(self,failures):
        if self.task.TASK_KEY=='Task_25_drawer_apple_basket':return apple_regrasp.recover(self,failures)
        if self.task.TASK_KEY!='Task_27_banana_redbull_plate_basket':return False
        counts=getattr(self,'_tray_recoveries',{});self._tray_recoveries=counts
        changed=False
        candidates=dict(self.held)
        for name,spec in self.task.STAGES.items():
            if (spec['kind']=='grasp' and self.done(name) and spec['object'] not in candidates
                    and counts.get(spec['object'],0)<2):
                candidates[spec['object']]={'arm':0,'release_attempted':True}
        for obj,hold in list(candidates.items()):
            place=next(n for n,s in self.task.STAGES.items() if s['kind']=='place' and s['object']==obj)
            if self.done(place):continue
            if not hold.get('release_attempted') and self.payload_contact(obj):continue
            changed=True;self.held.pop(obj,None)
            self.tools['open_gripper'](arm=hold['arm'])
            grasp=next(n for n,s in self.task.STAGES.items() if s['kind']=='grasp' and s['object']==obj)
            for _ in range(max(0,2-counts.get(obj,0))):
                counts[obj]=counts.get(obj,0)+1
                self.event('tray_reacquire_attempt',object=obj,attempt=counts[obj],after_release=hold.get('release_attempted',False))
                self.grasp_stage(grasp,self.task.STAGES[grasp])
                if obj in self.held and self.payload_contact(obj):
                    failures[place]=0
                    break
                self.held.pop(obj,None)
            if obj not in self.held:
                failures[place]=2
                self.event('tray_reacquire_exhausted',object=obj,attempts=counts.get(obj,0))
        return changed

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
            if self.recover_tray_payloads(failures):
                done,success=self.status()
                if success:return True
            pending=[(n,s) for n,s in self.task.STAGES.items() if not done[n] and all(done.get(d,False) for d in s.get('after',()))]
            if self.held:
                preferred=[(n,s) for n,s in pending if s['kind']=='place' and s['object'] in self.held]
                preferred += [(n,s) for n,s in pending if s['kind']=='navigate' and any(s['object']==p['target'] for p in self.task.STAGES.values() if p['kind']=='place' and p['object'] in self.held)]
                preferred += [(n,s) for n,s in pending if s['kind']=='close']
            else:
                preferred=[(n,s) for n,s in pending if s['kind'] in ('open','close')]
                if self.task.TASK_KEY=='Task_27_banana_redbull_plate_basket':
                    # The taller can is within the banana's open-hand sweep.
                    # Remove it first without altering task dependencies.
                    preferred=[(n,s) for n,s in pending if s['kind']=='grasp' and s['object']=='redbull']+preferred
                elif self.task.TASK_KEY=='Task_26_door_bbottle':
                    preferred=[(n,s) for n,s in pending if s['kind']=='grasp']+preferred
                elif self.task.TASK_KEY in ('Task_29_potato_plate_microwave','Task_33_table_drink_snack_door',
                                           'Task_34_fenda_redbull_trashcan'):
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
