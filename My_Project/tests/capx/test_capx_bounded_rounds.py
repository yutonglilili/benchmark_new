import importlib
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT=Path(__file__).resolve().parents[2]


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


def test_slow_status_write_does_not_reenter_signal_handler(bounded, monkeypatch, tmp_path):
    import json
    import capx.envs.phase_budget as budget
    monkeypatch.setenv('CAPX_EXCLUDE_ADMISSION_WAIT', '1')
    monkeypatch.setenv('CAPX_STAGE_STATUS', str(tmp_path/'stage.json'))
    original = budget._write_status
    depth = 0
    maximum = 0
    calls = 0

    def slow_write(path, payload):
        nonlocal depth, maximum, calls
        depth += 1
        maximum = max(maximum, depth)
        try:
            if 'active_seconds' in payload:
                calls += 1
                time.sleep(.25)  # Longer than two alarm intervals.
            original(path, payload)
        finally:
            depth -= 1

    monkeypatch.setattr(budget, '_write_status', slow_write)
    with budget.phase_budget('generation', 3, 1):
        time.sleep(.8)
    assert calls >= 2 and maximum == 1
    assert json.loads((tmp_path/'stage.json').read_text())['status'] == 'ended'
    assert not list(tmp_path.glob('*.tmp'))


def test_callback_timeout_is_deferred_to_step_boundary_and_recovers(bounded, monkeypatch, tmp_path):
    import json
    from capx.envs.timeouts import guard_simulation_step, TrialTimeout
    monkeypatch.setenv('CAPX_STAGE_STATUS', str(tmp_path/'stage.json'))
    swallowed = []

    def kit_step():
        try:
            time.sleep(.2)
        except TrialTimeout:
            swallowed.append(True)  # Kit's callback exception boundary.
        return 'step result'

    step = guard_simulation_step(kit_step)
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('execution', .03, 1):
            step()
            pytest.fail('execution continued after Kit swallowed the timeout')
    assert swallowed == []  # No Python exception injected into native callbacks.
    assert json.loads((tmp_path/'stage.json').read_text())['status'] == 'timeout'
    with bounded.phase_budget('execution', 1, 2):
        assert step() == 'step result'
    assert json.loads((tmp_path/'stage.json').read_text())['status'] == 'ended'


def test_disarmed_alarm_still_stops_step_and_next_round_recovers(bounded, monkeypatch, tmp_path):
    import signal
    import json
    from capx.envs.timeouts import guard_simulation_step
    monkeypatch.setenv('CAPX_STAGE_STATUS', str(tmp_path/'stage.json'))
    calls = []
    def step():
        calls.append(True)
        time.sleep(.06)
    guarded = guard_simulation_step(step)
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('execution', .03, 1):
            signal.setitimer(signal.ITIMER_REAL, 0)
            guarded()
            pytest.fail('lost alarm allowed execution to continue')
    assert len(calls) == 1
    assert json.loads((tmp_path/'stage.json').read_text())['status'] == 'timeout'
    with bounded.phase_budget('execution', 1, 2):
        guarded()
    assert len(calls) == 2


def test_lost_alarm_over_budget_return_cannot_be_marked_success(bounded):
    import signal
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('execution', .02, 1):
            signal.setitimer(signal.ITIMER_REAL, 0)
            time.sleep(.04)


def test_deadline_checked_before_starting_next_step(bounded):
    import signal
    from capx.envs.timeouts import guard_simulation_step
    calls = []
    guarded = guard_simulation_step(lambda: calls.append(True))
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('execution', .02, 1):
            signal.setitimer(signal.ITIMER_REAL, 0)
            time.sleep(.04)
            guarded()
    assert calls == []


def test_native_gil_stall_leaves_stack_before_return(bounded, monkeypatch, tmp_path):
    import ctypes
    import signal
    monkeypatch.setenv('CAPX_STAGE_STATUS', str(tmp_path/'stage.json'))
    # PyDLL holds the GIL: a Python watchdog thread cannot diagnose this stall.
    libc = ctypes.PyDLL(None)
    libc.usleep.argtypes = [ctypes.c_uint]
    libc.usleep.restype = ctypes.c_int
    with pytest.raises(bounded.PhaseTimeout):
        with bounded.phase_budget('execution', .02, 1):
            signal.setitimer(signal.ITIMER_REAL, 0)
            libc.usleep(1200000)
    text = (tmp_path/'execution-timeout-round-1.stacks.log').read_text()
    assert 'test_native_gil_stall_leaves_stack_before_return' in text
    assert 'Timeout' in text


def test_round_six_lost_alarm_advances_to_seven_without_reset(bounded, monkeypatch, tmp_path):
    import json
    import signal
    from capx.envs.timeouts import guard_simulation_step
    real_budget = bounded.phase_budget
    monkeypatch.setattr(bounded, 'phase_budget', lambda kind, seconds, index:
                        real_budget(kind, .02 if kind == 'execution' and index == 6 else seconds, index))

    class LostAlarmOnSix(Env):
        def step(self, code):
            if self.executions == 5:
                self.executions += 1
                signal.setitimer(signal.ITIMER_REAL, 0)
                guard_simulation_step(lambda: time.sleep(.04))()
                pytest.fail('sixth-round timeout did not escape')
            return super().step(code)

    env = LostAlarmOnSix(success_at=7)
    summary = run(bounded, env, tmp_path)
    rounds = json.loads((tmp_path/'bounded_rounds.json').read_text())['rounds']
    assert env.resets == 1 and env.executions == 7 and summary.task_completed
    assert rounds[5]['status'] == 'execution_timeout'
    assert rounds[6]['status'] == 'executed'


def test_fast_exit_cancels_native_diagnostic_timer(bounded, monkeypatch, tmp_path):
    monkeypatch.setenv('CAPX_STAGE_STATUS', str(tmp_path/'stage.json'))
    with bounded.phase_budget('execution', .03, 1):
        pass
    time.sleep(1.1)
    assert 'Timeout' not in (tmp_path/'execution-timeout-round-1.stacks.log').read_text()


def test_combo_progress_is_written_during_code_and_survives_timeout(bounded, tmp_path):
    import json
    import torch
    from robolab.tasks.combo_skill_tasks import evaluation as ev
    from robolab.tasks.combo_skill_tasks.progress_recording import make_observer
    from tests.assets.test_combo_skill_tasks import World

    class LiveProgress(Env):
        def __init__(self):
            super().__init__(success_at=2)
            self.world = World(n=1)
        def step(self, code):
            self.executions += 1
            conditions = {'pick': torch.tensor([True]), 'place': torch.tensor([self.executions == 2])}
            ev.progress(self.world, 'task', conditions, {'place': ['pick']}, ['place'],
                        torch.tensor([self.executions]),
                        observer_factory=lambda: make_observer('task', {'pick': {}, 'place': {'after': ['pick']}}))
            # Inspect while env.step/code is still on the stack, before runner persist.
            data = json.loads((tmp_path/'subtask_progress.json').read_text())
            assert data['environments'][0]['completed'] == self.executions
            assert data['context']['round'] == self.executions
            if self.executions == 1:
                raise bounded.PhaseTimeout('simulated execution timeout')
            return self._get_observation(), 1., True, False, {'sandbox_rc': 0, 'stdout': '', 'stderr': '', 'task_completed': True}
    env = LiveProgress()
    summary = run(bounded, env, tmp_path)
    assert summary.task_completed and env.resets == 1
    data = json.loads((tmp_path/'subtask_progress.json').read_text())
    assert data['environments'][0]['stages']['pick']['first_completed_step'] == 1
    assert data['environments'][0]['task_success']


def test_short_trial_arms_and_exports_recorder(bounded, monkeypatch, tmp_path):
    import json
    calls = []
    class Recorder:
        episode_index = None
        def set_episode_index(self, index):
            self.episode_index = index
        def export_episodes(self):
            assert self.episode_index == 0
            calls.append('export')
            (tmp_path/'data.hdf5').touch()
    env = Env(success_at=1)
    env._backend = SimpleNamespace(env=SimpleNamespace(recorder_manager=Recorder()))
    monkeypatch.setattr(bounded, 'flush_progress', lambda **kwargs: calls.append(kwargs.get('phase')))
    run(bounded, env, tmp_path)
    assert env.resets == 1 and env.executions == 1
    assert calls[-2:] == ['export', 'trial_finished']
    assert json.loads((tmp_path/'trajectory_finalization.json').read_text())['hdf5_exists']
