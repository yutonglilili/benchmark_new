import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from policies.ours.tool_pool import agent
from policies.ours.tool_pool.program_diagnostics import (
    method_call_diagnostics, policy_exception, sampled_policy_failures,
)


class ProgramDiagnostics(unittest.TestCase):
    def test_missing_receiver_is_advisory_and_staticmethod_clears_it(self):
        code = 'class Policy(object):\n def run(self, fingers):\n  return self.local_class(fingers)\n def local_class(fingers):\n  return len(fingers)\n'
        findings = method_call_diagnostics(code)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]['method'], 'local_class')
        self.assertEqual(findings[0]['supplied_positional'], 2)
        self.assertEqual(findings[0]['declared_positional'], 1)
        self.assertEqual(method_call_diagnostics(code.replace(' def local_class', ' @staticmethod\n def local_class')), [])
        self.assertEqual(method_call_diagnostics(code.replace('def local_class(fingers)', 'def local_class(self, fingers)')), [])

    def test_unknown_dynamic_bindings_are_not_inferred(self):
        for source in (
            'class P(Base):\n def f(self): return self.g(1)\n def g(x): pass',
            'class P:\n def f(self): return self.g(1)\n def g(*args): pass',
            'class P:\n def f(self, xs): return self.g(*xs)\n def g(x): pass',
            'class P:\n def f(self): return self.g(1)\n @custom\n def g(x): pass',
            'class P:\n def f(self):\n  def inner(self): return self.g(1)\n def g(x): pass',
        ):
            self.assertEqual(method_call_diagnostics(source), [])

    def test_exception_projection_excludes_stdout_and_bounds_message(self):
        self.assertIsNone(policy_exception('TypeError: a policy log, not a traceback'))
        value = policy_exception('secret stdout\nTraceback (most recent call last):\n File "policy.py", line 12\nTypeError: '+('x'*1000)+'\nReward: 0')
        self.assertEqual(value, dict(exception_type='TypeError', message='x'*512))

    def test_legacy_failures_use_verified_receipts_only_and_respect_scope(self):
        class Trace(dict):
            def read(self, name):
                self.read_names.append(name)
                return json.dumps({'trial': {'execution_success': False, 'sandbox_rc': 1}})
        trace = Trace(files={'/bound/native-response.json': 'hash'})
        trace.read_names = []
        rows = [dict(execution_id=eid, program_id='p', seed=1) for eid in ('allowed', 'other')]
        with patch('policies.ours.tool_pool.execution.load_trace', return_value=trace) as load:
            result = sampled_policy_failures([{'rows': rows}, {'rows': rows}], {'allowed'})
        self.assertEqual(load.call_count, 1)
        self.assertEqual(trace.read_names, ['/bound/native-response.json'])
        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]['exception'])
        self.assertEqual(result[0]['exception_detail'], 'not_recorded_in_legacy_trace')

    def test_unbound_or_corrupt_receipt_is_not_silently_accepted(self):
        class Trace(dict):
            def read(self, name):
                raise RuntimeError('trace digest changed')
        with patch('policies.ours.tool_pool.execution.load_trace', return_value=Trace(files={'/bound/native-response.json': 'hash'})):
            with self.assertRaisesRegex(RuntimeError, 'digest changed'):
                sampled_policy_failures([{'rows': [dict(execution_id='e', program_id='p', seed=1)]}], {'e'})

    def test_runtime_migration_requires_exact_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'runtime_compatibility.json').write_text(json.dumps({'migrations': [
                {'from': 'old', 'to': 'new', 'scope': 'additive_public_policy_diagnostics'}]}))
            with patch.object(agent, '__file__', str(root/'agent.py')), patch.object(agent, 'stage_runtime_revision', return_value='new'):
                self.assertTrue(agent.stage_runtime_compatible('new'))
                self.assertTrue(agent.stage_runtime_compatible('old'))
                self.assertFalse(agent.stage_runtime_compatible('unreviewed'))
            with patch.object(agent, '__file__', str(root/'agent.py')), patch.object(agent, 'stage_runtime_revision', return_value='unrelated-edit'):
                self.assertFalse(agent.stage_runtime_compatible('old'))


if __name__ == '__main__':
    unittest.main()
