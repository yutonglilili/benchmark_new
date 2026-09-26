import json
from pathlib import Path

import pytest
from robolab.benchmark.capx_resume import prepare_resume


def fixture(tmp_path):
    config = {'selected_tasks': [{'task_id': 'task'}],
              'seeds': {'evaluation': [9, 10, 11, 12, 13]},
              'model': {'name': 'model'}}
    state = {'tasks': {}}
    for seed, status in [(9, 'complete'), (10, 'complete'),
                         (11, 'infrastructure_failed'), (12, 'running')]:
        out = tmp_path/'capx/task'/f'seed_{seed}'
        out.mkdir(parents=True)
        (out/'pilot.log').write_text(str(seed))
        native = out.parent/'model'/out.name
        native.mkdir(parents=True)
        (native/'evidence').write_text(str(seed))
        state['tasks'][f'task/seed_{seed}'] = {'status': status, 'output': str(out)}
    # Both success and ordinary task failure are valid completed results.
    return config, state


def test_resume_preserves_completed_and_archives_only_incomplete(tmp_path):
    config, state = fixture(tmp_path)
    saved = {p: p.read_bytes() for p in (tmp_path/'capx').rglob('*') if p.is_file()}
    result = prepare_resume(config, tmp_path, state, lambda out, log, seed: (seed in (9, 10), 'check'))
    assert set(result['tasks']) == {'task/seed_9', 'task/seed_10'}
    archive = Path(result['resume_history'][0])
    for p, data in saved.items():
        if any(s in p.parts for s in ('seed_9', 'seed_10')):
            assert p.read_bytes() == data
        else:
            assert not p.exists()
            assert (archive/p.relative_to(tmp_path)).read_bytes() == data
    assert json.loads((archive/'manifest.json').read_text())['retry'] == ['task/seed_11', 'task/seed_12']
    assert prepare_resume(config, tmp_path, state, lambda *a: (True, '')) == result


def test_invalid_completed_result_aborts_before_archiving(tmp_path):
    config, state = fixture(tmp_path)
    with pytest.raises(RuntimeError, match='evidence invalid'):
        prepare_resume(config, tmp_path, state, lambda *a: (False, 'missing'))
    assert not (tmp_path/'history').exists()
    assert (tmp_path/'capx/task/seed_11/pilot.log').exists()


def test_completion_before_controller_commit_is_preserved(tmp_path):
    config, state = fixture(tmp_path)
    result = prepare_resume(config, tmp_path, state, lambda *a: (True, 'valid'))
    assert all(r['status'] == 'complete' for r in result['tasks'].values())
    assert not (tmp_path/'history').exists()
