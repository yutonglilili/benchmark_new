from pathlib import Path
import numpy as np
import pytest


@pytest.mark.parametrize('invalid',[None,'point','crop','merged'])
def test_point_mask_filters_geometry_before_ranking_scores(invalid):
    rgb=np.zeros((120,160,3),dtype=np.uint8);bar=np.zeros((120,160),bool);bar[66:100,81:89]=True
    merged=np.ones((120,160),bool)
    if invalid=='crop':bar[:80,81:89]=True
    if invalid=='merged':bar=merged
    point=None if invalid=='point'else[84,94]
    called=[]
    def segment(image,xy):
        called.append(xy)
        return [{'mask':merged,'score':.95},{'mask':bar,'score':.044}]
    scope=dict(np=np,point_prompt_molmo=lambda *a:{'black vertical microwave door handle':point},segment_sam3_point_prompt=segment)
    path=Path(__file__).resolve().parents[2]/'scripts/manual/combo29_point_mask_public.py';exec(path.read_text(),scope)
    result=scope['guidance29_point_handle_mask'](rgb)
    if invalid is None:
        np.testing.assert_array_equal(result,bar)
    else:assert result is None
    assert bool(called)==(invalid!='point')
