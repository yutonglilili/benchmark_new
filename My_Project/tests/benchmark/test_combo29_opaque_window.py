from pathlib import Path
import math,itertools

import numpy as np
import pytest
from scipy.ndimage import binary_dilation


@pytest.mark.parametrize('mixed',[False,True])
def test_window_projection_excludes_dark_glass_and_requires_thin_vertical_plane(mixed):
    mask=np.zeros((120,160),bool);mask[25:70,30:110]=True
    points=np.array(list(itertools.product([.5],np.linspace(-.15,.15,12),[.8,1.05])))
    if mixed:points=np.concatenate([points,points+[.08,0.,0.]])
    projected=[];handle=object()
    def project(name,**kw):
        selected=kw['mask'];projected.append(selected)
        assert not selected[45,60]  # Dark transparent interior must be excluded.
        assert selected[25,60]and selected[24,60]
        return np.median(points,axis=0),[1.,0.,0.,0.],np.ptp(points,axis=0),points,None
    scope=dict(np=np,math=math,binary_dilation=binary_dilation,
        get_env_observation=lambda:(np.zeros((120,160,3),np.uint8),None),
        segment_sam3_text_prompt=lambda *a:[dict(mask=mask,score=.9)],
        get_object_pose=project,observe_microwave_handle=lambda *a:pytest.fail('reused public handle should avoid a second segmentation'),
        combo_vertical_door_front=lambda panel,*args:panel,
        get_robot_position=lambda:(np.zeros(3),None,0.))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo29_opaque_window_public.py').read_text(),scope)
    result=scope['guidance29_opaque_window_frame'](handle)
    assert (result is not None)is not mixed
    assert projected
