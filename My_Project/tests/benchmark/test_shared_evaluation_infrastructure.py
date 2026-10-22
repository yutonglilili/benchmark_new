import copy
import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from policies.aspire_family.tool_profile import ASPIRE_LIFT2_PROFILE
from policies.capx_family.tool_profile import CAPX_LIFT2_PROFILE
from robolab.eval.runtime_contract import runtime_contract, SHARED_LIFT2_RUNTIME_REVISION
from scripts.maintenance.compare_lift2_infrastructure import FIELDS, differences

ROOT = Path(__file__).resolve().parents[2]


def test_shared_runtime_revision_matches_authoritative_contract():
    contract=json.loads((ROOT/'configs/agent_tools/contracts/lift2_tool_contract.json').read_text())
    assert contract['shared_runtime_revision']==SHARED_LIFT2_RUNTIME_REVISION
    assert runtime_contract(SimpleNamespace(),evaluation_mode='fast')['shared_runtime_revision']==SHARED_LIFT2_RUNTIME_REVISION


def test_shared_tool_fingerprint_covers_world_geometry_and_payload_implementation():
    from robolab.eval.tool_session import LIFT2_TOOL_IMPLEMENTATION_FILES
    covered={str(p.relative_to(ROOT))for p in LIFT2_TOOL_IMPLEMENTATION_FILES}
    assert {'robolab/core/world/world_state.py','robolab/core/utils/usd_utils.py',
        'robolab/core/navigation/agent_tool/payload.py'}<=covered


def test_tool_profiles_and_service_configuration_are_equivalent():
    assert ASPIRE_LIFT2_PROFILE.supported_tool_ids == CAPX_LIFT2_PROFILE.supported_tool_ids
    configs = [yaml.safe_load((ROOT/f'configs/agent_tools/services_{name}_models.yaml').read_text()) for name in ['local', 'remote']]
    assert configs[0] == configs[1]


def test_formal_heldout_tasks_assets_and_seeds_match():
    aspire = yaml.safe_load((ROOT/'campaigns/archive/20260923/aspire_single_skill_24_waves_harness_qwen.yaml').read_text())
    capx = yaml.safe_load((ROOT/'campaigns/archive/20260923/capx_single_skill_24_final.yaml').read_text())
    left = {t['task_id']: t for wave in aspire['waves'] for t in wave['tasks']}
    right = {t['task_id']: t for t in capx['tasks']}
    assert left.keys() == right.keys()
    for task_id in left:
        for field in ['task_file', 'scene_usd', 'seed_file']:
            assert left[task_id][field] == right[task_id][field], (task_id, field)
            assert (ROOT/left[task_id][field]).is_file()
        assert left[task_id]['instances']['evaluation'] == right[task_id]['seeds']
    assert aspire['execution']['evaluation_mode'] == capx['execution']['evaluation_mode'] == 'fast'
    assert aspire['execution']['final_evaluation_video'] == capx['execution']['record_video'] is True


def test_runtime_provenance_never_reads_contact_data(monkeypatch):
    class Sensor:
        cfg = SimpleNamespace(history_length=0, update_period=0.0)
        @property
        def data(self):
            raise AssertionError('contact read would trigger refresh')
    backend = SimpleNamespace(env=SimpleNamespace(
        num_envs=1, cfg=SimpleNamespace(decimation=8, sim=SimpleNamespace(
            dt=1/120, render_interval=8, use_fabric=True)),
        scene=SimpleNamespace(sensors={'contact': Sensor()})),
        _base_motion_camera_period_s=0.4)
    monkeypatch.delenv('ROBOLAB_TRACE_MOTION_CONTACT', raising=False)
    profile = runtime_contract(backend, evaluation_mode='fast')
    assert profile['sensors']['contact']['history_length'] == 0
    assert profile['trace_motion_contact'] is False
    assert profile['physics_dt'] == 1/120
    assert profile['motion_camera_period_s'] == 0.4


def test_comparison_fails_on_missing_or_changed_shared_settings():
    manifest = {field: {} for field in FIELDS}
    manifest['runtime_contract'] = {'physics_dt': 1/120, 'trace_motion_contact': False}
    assert differences(manifest, copy.deepcopy(manifest)) == []
    changed = copy.deepcopy(manifest)
    changed['runtime_contract']['trace_motion_contact'] = True
    assert differences(manifest, changed)[0]['field'] == 'runtime_contract'
    del changed['runtime_contract']
    assert differences(manifest, changed)[0]['reason'] == 'missing provenance'
