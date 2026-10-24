import ast
from pathlib import Path

import pytest

from scripts.manual.build_combo34_target_room_candidate import extension


@pytest.mark.parametrize('intended,expected',[
    ('dining_room',[]),('kitchen',['kitchen.observation_1']),
    (None,['living_room.observation_1'])])
def test_missing_target_search_stays_in_intended_room_at_transfer_boundary(intended,expected):
    # Exercise the real public navigator, not a copy of its room-choice branch.
    source=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_34.py')
    code=source.read_text()
    original=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)
                  and n.name=='navigate_to' and n.end_lineno-n.lineno>30)
    function=ast.get_source_segment(code,original)
    # Only these two definitions are needed to build the policy extension.
    skeleton=function+'\n\ndef combo_dock(name,room):\n    return navigate_to(name)\n'
    generated=extension(skeleton)
    calls=[]
    scope=dict(ARM_PRIMARY=0,geometry_of=lambda *a:None,have=lambda *a:True,
        get_room_context=lambda:dict(current_room='living_room',destinations_world_xyyaw={
            'dining_room':{'transfer':[2.6,-2,0]},
            'living_room':{'observation_1':[1.5,1.5,3.14]},
            'kitchen':{'observation_1':[3.6,-4.8,-1.57]}}),
        get_room_navigation_route=lambda name:calls.append(name)or dict(success=False),
        ensure_visible=lambda *a,**kw:None,_log=lambda *a:None)
    exec(generated,scope)
    assert scope['guidance34_target_room_navigation']('trash can',max_rounds=1,
        geometry_query=lambda *a:None,search_room=intended)is False
    assert calls==expected
