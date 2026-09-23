import json
from pathlib import Path

from robolab.benchmark.deepseek_harness_agent import build_patch, dispatch_tool, INLINE_CHARS


def test_profile_disables_shell_and_fixes_context_and_effort(tmp_path):
    patch = build_patch(home=tmp_path, modules=tmp_path, endpoint='http://local/v1', model='qwen', max_tokens=20480)
    assert next(r for r in patch if r.get('id') == 'persistent-bash')['disabled']
    inserted = patch[-1]['insert']
    provider = inserted[0]['config']['providers']['qwen-local']
    assert provider['models'][0]['contextWindow'] == 131072
    assert provider['reasoning'] == 'medium'
    assert provider['retryPolicy']['maxRetries'] == 0
    assert provider['compat']['chatTemplateKwargs']['enable_thinking'] is True


def test_tools_keep_original_workspace_authority(tmp_path):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    archive = tmp_path / 'private-archive'
    outside = tmp_path / 'held-out.txt'
    outside.write_text('not-visible')
    (workspace / 'link').symlink_to(outside)
    for path in ['../held-out.txt', 'link']:
        r = dispatch_tool(workspace, archive, 'read_file', {'path': path, 'start_line': None, 'end_line': None})
        assert json.loads(r)['ok'] is False
    r = dispatch_tool(workspace, archive, 'write_file', {'path': 'inputs/x', 'content': 'no'})
    assert json.loads(r)['ok'] is False
    bash = json.loads(dispatch_tool(workspace, archive, 'bash', {'command': 'pwd', 'timeout_seconds': 5}))
    assert bash['ok'] is True
    assert bash['stdout'].strip() == str(workspace)


def test_large_result_can_be_recovered_without_loss_or_cross_session_access(tmp_path):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    text = '0123456789' * 5000
    (workspace / 'long.txt').write_text(text)
    archive = tmp_path / 'archive'
    result = json.loads(dispatch_tool(workspace, archive, 'read_file', {'path': 'long.txt', 'start_line': None, 'end_line': None}))
    assert result['archived']
    recovered = ''
    offset = 0
    while offset is not None:
        page = json.loads(dispatch_tool(workspace, archive, 'read_tool_output', {'id': result['id'], 'offset': offset, 'limit': INLINE_CHARS}))
        recovered += page['content']
        offset = page['next_offset']
    assert json.loads(recovered)['content'] == text
    other = json.loads(dispatch_tool(workspace, tmp_path / 'other', 'read_tool_output', {'id': result['id'], 'offset': 0, 'limit': 100}))
    assert other['ok'] is False
    escape = json.loads(dispatch_tool(workspace, archive, 'read_tool_output', {'id': '../held-out', 'offset': 0, 'limit': 100}))
    assert escape['ok'] is False


def test_copy_file_preserves_bytes_and_restricts_destination(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = workspace / "inputs" / "policy.py"
    source.parent.mkdir()
    source.write_bytes(b"\x00\xffunchanged\n")
    archive = tmp_path / "archive"
    copied = json.loads(dispatch_tool(workspace, archive, "copy_file", {
        "source": "inputs/policy.py", "destination": "outputs/policy.py"}))
    assert copied["ok"] is True
    assert (workspace / "outputs/policy.py").read_bytes() == source.read_bytes()
    denied = json.loads(dispatch_tool(workspace, archive, "copy_file", {
        "source": "inputs/policy.py", "destination": "inputs/overwrite.py"}))
    assert denied["ok"] is False


def test_large_write_requires_copy_then_edit(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    archive = tmp_path / "archive"
    result = json.loads(dispatch_tool(workspace, archive, "write_file", {
        "path": "outputs/policy.py", "content": "x" * 32769
    }))
    assert result["ok"] is False
    assert "copy_file" in result["error"]
