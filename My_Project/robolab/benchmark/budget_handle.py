"""Durable logical-stage budget shared by business calls and local repairs.

The public executor calls start after admission and finish after the complete
process tree stops. A reserved/running job is queried or reattached on resume,
never redispatched. No stage or repair may reset this handle's remaining time.
"""
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import time

from .model_policy import _json


class BudgetHandle:
    def __init__(self, path, *, budget_id, seconds=3000, clock=time.time):
        if type(seconds) not in (int, float) or not 0 < seconds <= 3000:
            raise ValueError('logical-stage budget must be in (0,3000]')
        self.path, self.clock = Path(path), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.expected = {'budget_id': budget_id, 'limit_seconds': seconds}
        with self._locked():
            if self.path.exists():
                self._read()
            else:
                _json(self.path, self.expected | {'used_seconds': 0., 'jobs': {}})

    @contextmanager
    def _locked(self):
        with self.path.with_suffix(self.path.suffix+'.lock').open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def _read(self):
        state = json.loads(self.path.read_text())
        if any(state[k] != value for k, value in self.expected.items()):
            raise ValueError('BudgetHandle identity or limit changed on resume')
        return state

    def _snapshot(self, state):
        running = [j for j in state['jobs'].values() if j['status'] == 'running']
        job = running[0] if running else None
        live = self._elapsed(job, self.clock()) if job else 0.
        remaining = max(0., state['limit_seconds']-state['used_seconds']-live)
        waiting = bool(job and job.get('waiting'))
        return state | {'remaining_seconds': remaining, 'admission_waiting': waiting,
                        'effective_deadline_at': None if waiting or job is None else self.clock()+remaining}

    @staticmethod
    def _elapsed(job, now):
        excluded = job.get('excluded_seconds', 0.)
        if job.get('waiting'):
            excluded += max(0., now-job['wait_started_at'])
        return max(0., now-job['started_at']-excluded)

    def admission(self, job_id, request_id, *, waiting, occurred_at=None):
        """Exclude only executor-observed permit waits, including aborted queues.

        A set of request IDs makes duplicate messages harmless and overlapping
        waits count once. The original stage limit never changes.
        """
        with self._locked():
            state = self._read()
            job = state['jobs'][job_id]
            if job['status'] != 'running':
                raise ValueError('admission event requires a live budget job')
            at = self.clock() if occurred_at is None else occurred_at
            if not job['started_at'] <= at <= self.clock():
                raise ValueError('invalid admission timestamp')
            pending = set(job.get('waiting', []))
            if waiting:
                if not pending and self._snapshot(state)['remaining_seconds'] <= 0:
                    return self._snapshot(state)
                if request_id in job.get('admitted_requests', []) or request_id in pending:
                    return self._snapshot(state)
                if not pending:
                    job['wait_started_at'] = at
                pending.add(request_id)
            elif request_id in pending:
                pending.remove(request_id)
                if not pending:
                    job['excluded_seconds'] = job.get('excluded_seconds', 0.)+at-job.pop('wait_started_at')
                job.setdefault('admitted_requests', []).append(request_id)
            job['waiting'] = sorted(pending)
            snapshot = self._snapshot(state)
            if not pending:
                job['deadline_at'] = snapshot['effective_deadline_at']
            _json(self.path, state)
            return self._snapshot(state)

    def snapshot(self):
        with self._locked():
            return self._snapshot(self._read())

    def reserve(self, job_id, *, input_hash, purpose):
        if purpose not in ('business', 'repair', 'infrastructure_recovery'):
            raise ValueError('invalid budget job purpose')
        with self._locked():
            state = self._read()
            if job_id in state['jobs']:
                job = state['jobs'][job_id]
                if job['input_hash'] != input_hash or job['purpose'] != purpose:
                    raise ValueError('job input changed on resume')
                return {'dispatch_new': False, 'job': job}
            if any(j['status'] != 'finished' for j in state['jobs'].values()):
                raise ValueError('settle the existing writer and its children before another job')
            if self._snapshot(state)['remaining_seconds'] <= 0:
                return {'dispatch_new': False, 'job': None}
            if purpose == 'business' and any(j['purpose'] == 'business' for j in state['jobs'].values()):
                raise ValueError('a logical stage has one business call; missing content uses local repair')
            job = {'input_hash': input_hash, 'purpose': purpose, 'status': 'reserved'}
            state['jobs'][job_id] = job
            _json(self.path, state)
            return {'dispatch_new': True, 'job': job}

    def start(self, job_id):
        """Idempotent admission: original deadline survives repeated start."""
        with self._locked():
            state = self._read()
            job = state['jobs'][job_id]
            if job['status'] == 'reserved':
                remaining = self._snapshot(state)['remaining_seconds']
                if remaining <= 0:
                    raise TimeoutError('logical-stage budget exhausted')
                now = self.clock()
                job.update(status='running', started_at=now, deadline_at=now+remaining)
                _json(self.path, state)
            return dict(job)

    def finish(self, job_id, *, stopped_at, process_tree_stopped):
        if not process_tree_stopped:
            raise ValueError('writer and all children must be isolated before publishing results')
        with self._locked():
            state = self._read()
            job = state['jobs'][job_id]
            if job['status'] == 'finished':
                if job['stopped_at'] != stopped_at:
                    raise ValueError('completed job stop timestamp changed')
                return dict(job)
            if job['status'] != 'running' or not job['started_at'] <= stopped_at <= self.clock():
                raise ValueError('invalid original executor stop timestamp')
            state['used_seconds'] += self._elapsed(job, stopped_at)
            job.update(status='finished', stopped_at=stopped_at)
            _json(self.path, state)
            return dict(job)

    def request_policy(self, job_id, scope=None):
        from .model_policy import model_request_policy
        with self._locked():
            state = self._read()
            job = state['jobs'][job_id]
            if job['status'] != 'running':
                raise ValueError('only an admitted running job may use this budget')
            return model_request_policy({'time_budget': {'stage_seconds': state['limit_seconds']}}, scope) | {
                'budget_id': state['budget_id'], 'budget_job_id': job_id,
                'budget_path': str(self.path.resolve()), 'deadline_at': self._snapshot(state)['effective_deadline_at']}
