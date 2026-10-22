"""Exercise retained public shape clearance and failed-motion safety boundaries."""
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo25_vertical_clearance_candidate import HELPER


def scenario(*, contact=True, motion='reach', roof=.88, current_z=.95):
    calls = []
    state = [np.array([0., 0., current_z]), np.array([0., 0., 0., 1.])]
    def move(target, **kwargs):
        calls.append((target, kwargs))
        if motion == 'reach':
            state[0] = np.asarray(target[0]).copy()
        elif motion == 'partial':
            state[0][2] += .005
        return motion == 'reach'
    namespace = dict(np=np, math=math, Rotation=Rotation,
        to_xyzw=lambda q: np.asarray(q)[[1,2,3,0]],
        check_object_in_hand=lambda **kw: bool(contact and not (motion == 'drop' and calls)),
        get_current_eef_pose=lambda **kw: (state[0].copy(), state[1].copy()),
        move_hand=move)
    exec(HELPER, namespace)
    held = dict(arm=0, entry_retraced=True, grasp=(np.array([0.,0.,.84]), np.array([1.,0.,0.,0.])))
    source = dict(combo_public_sphere=dict(centre=np.array([0.,0.,.82]), radius=.04, residual=.001))
    fixture = dict(points=np.column_stack([np.linspace(-.1,.1,30), np.zeros(30), np.full(30,roof)]))
    return namespace['combo25_raise_retraced_payload'], held, source, fixture, calls


def test_verified_upward_exit_preserves_xy_and_orientation():
    function, held, source, fixture, calls = scenario()
    assert function(held, source, fixture) is True
    target, kwargs = calls[0]
    np.testing.assert_allclose(target[0], [0., 0., .973])
    np.testing.assert_array_equal(target[1], [0.,0.,0.,1.])
    assert kwargs == dict(arm=0, allow_lift=True)


@pytest.mark.parametrize('change', ['no_retrace','no_model','bad_radius','bad_residual','body_below_roof','partial_fixture'])
def test_unqualified_public_geometry_does_not_command(change):
    function, held, source, fixture, calls = scenario()
    if change == 'no_retrace': held['entry_retraced'] = False
    if change == 'no_model': source.clear()
    if change == 'bad_radius': source['combo_public_sphere']['radius'] = .2
    if change == 'bad_residual': source['combo_public_sphere']['residual'] = .01
    if change == 'body_below_roof': fixture['points'][:,2] = 1.
    if change == 'partial_fixture': fixture['points'] = fixture['points'][:4]
    assert function(held, source, fixture) is None
    assert calls == []


@pytest.mark.parametrize('motion', ['no_motion','partial','drop'])
def test_failed_or_partial_attempt_stops_instead_of_claiming_clearance(motion):
    function, held, source, fixture, calls = scenario(motion=motion)
    assert function(held, source, fixture) is False
    assert len(calls) == 1


def test_contact_loss_before_attempt_stops():
    function, held, source, fixture, calls = scenario(contact=False)
    assert function(held, source, fixture) is False
    assert calls == []
