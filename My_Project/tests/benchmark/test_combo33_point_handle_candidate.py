"""Lower-score candidates require independent agreement and original3D fit."""
import ast
import math
from pathlib import Path
import numpy as np
import pytest

from scripts.manual.build_combo33_point_handle_candidate import patch_program


def run(point=(7,8),score=.15,compatible=True):
    baseline=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/outputs/manual_combo_formal_600s_20261021_0015/v455_prepared_source/task_33.py').read_text()
    tree=ast.parse(baseline);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='combo_blue_handle_candidates')
    code='\n'+ast.get_source_segment(baseline,fn)+'\ndef sentinel():\n    pass\n'
    mask=np.zeros((12,16),dtype=bool);mask[6:10,6:9]=True
    points=[];projections=[]
    def locate(rgb,query):points.append(query);return {query:point}
    def project(name,**kw):
        projections.append(kw['mask'])
        return np.zeros(3),np.array([1.,0.,0.,0.]),np.ones(3),np.zeros((8,3)),None
    scope=dict(np=np,math=math,get_env_observation=lambda:(np.zeros((12,16,3)),None),
        segment_sam3_text_prompt=lambda rgb,text:[dict(mask=mask,score=score)],
        point_prompt_molmo=locate,get_object_pose=project,handle_fits_panel=lambda p,h:compatible,
        _PERCEPTION_LABELS={},_log=lambda text:None)
    exec(patch_program(code),scope)
    result=scope['combo_blue_handle_candidates']('green cabinet door handle',{})
    return result,points,projections


def test_lower_score_requires_point_and_projects_selected_mask():
    result,points,projections=run()
    assert result is not None and len(points)==1 and len(projections)==1


@pytest.mark.parametrize('point',[None,(None,None),(0,0),(-1,8),(16,8),(7,float('nan'))])
def test_missing_disagreeing_or_invalid_point_never_projects(point):
    result,points,projections=run(point=point)
    assert result is None and len(points)==1 and projections==[]


def test_original_3d_panel_fit_still_required():
    result,points,projections=run(compatible=False)
    assert result is None and len(projections)==1


def test_existing_high_score_path_does_not_add_point_dependency():
    result,points,projections=run(score=.8,point=None)
    assert result is not None and points==[]and len(projections)==1


@pytest.mark.parametrize('score',[.09,float('nan')])
def test_scores_below_floor_or_nonfinite_do_not_invoke_other_models(score):
    result,points,projections=run(score=score)
    assert result is None and points==[]and projections==[]
