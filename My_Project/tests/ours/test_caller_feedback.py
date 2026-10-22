import copy
import json

from policies.ours.caller_context import caller_context
from policies.ours.evidence import archive_view, report_view
from policies.ours.runtime import _policy_frames


def test_context_exposes_actual_loop_and_bounds_without_execution():
    source = '''from runtime import call_tool
BAND_MIN = .33
BAND_MAX = .39
def orient(x):
    return call_tool('t001', x)
initial = orient(0)
for step in range(9):
    target = min(BAND_MAX, max(BAND_MIN, step))
    quaternion = orient(target)
'''
    view = caller_context(source, 't001')
    assert view['consumer_site_count'] == 2
    assert view['consumer_sites'][0]['enclosing_loops'] == []
    assert view['consumer_sites'][1]['enclosing_loops'][0]['line'] == 7
    assert view['caller_literals']['BAND_MAX']['value'] == .39
    assert view['source_lines'] <= 96


def test_caller_frames_include_public_lines_without_locals_or_host_frames():
    namespace = {'capture': _policy_frames}
    exec(compile('secret = "PRIVATE_SECRET"\ndef helper():\n    return capture()\nresult = helper()\n',
                 'policy.py', 'exec'), namespace)
    assert namespace['result'] == [{'function': 'helper', 'line': 3},
                                   {'function': '<module>', 'line': 4}]
    assert 'PRIVATE_SECRET' not in json.dumps(namespace['result'])


def test_compact_feedback_keeps_full_metrics_and_prioritizes_regressions():
    rows = [{'id': str(i), 'group': str(i % 4), 'baseline': {'status': 'pass'},
             'candidate': {'status': 'fail' if i >= 36 else 'pass'},
             'inputs': {'large': 'payload'}, 'metric_deltas': {}} for i in range(40)]
    report = {'identity': {'critic': 'frozen'}, 'rows': rows, 'ece': .2, 'cre': .1}
    original = copy.deepcopy(report)
    view = report_view(report, max_rows=12, full_report='inputs/full.json')
    assert len(view['rows']) == 12 and view['row_count'] == 40
    assert view['row_view_truncated'] and view['full_report'] == 'inputs/full.json'
    assert view['ece'] == .2 and view['cre'] == .1
    assert view['assessment_status_regressions'] == 4
    assert {str(i) for i in range(36, 40)} <= {r['id'] for r in view['rows']}
    assert {r['group'] for r in view['rows']} == {'0', '1', '2', '3'}
    assert report == original and all('inputs' not in r for r in view['rows'])
    archive = {'executions': [{'case_ids': [r['id'] for r in rows]}], 'cases': rows}
    projected = archive_view(archive, max_cases=12)
    assert projected['case_count'] == 40 and projected['case_view_truncated']
    assert len(projected['executions'][0]['case_ids']) == 40


def test_rejected_critic_repair_receives_exact_code_and_training_checks(tmp_path):
    import numpy as np
    from policies.ours.artifacts import read_json
    from policies.ours.config import resolve_method
    from policies.ours.critic import CriticManager
    from policies.ours.registry import tool_view
    from policies.ours.runtime import encode
    from policies.ours.scheduler import Budget, Journal
    from .helpers import FastRunner
    from .test_branch_invariants import bundles, dataset
    from .test_required_inner import norm_spec

    _, base, _ = bundles(tmp_path)
    tool = tool_view(base, 't', 't001')
    data = dataset(tool)
    for case in data['cases']:
        case['output'] = encode(np.array([0., 0., 0., 1.]))
    workspace = tmp_path / 'critic_workspace'
    for folder in ('inputs', 'outputs'):
        (workspace / folder).mkdir(parents=True)
    def publish(root, name, value, *, text=False):
        (root / 'inputs' / name).write_text(value if text else json.dumps(value))
        return 'inputs/' + name
    class Agent:
        calls = 0
        def run(self, stage, template, facts):
            self.calls += 1
            if self.calls == 2:
                rejected = read_json(workspace / facts['rejected_generation'])
                assert rejected['evaluation_spec']['checks'][0]['path'] == [0]
                assert not rejected['checks']['usable'] and rejected['checks']['errors']
                assert 'np.linalg.norm(output)' in (workspace / facts['rejected_critic']).read_text()
                archive = read_json(workspace / facts['training_archive'])
                assert {e['seed'] for e in archive['executions']} <= {1, 3}
            output = workspace / facts['output']
            (output / 'critic.py').write_text('import numpy as np\ndef assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"norm_error":abs(float(np.linalg.norm(output))-1)}}\n')
            spec = norm_spec()
            spec['checks'][0]['path'] = [0] if self.calls == 1 else []
            (output / 'evaluation_spec.json').write_text(json.dumps(spec))
            return {}
    settings = resolve_method({})
    budget = Budget(tmp_path / 'budget.json', {'critic': 3})
    agent = Agent()
    manager = CriticManager(tmp_path / 'critics', settings, FastRunner(settings),
                            [1, 2, 3, 4], publish, workspace, agent, Journal(tmp_path / 'journal'))
    rejected = manager.prepare('first', tool, data, budget)
    assert rejected['generation_error'] and not rejected['generation_diagnostics']['checks']['usable']
    repaired = manager.prepare('repair', tool, data, budget, revise=True)
    assert repaired['generation_diagnostics']['checks']['usable']
    assert budget.remaining('critic', 't001') == 1 and agent.calls == 2
