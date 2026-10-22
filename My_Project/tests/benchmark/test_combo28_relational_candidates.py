import numpy as np
import pytest

from scripts.manual.build_combo28_relational_candidate import OBSERVER


def observe(reason, *, all_invalid=False):
    first=np.zeros((16,16),dtype=bool);first[3:11,2:6]=True
    second=np.zeros((16,16),dtype=bool);second[3:11,9:13]=True
    if reason=='cropped':first[3:11,0:3]=True
    correct=np.array([[x,y,z]for x in (0.,.2,.4)for y in (0.,.15,.3)for z in (.9,1.05,1.2)])
    wrong=correct.copy()
    if reason=='flat':wrong[:,2]=.95
    if reason=='under_counter':wrong[:,2]-=.5
    points={id(first):wrong,id(second):correct}
    queries=[]
    projected=[]
    def select(pointer,**kwargs):
        queries.append(pointer)
        return first if all_invalid or len(queries)==1 else second
    def project(name,**kwargs):
        selected=kwargs['mask'];projected.append(selected)
        cloud=points[id(selected)]
        return np.median(cloud,axis=0),np.array([1.,0.,0.,0.]),np.ptp(cloud,axis=0),cloud,None
    scope=dict(np=np,get_env_observation=lambda:(np.zeros((16,16,3)),None),
        select_visible_mask=select,get_object_pose=project,
        segment_sam3_text_prompt=lambda *args:[{'mask':first,'score':.9}]if reason=='counter_overlap'else[],
        geometry_of=lambda name:{'points':np.tile([0.,0.,.85],(12,1))},
        _PERCEPTION_LABELS={},_log=lambda *args:None)
    exec(OBSERVER,scope)
    return scope['combo_open_cabinet_geometry'](),queries,projected


@pytest.mark.parametrize('reason',['cropped','flat','under_counter','counter_overlap'])
def test_full_geometry_rejection_continues_to_an_independently_verified_description(reason):
    result,queries,_=observe(reason)
    assert result is not None
    assert len(queries)==2
    np.testing.assert_allclose(result['position'],[.2,.15,1.05])


def test_all_rejected_candidates_remain_failure_and_search_is_bounded():
    result,queries,_=observe('under_counter',all_invalid=True)
    assert result is None
    assert len(queries)==3
