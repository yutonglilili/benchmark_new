"""Opt-in, append-only timing of actual CAP-X code execution (no policy changes)."""
import hashlib
import json
import os
from pathlib import Path
import time
import uuid


class ExecutionTiming:
    def __init__(self, trial, root=None):
        configured_root = root or os.environ.get('CAPX_CODE_TIMING_ROOT')
        if not configured_root:
            raise ValueError('CAPX_CODE_TIMING_ROOT or an explicit timing root is required')
        self.root = Path(configured_root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.attempt = uuid.uuid4().hex
        self.record('trial_start', trial=trial)

    def record(self, event, **values):
        with (self.root / 'execution.jsonl').open('a') as stream:
            stream.write(json.dumps(dict(event=event, time=time.time(),
                                         attempt=self.attempt, **values)) + '\n')

    def step(self, env, code, index, generation):
        target = self.root / f'{self.attempt}_block_{index:02d}.py'
        target.write_text(code)
        self.record('code_start', index=index, generation=generation,
                    path=str(target), sha256=hashlib.sha256(code.encode()).hexdigest())
        began = time.perf_counter()
        outcome = {}
        try:
            result = env.step(code)
            outcome = dict(reward=float(result[1]), terminated=bool(result[2]),
                           truncated=bool(result[3]), sandbox_rc=result[4].get('sandbox_rc'),
                           task_completed=bool(result[4].get('task_completed', False)))
            return result
        except BaseException as exc:
            outcome = dict(exception=type(exc).__name__, error=str(exc))
            raise
        finally:
            self.record('code_end', index=index, generation=generation,
                        duration_s=time.perf_counter()-began, **outcome)

    def generation(self, kind, generation, fn):
        """Run one complete agent code-delivery phase and record its duration."""
        began = time.perf_counter()
        started_at = time.time()
        self.record('generation_start', kind=kind, generation=generation,
                    started_at=started_at)
        outcome = {'kind': kind, 'generation': generation}
        try:
            result = fn()
            outcome['status'] = 'delivered'
            return result
        except BaseException as exc:
            outcome.update(status='error', exception=type(exc).__name__, error=str(exc))
            raise
        finally:
            self.record('generation_end', duration_s=time.perf_counter() - began,
                        ended_at=time.time(), **outcome)

    def trial_end(self, duration_s, status, **values):
        self.record('trial_end', duration_s=float(duration_s), status=status, **values)
        events = []
        path = self.root / 'execution.jsonl'
        try:
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            (self.root / 'timing_summary.json').write_text(json.dumps({
                'schema': 'capx_timing_v1',
                'attempt': self.attempt,
                'trial': values.get('trial'),
                'status': status,
                'trial_duration_s': float(duration_s),
                'generations': [e for e in events if e.get('event') == 'generation_end'],
                'code_deliveries': [e for e in events if e.get('event') == 'code_delivered'],
                'executions': [e for e in events if e.get('event') == 'code_end'],
            }, indent=2) + '\n')
        except (OSError, ValueError):
            pass
