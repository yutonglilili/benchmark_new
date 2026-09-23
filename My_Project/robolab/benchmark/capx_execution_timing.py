"""Opt-in, append-only timing of actual CAP-X code execution (no policy changes)."""
import hashlib
import json
import os
from pathlib import Path
import time
import uuid


class ExecutionTiming:
    def __init__(self, trial):
        self.root = Path(os.environ['CAPX_CODE_TIMING_ROOT'])
        self.root.mkdir(parents=True, exist_ok=True)
        self.attempt = uuid.uuid4().hex
        self.record('attempt_start', trial=trial)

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
