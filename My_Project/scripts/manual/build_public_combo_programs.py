"""Build standalone public-API combo policies from the validated public helpers.

Host-only builder. No legacy oracle, task module, scene file or simulator state
is loaded into a policy. Scene understanding uses the same public perception
and room navigation interfaces available to benchmark agents.
"""
from pathlib import Path
import hashlib
import json

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'manual_codes/single_skill/task_15_cup_opened_cabinet.py'
TARGET=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal')


def namespaced_public_reference(path,prefix):
    """Embed a proven public policy statically, without runtime imports/exec."""
    import ast
    source=path.read_text().rsplit('\nRESULT =',1)[0]
    if prefix=='_validated_brown_':
        fn=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name=='swing_door')
        lines=source.splitlines(keepends=True)
        swing=''.join(lines[fn.lineno-1:fn.end_lineno])
        anchor='\n    backed_off = False\n'
        if swing.count(anchor)!=1:raise RuntimeError('Brown short-handle options anchor changed')
        swing=swing.replace(anchor,
            '\n    short_bar = bool(vertical_bar and float(np.max(span)) <= .08 and np.linalg.norm(span[:2]) <= .08)\n'
            '    if direction > 0 and short_bar:\n'
            '        options += ((arm, math.pi/2, .008), (arm, math.pi/2, .025), (1-arm, math.pi/2, .008), (arm, math.pi/2, 0.))\n'+anchor)
        anchor='    for attempt, (candidate_arm, wrist_roll, retreat) in enumerate(options):\n'
        if swing.count(anchor)!=1:raise RuntimeError('Brown candidate loop anchor changed')
        swing=swing.replace(anchor,anchor+'        knob_candidate = not vertical_bar or (short_bar and bool(wrist_roll))\n')
        swing=swing.replace('if direction > 0 and not vertical_bar and not empty_knob_recovery_used:',
            'if direction > 0 and knob_candidate and not empty_knob_recovery_used:')
        swing=swing.replace('refresh_empty_scene = (not vertical_bar and arc_reference is None',
            'refresh_empty_scene = (knob_candidate and arc_reference is None')
        source=''.join(lines[:fn.lineno-1])+swing+''.join(lines[fn.end_lineno:])
    if prefix in ('_validated_microwave_','_validated_green_'):
        if prefix=='_validated_green_':
            anchor="green_feedback = bool(opening_leaf_feedback and object_name == 'green cabinet door')"
            if source.count(anchor)!=1:raise RuntimeError('Green leaf feedback anchor changed')
            source=source.replace(anchor,"green_feedback = bool(object_name == 'green cabinet door')")
            source=source.replace('feedback_interval = 6 if green_feedback else 3','feedback_interval = 3')
            # Keep feedback semantics aligned with the combination scene's
            # public blue/turquoise handle acquisition, including Molmo checks.
            query_anchor="queries = [object_name+' handle']"
            if source.count(query_anchor)!=1:raise RuntimeError('Green feedback query anchor changed')
            source=source.replace(query_anchor,'queries = combo_swing_handle_queries(object_name)')
            source=source.replace("query = object_name+' handle'",'query = combo_swing_handle_queries(object_name)[0]')
            point_anchor='reverse_point is None or len(reverse_point) != 2\n'
            if source.count(point_anchor)!=1:raise RuntimeError('Green nullable point anchor changed')
            source=source.replace(point_anchor,point_anchor+
                '                    or reverse_point[0] is None or reverse_point[1] is None\n')
        before="""        if completed == steps and not (final_observed_progress is not None
                and final_observed_progress < arc_reference['requested_radians']-math.radians(6.)):
"""
        after="""        if monitor_leaf and completed == steps and final_observed_progress is None:
            current_scene = reobserve_swing_door(object_name, arc_reference)
            if current_scene is not None:
                final_observed_progress = max(0., sign * observed_swing_angle(arc_reference, current_scene[1]))
        if completed == steps and (not monitor_leaf or final_observed_progress is not None) and not (final_observed_progress is not None
                and final_observed_progress < arc_reference['requested_radians']-math.radians(6.)):
"""
        if source.count(before)!=1:raise RuntimeError('Microwave observed completion anchor changed')
        source=source.replace(before,after)
    tree=ast.parse(source)
    names=set()
    for node in tree.body:
        if isinstance(node,ast.FunctionDef):names.add(node.name)
        if isinstance(node,ast.Assign):
            for target in node.targets:
                names.update(n.id for n in ast.walk(target)if isinstance(n,ast.Name))
    keyword_renames={node.name:{arg.arg:prefix+arg.arg
        for arg in node.args.args+node.args.kwonlyargs if arg.arg in names}
        for node in tree.body if isinstance(node,ast.FunctionDef)}
    class Rename(ast.NodeTransformer):
        def visit_Call(self,node):
            # Rename only keywords of this embedded function's declared
            # parameters. Public tool keywords retain their API spelling.
            mapping=keyword_renames.get(node.func.id,{}) if isinstance(node.func,ast.Name) else {}
            for keyword in node.keywords:
                if keyword.arg in mapping:keyword.arg=mapping[keyword.arg]
            return self.generic_visit(node)
        def visit_Name(self,node):
            if node.id in names:node.id=prefix+node.id
            return node
        def visit_FunctionDef(self,node):
            if node.name in names:node.name=prefix+node.name
            return self.generic_visit(node)
        def visit_arg(self,node):
            if node.arg in names:node.arg=prefix+node.arg
            return node
        def visit_Global(self,node):
            node.names=[prefix+n if n in names else n for n in node.names]
            return node
    return ast.unparse(ast.fix_missing_locations(Rename().visit(tree)))+'\n'


BROWN_REFERENCE_DISPATCH=r'''
COMBO_MODERN_SWING=swing_door
COMBO_BROWN_BODY_ARC=True

def swing_door(object_name,degrees,arm=ARM_PRIMARY,segments=8,direction=1.,observed=None,**options):
    if object_name=='brown cabinet door' and direction>0:
        if COMBO_BROWN_BODY_ARC:return combo_body_arc_open(object_name,degrees,arm,observed)
        _validated_brown_bind(_TOOLS)
        _validated_brown__PERCEPTION_LABELS.update(_PERCEPTION_LABELS)
        return _validated_brown_swing_door(object_name,degrees,arm=arm,segments=segments,
            direction=direction,observed=observed)
    return COMBO_MODERN_SWING(object_name,degrees,arm=arm,segments=segments,
        direction=direction,observed=observed,**options)
'''

BROWN_OPENING_REFERENCE_DISPATCH=r'''
COMBO_BROWN_REFERENCE_GEOMETRY=_validated_brown_geometry_of

def _validated_brown_geometry_of(name,support_name=None):
    if name=='brown cabinet door':
        return combo_brown_cabinet_panel()
    if name=='brown cabinet door handle':
        return combo_geometry_with_handle(name,support_name=support_name)
    return COMBO_BROWN_REFERENCE_GEOMETRY(name)

COMBO_BROWN_MODERN_RUN_COMPONENT=run_component

def run_component(stem,namespace):
    if stem!='task_12_open_doorB1':return COMBO_BROWN_MODERN_RUN_COMPONENT(stem,namespace)
    globals()['COMBO_BROWN_VIEW_REFRAMED']=False
    original_close=namespace['close_gripper']
    def tracked_close(*args,**kwargs):
        arm=kwargs.get('arm',args[0] if args else 0)
        result=original_close(*args,**kwargs)
        globals()['COMBO_LAST_FIXTURE_ARM']=arm
        return result
    tools=dict(namespace)
    tools['close_gripper']=tracked_close
    try:return _validated_brown_run(stem,tools)
    finally:globals()['close_gripper']=original_close
'''

BROWN_REFERENCE_VIEW_DISPATCH=r'''
COMBO_BROWN_REFERENCE_OBSERVE=_validated_brown_observe_door
COMBO_BROWN_VIEW_REFRAMED=False

def _validated_brown_observe_door(object_name,closer=False):
    global COMBO_BROWN_VIEW_REFRAMED
    observed=COMBO_BROWN_REFERENCE_OBSERVE(object_name,closer=closer)
    if observed is not None or object_name!='brown cabinet door':return observed
    if COMBO_BROWN_VIEW_REFRAMED:return None
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    current=float(get_current_joint_positions()[3])
    if not np.isfinite(current) or current<.15:return None
    # A roof-heavy view leaves the small handle at the image's lower edge.
    # One empty-hand camera-height search retains all original mask/shape
    # gates; no authored handle position or success state is used.
    COMBO_BROWN_VIEW_REFRAMED=True
    if move_lift(max(.05,current-.10)) is False:return None
    save_current_observation('combo_brown_lower_camera_retry')
    return COMBO_BROWN_REFERENCE_OBSERVE(object_name,closer=False)
'''

BROWN_REFERENCE_HEIGHT_DISPATCH=r'''
COMBO_BROWN_REFERENCE_SWING=_validated_brown_swing_door

def _validated_brown_swing_door(object_name,degrees,arm=0,segments=8,direction=1.0,observed=None):
    if object_name=='brown cabinet door' and direction>0:
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
        observed=observed if observed is not None else _validated_brown_observe_door(object_name)
        if observed is None:return False
        _,handle=observed
        tcp,_=get_current_eef_pose(arm=arm)
        current=float(get_current_joint_positions()[3])
        desired=float(np.clip(current+float(np.median(handle['points'][:,2]))-float(tcp[2]),.05,.46))
        if abs(desired-current)>.015:
            if move_lift(desired)is False:return False
            observed=_validated_brown_observe_door(object_name)
            if observed is None:return False
    return COMBO_BROWN_REFERENCE_SWING(object_name,degrees,arm=arm,segments=segments,
        direction=direction,observed=observed)
'''

BROWN_REFERENCE_DEGREES_DISPATCH=r'''
COMBO_BROWN_REFERENCE_DEGREES=_validated_brown__degrees

def _validated_brown__degrees(spec,stem):
    if stem=='task_12_open_doorB1' and spec[0]=='swing_open':return 68.
    return COMBO_BROWN_REFERENCE_DEGREES(spec,stem)
'''

GREEN_REFERENCE_DEGREES_DISPATCH=r'''
COMBO_GREEN_REFERENCE_DEGREES=_validated_green__degrees

def _validated_green__degrees(spec,stem):
    if stem=='task_06_open_doorA1' and spec[0]=='swing_open':return 68.
    return COMBO_GREEN_REFERENCE_DEGREES(spec,stem)
'''


BROWN_REFERENCE_STAGING_DISPATCH=r'''
COMBO_BROWN_REFERENCE_STAGE=_validated_brown__stage_door_pregrasp

def combo_brown_retry_staging_height(pregrasp,quaternion,arm):
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    tcp,_=get_current_eef_pose(arm=arm)
    current=float(get_current_joint_positions()[3])
    target=np.asarray(pregrasp,dtype=float)
    tcp=np.asarray(tcp,dtype=float)
    if target.shape!=(3,) or tcp.shape!=(3,) or not np.isfinite(np.r_[target,tcp,current]).all():return False
    desired=float(np.clip(current+target[2]-tcp[2],.05,.46))
    if abs(desired-current)<=.015:return False
    if move_lift(desired) is False:return False
    try:return bool(move_hand((pregrasp,to_xyzw(quaternion)),arm=arm,allow_lift=True))
    except (ValueError,RuntimeError,TimeoutError):return False

def _validated_brown__stage_door_pregrasp(pregrasp,quaternion,arm,allow_backoff=True,
                                        allow_heading_recovery=False):
    if COMBO_ALLOW_LIFT_STAGING:
        try:staged=bool(move_hand((pregrasp,to_xyzw(quaternion)),arm=arm,allow_lift=True))
        except (ValueError,RuntimeError,TimeoutError):staged=False
        if staged:return True,False
    original=COMBO_BROWN_REFERENCE_STAGE(pregrasp,quaternion,arm,
        allow_backoff=allow_backoff,allow_heading_recovery=allow_heading_recovery)
    # The first planned grasp may consume carriage travel. Homing in the
    # original fallback keeps that lower carriage and can make the same
    # handle unreachable at fixed height. Re-stage from measured public TCP.
    if not original[0] and COMBO_ALLOW_LIFT_STAGING:
        if combo_brown_retry_staging_height(pregrasp,quaternion,arm):return True,original[1]
    return original
'''


GREEN_REFERENCE_DISPATCH=r'''
COMBO_GREEN_REFERENCE_OPEN=True
COMBO_GREEN_REFERENCE_OBSERVE=_validated_green_observe_door
COMBO_GREEN_WIDER_VIEW_USED=False

def _validated_green_observe_door(object_name,closer=False):
    global COMBO_GREEN_WIDER_VIEW_USED
    observed=COMBO_GREEN_REFERENCE_OBSERVE(object_name,closer=closer)
    if observed is not None or object_name!='green cabinet door':return observed
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    if not COMBO_GREEN_WIDER_VIEW_USED:
        COMBO_GREEN_WIDER_VIEW_USED=True
        if navigate_relative(forward_m=-.20).get('success'):
            save_current_observation('combo_green_postdock_wider_view')
            observed=COMBO_GREEN_REFERENCE_OBSERVE(object_name,closer=False)
            if observed is not None:return observed
    # A body-only dock can crop the knob out of the head image. Reuse the
    # existing public target-relative views only after normal observation
    # fails, then rebuild both panel and handle from the resulting view.
    if not combo_blue_cabinet_view():return None
    return COMBO_GREEN_REFERENCE_OBSERVE(object_name,closer=False)
COMBO_GREEN_ORIGINAL_REFERENCE_GEOMETRY=_validated_green_geometry_of

def _validated_green_geometry_of(name,support_name=None):
    # The combination scene presents a blue/turquoise cabinet. Keep the
    # independent contact/arc controller, but share the public colour-qualified
    # panel and panel-compatible handle observations already used by composition.
    if name in ('green cabinet door','green cabinet door handle'):
        return combo_geometry_with_handle(name,support_name=support_name)
    return COMBO_GREEN_ORIGINAL_REFERENCE_GEOMETRY(name,support_name=support_name)
COMBO_GREEN_MODERN_RUN_COMPONENT=run_component

def run_component(stem,namespace):
    global COMBO_GREEN_WIDER_VIEW_USED
    if stem!='task_06_open_doorA1':return COMBO_GREEN_MODERN_RUN_COMPONENT(stem,namespace)
    COMBO_GREEN_WIDER_VIEW_USED=False
    globals()['COMBO_LAST_BLUE_BODY']=None
    # Record the actual closing hand through the public call, so composition
    # clears the hand used by the independent reference after it releases.
    original_close=namespace['close_gripper']
    def tracked_close(*args,**kwargs):
        arm=kwargs.get('arm',args[0] if args else 0)
        result=original_close(*args,**kwargs)
        globals()['COMBO_LAST_FIXTURE_ARM']=arm
        return result
    tools=dict(namespace)
    tools['close_gripper']=tracked_close
    try:return _validated_green_run(stem,tools)
    finally:globals()['close_gripper']=original_close
'''

GREEN_REFERENCE_HEIGHT_DISPATCH=r'''
COMBO_GREEN_REFERENCE_SWING=_validated_green_swing_door

def _validated_green_swing_door(object_name,degrees,arm=0,segments=8,direction=1.0,observed=None,**options):
    if object_name=='green cabinet door' and direction>0:
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
        observed=observed if observed is not None else _validated_green_observe_door(object_name)
        if observed is None:return False
        _,handle=observed
        tcp,_=get_current_eef_pose(arm=arm)
        current=float(get_current_joint_positions()[3])
        desired=float(np.clip(current+float(np.median(handle['points'][:,2]))-float(tcp[2]),.05,.46))
        if abs(desired-current)>.015:
            if move_lift(desired) is False:return False
            observed=_validated_green_observe_door(object_name)
            if observed is None:return False
    return COMBO_GREEN_REFERENCE_SWING(object_name,degrees,arm=arm,segments=segments,
        direction=direction,observed=observed,**options)
'''

MICROWAVE_GEOMETRY_DISPATCH=r'''
COMBO_REFERENCE_MICROWAVE_GEOMETRY=_validated_microwave_geometry_of

def _validated_microwave_geometry_of(name,support_name=None):
    # The independent opener must see the same moving leaf as composition,
    # rather than reselecting a stationary control panel with a generic label.
    if name=='microwave door':
        panel=combo_microwave_window_frame()
        if panel is not None:return panel
    return COMBO_REFERENCE_MICROWAVE_GEOMETRY(name)
'''

MICROWAVE_REFERENCE_DISPATCH=r'''
COMBO_MICROWAVE_REFERENCE_OPEN=True
COMBO_MODERN_RUN_COMPONENT=run_component
COMBO_REFERENCE_MICROWAVE_DEGREES=_validated_microwave__degrees
COMBO_REFERENCE_MICROWAVE_RAW_OBSERVE=_validated_microwave_observe_door

def combo_microwave_observed_front(object_name,closer=False):
    observed=COMBO_REFERENCE_MICROWAVE_RAW_OBSERVE(object_name,closer=closer)
    if (observed is not None and object_name=='microwave door'
            and not check_object_in_hand(arm=0) and not check_object_in_hand(arm=1)):
        panel,handle=observed
        # The independent observer can recover a narrow bar after generic
        # handle segmentation fails. Refine the panel with that recovered
        # handle too, before deriving the first hinge arc.
        panel=combo_vertical_door_front(panel,handle,get_robot_position()[0][:2])
        return panel,handle
    return observed

COMBO_REFERENCE_MICROWAVE_OBSERVE=combo_microwave_observed_front
COMBO_REFERENCE_MICROWAVE_STAGE=_validated_microwave__stage_door_pregrasp
COMBO_REFERENCE_MICROWAVE_CURRENT=_validated_microwave_current_articulation_observation

def _validated_microwave_current_articulation_observation(object_name,previous=None,stationary_handle=False):
    if (object_name=='microwave door' and stationary_handle and previous is not None
            and not check_object_in_hand(arm=0) and not check_object_in_hand(arm=1)):
        fresh=COMBO_REFERENCE_MICROWAVE_OBSERVE(object_name,closer=False)
        if fresh is not None:
            before=np.asarray(previous[1]['points'],dtype=float)
            after=np.asarray(fresh[1]['points'],dtype=float)
            if len(before)>=4 and len(after)>=4 and np.isfinite(before).all() and np.isfinite(after).all():
                delta=np.median(after,axis=0)-np.median(before,axis=0)
                if (np.linalg.norm(delta[:2])<=.08 and abs(float(delta[2]))<=.06
                        and _validated_microwave_handle_fits_panel(*fresh)):
                    # The compatible knob anchors identity after docking.
                    # A distant window mask can include unrelated depth;
                    # replace that panel before creating the first arc.
                    return fresh
    return COMBO_REFERENCE_MICROWAVE_CURRENT(object_name,previous,stationary_handle=stationary_handle)


def _validated_microwave__stage_door_pregrasp(pregrasp,quaternion,arm,
        allow_backoff=True,allow_heading_recovery=False):
    staged,used_backoff=COMBO_REFERENCE_MICROWAVE_STAGE(pregrasp,quaternion,arm,
        allow_backoff=allow_backoff,allow_heading_recovery=allow_heading_recovery)
    if staged:return staged,used_backoff
    # Empty-hand staging need not keep the search camera's carriage height.
    # Let the normal collision planner choose lift once; held-contact arcs
    # still use the original fixed-height commands after acquisition.
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False,used_backoff
    try:
        staged=bool(move_hand((pregrasp,_validated_microwave_to_xyzw(quaternion)),
            arm=arm,allow_lift=True))
    except (ValueError,RuntimeError):
        staged=False
    return staged,used_backoff

COMBO_MICROWAVE_WIDER_VIEW_USED=False

def _validated_microwave_observe_door(object_name,closer=False):
    global COMBO_MICROWAVE_WIDER_VIEW_USED
    observed=COMBO_REFERENCE_MICROWAVE_OBSERVE(object_name,closer=closer)
    if observed is not None or closer or object_name!='microwave door':return observed
    if COMBO_MICROWAVE_WIDER_VIEW_USED:return None
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    # A close dock can crop the door face below the head camera. Change the
    # public view once, then retain the original panel/handle identity gates.
    COMBO_MICROWAVE_WIDER_VIEW_USED=True
    if not navigate_relative(forward_m=-.20).get('success'):return None
    save_current_observation('combo_microwave_postdock_wider_view')
    observed=COMBO_REFERENCE_MICROWAVE_OBSERVE(object_name,closer=False)
    if observed is not None:return observed
    # The high search view can expose the housing roof while cropping its
    # front. Change only an empty-hand camera height, then recheck identity.
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    current=float(get_current_joint_positions()[3])
    lower=max(.05,current-.10)
    if current-lower<.015 or move_lift(lower) is False:return None
    save_current_observation('combo_microwave_lower_front_view')
    return COMBO_REFERENCE_MICROWAVE_OBSERVE(object_name,closer=False)

def _validated_microwave__degrees(spec,stem):
    # Leave8degrees above native60, including the reference6degree observation window,
    # rather than spending contact/regrasp cycles to finish the old90-degree
    # single-component command before moving on to food placement.
    if stem=='task_18_open_microwaveA' and spec[0]=='swing_open':return 68.
    return COMBO_REFERENCE_MICROWAVE_DEGREES(spec,stem)
COMBO_REFERENCE_MICROWAVE_REOBSERVE=_validated_microwave_reobserve_swing_door

def _validated_microwave_reobserve_swing_door(object_name,reference):
    observed=COMBO_REFERENCE_MICROWAVE_REOBSERVE(object_name,reference)
    if observed is not None:return observed
    if object_name!='microwave door':return None
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    # A slipping open door can fill/crop the close working image. One checked
    # retreat changes visibility; retain all original continuity gates.
    retreat=navigate_relative(forward_m=-.15)
    if not retreat.get('success'):return None
    save_current_observation('combo_microwave_reacquire_wider_view')
    return COMBO_REFERENCE_MICROWAVE_REOBSERVE(object_name,reference)

def run_component(stem,namespace):
    global COMBO_MICROWAVE_WIDER_VIEW_USED
    if stem=='task_18_open_microwaveA':
        COMBO_MICROWAVE_WIDER_VIEW_USED=False
        original_close=namespace['close_gripper']
        def tracked_close(*args,**kwargs):
            arm=kwargs.get('arm',args[0] if args else 0)
            result=original_close(*args,**kwargs)
            globals()['COMBO_LAST_FIXTURE_ARM']=arm
            return result
        tools=dict(namespace)
        tools['close_gripper']=tracked_close
        try:return _validated_microwave_run(stem,tools)
        finally:globals()['close_gripper']=original_close
    return COMBO_MODERN_RUN_COMPONENT(stem,namespace)
'''

SUPPORT=r'''

# Public-API composition: all geometry below comes from RGB-D tools.
COMBO_FIXTURE_VIEWS={}
COMBO_LAST_BLUE_BODY=None
COMBO_FOUND_SOURCE_ROOMS={}
COMBO_CLOSING_FIXTURE=None
COMBO_PROTECTED_CARRY_ARM=None
COMBO_LAST_FIXTURE_ARM=None
COMBO_ORIGINAL_NAVIGATE_TO=navigate_to
COMBO_ORIGINAL_GEOMETRY=geometry_of
COMBO_ALLOW_LIFT_STAGING=False
COMBO_ALLOW_DRAWER_LIFT=False
COMBO_ORIGINAL_STAGE_DOOR_PREGRASP=_stage_door_pregrasp
COMBO_ORIGINAL_DEGREES=_degrees
COMBO_ORIGINAL_DISTANCE=_distance
COMBO_ORIGINAL_REDOCK_OPENING=redock_current_opening_contact


def combo_body_arc_open(object_name,degrees,arm,observed):
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    scene=observed if observed is not None else observe_door(object_name)
    if scene is None:return False
    panel,handle=scene
    base,_,yaw=get_robot_position()
    grasp=np.median(handle['points'],axis=0)
    forward,hinge=panel_frame(panel['points'],grasp,np.asarray(base)[:2])
    arm=contact_arm_from_observed_pose(grasp,base,yaw,default_arm=arm)
    span=np.ptp(handle['points'],axis=0)
    vertical=span[2]>1.8*max(float(span[0]),float(span[1]),.008)
    quaternion=horizontal_wxyz(forward)
    if not vertical:quaternion=rotate_wxyz(quaternion,forward,math.pi/2)
    preferred_arm=arm
    def reached(position,allow_lift):
        try:
            result=move_hand((position,to_xyzw(quaternion)),arm=arm,allow_lift=allow_lift)
        except (ValueError,RuntimeError) as error:
            _log(f'Body-arc precontact planner rejected state: {error}')
            result=False
        if not result:
            _log('Body-arc precontact planner failed; try public IK/joint staging')
            try_move_to(position,quaternion,arm=arm,include_lift=allow_lift,max_steps=80)
        actual,q=get_current_eef_pose(arm=arm)
        return bool(np.linalg.norm(np.asarray(actual)-position)<=.015
            and (Rotation.from_quat(q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude()<=math.radians(7.))
    contacted=False
    for arm in (preferred_arm,1-preferred_arm):
        open_gripper(arm=arm)
        # Keep the carriage chosen from the observed handle through both
        # stages, rather than fixing a newly optimized pregrasp height only
        # when the contact solve starts. Try the other hand if it is cramped.
        if reached(grasp-.08*forward,False) and reached(grasp,False):
            close_gripper(arm=arm)
            if check_object_in_hand(arm=arm):
                contacted=True
                break
        open_gripper(arm=arm)
        if not home(arm):return False
    if not contacted:return False
    initial_base,_,initial_yaw=get_robot_position()
    initial_base=np.asarray(initial_base,dtype=float)
    initial_tcp,initial_q=get_current_eef_pose(arm=arm)
    initial_tcp=np.asarray(initial_tcp,dtype=float)
    initial_rotation=Rotation.from_quat(initial_q)
    radius=initial_tcp[:2]-hinge
    tangent=np.array([-radius[1],radius[0]])
    sign=1. if float(np.dot(tangent,initial_base[:2]-initial_tcp[:2]))>=0 else -1.
    target=math.radians(min(85.,float(degrees)+10.))
    steps=int(math.ceil(target/math.radians(7.5)))
    previous=0.
    for index in range(1,steps+1):
        theta=sign*target*index/steps;c,s=math.cos(theta),math.sin(theta)
        rotation=np.array([[c,-s],[s,c]])
        xy=hinge+rotation@(initial_base[:2]-hinge)
        yaw=math.atan2(math.sin(initial_yaw+theta),math.cos(initial_yaw+theta))
        result=navigate_to_pose([float(xy[0]),float(xy[1]),float(yaw)])
        if not check_object_in_hand(arm=arm):return False
        current,_,actual_yaw=get_robot_position()
        actual,actual_q=get_current_eef_pose(arm=arm)
        current=np.asarray(current,dtype=float);actual=np.asarray(actual,dtype=float)
        delta=math.atan2(math.sin(actual_yaw-initial_yaw),math.cos(actual_yaw-initial_yaw))
        c,s=math.cos(delta),math.sin(delta);body_rotation=np.array([[c,-s],[s,c]])
        expected=current[:2]+body_rotation@(initial_tcp[:2]-initial_base[:2])
        desired_rotation=Rotation.from_rotvec([0.,0.,delta])*initial_rotation
        if (np.linalg.norm(actual[:2]-expected)>.04 or abs(actual[2]-initial_tcp[2])>.03
                or abs(np.linalg.norm(actual[:2]-hinge)-np.linalg.norm(radius))>.04
                or (Rotation.from_quat(actual_q).inv()*desired_rotation).magnitude()>math.radians(7.)):
            return False
        after=actual[:2]-hinge
        progress=sign*math.atan2(float(radius[0]*after[1]-radius[1]*after[0]),float(radius@after))
        if progress<previous-math.radians(3.):return False
        if not result.get('success') and progress<=previous+.005:return False
        previous=progress
    _log(f'Public body-arc wrist progress={math.degrees(previous):.1f}deg')
    return bool(previous>=math.radians(float(degrees)))


def combo_swing_handle_queries(object_name):
    key=object_name+' handle'
    cached=_PERCEPTION_LABELS.get(key,key)
    prompts=['blue cabinet door handle','turquoise cabinet door handle',cached,key] if object_name=='green cabinet door' else [cached,key]
    return list(dict.fromkeys(prompts))


def redock_current_opening_contact(object_name,scene,reference,arm):
    result=COMBO_ORIGINAL_REDOCK_OPENING(object_name,scene,reference,arm)
    if result is not None or object_name!='green cabinet door':return result
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    # The leaf has turned away from the housing's ordinary navigation face.
    # Keep its original observed hinge/normal and measured current handle.
    current=reobserve_swing_door(object_name,reference)
    if current is None:return None
    angle=observed_swing_angle(reference,current[1])
    if not math.isfinite(angle):return None
    c,s=math.cos(angle),math.sin(angle)
    forward=np.array([[c,-s],[s,c]])@np.asarray(reference['forward'],dtype=float)[:2]
    length=float(np.linalg.norm(forward))
    if length<1e-6:return None
    forward/=length
    handle=np.median(current[1]['points'],axis=0)
    xy=handle[:2]-.60*forward
    yaw=math.atan2(forward[1],forward[0])
    if not navigate_to_pose([float(xy[0]),float(xy[1]),float(yaw)]).get('requested_goal_reached'):return None
    _log('Reobserve moved handle from its measured leaf-normal dock')
    return reobserve_swing_door(object_name,reference)


def combo_grasp_wrists(name,vertical,forward):
    original=cup_top_tilts(vertical,forward)
    # A diagonal approach can strike the wall around a drawer apple.
    return [vertical]+original if name=='apple' else original


COMBO_ORIGINAL_PUSH_CLOSED=push_closed

def push_closed(object_name,distance,arm=ARM_PRIMARY,**options):
    if 'drawer' in object_name:
        previous=globals().get('COMBO_CLOSED_DRAWER_HANDLES',{}).get(object_name)
        panel=options.get('observed')
        if previous is not None and panel is not None:
            base=np.asarray(get_robot_position()[0][:2],dtype=float)
            contact=combo_drawer_push_contact(object_name,panel,base)
            if contact is not None:
                grasp,direction,_=contact
                remaining=float(np.dot(np.asarray(previous)-grasp,direction))
                lateral=np.linalg.norm((np.asarray(previous)-grasp)-remaining*direction)
                if lateral<=.04 and 0.<=remaining<=float(distance):
                    distance=min(float(distance),remaining+.01)
                    _log(f'Observed drawer return stroke={distance:.3f}m')
        options['prefer_fixed_height']=True
        options['fixed_push_after_contact']=True
    return COMBO_ORIGINAL_PUSH_CLOSED(object_name,distance,arm=arm,**options)


def combo_drawer_push_contact(name,panel,base_xy):
    if 'drawer' not in name:return None
    handle=geometry_of(name+' handle')
    if handle is None or not handle_fits_panel(panel,handle):return None
    grasp=np.median(handle['points'],axis=0)
    direction=-observed_drawer_pull_direction(panel,handle,base_xy,grasp)
    quaternion=rotate_wxyz(horizontal_wxyz(direction),direction,math.pi/2)
    return grasp,direction,quaternion


def combo_planned_drawer_pregrasp(position,quaternion,arm):
    if not have('move_hand'):
        return try_move_to(position,quaternion,arm=arm,include_lift=False)
    allow_lift=bool(globals().get('COMBO_ALLOW_DRAWER_LIFT',False)
        and not check_object_in_hand(arm=0) and not check_object_in_hand(arm=1))
    try:
        move_hand((position,to_xyzw(quaternion)),arm=arm,allow_lift=allow_lift)
        actual,actual_q=get_current_eef_pose(arm=arm)
        error=float(np.linalg.norm(np.asarray(actual)-np.asarray(position)))
        angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude()
        return bool(error<=.015 and angle<=math.radians(7.))
    except (ValueError,RuntimeError,TimeoutError) as error:
        _log(f'Drawer pregrasp rejected; use existing checked retreat/reobservation: {error}')
        return False


COMBO_ORIGINAL_ALIGN_PULL_JAWS=align_open_jaws_to_pull_handle

def align_open_jaws_to_pull_handle(grasp,quaternion,handle,arm):
    if COMBO_ORIGINAL_ALIGN_PULL_JAWS(grasp,quaternion,handle,arm):return True
    if not COMBO_ALLOW_DRAWER_LIFT or handle is None:return False
    tcp,actual_q=get_current_eef_pose(arm=arm)
    actual=Rotation.from_quat(actual_q);desired=Rotation.from_quat(to_xyzw(quaternion))
    if (actual.inv()*desired).magnitude()>math.radians(7.):return False
    jaw=actual.apply([0.,1.,0.]);forward=desired.apply([1.,0.,0.])
    delta=np.asarray(grasp,dtype=float)-np.asarray(tcp,dtype=float)
    points=np.asarray(handle['points'],dtype=float)
    if len(points)<4 or not np.isfinite(points).all() or not np.isfinite(delta).all():return False
    along=float(np.dot(delta,forward));transverse=delta-along*forward
    fingers=np.asarray(get_current_joint_positions(),dtype=float)[16+2*arm:18+2*arm]
    if len(fingers)!=2 or not np.isfinite(fingers).all():return False
    clearance=float(np.min(fingers))-.5*float(np.ptp(points@jaw))-.005
    if not (abs(float(jaw[2]))>=.95 and 0.<=along<=.020
        and np.linalg.norm(transverse)<=.012 and clearance>=0.
        and abs(float(np.dot(delta,jaw)))<=clearance):return False
    _log('Near drawer handle fits measured open jaws; attempt pinch and require public contact')
    return True


def combo_stabilize_pull_grasp(reference_pose,arm):
    position,quaternion=reference_pose
    position=np.asarray(position,dtype=float)
    desired=Rotation.from_quat(quaternion)
    def settled():
        actual,q=get_current_eef_pose(arm=arm)
        return bool(np.linalg.norm(np.asarray(actual)-position)<=.015
            and (Rotation.from_quat(q).inv()*desired).magnitude()<=math.radians(7.))
    if not check_object_in_hand(arm=arm):return False
    if settled():return True
    _log('Post-close wrist drift; stabilize the verified contact before anchoring pull')
    allow_lift=not check_object_in_hand(arm=1-arm)
    try:move_hand((position,quaternion),arm=arm,allow_lift=allow_lift)
    except (ValueError,RuntimeError,TimeoutError) as error:
        _log(f'Post-close planned stabilization unavailable: {error!r}')
    if not check_object_in_hand(arm=arm):return False
    if not settled():
        try_move_to(position,to_wxyz(quaternion),arm=arm,include_lift=allow_lift,max_steps=40,settle_steps=6)
    return bool(settled() and check_object_in_hand(arm=arm))


def combo_reobserve_pull_handle(name,original,direction,distance,physical_pull):
    def compatible(item):
        if item is None:return False
        points=np.asarray(item['points'],dtype=float)
        if len(points)<4 or not np.isfinite(points).all():return False
        delta=np.median(points,axis=0)-original
        along=float(np.dot(delta,direction))
        across=float(np.linalg.norm(delta-along*direction))
        return across<=.06 and -.06<=along<=min(float(distance),physical_pull)+.06
    current=reobserve_pull_handle(name)
    if compatible(current):return current
    # A weak point-qualified fallback can still name floor or fingers.
    # Search other public masks, retaining exactly the caller's continuity
    # envelope rather than relaxing it or blindly using the previous pose.
    rgb,_=get_env_observation()
    choices=[]
    for item in segment_sam3_text_prompt(rgb,'drawer handle'):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2] or int(mask.sum())<4 or float(item.get('score',0.))<.05:continue
        choices.append(item)
    for item in sorted(choices,key=lambda x:float(x['score']),reverse=True)[:4]:
        position,quaternion,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=np.asarray(item['mask'],dtype=bool))
        if position is None or points is None:continue
        candidate=dict(name=name,position=np.asarray(position,dtype=float),
            quaternion_wxyz=np.asarray(quaternion,dtype=float),extent=np.asarray(extent,dtype=float),
            points=np.asarray(points,dtype=float),approximate=False)
        if compatible(candidate):return candidate
    return None


def _degrees(spec,stem):
    # A usable cabinet opening need not complete a square turn. Keep a
    # margin above the formal60deg criterion without spending another
    # contact/regrasp merely to satisfy the manual helper's old90deg target.
    # The evaluator independently measures the real articulation throughout.
    if spec[0]=='swing_open' and spec[1] in ('brown cabinet door','green cabinet door'):return 68.
    if spec[0]=='swing_open' and spec[1]=='microwave door':return 68.
    return COMBO_ORIGINAL_DEGREES(spec,stem)


def _distance(spec,stem):
    # Expose the source drawer payload before reaching down past its roof.
    # This is a public pull command; native physical limits remain in charge.
    if stem=='task_05_open_drawerA1' and spec[0]=='pull':return .19
    return COMBO_ORIGINAL_DISTANCE(spec,stem)


def navigate_to(target_name,*args,**kwargs):
    if target_name==COMBO_CLOSING_FIXTURE and target_name in COMBO_FIXTURE_VIEWS:
        expected=COMBO_FIXTURE_VIEWS[target_name]
        position,_,yaw=get_robot_position()
        yaw_error=abs(math.atan2(math.sin(yaw-expected[2]),math.cos(yaw-expected[2])))
        if np.linalg.norm(np.asarray(position)[:2]-np.asarray(expected)[:2])<.10 and yaw_error<.15:
            if geometry_of(target_name) is not None:
                _log('Reuse measured drawer operation view before closing')
                return True
    return COMBO_ORIGINAL_NAVIGATE_TO(target_name,*args,**kwargs)


def combo_geometry_with_handle(name,support_name=None):
    if name=='microwave door':
        panel=combo_microwave_window_frame()
        if panel is not None:return panel
    if name in ('green cabinet door','green cabinet door handle'):
        handle=name.endswith(' handle')
        panel=combo_blue_cabinet_body()
        if not handle:return panel
        if panel is None:return None
        prompts=('blue cabinet door handle','turquoise cabinet door handle','cabinet door handle')
        for prompt in prompts:
            observed=COMBO_ORIGINAL_GEOMETRY(prompt)
            if observed is None or (handle and panel is not None and not handle_fits_panel(panel,observed)):continue
            observed=dict(observed);observed['name']=name
            _PERCEPTION_LABELS[name]=prompt
            return observed
        if handle and panel is not None:
            return combo_blue_handle_candidates(name,panel)
        return None
    if name=='brown cabinet door handle':
        rgb,_=get_env_observation()
        choices=[]
        for item in segment_sam3_text_prompt(rgb,'white vertical cabinet door handle'):
            mask=np.asarray(item['mask'],dtype=bool)
            if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.1:continue
            yy,xx=np.nonzero(mask)
            if len(xx)<4:continue
            width,height=float(np.ptp(xx)+1),float(np.ptp(yy)+1)
            if height<3 or height<1.5*width:continue
            # Cropped image boundaries produced false chair/table strips.
            if min(xx)<1 or max(xx)>=rgb.shape[1]-1 or min(yy)<1 or max(yy)>=rgb.shape[0]-1:continue
            choices.append(item)
        if choices:
            mask=np.asarray(max(choices,key=lambda item:float(item['score']))['mask'],dtype=bool)
            position,quaternion,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)
            if position is not None and points is not None and len(points)>=4:
                _PERCEPTION_LABELS[name]='white vertical cabinet door handle'
                return dict(name=name,position=np.asarray(position,dtype=float),
                    quaternion_wxyz=np.asarray(quaternion,dtype=float),extent=np.asarray(extent,dtype=float),
                    points=np.asarray(points,dtype=float),approximate=False)
    return COMBO_ORIGINAL_GEOMETRY(name,support_name=support_name)


def combo_microwave_window_frame():
    # A generic door mask can name the stationary control panel. The wide,
    # dark window and its adjacent opaque rim identify the moving leaf.
    rgb,_=get_env_observation()
    rgb=np.asarray(rgb)
    candidates=[]
    for item in segment_sam3_text_prompt(rgb,'microwave door window'):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.1:continue
        yy,xx=np.nonzero(mask)
        if len(xx)<12:continue
        width,height=float(np.ptp(xx)+1),float(np.ptp(yy)+1)
        if width<12 or height<6 or width<1.1*height:continue
        # Project opaque pixels around the window, rather than shelf depth
        # seen through glass. All morphology uses this same public frame.
        rim=binary_dilation(mask,iterations=2)&(rgb.max(axis=2)<80)
        if int(rim.sum())<12:continue
        candidates.append((float(item['score']),rim))
    for _,mask in sorted(candidates,key=lambda x:x[0],reverse=True)[:2]:
        position,quaternion,extent,points,_=get_object_pose('microwave door',return_bbox_extent=True,mask=mask)
        if position is None or points is None:continue
        points=np.asarray(points,dtype=float)
        if len(points)<12 or not np.isfinite(points).all():continue
        if np.ptp(points[:,2])<.08 or not .10<=max(np.ptp(points[:,:2],axis=0))<=.70:continue
        panel=dict(name='microwave door',position=np.asarray(position,dtype=float),
            quaternion_wxyz=np.asarray(quaternion,dtype=float),extent=np.asarray(extent,dtype=float),
            points=points,approximate=False)
        handle=observe_microwave_handle(panel)
        if handle is not None:
            panel=combo_vertical_door_front(panel,handle,get_robot_position()[0][:2])
        return panel
    return None


def combo_brown_cabinet_panel():
    # Default text segmentation can select a narrow door-board fragment.
    # Compare same-frame candidates against the currently visible handle,
    # retaining a broad thin vertical face rather than the roof/whole cabinet.
    handle=COMBO_ORIGINAL_GEOMETRY('brown cabinet door handle')
    if handle is None:return None
    rgb,_=get_env_observation();choices=[]
    for item in segment_sam3_text_prompt(rgb,'front panel of brown cabinet'):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.1 or mask.sum()<24:continue
        position,q,extent,points,_=get_object_pose('brown cabinet door',return_bbox_extent=True,mask=mask)
        if position is None or points is None:continue
        points=np.asarray(points,dtype=float)
        if len(points)<24 or not np.isfinite(points).all():continue
        panel=dict(name='brown cabinet door',position=np.asarray(position),quaternion_wxyz=np.asarray(q),
            extent=np.asarray(extent),points=points,approximate=False)
        face=combo_vertical_door_front(panel,handle,get_robot_position()[0][:2])
        cloud=face['points']
        if len(cloud)<.65*len(points) or np.ptp(cloud[:,2])<.10:continue
        xy=cloud[:,:2];centre=np.median(xy,axis=0)
        _,vectors=np.linalg.eigh(np.cov(xy.T));width_axis=vectors[:,-1];normal=vectors[:,0]
        along=(xy-centre)@width_axis;across=(xy-centre)@normal
        width=float(np.percentile(along,97)-np.percentile(along,3))
        thickness=float(np.percentile(across,95)-np.percentile(across,5))
        hp=np.median(handle['points'],axis=0);ha=float((hp[:2]-centre)@width_axis)
        if not .10<=width<=.65 or thickness>.025:continue
        if abs(float((hp[:2]-centre)@normal))>.04:continue
        if not np.min(along)-.025<=ha<=np.max(along)+.025:continue
        if not np.min(cloud[:,2])-.04<=hp[2]<=np.max(cloud[:,2])+.04:continue
        choices.append((width,float(item['score']),face))
    if not choices:return None
    return max(choices,key=lambda value:(value[0],value[1]))[2]


def combo_blue_cabinet_body():
    rgb,_=get_env_observation();colours=np.asarray(rgb,dtype=float)
    blue=(np.minimum(colours[...,1],colours[...,2])>1.25*colours[...,0])&(colours[...,2]>.75*colours[...,1])
    choices=[]
    for prompt in ('blue cabinet','turquoise cabinet'):
        for item in segment_sam3_text_prompt(rgb,prompt):
            mask=np.asarray(item['mask'],dtype=bool)
            if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.1:continue
            count=int(mask.sum())
            if count<12 or np.count_nonzero(mask&blue)<.25*count:continue
            choices.append((float(item['score']),prompt,mask))
    if not choices:return None
    _,prompt,mask=max(choices,key=lambda choice:choice[0])
    position,q,extent,points,_=get_object_pose('blue cabinet',return_bbox_extent=True,mask=mask)
    if position is None or points is None or len(points)<4:return None
    _PERCEPTION_LABELS['green cabinet door']=prompt
    panel=dict(name='green cabinet door',position=np.asarray(position,dtype=float),
        quaternion_wxyz=np.asarray(q,dtype=float),extent=np.asarray(extent,dtype=float),
        points=np.asarray(points,dtype=float),approximate=False)
    globals()['COMBO_LAST_BLUE_BODY']=panel
    return panel


def combo_blue_handle_candidates(name,panel):
    # Generic handle prompts also detect the counter's neighbouring drawers.
    # Select among masks, retaining the original panel compatibility check.
    rgb,_=get_env_observation()
    items=segment_sam3_text_prompt(rgb,'small cabinet handle')
    for item in sorted(items,key=lambda value:float(value.get('score',0.)),reverse=True):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.2 or mask.sum()<4:continue
        position,q,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)
        if position is None or points is None or len(points)<4:continue
        observed=dict(name=name,position=np.asarray(position,dtype=float),
            quaternion_wxyz=np.asarray(q,dtype=float),extent=np.asarray(extent,dtype=float),
            points=np.asarray(points,dtype=float),approximate=False)
        if not handle_fits_panel(panel,observed):continue
        _PERCEPTION_LABELS[name]='small cabinet handle'
        return observed
    return None


def combo_blue_cabinet_view():
    panel=geometry_of('green cabinet door');handle=geometry_of('green cabinet door handle')
    if panel is not None and handle is not None and handle_fits_panel(panel,handle):return True
    if panel is None:
        remembered=globals().get('COMBO_LAST_BLUE_BODY')
        if remembered is None:return False
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
        position,_,_=get_robot_position()
        delta=np.asarray(remembered['position'])[:2]-np.asarray(position)[:2]
        if not np.isfinite(delta).all() or np.linalg.norm(delta)<.05:return False
        facing=math.atan2(delta[1],delta[0])
        # Memory selects a view only. Fresh geometry still selects contact.
        if not navigate_to_pose([float(position[0]),float(position[1]),float(facing)]).get('requested_goal_reached'):return False
        panel=geometry_of('green cabinet door');handle=geometry_of('green cabinet door handle')
        if panel is not None and handle is not None and handle_fits_panel(panel,handle):return True
        if panel is None:return False
    centre=np.asarray(panel['position'][:2],dtype=float)
    position,_,yaw=get_robot_position()
    facing=math.atan2(centre[1]-position[1],centre[0]-position[0])
    turn=abs(math.atan2(math.sin(facing-yaw),math.cos(facing-yaw)))
    if turn>.05:
        # A near cupboard can be cropped sideways even at a valid working
        # distance. Try changing heading without an unnecessary translation.
        if navigate_to_pose([float(position[0]),float(position[1]),float(facing)]).get('requested_goal_reached'):
            panel=geometry_of('green cabinet door');handle=geometry_of('green cabinet door handle')
            if panel is not None and handle is not None and handle_fits_panel(panel,handle):return True
        position,_,_=get_robot_position()
    outward=normalize_xy(np.asarray(position)[:2]-centre)[:2]
    # A body-only dock can face a blank side of a cabinet. Try a small,
    # bounded set of public, target-relative views through the normal planner.
    for angle in (0.,math.radians(35.),-math.radians(35.)):
        c,s=math.cos(angle),math.sin(angle)
        direction=np.array([c*outward[0]-s*outward[1],s*outward[0]+c*outward[1]])
        xy=centre+.75*direction;yaw=math.atan2(centre[1]-xy[1],centre[0]-xy[0])
        if not navigate_to_pose([float(xy[0]),float(xy[1]),float(yaw)]).get('requested_goal_reached'):continue
        panel=geometry_of('green cabinet door');handle=geometry_of('green cabinet door handle')
        if panel is not None and handle is not None and handle_fits_panel(panel,handle):return True
    return False


def geometry_of(name,support_name=None):
    try:
        return combo_geometry_with_handle(name,support_name)
    except (ValueError,RuntimeError) as error:
        _log(f'Colour-qualified handle observation failed: {error}')
        if name in ('green cabinet door','green cabinet door handle'):return None
        return COMBO_ORIGINAL_GEOMETRY(name,support_name=support_name)


def _stage_door_pregrasp(pregrasp,quaternion,arm,allow_backoff=True,
                        allow_heading_recovery=False,nearer_pregrasp=None):
    # The tabletop brown handle can be unreachable at the selected fixed
    # carriage height. Let the ordinary collision-checked public planner
    # choose a carriage height before spending moves on chassis retreats.
    if COMBO_ALLOW_LIFT_STAGING:
        if move_hand((pregrasp,to_xyzw(quaternion)),arm=arm,allow_lift=True):
            return True,False
    return COMBO_ORIGINAL_STAGE_DOOR_PREGRASP(pregrasp,quaternion,arm,
        allow_backoff=allow_backoff,allow_heading_recovery=allow_heading_recovery,
        nearer_pregrasp=nearer_pregrasp)


def combo_vertical_door_front(panel,handle,base_xy):
    """Select the observed vertical face next to its visible handle.

    A tabletop cabinet mask can include its large roof and side. Fitting an
    XY hinge to that whole box gives a spurious arc. RANSAC below uses only
    this frame's public point cloud and handle, never the asset's joints.
    """
    points=np.asarray(panel['points'],dtype=float)
    centre=np.median(np.asarray(handle['points'],dtype=float),axis=0)
    if len(points)<24:return panel
    sample=np.linspace(0,len(points)-1,min(32,len(points)),dtype=int)
    best=None;best_score=-1.
    for a in range(len(sample)):
        for b in range(a+1,len(sample)):
            tangent=points[sample[b],:2]-points[sample[a],:2]
            length=float(np.linalg.norm(tangent))
            if length<.04:continue
            tangent=tangent/length;normal=np.array([-tangent[1],tangent[0]])
            offset=float(points[sample[a],:2]@normal)
            distance=abs(float(centre[:2]@normal)-offset)
            if distance>.04:continue
            inliers=np.abs(points[:,:2]@normal-offset)<.008
            face=points[inliers]
            if len(face)<20 or np.ptp(face[:,2])<.08:continue
            along=face[:,:2]@tangent;span=float(np.ptp(along))
            if span<.06:continue
            at=float(centre[:2]@tangent)
            if not(float(np.min(along))-.025<=at<=float(np.max(along))+.025):continue
            if not(float(np.min(face[:,2]))-.025<=centre[2]<=float(np.max(face[:,2]))+.025):continue
            score=len(face)*(1.-distance/.06)
            if score>best_score:best_score=score;best=face
    if best is None:return panel
    observed=dict(panel);observed['points']=best;observed['position']=np.median(best,axis=0)
    observed['extent']=np.ptp(best,axis=0)
    return observed


COMBO_ORIGINAL_OBSERVE_DOOR=observe_door

def observe_door(object_name,closer=False):
    scene=COMBO_ORIGINAL_OBSERVE_DOOR(object_name,closer=closer)
    if scene is not None and object_name in ('brown cabinet door','green cabinet door'):
        panel,handle=scene
        panel=combo_vertical_door_front(panel,handle,get_robot_position()[0][:2])
        return panel,handle
    return scene


def combo_fanta_geometry():
    rgb,_=get_env_observation()
    colours=np.asarray(rgb,dtype=float)
    orange=(colours[...,0]>90)&(colours[...,0]>1.15*colours[...,1])&(colours[...,1]>1.2*colours[...,2])
    choices=[]
    for prompt in ('orange Fanta can','orange Fanta bottle','orange soda can','small orange can'):
        for item in segment_sam3_text_prompt(rgb,prompt):
            mask=np.asarray(item['mask'],dtype=bool)
            if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.1:continue
            count=int(np.count_nonzero(mask))
            if count<4 or np.count_nonzero(mask&orange)<.12*count:continue
            choices.append((float(item['score']),prompt,mask))
    if not choices:return None
    for _,prompt,mask in sorted(choices,key=lambda choice:choice[0],reverse=True):
        position,quaternion,extent,points,_=get_object_pose('Fanta bottle',return_bbox_extent=True,mask=mask)
        if position is None or points is None:continue
        points=np.asarray(points,dtype=float)
        if points.ndim!=2 or points.shape[1]!=3 or len(points)<4 or not np.isfinite(points).all():continue
        span=np.ptp(np.percentile(points,[5,95],axis=0),axis=0)
        # Orange wood can pass the colour test. Require drink-sized public
        # geometry before chasing a mask; reject broad furniture and tiny
        # fragments, then consider the next candidate from this same frame.
        if float(np.max(span[:2]))>.20 or not .04<=float(span[2])<=.45:continue
        _PERCEPTION_LABELS['Fanta bottle']=prompt
        return dict(name='Fanta bottle',position=np.asarray(position,dtype=float),
            quaternion_wxyz=np.asarray(quaternion,dtype=float),extent=np.asarray(extent,dtype=float),
            points=points,approximate=False)
    return None


def combo_desk_support_patch(points):
    from scipy.spatial import cKDTree
    points=np.asarray(points,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<20 or not np.isfinite(points).all():return None
    _,indices=cKDTree(points).query(points,k=min(12,len(points)))
    neighbors=points[indices];centered=neighbors-neighbors.mean(axis=1,keepdims=True)
    values,axes=np.linalg.eigh(np.einsum('nki,nkj->nij',centered,centered)/(neighbors.shape[1]-1))
    keep=(np.abs(axes[:,2,0])>=math.cos(math.radians(15.)))&(values[:,1]>=4e-6)&(values[:,0]<=.1*values[:,1])&(points[:,2]>.35)
    flat=points[keep]
    if len(flat)<20:return None
    flat=flat[np.argsort(flat[:,2])];groups=np.split(flat,np.flatnonzero(np.diff(flat[:,2])>.015)+1)
    candidates=[]
    for group in groups:
        if len(group)<20 or float(np.ptp(np.percentile(group[:,2],[5,95])))>.025:continue
        span=np.ptp(group[:,:2],axis=0)
        if float(np.min(span))<.12 or float(np.max(span))<.30:continue
        if float(np.linalg.eigvalsh(np.cov(group[:,:2].T))[0])<.001:continue
        candidates.append(group)
    return max(candidates,key=lambda group:float(np.median(group[:,2]))) if candidates else None


def combo_desk_matches(reference,candidate):
    old=np.asarray(reference['position'],dtype=float)
    new=np.asarray(candidate['position'],dtype=float)
    if old.shape!=(3,) or new.shape!=(3,) or not np.isfinite(np.r_[old,new]).all():return False
    # Partial views can shift a tabletop median. They cannot move static
    # furniture metres across the room or change its support level.
    return bool(np.linalg.norm(new[:2]-old[:2])<=.75 and abs(float(new[2]-old[2]))<=.10)


def combo_desk_geometry():
    rgb,_=get_env_observation()
    negatives=[]
    for item in segment_sam3_text_prompt(rgb,'bedside table'):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape==rgb.shape[:2] and float(item.get('score',0.))>=.2:
            negatives.append(mask)
    choices=[]
    for prompt in ('computer desk','writing desk'):
        for item in segment_sam3_text_prompt(rgb,prompt):
            mask=np.asarray(item['mask'],dtype=bool)
            if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.1 or mask.sum()<12:continue
            conflict=any(np.count_nonzero(mask&other)>=.8*int(mask.sum())for other in negatives)
            choices.append((float(item['score']),prompt,mask,conflict))
    confirmations={}
    for _,prompt,mask,conflict in sorted(choices,key=lambda value:value[0],reverse=True):
        if conflict:
            # SAM can assign both furniture labels to the same desk. A
            # negative text mask alone cannot veto an independently pointed
            # desk; require same-frame semantic agreement before projection.
            point_tool=globals().get('point_prompt_molmo')
            if not callable(point_tool):continue
            if prompt not in confirmations:confirmations[prompt]=point_tool(rgb,prompt).get(prompt)
            point=confirmations[prompt]
            if (point is None or len(point)!=2 or point[0]is None or point[1]is None
                    or not np.isfinite(point).all() or not(0<=point[0]<rgb.shape[1] and 0<=point[1]<rgb.shape[0])):continue
            x,y=int(point[0]),int(point[1])
            if not mask[max(0,y-2):y+3,max(0,x-2):x+3].any():continue
        position,q,extent,points,_=get_object_pose('desk',return_bbox_extent=True,mask=mask)
        if position is None or points is None:continue
        support=combo_desk_support_patch(points)
        if support is None:continue
        observed=dict(name='desk',position=np.median(support,axis=0),quaternion_wxyz=np.asarray(q,dtype=float),
            extent=np.ptp(support,axis=0),points=support,approximate=False)
        reference=globals().get('COMBO_DESK_APPROACH')
        if reference is not None and not combo_desk_matches(reference,observed):continue
        _PERCEPTION_LABELS['desk']=prompt
        return observed
    return None


def combo_drawer_snack_geometry():
    rgb,_=get_env_observation()
    query='snack container inside the open drawer'
    mask=select_visible_mask(query,verify_point=True,text_prompt='black can',rgb=rgb,min_score=.10)
    if mask is None:return None
    position,quaternion,extent,points,_=get_object_pose('snack container',return_bbox_extent=True,mask=mask)
    if position is None or points is None or len(points)<4:return None
    points=np.asarray(points,dtype=float)
    if not np.all(np.isfinite(points)) or not .005<=np.max(np.ptp(points,axis=0))<=.22:return None
    return dict(name='snack container',position=np.asarray(position),quaternion_wxyz=np.asarray(quaternion),
        extent=np.asarray(extent),points=points,approximate=False)


def combo_green_gum_geometry():
    rgb,_=get_env_observation()
    mask=select_visible_mask('small green container',verify_point=True,
        text_prompt='small green container',rgb=rgb,min_score=.02)
    if mask is None:return None
    mask=np.asarray(mask,dtype=bool)
    colours=np.asarray(rgb,dtype=float)
    # A lit lime-green label has substantial red as well as green. Require
    # green chroma over both other channels rather than a red/green ratio
    # that rejects the same label's bright pixels as it comes into view.
    green=(colours[...,1]-colours[...,0]>=8)&(colours[...,1]-colours[...,2]>=15)
    count=int(mask.sum());green_count=int(np.count_nonzero(mask&green))
    # A tiny current-frame mask has quantized colour counts. Allow one
    # boundary pixel of uncertainty, still requiring actual green evidence,
    # the same semantic point agreement and subsequent3D size checks.
    if count<4 or green_count==0 or green_count+1<.20*count:return None
    position,q,extent,points,_=get_object_pose('chewing gum container',return_bbox_extent=True,mask=mask)
    if position is None or points is None or len(points)<4:return None
    points=np.asarray(points,dtype=float)
    if not np.isfinite(points).all() or not .015<=float(np.max(np.ptp(points,axis=0)))<=.15:return None
    return dict(name='chewing gum container',position=np.asarray(position),quaternion_wxyz=np.asarray(q),
        extent=np.asarray(extent),points=points,approximate=False)


def combo_biscuit_geometry():
    rgb,_=get_env_observation()
    colours=np.asarray(rgb,dtype=float)
    high=colours.max(axis=2);low=colours.min(axis=2);chroma=high-low
    # Red hue is near either side of0degrees; orange has substantially more
    # green than blue. Require chroma to exclude dark/grey furniture pixels.
    red=(colours[...,0]==high)&(high>80)&(chroma>40)&(np.abs(colours[...,1]-colours[...,2])<chroma/6.)
    for prompt in ('red biscuit package','biscuit box','cookie box'):
        for attempt in range(2):
            try:
                mask=select_visible_mask(prompt,verify_point=True,text_prompt=prompt,rgb=rgb,min_score=.05)
                break
            except RuntimeError as error:
                # Retry this read-only observation once with the same frame
                # after a dropped Molmo connection; never hide persistent or
                # unrelated errors, and retain the full policy deadline.
                if attempt or 'Failed to communicate with Molmo service'not in str(error):raise
        if mask is None:continue
        mask=np.asarray(mask,dtype=bool)
        if mask.shape!=colours.shape[:2]:continue
        count=int(mask.sum())
        if count<4 or np.count_nonzero(mask&red)<.25*count:continue
        position,q,extent,points,_=get_object_pose('biscuit box',return_bbox_extent=True,mask=mask)
        if position is None or points is None or len(points)<4:continue
        points=np.asarray(points,dtype=float)
        if not np.isfinite(points).all() or not .015<=float(np.max(np.ptp(points,axis=0)))<=.35:continue
        _PERCEPTION_LABELS['biscuit box']=prompt
        return dict(name='biscuit box',position=np.asarray(position),quaternion_wxyz=np.asarray(q),
            extent=np.asarray(extent),points=points,approximate=False)
    return None


def combo_trash_can_geometry():
    # A text-only mask can switch from a held drink to a distant floor patch.
    # Require same-frame semantic agreement and a visible vertical container.
    rgb,_=get_env_observation()
    mask=select_visible_mask('trash can',verify_point=True,text_prompt='trash can',rgb=rgb)
    if mask is None:return None
    position,q,extent,points,_=get_object_pose('trash can',return_bbox_extent=True,mask=mask)
    if position is None or points is None:return None
    points=np.asarray(points,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<12 or not np.isfinite(points).all():return None
    span=np.ptp(points,axis=0)
    if not .10<=span[2]<=1.2 or max(span[:2])>.8:return None
    return dict(name='trash can',position=np.asarray(position),quaternion_wxyz=np.asarray(q),
        extent=np.asarray(extent),points=points,approximate=False)


def combo_query(name):
    if name=='trash can':return combo_trash_can_geometry()
    if name=='biscuit box':return combo_biscuit_geometry()
    if name=='chewing gum container':
        observed=combo_green_gum_geometry()
        if observed is not None:return observed
    if name=='desk':return combo_desk_geometry()
    if name=='snack container' and globals().get('COMBO_SNACK_IN_DRAWER',False):
        observed=combo_drawer_snack_geometry()
        if observed is not None:return observed
    if name=='open cabinet next to microwave':
        try:return combo_open_cabinet_geometry()
        except (ValueError,RuntimeError) as error:
            _log(f'Relational cabinet observation unavailable: {error}')
            return None
    if name=='Fanta bottle':
        try:return combo_fanta_geometry()
        except (ValueError,RuntimeError) as error:
            _log(f'Colour-qualified Fanta observation failed: {error}')
            return None
    alternatives={
        'cola can': ('cola can','Coca-Cola can','red soda can'),
        'drink can': ('drink can','soda can','beverage can'),
        'Fanta bottle': ('Fanta bottle','orange soda bottle'),
        'Red Bull can': ('Red Bull can','redbull can','energy drink can'),
        'chewing gum container': ('green chewing gum container','chewing gum container','chewing gum box','gum container'),
        'biscuit box': ('biscuit box','cookie box'),
        'snack container': ('small cylindrical snack can','snack can','snack container'),
        'white tray': ('white tray','tray'),
        'open cabinet next to microwave': ('open cabinet next to microwave','open cabinet'),
        'brown cabinet': ('brown cabinet','wooden cabinet'),
        'turquoise cabinet': ('turquoise cabinet','blue cabinet','green cabinet'),
    }.get(name,(name,))
    for prompt in alternatives:
        observed=geometry_of(prompt)
        if observed is not None:
            if name=='bedside table' and globals().get('COMBO_REMEMBER_DESK',False):
                desk=globals().get('COMBO_DESK_APPROACH')
                if desk is not None:
                    # The generic pose is a whole-object box centre; the
                    # remembered desk is a tabletop patch. Compare supports.
                    patch=combo_desk_support_patch(observed['points'])
                    if patch is not None and combo_desk_matches(desk,{'position':np.median(patch,axis=0)}):continue
            if name=='Red Bull can':
                points=np.asarray(observed['points'],dtype=float)
                if points.ndim!=2 or points.shape[1]!=3 or len(points)<2 or not np.isfinite(points).all():continue
                span=np.ptp(points,axis=0)
                if not .015<=float(np.max(span))<=.25:continue
            if name=='biscuit box':
                span=np.ptp(np.asarray(observed['points'],dtype=float),axis=0)
                if not np.isfinite(span).all() or not .015<=np.max(span)<=.35:continue
            if name=='snack container':
                # Generic "container" can segment the surrounding drawer.
                # Check the observed cloud, never a scene asset or true pose.
                span=np.ptp(np.asarray(observed['points'],dtype=float),axis=0)
                if np.max(span)>.22 or np.max(span)<.005:continue
            _PERCEPTION_LABELS[name]=_PERCEPTION_LABELS.get(prompt,prompt)
            observed['name']=name
            return observed
    return None


def combo_open_cabinet_geometry():
    # Keep the relational instruction for public pointing. A generic cabinet
    # text mask alone previously selected a wall/floor or the microwave.
    name='open cabinet next to microwave'
    rgb,_=get_env_observation()
    mask=select_visible_mask(name,verify_point=True,text_prompt='open cabinet',rgb=rgb)
    if mask is None:return None
    yy,xx=np.nonzero(mask)
    # Require a complete lateral identity; tall cabinets may extend above
    # this downward camera while their receiving floor remains visible.
    if len(xx)<4 or xx.min()<2 or xx.max()>mask.shape[1]-3:return None
    # Pointing and generic "cabinet" masks can agree on the supporting
    # kitchen counter when the intended upper unit is outside this view.
    # Reject that same-frame semantic disagreement before projecting it.
    for item in segment_sam3_text_prompt(rgb,'kitchen counter'):
        counter=np.asarray(item['mask'],dtype=bool)
        if counter.shape!=mask.shape or float(item.get('score',0.))<.2:continue
        overlap=float(np.count_nonzero(counter&mask))/max(1,int(np.count_nonzero(mask)))
        if overlap>=.8:return None
    position,quaternion,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)
    if position is None or points is None:return None
    points=np.asarray(points,dtype=float)
    if len(points)<12 or not np.isfinite(points).all():return None
    span=np.ptp(points,axis=0)
    # A receiving cabinet has visible walls and depth. A floor-only patch
    # cannot establish an interior; return to observation instead of placing.
    if span[2]<.12 or min(span[:2])<.04 or max(span)>1.5:return None
    _PERCEPTION_LABELS[name]=name
    return dict(name=name,position=np.asarray(position,dtype=float),
        quaternion_wxyz=np.asarray(quaternion,dtype=float),extent=np.asarray(extent,dtype=float),
        points=points,approximate=False)


def combo_observed_counter_view_goal(points,patch,base):
    from scipy.spatial import ConvexHull,QhullError
    points=np.asarray(points,dtype=float);patch=np.asarray(patch,dtype=float)
    base=np.asarray(base,dtype=float)[:2]
    try:polygon=points[ConvexHull(points[:,:2]).vertices,:2]
    except (ValueError,QhullError):return None
    target=np.median(patch[:,:2],axis=0);choices=[]
    for start,end in zip(polygon,np.roll(polygon,-1,axis=0)):
        edge=end-start;length=float(np.linalg.norm(edge))
        if length<.001:continue
        outward=np.array([edge[1],-edge[0]])/length
        # Inspect from the observed side facing the robot, rather than
        # choosing an inaccessible edge behind a counter against a wall.
        if float((base-start)@outward)<-.001:continue
        fraction=float(np.clip((target-start)@edge/(length*length),0.,1.))
        boundary=start+fraction*edge
        score=float(np.linalg.norm(boundary-target))+.05*float(np.linalg.norm(boundary-base))
        xy=boundary+.60*outward
        yaw=math.atan2(target[1]-xy[1],target[0]-xy[0])
        choices.append((score,[float(xy[0]),float(xy[1]),float(yaw)]))
    return min(choices,key=lambda item:item[0])[1] if choices else None


def combo_counter_source_views(name,support):
    counter=geometry_of(support)
    if counter is None:return None
    points=np.asarray(counter['points'],dtype=float)
    if len(points)<48 or not np.isfinite(points).all():return None
    _,axes=np.linalg.eigh(np.cov(points[:,:2].T));axis=axes[:,-1]
    projected=points[:,:2]@axis
    low,high=np.percentile(projected,[5,95]);span=float(high-low)
    if span<.30:return None
    # View the two ends of the actually observed worktop. A room-centre
    # rotation cannot reveal packages clipped above the fixed camera view.
    patches=[]
    for fraction in (.15,.85):
        at=low+fraction*span
        patch=points[np.abs(projected-at)<=.15*span]
        if len(patch)>=12:patches.append(patch)
    base=np.asarray(get_robot_position()[0],dtype=float)[:2]
    # Inspect the nearby observed end and its extension before a far-end extension.
    patches.sort(key=lambda p:float(np.linalg.norm(np.median(p[:,:2],axis=0)-base)))
    def visit(goal):
        goal=np.asarray(goal,dtype=float)
        result=navigate_to_pose(goal.tolist())
        if not result.get('requested_goal_reached'):
            # A lateral extension can enter an unseen obstacle or leave the
            # shoulder too close. Back away along this observed dock heading;
            # the original navigator validates the new viewpoint as usual.
            backed=goal.copy()
            backed[:2]-=.25*np.array([np.cos(goal[2]),np.sin(goal[2])])
            if not navigate_to_pose(backed.tolist()).get('requested_goal_reached'):return None
        return combo_query(name)
    extensions=[]
    for patch in patches:
        # Viewpoint exploration needs only a few proposals. The existing
        # navigator validates their full footprint and route; avoid an
        # exhaustive docking-pose search for each exploratory counter patch.
        goal=combo_observed_counter_view_goal(points,patch,base)
        if goal is None:continue
        sign=1. if float(np.median(patch[:,:2]@axis))>float((low+high)/2) else -1.
        extended=np.asarray(goal,dtype=float).copy()
        extended[:2]+=.60*sign*axis
        extensions.append(extended)
        observed=visit(goal)
        if observed is not None:return observed
    # The current cloud describes only the camera-visible counter segment.
    # Explore one adjacent segment per end, keeping the observed front offset
    # and heading; the original navigator checks every extrapolated goal.
    for goal in extensions:
        observed=visit(goal)
        if observed is not None:return observed
    return None


def combo_dock(name,room,support=None,allow_current_view=False):
    if (name=='Fanta bottle' and support=='bedside table'
            and globals().get('COMBO_REMEMBER_DESK',False)):
        allow_current_view=True
    # A receiving desk is its own navigation target. Passing the same name
    # as support makes the generic navigator independently re-segment it,
    # bypassing the qualified geometry and potentially choosing the floor.
    if support==name:support=None
    remembered=globals().get('COMBO_DESK_APPROACH') if name=='desk' else None
    if remembered is not None:
        # A desk observed earlier in this transfer is static. Use that public
        # cloud to reach its view without another room observation detour.
        def remembered_geometry(query):
            fresh=combo_query(query)
            return fresh if fresh is not None or query!='desk' else remembered
        if navigate_to(name,max_rounds=1,geometry_query=remembered_geometry):return True
    # A receiving desk can already be visible after loaded transport. Check
    # before returning to the room observation waypoint; docking still uses
    # fresh qualified geometry and the normal navigator below.
    visible = combo_query(name) if allow_current_view or name=='desk' else None
    if visible is None:
        if allow_current_view and name=='Fanta bottle' and support=='bedside table':
            # Being inside a room does not mean its source is in view.
            # Reuse the public drink-room observation fallback before choosing
            # a similarly named support from an entrance-only camera frame.
            if not combo_enter_drink_room(room,[name]):return False
        elif name=='desk':
            # A bedside pickup can leave the desk hidden behind furniture.
            # Use the public room observation route before in-place search.
            if not combo_enter_drink_room(room,[name]):return False
        elif not enter_room(room,observe=True):return False
    if allow_current_view and visible is None:
        visible=combo_query(name)
        if visible is None and name=='Fanta bottle' and support=='bedside table':
            # The public instruction names this source support. Visit it
            # before an unanchored room sweep can settle at the desk instead.
            if navigate_to(support,max_rounds=1,geometry_query=combo_query):
                visible=combo_query(name)
                if visible is None and not check_object_in_hand(arm=0) and not check_object_in_hand(arm=1) and move_lift(.46) is not False:
                    visible=combo_query(name)
        if visible is None and name=='biscuit box' and support=='kitchen counter':
            # At the room entry the fixed downward camera sees only the
            # counter side: the package is clipped above the image. One
            # ordinary support dock changes view before further text search.
            if navigate_to(support,max_rounds=1,geometry_query=combo_query):
                visible=combo_query(name)
                if visible is None:visible=combo_counter_source_views(name,support)
        if visible is None:
            # Do not chase an arbitrary similarly named counter/table before
            # seeing the source. It can trap the chassis at an empty surface
            # and block the rotations needed to inspect the rest of the room.
            support=None
    docked=navigate_to(name,surface_name=support,max_rounds=2,
                       geometry_query=lambda query:combo_query(query))
    if docked or name!='Fanta bottle':return docked
    # The high search view can crop this low bedside source at close range.
    # Change the actual view once rather than weakening the detection gate.
    if float(get_current_joint_positions()[3])<=.40:return False
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    if move_lift(.34)is False:return False
    return navigate_to(name,surface_name=support,max_rounds=1,geometry_query=combo_query)


def combo_stage(name,action):
    print('[combo] START '+name,flush=True)
    save_current_observation('combo_'+name+'_before')
    result=bool(action())
    save_current_observation('combo_'+name+'_after')
    print('[combo] END '+name+' ok='+str(result),flush=True)
    return result


def combo_clear_fixture_arm(arm,under_roof=True):
    tcp,q=get_current_eef_pose(arm=arm)
    position,_,_=get_robot_position()
    outward=normalize_xy(np.asarray(position)[:2]-np.asarray(tcp)[:2])
    withdrawn=np.asarray(tcp,dtype=float).copy();withdrawn[:2]+=(.12 if under_roof else .10)*outward[:2]
    if not under_roof:withdrawn[2]+=.10
    # Under a drawer roof, gain horizontal clearance before gaining height.
    if not move_hand((withdrawn,q),arm=arm,allow_lift=False):
        if not try_move_to(withdrawn,to_wxyz(q),arm=arm,include_lift=False,max_steps=80):
            if not under_roof:return False
            # A folded wrist can have no IK solution closer to the torso.
            # Move the same robot/arm posture away from the furniture instead.
            if not navigate_relative(forward_m=-.12).get('success'):return False
    if not under_roof:return True
    current,current_q=get_current_eef_pose(arm=arm)
    raised=np.asarray(current,dtype=float).copy();raised[2]+=.10
    allow_lift=not check_object_in_hand(arm=1-arm)
    if not move_hand((raised,current_q),arm=arm,allow_lift=allow_lift):
        if not try_move_to(raised,to_wxyz(current_q),arm=arm,include_lift=allow_lift,max_steps=80):return False
    return True


def combo_microwave_centre_view(appliance):
    try:
        point=np.asarray(appliance['position'],dtype=float)
        base,_,yaw=get_robot_position()
        base=np.asarray(base,dtype=float)
        if point.shape!=(3,) or base.shape!=(3,) or not np.isfinite(np.r_[point,base,yaw]).all():return False
        delta=point[:2]-base[:2]
        if not .20<=float(np.linalg.norm(delta))<=3.:return False
        facing=math.atan2(delta[1],delta[0])
        turn=math.atan2(math.sin(facing-yaw),math.cos(facing-yaw))
        if abs(turn)<=.05:return True
        return bool(navigate_relative(delta_yaw=float(turn)).get('success'))
    except (ValueError,TypeError,KeyError):return False


def combo_fixture(single_task,label,room,arm=0):
    global COMBO_ALLOW_LIFT_STAGING,COMBO_ALLOW_DRAWER_LIFT,COMBO_CLOSING_FIXTURE,COMBO_PROTECTED_CARRY_ARM,COMBO_LAST_FIXTURE_ARM
    independent_green_open=(label=='green cabinet door' and TASKS[single_task][0]=='swing_open'
        and globals().get('COMBO_GREEN_REFERENCE_OPEN',False))
    # Lift selection and post-contact cleanup belong to composition, rather
    # than inheriting a single-task terminal posture or its fixed lift hint.
    if not enter_room(room,observe=True):return False
    if label in COMBO_FIXTURE_VIEWS:
        # Revisit a measured public camera/base pose before searching for the
        # small opened fixture from a different side of the table.
        navigate_to_pose(COMBO_FIXTURE_VIEWS[label])
    if not home(arm):return False
    if label=='microwave door' and not check_object_in_hand(arm=1-arm):
        # Keep the opening search above the counter. A full opening reference
        # owns its door approach; modern closing still needs the body dock.
        opening=TASKS[single_task][0]=='swing_open'
        if not home(1-arm) or move_lift(.45 if opening else .34) is False:return False
        if opening and globals().get('COMBO_MICROWAVE_REFERENCE_OPEN',False):
            appliance=geometry_of('microwave')
            if appliance is not None:combo_microwave_centre_view(appliance)
        else:
            if not combo_dock('microwave','kitchen','kitchen counter',allow_current_view=True):return False
        if not opening and move_lift(.24) is False:return False
        save_current_observation('combo_microwave_opening_high_view' if opening else 'combo_microwave_close_working_view')
    if label=='green cabinet door' and not independent_green_open and not check_object_in_hand(arm=1-arm):
        if not combo_dock(label,room,None,allow_current_view=True):return False
    if 'door' in label and not independent_green_open and not check_object_in_hand(arm=1-arm) and not (label=='microwave door' and TASKS[single_task][0]=='swing_open'):
        panel=geometry_of(label)
        handle=geometry_of(label+' handle')
        if panel is not None and handle is not None and handle_fits_panel(panel,handle):
            tcp,_=get_current_eef_pose(arm=arm)
            current=float(get_current_joint_positions()[3])
            desired=float(np.clip(current+float(np.median(handle['points'][:,2]))-float(tcp[2]),.05,.46))
            if move_lift(desired) is False:return False
        elif panel is not None and label=='green cabinet door':
            # A roof-heavy view can crop the lower front/knob before it can
            # guide lift selection. Reframe once from the observed body.
            tcp,_=get_current_eef_pose(arm=arm)
            current=float(get_current_joint_positions()[3])
            desired=float(np.clip(current+float(np.percentile(panel['points'][:,2],20))-float(tcp[2]),.05,.46))
            if abs(desired-current)>.015:
                if move_lift(desired) is False:return False
                save_current_observation('combo_cabinet_body_reframed')
    if label=='green cabinet door' and not independent_green_open and not check_object_in_hand(arm=1-arm):
        if not combo_blue_cabinet_view():return False
    family=TASKS[single_task][0]
    protected_arm=(1-arm if family=='push' and check_object_in_hand(arm=1-arm) else None)
    TASKS[single_task]=(family,label,None,arm,None)
    COMBO_ALLOW_LIFT_STAGING=label=='brown cabinet door'
    COMBO_ALLOW_DRAWER_LIFT=family=='pull' and 'drawer' in label and not check_object_in_hand(arm=1-arm)
    COMBO_CLOSING_FIXTURE=label if family=='push' and label in COMBO_FIXTURE_VIEWS else None
    COMBO_PROTECTED_CARRY_ARM=protected_arm
    COMBO_LAST_FIXTURE_ARM=None
    try:
        result=run_component(single_task,globals())
    finally:
        COMBO_ALLOW_LIFT_STAGING=False
        COMBO_ALLOW_DRAWER_LIFT=False
        COMBO_CLOSING_FIXTURE=None
        COMBO_PROTECTED_CARRY_ARM=None
    if protected_arm is not None and not check_object_in_hand(arm=protected_arm):return False
    if COMBO_LAST_FIXTURE_ARM is not None:
        arm=COMBO_LAST_FIXTURE_ARM
    elif protected_arm is None:
        # Boolean component results do not identify a fallback hand. Release
        # and retract the hand that is actually holding the fixture.
        for candidate in (arm,1-arm):
            if check_object_in_hand(arm=candidate):
                arm=candidate
                break
    # A successful one-skill pull may still be gripping the handle. Continuing
    # base motion before releasing it can close the drawer or drag its body.
    if open_gripper(arm=arm) is False:return False
    if result:
        # Folding directly from the handle swept the forearm into the open
        # tabletop drawer and shut it again. Clear its face and rim first.
        position,_,yaw=get_robot_position()
        working_view=[float(position[0]),float(position[1]),float(yaw)]
        if not combo_clear_fixture_arm(arm,under_roof='drawer' in label):return False
        save_current_observation('combo_fixture_clear_'+single_task)
    cleared=home(arm)
    if protected_arm is not None and not check_object_in_hand(arm=protected_arm):return False
    if result and cleared:
        COMBO_FIXTURE_VIEWS[label]=working_view
        if label=='microwave door' and family=='swing_open':
            # The hinge arc can carry the base away from the appliance.
            # Return via ordinary public docking after retracting the actual
            # grasping hand, before departing to collect the food.
            if not navigate_to('microwave',surface_name='kitchen counter',max_rounds=1,
                geometry_query=combo_query):return False
    return bool(result and cleared)


def combo_low_can_approach(name,source):
    if name not in ('Fanta bottle','Red Bull can') or float(source['position'][2])>=.30:return source
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    if move_lift(0.) is False:return None
    position,_,yaw=get_robot_position()
    delta=source['position'][:2]-np.asarray(position)[:2]
    distance=float(np.linalg.norm(delta))
    if distance<1e-6:return None
    facing=math.atan2(delta[1],delta[0])
    if distance>.60 or abs(math.atan2(math.sin(yaw-facing),math.cos(yaw-facing)))>.20:
        goal=source['position'][:2]-.45*delta/distance
        navigate_to_pose([float(goal[0]),float(goal[1]),float(facing)])
    # Judge actual observed arrival, including a navigator's alternative
    # goal, rather than assuming a requested pose was executed exactly.
    observed=combo_query(name)
    if observed is None:return None
    position,_,yaw=get_robot_position()
    delta=observed['position'][:2]-np.asarray(position)[:2]
    facing=math.atan2(delta[1],delta[0])
    if np.linalg.norm(delta)>.60 or abs(math.atan2(math.sin(yaw-facing),math.cos(yaw-facing)))>.25:return None
    return observed


def combo_can_working_pose(name,source):
    if name not in ('Fanta bottle','Red Bull can'):return source
    if float(source['position'][2])<.30:return combo_low_can_approach(name,source)
    position,_,yaw=get_robot_position()
    delta=source['position'][:2]-np.asarray(position)[:2]
    distance=float(np.linalg.norm(delta))
    if distance<1e-6:return None
    facing=math.atan2(delta[1],delta[0])
    error=abs(math.atan2(math.sin(yaw-facing),math.cos(yaw-facing)))
    # This is only a policy approach heuristic; the original public IK and
    # collision planner still decide each actual grasp. A nearby alternative
    # dock can stop at61cm when every closer chassis goal intersects furniture.
    if distance<=.62 and error<=.25:return source
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    xy=source['position'][:2]-.45*delta/distance
    navigate_to_pose([float(xy[0]),float(xy[1]),float(facing)])
    observed=combo_query(name)
    if observed is None:return combo_small_source_side_dock(name,source)
    position,_,yaw=get_robot_position()
    delta=observed['position'][:2]-np.asarray(position)[:2]
    facing=math.atan2(delta[1],delta[0])
    error=abs(math.atan2(math.sin(yaw-facing),math.cos(yaw-facing)))
    if np.linalg.norm(delta)<=.62 and error<=.25:return observed
    side_docked=combo_small_source_side_dock(name,observed)
    if side_docked is not None:return side_docked
    # A chassis docking heuristic must not replace arm reachability. Let
    # public grasp IK and collision planning decide for this nearby source.
    if name!='Fanta bottle' or check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    fresh=combo_query(name)
    if fresh is None:return None
    position,_,yaw=get_robot_position()
    delta=np.asarray(fresh['position'])[:2]-np.asarray(position)[:2]
    distance=float(np.linalg.norm(delta));facing=math.atan2(delta[1],delta[0])
    error=abs(math.atan2(math.sin(yaw-facing),math.cos(yaw-facing)))
    return fresh if distance<=.75 and error<=.25 else None


def combo_small_source_side_dock(name,source):
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
    position,_,_=get_robot_position()
    outward=np.asarray(position)[:2]-source['position'][:2]
    distance=float(np.linalg.norm(outward))
    if distance<1e-6:return None
    outward=outward/distance
    # Changing yaw at the same blocked point cannot clear the body's
    # circular footprint. Sample distinct observed-object-relative sides.
    for angle in (-math.pi/4,math.pi/4,-math.pi/2,math.pi/2):
        c,s=math.cos(angle),math.sin(angle)
        radial=np.array([[c,-s],[s,c]])@outward
        goal=source['position'][:2]+.55*radial
        yaw=math.atan2(-radial[1],-radial[0])
        navigate_to_pose([float(goal[0]),float(goal[1]),float(yaw)])
        current,_,actual_yaw=get_robot_position()
        error=abs(math.atan2(math.sin(actual_yaw-yaw),math.cos(actual_yaw-yaw)))
        if error>.15:continue
        fresh=combo_query(name)
        if fresh is not None and np.linalg.norm(fresh['position'][:2]-np.asarray(current)[:2])<=.58:return fresh
    return None


def combo_empty_drawer_recovery(arm):
    # A failed pregrasp can leave the wrist against the drawer roof. Clear
    # furniture with the unchanged arm posture before folding to home.
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    retreat=navigate_relative(forward_m=-.12)
    if not retreat.get('success'):return False
    return bool(home(arm))


def combo_retrace_drawer_entry(held,pregrasp,quaternion_wxyz):
    """Retract through the measured entry with the public collision planner."""
    arm=held['arm']
    if not check_object_in_hand(arm=arm):return False
    target=np.asarray(pregrasp,dtype=float)
    if not move_hand((target,to_xyzw(quaternion_wxyz)),arm=arm,allow_lift=False):return False
    actual,actual_q=get_current_eef_pose(arm=arm)
    error=(Rotation.from_quat(np.asarray(actual_q)).inv()*
        Rotation.from_quat(to_xyzw(quaternion_wxyz))).magnitude()
    if np.linalg.norm(np.asarray(actual)-target)>.015 or error>math.radians(7.):return False
    return bool(check_object_in_hand(arm=arm))


def combo_drawer_snack_grasp(arm,name='snack container'):
    # The atomic grasp lifts immediately. Use public primitive calls here so
    # an extracted drawer payload clears the roof horizontally before lifting.
    needs_redock=False
    for candidate_arm in (arm,1-arm):
        # A low apple is behind the drawer's front lip. Approach its visible
        # cap from above the lip before trying shallower insertions. A snack
        # above the observed lip retains the level approach under the roof.
        for angle in ((55.,35.,20.) if name=='apple' else (0.,20.,35.)):
            if needs_redock:
                if not navigate_to(name,max_rounds=1,geometry_query=combo_query):return None
                needs_redock=False
            source=combo_grasp_geometry(name) if name=='apple' else combo_query(name)
            fixture=geometry_of('drawer on the dining table')
            if source is None or fixture is None:return None
            base=np.asarray(get_robot_position()[0],dtype=float)
            forward=normalize_xy(np.asarray(source['position'])[:2]-base[:2])
            side=np.array([-forward[1],forward[0],0.])
            grasp=np.asarray(source['position'],dtype=float).copy()
            # Preserve the round apple's public sphere-centre correction.
            # A cap-height pinch can report contact yet shed the fruit on lift.
            if name!='apple':
                grasp[2]=max(float(grasp[2]),float(np.percentile(source['points'][:,2],95))-.004)
            # Even a can can sit below the front lip. Select insertion from
            # this frame's visible geometry rather than its object category.
            lip_obstructs=float(np.percentile(fixture['points'][:,2],95))>float(grasp[2])+.01
            working_angle=({0.:55.,20.:35.,35.:20.}[angle]
                if name!='apple' and lip_obstructs else angle)
            q=rotate_wxyz(horizontal_wxyz(forward),side,math.radians(working_angle))
            # Stage a low payload's wrist outside its immediate swept volume;
            # retain posture during insertion rather than bending the arm
            # down through the drawer and the small free-standing payload.
            pregrasp=grasp-(.18 if name=='apple' or lip_obstructs else .08)*_approach_vector(q)
            if open_gripper(arm=candidate_arm) is False:return None
            try:staged=bool(move_hand((pregrasp,to_xyzw(q)),arm=candidate_arm))
            except (ValueError,RuntimeError,TimeoutError):staged=False
            # A failed planned approach can already leave the wrist against
            # the drawer. Use the checked empty-hand retreat below rather
            # than driving another joint-only stroke through that obstruction.
            contact=False
            if staged:
                if name=='apple' and abs(working_angle)<1e-6:
                    contact=move_tcp_with_checked_base(grasp,q,candidate_arm,
                        require_contact=False,step_m=.02,maximum_distance=.22)
                else:
                    # A pitched pregrasp is above contact. Base-only motion
                    # preserves TCP height and cannot finish that descent.
                    contact=move_grasp_contact_with_feedback(grasp,q,candidate_arm)
            if not contact:
                if not combo_empty_drawer_recovery(candidate_arm):return None
                needs_redock=True
                continue
            closed=close_gripper(arm=candidate_arm)
            if closed is False or not check_object_in_hand(arm=candidate_arm):
                if open_gripper(arm=candidate_arm) is False or not combo_empty_drawer_recovery(candidate_arm):return None
                needs_redock=True
                continue
            actual,actual_q=get_current_eef_pose(arm=candidate_arm)
            held=dict(arm=candidate_arm,index='public_drawer_front_grasp',
                grasp=(np.asarray(actual,dtype=float),to_wxyz(actual_q)),
                source_geometry=source,lift_done=False)
            # The pitched entry crossed the visible front lip. Reverse that
            # entry with payload-aware collision planning before base retreat;
            # a purely horizontal pull can drag the apple into the lip.
            if name=='apple' and not combo_retrace_drawer_entry(held,pregrasp,q):return None
            if not combo_withdraw_drawer_payload(held,source,fixture):return None
            if lift_arm(arm=candidate_arm) is False or not check_object_in_hand(arm=candidate_arm):return None
            held['lift_done']=True
            held['drawer_withdrawn']=True
            return held
    return None


def combo_biscuit_side_grasp(arm):
    for candidate_arm,horizontal in ((arm,False),(1-arm,False),(arm,True),(1-arm,True)):
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
        source=combo_query('biscuit box')
        if source is None:return None
        points=np.asarray(source['points'],dtype=float)
        if points.ndim!=2 or points.shape[1]!=3 or len(points)<12 or not np.isfinite(points).all():return None
        values,axes=np.linalg.eigh(np.cov(points.T))
        closing=axes[:,0]
        if horizontal:
            # Only an upright observed package admits a horizontal fallback.
            # Keep both measured-axis attempts first; a noisy slight tilt
            # need not force the open jaws to descend toward the counter.
            if abs(float(axes[2,1]))<.90 or abs(float(closing[2]))>.25:continue
            closing=closing.copy();closing[2]=0.
            length=float(np.linalg.norm(closing))
            if length<.9:continue
            closing/=length
        thin_low,thin_high=np.percentile(points@closing,[5,95])
        if values[1]<=1e-8 or values[0]>.4*values[1] or not .015<=float(thin_high-thin_low)<=.06:return None
        base=np.asarray(get_robot_position()[0],dtype=float)
        forward=normalize_xy(np.asarray(source['position'])[:2]-base[:2])
        side=np.array([-forward[1],forward[0],0.])
        if float(closing@side)<0:closing=-closing
        approach=forward-float(forward@closing)*closing
        length=float(np.linalg.norm(approach))
        if length<.35:return None
        approach=approach/length
        if abs(float(approach[2]))>.35:return None
        frame=np.column_stack([approach,closing,np.cross(approach,closing)])
        low,high=np.percentile(points@frame,[5,95],axis=0)
        if high[0]-low[0]<.04:return None
        if horizontal and high[1]-low[1]>.075:continue
        # Pinch around the observed package midpoint, rather than its first
        #2cm: a long overhang can shed the package during room transport.
        local=(low+high)/2.
        grasp=frame@local
        q=Rotation.from_matrix(frame).as_quat()[[3,0,1,2]]
        # Keep the open-jaw staging point outside the near package edge.
        entry_distance=max(.10,float(local[0]-low[0])+.06)
        pregrasp=grasp-entry_distance*approach
        held,_=_fixed_lift_grasp_attempt((pregrasp,q),(grasp,q),
            'biscuit box',candidate_arm,source,geometry_query=combo_query)
        if held is not None:return held
    return None


def combo_biscuit_pinch_ready(arm):
    # The package geometry already requires a thin15--60mm cross-section.
    # A finger still at the public44mm opening limit cannot confirm this
    # pinch, even when the ordinary any-contact tool returns True.
    joints=np.asarray(get_current_joint_positions(),dtype=float).reshape(-1)
    if len(joints)!=20 or not np.isfinite(joints).all():return False
    fingers=joints[16+2*arm:18+2*arm]
    return bool(np.max(fingers)<.043)


def combo_retry_biscuit_pregrasp(pregrasp,arm,geometry,geometry_query):
    # A first collision-planned trajectory can finish short of its endpoint.
    # Replan once from that measured posture while the source is still static.
    if geometry_query is None:return False
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    fresh=geometry_query('biscuit box')
    if fresh is None:return False
    before=np.asarray(geometry['points'],dtype=float)
    after=np.asarray(fresh['points'],dtype=float)
    if (len(before)<12 or len(after)<12 or not np.isfinite(before).all()
            or not np.isfinite(after).all()):return False
    if np.linalg.norm(np.median(after,axis=0)-np.median(before,axis=0))>.03:return False
    if move_hand((pregrasp[0],to_xyzw(pregrasp[1])),arm=arm,allow_lift=False):return True
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    actual,actual_q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float)
    target=np.asarray(pregrasp[0],dtype=float)
    if actual.shape!=(3,) or not np.isfinite(actual).all() or np.linalg.norm(actual-target)>.08:return False
    desired=Rotation.from_quat(to_xyzw(pregrasp[1]))
    angle=(Rotation.from_quat(actual_q).inv()*desired).magnitude()
    if angle>math.radians(25.):return False
    # The collision-planned path has left a nearby endpoint residual. Use
    # the same public joint controller as the reference manuals for one
    # bounded completion, only while the observed source remains stationary.
    renewed=geometry_query('biscuit box')
    if renewed is None:return False
    cloud=np.asarray(renewed['points'],dtype=float)
    if len(cloud)<12 or not np.isfinite(cloud).all():return False
    if np.linalg.norm(np.median(cloud,axis=0)-np.median(before,axis=0))>.03:return False
    if np.linalg.norm(actual-target)>.015 or angle>math.radians(7.):
        if not try_move_to(target,pregrasp[1],arm=arm,max_steps=40,settle_steps=3,include_lift=False):return False
    actual,actual_q=get_current_eef_pose(arm=arm)
    return bool(np.linalg.norm(np.asarray(actual)-target)<=.015 and
        (Rotation.from_quat(actual_q).inv()*desired).magnitude()<=math.radians(7.))


def combo_biscuit_working_height(source,arm):
    # Search can require a low camera, but the empty arm should approach
    # a high package after raising vertically, not sweep up through furniture.
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    current=float(get_current_joint_positions()[3])
    tcp,_=get_current_eef_pose(arm=arm)
    target=float(np.asarray(source['position'],dtype=float)[2])
    if not np.isfinite(target) or not np.isfinite(tcp[2]):return False
    if current>=.34:return True
    desired=max(current,min(.34,current+target-float(tcp[2])))
    if desired-current<=.02:return True
    return move_lift(desired) is not False


def combo_recover_biscuit_lift(result,arm):
    # Preserve a verified grasp when the atomic vertical extraction was
    # blocked. This is a new public motion attempt, never a success-flag edit.
    if (not isinstance(result,dict) or result.get('failure_phase')!='postgrasp_lift'
            or result.get('contact_mode_after_lift')!='bilateral'
            or not result.get('object_retained') or not check_object_in_hand(arm=arm)):return None
    before=combo_query('biscuit box')
    if before is None:return None
    tcp,_=get_current_eef_pose(arm=arm)
    if np.linalg.norm(np.asarray(before['position'])-np.asarray(tcp))>.15:return None
    if not navigate_relative(forward_m=-.12).get('success') or not check_object_in_hand(arm=arm):return None
    start,_=get_current_eef_pose(arm=arm)
    if lift_arm(arm=arm)is False or not check_object_in_hand(arm=arm):return None
    lifted,q=get_current_eef_pose(arm=arm)
    if float(lifted[2])-float(start[2])<.075:return None
    after=combo_query('biscuit box')
    if after is None:return None
    if float(after['position'][2])-float(before['position'][2])<.03:return None
    if np.linalg.norm(np.asarray(after['position'])-np.asarray(lifted))>.15:return None
    return {'arm':arm,'index':'public_withdraw_then_lift','lift_done':True,
        'grasp':(np.asarray(lifted,dtype=float),to_wxyz(q)),
        'source_geometry':after,'recovered_atomic_lift':True}


def combo_transport_grasp_accepted(name,result):
    if not isinstance(result,dict) or not result.get('success'):return False
    return name!='Fanta bottle' or result.get('contact_mode_after_lift')=='bilateral'


def combo_pick(name,room,support=None,arm=0,already_docked=False):
    visible=combo_query(name)
    if visible is not None:
        current_room=get_room_context().get('current_room')
        if current_room!=room:
            support={'dining_room':'dining table','living_room':'coffee table','kitchen':'kitchen counter','bedroom':'bedside table'}.get(current_room,support)
    # A caller that has just completed object navigation need not repeat
    # generic docking. Require a fresh public source observation, then retain
    # the measured distance/heading working-pose check before any grasp.
    if already_docked:
        source=visible
        if source is None:
            # A close dock can crop a small drink. Do not restart the room
            # observation route after the caller has just reached it.
            if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
            if not navigate_relative(forward_m=-.15).get('success'):return None
            save_current_observation('combo_docked_source_wider_view')
            source=combo_query(name)
            if source is None:return None
    else:
        if not combo_dock(name,room,support,allow_current_view=True):return None
        source=combo_query(name)
    if name=='biscuit box' or (name=='Fanta bottle' and float(get_current_joint_positions()[3])>.40):
        # The high search view can see a cabinet roof instead of the package
        # beneath it. Lower the biscuit view before choosing a grasp frame;
        # other drinks retain their established working height.
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return None
        working_height=.20 if name=='biscuit box' else .34
        if move_lift(working_height) is False:return None
        if name=='biscuit box':save_current_observation('combo_biscuit_lower_working_view')
        source=combo_query(name)
    if source is None:return None
    source=combo_can_working_pose(name,source)
    if source is None:return None
    if name=='biscuit box' and not combo_biscuit_working_height(source,arm):return None
    if name=='chewing gum container':
        # A diagonal support dock can leave this tiny object at the edge of
        # arm reach. Refine from the observed object before lifting it; after
        # pickup its moving cloud no longer describes a source visit.
        position,_,yaw=get_robot_position()
        delta=source['position'][:2]-np.asarray(position)[:2]
        distance=float(np.linalg.norm(delta))
        if distance>.53:
            step=min(.18,distance-.51)
            goal=np.asarray(position)[:2]+step*delta/distance
            navigate_to_pose([float(goal[0]),float(goal[1]),float(yaw)])
            position,_,_=get_robot_position()
            if np.linalg.norm(source['position'][:2]-np.asarray(position)[:2])>.55:
                source=combo_small_source_side_dock(name,source)
                if source is None:
                    _log('Closer public source dock unavailable; avoid an outstretched pickup')
                    return None
            source=combo_query(name)
            if source is None:return None
    if name=='snack container' and globals().get('COMBO_SNACK_IN_DRAWER',False):
        held=combo_drawer_snack_grasp(arm)
    elif name=='biscuit box':
        held=(combo_biscuit_side_grasp(arm)
              or _open_top_grasp(name,arm,geometry_query=combo_query)
              or _execute_grasp(name,arm,prefer_top_down=True,geometry_query=combo_query))
    else:
        held=(_open_top_grasp(name,arm,geometry_query=combo_query)
              or _execute_grasp(name,arm,prefer_top_down=True,geometry_query=combo_query))
    if held is None:return None
    held['source_geometry']=held.get('source_geometry') or source
    if not held.get('lift_done',False):
        if lift_arm(arm=held['arm']) is False:return None
    if not check_object_in_hand(arm=held['arm']):return None
    if name in ('Fanta bottle','Red Bull can') and float(source['position'][2])<.30:
        # Restore a transport/observation height after a floor pickup, using
        # the normal loaded-carriage primitive and measured retention.
        if float(get_current_joint_positions()[3])<.30:
            if move_lift(.34) is False or not check_object_in_hand(arm=held['arm']):return None
    return held


def combo_biscuit_fixed_carry(waypoint,quaternion_xyzw,arm):
    if not check_object_in_hand(arm=arm):return False
    try:
        move_hand((waypoint,quaternion_xyzw),arm=arm,allow_lift=False)
    except (RuntimeError,ValueError,TimeoutError):return False
    if not check_object_in_hand(arm=arm):return False
    actual,actual_q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float)
    if actual.shape!=(3,) or not np.isfinite(actual).all():return False
    angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(quaternion_xyzw)).magnitude()
    return bool(np.linalg.norm(actual-waypoint)<=.02 and angle<=math.radians(7.))


def combo_compact_carry(held):
    arm=held['arm']
    # Clear the source furniture before folding the loaded wrist inward.
    retreat=navigate_relative(forward_m=-.18)
    if not retreat.get('success') or not check_object_in_hand(arm=arm):return False
    base,_,yaw=get_robot_position()
    tcp,q=get_current_eef_pose(arm=arm)
    forward=np.array([math.cos(yaw),math.sin(yaw),0.])
    side=np.array([-math.sin(yaw),math.cos(yaw),0.])
    carry=np.asarray(base,dtype=float)+.35*forward+(.23 if arm==0 else -.23)*side
    carry[2]=max(float(tcp[2]),.85)
    # Gain height before folding inward; do not combine a low source pickup
    # with a large diagonal transport in one unconstrained motion.
    raised=np.asarray(tcp,dtype=float).copy();raised[2]=carry[2]
    def checked_move(waypoint,retry=True):
        try:
            move_hand((waypoint,q),arm=arm)
        except TimeoutError:
            # The public planner raises before executing this trajectory.
            # One bounded subdivision may make the request easier; retain
            # the same collision planner, deadline and measured gates.
            if not retry or not check_object_in_hand(arm=arm):return False
            current=np.asarray(get_current_eef_pose(arm=arm)[0],dtype=float)
            if np.linalg.norm(waypoint-current)<=.01:return False
            midpoint=(current+waypoint)/2.
            return checked_move(midpoint,retry=False) and checked_move(waypoint,retry=False)
        if not check_object_in_hand(arm=arm):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        residual=waypoint-np.asarray(actual,dtype=float)
        orientation_error=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude()
        if np.linalg.norm(residual)<=.02 and orientation_error<=math.radians(7.):return True
        # Compensate a small measured tracking bias once rather than either
        # accepting it or abandoning a securely held object. The correction
        # is another ordinary collision-planned public Cartesian request.
        if not retry or np.linalg.norm(residual)>.04 or orientation_error>math.radians(12.):return False
        corrected_q=(Rotation.from_quat(q)*Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).as_quat()
        try:move_hand((waypoint+residual,corrected_q),arm=arm)
        except TimeoutError:return False
        if not check_object_in_hand(arm=arm):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        return bool(np.linalg.norm(np.asarray(actual)-waypoint)<=.02 and
            (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude()<=math.radians(7.))
    for phase,endpoint in enumerate((raised,carry)):
        start,phase_q=get_current_eef_pose(arm=arm)
        start=np.asarray(start,dtype=float)
        distance=float(np.linalg.norm(endpoint-start))
        if distance<=.005:continue
        # Each call already plans and executes a complete continuous
        # trajectory. Keep the two ordered phases, with measured retention
        # and endpoint checks; avoid repeated settling at artificial10cm
        # stops. checked_move retains one subdivision on planning timeout.
        count=1
        for fraction in np.linspace(1./count,1.,count):
            waypoint=start+float(fraction)*(endpoint-start)
            # Controller False is still judged by public pose/contact gates.
            if not checked_move(waypoint):
                # Compact folding is a preference, not a task condition. An
                # infeasible first fold can leave a secure elevated grasp
                # completely unchanged. Let ordinary navigation validate that
                # actual posture instead of discarding the acquired object.
                if phase==1 and abs(float(fraction)-1./count)<1e-9 and check_object_in_hand(arm=arm):
                    actual,actual_q=get_current_eef_pose(arm=arm)
                    actual=np.asarray(actual,dtype=float)
                    angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(phase_q)).magnitude()
                    if np.isfinite(actual).all() and actual[2]>=.85 and np.linalg.norm(actual-start)<=.005 and angle<=math.radians(3.):
                        if held.get('source_geometry',{}).get('name')=='biscuit box':
                            # The free-carriage request can fail its coupled
                            # constraints while the same horizontal endpoint
                            # admits a fixed-carriage collision-planned path.
                            if combo_biscuit_fixed_carry(endpoint,q,arm):
                                held['carry_posture_fixed']=True
                                return True
                            actual,actual_q=get_current_eef_pose(arm=arm)
                            actual=np.asarray(actual,dtype=float)
                            angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(phase_q)).magnitude()
                            if (not np.isfinite(actual).all() or np.linalg.norm(actual-start)>.005
                                    or angle>math.radians(3.) or not check_object_in_hand(arm=arm)):
                                return False
                            partial=(start+endpoint)/2.
                            if np.linalg.norm(partial-start)>.05:
                                if checked_move(partial,retry=False):
                                    held['carry_posture_partial']=True
                                    return True
                                # A failed alternative must leave the same
                                # verified posture to use the old fallback.
                                actual,actual_q=get_current_eef_pose(arm=arm)
                                actual=np.asarray(actual,dtype=float)
                                angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(phase_q)).magnitude()
                                if (not np.isfinite(actual).all() or np.linalg.norm(actual-start)>.005
                                        or angle>math.radians(3.) or not check_object_in_hand(arm=arm)):
                                    return False
                        held['carry_posture_retained']=True
                        _log('Preferred carry fold unavailable; retain verified elevated posture for checked navigation')
                        return True
                return False
    return True


def combo_receiving_cabinet_local_view(held):
    observed=combo_query('open cabinet next to microwave')
    if observed is not None:return observed
    for widening in range(2):
        base,_,yaw=get_robot_position()
        heading_reached=False
        for index,offset in enumerate((math.pi/12,-math.pi/12,math.pi/6,-math.pi/6,
                math.pi/4,-math.pi/4,math.pi/2,-math.pi/2)):
            moved=navigate_to_pose([float(base[0]),float(base[1]),float(yaw+offset)])
            if not check_object_in_hand(arm=held['arm']):return None
            if not moved.get('requested_goal_reached'):continue
            heading_reached=True
            save_current_observation('combo_receiving_cabinet_local_view_'+str(widening)+'_'+str(index))
            observed=combo_query('open cabinet next to microwave')
            if observed is not None:return observed
        if widening or heading_reached:return None
        actual,_,actual_yaw=get_robot_position()
        yaw_error=abs(math.atan2(math.sin(actual_yaw-yaw),math.cos(actual_yaw-yaw)))
        if math.hypot(actual[0]-base[0],actual[1]-base[1])>.10 or yaw_error>.15:return None
        # All candidate turns were rejected at the close counter view. Move
        # farther into the known approach corridor before one fresh scan;
        # keep both the unchanged collision planner and held-contact checks.
        if not navigate_relative(forward_m=-.20).get('success'):return None
        if not check_object_in_hand(arm=held['arm']):return None
        save_current_observation('combo_receiving_cabinet_extra_wider_view')
        observed=combo_query('open cabinet next to microwave')
        if observed is not None:return observed
    return None


def combo_finish_desk_lowering(release,quaternion,arm):
    # A carriage command can reach its joint target while arm deflection
    # leaves the TCP above release. Correct measured height, not tolerances.
    release=np.asarray(release,dtype=float)
    desired=Rotation.from_quat(to_xyzw(quaternion))
    if release.shape!=(3,) or not np.isfinite(release).all():return False
    if check_object_in_hand(arm=1-arm):return False
    previous=None
    for attempt in range(3):
        if not check_object_in_hand(arm=arm):return False
        actual,q=get_current_eef_pose(arm=arm)
        actual=np.asarray(actual,dtype=float);q=np.asarray(q,dtype=float)
        if actual.shape!=(3,) or q.shape!=(4,) or not np.isfinite(np.r_[actual,q]).all():return False
        if np.linalg.norm(actual[:2]-release[:2])>.015:return False
        if (Rotation.from_quat(q).inv()*desired).magnitude()>math.radians(7.):return False
        if np.linalg.norm(actual-release)<=.015:return True
        residual=float(actual[2]-release[2])
        if not 0.<residual<=.04 or attempt==2:return False
        if previous is not None and previous-residual<.001:return False
        lift=float(get_current_joint_positions()[3])
        target=lift-min(.015,residual)
        if not math.isfinite(target) or not 0.<=target<=.46:return False
        previous=residual
        if move_lift(target)is False:return False
    return False


def combo_deliver(held,name,room,support=None,inside=False):
    cabinet_reference=None
    if not combo_compact_carry(held):return False
    if name=='open cabinet next to microwave':
        # Resolve the public relational reference before choosing a receiving
        # mask. An appliance absent from the current view cannot disambiguate
        # a broad counter/wall candidate labelled as an open cabinet.
        if not combo_dock('microwave',room,support,allow_current_view=True):return False
        if not check_object_in_hand(arm=held['arm']):return False
        # The appliance contact dock crops neighbouring furniture from the
        # head camera. Widen the view before resolving the receiving relation.
        if not navigate_relative(forward_m=-.30).get('success'):return False
        if not check_object_in_hand(arm=held['arm']):return False
        save_current_observation('combo_receiving_cabinet_wider_reference_view')
        cabinet_reference=combo_receiving_cabinet_local_view(held)
        if cabinet_reference is None:return False
        if not navigate_to(name,surface_name=support,max_rounds=1,
            geometry_query=lambda query:cabinet_reference if query==name else combo_query(query)):return False
    elif not combo_dock(name,room,support):return False
    if not check_object_in_hand(arm=held['arm']):return False
    target=combo_query(name)
    if target is None and name=='desk':target=globals().get('COMBO_DESK_APPROACH')
    if cabinet_reference is not None:
        # Retain the verified static receiving geometry when the close view
        # crops it or produces a different furniture identity.
        if target is None or np.linalg.norm(np.asarray(target['position'])-np.asarray(cabinet_reference['position']))>.25:
            target=cabinet_reference
    if target is None:return False
    options={}
    if name=='desk' and held['source_geometry'].get('name')=='Fanta bottle':
        # Room navigation rotates the retained wrist in world coordinates.
        # Preserve that measured wrist instead of rotating a slippery drink
        # back to the pickup heading before trying another placement posture.
        _,current_q=get_current_eef_pose(arm=held['arm'])
        held['placement_quaternion_wxyz']=to_wxyz(current_q)
        held['fixed_grasp_transport']=True
        options['strict_orientation']=True
    if inside:
        xy,z=receiving_floor(target,center_from_bounds=True)
        options.update(target_center=xy,support_height=z)
        if name=='open cabinet next to microwave':
            # Navigation rotates the acquired wrist in world coordinates.
            # Retain its current measured orientation, while keeping the
            # original grasp frame for the observed object's local shape.
            _,current_q=get_current_eef_pose(arm=held['arm'])
            held['placement_quaternion_wxyz']=to_wxyz(current_q)
            held['fixed_grasp_transport']=True
            held['clear_front_entry_transport']=True
            held['base_staged_front_transport']=True
            options['strict_orientation']=True
    result=place_held(held,held['source_geometry'],target['points'],
                      top_down=not inside,clearance=.08,**options)
    if result:
        if not home(held['arm']):return False
        if inside and 'drawer' in name:
            position,_,yaw=get_robot_position()
            COMBO_FIXTURE_VIEWS[name]=[float(position[0]),float(position[1]),float(yaw)]
    return bool(result)


def combo_transfer(source,source_room,source_support,target,target_room,
                   target_support=None,inside=False):
    previous=globals().get('COMBO_REMEMBER_DESK',False)
    globals()['COMBO_REMEMBER_DESK']=bool(source=='Fanta bottle' and target=='desk')
    globals()['COMBO_DESK_APPROACH']=None
    try:
        held=combo_pick(source,source_room,source_support)
        return held is not None and combo_deliver(held,target,target_room,target_support,inside)
    finally:
        globals()['COMBO_REMEMBER_DESK']=previous
        globals()['COMBO_DESK_APPROACH']=None


def combo_transfer_from_rooms(source,rooms,target,target_room):
    current=get_room_context().get('current_room')
    ordered=sorted(rooms,key=lambda room:room!=current)
    if source=='Red Bull can' and 'Fanta bottle' in COMBO_FOUND_SOURCE_ROOMS:
        visited=COMBO_FOUND_SOURCE_ROOMS['Fanta bottle']
        ordered=sorted(ordered,key=lambda room:room==visited)
    for room in ordered:
        held=combo_pick(source,room,None)
        if held is not None:
            COMBO_FOUND_SOURCE_ROOMS[source]=get_room_context().get('current_room')
            return combo_deliver(held,target,target_room)
        # A failed pickup can still leave contact. Do not start another room
        # search while an unverified item remains in either hand.
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
        if not home(0) or not home(1):return False
    return False


def combo_enter_drink_room(room,names):
    # Inspect from the public room entrance before committing to a distant
    # observation station. Preserve that station as fallback when neither
    # requested item is visible; no authored object position is used.
    def observed():
        if globals().get('COMBO_REMEMBER_DESK',False) and room=='bedroom':
            desk=combo_query('desk')
            if desk is not None and globals().get('COMBO_DESK_APPROACH')is None:globals()['COMBO_DESK_APPROACH']=desk
        return True
    if not enter_room(room,observe=False):return False
    if any(combo_query(name) is not None for name in names):return observed()
    context=get_room_context()
    stations=sorted(name for name in context.get('destinations_world_xyyaw',{}).get(room,{})
                    if name.startswith('observation'))
    if not stations:return True
    destination=room+'.'+stations[0]
    route=get_room_navigation_route(destination)
    if not route.get('success'):return False
    goal=route.get('goal_pose_world_xyyaw')
    if goal is not None and navigate_to_pose(goal).get('requested_goal_reached'):return observed()
    route=get_room_navigation_route(destination)
    reached=bool(route.get('success') and follow_room_route(route).get('requested_goal_reached'))
    return observed() if reached else False


def combo_dispose_observed_drinks():
    """Search each room for either requested drink before choosing an order."""
    pending=['Fanta bottle','Red Bull can'];used_rooms=set()
    while pending:
        current=get_room_context().get('current_room')
        rooms=sorted(('living_room','bedroom'),
            key=lambda room:(room in used_rooms,room!=current))
        delivered=False
        for room in rooms:
            if not combo_enter_drink_room(room,pending):continue
            selected=[]
            def visible_drink(_query):
                for name in pending:
                    observed=combo_query(name)
                    if observed is not None:
                        selected[:]=[name]
                        return observed
                return None
            # The navigator's public observation/rotation search tests both
            # names in each view instead of searching a whole room for Fanta
            # while ignoring a visible Red Bull can.
            reached=navigate_to(pending[0],surface_name=None,max_rounds=1,
                geometry_query=visible_drink)
            held=combo_pick(selected[0],room,None,already_docked=True) if reached and selected else None
            if held is not None:
                name=selected[0]
                COMBO_FOUND_SOURCE_ROOMS[name]=get_room_context().get('current_room')
                if not combo_stage('throw_'+name,
                    lambda:combo_deliver(held,'trash can','dining_room')):return False
                pending.remove(name);used_rooms.add(room);delivered=True
                break
            if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
            if not home(0) or not home(1):return False
        if not delivered:return False
    return True


def combo_grasp_geometry(name):
    geometry=combo_query(name)
    if geometry is None or name!='apple':return geometry
    points=np.asarray(geometry['points'],dtype=float)
    if len(points)<24 or not np.all(np.isfinite(points)):return geometry
    origin=np.mean(points,axis=0);local=points-origin
    design=np.column_stack([2*local,np.ones(len(local))])
    if np.linalg.matrix_rank(design)<4:return geometry
    fit=np.linalg.lstsq(design,np.sum(local*local,axis=1),rcond=None)[0]
    radius_squared=float(fit[3]+np.dot(fit[:3],fit[:3]))
    if not .02**2<=radius_squared<=.06**2:return geometry
    centre=origin+fit[:3];median=np.median(points,axis=0)
    residual=float(np.median(np.abs(np.linalg.norm(points-centre,axis=1)-math.sqrt(radius_squared))))
    if residual>.004 or np.linalg.norm(centre[:2]-median[:2])>.025:return geometry
    if not .01<=median[2]-centre[2]<=.05:return geometry
    adjusted=dict(geometry);position=np.asarray(geometry['position'],dtype=float).copy()
    position[:2]=centre[:2]
    position[2]=min(position[2],max(position[2]-.010,centre[2]+.008))
    adjusted['position']=position
    return adjusted


def combo_observed_on_surface(source,target):
    """Verify a released object against fresh public RGB-D receiving geometry."""
    item=combo_query(source);surface=combo_query(target)
    if item is None or surface is None:return False
    points=np.asarray(surface['points'],dtype=float)
    carried=np.asarray(item['points'],dtype=float)
    if len(points)<10 or len(carried)<4:return False
    origin=np.median(points[:,:2],axis=0)
    _,axes=np.linalg.eigh(np.cov(points[:,:2].T))
    bounds=np.percentile((points[:,:2]-origin)@axes,[1,99],axis=0)
    object_bounds=np.percentile((carried[:,:2]-origin)@axes,[1,99],axis=0)
    contained=bool(np.all(object_bounds[0]>=bounds[0]-.01)
        and np.all(object_bounds[1]<=bounds[1]+.01))
    height=float(np.median(carried[:,2])-np.median(points[:,2]))
    return bool(contained and -.015<=height<=.15)


def combo_apple_landing_target(source,destination):
    centre,_=receiving_floor(destination,center_from_bounds=True)
    centre=np.asarray(centre,dtype=float).copy()
    # A visible spherical cap's pixel median is displaced toward the camera.
    # Align the public fitted/OBB centre rather than that sampling density.
    centre[:2]+=np.median(source['points'][:,:2],axis=0)-source['position'][:2]
    return centre


def combo_withdraw_drawer_payload(held,source,fixture):
    arm=held['arm']
    if not check_object_in_hand(arm=arm):return False
    base=np.asarray(get_robot_position()[0],dtype=float)
    tcp,q=get_current_eef_pose(arm=arm);tcp=np.asarray(tcp,dtype=float)
    outward=normalize_xy(base[:2]-tcp[:2])[:2]
    points=np.asarray(fixture['points'],dtype=float)
    carried=np.asarray(source['points'],dtype=float)
    if len(points)<4 or len(carried)<4 or not np.isfinite(points).all() or not np.isfinite(carried).all():return False
    radius=max(.03,.5*float(np.max(np.ptp(carried[:,:2],axis=0))))
    front=float(np.percentile(points[:,:2]@outward,95))
    distance=max(0.,front+radius+.05-float(tcp[:2]@outward))
    if distance>.40:return False
    if distance<.015:return True
    goal=tcp.copy();goal[:2]+=distance*outward
    _log(f'Withdraw retained apple from observed drawer front by {distance:.3f}m before raising')
    if not move_tcp_with_checked_base(goal,to_wxyz(q),arm,step_m=.04,maximum_distance=.40):return False
    return bool(check_object_in_hand(arm=arm))


def combo_tabletop_place(source,target):
    # Keep same-table transport compact, but clear the observed source
    # drawer horizontally before raising a retained object above its roof.
    destination=combo_query(target)
    if destination is None:destination=ensure_visible(target,geometry_query=combo_query,max_turns=4)
    if destination is None:return False
    base,_,yaw=get_robot_position()
    geometry=combo_query(source)
    if geometry is None or np.linalg.norm(geometry['position'][:2]-np.asarray(base)[:2])>.60:
        if not navigate_to(source,surface_name='dining table',max_rounds=2):return False
        geometry=combo_query(source)
    # Grasp helpers may switch to the other arm. Keep the returned arm all
    # the way through release and retraction instead of homing the requested
    # arm while the actual working hand remains above the receiving bin.
    if geometry is None:return False
    # Pick from the source side in the final docking frame. The receiving
    # plate may lie on the opposite side; it does not select the grasp arm.
    base,_,yaw=get_robot_position()
    lateral=np.dot(geometry['position'][:2]-np.asarray(base)[:2],[-math.sin(yaw),math.cos(yaw)])
    arm=0 if lateral>=0 else 1
    transport={}
    if source=='apple':
        fixture=geometry_of('drawer on the dining table')
        if fixture is not None:
            radius=max(.03,.5*float(np.max(np.ptp(geometry['points'][:,:2],axis=0))))
            # The visible apple cap is above its unseen lower body. Include
            # an envelope inferred from observed width when clearing the roof.
            transport['transport_obstacle_z']=float(np.percentile(fixture['points'][:,2],95))+.03+radius
            # Keep roof clearance, but a round apple need not retain the
            # steep drawer-grasp wrist when reaching a distant plate.
            transport['strict_orientation']=False
    if source=='apple' and fixture is not None:
        held=combo_drawer_snack_grasp(arm,name=source)
    else:
        held=(_open_top_grasp(source,arm,geometry_query=combo_grasp_geometry)
            or _execute_grasp(source,arm,prefer_top_down=True,geometry_query=combo_grasp_geometry))
    if held is None:return False
    if not held.get('lift_done',False):
        if lift_arm(arm=held['arm']) is False:return False
    if source=='apple' and fixture is not None and not held.get('drawer_withdrawn',False):
        if not combo_withdraw_drawer_payload(held,held.get('source_geometry') or geometry,fixture):return False
    if transport:
        # Roof clearance does not require freezing the carriage after the
        # apple is extracted. Preserve a loaded opposite hand; otherwise
        # expose lift to the existing collision-planned placement solver.
        held['fixed_grasp_transport']=(source!='apple' or check_object_in_hand(arm=1-held['arm']))
    if source=='apple':
        transport['strict_orientation']=False
        transport['target_center']=combo_apple_landing_target(held.get('source_geometry') or geometry,destination)
    save_current_observation('combo_tabletop_after_grasp_'+source)
    result=place_held(held,held.get('source_geometry') or geometry,
        destination['points'],top_down=True,clearance=.10,**transport)
    if not result and not check_object_in_hand(arm=held['arm']):
        # A slip can land inside the receiving plate. Require a fresh visual
        # postcondition instead of treating either every slip or every empty
        # gripper as a completed placement.
        if open_gripper(arm=held['arm']) is False:return False
        result=combo_observed_on_surface(source,target)
    if result:result=home(held['arm'])
    return bool(result)


def run_combo(stem,namespace):
    bind(namespace)
    home(0);home(1)
    if move_lift(.34) is False:return False
    if stem=='combo_25':
        if not combo_stage('open_source_drawer',lambda:combo_fixture('task_05_open_drawerA1','drawer on the dining table','dining_room')):return False
        if move_lift(.34)is False:return False
        if not combo_stage('place_apple',lambda:combo_tabletop_place('apple','pink plate')):return False
        return combo_stage('close_source_drawer',lambda:combo_fixture('task_10_close_drawerA1','drawer on the dining table','dining_room'))
    if stem=='combo_26':
        if not combo_stage('open_cabinet',lambda:combo_fixture('task_12_open_doorB1','brown cabinet door','dining_room')):return False
        if move_lift(.34) is False:return False
        if not combo_stage('place_cola',lambda:combo_transfer('cola can','dining_room','dining table','brown cabinet','dining_room','dining table',True)):return False
        return combo_stage('close_cabinet',lambda:combo_fixture('task_23_close_doorB1','brown cabinet door','dining_room',1))
    if stem=='combo_27':
        if not combo_stage('place_banana',lambda:combo_transfer('banana','dining_room','dining table','basket','dining_room','dining table')):return False
        return combo_stage('place_redbull',lambda:combo_transfer('Red Bull can','dining_room','dining table','plate','dining_room','dining table'))
    if stem=='combo_28':
        return combo_stage('carry_gum_to_kitchen',lambda:combo_transfer('chewing gum container','dining_room','dining table','open cabinet next to microwave','kitchen','kitchen counter',True))
    if stem=='combo_29':
        source_room=get_room_context().get('current_room')
        source_position,_,source_yaw=get_robot_position()
        source_view=[float(source_position[0]),float(source_position[1]),float(source_yaw)]
        if not combo_stage('open_microwave',lambda:combo_fixture('task_18_open_microwaveA','microwave door','kitchen')):return False
        if move_lift(.34) is False:return False
        navigate_to_pose(source_view)
        source_support={'dining_room':'dining table','living_room':'coffee table','kitchen':'kitchen counter','bedroom':'bedside table'}.get(source_room)
        if not combo_stage('place_sweet_potato',lambda:combo_transfer('sweet potato',source_room,source_support,'microwave','kitchen','kitchen counter',True)):return False
        return combo_stage('close_microwave',lambda:combo_fixture('task_24_close_microwaveA','microwave door','kitchen'))
    if stem=='combo_30':
        return combo_stage('carry_fanta_to_desk',lambda:combo_transfer('Fanta bottle','bedroom','bedside table','desk','bedroom','desk'))
    if stem=='combo_31':
        # Public search frames at0.34m showed floor/counter sides while the
        # worktop was above the view. Inspect from the normal high carriage
        # position before deciding that the source is absent.
        if move_lift(.46) is False:return False
        return combo_stage('carry_biscuit_to_tray',lambda:combo_transfer('biscuit box','kitchen','kitchen counter','white tray','living_room','coffee table'))
    if stem=='combo_32':
        # The public instruction supplies an already-open receiving drawer;
        # do not add a room round-trip to open it again before fetching snack.
        if not combo_stage('open_source_drawer',lambda:combo_fixture('task_05_open_drawerA1','drawer on the dining table','dining_room')):return False
        if move_lift(.34)is False:return False
        globals()['COMBO_SNACK_IN_DRAWER']=True
        # The visible drawer payload defines the dock. A broad dining-table
        # mask can dock on a different edge and crop the already-seen snack.
        try:held=combo_pick('snack container','dining_room',None)
        finally:globals()['COMBO_SNACK_IN_DRAWER']=False
        if held is None:return False
        if not combo_stage('close_source_drawer',lambda:combo_fixture('task_10_close_drawerA1','drawer on the dining table','dining_room',1-held['arm'])):return False
        if not combo_stage('place_snack',lambda:combo_deliver(held,'drawer of the coffee table','living_room','coffee table',True)):return False
        return combo_stage('close_target_drawer',lambda:combo_fixture('task_10_close_drawerA1','drawer of the coffee table','living_room'))
    if stem=='combo_33':
        if not combo_stage('open_cabinet',lambda:combo_fixture('task_06_open_doorA1','green cabinet door','kitchen')):return False
        if move_lift(.34) is False:return False
        if not combo_stage('place_drink',lambda:combo_transfer('drink can','living_room','coffee table','turquoise cabinet','kitchen',None,True)):return False
        if not combo_stage('place_snack',lambda:combo_transfer('snack container','living_room','coffee table','turquoise cabinet','kitchen',None,True)):return False
        return combo_stage('close_cabinet',lambda:combo_fixture('task_22_close_doorA1','green cabinet door','kitchen'))
    if stem=='combo_34':
        return combo_dispose_observed_drinks()
    raise ValueError('Unknown combo task '+stem)
'''



PUBLIC_NAV=r'''


def enter_room(room,observe=False):
    context=get_room_context()
    if context.get('current_room')==room:return True
    destination=room+'.transfer'
    if observe:
        names=sorted(n for n in context.get('destinations_world_xyyaw',{}).get(room,{}) if n.startswith('observation'))
        if names:destination=room+'.'+names[0]
    route=get_room_navigation_route(destination)
    if not route.get('success'):return False
    # The route and navigator use the same public SE(2) planner. Let one call
    # execute the complete path instead of stopping and ramping every0.75m.
    goal=route.get('goal_pose_world_xyyaw')
    if goal is not None:
        result=navigate_to_pose(goal)
        if result.get('requested_goal_reached'):return True
    # Replan from the actual current pose before a bounded waypoint fallback.
    route=get_room_navigation_route(destination)
    if not route.get('success'):return False
    return bool(follow_room_route(route).get('requested_goal_reached'))
'''

def main():
    import ast
    source=SOURCE.read_text().rsplit('\nRESULT =',1)[0]
    # The atomic public tool reports contact mode as well as success. A
    # unilateral can pinch is insufficient for the following long carry.
    start=source.index('\ndef _execute_grasp(')
    end=source.index('\ndef _grasp_bowl_rim(',start)
    sampled=source[start:end]
    before='                    bool(result.get("success"))\n'
    if sampled.count(before)!=1:raise RuntimeError('Sampled grasp acceptance anchor changed')
    sampled=sampled.replace(before,'                    (bool(result.get("success")) and\n'
        '                     (name!=\'Fanta bottle\' or combo_transport_grasp_accepted(name,result)))\n')
    source=source[:start]+sampled+source[end:]
    start=source.index('\ndef _open_top_grasp(')
    end=source.index('\ndef horizontal_receiving_floor(',start)
    top=source[start:end]
    before="                if result.get('success'):\n"
    if top.count(before)!=1:raise RuntimeError('Top grasp acceptance anchor changed')
    top=top.replace(before,"                if result.get('success') and (name!='Fanta bottle' or combo_transport_grasp_accepted(name,result)):\n")
    source=source[:start]+top+source[end:]
    # Extend only the generated placement helper. Original single-skill
    # programs and public Tool implementations remain their validated copies.
    start=source.index('\ndef place_held(')
    end=source.index('\ndef grasp_out_and_place_on(',start)
    placement=source[start:end]
    substitutions={
        "    grasp_position, quaternion = held['grasp']\n":
            "    grasp_position, quaternion = held['grasp']\n"
            "    source_quaternion = quaternion\n"
            "    quaternion = held.get('placement_quaternion_wxyz', quaternion)\n",
        "local_points = Rotation.from_quat(to_xyzw(quaternion)).inv().apply(source['points']-grasp_position)":
            "local_points = Rotation.from_quat(to_xyzw(source_quaternion)).inv().apply(source['points']-grasp_position)",
        "    if not top_down and 'cup' in source.get('name', ''):\n":
            "    if not top_down and ('cup' in source.get('name', '') or clear_front_entry):\n",
        "    if not lowered and not try_move_to(release, quaternion, arm=arm, max_steps=160,\n":
            "    if (not lowered and top_down and source.get('name')=='Fanta bottle'\n"
            "            and globals().get('COMBO_REMEMBER_DESK',False)):\n"
            "        lowered=combo_finish_desk_lowering(release,quaternion,arm)\n"
            "    if not lowered and not try_move_to(release, quaternion, arm=arm, max_steps=160,\n",
    }
    for before,after in substitutions.items():
        if placement.count(before)!=1:raise RuntimeError('Placement helper anchor changed: '+before)
        placement=placement.replace(before,after)
    source=source[:start]+placement+source[end:]
    # Keep the scoped desk identity filter on support observations too.
    # The original single policy and all other transfers retain their path.
    start=source.index('\ndef navigate_to(')
    end=source.index('\ndef ',start+2)
    navigator=source[start:end]
    anchor='    query_target = geometry_query or (lambda name: visible_navigation_target(name, surface_name))\n'
    if navigator.count(anchor)!=1:raise RuntimeError('Navigation callback anchor changed')
    navigator=navigator.replace(anchor,anchor+
        '    query_surface = (geometry_query if geometry_query is not None and\n'
        "        globals().get('COMBO_REMEMBER_DESK',False) else geometry_of)\n")
    if navigator.count('geometry_of(surface_name)')!=4:raise RuntimeError('Support query boundaries changed')
    navigator=navigator.replace('geometry_of(surface_name)','query_surface(surface_name)')
    source=source[:start]+navigator+source[end:]
    before='        quaternions = cup_top_tilts(vertical,forward)\n'
    if source.count(before)!=1:raise RuntimeError('Top grasp wrist anchor changed')
    source=source.replace(before,'        quaternions = combo_grasp_wrists(name,vertical,forward)\n')
    feedback_start=source.index('\ndef move_grasp_contact_with_feedback(')
    feedback_end=source.index('\ndef move_held_wrist_with_feedback(',feedback_start)
    feedback=source[feedback_start:feedback_end]
    before='        spent = 0\n'
    assert feedback.count(before)==1
    feedback=feedback.replace(before,'        spent = 0\n        previous_tcp = None\n        stalled_chunks = 0\n')
    before='            if not agrees():\n                continue\n'
    after=("            if not agrees():\n"
        "                if globals().get('COMBO_CLOSING_FIXTURE') is not None:\n"
        "                    tcp,_ = get_current_eef_pose(arm=arm)\n"
        "                    tcp = np.asarray(tcp,dtype=float)\n"
        "                    stalled_chunks = stalled_chunks+1 if previous_tcp is not None and np.linalg.norm(tcp-previous_tcp)<.001 else 0\n"
        "                    previous_tcp = tcp.copy()\n"
        "                    if stalled_chunks>=2:\n"
        "                        _log('Drawer push stalled across repeated commands; use existing base assistance')\n"
        "                        return False\n"
        "                continue\n")
    assert feedback.count(before)==1
    feedback=feedback.replace(before,after)
    source=source[:feedback_start]+feedback+source[feedback_end:]
    start=source.index('\ndef push_closed(')
    end=source.index('\ndef microwave_external_frame_masks(',start)
    push=source[start:end]
    substitutions={
        '    quaternion = horizontal_wxyz(push_xy)\n':
            '    quaternion = horizontal_wxyz(push_xy)\n'
            '    contact = combo_drawer_push_contact(object_name,target,base_xy)\n'
            '    if contact is not None:grasp,push_xy,quaternion = contact\n',
        'fixed_push_after_contact=False, base_first_push=False):':
            'fixed_push_after_contact=False, base_first_push=False, protected_arm=None):',
        '    for candidate_arm in (arm, 1 - arm):\n':
            '    for candidate_arm in (arm, 1 - arm):\n'
            '        if candidate_arm == protected_arm:continue\n',
        'bool(move_hand((pregrasp, to_xyzw(quaternion)), arm=candidate_arm))':
            'bool(move_hand((pregrasp, to_xyzw(quaternion)), arm=candidate_arm, allow_lift=protected_arm is None))',
        'fixed_stage = fixed_stage or prefer_fixed_height\n':
            'fixed_stage = fixed_stage or prefer_fixed_height or protected_arm is not None\n',
        '    if fixed_height_recovery:\n':
            '    if fixed_height_recovery and protected_arm is None:\n',
    }
    for before,after in substitutions.items():
        if push.count(before)!=1:raise RuntimeError('Push helper anchor changed: '+before)
        push=push.replace(before,after)
    source=source[:start]+push+source[end:]
    start=source.index('\ndef pull_open(')
    end=source.index('\ndef push_closed(',start)
    pull=source[start:end]
    before='_continue_pull_with_base(waypoint, candidate_arm)'
    if pull.count(before)!=2:raise RuntimeError('Pull base feedback anchors changed')
    pull=pull.replace(before,'_continue_pull_with_base(waypoint, candidate_arm, max_corrections=2)')
    before="        fresh = reobserve_pull_handle(f'{object_name} handle')\n"
    after="        fresh = combo_reobserve_pull_handle(f'{object_name} handle',original_handle,pull_xy,distance,maximum_physical_pull)\n"
    if pull.count(before)!=1:raise RuntimeError('Pull reobservation anchor changed')
    pull=pull.replace(before,after)
    before='        if moved >= remaining * 0.99:\n            return True\n'
    if pull.count(before)!=1:raise RuntimeError('Pull success hand anchor changed')
    pull=pull.replace(before,'        if moved >= remaining * 0.99:\n'
        "            globals()['COMBO_LAST_FIXTURE_ARM']=candidate_arm\n"
        '            return True\n')
    before='        staged = try_move_to(pregrasp, quaternion, arm=candidate_arm, include_lift=False)\n'
    if pull.count(before)!=1:raise RuntimeError('Pull initial pregrasp staging anchor changed')
    pull=pull.replace(before,"        staged = (combo_planned_drawer_pregrasp(pregrasp,quaternion,candidate_arm)\n"
        "                  if 'drawer' in object_name else\n"
        "                  try_move_to(pregrasp,quaternion,arm=candidate_arm,include_lift=False))\n")
    before=('                    staged = bool(move_hand((pregrasp, to_xyzw(quaternion)),\n'
            '                                            arm=candidate_arm, allow_lift=False))\n')
    if pull.count(before)!=1:raise RuntimeError('Pull wider-view pregrasp anchor changed')
    pull=pull.replace(before,
        "                    staged = (combo_planned_drawer_pregrasp(pregrasp,quaternion,candidate_arm)\n"
        "                              if 'drawer' in object_name else\n"
        "                              bool(move_hand((pregrasp,to_xyzw(quaternion)),arm=candidate_arm,allow_lift=False)))\n")
    before='        closed = close_gripper(arm=candidate_arm)\n'
    if pull.count(before)!=1:raise RuntimeError('Pull close anchor changed')
    pull=pull.replace(before,'        preclose_pose = get_current_eef_pose(arm=candidate_arm)\n'+before)
    before='        anchor, _ = get_current_eef_pose(arm=candidate_arm)\n'
    if pull.count(before)!=1:raise RuntimeError('Pull measured anchor changed')
    pull=pull.replace(before,
        "        if 'drawer' in object_name and not combo_stabilize_pull_grasp(preclose_pose,candidate_arm):\n"
        "            open_gripper(arm=candidate_arm)\n"
        "            home(candidate_arm)\n"
        "            continue\n"+before)
    before='segments=(0.5, 0.75, 1.0), observed=None):'
    if pull.count(before)!=1:raise RuntimeError('Pull signature changed')
    pull=pull.replace(before,'segments=(0.5, 0.75, 1.0), observed=None, align_lift=False):')
    before='\n    original_handle = grasp.copy()\n'
    after=('\n'
        "    if align_lift and have('move_lift') and have('get_current_joint_positions'):\n"
        "        tcp,_=get_current_eef_pose(arm=arm)\n"
        "        current=float(get_current_joint_positions()[3])\n"
        "        desired=float(np.clip(current+float(grasp[2])-float(tcp[2]),.05,.46))\n"
        "        if abs(desired-current)>.015 and move_lift(desired) is False:return False\n"
        "    original_handle = grasp.copy()\n"
        "    if 'drawer' in object_name and handle is not None:\n"
        "        globals().setdefault('COMBO_CLOSED_DRAWER_HANDLES',{}).setdefault(object_name,grasp.copy())\n")
    if pull.count(before)!=1:raise RuntimeError('Pull alignment anchor changed')
    pull=pull.replace(before,after)
    source=source[:start]+pull+source[end:]
    start=source.index('\ndef reobserve_swing_door(')
    end=source.index('\ndef recover_empty_knob_contact(',start)
    reacquire=source[start:end]
    before="        queries = [object_name+' handle']\n"
    if reacquire.count(before)!=1:raise RuntimeError('Swing handle query anchor changed')
    reacquire=reacquire.replace(before,'        queries = combo_swing_handle_queries(object_name)\n')
    before="query = object_name+' handle'"
    if reacquire.count(before)!=2:raise RuntimeError('Swing handle pointing anchor changed')
    reacquire=reacquire.replace(before,'query = combo_swing_handle_queries(object_name)[0]')
    before='reverse_point is None or len(reverse_point) != 2\n'
    if reacquire.count(before)!=1:raise RuntimeError('Swing point validity anchor changed')
    reacquire=reacquire.replace(before,'reverse_point is None or len(reverse_point) != 2\n'
        '                    or reverse_point[0] is None or reverse_point[1] is None\n')
    source=source[:start]+reacquire+source[end:]
    # The original fixed helper's terminal call is the only omitted code.
    for n in ast.parse(source).body:
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='RESULT' for t in n.targets):
            raise RuntimeError('Unexpected embedded single-task execution')
    import copy
    component=copy.deepcopy(next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='run'))
    component.name='run_component'
    for node in ast.walk(component):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='push_closed':
            node.keywords.append(ast.keyword(arg='protected_arm',value=ast.Name(id='COMBO_PROTECTED_CARRY_ARM',ctx=ast.Load())))
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='pull_open':
            node.keywords.append(ast.keyword(arg='align_lift',value=ast.Name(id='COMBO_ALLOW_DRAWER_LIFT',ctx=ast.Load())))
    observe_line=next(n.lineno for n in component.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='observe')
    component.body=[n for n in component.body if not (isinstance(n,ast.If) and n.lineno<observe_line and any(isinstance(x,ast.Name) and x.id=='task_id' for x in ast.walk(n.test)))]
    source += '\n'+ast.unparse(ast.fix_missing_locations(component))+'\n'+PUBLIC_NAV
    TARGET.mkdir(exist_ok=True)
    manifest={'format':'fixed-public-combo-skill-v1','policy_seconds':600,'public_tools':30,
        'reference_public_helper':str(SOURCE.relative_to(ROOT)),
        'reference_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        'oracle_geometry':False,'status':'public_composition_development_unmeasured','tasks':{}}
    for number in range(25,35):
        task='combo_'+str(number);file=f'task_{number}.py'
        code=source+SUPPORT+'\nRESULT = run_combo('+repr(task)+', globals())\n'
        if number==31:
            before='                fixed = fixed_cup or _can_fixed_lift_grasp(name)\n'
            if source.count(before)!=1:raise RuntimeError('Biscuit reserved-carriage grasp anchor changed')
            reserved=source.replace(before,
                "                fixed = fixed_cup or _can_fixed_lift_grasp(name) or name=='biscuit box'\n")
            stage_anchor='        staged=move_hand((pregrasp[0], to_xyzw(pregrasp[1])), arm=arm, allow_lift=False)\n'
            if reserved.count(stage_anchor)!=1:raise RuntimeError('Biscuit staged retry anchor changed')
            reserved=reserved.replace(stage_anchor,stage_anchor+
                "        if not staged and name=='biscuit box':\n"
                "            staged=combo_retry_biscuit_pregrasp(pregrasp,arm,geometry,geometry_query)\n")
            close_anchor="        if close_gripper(arm=arm) is False or not check_object_in_hand(arm=arm):\n            return None, result\n"
            if reserved.count(close_anchor)!=1:raise RuntimeError('Biscuit closed-finger check anchor changed')
            reserved=reserved.replace(close_anchor,close_anchor+
                "        if name=='biscuit box' and not combo_biscuit_pinch_ready(arm):\n"
                "            result['failure_phase']='open_finger_after_close'\n"
                "            return None,result\n")
            recovery_anchor='                if RECOVER_GRASP_FAILURE and isinstance(result,dict):\n'
            if reserved.count(recovery_anchor)!=1:raise RuntimeError('Biscuit atomic recovery anchor changed')
            reserved=reserved.replace(recovery_anchor,
                "                recovered=combo_recover_biscuit_lift(result,arm) if name=='biscuit box' else None\n"
                "                if recovered is not None:return recovered\n"+recovery_anchor)
            code=reserved+SUPPORT+'\nRESULT = run_combo('+repr(task)+', globals())\n'
        if number==26:
            reference=ROOT/'manual_codes/single_skill/task_12_open_doorB1.py'
            code=source+namespaced_public_reference(reference,'_validated_brown_')+SUPPORT+BROWN_REFERENCE_DISPATCH+BROWN_OPENING_REFERENCE_DISPATCH+BROWN_REFERENCE_VIEW_DISPATCH+BROWN_REFERENCE_HEIGHT_DISPATCH+BROWN_REFERENCE_STAGING_DISPATCH+BROWN_REFERENCE_DEGREES_DISPATCH+'\nRESULT = run_combo('+repr(task)+', globals())\n'
        if number==33:
            reference=ROOT/'manual_codes/single_skill/task_06_open_doorA1.py'
            code=source+namespaced_public_reference(reference,'_validated_green_')+SUPPORT+GREEN_REFERENCE_DISPATCH+GREEN_REFERENCE_HEIGHT_DISPATCH+GREEN_REFERENCE_DEGREES_DISPATCH+'\nRESULT = run_combo('+repr(task)+', globals())\n'
        if number==29:
            reference=ROOT/'manual_codes/single_skill/task_18_open_microwaveA.py'
            code=source+namespaced_public_reference(reference,'_validated_microwave_')+SUPPORT+MICROWAVE_REFERENCE_DISPATCH+MICROWAVE_GEOMETRY_DISPATCH+'\nRESULT = run_combo('+repr(task)+', globals())\n'
        if number==27:
            proven=ROOT/'manual_codes/single_skill/task_03_banana_plate.py'
            base=proven.read_text().rsplit('\nRESULT =',1)[0]
            before='def _open_top_grasp(name, arm_preference, extents=None, incremental_lift=False):'
            if base.count(before)!=1:raise RuntimeError('Banana fixed-object signature anchor changed')
            base=base.replace(before,'def _open_top_grasp(name, arm_preference, extents=None, incremental_lift=False, fixed_object=False):')
            before='                fixed = fixed_cup or _can_fixed_lift_grasp(name)\n'
            if base.count(before)!=1:raise RuntimeError('Banana fixed-object branch anchor changed')
            base=base.replace(before,'                fixed = fixed_cup or _can_fixed_lift_grasp(name) or fixed_object\n')
            tail=r'''


COMBO27_ORIGINAL_GEOMETRY=geometry_of

def advance_carry_base(distance,arm):
    # A successful half-distance navigation is partial progress, not the
    # requested return. Finish only within the original bounded distance;
    # each shorter attempt still goes through the unchanged base planner.
    if not math.isfinite(float(distance)) or not 0.<=distance<=.15:return False
    initial,_,yaw=get_robot_position()
    initial=np.asarray(initial,dtype=float)[:2]
    forward=np.array([math.cos(yaw),math.sin(yaw)])
    for attempt in range(5):
        current=np.asarray(get_robot_position()[0],dtype=float)[:2]
        remaining=float(distance)-float(np.dot(current-initial,forward))
        if remaining<=.01:return bool(check_object_in_hand(arm=arm))
        moved=False
        for fraction in (1.,.5,.25):
            before=np.asarray(get_robot_position()[0],dtype=float)[:2]
            remaining=float(distance)-float(np.dot(before-initial,forward))
            if remaining<=.01:return bool(check_object_in_hand(arm=arm))
            navigate_relative(forward_m=remaining*fraction)
            if not check_object_in_hand(arm=arm):return False
            after=np.asarray(get_robot_position()[0],dtype=float)[:2]
            if float(np.dot(after-before,forward))>.001:
                moved=True;break
        if not moved:return False
    final=np.asarray(get_robot_position()[0],dtype=float)[:2]
    return bool(float(distance)-float(np.dot(final-initial,forward))<=.01 and check_object_in_hand(arm=arm))


def geometry_of(name):
    prompts=('redbull can','energy drink can','Red Bull can') if name=='Red Bull can' else (name,)
    for prompt in prompts:
        observed=COMBO27_ORIGINAL_GEOMETRY(prompt)
        if observed is None:continue
        if name=='Red Bull can':
            span=np.ptp(np.asarray(observed['points'],dtype=float),axis=0)
            if np.max(span)>.25 or np.max(span)<.015:continue
        observed=dict(observed);observed['name']=name
        _PERCEPTION_LABELS[name]=_PERCEPTION_LABELS.get(prompt,prompt)
        return observed
    return None


def combo27_settle_release():
    # Perception reads do not establish that a just-released object has
    # stopped bouncing. Hold the measured joint posture through the public
    # motion tool's existing settling period before inspecting placement.
    joints=np.asarray(get_current_joint_positions(),dtype=float)
    return bool(move_to_joint_positions(joints,max_steps=8,settle_steps=60))


def combo27_release_inside_bin(held,source,destination):
    """Recover an already-inside release pose using public observed geometry."""
    arm=held['arm']
    if not check_object_in_hand(arm=arm):return False
    points=np.asarray(destination['points'],dtype=float)
    tcp,current_q=get_current_eef_pose(arm=arm);tcp=np.asarray(tcp,dtype=float)
    grasp,reference_q=held['grasp']
    local=Rotation.from_quat(to_xyzw(reference_q)).inv().apply(source['points']-grasp)
    projected=Rotation.from_quat(current_q).apply(local)+tcp
    origin=np.median(points[:,:2],axis=0)
    _,axes=np.linalg.eigh(np.cov(points[:,:2].T))
    bounds=np.percentile((points[:,:2]-origin)@axes,[1,99],axis=0)
    object_bounds=np.percentile((projected[:,:2]-origin)@axes,[1,99],axis=0)
    if np.any(object_bounds[0]<bounds[0]+.01) or np.any(object_bounds[1]>bounds[1]-.01):return False
    _,floor=receiving_floor(destination,center_from_bounds=True)
    bottom=float(np.percentile(projected[:,2],5));rim=float(np.percentile(points[:,2],90))
    if not floor+.005<=bottom<=rim+.04:return False
    if open_gripper(arm=arm) is False:return False
    raised=tcp.copy();raised[2]+=.08
    return bool(move_hand((raised,current_q),arm=arm,allow_lift=True))


def combo27_bin_centred(item,container,require_centre=True):
    """Conservative release check using fresh public point clouds only."""
    if item is None or container is None:return False
    a=np.asarray(item['points'],dtype=float);b=np.asarray(container['points'],dtype=float)
    if len(a)<12 or len(b)<12:return False
    origin=np.median(b[:,:2],axis=0)
    _,axes=np.linalg.eigh(np.cov(b[:,:2].T))
    lower,upper=np.percentile((b[:,:2]-origin)@axes,[2,98],axis=0)
    lo,hi=np.percentile((a[:,:2]-origin)@axes,[2,98],axis=0)
    if not require_centre:
        return bool(np.all(lo>=lower-.005) and np.all(hi<=upper+.005))
    return bool(np.linalg.norm((lo+hi-lower-upper)/2)<=.025
        and np.all(lo>=lower+.015) and np.all(hi<=upper-.015))


def combo27_bin_release_target(source,destination):
    centre,floor=receiving_floor(destination,center_from_bounds=True)
    centre=np.asarray(centre,dtype=float).copy()
    xy=np.asarray(source['points'],dtype=float)[:,:2]
    # place_held aligns the source pixel median. Compensate that bias so
    # the observed curved object's full footprint is centred in the bin.
    centre[:2]+=np.median(xy,axis=0)-np.mean(np.percentile(xy,[2,98],axis=0),axis=0)
    return centre,floor


def combo27_nearer_bin_target(source,destination,centre,base_xy):
    """Move release at most5cm nearer, inside the observed footprint bounds."""
    original=np.asarray(centre,dtype=float).copy()
    a=np.asarray(source['points'],dtype=float);b=np.asarray(destination['points'],dtype=float)
    if (a.ndim!=2 or b.ndim!=2 or a.shape[1]!=3 or b.shape[1]!=3
            or len(a)<12 or len(b)<12 or not np.isfinite(a).all()
            or not np.isfinite(b).all() or not np.isfinite(original).all()):return original
    origin=np.median(b[:,:2],axis=0)
    _,axes=np.linalg.eigh(np.cov(b[:,:2].T))
    lower,upper=np.percentile((b[:,:2]-origin)@axes,[2,98],axis=0)
    offsets=(a[:,:2]-np.median(a[:,:2],axis=0))@axes
    lo,hi=np.percentile(offsets,[2,98],axis=0)
    allowed_lo=lower+.02-lo;allowed_hi=upper-.02-hi
    current=(original[:2]-origin)@axes
    if np.any(allowed_lo>allowed_hi) or np.any(current<allowed_lo) or np.any(current>allowed_hi):return original
    direction=np.asarray(base_xy,dtype=float)[:2]-original[:2]
    distance=float(np.linalg.norm(direction))
    if not np.isfinite(distance) or distance<1e-6:return original
    desired=current+(.05*direction/distance)@axes
    shifted=origin+np.clip(desired,allowed_lo,allowed_hi)@axes.T
    if np.linalg.norm(shifted-original[:2])>.050001:return original
    original[:2]=shifted
    return original


def combo27_shape_complete(before,after):
    # Compare principal lengths, independent of world orientation. A cropped
    # post-lift fragment must not replace the previously observed whole shape.
    lengths=[]
    for observed in (before,after):
        cloud=np.asarray(observed['points'],dtype=float)
        if cloud.ndim!=2 or cloud.shape[1]!=3 or len(cloud)<12 or not np.isfinite(cloud).all():return False
        centre=np.median(cloud,axis=0)
        _,axes=np.linalg.eigh(np.cov((cloud-centre).T))
        along=(cloud-centre)@axes[:,-1]
        lengths.append(float(np.percentile(along,97)-np.percentile(along,3)))
    return bool(lengths[0]>.02 and .75*lengths[0]<=lengths[1]<=1.35*lengths[0])


def combo27_place(source,target,destination=None,allow_recentre=True):
    if source=='banana' and not allow_recentre:
        # The previous placement can leave the carriage at its upper limit.
        # Re-establish lift reserve before a fresh, empty-hand acquisition.
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
        if move_lift(.34)is False:return False
    destination=destination if destination is not None else geometry_of(target)
    if destination is None:
        destination=ensure_visible(target,max_turns=4)
    if destination is None:return False
    base,_,yaw=get_robot_position()
    lateral=np.dot(destination['position'][:2]-np.asarray(base)[:2],[-math.sin(yaw),math.cos(yaw)])
    arm=0 if lateral>=0 else 1
    if not navigate_to(source,surface_name='dining table',max_rounds=2):return False
    # Preserve the actual arm selected by the public grasp helper: its
    # fallback may differ from our preferred arm on the destination side.
    geometry=geometry_of(source)
    if geometry is None:return False
    held=_open_top_grasp(source,arm,fixed_object=source=='banana') or _execute_grasp(source,arm,prefer_top_down=True)
    if held is None:return False
    if not held.get('lift_done',False):
        if lift_arm(arm=held['arm']) is False:return False
    if source=='banana':
        # Contact-after-lift does not establish that the intended object left
        # the table. The fixed-height helper already verifies a10cm lift;
        # only the atomic fallback needs the additional clearance motion.
        tcp,current_q=get_current_eef_pose(arm=held['arm'])
        if held.get('index')!='public_fixed_lift':
            raised=np.asarray(tcp,dtype=float).copy();raised[2]+=.06
            if not move_hand((raised,current_q),arm=held['arm'],allow_lift=True):return False
        if not check_object_in_hand(arm=held['arm']):return False
        elevated=geometry_of(source)
        if elevated is not None:
            before=float(np.median(geometry['points'][:,2]))
            after=float(np.median(elevated['points'][:,2]))
            if after<before+.03:
                _log('Banana still at source height after lift; stop before sideways transport')
                return False
            # A curved banana can roll within the fingers during extraction.
            # Re-anchor its observed shape to the actual post-lift wrist.
            if combo27_shape_complete(geometry,elevated):
                actual_tcp,actual_q=get_current_eef_pose(arm=held['arm'])
                held['source_geometry']=elevated
                held['grasp']=(np.asarray(actual_tcp,dtype=float),np.asarray(actual_q)[[3,0,1,2]])
            else:
                _log('Post-lift banana view is partial; preserve original public grasp shape')
    elif source=='Red Bull can' and target=='round pink plate':
        if not check_object_in_hand(arm=held['arm']):return False
        elevated=geometry_of(source)
        if elevated is not None:
            if float(np.median(elevated['points'][:,2]))<float(np.median(geometry['points'][:,2]))+.03:
                _log('Can remains at source height after lift; stop before placement')
                return False
            if combo27_shape_complete(geometry,elevated):
                actual_tcp,actual_q=get_current_eef_pose(arm=held['arm'])
                held['source_geometry']=elevated
                held['grasp']=(np.asarray(actual_tcp,dtype=float),np.asarray(actual_q)[[3,0,1,2]])
    save_current_observation('combo27_after_grasp_'+source)
    placement={}
    if target=='pink storage box':
        # The visible wall pixels bias the median toward one edge. Centre
        # within the observed footprint and lower to its observed floor,
        # rather than dropping the banana onto the high rim.
        centre,floor=combo27_bin_release_target(held.get('source_geometry') or geometry,destination)
        centre=combo27_nearer_bin_target(held.get('source_geometry') or geometry,
            destination,centre,get_robot_position()[0][:2])
        # Keep the opening fingers above the floor. A low contact release
        # oscillated the banana during the gripper-opening steps. place_held
        # adds its usual25mm clearance, giving about50mm over observed floor.
        placement.update(target_center=centre,support_height=floor+.025,strict_orientation=True)
    elif source=='Red Bull can' and target=='round pink plate':
        # Centre the observed full footprint, rather than the density of
        # visible front-shell pixels. Keep the plate's original release height.
        centre,_=combo27_bin_release_target(held.get('source_geometry') or geometry,destination)
        placement['target_center']=centre
    result=place_held(held,held.get('source_geometry') or geometry,
        destination['points'],top_down=True,clearance=.10,**placement)
    if not result and target=='pink storage box':
        result=combo27_release_inside_bin(held,held.get('source_geometry') or geometry,destination)
    if result:result=home(held['arm'])
    if result and target=='pink storage box':
        if not combo27_settle_release():return False
        save_current_observation('combo27_bin_release_check')
        current_item=geometry_of(source);current_bin=geometry_of(target)
        # The fixed receiving box may become partly occluded in the close
        # release view. Keep its previously observed world cloud as memory;
        # still require a fresh banana observation and the same footprint gate.
        if current_bin is None:current_bin=destination
        # Full observed containment is sufficient; avoid disturbing an already
        # contained object merely to improve its visual centring.
        if not combo27_bin_centred(current_item,current_bin,require_centre=False):
            if current_item is None or current_bin is None:return False
            if not allow_recentre:
                # Centring is a recovery preference, not an extra task rule.
                return combo27_bin_centred(current_item,current_bin,require_centre=False)
            _log('Fresh banana footprint is off-centre; one bounded public regrasp')
            return combo27_place(source,target,destination=current_bin,allow_recentre=False)
    return bool(result)


def run_combo27(namespace):
    bind(namespace);home(0);home(1)
    if move_lift(.34)is False:return False
    if not enter_room('dining_room',observe=True):return False
    save_current_observation('combo27_before_banana')
    initial_position,_,initial_yaw=get_robot_position()
    source_view=[float(initial_position[0]),float(initial_position[1]),float(initial_yaw)]
    source_was_visible=geometry_of('banana') is not None
    # Generic "plate" preferred the rectangular pink bin. Both receiving
    # objects are visible now; retain these public world-frame observations
    # before source docking crops the round plate out of the camera.
    plate=geometry_of('round pink plate')
    box=geometry_of('pink storage box')
    if plate is None or box is None:return False
    # Both placements are independent. Remove the upright can before a
    # banana approach can sweep through this neighbouring tabletop object.
    if not combo27_place('Red Bull can','round pink plate',destination=plate):return False
    save_current_observation('combo27_can_placed')
    # The first placement can leave carriage at its upper limit. Restore
    # the original fixed-grasp working height while both hands are empty,
    # before observing/reaching for banana; keep10cm post-grasp travel.
    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):return False
    if move_lift(.34) is False:return False
    save_current_observation('combo27_banana_working_height')
    if source_was_visible and geometry_of('banana') is None:
        # Revisit the measured initial source view if the first transfer
        # crops the remaining object out. Obtain new source geometry there.
        if not navigate_to_pose(source_view).get('requested_goal_reached'):return False
    if not combo27_place('banana','pink storage box',destination=box):return False
    save_current_observation('combo27_both_placed')
    return True

RESULT=run_combo27(globals())
'''
            code=base+tail

        compile(code,file,'exec');(TARGET/file).write_text(code)
        manifest['tasks'][task]={'file':file,'sha256':hashlib.sha256(code.encode()).hexdigest(),'status':'unmeasured'}
        if number==27:
            manifest['tasks'][task]['component_references']=[{
                'file':str(proven.relative_to(ROOT)),
                'sha256':hashlib.sha256(proven.read_bytes()).hexdigest(),
                'scope':'public banana/placement helper extended with fixed-object grasp to reserve carriage travel; single source unchanged',
                'qualification':'Single-skill result does not qualify this combo policy.'}]
        if number in (26,29,33):
            manifest['tasks'][task]['component_references']=[{
                'file':str(reference.relative_to(ROOT)),
                'sha256':hashlib.sha256(reference.read_bytes()).hexdigest(),
                'scope':('full brown-cabinet opening entry with public close-call arm tracking; prior body-arc helper inactive for opening; modern placement and closing retained' if number==26 else 'full green-cabinet opening entry with public close-call arm tracking; modern placement and closing retained' if number==33 else 'full microwave opening entry and public helper implementation; modern placement and closing retained'),
                'qualification':'Single-skill result does not qualify this combo policy.'}]
    (TARGET/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')

if __name__=='__main__':main()
