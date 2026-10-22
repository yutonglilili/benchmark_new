from pathlib import Path
import math
import numpy as np
import pytest


def load():
    calls=[];native=dict(success=False,failure_code='PAYLOAD_CONTACT_LOST')
    scope=dict(math=math,np=np,get_robot_position=lambda:(np.array([2.,3.,0.]),None,math.pi/2),
        navigate_relative=lambda **kw:calls.append(kw)or native)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo_hinge_precision_public.py').read_text(),scope)
    return scope,calls,native


def test_hinge_step_uses_public_strict_endpoint_and_preserves_contact_failure():
    s,calls,native=load()
    assert s['guidance_arc_base_move']([2.03,3.04,math.pi/2+.1])is native
    assert calls[0]['forward_m']==pytest.approx(.04)
    assert calls[0]['lateral_m']==pytest.approx(-.03)
    assert calls[0]['final_xy_tolerance']==.002
    assert calls[0]['final_yaw_tolerance']==math.radians(.25)


@pytest.mark.parametrize('goal',[[float('nan'),3.,0.],[4.,3.,math.pi/2],[2.,3.,math.pi],[2.,3.]])
def test_invalid_or_unbounded_retained_base_step_does_not_execute(goal):
    s,calls,_=load()
    assert not s['guidance_arc_base_move'](goal)['success']
    assert not calls
