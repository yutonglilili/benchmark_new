"""Panel localization uses the public handle mask selector before qualification."""
import ast
from pathlib import Path
import numpy as np

from scripts.manual.build_combo26_shared_handle_candidate import patch_program


def test_panel_qualification_uses_selected_handle_and_preserves_geometry_gates():
    root=Path(__file__).resolve().parents[2]
    source=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_26.py')).read_text()
    code=patch_program(source)
    function=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='combo_brown_cabinet_panel')
    y,z=np.meshgrid(np.linspace(-.15,.15,12),np.linspace(.8,1.1,12))
    points=np.column_stack((np.ones(y.size),y.ravel(),z.ravel()))
    handle={'points':np.array([[.99,-.1,.95],[.99,-.1,1.]])};selected=[]
    def select(name,**kwargs):selected.append(name);return handle
    def forbidden(*args,**kwargs):raise AssertionError('Panel must not repeat the failed text-only handle path')
    scope=dict(np=np,combo_geometry_with_handle=select,COMBO_ORIGINAL_GEOMETRY=forbidden,
        get_env_observation=lambda:(np.zeros((12,12,3)),None),
        segment_sam3_text_prompt=lambda *a:[{'mask':np.ones((12,12),dtype=bool),'score':.9}],
        get_object_pose=lambda *a,**k:(np.median(points,axis=0),[1.,0.,0.,0.],np.ptp(points,axis=0),points,None),
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        combo_vertical_door_front=lambda panel,handle,base:panel)
    exec(compile(ast.Module([function],[]),'actual_panel_qualification','exec'),scope)
    result=scope['combo_brown_cabinet_panel']()
    assert result is not None and selected==['brown cabinet door handle']
    # The same public selector does not bypass the vertical-face check.
    flat=points.copy();flat[:,2]=1.
    scope['get_object_pose']=lambda *a,**k:(np.median(flat,axis=0),[1.,0.,0.,0.],np.ptp(flat,axis=0),flat,None)
    assert scope['combo_brown_cabinet_panel']()is None
