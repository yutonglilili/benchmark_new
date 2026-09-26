"""Observer parity, live persistence, resets and final-state regression."""
import json
from pathlib import Path

import pytest
import torch

from robolab.tasks.combo_skill_tasks import evaluation as ev
from robolab.tasks.combo_skill_tasks import progress_recording as recording
from test_combo_skill_tasks import World, declarations, TASK_DIR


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


def test_disabled_recording_creates_no_files(monkeypatch, tmp_path):
    monkeypatch.setenv('ROBOLAB_COMBO_PROGRESS', '0')
    recording.configure_progress(tmp_path)
    assert recording.make_observer('task', {}) is None
    assert not list(tmp_path.iterdir())
