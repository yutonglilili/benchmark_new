"""Observer parity, live persistence, resets and final-state regression."""
import json
from argparse import Namespace
from pathlib import Path

import pytest
import torch

from robolab.tasks.combo_skill_tasks import evaluation as ev
from robolab.tasks.combo_skill_tasks import progress_recording as recording
from robolab.benchmark.aspire_execution import summarize
from policies.aspire_family.evaluate import _write_benchmark_results
from tests.assets.test_combo_skill_tasks import World, declarations, TASK_DIR


def snapshot(path):
    return json.loads((path / 'subtask_progress.json').read_text())


def events(path):
    return [json.loads(s) for s in (path / 'subtask_events.jsonl').read_text().splitlines()]


@pytest.mark.parametrize('path', sorted(TASK_DIR.glob('task_*.py')), ids=lambda p: p.stem)
def test_recording_preserves_all_ten_tasks_success_and_regression(path, tmp_path):
    stages = declarations(path)['STAGES']
    deps = {n: s.get('after', []) for n, s in stages.items()}
    finals = [n for n, s in stages.items() if s.get('final')]
    worlds = [World(), World()]
    writer = recording.ProgressRecorder(tmp_path, path.stem, stages)
    values = {n: torch.zeros(2, dtype=torch.bool) for n in stages}
    for tick, name in enumerate(stages):
        values[name][:] = True
        guards = {n: values[s['near']] for n, s in stages.items() if 'near' in s}
        args = (values, deps, finals, torch.full((2,), tick), guards)
        a = ev.progress(worlds[0], 'task', *args)
        b = ev.progress(worlds[1], 'task', *args, observer_factory=lambda: writer)
        assert torch.equal(a[1], b[1])
        assert all(torch.equal(a[0][n], b[0][n]) for n in stages)
    assert b[1].all()
    values[finals[0]][0] = False
    _, success = ev.progress(worlds[1], 'task', values, deps, finals, torch.full((2,), len(stages)))
    rows = snapshot(tmp_path)['environments']
    assert success.tolist() == [False, True]
    assert rows[0]['fraction'] == 1 and not rows[0]['task_success']
    assert rows[1]['task_success']
    assert rows[0]['total'] == len(stages)  # no artificial final_state item


def test_updates_inside_long_execution_idempotency_reset_and_round_flush(tmp_path):
    world = World()
    stages = {'pickup': {}, 'place': {'after': ['pickup'], 'final': True}}
    writer = recording.ProgressRecorder(tmp_path, 'task', stages, interval=999)
    deps = {'place': ['pickup']}
    values = {'pickup': torch.tensor([True, False]), 'place': torch.tensor([False, False])}
    def step(tick):
        return ev.progress(world, 'task', values, deps, ['place'], torch.tensor(tick), observer_factory=lambda: writer)
    step([1, 1])
    assert snapshot(tmp_path)['environments'][0]['completed'] == 1
    values['place'][0] = True
    step([1, 1])
    assert len([e for e in events(tmp_path) if e['event']=='milestone_completed']) == 1
    step([2, 2])
    assert snapshot(tmp_path)['environments'][0]['task_success']
    world.states['task']['__reset__']([1])
    step([2, 0])
    rows = snapshot(tmp_path)['environments']
    assert next(e for e in rows if e['env_id']==0)['task_success']
    assert next(e for e in rows if e['env_id']==1)['completed']==0
    recording.flush_progress(round=2, phase='execution_timeout')
    assert snapshot(tmp_path)['context']['phase']=='execution_timeout'
    assert len([e for e in events(tmp_path) if e['event']=='milestone_completed']) == 2
    # Event log survives another process/recorder writing into the same directory.
    another = recording.ProgressRecorder(tmp_path, 'task', stages)
    another.reset([0])
    assert len([e for e in events(tmp_path) if e['event']=='milestone_completed']) == 2


def test_scored_stages_exclude_internal_steps_and_final_regression(tmp_path):
    world = World()
    stages = {'open': {}, 'grasp': {'after': ['open']},
              'place': {'after': ['grasp'], 'final': True}}
    writer = recording.ProgressRecorder(tmp_path, 'task', stages,
                                        score_stages=('open', 'place'))
    values = {name: torch.zeros(2, dtype=torch.bool) for name in stages}
    deps = {name: spec.get('after', []) for name, spec in stages.items()}
    for tick, name in enumerate(stages):
        values[name][:] = True
        ev.progress(world, 'task', values, deps, ['place'], torch.full((2,), tick),
                    observer_factory=lambda: writer)
    assert snapshot(tmp_path)['environments'][0]['score'] == 1.0
    values['place'][:] = False
    ev.progress(world, 'task', values, deps, ['place'], torch.full((2,), 3))
    row = snapshot(tmp_path)['environments'][0]
    assert row['completed'] == 2 and row['total'] == 2
    assert row['fraction'] == 1.0 and row['score'] == 0.5


def test_three_equal_milestones_round_to_two_decimals(tmp_path):
    stages = {'open': {}, 'place': {'final': True}, 'close': {'final': True}}
    writer = recording.ProgressRecorder(tmp_path, 'task', stages,
                                        score_stages=('open', 'place', 'close'))
    ev.progress(World(), 'task', {'open': torch.ones(2, dtype=torch.bool),
                                 'place': torch.zeros(2, dtype=torch.bool),
                                 'close': torch.zeros(2, dtype=torch.bool)}, {},
                ['place', 'close'], torch.zeros(2, dtype=torch.long),
                observer_factory=lambda: writer)
    row = snapshot(tmp_path)['environments'][0]
    assert row['completed'] == 1 and row['total'] == 3
    assert row['score'] == 0.33


def test_final_condition_change_in_same_step_updates_terminal_score(tmp_path):
    world = World()
    stages = {'place': {'final': True}}
    writer = recording.ProgressRecorder(tmp_path, 'task', stages)
    values = {'place': torch.ones(2, dtype=torch.bool)}
    tick = torch.zeros(2, dtype=torch.long)
    ev.progress(world, 'task', values, {}, ['place'], tick,
                observer_factory=lambda: writer)
    values['place'][0] = False
    ev.progress(world, 'task', values, {}, ['place'], tick)
    rows = snapshot(tmp_path)['environments']
    assert rows[0]['fraction'] == 1.0
    assert rows[0]['score'] == 0.0
    assert rows[0]['task_success'] is False
    assert rows[1]['score'] == 1.0


def test_new_trial_flush_only_updates_its_active_recorder(tmp_path):
    old_dir = tmp_path / 'old'
    new_dir = tmp_path / 'new'
    stages = {'place': {'final': True}}
    old = recording.ProgressRecorder(old_dir, 'old_task', stages)
    old.reset([0])
    new = recording.ProgressRecorder(new_dir, 'new_task', stages)
    new.reset([0])
    ev.progress(World(), 'new_task', {'place': torch.ones(2, dtype=torch.bool)},
                {}, ['place'], torch.zeros(2, dtype=torch.long),
                observer_factory=lambda: new)
    old_snapshot = snapshot(old_dir)
    recording.flush_progress(boundary='trial_finished')
    assert snapshot(old_dir) == old_snapshot
    assert snapshot(new_dir)['task'] == 'new_task'
    assert snapshot(new_dir)['context']['boundary'] == 'trial_finished'


def test_next_seed_does_not_relabel_previous_snapshot(tmp_path, monkeypatch):
    first = tmp_path / 'seed_12'
    second = tmp_path / 'seed_16'
    monkeypatch.setenv('SEED_ID', '12')
    recording.configure_progress(first, seed=12, phase='aspire_heldout')
    writer = recording.ProgressRecorder(first, 'task', {'open': {}})
    ev.progress(World(), 'task', {'open': torch.ones(1, dtype=torch.bool)},
                {}, [], torch.zeros(1, dtype=torch.long),
                observer_factory=lambda: writer)
    assert snapshot(first)['seed'] == 12
    # The resident evaluator updates the process environment before it
    # configures the next output directory and flushes the prior observer.
    monkeypatch.setenv('SEED_ID', '16')
    recording.configure_progress(second, seed=16, phase='aspire_heldout')
    assert snapshot(first)['seed'] == 12
    assert snapshot(first)['context']['seed'] == 12
    assert writer.directory == second


def test_dependency_and_proximity_explain_unacquired_milestone(tmp_path):
    w = World()
    writer = recording.ProgressRecorder(tmp_path, 'task', {'pick': {}, 'place': {}})
    ev.progress(w, 'task', {'pick': torch.tensor([False, True]), 'place': torch.ones(2, dtype=torch.bool)},
                {'place': ['pick']}, ['place'], torch.zeros(2, dtype=torch.long),
                {'place': torch.tensor([True, False])}, observer_factory=lambda: writer)
    rows = snapshot(tmp_path)['environments']
    assert rows[0]['stages']['place']['missing_dependencies']==['pick']
    assert not rows[1]['stages']['place']['proximity_satisfied']
    assert not rows[1]['stages']['place']['completed']


def test_recording_io_failure_does_not_change_success(tmp_path):
    target = tmp_path/'not-a-directory'
    target.write_text('occupied')
    writer = recording.ProgressRecorder(target, 'task', {'place': {}})
    _, result = ev.progress(World(), 'task', {'place': torch.ones(2, dtype=torch.bool)}, {}, ['place'],
                           torch.zeros(2, dtype=torch.long), observer_factory=lambda: writer)
    assert result.all() and writer.last_error


def test_combo_ranking_summary_requires_real_progress():
    complete = {'status': 'complete', 'instance_id': 5, 'task_completed': False,
                'progress': {'score': 0.67}}
    assert summarize([complete], [5], combo_task=True)['mean_progress_score'] == 0.67
    with pytest.raises(ValueError, match='missing subtask progress'):
        summarize([{key: value for key, value in complete.items() if key != 'progress'}],
                  [5], combo_task=True)


def test_native_result_uses_recorded_score_and_rejects_mismatch(tmp_path, monkeypatch):
    task_file = TASK_DIR / 'task_25_drawer_apple_basket.py'
    run_dir = tmp_path / 'run'
    native_trial = run_dir / 'trial_01_sandboxrc_0_reward_0.000_taskcompleted_0'
    native_trial.mkdir(parents=True)
    config = tmp_path / 'config.yaml'
    config.write_text('test: true\n')
    service = tmp_path / 'service.yaml'
    service.write_text('test: true\n')
    monkeypatch.setenv('SEED_ID', '5')
    recording.configure_progress(run_dir, seed=5, phase='aspire_fix_loop')
    stages = {'open': {}, 'place': {'final': True}, 'close': {'final': True}}
    writer = recording.ProgressRecorder(run_dir, task_file.stem, stages)
    ev.progress(World(), 'task', {'open': torch.ones(2, dtype=torch.bool),
                                 'place': torch.zeros(2, dtype=torch.bool),
                                 'close': torch.zeros(2, dtype=torch.bool)}, {},
                ['place', 'close'], torch.zeros(2, dtype=torch.long),
                observer_factory=lambda: writer)
    progress_path = run_dir / 'subtask_progress.json'
    payload = json.loads(progress_path.read_text())
    payload['environments'] = payload['environments'][:1]
    progress_path.write_text(json.dumps(payload))
    args = Namespace(task_file=task_file, instance_ids=[5], replay_code=None,
                     service_config=service, model='test', protocol='aspire_fix_loop',
                     evaluation_mode='minimal', result_architecture='aspire')
    result_path = _write_benchmark_results(
        args=args, task_name=task_file.stem, run_output_dir=run_dir,
        generated_config=config, elapsed_time_s=1.0, run_error=None)
    task = json.loads(result_path.read_text())['architectures']['aspire']['protocols']['aspire_fix_loop']['tasks'][task_file.stem]
    assert task['mean_progress_score'] == 0.33
    assert task['trials'][0]['progress']['score'] == 0.33
    payload['environments'][0]['score'] = 1.0
    progress_path.write_text(json.dumps(payload))
    with pytest.raises(RuntimeError, match='progress differs'):
        _write_benchmark_results(
            args=args, task_name=task_file.stem, run_output_dir=run_dir,
            generated_config=config, elapsed_time_s=1.0, run_error=None)


def test_disabled_recording_creates_no_files(monkeypatch, tmp_path):
    monkeypatch.setenv('ROBOLAB_COMBO_PROGRESS', '0')
    recording.configure_progress(tmp_path)
    assert recording.make_observer('task', {}) is None
    assert not list(tmp_path.iterdir())
