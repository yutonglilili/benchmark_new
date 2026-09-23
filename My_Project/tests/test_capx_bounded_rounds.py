import importlib
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def bounded(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/'policies/cap-x'))
    # Avoid importing optional real-robot simulator registrations in unit tests.
    for name, subdir in [('capx.envs','envs'),('capx.envs.tasks','envs/tasks'),('capx.integrations','integrations')]:
        package=ModuleType(name);package.__path__=[str(ROOT/'policies/cap-x/capx'/subdir)]
        monkeypatch.setitem(sys.modules,name,package)
    module=importlib.import_module('capx.envs.bounded_trial')
    monkeypatch.setattr(module.native,'_patch_libero_goal',lambda *a:None)
    monkeypatch.setattr(module.native,'_capture_initial_visual_feedback',lambda *a:([],[],'task'))
    monkeypatch.setattr(module.native,'_query_initial_code',lambda *a:('x=1',None,None))
    monkeypatch.setattr(module.native,'_handle_multi_turn_step',lambda *a,**kw:('regenerate','x=2',None,None,[]))
    monkeypatch.setattr(module.native,'_save_trial_artifacts',lambda *a,**kw:'code.py')
    monkeypatch.setattr(module.native,'_save_trial_video',lambda *a,**kw:None)
    monkeypatch.setattr(module.native,'_extract_code',lambda text:[text])
    monkeypatch.delenv('CAPX_CODE_TIMING_ROOT',raising=False)
    monkeypatch.delenv('CAPX_STAGE_STATUS',raising=False)
    return module


class Env:
    def __init__(self,success_at=100):self.resets=0;self.executions=0;self.success_at=success_at;self.low_level_env=self
    def reset(self,**kw):self.resets+=1;return {'full_prompt':[]},{}
    def _get_observation(self):return {'full_prompt':[]}
    def compute_reward(self):return float(self.task_completed())
    def task_completed(self):return self.executions>=self.success_at
    def step(self,code):
        self.executions+=1
        return self._get_observation(),self.compute_reward(),self.task_completed(),False,{'sandbox_rc':0,'stdout':'','stderr':'','task_completed':self.task_completed()}


def run(module,env,tmp_path):
    args=SimpleNamespace(visual_differencing_model='Qwen',visual_differencing_model_server_url='http://localhost',visual_differencing_model_api_key=None,max_tokens=20480,temperature=1,reasoning_effort='medium',debug=False)
    return module.run(env,1,args,{'output_dir':str(tmp_path),'record_video':False},'feedback')


def test_success_and_ten_round_limit_without_reset(bounded,tmp_path):
    env=Env(success_at=3);summary=run(bounded,env,tmp_path)
    assert env.resets==1 and env.executions==3 and summary.task_completed
    env=Env();summary=run(bounded,env,tmp_path)
    assert env.resets==1 and env.executions==10 and summary.num_regenerations==9
    assert summary.attempts==1 and not summary.task_completed


def test_finish_checks_scene_and_does_not_execute_again(bounded,monkeypatch,tmp_path):
    monkeypatch.setattr(bounded.native,'_handle_multi_turn_step',lambda *a,**kw:('finish','',None,None,[]))
    env=Env();summary=run(bounded,env,tmp_path)
    assert env.executions==1 and env.resets==1
    assert summary.num_finishes==1 and not summary.task_completed


def test_execution_timeout_continues_without_reset(bounded,tmp_path):
    class TimeoutOnce(Env):
        def step(self,code):
            if self.executions==0:
                self.executions+=1
                raise bounded.PhaseTimeout('execution timeout')
            return super().step(code)
    env=TimeoutOnce(success_at=2);summary=run(bounded,env,tmp_path)
    assert env.resets==1 and env.executions==2 and summary.task_completed


def test_generation_timeouts_consume_all_rounds(bounded,monkeypatch,tmp_path):
    def timeout(*a):raise TimeoutError('model timeout')
    monkeypatch.setattr(bounded.native,'_query_initial_code',timeout)
    env=Env();summary=run(bounded,env,tmp_path)
    import json
    rounds=json.loads((tmp_path/'bounded_rounds.json').read_text())['rounds']
    assert len(rounds)==10 and all(r['status']=='generation_timeout' for r in rounds)
    assert env.resets==1 and env.executions==0 and not summary.task_completed


def test_real_phase_alarm_restores_deadline(bounded,monkeypatch):
    monkeypatch.delenv('CAPX_ROUND_DEADLINE_EPOCH',raising=False)
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('generation',0.03,1):time.sleep(.2)
    import os
    assert 'CAPX_ROUND_DEADLINE_EPOCH' not in os.environ


def test_first_round_has_six_minutes_and_later_round_ten(bounded,monkeypatch,tmp_path):
    from contextlib import contextmanager
    budgets=[]
    @contextmanager
    def capture(kind, seconds, index):
        if kind=='generation':budgets.append(seconds)
        yield
    monkeypatch.setattr(bounded,'phase_budget',capture)
    run(bounded,Env(success_at=2),tmp_path)
    assert budgets==[360,600]


def test_phase_clock_excludes_queue_but_enforces_active_time(bounded,monkeypatch,tmp_path):
    import os
    from robolab.benchmark.active_budget import ActiveBudget
    monkeypatch.setenv('CAPX_EXCLUDE_ADMISSION_WAIT','1')
    monkeypatch.setenv('CAPX_STAGE_STATUS',str(tmp_path/'stage.json'))
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('generation',.2,1):
            clock=ActiveBudget(os.environ['CAPX_ACTIVE_BUDGET_FILE'])
            clock.update('test','waiting')
            time.sleep(.35)  # Exceeds phase budget, but no admission yet.
            assert clock.update()['used_seconds']==0
            clock.update('test','running')
            time.sleep(.5)
    assert 'CAPX_ACTIVE_BUDGET_FILE' not in os.environ


def test_phase_alarm_never_deadlocks_on_budget_writer(bounded,monkeypatch,tmp_path):
    import fcntl,os
    monkeypatch.setenv('CAPX_EXCLUDE_ADMISSION_WAIT','1')
    monkeypatch.setenv('CAPX_STAGE_STATUS',str(tmp_path/'stage.json'))
    with bounded.phase_budget('generation',2,1):
        with open(os.environ['CAPX_ACTIVE_BUDGET_FILE']) as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            time.sleep(.25)  # Two SIGALRM ticks while the same thread owns the lock.
            fcntl.flock(stream,fcntl.LOCK_UN)
