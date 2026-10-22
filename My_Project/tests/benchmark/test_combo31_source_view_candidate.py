import math

import numpy as np

from scripts.manual.build_combo31_source_view_candidate import HELPER


def run(*,found_at=None,rejected=False,initially_held=False):
    calls=[];queries=[]
    observed={'public':'qualified biscuit cloud'}
    def navigate(goal):
        calls.append(goal)
        return {'requested_goal_reached':not rejected}
    def query(name):
        queries.append(name)
        return observed if len(queries)==found_at else None
    scope=dict(np=np,math=math,navigate_to_pose=navigate,combo_query=query,
        get_robot_position=lambda:([1.,2.,0.],None,.2),
        save_current_observation=lambda name:None,
        check_object_in_hand=lambda arm:initially_held)
    exec(HELPER,scope)
    result=scope['combo31_scan_source_headings']()
    return result,calls,queries,observed


def test_qualified_observation_stops_scan_without_resetting_view():
    result,calls,queries,observed=run(found_at=2)
    assert result is observed and len(calls)==2 and len(queries)==2
    np.testing.assert_allclose(calls[-1],[1.,2.,.2+math.pi/3])


def test_unsuccessful_scan_restores_original_view():
    result,calls,queries,_=run()
    assert result is None and len(calls)==5 and len(queries)==4
    np.testing.assert_allclose(calls[-1],[1.,2.,.2])


def test_rejected_heading_does_not_supply_source_geometry():
    result,calls,queries,_=run(rejected=True,found_at=1)
    assert result is None and len(calls)==5 and not queries


def test_scan_never_starts_with_loaded_robot():
    result,calls,queries,_=run(initially_held=True)
    assert result is None and not calls and not queries
