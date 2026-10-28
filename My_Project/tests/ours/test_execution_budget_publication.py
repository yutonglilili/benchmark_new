"""Actors must see the actual execution allowance, separate from authored guards."""
import hashlib

import pytest

from policies.ours.artifacts import read_json
from policies.ours.campaign import OursCampaign
from robolab.benchmark.unified import ROOT, resolve


@pytest.mark.parametrize('tier,expected', [('single_skill', 300), ('composed_skill', 600)])
def test_public_budget_uses_task_tier_and_preserves_existing_policy_on_resume(tmp_path, tier, expected):
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours',
                     tasks=['task_18_open_microwaveA'], gpus=[[0]])
    config['runtime']['execution_seconds'].update(single_skill=300, composed_skill=600)
    task = config['selected_tasks'][0] | {'tier': tier}
    campaign = OursCampaign(config, tmp_path / 'ours')
    outer = campaign.workspace(task, 'actor')
    policy = outer / 'outputs/inherited.py'
    policy.write_text('MOTION_BUDGET_S = 150.0\n')
    before = policy.read_bytes()
    for role in ('actor', 'tool_t001'):
        workspace = campaign.workspace(task, role)
        path = workspace / 'inputs/execution-budget.json'
        value = read_json(path)
        assert value['policy_wall_seconds'] == expected
        assert value['task_tier'] == tier
        assert 'editable policy behavior' in value['authored_policy_guards']
        assert not path.stat().st_mode & 0o222
        if role == 'actor':
            manifest = read_json(workspace / 'inputs/workspace-manifest.json')
            assert manifest['static_files_sha256']['execution-budget.json'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert policy.read_bytes() == before
