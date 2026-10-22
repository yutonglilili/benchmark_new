"""A retained departure must remain bounded and respect navigator failures."""
from scripts.manual.build_combo34_route_departure_candidate import HELPER
import pytest

FAILED=dict(success=False,failure_code='NO_COLLISION_FREE_ROOM_ROUTE',goal_pose_collision_free=True)
READY=dict(success=True,goal_pose_world_xyyaw=[1.,2.,0.])

def run(initial=None,*,held=(True,False),routes=(READY,),move_ok=True,lose=False):
    state=dict(held=list(held),moves=[],queries=[])
    results=iter(routes)
    def move(**kwargs):
        state['moves'].append(kwargs)
        if lose:state['held'][0]=False
        return dict(success=move_ok)
    def route(destination):state['queries'].append(destination);return next(results)
    scope=dict(check_object_in_hand=lambda arm:state['held'][arm],
        navigate_relative=move,get_room_navigation_route=route)
    exec(HELPER,scope)
    result=scope['combo34_route_after_retained_departure']('dining_room.transfer',
        dict(FAILED if initial is None else initial))
    return result,state

def test_existing_success_has_no_extra_movements():
    result,state=run(READY)
    assert result==READY and not state['moves']and not state['queries']

@pytest.mark.parametrize('routes,count',[( (READY,),1),((FAILED,READY),2)])
def test_stop_departing_as_soon_as_fresh_route_is_available(routes,count):
    result,state=run(routes=routes)
    assert result==READY and len(state['moves'])==count
    assert state['moves']==[dict(forward_m=-.12)]*count

def test_two_failed_refreshes_never_fabricate_route_success():
    result,state=run(routes=(FAILED,FAILED))
    assert not result['success']and len(state['moves'])==2

@pytest.mark.parametrize('held',[(False,False),(True,True)])
def test_unsupported_holding_state_does_not_move(held):
    result,state=run(held=held)
    assert not result['success']and not state['moves']

def test_colliding_goal_is_not_escaped_by_this_policy():
    result,state=run({**FAILED,'goal_pose_collision_free':False})
    assert not result['success']and not state['moves']

def test_failed_or_partial_navigation_prevents_retry():
    result,state=run(move_ok=False)
    assert not result['success']and len(state['moves'])==1 and not state['queries']

def test_contact_loss_stops_without_requesting_another_room_route():
    result,state=run(lose=True)
    assert not result['success']and len(state['moves'])==1 and not state['queries']
