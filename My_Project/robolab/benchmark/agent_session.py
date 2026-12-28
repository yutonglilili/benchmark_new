"""Durable stage turns over the selected Benchmark model runtime."""
import json
import os
import time
from pathlib import Path
import uuid
from robolab.benchmark.model_policy import model_request_policy, delivery_baselines, _json
from robolab.benchmark.model_runtime import run_model_agent
from robolab.benchmark.model_runtime import agent_system_instructions


class AgentSession:
    def __init__(self, model: dict, root: Path, workspace: Path, *, role: str = 'actor'):
        self.model, self.root, self.workspace = model, root, workspace
        self.role = role
        self.path = root / 'session.json'
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {
            'session_id': str(uuid.uuid4()), 'turns': 0, 'stages': {}}

    def request_policy(self, scope: dict) -> dict:
        """Methods declare file scope; the shared model configuration owns budgets."""
        return model_request_policy(self.model, scope)

    def _resume_truncated_turn(self, stage, payload):
        """Continue one truncated provider response within the original stage budget."""
        row = self.state['stages'][stage]
        if (self.role not in ('fix', 'evo', 'transfer') or self.model.get('provider') != 'codex_cli'
                or row.get('truncated_turn') or payload.get('terminal_reason') != 'cli_error'
                or 'Incomplete response returned, reason: max_output_tokens' not in str(payload.get('result'))
                or not row.get('time_budget')):
            return False
        remaining = payload.get('time_budget', {}).get('remaining_seconds', 0)
        if not remaining or remaining <= 0:
            return False
        row.update(status='interrupted', remaining_seconds=remaining, truncated_turn=row['turn'])
        _json(self.path, self.state)
        return True

    def run(self, stage: str, prompt: str, *, cancel_event=None,
            workspace_instructions: str | None = None, request_policy: dict | None = None,
            prepare_inputs=None) -> dict:
        if request_policy is None:
            request_policy = self.request_policy({})
        # A timeout closes this stage.  The caller owns retry policy (inner
        # round or outer round); resuming the same stage here used to create
        # unbounded runs and silently changed the experiment budget.
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError('Campaign cancelled')
            previous = self.state['stages'].get(stage)
            prior_result = (json.loads(Path(previous['response']).read_text())
                if previous and previous.get('status') != 'interrupted'
                and Path(previous['response']).is_file() else None)
            if prior_result:
                # Only on controller resume, reopen a settled provider outage.
                # Keep the original responses and charge all previous model time.
                if (self.role in ('fix', 'evo') and previous.get('status') == 'failed'
                        and prior_result.get('terminal_reason') == 'cli_error'
                        and prior_result.get('cleanup_confirmed') and previous.get('time_budget')
                        and any(msg in str(prior_result.get('result')) for msg in (
                            '402 Payment Required: Insufficient Balance', '429 Too Many Requests',
                            'Connection failed: error sending request'))):
                    remaining = prior_result.get('time_budget', {}).get('remaining_seconds')
                    if remaining and remaining > 0:
                        previous.update(status='interrupted', remaining_seconds=remaining,
                                        suspended_at=prior_result['stage_execution_finished_at'])
                        _json(self.path, self.state)
                        continue
                if self._resume_truncated_turn(stage, prior_result):
                    continue
                if prior_result.get('terminal_reason') == 'completed' and not prior_result.get('is_error'):
                    previous['status'] = 'complete'
                elif prior_result.get('terminal_reason') in {'stage_time_exhausted', 'timeout'}:
                    previous['status'] = 'timeout'
                else:
                    # Every completed attempt, including an adapter/model
                    # failure, is terminal for this stage.  The owning inner
                    # or outer round decides whether to continue with a new
                    # stage; the same stage is never retried here.
                    previous['status'] = previous.get('status', 'failed')
                _json(self.path, self.state)
                return prior_result
            if previous and previous.get('status') == 'running':
                # A killed controller can leave the durable stage record at
                # ``running`` after the nested Codex call has already written
                # its terminal response.  Treat that case as an interrupted
                # stage so resume can continue with the recorded budget.  The
                # nested response is required to be terminal; without it we
                # still refuse a duplicate writer, preserving the old safety
                # rule and all of its evidence.
                nested = sorted(self.root.glob('turn_*/codex_call_*/response.json'),
                    key=lambda p: p.stat().st_mtime if p.exists() else 0)
                settled = None
                for candidate in reversed(nested):
                    try:
                        value = json.loads(candidate.read_text())
                    except (OSError, ValueError):
                        continue
                    if value.get('terminal_reason') or value.get('is_error') or value.get('result'):
                        settled = value
                        break
                if settled is None:
                    raise RuntimeError(f'{stage}: original model job has no settled response; '
                        'preserve its files and budget and resolve the original writer before continuing')
                previous['status'] = 'interrupted'
                finished = float(settled.get('stage_execution_finished_at', time.time()))
                previous['suspended_at'] = finished
                if previous.get('deadline_at') is not None:
                    previous['remaining_seconds'] = max(0., float(previous['deadline_at']) - finished)
                _json(self.path, self.state)
                continue

            policy = dict(request_policy)
            used = previous.get('used_requests', 0) if previous else 0
            if previous:
                events = Path(previous['response']).with_suffix('.events.jsonl')
                if events.is_file():
                    for line in events.read_text().splitlines():
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            # A process interruption may leave its final log line partial.
                            continue
                        if event.get('type') == 'agent_request_start':
                            used = max(used, event['used'])
            policy['used'] = used
            baselines = previous.get('required_file_baselines') if previous else None
            if baselines is None:
                baselines = delivery_baselines(self.workspace, policy.get('required_updates', []))
            policy['required_file_baselines'] = baselines

            turn_prompt = prompt
            if previous and previous.get('truncated_turn') == previous.get('turn') and previous.get('truncated_turn'):
                turn_prompt += ('\nThe provider truncated your previous response. Continue this same stage '
                                'from saved work within the remaining time. Use shorter outputs.')
            transition = None
            migration_path = self.root / 'harness/tool-migration.json'
            if migration_path.exists():
                migration = json.loads(migration_path.read_text())
                if (migration.get('session_id') == self.state['session_id']
                        and migration.get('after_turn') == self.state['turns']
                        and previous and previous.get('status') == 'interrupted'):
                    transition = {'from_backend': migration['from_backend'],
                                  'to_backend': migration['to_backend'], 'record': str(migration_path)}
                    turn_prompt += ('\n\nController tool transition: the workspace now uses native Harness '
                        'read/read_image/write/edit/glob/grep/bash/job_output/job_list/job_kill. '
                        'Previous read_file/write_file/edit_file/copy_file/move_file/glob_files/grep_files '
                        'names in this conversation are historical and are no longer callable. '
                        'Use the currently advertised tools. Preserve saved work and completed research; '
                        'continue this stage with its saved remaining budget. No new time or attempt is granted. '
                        'Workspace, published evidence and evaluation access restrictions still apply.')
            if policy.get('time_budget'):
                budget = policy['time_budget']
                # An executor-owned BudgetHandle supplies the original job
                # deadline, including local repair's shared remaining balance.
                deadline = policy.get('deadline_at')
                if deadline is None and previous:
                    deadline = previous.get('deadline_at')
                budget_changed = bool(previous and previous.get('time_budget') != budget)
                if budget_changed:
                    raise ValueError('stage budget changed on resume; preserve records and use a new experiment')
                if deadline is None:
                    deadline = time.time() + budget['stage_seconds']
                elif (previous and 'budget_id' not in policy
                      and previous.get('status') == 'interrupted' and 'remaining_seconds' in previous):
                    # Administrative downtime and task-slot queues do not use
                    # the remaining inference/tool budget. Never grant a fresh
                    # full budget to an interrupted stage.
                    remaining = max(0., min(float(previous['remaining_seconds']), sum(budget.values())))
                    deadline = time.time() + remaining
                if time.time() >= deadline:
                    payload = {'terminal_reason': 'stage_time_exhausted',
                               'result': f'{stage}: stage_time_exhausted', 'is_error': True,
                               'model_invoked': False, 'active_seconds': 0,
                               'usage_unknown': False,
                               'usage': {'input_tokens': 0, 'output_tokens': 0}}
                    # This administrative timeout did not invoke a model. It
                    # must not overwrite the previous interrupted response or
                    # its usage/timing evidence in the same turn directory.
                    response = self.root / f'turn_{self.state["turns"]:03d}' / (
                        f'response_timeout_{uuid.uuid4().hex}.json')
                    response.parent.mkdir(parents=True, exist_ok=True)
                    _json(response, payload)
                    responses = list(previous.get('responses', [previous['response']])) if previous else []
                    self.state['stages'][stage] = {'status': 'timeout', 'response': str(response),
                        'responses': [*responses, str(response)],
                        'time_budget': dict(policy['time_budget']), 'deadline_at': deadline}
                    _json(self.path, self.state)
                    return payload
                policy['deadline_at'] = deadline

            input_manifest = prepare_inputs() if prepare_inputs else None
            self.state['turns'] += 1
            turn = self.state['turns']
            turn_root = self.root / f'turn_{turn:03d}'
            turn_root.mkdir(parents=True, exist_ok=True)
            (turn_root / 'prompt.md').write_text(turn_prompt)
            if os.environ.get('ROBOLAB_SERIES_PRIVATE'):
                _json(turn_root/'stage.json', dict(stage=stage, role=self.role, turn=turn))
            if input_manifest is not None:
                _json(turn_root / 'input-manifest.json', input_manifest)
            response = turn_root / 'response.json'
            prior_responses = previous.get('responses', [previous['response']]) if previous else []
            self.state['stages'][stage] = {'status': 'running', 'response': str(response), 'turn': turn,
                'responses': [*prior_responses, str(response)],
                'required_file_baselines': baselines, 'used_requests': used}
            if transition:
                self.state['stages'][stage]['tool_backend_transition'] = transition
            if previous and previous.get('truncated_turn'):
                self.state['stages'][stage]['truncated_turn'] = previous['truncated_turn']
            if policy.get('time_budget'):
                self.state['stages'][stage]['deadline_at'] = policy['deadline_at']
                self.state['stages'][stage]['time_budget'] = dict(policy['time_budget'])
            _json(self.path, self.state)
            try:
                rc, payload = run_model_agent(model_config=self.model, prompt=turn_prompt, model=self.model['name'],
                    reasoning_effort=self.model['reasoning_effort'], workspace=self.workspace,
                    role_root=self.root, turn=turn, session_id=self.state['session_id'],
                    timeout_seconds=None, request_timeout_seconds=None,
                    cancel_event=cancel_event, response_path=response, log_path=turn_root / 'runtime.log', environment=os.environ,
                    workspace_instructions=workspace_instructions,
                    request_policy=policy,
                    system_prompt=(agent_system_instructions(self.model) + '\nYou are the ASPIRE skill-promotion Coordinator. Read the supplied development findings and '
                        'final code, then edit working/ directly. Inputs and evidence are read-only. Use /tmp for scratch. '
                        'Do not run robot trials or inspect held-out results.' if self.role == 'coordinator' else None))
            except KeyboardInterrupt:
                interrupted = self.state['stages'][stage]
                interrupted['status'] = 'interrupted'
                saved = json.loads(response.read_text()) if response.is_file() else {}
                interrupted['suspended_at'] = saved.get('stage_execution_finished_at', time.time())
                if policy.get('time_budget'):
                    interrupted['remaining_seconds'] = saved.get('time_budget', {}).get('remaining_seconds',
                        max(0., policy['deadline_at'] - interrupted['suspended_at']))
                _json(self.path, self.state)
                raise
            if payload.get('session_id'):
                self.state['session_id'] = payload['session_id']
            if cancel_event is not None and cancel_event.is_set():
                interrupted = self.state['stages'][stage]
                interrupted['status'] = 'interrupted'
                if policy.get('time_budget'):
                    interrupted['suspended_at'] = payload.get('stage_execution_finished_at', time.time())
                    interrupted['remaining_seconds'] = max(
                        0., payload.get('time_budget', {}).get('remaining_seconds',
                            policy['deadline_at'] - interrupted['suspended_at']))
                _json(self.path, self.state)
                raise InterruptedError('Campaign cancelled; preserve the remaining stage budget')
            if rc and self._resume_truncated_turn(stage, payload):
                continue
            timed_out = payload.get('terminal_reason') in {'stage_time_exhausted', 'timeout'}
            self.state['stages'][stage]['status'] = 'timeout' if timed_out else ('failed' if rc else 'complete')
            _json(self.path, self.state)
            if not rc:
                return payload
            if timed_out:
                return payload
            raise RuntimeError(f'{stage}: {payload["terminal_reason"]}: {payload["result"]}')
