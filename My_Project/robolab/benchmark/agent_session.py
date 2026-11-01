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
            if previous and previous.get('status') == 'running':
                # A prior process died or was stopped during this stage. Do
                # not re-enter the same AgentSession turn on resume; the
                # campaign owns the next inner/outer round transition.
                payload = {'terminal_reason': 'stage_time_exhausted',
                           'result': f'{stage}: previous attempt interrupted',
                           'is_error': True}
                previous.update(status='timeout', error=payload['result'],
                                usage_unknown=True)
                _json(self.path, self.state)
                return payload
            prior_result = (json.loads(Path(previous['response']).read_text())
                if previous and previous.get('status') != 'interrupted'
                and Path(previous['response']).is_file() else None)
            if prior_result:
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
                deadline = previous.get('deadline_at') if previous else None
                # A resumed campaign may intentionally change the stage
                # budget (for example, Evo 30+20 -> 20+10).  Keep the same
                # Harness session/workspace, but do not carry the old
                # deadline into the new policy.
                budget_changed = bool(previous and previous.get('time_budget') != budget)
                if deadline is None or budget_changed:
                    deadline = time.time() + budget['analysis_seconds'] + budget['closeout_seconds']
                elif previous.get('status') == 'interrupted' and 'remaining_seconds' in previous:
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
            if input_manifest is not None:
                _json(turn_root / 'input-manifest.json', input_manifest)
            response = turn_root / 'response.json'
            prior_responses = previous.get('responses', [previous['response']]) if previous else []
            self.state['stages'][stage] = {'status': 'running', 'response': str(response), 'turn': turn,
                'responses': [*prior_responses, str(response)],
                'required_file_baselines': baselines, 'used_requests': used}
            if transition:
                self.state['stages'][stage]['tool_backend_transition'] = transition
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
                    interrupted['remaining_seconds'] = max(0., policy['deadline_at'] - interrupted['suspended_at'])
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
                        0., policy['deadline_at'] - interrupted['suspended_at'])
                _json(self.path, self.state)
                raise InterruptedError('Campaign cancelled; preserve the remaining stage budget')
            timed_out = payload.get('terminal_reason') in {'stage_time_exhausted', 'timeout'}
            self.state['stages'][stage]['status'] = 'timeout' if timed_out else ('failed' if rc else 'complete')
            _json(self.path, self.state)
            if not rc:
                return payload
            if timed_out:
                return payload
            raise RuntimeError(f'{stage}: {payload["terminal_reason"]}: {payload["result"]}')
