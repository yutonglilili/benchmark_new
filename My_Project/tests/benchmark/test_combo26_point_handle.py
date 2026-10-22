from pathlib import Path
import numpy as np

HELPER=Path(__file__).resolve().parents[2]/'scripts/manual/combo26_point_handle_public.py'

def policy(mask,score=.9,point=(10,12)):
    calls=[];rgb=np.zeros((30,40,3),dtype=np.uint8)
    def segment(image,xy):
        assert image is rgb;calls.append(('point',xy));return [{'mask':mask,'score':score}]
    def project(name,**kw):
        calls.append(('project',kw));return np.array([.5,0.,.8]),np.array([1.,0.,0.,0.]),np.array([.01,.01,.05]),np.array([[.5,0.,.8],[.5,0.,.81],[.5,0.,.82],[.5,0.,.83]]),None
    ns={'np':np,'get_env_observation':lambda:(rgb,None),'point_prompt_molmo':lambda image,name:{name:point},'segment_sam3_point_prompt':segment,'get_object_pose':project}
    exec(compile(HELPER.read_text(),str(HELPER),'exec'),ns)
    return ns['combo26_point_prompt_handle'],calls


def test_point_mask_projects_selected_current_frame_mask():
    mask=np.zeros((30,40),bool);mask[8:20,9:12]=True;f,calls=policy(mask)
    assert f()['points'].shape==(4,3)
    assert calls[0]==('point',(10,12))
    np.testing.assert_array_equal(calls[1][1]['mask'],mask)


def test_low_confidence_point_mask_is_rejected():
    mask=np.zeros((30,40),bool);mask[8:20,9:12]=True;f,calls=policy(mask,score=.09)
    assert f()is None and not any(c[0]=='project'for c in calls)


def test_wide_panel_mask_is_rejected():
    mask=np.zeros((30,40),bool);mask[8:20,5:25]=True;f,calls=policy(mask)
    assert f()is None and not any(c[0]=='project'for c in calls)


def test_point_must_agree_with_mask():
    mask=np.zeros((30,40),bool);mask[8:20,25:28]=True;f,calls=policy(mask)
    assert f()is None and not any(c[0]=='project'for c in calls)


def test_cropped_handle_is_rejected():
    mask=np.zeros((30,40),bool);mask[8:20,0:3]=True;f,calls=policy(mask,point=(1,12))
    assert f()is None and not any(c[0]=='project'for c in calls)
