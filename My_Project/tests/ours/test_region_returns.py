"""Pure return regions preserve caller values and control flow exactly."""
import ast
import importlib.util
import sys
import types
import pytest

from policies.ours.discovery import inventory, reference_source, verify_extractions
from policies.ours.scaffold import prepare_reference_draft
from policies.ours.registry import fingerprint


def selected(tmp_path, source, span, inputs, outputs):
    policy = tmp_path/'policy.py'
    policy.write_text(source)
    parent = {'version':'parent','files':{'policy.py':str(policy)},'registry':{'tools':{}},
              'hashes':{'policy.py':fingerprint(source)}}
    catalogue = inventory(parent,'task',{'cases':[],'executions':[]})
    entry = next(e for e in catalogue['entries'] if e['name']=='verify')
    boundary = {'mode':'region','line_range':span,'input_names':inputs,'output_names':outputs}
    plan = {'policy_issue':None,'tool_targets':[],'tool_candidates':[{
        'candidate_id':'closure','source_ref':entry['source_ref'],'disposition':'extract',
        'reason':'pure downstream decision','failure_hypothesis':'improve the decision',
        'evidence_refs':['execution'],'extraction':boundary,
        'optimization':{'input_names':inputs,'output_names':outputs,'owned_decisions':['decision'],
                        'preserved_semantics':'same returned value meaning','evaluation_targets':['decision']}}]}
    return parent,catalogue,entry,boundary,plan


@pytest.mark.parametrize('expression,outputs', [
    ('bool(moved >= CLOSE), observed',['closed','detected']),
    ('moved',['distance']),
    ('(moved,)',['distance']),
])
def test_compiled_return_region_preserves_type_value_and_global_binding(tmp_path, monkeypatch, expression, outputs):
    source = ('CLOSE = 0.15\nclosed = 99\ndef verify(before, fresh):\n'
              '    observed = closed\n    moved = fresh - before\n'
              f'    return {expression}\n')
    parent,catalogue,entry,boundary,plan = selected(tmp_path,source,[5,6],
        ['before','fresh','observed'],outputs)
    draft = tmp_path/'draft';draft.mkdir()
    prepare_reference_draft(parent,draft,catalogue,plan)
    references = verify_extractions(parent,draft,catalogue,plan,tmp_path/'references')
    spec = importlib.util.spec_from_file_location('returned_tool',draft/'tools/t001.py')
    mod = importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    monkeypatch.setitem(sys.modules,'runtime',types.SimpleNamespace(call_tool=lambda tid,inputs,**kw:mod.run(inputs)))
    original,prepared = {},{}
    exec(source,original);exec((draft/'policy.py').read_text(),prepared)
    for before,fresh in [(0.,.1),(0.,.2),(1.,1.)]:
        old,new = original['verify'](before,fresh),prepared['verify'](before,fresh)
        assert type(old) is type(new) and old == new
    assert prepared['closed'] == original['closed'] == 99
    assert references['t001']['source']
    # A caller that discards the optimized return is not a transparent adapter.
    path=draft/'policy.py';tree=ast.parse(path.read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='verify')
    fn.body[-1]=ast.Return(value=ast.Constant(False))
    path.write_text(ast.unparse(ast.fix_missing_locations(tree)))
    with pytest.raises(ValueError,match='preserve original input and output bindings'):
        verify_extractions(parent,draft,catalogue,plan,tmp_path/'bad_reference')


@pytest.mark.parametrize('body,span,outputs,error', [
    ('    moved = fresh-before\n    return moved\n',[2,3],['a','b'],'match returned values'),
    ('    if fresh: return fresh\n    value = before\n',[2,3],['value'],'every normal path'),
    ('    return (*fresh,)\n',[2,2],['value'],'fixed number'),
    ('    try:\n        moved = fresh-before\n        return moved\n'
     '    finally:\n        print(moved)\n',[3,4],['value'],'try/finally'),
])
def test_return_region_rejects_ambiguous_or_state_losing_control(tmp_path,body,span,outputs,error):
    source='def verify(before, fresh):\n'+body
    parent,catalogue,entry,boundary,plan=selected(tmp_path,source,span,['before','fresh'],outputs)
    with pytest.raises(ValueError,match=error):
        reference_source(source,entry,boundary)


def test_conditional_closure_return_preserves_both_branches(tmp_path, monkeypatch):
    source=('CLOSE = .15\ndef verify(before, fresh):\n    moved = fresh-before\n'
            '    if moved >= CLOSE:\n        return True, True\n    return False, True\n')
    parent,catalogue,entry,boundary,plan=selected(tmp_path,source,[3,6],['before','fresh'],['closed','detected'])
    draft=tmp_path/'draft';draft.mkdir()
    prepare_reference_draft(parent,draft,catalogue,plan)
    verify_extractions(parent,draft,catalogue,plan,tmp_path/'references')
    tool={};exec((draft/'tools/t001.py').read_text(),tool)
    monkeypatch.setitem(sys.modules,'runtime',types.SimpleNamespace(call_tool=lambda tid,inputs,**kw:tool['run'](inputs)))
    original,prepared={},{};exec(source,original);exec((draft/'policy.py').read_text(),prepared)
    for before,fresh in [(0.,.1),(0.,.2)]:
        assert original['verify'](before,fresh)==prepared['verify'](before,fresh)


def test_optional_pose_tuple_is_one_logical_return_value(tmp_path, monkeypatch):
    source=('def verify(before, fresh):\n    if fresh == before:\n        return None\n'
            '    return (fresh, before, 0.5)\n')
    parent,catalogue,entry,boundary,plan=selected(tmp_path,source,[2,4],['before','fresh'],['goal'])
    draft=tmp_path/'draft';draft.mkdir()
    prepare_reference_draft(parent,draft,catalogue,plan)
    verify_extractions(parent,draft,catalogue,plan,tmp_path/'references')
    tool={};exec((draft/'tools/t001.py').read_text(),tool)
    assert tool['run']({'before':1.,'fresh':2.})=={'goal':(2.,1.,0.5)}
    assert tool['run']({'before':1.,'fresh':1.})=={'goal':None}
    monkeypatch.setitem(sys.modules,'runtime',types.SimpleNamespace(call_tool=lambda tid,inputs,**kw:tool['run'](inputs)))
    original,prepared={},{};exec(source,original);exec((draft/'policy.py').read_text(),prepared)
    for before,fresh in [(1.,1.),(1.,2.)]:
        old,new=original['verify'](before,fresh),prepared['verify'](before,fresh)
        assert old==new and type(old) is type(new)


@pytest.mark.parametrize('earlier_use', [False, True])
def test_return_adapter_accepts_fresh_local_outputs_but_rejects_global_shadowing(tmp_path, earlier_use):
    source = ('closed = 99\ndef verify(before, fresh):\n'
              + ('    observed = closed\n' if earlier_use else '    observed = True\n')
              + '    moved = fresh-before\n    return moved >= .15, observed\n')
    parent,catalogue,entry,boundary,plan = selected(tmp_path,source,[4,5],
        ['before','fresh','observed'],['closed','detected'])
    draft = tmp_path/'draft';draft.mkdir()
    prepare_reference_draft(parent,draft,catalogue,plan)
    path=draft/'policy.py';tree=ast.parse(path.read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='verify')
    result=fn.body[-2].targets[0].id
    fn.body[-1:] = ast.parse(f'closed = {result}["closed"]\n'
                            f'detected = {result}["detected"]\nreturn closed, detected\n').body
    path.write_text(ast.unparse(ast.fix_missing_locations(tree)))
    if earlier_use:
        with pytest.raises(ValueError,match='t001 in verify'):
            verify_extractions(parent,draft,catalogue,plan,tmp_path/'references')
    else:
        verify_extractions(parent,draft,catalogue,plan,tmp_path/'references')
