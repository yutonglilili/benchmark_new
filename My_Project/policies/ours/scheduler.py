"""Durable bounded scheduling. Reserving a model attempt precedes its execution."""
import time
from pathlib import Path
from robolab.benchmark.aspire_execution import write_json
from .registry import fingerprint
import json


class ModelStageTimeout(RuntimeError):
    """A model stage exceeded its budget and must be failed at its owner boundary."""
    def __init__(self, stage, details=None):
        self.stage = stage
        self.details = details or {}
        super().__init__(f'model stage timed out: {stage}')


class Budget:
    def __init__(self, path, limits):
        self.path, self.limits = Path(path), limits
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {'limits': limits, 'events': {}}
        if self.state['limits'] != limits:
            raise ValueError('budget limits changed on resume')

    def remaining(self, kind, tool_id=None):
        return self.limits[kind] - sum(e['kind'] == kind and e['tool_id'] == tool_id for e in self.state['events'].values())

    def reserve(self, stage, kind, tool_id=None):
        identity = {'kind': kind, 'tool_id': tool_id}
        if stage in self.state['events']:
            if any(self.state['events'][stage][k] != v for k, v in identity.items()):
                raise ValueError('budget event identity changed')
            return
        if self.remaining(kind, tool_id) <= 0:
            raise ValueError(f'{kind} budget exhausted for {tool_id}')
        self.state['events'][stage] = identity | {'reserved_at': time.time()}
        write_json(self.path, self.state)


class Journal:
    """Only model attempts use this journal; deterministic stages can be recomputed."""
    def __init__(self, root, *, cancelled=None):
        self.root = Path(root)
        self.cancelled = cancelled

    def model(self, stage, identity, action, budget, kind, tool_id=None):
        if self.cancelled is not None and self.cancelled.is_set():
            raise InterruptedError('Ours campaign cancelled before model stage')
        path = self.root / (stage + '.json')
        key = fingerprint(identity)
        if path.exists():
            state = json.loads(path.read_text())
            if state['identity'] != key:
                raise ValueError('stage inputs changed on resume: ' + stage)
            if state['status'] == 'running':
                # A stage left in ``running`` means its owner was stopped
                # before delivery. It is a failed stage attempt: never call
                # the same model stage again. The campaign catches this as a
                # stage timeout/interruption and advances its owning round.
                state.update(status='timeout', error='model attempt interrupted; consumed slot is not retried',
                             terminal_reason='stage_time_exhausted', usage_unknown=True)
                write_json(path, state)
                raise ModelStageTimeout(stage, {'reason': 'interrupted_previous_attempt',
                                                'error': state['error']})
            return state
        budget.reserve(stage, kind, tool_id)
        state = {'stage': stage, 'identity': key, 'status': 'running', 'started_at': time.time(),
                 'kind': kind, 'tool_id': tool_id}
        write_json(path, state)
        try:
            result = action()
            if isinstance(result, dict) and result.get('terminal_reason') in {'stage_time_exhausted', 'timeout'}:
                state.update(status='timeout', result=result,
                             error=result.get('result', 'model stage timeout'))
            else:
                state.update(status='complete', result=result)
        except InterruptedError:
            raise
        except Exception as exc:
            # The Harness reports caller cancellation as RuntimeError. It must
            # stop the task, rather than become a failed generation that causes
            # the next preparation slot to be reserved without a model call.
            if self.cancelled is not None and self.cancelled.is_set():
                raise InterruptedError('Ours campaign cancelled during model stage') from exc
            state.update(status='invalid', error=f'{type(exc).__name__}: {exc}')
        state.update(wall_seconds=time.time() - state['started_at'])
        write_json(path, state)
        return state


class ToolSession:
    def __init__(self, root, tool_id, scaffold, contexts, target):
        self.path = Path(root) / (tool_id + '.json')
        identity = {'tool_id': tool_id, 'scaffold_id': scaffold['version'], 'contexts': contexts,
                    'baseline_tool_version': scaffold['hashes'][f'tools/{tool_id}.py']}
        self.state = json.loads(self.path.read_text()) if self.path.exists() else identity | {
            'target': target, 'status': 'ready', 'submissions': [], 'unresolved_issues': []}
        if any(self.state[k] != v for k, v in identity.items()):
            raise ValueError('ToolSession scaffold or context changed')
        self.save()

    def save(self):
        write_json(self.path, self.state)


class InnerObligation:
    """Report actual work; a scheduled session is not a successful evolution."""
    def __init__(self, path, scaffold_id, minimum, required):
        self.path = Path(path)
        identity = {'scaffold_id': scaffold_id, 'minimum': minimum, 'required': required}
        self.state = json.loads(self.path.read_text()) if self.path.exists() else identity | {'status': 'pending'}
        if any(self.state[k] != v for k, v in identity.items()):
            raise ValueError('inner-loop obligation identity changed')

    def finish(self, sessions, blockers, *, eligible_targets=None, budget=None, development_success=None):
        attempts = sum(len(s.get('submissions', [])) for s in sessions.values())
        changed = sum(bool(s.get('evaluation_valid_candidate_count', s.get('valid_replay_candidate_count', 0)))
                      for s in sessions.values())
        replayed = sum(bool(s.get('replay_completed', s.get('offline_replay_reports'))) for s in sessions.values())
        ready = [t for t, s in sessions.items() if s.get('submissions') or s.get('status') != 'deferred']
        if self.state['required'] and ready and any(not sessions[t].get('submissions') for t in ready):
            raise ValueError('available tools cannot bypass an Actor evaluation attempt')
        minimum = min(self.state['minimum'], len(eligible_targets)) if eligible_targets else self.state['minimum']
        if self.state['required'] and len(ready) < minimum and not blockers:
            raise ValueError('missing required ToolSession without objective blockers')
        if self.state['required'] and eligible_targets and len(set(ready) & set(eligible_targets)) < minimum:
            raise ValueError('objective blockers cannot hide other available tool sessions')
        completed = sum(s.get('closure_status') == 'completed' and bool(s.get('offline_replay_reports')) for s in sessions.values())
        # A verified full-cohort candidate ends privileged evolution even when
        # an earlier tool handed an unresolved boundary back to the caller.
        # Keep that session's failure visible; it does not invalidate the later
        # completed evolution or require continuing after task success.
        full_success = bool(development_success) or any(s.get('development_complete') and s.get('closure_status') == 'completed'
                           and s.get('offline_replay_reports')
                           and s.get('evaluation_valid_candidate_count', s.get('valid_replay_candidate_count', 0))
                           for s in sessions.values())
        all_closed = all(sessions[t].get('closure_status') == 'completed' for t in ready)
        self.state.update(status=('completed' if completed >= minimum and (all_closed or full_success)
                                 else 'inner_incomplete' if attempts else 'blocked'),
            early_stop_after_development_success=bool(full_success and not all_closed),
            completed_sessions=completed, admitted_targets=list(sessions),
            actor_attempts=attempts, valid_changed_sessions=changed, replay_completed_sessions=replayed,
            valid_changed_submissions=sum(s.get('evaluation_valid_candidate_count', s.get('valid_replay_candidate_count', 0))
                                          for s in sessions.values()),
            eligible_targets=eligible_targets, budget_exhausted=(
                {t: budget.remaining('actor', t) == 0 for t in sessions} if budget else None),
            skip_evidence=blockers, results={t: s['status'] for t, s in sessions.items()})
        if development_success:
            self.state['development_success'] = development_success
        write_json(self.path, self.state)
        return self.state


def admit(targets, registry, limit, feedback=None, *, eligible=None, joint_scope=False):
    """Deterministic admission: evidence-validated targets, stable identities, upstream first."""
    feedback = feedback or {}
    unique = {t['tool_id']: t for t in reversed(targets)}
    def priority(t):
        history = feedback.get(t['tool_id'], {})
        return (bool(t.get('depends_on')), not history.get('unresolved', False),
                t.get('priority', 100), t['tool_id'])
    queue = sorted(unique.values(), key=priority)
    admitted, deferred = [], []
    eligible = None if eligible is None else set(eligible)
    for target in queue:
        tid = target['tool_id']
        if tid not in registry['tools']:
            deferred.append(target | {'reason': 'unregistered'})
        elif eligible is not None and tid not in eligible:
            deferred.append(target | {'reason': 'no usable training-side replay/privileged evidence in current scaffold'})
        elif target.get('depends_on') and not joint_scope:
            deferred.append(target | {'reason': 'unresolved upstream dependency; no sibling tool changes are merged'})
        elif len(admitted) >= limit:
            deferred.append(target | {'reason': 'tool budget'})
        else:
            admitted.append(target)
    return admitted, deferred
