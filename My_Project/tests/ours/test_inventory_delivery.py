"""Compact model delivery must retain real extraction capabilities and source."""
import copy

from policies.ours.artifacts import read_json
from policies.ours.campaign import OursCampaign
from policies.ours.discovery import validate_discovery, verify_extractions
from policies.ours.scaffold import prepare_reference_draft
from tests.ours.test_reference_scaffold import fixture


def test_compact_index_keeps_chosen_source_and_original_extraction_executable(tmp_path):
    parent, catalogue, plan = fixture(tmp_path)
    before = copy.deepcopy(catalogue)
    workspace = tmp_path / 'actor'
    workspace.mkdir()
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = {'inner_mode': 'privileged'}
    for stage in ('outer_001_plan', 'outer_001_policy_001', 'outer_001_routing_002'):
        index = controller._inventory_view({'workspace': workspace}, stage, catalogue)
        details = read_json(workspace / index['details_file'])
        assert details == before == catalogue
        assert (workspace / index['details_file']).stat().st_mode & 0o222 == 0
        assert index['inventory_id'] == catalogue['inventory_id']
        assert [e['source_ref'] for e in index['entries']] == [e['source_ref'] for e in catalogue['entries']]
        for entry, original in zip(index['entries'], catalogue['entries']):
            assert 'source' not in entry and 'function_reference' not in entry
            assert entry['function_reference_available'] == bool(original.get('function_reference'))
            assert all(entry[k] == v for k, v in original.items()
                       if k not in ('source', 'function_reference'))
        selected = next(e for e in index['entries'] if e['name'] == 'pose')
        assert selected['function_reference_available']
        original = next(e for e in details['entries'] if e['source_ref'] == selected['source_ref'])
        namespace = {}
        exec(original['function_reference'], namespace)
        assert namespace['run']({'args': (7,), 'kwargs': {}}) == 23

    # Admission still uses the full controller catalogue and the same boundaries.
    validate_discovery(plan, catalogue, {'cases': [], 'executions': [{'id': 'execution'}]},
                       source=open(parent['files']['policy.py']).read(), check_interfaces=True)
    draft = tmp_path / 'prepared'
    draft.mkdir()
    prepare_reference_draft(parent, draft, catalogue, plan)
    refs = verify_extractions(parent, draft, catalogue, plan, tmp_path / 'references')
    assert set(refs) == {'t001', 't002'}
    namespace = {}
    exec((draft / 'tools/t001.py').read_text(), namespace)
    assert namespace['run']({'args': (7,), 'kwargs': {}}) == 23


def test_historical_critic_delivery_does_not_change(tmp_path):
    _, catalogue, _ = fixture(tmp_path)
    workspace = tmp_path / 'actor'
    workspace.mkdir()
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = {'inner_mode': 'critic'}
    assert controller._inventory_view({'workspace': workspace}, 'stage', catalogue) is catalogue
    assert list(workspace.iterdir()) == []
