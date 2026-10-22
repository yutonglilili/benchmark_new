"""Controller regions retain lexical scope through Python control blocks."""
import ast
import sys
import types

import pytest

from policies.ours.discovery import inventory, verify_extractions
from policies.ours.registry import fingerprint
from policies.ours.scaffold import prepare_reference_draft


def draft(tmp_path, placement):
    function = 'def drive(y):\n    p = y + 2\n    q = p * 4\n    return q\n'
    indented = ''.join('    ' + line for line in function.splitlines(True))
    if placement == 'if':
        source = 'if True:\n' + indented
    elif placement == 'try':
        source = 'try:\n' + indented + 'except RuntimeError:\n    pass\n'
    elif placement == 'loop':
        source = 'for ignored in (0,):\n' + indented
    else:
        source = 'def outer(y):\n    if True:\n' + ''.join(
            '        ' + line for line in function.splitlines(True)) + '    return drive(y)\n'
    policy = tmp_path / 'parent.py'
    policy.write_text(source)
    parent = {'version': 'parent', 'files': {'policy.py': str(policy)},
              'registry': {'tools': {}}, 'hashes': {'policy.py': fingerprint(source)}}
    catalogue = inventory(parent, 'scope_fixture', {'cases': [], 'executions': []})
    entry = next(e for e in catalogue['entries'] if e['name'].split('.')[-1] == 'drive')
    function_node = next(n for n in ast.walk(ast.parse(source))
                         if isinstance(n, ast.FunctionDef) and n.name == 'drive')
    extraction = {'mode': 'region',
                  'line_range': [function_node.body[0].lineno, function_node.body[1].end_lineno],
                  'input_names': ['y'], 'output_names': ['q']}
    plan = {'policy_issue': None, 'tool_targets': [], 'tool_candidates': [{
        'candidate_id': 'drive', 'source_ref': entry['source_ref'], 'disposition': 'extract',
        'reason': 'public numeric target', 'failure_hypothesis': 'target calculation',
        'evidence_refs': ['execution'], 'extraction': extraction,
        'optimization': {'input_names': ['y'], 'output_names': ['q'],
                         'owned_decisions': ['target calculation'],
                         'preserved_semantics': 'scalar target', 'evaluation_targets': ['target']}}]}
    output = tmp_path / 'draft'
    output.mkdir()
    prepare_reference_draft(parent, output, catalogue, plan)
    return parent, catalogue, plan, output


@pytest.mark.parametrize('placement', ['if', 'try', 'loop', 'nested_if'])
def test_controller_region_in_control_block_verifies_and_preserves_result(tmp_path, monkeypatch, placement):
    parent, catalogue, plan, output = draft(tmp_path, placement)
    references = verify_extractions(parent, output, catalogue, plan, tmp_path / 'reference')
    assert set(references) == {'t001'}
    tool = {}
    exec((output / 'tools/t001.py').read_text(), tool)
    monkeypatch.setitem(sys.modules, 'runtime', types.SimpleNamespace(
        call_tool=lambda tid, inputs, **kwargs: tool['run'](inputs)))
    original, compiled = {}, {}
    exec(open(parent['files']['policy.py']).read(), original)
    exec((output / 'policy.py').read_text(), compiled)
    name = 'outer' if placement == 'nested_if' else 'drive'
    for value in (-5, 0, 3):
        assert compiled[name](value) == original[name](value)


@pytest.mark.parametrize('mutation', ['moved', 'ambiguous', 'nested_shadow'])
def test_region_scope_does_not_accept_relocation_or_ambiguous_names(tmp_path, mutation):
    parent, catalogue, plan, output = draft(tmp_path, 'if')
    source = (output / 'policy.py').read_text()
    if mutation == 'moved':
        source = source.replace('def drive(y):', 'def other(y):')
    elif mutation == 'ambiguous':
        source += '\nif False:\n    def drive(y):\n        return 0\n'
    else:
        source = 'def unrelated():\n' + ''.join('    ' + line for line in source.splitlines(True))
    (output / 'policy.py').write_text(source)
    with pytest.raises(ValueError, match='lost its original caller scope'):
        verify_extractions(parent, output, catalogue, plan, tmp_path / 'reference')
