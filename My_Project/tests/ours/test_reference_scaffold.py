import ast
import copy
import importlib.util
from pathlib import Path
import sys
import types

import pytest

from policies.ours.artifacts import read_json, semantic_digest
from policies.ours.discovery import inventory, validate_discovery, verify_extractions
from policies.ours.registry import fingerprint, validate_registry
from policies.ours.scaffold import prepare_reference_draft
from policies.ours.bootstrap import extract
from policies.ours.discovery import reference_source
from policies.ours.discovery import same_extracted_algorithm


def fixture(tmp_path, imports=''):
    policy = tmp_path/'policy.py'
    policy.write_text(imports + 'OFFSET = 2\ndef helper(x): return x * 3\ndef pose(x): return helper(x) + OFFSET\ndef drive(y):\n    p = y + 2\n    q = p * 4\n    return q\n')
    parent = {'version':'parent','files':{'policy.py':str(policy)},'registry':{'tools':{}},
              'hashes':{'policy.py':fingerprint(policy.read_text())}}
    catalogue = inventory(parent,'task',{'cases':[],'executions':[]})
    entries = {e['name']:e for e in catalogue['entries']}
    plan = {'policy_issue':None,'tool_targets':[],'tool_candidates':[]}
    for name, e in entries.items():
        c = {'candidate_id':name,'source_ref':e['source_ref'],'reason':'actual downstream computation',
             'failure_hypothesis':'test a geometric improvement','evidence_refs':['execution'],
             'disposition':'extract' if name in {'pose','drive'} else 'not_relevant'}
        if name == 'pose':
            c.update(extraction={'mode':'function'},optimization={'input_names':['args','kwargs'],
                     'output_names':['output'],'owned_decisions':['pose value'],
                     'preserved_semantics':'scalar fixture','evaluation_targets':['pose']})
        if name == 'drive':
            fn = next(n for n in ast.parse(policy.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='drive')
            c.update(extraction={'mode':'region','line_range':[fn.body[0].lineno,fn.body[1].end_lineno],
                     'input_names':['y'],'output_names':['q']},optimization={'input_names':['y'],
                     'output_names':['q'],'owned_decisions':['target value'],
                     'preserved_semantics':'scalar target','evaluation_targets':['target']})
        plan['tool_candidates'].append(c)
    return parent,catalogue,plan


def test_reference_timeout_is_incomplete_execution_not_algorithm_mismatch(tmp_path, monkeypatch):
    from policies.ours.campaign import OursCampaign
    from policies.ours import campaign
    from types import SimpleNamespace
    source = tmp_path/'reference.py'; source.write_text('def run(inputs): return inputs\n')
    monkeypatch.setattr(campaign, 'tool_view', lambda *args: {})
    monkeypatch.setattr(campaign, 'scoped_archive', lambda *args, **kwargs: {
        'cases': [{'id':'case', 'input_replayable':True}]})
    controller = object.__new__(OursCampaign)
    controller.settings = {'max_cases':64}
    ctx = {'root':tmp_path, 'archive':{}, 'task':{'task_id':'task'},
           'runner':SimpleNamespace(tool=lambda *args: {'status':'timeout'})}
    with pytest.raises(RuntimeError, match='timeout cannot establish an algorithm mismatch'):
        controller._verify_reference_calls(ctx, {'version':'baseline'},
            {'t001':{'source':str(source), 'source_hash':fingerprint(source.read_text())}}, 1, None)


def test_compiled_function_and_region_preserve_actual_behavior_and_lineage(tmp_path, monkeypatch):
    parent,catalogue,plan = fixture(tmp_path)
    directory = tmp_path/'draft'; directory.mkdir()
    untouched = copy.deepcopy(plan)
    validate_discovery(plan,catalogue,{'cases':[],'executions':[{'id':'execution'}]},
                       source=open(parent['files']['policy.py']).read(),check_interfaces=True)
    descriptor = prepare_reference_draft(parent,directory,catalogue,plan)
    assert plan == untouched  # No agent decision or scope is rewritten.
    validate_registry(directory)
    references = verify_extractions(parent,directory,catalogue,plan,tmp_path/'references')
    assert len(references)==2 and descriptor['frozen_tools']==['t001','t002']
    modules = {}
    for tid, ref in references.items():
        spec = importlib.util.spec_from_file_location(tid,directory/'tools'/(tid+'.py'))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); modules[tid]=m
        assert semantic_digest(ref['source']) == semantic_digest(directory/'tools'/(tid+'.py'))
    recorded=[]
    def call_tool(tid,inputs,**kwargs):
        recorded.append((tid,inputs,kwargs)); return modules[tid].run(inputs)
    monkeypatch.setitem(sys.modules,'runtime',types.SimpleNamespace(call_tool=call_tool))
    before,after={},{}
    exec(open(parent['files']['policy.py']).read(),before)
    exec((directory/'policy.py').read_text(),after)
    for x in (-3,0,1,17):
        assert before['pose'](x)==after['pose'](x)
        assert before['drive'](x)==after['drive'](x)
    assert recorded[0][1]=={'args':(-3,),'kwargs':{}}
    assert recorded[1][1]=={'y':-3}
    prepared = read_json(directory/'plan.json')
    assert {t['tool_id'] for t in prepared['tool_targets']}==set(references)
    # Copying a new optimized formula during preparation is still rejected.
    path=directory/'tools/t001.py'; path.write_text(path.read_text().replace('x * 3','x * 4'))
    with pytest.raises(ValueError,match='changed the extracted algorithm'):
        verify_extractions(parent,directory,catalogue,plan,tmp_path/'changed_reference')


def test_function_metadata_mismatch_rejected_before_expensive_simulation(tmp_path):
    parent,catalogue,plan=fixture(tmp_path)
    c=next(c for c in plan['tool_candidates'] if c['candidate_id']=='pose')
    c['optimization']['input_names']=['x']
    with pytest.raises(ValueError,match='parameter names are not replay dictionary keys'):
        validate_discovery(plan,catalogue,{'cases':[],'executions':[{'id':'execution'}]},
            source=open(parent['files']['policy.py']).read(),check_interfaces=True)


def test_published_extraction_references_are_reused_without_writes(tmp_path):
    parent,catalogue,plan = fixture(tmp_path)
    directory = tmp_path/'draft'
    directory.mkdir()
    prepare_reference_draft(parent,directory,catalogue,plan)
    references = verify_extractions(parent,directory,catalogue,plan,tmp_path/'references')
    before = {}
    for ref in references.values():
        path = Path(ref['source'])
        path.chmod(0o444)
        before[path] = (path.read_bytes(), path.stat().st_mtime_ns)
    assert verify_extractions(parent,directory,catalogue,plan,tmp_path/'references') == references
    assert all((p.read_bytes(), p.stat().st_mtime_ns) == value for p, value in before.items())
    changed = next(iter(before))
    changed.chmod(0o644)
    changed.write_text('def run(inputs): return "tampered"\n')
    with pytest.raises(ValueError, match='extraction reference changed on resume'):
        verify_extractions(parent,directory,catalogue,plan,tmp_path/'references')


def test_region_unused_import_cleanup_preserves_reference_and_execution(tmp_path):
    parent, catalogue, plan = fixture(tmp_path, imports='import numpy as np\n')
    directory = tmp_path / 'draft'
    directory.mkdir()
    prepare_reference_draft(parent, directory, catalogue, plan)
    tool = directory / 'tools/t002.py'
    original = tool.read_text()
    assert 'import numpy as np' in original
    tool.write_text(original.replace('import numpy as np\n', ''))
    references = verify_extractions(parent, directory, catalogue, plan, tmp_path / 'references')
    reference, candidate = {}, {}
    exec(Path(references['t002']['source']).read_text(), reference)
    exec(tool.read_text(), candidate)
    for y in (-3, 0, 17):
        assert candidate['run']({'y': y}) == reference['run']({'y': y}) == {'q': (y + 2) * 4}
    tool.write_text(tool.read_text().replace('p * 4', 'p * 5'))
    with pytest.raises(ValueError, match='changed the extracted algorithm'):
        verify_extractions(parent, directory, catalogue, plan, tmp_path / 'changed')


def test_region_neutral_orientation_output_extends_control_without_changing_policy(tmp_path, monkeypatch):
    source = 'def move(cur, step, quat):\n    target = cur + step\n    move_hand((target, quat))\n    return target\n'
    p = tmp_path/'policy.py'
    p.write_text(source)
    parent = {'version':'parent','files':{'policy.py':str(p)},'registry':{'tools':{}},
              'hashes':{'policy.py':fingerprint(source)}}
    catalogue = inventory(parent, 'task', {'cases':[], 'executions':[]})
    entry = next(e for e in catalogue['entries'] if e['name']=='move')
    names = ['cur', 'step', 'quat']
    outputs = ['target', 'quat']
    plan = {'policy_issue':None,'tool_targets':[],'tool_candidates':[{
        'candidate_id':'move','source_ref':entry['source_ref'],'disposition':'extract',
        'reason':'output orientation control','failure_hypothesis':'optimize pose in inner loop',
        'evidence_refs':['execution'],
        'extraction':{'mode':'region','line_range':[2,2],'input_names':names,'output_names':outputs},
        'optimization':{'input_names':names,'output_names':outputs,
                        'owned_decisions':['target position', 'orientation'],
                        'preserved_semantics':'world pose; original orientation before optimization',
                        'evaluation_targets':['physical pose execution']}}]}
    draft = tmp_path/'draft'
    draft.mkdir()
    prepare_reference_draft(parent, draft, catalogue, plan)
    references = verify_extractions(parent, draft, catalogue, plan, tmp_path/'references')
    tool = {}
    exec(Path(references['t001']['source']).read_text(), tool)
    recorded = []
    monkeypatch.setitem(sys.modules, 'runtime', types.SimpleNamespace(
        call_tool=lambda tid, inputs, **kw: tool['run'](inputs)))
    original, prepared = {'move_hand':recorded.append}, {'move_hand':recorded.append}
    exec(source, original)
    exec((draft/'policy.py').read_text(), prepared)
    quat = (0., 0., 0., 1.)
    assert original['move'](1., .02, quat) == prepared['move'](1., .02, quat)
    assert recorded == [(1.02, quat), (1.02, quat)]


@pytest.mark.parametrize('original,candidate', [
    ('import numpy as np\ndef run(x): return np.asarray(x)\n',
     'def run(x): return np.asarray(x)\n'),
    ('import math\ndef run(x): return math.sqrt(x)\n',
     'def run(x): return math.sqrt(x)\n'),
    ('import numpy as np\ndef run(x): return globals()[x]\n',
     'def run(x): return globals()[x]\n'),
    ('import numpy as np\ndef run(x): return x + 1\n',
     'import os\ndef run(x): return x + 1\n'),
])
def test_import_cleanup_cannot_hide_dependencies_or_new_code(tmp_path, original, candidate):
    reference, submitted = tmp_path / 'reference.py', tmp_path / 'submitted.py'
    reference.write_text(original)
    submitted.write_text(candidate)
    assert not same_extracted_algorithm(reference, submitted)


def test_duplicate_used_numpy_import_around_pure_helper_is_only_packaging(tmp_path):
    reference, submitted = tmp_path/'reference.py', tmp_path/'submitted.py'
    reference.write_text('import numpy as np\ndef helper(x): return np.asarray(x) * 2\n'
                         'import numpy as np\ndef run(x): return helper(x) + 1\n')
    submitted.write_text(reference.read_text().replace('\nimport numpy as np\n', '\n'))
    assert same_extracted_algorithm(reference, submitted)
    a, b = {}, {}
    exec(reference.read_text(), a)
    exec(submitted.read_text(), b)
    assert a['run']([2, 3]).tolist() == b['run']([2, 3]).tolist() == [5, 7]
    submitted.write_text(submitted.read_text().replace('* 2', '* 3'))
    assert not same_extracted_algorithm(reference, submitted)


def test_documentation_and_import_cleanup_do_not_change_the_selected_algorithm(tmp_path):
    reference,submitted=tmp_path/'reference.py',tmp_path/'submitted.py'
    reference.write_text('import math\nimport numpy as np\ndef run(inputs): return np.asarray(inputs["x"]) + 1\n')
    submitted.write_text('"""Numerical tool documentation."""\nimport numpy as np\n'
                         'def run(inputs):\n    """Return the public value."""\n    return np.asarray(inputs["x"]) + 1\n')
    assert same_extracted_algorithm(reference,submitted)
    submitted.write_text(submitted.read_text().replace('+ 1','+ 2'))
    assert not same_extracted_algorithm(reference,submitted)


@pytest.mark.parametrize('body', ['return __doc__','return run.__doc__'])
def test_documentation_read_by_code_is_not_erased(tmp_path,body):
    reference,submitted=tmp_path/'reference.py',tmp_path/'submitted.py'
    reference.write_text(f'"""Original"""\ndef run(inputs):\n    """Original"""\n    {body}\n')
    submitted.write_text(reference.read_text().replace('Original','Changed'))
    assert not same_extracted_algorithm(reference,submitted)
    assert semantic_digest(reference)!=semantic_digest(submitted)


@pytest.mark.parametrize('middle', [
    'np = None\n',
    'def np(): return None\n',
    'import math as np\n',
    'def helper(x=mutate()): return x\n',
    '@mutate\ndef helper(): pass\n',
    'def helper(x: mutate()): return x\n',
])
def test_reimport_cannot_be_removed_when_alias_or_module_state_may_change(tmp_path, middle):
    reference, submitted = tmp_path/'reference.py', tmp_path/'submitted.py'
    reference.write_text('import numpy as np\n' + middle +
                         'import numpy as np\ndef run(x): return np.asarray(x)\n')
    submitted.write_text('import numpy as np\n' + middle +
                         'def run(x): return np.asarray(x)\n')
    assert not same_extracted_algorithm(reference, submitted)


def test_compiler_does_not_select_unrequested_algorithms(tmp_path):
    parent,catalogue,plan=fixture(tmp_path)
    for c in plan['tool_candidates']: c['disposition']='not_relevant'
    directory=tmp_path/'draft'; directory.mkdir()
    descriptor=prepare_reference_draft(parent,directory,catalogue,plan)
    assert descriptor['extractions']==[] and read_json(directory/'registry.json')=={'tools':{}}
    assert (directory/'policy.py').read_bytes()==open(parent['files']['policy.py'],'rb').read()


def test_diagnostic_print_does_not_block_useful_grasp_computation(tmp_path):
    source='def log(x): print(x)\ndef grasp(x):\n    log(x)\n    return (x + 1, 2, 3)\n'
    _,reference,_=extract(source,'grasp')
    namespace={}; exec(reference,namespace)
    assert namespace['run']({'args':(4,),'kwargs':{}})==(5,2,3)
    for logger in ['def log(x): print(x)\n','def log(x): return print(x)\n',
                   'def log(x):\n    def nested(y): return y\n    print(nested(x))\n']:
        with pytest.raises(ValueError,match='no returned numerical computation'): extract(logger,'log')


def test_region_copies_returnless_logging_dependency_without_selecting_it(tmp_path, capsys):
    source='def note(x): print(x)\nbase = get_robot_position()\ngoal = base + 2\nnote(goal)\n'
    p=tmp_path/'policy.py';p.write_text(source)
    parent={'version':'parent','files':{'policy.py':str(p)},'hashes':{'policy.py':fingerprint(source)},'registry':{'tools':{}}}
    catalogue=inventory(parent,'task',{'cases':[],'executions':[]})
    assert not next(e for e in catalogue['entries'] if e['name']=='note')['eligible_hint']
    module=next(e for e in catalogue['entries'] if e['name']=='<module>')
    tool=reference_source(source,module,{'mode':'region','line_range':[3,4],'input_names':['base'],'output_names':['goal']})
    ns={};exec(tool,ns)
    assert ns['run']({'base':5})=={'goal':7}
    assert capsys.readouterr().out=='7\n'
    assert 'get_robot_position' not in tool
    # Dependency mode still rejects simulator dependencies, even for void helpers.
    with pytest.raises(ValueError,match='not a captured numerical dependency'):
        reference_source(source.replace('print(x)','navigate_to_pose(x)'),module,
                         {'mode':'region','line_range':[3,4],'input_names':['base'],'output_names':['goal']})


def test_literal_numpy_orientation_constant_is_copied_without_inference(tmp_path):
    source='import numpy as np\nUP = np.array([0.,0.,1.], dtype=float)\ndef grasp(x):\n    p = np.asarray(x) + UP\n    return p\n'
    _,reference,_=extract(source,'grasp')
    namespace={}; exec(reference,namespace)
    assert namespace['run']({'args':([1,2,3],),'kwargs':{}}).tolist()==[1,2,4]
    policy=tmp_path/'literal.py'; policy.write_text(source)
    parent={'version':'parent','files':{'policy.py':str(policy)},'hashes':{'policy.py':fingerprint(source)},'registry':{'tools':{}}}
    entry=next(e for e in inventory(parent,'task',{'cases':[],'executions':[]})['entries'] if e['name']=='grasp')
    region=reference_source(source,entry,{'mode':'region','line_range':[4,4],'input_names':['x'],'output_names':['p']})
    ns={}; exec(region,ns); assert ns['run']({'x':[1,2,3]})['p'].tolist()==[1,2,4]
    for expression in ['np.asarray(get_observation())','np.array(current_pose)','np.load("private.npy")']:
        with pytest.raises(ValueError,match='not a captured numerical dependency'):
            extract(source.replace('np.array([0.,0.,1.], dtype=float)',expression),'grasp')


def test_plain_numerical_access_and_exception_guards_are_supported():
    source='def value(data):\n    try:\n        return next(iter(getattr(data,"missing", data)))\n    except Exception:\n        return None\n'
    _,reference,_=extract(source,'value'); ns={}; exec(reference,ns)
    assert ns['run']({'args':([5,6],),'kwargs':{}})==5
    assert ns['run']({'args':([] ,),'kwargs':{}}) is None
