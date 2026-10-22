import itertools

import numpy as np
import pytest

from scripts.manual.build_combo27_live_release_candidate import HELPER


def run(*,complete=True,contact=True,span=.12,shift=.045,fresh_missing=False):
    cloud=np.array(list(itertools.product([-.5,.5],repeat=3)))*[span,.04,.02]
    cloud=np.repeat(cloud,3,axis=0)+[shift,.01,.95]
    box=np.array(list(itertools.product([-.5,.5],repeat=3)))*[.3,.25,.1]
    box=np.repeat(box,3,axis=0)+[0.,0.,.9]
    scope=dict(np=np,check_object_in_hand=lambda arm:contact,
        geometry_of=lambda name:None if fresh_missing else dict(points=cloud),
        combo27_shape_complete=lambda before,after:complete,
        get_current_eef_pose=lambda arm:([.02,0.,1.],None),_log=lambda text:None)
    exec(HELPER,scope)
    original=np.array([0.,0.,1.])
    result=scope['combo27_live_release'](dict(name='banana'),box,0,original,.91)
    return result,original,cloud


def test_fresh_object_offset_centres_observed_bounds_with_original_clearance():
    result,original,cloud=run()
    np.testing.assert_allclose(result,[-.025,-.01,.995],atol=1e-12)
    displaced=cloud+result-np.array([.02,0.,1.])
    np.testing.assert_allclose((displaced[:,:2].min(0)+displaced[:,:2].max(0))/2,[0.,0.],atol=1e-12)
    assert np.percentile(displaced[:,2],5)==pytest.approx(.935)
    np.testing.assert_array_equal(original,[0.,0.,1.])


@pytest.mark.parametrize('options',[dict(complete=False),dict(fresh_missing=True)])
def test_incomplete_observation_keeps_prior_model(options):
    result,original,_=run(**options)
    np.testing.assert_array_equal(result,original)


@pytest.mark.parametrize('options',[
    dict(contact=False),dict(span=.4),dict(shift=.20)])
def test_lost_contact_impossible_fit_or_large_correction_stops(options):
    result,_,_=run(**options)
    assert result is None
