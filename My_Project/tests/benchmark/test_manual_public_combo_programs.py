"""The refreshed combo manual runs exact public policies with a600s boundary."""
import ast
import hashlib
import json
from pathlib import Path

import pytest

from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal')
MANIFEST=json.loads((SOURCE/'MANIFEST.json').read_text())


def test_900s_diagnostic_rejects_single_skill_before_creating_output(tmp_path):
    import subprocess
    import sys
    output=tmp_path/'should-not-exist'
    result=subprocess.run([sys.executable,str(ROOT/'scripts/manual/run_formal_single_skill_suite.py'),
        '--task-family','single','--diagnostic-combo-900s','--output-dir',str(output)],
        cwd=ROOT,capture_output=True,text=True)
    assert result.returncode==2
    assert '--diagnostic-combo-900s requires --task-family combo'in result.stderr
    assert not output.exists()


@pytest.mark.parametrize('reached',[True,False])
def test_counter_source_views_plan_only_from_observed_patches(reached):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_counter_source_views')
    points=np.array([[x,y,.9]for x in np.linspace(0,2,80)for y in(-.1,.1)])
    source={'position':np.array([1.8,0,1.])};requests=[];patches=[]
    def goal(surface,patch,base):
        assert np.array_equal(surface,points)
        assert len(patch)<len(points)and len(patch)>=12
        assert all(any(np.array_equal(p,q)for q in points)for p in patch)
        patches.append(patch);return [float(np.median(patch[:,0])),0.,0.]
    def navigate(pose):requests.append(pose);return {'requested_goal_reached':reached}
    ns=dict(np=np,geometry_of=lambda name:{'points':points},
        get_robot_position=lambda:([0.,0.,0.],None,0.),combo_observed_counter_view_goal=goal,
        navigate_to_pose=navigate,combo_query=lambda name:source)
    exec(compile(ast.Module([function],[]),'counter-observed-view-test','exec'),ns)
    assert (ns['combo_counter_source_views']('biscuit box','kitchen counter')is source)is reached
    assert 0.<requests[0][0]<.5
    assert len(requests)==(1 if reached else 8)


def test_brown_reference_preserves_validated_swing_body_after_static_renaming():
    reference=ROOT/'manual_codes/single_skill/task_33_open_doorB1.py'
    original=next(n for n in ast.parse(reference.read_text()).body
        if isinstance(n,ast.FunctionDef)and n.name=='swing_door')
    cloned=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_brown_swing_door')
    class Undo(ast.NodeTransformer):
        def visit_Name(self,n):n.id=n.id.removeprefix('_validated_brown_');return n
        def visit_FunctionDef(self,n):n.name=n.name.removeprefix('_validated_brown_');return self.generic_visit(n)
        def visit_arg(self,n):n.arg=n.arg.removeprefix('_validated_brown_');return n
        def visit_keyword(self,n):
            if n.arg is not None:n.arg=n.arg.removeprefix('_validated_brown_')
            return self.generic_visit(n)
    class RemoveSmallHandleExtension(ast.NodeTransformer):
        def visit_Assign(self,n):
            if any(isinstance(t,ast.Name)and t.id in('short_bar','knob_candidate')for t in n.targets):return None
            return self.generic_visit(n)
        def visit_If(self,n):
            if any(isinstance(x,ast.Name)and x.id=='short_bar'for x in ast.walk(n.test)):return None
            return self.generic_visit(n)
        def visit_Name(self,n):
            if n.id=='knob_candidate':return ast.UnaryOp(op=ast.Not(),operand=ast.Name(id='vertical_bar',ctx=ast.Load()))
            return n
    restored=RemoveSmallHandleExtension().visit(Undo().visit(cloned))
    assert ast.dump(restored,include_attributes=False)==ast.dump(original,include_attributes=False)
    manifest=json.loads((reference.parent/'MANIFEST.json').read_text())
    assert hashlib.sha256(reference.read_bytes()).hexdigest()==manifest['tasks']['task_33_open_doorB1']['sha256']


@pytest.mark.parametrize('direction',[1.,-1.])
def test_brown_reference_dispatch_preserves_modern_closing(direction):
    functions=[n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='swing_door']
    calls=[];labels={};tools={'move_hand':lambda *args:True}
    def legacy(*args,**kwargs):calls.append(('validated',args,kwargs));return True
    def modern(*args,**kwargs):calls.append(('modern',args,kwargs));return True
    ns=dict(ARM_PRIMARY=0,_TOOLS=tools,_PERCEPTION_LABELS={'brown cabinet door handle':'white vertical cabinet door handle'},
        _validated_brown_bind=lambda namespace:None,_validated_brown__PERCEPTION_LABELS=labels,
        _validated_brown_swing_door=legacy,COMBO_MODERN_SWING=modern,COMBO_BROWN_BODY_ARC=False)
    exec(compile(ast.Module([functions[-1]],[]),'brown-reference-dispatch-test','exec'),ns)
    assert ns['swing_door']('brown cabinet door',65.,arm=1,direction=direction,observed=('panel','handle'),closing_view_recovery=True)is True
    assert calls[0][0]==('validated'if direction>0 else 'modern')
    assert calls[0][2]['observed']==('panel','handle')
    if direction>0:assert labels['brown cabinet door handle']=='white vertical cabinet door handle'


@pytest.mark.parametrize('embedded',[False,True])
def test_opened_blue_handle_reacquisition_uses_same_color_for_point_and_mask(embedded):
    import math
    import numpy as np
    prefix='_validated_green_' if embedded else ''
    functions=[n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name in (prefix+'reobserve_swing_door','combo_swing_handle_queries')]
    queries=[];panel={'points':np.ones((4,3))};points=np.tile([1.,2.,1.],(5,1))
    def point(image,query):queries.append(('point',query));return {query:(8,8)}
    def segment(image,query):queries.append(('mask',query));return [{'score':.8,'mask':np.ones((16,16),bool)}]
    ns=dict(np=np,math=math,_PERCEPTION_LABELS={},geometry_of=lambda name:panel,
        get_env_observation=lambda:(np.zeros((16,16,3)),None),have=lambda name:True,
        point_prompt_molmo=point,segment_sam3_text_prompt=segment,
        get_object_pose=lambda *args,**kwargs:([1.,2.,1.],[1,0,0,0],[.02,.02,.04],points,None),
        swing_handle_is_continuous=lambda *args:True,observed_swing_angle=lambda *args:0.,
        _log=lambda text:pytest.fail(text))
    if embedded:
        for name in ('geometry_of','have','swing_handle_is_continuous','observed_swing_angle','_log'):
            ns[prefix+name]=ns[name]
    exec(compile(ast.Module(functions,[]),'opened-blue-handle-alias-test','exec'),ns)
    result=ns[prefix+'reobserve_swing_door']('green cabinet door',{'opening_sign':1.},verify_point=True)
    assert result is not None and result[0]is panel
    assert queries==[('point','blue cabinet door handle'),('mask','blue cabinet door handle')]


def test_cabinet_view_tries_checked_heading_only_before_relocation():
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_blue_cabinet_view')
    requests=[];panel={'position':np.array([1.,1.,1.])};handle={'points':np.ones((4,3))}
    def geometry(name):return panel if name=='green cabinet door'else handle if requests else None
    def navigate(goal):requests.append(goal);return {'requested_goal_reached':True}
    ns=dict(np=np,math=math,geometry_of=geometry,handle_fits_panel=lambda *args:True,
        get_robot_position=lambda:([0.,0.,0.],None,0.),navigate_to_pose=navigate)
    exec(compile(ast.Module([function],[]),'cabinet-heading-only-test','exec'),ns)
    assert ns['combo_blue_cabinet_view']()is True
    assert len(requests)==1
    assert requests[0]==pytest.approx([0.,0.,math.pi/4])


def test_cabinet_candidate_matching_counter_is_rejected_before_projection():
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_open_cabinet_geometry')
    mask=np.zeros((8,8),bool);mask[2:6,2:6]=True
    ns=dict(np=np,get_env_observation=lambda:(np.zeros((8,8,3)),None),
        select_visible_mask=lambda *args,**kwargs:mask,
        segment_sam3_text_prompt=lambda *args:[{'score':.3,'mask':mask}],
        get_object_pose=lambda *args,**kwargs:pytest.fail('A counter is not the requested cabinet'))
    exec(compile(ast.Module([function],[]),'counter-cabinet-disagreement-test','exec'),ns)
    assert ns['combo_open_cabinet_geometry']()is None


@pytest.mark.parametrize('span,visible,expected',[
    ((.3,.3,.45),True,True),((.04,.03,.02),True,False),
    ((.62,.48,.072),True,False),((.3,.3,.45),False,False),
    ((1.5,.3,.45),True,False)])
def test_trash_can_requires_same_frame_semantics_and_vertical_container(span,visible,expected):
    import numpy as np
    from scripts.manual.build_public_combo_programs import SUPPORT
    fn=next(n for n in ast.parse(SUPPORT).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_trash_can_geometry')
    rgb=np.zeros((8,8,3),dtype=np.uint8);mask=np.ones((8,8),dtype=bool);projected=[]
    points=np.array([[x,y,z]for x in (0,span[0])for y in(0,span[1])for z in np.linspace(0,span[2],4)])
    def select(name,**kw):
        assert name=='trash can' and kw['verify_point'] and kw['rgb']is rgb
        return mask if visible else None
    def pose(name,**kw):
        assert name=='trash can' and kw['mask']is mask
        projected.append(True)
        return np.median(points,axis=0),[1,0,0,0],span,points,None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),select_visible_mask=select,get_object_pose=pose)
    exec(compile(ast.Module([fn],[]),'trash-container-identity-test','exec'),ns)
    assert (ns['combo_trash_can_geometry']()is not None)is expected
    assert bool(projected)is visible


@pytest.mark.parametrize('visible,reached,expected',[(True,False,True),(False,True,True),(False,False,False)])
def test_drink_room_entrance_search_retains_public_observation_fallback(visible,reached,expected):
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_enter_drink_room')
    entries=[];routes=[];moves=[]
    def enter(room,observe):entries.append((room,observe));return True
    def route(destination):routes.append(destination);return {'success':True,'goal_pose_world_xyyaw':[1,2,3]}
    def navigate(goal):moves.append(goal);return {'requested_goal_reached':reached}
    ns=dict(enter_room=enter,combo_query=lambda name:{}if visible else None,
        get_room_context=lambda:{'destinations_world_xyyaw':{'living_room':{'observation_1':[1,2,3]}}},
        get_room_navigation_route=route,navigate_to_pose=navigate,
        follow_room_route=lambda r:{'requested_goal_reached':False})
    exec(compile(ast.Module([function],[]),'drink-room-entry-test','exec'),ns)
    assert ns['combo_enter_drink_room']('living_room',['Fanta bottle','Red Bull can'])is expected
    assert entries==[('living_room',False)]
    assert len(moves)==(0 if visible else 1)
    assert routes==([]if visible else ['living_room.observation_1']*(1 if reached else 2))


@pytest.mark.parametrize('moves',[True,False])
def test_small_source_side_dock_checks_real_position_and_yaw(moves):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_small_source_side_dock')
    source={'position':np.array([.7,0.,.9])};pose=[0.,0.,0.];requests=[]
    def navigate(goal):
        requests.append(goal)
        if moves:pose[:]=goal
        return {'requested_goal_reached':moves}
    ns=dict(np=np,math=math,check_object_in_hand=lambda **kwargs:False,
        get_robot_position=lambda:([pose[0],pose[1],0.],None,pose[2]),
        navigate_to_pose=navigate,combo_query=lambda name:source)
    exec(compile(ast.Module([function],[]),'small-source-side-dock-test','exec'),ns)
    assert (ns['combo_small_source_side_dock']('chewing gum container',source)is source)is moves
    assert requests[0]==pytest.approx([.7-.55/math.sqrt(2),.55/math.sqrt(2),-math.pi/4])
    assert len(requests)==(1 if moves else 4)
    assert len({tuple(np.round(goal[:2],6))for goal in requests})==len(requests)


@pytest.mark.parametrize('actually_moves',[True,False])
def test_tabletop_can_working_pose_requires_measured_close_arrival(actually_moves):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_can_working_pose')
    source={'position':np.array([.82,0.,.44])};base=[0.];requests=[]
    def navigate(goal):
        requests.append(goal)
        if actually_moves:base[0]=goal[0]
        return {'requested_goal_reached':True}
    ns=dict(np=np,math=math,get_robot_position=lambda:([base[0],0.,0.],None,0.),
        navigate_to_pose=navigate,combo_query=lambda name:source,
        check_object_in_hand=lambda **kwargs:False,
        combo_low_can_approach=lambda *args:pytest.fail('Tabletop setup must not lower carriage'),
        combo_small_source_side_dock=lambda *args:None)
    exec(compile(ast.Module([function],[]),'tabletop-can-distance-test','exec'),ns)
    assert (ns['combo_can_working_pose']('Fanta bottle',source)is source)is actually_moves
    assert requests[0]==pytest.approx([.37,0.,0.])


def test_biscuit_search_approaches_visible_support_before_requerying_source():
    function=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    calls=[]
    def query(name):return {'name':name}if calls and calls[0]=='kitchen counter'else None
    def navigate(name,**kwargs):calls.append(name);return True
    ns=dict(combo_query=query,enter_room=lambda *args,**kwargs:True,navigate_to=navigate)
    exec(compile(ast.Module([function],[]),'biscuit-counter-view-test','exec'),ns)
    assert ns['combo_dock']('biscuit box','kitchen','kitchen counter',allow_current_view=True)is True
    assert calls==['kitchen counter','biscuit box']


@pytest.mark.parametrize('reached',[True,False])
def test_opening_redock_uses_observed_rotated_normal_and_reobserves(reached):
    import math
    import numpy as np
    functions=[n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='redock_current_opening_contact']
    scene=({}, {'points':np.tile([1.,2.,.8],(5,1))});requests=[];reads=[]
    def observe(*args):reads.append(args);return scene
    def navigate(goal):requests.append(goal);return {'requested_goal_reached':reached}
    ns=dict(np=np,math=math,COMBO_ORIGINAL_REDOCK_OPENING=lambda *args:None,
        check_object_in_hand=lambda **kwargs:False,reobserve_swing_door=observe,
        observed_swing_angle=lambda *args:math.pi/2,navigate_to_pose=navigate,_log=lambda text:None)
    exec(compile(ast.Module([functions[-1]],[]),'rotated-leaf-dock-test','exec'),ns)
    result=ns['redock_current_opening_contact']('green cabinet door',scene,{'forward':[1,0,0]},0)
    assert (result is scene)is reached
    assert requests[0]==pytest.approx([1.,1.4,math.pi/2])
    assert len(reads)==(2 if reached else 1)


@pytest.mark.parametrize('lost_contact',[False,True])
def test_combo27_partial_carry_return_measures_remaining_distance(lost_contact):
    import math
    import numpy as np
    functions=[n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='advance_carry_base']
    current=[0.];requests=[]
    def navigate(forward_m):
        requests.append(forward_m)
        if forward_m>.08:return {'success':False}
        current[0]+=forward_m
        return {'success':True}
    ns=dict(np=np,math=math,get_robot_position=lambda:([current[0],0,0],None,0),
        navigate_relative=navigate,check_object_in_hand=lambda **kwargs:not lost_contact)
    exec(compile(ast.Module([functions[-1]],[]),'partial-carry-return-test','exec'),ns)
    assert ns['advance_carry_base'](.15,0)is not lost_contact
    if not lost_contact:
        assert current[0]==pytest.approx(.15)
        assert requests==pytest.approx([.15,.075,.075])
    else:assert current[0]==0.


def test_combo27_can_alias_preserves_identity_and_rejects_furniture_cloud():
    import numpy as np
    functions=[n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='geometry_of']
    calls=[]
    def geometry(prompt):
        calls.append(prompt)
        points=np.array([[0.,0.,0.],[.8,.2,.1]])if prompt=='redbull can'else np.array([[0.,0.,0.],[.04,.04,.12]])
        return {'name':prompt,'points':points}
    ns=dict(np=np,COMBO27_ORIGINAL_GEOMETRY=geometry,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([functions[-1]],[]),'can-alias-test','exec'),ns)
    result=ns['geometry_of']('Red Bull can')
    assert calls==['redbull can','energy drink can']
    assert result['name']=='Red Bull can'
    assert ns['_PERCEPTION_LABELS']['Red Bull can']=='energy drink can'


@pytest.mark.parametrize('family,label,expected',[
    ('swing_open','brown cabinet door',68.),('swing_open','green cabinet door',68.),
    ('swing_open','microwave door',68.),('swing_close','brown cabinet door',90.)])
def test_combo_door_command_uses_usable_opening_without_changing_closing(family,label,expected):
    functions=[n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_degrees']
    namespace={'COMBO_ORIGINAL_DEGREES':lambda *args:90.}
    exec(compile(ast.Module([functions[-1]],[]),'door-command-target-test','exec'),namespace)
    assert namespace['_degrees']((family,label),'unchanged')==expected


@pytest.mark.parametrize('candidate_z,accepted',[(.8,True),(.2,False)])
def test_drawer_reobservation_search_preserves_physical_continuity(candidate_z,accepted):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_reobserve_pull_handle')
    origin=np.array([1.,0.,.8]);direction=np.array([-1.,0.,0.])
    wrong={'points':np.tile([.9,0.,.2],(5,1))}
    points=np.tile([.97,0.,candidate_z],(5,1))
    ns=dict(np=np,reobserve_pull_handle=lambda name:wrong,
        get_env_observation=lambda:(np.zeros((8,8,3)),None),
        segment_sam3_text_prompt=lambda *args:[{'score':.3,'mask':np.ones((8,8),bool)}],
        get_object_pose=lambda *args,**kwargs:(points.mean(axis=0),[1,0,0,0],[.1,.02,.02],points,None))
    exec(compile(ast.Module([function],[]),'drawer-continuity-candidates-test','exec'),ns)
    assert (ns['combo_reobserve_pull_handle']('drawer handle',origin,direction,.2,.03)is not None)is accepted


@pytest.mark.parametrize('height,accepted',[(.02,False),(.40,True),(2.,False)])
def test_open_cabinet_requires_relational_point_and_volumetric_public_cloud(height,accepted):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_open_cabinet_geometry')
    requests=[]
    points=np.array([[x,y,z]for x in (0,.4)for y in (0,.3)for z in (0,height)]*2)
    def select(name,**kwargs):
        requests.append((name,kwargs));mask=np.zeros((8,8),bool);mask[2:6,2:6]=True;return mask
    ns=dict(np=np,get_env_observation=lambda:(np.zeros((8,8,3)),None),
        select_visible_mask=select,_PERCEPTION_LABELS={},
        segment_sam3_text_prompt=lambda *args:[],
        get_object_pose=lambda *args,**kwargs:(points.mean(axis=0),[1,0,0,0],[.4,.3,height],points,None))
    exec(compile(ast.Module([function],[]),'relational-cabinet-test','exec'),ns)
    assert (ns['combo_open_cabinet_geometry']()is not None)is accepted
    assert requests[0][0]=='open cabinet next to microwave'
    assert requests[0][1]['verify_point']is True


def test_microwave_leaf_uses_wide_window_instead_of_high_score_control_panel():
    import numpy as np
    from scipy.ndimage import binary_dilation
    function=next(n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_microwave_window_frame')
    control=np.zeros((80,100),bool);control[10:65,70:90]=True
    window=np.zeros_like(control);window[20:50,10:65]=True
    projected=[]
    points=np.array([[.3,-.2,.8],[.3,.2,.8],[.3,-.2,1.1],[.3,.2,1.1]]*4)
    def project(name,return_bbox_extent,mask):
        projected.append(mask)
        return points.mean(axis=0),[1,0,0,0],[0,.4,.3],points,None
    ns=dict(np=np,binary_dilation=binary_dilation,
        get_env_observation=lambda:(np.zeros((80,100,3),np.uint8),None),
        segment_sam3_text_prompt=lambda *args:[{'mask':control,'score':.9},{'mask':window,'score':.3}],
        observe_microwave_handle=lambda panel:None,
        get_object_pose=project)
    exec(compile(ast.Module([function],[]),'microwave-leaf-test','exec'),ns)
    result=ns['combo_microwave_window_frame']()
    assert result is not None
    assert len(projected)==1
    assert np.array_equal(projected[0],binary_dilation(window,iterations=2))
    assert not np.any(projected[0]&control)


@pytest.mark.parametrize('task', sorted(MANIFEST['tasks']))
def test_combo_program_cannot_import_legacy_oracle_or_task_state(task):
    row=MANIFEST['tasks'][task];code=compile_program(task,SOURCE)
    assert hashlib.sha256(code.encode()).hexdigest()==row['sha256']
    for node in ast.walk(ast.parse(code)):
        modules=([x.name for x in node.names]if isinstance(node,ast.Import)
                 else[node.module]if isinstance(node,ast.ImportFrom)else[])
        assert all(m.split('.')[0]in{'math','numpy','scipy'}for m in modules)
        if isinstance(node,ast.Call)and isinstance(node.func,ast.Name):
            assert node.func.id not in{'open','eval','exec','compile','__import__','getattr','setattr','vars'}
    assert 'omni.usd'not in code and 'oracle.install'not in code


def test_combo_snapshot_is_complete_and_independent_of_legacy_modules(tmp_path):
    freeze_manual_source(SOURCE,tmp_path/'snapshot')
    assert set(MANIFEST['tasks'])=={f'combo_{i}'for i in range(25,35)}
    assert MANIFEST['policy_seconds']==600
    for task in MANIFEST['tasks']:
        assert compile_program(task,tmp_path/'snapshot')==compile_program(task,SOURCE)
    assert not(tmp_path/'snapshot/oracle.py').exists()


@pytest.mark.parametrize('span,accepted',[(.06,True),(.65,False),(.001,False)])
def test_snack_query_rejects_drawer_sized_cloud(span,accepted):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef) and n.name=='combo_query')
    prompts=[]
    def geometry(prompt):
        prompts.append(prompt)
        return {'points':np.array([[0.,0.,0.],[span,span/2,span/2]])}
    namespace={'np':np,'geometry_of':geometry,'_PERCEPTION_LABELS':{}}
    exec(compile(ast.Module([function],[]),'snack-query-test','exec'),namespace)
    observed=namespace['combo_query']('snack container')
    # A tiny two-pixel fragment is rejected on every axis, not just one.
    assert (observed is not None)is accepted
    assert prompts[0]=='small cylindrical snack can'


@pytest.mark.parametrize('failed_pick_has_contact',[False,True])
def test_drink_collection_uses_visible_item_first_and_preserves_failed_contact(failed_pick_has_contact):
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef) and n.name=='combo_dispose_observed_drinks')
    current=['dining_room'];events=[];memory={}
    locations={'Red Bull can':'living_room','Fanta bottle':'bedroom'}
    def enter(room,**kwargs):current[0]=room;events.append(('enter',room));return True
    def query(name):return {'name':name}if locations.get(name)==current[0]else None
    def navigate(name,**kwargs):return kwargs['geometry_query'](name)is not None
    def pick(name,room,support,already_docked=False):
        assert already_docked
        events.append(('pick',name,room))
        return None if failed_pick_has_contact else {'arm':0,'name':name}
    def deliver(held,*args):
        events.append(('deliver',held['name']));current[0]='dining_room';return True
    namespace=dict(get_room_context=lambda:{'current_room':current[0]},combo_enter_drink_room=lambda room,names:enter(room),
        combo_query=query,navigate_to=navigate,combo_pick=pick,combo_deliver=deliver,
        combo_stage=lambda name,action:action(),COMBO_FOUND_SOURCE_ROOMS=memory,
        check_object_in_hand=lambda **kwargs:failed_pick_has_contact,home=lambda arm:True)
    exec(compile(ast.Module([function],[]),'public-drink-order-test','exec'),namespace)
    assert namespace['combo_dispose_observed_drinks']()is (not failed_pick_has_contact)
    assert events[:2]==[('enter','living_room'),('pick','Red Bull can','living_room')]
    if failed_pick_has_contact:
        assert len(events)==2 and memory=={}
    else:
        assert events[2:]==[('deliver','Red Bull can'),('enter','bedroom'),
            ('pick','Fanta bottle','bedroom'),('deliver','Fanta bottle')]
        assert memory==locations


@pytest.mark.parametrize('other_loaded',[False,True])
@pytest.mark.parametrize('actual_arrival',[False,True])
def test_floor_can_setup_uses_actual_public_pose_and_never_moves_loaded_carriage(other_loaded,actual_arrival):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_low_can_approach')
    source={'position':np.array([.8,0,.1])};observed=dict(source)
    pose=[np.array([0.,0.,.23]),math.pi/2];lifts=[];goals=[]
    def navigate(goal):
        goals.append(goal)
        if actual_arrival:pose[:]=[np.array([.3,0,.23]),0.]
        return {'requested_goal_reached':False}  # Alternative-goal result.
    ns=dict(np=np,math=math,check_object_in_hand=lambda **kw:other_loaded,
        move_lift=lambda v:lifts.append(v)or True,get_robot_position=lambda:(pose[0],None,pose[1]),
        navigate_to_pose=navigate,combo_query=lambda name:observed)
    exec(compile(ast.Module([function],[]),'floor-can-approach-test','exec'),ns)
    result=ns['combo_low_can_approach']('Fanta bottle',source)
    assert (result is observed)is (actual_arrival and not other_loaded)
    assert lifts==([]if other_loaded else[0.])
    assert len(goals)==(0 if other_loaded else 1)
    if goals:assert np.allclose(goals[0],[.35,0,0])


def test_tabletop_can_does_not_inherit_floor_setup():
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_low_can_approach')
    source={'position':np.array([.8,0,.9])}
    ns={'np':np};exec(compile(ast.Module([function],[]),'tabletop-can-setup-test','exec'),ns)
    assert ns['combo_low_can_approach']('Fanta bottle',source)is source


@pytest.mark.parametrize('retained_after_raise',[True,False])
def test_floor_pickup_restores_transport_height_only_with_verified_retention(retained_after_raise):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_pick')
    source={'position':np.array([.5,0,.1]),'points':np.ones((12,3))}
    held={'arm':1,'lift_done':True};raises=[]
    ns=dict(np=np,combo_query=lambda name:source,get_room_context=lambda:{'current_room':'living_room'},
        combo_dock=lambda *a,**kw:True,combo_can_working_pose=lambda *args:source,
        _open_top_grasp=lambda *a,**kw:held,
        check_object_in_hand=lambda **kw:True if not raises else retained_after_raise,
        get_current_joint_positions=lambda:[0,0,0,.1],move_lift=lambda v:raises.append(v)or True)
    exec(compile(ast.Module([function],[]),'floor-pickup-carry-height-test','exec'),ns)
    result=ns['combo_pick']('Fanta bottle','living_room')
    assert (result is held)is retained_after_raise
    assert raises==[.34]


def test_public_door_front_rejects_roof_and_side_without_inventing_points():
    import numpy as np
    tree=ast.parse(compile_program('combo_26',SOURCE))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='combo_vertical_door_front')
    namespace={'np':np}
    exec(compile(ast.Module([function],[]),'public-front-test','exec'),namespace)
    y,z=np.meshgrid(np.linspace(-.15,.15,24),np.linspace(.6,.9,24))
    front=np.column_stack([np.ones(y.size),y.ravel(),z.ravel()])
    x,roof_y=np.meshgrid(np.linspace(1,1.2,32),np.linspace(-.15,.15,32))
    roof=np.column_stack([x.ravel(),roof_y.ravel(),np.full(x.size,.9)])
    x,side_z=np.meshgrid(np.linspace(1,1.2,24),np.linspace(.6,.9,24))
    side=np.column_stack([x.ravel(),np.full(x.size,.15),side_z.ravel()])
    cloud=np.concatenate([front,roof,side]);panel={'points':cloud,'position':np.median(cloud,axis=0)}
    handle={'points':np.array([[.98,-.1,.73],[.98,-.1,.77]])}
    selected=namespace['combo_vertical_door_front'](panel,handle,[.4,0])
    assert np.ptp(selected['points'][:,0])<.017
    assert np.ptp(selected['points'][:,1])>.25 and np.ptp(selected['points'][:,2])>.25
    # Every retained point was actually observed; no box/model geometry is added.
    observed={tuple(p)for p in cloud}
    assert all(tuple(p)in observed for p in selected['points'])
    distant={'points':np.array([[10.,10.,10.],[10.,10.,10.1]])}
    assert namespace['combo_vertical_door_front'](panel,distant,[.4,0])is panel


@pytest.mark.parametrize('task,function_name', [('combo_25','combo_tabletop_place'),('combo_27','combo27_place')])
@pytest.mark.parametrize('home_reached',[True,False])
@pytest.mark.parametrize('source_name',['small object','Red Bull can'])
def test_tabletop_fallback_arm_is_retracted_before_continuing(task,function_name,home_reached,source_name):
    """A successful fallback grasp must not leave its arm over the first bin."""
    import math
    import numpy as np
    tree=ast.parse(compile_program(task,SOURCE))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==function_name)
    geometry={'position':np.array([.5,.2,.8]),'points':np.ones((4,3))}
    actual={'arm':1,'lift_done':True,'source_geometry':geometry}
    events=[]
    def grasp(name,arm,**kwargs):
        assert arm==0  # Destination-side preference differs from the acquired hand.
        return actual
    def place(held,*args,**kwargs):
        events.append(('place',held['arm']));return True
    def home(arm):
        events.append(('home',arm));return home_reached
    namespace=dict(np=np,math=math,geometry_of=lambda name:geometry,
        combo_query=lambda name:geometry,combo_grasp_geometry=lambda name:geometry,
        get_robot_position=lambda:([0,0,0],None,0),
        navigate_to=lambda *args,**kwargs:task=='combo_27' or pytest.fail(
            'A visible nearby tabletop source should not require another docking goal'),
        _open_top_grasp=grasp,
        save_current_observation=lambda name:None,place_held=place,home=home)
    exec(compile(ast.Module([function],[]),'fallback-arm-test','exec'),namespace)
    assert namespace[function_name](source_name,'receiving tray')is home_reached
    assert events==[('place',1),('home',1)]


@pytest.mark.parametrize('angle',[0.,.8])
@pytest.mark.parametrize('offset,height,expected',[(0.,.04,True),(.27,.04,False),(0.,.25,False)])
def test_public_surface_check_rejects_drops_outside_plate_or_above_it(angle,offset,height,expected):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_observed_on_surface')
    theta=np.linspace(0,2*np.pi,100)
    rotation=np.array([[np.cos(angle),-np.sin(angle)],[np.sin(angle),np.cos(angle)]])
    plate=np.column_stack([.20*np.cos(theta),.15*np.sin(theta)])@rotation.T
    item=np.column_stack([offset+.025*np.cos(theta),.025*np.sin(theta)])@rotation.T
    clouds={'plate':{'points':np.column_stack([plate,np.full(100,.8)])},
        'apple':{'points':np.column_stack([item,np.full(100,.8+height)])}}
    namespace={'np':np,'combo_query':clouds.get}
    exec(compile(ast.Module([function],[]),'public-placement-test','exec'),namespace)
    assert namespace['combo_observed_on_surface']('apple','plate')is expected


def test_partial_fruit_cloud_fit_bounds_contact_adjustment_and_rejects_plane():
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_grasp_geometry')
    theta,phi=np.meshgrid(np.linspace(.1,1.,12),np.linspace(0,2*np.pi,20))
    center=np.array([1.,-2.,.76]);radius=.04
    points=center+radius*np.column_stack([(np.sin(theta)*np.cos(phi)).ravel(),
        (np.sin(theta)*np.sin(phi)).ravel(),np.cos(theta).ravel()])
    geometry={'position':np.median(points,axis=0),'points':points}
    namespace={'np':np,'math':math,'combo_query':lambda name:geometry}
    exec(compile(ast.Module([function],[]),'public-fruit-test','exec'),namespace)
    adjusted=namespace['combo_grasp_geometry']('apple')
    assert np.linalg.norm(adjusted['position'][:2]-center[:2])<1e-8
    assert 0<geometry['position'][2]-adjusted['position'][2]<=.0100001
    assert adjusted['points']is points  # No unseen sphere points enter collision/placement geometry.
    assert namespace['combo_grasp_geometry']('other object')is geometry
    plane=points.copy();plane[:,2]=.8
    geometry={'position':np.median(plane,axis=0),'points':plane}
    assert namespace['combo_grasp_geometry']('apple')is geometry


@pytest.mark.parametrize('mode,expected,calls_expected',[
    ('progress',True,2),('stalled',False,2),('blocked',False,1),('lost_contact',False,0)])
def test_drawer_pull_uses_bounded_existing_base_residual_feedback(mode,expected,calls_expected):
    import math
    import numpy as np
    tree=ast.parse(compile_program('combo_32',SOURCE))
    pull=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='pull_open')
    calls=[n for n in ast.walk(pull)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)
        and n.func.id=='_continue_pull_with_base']
    assert len(calls)==2
    corrections=[next(kw.value.value for kw in call.keywords if kw.arg=='max_corrections')for call in calls]
    assert corrections==[2,2]
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='_continue_pull_with_base')
    actual=np.zeros(3);moves=[]
    def navigate(**kw):
        moves.append(kw)
        if mode=='blocked':return {'success':False}
        if not(mode=='stalled'and len(moves)>1):actual[:2]+=.6*np.array([kw['forward_m'],kw['lateral_m']])
        return {'success':True}
    ns=dict(np=np,math=math,have=lambda name:True,check_object_in_hand=lambda **kw:mode!='lost_contact',
        get_current_eef_pose=lambda **kw:(actual.copy(),[0,0,0,1]),
        get_robot_position=lambda:([0,0,0],None,0.),navigate_relative=navigate)
    exec(compile(ast.Module([fn],[]),'drawer-bounded-base-residual-test','exec'),ns)
    result=ns['_continue_pull_with_base'](np.array([.04,0,0]),0,max_corrections=corrections[0])
    assert result is expected and len(moves)==calls_expected
    if expected:assert np.linalg.norm(actual-[.04,0,0])<=.015


def test_fanta_desk_delivery_preserves_arrival_wrist_and_original_grasp_frame():
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_deliver')
    original=(np.zeros(3),np.array([1.,0,0,0]));current_q=np.array([0.,0.,1.,0.])
    source={'name':'Fanta bottle','points':np.zeros((4,3))}
    held={'arm':0,'source_geometry':source,'grasp':original};calls=[]
    def place(payload,geometry,points,**options):
        assert payload['grasp']is original and geometry is source
        assert np.array_equal(payload['placement_quaternion_wxyz'],current_q[[3,0,1,2]])
        assert payload['fixed_grasp_transport']and options['strict_orientation']
        calls.append(True);return True
    ns=dict(combo_compact_carry=lambda held:True,combo_dock=lambda *a,**kw:True,
        check_object_in_hand=lambda **kw:True,combo_query=lambda name:{'points':np.ones((4,3))},
        get_current_eef_pose=lambda **kw:(np.zeros(3),current_q),to_wxyz=lambda q:q[[3,0,1,2]],
        place_held=place,home=lambda arm:True)
    exec(compile(ast.Module([fn],[]),'arrival-wrist-placement-test','exec'),ns)
    assert ns['combo_deliver'](held,'desk','bedroom','desk')is True
    assert calls==[True]


def test_delivery_wrist_can_rotate_without_reinterpreting_original_grasp_cloud():
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    function=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='place_held')
    desired=np.array([math.sqrt(.5),0,0,math.sqrt(.5)])
    source={'name':'small object','points':np.array([[.01,-.01,-.01],[.03,-.01,-.01],
        [.01,.01,.01],[.03,.01,.01]])}
    target=np.array([[.45,-.05,.8],[.55,-.05,.8],[.45,.05,.8],[.55,.05,.8]])
    held={'arm':0,'grasp':(np.zeros(3),np.array([1.,0,0,0])),
        'placement_quaternion_wxyz':desired}
    attempts=[]
    def motion(pose,**kwargs):
        attempts.append(pose);return False
    namespace=dict(np=np,math=math,Rotation=Rotation,STRICT_PLACE_ORIENTATION=True,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        normalize_xy=lambda v:np.r_[np.asarray(v)[:2]/np.linalg.norm(v[:2]),0.],
        get_robot_position=lambda:([0,0,0],None,0),
        get_current_eef_pose=lambda **kw:(np.array([.5,-.02,.88]),desired[[1,2,3,0]]),
        have=lambda name:name=='move_hand',move_hand=motion)
    exec(compile(ast.Module([function],[]),'transport-wrist-test','exec'),namespace)
    assert namespace['place_held'](held,source,target)is False
    assert len(attempts)==1
    position,quaternion=attempts[0]
    assert np.allclose(position[:2],[.5,-.02])
    assert np.allclose(quaternion,desired[[1,2,3,0]])


def test_small_cabinet_handle_mask_rejects_panel_and_image_boundary_strips():
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_geometry_with_handle')
    rgb=np.zeros((30,40,3),dtype=np.uint8)
    handle=np.zeros((30,40),dtype=bool);handle[10:20,15:18]=True
    panel=np.zeros_like(handle);panel[5:25,5:35]=True
    edge=np.zeros_like(handle);edge[5:25,:2]=True
    points=np.array([[1.,0,.7],[1.,0,.71],[1.,0,.72],[1.,0,.73]])
    projected=[]
    def pose(name,**kwargs):
        projected.append(kwargs['mask'])
        return np.median(points,axis=0),[1,0,0,0],np.ptp(points,axis=0),points,None
    namespace=dict(np=np,get_env_observation=lambda:(rgb,None),
        segment_sam3_text_prompt=lambda *args:[dict(mask=panel,score=.99),
            dict(mask=edge,score=.98),dict(mask=handle,score=.7)],
        get_object_pose=pose,_PERCEPTION_LABELS={},
        COMBO_ORIGINAL_GEOMETRY=lambda *args,**kwargs:None)
    exec(compile(ast.Module([function],[]),'public-handle-test','exec'),namespace)
    result=namespace['combo_geometry_with_handle']('brown cabinet door handle')
    assert len(projected)==1 and np.array_equal(projected[0],handle)
    assert np.array_equal(result['points'],points)


@pytest.mark.parametrize('observed_rise,expected',[(0.,False),(.08,True)])
def test_banana_contact_requires_clearance_and_rejects_visible_stationary_source(observed_rise,expected):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    original={'position':np.array([.5,0,.8]),'points':np.full((4,3),.8)}
    elevated={**original,'points':original['points']+np.array([0,0,observed_rise])}
    observations=iter([original,elevated]);moves=[];placements=[]
    def move(pose,**kwargs):moves.append(pose);return True
    def place(held,*args,**kwargs):
        assert held['source_geometry']is elevated
        assert np.allclose(held['grasp'][0],[.5,0,.9])
        assert np.allclose(held['grasp'][1],[1,0,0,0])
        placements.append(True);return True
    namespace=dict(np=np,math=math,get_robot_position=lambda:([0,0,0],None,0),
        navigate_to=lambda *a,**kw:True,geometry_of=lambda name:next(observations),
        _open_top_grasp=lambda *a,**kw:{'arm':1,'lift_done':True,'source_geometry':original},
        get_current_eef_pose=lambda **kw:([.5,0,.9],[0,0,0,1]),move_hand=move,
        check_object_in_hand=lambda **kw:True,_log=lambda text:None,
        save_current_observation=lambda name:None,place_held=place,home=lambda arm:True,
        combo27_shape_complete=lambda *a:True)
    exec(compile(ast.Module([function],[]),'banana-clearance-test','exec'),namespace)
    assert namespace['combo27_place']('banana','receiving tray',destination=original)is expected
    assert np.allclose(moves[0][0],[.5,0,.96])
    assert bool(placements)is expected


@pytest.mark.parametrize('offset,angle,require_centre,expected',[
    (0.,0.,True,True),(.06,0.,True,False),(0.,.7,True,True),(.06,.7,True,False),
    (.06,0.,False,True),(.06,.7,False,True),(.22,.7,False,False)])
def test_banana_bin_check_uses_full_observed_footprint_and_container_axes(offset,angle,require_centre,expected):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_bin_centred')
    x,y=np.meshgrid(np.linspace(-.15,.15,21),np.linspace(-.12,.12,21))
    box=np.column_stack([x.ravel(),y.ravel()])
    t=np.linspace(0,2*np.pi,100);banana=np.column_stack([offset+.075*np.cos(t),.025*np.sin(t)])
    rotation=np.array([[np.cos(angle),-np.sin(angle)],[np.sin(angle),np.cos(angle)]])
    box=box@rotation.T;banana=banana@rotation.T
    ns={'np':np};exec(compile(ast.Module([function],[]),'public-bin-centre-test','exec'),ns)
    item={'points':np.column_stack([banana,np.full(len(banana),.9)])}
    container={'points':np.column_stack([box,np.full(len(box),.88)])}
    assert ns['combo27_bin_centred'](item,container,require_centre=require_centre)is expected


def test_asymmetric_banana_pixel_density_does_not_bias_landing_footprint():
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_bin_release_target')
    x=np.r_[np.full(5,-.08),np.full(90,.04),np.full(5,.08)]
    cloud=np.column_stack([x,np.linspace(-.02,.02,100),np.full(100,.9)])
    ns=dict(np=np,receiving_floor=lambda *a,**kw:(np.array([.5,0,.88]),.88))
    exec(compile(ast.Module([function],[]),'banana-footprint-target-test','exec'),ns)
    centre,floor=ns['combo27_bin_release_target']({'points':cloud},{})
    # Apply the unchanged placement helper's median-alignment transform.
    landed=cloud[:,:2]-np.median(cloud[:,:2],axis=0)+centre[:2]
    landed_centre=np.mean(np.percentile(landed,[2,98],axis=0),axis=0)
    assert np.allclose(landed_centre,[.5,0])and floor==.88


def test_apple_landing_aligns_public_sphere_centre_instead_of_visible_cap_median():
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_apple_landing_target')
    points=np.array([[-.02,0,.9],[-.02,0,.91],[-.02,.01,.9],[.03,.01,.9]])
    inferred_centre=np.array([0.,0.,.87]);destination_centre=np.array([.5,.2,.8])
    ns=dict(np=np,receiving_floor=lambda *a,**kw:(destination_centre,.8))
    exec(compile(ast.Module([function],[]),'apple-landing-centre-test','exec'),ns)
    target=ns['combo_apple_landing_target']({'position':inferred_centre,'points':points},{})
    predicted_centre=inferred_centre[:2]+target[:2]-np.median(points[:,:2],axis=0)
    assert np.allclose(predicted_centre,destination_centre[:2])
    assert np.array_equal(destination_centre,[.5,.2,.8])


@pytest.mark.parametrize('orange_score,confident_orange',[(.6,True),(.158203125,True),(.1,True),(.099,False)])
def test_fanta_selection_rejects_confident_wrong_colour_and_weak_orange(orange_score,confident_orange):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_fanta_geometry')
    rgb=np.zeros((20,30,3),dtype=np.uint8)
    orange=np.zeros((20,30),dtype=bool);orange[5:10,5:10]=True;rgb[orange]=[220,110,20]
    blue=np.zeros_like(orange);blue[5:10,20:25]=True;rgb[blue]=[20,40,220]
    detections=[dict(mask=blue,score=.95),dict(mask=orange,score=orange_score)]
    projected=[]
    def project(name,**kwargs):
        projected.append(kwargs['mask']);return [1,2,3],[1,0,0,0],[.04,.04,.1],np.array([[1,2,3],[1.04,2,3],[1,2.04,3],[1.04,2.04,3.1],[1.02,2.02,3.08]]),None
    # The real close view gave the brand prompt0.064 but the visual soda-can
    # description0.426. Keep the colour gate even when that alias is needed.
    namespace=dict(np=np,get_env_observation=lambda:(rgb,None),
        segment_sam3_text_prompt=lambda rgb,prompt:detections if prompt=='orange soda can'else detections[:1],
        get_object_pose=project,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([function],[]),'public-fanta-test','exec'),namespace)
    result=namespace['combo_fanta_geometry']()
    assert (result is not None)is confident_orange
    assert bool(projected)is confident_orange
    if projected:assert np.array_equal(projected[0],orange)


@pytest.mark.parametrize('other_hand_holds_object',[True,False])
@pytest.mark.parametrize('family',['swing_open','swing_close'])
@pytest.mark.parametrize('reference_open',[True,False])
def test_microwave_opening_preserves_high_view_closing_keeps_original_lower_view(other_hand_holds_object,family,reference_open):
    function=next(n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_fixture')
    events=[]
    def home(arm):events.append(('home',arm));return True
    def lift(height):events.append(('lift',height));return True
    def dock(name,*args,**kwargs):events.append(('dock',name));return True
    namespace=dict(COMBO_FIXTURE_VIEWS={},COMBO_ALLOW_LIFT_STAGING=False,
        COMBO_MICROWAVE_REFERENCE_OPEN=reference_open,
        enter_room=lambda *a,**kw:True,home=home,move_lift=lift,
        check_object_in_hand=lambda **kw:other_hand_holds_object,
        geometry_of=lambda name:None,combo_query=lambda name:None,combo_dock=dock,
        TASKS={'open_micro':(family,None,None,0,None)},
        run_component=lambda *args:False,open_gripper=lambda **kw:None,
        save_current_observation=lambda name:None)
    exec(compile(ast.Module([function],[]),'microwave-view-test','exec'),namespace)
    assert namespace['combo_fixture']('open_micro','microwave door','kitchen')is False
    if other_hand_holds_object:assert all(event[0]!='lift'for event in events)
    elif family=='swing_open':
        assert events[:3]==[('home',0),('home',1),('lift',.45)]
        assert (('dock','microwave')in events)is (not reference_open)
    else:assert events[:5]==[('home',0),('home',1),('lift',.34),('dock','microwave'),('lift',.24)]


@pytest.mark.parametrize('offset,visible,reuse',[(.03,True,True),(.5,True,False),(.03,False,False)])
def test_closing_reuses_only_matching_measured_view_with_visible_drawer(offset,visible,reuse):
    import math
    import numpy as np
    function=[n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='navigate_to'][-1]
    label='drawer on the dining table';calls=[]
    def original(*args,**kwargs):calls.append(args);return False
    namespace=dict(np=np,math=math,COMBO_CLOSING_FIXTURE=label,
        COMBO_FIXTURE_VIEWS={label:[1.,2.,.4]},COMBO_ORIGINAL_NAVIGATE_TO=original,
        get_robot_position=lambda:([1.+offset,2.,.23],None,.4),
        geometry_of=lambda name:{}if visible else None,_log=lambda text:None)
    exec(compile(ast.Module([function],[]),'closing-view-test','exec'),namespace)
    assert namespace['navigate_to'](label)is reuse
    assert bool(calls)is not reuse


@pytest.mark.parametrize('tcp,contact,expected',[
    ([.5,0,.86],True,True),([.8,0,.86],True,False),
    ([.5,0,.7],True,False),([.5,0,1.1],True,False),([.5,0,.86],False,False)])
def test_release_recovery_requires_held_shape_inside_observed_bin(tcp,contact,expected):
    import numpy as np
    from scipy.spatial.transform import Rotation
    function=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_release_inside_bin')
    target=np.array([[x,y,z]for x in(.4,.6)for y in(-.1,.1)for z in(.8,.9)])
    source={'points':np.array([[x,y,0.]for x in(-.03,.03)for y in(-.01,.01)])}
    held={'arm':1,'grasp':(np.zeros(3),np.array([1.,0,0,0]))};opened=[];moves=[]
    def release(**kwargs):opened.append(kwargs['arm'])
    def move(pose,**kwargs):moves.append(pose);return True
    namespace=dict(np=np,Rotation=Rotation,to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        get_current_eef_pose=lambda **kw:(tcp,[0,0,0,1]),
        check_object_in_hand=lambda **kw:contact,receiving_floor=lambda *a,**kw:([.5,0],.8),
        open_gripper=release,move_hand=move)
    exec(compile(ast.Module([function],[]),'inside-bin-release-test','exec'),namespace)
    assert namespace['combo27_release_inside_bin'](held,source,{'points':target})is expected
    assert bool(opened)is expected
    if expected:assert opened==[1]and np.allclose(moves[0][0],[.5,0,.94])


@pytest.mark.parametrize('visible',[True,False])
def test_missing_source_is_searched_before_approaching_unverified_support(visible):
    function=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    requests=[]
    def navigate(name,**kwargs):requests.append(kwargs);return True
    namespace=dict(combo_query=lambda name:{}if visible else None,
        enter_room=lambda *a,**kw:True,navigate_to=navigate)
    exec(compile(ast.Module([function],[]),'source-search-test','exec'),namespace)
    assert namespace['combo_dock']('cola can','dining_room','dining table',allow_current_view=True)is True
    assert requests[0]['surface_name']==('dining table'if visible else None)


@pytest.mark.parametrize('protected,expected_arms',[(0,[1]),(None,[1,0])])
def test_push_fallback_never_opens_or_stages_cargo_arm(protected,expected_arms):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='push_closed')
    opened=[];staged=[];homed=[]
    def opening(**kwargs):opened.append(kwargs['arm'])
    def motion(*args,**kwargs):staged.append((kwargs['arm'],kwargs['allow_lift']));return False
    def home(arm):homed.append(arm);return True
    namespace=dict(np=np,ARM_PRIMARY=0,get_robot_position=lambda:([0,0,0],None,0),
        combo_drawer_push_contact=lambda *args:None,
        front_grasp_point=lambda *args:np.array([.5,0,.8]),
        normalize_xy=lambda v:np.array([1.,0,0]),horizontal_wxyz=lambda v:[1,0,0,0],
        to_xyzw=lambda q:[0,0,0,1],open_gripper=opening,home=home,
        have=lambda name:name=='move_hand',move_hand=motion,
        _stage_door_pregrasp=lambda *args,**kwargs:(False,False))
    exec(compile(ast.Module([function],[]),'protected-push-test','exec'),namespace)
    assert namespace['push_closed']('drawer',.3,arm=1,
        observed={'points':np.ones((4,3))},protected_arm=protected)is False
    assert opened==homed==expected_arms
    assert staged==[(arm,protected is None)for arm in expected_arms]


@pytest.mark.parametrize('compatible',[True,False])
def test_drawer_push_uses_only_matching_public_handle_and_pull_wrist(compatible):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_push_contact')
    handle={'points':np.array([[.5,.09,.79],[.5,.11,.81]])};rotations=[]
    def rotate(q,axis,angle):rotations.append((axis,angle));return [0,1,0,0]
    ns=dict(np=np,math=math,geometry_of=lambda name:handle,
        handle_fits_panel=lambda panel,observed:compatible,
        observed_drawer_pull_direction=lambda *args:np.array([-1.,0.,0.]),
        horizontal_wxyz=lambda direction:[1,0,0,0],rotate_wxyz=rotate)
    exec(compile(ast.Module([function],[]),'drawer-push-contact-test','exec'),ns)
    result=ns['combo_drawer_push_contact']('drawer',{},[0,0])
    if compatible:
        assert np.allclose(result[0],[.5,.1,.8]) and np.allclose(result[1],[1,0,0])
        assert np.allclose(rotations[0][0],[1,0,0]) and rotations[0][1]==math.pi/2
    else:assert result is None and not rotations


def test_apple_grasp_prioritizes_vertical_without_changing_other_objects():
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_grasp_wrists')
    vertical=[1,0,0,0];tilts=[[.9,.1,0,0],[.9,-.1,0,0]]
    ns={'cup_top_tilts':lambda *args:tilts}
    exec(compile(ast.Module([function],[]),'apple-approach-test','exec'),ns)
    assert ns['combo_grasp_wrists']('apple',vertical,[1,0])==[vertical]+tilts
    assert ns['combo_grasp_wrists']('cup',vertical,[1,0])is tilts


def test_blue_handle_mask_selection_rejects_higher_scoring_neighbour():
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_blue_handle_candidates')
    wrong=np.zeros((4,4),bool);wrong[:2,:2]=True
    correct=np.zeros((4,4),bool);correct[2:,2:]=True;projected=[]
    def project(name,**kwargs):
        selected=kwargs['mask'];projected.append(selected)
        x=2. if np.array_equal(selected,wrong)else .5
        return [x,0,.9],[1,0,0,0],[.02,.02,.02],np.tile([x,0,.9],(4,1)),None
    ns=dict(np=np,get_env_observation=lambda:(np.zeros((4,4,3)),None),
        segment_sam3_text_prompt=lambda *args:[{'mask':correct,'score':.6},{'mask':wrong,'score':.9}],
        get_object_pose=project,handle_fits_panel=lambda panel,h:h['position'][0]<1.,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([function],[]),'blue-handle-candidates-test','exec'),ns)
    result=ns['combo_blue_handle_candidates']('green cabinet door handle',{})
    assert result['position'][0]==.5 and len(projected)==2
    assert np.array_equal(projected[0],wrong) and np.array_equal(projected[1],correct)


@pytest.mark.parametrize('other_hand_loaded',[False,True])
def test_missing_cabinet_handle_can_reframe_from_public_body_only_with_empty_other_hand(other_hand_loaded):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_fixture')
    lifts=[];panel={'points':np.tile([.5,0,1.],(12,1))}
    ns=dict(np=np,COMBO_FIXTURE_VIEWS={},enter_room=lambda *a,**kw:True,
        combo_dock=lambda *a,**kw:True,combo_blue_cabinet_view=lambda:False,
        home=lambda arm:True,check_object_in_hand=lambda **kw:other_hand_loaded,
        geometry_of=lambda name:panel if name=='green cabinet door'else None,
        get_current_eef_pose=lambda **kw:([.5,0,1.1],[0,0,0,1]),
        get_current_joint_positions=lambda:[0,0,0,.34],move_lift=lambda v:lifts.append(v)or True,
        save_current_observation=lambda *a:None,TASKS={'open':('swing_open',None,None,0,None)},
        run_component=lambda *a:False,open_gripper=lambda **kw:None)
    exec(compile(ast.Module([function],[]),'body-reframing-test','exec'),ns)
    assert ns['combo_fixture']('open','green cabinet door','kitchen')is False
    assert lifts==([]if other_hand_loaded else pytest.approx([.24]))


@pytest.mark.parametrize('withdraw_mode',['arm','base','failed'])
@pytest.mark.parametrize('other_hand_loaded',[False,True])
def test_fixture_clearance_withdraws_before_raising_and_never_raises_after_failed_withdrawal(withdraw_mode,other_hand_loaded):
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_clear_fixture_arm')
    position=np.array([.5,0,.8]);moves=[];base_moves=[]
    def move(pose,**kwargs):
        assert kwargs['allow_lift']is (False if not moves else not other_hand_loaded)
        moves.append(np.asarray(pose[0]).copy())
        if len(moves)==1 and withdraw_mode!='arm':return False
        position[:]=pose[0];return True
    def retreat(**kwargs):
        base_moves.append(kwargs['forward_m'])
        if withdraw_mode!='base':return {'success':False}
        position[0]-=.12;return {'success':True}
    ns=dict(np=np,get_current_eef_pose=lambda **kw:(position.copy(),[0,0,0,1]),
        get_robot_position=lambda:([0,0,0],None,0),normalize_xy=lambda v:np.array([-1.,0,0]),
        move_hand=move,try_move_to=lambda *a,**kw:False,to_wxyz=lambda q:[1,0,0,0],
        navigate_relative=retreat,check_object_in_hand=lambda **kw:other_hand_loaded)
    exec(compile(ast.Module([function],[]),'fixture-clearance-test','exec'),ns)
    assert ns['combo_clear_fixture_arm'](1)is (withdraw_mode!='failed')
    assert np.allclose(moves[0],[.38,0,.8])
    if withdraw_mode!='failed':assert len(moves)==2 and np.allclose(moves[1],[.38,0,.9])
    else:assert len(moves)==1
    assert base_moves==([]if withdraw_mode=='arm'else[-.12])


@pytest.mark.parametrize('task',['combo_25','combo_32'])
def test_drawer_payload_restores_working_height_after_low_handle_operation(task):
    fn=next(n for n in ast.parse(compile_program(task,SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_combo')
    height=[None];moves=[];picks=[]
    def lift(value):height[0]=value;moves.append(value);return True
    def fixture(stem,*args):
        if stem=='task_21_open_drawerA1':height[0]=.05
        return True
    def pick(*args,**kwargs):
        assert height[0]==.34
        picks.append(True);return {'arm':0}
    ns=dict(bind=lambda ns:None,home=lambda arm:True,move_lift=lift,
        combo_stage=lambda name,action:action(),combo_fixture=fixture,
        combo_tabletop_place=lambda *a:bool(pick()),combo_pick=pick,
        combo_deliver=lambda *a:True)
    exec(compile(ast.Module([fn],[]),'post-drawer-working-height-test','exec'),ns)
    assert ns['run_combo'](task,{})is True
    assert moves==[.34,.34] and picks==[True]


@pytest.mark.parametrize('held_arm',[0,1])
def test_drawer_transfer_closes_source_with_actual_free_arm(held_arm):
    function=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_combo')
    calls=[]
    picks=[]
    def fixture(*args):calls.append(args);return True
    def pick(*args):picks.append(args);return {'arm':held_arm}
    namespace=dict(bind=lambda ns:None,home=lambda arm:True,move_lift=lambda height:True,
        combo_stage=lambda name,action:action(),combo_fixture=fixture,
        combo_pick=pick,combo_deliver=lambda *args:True)
    exec(compile(ast.Module([function],[]),'free-arm-composition-test','exec'),namespace)
    assert namespace['run_combo']('combo_32',{})is True
    assert len(calls)==3  # Receiving drawer is already open in the instruction.
    assert picks==[('snack container','dining_room',None)]
    assert calls[0][1]=='drawer on the dining table'
    assert calls[1][-1]==1-held_arm


def test_potato_transfer_uses_measured_departure_room_and_view():
    function=next(n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_combo')
    transfers=[];visits=[]
    def transfer(*args):transfers.append(args);return True
    def navigate(pose):visits.append(pose);return {'requested_goal_reached':True}
    namespace=dict(bind=lambda ns:None,home=lambda arm:True,move_lift=lambda height:True,
        get_room_context=lambda:{'current_room':'dining_room'},
        get_robot_position=lambda:([1.,2.,.23],None,.4),
        combo_stage=lambda name,action:action(),combo_fixture=lambda *args:True,
        navigate_to_pose=navigate,combo_transfer=transfer)
    exec(compile(ast.Module([function],[]),'potato-source-view-test','exec'),namespace)
    assert namespace['run_combo']('combo_29',{})is True
    assert visits==[[1.,2.,.4]]
    assert transfers[0][:3]==('sweet potato','dining_room','dining table')


@pytest.mark.parametrize('other_hand_loaded',[False,True])
def test_apple_transport_clears_public_drawer_roof_before_lateral_placement(other_hand_loaded):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_tabletop_place')
    source={'position':np.array([.5,0,.79]),'points':np.array([
        [.465,-.035,.78],[.535,-.035,.79],[.465,.035,.80],[.535,.035,.79]])}
    target={'position':np.array([.5,.2,.8]),'points':np.ones((4,3))}
    fixture={'points':np.array([[.4,-.1,.88],[.6,-.1,.88],[.4,.1,.88],[.6,.1,.88]])}
    held={'arm':0,'lift_done':True,'source_geometry':source};requests=[]
    def place(grasp,*args,**kwargs):requests.append((dict(grasp),kwargs));return True
    namespace=dict(np=np,math=math,combo_query=lambda name:source if name=='apple'else target,
        geometry_of=lambda name:fixture,get_robot_position=lambda:([0,0,0],None,0),
        _open_top_grasp=lambda *a,**kw:held,combo_grasp_geometry=lambda name:source,
        combo_drawer_snack_grasp=lambda *a,**kw:held,
        combo_apple_landing_target=lambda source,destination:destination['position'],
        combo_withdraw_drawer_payload=lambda *args:True,
        check_object_in_hand=lambda arm:other_hand_loaded if arm==1 else True,
        save_current_observation=lambda name:None,place_held=place,home=lambda arm:True)
    exec(compile(ast.Module([function],[]),'drawer-roof-clearance-test','exec'),namespace)
    assert namespace['combo_tabletop_place']('apple','pink plate')is True
    grasp,options=requests[0]
    assert grasp['fixed_grasp_transport']is other_hand_loaded
    assert options['strict_orientation']is False
    assert options['transport_obstacle_z']>.94


def test_turquoise_handle_alias_must_match_visible_panel():
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_geometry_with_handle')
    panel={'points':[[1,2,3]],'matches':True};wrong={'points':[[9,9,9]],'matches':False}
    handle={'points':[[1,2,3.1]],'matches':True}
    geometries={'blue cabinet':panel,'blue cabinet door handle':wrong,
        'turquoise cabinet door handle':handle}
    namespace=dict(COMBO_ORIGINAL_GEOMETRY=lambda name:geometries.get(name),
        combo_blue_cabinet_body=lambda:panel,
        handle_fits_panel=lambda p,h:h['matches'],_PERCEPTION_LABELS={})
    exec(compile(ast.Module([function],[]),'turquoise-handle-test','exec'),namespace)
    result=namespace['combo_geometry_with_handle']('green cabinet door handle')
    assert result['points']is handle['points']
    assert result['name']=='green cabinet door handle'


@pytest.mark.parametrize('blue_score',[.6,.19921875,.09])
def test_blue_body_rejects_confident_brown_counter_mask(blue_score):
    blue_confident=blue_score>=.1
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_blue_cabinet_body')
    rgb=np.full((8,8,3),[120,80,40],dtype=np.uint8);rgb[4:,4:]=[20,70,100]
    brown=np.zeros((8,8),bool);brown[:4,:4]=True
    blue=np.zeros((8,8),bool);blue[4:,4:]=True;projected=[]
    def project(name,**kwargs):
        projected.append(kwargs['mask']);return [1,0,1],[1,0,0,0],[.3,.3,.3],np.ones((16,3)),None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),
        segment_sam3_text_prompt=lambda *a:[{'mask':brown,'score':.95},
            {'mask':blue,'score':blue_score}],get_object_pose=project,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([function],[]),'blue-body-identity-test','exec'),ns)
    result=ns['combo_blue_cabinet_body']()
    assert (result is not None)is blue_confident
    assert bool(projected)is blue_confident
    if projected:assert np.array_equal(projected[0],blue)


@pytest.mark.parametrize('name',['green cabinet door','green cabinet door handle'])
def test_blue_identity_gate_does_not_fall_back_to_unqualified_geometry_after_perception_error(name):
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='geometry_of')
    def failed(*args):raise RuntimeError('perception unavailable')
    ns=dict(combo_geometry_with_handle=failed,_log=lambda text:None,
        COMBO_ORIGINAL_GEOMETRY=lambda *a,**kw:pytest.fail('Must not switch to an unqualified fixture'))
    exec(compile(ast.Module([function],[]),'blue-identity-fallback-test','exec'),ns)
    assert ns['geometry_of'](name)is None


@pytest.mark.parametrize('initial_handle,view_reached',[(True,True),(False,True),(False,False)])
def test_cabinet_handle_search_uses_only_checked_public_relative_views(initial_handle,view_reached):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_blue_cabinet_view')
    requests=[];panel={'position':np.array([1.,0,1.])};handle={'points':np.ones((4,3))}
    def geometry(name):
        if name=='green cabinet door':return panel
        return handle if initial_handle or(requests and view_reached)else None
    def navigate(pose):requests.append(pose);return {'requested_goal_reached':view_reached}
    ns=dict(np=np,math=math,geometry_of=geometry,handle_fits_panel=lambda *a:True,
        get_robot_position=lambda:([0,0,0],None,0),normalize_xy=lambda v:np.array([-1.,0,0]),
        navigate_to_pose=navigate)
    exec(compile(ast.Module([function],[]),'cabinet-view-test','exec'),ns)
    assert ns['combo_blue_cabinet_view']()is (initial_handle or view_reached)
    assert len(requests)==(0 if initial_handle else 1 if view_reached else 3)
    for x,y,yaw in requests:
        assert math.hypot(x-1,y)==pytest.approx(.75)
        assert yaw==pytest.approx(math.atan2(-y,1-x))


@pytest.mark.parametrize('residual_contact',[False,True])
def test_two_room_source_search_retries_only_with_empty_hands(residual_contact):
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_transfer_from_rooms')
    context={'current_room':'dining_room'};attempts=[];delivered=[];memory={}
    def pickup(source,room,support):
        context['current_room']=room;attempts.append(room)
        return {'arm':1}if room=='bedroom'else None
    def delivery(*args):delivered.append(args);return True
    namespace=dict(get_room_context=lambda:context,combo_pick=pickup,combo_deliver=delivery,
        check_object_in_hand=lambda **kw:residual_contact,home=lambda arm:True,
        COMBO_FOUND_SOURCE_ROOMS=memory)
    exec(compile(ast.Module([function],[]),'room-search-test','exec'),namespace)
    result=namespace['combo_transfer_from_rooms']('Fanta bottle',('living_room','bedroom'),'trash can','dining_room')
    assert result is not residual_contact
    assert attempts==(['living_room']if residual_contact else ['living_room','bedroom'])
    assert bool(delivered)is not residual_contact
    if not residual_contact:assert memory['Fanta bottle']=='bedroom'


def test_second_drink_search_uses_public_memory_of_first_drink_room():
    function=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_transfer_from_rooms')
    rooms=[]
    def pickup(source,room,support):rooms.append(room);return {'arm':0}
    namespace=dict(get_room_context=lambda:{'current_room':'living_room'},combo_pick=pickup,
        combo_deliver=lambda *args:True,COMBO_FOUND_SOURCE_ROOMS={'Fanta bottle':'living_room'})
    exec(compile(ast.Module([function],[]),'room-memory-test','exec'),namespace)
    assert namespace['combo_transfer_from_rooms']('Red Bull can',('living_room','bedroom'),'trash can','dining_room')is True
    assert rooms==['bedroom']


@pytest.mark.parametrize('align',[True,False])
def test_drawer_height_alignment_preserves_observed_world_handle_target(align):
    import math
    import numpy as np
    function=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='pull_open')
    lifts=[];targets=[]
    def lift(height):lifts.append(height);return True
    def reach(position,*args,**kwargs):targets.append(np.asarray(position));return False
    handle={'points':np.array([[.5,0,.77],[.5,0,.78],[.5,0,.79],[.5,0,.78]])}
    panel={'points':np.array([[.5,-.1,.7],[.5,.1,.9]])}
    namespace=dict(np=np,math=math,ARM_PRIMARY=0,
        have=lambda name:name in{'move_lift','get_current_joint_positions','get_current_eef_pose'},
        get_robot_position=lambda:([0,0,.23],None,0),handle_fits_panel=lambda *args:True,
        observed_drawer_pull_direction=lambda *args:np.array([-1.,0,0]),
        horizontal_wxyz=lambda *args:[1,0,0,0],rotate_wxyz=lambda q,*args:q,
        get_current_eef_pose=lambda **kw:([.3,.2,1.07],[0,0,0,1]),
        get_current_joint_positions=lambda:[0,0,0,.34],move_lift=lift,
        open_gripper=lambda **kw:None,try_move_to=reach,home=lambda arm:True,
        combo_planned_drawer_pregrasp=reach,combo_reobserve_pull_handle=lambda *args:None)
    exec(compile(ast.Module([function],[]),'drawer-height-test','exec'),namespace)
    assert namespace['pull_open']('drawer',.16,observed=(panel,handle),align_lift=align)is False
    assert lifts==pytest.approx([.05]if align else [])
    assert np.allclose(targets[0],[.42,0,.78])

@pytest.mark.parametrize('blocked',[False,True])
@pytest.mark.parametrize('planned',[False,True,'value_error','runtime_error'])
def test_body_arc_preserves_tcp_radius_and_stops_when_navigation_blocks(blocked,planned):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_body_arc_open')
    state={'base':np.array([1.,-.5,0.]),'yaw':0.,'tcp':np.array([1.,0.,1.]),'q':np.array([0.,0.,0.,1.]),'held':False}
    requests=[]
    def move(pose,**kwargs):
        if planned=='value_error':raise ValueError('Current joint state outside planner bounds')
        if planned=='runtime_error':raise RuntimeError('Planning unavailable')
        if planned:state['tcp']=np.asarray(pose[0]);state['q']=np.asarray(pose[1])
        return planned
    def stage(position,quaternion,**kwargs):
        state['tcp']=np.asarray(position);state['q']=np.array([0.,0.,0.,1.]);return True
    def navigate(goal):
        requests.append(goal)
        if blocked:return {'success':False}
        theta=goal[2]-state['yaw'];r=Rotation.from_rotvec([0.,0.,theta])
        state['tcp']=np.asarray([*goal[:2],0.])+r.apply(state['tcp']-state['base'])
        state['q']=(r*Rotation.from_quat(state['q'])).as_quat()
        state['base']=np.asarray([*goal[:2],0.]);state['yaw']=goal[2]
        assert np.linalg.norm(state['tcp'][:2])==pytest.approx(1.)
        return {'success':True}
    points=np.array([[1.,0.,.98],[1.,0.,1.],[1.,0.,1.02]])
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:state['held'],
        get_robot_position=lambda:(state['base'],None,state['yaw']),
        panel_frame=lambda *args:(np.array([1.,0.,0.]),np.array([0.,0.])),
        contact_arm_from_observed_pose=lambda *args,**kw:0,horizontal_wxyz=lambda f:[1.,0.,0.,0.],
        to_xyzw=lambda q:[0.,0.,0.,1.],open_gripper=lambda **kw:None,
        close_gripper=lambda **kw:state.update(held=True),move_hand=move,try_move_to=stage,
        get_current_eef_pose=lambda **kw:(state['tcp'],state['q']),navigate_to_pose=navigate,_log=lambda text:None)
    exec(compile(ast.Module([fn],[]),'public-body-arc-test','exec'),ns)
    assert ns['combo_body_arc_open']('brown cabinet door',65.,0,({'points':points},{'points':points}))is(not blocked)
    assert len(requests)==(1 if blocked else math.ceil(math.radians(75.)/math.radians(7.5)))

@pytest.mark.parametrize('matched,span',[(True,.05),(False,.05),(True,.5)])
def test_drawer_snack_projects_only_same_frame_qualified_small_mask(matched,span):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_snack_geometry')
    rgb=np.zeros((16,16,3));mask=np.eye(16,dtype=bool);calls=[]
    points=np.array([[0.,0.,0.],[span,0.,0.],[0.,span,0.],[0.,0.,span]])
    def select(query,**kw):
        assert query=='snack container inside the open drawer'
        assert kw['rgb']is rgb and kw['verify_point'] and kw['min_score']==.10
        return mask if matched else None
    def project(name,**kw):
        assert kw['mask']is mask;calls.append(name)
        return np.zeros(3),np.array([1.,0.,0.,0.]),np.ones(3)*span,points,None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),select_visible_mask=select,get_object_pose=project)
    exec(compile(ast.Module([fn],[]),'qualified-snack-mask-test','exec'),ns)
    result=ns['combo_drawer_snack_geometry']()
    assert (result is not None)is(matched and span<.22)
    assert len(calls)==int(matched)

@pytest.mark.parametrize('offset,expected',[(0.,.17),(.08,.30)])
def test_drawer_push_uses_compatible_observed_return_and_fixed_lift(offset,expected):
    import numpy as np
    functions=[n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='push_closed']
    calls=[];panel={'points':np.ones((4,3))}
    def original(*args,**kwargs):calls.append((args,kwargs));return True
    ns=dict(np=np,ARM_PRIMARY=0,COMBO_CLOSED_DRAWER_HANDLES={'drawer':np.array([.16,offset,1.])},
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        combo_drawer_push_contact=lambda *args:(np.array([0.,0.,1.]),np.array([1.,0.,0.]),None),
        COMBO_ORIGINAL_PUSH_CLOSED=original,_log=lambda text:None)
    exec(compile(ast.Module([functions[-1]],[]),'measured-drawer-return-test','exec'),ns)
    assert ns['push_closed']('drawer',.30,arm=1,observed=panel,protected_arm=0)
    assert calls[0][0][1]==pytest.approx(expected)
    assert calls[0][1]['prefer_fixed_height'] and calls[0][1]['fixed_push_after_contact']
    assert calls[0][1]['protected_arm']==0

@pytest.mark.parametrize('name',['run','swing_door','observe_door'])
def test_microwave_opening_reference_preserves_original_public_functions(name):
    reference=ROOT/'manual_codes/single_skill/task_35_open_microwaveA.py'
    original=next(n for n in ast.parse(reference.read_text()).body if isinstance(n,ast.FunctionDef)and n.name==name)
    cloned=next(n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_microwave_'+name)
    class Undo(ast.NodeTransformer):
        def visit_Name(self,n):n.id=n.id.removeprefix('_validated_microwave_');return n
        def visit_FunctionDef(self,n):n.name=n.name.removeprefix('_validated_microwave_');return self.generic_visit(n)
        def visit_arg(self,n):n.arg=n.arg.removeprefix('_validated_microwave_');return n
        def visit_keyword(self,n):
            if n.arg is not None:n.arg=n.arg.removeprefix('_validated_microwave_')
            return self.generic_visit(n)
    assert ast.dump(Undo().visit(cloned),include_attributes=False)==ast.dump(original,include_attributes=False)
    manifest=json.loads((reference.parent/'MANIFEST.json').read_text())
    assert hashlib.sha256(reference.read_bytes()).hexdigest()==manifest['tasks']['task_35_open_microwaveA']['sha256']


@pytest.mark.parametrize('name,available', [('microwave door',True),('microwave door',False),('door handle',True)])
def test_microwave_reference_geometry_uses_public_leaf_and_exact_legacy_signature(name,available):
    from scripts.manual.build_public_combo_programs import MICROWAVE_GEOMETRY_DISPATCH
    panel=object();legacy=object();calls=[]
    def original(label):
        calls.append(label)
        return legacy
    ns=dict(_validated_microwave_geometry_of=original,
        combo_microwave_window_frame=lambda:panel if available else None)
    exec(MICROWAVE_GEOMETRY_DISPATCH,ns)
    selected=ns['_validated_microwave_geometry_of'](name)
    qualified=name=='microwave door' and available
    assert selected is (panel if qualified else legacy)
    assert calls==([] if qualified else [name])

@pytest.mark.parametrize('stem',['task_35_open_microwaveA','task_40_close_microwaveA'])
def test_microwave_reference_dispatch_only_replaces_opening(stem):
    functions=[n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_component']
    calls=[];tools={'move_hand':lambda:True,'close_gripper':lambda **kw:None}
    ns=dict(_validated_microwave_run=lambda *args:calls.append(('reference',args))or True,
        COMBO_MODERN_RUN_COMPONENT=lambda *args:calls.append(('modern',args))or True)
    exec(compile(ast.Module([functions[-1]],[]),'microwave-reference-dispatch-test','exec'),ns)
    assert ns['run_component'](stem,tools)
    assert len(calls)==1
    assert calls[0][0]==('reference'if stem=='task_35_open_microwaveA'else'modern')
    assert calls[0][1][0]==stem
    assert calls[0][1][1]['move_hand'] is tools['move_hand']
    if stem=='task_35_open_microwaveA':assert ns['close_gripper'] is tools['close_gripper']
    else:assert calls[0][1][1] is tools

@pytest.mark.parametrize('height',[.1,.44])
def test_can_refinement_accounts_for_native_navigation_arrival_tolerance(height):
    import math
    import numpy as np
    functions=[n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name in('combo_can_working_pose','combo_low_can_approach')]
    source={'position':np.array([.632,0.,height])};base=[0.];goals=[]
    def navigate(goal):
        goals.append(goal)
        # A goal within the native arrival tolerance needs no motion.
        # Otherwise stop within that same tolerance, short of the exact goal.
        if abs(goal[0]-base[0])>.08:base[0]=goal[0]-.07
        return {'requested_goal_reached':True}
    ns=dict(np=np,math=math,get_robot_position=lambda:([base[0],0.,0.],None,0.),
        check_object_in_hand=lambda **kw:False,move_lift=lambda h:True,
        navigate_to_pose=navigate,combo_query=lambda name:source)
    exec(compile(ast.Module(functions,[]),'navigation-tolerance-refinement-test','exec'),ns)
    assert ns['combo_can_working_pose']('Fanta bottle',source)is source
    assert goals and 0.<base[0] and .632-base[0]<=.62

def test_counter_search_explores_adjacent_segment_after_both_observed_patches_fail():
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_counter_source_views')
    points=np.array([[x,y,1.]for x in np.linspace(0.,2.,80)for y in(-.1,.1)])
    goals=[];source={'position':np.array([-.4,0.,1.])}
    def navigation_pose(surface,patch,base):return [float(np.median(patch[:,0])),-.6,1.57]
    def navigate(goal):goals.append(np.asarray(goal));return {'requested_goal_reached':True}
    ns=dict(np=np,geometry_of=lambda name:{'points':points},
        get_robot_position=lambda:([0.,-.6,0.],None,0.),combo_observed_counter_view_goal=navigation_pose,
        navigate_to_pose=navigate,combo_query=lambda name:source if len(goals)>=3 else None)
    exec(compile(ast.Module([fn],[]),'counter-adjacent-segment-test','exec'),ns)
    assert ns['combo_counter_source_views']('biscuit box','kitchen counter')is source
    assert len(goals)==3 and goals[2][0]<0.
    assert goals[0][0]<goals[1][0]
    assert np.linalg.norm(goals[2][:2]-goals[0][:2])==pytest.approx(.60)
    assert goals[2][1:]==pytest.approx(goals[0][1:])

@pytest.mark.parametrize('initial_height,loaded,recovered',[(.46,False,True),(.34,False,True),(.46,True,True),(.46,False,False)])
def test_fanta_failed_high_view_dock_changes_view_once(initial_height,loaded,recovered):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    calls=[];height=[initial_height];lifts=[]
    def navigate(name,**kwargs):
        calls.append(kwargs['max_rounds'])
        if len(calls)==1:return False
        assert height[0]==.34
        return recovered
    def lower(value):height[0]=value;lifts.append(value);return True
    ns=dict(combo_query=lambda name:{'name':name},navigate_to=navigate,
        get_current_joint_positions=lambda:[0,0,0,height[0]],check_object_in_hand=lambda **kw:loaded,
        move_lift=lower)
    exec(compile(ast.Module([fn],[]),'bounded-low-fanta-view-recovery-test','exec'),ns)
    allowed=initial_height>.40 and not loaded
    assert ns['combo_dock']('Fanta bottle','bedroom','bedside table',allow_current_view=True)is (allowed and recovered)
    assert calls==([2,1]if allowed else[2])
    assert lifts==([.34]if allowed else[])


@pytest.mark.parametrize('name,support,expected',[
    ('desk','desk',None),('dining table','dining table',None),
    ('white tray','coffee table','coffee table'),('biscuit box','kitchen counter','kitchen counter')])
def test_docking_same_named_support_preserves_qualified_target_geometry(name,support,expected):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    target={'name':name};calls=[]
    def navigate(query,**kwargs):
        assert query==name and kwargs['surface_name']==expected
        assert kwargs['geometry_query'](query)is target
        calls.append(query);return True
    ns=dict(combo_query=lambda query:target,navigate_to=navigate)
    exec(compile(ast.Module([fn],[]),'qualified-target-without-duplicate-support-test','exec'),ns)
    assert ns['combo_dock'](name,'bedroom',support,allow_current_view=True)is True
    assert calls==[name]


@pytest.mark.parametrize('needs_high_view',[False,True])
def test_fanta_search_uses_instruction_source_support_before_room_sweep(needs_high_view):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    calls=[];raised=[];source={'name':'Fanta bottle'}
    def query(name):return source if calls and (not needs_high_view or raised)else None
    def navigate(name,**kwargs):calls.append(name);return True
    ns=dict(combo_query=query,enter_room=lambda *a,**kw:True,navigate_to=navigate,
        combo_enter_drink_room=lambda *a:True,
        check_object_in_hand=lambda **kw:False,move_lift=lambda h:raised.append(h)or True)
    exec(compile(ast.Module([fn],[]),'instruction-bedside-source-test','exec'),ns)
    assert ns['combo_dock']('Fanta bottle','bedroom','bedside table',allow_current_view=True)
    assert calls==['bedside table','Fanta bottle']
    assert raised==([.46]if needs_high_view else [])


def test_fanta_composition_preserves_public_bedside_source_hint():
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_combo')
    requests=[]
    ns=dict(bind=lambda _:None,home=lambda arm:True,move_lift=lambda h:True,
        combo_stage=lambda name,action:action(),combo_transfer=lambda *args:requests.append(args)or True)
    exec(compile(ast.Module([fn],[]),'fanta-source-hint-test','exec'),ns)
    assert ns['run_combo']('combo_30',{})
    assert requests==[('Fanta bottle','bedroom','bedside table','desk','bedroom','desk')]

@pytest.mark.parametrize('desk_visible',[False,True])
def test_desk_query_excludes_confident_bedside_mask_before_rgbd_projection(desk_visible):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_desk_geometry')
    rgb=np.zeros((16,16,3));bedside=np.zeros((16,16),bool);bedside[:6,:6]=True
    desk=np.zeros_like(bedside);desk[8:,8:]=True;projections=[]
    def segment(image,prompt):
        assert image is rgb
        if prompt=='bedside table':return [{'mask':bedside,'score':.8}]
        return [{'mask':bedside,'score':.95}]+([{'mask':desk,'score':.6}]if desk_visible else [])
    def project(name,**kw):
        assert np.array_equal(kw['mask'],desk);projections.append(name)
        return np.ones(3),np.array([1.,0.,0.,0.]),np.ones(3),np.ones((12,3)),None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),segment_sam3_text_prompt=segment,
        get_object_pose=project,combo_desk_support_patch=lambda points:points,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([fn],[]),'desk-versus-bedside-public-mask-test','exec'),ns)
    assert (ns['combo_desk_geometry']()is not None)is desk_visible
    assert projections==(['desk']if desk_visible else [])

@pytest.mark.parametrize('reference_reached,retained,widened',[(False,True,True),(True,False,True),(True,True,False),(True,True,True)])
def test_relational_cabinet_delivery_observes_appliance_before_target(reference_reached,retained,widened):
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_deliver')
    events=[];reference={'position':[.5,0,1],'points':[]}
    def dock(name,room,support,**kw):
        assert kw['allow_current_view']is True;events.append(('reference',name));return reference_reached
    def navigate(name,**kw):
        assert kw['geometry_query'](name)is reference;events.append(('target',name));return False
    def query(name):events.append(('query',name));return None
    def retreat(**kw):
        events.append(('widen',kw['forward_m']));return {'success':widened}
    ns=dict(combo_compact_carry=lambda held:True,combo_dock=dock,navigate_to=navigate,
        check_object_in_hand=lambda **kw:retained,combo_query=query,
        navigate_relative=retreat,save_current_observation=lambda name:events.append(('save',name)),
        combo_receiving_cabinet_local_view=lambda held:events.append(('local_view',held['arm']))or reference)
    exec(compile(ast.Module([fn],[]),'public-relational-reference-delivery-test','exec'),ns)
    assert not ns['combo_deliver']({'arm':1},'open cabinet next to microwave','kitchen','kitchen counter',True)
    expected=[('reference','microwave')]
    if reference_reached and retained:
        expected+=[('widen',-.30)]
        if widened:expected+=[('save','combo_receiving_cabinet_wider_reference_view'),('local_view',1),('target','open cabinet next to microwave')]
    assert events==expected

@pytest.mark.parametrize('drift,restores,retained',[(0.,True,True),(.025,True,True),(.025,False,True),(.025,True,False)])
def test_pull_anchor_stabilization_checks_real_pose_and_retention(drift,restores,retained):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_stabilize_pull_grasp')
    pose=np.array([1.,0.,.8-drift]);moves=[];reference=(np.array([1.,0.,.8]),[0.,0.,0.,1.])
    def planned(*args,**kw):
        assert kw['allow_lift']is False;moves.append('planned');return False
    def joints(position,*args,**kw):
        assert kw['include_lift']is False;moves.append('joints')
        if restores:pose[:]=position
        return True  # Reported success alone must not authorize an anchor.
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:retained,
        get_current_eef_pose=lambda **kw:(pose,[0.,0.,0.,1.]),move_hand=planned,
        try_move_to=joints,to_wxyz=lambda q:[1.,0.,0.,0.],_log=lambda message:None)
    exec(compile(ast.Module([fn],[]),'post-close-anchor-stabilization-test','exec'),ns)
    assert ns['combo_stabilize_pull_grasp'](reference,0)is(retained and (drift==0. or restores))
    assert moves==([]if not retained or drift==0. else ['planned','joints'])

@pytest.mark.parametrize('other_hand_loaded',[True,False])
@pytest.mark.parametrize('planner_raises',[True,False])
def test_postclose_pull_stabilization_can_plan_carriage_only_with_free_other_hand(other_hand_loaded,planner_raises):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_stabilize_pull_grasp')
    desired=np.array([1.,0.,.8]);actual=desired-np.array([0,0,.025]);calls=[]
    def planned(pose,**kwargs):
        calls.append(('planned',kwargs['allow_lift']))
        if planner_raises:raise ValueError('start state exceeds hard joint limits')
        if kwargs['allow_lift']:actual[:]=pose[0];return True
        return False
    def fallback(*args,**kwargs):
        calls.append(('fallback',kwargs['include_lift']))
        if kwargs['include_lift']:actual[:]=args[0];return True
        return False
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda arm:True if arm==0 else other_hand_loaded,
        get_current_eef_pose=lambda **kw:(actual.copy(),[0,0,0,1]),move_hand=planned,try_move_to=fallback,
        to_wxyz=lambda q:[1,0,0,0],_log=lambda message:None)
    exec(compile(ast.Module([fn],[]),'postclose-carriage-planning-test','exec'),ns)
    assert ns['combo_stabilize_pull_grasp']((desired,[0,0,0,1]),0)is (not other_hand_loaded)
    expected=[('planned',not other_hand_loaded)]
    if other_hand_loaded or planner_raises:expected.append(('fallback',not other_hand_loaded))
    assert calls==expected


@pytest.mark.parametrize('reached,retained',[(True,True),(False,True),(True,False)])
def test_drawer_payload_withdraws_horizontally_with_retained_wrist_before_raise(reached,retained):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_withdraw_drawer_payload')
    fixture={'points':np.array([[.4,-.1,.8],[.6,-.1,.9],[.4,.1,.8],[.6,.1,.9]])}
    source={'points':np.array([[.46,-.04,.8],[.54,-.04,.8],[.46,.04,.8],[.54,.04,.8]])}
    moves=[]
    def move(position,q,arm,**kwargs):
        assert kwargs['maximum_distance']==.40 and arm==1
        assert position==pytest.approx([.31,0.,.82]);moves.append(position);return reached
    ns=dict(np=np,check_object_in_hand=lambda **kw:retained,
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        get_current_eef_pose=lambda **kw:([.5,0.,.82],[0.,0.,0.,1.]),
        normalize_xy=lambda xy:np.r_[np.asarray(xy)/np.linalg.norm(xy),0.],
        move_tcp_with_checked_base=move,to_wxyz=lambda q:[1.,0.,0.,0.],_log=lambda text:None)
    exec(compile(ast.Module([fn],[]),'drawer-horizontal-withdraw-test','exec'),ns)
    assert ns['combo_withdraw_drawer_payload']({'arm':1},source,fixture)is(reached and retained)
    assert len(moves)==int(retained)

def test_body_arc_grasp_tries_other_hand_at_fixed_carriage_height():
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_body_arc_open')
    poses={0:np.array([1.,0.,1.]),1:np.array([1.,0.,1.])};held=[None];closed=[];homes=[];goals=[]
    def move(pose,arm,allow_lift):
        assert allow_lift is False
        if arm==0:return False
        poses[arm]=np.asarray(pose[0]);return True
    def joints(*args,**kwargs):assert kwargs['include_lift']is False;return False
    def close(arm):closed.append(arm);held[0]=arm;return True
    points=np.array([[1.,0.,.98],[1.,0.,1.],[1.,0.,1.02]])
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda arm:held[0]==arm,
        get_robot_position=lambda:([1.,-.5,0.],None,0.),
        panel_frame=lambda *a:(np.array([1.,0.,0.]),np.array([0.,0.])),
        contact_arm_from_observed_pose=lambda *a,**kw:0,horizontal_wxyz=lambda f:[1.,0.,0.,0.],
        to_xyzw=lambda q:[0.,0.,0.,1.],open_gripper=lambda **kw:None,
        close_gripper=close,move_hand=move,try_move_to=joints,home=lambda arm:homes.append(arm)or True,
        get_current_eef_pose=lambda arm:(poses[arm],[0.,0.,0.,1.]),
        navigate_to_pose=lambda goal:goals.append(goal)or {'success':False},_log=lambda message:None)
    exec(compile(ast.Module([fn],[]),'fixed-height-fallback-hand-test','exec'),ns)
    assert not ns['combo_body_arc_open']('brown cabinet door',65.,0,({'points':points},{'points':points}))
    assert homes==[0] and closed==[1] and len(goals)==1


@pytest.mark.parametrize('already_released',[False,True])
def test_fixture_releases_actual_fallback_hand_before_continuing(already_released):
    fn=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_fixture')
    held=[None];events=[]
    def component(*args):
        held[0]=None if already_released else 1
        ns['COMBO_LAST_FIXTURE_ARM']=1 if already_released else None
        return True
    def release(arm):events.append(('open',arm));held[0]=None;return True
    ns=dict(enter_room=lambda *a,**kw:True,COMBO_FIXTURE_VIEWS={},
        home=lambda arm:events.append(('home',arm))or True,
        check_object_in_hand=lambda arm:held[0]==arm,geometry_of=lambda name:None,
        TASKS={'task_33_open_doorB1':('swing_open','brown cabinet door',None,0,None)},
        run_component=component,open_gripper=release,
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        combo_clear_fixture_arm=lambda arm,**kw:events.append(('clear',arm))or True,
        save_current_observation=lambda name:None)
    exec(compile(ast.Module([fn],[]),'actual-articulation-hand-cleanup-test','exec'),ns)
    assert ns['combo_fixture']('task_33_open_doorB1','brown cabinet door','dining_room',0)
    assert events==[('home',0),('open',1),('clear',1),('home',1)]

@pytest.mark.parametrize('task,name,fixed_object,expected_fixed',[
    ('combo_27','banana',False,False),('combo_27','banana',True,True),
    ('combo_31','biscuit box',None,True),('combo_31','cola can',None,False)])
def test_top_grasp_can_reserve_carriage_without_changing_atomic_tool(task,name,fixed_object,expected_fixed):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program(task,SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_open_top_grasp')
    points=np.array([[.45,-.02,.8],[.55,-.02,.8],[.45,.02,.82],[.55,.02,.82]])
    geometry={'position':np.array([.5,0.,.81]),'points':points};events=[]
    held={'arm':0,'index':'public_fixed_lift','lift_done':True,'source_geometry':geometry}
    def fixed(*args,**kwargs):events.append('fixed');return held,{'success':True}
    def atomic(*args,**kw):events.append('atomic');return {'success':True}
    ns=dict(np=np,math=math,Rotation=Rotation,_prepare_bowl_working_height=lambda *a:True,
        have=lambda name:name in('move_lift','get_current_joint_positions','grasp_object','solve_ik'),
        get_current_joint_positions=lambda:[0.,0.,0.,.34],_can_fixed_lift_grasp=lambda name:False,
        geometry_of=lambda name:geometry,get_robot_position=lambda:([0.,0.,0.],None,0.),
        normalize_xy=lambda xy:np.r_[np.asarray(xy)/np.linalg.norm(xy),0.],
        topdown_for_points=lambda *a:np.array([1.,0.,0.,0.]),to_xyzw=lambda q:[0.,0.,0.,1.],
        rotate_wxyz=lambda q,*a:q,_approach_vector=lambda q:np.array([0.,0.,-1.]),
        solve_ik=lambda *a,**kw:None,_fixed_lift_grasp_attempt=fixed,grasp_object=atomic)
    ns['combo_grasp_wrists']=lambda name,vertical,forward:[vertical]
    exec(compile(ast.Module([fn],[]),'banana-reserved-lift-path-test','exec'),ns)
    options={}if fixed_object is None else dict(fixed_object=fixed_object)
    result=ns['_open_top_grasp'](name,0,**options)
    assert result is not None and events==(['fixed']if expected_fixed else['atomic'])
    if expected_fixed:assert result is held

@pytest.mark.parametrize('distance,accepted,requests_expected',[(.562,True,0),(.599,True,0),(.615,True,0),(.70,True,1),(.744,True,1),(.8,False,1)])
def test_can_inside_standard_working_range_is_not_rejected_by_tighter_heuristic(distance,accepted,requests_expected):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_can_working_pose')
    source={'position':np.array([distance,0.,.9])};requests=[]
    ns=dict(np=np,math=math,get_robot_position=lambda:([0.,0.,0.],None,0.),
        check_object_in_hand=lambda **kw:False,combo_query=lambda name:source,
        navigate_to_pose=lambda goal:requests.append(goal)or {'success':False},
        combo_small_source_side_dock=lambda *args:None)
    exec(compile(ast.Module([fn],[]),'standard-can-working-reach-test','exec'),ns)
    assert (ns['combo_can_working_pose']('Fanta bottle',source)is source)is accepted
    assert len(requests)==requests_expected

def test_fanta_unknown_source_uses_observation_fallback_before_bedside_anchor():
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    events=[];source={'name':'Fanta bottle'}
    def observed_room(room,names):events.append(('observe',room,tuple(names)));return True
    def navigate(name,**kw):events.append(('dock',name));return True
    def query(name):return source if any(x==('dock','bedside table')for x in events)else None
    ns=dict(combo_query=query,combo_enter_drink_room=observed_room,navigate_to=navigate,
        enter_room=lambda *a,**kw:pytest.fail('A same-room entry shortcut cannot supply an observation view'))
    exec(compile(ast.Module([fn],[]),'unknown-fanta-room-view-test','exec'),ns)
    assert ns['combo_dock']('Fanta bottle','bedroom','bedside table',allow_current_view=True)
    assert events==[('observe','bedroom',('Fanta bottle',)),('dock','bedside table'),('dock','Fanta bottle')]

def test_counter_search_checks_backed_view_after_blocked_extension():
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_counter_source_views')
    points=np.array([[x,y,1.]for x in np.linspace(0.,2.,80)for y in(-.1,.1)])
    goals=[];source={'position':np.array([2.4,0.,1.])}
    def navigate(goal):
        goals.append(np.asarray(goal));return {'requested_goal_reached':len(goals)!=3,'failure_code':'GOAL_IN_COLLISION'if len(goals)==3 else None}
    ns=dict(np=np,geometry_of=lambda name:{'points':points},
        get_robot_position=lambda:([0.,-.6,0.],None,0.),
        combo_observed_counter_view_goal=lambda surface,patch,base:[float(np.median(patch[:,0])),-.6,np.pi/2],
        navigate_to_pose=navigate,combo_query=lambda name:source if len(goals)>=4 else None)
    exec(compile(ast.Module([fn],[]),'counter-blocked-extension-view-test','exec'),ns)
    assert ns['combo_counter_source_views']('biscuit box','kitchen counter')is source
    assert len(goals)==4
    assert goals[3]==pytest.approx(goals[2]-np.array([0.,.25,0.]))


@pytest.mark.parametrize('initial_visible,loaded,retreat_ok',[(True,False,True),(False,True,True),(False,False,False),(False,False,True)])
def test_microwave_reacquire_reframes_once_only_with_empty_hands(initial_visible,loaded,retreat_ok):
    from scripts.manual.build_public_combo_programs import MICROWAVE_REFERENCE_DISPATCH
    calls=[]
    expected=object()
    def observe(*args):
        calls.append('observe')
        return expected if initial_visible or calls.count('observe')==2 else None
    def retreat(**kwargs):
        calls.append(('retreat',kwargs))
        return {'success':retreat_ok}
    ns=dict(run_component=lambda *a:False,_validated_microwave_observe_door=lambda *a,**kw:None,
        _validated_microwave__stage_door_pregrasp=lambda *a,**kw:(False,False),
        _validated_microwave_current_articulation_observation=lambda *a,**kw:None,
        _validated_microwave_reobserve_swing_door=observe,
        _validated_microwave__degrees=lambda *a:90.,
        check_object_in_hand=lambda **kw:loaded,navigate_relative=retreat,
        save_current_observation=lambda name:calls.append('save'))
    exec(MICROWAVE_REFERENCE_DISPATCH,ns)
    result=ns['_validated_microwave_reobserve_swing_door']('microwave door',{})
    should_retry=not initial_visible and not loaded and retreat_ok
    assert (result is expected)==(initial_visible or should_retry)
    assert calls.count('observe')==(2 if should_retry else 1)
    assert sum(isinstance(c,tuple) for c in calls)==int(not initial_visible and not loaded)
    if should_retry:assert ('retreat',{'forward_m':-.15}) in calls


@pytest.mark.parametrize('source_side,expected_arm',[(.15,0),(-.15,1)])
def test_tabletop_pick_arm_follows_source_in_final_docking_frame(source_side,expected_arm):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef) and n.name=='combo_tabletop_place')
    source={'position':np.array([.5,source_side,.8]),'points':np.ones((4,3))}
    target={'position':np.array([.5,-source_side,.8]),'points':np.ones((4,3))}
    arms=[]
    def grasp(name,arm,**kwargs):
        arms.append(arm)
        return {'arm':arm,'lift_done':True,'source_geometry':source}
    ns=dict(np=np,math=math,combo_query=lambda name:source if name=='test source'else target,
        get_robot_position=lambda:([0,0,0],None,0),_open_top_grasp=grasp,
        combo_grasp_geometry=lambda name:source,save_current_observation=lambda *a:None,
        place_held=lambda *a,**kw:True,home=lambda arm:True)
    exec(compile(ast.Module([fn],[]),'source-arm-test','exec'),ns)
    assert ns['combo_tabletop_place']('test source','plate')is True
    assert arms==[expected_arm]


@pytest.mark.parametrize('matched,green_colour,span,expected',[(True,True,.06,True),(False,True,.06,False),(True,False,.06,False),(True,True,.3,False)])
def test_gum_low_score_requires_point_colour_and_small_public_cloud(matched,green_colour,span,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef) and n.name=='combo_green_gum_geometry')
    rgb=np.full((4,6,3),50,dtype=np.uint8)
    if green_colour:rgb.reshape(-1,3)[:5,1]=180
    mask=np.ones((4,6),dtype=bool);requests=[]
    def select(*args,**kw):
        assert kw['verify_point'] and kw['min_score']==.02
        return mask if matched else None
    def pose(*args,**kw):
        requests.append(kw['mask'])
        return np.zeros(3),[1,0,0,0],[span]*3,np.array([[0,0,0],[span,0,0],[0,.02,0],[0,0,.02]]),None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),select_visible_mask=select,get_object_pose=pose)
    exec(compile(ast.Module([fn],[]),'qualified-gum-test','exec'),ns)
    assert (ns['combo_green_gum_geometry']()is not None)==expected
    assert bool(requests)==bool(matched and green_colour)


@pytest.mark.parametrize('colour,expected',[
    ([179,196,119],True),([30,180,30],True),
    ([190,196,180],False),([180,150,90],False),
    ([220,220,80],False),([220,100,90],False)])
def test_gum_colour_accepts_lit_lime_but_rejects_neutral_wood_yellow_and_red(colour,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_green_gum_geometry')
    rgb=np.full((6,8,3),colour,dtype=np.uint8)
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),
        select_visible_mask=lambda *a,**kw:np.ones((6,8),bool),
        get_object_pose=lambda *a,**kw:(np.zeros(3),[1,0,0,0],[.05]*3,
            np.array([[0,0,0],[.05,0,0],[0,.04,0],[0,0,.02]]),None))
    exec(compile(ast.Module([fn],[]),'gum-lit-colour','exec'),ns)
    assert (ns[fn.name]()is not None)is expected


@pytest.mark.parametrize('stem',['task_31_open_doorA1','task_36_close_doorA1'])
def test_green_reference_tracks_public_gripper_arm_without_overwriting_tools(stem):
    from scripts.manual.build_public_combo_programs import GREEN_REFERENCE_DISPATCH
    calls=[]
    def close(*args,**kwargs):calls.append(('close',args,kwargs));return True
    tools={'close_gripper':close}
    def reference(stem,namespace):
        calls.append('reference')
        assert namespace is not tools
        ns['close_gripper']=namespace['close_gripper']  # Public bind installs the delegated call.
        return namespace['close_gripper'](arm=1)
    ns=dict(run_component=lambda *a:calls.append('modern')or True,_validated_green_run=reference,close_gripper=close,
        _validated_green_geometry_of=lambda *a,**kw:None,_validated_green_observe_door=lambda *a,**kw:None)
    exec(GREEN_REFERENCE_DISPATCH,ns)
    assert ns['run_component'](stem,tools)is True
    assert tools['close_gripper']is close
    assert ns['close_gripper']is close
    if stem=='task_31_open_doorA1':
        assert calls==['reference',('close',(),{'arm':1})]
        assert ns['COMBO_LAST_FIXTURE_ARM']==1
    else:assert calls==['modern']

@pytest.mark.parametrize('name',['run','swing_door','observe_door'])
def test_green_opening_reference_preserves_original_public_functions(name):
    from scripts.manual.build_public_combo_programs import namespaced_public_reference
    reference=ROOT/'manual_codes/single_skill/task_31_open_doorA1.py'
    original=next(n for n in ast.parse(reference.read_text()).body if isinstance(n,ast.FunctionDef)and n.name==name)
    expected=next(n for n in ast.parse(namespaced_public_reference(reference,'_validated_green_')).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_green_'+name)
    generated=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_green_'+name)
    assert ast.dump(expected)==ast.dump(generated)
    assert isinstance(original,ast.FunctionDef)


@pytest.mark.parametrize('failure',[None,'motion','retention'])
def test_compact_carry_uses_two_ordered_checked_trajectories(failure):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    actual=np.array([.6,.1,.54]);q=np.array([0.,0.,0.,1.]);moves=[]
    def move(pose,**kw):
        nonlocal actual
        assert kw['arm']==0
        previous=actual.copy()
        if failure!='motion':actual=np.array(pose[0])
        moves.append((previous,actual.copy()))
        return failure!='motion'
    ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
        check_object_in_hand=lambda **kw:failure!='retention' or not moves,
        get_robot_position=lambda:([0,0,.23],None,0.),
        get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),move_hand=move)
    exec(compile(ast.Module([fn],[]),'incremental-carry-test','exec'),ns)
    assert ns['combo_compact_carry']({'arm':0})is (failure is None)
    if failure is None:
        assert np.allclose(actual,[.35,.23,.85])
        assert len(moves)==2
        assert np.allclose(moves[0][1],[.6,.1,.85])
        assert all(np.allclose(after[:2],[.6,.1]) for before,after in moves if after[2]<.85-1e-9)
    else:assert len(moves)==1


@pytest.mark.parametrize('matched,red_colour,span,expected',[(True,True,.27,True),(False,True,.27,False),(True,False,.27,False),(True,True,.75,False)])
def test_biscuit_public_package_gate_rejects_furniture_cloud(matched,red_colour,span,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_geometry')
    rgb=np.full((4,4,3),40,dtype=np.uint8)
    if red_colour:rgb[:,:,0]=180
    mask=np.ones((4,4),dtype=bool);projected=[]
    def select(name,**kw):
        assert name in ('red biscuit package','biscuit box','cookie box') and kw['verify_point'] and kw['min_score']==.05
        return mask if matched else None
    def pose(name,**kw):
        assert name=='biscuit box';projected.append(kw['mask'])
        return np.zeros(3),[1,0,0,0],[span]*3,np.array([[0,0,0],[span,0,0],[0,.02,0],[0,0,.02]]),None
    ns=dict(np=np,_PERCEPTION_LABELS={},get_env_observation=lambda:(rgb,None),select_visible_mask=select,get_object_pose=pose)
    exec(compile(ast.Module([fn],[]),'public-package-gate-test','exec'),ns)
    assert (ns['combo_biscuit_geometry']()is not None)is expected
    if expected:assert ns['_PERCEPTION_LABELS']['biscuit box']=='red biscuit package'
    assert bool(projected)==bool(matched and red_colour)


@pytest.mark.parametrize('direction,loaded,lift_ok',[(1.,False,True),(-1.,False,True),(1.,True,True),(1.,False,False)])
@pytest.mark.parametrize('colour',['brown','green'])
def test_cabinet_reference_aligns_current_handle_height_after_entry_reset(direction,loaded,lift_ok,colour):
    import numpy as np
    from scripts.manual import build_public_combo_programs as builder
    dispatch=getattr(builder,colour.upper()+'_REFERENCE_HEIGHT_DISPATCH')
    handle_z,tcp_z,current,expected=(.98,1.07,.34,.25)if colour=='brown'else(1.038,.882,.15,.306)
    observed=({}, {'points':np.array([[0,0,handle_z]]*4)})
    refreshed=({}, {'points':np.array([[0,0,handle_z+.001]]*4)})
    lifts=[];calls=[]
    def lift(value):lifts.append(value);return lift_ok
    def swing(*args,**kw):calls.append(kw);return True
    ns=dict(np=np,check_object_in_hand=lambda **kw:loaded,
        get_current_eef_pose=lambda **kw:([0,0,tcp_z],None),get_current_joint_positions=lambda:[0,0,0,current],move_lift=lift)
    ns['_validated_'+colour+'_swing_door']=swing
    ns['_validated_'+colour+'_observe_door']=lambda name:refreshed
    exec(dispatch,ns)
    assert ns['_validated_'+colour+'_swing_door'](colour+' cabinet door',90.,direction=direction,observed=observed)is (direction<0 or(not loaded and lift_ok))
    if direction<0:assert not lifts and calls[0]['observed']is observed
    elif loaded:assert not lifts and not calls
    else:
        assert lifts==[pytest.approx(expected)]
        assert bool(calls)is lift_ok
        if lift_ok:assert calls[0]['observed']is refreshed


@pytest.mark.parametrize('enabled,planner_result',[(False,True),(True,True),(True,False),(True,'timeout')])
@pytest.mark.parametrize('height_recovered',[False,True])
def test_namespaced_brown_stage_uses_public_carriage_planner_then_original_fallback(enabled,planner_result,height_recovered):
    from scripts.manual.build_public_combo_programs import BROWN_REFERENCE_STAGING_DISPATCH
    calls=[]
    def planned(pose,**kwargs):
        assert kwargs=={'arm':1,'allow_lift':True}
        calls.append('planner')
        if planner_result=='timeout':raise TimeoutError('planning timeout before execution')
        return planner_result
    def original(pregrasp,quaternion,arm,allow_backoff=True,allow_heading_recovery=False):
        assert allow_backoff is False
        assert allow_heading_recovery is False
        calls.append('original');return False,True
    reference=ROOT/'manual_codes/single_skill/task_33_open_doorB1.py'
    legacy=next(n for n in ast.parse(reference.read_text()).body
        if isinstance(n,ast.FunctionDef)and n.name=='_stage_door_pregrasp')
    import inspect
    assert list(inspect.signature(original).parameters)==[a.arg for a in legacy.args.args]
    ns=dict(_validated_brown__stage_door_pregrasp=original,COMBO_ALLOW_LIFT_STAGING=enabled,
        move_hand=planned,to_xyzw=lambda q:q)
    exec(BROWN_REFERENCE_STAGING_DISPATCH,ns)
    ns['combo_brown_retry_staging_height']=lambda *args:height_recovered
    result=ns['_validated_brown__stage_door_pregrasp']([0,0,1],[1,0,0,0],1,allow_backoff=False)
    success=enabled and planner_result is True
    assert result==((True,False)if success else(enabled and height_recovered,True))
    assert calls==(['planner']if success else['planner','original']if enabled else['original'])


def test_brown_reference_geometry_preserves_original_single_argument_contract():
    from scripts.manual.build_public_combo_programs import BROWN_OPENING_REFERENCE_DISPATCH
    calls=[]
    def original(name):
        calls.append(name)
        return 'original geometry'
    ns=dict(_validated_brown_geometry_of=original,run_component=lambda *a:True,
        combo_brown_cabinet_panel=lambda:'panel geometry',
        combo_geometry_with_handle=lambda name,**kw:'qualified handle geometry')
    exec(BROWN_OPENING_REFERENCE_DISPATCH,ns)
    geometry=ns['_validated_brown_geometry_of']
    assert geometry('brown cabinet door')=='panel geometry'
    assert geometry('brown cabinet door handle')=='qualified handle geometry'
    assert geometry('cola can',support_name='cabinet')=='original geometry'
    assert calls==['cola can']


@pytest.mark.parametrize('stem',['task_33_open_doorB1','task_38_close_doorB1'])
def test_brown_full_opening_reference_tracks_arm_and_restores_public_call(stem):
    from scripts.manual.build_public_combo_programs import BROWN_OPENING_REFERENCE_DISPATCH
    calls=[]
    def close(*args,**kwargs):calls.append(('close',args,kwargs));return True
    tools={'close_gripper':close}
    def reference(stem,namespace):
        calls.append('reference')
        ns['close_gripper']=namespace['close_gripper']
        return namespace['close_gripper'](arm=1)
    ns=dict(run_component=lambda *a:calls.append('modern')or True,_validated_brown_run=reference,close_gripper=close,
        _validated_brown_geometry_of=lambda *a,**kw:None)
    exec(BROWN_OPENING_REFERENCE_DISPATCH,ns)
    assert ns['run_component'](stem,tools)is True
    assert tools['close_gripper']is close and ns['close_gripper']is close
    if stem=='task_33_open_doorB1':
        assert calls==['reference',('close',(),{'arm':1})] and ns['COMBO_LAST_FIXTURE_ARM']==1
    else:assert calls==['modern']


@pytest.mark.parametrize('other_hand_loaded',[False,True])
def test_banana_recentre_restores_lift_reserve_before_fresh_grasp(other_hand_loaded):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    height=[.46];retained=[False];events=[]
    source={'position':np.array([.5,0,.8]),'points':np.full((12,3),.8)}
    elevated={'position':np.array([.5,0,.9]),'points':np.full((12,3),.9)}
    target={'position':np.array([.5,.1,.8]),'points':np.ones((12,3))};queries=iter([source,elevated,elevated])
    def lift(value):events.append('lower');height[0]=value;return True
    def grasp(*args,**kw):
        assert height[0]==.34 and kw['fixed_object']
        events.append('grasp');retained[0]=True
        return {'arm':0,'index':'public_fixed_lift','lift_done':True}
    def place(*a,**kw):retained[0]=False;return True
    ns=dict(np=np,math=math,check_object_in_hand=lambda arm:other_hand_loaded if arm==1 else retained[0],
        move_lift=lift,get_robot_position=lambda:([0,0,0],None,0.),navigate_to=lambda *a,**kw:True,
        geometry_of=lambda name:next(queries)if name=='banana'else target,
        _open_top_grasp=grasp,get_current_eef_pose=lambda **kw:([.5,0,1],[0,0,0,1]),
        combo27_shape_complete=lambda *a:True,save_current_observation=lambda name:None,
        combo27_nearer_bin_target=lambda source,destination,centre,base:centre,combo27_bin_release_target=lambda *a:(np.zeros(2),.8),place_held=place,home=lambda arm:True,
        combo27_settle_release=lambda:True,
        combo27_bin_centred=lambda *a,**kw:not kw.get('require_centre',True))
    exec(compile(ast.Module([fn],[]),'banana-recentre-carriage-reserve-test','exec'),ns)
    assert ns['combo27_place']('banana','pink storage box',destination=target,allow_recentre=False)is (not other_hand_loaded)
    assert events==([]if other_hand_loaded else['lower','grasp'])


@pytest.mark.parametrize('reached',[True,False])
def test_banana_release_settles_using_unchanged_public_joint_target(reached):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_settle_release')
    joints=np.linspace(0.,.1,20);calls=[]
    def move(target,**kwargs):
        assert np.array_equal(target,joints)
        calls.append(kwargs);return reached
    ns=dict(np=np,get_current_joint_positions=lambda:joints.copy(),move_to_joint_positions=move)
    exec(compile(ast.Module([fn],[]),'public-release-settle-test','exec'),ns)
    assert ns['combo27_settle_release']()is reached
    assert calls==[{'max_steps':8,'settle_steps':60}]


@pytest.mark.parametrize('item_visible,target_visible',[(True,False),(True,True),(False,False),(False,True)])
def test_banana_postplace_keeps_observed_target_memory_but_requires_fresh_item(item_visible,target_visible):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    source={'position':np.array([.5,0,.8]),'points':np.full((4,3),.8)}
    elevated={**source,'points':source['points']+np.array([0,0,.1])}
    target={'position':np.array([.5,.1,.8]),'points':np.ones((4,3))}
    fresh_target={**target};landed={**elevated};seen=iter([source,elevated,landed if item_visible else None]);checks=[]
    def geometry(name):return next(seen)if name=='banana'else fresh_target if target_visible else None
    def check(item,container,**kw):
        checks.append((item,container));return item is not None
    ns=dict(np=np,math=math,geometry_of=geometry,get_robot_position=lambda:([0,0,0],None,0),
        navigate_to=lambda *a,**kw:True,_open_top_grasp=lambda *a,**kw:{'arm':0,'index':'public_fixed_lift','lift_done':True},
        get_current_eef_pose=lambda **kw:([.5,0,.9],[0,0,0,1]),check_object_in_hand=lambda **kw:True,
        save_current_observation=lambda name:None,combo27_nearer_bin_target=lambda source,destination,centre,base:centre,combo27_bin_release_target=lambda *a:(np.zeros(3),.85),
        place_held=lambda *a,**kw:True,home=lambda arm:True,combo27_bin_centred=check,
        combo27_settle_release=lambda:True,
        combo27_shape_complete=lambda *a:True)
    exec(compile(ast.Module([fn],[]),'public-target-memory-test','exec'),ns)
    assert ns['combo27_place']('banana','pink storage box',destination=target)is item_visible
    assert checks[0][1]is (fresh_target if target_visible else target)
    assert checks[0][0]is (landed if item_visible else None)


@pytest.mark.parametrize('banana_still_visible',[False,True])
def test_independent_tabletop_transfers_remove_upright_can_before_banana(banana_still_visible):
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='run_combo27')
    observed={'name':'public geometry'};banana_queries=0;placements=[];visits=[];lifts=[]
    def geometry(name):
        nonlocal banana_queries
        if name=='banana':
            banana_queries+=1
            return observed if banana_queries==1 or banana_still_visible else None
        return observed
    def place(source,target,**kw):
        if source=='banana':assert lifts==[.34,.34]
        placements.append((source,target));return True
    def navigate(pose):visits.append(pose);return {'requested_goal_reached':True}
    ns=dict(bind=lambda ns:None,home=lambda arm:True,move_lift=lambda height:lifts.append(height)or True,
        check_object_in_hand=lambda **kw:False,
        enter_room=lambda *a,**kw:True,save_current_observation=lambda name:None,
        get_robot_position=lambda:([1,2,.23],None,.4),geometry_of=geometry,
        combo27_place=place,navigate_to_pose=navigate)
    exec(compile(ast.Module([fn],[]),'independent-placement-order-test','exec'),ns)
    assert ns['run_combo27']({})is True
    assert placements==[('Red Bull can','round pink plate'),('banana','pink storage box')]
    assert visits==([]if banana_still_visible else[[1.,2.,.4]])


@pytest.mark.parametrize('visible_after,side_reached',[(False,False),(False,True),(True,False),(True,True)])
def test_blocked_drink_approach_tries_public_side_dock_without_relaxing_reach(visible_after,side_reached):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_can_working_pose')
    source={'position':np.array([.82,0.,.68])};fresh={'position':np.array([.82,0.,.68])};calls=[]
    def side(name,observed):calls.append((name,observed));return fresh if side_reached else None
    ns=dict(np=np,math=math,get_robot_position=lambda:([0,0,0],None,0),
        check_object_in_hand=lambda **kw:False,navigate_to_pose=lambda goal:{'success':False},
        combo_query=lambda name:fresh if visible_after else None,combo_small_source_side_dock=side)
    exec(compile(ast.Module([fn],[]),'blocked-drink-side-dock-test','exec'),ns)
    assert (ns['combo_can_working_pose']('Fanta bottle',source)is fresh)is side_reached
    assert calls==[('Fanta bottle',fresh if visible_after else source)]


def test_independent_green_opening_enters_reference_before_generic_view_gates():
    fn=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_fixture')
    events=[]
    def prohibited(*a,**kw):pytest.fail('Independent reference owns opening perception and docking')
    def home(arm):events.append(('home',arm));return True
    def run(stem,namespace):events.append(('reference',stem));return False
    ns=dict(COMBO_GREEN_REFERENCE_OPEN=True,COMBO_FIXTURE_VIEWS={},
        TASKS={'task_31_open_doorA1':('swing_open','green cabinet door',None,0,None)},
        enter_room=lambda *a,**kw:True,home=home,check_object_in_hand=lambda **kw:False,
        combo_dock=prohibited,geometry_of=prohibited,combo_blue_cabinet_view=prohibited,
        run_component=run,open_gripper=lambda **kw:True)
    exec(compile(ast.Module([fn],[]),'independent-green-entry-test','exec'),ns)
    assert ns['combo_fixture']('task_31_open_doorA1','green cabinet door','kitchen')is False
    assert events==[('home',0),('reference','task_31_open_doorA1'),('home',0)]  # Existing failure cleanup remains active.


@pytest.mark.parametrize('distance,opening,enabled,expected',[(.0144,.044,True,True),(.03,.044,True,False),(.0144,.01,True,False),(.0144,.044,False,False)])
def test_drawer_near_contact_admission_requires_observed_jaw_clearance(distance,opening,enabled,expected):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=[n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='align_open_jaws_to_pull_handle'][-1]
    q=Rotation.from_euler('x',90,degrees=True).as_quat()
    joints=np.zeros(20);joints[16:18]=opening
    handle={'points':np.array([[0,-.1,-.017],[0,.1,-.017],[0,-.1,.017],[0,.1,.017]])}
    ns=dict(np=np,math=math,Rotation=Rotation,COMBO_ORIGINAL_ALIGN_PULL_JAWS=lambda *a:False,
        COMBO_ALLOW_DRAWER_LIFT=enabled,get_current_eef_pose=lambda **kw:([0,0,0],q),
        get_current_joint_positions=lambda:joints,to_xyzw=lambda q:q,_log=lambda msg:None)
    exec(compile(ast.Module([fn],[]),'measured-jaw-admission-test','exec'),ns)
    assert ns['align_open_jaws_to_pull_handle']([distance,0,.004],q,handle,0)is expected


@pytest.mark.parametrize('contact,retained,withdrawn',[(False,True,True),(True,False,True),(True,True,False),(True,True,True)])
def test_drawer_payload_requires_contact_and_withdrawal_before_lifting(contact,retained,withdrawn):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_snack_grasp')
    source={'position':np.array([.5,0,.79]),'points':np.array([[.48,0,.78],[.52,0,.79],[.5,-.02,.8],[.5,.02,.8]])}
    events=[]
    def withdraw(*args):events.append('withdraw');return withdrawn
    def lift(**kw):events.append('lift');return True
    ns=dict(np=np,math=math,combo_query=lambda name:source,geometry_of=lambda name:source,
        get_robot_position=lambda:([0,0,.23],None,0),normalize_xy=lambda xy:np.array([1.,0.,0.]),
        horizontal_wxyz=lambda v:[1,0,0,0],rotate_wxyz=lambda *a:[1,0,0,0],
        _approach_vector=lambda q:np.array([1.,0.,0.]),to_xyzw=lambda q:[0,0,0,1],
        to_wxyz=lambda q:[1,0,0,0],open_gripper=lambda **kw:True,move_hand=lambda *a,**kw:True,
        move_grasp_contact_with_feedback=lambda *a:contact,home=lambda arm:True,
        combo_empty_drawer_recovery=lambda arm:True,
        navigate_to=lambda *a,**kw:True,
        close_gripper=lambda **kw:True,check_object_in_hand=lambda **kw:retained,
        get_current_eef_pose=lambda **kw:(source['position'],[0,0,0,1]),
        combo_withdraw_drawer_payload=withdraw,lift_arm=lift)
    exec(compile(ast.Module([fn],[]),'drawer-withdraw-before-lift-test','exec'),ns)
    result=ns['combo_drawer_snack_grasp'](0)
    assert (result is not None)==bool(contact and retained and withdrawn)
    if not contact or not retained:assert events==[]
    elif not withdrawn:assert events==['withdraw']
    else:assert events==['withdraw','lift'] and result['lift_done']


@pytest.mark.parametrize('redock_reached',[True,False])
def test_drawer_grasp_redocks_after_recovery_before_next_contact(redock_reached):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_snack_grasp')
    source={'position':np.array([.5,0,.79]),'points':np.array([[.48,0,.78],[.52,0,.79],[.5,-.02,.8],[.5,.02,.8]])}
    events=[];base=[0.];contacts=[]
    def contact(*args):
        events.append('contact');contacts.append(True)
        assert base[0]==0.
        return len(contacts)>1
    def recover(arm):events.append('retreat');base[0]=-.12;return True
    def dock(name,**kwargs):
        assert name=='snack container'and kwargs['max_rounds']==1
        events.append('redock')
        if redock_reached:base[0]=0.
        return redock_reached
    ns=dict(np=np,math=math,combo_query=lambda name:source,geometry_of=lambda name:source,
        get_robot_position=lambda:([base[0],0,.23],None,0.),normalize_xy=lambda xy:np.array([1.,0,0]),
        horizontal_wxyz=lambda v:[1,0,0,0],rotate_wxyz=lambda *a:[1,0,0,0],
        _approach_vector=lambda q:np.array([1.,0,0]),to_xyzw=lambda q:[0,0,0,1],to_wxyz=lambda q:[1,0,0,0],
        open_gripper=lambda **kw:True,move_hand=lambda *a,**kw:True,
        move_grasp_contact_with_feedback=contact,combo_empty_drawer_recovery=recover,navigate_to=dock,
        close_gripper=lambda **kw:True,check_object_in_hand=lambda **kw:True,
        get_current_eef_pose=lambda **kw:(source['position'],[0,0,0,1]),
        combo_retrace_drawer_entry=lambda *a:True,
        combo_withdraw_drawer_payload=lambda *a:True,lift_arm=lambda **kw:True)
    exec(compile(ast.Module([fn],[]),'drawer-reapproach-before-retry-test','exec'),ns)
    assert (ns['combo_drawer_snack_grasp'](0)is not None)is redock_reached
    assert events==(['contact','retreat','redock','contact']if redock_reached else['contact','retreat','redock'])


@pytest.mark.parametrize('pose_reached,planner_raises,fallback',[(True,False,False),(False,False,True),(False,True,True),(False,'timeout',True),(False,False,False)])
@pytest.mark.parametrize('planner_available',[True,False])
def test_drawer_pregrasp_rejects_bad_plan_and_uses_joint_only_without_planner(pose_reached,planner_raises,fallback,planner_available):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_planned_drawer_pregrasp')
    calls=[]
    def move(*args,**kw):
        calls.append('planned')
        assert kw['allow_lift']is False
        if planner_raises=='timeout':raise TimeoutError('planning timeout')
        if planner_raises:raise ValueError('start state rejected')
        return pose_reached
    def joint(*args,**kw):calls.append('joint');assert kw['include_lift']is False;return fallback
    ns=dict(np=np,math=math,Rotation=Rotation,have=lambda name:planner_available,move_hand=move,
        to_xyzw=lambda q:[0,0,0,1],get_current_eef_pose=lambda **kw:([.5 if pose_reached else .2,0,.8],[0,0,0,1]),
        try_move_to=joint,_log=lambda msg:None)
    exec(compile(ast.Module([fn],[]),'planned-drawer-pregrasp-test','exec'),ns)
    assert ns['combo_planned_drawer_pregrasp']([.5,0,.8],[1,0,0,0],0)is (pose_reached if planner_available else fallback)
    assert calls==(['planned']if planner_available else['joint'])


@pytest.mark.parametrize('side_clipped',[False,True])
def test_receiving_cabinet_reframes_lateral_crop_but_allows_visible_tall_cabinet(side_clipped):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_open_cabinet_geometry')
    mask=np.zeros((8,8),bool);mask[:4,:4 if side_clipped else 0]=True
    if not side_clipped:mask[:4,2:6]=True
    points=np.array([[x,y,z]for x in(0,.4)for y in(0,.3)for z in(0,.4)]*2)
    projections=[]
    def project(*a,**kw):projections.append(kw['mask']);return points.mean(0),[1,0,0,0],[.4,.3,.4],points,None
    ns=dict(np=np,get_env_observation=lambda:(np.zeros((8,8,3)),None),
        select_visible_mask=lambda *a,**kw:mask,segment_sam3_text_prompt=lambda *a:[],
        get_object_pose=project,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([fn],[]),'cabinet-lateral-framing-test','exec'),ns)
    assert (ns['combo_open_cabinet_geometry']()is not None)is (not side_clipped)
    assert bool(projections)is (not side_clipped)

@pytest.mark.parametrize('retained',[False,True])
def test_receiving_search_changes_heading_locally_and_checks_payload(retained):
    import math
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_receiving_cabinet_local_view')
    target={'name':'public cabinet geometry'};queries=iter([None,target]);goals=[]
    ns=dict(math=math,combo_query=lambda name:next(queries),get_robot_position=lambda:([1,2,.23],None,.4),
        navigate_to_pose=lambda goal:goals.append(goal)or {'requested_goal_reached':True},
        check_object_in_hand=lambda **kw:retained,save_current_observation=lambda name:None)
    exec(compile(ast.Module([fn],[]),'local-cabinet-view-test','exec'),ns)
    assert (ns['combo_receiving_cabinet_local_view']({'arm':0})is target)is retained
    assert goals==[[1.,2.,.4+math.pi/12]]

@pytest.mark.parametrize('fresh_identity',['missing','same','different'])
def test_cabinet_delivery_retains_verified_public_geometry_when_close_view_fails(fresh_identity):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_deliver')
    reference={'position':np.array([.5,0,1]),'points':np.ones((12,3))}
    fresh=None if fresh_identity=='missing'else {'position':np.array([.5 if fresh_identity=='same'else 2.,0,1]),'points':np.zeros((12,3))}
    placements=[]
    ns=dict(np=np,combo_compact_carry=lambda held:True,combo_dock=lambda *a,**kw:True,
        check_object_in_hand=lambda **kw:True,navigate_relative=lambda **kw:{'success':True},
        save_current_observation=lambda name:None,combo_receiving_cabinet_local_view=lambda held:reference,
        navigate_to=lambda *a,**kw:True,combo_query=lambda name:fresh,
        receiving_floor=lambda *a,**kw:(np.zeros(3),.8),get_current_eef_pose=lambda **kw:([.5,0,1],[0,0,0,1]),
        to_wxyz=lambda q:[1,0,0,0],place_held=lambda held,source,points,**kw:placements.append(points)or True,
        home=lambda arm:True)
    exec(compile(ast.Module([fn],[]),'verified-cabinet-memory-test','exec'),ns)
    assert ns['combo_deliver']({'arm':0,'source_geometry':{}},'open cabinet next to microwave','kitchen',inside=True)
    assert placements[0]is (fresh['points']if fresh_identity=='same'else reference['points'])


@pytest.mark.parametrize('name',['green cabinet door','green cabinet door handle','orange cup'])
def test_green_reference_uses_qualified_public_cabinet_geometry(name):
    from scripts.manual.build_public_combo_programs import GREEN_REFERENCE_DISPATCH
    calls=[]
    def original(name,support_name=None):calls.append(('original',name,support_name));return 'original'
    def qualified(name,support_name=None):calls.append(('qualified',name,support_name));return 'qualified'
    ns=dict(_validated_green_geometry_of=original,combo_geometry_with_handle=qualified,run_component=lambda *a:False,
        _validated_green_observe_door=lambda *a,**kw:None)
    exec(GREEN_REFERENCE_DISPATCH,ns)
    expected='qualified' if name.startswith('green cabinet door') else 'original'
    assert ns['_validated_green_geometry_of'](name,support_name='surface')==expected
    assert calls==[(expected,name,'surface')]


@pytest.mark.parametrize('working_pose_ok',[False,True])
def test_drink_pick_reuses_arrival_but_requires_fresh_working_pose(working_pose_ok):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef) and n.name=='combo_pick')
    events=[];source={'position':np.array([.5,0,.8])};held={'arm':0,'lift_done':True}
    def working(name,observed):
        assert observed is source
        events.append('working')
        return source if working_pose_ok else None
    def grasp(*args,**kw):events.append('grasp');return held
    ns=dict(np=np,combo_query=lambda name:events.append('fresh')or source,
        get_room_context=lambda:{'current_room':'living_room'},
        combo_dock=lambda *a,**kw:pytest.fail('Repeated generic docking after verified arrival'),
        combo_can_working_pose=working,_open_top_grasp=grasp,
        check_object_in_hand=lambda **kw:True,get_current_joint_positions=lambda:[0,0,0,.34])
    exec(compile(ast.Module([fn],[]),'reuse-arrival-test','exec'),ns)
    assert (ns['combo_pick']('Fanta bottle','living_room',already_docked=True)is held)is working_pose_ok
    assert events==(['fresh','working','grasp']if working_pose_ok else ['fresh','working'])


def test_compact_carry_skips_already_satisfied_phase():
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
        check_object_in_hand=lambda **kw:True,get_robot_position=lambda:([0,0,.23],None,0.),
        get_current_eef_pose=lambda **kw:(np.array([.35,.23,.85]),np.array([0.,0.,0.,1.])),
        move_hand=lambda *a,**kw:pytest.fail('No redundant Cartesian plan at satisfied carry pose'))
    exec(compile(ast.Module([fn],[]),'carry-noop-test','exec'),ns)
    assert ns['combo_compact_carry']({'arm':0})is True


@pytest.mark.parametrize('name,room',[('biscuit box','kitchen'),('Fanta bottle','bedroom')])
@pytest.mark.parametrize('fresh_visible',[True,False])
def test_pick_refreshes_after_leaving_high_search_pose(name,room,fresh_visible):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_pick')
    events=[];old={'position':np.array([.5,0,1.])};fresh=dict(old);held={'arm':0,'lift_done':True}
    def query(name):
        events.append('query')
        return (fresh if fresh_visible else None) if 'lower' in events else old if name=='biscuit box'else None
    def lower(height):assert height==(.20 if name=='biscuit box' else .34);events.append('lower');return True
    def working(name,source):assert source is fresh;events.append('working');return source
    def grasp(*a,**kw):events.append('grasp');return held
    ns=dict(np=np,combo_query=query,get_room_context=lambda:{'current_room':room},
        get_current_joint_positions=lambda:[0,0,0,.46],
        combo_dock=lambda *a,**kw:True,move_lift=lower,check_object_in_hand=lambda **kw:'grasp'in events,
        combo_can_working_pose=working,_open_top_grasp=grasp,combo_biscuit_side_grasp=lambda arm:None,
        combo_biscuit_working_height=lambda source,arm:source is fresh,
        save_current_observation=lambda *a:None)
    exec(compile(ast.Module([fn],[]),'biscuit-search-height-test','exec'),ns)
    assert (ns['combo_pick'](name,room)is held)is fresh_visible
    assert events[:4]==['query','query','lower','query']
    assert ('grasp'in events)is fresh_visible


@pytest.mark.parametrize('handle_available',[True,False])
def test_brown_panel_selects_complete_vertical_face_over_fragment_and_roof(handle_available):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_brown_cabinet_panel')
    full=np.array([[.5,y,z]for y in np.linspace(-.2,.2,20)for z in np.linspace(.8,1.1,8)])
    fragment=full[full[:,1]>.06]
    roof=np.array([[x,y,1.1]for x in np.linspace(.5,.8,20)for y in np.linspace(-.2,.2,8)])
    remote=full+np.array([.12,0,0])
    clouds=[fragment,roof,remote,full];rgb=np.zeros((4,4,3),dtype=np.uint8);requests=[]
    masks=[np.full((4,4),i+1,dtype=np.uint8)for i in range(4)]
    # Distinct masks all have enough pixels for the real gate.
    rgb=np.zeros((8,8,3),dtype=np.uint8)
    masks=[]
    for i in range(4):
        mask=np.ones((8,8),dtype=bool);mask[i,0]=False;masks.append(mask)
    def pose(name,**kw):
        index=next(i for i,m in enumerate(masks)if np.array_equal(kw['mask'],m))
        requests.append(index);cloud=clouds[index]
        return np.median(cloud,axis=0),[1,0,0,0],np.ptp(cloud,axis=0),cloud,None
    ns=dict(np=np,COMBO_ORIGINAL_GEOMETRY=lambda name:({'points':np.array([[.49,.15,.95]]*4)}if handle_available else None),
        get_env_observation=lambda:(rgb,None),segment_sam3_text_prompt=lambda *a:[{'mask':m,'score':.9-.1*i}for i,m in enumerate(masks)],
        get_object_pose=pose,combo_vertical_door_front=lambda panel,*a:panel,get_robot_position=lambda:([0,0,0],None,0.))
    exec(compile(ast.Module([fn],[]),'brown-complete-face-test','exec'),ns)
    result=ns['combo_brown_cabinet_panel']()
    if handle_available:assert np.array_equal(result['points'],full)
    else:assert result is None and not requests


@pytest.mark.parametrize('held',[True,False])
def test_compact_carry_verifies_pose_and_retention_after_controller_false(held):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    actual=np.array([.35,.23,.80]);q=np.array([0.,0.,0.,1.]);moves=[]
    def move(target,**kwargs):
        nonlocal actual
        actual=np.asarray(target[0])+np.array([.005,0,0]);moves.append(target)
        return False
    ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
        check_object_in_hand=lambda **kw:True if not moves else held,
        get_robot_position=lambda:([0,0,.23],None,0.),get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),move_hand=move)
    exec(compile(ast.Module([fn],[]),'carry-measured-controller-false-test','exec'),ns)
    assert ns['combo_compact_carry']({'arm':0})is held
    assert moves


@pytest.mark.parametrize('bias,correctable',[(.021,True),(.05,False)])
def test_carry_corrects_small_tracking_bias_once_without_relaxing_final_pose(bias,correctable):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    actual=np.array([.35,.23,.80]);q=np.array([0.,0.,0.,1.]);commands=[]
    def move(target,**kwargs):
        nonlocal actual
        commands.append(np.asarray(target[0]).copy())
        actual=np.asarray(target[0])+np.array([bias,0,0])
        return False
    ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
        check_object_in_hand=lambda **kw:True,get_robot_position=lambda:([0,0,.23],None,0.),
        get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),move_hand=move)
    exec(compile(ast.Module([fn],[]),'bounded-carry-bias-feedback-test','exec'),ns)
    assert ns['combo_compact_carry']({'arm':0})is correctable
    if correctable:
        assert len(commands)==2
        assert np.allclose(commands[0],[.35,.23,.85])
        assert np.allclose(commands[1],[.35-bias,.23,.85])
        assert np.allclose(actual,[.35,.23,.85])
    else:assert len(commands)==1


@pytest.mark.parametrize('scale,accepted',[(1.,True),(.4,False),(2.,False)])
def test_banana_shape_refresh_rejects_cropped_or_wrong_scale_cloud(scale,accepted):
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_shape_complete')
    cloud=np.array([[x,y,z]for x in np.linspace(-.1,.1,20)for y in(-.015,.015)for z in(0.,.02)])
    after=Rotation.from_euler('xyz',[30,60,90],degrees=True).apply(cloud*scale)+[1,2,3]
    ns={'np':np};exec(compile(ast.Module([fn],[]),'banana-shape-coverage-test','exec'),ns)
    assert ns['combo27_shape_complete']({'points':cloud},{'points':after})is accepted


@pytest.mark.parametrize('loaded,reached',[(False,True),(False,False),(True,True)])
def test_empty_drawer_recovery_clears_furniture_before_home(loaded,reached):
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_empty_drawer_recovery')
    events=[]
    def retreat(**kwargs):assert kwargs=={'forward_m':-.12};events.append('retreat');return {'success':reached}
    ns=dict(check_object_in_hand=lambda **kw:loaded,navigate_relative=retreat,
        home=lambda arm:events.append(('home',arm))or True)
    exec(compile(ast.Module([fn],[]),'drawer-empty-recovery-test','exec'),ns)
    assert ns['combo_empty_drawer_recovery'](1)is (not loaded and reached)
    assert events==([]if loaded else ['retreat',('home',1)]if reached else ['retreat'])


@pytest.mark.parametrize('name',['snack container','apple'])
@pytest.mark.parametrize('contact_reached',[True,False])
@pytest.mark.parametrize('stage_reached',[True,False])
def test_drawer_payload_pregrasp_clears_low_apple_lip_and_keeps_tall_snack_level(name,contact_reached,stage_reached):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_drawer_snack_grasp')
    source={'position':np.array([.5,0,.79]),'points':np.array([[.48,0,.78],[.52,0,.79],[.5,-.02,.80],[.5,.02,.80]])}
    targets=[]
    def rotate(q,axis,angle):
        return (Rotation.from_rotvec(np.asarray(axis)*angle)*Rotation.from_quat(np.asarray(q)[[1,2,3,0]])).as_quat()[[3,0,1,2]]
    def approach(q):return Rotation.from_quat(np.asarray(q)[[1,2,3,0]]).apply([1.,0,0])
    events=[]
    def move(pose,**kw):targets.append(pose[0]);events.append('stage');return stage_reached
    def base_contact(*args,**kwargs):
        assert kwargs==dict(require_contact=False,step_m=.02,maximum_distance=.22)
        events.append('base_contact');return contact_reached
    ns=dict(np=np,math=math,combo_query=lambda name:source,geometry_of=lambda name:source,
        combo_grasp_geometry=lambda name:source,
        get_robot_position=lambda:([0,0,.23],None,0.),normalize_xy=lambda x:np.array([1.,0,0]),
        horizontal_wxyz=lambda v:[1.,0,0,0],rotate_wxyz=rotate,_approach_vector=approach,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],
        open_gripper=lambda **kw:True,move_hand=move,
        move_grasp_contact_with_feedback=lambda *a:events.append('arm_contact')or contact_reached,
        move_tcp_with_checked_base=base_contact,combo_empty_drawer_recovery=lambda arm:False,
        close_gripper=lambda **kw:events.append('close')or True,check_object_in_hand=lambda **kw:True,
        get_current_eef_pose=lambda **kw:(source['position'],[0.,0,0,1]),
        combo_retrace_drawer_entry=lambda *a:True,
        combo_withdraw_drawer_payload=lambda *a:True,lift_arm=lambda **kw:True)
    exec(compile(ast.Module([fn],[]),'drawer-level-pregrasp-test','exec'),ns)
    assert (ns['combo_drawer_snack_grasp'](0,name=name)is not None)is (stage_reached and contact_reached)
    assert events==['stage']+(['arm_contact']if stage_reached else [])+(['close']if stage_reached and contact_reached else [])
    assert len(targets)==1
    contact_z=(source['position'][2]if name=='apple'else max(source['position'][2],float(np.percentile(source['points'][:,2],95))-.004))
    if name=='apple':
        assert targets[0][2]==pytest.approx(contact_z+.18*math.sin(math.radians(55.)))
        assert targets[0][0]==pytest.approx(.5-.18*math.cos(math.radians(55.)))
        assert targets[0][2]>float(source['points'][:,2].max())+.10
    else:
        assert targets[0][2]==pytest.approx(contact_z)
        assert targets[0][0]==pytest.approx(.42)


@pytest.mark.parametrize('stem,family,expected',[('task_35_open_microwaveA','swing_open',68.),('task_40_close_microwaveA','swing_close',100.)])
def test_microwave_reference_uses_composition_opening_margin_only(stem,family,expected):
    from scripts.manual.build_public_combo_programs import MICROWAVE_REFERENCE_DISPATCH
    ns=dict(run_component=lambda *a:False,_validated_microwave_observe_door=lambda *a,**kw:None,
        _validated_microwave_reobserve_swing_door=lambda *a:None,
        _validated_microwave__stage_door_pregrasp=lambda *a,**kw:(False,False),
        _validated_microwave_current_articulation_observation=lambda *a,**kw:None,
        _validated_microwave__degrees=lambda spec,stem:90. if spec[0]=='swing_open' else 100.)
    exec(MICROWAVE_REFERENCE_DISPATCH,ns)
    assert ns['_validated_microwave__degrees']((family,'microwave door'),stem)==expected


def test_apple_tabletop_uses_extraction_before_lift_without_double_withdrawal():
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_tabletop_place')
    source={'position':np.array([.5,.1,.8]),'points':np.array([[.48,.08,.78],[.52,.12,.82]])}
    fixture={'points':np.array([[.4,0,.84],[.6,.2,.84]])};target=dict(source);events=[]
    held={'arm':1,'source_geometry':source,'lift_done':True,'drawer_withdrawn':True}
    def extract(arm,name):assert name=='apple';events.append('extract');return held
    def place(h,*a,**kw):assert h is held;events.append('place');return True
    ns=dict(np=np,math=math,combo_query=lambda name:source if name=='apple'else target,
        get_robot_position=lambda:([0,0,0],None,0.),geometry_of=lambda name:fixture,
        combo_drawer_snack_grasp=extract,combo_apple_landing_target=lambda *a:np.zeros(3),
        check_object_in_hand=lambda arm:False,
        save_current_observation=lambda *a:None,place_held=place,home=lambda arm:events.append(('home',arm))or True,
        combo_withdraw_drawer_payload=lambda *a:pytest.fail('Already withdrawn before lifting'),
        lift_arm=lambda **kw:pytest.fail('Extraction already completed lift'))
    exec(compile(ast.Module([fn],[]),'apple-extraction-order-test','exec'),ns)
    assert ns['combo_tabletop_place']('apple','pink plate')is True
    assert events==['extract','place',('home',1)]


@pytest.mark.parametrize('repeated_timeout,retained',[(False,True),(True,True),(False,False)])
def test_carry_planning_timeout_has_one_bounded_collision_planned_subdivision(repeated_timeout,retained):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    actual=np.array([.35,.23,.75]);q=np.array([0.,0,0,1.]);calls=[]
    def move(pose,**kw):
        nonlocal actual
        calls.append(np.asarray(pose[0]).copy())
        if len(calls)==1 or repeated_timeout:raise TimeoutError('planning limit')
        actual=np.asarray(pose[0]).copy();return True
    ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
        check_object_in_hand=lambda **kw:True if not calls else retained,
        get_robot_position=lambda:([0,0,.23],None,0.),get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),move_hand=move)
    exec(compile(ast.Module([fn],[]),'carry-timeout-subdivision-test','exec'),ns)
    assert bool(ns['combo_compact_carry']({'arm':0}))is (retained and not repeated_timeout)
    if not retained:assert len(calls)==1
    elif repeated_timeout:assert len(calls)==2
    else:
        assert len(calls)==3
        assert np.allclose(calls[1],[.35,.23,.80])
        assert np.allclose(calls[2],calls[0])


@pytest.mark.parametrize('visible,loaded,reframed',[(True,False,True),(False,True,True),(False,False,False),(False,False,True)])
def test_green_reference_reframes_only_after_failed_empty_hand_observation(visible,loaded,reframed):
    from scripts.manual.build_public_combo_programs import GREEN_REFERENCE_DISPATCH
    calls=[];scene=object()
    def observe(*a,**kw):
        calls.append('observe')
        return scene if visible or calls.count('observe')>1 else None
    ns=dict(run_component=lambda *a:False,_validated_green_observe_door=observe,
        _validated_green_geometry_of=lambda *a,**kw:None,check_object_in_hand=lambda **kw:loaded,
        combo_blue_cabinet_view=lambda:calls.append('reframe')or reframed,
        navigate_relative=lambda **kw:{'success':False},save_current_observation=lambda *a:None)
    exec(GREEN_REFERENCE_DISPATCH,ns)
    assert (ns['_validated_green_observe_door']('green cabinet door',closer=True)is scene)is (visible or (not loaded and reframed))
    assert calls.count('reframe')==int(not visible and not loaded)
    assert calls.count('observe')==1+int(not visible and not loaded and reframed)


@pytest.mark.parametrize('visible,loaded,height,lift_ok',[(True,False,.34,True),(False,True,.34,True),(False,False,.10,True),(False,False,.34,False),(False,False,.34,True)])
def test_brown_failed_observation_reframes_once_only_with_empty_hands(visible,loaded,height,lift_ok):
    import numpy as np
    from scripts.manual.build_public_combo_programs import BROWN_REFERENCE_VIEW_DISPATCH
    calls=[];scene=object()
    def observe(name,closer=False):
        calls.append('observe')
        return scene if visible or calls.count('observe')>1 else None
    def lift(value):
        calls.append(('lift',value));return lift_ok
    ns=dict(np=np,_validated_brown_observe_door=observe,
        check_object_in_hand=lambda **kw:loaded,get_current_joint_positions=lambda:[0,0,0,height],
        move_lift=lift,save_current_observation=lambda *a:calls.append('save'))
    exec(BROWN_REFERENCE_VIEW_DISPATCH,ns)
    eligible=not visible and not loaded and height>=.15
    result=ns['_validated_brown_observe_door']('brown cabinet door',closer=True)
    assert (result is scene)is (visible or eligible and lift_ok)
    assert len([x for x in calls if isinstance(x,tuple)])==int(eligible)
    if eligible:
        assert ('lift',pytest.approx(height-.10))in calls
        ns['_validated_brown_observe_door']('brown cabinet door')
        assert len([x for x in calls if isinstance(x,tuple)])==1


@pytest.mark.parametrize('loaded,tcp_z,lift_ok,planned',[(True,.912,True,True),(False,1.032,True,True),(False,.912,False,True),(False,.912,True,False),(False,.912,True,True)])
def test_brown_failed_home_staging_restores_measured_height_before_public_replan(loaded,tcp_z,lift_ok,planned):
    import numpy as np
    from scripts.manual.build_public_combo_programs import BROWN_REFERENCE_STAGING_DISPATCH
    fn=next(n for n in ast.parse(BROWN_REFERENCE_STAGING_DISPATCH).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_brown_retry_staging_height')
    events=[]
    def lift(height):events.append(('lift',height));return lift_ok
    def move(pose,**kw):
        assert kw==dict(arm=0,allow_lift=True)
        assert np.allclose(pose[0],[.5,0,1.032]);events.append('plan');return planned
    ns=dict(np=np,check_object_in_hand=lambda **kw:loaded,
        get_current_eef_pose=lambda **kw:([.3,.2,tcp_z],[0,0,0,1]),
        get_current_joint_positions=lambda:[0,0,0,.18],move_lift=lift,
        move_hand=move,to_xyzw=lambda q:q)
    exec(compile(ast.Module([fn],[]),'brown-height-retry-test','exec'),ns)
    eligible=not loaded and tcp_z<1.
    assert ns['combo_brown_retry_staging_height']([.5,0,1.032],[1,0,0,0],0)is (eligible and lift_ok and planned)
    if eligible:
        assert events[0]==('lift',pytest.approx(.30))
        assert ('plan'in events)is lift_ok
    else:assert events==[]


@pytest.mark.parametrize('rise,complete,visible',[(0.,True,True),(.08,True,True),(.08,False,True),(.08,True,False)])
def test_combo27_can_plate_reanchors_only_comparable_lifted_public_shape(rise,complete,visible):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    original={'position':np.array([.5,0,.8]),'points':np.full((16,3),.8)}
    elevated={**original,'points':original['points']+np.array([0,0,rise])}
    destination={'position':np.array([.5,.1,.8]),'points':np.zeros((16,3))}
    observations=iter([original,elevated if visible else None]);held={'arm':1,'lift_done':True,'source_geometry':original};placed=[]
    def place(actual,shape,points,**kw):
        assert actual is held
        assert shape is (elevated if visible and complete else original)
        assert np.allclose(kw['target_center'],[.51,.12])
        if visible and complete:
            assert np.allclose(actual['grasp'][0],[.5,0,.9])
            assert np.allclose(actual['grasp'][1],[1,0,0,0])
        placed.append(True);return True
    ns=dict(np=np,math=math,get_robot_position=lambda:([0,0,0],None,0.),
        navigate_to=lambda *a,**kw:True,geometry_of=lambda name:next(observations),
        _open_top_grasp=lambda *a,**kw:held,check_object_in_hand=lambda **kw:True,
        get_current_eef_pose=lambda **kw:([.5,0,.9],[0,0,0,1]),
        combo27_shape_complete=lambda *a:complete,combo27_nearer_bin_target=lambda source,destination,centre,base:centre,combo27_bin_release_target=lambda *a:(np.array([.51,.12]),.8),
        save_current_observation=lambda *a:None,place_held=place,home=lambda arm:True,_log=lambda text:None)
    exec(compile(ast.Module([fn],[]),'can-postlift-shape-test','exec'),ns)
    expected=not visible or rise>=.03
    assert ns['combo27_place']('Red Bull can','round pink plate',destination=destination)is expected
    assert bool(placed)is expected


@pytest.mark.parametrize('retreat_ok,retained,visible_after',[(False,True,True),(True,False,True),(True,True,True),(True,True,False)])
def test_receiving_cabinet_all_blocked_turns_get_one_checked_retreat(retreat_ok,retained,visible_after):
    import math
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_receiving_cabinet_local_view')
    target=object();goals=[];retreats=[];base=[1.,2.,.23]
    def query(name):return target if retreats and retreat_ok and visible_after else None
    def retreat(**kw):
        assert kw=={'forward_m':-.20};retreats.append(kw)
        if retreat_ok:base[0]-=.20
        return {'success':retreat_ok}
    ns=dict(math=math,combo_query=query,get_robot_position=lambda:(base.copy(),None,0.),
        navigate_to_pose=lambda goal:goals.append(goal)or {'requested_goal_reached':False},
        check_object_in_hand=lambda **kw:retained if retreats else True,
        navigate_relative=retreat,save_current_observation=lambda name:None)
    exec(compile(ast.Module([fn],[]),'cabinet-blocked-turn-retreat-test','exec'),ns)
    assert (ns['combo_receiving_cabinet_local_view']({'arm':0})is target)is (retreat_ok and retained and visible_after)
    assert len(retreats)==1
    assert len(goals)==(16 if retreat_ok and retained and not visible_after else 8)
    if len(goals)==16:assert all(goal[0]==pytest.approx(.8)for goal in goals[8:])


@pytest.mark.parametrize('point,yaw,reached,expected', [([1.,1.,1.],0.,True,True),([1.,1.,1.],0.,False,False),([1.,1.,1.],.7853981633974483,False,True),([4.,0.,1.],0.,True,False),([float('nan'),1.,1.],0.,True,False)])
def test_microwave_public_body_heading_keeps_base_xy(point,yaw,reached,expected):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_microwave_centre_view')
    goals=[]
    ns=dict(np=np,math=math,get_robot_position=lambda:([0.,0.,.23],None,yaw),
        navigate_relative=lambda **kw:goals.append(kw)or {'success':reached})
    exec(compile(ast.Module([fn],[]),'microwave-centre-camera-test','exec'),ns)
    assert ns['combo_microwave_centre_view']({'position':point})is expected
    if goals:assert goals==[{'delta_yaw':pytest.approx(math.pi/4)}]
    else:assert yaw!=0. or point[0]>3. or not math.isfinite(point[0])


@pytest.mark.parametrize('name,success,mode,expected', [('Fanta bottle',True,'bilateral',True),('Fanta bottle',True,'unilateral',False),('Fanta bottle',True,'unknown',False),('Fanta bottle',True,None,False),('Fanta bottle',False,'bilateral',False),('snack container',True,'unilateral',True)])
def test_long_can_transport_requires_public_bilateral_postlift_contact(name,success,mode,expected):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_transport_grasp_accepted')
    ns={};exec(compile(ast.Module([fn],[]),'can-public-contact-mode-test','exec'),ns)
    assert ns['combo_transport_grasp_accepted'](name,{'success':success,'contact_mode_after_lift':mode})is expected


def test_fanta_unilateral_atomic_success_recovers_then_accepts_next_bilateral_candidate():
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    tree=ast.parse(compile_program('combo_30',SOURCE))
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ('_open_top_grasp','combo_transport_grasp_accepted')]
    modes=iter(['unilateral','bilateral']);events=[]
    geometry={'position':np.array([.5,0,.8]),'points':np.array([[.48,-.02,.76],[.52,.02,.84]])}
    def atomic(*args,**kw):
        mode=next(modes);events.append(('grasp',mode))
        return {'success':True,'gripper_closed':True,'contact_mode_after_lift':mode}
    def recover(result,arm,height):
        events.append(('recover',result['contact_mode_after_lift']));return True
    ns=dict(np=np,math=math,Rotation=Rotation,RECOVER_GRASP_FAILURE=True,
        _prepare_bowl_working_height=lambda *a:True,have=lambda name:name=='grasp_object',
        geometry_of=lambda name:geometry,get_robot_position=lambda:([0,0,.23],None,0.),
        normalize_xy=lambda v:np.array([1.,0,0]),topdown_for_points=lambda *a:np.array([1.,0,0,0]),
        cup_top_tilts=lambda vertical,forward:[vertical,vertical],
        combo_grasp_wrists=lambda name,vertical,forward:[vertical,vertical],
        _approach_vector=lambda q:np.array([1.,0,0]),to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        _can_fixed_lift_grasp=lambda name:False,grasp_object=atomic,_recover_free_grasp=recover)
    exec(compile(ast.Module(nodes,[]),'fanta-contact-recovery-integration-test','exec'),ns)
    held=ns['_open_top_grasp']('Fanta bottle',0)
    assert held['arm']==0 and held['lift_done']
    assert events==[('grasp','unilateral'),('recover','unilateral'),('grasp','bilateral')]


@pytest.mark.parametrize('thickness,success_attempt,tilt',[(.04,0,0.),(.04,1,90.),(.04,None,60.),(.15,None,0.)])
def test_biscuit_side_pinch_tracks_observed_thin_axis_and_clear_pregrasp(thickness,success_attempt,tilt):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_side_grasp')
    orientation=Rotation.from_euler('x',tilt,degrees=True)
    cloud=orientation.apply(np.array([[x,y,z]for x in(-.115,.115)for y in(-.05,.05)for z in(-thickness/2,thickness/2)]*3))+[.5,0,.85]
    source={'position':np.array([.5,0,.85]),'points':cloud};attempts=[]
    def fixed(pre,grasp,name,arm,geometry,**kw):
        assert geometry is source and kw['geometry_query']is query
        assert np.allclose(pre[0],grasp[0]-np.array([.175,0,0]))
        assert np.allclose(grasp[0],[.5,0,.85])
        rotation=Rotation.from_quat(np.asarray(grasp[1])[[1,2,3,0]])
        assert np.allclose(rotation.apply([1,0,0]),[1,0,0])
        assert abs(float(rotation.apply([0,1,0])@orientation.apply([0,0,1])))==pytest.approx(1.)
        index=len(attempts);attempts.append(arm)
        return ({'arm':arm,'lift_done':True}if index==success_attempt else None),{}
    def query(name):assert name=='biscuit box';return source
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:False,combo_query=query,
        get_robot_position=lambda:([0,0,.23],None,0.),normalize_xy=lambda v:np.array([1.,0,0]),
        _fixed_lift_grasp_attempt=fixed)
    exec(compile(ast.Module([fn],[]),'flat-biscuit-side-grasp-test','exec'),ns)
    held=ns['combo_biscuit_side_grasp'](0)
    assert (held is not None)is (success_attempt is not None)
    assert attempts==([]if thickness>.06 else[0]if success_attempt==0 else[0,1])
    if held is not None:assert held['arm']==success_attempt


@pytest.mark.parametrize('enabled,loaded',[(False,False),(True,False),(False,True),(True,True)])
def test_drawer_precontact_can_plan_carriage_only_when_enabled_and_empty(enabled,loaded):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_planned_drawer_pregrasp')
    calls=[]
    ns=dict(np=np,math=math,Rotation=Rotation,COMBO_ALLOW_DRAWER_LIFT=enabled,
        have=lambda name:True,check_object_in_hand=lambda **kw:loaded,
        move_hand=lambda pose,**kw:calls.append(kw)or True,to_xyzw=lambda q:[0,0,0,1],
        get_current_eef_pose=lambda **kw:([.5,0,.83],[0,0,0,1]),_log=lambda message:None)
    exec(compile(ast.Module([fn],[]),'drawer-carriage-planning-test','exec'),ns)
    assert ns['combo_planned_drawer_pregrasp']([.5,0,.83],[1,0,0,0],0)
    assert calls==[{'arm':0,'allow_lift':enabled and not loaded}]

@pytest.mark.parametrize('first_result',['missing','furniture','nonfinite'])
def test_combo_drink_search_can_uses_energy_drink_alias_with_observed_size_gate(first_result):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_34',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_query')
    calls=[]
    def geometry(prompt):
        calls.append(prompt)
        if prompt=='energy drink can':return {'points':np.array([[0.,0.,0.],[.04,.04,.12]]),'name':prompt}
        if first_result=='missing':return None
        if first_result=='furniture':return {'points':np.array([[0.,0.,0.],[.8,.3,.1]])}
        return {'points':np.array([[0.,0.,0.],[np.nan,.03,.1]])}
    ns=dict(np=np,geometry_of=geometry,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([fn],[]),'combo-drink-alias-test','exec'),ns)
    result=ns['combo_query']('Red Bull can')
    assert calls==['Red Bull can','redbull can','energy drink can']
    assert result['name']=='Red Bull can'
    assert ns['_PERCEPTION_LABELS']['Red Bull can']=='energy drink can'

@pytest.mark.parametrize('colour,task',[('green','combo_33')])
def test_cabinet_height_wrapper_preserves_reference_caller_options(colour,task):
    import numpy as np
    tree=ast.parse(compile_program(task,SOURCE))
    name=f'_validated_{colour}_swing_door'
    fn=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==name][-1]
    original=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==name][0]
    option_names=[a.arg for a in original.args.args if a.arg.startswith(('opening_','closing_'))]
    assert 'opening_view_recovery' in option_names
    options={key:True for key in option_names}
    calls=[]
    observed=({'points':np.array([[0.,0.,.9]])},{'points':np.array([[0.,0.,1.]])})
    def swing(*args,**kwargs):calls.append(kwargs);return True
    ns={'np':np,f'COMBO_{colour.upper()}_REFERENCE_SWING':swing,
        'check_object_in_hand':lambda **kw:False,'get_current_eef_pose':lambda **kw:([0.,0.,1.],None),
        'get_current_joint_positions':lambda:[0.,0.,0.,.2]}
    exec(compile(ast.Module([fn],[]),'cabinet-original-call-options','exec'),ns)
    assert ns[name](f'{colour} cabinet door',65.,observed=observed,**options)
    assert all(calls[0][key] is True for key in option_names)
    assert calls[0]['observed'] is observed

@pytest.mark.parametrize('visible,loaded,moved',[(True,False,True),(False,True,True),(False,False,False),(False,False,True)])
def test_microwave_cropped_postdock_view_has_one_checked_empty_hand_retreat(visible,loaded,moved):
    from scripts.manual.build_public_combo_programs import MICROWAVE_REFERENCE_DISPATCH
    fn=next(n for n in ast.parse(MICROWAVE_REFERENCE_DISPATCH).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_microwave_observe_door')
    observations=[];motions=[];pair=({'panel':True},{'handle':True})
    def observe(*args,**kw):
        observations.append(kw)
        return pair if visible or len(observations)>1 else None
    def retreat(**kw):motions.append(kw);return {'success':moved}
    ns=dict(COMBO_REFERENCE_MICROWAVE_OBSERVE=observe,COMBO_MICROWAVE_WIDER_VIEW_USED=False,
        check_object_in_hand=lambda **kw:loaded,navigate_relative=retreat,save_current_observation=lambda *a:None)
    exec(compile(ast.Module([fn],[]),'microwave-cropped-view-test','exec'),ns)
    result=ns[fn.name]('microwave door')
    assert (result is pair)is (visible or (not loaded and moved))
    assert len(motions)==(0 if visible or loaded else 1)
    if motions:
        assert motions==[{'forward_m':-.20}]
        ns['COMBO_REFERENCE_MICROWAVE_OBSERVE']=lambda *a,**kw:None
        assert ns[fn.name]('microwave door')is None
        assert len(motions)==1


@pytest.mark.parametrize('planned,retained,offset,expected',[
    (True,True,0.,True),(False,True,0.,False),
    (True,False,0.,False),(True,True,.03,False)])
def test_apple_reverse_entry_requires_planned_motion_measured_pose_and_contact(planned,retained,offset,expected):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_25',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_retrace_drawer_entry')
    target=np.array([.4,0.,.95]);calls=[]
    def move(pose,**kwargs):
        assert kwargs=={'arm':0,'allow_lift':False}
        assert np.allclose(pose[0],target)
        calls.append(pose);return planned
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:retained,
        move_hand=move,to_xyzw=lambda q:[0.,0.,0.,1.],
        get_current_eef_pose=lambda **kw:(target+[offset,0.,0.],[0.,0.,0.,1.]))
    exec(compile(ast.Module([fn],[]),'public-apple-reverse-entry','exec'),ns)
    assert ns['combo_retrace_drawer_entry']({'arm':0},target,[1.,0.,0.,0.])is expected
    assert len(calls)==int(retained)


@pytest.mark.parametrize('angle',[0.,.7])
@pytest.mark.parametrize('too_large',[False,True])
def test_nearer_banana_release_preserves_full_footprint_margin(angle,too_large):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_27',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo27_nearer_bin_target')
    x,y=np.meshgrid(np.linspace(-.15,.15,21),np.linspace(-.12,.12,21))
    box=np.column_stack([x.ravel(),y.ravel()]);t=np.linspace(0,2*np.pi,100)
    banana=np.column_stack([(.3 if too_large else .075)*np.cos(t),.025*np.sin(t)])
    rotation=np.array([[np.cos(angle),-np.sin(angle)],[np.sin(angle),np.cos(angle)]])
    box=box@rotation.T;banana=banana@rotation.T
    source={'points':np.column_stack([banana,np.full(len(t),.9)])}
    destination={'points':np.column_stack([box,np.full(len(box),.8)])}
    centre=np.array([0.,0.,.8]);base=np.array([-1.,0.])@rotation.T
    ns={'np':np};exec(compile(ast.Module([fn],[]),'contained-nearer-release','exec'),ns)
    shifted=ns[fn.name](source,destination,centre,base)
    assert np.array_equal(centre,[0.,0.,.8])
    if too_large:assert np.array_equal(shifted,centre)
    else:
        assert 0.<np.linalg.norm(shifted[:2])<=.050001
        landed=banana-np.median(banana,axis=0)+shifted[:2]
        _,axes=np.linalg.eigh(np.cov(box.T))
        lower,upper=np.percentile(box@axes,[2,98],axis=0)
        lo,hi=np.percentile(landed@axes,[2,98],axis=0)
        assert np.all(lo>=lower+.02-1e-9)and np.all(hi<=upper-.02+1e-9)


@pytest.mark.parametrize('loaded,move_ok,expected',[(False,True,True),(True,True,False),(False,False,False)])
def test_microwave_failed_wider_view_lowers_empty_camera_once(loaded,move_ok,expected):
    import ast
    from scripts.manual.build_public_combo_programs import MICROWAVE_REFERENCE_DISPATCH
    fn=next(n for n in ast.parse(MICROWAVE_REFERENCE_DISPATCH).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_microwave_observe_door')
    calls=[];result=('panel','handle')
    def observe(*a,**kw):calls.append('observe');return result if calls.count('observe')==3 else None
    ns=dict(COMBO_MICROWAVE_WIDER_VIEW_USED=False,COMBO_REFERENCE_MICROWAVE_OBSERVE=observe,
        check_object_in_hand=lambda **kw:loaded,navigate_relative=lambda **kw:{'success':True},
        save_current_observation=lambda name:None,get_current_joint_positions=lambda:[0,0,0,.45],
        move_lift=lambda height:calls.append(('lift',height))or move_ok)
    exec(compile(ast.Module([fn],[]),'microwave-camera-reframe','exec'),ns)
    assert (ns[fn.name]('microwave door')is not None)is expected
    assert ('lift',.35)in calls if not loaded else ('lift',.35)not in calls
    previous=list(calls);ns[fn.name]('microwave door')
    assert calls==previous+['observe']


@pytest.mark.parametrize('stem,family,expected',[
    ('task_21_open_drawerA1','pull',.19),
    ('task_22_open_drawerB1','pull',.16),
    ('task_21_open_drawerA1','push',.16)])
def test_source_drawer_exposure_command_preserves_other_components(stem,family,expected):
    fn=[n for n in ast.parse(compile_program('combo_32',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_distance'][-1]
    ns={'COMBO_ORIGINAL_DISTANCE':lambda *a:.16}
    exec(compile(ast.Module([fn],[]),'public-source-drawer-command','exec'),ns)
    assert ns['_distance']((family,'drawer on the dining table'),stem)==expected


@pytest.mark.parametrize('colour,expected',[([180,40,40],True),([220,110,20],False),([40,30,30],False)])
def test_biscuit_alias_recovery_requires_red_hue_in_same_frame(colour,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_geometry')
    rgb=np.tile(np.array(colour,dtype=np.uint8),(4,4,1));mask=np.ones((4,4),dtype=bool);projected=[]
    def select(prompt,**kw):
        assert kw['rgb']is rgb and kw['verify_point']
        return None if prompt=='red biscuit package'else mask
    def pose(*a,**kw):
        projected.append(kw['mask'])
        return np.zeros(3),[1,0,0,0],[.2,.1,.03],np.array([[0,0,0],[.2,0,0],[0,.1,0],[0,0,.03]]),None
    ns=dict(np=np,_PERCEPTION_LABELS={},get_env_observation=lambda:(rgb,None),select_visible_mask=select,get_object_pose=pose)
    exec(compile(ast.Module([fn],[]),'same-frame-package-alias','exec'),ns)
    assert (ns[fn.name]()is not None)is expected
    assert bool(projected)is expected


def test_missing_verified_biscuit_cannot_fall_back_to_unqualified_generic_object():
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_query')
    ns=dict(combo_biscuit_geometry=lambda:None,
        geometry_of=lambda *a:pytest.fail('Unqualified fallback can chase the orange can'))
    exec(compile(ast.Module([fn],[]),'verified-package-identity','exec'),ns)
    assert ns[fn.name]('biscuit box')is None


@pytest.mark.parametrize('loaded,navigation_ok,fresh_visible',[
    (False,True,True),(False,False,True),(False,True,False),(True,True,True)])
def test_blue_cabinet_memory_only_reframes_empty_camera_and_requires_fresh_geometry(loaded,navigation_ok,fresh_visible):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_blue_cabinet_view')
    remembered={'position':np.array([3.4,1.,.8])};seen=[False];calls=[]
    panel={'position':np.array([3.3,1.,.8])};handle={'position':np.array([3.2,1.,.7])}
    def geometry(name):
        if not seen[0]or not fresh_visible:return None
        return handle if name.endswith(' handle')else panel
    def navigate(goal):calls.append(goal);seen[0]=navigation_ok;return {'requested_goal_reached':navigation_ok}
    ns=dict(np=np,math=math,COMBO_LAST_BLUE_BODY=remembered,geometry_of=geometry,
        check_object_in_hand=lambda **kw:loaded,get_robot_position=lambda:([1.,2.,.23],None,0.),
        navigate_to_pose=navigate,handle_fits_panel=lambda p,h:p is panel and h is handle)
    exec(compile(ast.Module([fn],[]),'remembered-cabinet-view','exec'),ns)
    assert ns[fn.name]()is(not loaded and navigation_ok and fresh_visible)
    assert len(calls)==(0 if loaded else 1)
    if calls:assert calls[0]==pytest.approx([1.,2.,math.atan2(-1.,2.4)])
    assert np.array_equal(remembered['position'],[3.4,1.,.8])

@pytest.mark.parametrize('initial,loaded,recovery',[(True,False,True),(False,True,True),(False,False,True),(False,False,False)])
def test_microwave_empty_hand_stage_can_plan_lift_after_fixed_height_failure(initial,loaded,recovery):
    tree=ast.parse((Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_29.py')).read_text())
    node=next(n for n in reversed(tree.body) if isinstance(n,ast.FunctionDef) and n.name=='_validated_microwave__stage_door_pregrasp')
    calls=[]
    ns={'COMBO_REFERENCE_MICROWAVE_STAGE':lambda *a,**kw:(initial,True),
        'check_object_in_hand':lambda arm:loaded and arm==1,
        '_validated_microwave_to_xyzw':lambda q:q,
        'move_hand':lambda pose,**kw:calls.append(kw) or recovery}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'<stage>','exec'),ns)
    assert ns[node.name]([0,0,1],[1,0,0,0],0)==(initial or (not loaded and recovery),True)
    assert calls==([] if initial or loaded else [{'arm':0,'allow_lift':True}])


@pytest.mark.parametrize('visible',[True,False])
def test_receiving_desk_checks_current_view_before_room_observation_route(visible):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    calls=[];target={'name':'desk'}
    def query(name):calls.append('query');return target if visible else None
    def enter(room,names):calls.append('room_route');return True
    def navigate(name,**kw):
        calls.append('dock');assert name=='desk' and kw['surface_name']is None
        return True
    ns=dict(combo_query=query,combo_enter_drink_room=enter,navigate_to=navigate)
    exec(compile(ast.Module([fn],[]),'receiving-desk-current-view','exec'),ns)
    assert ns['combo_dock']('desk','bedroom','desk')is True
    assert calls==(['query','dock']if visible else ['query','room_route','dock'])


@pytest.mark.parametrize('green_pixels,accepted',[(0,False),(8,False),(9,True),(10,True)])
def test_small_gum_mask_allows_one_boundary_pixel_of_colour_uncertainty(green_pixels,accepted):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_green_gum_geometry')
    rgb=np.full((6,8,3),100,dtype=np.uint8)
    rgb.reshape(-1,3)[:green_pixels]=[30,180,30]
    projected=[]
    def project(*a,**kw):
        projected.append(True)
        return np.zeros(3),np.array([1,0,0,0]),np.array([.05,.04,.02]),np.array([[0,0,0],[.05,0,0],[0,.04,0],[0,0,.02]]),None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),select_visible_mask=lambda *a,**kw:np.ones((6,8),bool),get_object_pose=project)
    exec(compile(ast.Module([fn],[]),'small-gum-colour-count','exec'),ns)
    assert (ns[fn.name]()is not None)is accepted
    assert bool(projected)is accepted

@pytest.mark.parametrize('offset,loaded,stationary,fits,expected_fresh',[(.02,False,True,True,True),(.20,False,True,True,False),(.02,True,True,True,False),(.02,False,False,True,False),(.02,False,True,False,False)])
def test_microwave_postdock_panel_refresh_requires_continuous_handle(offset,loaded,stationary,fits,expected_fresh):
    import numpy as np
    fn=next(n for n in reversed(ast.parse(compile_program('combo_29',SOURCE)).body)
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_microwave_current_articulation_observation')
    points=np.array([[0,0,1.],[.01,0,1.],[0,.01,1.],[.01,.01,1.]])
    old=({'points':points},{'points':points});fresh=({'points':points+offset},{'points':points+[offset,0,0]});calls=[]
    def original(*a,**kw):calls.append('original');return old
    ns=dict(np=np,check_object_in_hand=lambda arm:loaded,
        COMBO_REFERENCE_MICROWAVE_OBSERVE=lambda *a,**kw:fresh,
        _validated_microwave_handle_fits_panel=lambda *a:fits,
        COMBO_REFERENCE_MICROWAVE_CURRENT=original)
    exec(compile(ast.Module([fn],[]),'postdock-continuous-handle','exec'),ns)
    result=ns[fn.name]('microwave door',old,stationary_handle=stationary)
    assert result is (fresh if expected_fresh else old)
    assert calls==([]if expected_fresh else ['original'])


@pytest.mark.parametrize('current,target,loaded,reached,expected,command',[(.2,1.12,False,True,True,.34),(.2,.94,False,True,True,None),(.4,1.12,False,True,True,None),(.2,1.12,True,True,False,None),(.2,1.12,False,False,False,.34)])
def test_biscuit_empty_hand_height_precedes_reach_and_preserves_lift_reserve(current,target,loaded,reached,expected,command):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_working_height')
    moves=[]
    ns=dict(np=np,check_object_in_hand=lambda arm:loaded,get_current_joint_positions=lambda:[0,0,0,current],
        get_current_eef_pose=lambda arm:([0,0,.94],None),move_lift=lambda height:moves.append(height)or reached)
    exec(compile(ast.Module([fn],[]),'biscuit-height-before-reach','exec'),ns)
    assert ns[fn.name]({'position':[0,0,target]},0)is expected
    assert moves==([]if command is None else [pytest.approx(command)])


@pytest.mark.parametrize('message,persistent,expected_calls',[('Failed to communicate with Molmo service',False,2),('Failed to communicate with Molmo service',True,2),('invalid mask geometry',False,1)])
def test_biscuit_mask_connection_retry_is_once_and_uses_identical_rgb(message,persistent,expected_calls):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_geometry')
    rgb=np.tile(np.array([180,30,30],np.uint8),(4,4,1));calls=[];mask=np.ones((4,4),bool)
    def select(*a,**kw):
        assert kw['rgb']is rgb;calls.append((a,kw))
        if persistent or len(calls)==1:raise RuntimeError(message)
        return mask
    points=np.array([[0,0,0],[.2,0,0],[0,.1,0],[0,0,.03]])
    ns=dict(np=np,_PERCEPTION_LABELS={},get_env_observation=lambda:(rgb,None),select_visible_mask=select,
        get_object_pose=lambda *a,**kw:(np.zeros(3),[1,0,0,0],[.2,.1,.03],points,None))
    exec(compile(ast.Module([fn],[]),'biscuit-observation-transport-retry','exec'),ns)
    if persistent or 'Molmo service'not in message:
        with pytest.raises(RuntimeError,match=message):ns[fn.name]()
    else:assert ns[fn.name]()is not None
    assert len(calls)==expected_calls
    if len(calls)==2:assert calls[0][0]==calls[1][0] and calls[0][1]['text_prompt']==calls[1][1]['text_prompt']

@pytest.mark.parametrize('mode,retreat_ok,lift_ok,tcp_gain,object_gain,expected',[
    ('bilateral',True,True,.10,.10,True),('unilateral',True,True,.10,.10,False),
    ('bilateral',False,True,.10,.10,False),('bilateral',True,False,.10,.10,False),
    ('bilateral',True,True,.04,.10,False),('bilateral',True,True,.10,0.,False)])
def test_biscuit_lift_recovery_requires_real_motion_and_observed_object_elevation(mode,retreat_ok,lift_ok,tcp_gain,object_gain,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='combo_recover_biscuit_lift')
    result={'failure_phase':'postgrasp_lift','contact_mode_after_lift':mode,'object_retained':True};original=dict(result)
    raised=[False];queries=[]
    def lift(arm):raised[0]=True;return lift_ok
    def observe(name):
        queries.append(name)
        return {'name':name,'position':np.array([.5,0,.96+(object_gain if len(queries)>1 else 0)]),'points':np.zeros((12,3))}
    ns=dict(np=np,check_object_in_hand=lambda arm:True,combo_query=observe,
        get_current_eef_pose=lambda arm:(np.array([.5,0,.95+(tcp_gain if raised[0]else 0)]),[0,0,0,1]),
        navigate_relative=lambda **kw:{'success':retreat_ok},lift_arm=lift,to_wxyz=lambda q:np.array(q)[[3,0,1,2]])
    exec(compile(ast.Module([fn],[]),'biscuit-recovery-real-elevation','exec'),ns)
    held=ns[fn.name](result,0)
    assert (held is not None)is expected
    assert result==original
    if expected:assert held['lift_done']and held['source_geometry']['position'][2]>.99

@pytest.mark.parametrize('point',[None,[None,None],[1,None],[float('nan'),0.]])
def test_green_feedback_missing_molmo_coordinates_reject_without_type_error(point):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_33',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_green_reobserve_swing_door')
    logs=[];rgb=np.zeros((8,8,3),np.uint8)
    ns=dict(np=np,combo_swing_handle_queries=lambda name:['blue cabinet door handle'],
        _validated_green_geometry_of=lambda name:{'points':np.ones((12,3))},
        _validated_green_have=lambda name:True,get_env_observation=lambda:(rgb,None),
        point_prompt_molmo=lambda image,query:{query:point},_validated_green__log=lambda text:logs.append(text))
    exec(compile(ast.Module([fn],[]),'green-null-point-feedback','exec'),ns)
    assert ns[fn.name]('green cabinet door',{},verify_point=True)is None
    assert logs==[]

@pytest.mark.parametrize('remember',[False,True])
def test_receiving_desk_memory_requires_enabled_public_observation(remember):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_enter_drink_room')
    desk={'name':'desk','points':[[0,0,.8]]};queries=[]
    def query(name):queries.append(name);return desk if name=='desk'else {'name':name}
    ns=dict(COMBO_REMEMBER_DESK=remember,combo_query=query,enter_room=lambda *a,**kw:True)
    exec(compile(ast.Module([fn],[]),'public-receiver-memory','exec'),ns)
    assert ns[fn.name]('bedroom',['Fanta bottle'])is True
    assert ns.get('COMBO_DESK_APPROACH')is (desk if remember else None)
    assert ('desk'in queries)is remember

@pytest.mark.parametrize('fresh',[False,True])
def test_remembered_desk_dock_uses_fresh_geometry_when_available(fresh):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    old={'name':'desk','position':[1,2,.8]};new={'name':'desk','position':[1.01,2,.8]};seen=[]
    def navigate(name,**kw):
        seen.append(kw['geometry_query'](name));return True
    ns=dict(COMBO_DESK_APPROACH=old,combo_query=lambda name:new if fresh else None,navigate_to=navigate,
        combo_enter_drink_room=lambda *a:pytest.fail('Unnecessary observation detour'))
    exec(compile(ast.Module([fn],[]),'remembered-desk-docking','exec'),ns)
    assert ns[fn.name]('desk','bedroom','desk')is True
    assert seen==[new if fresh else old]

@pytest.mark.parametrize('raise_error',[False,True])
def test_receiver_memory_is_scoped_to_one_transfer(raise_error):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_transfer')
    ns={}
    def pick(*args):
        assert ns['COMBO_REMEMBER_DESK']is True
        ns['COMBO_DESK_APPROACH']={'name':'desk'}
        if raise_error:raise RuntimeError('original error')
        return {'arm':0}
    ns.update(combo_pick=pick,combo_deliver=lambda *args:True)
    exec(compile(ast.Module([fn],[]),'transfer-memory-lifetime','exec'),ns)
    if raise_error:
        with pytest.raises(RuntimeError,match='original error'):ns[fn.name]('Fanta bottle','bedroom','bedside table','desk','bedroom')
    else:assert ns[fn.name]('Fanta bottle','bedroom','bedside table','desk','bedroom')is True
    assert ns['COMBO_REMEMBER_DESK']is False and ns['COMBO_DESK_APPROACH']is None

@pytest.mark.parametrize('held,object_name',[(False,'microwave door'),(True,'microwave door'),(False,'brown cabinet door')])
def test_microwave_front_refinement_uses_recovered_handle_before_contact(held,object_name):
    fn=next(n for n in ast.parse(compile_program('combo_29',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_microwave_observed_front')
    panel={'points':'original'};handle={'points':'recovered bar'};front={'points':'front'};calls=[]
    def refine(p,h,base):
        assert p is panel and h is handle and base==[1,2]
        calls.append('refined');return front
    ns=dict(COMBO_REFERENCE_MICROWAVE_RAW_OBSERVE=lambda name,closer:(panel,handle),
        check_object_in_hand=lambda arm:held,get_robot_position=lambda:([1,2,0],None,0),
        combo_vertical_door_front=refine)
    exec(compile(ast.Module([fn],[]),'recovered-microwave-front','exec'),ns)
    result=ns[fn.name](object_name)
    expected=not held and object_name=='microwave door'
    assert result[0]is(front if expected else panel) and result[1]is handle
    assert bool(calls)is expected

@pytest.mark.parametrize('held,shift,motion_ok,expected',[(False,0.,True,True),(True,0.,True,False),(False,.10,True,False),(False,0.,False,False)])
def test_biscuit_pregrasp_retry_requires_static_source_and_normal_motion_success(held,shift,motion_ok,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_retry_biscuit_pregrasp')
    cloud=np.tile([1.,2.,1.1],(20,1));geometry={'points':cloud};motions=[]
    pregrasp=(np.array([.9,2.,1.1]),np.array([1,0,0,0]))
    def move(pose,**kw):motions.append((pose,kw));return motion_ok
    ns=dict(np=np,check_object_in_hand=lambda arm:held,move_hand=move,to_xyzw=lambda q:q[[1,2,3,0]],
        get_current_eef_pose=lambda **kw:([10.,10.,10.],[0.,0.,0.,1.]))
    exec(compile(ast.Module([fn],[]),'biscuit-one-pregrasp-replan','exec'),ns)
    assert ns[fn.name](pregrasp,1,geometry,lambda name:{'points':cloud+[shift,0,0]})is expected
    assert len(motions)==int(not held and shift<.03)
    if motions:
        assert motions[0][1]=={'arm':1,'allow_lift':False}
        assert np.array_equal(motions[0][0][0],pregrasp[0])

@pytest.mark.parametrize('outcome,expected',[('reached',True),('unchanged',True),('drifted',False),('lost',False)])
def test_biscuit_carry_tries_smaller_fold_before_retaining_extended_posture(outcome,expected):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_compact_carry')
    start=np.array([.65,.10,1.]);actual=start.copy();q=np.array([0.,0.,0.,1.]);moves=[]
    def move(pose,**kw):
        nonlocal actual
        moves.append(np.asarray(pose[0]).copy())
        if len(moves)==2:
            if outcome=='reached':actual=moves[-1].copy()
            elif outcome=='drifted':actual=start+np.array([.06,0.,0.])
        return outcome=='reached'and len(moves)==2
    ns=dict(np=np,math=math,Rotation=Rotation,navigate_relative=lambda **kw:{'success':True},
        check_object_in_hand=lambda **kw:not(outcome=='lost'and len(moves)==2),
        get_robot_position=lambda:([0.,0.,.23],None,0.),get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),
        move_hand=move,combo_biscuit_fixed_carry=lambda *args:False,_log=lambda text:None)
    exec(compile(ast.Module([fn],[]),'biscuit-smaller-carry-fold','exec'),ns)
    held={'arm':0,'source_geometry':{'name':'biscuit box'}}
    assert ns[fn.name](held)is expected
    assert len(moves)==2 and np.allclose(moves[1],(start+moves[0])/2.)
    assert bool(held.get('carry_posture_partial'))is(outcome=='reached')
    assert bool(held.get('carry_posture_retained'))is(outcome=='unchanged')

@pytest.mark.parametrize('arm,fingers,expected',[(0,[.027,.044],False),(0,[.0149,.0251],True),(1,[.044,.027],False),(1,[.0149,.0251],True),(0,[float('nan'),.02],False)])
def test_biscuit_pinch_requires_both_public_finger_joints_to_leave_open_limit(arm,fingers,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_pinch_ready')
    joints=np.zeros(20);joints[16:]=.044;joints[16+2*arm:18+2*arm]=fingers
    ns=dict(np=np,get_current_joint_positions=lambda:joints.copy())
    exec(compile(ast.Module([fn],[]),'public-biscuit-finger-widths','exec'),ns)
    assert ns[fn.name](arm)is expected

@pytest.mark.parametrize('point,flat,expected',[([8,8],True,True),([0,0],True,False),([None,None],True,False),(None,True,False),([8,8],False,False)])
def test_conflicting_desk_mask_requires_same_frame_semantic_point_and_flat_support(point,flat,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_desk_geometry')
    rgb=np.zeros((16,16,3),np.uint8);mask=np.zeros((16,16),bool);mask[4:12,4:12]=True;projected=[]
    def segment(image,prompt):
        assert image is rgb
        return []if prompt=='computer desk'else[{'score':.8 if prompt=='bedside table'else .4,'mask':mask}]
    def point_tool(image,prompt):
        assert image is rgb and prompt=='writing desk';return {prompt:point}
    def project(name,**kw):
        assert name=='desk'and np.array_equal(kw['mask'],mask);projected.append(True)
        return [1,2,.8],[1,0,0,0],[.5,.5,.1],np.ones((30,3)),None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),segment_sam3_text_prompt=segment,
        point_prompt_molmo=point_tool,get_object_pose=project,
        combo_desk_support_patch=lambda points:points if flat else None,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([fn],[]),'desk-label-conflict-confirmation','exec'),ns)
    assert (ns[fn.name]()is not None)is expected
    assert bool(projected)is(point==[8,8])

@pytest.mark.parametrize('tilt,expected',[(10.,True),(60.,False)])
def test_biscuit_horizontal_pinch_fallback_requires_observed_upright_package(tilt,expected):
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_side_grasp')
    cloud=Rotation.from_euler('x',tilt,degrees=True).apply(np.array([[x,y,z]for x in(-.10,.10)for y in(-.015,.015)for z in(-.05,.05)]*4))+[.5,0,1.1]
    source={'points':cloud,'position':np.array([.5,0,1.1])};attempts=[]
    def fixed(pre,grasp,name,arm,geometry,**kw):
        orientation=Rotation.from_quat(np.asarray(grasp[1])[[1,2,3,0]])
        attempts.append(orientation.as_matrix())
        if len(attempts)==3:
            assert abs(orientation.apply([0,1,0])[2])<1e-8
            assert abs(pre[0][2]-grasp[0][2])<1e-8
            return {'arm':arm},{}
        return None,{}
    ns=dict(np=np,Rotation=Rotation,check_object_in_hand=lambda **kw:False,combo_query=lambda name:source,
        get_robot_position=lambda:([0,0,.23],None,0.),normalize_xy=lambda v:np.array([1.,0,0]),_fixed_lift_grasp_attempt=fixed)
    exec(compile(ast.Module([fn],[]),'upright-biscuit-horizontal-fallback','exec'),ns)
    assert (ns[fn.name](0)is not None)is expected
    assert len(attempts)==(3 if expected else 2)

@pytest.mark.parametrize('residual,source_shift,direct_ok,reaches,expected',[(.06,0.,True,True,True),(.06,0.,False,False,False),(.06,0.,True,False,False),(.12,0.,True,True,False),(.06,.10,True,True,False)])
def test_biscuit_pregrasp_joint_completion_keeps_endpoint_and_source_gates(residual,source_shift,direct_ok,reaches,expected):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_retry_biscuit_pregrasp')
    target=np.array([.5,0.,1.1]);actual=target+np.array([residual,0.,0.]);cloud=np.tile(target,(20,1));queries=[];moves=[]
    def query(name):
        queries.append(name);return {'points':cloud+([source_shift,0.,0.]if len(queries)>1 else [0.,0.,0.])}
    def direct(position,q,**kw):
        nonlocal actual
        moves.append(kw)
        if reaches:actual=np.asarray(position).copy()
        return direct_ok
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:False,
        move_hand=lambda *a,**kw:False,get_current_eef_pose=lambda **kw:(actual.copy(),[0.,0.,0.,1.]),
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],try_move_to=direct)
    exec(compile(ast.Module([fn],[]),'public-joint-pregrasp-completion','exec'),ns)
    assert ns[fn.name]((target,[1.,0.,0.,0.]),0,{'points':cloud},query)is expected
    assert bool(moves)is(residual<=.08 and source_shift<=.03)
    if moves:assert moves[0]=={'arm':0,'max_steps':40,'settle_steps':3,'include_lift':False}

@pytest.mark.parametrize('drink_visible',[True,False])
def test_fanta_geometry_skips_high_score_orange_furniture_before_drink(drink_visible):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_fanta_geometry')
    rgb=np.full((12,12,3),[220,110,20],dtype=np.uint8)
    wood=np.zeros((12,12),bool);wood[:4,:4]=True;drink=np.zeros_like(wood);drink[7:11,7:11]=True;projections=[]
    def segment(image,prompt):
        assert image is rgb
        return []if prompt!='orange Fanta can'else[{'mask':wood,'score':.95}]+([{'mask':drink,'score':.5}]if drink_visible else [])
    def project(name,**kw):
        broad=np.array_equal(kw['mask'],wood);projections.append('wood'if broad else'drink')
        cloud=np.array([[x,y,z]for x in(0.,.37 if broad else .05)for y in(0.,.04)for z in(0.,.15)])
        return np.mean(cloud,axis=0),[1,0,0,0],np.ptp(cloud,axis=0),cloud,None
    ns=dict(np=np,get_env_observation=lambda:(rgb,None),segment_sam3_text_prompt=segment,get_object_pose=project,_PERCEPTION_LABELS={})
    exec(compile(ast.Module([fn],[]),'fanta-public-size-before-ranking','exec'),ns)
    result=ns[fn.name]()
    assert (result is not None)is drink_visible
    assert projections==(['wood','drink']if drink_visible else['wood'])
    if result is not None:assert np.max(np.ptp(result['points'][:,:2],axis=0))<.1

@pytest.mark.parametrize('shift,expected',[([.2,.2,0.],True),([1.7,-3.,-.2],False),([0.,0.,.2],False),([float('nan'),0.,0.],False)])
def test_desk_identity_uses_public_position_continuity(shift,expected):
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_desk_matches')
    old={'position':np.array([-2.49,-4.92,.8])};new={'position':old['position']+shift};ns={'np':np}
    exec(compile(ast.Module([fn],[]),'static-desk-public-identity','exec'),ns)
    assert ns[fn.name](old,new)is expected

@pytest.mark.parametrize('shift,expected',[([.2,.1,0.],True),([1.7,-3.,-.2],False)])
def test_desk_geometry_rejects_new_furniture_identity_after_pickup(shift,expected):
    import numpy as np
    names={'combo_desk_geometry','combo_desk_matches'}
    functions=[n for n in ast.parse(compile_program('combo_30',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name in names]
    rgb=np.zeros((8,8,3),np.uint8);mask=np.ones((8,8),bool);old=np.array([-2.49,-4.92,.8]);cloud=np.tile(old+shift,(30,1))
    ns=dict(np=np,COMBO_DESK_APPROACH={'position':old},_PERCEPTION_LABELS={},get_env_observation=lambda:(rgb,None),
        segment_sam3_text_prompt=lambda image,prompt:[]if prompt=='bedside table'else[{'mask':mask,'score':.8}],
        get_object_pose=lambda *a,**kw:(old+shift,[1,0,0,0],[.5,.5,.1],cloud,None),combo_desk_support_patch=lambda points:points)
    exec(compile(ast.Module(functions,[]),'desk-observation-identity-integration','exec'),ns)
    assert (ns['combo_desk_geometry']()is not None)is expected

@pytest.mark.parametrize('reported,reached,retained,expected',[(True,True,True,True),(False,True,True,True),(True,False,True,False),(True,True,False,False)])
def test_biscuit_fixed_carry_uses_public_fixed_lift_and_measured_retention(reported,reached,retained,expected):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='combo_biscuit_fixed_carry')
    target=np.array([.35,.23,1.]);q=np.array([0.,0.,0.,1.]);moves=[]
    def move(pose,**kw):moves.append(kw);return reported
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:not moves or retained,
        move_hand=move,get_current_eef_pose=lambda **kw:(target if reached else target+[.10,0,0],q))
    exec(compile(ast.Module([fn],[]),'fixed-carriage-carry-endpoint','exec'),ns)
    assert ns[fn.name](target,q,0)is expected
    assert moves==[{'arm':0,'allow_lift':False}]


def test_biscuit_carry_retries_fixed_carriage_only_after_unchanged_free_failure():
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    functions=[n for n in ast.parse(compile_program('combo_31',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name in('combo_biscuit_fixed_carry','combo_compact_carry')]
    actual=np.array([.65,.10,1.]);q=np.array([0.,0.,0.,1.]);moves=[]
    def move(pose,**kw):
        nonlocal actual
        moves.append(kw.get('allow_lift',True))
        if kw.get('allow_lift')is False:actual=np.asarray(pose[0]).copy();return True
        return False
    ns=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=lambda **kw:True,
        navigate_relative=lambda **kw:{'success':True},get_robot_position=lambda:([0,0,.23],None,0.),
        get_current_eef_pose=lambda **kw:(actual.copy(),q.copy()),move_hand=move,_log=lambda text:None)
    exec(compile(ast.Module(functions,[]),'carry-fixed-alternative-integration','exec'),ns)
    held={'arm':0,'source_geometry':{'name':'biscuit box'}}
    assert ns['combo_compact_carry'](held)is True
    assert moves==[True,False]and held['carry_posture_fixed']is True
    assert np.allclose(actual,[.35,.23,1.])

@pytest.mark.parametrize('height,expected_count,expected_rolls',[(.06,7,4),(.20,3,0)])
def test_brown_small_vertical_handle_keeps_original_candidates_then_tries_rotated_wrists(height,expected_count,expected_rolls):
    import math
    import numpy as np
    fn=next(n for n in ast.parse(compile_program('combo_26',SOURCE)).body
        if isinstance(n,ast.FunctionDef)and n.name=='_validated_brown_swing_door')
    cloud=np.array([[.5+x,y,1.+z]for x in(-.01,.01)for y in(-.008,.008)for z in(-height/2,height/2)])
    scene=({'points':np.zeros((20,3))},{'points':cloud});calls=[];rolls=[]
    def stage(pre,q,arm,**kw):calls.append(arm);return False,False
    def rotate(q,axis,angle):rolls.append(angle);return q
    ns=dict(np=np,math=math,_validated_brown_ARM_PRIMARY=0,get_robot_position=lambda:([0,0,.23],None,0.),
        _validated_brown_panel_frame=lambda *args:(np.array([1.,0,0]),np.array([0.,0.])),
        _validated_brown_horizontal_wxyz=lambda v:np.array([1.,0,0,0]),_validated_brown_rotate_wxyz=rotate,
        open_gripper=lambda **kw:True,_validated_brown__stage_door_pregrasp=stage,_validated_brown_home=lambda arm:True)
    exec(compile(ast.Module([fn],[]),'brown-small-handle-options','exec'),ns)
    assert ns[fn.name]('brown cabinet door',68.,observed=scene)is False
    assert calls[:3]==[0,1,0]and len(calls)==expected_count
    assert len(rolls)==expected_rolls and all(x==pytest.approx(math.pi/2)for x in rolls)


@pytest.mark.parametrize('remember,shift,expected',[(True,[.002,0.,0.],False),(True,[1.7,-3.,-.2],True),(False,[.002,0.,0.],True)])
def test_bedside_source_does_not_reuse_remembered_desk(remember,shift,expected):
    import numpy as np
    names={'combo_query','combo_desk_matches'}
    functions=[n for n in ast.parse(compile_program('combo_30',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name in names]
    old=np.array([-2.49,-4.92,.8])
    observed={'position':old+shift+[0.,0.,-.28],
              'points':np.tile(old+shift,(30,1))}
    ns=dict(np=np,COMBO_REMEMBER_DESK=remember,COMBO_DESK_APPROACH={'position':old},
        geometry_of=lambda name:dict(observed),_PERCEPTION_LABELS={},
        combo_desk_support_patch=lambda points:points)
    exec(compile(ast.Module(functions,[]),'bedside-source-public-identity','exec'),ns)
    assert (ns['combo_query']('bedside table')is not None)is expected


@pytest.mark.parametrize('name,expected',[('brown cabinet door','panel'),('brown cabinet door handle','qualified_handle'),('drink can','reference')])
def test_brown_reference_dispatch_uses_public_combo_handle_candidate(name,expected):
    fn=[n for n in ast.parse(compile_program('combo_26',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='_validated_brown_geometry_of'][-1]
    calls=[]
    def handle(query,**kw):calls.append((query,kw));return 'qualified_handle'
    ns=dict(combo_brown_cabinet_panel=lambda:'panel',combo_geometry_with_handle=handle,
        COMBO_BROWN_REFERENCE_GEOMETRY=lambda query:'reference')
    exec(compile(ast.Module([fn],[]),'brown-handle-reference-dispatch','exec'),ns)
    assert ns[fn.name](name)==expected
    assert len(calls)==int(name=='brown cabinet door handle')


@pytest.mark.parametrize('residual,responds,lost,lateral,other,expected,calls',[
    (.028,True,False,0.,False,True,1),(.017,True,False,0.,False,True,1),
    (.050,True,False,0.,False,False,0),(.028,False,False,0.,False,False,1),
    (.028,True,True,0.,False,False,1),(.028,True,False,.02,False,False,0),
    (.028,True,False,0.,True,False,0),(.010,True,False,0.,False,True,0)])
def test_desk_lowering_corrects_measured_height_without_relaxing_pose_or_contact(residual,responds,lost,lateral,other,expected,calls):
    import math
    import numpy as np
    from scipy.spatial.transform import Rotation
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='combo_finish_desk_lowering')
    state={'residual':residual,'lift':.38};moves=[]
    def lower(target):
        moves.append(target)
        if responds:state['residual']-=state['lift']-target
        state['lift']=target
        return True
    ns=dict(np=np,math=math,Rotation=Rotation,to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        check_object_in_hand=lambda arm:other if arm==1 else not(lost and moves),
        get_current_eef_pose=lambda **kw:(np.array([lateral,0.,1.+state['residual']]),np.array([0.,0.,0.,1.])),
        get_current_joint_positions=lambda:np.array([0.,0.,0.,state['lift']]),move_lift=lower)
    exec(compile(ast.Module([fn],[]),'public-desk-height-feedback','exec'),ns)
    assert ns[fn.name](np.array([0.,0.,1.]),np.array([1.,0.,0.,0.]),0)is expected
    assert len(moves)==calls
    assert all(0.<=target<=.46 for target in moves)
    if expected:assert np.linalg.norm([lateral,0.,state['residual']])<=.015


@pytest.mark.parametrize('remember',[True,False])
def test_fanta_navigation_qualifies_support_on_actual_navigator_path(remember):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='navigate_to')
    calls=[]
    def qualified(name):calls.append(('qualified',name));return None
    def direct(name):calls.append(('original',name));return None
    ns=dict(ARM_PRIMARY=0,COMBO_REMEMBER_DESK=remember,geometry_of=direct,
        have=lambda name:False,ensure_visible=lambda *a,**kw:None,_log=lambda *a:None)
    exec(compile(ast.Module([fn],[]),'actual-support-callback-navigation','exec'),ns)
    assert ns['navigate_to']('Fanta bottle',surface_name='bedside table',max_rounds=1,geometry_query=qualified)is False
    assert calls==[('qualified','Fanta bottle'),('qualified'if remember else'original','bedside table')]

@pytest.mark.parametrize('remember',[True,False])
def test_fanta_source_dock_initializes_scoped_observation_before_support_search(remember):
    fn=next(n for n in ast.parse(compile_program('combo_30',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='combo_dock')
    events=[];found=[False]
    def query(name):return {'name':name}if found[0]else None
    def dock(name,**kw):
        events.append('dock:'+name)
        if name=='bedside table':
            assert kw['geometry_query']is query
            found[0]=True
        return True
    def room(*a,**kw):events.append('normal_room');return True
    def remember_room(*a,**kw):events.append('remember_room');return True
    ns=dict(COMBO_REMEMBER_DESK=remember,combo_query=query,navigate_to=dock,
        enter_room=room,combo_enter_drink_room=remember_room)
    exec(compile(ast.Module([fn],[]),'fanta-source-dock-call-chain','exec'),ns)
    assert ns['combo_dock']('Fanta bottle','bedroom','bedside table')is True
    assert events==(['remember_room','dock:bedside table','dock:Fanta bottle']if remember else['normal_room','dock:Fanta bottle'])


def test_receiving_cabinet_uses_small_turn_when_large_turns_are_blocked():
    import math
    fn=next(n for n in ast.parse(compile_program('combo_28',SOURCE)).body if isinstance(n,ast.FunctionDef)and n.name=='combo_receiving_cabinet_local_view')
    goals=[];target=object();yaw=.4
    def navigate(goal):goals.append(goal);return {'requested_goal_reached':abs(goal[2]-yaw)<=math.pi/6+1e-9}
    def query(name):return target if goals and abs(goals[-1][2]-yaw-math.pi/6)<1e-9 else None
    ns=dict(math=math,combo_query=query,get_robot_position=lambda:([1.,2.,.23],None,yaw),
        navigate_to_pose=navigate,check_object_in_hand=lambda **kw:True,save_current_observation=lambda name:None)
    exec(compile(ast.Module([fn],[]),'small-checked-cabinet-view','exec'),ns)
    assert ns[fn.name]({'arm':0})is target
    assert [g[2]-yaw for g in goals]==pytest.approx([math.pi/12,-math.pi/12,math.pi/6])
    assert all(g[:2]==[1.,2.]for g in goals)
