"""Warm-start provenance, isolation, and completion obligations."""
from pathlib import Path

import pytest

from policies.ours.artifacts import read_json, write_json
from policies.ours.campaign import OursCampaign
from policies.ours.fix_continuation import prepare_fix, FixContinuationCampaign
from policies.ours.scheduler import Budget
from robolab.benchmark.aspire_execution import digest
from robolab.benchmark.unified import ROOT, resolve


@pytest.fixture
def prepared(tmp_path):
    cfg = resolve(ROOT/'configs/benchmark/default.yaml', 'ours', tasks=['task_06_open_doorA1'])
    source, output = tmp_path/'source', tmp_path/'output'
    write_json(source/'resolved.json', cfg)
    write_json(source/'aspire/state.json', {'tasks':{'task_06_open_doorA1':{'fix':'complete'}}})
    skill = source/'aspire/skill-library/working/README.md'
    skill.parent.mkdir(parents=True); skill.write_text('Inherited Fix development knowledge.\n')
    write_json(source/'aspire/promotions/fix/record.json', {'stage':'fix','completed_at':'2026-10-01',
        'promotion_id':'fix','skill_sha256_after':{'skill-library/working/README.md':digest(skill)}})
    dev = source/'aspire/tasks/task_06_open_doorA1/development'; dev.mkdir(parents=True)
    (dev/'fix_code.py').write_text('import traceback\nimport numpy as np\ndef calculate(x): return np.asarray(x)\n')
    (dev/'findings.md').write_text('Development-only observation.\n')
    write_json(source/'aspire/tasks/task_06_open_doorA1/evo/results.json', {'secret':'EVO_CANARY'})
    write_json(source/'aspire/tasks/task_06_open_doorA1/heldout/results.json', {'secret':'HELDOUT_CANARY'})
    return cfg, source, output


def test_import_reusable_outside_repository_and_immutable(prepared, monkeypatch, tmp_path):
    cfg, source, output = prepared
    monkeypatch.chdir(tmp_path)
    value = prepare_fix(source, output, cfg)
    assert len(value['files']) == 4
    assert value['development_seeds'] == cfg['seeds']['development']
    assert value['calibration_independent'] is False
    assert not any('evo/' in p or 'heldout/' in p for p in value['files'])
    assert prepare_fix(source, output, cfg) == value
    copied = output/value['tasks']['task_06_open_doorA1']['code']
    copied.chmod(0o644); copied.write_text('changed')
    with pytest.raises(ValueError, match='bytes changed'): prepare_fix(source, output, cfg)


def test_seed_identity_checked_on_resume(prepared):
    cfg, source, output = prepared
    prepare_fix(source, output, cfg)
    cfg['seeds']['development'] = [1, 3]
    with pytest.raises(ValueError, match='identity changed'): prepare_fix(source, output, cfg)


def _declare_documentation_revision(prepared, *, executable_change=False):
    cfg, source, output = prepared
    task = cfg['selected_tasks'][0]
    current = (ROOT/task['task_file']).read_text()
    original = current.replace('strictly more than 60', 'at least 80')
    if executable_change:
        original += '\nCHANGED_EXECUTABLE_VALUE = 1\n'
    historical = source/'original_task.py'
    historical.write_text(original)
    old = read_json(source/'resolved.json')
    old['task_assets'][task['task_id']]['task_file'] = digest(historical)
    write_json(source/'resolved.json', old)
    cfg['backend_trial'] = {'task_source_revisions': {task['task_id']: {
        'source_file': str(historical), 'source_sha256': digest(historical),
        'current_sha256': digest(ROOT/task['task_file']),
        'reason': 'Explicit documentation revision; fresh baseline uses current runtime.'}}}
    return cfg, source, output, historical


def test_documentation_revision_requires_explicit_exact_provenance_and_preserves_old_manifest(prepared):
    cfg, source, output, historical = _declare_documentation_revision(prepared)
    original_manifest = (source/'resolved.json').read_bytes()
    declaration = cfg.pop('backend_trial')
    with pytest.raises(ValueError, match='task/seed changed'):
        prepare_fix(source, output, cfg)
    cfg['backend_trial'] = declaration
    imported = prepare_fix(source, output, cfg)
    revision = imported['task_source_revisions']['task_06_open_doorA1']
    assert revision['comparison'].startswith('executable AST identical')
    assert (output/'imported/task_source_revisions/task_06_open_doorA1.py').read_bytes() == historical.read_bytes()
    assert (source/'resolved.json').read_bytes() == original_manifest
    assert prepare_fix(source, output, cfg) == imported
    cfg['backend_trial']['task_source_revisions']['task_06_open_doorA1']['current_sha256'] = '0'*64
    with pytest.raises(ValueError, match='task/seed changed'):
        prepare_fix(source, output, cfg)


def test_documentation_revision_cannot_authorize_executable_changes(prepared):
    cfg, source, output, _ = _declare_documentation_revision(prepared, executable_change=True)
    with pytest.raises(ValueError, match='changes executable syntax'):
        prepare_fix(source, output, cfg)


def test_documentation_revision_does_not_allow_seed_changes_or_tampered_source(prepared):
    cfg, source, output, historical = _declare_documentation_revision(prepared)
    historical.write_text(historical.read_text()+'\n# changed after declaration\n')
    with pytest.raises(ValueError, match='historical task source checksum mismatch'):
        prepare_fix(source, output, cfg)
    cfg['backend_trial']['task_source_revisions']['task_06_open_doorA1']['source_sha256'] = digest(historical)
    old = read_json(source/'resolved.json')
    old['task_assets']['task_06_open_doorA1']['task_file'] = digest(historical)
    old['task_assets']['task_06_open_doorA1']['seed_file'] = '0'*64
    write_json(source/'resolved.json', old)
    with pytest.raises(ValueError, match='task/seed changed'):
        prepare_fix(source, output, cfg)


def test_initial_fix_verbatim_and_library_inherited(prepared):
    cfg, source, output = prepared
    imports = prepare_fix(source, output, cfg)
    campaign = FixContinuationCampaign(cfg, output/'ours', imports=imports, experiment_root=output)
    assert (campaign.skills/'README.md').read_text() == 'Inherited Fix development knowledge.\n'
    task = cfg['selected_tasks'][0]; workspace = campaign.workspace(task, 'actor')
    root = campaign.root/'tasks'/task['task_id']
    write_json(root/'protocol.json', campaign.protocol())
    budget = Budget(root/'budget.json', {'initial':1})
    result = campaign._submit({'task':task,'workspace':workspace,'root':root}, 'initial_000', budget, 'initial')
    assert result['model_calls'] == 0 and budget.remaining('initial') == 1
    assert result['bundle']['registry'] == {'tools':{}}
    entry = imports['tasks'][task['task_id']]
    assert digest(Path(result['bundle']['files']['policy.py'])) == imports['files'][entry['code']]
    assert not list(Path(result['bundle']['files']['policy.py']).parents[2].glob('inputs/*'))
    assert read_json(workspace/'inputs/workspace-manifest.json')['experiment_mode']
    assert (workspace/'inputs/inherited_fix_code.py').read_bytes() == (output/entry['code']).read_bytes()
    # Restoring a campaign neither overwrites learned packages nor regenerates Fix.
    assert FixContinuationCampaign(cfg, output/'ours', imports=imports, experiment_root=output).protocol() == campaign.protocol()


def test_paired_control_preserves_selected_first(tmp_path, monkeypatch):
    campaign = object.__new__(FixContinuationCampaign)
    campaign.fix_bundles = {'task':{'version':'fix','code':'/frozen/fix.py'}}
    seen = {}
    def evaluate(self, task_root, executor, codes, name, phase, **kwargs):
        seen.update(codes=codes, phase=phase); return 'done'
    monkeypatch.setattr(OursCampaign, '_evaluate', evaluate)
    assert campaign._evaluate(tmp_path/'task', None, {'selected':Path('/selected.py')}, 'heldout','ours_heldout') == 'done'
    assert list(seen['codes']) == ['selected','fix']


def test_learning_updates_every_completed_task_without_teacher_facts(prepared, monkeypatch):
    cfg, source, output = prepared
    imports = prepare_fix(source, output, cfg)
    campaign = FixContinuationCampaign(cfg, output/'ours', imports=imports, experiment_root=output)
    tid = cfg['selected_tasks'][0]['task_id']; root = campaign.root/'tasks'/tid
    campaign.fix_bundles[tid] = {'version':'fix'}
    write_json(root/'report.json', {'selected':{'version':'selected'}, 'heldout':{'candidates':[
        {'candidate':v,'success_count':int(v=='selected'),'complete':True,
         'trials':[{'instance_id':9,'task_completed':v=='selected'}]} for v in ('selected','fix')]},
        'history':[{'sessions':{'t001':{'target':{'optimization':{'privileged_checks':[{'teacher':'PRIVATE_CANARY'}]}},
          'selection_status':'selected','closure_status':'completed','unresolved_issues':['PRIVATE_CANARY']}}}]})
    monkeypatch.setattr(OursCampaign, 'task', lambda *a:None)
    campaign.task(cfg['selected_tasks'][0], None)
    record = campaign.skills/'learning-records'/(tid+'.json')
    assert 'PRIVATE_CANARY' not in record.read_text()
    assert read_json(record)['tool_sessions'][0]['unresolved_issue_count'] == 1
    assert read_json(root/'skill_library_update.json')['status'] == 'updated'
    assert read_json(root/'fix_comparison.json')['gained_seeds'] == [9]


def test_completed_resume_requires_learning_artifact(prepared):
    cfg, source, output = prepared
    imports = prepare_fix(source, output, cfg)
    campaign = FixContinuationCampaign(cfg, output/'ours', imports=imports, experiment_root=output)
    write_json(campaign.root/'state.json', {'tasks':{'task_06_open_doorA1':{'status':'complete'}}})
    with pytest.raises(ValueError, match='missing learning/control artifact'): campaign.run()


def test_terminal_failed_attempt_updates_library_without_promoting_teacher_data(prepared, monkeypatch):
    cfg, source, output = prepared
    imports=prepare_fix(source,output,cfg)
    campaign=FixContinuationCampaign(cfg,output/'ours',imports=imports,experiment_root=output)
    task=cfg['selected_tasks'][0]
    def failure(*args):raise ValueError('unvalidated PRIVATE_CANARY position')
    monkeypatch.setattr(OursCampaign,'task',failure)
    with pytest.raises(ValueError,match='PRIVATE_CANARY'):campaign.task(task,None)
    record=campaign.skills/'learning-records'/(task['task_id']+'.json')
    assert 'PRIVATE_CANARY' not in record.read_text()
    assert read_json(record)['task_status']=='failed'
    assert not read_json(record)['validated_package_promotion_handled']
    assert read_json(campaign.root/'tasks'/task['task_id']/'skill_library_update.json')['task_status']=='failed'
    assert not list(campaign.skills.glob(task['task_id']+'/*'))


def test_cancellation_is_not_recorded_as_a_finished_failure(prepared, monkeypatch):
    cfg, source, output = prepared
    imports=prepare_fix(source,output,cfg)
    campaign=FixContinuationCampaign(cfg,output/'ours',imports=imports,experiment_root=output)
    campaign.cancelled.set()
    def interrupted(*args):raise InterruptedError('cancelled')
    monkeypatch.setattr(OursCampaign,'task',interrupted)
    with pytest.raises(InterruptedError):campaign.task(cfg['selected_tasks'][0],None)
    assert not list((campaign.skills/'learning-records').glob('*.json'))


@pytest.mark.parametrize('outer_flow', ['legacy', 'coordinated'])
def test_successful_inner_stop_keeps_fix_control_and_library_update(prepared, outer_flow):
    from policies.ours.config import resolve_method
    from tests.ours.helpers import FastRunner
    from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent
    from robolab.benchmark.aspire_execution import summarize
    cfg, source, output = prepared
    cfg['ours'] = resolve_method({'inner_mode':'privileged', 'outer_rounds':5, 'outer_flow':outer_flow})
    imports = prepare_fix(source, output, cfg)
    class Campaign(FixContinuationCampaign):
        # Synthetic numerical package replaces imported actions only in this fixture.
        def _submit(self, ctx, stage, budget, kind, **kwargs):
            result = OursCampaign._submit(self, ctx, stage, budget, kind, **kwargs)
            if kind == 'initial':
                self.fix_bundles[ctx['task']['task_id']] = result['bundle']
            return result
    class Executor(FactExecutor):
        def evaluate(self, codes, seeds, destination, phase, **kwargs):
            result = super().evaluate(codes, seeds, destination, phase, **kwargs)
            for row in result['candidates']:
                if row['candidate'].endswith('_actor_003') or 'integration_' in row['candidate']:
                    for trial in row['trials']:
                        trial['task_completed'] = True
                    row.update(summarize(row['trials'], seeds))
            write_json(destination/'iter_summary.json', result)
            return result
    campaign = Campaign(cfg, output/'ours', imports=imports, experiment_root=output,
        executor_type=Executor, agent_type=TeacherAgent, offline_type=FastRunner)
    assert campaign.run() == 0
    task = campaign.root/'tasks/task_06_open_doorA1'
    report = read_json(task/'report.json')
    assert len(report['history']) == 1
    assert len(report['history'][0]['sessions']) == 3
    assert report['history'][0]['stop_reason'].startswith('all development scenes succeeded')
    if outer_flow == 'coordinated':
        assert report['selected']['version'].startswith('outer_001_integration_001_candidate_')
        assert report['history'][0]['outer_integration']['status'] == 'completed'
    assert {row['candidate'] for row in report['heldout']['candidates']} >= {'initial_000'}
    assert read_json(task/'fix_comparison.json')['complete']
    assert read_json(task/'skill_library_update.json')['status'] == 'updated'
    learning = read_json(campaign.skills/'learning-records/task_06_open_doorA1.json')
    assert learning['outer_rounds'] == 1 and len(learning['tool_sessions']) == 3
    assert learning['training_only'] and learning['validated_package_promotion_handled']


def test_later_generation_failure_completes_validation_and_library_update(prepared, monkeypatch):
    from policies.ours.campaign import GenerationExhausted
    from policies.ours.config import resolve_method
    from tests.ours.helpers import FastRunner
    from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent
    cfg, source, output = prepared
    cfg['ours'] = resolve_method({'inner_mode': 'privileged', 'outer_rounds': 3,
        'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
        'actor_submissions_per_tool': 1})
    imports = prepare_fix(source, output, cfg)
    # Use the executable fixture package; import provenance is tested above.
    original_submit = FixContinuationCampaign._submit
    def fixture_initial(self, ctx, stage, budget, kind, **kwargs):
        if kind != 'initial':
            return original_submit(self, ctx, stage, budget, kind, **kwargs)
        result = OursCampaign._submit(self, ctx, stage, budget, kind, **kwargs)
        self.fix_bundles[ctx['task']['task_id']] = result['bundle']
        return result
    monkeypatch.setattr(FixContinuationCampaign, '_submit', fixture_initial)
    original_prepare = OursCampaign._prepare_scaffold
    def exhaust(self, ctx, number, *args, **kwargs):
        if number == 2:
            raise GenerationExhausted('bounded actor generation exhausted')
        return original_prepare(self, ctx, number, *args, **kwargs)
    monkeypatch.setattr(OursCampaign, '_prepare_scaffold', exhaust)
    campaign = FixContinuationCampaign(cfg, output/'ours', imports=imports, experiment_root=output,
        executor_type=FactExecutor, agent_type=TeacherAgent, offline_type=FastRunner)
    assert campaign.run() == 0, read_json(output/'ours/state.json')
    task = output/'ours/tasks/task_06_open_doorA1'
    report = read_json(task/'report.json')
    assert report['history'][-1]['generation_failure']
    assert report['validation'] and report['heldout']
    assert (task/'fix_comparison.json').is_file()
    assert (task/'skill_library_update.json').is_file()
    notes = read_json(campaign.skills/'learning-records/task_06_open_doorA1.json')
    assert notes['task_status'] == 'complete'
