from pathlib import Path
import math,numpy as np

HELPER=Path(__file__).resolve().parents[2]/'scripts/manual/combo26_arc_endpoint_feedback_public.py'

def setup(slip=False,stalled=False,planning_failure=False):
    state={'pose':np.zeros(3),'held':True};calls=[]
    def nav(**kw):
        calls.append(kw)
        if planning_failure:return {'success':False,'failure_code':'GOAL_IN_COLLISION','planner':{'executed':False}}
        if not stalled:
            state['pose'][0]=.05
            state['pose'][2]=math.radians(5 if len(calls)==1 else 7)
        if slip:state['held']=False
        return {'success':len(calls)>1 and not stalled,'failure_code':'NAVIGATION_EXECUTION_FAILED','planner':{'executed':True,'failure_reason':'execution_timeout'}}
    ns={'np':np,'math':math,'check_object_in_hand':lambda **kw:state['held']if kw['arm']==0 else False,'get_robot_position':lambda:(np.r_[state['pose'][:2],0.],None,float(state['pose'][2])),'navigate_relative':nav}
    exec(compile(HELPER.read_text(),str(HELPER),'exec'),ns);return ns['guidance_arc_base_move'],calls


def test_retry_uses_remaining_angle_and_original_strict_tolerances():
    f,calls=setup();assert f([.05,0.,math.radians(7)])['success']
    assert len(calls)==2 and abs(calls[1]['delta_yaw']-math.radians(2))<1e-9
    assert abs(calls[1]['forward_m'])<1e-9 and abs(calls[1]['lateral_m'])<1e-9
    assert all(c['final_xy_tolerance']==.002 and c['final_yaw_tolerance']==math.radians(.25)for c in calls)


def test_contact_loss_prevents_retry():
    f,calls=setup(slip=True);assert not f([.05,0.,math.radians(7)])['success']and len(calls)==1


def test_no_physical_progress_prevents_retry():
    f,calls=setup(stalled=True);assert not f([.05,0.,math.radians(7)])['success']and len(calls)==1


def test_planning_rejection_never_retried():
    f,calls=setup(planning_failure=True);assert not f([.05,0.,math.radians(7)])['success']and len(calls)==1
