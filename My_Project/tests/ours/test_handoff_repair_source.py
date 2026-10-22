"""Controller-seeded rejected code is inert when an actor requests a handoff."""
from pathlib import Path
import pytest

from policies.ours.artifacts import editable_files, read_json, verify_handoff_source
from policies.ours.campaign import OursCampaign
from robolab.benchmark.aspire_execution import digest, write_json
from tests.ours.helpers import package


def parent_and_draft(tmp_path):
    source = tmp_path/'parent'
    package(source, 2)
    registry = read_json(source/'registry.json')
    files = {n:str(source/n) for n in editable_files(registry)}
    parent = {'version':'parent','registry':registry,'files':files,
              'hashes':{n:digest(Path(p)) for n,p in files.items()}}
    rejected = tmp_path/'rejected.py'
    rejected.write_text('OFFSET = 1\ndef run(inputs): return inputs["x"] + OFFSET\n')
    draft = {'stage':'prior_invalid','parent_hashes':parent['hashes'],
             'files':{'tools/t001.py':{'path':str(rejected),'sha256':digest(rejected)}}}
    return parent, draft


@pytest.mark.parametrize('change,mode,expected', [
    ('unchanged','privileged','complete'),
    ('restore_parent','privileged','complete'),
    ('edit_target','privileged','invalid'),
    ('edit_caller','privileged','invalid'),
    ('unchanged','critic','invalid'),
])
def test_production_submit_handoff_keeps_rejected_draft_inert(tmp_path, change, mode, expected):
    parent, draft = parent_and_draft(tmp_path)
    workspace = tmp_path/'workspace'
    for name in ('inputs','outputs','evidence'):
        (workspace/name).mkdir(parents=True)
    write_json(workspace/'inputs/context.json', {'allowed_evidence_refs':['case']})
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = {'inner_mode':mode}

    def model(ctx, stage, template, facts, budget, kind, tool_id):
        source = workspace/facts['output']
        target = source/'tools/t001.py'
        assert digest(target) == draft['files']['tools/t001.py']['sha256']
        if change == 'restore_parent': target.write_bytes(Path(parent['files']['tools/t001.py']).read_bytes())
        if change == 'edit_target': target.write_text('def run(inputs): return 999\n')
        if change == 'edit_caller': (source/'policy.py').write_text('raise RuntimeError("changed caller")\n')
        write_json(source/'decision.json', {'action':'stop','reason':'no further useful change',
            'evidence':'prior evaluated candidate did not improve','evidence_refs':['case']})
        return {'status':'complete'}

    controller._model = model
    ctx = {'root':tmp_path/'task','workspace':workspace,'repair_draft':draft}
    result = controller._submit(ctx,'retry',None,'tool',parent=parent,tool_id='t001',
                                feedback='inputs/context.json')
    assert result['status'] == expected
    assert result['bundle'] is None
    assert not (tmp_path/'task/bundles/retry/bundle.json').exists()
    assert digest(Path(parent['files']['tools/t001.py'])) == parent['hashes']['tools/t001.py']
    if expected == 'complete':
        assert result['handoff']['action'] == 'stop'
        assert result['handoff_source']['comparison'] == (
            'original_search_parent' if change == 'restore_parent' else 'unchanged_rejected_draft')


def test_handoff_rejected_artifact_integrity_is_still_required(tmp_path):
    from policies.ours.artifacts import stage_bundle
    parent, draft = parent_and_draft(tmp_path)
    source = tmp_path/'submitted'
    stage_bundle(parent, source)
    (source/'tools/t001.py').write_bytes(Path(draft['files']['tools/t001.py']['path']).read_bytes())
    Path(draft['files']['tools/t001.py']['path']).write_text('def run(inputs): return 999\n')
    with pytest.raises(ValueError, match='rejected draft artifact changed'):
        verify_handoff_source(source, parent, 't001', draft)
