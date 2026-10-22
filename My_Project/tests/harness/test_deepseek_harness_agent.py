import json
import pytest
from robolab.benchmark.deepseek_harness_agent import build_patch
from robolab.benchmark.workspace_tools import execute_workspace_tool


def test_planning_feedback_uses_selected_skeleton_inventory(tmp_path):
    from robolab.benchmark.deepseek_harness_agent import delivery_status
    root = tmp_path / 'outputs/plan'
    root.mkdir(parents=True)
    path = root / 'plan.json'
    spec = {'directory': 'outputs/plan', 'plan_only': True, 'default_version': 'v1',
            'source_refs_by_version': {'v1': ['code:a', 'code:b'], 'v2': ['code:c']}}
    path.write_text(json.dumps({'skeleton_selection': {'base_version': 'v1'},
                                'tool_candidates': [{'source_ref': 'code:a', 'evidence_refs': ['execution-1']}]}))
    result = delivery_status(tmp_path, ['outputs/plan/plan.json'], preparation_check=spec)
    assert not result['complete']
    assert 'discovery omitted source entries: code:b' in str(result)
    path.write_text(json.dumps({'skeleton_selection': {'base_version': 'v2'},
                                'tool_candidates': [{'source_ref': 'code:c', 'evidence_refs': ['execution-1']}]}))
    assert delivery_status(tmp_path, ['outputs/plan/plan.json'], preparation_check=spec)['complete']


def test_automatic_delivery_check_reports_missing_prepared_targets(tmp_path):
    from robolab.benchmark.deepseek_harness_agent import delivery_status
    root = tmp_path/'outputs/prepared'
    (root/'tools').mkdir(parents=True)
    (root/'contracts').mkdir()
    (root/'policy.py').write_text('def main(): pass\n')
    (root/'plan.json').write_text('{"tool_targets":[]}')
    (root/'registry.json').write_text('{"tools":{"t001":{"name":"geometry"}}}')
    (root/'tools/t001.py').write_text('def run(inputs): return inputs\n')
    (root/'contracts/t001.json').write_text('{"name":"geometry"}')
    required = ['outputs/prepared/policy.py', 'outputs/prepared/plan.json',
                'outputs/prepared/registry.json']
    assert delivery_status(tmp_path, required)['complete']
    spec = {'directory': 'outputs/prepared', 'required_tool_ids': ['t001']}
    result = delivery_status(tmp_path, required, preparation_check=spec)
    assert not result['complete']
    assert "missing=['t001']" in result['problems'][0]['error']
    assert json.loads((root/'plan.json').read_text()) == {'tool_targets': []}
    (root/'plan.json').write_text('{"tool_targets":[{"tool_id":"t001"}]}')
    assert delivery_status(tmp_path, required, preparation_check=spec)['complete']
    (root/'registry.json').write_text('{"tools":{"t001":{"name":"geometry","call_sites":["original"]}}}')
    (root/'policy.py').write_text("from runtime import call_tool\n"
        "def main(): return call_tool('t001', {}, call_site_id='renamed')\n")
    result = delivery_status(tmp_path, required, preparation_check=spec)
    assert not result['complete']
    assert "call_site_id='renamed'" in result['problems'][0]['error']
    assert "['original']" in result['problems'][0]['error']


def test_delivery_json_syntax_failure_is_reported_before_final_acceptance(tmp_path):
    from robolab.benchmark.deepseek_harness_agent import delivery_status
    path = tmp_path/'outputs/plan.json'
    path.parent.mkdir()
    path.write_text('{"tool_targets": [}')
    before = path.read_bytes()
    result = delivery_status(tmp_path, ['outputs/plan.json'])
    assert not result['complete']
    assert result['problems'][0]['path'] == 'outputs/plan.json'
    assert 'JSONDecodeError' in result['problems'][0]['error']
    assert path.read_bytes() == before
    path.write_text('{"tool_targets": []}')
    assert delivery_status(tmp_path, ['outputs/plan.json'])['complete']


@pytest.mark.parametrize('budget', [{'analysis_seconds':0,'closeout_seconds':1200},
    {'analysis_seconds':True,'closeout_seconds':1200}, {'analysis_seconds':1800},
    {'analysis_seconds':1800,'closeout_seconds':float('inf')},
    {'analysis_seconds':1800,'closeout_seconds':1200,'retry':True}])
def test_shared_model_time_policy_rejects_invalid_configuration(budget):
    from robolab.benchmark.deepseek_harness_agent import model_request_policy
    with pytest.raises(ValueError,match='time_budget'):
        model_request_policy({'time_budget':budget})


def tool(workspace, name, **arguments):
    return json.loads(execute_workspace_tool(workspace, name, json.dumps(arguments)))


def test_runtime_owns_retry_and_compaction(tmp_path):
    patch=build_patch(home=tmp_path,modules=tmp_path,endpoint='http://local/v1',model='deployed-model',max_tokens=20480,thinking_budget=8192)
    provider=patch[-1]['insert'][0]['config']['providers']['qwen-local']
    assert 'retryPolicy' not in provider
    assert provider['streamIdleTimeoutMs']==0
    compaction=next(p for p in patch[-1]['insert'] if p['id']=='compaction')
    assert compaction['config']=={'auto':True, 'maxTokens':14336,
                                  'reasoningEffort':'low', 'thinkingTokenBudget':4096}
    assert provider['thinkingBudgets']=={'medium':8192}
    assert provider['compat']['thinkingFormat']=='chat-template'
    assert provider['compat']['thinkingTokenBudgetField']=='thinking_token_budget'
    assert provider['compat']['chatTemplateKwargs']['preserve_thinking'] is True


def test_historical_thinking_retention_can_be_disabled_explicitly(tmp_path):
    patch = build_patch(home=tmp_path, modules=tmp_path, endpoint='http://local/v1',
                        model='deployed-model', max_tokens=20480, preserve_thinking=False)
    provider = patch[-1]['insert'][0]['config']['providers']['qwen-local']
    assert provider['compat']['chatTemplateKwargs']['preserve_thinking'] is False
    with pytest.raises(ValueError, match='preserve_thinking must be boolean'):
        build_patch(home=tmp_path, modules=tmp_path, endpoint='http://local/v1',
                    model='deployed-model', max_tokens=20480, preserve_thinking='false')


def test_large_write_then_optional_edit_and_exact_read_pages(tmp_path):
    original='0123456789abcdef\n'*10000
    assert tool(tmp_path,'write_file',path='outputs/long.txt',content=original)['ok']
    result=tool(tmp_path,'edit_file',path='outputs/long.txt',old_text=original,new_text='start\n'+original)
    assert result['ok'] and result['replacements']==1
    reconstructed='';line=1
    while line is not None:
        result=tool(tmp_path,'read_file',path='outputs/long.txt',start_line=line)
        assert result['ok']
        assert result['end_line']==line+len(result['content'].splitlines())-1
        reconstructed+=result['content'];line=result['next_line']
    assert reconstructed=='start\n'+original
    assert tool(tmp_path,'edit_file',path='outputs/long.txt',old_text='missing',new_text='x')['ok'] is False


def test_exact_edit_failure_preserves_current_file_and_explains_recovery(tmp_path):
    text = 'TCP ~0.13 m\nTCP ~0.13 m\n'
    tool(tmp_path, 'write_file', path='outputs/analysis.md', content=text)
    missing = tool(tmp_path, 'edit_file', path='outputs/analysis.md',
                   old_text='~0.10 m', new_text='~0.14 m', replace_all=True)
    assert missing['ok'] is False and missing['changed'] is False
    assert missing['matches'] == 0 and missing['path'] == 'outputs/analysis.md'
    assert 'read_file' in missing['next_action']
    assert missing['current_file'] == {'content': text, 'truncated': False, 'total_chars': len(text)}
    assert (tmp_path/'outputs/analysis.md').read_text() == text
    ambiguous = tool(tmp_path, 'edit_file', path='outputs/analysis.md',
                     old_text='~0.13 m', new_text='~0.14 m')
    assert ambiguous['matches'] == 2 and ambiguous['changed'] is False
    assert ambiguous['current_file']['content'] == text
    assert (tmp_path/'outputs/analysis.md').read_text() == text
    current = tool(tmp_path, 'read_file', path='outputs/analysis.md')
    corrected = tool(tmp_path, 'edit_file', path='outputs/analysis.md',
                     old_text=current['content'], new_text=current['content'].replace('0.13', '0.14'))
    assert corrected['ok'] and (tmp_path/'outputs/analysis.md').read_text() == text.replace('0.13', '0.14')


def test_edit_error_preview_is_bounded_exact_and_permission_checked(tmp_path):
    from robolab.benchmark.workspace_tools import EDIT_ERROR_PREVIEW_CHARS
    original = '原文\n' * 3000
    tool(tmp_path, 'write_file', path='outputs/long.md', content=original)
    failed = tool(tmp_path, 'edit_file', path='outputs/long.md', old_text='absent', new_text='new')
    assert failed['current_file'] == {
        'content': original[:EDIT_ERROR_PREVIEW_CHARS], 'truncated': True, 'total_chars': len(original)}
    assert (tmp_path/'outputs/long.md').read_text() == original
    (tmp_path/'inputs').mkdir()
    (tmp_path/'inputs/private.txt').write_text('READ_ONLY_MARKER')
    denied = tool(tmp_path, 'edit_file', path='inputs/private.txt', old_text='absent', new_text='new')
    assert not denied['ok'] and 'current_file' not in denied
    assert 'READ_ONLY_MARKER' not in json.dumps(denied)


def test_move_file_repairs_malformed_deliverable_without_rewriting(tmp_path):
    from robolab.benchmark.workspace_tools import CloseoutAccess
    (tmp_path/'outputs/done').mkdir(parents=True)
    original = b'# exact bytes\r\nprint("preserve me")\r\n'
    (tmp_path/'outputs/report').write_bytes(original)
    scope = CloseoutAccess(tmp_path, {'read_paths': [], 'read_trees': [],
        'write_paths': [], 'write_trees': ['outputs/report', 'outputs/done']})
    scope.active = True
    moves = [('outputs/report', 'outputs/done/misnamed.py'),
             ('outputs/done/misnamed.py', 'outputs/report/code.py')]
    for source, destination in moves:
        scope.check('move_file', {'source': source, 'destination': destination})
        result = tool(tmp_path, 'move_file', source=source, destination=destination)
        assert result == {'ok': True, 'source': source, 'destination': destination,
                          'bytes': len(original), 'content_changed': False}
        assert (tmp_path/destination).read_bytes() == original
        assert not (tmp_path/source).exists()
    assert (tmp_path/'outputs/report/code.py').read_bytes() == original
    assert not (tmp_path/'outputs/done/misnamed.py').exists()
    for source, destination in [('outputs/report/code.py', '/tmp/escape.py'),
                                ('inputs/secret.py', 'outputs/report/copied.py'),
                                ('outputs/report/code.py', 'outputs/sibling.py')]:
        with pytest.raises(PermissionError):
            scope.check('move_file', {'source': source, 'destination': destination})


def test_move_file_preserves_existing_destination_and_readonly_source(tmp_path):
    (tmp_path/'outputs').mkdir()
    (tmp_path/'inputs').mkdir()
    (tmp_path/'outputs/source').write_text('source')
    (tmp_path/'outputs/target').write_text('keep')
    (tmp_path/'inputs/secret').write_text('readonly')
    assert not tool(tmp_path, 'move_file', source='outputs/source', destination='outputs/target')['ok']
    assert (tmp_path/'outputs/source').read_text() == 'source'
    assert (tmp_path/'outputs/target').read_text() == 'keep'
    assert not tool(tmp_path, 'move_file', source='inputs/secret', destination='outputs/secret')['ok']
    assert (tmp_path/'inputs/secret').read_text() == 'readonly'
    assert not tool(tmp_path, 'move_file', source='outputs', destination='outputs/new')['ok']


def test_bash_and_file_tools_have_same_workspace_boundary(tmp_path):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    # Production workspaces are outside ordinary /tmp, which is explicitly
    # writable scratch. Exercise that actual layout, not pytest's /tmp sandbox.
    with TemporaryDirectory(prefix='aspire-boundary-', dir=Path.home()) as private:
        workspace=Path(private)/'workspace';workspace.mkdir()
        (workspace/'inputs').mkdir();(workspace/'inputs/readme').write_text('read-only marker')
        secret=Path(private)/'held-out.txt';secret.write_text('private held-out marker')
        for path in ('../held-out.txt',str(secret)):
            assert not tool(workspace,'read_file',path=path)['ok']
        result=tool(workspace,'bash',command=f'cat {secret}',timeout_seconds=10)
        assert not result['ok'] and 'private held-out marker' not in result['stdout']
        assert not tool(workspace,'bash',command='echo corrupted > inputs/readme',timeout_seconds=10)['ok']
        result=tool(workspace,'bash',command='cat inputs/readme; echo saved > outputs/new.txt',timeout_seconds=10)
        assert result['ok'] and result['stdout'].strip()=='read-only marker'
        assert 'command' not in result
        assert (workspace/'outputs/new.txt').read_text().strip()=='saved'


def test_progressive_policy_preserves_budget_and_rejects_unknown_mode():
    from robolab.benchmark.deepseek_harness_agent import model_request_policy
    policy = model_request_policy({'delivery_mode': 'progressive'})
    assert policy['delivery_mode'] == 'progressive'
    assert policy['time_budget'] == {'analysis_seconds': 1800, 'closeout_seconds': 1200}
    with pytest.raises(ValueError, match='delivery_mode'):
        model_request_policy({'delivery_mode': 'anything'})


def test_zero_thinking_budget_is_explicit_not_default_fallback(tmp_path):
    patch = build_patch(home=tmp_path, modules=tmp_path, endpoint='http://local/v1',
                        model='qwen-test', max_tokens=20480, thinking_budget=0)
    provider = patch[-1]['insert'][0]['config']['providers']['qwen-local']
    assert provider['thinkingBudgets'] == {'medium': 0}
    assert provider['compat']['chatTemplateKwargs']['enable_thinking'] == {'$var': 'thinking.enabled'}


def test_full_tool_results_can_be_kept_without_disabling_compaction(tmp_path):
    patch = build_patch(home=tmp_path, modules=tmp_path, endpoint='http://local/v1',
                        model='qwen-test', max_tokens=20480, tool_result_pruning=False)
    plugins = {p['id']: p for p in patch[-1]['insert']}
    assert 'tool-result-pruner' not in plugins
    assert plugins['compaction']['config']['auto'] is True
