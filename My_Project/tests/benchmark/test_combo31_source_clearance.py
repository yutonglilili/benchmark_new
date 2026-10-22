from pathlib import Path
import ast,math
import numpy as np
from scipy.spatial.transform import Rotation
from scripts.manual.build_combo31_source_clearance_candidate import patch_program

BASE=Path(__file__).resolve().parents[2]/'scripts/manual/combo31_measured_rotation_public.py'

def policy(retreat_success=True,slip=False):
    code=patch_program(BASE.read_text());calls=[];state={'held':True};position=np.array([.37,.25,1.2]);q=Rotation.from_matrix(np.column_stack(([0.,0.,1.],[0.,1.,0.],[-1.,0.,0.]))).as_quat()
    def retreat(arm):
        calls.append('retreat')
        if slip:state['held']=False
        return {'success':retreat_success}
    ns={'np':np,'math':math,'Rotation':Rotation,'GUIDANCE31_PREVIOUS_CARRY':lambda held:True,
        'check_object_in_hand':lambda **kw:state['held']if kw['arm']==0 else False,
        'combo_source_retreat':retreat,'save_current_observation':lambda name:calls.append('observation'),
        'get_current_eef_pose':lambda **kw:(position.copy(),q.copy()),
        'guidance31_compact_transport':lambda arm:calls.append('compact')or True,
        'get_robot_position':lambda:(np.zeros(3),None,0.)}
    exec(compile(code,'candidate','exec'),ns);return ns['guidance31_vertical_carry'],calls


def test_source_retreat_precedes_rotation_and_compact_only_once():
    f,calls=policy();held={'arm':0,'index':'public_side_edge'}
    assert f(held)and calls[:2]==['retreat','observation']and calls[-1]=='compact'
    assert f(held)and calls.count('retreat')==1


def test_rejected_retreat_does_not_rotate_or_fold():
    f,calls=policy(retreat_success=False)
    assert not f({'arm':0,'index':'public_side_edge'})and calls==['retreat']


def test_retreat_contact_loss_stops_before_rotation():
    f,calls=policy(slip=True)
    assert not f({'arm':0,'index':'public_side_edge'})and calls==['retreat']
