from pathlib import Path
import math
import numpy as np
import pytest


@pytest.mark.parametrize('mode',['requested','alternative','rejected','drop','already','missing_support'])
def test_receiving_dock_uses_public_support_geometry_and_checks_retention(mode):
    support={'points':np.ones((20,3))};destination={'points':np.zeros((20,3))};fresh={'points':np.ones((20,3))*.3};calls=[];state={'held':True}
    def query(name):return None if mode=='missing_support'else support if name=='dining table'else fresh
    def plan(table,plate):
        np.testing.assert_array_equal(table,support['points']);np.testing.assert_array_equal(plate,destination['points']);calls.append('plan');return [0.,0.,0.]if mode=='already'else[.4,.2,.1]
    def navigate(goal):
        calls.append(('navigate',goal))
        if mode=='drop':state['held']=False
        return {'requested_goal_reached':mode!='rejected'and mode!='alternative','alternative_candidate_reached':mode=='alternative'}
    scope=dict(np=np,math=math,check_object_in_hand=lambda arm:state['held']if arm==1 else False,
        combo_query=query,get_navigation_pose=plan,navigate_to_pose=navigate,
        get_robot_position=lambda:(np.zeros(3),None,0.),save_current_observation=lambda name:calls.append('save'))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo25_public_receiving_dock.py').read_text(),scope)
    result=scope['combo25_receiving_dock']({'arm':1},'pink plate',destination)
    if mode in('rejected','drop','missing_support'):assert result is None and 'save'not in calls
    else:assert result is fresh and calls[-1]=='save'
    nav=[c for c in calls if isinstance(c,tuple)]
    assert len(nav)==(0 if mode in('already','missing_support')else 1)
