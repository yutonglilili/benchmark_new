"""Episode truth exists without inventing a numerical tool invocation."""
from types import SimpleNamespace
import json
import pytest
from policies.ours import resident
from policies.ours.inner import evidence


@pytest.mark.parametrize('protocol,expected', [('ours_development',1),('ours_validation',0),('ours_heldout',0)])
def test_no_tool_episode_collects_terminal_only_in_development(tmp_path,monkeypatch,protocol,expected):
    observed=[]
    class Recorder:
        def __init__(self,env,directory,**kwargs): assert env=='fixture'
        def capture(self,marker): observed.append(marker)
    monkeypatch.setattr(evidence,'FactRecorder',Recorder)
    monkeypatch.setattr(resident.shared,'evaluator_args',lambda *args:None)
    monkeypatch.setattr(resident.shared.evaluation,'_resolve_output_dirs',lambda args:(None,tmp_path/'run'))
    monkeypatch.setattr(resident.shared.ResidentLift2Evaluator,'run',lambda *args,**kwargs:{'status':'complete'})
    instance=object.__new__(resident.PrivilegedResident)
    instance._capture_privileged = protocol == 'ours_development'
    instance.env=SimpleNamespace(low_level_env=SimpleNamespace(_backend=SimpleNamespace(env='fixture')))
    result=instance.run(SimpleNamespace(protocol=protocol),[],request_id='episode')
    assert result=={'status':'complete'} and len(observed)==expected
    if expected:
        assert observed==[{'call_id':'__terminal__','tool_id':'__episode__',
                          'call_site_id':'terminal','phase':'after'}]


def test_terminal_collection_failure_does_not_change_trial_result(tmp_path,monkeypatch):
    class Recorder:
        def __init__(self,*args,**kwargs): raise RuntimeError('missing native state')
    monkeypatch.setattr(evidence,'FactRecorder',Recorder)
    monkeypatch.setattr(resident.shared,'evaluator_args',lambda *args:None)
    monkeypatch.setattr(resident.shared.evaluation,'_resolve_output_dirs',lambda args:(None,tmp_path/'run'))
    monkeypatch.setattr(resident.shared.ResidentLift2Evaluator,'run',lambda *args,**kwargs:{'status':'complete'})
    instance=object.__new__(resident.PrivilegedResident)
    instance._capture_privileged = True
    instance.env=SimpleNamespace(low_level_env=SimpleNamespace(_backend=SimpleNamespace(env='fixture')))
    assert instance.run(SimpleNamespace(protocol='ours_development'),[],request_id='episode')=={'status':'complete'}
    errors=json.loads((tmp_path/'run/ours_privileged/errors.json').read_text())
    assert errors[0]['call_id']=='__terminal__' and 'missing native state' in errors[0]['error']


def test_shared_navigation_models_are_preloaded_once_per_process(monkeypatch):
    from robolab.eval import runtime_setup
    from robolab.agent_tools.tools import navigation
    from robolab.core.navigation.agent_tool import footprint
    events = []
    model = object()
    monkeypatch.setattr(navigation, '_lift2_footprint_model', lambda: events.append('public_model'))
    monkeypatch.setattr(footprint, 'Lift2FootprintModel', lambda: events.append('runtime_model') or model)

    runtime_setup.navigation_footprint_model.cache_clear()
    try:
        assert runtime_setup.navigation_footprint_model() is model
        assert runtime_setup.navigation_footprint_model() is model
        assert events == ['public_model', 'runtime_model']
    finally:
        runtime_setup.navigation_footprint_model.cache_clear()


def test_evaluation_transition_rebuilds_without_privileged_sensors(monkeypatch):
    from robolab.core.runtime import isaac_lift2
    events = []
    monkeypatch.setattr(isaac_lift2, 'configure_lift2_runtime',
        lambda cfg, **kwargs: events.append('public_config'))
    monkeypatch.setattr(resident, 'configure_facts',
        lambda cfg, **kwargs: events.append('private_config'))
    instance = resident.PrivilegedResident.__new__(resident.PrivilegedResident)
    instance._capture_privileged = True
    instance._configure_runtime(object)
    monkeypatch.setattr(instance, '_rebuild_for_scene',
        lambda *args: instance._configure_runtime(object))
    monkeypatch.setattr(resident.shared.ResidentLift2Evaluator, 'run',
        lambda *args, **kwargs: {'status': 'complete'})
    assert instance.run(SimpleNamespace(protocol='ours_validation'), [], request_id='evaluation') == {'status': 'complete'}
    assert events == ['private_config', 'public_config']
    assert instance._capture_privileged is False


def test_promoted_privileged_skill_keeps_audit_private(tmp_path):
    import threading
    from pathlib import Path
    from policies.ours.campaign import OursCampaign
    from policies.ours.artifacts import seal_bundle, read_json
    from policies.ours.config import resolve_method
    from tests.ours.helpers import package
    from robolab.benchmark.aspire_execution import write_json
    workspace = tmp_path/'actor'
    for name in ('inputs', 'outputs', 'evidence'): (workspace/name).mkdir(parents=True)
    source = workspace/'outputs/package'; package(source, 1)
    settings = resolve_method({})
    bundle = seal_bundle(source, tmp_path/'bundle', settings)
    campaign = OursCampaign.__new__(OursCampaign)
    campaign.settings = settings
    campaign.root, campaign.skills, campaign.guard = tmp_path, tmp_path/'skills', threading.Lock()
    raw = tmp_path/'tasks/example/ledger/event.json'
    write_json(raw, {'tool_id': 't001', 'candidate': bundle['version'], 'outer': 1, 'status': 'accepted',
        'unresolved_issues': [{'reason': 'PRIVATE_TEACHER_VALUE_CANARY'}],
        'submission': {'proposal': {'hypothesis': 'PRIVATE_TEACHER_VALUE_CANARY'}}})
    campaign._promote({'task_id': 'example'}, bundle, {}, {'success_count': 1, 'success_rate': .25})
    promoted = next(campaign.skills.glob('*/*/lineage/event.json'))
    assert read_json(promoted)['status'] == 'accepted'
    assert 'PRIVATE_TEACHER_VALUE_CANARY' not in promoted.read_text()
    assert 'PRIVATE_TEACHER_VALUE_CANARY' in raw.read_text()
