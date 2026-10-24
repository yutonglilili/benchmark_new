"""Durable stage turns over one native Harness session."""
import json
import os
import time
from pathlib import Path
import uuid
from robolab.benchmark.deepseek_harness_agent import (
    run_deepseek_harness_agent, model_request_policy, delivery_baselines, delivery_status, _json)
from robolab.benchmark.workspace_tools import SYSTEM_INSTRUCTIONS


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
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError('Campaign cancelled')
            previous = self.state['stages'].get(stage)
            prior_result = (json.loads(Path(previous['response']).read_text())
                if previous and Path(previous['response']).is_file() else None)
            if prior_result and prior_result.get('terminal_reason') == 'completed' and not prior_result.get('is_error'):
                previous['status'] = 'complete'
                _json(self.path, self.state)
                return prior_result

            extensions_used = previous.get('extensions_used', 0) if previous else 0
            extension = bool(prior_result and prior_result.get('terminal_reason') == 'stage_time_exhausted')
            maximum = request_policy.get('max_delivery_extensions', 0)
            # A stage timeout is retryable work.  Resume the same Harness
            # session and workspace with the original stage prompt and a new
            # copy of the ordinary stage budget.  This is a stage retry, not
            # a delivery extension: it does not alter the 30+20 policy and it
            # never reruns earlier stages or discards their files.
            stage_retry = extension and extensions_used >= maximum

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
            if extension and not stage_retry:
                duration = policy['delivery_extension_seconds']
                if type(duration) not in (int, float) or duration <= 1:
                    raise ValueError('delivery_extension_seconds must exceed one second')
                status = delivery_status(self.workspace, policy.get('required_files', []),
                    baselines, policy.get('distinct_files'), policy.get('preparation_check'), policy.get('integration_check'), policy.get('inner_batch_check'))
                turn_prompt = (f'Continue the same {stage} task in this existing Agent session. '
                    f'This is delivery-only extension {extensions_used + 1} of {maximum}; '
                    'the saved files and previous tool results are authoritative. '
                    'Do not restart research or run robot trials. Use only the permitted file tools to finish '
                    'the original stage requirements. Preserve satisfactory candidate code and complete '
                    'every missing, invalid or duplicate deliverable with a distinct substantive implementation. '
                    f'Current file-check problems: {json.dumps(status["problems"], ensure_ascii=False)}. '
                    'If no problems remain, finish by reporting the saved work.\n\n'
                    + prompt)
                policy['time_budget'] = {'analysis_seconds': 1, 'closeout_seconds': duration - 1}
                policy['delivery_only'] = True
                policy['deadline_at'] = time.time() + duration
                extensions_used += 1
            elif policy.get('time_budget'):
                budget = policy['time_budget']
                deadline = previous.get('deadline_at') if previous else None
                if deadline is None or stage_retry:
                    deadline = time.time() + budget['analysis_seconds'] + budget['closeout_seconds']
                if time.time() >= deadline:
                    raise RuntimeError(f'{stage}: stage_time_exhausted')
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
                'responses': [*prior_responses, str(response)], 'extensions_used': extensions_used,
                'required_file_baselines': baselines, 'used_requests': used}
            if stage_retry:
                self.state['stages'][stage]['retries'] = previous.get('retries', 0) + 1
            if policy.get('time_budget'):
                self.state['stages'][stage]['deadline_at'] = policy['deadline_at']
            _json(self.path, self.state)
            rc, payload = run_deepseek_harness_agent(prompt=turn_prompt, model=self.model['name'],
                reasoning_effort=self.model['reasoning_effort'], workspace=self.workspace,
                role_root=self.root, turn=turn, session_id=self.state['session_id'],
                timeout_seconds=None, request_timeout_seconds=None,
                cancel_event=cancel_event, response_path=response, log_path=turn_root / 'runtime.log', environment=os.environ,
                workspace_instructions=workspace_instructions,
                request_policy=policy,
                system_prompt=(SYSTEM_INSTRUCTIONS + '\nYou are the ASPIRE skill-promotion Coordinator. Read the supplied development findings and '
                    'final code, then edit working/ directly. Inputs and evidence are read-only. Use /tmp for scratch. '
                    'Do not run robot trials or inspect held-out results.' if self.role == 'coordinator' else None))
            self.state['stages'][stage]['status'] = 'failed' if rc else 'complete'
            _json(self.path, self.state)
            if not rc:
                return payload
            if payload.get('terminal_reason') == 'stage_time_exhausted':
                # Retry the same stage from this timeout boundary.  The next
                # loop iteration keeps the session/workspace and allocates a
                # fresh ordinary stage budget; earlier stages are untouched.
                continue
            raise RuntimeError(f'{stage}: {payload["terminal_reason"]}: {payload["result"]}')
