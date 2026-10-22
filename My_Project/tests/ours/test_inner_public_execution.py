import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from policies.ours.artifacts import read_json, write_json
from policies.ours.inner.evidence import publish_cases


def fixture(tmp_path):
    public=tmp_path/'actor';developer=tmp_path/'tool';developer.mkdir()
    trial=public/'evidence/live/candidate/seed_01/oracle/run/trial_01';trial.mkdir(parents=True)
    write_json(trial/'trace.json',[{'function':'grasp_object','result':{'failure_code':'OBJECT_NOT_RETAINED_AFTER_LIFT'}}])
    api=trial.parent/'agent_evidence';(api/'operations/get_object_pose/data').mkdir(parents=True)
    (api/'evidence-index.jsonl').write_text('{"manifest":"operations/get_object_pose/manifest.json"}\n')
    write_json(api/'operations/get_object_pose/manifest.json',{'result':{'array':{'path':'operations/get_object_pose/data/points.npy'}}})
    (api/'operations/get_object_pose/data/points.npy').write_bytes(b'PUBLIC_ARRAY')
    private=trial.parent/'ours_privileged';private.mkdir();(private/'secret.json').write_text('UNRELATED_PRIVATE_CANARY')
    data={'cases':[],'executions':[{'id':'execution1','seed':1,'success':False,
          'public_evidence_dir':str(trial.relative_to(public)),'privileged_source':str(private/'index.json')}]}
    def publish(workspace,name,value,**kwargs):
        path = workspace/'inputs'/name
        path.parent.mkdir(parents=True, exist_ok=True)
        if kwargs.get('text'):
            path.write_text(value)
        else:
            write_json(path,value)
        return 'inputs/'+name
    campaign=SimpleNamespace(seeds={'development':[1,2,3,4]},settings={'max_trace_bytes':100000, 'inner_mode':'privileged'},publish=publish)
    return campaign,public,developer,data,trial,api


def test_inner_receives_exact_public_action_failure_and_array_paths_in_its_read_scope(tmp_path):
    campaign,public,developer,data,trial,api=fixture(tmp_path)
    file=publish_cases(campaign,developer,'candidate',data,public_workspace=public)
    row=read_json(developer/file)['executions'][0]
    assert 'privileged_source' not in row
    view=row['execution_evidence']
    path=developer/view['public_paths']['trace']
    assert path.is_relative_to(developer/'inputs') and path.read_bytes()==(trial/'trace.json').read_bytes()
    assert view['last_api_calls'][0]['result']['failure_code']=='OBJECT_NOT_RETAINED_AFTER_LIFT'
    copied_api=developer/view['public_api_artifacts']['root']
    manifest=read_json(copied_api/'operations/get_object_pose/manifest.json')
    assert (copied_api/manifest['result']['array']['path']).read_bytes()==b'PUBLIC_ARRAY'
    assert (developer/view['public_paths']['api_evidence_index']).is_file()
    assert not list(developer.rglob('secret.json'))
    assert not any(p.stat().st_mode & 0o222 for p in copied_api.rglob('*') if p.is_file())


@pytest.mark.parametrize('seed',[5,9])
def test_inner_public_evidence_cannot_publish_validation_or_heldout(tmp_path,seed):
    campaign,public,developer,data,_,_=fixture(tmp_path)
    data['executions'][0]['seed']=seed
    with pytest.raises(ValueError,match='training seeds'):
        publish_cases(campaign,developer,'candidate',data,public_workspace=public)
    assert not (developer/'inputs/candidate_cases.json').exists()


def test_public_evidence_rejects_symlink_escape_and_changed_published_records(tmp_path):
    campaign,public,developer,data,trial,api=fixture(tmp_path)
    secret=tmp_path/'private.txt';secret.write_text('PRIVATE_CANARY')
    link=api/'secret.txt';link.symlink_to(secret)
    with pytest.raises(ValueError,match='escaped'):
        publish_cases(campaign,developer,'candidate',data,public_workspace=public)
    link.unlink()
    publish_cases(campaign,developer,'candidate',data,public_workspace=public)
    write_json(trial/'trace.json',[{'function':'changed'}])
    with pytest.raises(ValueError,match='evidence changed'):
        publish_cases(campaign,developer,'candidate',data,public_workspace=public)


@pytest.mark.parametrize('seed', [1, 2, 3, 4])
def test_privileged_public_evidence_accepts_every_development_seed(tmp_path, seed):
    campaign, public, developer, data, _, _ = fixture(tmp_path)
    data['executions'][0]['seed'] = seed
    path = publish_cases(campaign, developer, 'candidate', data, public_workspace=public)
    assert read_json(developer/path)['executions'][0]['seed'] == seed


def test_legacy_critic_public_evidence_keeps_calibration_private(tmp_path):
    campaign, public, developer, data, _, _ = fixture(tmp_path)
    campaign.settings['inner_mode'] = 'critic'
    data['executions'][0]['seed'] = 2
    with pytest.raises(ValueError, match='training seeds'):
        publish_cases(campaign, developer, 'candidate', data, public_workspace=public)


@pytest.mark.parametrize('directory', ['workspace', 'inputs', 'elsewhere'])
def test_published_privileged_reader_anchors_paths_independently_of_cwd(tmp_path, monkeypatch, directory):
    import importlib.util
    import sys
    from tests.ours.test_privileged_inner import facts
    campaign, public, developer, data, _, _ = fixture(tmp_path)
    recorded = facts(tmp_path/'original_native_facts', 'nonce/1')
    data['cases'] = [{'id':'case1','execution_id':'execution1','privileged':recorded}]
    file = publish_cases(campaign, developer, 'candidate', data, public_workspace=public)
    case = read_json(developer/file)['cases'][0]
    api = developer/'inputs/privileged_api.py'
    monkeypatch.syspath_prepend(str(api.parent))
    spec = importlib.util.spec_from_file_location('published_privileged_api', api)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    elsewhere = tmp_path/'scratch'; elsewhere.mkdir()
    cwd = {'workspace':developer, 'inputs':api.parent, 'elsewhere':elsewhere}[directory]
    monkeypatch.chdir(cwd)
    scene = module.SnapshotScene(case['privileged'])
    assert scene.root == (developer/case['privileged']['root']).resolve()
    reading = scene.get_pose('object')
    assert reading.data['position'][0] == 2
    assert reading.source == 'controlled_fixture'
