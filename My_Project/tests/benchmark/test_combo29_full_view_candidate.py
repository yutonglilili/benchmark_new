import numpy as np

from scripts.manual.build_combo29_full_view_candidate import HELPER


def run(*,complete_after=0,held=False,nav_success=True,missing=False):
    calls=[]
    full=np.zeros((16,16),dtype=bool);full[3:12,3:12]=True
    cropped=full.copy();cropped[:5,:5]=True
    def mask(*args,**kwargs):return None if missing else full if len(calls)>=complete_after else cropped
    def nav(**kwargs):calls.append(kwargs);return dict(success=nav_success)
    scope=dict(np=np,check_object_in_hand=lambda arm:held,
        get_env_observation=lambda:(np.zeros((16,16,3)),None),
        select_visible_mask=mask,navigate_relative=nav,save_current_observation=lambda name:None)
    exec(HELPER,scope)
    return scope['combo29_full_front_view'](),calls


def test_complete_view_does_not_add_motion():
    result,calls=run()
    assert result and not calls


def test_cropped_view_is_reobserved_after_checked_retreat():
    result,calls=run(complete_after=1)
    assert result and calls==[dict(forward_m=-.15)]


def test_recurring_crop_stops_after_three_retreats():
    result,calls=run(complete_after=9)
    assert not result and len(calls)==3


def test_held_object_or_missing_mask_prevents_backoff():
    for options in [dict(held=True),dict(missing=True)]:
        result,calls=run(**options)
        assert not result and not calls


def test_navigation_rejection_ends_viewpoint_attempt():
    result,calls=run(complete_after=1,nav_success=False)
    assert not result and len(calls)==1
