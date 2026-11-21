"""Permit waits never consume shared inference/tool or local-repair balance."""
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from uuid import uuid4

from robolab.benchmark.budget_handle import BudgetHandle
from robolab.benchmark.process_job import ProcessJobs
from robolab.benchmark.stage_clock import StageClock


class StageClockTests(unittest.TestCase):
    def setUp(self):
        self.root = Path('/data-training/lyt/outputs/ours_evo_core_public_job_checks')/uuid4().hex
        self.root.mkdir(parents=True)

    def test_overlap_duplicate_resume_and_repair_preserve_original_limit(self):
        now = [100.]
        budget = BudgetHandle(self.root/'budget.json', budget_id='s', seconds=20, clock=lambda: now[0])
        budget.reserve('business', input_hash='h', purpose='business')
        budget.start('business')
        now[0] = 105.
        budget.admission('business', 'r1', waiting=True)
        now[0] = 500.
        budget.admission('business', 'r1', waiting=True)
        budget.admission('business', 'r2', waiting=True)
        self.assertEqual(budget.snapshot()['remaining_seconds'], 15.)
        budget.admission('business', 'r1', waiting=False)
        self.assertTrue(budget.snapshot()['admission_waiting'])
        now[0] = 600.
        budget.admission('business', 'r2', waiting=False)
        self.assertEqual(budget.request_policy('business')['deadline_at'], 615.)
        budget.admission('business', 'r1', waiting=True)  # duplicate completed request
        self.assertFalse(budget.snapshot()['admission_waiting'])
        now[0] = 610.
        budget.finish('business', stopped_at=610., process_tree_stopped=True)
        budget.reserve('repair', input_hash='repair', purpose='repair')
        self.assertEqual(budget.start('repair')['deadline_at'], 615.)
        self.assertEqual(budget.snapshot()['remaining_seconds'], 5.)

    def test_cancel_while_waiting_settles_wait_without_new_budget(self):
        now = [10.]
        budget = BudgetHandle(self.root/'budget.json', budget_id='s', seconds=20, clock=lambda: now[0])
        budget.reserve('b', input_hash='h', purpose='business')
        budget.start('b')
        now[0] = 12.
        budget.admission('b', 'r', waiting=True)
        now[0] = 1000.
        budget.finish('b', stopped_at=1000., process_tree_stopped=True)
        self.assertEqual(budget.snapshot()['remaining_seconds'], 18.)

    def test_backend_clock_without_external_handle_excludes_only_queue(self):
        now = [10.]
        clock = StageClock({'deadline_at': 30.}, clock=lambda: now[0])
        clock.admission('r', waiting=True)
        now[0] = 100.
        self.assertEqual(clock.deadline, float('inf'))
        self.assertEqual(clock.remaining(), 20.)
        clock.admission('r', waiting=False)
        self.assertEqual(clock.deadline, 120.)
        now[0] = 105.
        self.assertEqual(clock.remaining(), 15.)

    def test_queue_cannot_revive_an_already_exhausted_stage(self):
        now = [10.]
        clock = StageClock({'deadline_at': 11.}, clock=lambda: now[0])
        now[0] = 12.
        clock.admission('late', waiting=True)
        self.assertLessEqual(clock.deadline, now[0])
        budget = BudgetHandle(self.root/'budget.json', budget_id='s', seconds=1, clock=lambda: now[0])
        budget.reserve('b', input_hash='h', purpose='business'); budget.start('b')
        now[0] = 14.
        budget.admission('b', 'late', waiting=True)
        self.assertFalse(budget.snapshot()['admission_waiting'])
        self.assertEqual(budget.snapshot()['remaining_seconds'], 0.)

    def test_supervisor_uses_updated_clock_across_real_worker(self):
        path = self.root/'budget.json'
        code = ('import time\nfrom robolab.benchmark.budget_handle import BudgetHandle\n'
                f'b=BudgetHandle({str(path)!r},budget_id="s",seconds=.5)\n'
                'b.admission("business","r",waiting=True)\n'
                'time.sleep(.65)\n'
                'b.admission("business","r",waiting=False)\n'
                'time.sleep(.05)\n')
        jobs = ProcessJobs(self.root/'jobs')
        jobs.submit('business', {'argv': [sys.executable, '-B', '-c', code], 'cwd': str(Path.cwd()),
            'budget_path': str(path), 'budget_id': 's', 'seconds': .5, 'inherit_environment': False})
        result = jobs.wait('business', observe_seconds=10)
        self.assertEqual(result['state'], 'terminal', result)
        self.assertEqual(result['result']['process_stop_cause'], 'returned')
        self.assertGreater(result['result']['remaining_seconds'], .1)
        (self.root/'assertions.json').write_text(json.dumps(result))

    def test_driver_pauses_its_own_timer_before_blocking_on_permit(self):
        module = (Path.cwd()/'robolab/benchmark/harness_stage_clock.mjs').as_uri()
        script = f'''import {{ createStageClock }} from {json.dumps(module)};
let now = 100, current, stops = [];
const clock = createStageClock(120, reason => stops.push(reason), {{
  now: () => now, schedule: (fn, ms) => (current = {{fn, ms}}), clear: () => {{current = null;}}
}});
clock.observe({{type:'model_wait_start', request_id:'a', time:105}});
if (current !== null) throw Error('queue retains wall timer');
now = 1000;
if (clock.remaining() !== 15) throw Error('queue spent budget');
clock.observe({{type:'model_admitted', request_id:'a', time:1000}});
if (clock.deadline() !== 1015 || current.ms !== 15000) throw Error('new budget granted');
current.fn();
if (stops.join() !== 'stage_time_exhausted') throw Error('deadline missing');
clock.close();
'''
        completed = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == '__main__': unittest.main()
