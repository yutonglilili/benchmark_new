"""Extra public observations do not replace preserved extraction bindings."""
import ast
import sys
import types

import pytest

from policies.ours.discovery import verify_extractions
from policies.ours.scaffold import prepare_reference_draft
from tests.ours.test_reference_scaffold import fixture
from tests.ours.test_region_returns import selected


def draft_with_inputs(tmp_path, expression):
    parent, catalogue, plan = fixture(tmp_path)
    draft = tmp_path / 'draft'
    draft.mkdir()
    prepare_reference_draft(parent, draft, catalogue, plan)
    path = draft / 'policy.py'
    tree = ast.parse(path.read_text())
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name) and n.func.id == 'call_tool'
                and n.args[0].value == 't002')
    call.args[1] = ast.parse(expression, mode='eval').body
    path.write_text(ast.unparse(tree))
    return parent, catalogue, plan, draft


def test_extra_public_input_is_captured_without_changing_reference_algorithm(tmp_path, monkeypatch):
    parent, catalogue, plan, draft = draft_with_inputs(tmp_path, "{'y': y, 'public_context': y}")
    tool_path = draft / 'tools/t002.py'
    original_tool = tool_path.read_bytes()
    verify_extractions(parent, draft, catalogue, plan, tmp_path / 'references')
    assert tool_path.read_bytes() == original_tool
    tool = {}
    exec(original_tool, tool)
    captured = []

    def call_tool(tid, inputs, **kwargs):
        captured.append(inputs)
        return tool['run'](inputs)

    monkeypatch.setitem(sys.modules, 'runtime', types.SimpleNamespace(call_tool=call_tool))
    before, after = {}, {}
    exec(open(parent['files']['policy.py']).read(), before)
    exec((draft / 'policy.py').read_text(), after)
    for value in (-3, 0, 17):
        assert after['drive'](value) == before['drive'](value)
        assert captured[-1] == {'y': value, 'public_context': value}
    # The inner optimization can consume the new observation through the
    # same frozen caller; this is an input, not a controller-chosen answer.
    tool['run'] = lambda inputs: {'q': inputs['public_context'] * 3}
    assert after['drive'](7) == 21


@pytest.mark.parametrize('expression', [
    "{'y': y + 1, 'public_context': y}",
    "{'wrong': y, 'public_context': y}",
    "{'y': y, 'y': y, 'public_context': y}",
    "{'y': y, 'public_context': y, 'public_context': y}",
    "{'y': y, **extra}",
    "{'y': y, 'public_context': mutate()}",
])
def test_extra_inputs_cannot_override_bindings_or_add_inline_effects(tmp_path, expression):
    parent, catalogue, plan, draft = draft_with_inputs(tmp_path, expression)
    with pytest.raises(ValueError, match='preserve original input and output bindings'):
        verify_extractions(parent, draft, catalogue, plan, tmp_path / 'references')


@pytest.mark.parametrize('named_return', [False, True])
def test_extra_input_preserves_direct_and_named_return_adapters(tmp_path, monkeypatch, named_return):
    source = 'def verify(before, fresh):\n    moved = fresh - before\n    return moved\n'
    parent, catalogue, _, _, plan = selected(tmp_path, source, [2, 3],
                                            ['before', 'fresh'], ['distance'])
    draft = tmp_path / 'draft'
    draft.mkdir()
    prepare_reference_draft(parent, draft, catalogue, plan)
    path = draft / 'policy.py'
    tree = ast.parse(path.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'verify')
    call = fn.body[0].value
    call.args[1].keys.append(ast.Constant('public_context'))
    call.args[1].values.append(ast.Name('before', ast.Load()))
    if named_return:
        result = fn.body[0].targets[0].id
        fn.body[-1:] = ast.parse(f'distance = {result}["distance"]\nreturn distance').body
    path.write_text(ast.unparse(ast.fix_missing_locations(tree)))
    verify_extractions(parent, draft, catalogue, plan, tmp_path / 'references')
    tool = {}
    exec((draft / 'tools/t001.py').read_text(), tool)
    monkeypatch.setitem(sys.modules, 'runtime', types.SimpleNamespace(
        call_tool=lambda tid, inputs, **kw: tool['run'](inputs)))
    namespace = {}
    exec(path.read_text(), namespace)
    assert namespace['verify'](1., 1.25) == .25
