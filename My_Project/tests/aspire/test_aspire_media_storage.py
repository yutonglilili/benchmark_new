"""Public media shares sealed versions and survives native replacement."""
import json
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
from robolab.benchmark.aspire_workspace import publish_development_evidence


@pytest.mark.parametrize('suffix', ['.png', '.npy', '.npz'])
def test_recorder_media_is_shared_without_mutating_published_versions(tmp_path, suffix):
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
    from robolab.benchmark.aspire_execution import freeze

    recorder = AgentEvidenceRecorder(tmp_path / 'native')
    source = recorder.root / ('sample' + suffix)
    def write(value):
        if suffix == '.png':
            recorder._write_rgb(source, np.full((5, 7, 3), value, dtype=np.uint8))
        else:
            recorder._write_array(source, np.full((5, 7), value, dtype=np.float32))
    write(1)
    original = source.read_bytes()
    assert source.stat().st_mode & 0o222 == 0
    workspace = tmp_path / 'actor'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'outputs').mkdir()
    publish_development_evidence(recorder.run_dir, workspace / 'evidence')
    published = workspace / 'evidence/agent_evidence' / source.name
    assert published.stat().st_ino == source.stat().st_ino
    code = workspace / 'outputs/code.py'
    code.write_text('pass\n')
    freeze(code, tmp_path / 'frozen/code.py')
    frozen = tmp_path / 'frozen/workspace/evidence/agent_evidence' / source.name
    assert frozen.stat().st_ino == source.stat().st_ino

    write(2)
    assert source.read_bytes() != original
    assert published.read_bytes() == frozen.read_bytes() == original
    publish_development_evidence(recorder.run_dir, workspace / 'evidence')
    assert published.stat().st_ino == source.stat().st_ino
    assert published.read_bytes() == source.read_bytes()
    assert frozen.read_bytes() == original
    assert published.stat().st_mode & 0o222 == 0


def test_actor_can_read_shared_media_but_cannot_modify_its_native_inode(tmp_path):
    import shlex
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
    from robolab.benchmark.workspace_tools import execute_workspace_tool

    recorder = AgentEvidenceRecorder(tmp_path / 'native')
    source = recorder.root / 'sample.npy'
    recorder._write_array(source, np.arange(12))
    original = source.read_bytes()
    workspace = tmp_path / 'actor'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'outputs').mkdir()
    publish_development_evidence(recorder.run_dir, workspace / 'evidence')
    script = '''from pathlib import Path
import os
import numpy as np
p = Path('evidence/agent_evidence/sample.npy')
assert np.load(p).tolist() == list(range(12))
for operation in [lambda: p.write_bytes(b'changed'), lambda: p.chmod(0o644),
                  lambda: os.link(p, 'outputs/alias.npy'), lambda: p.unlink()]:
    try:
        operation()
    except OSError:
        print('denied')
    else:
        raise AssertionError('Actor could mutate or alias shared evidence')
'''
    result = json.loads(execute_workspace_tool(workspace, 'bash',
        json.dumps({'command': 'python -c ' + shlex.quote(script)})))
    assert result['ok'], result
    assert result['stdout'].splitlines() == ['denied'] * 4
    edit = json.loads(execute_workspace_tool(workspace, 'write_file', json.dumps({
        'path': 'evidence/agent_evidence/sample.npy', 'content': 'changed'})))
    assert not edit['ok'], edit
    assert source.read_bytes() == original


def test_public_artifact_snapshot_is_sealed_and_shared_without_freezing_original(tmp_path):
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder

    recorder = AgentEvidenceRecorder(tmp_path / 'native')
    original = recorder.run_dir / 'current.png'
    Image.new('RGB', (160, 120), 'red').save(original)
    directory = recorder.operations_dir / 'save/data'
    def archive():
        return recorder._externalize(str(original), directory, 'view',
                                    allow_public_artifacts=True)['public_file']
    ref = archive()
    snapshot = recorder.root / ref['path']
    first = snapshot.read_bytes()
    assert snapshot.stat().st_mode & 0o222 == 0
    assert original.stat().st_mode & 0o200
    assert original.stat().st_ino != snapshot.stat().st_ino
    public = tmp_path / 'actor/evidence'
    publish_development_evidence(recorder.run_dir, public)
    published = public / 'agent_evidence' / ref['path']
    assert published.stat().st_ino == snapshot.stat().st_ino

    Image.new('RGB', (160, 120), 'blue').save(original)
    assert snapshot.read_bytes() == published.read_bytes() == first
    archive()
    assert snapshot.read_bytes() == original.read_bytes() != first
    assert published.read_bytes() == first
    publish_development_evidence(recorder.run_dir, public)
    assert published.stat().st_ino == snapshot.stat().st_ino
    assert published.read_bytes() == original.read_bytes()


def test_published_copies_are_independent_and_replaceable(tmp_path):
    native=tmp_path/'native';(native/'agent_evidence').mkdir(parents=True)
    source = native/'agent_evidence/depth.npy';source.write_bytes(b'old')
    a,b = tmp_path/'a/agent_evidence/depth.npy', tmp_path/'b/agent_evidence/depth.npy'
    for target in (a,b):
        publish_development_evidence(native,target.parents[1])
    assert len({source.stat().st_ino,a.stat().st_ino,b.stat().st_ino}) == 3
    source.write_bytes(b'new');publish_development_evidence(native,a.parents[1])
    assert a.read_bytes()==b'new' and b.read_bytes()==b'old'
    assert b.stat().st_mode & 0o222 == 0


def test_publication_keeps_reward_and_public_views_excludes_operator_state(tmp_path):
    source = tmp_path/'native';source.mkdir()
    (source/'trial-result.json').write_text(json.dumps({'reward':1,'task_completed':True,
        'progress': {'score': 0.67, 'scored_stages': ['place_redbull'],
                     'stages': {'place_redbull': {'completed': False}}},
        'prim_path':'secret','service_config':'private'}))
    (source/'subtask_progress.json').write_text(json.dumps({'scored_stages':['place_redbull']}))
    (source/'env_cfg.json').write_text('{"private":true}')
    (source/'keyframes').mkdir()
    Image.new('RGB',(5,5),'red').save(source/'keyframes/final_obs_left_wrist_camera.jpg')
    target=tmp_path/'workspace/evidence'
    publish_development_evidence(source,target)
    # Execution bookkeeping stays private. Scores are supplied by the existing
    # public summary, not by rewriting the executor's trial-result.json.
    assert not (target/'trial-result.json').exists()
    from robolab.benchmark.aspire import public_summary
    summary=public_summary({'candidates':[{'candidate':'A','trials':[
        json.loads((source/'trial-result.json').read_text())]}]},target.parent,target)
    trial=summary['candidates'][0]['trials'][0]
    assert trial['reward']==1 and trial['task_completed'] is True and 'prim_path' not in trial
    assert trial['progress_score'] == 0.67 and 'progress' not in trial
    assert 'place_redbull' not in json.dumps(summary)
    assert not (target/'subtask_progress.json').exists()
    assert not (target/'env_cfg.json').exists()
    assert (target/'keyframes/final_obs_left_wrist_camera.jpg').is_file()
    publish_development_evidence(source,target)  # Re-publication of sealed files is valid.
    assert Image.open(target/'keyframes/final_obs_left_wrist_camera.jpg').size == (5,5)


def test_native_video_publication_keeps_head_and_wrists_only(tmp_path):
    source = tmp_path / 'native'; source.mkdir()
    names = ('video_combined.mp4', 'video_turn_00.mp4', 'video_combined_external_ego.mp4',
             'video_combined_ego.mp4', 'video_combined_left_wrist.mp4', 'video_combined_right_wrist.mp4')
    for name in names:
        (source / name).write_bytes(name.encode())
    (source / 'operator_videos').mkdir()
    (source / 'operator_videos/video_named_by_actor_ego.mp4').write_bytes(b'private shoulder')
    target = tmp_path / 'public'
    publish_development_evidence(source, target)
    assert {p.name for p in target.rglob('*.mp4')} == {
        'video_combined_ego.mp4', 'video_combined_left_wrist.mp4', 'video_combined_right_wrist.mp4'}


def test_explicit_public_file_has_readonly_relative_alias_of_recorded_bytes(tmp_path):
    native = tmp_path / 'native'
    run = native / 'oracle/run'
    archived = run / 'agent_evidence/operations/save_current_observation_000001/data/view.png'
    archived.parent.mkdir(parents=True)
    Image.new('RGB', (7, 5), 'red').save(archived)
    archived.chmod(0o444)
    original = run / 'public/observations/final_rgb.png'
    original.parent.mkdir(parents=True)
    Image.new('RGB', (7, 5), 'blue').save(original)
    manifest = archived.parents[1] / 'manifest.json'
    manifest.write_text(json.dumps({'started_at': 1, 'result': {'public_file': {
        'source_path': 'public/observations/final_rgb.png',
        'path': 'operations/save_current_observation_000001/data/view.png'}}}))
    private = run / 'private.npy'
    private.write_bytes(b'private')
    target = tmp_path / 'actor/evidence'
    (target.parent / 'inputs').mkdir(parents=True)
    (target.parent / 'outputs').mkdir()
    publish_development_evidence(native, target)
    alias = target / 'oracle/run/public/observations/final_rgb.png'
    assert alias.read_bytes() == archived.read_bytes() != original.read_bytes()
    assert alias.stat().st_mode & 0o222 == 0
    assert not (target / 'oracle/run/private.npy').exists()
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    viewed = execute_workspace_tool(target.parent, 'read_file', json.dumps({
        'path': 'evidence/oracle/run/public/observations/final_rgb.png'}))
    assert isinstance(viewed, list)
    assert any(item.get('type') == 'input_image' for item in viewed)
    denied = json.loads(execute_workspace_tool(target.parent, 'write_file', json.dumps({
        'path': 'evidence/oracle/run/public/observations/final_rgb.png', 'content': 'overwrite'})))
    assert not denied['ok']
    assert alias.read_bytes() == archived.read_bytes()
    original.unlink()
    publish_development_evidence(native, target)
    assert alias.read_bytes() == archived.read_bytes()


def test_public_alias_never_follows_unstructured_or_escaping_paths(tmp_path):
    native = tmp_path / 'native'
    data = native / 'agent_evidence/operations/save/data'
    data.mkdir(parents=True)
    private = native / 'private.png'
    private.write_bytes(b'private')
    operator = native / 'agent_evidence/operator_videos/private.png'
    operator.parent.mkdir()
    operator.write_bytes(b'private operator view')
    (data.parent / 'manifest.json').write_text(json.dumps({'printed_path': str(private),
        'result': {'public_file': {'source_path': 'public/leak.png', 'path': '../../../private.png'}},
        'blocked': {'public_file': {'source_path': 'public/operator.png', 'path': 'operator_videos/private.png'}},
        'other': {'public_file': {'source_path': '../escape.png', 'path': 'operations/save/data/view.png'}}}))
    (data / 'view.png').write_bytes(b'public')
    target = tmp_path / 'actor/evidence'
    publish_development_evidence(native, target)
    assert not (target / 'private.png').exists()
    assert not (target / 'public/leak.png').exists()
    assert not (target / 'public/operator.png').exists()
    assert not (target.parent / 'escape.png').exists()


@pytest.mark.parametrize('stamps', [(2, 1),
    ('2026-10-22T09:00:02+00:00', '2026-10-22T09:00:01+00:00')])
def test_public_alias_uses_latest_recorded_snapshot_for_same_saved_name(tmp_path, stamps):
    native = tmp_path / 'native'
    for name, stamp, value in [('a', stamps[0], b'new'), ('z', stamps[1], b'old')]:
        data = native / f'agent_evidence/operations/{name}/data'
        data.mkdir(parents=True)
        (data / 'view.png').write_bytes(value)
        (data.parent / 'manifest.json').write_text(json.dumps({'started_at': stamp,
            'result': {'public_file': {'source_path': 'public/view.png',
                'path': f'operations/{name}/data/view.png'}}}))
    target = tmp_path / 'actor/evidence'
    publish_development_evidence(native, target)
    assert (target / 'public/view.png').read_bytes() == b'new'
