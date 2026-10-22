import json
from pathlib import Path
import threading

import numpy as np
import pytest

from policies.ours.config import resolve_method
from policies.ours.runtime import encode, decode, traced, configure
from policies.ours.offline import OfflineRunner
from policies.ours.critic import UNKNOWN_CRITIC, compare, split_archive
from policies.ours.selection import select_tool, retain_candidate


def test_compact_feedback_keeps_failure_causes_without_raw_payloads():
    from policies.ours.evidence import report_view
    report = {'identity':{'critic':'hash'}, 'tool_errors':1, 'rows':[
        {'case_id':'timeout', 'status':'tool_error', 'inputs':'raw-input',
         'baseline_output':'raw-baseline', 'candidate_output':'raw-candidate',
         'execution':{'status':'timeout', 'seconds':15.02}},
        {'case_id':'reference', 'status':'unknown',
         'execution':{'status':'ok', 'output':'raw-execution', 'seconds':.1, 'cache_hit':True},
         'baseline_replay':{'status':'error', 'error':'ValueError: invalid pose',
                            'traceback':'diagnostic traceback', 'seconds':.2, 'output':'raw-reference'}}]}
    view = report_view(report)
    assert 'raw-' not in json.dumps(view)
    assert view['rows'][0]['execution'] == {'status':'timeout', 'seconds':15.02}
    assert view['rows'][1]['execution']['cache_hit']
    assert view['rows'][1]['baseline_replay']['error'] == 'ValueError: invalid pose'
    assert view['rows'][1]['baseline_replay']['traceback'] == 'diagnostic traceback'


def test_arrays_pose_nested_values_roundtrip_without_pickle():
    value = {'cloud': np.arange(30, dtype=np.float32).reshape(10, 3),
             'pose': (np.eye(4), [1, 2, None]), 'flag': True}
    result = decode(json.loads(json.dumps(encode(value))))
    np.testing.assert_array_equal(result['cloud'], value['cloud'])
    assert result['cloud'].dtype == np.float32
    assert isinstance(result['pose'], tuple)
    np.testing.assert_array_equal(result['pose'][0], np.eye(4))
    with pytest.raises(TypeError):
        encode(np.array([object()], dtype=object))


def test_trace_records_pre_mutation_input_and_does_not_change_exceptions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    configure()
    def run(inputs):
        inputs[0] = 9
        return inputs
    value = np.array([1, 2])
    np.testing.assert_array_equal(traced(run)(value), [9, 2])
    record = json.loads((tmp_path / 'outputs/ours_trace/calls/t001/00000001.json').read_text())
    np.testing.assert_array_equal(decode(record['inputs']), [1, 2])
    np.testing.assert_array_equal(decode(record['output']), [9, 2])
    assert record['random_state'] and record['numpy_state']
    def broken(inputs):
        raise ValueError('original tool error')
    with pytest.raises(ValueError, match='original tool error'):
        traced(broken)(object())
    record = json.loads((tmp_path / 'outputs/ours_trace/calls/t001/00000002.json').read_text())
    assert not record['input_replayable']
    assert 'original tool error' in record['tool_error']


def test_real_offline_worker_isolated_and_returns_arrays(tmp_path):
    private = tmp_path / 'private.txt'
    private.write_text('private label')
    source = tmp_path / 'tool.py'
    source.write_text('import numpy as np\nfrom pathlib import Path\n'
        f'def run(inputs):\n    assert not Path({str(private)!r}).exists()\n'
        '    return {"pose": np.asarray(inputs) + 1}\n')
    runner = OfflineRunner(resolve_method({}))
    result = runner.tool(source, {'inputs': encode(np.eye(3))})
    assert result['status'] == 'ok', result
    np.testing.assert_array_equal(decode(result['output'])['pose'], np.eye(3) + 1)


def test_offline_timeout_error_and_cancellation(tmp_path):
    source = tmp_path / 'tool.py'
    source.write_text('def run(inputs):\n    while True: pass\n')
    runner = OfflineRunner(resolve_method({'offline_timeout_seconds': 1}))
    assert runner.tool(source, {'inputs': encode(1)})['status'] == 'timeout'
    source.write_text('def run(inputs): raise ValueError("broken")\n')
    # Exception reporting is separate from the deliberate one-second timeout;
    # loaded hosts may spend that second importing the worker dependencies.
    result = OfflineRunner(resolve_method({})).tool(source, {'inputs': encode(1)})
    assert result['status'] == 'error' and 'broken' in result['error']
    cancelled = threading.Event(); cancelled.set()
    with pytest.raises(InterruptedError):
        OfflineRunner(resolve_method({}), cancelled=cancelled).tool(source, {'inputs': encode(1)})




@pytest.mark.parametrize('metric,expected', [(None,'pass'),(1.,'pass'),('text','unknown'),(float('nan'),'unknown')])
def test_real_worker_nullable_numeric_metrics_and_invalid_values(tmp_path,metric,expected):
    source=tmp_path/'critic.py'
    literal='float("nan")' if isinstance(metric,float) and np.isnan(metric) else repr(metric)
    source.write_text('def assess(inputs, output, context):\n    return {"status":"pass","probability_success":None,"metrics":{"error":'+literal+'}}\n')
    result=OfflineRunner(resolve_method({})).assess(source,{'inputs':encode(1)},encode(2))
    assert result['status']==expected


def test_real_worker_custom_aggregate_and_task_probability_abstention(tmp_path):
    critic=tmp_path/'critic.py'
    critic.write_text('def aggregate(rows, context): return min(r["probability_success"] for r in rows)\n')
    runner=OfflineRunner(resolve_method({}))
    assert runner.aggregate(critic,[{'status':'pass','probability_success':.9},{'status':'pass','probability_success':.2}],{})==.2
    assert runner.aggregate(critic,[{'status':'unknown','probability_success':None}],{}) is None
