import pytest
"""Execute embedded references to verify keyword compatibility after renaming."""
from scripts.manual.build_public_combo_programs import namespaced_public_reference


def test_namespacing_keeps_direct_and_keyword_only_calls_compatible(tmp_path):
    source=tmp_path/'reference.py'
    source.write_text("""
def observe():
    return 'helper'
def enter_room(room, observe=False, *, inspect=False):
    return room, observe, inspect
def inspect():
    return 'other helper'
def run():
    return enter_room('room', observe=True, inspect=True)
""")
    namespace={}
    exec(namespaced_public_reference(source,'_embedded_'),namespace)
    assert namespace['_embedded_run']()==('room',True,True)
    assert namespace['_embedded_observe']()=='helper'


def test_namespacing_does_not_rename_public_tool_keywords(tmp_path):
    source=tmp_path/'reference.py'
    source.write_text("""
def observe():
    return 'helper'
def run():
    return public_tool(observe=True)
""")
    calls=[]
    def tool(*,observe):calls.append(observe);return observe
    namespace={'public_tool':tool}
    exec(namespaced_public_reference(source,'_embedded_'),namespace)
    assert namespace['_embedded_run']() is True
    assert calls==[True]


@pytest.mark.parametrize('stem,prefix,object_name',[('task_18_open_microwaveA','_validated_microwave_','microwave door'),('task_06_open_doorA1','_validated_green_','green cabinet door')])
def test_opening_completion_requires_actual_public_leaf_confirmation(stem,prefix,object_name):
    import ast
    import math
    from pathlib import Path
    source=Path(__file__).resolve().parents[2]/'manual_codes/single_skill'/(stem+'.py')
    tree=ast.parse(namespaced_public_reference(source,prefix))
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==prefix+'_swing_door_once')
    loop=next(n for n in fn.body if isinstance(n,ast.For))
    candidates=[n for n in loop.body if isinstance(n,ast.If)and 'final_observed_progress' in ast.unparse(n.test)]
    assert len(candidates)==2
    body=ast.Module([ast.FunctionDef(name='verify',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='final_observed_progress')],kwonlyargs=[],kw_defaults=[],defaults=[ast.Constant(None)]),body=candidates,decorator_list=[])],[])
    program=compile(ast.fix_missing_locations(body),'public-leaf-completion','exec')
    for measured,expected in [(None,None),(math.radians(30),None),(math.radians(75),True)]:
        calls=[]
        def observe(*args):calls.append(True);return None if measured is None else ({},{'angle':measured})
        ns=dict(math=math,monitor_leaf=True,completed=13,steps=13,final_observed_progress=None,
            sign=1.,arc_reference={'requested_radians':math.radians(75)},object_name=object_name,
            **{prefix+'reobserve_swing_door':observe,
               prefix+'observed_swing_angle':lambda ref,handle:handle['angle']})
        exec(program,ns)
        assert ns['verify']() is expected
        assert calls==[True]


def test_already_docked_missing_source_never_restarts_room_route():
    import ast
    from scripts.manual.build_public_combo_programs import SUPPORT
    original=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_pick')
    # Run the real selection branch and end at the same missing-source gate,
    # before unrelated grasp routines need to be stubbed.
    selected=next(n for n in original.body if isinstance(n,ast.If)and ast.unparse(n.test)=='already_docked')
    calls=[]
    def query(name):calls.append('query');return None
    def dock(*a,**kw):raise AssertionError('Already-docked recovery must not repeat room navigation')
    ns=dict(already_docked=True,visible=None,name='Fanta bottle',room='living_room',support=None,
        combo_query=query,combo_dock=dock,check_object_in_hand=lambda **kw:False,
        navigate_relative=lambda **kw:calls.append(kw)or {'success':True},save_current_observation=lambda *a:None)
    fn=ast.FunctionDef(name='select',args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]),body=[selected],decorator_list=[])
    exec(compile(ast.fix_missing_locations(ast.Module([fn],[])),'already-docked-selection','exec'),ns)
    assert ns['select']() is None
    assert calls==[{'forward_m':-.15},'query']


def test_green_missing_handle_retries_wider_view_before_side_route():
    import ast
    from scripts.manual.build_public_combo_programs import GREEN_REFERENCE_DISPATCH
    fn=next(n for n in ast.parse(GREEN_REFERENCE_DISPATCH).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_green_observe_door')
    calls=[];scene=object()
    def observe(*a,**kw):calls.append('observe');return scene if len(calls)>1 else None
    def side():raise AssertionError('Recovered view must not start a side route')
    ns=dict(COMBO_GREEN_REFERENCE_OBSERVE=observe,COMBO_GREEN_WIDER_VIEW_USED=False,
        check_object_in_hand=lambda **kw:False,navigate_relative=lambda **kw:calls.append(kw)or {'success':True},
        save_current_observation=lambda *a:None,combo_blue_cabinet_view=side)
    exec(compile(ast.Module([fn],[]),'green-public-wider-view','exec'),ns)
    assert ns[fn.name]('green cabinet door') is scene
    assert calls==['observe',{'forward_m':-.20},'observe']
    assert ns['COMBO_GREEN_WIDER_VIEW_USED'] is True


def test_microwave_released_fallback_hand_is_still_known_for_cleanup():
    import ast
    from scripts.manual.build_public_combo_programs import MICROWAVE_REFERENCE_DISPATCH
    fn=next(n for n in ast.parse(MICROWAVE_REFERENCE_DISPATCH).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_component')
    calls=[]
    def close(*,arm):calls.append(arm);return None
    ns=dict(COMBO_MODERN_RUN_COMPONENT=lambda *a:False)
    def run(stem,tools):
        tools['close_gripper'](arm=1)
        return True  # Independent opener has already released this hand.
    ns['_validated_microwave_run']=run
    exec(compile(ast.Module([fn],[]),'microwave-hand-cleanup','exec'),ns)
    assert ns['run_component']('task_18_open_microwaveA',{'close_gripper':close}) is True
    assert ns['COMBO_LAST_FIXTURE_ARM']==1
    assert ns['close_gripper'] is close
    assert calls==[1]


def test_microwave_opening_returns_to_appliance_only_after_actual_arm_cleanup():
    import ast
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_fixture')
    events=[]
    def component(*a):ns['COMBO_LAST_FIXTURE_ARM']=1;return True
    def navigate(name,**kw):
        assert name=='microwave' and kw['max_rounds']==1
        assert events[-1]==('home',1)
        events.append(('dock',name));return True
    ns=dict(COMBO_MICROWAVE_REFERENCE_OPEN=True,COMBO_FIXTURE_VIEWS={},
        TASKS={'task_18_open_microwaveA':('swing_open','microwave door',None,0,None)},
        enter_room=lambda *a,**kw:True,home=lambda arm:events.append(('home',arm))or True,
        check_object_in_hand=lambda **kw:False,move_lift=lambda *a:True,geometry_of=lambda *a:None,
        run_component=component,open_gripper=lambda **kw:events.append(('open',kw['arm']))or True,
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        combo_clear_fixture_arm=lambda arm,**kw:events.append(('clear',arm))or True,
        save_current_observation=lambda *a:None,navigate_to=navigate,combo_query=lambda *a:None)
    exec(compile(ast.Module([fn],[]),'microwave-post-open-return','exec'),ns)
    assert ns['combo_fixture']('task_18_open_microwaveA','microwave door','kitchen') is True
    assert events[-4:]==[('open',1),('clear',1),('home',1),('dock','microwave')]


def test_counter_view_goal_uses_public_front_edge_and_transforms_with_scene():
    import ast,math
    import numpy as np
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_observed_counter_view_goal')
    ns=dict(np=np,math=math);exec(compile(ast.Module([fn],[]),'public-counter-view','exec'),ns)
    points=np.array([[x,y,1.]for x in np.linspace(0.,2.,30)for y in(-.3,.3)])
    patch=points[points[:,0]>1.5];base=np.array([.2,-1.])
    goal=np.asarray(ns[fn.name](points,patch,base))
    assert goal[0]>1.5 and abs(goal[1]+.9)<1e-8
    assert abs(goal[2]-math.pi/2)<1e-8
    yaw=.7;c,s=math.cos(yaw),math.sin(yaw);rotation=np.array([[c,-s],[s,c]]);offset=np.array([4.,-3.])
    transformed=points.copy();transformed[:,:2]=points[:,:2]@rotation.T+offset
    transformed_patch=patch.copy();transformed_patch[:,:2]=patch[:,:2]@rotation.T+offset
    moved=np.asarray(ns[fn.name](transformed,transformed_patch,base@rotation.T+offset))
    assert np.allclose(moved[:2],goal[:2]@rotation.T+offset)
    assert abs(math.atan2(math.sin(moved[2]-goal[2]-yaw),math.cos(moved[2]-goal[2]-yaw)))<1e-8


def test_biscuit_uses_fresh_geometry_after_lowering_roof_obstructed_working_view():
    import ast
    import numpy as np
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_pick')
    height=[.34];contact=[False];queries=[];captures=[]
    original={'position':np.array([.4,0.,1.08]),'view':'roof'}
    fresh={'position':np.array([.4,0.,1.08]),'view':'lower'}
    def query(name):queries.append(height[0]);return original if height[0]>.25 else fresh
    def lift(value):height[0]=value;return True
    def grasp(arm):
        assert height[0]==.20 and queries==[.34,.20]
        contact[0]=True;return {'arm':arm,'lift_done':True,'source_geometry':fresh}
    ns=dict(np=np,combo_query=query,get_room_context=lambda:{'current_room':'kitchen'},
        check_object_in_hand=lambda **kw:contact[0],move_lift=lift,
        save_current_observation=lambda name:captures.append(name),
        combo_can_working_pose=lambda name,source:source,combo_biscuit_side_grasp=grasp,
        combo_biscuit_working_height=lambda source,arm:source is fresh)
    exec(compile(ast.Module([fn],[]),'biscuit-fresh-lower-view','exec'),ns)
    result=ns[fn.name]('biscuit box','kitchen',already_docked=True)
    assert result['source_geometry'] is fresh
    assert captures==['combo_biscuit_lower_working_view']


def test_low_drawer_can_stages_above_observed_lip_before_contact():
    import ast,math
    import numpy as np
    from scipy.spatial.transform import Rotation
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_snack_grasp')
    source={'position':np.array([.5,0,.79]),'points':np.array([[.48,0,.76],[.52,0,.837],[.5,-.02,.837],[.5,.02,.82]])}
    fixture={'points':np.array([[.35,-.2,.74],[.6,-.2,.865],[.35,.2,.865],[.6,.2,.74]])}
    targets=[]
    def rotate(q,axis,angle):return Rotation.from_rotvec(np.asarray(axis)*angle).as_quat()[[3,0,1,2]]
    def approach(q):return Rotation.from_quat(np.asarray(q)[[1,2,3,0]]).apply([1.,0.,0.])
    ns=dict(np=np,math=math,combo_query=lambda *a:source,geometry_of=lambda *a:fixture,
        get_robot_position=lambda:([0.,0.,0.],None,0.),normalize_xy=lambda x:np.array([1.,0.,0.]),
        horizontal_wxyz=lambda *a:[1.,0.,0.,0.],rotate_wxyz=rotate,_approach_vector=approach,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],open_gripper=lambda **kw:True,
        move_hand=lambda pose,**kw:targets.append(pose[0])or False,
        combo_empty_drawer_recovery=lambda *a:False)
    exec(compile(ast.Module([fn],[]),'low-can-front-lip','exec'),ns)
    assert ns[fn.name](0) is None
    assert len(targets)==1
    assert targets[0][2]>.865+.02
    assert targets[0][0]<source['position'][0]-.09


def test_desk_support_rejects_wall_floor_and_narrow_trim_but_keeps_tabletop():
    import ast,math
    import numpy as np
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_desk_support_patch')
    ns=dict(np=np,math=math);exec(compile(ast.Module([fn],[]),'public-desk-support','exec'),ns)
    tabletop=np.array([[x,y,.85]for x in np.linspace(0.,.7,15)for y in np.linspace(0.,.4,12)])
    wall=np.array([[x,0.,z]for x in np.linspace(0.,.7,15)for z in np.linspace(.4,1.3,12)])
    floor=tabletop.copy();floor[:,2]=.0
    trim=tabletop.copy();trim[:,1]*=.1
    for cloud in (wall,floor,trim):assert ns[fn.name](cloud) is None
    support=ns[fn.name](np.concatenate([tabletop,wall,floor]))
    assert support is not None
    assert abs(float(np.median(support[:,2]))-.85)<1e-8
    assert np.ptp(support[:,0])>.5 and np.ptp(support[:,1])>.2


def test_hidden_desk_uses_public_room_view_before_object_docking():
    import ast
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    calls=[]
    def room(room,names):calls.append(('room_view',room,names));return True
    def navigate(name,**kw):
        assert calls==[('room_view','bedroom',['desk'])]
        assert kw['surface_name'] is None
        calls.append(('dock',name));return True
    ns=dict(combo_query=lambda name:None,combo_enter_drink_room=room,navigate_to=navigate)
    exec(compile(ast.Module([fn],[]),'desk-observation-route','exec'),ns)
    assert ns[fn.name]('desk','bedroom','desk') is True
    assert calls[-1]==('dock','desk')


def test_pitched_apple_descent_does_not_use_height_preserving_base_controller():
    import ast,math
    import numpy as np
    from pathlib import Path
    from scipy.spatial.transform import Rotation
    from scripts.manual.build_public_combo_programs import SUPPORT
    drawer=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_snack_grasp')
    reference=Path(__file__).resolve().parents[2]/'manual_codes/single_skill/task_15_cup_opened_cabinet.py'
    base=next(n for n in ast.parse(reference.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='move_tcp_with_checked_base')
    source={'position':np.array([.5,0.,.78]),'points':np.array([[.48,0,.78],[.52,0,.804],[.5,-.02,.804],[.5,.02,.8]])}
    pose=[np.array([.2,0.,.9]),np.array([0.,0.,0.,1.])];closed=[False];events=[]
    def rotate(q,axis,angle):return Rotation.from_rotvec(np.asarray(axis)*angle).as_quat()[[3,0,1,2]]
    def approach(q):return Rotation.from_quat(np.asarray(q)[[1,2,3,0]]).apply([1.,0.,0.])
    def stage(target,**kw):pose[:]=[np.asarray(target[0]),np.asarray(target[1])];events.append('stage');return True
    def contact(position,quaternion,arm):
        assert pose[0][2]-position[2]>.10
        pose[:]=[np.asarray(position),np.asarray(quaternion)[[1,2,3,0]]];events.append('descend');return True
    def close(**kw):closed[0]=True;events.append('close');return True
    ns=dict(np=np,math=math,Rotation=Rotation,have=lambda name:True,
        combo_query=lambda *a:source,combo_grasp_geometry=lambda *a:source,geometry_of=lambda *a:source,
        get_robot_position=lambda:([0.,0.,0.],None,0.),normalize_xy=lambda x:np.array([1.,0.,0.]),
        horizontal_wxyz=lambda x:[1.,0.,0.,0.],rotate_wxyz=rotate,_approach_vector=approach,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],
        get_current_eef_pose=lambda **kw:(pose[0].copy(),pose[1].copy()),
        open_gripper=lambda **kw:True,move_hand=stage,move_grasp_contact_with_feedback=contact,
        check_object_in_hand=lambda **kw:closed[0],close_gripper=close,
        combo_empty_drawer_recovery=lambda *a:False,combo_withdraw_drawer_payload=lambda *a:True,
        lift_arm=lambda **kw:True,navigate_relative=lambda **kw:(_ for _ in ()).throw(AssertionError('No base-only descent')))
    retrace=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_retrace_drawer_entry')
    exec(compile(ast.Module([base,retrace,drawer],[]),'pitched-apple-controller-integration','exec'),ns)
    assert ns[drawer.name](0,name='apple') is not None
    assert events==['stage','descend','close','stage']


def test_embedded_cabinet_opening_uses_same_margin_as_modern_path():
    import ast
    from scripts.manual.build_public_combo_programs import BROWN_REFERENCE_DEGREES_DISPATCH,GREEN_REFERENCE_DEGREES_DISPATCH
    for colour,opening,source in [('brown','task_12_open_doorB1',BROWN_REFERENCE_DEGREES_DISPATCH),('green','task_06_open_doorA1',GREEN_REFERENCE_DEGREES_DISPATCH)]:
        original=lambda spec,stem:90. if spec[0]=='swing_open' else 100.
        ns={f'_validated_{colour}__degrees':original};exec(source,ns)
        degrees=ns[f'_validated_{colour}__degrees']
        commanded=degrees(('swing_open',f'{colour} cabinet door'),opening)
        assert commanded==68.
        assert commanded-6.>60.
        assert degrees(('swing_close',f'{colour} cabinet door'),'other_closing_stem')==100.
        assert degrees(('swing_open','other door'),'other_opening_stem')==90.


def test_unexecuted_preferred_fold_keeps_only_secure_unchanged_elevated_posture():
    import ast,math
    import numpy as np
    from scipy.spatial.transform import Rotation
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    for case,expected in [('unchanged',True),('moved',False),('rotated',False),('dropped',False),('low',False)]:
        actual=np.array([.435,.091,.80 if case=='low' else 1.19]);q=np.array([0.,0.,0.,1.]);retained=[True]
        def move(*args,**kw):
            if case=='moved':actual[0]+=.06
            if case=='rotated':q[:]=Rotation.from_euler('z',20.,degrees=True).as_quat()
            if case=='dropped':retained[0]=False
            return False
        ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
            check_object_in_hand=lambda **kw:retained[0],get_robot_position=lambda:([0.,0.,.23],None,0.),
            get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),move_hand=move,_log=lambda *a:None)
        exec(compile(ast.Module([fn],[]),'optional-carry-fold','exec'),ns)
        held={'arm':0}
        assert ns[fn.name](held) is expected
        assert bool(held.get('carry_posture_retained')) is expected


def test_observed_drawer_withdrawal_just_over25cm_is_attempted_but_large_mask_is_rejected():
    import ast
    import numpy as np
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body if isinstance(n,ast.FunctionDef)and n.name=='combo_withdraw_drawer_payload')
    source={'points':np.array([[.52,-.03,.8],[.58,-.03,.8],[.52,.03,.8],[.58,.03,.8]])}
    for front,expected in [(.372,True),(-.5,False)]:
        fixture={'points':np.array([[front,-.1,.8],[.65,-.1,.9],[front,.1,.8],[.65,.1,.9]])}
        calls=[]
        def move(target,q,arm,**kw):
            distance=float(np.linalg.norm(np.asarray(target)-[.55,0.,.82]))
            assert .25<distance<.40 and kw['maximum_distance']==.40
            assert abs(target[2]-.82)<1e-9
            calls.append(distance);return True
        ns=dict(np=np,check_object_in_hand=lambda **kw:True,get_robot_position=lambda:([0.,0.,0.],None,0.),
            get_current_eef_pose=lambda **kw:([.55,0.,.82],[0.,0.,0.,1.]),
            normalize_xy=lambda xy:np.r_[np.asarray(xy)/np.linalg.norm(xy),0.],
            move_tcp_with_checked_base=move,to_wxyz=lambda q:[1.,0.,0.,0.],_log=lambda *a:None)
        exec(compile(ast.Module([fn],[]),'drawer-clearance-range','exec'),ns)
        assert ns[fn.name]({'arm':0},source,fixture) is expected
        assert len(calls)==int(expected)
