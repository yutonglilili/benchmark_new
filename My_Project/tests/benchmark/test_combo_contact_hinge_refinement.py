"""Calibrate a recessed visual hinge using retained public TCP motion only."""
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation


def helper():
    scope=dict(np=np,math=math,Rotation=Rotation)
    p=Path(__file__).resolve().parents[2]/'scripts/manual/combo_user_guidance_public.py'
    exec(p.read_text(),scope)
    return scope['guidance_contact_hinge_refinement']


def samples(hinge):
    start=np.array([.6,.1,1.]);q=np.array([0,0,0,1]);observed=[]
    for angle in (-7.,-14.,-22.):
        rotation=Rotation.from_euler('z',angle,degrees=True)
        position=start.copy();position[:2]=np.asarray(hinge)+rotation.apply(np.r_[start[:2]-hinge,0])[:2]
        observed.append((position,rotation.as_quat()))
    return start,q,observed


def test_contact_circle_repairs_only_observed_panel_depth():
    p,q,observed=samples(np.array([1.02,.04]))
    result=helper()(p,q,observed,np.array([1.,0.]),np.array([0.,1.,0.]))
    np.testing.assert_allclose(result,[1.,.04],atol=1e-10)


@pytest.mark.parametrize('kind',['no_rotation','large_shift','inconsistent_motion','edge_only'])
def test_contact_refinement_refuses_unreliable_or_out_of_scope_fit(kind):
    hinge=np.array([1.,.04])
    if kind=='large_shift':hinge[1]=.20
    if kind=='edge_only':hinge=np.array([1.04,0.])
    p,q,observed=samples(hinge)
    if kind=='no_rotation':observed=[(pos,q)for pos,_ in observed]
    if kind=='inconsistent_motion':observed[1][0][0]+=.10
    assert helper()(p,q,observed,np.array([1.,0.]),[0,1,0])is None
