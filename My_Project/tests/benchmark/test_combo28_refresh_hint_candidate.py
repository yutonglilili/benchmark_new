"""Fresh view hints must reobserve, retain geometry gates and stop on drop."""
import ast
import math
import numpy as np

from scripts.manual.build_combo28_refresh_hint_candidate import patch_program


def source():
    from pathlib import Path
    p=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/outputs/manual_combo_formal_600s_20261021_0015/v433_prepared_source/task_28.py')
    code=p.read_text();tree=ast.parse(code)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='combo_receiving_cabinet_local_view')
    return '\n'+ast.get_source_segment(code,fn)+'\ndef sentinel():\n    pass\n'


def run(mode):
    turns=[];hint_calls=[];queries=[];held=[True]
    geometry={'name':'qualified receiving geometry'}
    def query(name):
        queries.append(name)
        if mode=='direct'and len(queries)==2:return geometry
        return None
    def hint(item):
        hint_calls.append(len(queries))
        if len(hint_calls)>1:
            if mode=='fresh_success':return geometry
            if mode=='drop':held[0]=False
        return None
    def navigate(goal):
        turns.append(goal)
        return dict(requested_goal_reached=True)
    scope=dict(np=np,math=math,combo_query=query,combo28_observe_cabinet_from_hint=hint,
        get_robot_position=lambda:(np.zeros(3),None,0.),navigate_to_pose=navigate,
        check_object_in_hand=lambda **kw:held[0],save_current_observation=lambda name:None)
    exec(patch_program(source()),scope)
    result=scope['combo_receiving_cabinet_local_view']({'arm':0})
    return result,turns,hint_calls


def test_fresh_hint_can_end_scan_after_first_turn():
    result,turns,hints=run('fresh_success')
    assert result=={'name':'qualified receiving geometry'}and len(turns)==1
    assert hints==[1,2]


def test_complete_geometry_does_not_trigger_extra_hint_motion():
    result,turns,hints=run('direct')
    assert result is not None and len(turns)==1 and hints==[1]


def test_drop_during_hint_reobservation_stops_scan():
    result,turns,hints=run('drop')
    assert result is None and len(turns)==1 and hints==[1,2]


def test_no_usable_hint_preserves_existing_scan_limit():
    result,turns,hints=run('no_hint')
    assert result is None and len(turns)==8 and len(hints)==9
