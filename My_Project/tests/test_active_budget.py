from robolab.benchmark.active_budget import ActiveBudget


def test_parallel_waits_do_not_extend_running_inference(monkeypatch, tmp_path):
    now = [100.]
    monkeypatch.setattr('robolab.benchmark.active_budget.time.time', lambda: now[0])
    clock = ActiveBudget(tmp_path/'budget.json'); clock.initialize(10)
    clock.update('a', 'waiting'); clock.update('b', 'waiting')
    now[0] = 120
    assert clock.update()['used_seconds'] == 0
    clock.update('a', 'running')
    now[0] = 124
    assert clock.update()['used_seconds'] == 4  # b waiting doesn't discount a
    clock.update('a', 'finished')
    now[0] = 150
    assert clock.update()['used_seconds'] == 4
    clock.update('b', 'running')
    now[0] = 153
    clock.update('b', 'finished')
    now[0] = 156
    assert clock.update()['remaining_seconds'] == 0  # tools between requests count


def test_clock_state_is_shared_across_instances(monkeypatch,tmp_path):
    now=[100.];monkeypatch.setattr('robolab.benchmark.active_budget.time.time',lambda:now[0])
    clock=ActiveBudget(tmp_path/'phase.json');clock.initialize(10)
    other=ActiveBudget(clock.path);other.update('a','running')
    now[0]=107
    assert clock.update()['remaining_seconds']==3
    clock.update('a','finished')
    assert other.update()['requests']=={}
