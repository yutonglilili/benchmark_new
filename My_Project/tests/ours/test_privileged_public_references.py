"""The inner developer needs the same public API contract as its caller."""
import json
import shlex

from policies.ours.campaign import OursCampaign
from robolab.benchmark.unified import ROOT, resolve
from robolab.benchmark.workspace_tools import execute_workspace_tool


def workspaces(tmp_path):
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours',
                     tasks=['task_03_banana_plate'])
    campaign = OursCampaign(config, tmp_path / 'ours')
    task = config['selected_tasks'][0]
    outer = campaign.workspace(task, 'actor')
    secret = outer / 'inputs/private-not-a-public-reference.txt'
    secret.write_text('OUTER_PRIVATE_CANARY')
    inner = campaign.workspace(task, 'tool_t001')
    return campaign, task, outer, inner, secret


def test_inner_public_references_share_exact_task_contract_without_outer_inputs(tmp_path):
    campaign, task, outer, inner, secret = workspaces(tmp_path)
    for name in ('api-reference.md', 'public-source'):
        alias = inner / 'inputs' / name
        assert alias.is_symlink()
        assert alias.resolve() == (outer / 'inputs' / name).resolve()
    assert not (inner / 'inputs' / secret.name).exists()
    before = (inner / '.readonly-evidence.json').read_bytes()
    campaign.workspace(task, 'tool_t001')
    assert (inner / '.readonly-evidence.json').read_bytes() == before


def test_outer_and_inner_publish_canonical_return_semantics_for_every_selected_tool(tmp_path):
    from robolab.agent_tools import create_default_registry
    from robolab.agent_tools.adapters.python_functions import (
        PUBLIC_API_EVIDENCE_GUIDANCE, render_tool_spec_docs,
    )
    _, _, outer, inner, _ = workspaces(tmp_path)
    contract = json.loads((ROOT / 'configs/agent_tools/contracts/lift2_tool_contract.json').read_text())
    manifest = json.loads((outer / 'inputs/workspace-manifest.json').read_text())
    registry = create_default_registry()
    specs = [registry.definition(tid).spec for tid in manifest['selected_tool_ids']]
    short_docs = render_tool_spec_docs(specs)
    for workspace in (outer, inner):
        docs = (workspace / 'inputs/api-reference.md').read_text()
        assert PUBLIC_API_EVIDENCE_GUIDANCE in docs
        for spec in specs:
            section = docs.split('## ' + spec.public_name + '\n', 1)[1].split('\n\n## ', 1)[0]
            assert spec.summary in section and spec.summary in short_docs
            for key in ('returns', 'success', 'screening_scope', 'field_scope'):
                if key in contract['tools'][spec.public_name]:
                    value = contract['tools'][spec.public_name][key]
                    rendered = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
                    assert rendered in section


def test_real_developer_tools_can_read_api_semantics_but_not_outer_private_files(tmp_path):
    _, _, outer, inner, secret = workspaces(tmp_path)
    source = 'inputs/public-source/robolab/core/motion/lift2_model.py'
    script = (
        'from pathlib import Path\nimport errno\n'
        "reference = Path('inputs/api-reference.md')\n"
        "assert 'TCP approach is +X, closing direction +Y' in reference.read_text()\n"
        f"assert 'left_gripper_center' in Path({source!r}).read_text()\n"
        f'for path in (Path({str(secret)!r}),):\n'
        '    try: path.read_text()\n'
        '    except (PermissionError, FileNotFoundError): pass\n'
        "    else: raise AssertionError('outer private file became readable')\n"
        "try: reference.write_text('CHANGED')\n"
        'except OSError as error:\n'
        '    assert error.errno in (errno.EACCES, errno.EPERM, errno.EROFS), error\n'
        "else: raise AssertionError('public reference became writable')\n"
        "print('PUBLIC_API_CONTEXT_OK')\n"
    )
    result = json.loads(execute_workspace_tool(inner, 'bash', json.dumps({
        'command': 'python -c ' + shlex.quote(script), 'timeout_seconds': 30})))
    assert result['ok'], result
    assert 'PUBLIC_API_CONTEXT_OK' in str(result['stdout'])
    assert secret.read_text() == 'OUTER_PRIVATE_CANARY'
    assert 'TCP approach is +X' in (outer / 'inputs/api-reference.md').read_text()
