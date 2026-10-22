from types import SimpleNamespace
import numpy as np

from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
from robolab.agent_tools.tools import navigation


def test_internal_navigation_shape_bridges_runtime_payload_without_new_public_tool():
    calls=[]
    shape=object()
    capability=object.__new__(Lift2ToolCapabilities)
    capability.runtime=SimpleNamespace(_agent_navigation_footprint=lambda **kw:calls.append(kw)or shape)
    assert capability.navigation_planning_footprint(body_only=True)is shape
    assert calls==[{'body_only':True,'include_payload':True}]


def test_docking_can_request_payload_but_surface_measurement_keeps_chassis_scope(monkeypatch):
    body=object();carried=object();calls=[]
    monkeypatch.setattr(navigation,'_lift2_footprint_model',lambda check:SimpleNamespace(build_body=lambda joints:body))
    ctx=SimpleNamespace(execution_check=None,navigation=SimpleNamespace(
        get_current_joint_positions=lambda:np.zeros(20),
        navigation_planning_footprint=lambda **kw:calls.append(kw)or carried))
    assert navigation._current_lift2_body_footprint(ctx)is body
    assert not calls
    assert navigation._current_lift2_body_footprint(ctx,include_payload=True)is carried
    assert calls==[{'body_only':True}]
