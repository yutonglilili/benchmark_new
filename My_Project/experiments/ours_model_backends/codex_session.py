"""Codex workspace turns behind the existing Ours agent interface.

Only the experimental launcher imports this module. The shared Codex transport
supplies process isolation and authentication; this layer owns stage deadlines,
dynamic workspace tools, durable thread identity and cumulative usage deltas.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import threading
import time
import tomllib

from robolab.benchmark.codex_cli_agent import (
    _CodexAppServerSession, _prepare_private_codex_home,
    _CODEX_PASSTHROUGH_ENV, _CODEX_OAUTH_ENV, _CODEX_RUNTIME_ROOT,
)
from robolab.benchmark.deepseek_harness_agent import (
    _json, model_request_policy, delivery_baselines, delivery_status, delivery_artifact_paths, _StageCancellation,
)
from robolab.benchmark.workspace_tools import (
    SYSTEM_INSTRUCTIONS, WORKSPACE_TOOLS, CloseoutAccess,
    execute_workspace_tool, finish_workspace_jobs,
)
from robolab.benchmark.landlock_exec import _install_policy
from robolab.benchmark.readonly_evidence import reference_roots

_TRANSPORTS = {}
_SLOTS = {}
_GUARD = threading.Lock()
USAGE_KEYS = {'input_tokens': 'inputTokens', 'output_tokens': 'outputTokens',
              'cache_read_input_tokens': 'cachedInputTokens',
              'thinking_tokens': 'reasoningOutputTokens'}


def codex_executable(configured):
    """Use npm's native binary directly inside the existing filesystem jail."""
    found = shutil.which(configured)
    if found is None:
        raise FileNotFoundError('Codex executable is absent: ' + configured)
    path = Path(found).resolve()
    if path.suffix == '.js' and platform.system() == 'Linux':
        arch = {'x86_64': ('x64', 'x86_64'), 'aarch64': ('arm64', 'aarch64')}.get(platform.machine())
        if arch:
            package = path.parent.parent
            for vendor in (package / 'node_modules/@openai' / ('codex-linux-' + arch[0]) / 'vendor',
                           package / 'vendor'):
                native = vendor / (arch[1] + '-unknown-linux-musl') / 'bin/codex'
                if native.is_file() and os.access(native, os.X_OK):
                    return str(native)
    return str(Path(found))


def authentication_identity(configured):
    """Account/provider identity without persisting credentials or token values."""
    source = Path(configured.get('CODEX_HOME', '~/.codex')).expanduser().resolve()
    api_key = configured.get('ASPIRE_OPENAI_API_KEY') or configured.get('OPENAI_API_KEY')
    account = configured.get('CODEX_OAUTH_ACCOUNT_ID')
    auth = source / 'auth.json'
    if not api_key and not account and auth.is_file():
        value = json.loads(auth.read_text())
        account = (value.get('tokens') or {}).get('account_id')
        api_key = value.get('OPENAI_API_KEY')
    raw = tomllib.loads((source / 'config.toml').read_text()) if (source / 'config.toml').exists() else {}
    provider = raw.get('model_provider', 'openai')
    identity = [str(source), account, api_key, configured.get('CODEX_ACCESS_TOKEN'),
                provider, raw.get('model_providers', {}).get(provider), raw.get('openai_base_url')]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def close_sessions():
    with _GUARD:
        sessions = list(_TRANSPORTS.values())
        _TRANSPORTS.clear()
    for session in sessions:
        session.close()
    # Keep the private runtime homes: they contain the threads needed by resume.


class WorkspaceTransport(_CodexAppServerSession):
    def __init__(self, *, instructions, workspace, private_home, temp_dir, model,
                 reasoning_effort, executable, environment, thread_id=None,
                 dynamic_tools=None, tool_handler=None, disable_builtin_tools=True):
        self.instructions = instructions
        self.workspace, self.private_home, self.temp_dir = workspace, private_home, temp_dir
        self.model, self.reasoning_effort, self.executable = model, reasoning_effort, executable
        self.environment, self.thread_id = dict(environment), thread_id
        self.dynamic_tools, self.tool_handler = list(dynamic_tools or []), tool_handler
        self.disable_builtin_tools = disable_builtin_tools
        self._next_id, self._stdout_buffer = 1, b''
        self._write_lock, self._stderr_lines = threading.Lock(), []
        command = [executable, 'app-server', '--listen', 'stdio://']
        for feature in ('apps', 'plugins', 'skill_search', 'multi_agent', 'shell_tool',
                        'browser_use', 'computer_use', 'hooks'):
            command.extend(['--disable', feature])
        for setting in ('network_access="disabled"', 'shell_environment_policy.inherit="none"',
                        'shell_environment_policy.set={PATH="/usr/bin:/bin"}', 'allow_login_shell=false',
                        'include_apps_instructions=false', 'include_collaboration_mode_instructions=false',
                        'include_environment_context=false', 'web_search="disabled"'):
            command.extend(['--config', setting])
        child_env = dict(environment, CODEX_HOME=str(private_home), TMPDIR=str(temp_dir),
            HOME=str(private_home), XDG_CONFIG_HOME=str(private_home / 'config'),
            XDG_CACHE_HOME=str(private_home / 'cache'), XDG_STATE_HOME=str(private_home / 'state'),
            ASPIRE_CODEX_WORKSPACE=str(workspace))
        # The network-capable model process needs the system resolver and TLS
        # configuration. These public files do not grant access to the checkout
        # or user home. Workspace tool children retain their original sandbox.
        network_roots = tuple(Path(p).resolve() for p in (
            '/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf', '/etc/gai.conf',
            '/etc/ssl/openssl.cnf'))
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=False, bufsize=0, cwd=workspace, env=child_env,
            preexec_fn=lambda: _install_policy(workspace,
                private_rw_roots=(private_home, workspace / 'outputs', temp_dir),
                read_only_roots=(workspace, Path(executable).resolve(),
                                 *reference_roots(workspace), *network_roots)))
        self.command = command
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_thread.start()
        try:
            self._request('initialize', {
                'clientInfo': {'name': 'ours-model-backend-trial', 'version': '1'},
                'capabilities': {'experimentalApi': True}}, timeout=20)
            self._notify('initialized')
            params = {'cwd': str(workspace), 'approvalPolicy': 'never',
                      'sandbox': 'danger-full-access', 'runtimeWorkspaceRoots': [str(workspace)]}
            if thread_id:
                params['threadId'] = thread_id
                self._request('thread/resume', params, timeout=30)
            else:
                params.update(model=model, ephemeral=False, dynamicTools=self.dynamic_tools)
                result = self._request('thread/start', params, timeout=30)
                self.thread_id = result['thread']['id']
        except BaseException:
            self.close()
            raise

    def _request(self, method, params, *, timeout):
        if method in ('thread/start', 'thread/resume'):
            params = dict(params)
            params.update(baseInstructions=SYSTEM_INSTRUCTIONS,
                          developerInstructions=self.instructions,
                          config={'web_search': 'disabled', 'project_doc_max_bytes': 0,
                                  'features.shell_tool': False,
                                  'features.multi_agent': False,
                                  'features.browser_use': False,
                                  'features.computer_use': False,
                                  'features.hooks': False})
            if method == 'thread/start':
                params['allowProviderModelFallback'] = False
            else:
                # Codex 0.162 restores dynamic tools from the persisted thread;
                # dynamicTools is a thread/start field, not a resume field.
                params.pop('dynamicTools', None)
                params.update(excludeTurns=True, model=self.model)
        return super()._request(method, params, timeout=timeout)

    def stage_turn(self, prompt, *, deadline, cancelled, on_event):
        remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError('Stage wall-time budget exhausted')
        result = self._request('turn/start', {
            'threadId': self.thread_id, 'model': self.model,
            'effort': self.reasoning_effort, 'approvalPolicy': 'never',
            'cwd': str(self.workspace), 'sandboxPolicy': {'type': 'dangerFullAccess'},
            'input': [{'type': 'text', 'text': prompt}],
        }, timeout=min(30, remaining))
        turn_id = result['turn']['id']
        final = ''
        while True:
            if cancelled is not None and cancelled.is_set():
                raise InterruptedError('Campaign cancelled')
            if time.time() >= deadline:
                raise TimeoutError('Stage wall-time budget exhausted')
            try:
                event = self._read_line(min(.5, deadline - time.time()))
            except TimeoutError:
                continue
            on_event(event, turn_id)
            if event.get('id') is not None:
                self._handle_server_request(event)
                continue
            params = event.get('params', {})
            if params.get('threadId') != self.thread_id:
                continue
            if params.get('turnId') not in (None, turn_id):
                continue
            method = event.get('method')
            if method == 'error' and params.get('willRetry') is False:
                error = params.get('error', {})
                raise RuntimeError('Codex provider error: ' + str(error.get('message'))
                                   + '; ' + str(error.get('additionalDetails', '')))
            if method == 'model/rerouted' and params.get('toModel') != self.model:
                raise RuntimeError('Requested model was rerouted: ' + str(params.get('toModel')))
            item = params.get('item', {})
            if method == 'item/started' and item.get('type') in {
                'commandExecution', 'fileChange', 'mcpToolCall', 'collabToolCall',
                'webSearch', 'imageView', 'imageGeneration',
            }:
                raise RuntimeError('Only Controller workspace tools are allowed: ' + item['type'])
            if method == 'item/completed' and item.get('type') == 'agentMessage':
                final = item.get('text', '')
            if method == 'turn/completed' and params.get('turn', {}).get('id') == turn_id:
                turn = params['turn']
                if turn.get('status') != 'completed':
                    raise RuntimeError('Codex turn failed: ' + json.dumps(turn.get('error')))
                return final


class CodexStageSession:
    transport_type = WorkspaceTransport

    def __init__(self, model, root, workspace, *, role='actor'):
        self.model, self.root, self.workspace = model, Path(root), Path(workspace).resolve()
        self.role = role
        self.path = self.root / 'session.json'
        identity = json.dumps(model, sort_keys=True)
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {
            'provider': 'codex_cli', 'model_identity': identity, 'session_id': None,
            'turns': 0, 'stages': {}, 'thread_usage': {key: 0 for key in USAGE_KEYS}}
        if self.state.get('provider') != 'codex_cli' or self.state.get('model_identity') != identity:
            raise ValueError('Model/backend changed; use another experiment directory')

    def request_policy(self, scope):
        return model_request_policy(self.model, scope)

    def _transport(self, instructions):
        current = _TRANSPORTS.get(self.workspace)
        if current is not None and current.process.poll() is None:
            if (current.thread_id != self.state['session_id']
                    or current.model != self.model['name']
                    or current.reasoning_effort != self.model['reasoning_effort']):
                raise ValueError('Live Codex thread identity changed')
            return current
        configured = dict(os.environ)
        for name in tuple(configured):
            if name.startswith('CODEX_') and name not in _CODEX_PASSTHROUGH_ENV | _CODEX_OAUTH_ENV:
                configured.pop(name)
        auth_identity = authentication_identity(configured)
        if self.state.get('auth_identity') not in (None, auth_identity):
            raise ValueError('Codex account/provider changed; use a new experiment')
        if self.state.get('private_home'):
            home = Path(self.state['private_home'])
            runtime_root = Path(configured.get('ROBOLAB_CODEX_RUNTIME_DIR', _CODEX_RUNTIME_ROOT))
            if home.is_symlink() or home.resolve().parent != runtime_root.resolve() or not home.is_dir():
                raise ValueError('Codex resume runtime is missing or invalid')
            # Retain this runtime's renewed OAuth cache and persisted threads.
            # Rotation of the source account's token must not create a new home.
            configured['CODEX_HOME'] = str(home)
        else:
            home = _prepare_private_codex_home(self.workspace, configured)
        for name in tuple(configured):
            if name.startswith('CODEX_') and name not in _CODEX_PASSTHROUGH_ENV:
                configured.pop(name)
        for name in ('OPENAI_API_KEY', 'ASPIRE_OPENAI_API_KEY', 'OPENAI_BASE_URL', 'ASPIRE_OPENAI_BASE_URL'):
            if (home / 'auth.json').is_file():
                configured.pop(name, None)
        temp = self.workspace / '.tmp'
        temp.mkdir(exist_ok=True)
        (self.workspace / 'outputs').mkdir(exist_ok=True)
        tools = [{'type': 'function', 'name': tool['name'], 'description': tool['description'],
                  'inputSchema': tool['parameters']} for tool in WORKSPACE_TOOLS]
        current = self.transport_type(workspace=self.workspace, private_home=home,
            temp_dir=temp, model=self.model['name'], reasoning_effort=self.model['reasoning_effort'],
            executable=codex_executable(self.model['executable']), environment=configured,
            thread_id=self.state['session_id'], dynamic_tools=tools,
            tool_handler=None, disable_builtin_tools=True, instructions=instructions)
        self.state.update(session_id=current.thread_id, private_home=str(home), auth_identity=auth_identity)
        _json(self.path, self.state)
        with _GUARD:
            _TRANSPORTS[self.workspace] = current
        return current

    def run(self, stage, prompt, *, cancel_event=None, workspace_instructions=None,
            request_policy=None, prepare_inputs=None):
        policy = copy.deepcopy(request_policy if request_policy is not None else self.request_policy({}))
        identity = json.dumps([prompt, workspace_instructions, policy], sort_keys=True)
        previous = self.state['stages'].get(stage)
        if previous:
            if previous['identity'] != identity:
                raise ValueError('Stage inputs changed: ' + stage)
            response = Path(previous['response'])
            if response.exists():
                payload = json.loads(response.read_text())
                if not payload['is_error']:
                    return payload
            raise RuntimeError('Interrupted/failed model stage is already consumed: ' + stage)
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError('Campaign cancelled')
        budget = policy['time_budget']
        deadline = policy.get('deadline_at', time.time() + sum(budget.values()))
        policy['deadline_at'] = deadline
        policy['required_file_baselines'] = policy.get('required_file_baselines',
            delivery_baselines(self.workspace, policy.get('required_updates', [])))
        artifact_paths = delivery_artifact_paths(policy)
        initial = delivery_baselines(self.workspace, artifact_paths)
        self.state['turns'] += 1
        turn_root = self.root / f'turn_{self.state["turns"]:03d}'
        turn_root.mkdir(parents=True)
        (turn_root / 'prompt.md').write_text(prompt)
        if prepare_inputs:
            _json(turn_root / 'input-manifest.json', prepare_inputs())
        response = turn_root / 'response.json'
        self.state['stages'][stage] = {'identity': identity, 'status': 'running',
            'deadline_at': deadline, 'response': str(response), 'turn': self.state['turns']}
        _json(self.path, self.state)
        started = time.monotonic()
        scope = CloseoutAccess(self.workspace, policy)
        cancellation = _StageCancellation(cancel_event, deadline)
        tool_calls, usage = [], {key: None for key in USAGE_KEYS}
        usage_complete = False
        current = None
        payload = {'type': 'result', 'provider': 'codex_cli', 'model': self.model['name'],
            'reasoning_effort': self.model['reasoning_effort'], 'is_error': True,
            'terminal_reason': 'adapter_error', 'result': '', 'api_calls': [],
            'api_request_count': None, 'request_policy': policy}
        def log(value):
            with response.with_suffix('.events.jsonl').open('a') as stream:
                stream.write(json.dumps(value, ensure_ascii=False) + '\n')
        def update_scope():
            if not scope.active and (policy.get('delivery_only') or
                    time.time() >= deadline - budget['closeout_seconds']):
                if policy.get('delivery_mode') != 'progressive':
                    finish_workspace_jobs(self.workspace, cancel=True)
                scope.active = True
                log({'type': 'closeout_start', 'at': time.time()})
        def tool(name, raw):
            began = time.monotonic()
            update_scope()
            try:
                if cancellation.is_set():
                    raise InterruptedError('Model stage cancelled or expired')
                scope.check(name, json.loads(raw))
                if name not in {t['name'] for t in WORKSPACE_TOOLS}:
                    raise ValueError('Unknown workspace tool')
                result = execute_workspace_tool(self.workspace, name, raw, cancel_event=cancellation)
                error = isinstance(result, str) and json.loads(result).get('ok') is False
            except Exception as exc:
                error = True
                result = json.dumps({'ok': False, 'error': f'{type(exc).__name__}: {exc}'})
            tool_calls.append({'name': name, 'seconds': time.monotonic() - began, 'is_error': error})
            return result
        def event(value, turn_id):
            log(value)
            update_scope()
            params = value.get('params', {})
            if value.get('method') == 'error':
                error = params.get('error', {})
                payload.setdefault('provider_errors', []).append({
                    'message': error.get('message'), 'details': error.get('additionalDetails'),
                    'will_retry': params.get('willRetry')})
            if (value.get('method') == 'thread/tokenUsage/updated'
                    and params.get('threadId') == self.state['session_id']
                    and params.get('turnId') == turn_id):
                total = params.get('tokenUsage', {}).get('total', {})
                for key, wire in USAGE_KEYS.items():
                    value, prior = total.get(wire), self.state['thread_usage'].get(key)
                    if type(value) is int and value >= 0 and type(prior) is int and value >= prior:
                        usage[key] = (usage[key] or 0) + value - prior
                    else:
                        # Counter resets/missing fields remain visibly incomplete.
                        payload['usage_counter_gap'] = True
                    self.state['thread_usage'][key] = value
                _json(self.path, self.state)
        slot = None
        try:
            key = (self.model['name'], self.model['max_concurrent_sessions'])
            with _GUARD:
                slot = _SLOTS.setdefault(key, threading.BoundedSemaphore(key[1]))
            while not slot.acquire(timeout=.1):
                if cancellation.is_set():
                    raise InterruptedError('Cancelled/expired while waiting for model slot')
            try:
                current = self._transport(workspace_instructions or '')
                current.tool_handler = tool
                notice = (f'\n\nController stage deadline (Unix seconds): {deadline}. '
                    f'The final {budget["closeout_seconds"]} seconds allow only declared file deliverables. '
                    f'Required files: {json.dumps(policy.get("required_files", []))}. '
                    'Use only the supplied dynamic workspace tools. Save work throughout the stage.')
                if policy.get('delivery_mode') == 'progressive':
                    notice = (f'\n\nController stage deadline (Unix seconds): {deadline}. '
                        'Save substantive required work early and keep it current. Use the final consolidation '
                        'period for missing requirements, repairs and verification. Original workspace tools '
                        'remain available until the hard deadline; no extra time is granted. '
                        'Structural checks do not establish strategy quality.')
                turn_prompt = prompt + notice
                while True:
                    payload['result'] = current.stage_turn(turn_prompt, deadline=deadline,
                        cancelled=cancel_event, on_event=event)
                    finish_workspace_jobs(self.workspace, cancel_event=cancellation)
                    status = delivery_status(self.workspace, policy.get('required_files', []),
                        policy['required_file_baselines'], policy.get('distinct_files'), policy.get('preparation_check'), policy.get('integration_check'), policy.get('inner_batch_check'))
                    if status['complete']:
                        break
                    turn_prompt = ('Continue this same stage and complete its missing deliverables. '
                        'Do not restart research. File checks: ' + json.dumps(status) + notice)
                usage_complete = not payload.get('usage_counter_gap') and all(v is not None for v in usage.values())
                payload.update(is_error=False, terminal_reason='completed')
            finally:
                slot.release()
        except (Exception, KeyboardInterrupt) as exc:
            expired = time.time() >= deadline and not (cancel_event and cancel_event.is_set())
            payload.update(result=f'{type(exc).__name__}: {exc}',
                terminal_reason='stage_time_exhausted' if expired else
                    'cancelled' if isinstance(exc, (InterruptedError, KeyboardInterrupt)) else 'adapter_error')
            if payload.get('provider_errors'):
                payload['result'] += '; last provider error: ' + str(payload['provider_errors'][-1]['details'])
            if current:
                current.close()
                with _GUARD:
                    _TRANSPORTS.pop(self.workspace, None)
        finally:
            finish_workspace_jobs(self.workspace, cancel=True)
            payload['delivery'] = delivery_status(self.workspace, policy.get('required_files', []),
                policy['required_file_baselines'], policy.get('distinct_files'), policy.get('preparation_check'), policy.get('integration_check'), policy.get('inner_batch_check'))
            if (payload['terminal_reason'] == 'stage_time_exhausted' and initial
                    and payload['delivery']['complete']
                    and initial != delivery_baselines(self.workspace, artifact_paths)):
                payload.update(is_error=False, terminal_reason='completed',
                               completion_basis='required_files_at_deadline')
            payload.update(session_id=self.state['session_id'], duration_ms=round(
                (time.monotonic() - started) * 1000), tool_calls=tool_calls,
                usage={k: v for k, v in usage.items() if k != 'thinking_tokens'} |
                    {'output_tokens_details': {'thinking_tokens': usage['thinking_tokens']}},
                usage_complete=usage_complete,
                usage_scope='Cumulative thread token-counter deltas; request/compaction counts unavailable')
            if current is not None:
                payload['stderr'] = ''.join(getattr(current, '_stderr_lines', []))
            _json(response, payload)
            (turn_root / 'runtime.log').write_text(json.dumps({
                'provider': 'codex_cli', 'model': self.model['name'],
                'terminal_reason': payload['terminal_reason'], 'usage_complete': usage_complete}) + '\n')
            self.state['stages'][stage]['status'] = 'failed' if payload['is_error'] else 'complete'
            _json(self.path, self.state)
        if payload['is_error']:
            if cancel_event and cancel_event.is_set():
                raise InterruptedError(payload['result'])
            raise RuntimeError(stage + ': ' + payload['result'])
        return payload


def agent_type(backend):
    """Use the unchanged Qwen class, or replace only OursAgent's session."""
    from policies.ours.agent import OursAgent
    if backend == 'qwen':
        return OursAgent
    if backend != 'codex':
        raise ValueError('Unknown model backend')
    class CodexOursAgent(OursAgent):
        def __init__(self, config, root, workspace, role, *, cancelled=None):
            self.session = CodexStageSession(config['model'], root, workspace, role='ours_' + role)
            self.cancelled = cancelled
            self.inner_mode = config.get('ours', {}).get('inner_mode', 'critic')
            self.rules = 'rules_privileged.md' if self.inner_mode == 'privileged' else 'rules.md'
    return CodexOursAgent
