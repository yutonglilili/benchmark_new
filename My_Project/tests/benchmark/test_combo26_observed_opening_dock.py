from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

HELPER=Path(__file__).resolve().parents[2]/'scripts/manual/combo26_observed_opening_dock_public.py'

def setup(delta=0.,docked=True,visible=True,compatible=True):
    points=np.array([[.5,0.,.8],[.5,.002,.82],[.5,-.002,.84],[.5,0.,.86]])
    panel={'points':points.copy()};previous={'points':points.copy()};fresh={'points':points+np.array([delta,0.,0.])};calls=[]
    def dock(scene):calls.append('dock');return docked
    def query(name):calls.append('query');return fresh if visible else None
    ns={'np':np,'cKDTree':cKDTree,'_validated_brown_approach_observed_door_contact':dock,
        'combo_geometry_with_handle':query,'_validated_brown_handle_fits_panel':lambda p,h:compatible,
        'save_current_observation':lambda name:calls.append('save')}
    exec(compile(HELPER.read_text(),str(HELPER),'exec'),ns)
    return ns['combo26_dock_observed_opening'],(panel,previous),fresh,calls


def test_matching_handle_preserves_panel_without_whole_panel_search():
    f,scene,fresh,calls=setup(delta=.005)
    result=f(scene)
    assert result[0]is scene[0]and result[1]is fresh
    assert calls==['dock','query','save']


def test_handle_displacement_rejects_stale_panel():
    f,scene,_,calls=setup(delta=.05)
    assert f(scene)is None and 'save'not in calls


def test_unseen_handle_does_not_reuse_old_pair():
    f,scene,_,_=setup(visible=False)
    assert f(scene)is None


def test_rejected_dock_stops_before_contact_search():
    f,scene,_,calls=setup(docked=False)
    assert f(scene)is None and calls==['dock']


def test_new_handle_must_still_fit_previous_panel():
    f,scene,_,calls=setup(compatible=False)
    assert f(scene)is None and 'save'not in calls
