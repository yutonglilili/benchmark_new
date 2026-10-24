from pathlib import Path
import math

import numpy as np
import pytest


@pytest.mark.parametrize('yaw,reach,occupied,expected',[
    (0.,.365,False,.135),(math.pi/2,.365,False,.135),
    (0.,.10,False,.18),(0.,.54,False,None),(0.,.365,True,None),
])
def test_retreat_uses_observed_forward_reach_and_preserves_payload_gate(yaw,reach,occupied,expected):
    calls=[];base=np.array([2.,3.,.23])
    scope=dict(np=np,math=math,
        check_object_in_hand=lambda **kwargs:occupied,
        get_robot_position=lambda:(base.copy(),None,yaw),
        navigate_relative=lambda **kwargs:calls.append(kwargs)or dict(success=True))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo25_pregrasp_retreat_public.py').read_text(),scope)
    result=scope['guidance25_precontact_retreat'](base+reach*np.array([math.cos(yaw),math.sin(yaw),0.]))
    if expected is None:assert not result['success']and not calls
    else:
        assert result['success']and calls==[{'forward_m':pytest.approx(-expected)}]


def test_builder_patches_active_pull_alias_and_retains_existing_feedback():
    from scripts.manual.build_combo25_contact_precision_candidate import source_extension as precise
    from scripts.manual.build_combo25_pregrasp_retreat_candidate import source_extension
    from scripts.manual.build_combo_policy_extension_candidate import patch_program
    root=Path(__file__).resolve().parents[2]
    code=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_25.py')).read_text()
    current=patch_program(code,precise(code))
    extension=source_extension(current)
    compile(extension,'<adaptive-retreat>','exec')
    assert 'guidance25_align_open_handle(grasp,quaternion,handle,candidate_arm)'in extension
    assert 'back=guidance25_precontact_retreat(grasp)'in extension
