from pathlib import Path
import ast,math,numpy as np
from scripts.manual.build_combo34_entry_scan_candidate import patch_program

ROOT=Path(__file__).resolve().parents[2]

def policy(visible_after_turn=True,held=False,turn_success=True):
    original='''def combo_enter_drink_room(room,names):
    def observed():return True
    if not enter_room(room,observe=False):return False
    if any(combo_query(name) is not None for name in names):return observed()
    context=get_room_context()
    route=get_room_navigation_route(room+'.observation_1')
    if not route.get('success'):return False
    return bool(navigate_to_pose(route['goal_pose_world_xyyaw']).get('requested_goal_reached'))
'''
    code=patch_program(original);state={'yaw':0.};calls=[]
    def nav(**kw):calls.append('turn');state['yaw']+=kw['delta_yaw'];return {'success':turn_success}
    def query(name):return {}if visible_after_turn and state['yaw']>math.radians(20)else None
    def context():calls.append('context');return {}
    def station(goal):calls.append('station');return {'requested_goal_reached':True}
    ns={'np':np,'math':math,'enter_room':lambda *a,**kw:True,'combo_query':query,
        'check_object_in_hand':lambda **kw:held,'get_robot_position':lambda:(np.zeros(3),None,state['yaw']),
        'navigate_relative':nav,'save_current_observation':lambda name:None,'get_room_context':context,
        'get_room_navigation_route':lambda destination:{'success':True,'goal_pose_world_xyyaw':[0.,0.,0.]},'navigate_to_pose':station}
    exec(compile(code,'candidate','exec'),ns);return ns['combo_enter_drink_room'],calls


def test_visible_entry_turn_skips_distant_observation_station():
    f,calls=policy();assert f('living_room',['Fanta bottle'])and calls==['turn']


def test_missing_target_preserves_original_station_fallback():
    f,calls=policy(visible_after_turn=False);assert f('living_room',['Fanta bottle'])and calls==['turn','turn','context','station']


def test_loaded_hand_does_not_start_view_scan():
    f,calls=policy(held=True);assert f('living_room',['Fanta bottle'])and calls==['context','station']


def test_rejected_turn_does_not_repeat_scan():
    f,calls=policy(visible_after_turn=False,turn_success=False);assert f('living_room',['Fanta bottle'])and calls==['turn','context','station']
