import numpy as np
import pytest

from scripts.manual.build_combo32_visible_payload_candidate import HELPER


def run(*,held=False,missing=False,offset=(0.,0.,0.),partial=False):
    panel=np.array([[1.,y,z]for y in np.linspace(-.2,.2,5)for z in (.7,.8,.9)])
    payload=np.array([[x,y,z]for x in (1.08,1.1)for y in (-.02,.02)for z in (.8,.83,.86)])
    payload+=offset
    if partial:payload=payload[:3]
    scope=dict(np=np,check_object_in_hand=lambda arm:held,
        combo_drawer_snack_geometry=lambda:None if missing else dict(points=payload),
        geometry_of=lambda name:dict(points=panel),get_robot_position=lambda:([0.,0.,0.],None,0.))
    exec(HELPER,scope)
    return scope['combo32_source_payload_visible']()


def test_qualified_current_payload_near_source_panel_permits_attempt():
    assert run()


@pytest.mark.parametrize('options',[
    dict(held=True),dict(missing=True),dict(partial=True),
    dict(offset=(0.,.4,0.)),dict(offset=(0.,0.,.4)),dict(offset=(-.3,0.,0.))])
def test_wrong_relation_incomplete_cloud_or_loaded_hand_cannot_bypass_component(options):
    assert not run(**options)
