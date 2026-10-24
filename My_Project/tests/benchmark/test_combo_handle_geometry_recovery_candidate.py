"""Geometry failure may reject one mask, never authorize a wrong handle."""
import ast
from pathlib import Path
import numpy as np
import pytest
from scripts.manual.build_combo_handle_geometry_recovery_candidate import patch_program

ROOT=Path(__file__).resolve().parents[2]

def candidate_function():
    baseline=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_33.py')).read_text()
    # Only the helper under test is executed; no policy run or simulator import.
    patched=patch_program(baseline)
    tree=ast.parse(patched)
    return next(n for n in tree.body if isinstance(n,ast.FunctionDef)
        and n.name=='combo_blue_handle_candidates')

def run(results,matches=None):
    calls=[]
    masks=[np.ones((4,4),dtype=bool)for _ in results]
    items=[dict(mask=mask,score=.9-i*.05)for i,mask in enumerate(masks)]
    def project(*args,**kwargs):
        result=results[len(calls)];calls.append(kwargs)
        if isinstance(result,Exception):raise result
        return result
    checks=iter(matches if matches is not None else [True]*len(results))
    scope=dict(np=np,get_env_observation=lambda:(np.zeros((4,4,3)),None),
        segment_sam3_text_prompt=lambda *args:items,get_object_pose=project,
        handle_fits_panel=lambda *args:next(checks),_PERCEPTION_LABELS={},_log=lambda *args:None)
    exec(compile(ast.Module([candidate_function()],[]),'helper','exec'),scope)
    return scope['combo_blue_handle_candidates']('cabinet handle',{}),calls

def geometry():
    return np.ones(3),np.array([1.,0.,0.,0.]),np.ones(3),np.ones((12,3)),None

@pytest.mark.parametrize('message',[
    'QH6154 Qhull precision error: Initial simplex is flat',
    'Object segmentation contains fewer than four inlier 3D points'])
def test_known_geometry_failure_skips_to_next_candidate(message):
    result,calls=run([RuntimeError(message),geometry()])
    assert result is not None and len(calls)==2

def test_all_degenerate_masks_return_no_handle():
    result,calls=run([RuntimeError('Qhull error')]*2)
    assert result is None and len(calls)==2

def test_unrelated_service_or_dependency_error_is_not_hidden():
    with pytest.raises(RuntimeError,match='dependency unavailable'):
        run([RuntimeError('dependency unavailable'),geometry()])

def test_geometry_still_requires_original_panel_match():
    result,calls=run([RuntimeError('Qhull error'),geometry()],[False])
    assert result is None and len(calls)==2
