from pathlib import Path

import pytest

from scripts.ours.fix_pilot import TASKS, FixPilot, PilotRunner, prepare_import
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from policies.ours.registry import fingerprint
from policies.ours.scheduler import Budget
from robolab.benchmark.unified import ROOT, resolve
from robolab.benchmark.aspire_execution import digest, write_json
from tests.ours.helpers import read_json


def source_fixture(tmp_path, cfg):
    source = tmp_path / 'aspire_source'
    state = {'tasks': {tid: {'fix': 'complete'} for tid in TASKS}}
    write_json(source / 'aspire/state.json', state)
    write_json(source / 'resolved.json', cfg)
    library = source / 'aspire/skill-library/working/README.md'
    library.parent.mkdir(parents=True); library.write_text('Inherited development skills.\n')
    write_json(source / 'aspire/promotions/fix/record.json', {
        'stage': 'fix', 'completed_at': '2026-10-01', 'promotion_id': 'fix',
        'skill_sha256_after': {'skill-library/working/README.md': digest(library)}})
    for task in cfg['selected_tasks']:
        root = source / 'aspire/tasks' / task['task_id']
        dev = root / 'development'; dev.mkdir(parents=True)
        (dev / 'fix_code.py').write_text('import numpy as np\ndef calculate(x): return np.asarray(x)\n')
        (dev / 'findings.md').write_text('Prior development-only finding.\n')
        write_json(dev / 'initial/iter_summary.json', {'candidates': []})
        for seed in (1, 2, 3, 4):
            trial = dev / f'initial/fix/seed_{seed:02d}/attempts/001'
            write_json(trial / 'trace.json', [{'seed': seed, 'public': True}])
            write_json(trial / 'private_predicates.json', {'private': 'CANARY'})
        write_json(root / 'evo/results.json', {'private': 'EVO_CANARY'})
        write_json(root / 'fix-stage2/results.json', {'private': 'HELDOUT_CANARY'})
    return source


def test_import_whitelist_and_snapshot_identity(tmp_path):
    cfg = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours', tasks=TASKS)
    source = source_fixture(tmp_path, cfg); output = tmp_path / 'pilot'
    manifest = prepare_import(source, output, cfg)
    assert manifest['calibration_independent'] is False
    assert {e['seed'] for t in manifest['tasks'].values() for e in t['evidence']} == {1, 3}
    assert all('evo/' not in p and 'fix-stage2' not in p and 'private_predicates' not in p for p in manifest['files'])
    assert prepare_import(source, output, cfg) == manifest
    changed = output / manifest['tasks'][TASKS[0]]['code']; changed.chmod(0o644); changed.write_text('changed')
    with pytest.raises(ValueError, match='snapshot changed'): prepare_import(source, output, cfg)


def test_retry_import_is_bound_to_actual_task_subset(tmp_path):
    cfg = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours', tasks=TASKS)
    source = source_fixture(tmp_path, cfg)
    cfg['selected_tasks'] = cfg['selected_tasks'][:1]
    output = tmp_path / 'retry'
    manifest = prepare_import(source, output, cfg)
    assert manifest['task_ids'] == TASKS[:1]
    assert set(manifest['tasks']) == {TASKS[0]}
    assert prepare_import(source, output, cfg) == manifest
    cfg['selected_tasks'] = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours', tasks=TASKS)['selected_tasks']
    with pytest.raises(ValueError, match='source or tasks changed'):
        prepare_import(source, output, cfg)


def test_initial_fix_is_verbatim_without_model_or_manual_tool_choice(tmp_path):
    cfg = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours', tasks=TASKS)
    cfg['ours'] = resolve_method({'outer_rounds': 2})
    source = source_fixture(tmp_path, cfg); output = tmp_path / 'pilot'
    manifest = prepare_import(source, output, cfg)
    campaign = FixPilot(cfg, output / 'ours', imports=manifest, experiment_root=output)
    task = cfg['selected_tasks'][0]
    workspace = campaign.workspace(task, 'actor'); task_root = campaign.root / 'tasks' / task['task_id']
    budget = Budget(task_root / 'budget.json', {'initial': 1})
    result = campaign._submit({'task': task, 'workspace': workspace, 'root': task_root},
                              'initial_000', budget, 'initial')
    bundle = result['bundle']
    assert digest(Path(bundle['files']['policy.py'])) == manifest['files'][manifest['tasks'][task['task_id']]['code']]
    assert bundle['registry'] == {'tools': {}}
    assert result['model_calls'] == 0 and budget.remaining('initial') == 1
    assert read_json(workspace / 'inputs/workspace-manifest.json')['experiment_mode']
    assert isinstance(campaign.offline_type(campaign.settings), PilotRunner)


def test_pilot_adds_current_fix_heldout_control_without_reordering_selected(tmp_path, monkeypatch):
    campaign = object.__new__(FixPilot)
    campaign.fix_bundles = {'task': {'version': 'fix', 'code': '/frozen/fix.py'}}
    seen = {}
    def evaluate(self, task_root, executor, codes, name, phase, **kwargs):
        seen.update(codes=codes, name=name, phase=phase)
        return 'evaluated'
    monkeypatch.setattr(OursCampaign, '_evaluate', evaluate)
    assert campaign._evaluate(tmp_path / 'task', None, {'selected': Path('/frozen/selected.py')},
                              'heldout', 'ours_heldout') == 'evaluated'
    assert list(seen['codes']) == ['selected', 'fix']
    assert seen['phase'] == 'ours_heldout'


def test_pilot_has_no_false_calibration_and_official_cold_start_stays_guarded(tmp_path):
    runner = PilotRunner(resolve_method({}))
    assert runner.aggregate('unused', [{'status': 'pass', 'probability_success': .9}], {}) is None
    cfg = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours', tasks=[TASKS[0]])
    cfg['initial_skills'] = '/prior/skills'
    with pytest.raises(ValueError, match='cold start forbids'):
        OursCampaign(cfg, tmp_path / 'official')


def test_foreign_public_media_is_copied_without_exposing_private_tmp(tmp_path):
    from scripts.ours.fix_pilot import relocate_public_media
    from robolab.benchmark.readonly_evidence import bind_task_tmp, reference_bindings
    workspace = tmp_path / 'actor'; (workspace / 'inputs').mkdir(parents=True)
    source = tmp_path / 'simulator-tmp'; source.mkdir()
    media = source / 'rgb.png'; media.write_bytes(b'public-image')
    (source / 'private.json').write_text('PRIVATE_CANARY')
    bind_task_tmp(workspace, tmp_path / 'actor-tmp')
    write_json(workspace / '.readonly-evidence.json', {'/tmp/rgb.png': str(media)})
    relocate_public_media(workspace, [source])
    redirects = read_json(workspace / 'inputs/media_path_redirects.json')
    copied = workspace / redirects['/tmp/rgb.png']
    assert copied.read_bytes() == media.read_bytes()
    assert reference_bindings(workspace) == {copied.resolve(): copied.resolve()}
    assert not list(workspace.rglob('private.json'))
    assert media.read_bytes() == b'public-image'
    relocate_public_media(workspace, [source])
    assert read_json(workspace / 'inputs/media_path_redirects.json') == redirects
