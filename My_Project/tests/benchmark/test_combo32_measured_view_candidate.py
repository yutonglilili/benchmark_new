"""Preserve the measured pre-cleanup view and restore only with empty arms."""
from pathlib import Path
import ast
import numpy as np
import pytest
from scripts.manual.build_combo32_measured_view_candidate import HELPER,patch_fixture
from scripts.manual.build_combo32_visible_payload_candidate import patch_program as payload_patch

ROOT=Path(__file__).resolve().parents[2]
LABEL='drawer on the dining table'

def setup(*,result=True,held=False,move_ok=True):
    state=dict(lift=.096,moves=[],observations=[])
    def joints():
        values=np.zeros(20);values[3]=state['lift'];return values
    def component(*args):return result
    def clear(*args,**kwargs):state['lift']=.46;return True
    def move(value):state['moves'].append(value);state['lift']=value;return move_ok
    scope=dict(np=np,TASKS={'task_21_open_drawerA1':('pull',LABEL,None,0,None)},
        enter_room=lambda *args,**kwargs:True,home=lambda *args:True,
        check_object_in_hand=lambda **kwargs:held,run_component=component,
        open_gripper=lambda **kwargs:None,combo_clear_fixture_arm=clear,
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        get_current_joint_positions=joints,move_lift=move,
        save_current_observation=lambda name:state['observations'].append(name),
        COMBO_FIXTURE_VIEWS={},combo32_source_payload_visible=lambda:True,_log=lambda *args:None)
    exec(HELPER,scope)
    original=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_32.py')).read_text()
    original=payload_patch(original)
    start=original.index('\ndef combo_fixture(');end=original.index('\ndef ',start+2)
    exec(patch_fixture(original[start:end]),scope)
    return state,scope

def test_successful_opening_caches_lift_before_cleanup_then_restores_it():
    state,scope=setup()
    assert scope['combo_fixture']('task_21_open_drawerA1',LABEL,'dining_room')
    assert state['lift']==.46
    assert scope['COMBO_FIXTURE_LIFTS'][LABEL]==.096
    assert scope['combo32_restore_source_view']()
    assert state['moves']==[.096]
    assert state['observations'][-1]=='combo_source_drawer_restored_measured_view'

def test_failed_component_with_qualified_public_postcondition_caches_current_view():
    state,scope=setup(result=False)
    assert scope['combo_fixture']('task_21_open_drawerA1',LABEL,'dining_room')
    assert scope['COMBO_FIXTURE_LIFTS'][LABEL]==.096

def test_missing_view_cannot_invent_a_height():
    state,scope=setup()
    assert not scope['combo32_restore_source_view']()
    assert not state['moves']

def test_loaded_arm_cannot_restore_camera_carriage():
    state,scope=setup(held=True)
    scope['COMBO_FIXTURE_LIFTS'][LABEL]=.096
    assert not scope['combo32_restore_source_view']()
    assert not state['moves']

def test_failed_lift_cannot_claim_restored_view():
    state,scope=setup(move_ok=False)
    scope['COMBO_FIXTURE_LIFTS'][LABEL]=.096
    assert not scope['combo32_restore_source_view']()
    assert not state['observations']

@pytest.mark.parametrize('measured,expected',[(.46000001,.46),(-.00001,0.),(.8,None)])
def test_measured_height_only_clamps_endpoint_noise(measured,expected):
    state,scope=setup();state['lift']=measured
    assert scope['combo32_measured_lift']()==expected
