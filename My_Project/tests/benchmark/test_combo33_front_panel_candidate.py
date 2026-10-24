"""The independent opener must fit a hinge to a front face, not a cabinet box."""
import ast
from pathlib import Path

import numpy as np
import pytest

from scripts.manual.build_combo33_front_panel_candidate import WRAPPER,patch_program

ROOT=Path(__file__).resolve().parents[2]


def observe(panel,handle):
    tree=ast.parse((Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_33.py')).read_text())
    helper=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='combo_vertical_door_front')
    scope=dict(np=np, _validated_green_observe_door=lambda name,closer=False:(panel,handle),
        get_robot_position=lambda:([0.,-.6,0.],None,0.))
    exec(compile(ast.Module([helper],[]),'<existing-public-face-helper>','exec'),scope)
    exec(WRAPPER,scope)
    return scope['_validated_green_observe_door']


def test_roof_and_side_are_removed_before_independent_hinge_fit():
    front=np.array([[x,0.,z]for x in np.linspace(-.2,.2,40)for z in np.linspace(.8,1.15,30)])
    roof=np.array([[x,y,1.15]for x in np.linspace(-.2,.2,30)for y in np.linspace(0.,.4,30)])
    side=np.array([[.2,y,z]for y in np.linspace(0.,.4,25)for z in np.linspace(.8,1.15,25)])
    cloud=np.vstack([front,roof,side])
    panel=dict(points=cloud,position=np.median(cloud,axis=0))
    handle=dict(points=np.array([[-.15,-.02,.95],[-.145,-.02,.95],[-.15,-.02,.96],[-.145,-.02,.96]]))
    face,selected=observe(panel,handle)('green cabinet door')
    assert selected is handle
    assert face is not panel
    assert len(face['points'])<len(cloud)
    assert np.max(np.abs(face['points'][:,1]))<.008
    assert np.ptp(face['points'][:,2])>.3


def test_unresolved_body_does_not_become_a_door_panel():
    panel=dict(points=np.zeros((10,3)),position=np.zeros(3))
    handle=dict(points=np.zeros((4,3)))
    assert observe(panel,handle)('green cabinet door') is None


def test_other_fixture_observation_keeps_original_behavior():
    panel=dict(points=np.zeros((10,3)));handle=dict(points=np.zeros((4,3)))
    result=observe(panel,handle)('microwave door',closer=True)
    assert result[0] is panel and result[1] is handle


def test_builder_rejects_reapplication_instead_of_creating_recursive_alias():
    baseline=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_33.py')).read_text()
    patched=patch_program(baseline)
    with pytest.raises(AssertionError,match='already applied'):
        patch_program(patched)
