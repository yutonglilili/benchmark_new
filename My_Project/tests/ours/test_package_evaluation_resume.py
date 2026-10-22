"""Resuming a measurement must not revise the history of a later model turn."""
from copy import deepcopy

import pytest

from policies.ours.artifacts import write_json
from policies.ours.config import resolve_method
from policies.ours.inner.package import PackageEvaluator
from policies.ours.inner.selection import select
from policies.ours.registry import tool_view
from policies.ours.runtime import encode
from policies.ours.scheduler import Budget, Journal
from tests.ours.helpers import FastRunner
from tests.ours.test_branch_invariants import bundles, dataset


class OneBaselineTimeout(FastRunner):
    def __init__(self, baseline):
        super().__init__(resolve_method({}))
        self.baseline = baseline
        self.calls = 0
        self.timed_out = False

    def tool(self, source, case):
        self.calls += 1
        if str(source) == self.baseline and not self.timed_out:
            self.timed_out = True
            return {'status': 'timeout'}
        return super().tool(source, case)


def test_completed_replay_and_native_fields_keep_the_next_model_identity(tmp_path):
    _, base, candidate = bundles(tmp_path)
    data = dataset(tool_view(base, 't', 't001'))
    runner = OneBaselineTimeout(base['files']['tools/t001.py'])
    evaluator = PackageEvaluator(runner, base, 't', 't001')
    output = tmp_path / 'report.json'
    report = evaluator.evaluate(candidate, data, [], output)
    assert not report['rows'][0]['baseline_reproducible']
    report.update(live_status='complete', live_comparison={
        'status': 'measured', 'scores': {'candidate': [1, 1., 4]},
        'target_execution': {'candidate_called_seeds': [1]}})
    write_json(output, report)
    original_bytes, calls = output.read_bytes(), runner.calls
    first_context = select({'candidate': report})
    assert first_context['selected'] is None
    budget = Budget(tmp_path / 'budget.json', {'actor': 3})
    journal = Journal(tmp_path / 'journal')

    def interrupted():
        raise InterruptedError('maintenance during model turn')

    with pytest.raises(InterruptedError):
        journal.model('actor_002', first_context, interrupted, budget, 'actor', 't001')
    resumed = evaluator.evaluate(candidate, data, [], output)
    assert runner.calls == calls
    assert resumed == report and output.read_bytes() == original_bytes
    state = journal.model('actor_002', select({'candidate': resumed}),
                          lambda: pytest.fail('consumed model slot was retried'),
                          budget, 'actor', 't001')
    assert state['status'] == 'interrupted' and budget.remaining('actor', 't001') == 2


@pytest.mark.parametrize('change', ['data', 'checks', 'candidate', 'anchor'])
def test_committed_report_rejects_different_evaluation_inputs(tmp_path, change):
    _, base, candidate = bundles(tmp_path)
    data = dataset(tool_view(base, 't', 't001'))
    runner = FastRunner(resolve_method({}))
    output = tmp_path / 'report.json'
    PackageEvaluator(runner, base, 't', 't001').evaluate(candidate, data, [], output)
    original_bytes = output.read_bytes()
    checks, anchor = [], 't001'
    if change == 'data':
        data = deepcopy(data)
        data['cases'][0]['inputs'] = encode({'x': 99})
    elif change == 'checks':
        checks = [{'name': 'different factual check'}]
    elif change == 'candidate':
        source = tmp_path / 'different.py'
        source.write_text('def run(inputs): return inputs["x"] + 99\n')
        candidate = candidate | {'files': candidate['files'] | {'tools/t001.py': str(source)}}
    else:
        anchor = 't002'
    with pytest.raises(ValueError, match='package evaluation inputs changed'):
        PackageEvaluator(runner, base, 't', anchor).evaluate(candidate, data, checks, output)
    assert output.read_bytes() == original_bytes
