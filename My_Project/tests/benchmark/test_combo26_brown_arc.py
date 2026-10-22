from pathlib import Path
import numpy as np
import pytest


@pytest.mark.parametrize('mode',['open','close','occupied'])
def test_brown_opening_entry_uses_shared_arc_with_fresh_public_scene(mode):
    calls=[];initial=({'panel':1},{'points':np.array([[0.,0.,.9],[0.,0.,1.]])});fresh=({'panel':2},initial[1])
    def lift(value):calls.append(('lift',value));return True
    scope=dict(np=np,_validated_brown_swing_door=lambda *a,**kw:calls.append(('old',a,kw))or 'old',
        _validated_brown_observe_door=lambda name:calls.append(('observe',name))or fresh,
        check_object_in_hand=lambda arm:mode=='occupied'and arm==1,
        get_current_eef_pose=lambda **kw:(np.array([0.,0.,1.05]),np.array([0.,0.,0.,1.])),
        get_current_joint_positions=lambda:np.r_[np.zeros(3),.3,np.zeros(16)],
        move_lift=lift,guidance_body_arc_open=lambda *a:calls.append(('arc',a))or 'new')
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo26_brown_arc_public.py').read_text(),scope)
    result=scope['_validated_brown_swing_door']('brown cabinet door',68.,direction=-1. if mode=='close'else 1.,observed=initial)
    if mode=='close':assert result=='old'and calls[0][0]=='old'
    elif mode=='occupied':assert result is False and not calls
    else:
        assert result=='new'and [c[0]for c in calls]==['lift','observe','arc']
        assert calls[0][1]==pytest.approx(.2)
        assert calls[-1][1]==('brown cabinet door',80.,0,fresh)
