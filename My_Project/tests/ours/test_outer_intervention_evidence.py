"""Failed runtime interventions respect each protocol and evaluation isolation."""
import json
from pathlib import Path

import pytest
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from policies.ours.runtime import encode


def fixture(tmp_path, inner_mode):
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = resolve_method({'inner_mode':inner_mode})
    controller.seeds = {'development': [1, 2, 3, 4]}
    workspace = tmp_path / 'workspace'; workspace.mkdir()
    root = tmp_path / 'task'; (root / 'rounds').mkdir(parents=True)
    archive = {'cases': [], 'executions': []}
    for version in ['original', 'scaffold', 'candidate', 'older_unrelated']:
        for generation in [0, 1]:
            for seed in [1, 2, 3, 4, 9]:
                eid = f'{version}-{generation}-{seed}'
                cid = f'case-{eid}'
                public = Path('evidence') / eid
                directory = workspace / public; directory.mkdir(parents=True)
                allowed = [1,2,3,4] if inner_mode == 'privileged' else [1,3]
                marker = f'private-{seed}' if seed not in allowed else f'{version}-observed-failure'
                (directory / 'trace.json').write_text(json.dumps([{'step': 1, 'function': marker,
                    'args': {}, 'result': {'status': 'failed'}}]))
                archive['cases'].append({'id': cid, 'execution_id': eid, 'seed': seed,
                    'version': version, 'inputs': encode({'marker': marker}), 'output': encode([1])})
                archive['executions'].append({'id': eid, 'version': version, 'seed': seed,
                    'group': f'{version}:{seed}', 'case_ids': [cid], 'success': False,
                    'execution_success': True, 'public_evidence_dir': str(public)})
    previous = {'baseline': 'original', 'scaffold': 'scaffold', 'retained': 'original',
                'evaluated': ['original', 'scaffold', 'candidate']}
    (root / 'rounds/001.json').write_text(json.dumps(previous))
    return controller, {'workspace': workspace, 'root': root, 'archive': archive}, {'version': 'original'}


@pytest.mark.parametrize('inner_mode', ['privileged','critic'])
def test_rejected_candidate_and_scaffold_get_actual_training_trace_index(tmp_path, inner_mode):
    controller, ctx, baseline = fixture(tmp_path, inner_mode)
    result = controller._outer_evidence(ctx, baseline, 'next', previous_outer=1)
    rows = result['previous_outer_intervention_evidence']
    assert [r['version'] for r in rows] == ['scaffold', 'candidate']
    assert all(r['retained'] == 'original' for r in rows)
    assert all(len(r['records']) == (4 if inner_mode == 'privileged' else 2) for r in rows)
    for row in rows:
        for record in row['records']:
            evidence = record['execution_evidence']
            assert evidence['seed'] in ([1,2,3,4] if inner_mode == 'privileged' else [1,3])
            assert evidence['last_api_calls'][0]['function'] == row['version'] + '-observed-failure'
            data = json.loads((ctx['workspace'] / record['archive']).read_text())
            assert data['executions'][0]['id'].startswith(row['version'] + '-1-')
            assert not data['executions'][0]['success']
            assert 'private-' not in json.dumps(data)


@pytest.mark.parametrize('inner_mode', ['privileged','critic'])
def test_previous_intervention_index_excludes_private_and_unrelated_records(tmp_path, inner_mode):
    controller, ctx, baseline = fixture(tmp_path, inner_mode)
    result = controller._outer_evidence(ctx, baseline, 'next', previous_outer=1)
    encoded = json.dumps(result)
    assert 'private-' not in encoded
    assert 'older_unrelated' not in encoded
    publications = list((ctx['workspace'] / 'inputs').glob('*intervention*'))
    assert len(publications) == (8 if inner_mode == 'privileged' else 4)
    assert all('private-' not in f.read_text() for f in publications)


@pytest.mark.parametrize('previous_outer', [None, 0])
@pytest.mark.parametrize('inner_mode', ['privileged','critic'])
def test_cold_first_outer_has_no_historical_intervention_index(tmp_path, previous_outer, inner_mode):
    controller, ctx, baseline = fixture(tmp_path, inner_mode)
    (ctx['root'] / 'rounds/001.json').unlink()
    result = controller._outer_evidence(ctx, baseline, 'first', previous_outer=previous_outer)
    assert result['previous_outer_intervention_evidence'] == []
    assert len(result['development_execution_evidence']) == (4 if inner_mode == 'privileged' else 2)
