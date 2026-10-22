import json
from pathlib import Path

import pytest

from policies.ours.bootstrap import extract, prepare
from policies.ours.config import resolve_method
from policies.ours.offline import OfflineRunner
from policies.ours.runtime import encode, decode
from robolab.benchmark.policy_execution import PolicyProcess
from robolab.benchmark.aspire_execution import prepare_program_files


def test_fix_extraction_preserves_continuation_and_records_real_call(tmp_path):
    source = '''import numpy as np
FACTOR = 2.0

def norm(x):
    return np.linalg.norm(x)

def geometry(points):
    return norm(points.mean(axis=0)) * FACTOR

points = observed_points()
record_result(geometry(points))
'''
    code = tmp_path/'fix.py'; code.write_text(source)
    settings = resolve_method({'bootstrap_fix': {'code': str(code), 'function': 'geometry'}})
    workspace = tmp_path/'actor'
    for name in ['inputs', 'outputs', 'evidence']:
        (workspace/name).mkdir(parents=True)
    task = tmp_path/'task'; task.mkdir()
    bundle = prepare(workspace, task, settings['bootstrap_fix'], settings)
    policy = Path(bundle['files']['policy.py']).read_text()
    assert policy.endswith('points = observed_points()\nrecord_result(geometry(points))\n')
    context = json.loads(Path(bundle['code']+'.context.json').read_text())
    program = tmp_path/'program'; prepare_program_files(Path(context['working_directory']), program)
    imports = program/Path(context['import_directory']).relative_to(context['working_directory'])
    scratch = tmp_path/'scratch'; scratch.mkdir()
    process = PolicyProcess(program, imports, task_tmp=scratch)
    import numpy as np
    points = np.array([[1., 2., 3.], [3., 2., 1.]])
    results = []
    try:
        response = process.execute(Path(bundle['code']).read_text(), {}, {},
            {'observed_points': lambda: points, 'record_result': results.append}, lambda: None, {})
        assert response['ok'], response
    finally:
        process.close()
    assert results == [float(np.linalg.norm(points.mean(axis=0))*2)]
    trace = json.loads((program/'outputs/ours_trace/calls/t001/00000001.json').read_text())
    assert np.array_equal(decode(trace['inputs'])['args'][0], points)
    replay = OfflineRunner(settings).tool(bundle['files']['tools/t001.py'], trace)
    assert replay['status'] == 'ok' and replay['output'] == trace['output']
    code.write_text(source+'# changed\n')
    with pytest.raises(ValueError, match='source changed'):
        prepare(workspace, task, settings['bootstrap_fix'], settings)


@pytest.mark.parametrize('body', ['return get_object_pose(x)', 'return time.monotonic()', 'global X\n    X = 2\n    return X'])
def test_uncaptured_environment_dependencies_are_rejected(body):
    source = 'import time\nX=1\ndef f(x):\n    '+body+'\n'
    with pytest.raises(ValueError):
        extract(source, 'f')




def test_fix_with_hidden_dependency_remains_real_policy_without_fake_tool(tmp_path):
    code=tmp_path/'fix.py';code.write_text('def f(x): return robot_pose(x)\nrecord_result(f(1))\n')
    settings=resolve_method({'bootstrap_fix':{'code':str(code),'function':'f'}})
    workspace=tmp_path/'actor'
    for name in ('inputs','outputs','evidence'):(workspace/name).mkdir(parents=True)
    task=tmp_path/'task';task.mkdir()
    bundle=prepare(workspace,task,settings['bootstrap_fix'],settings)
    assert not bundle['registry']['tools']
    assert Path(bundle['files']['policy.py']).read_text()==code.read_text()
    assert json.loads((task/'bootstrap/provenance.json').read_text())['mode']=='policy_only'
