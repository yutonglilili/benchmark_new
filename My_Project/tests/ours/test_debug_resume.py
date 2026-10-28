"""Framework repairs preserve the existing experiment and reject live edits."""
import json
import os
from pathlib import Path

import pytest

from scripts.ours import run_fix_continuation as launcher
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method


def frozen_run(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, 'ROOT', tmp_path)
    source = tmp_path/'policies/ours/implementation.py'
    source.parent.mkdir(parents=True)
    source.write_text('VALUE = 1\n')
    output = tmp_path/'outputs/debug';output.mkdir(parents=True)
    snapshot = launcher.freeze_method(output)
    (output/'run.json').write_text(json.dumps({'pid':99999999,'process_start_ticks':'0','status':'failed'}))
    for name in ['ours/state.json','ours/tasks/completed/report.json','ours/tasks/failed/rounds/001_budget.json']:
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('preserve this checkpoint\n')
    return source,output,snapshot


def test_stopped_debug_repair_preserves_old_method_and_all_task_work(tmp_path, monkeypatch):
    source,output,snapshot=frozen_run(tmp_path,monkeypatch)
    preserved={p:p.read_bytes() for p in (output/'ours').rglob('*.json')}
    source.write_text('VALUE = 2\n')
    assert launcher.freeze_method(output) == snapshot
    assert (snapshot/'implementation.py').read_text() == 'VALUE = 1\n'
    launcher.freeze_method(output,repair_reason='Fix a reproduced framework rejection')
    assert (snapshot/'implementation.py').read_text() == 'VALUE = 2\n'
    histories=list((output/'runtime/repairs').glob('*/repair.json'))
    assert len(histories)==1
    repair=json.loads(histories[0].read_text())
    assert repair['status']=='applied' and repair['changed_files']==['implementation.py']
    assert (histories[0].parent/'before/implementation.py').read_text()=='VALUE = 1\n'
    assert all(p.read_bytes()==data for p,data in preserved.items())
    assert launcher.freeze_method(output)==snapshot


def test_frozen_runtime_includes_authored_json_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, 'ROOT', tmp_path)
    rules = tmp_path/'policies/ours/l3_rules/default.json'
    rules.parent.mkdir(parents=True)
    rules.write_text('{"ruleset_id":"builtin_v1","rules":[]}\n')
    output = tmp_path/'outputs/debug'
    output.mkdir(parents=True)

    snapshot = launcher.freeze_method(output)

    copied = snapshot/'l3_rules/default.json'
    assert copied.read_text() == rules.read_text()
    manifest = json.loads((output/'runtime/source_manifest.json').read_text())
    assert manifest['l3_rules/default.json']


def test_debug_repair_refuses_a_live_owner(tmp_path, monkeypatch):
    source,output,snapshot=frozen_run(tmp_path,monkeypatch)
    ticks=Path(f'/proc/{os.getpid()}/stat').read_text().rpartition(') ')[2].split()[19]
    (output/'run.json').write_text(json.dumps({'pid':os.getpid(),'process_start_ticks':ticks,'status':'running'}))
    source.write_text('VALUE = 2\n')
    with pytest.raises(RuntimeError,match='stop the owning run'):
        launcher.freeze_method(output,repair_reason='Cannot hot patch a running campaign')
    assert (snapshot/'implementation.py').read_text()=='VALUE = 1\n'
    assert not (output/'runtime/repairs').exists()


@pytest.mark.parametrize('scoped_task,expected_calls', [('target', 1), ('sibling', 0)])
def test_debug_recheck_scope_preserves_other_tasks_cached_failures(tmp_path, scoped_task, expected_calls):
    campaign = object.__new__(OursCampaign)
    campaign.settings = {'inner_mode': 'privileged'}
    campaign.revalidate_failed_submissions = True
    campaign.revalidation_scope = {f'{scoped_task}/outer_002_policy_001'}
    root = tmp_path/'target'
    workspace = root/'workspace'
    workspace.mkdir(parents=True)
    record = root/'submissions/outer_002_policy_001.json'
    record.parent.mkdir()
    saved = {'identity': {'parent': None, 'tool_id': None, 'feedback': None,
                         'feedback_sha256': None, 'tool_context_sha256': None, 'repair_draft': None},
             'stage': 'outer_002_policy_001', 'status': 'invalid', 'bundle': None,
             'error': 'original diagnostic'}
    record.write_text(json.dumps(saved))
    before = record.read_bytes()
    calls = []
    def model(*args):
        calls.append(args)
        return {'status': 'invalid', 'error': 'still invalid'}
    campaign._model = model
    ctx = {'root': root, 'workspace': workspace, 'task': {'task_id': 'target'}}
    assert campaign._submit(ctx, 'outer_002_policy_001', None, 'policy') == saved
    assert len(calls) == expected_calls
    assert record.read_bytes() == before
    checks = list((record.parent/'repair_checks').glob('*.json'))
    assert len(checks) == expected_calls
    if checks:
        check = json.loads(checks[0].read_text())
        assert check['result']['error'] == 'still invalid'
        assert check['model_stage_reused'] and check['budget_slot_reused']


@pytest.mark.parametrize('authorized,change', [(False,'implementation_fingerprint'),
                                             (True,'implementation_fingerprint'),
                                             (True,'settings'),(True,'seeds')])
def test_debug_checkpoint_only_allows_recorded_implementation_changes(tmp_path, authorized, change):
    before={'implementation_fingerprint':'old','settings':{'limit':3},'seeds':[1,2,3,4]}
    (tmp_path/'protocol.json').write_text(json.dumps(before))
    after=before | {change:'new'}
    campaign=object.__new__(OursCampaign)
    campaign.protocol=lambda:after
    campaign.revalidate_failed_submissions=authorized
    if authorized and change=='implementation_fingerprint':
        campaign._record_protocol(tmp_path)
        assert json.loads((tmp_path/'protocol.json').read_text())==after
        history=list((tmp_path/'protocol_history').glob('*.json'))
        assert len(history)==1 and json.loads(history[0].read_text())==before
    else:
        with pytest.raises(ValueError,match='protocol/settings changed'):
            campaign._record_protocol(tmp_path)
        assert json.loads((tmp_path/'protocol.json').read_text())==before


@pytest.mark.parametrize('authorized,change', [(False,'implementation_fingerprint'),
                                             (True,'implementation_fingerprint'),
                                             (True,'settings'),(True,'seeds')])
def test_constructor_and_task_gate_apply_the_same_debug_protocol_rule(tmp_path,monkeypatch,authorized,change):
    before={'implementation_fingerprint':'old','settings':{'limit':3},'seeds':[1,2,3,4]}
    after=before|{change:'new'}
    root=tmp_path/'ours';task=root/'tasks/completed';task.mkdir(parents=True)
    marker=task/'protocol.json';marker.write_text(json.dumps(before))
    monkeypatch.setattr(OursCampaign,'protocol',lambda self:after)
    config={'ours':resolve_method({}),'seeds':{'development':[1,2,3,4]},'selected_tasks':[]}
    if authorized and change=='implementation_fingerprint':
        campaign=OursCampaign(config,root,revalidate_failed_submissions=True)
        assert campaign.revalidate_failed_submissions
        assert json.loads(marker.read_text())==before,'constructor must preserve completed-task provenance'
        campaign._record_protocol(task)
        assert json.loads(marker.read_text())==after
    else:
        with pytest.raises(ValueError,match='legacy or changed'):
            OursCampaign(config,root,revalidate_failed_submissions=authorized)
        assert json.loads(marker.read_text())==before
