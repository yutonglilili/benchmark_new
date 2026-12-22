"""Benchmark contracts over the existing persistent Codex app-server adapter."""
from __future__ import annotations

from contextlib import contextmanager
import base64
from http.client import HTTPException
import io
import json
import math
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request
import uuid

from robolab.benchmark.codex_cli_agent import run_codex_cli_agent, close_codex_cli_session
from robolab.benchmark.model_policy import model_request_policy, delivery_status, delivery_baselines, delivery_artifact_paths, _json
from robolab.benchmark.workspace_tools import (
    WORKSPACE_TOOLS, SYSTEM_INSTRUCTIONS, execute_workspace_tool, finish_workspace_jobs,
)


class StageStop:
    def __init__(self, deadline, external=None, phase_clock=None, stage_clock=None):
        self._deadline, self.external, self.phase_clock = deadline, external, phase_clock
        self.stage_clock = stage_clock
        self.admitted_deadline = None
        self.failed = threading.Event()

    @property
    def deadline(self):
        base = self.stage_clock.deadline if self.stage_clock else self._deadline
        return min(base, self.admitted_deadline) if self.admitted_deadline is not None else base

    @deadline.setter
    def deadline(self, value):
        self.admitted_deadline = value

    def is_set(self):
        return (self.failed.is_set() or time.time() >= self.deadline
            or (self.external is not None and self.external.is_set())
            or (self.phase_clock is not None and self.phase_clock.snapshot()['remaining_seconds'] <= 0))

    def stop_result(self, detail):
        if self.external is not None and self.external.is_set():
            return dict(terminal_reason='cancelled', result=detail)
        if self.failed.is_set():
            return dict(terminal_reason='api_error', result='Model pool lease lost')
        return dict(terminal_reason='stage_time_exhausted', result=detail)


def release_lease(state):
    """Confirm the original idempotent release without repeating model work."""
    if state.get('confirmed') or not state.get('lease_id'):
        return state
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        request=urllib.request.Request(state['pool_url']+'/release',json.dumps(
            dict(lease_id=state['lease_id'],status=state.get('status','completed'))).encode(),{'Content-Type':'application/json'})
        try:
            with opener.open(request,timeout=3) as response:
                value=json.load(response)
        except (TimeoutError, urllib.error.URLError, HTTPException) as transport:
            if isinstance(transport, urllib.error.HTTPError):
                raise
            state['release_confirmation_retry'] = type(transport).__name__
            # The pool may have completed the pop before the reply was lost.
            # Reuse the very same lease id and require a real acknowledgement.
            with opener.open(request,timeout=15) as response:
                value=json.load(response)
        # HTTP success confirms the idempotent pop, including already released.
        if not isinstance(value,dict):raise ValueError('invalid release acknowledgement')
        state['confirmed']=True
    except (OSError,HTTPException,ValueError) as exc:
        state.setdefault('errors',[]).append(f'{type(exc).__name__}: {exc}')
    return state


CONTROL_FIELDS=('lease_lost','stop_reason','terminal_reason','native_terminal_reason','completion_basis')


def finalized_control(state):
    return (state.get('control_finalized') is True and state.get('renewer_stopped') is True
            and type(state.get('lease_lost')) is bool and all(key in state for key in CONTROL_FIELDS))


def settle_call_cleanup(response_path,workspace=None,*,writer_stopped=False,resume=False):
    path=Path(response_path).with_suffix('.cleanup.json')
    if not path.exists():raise RuntimeError('missing original stage cleanup receipt')
    state=json.loads(path.read_bytes())
    if state.get('call')!=str(Path(response_path).resolve()):raise RuntimeError('cleanup call identity mismatch')
    if not writer_stopped:raise RuntimeError('original writer stop must be confirmed before cleanup')
    if resume:release_lease(state)
    # Writer stop now cannot prove that no lease was lost before it stopped.
    if workspace is not None:
        try:
            finish_workspace_jobs(Path(workspace),cancel=True)
            state['workspace_stopped']=True
        except Exception as exc:
            state['workspace_stopped']=False
            state.setdefault('errors',[]).append(f'workspace cleanup: {exc}')
    _json(path,state)
    return state.get('confirmed',False) and finalized_control(state) and state.get('workspace_stopped',True)


def reconciled_turn_state(payload):
    """Use only a checkpoint bound to the last native call's acknowledged turn.

    No guessed thread/read RPC or latest-turn fallback. An unacknowledged
    turn/start without such correlation remains unresolved and blocks replay.
    """
    state=payload.get('native_turn_state','unresolved')
    if state!='unresolved':return state
    calls=payload.get('native_responses',[])
    if not calls:return 'unresolved'
    path=Path(calls[-1])
    rpc=path.with_suffix('.rpc.json');checkpoint=path.with_suffix('.usage.json')
    if not rpc.exists() or not checkpoint.exists():return 'unresolved'
    request=json.loads(rpc.read_bytes());saved=json.loads(checkpoint.read_bytes())
    if (request.get('call')==str(path.resolve()) and saved.get('call')==str(path.resolve())
            and request.get('write_state')=='ack_confirmed' and request.get('method')=='turn/start'
            and request.get('thread_id')==saved.get('thread_id')==payload.get('session_id')
            and request.get('turn_id') and request['turn_id']==saved.get('turn_id')
            and saved.get('terminal_seen') is True):
        return 'ended'
    return 'unresolved'


def recover_call_payload(response_path):
    """Recover only the original stopped writer's files, never invoke a model.

    A missing final native response remains unresolved. Original native files
    and cleanup receipts stay untouched; the caller owns final publication.
    """
    response_path=Path(response_path)
    cleanup=response_path.with_suffix('.cleanup.json')
    state=json.loads(cleanup.read_bytes())
    if state.get('call')!=str(response_path.resolve()):raise RuntimeError('cleanup belongs to another call')
    folders=sorted(response_path.parent.glob('codex_call_*'))
    calls=[folder/'response.json' for folder in folders]
    values=[]
    for path in calls:
        if path.exists():
            values.append(json.loads(path.read_bytes()))
            continue
        value=dict(native_turn_state='unresolved',terminal_reason='api_error',usage_unknown=True,usage_known={})
        rpc=path.with_suffix('.rpc.json');checkpoint=path.with_suffix('.usage.json')
        if rpc.exists() and checkpoint.exists():
            request=json.loads(rpc.read_bytes());saved=json.loads(checkpoint.read_bytes())
            if (request.get('call')==saved.get('call')==str(path.resolve()) and request.get('method')=='turn/start'
                    and request.get('write_state')=='ack_confirmed' and request.get('thread_id')
                    and request.get('thread_id')==saved.get('thread_id') and request.get('turn_id')
                    and request.get('turn_id')==saved.get('turn_id')):
                value.update(session_id=saved['thread_id'],usage_known=saved['usage_known'],
                    native_turn_state='ended' if saved.get('terminal_seen') is True else 'unresolved')
                if saved.get('terminal_seen') is True and saved.get('terminal_status')=='completed':value['terminal_reason']='completed'
                if 'stage_execution_finished_at' in saved:value['stage_execution_finished_at']=saved['stage_execution_finished_at']
        values.append(value)
    complete=bool(values)
    last=values[-1] if values else {}
    known={key:sum((v.get('usage_known') or {}).get(key) or 0 for v in values)
           for key in ('input_tokens','output_tokens','thinking_tokens')}
    usage_complete=complete and all(v.get('usage_unknown') is False for v in values)
    payload=dict(last,provider='codex_cli',native_responses=[str(p) for p in calls],
        native_turn_state=last.get('native_turn_state','unresolved'),
        terminal_reason=last.get('terminal_reason','api_error'),
        result=last.get('result','original writer stopped before final response; native turn unresolved'),
        usage_unknown=not usage_complete,usage_known=known,usage=known if usage_complete else {k:None for k in known},
        provider_response_ids=list(dict.fromkeys(i for v in values for i in v.get('provider_response_ids',[]))),
        usage_accounting=dict(known_usage=known,complete=usage_complete,source='original_codex_native_calls',native_responses=[str(p) for p in calls]),
        cleanup_ref=str(cleanup),cleanup_confirmed=False,recovered_from_native=True)
    payload['control_finalized']=finalized_control(state)
    if payload['control_finalized']:
        payload.update({key:state[key] for key in CONTROL_FIELDS})
    else:
        payload.update(lease_lost=None,stop_reason=None,native_terminal_reason=last.get('terminal_reason'))
    return payload


@contextmanager
def model_lease(env, stop, session_id, event, cleanup_state=None):
    """Share admission with Harness; Codex owns the HTTP requests inside a turn."""
    url = env.get('DSH_MODEL_POOL_URL')
    lease, done, renewer = None, threading.Event(), None
    cleanup_state=cleanup_state if cleanup_state is not None else {}
    queued_at = time.time()
    queue_id = 'codex_admission_'+str(uuid.uuid4())
    queue_limit = float(env.get('DSH_QUEUE_TIMEOUT_SECONDS', 0))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def post(path, body, timeout=3):
        request = urllib.request.Request(url + path, json.dumps(body).encode(),
            {'Content-Type': 'application/json'})
        with opener.open(request, timeout=timeout) as response:
            return json.load(response)

    try:
        if url:
            if stop.stage_clock:
                stop.stage_clock.admission(queue_id, waiting=True)
            while lease is None:
                if stop.is_set():
                    raise TimeoutError('Model admission cancelled or stage deadline exhausted')
                if queue_limit and time.time() - queued_at >= queue_limit:
                    raise RuntimeError('Model pool queue deadline exceeded')
                try:
                    requested_at = time.monotonic()
                    lease = post('/lease', {'pool': env.get('DSH_MODEL_POOL_NAME', 'benchmark'),
                        'timeout_seconds': 1, 'request_seconds': 0,
                        **({'affinity_key': session_id} if env.get('DSH_POOL_AFFINITY') == '1' else {})}, timeout=30)
                except urllib.error.HTTPError as exc:
                    if exc.code != 400:
                        raise
                    error = json.loads(exc.read()).get('error', '')
                    if not any(word in error.lower() for word in ('timed out', 'timeout', 'deadline')):
                        raise RuntimeError('Model admission failed: ' + error) from exc

            def renew():
                interval = lease['renew_after_seconds']
                expires = requested_at + lease['lease_seconds']
                delay = interval
                while not done.wait(min(delay, max(0, expires - time.monotonic()))):
                    now = time.monotonic()
                    if now >= expires:
                        event({'type': 'model_lease_lost', 'reason': 'renewal_deadline'})
                        stop.failed.set()
                        return
                    try:
                        reply = post('/renew', {'lease_id': lease['lease_id']}, min(3, expires - now))
                    except (OSError, HTTPException, ValueError) as exc:
                        # A missing reply does not revoke the last confirmed lease.
                        event({'type': 'model_lease_renew_retry', 'error': type(exc).__name__})
                        delay = min(1, interval)
                        continue
                    if not isinstance(reply, dict) or reply.get('ok') is not True:
                        event({'type': 'model_lease_lost', 'reason': 'renewal_rejected'})
                        stop.failed.set()
                        return
                    expires = now + lease['lease_seconds']
                    delay = interval
            renewer = threading.Thread(target=renew, daemon=True)
            cleanup_state.update(pool_url=url,lease_id=lease['lease_id'],operation='release',confirmed=False)
            if cleanup_state.get('file'):_json(Path(cleanup_state['file']),cleanup_state)
            renewer.start()
            if stop.stage_clock:
                stop.stage_clock.admission(queue_id, waiting=False)
        yield lease
    finally:
        if stop.stage_clock:
            stop.stage_clock.admission(queue_id, waiting=False)
        done.set()
        if renewer and renewer.ident is not None:
            # A pending renewal can outlive a single socket timeout under
            # load. Confirm thread exit before recording lease status.
            renewer.join(timeout=15)
            cleanup_state['renewer_stopped']=not renewer.is_alive()
        else:cleanup_state['renewer_stopped']=True
        cleanup_state['lease_lost']=stop.failed.is_set() if cleanup_state['renewer_stopped'] else None
        if lease:
            cleanup_state['status']='cancelled' if stop.is_set() else 'completed'
            release_lease(cleanup_state)
        else:cleanup_state['confirmed']=True
        if cleanup_state.get('file'):
            try:_json(Path(cleanup_state['file']),cleanup_state)
            except OSError as exc:
                cleanup_state['receipt_error']=str(exc)
                cleanup_state.setdefault('errors',[]).append('cleanup receipt: '+str(exc))


def completion_input(contract):
    """Keep CAP-X system instructions separate and preserve every image."""
    result = []
    for block in contract['content']:
        if block['type'] == 'text':
            result.append({'type': 'text', 'text': block['text']})
        elif block['type'] == 'image_url':
            image = block['image_url']
            # Codex may omit malformed images instead of raising an error.
            # Reject them here so CAP-X never loses an observation silently.
            from PIL import Image
            try:
                encoded = image['url'].split(',', 1)[1]
                with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as decoded:
                    decoded.verify()
            except (ValueError, OSError, SyntaxError, KeyError, IndexError) as exc:
                raise ValueError('Invalid completion image; refusing to omit the observation') from exc
            result.append({'type': 'image', 'url': image['url'],
                **({'detail': image['detail']} if image.get('detail') else {})})
        else:
            raise ValueError('Unsupported completion input; refusing lossy conversion')
    return result


def _recorded_tool_call(name, execute, calls, event):
    """Account for every admitted tool attempt, including raised exceptions."""
    started = time.monotonic()
    failed, error_type = False, None
    try:
        result = execute()
        try:
            details = json.loads(result) if isinstance(result, str) else result
        except ValueError:
            details = None
        failed = isinstance(details, dict) and details.get('ok') is False
        if failed:
            error_type = details.get('error_type')
        return result
    except BaseException as exc:
        failed, error_type = True, type(exc).__name__
        raise
    finally:
        call = dict(name=name, seconds=time.monotonic()-started, is_error=failed)
        if error_type is not None:
            call['error_type'] = error_type
        calls.append(call)
        event({'type': 'tool', **call})


def run_codex_task(*, model_config, prompt, model, reasoning_effort, workspace,
        role_root, turn, session_id, response_path, log_path, environment=None,
        request_policy=None, timeout_seconds=None, request_timeout_seconds=None,
        cancel_event=None, workspace_instructions=None, system_prompt=None,
        completion_contract=None, phase_budget_path=None, executable=None, host_tools=None, runtime_metadata=None):
    workspace, role_root = Path(workspace), Path(role_root)
    env = dict(os.environ if environment is None else environment)
    if not model_config.get('use_environment_proxy', True):
        for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
            env.pop(key, None)
    policy = request_policy or model_request_policy(model_config)
    began = time.time()
    deadline = policy.get('deadline_at', began + sum(policy['time_budget'].values()))
    if completion_contract and completion_contract.get('trial_deadline'):
        deadline = completion_contract['trial_deadline']
        policy = {**policy, 'deadline_at': deadline}
    from .stage_clock import StageClock
    stage_clock = StageClock({**policy, 'deadline_at': deadline})
    phase_clock = None
    if phase_budget_path:
        from robolab.benchmark.active_budget import ActiveBudget
        phase_clock = ActiveBudget(phase_budget_path)
    stop = StageStop(deadline, cancel_event, phase_clock, stage_clock)
    artifacts = delivery_artifact_paths(policy)
    before = delivery_baselines(workspace, artifacts)
    native_id = None if turn == 1 else session_id
    instructions = (completion_contract['system_prompt'] if completion_contract else
        (system_prompt or SYSTEM_INSTRUCTIONS) + ('\n\n' + workspace_instructions if workspace_instructions else ''))
    env.update(BENCHMARK_CODEX_PROVIDER=json.dumps(model_config),
        BENCHMARK_CODEX_INSTRUCTIONS=instructions,
        BENCHMARK_STAGE_DEADLINE=str(deadline))
    if completion_contract:
        # CAP-X owns ensemble parallelism.  Mark this transport so the Codex
        # adapter does not add a second local provider-slot queue.
        env['BENCHMARK_COMPLETION_CONTRACT'] = '1'
        env['BENCHMARK_COMPLETION_IDLE_SECONDS'] = str(request_timeout_seconds or 0)
    else:
        env.pop('BENCHMARK_COMPLETION_CONTRACT', None)
        env.pop('BENCHMARK_COMPLETION_IDLE_SECONDS', None)
    # The selected API profile must never inherit a personal OAuth account.
    env.pop('ASPIRE_AGENT_MAX_CONCURRENCY', None)
    tools = [] if completion_contract else [
        {'name': t['name'], 'description': t['description'], 'inputSchema': t['parameters']}
        for t in WORKSPACE_TOOLS]
    from .stage_tools import StageTools
    stage_tools = StageTools(workspace, host_tools)
    if stage_tools.scripted:
        tools = []
        # A scripted read returns a bounded complete batch. The legacy 10K tool
        # display limit would silently cut that batch after Host verified it.
        env['BENCHMARK_TOOL_OUTPUT_LIMIT'] = str(model_config['context_window'])
    else:
        env.pop('BENCHMARK_TOOL_OUTPUT_LIMIT', None)
    tools += [dict(name=t['name'], description=t['description'], inputSchema=t['parameters']) for t in stage_tools.schemas]
    events = Path(response_path).with_suffix('.events.jsonl')
    events.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def event(value):
        with lock, events.open('a') as stream:
            stream.write(json.dumps({'at': time.time(), **value}) + '\n')

    tool_calls = []
    warned = False

    def tool(name, arguments):
        nonlocal warned
        if stop.is_set():
            raise TimeoutError('Stage cancelled')
        def execute():
            if not stage_tools.handles(name):
                if stage_tools.scripted:
                    raise ValueError('scripted stages expose only stage_read and stage_deliver')
                return execute_workspace_tool(workspace, name, arguments, cancel_event=stop)
            try:
                return stage_tools.execute(name, arguments, cancel_event=stop)
            except (ValueError, FileNotFoundError) as exc:
                return stage_tools.error_response(name, exc)
        result = _recorded_tool_call(name, execute, tool_calls, event)
        if os.environ.get('ROBOLAB_SERIES_PRIVATE') and any(s in str(arguments) for s in ('skills','working/')):
            from robolab.benchmark.skill_evidence import put, key
            private = Path(os.environ['ROBOLAB_SERIES_PRIVATE'])
            rel = Path(response_path).resolve().relative_to(private.parent)
            tid = rel.parts[2] if rel.parts[1]=='tasks' else 'coordinator'
            page={}
            if name=='read_file' and isinstance(result,str):
                try:
                    page=json.loads(result)
                except ValueError:
                    pass
            put(private/'references'/tid/(uuid.uuid4().hex+'.json'),
                dict(turn=str(rel),tool=name,request=arguments,returned_sha256=key(result),
                     success=page.get('ok'),start=page.get('start_line'),end=page.get('end_line'),
                     actual_text=page.get('content'),
                     range_status='returned' if 'content' in page else 'unknown',
                     truncated=page.get('next_line') is not None if page else None,time=time.time()))
        remaining = stop.deadline-time.time()
        if not warned and remaining <= sum(policy['time_budget'].values()) * .15:
            warned = True
            notice = {'type': 'input_text', 'text':
                f'{max(0, int(remaining))} seconds remain in this stage. Finish and save the declared deliverables; no extra time is granted.'}
            result = [*result, notice] if isinstance(result, list) else [
                {'type': 'input_text', 'text': result}, notice]
        return result

    clock_id = str(uuid.uuid4())
    payload, rc = {}, 1
    admitted = None
    calls, totals = [], {'input_tokens': 0, 'output_tokens': 0,'thinking_tokens':0}
    cleanup_state=dict(call=str(Path(response_path).resolve()),file=str(Path(response_path).with_suffix('.cleanup.json')),
                       confirmed=True,renewer_stopped=True,control_finalized=False)
    provider_response_ids = []
    usage_complete = True
    invocation_running = False
    try:
        if phase_clock:
            phase_clock.update(clock_id, 'waiting')
        with model_lease(env, stop, session_id, event,cleanup_state) as lease:
            admitted = time.time()
            if lease:
                model_config = {**model_config, 'endpoints': [lease['base_url']]}
                env['BENCHMARK_CODEX_PROVIDER'] = json.dumps(model_config)
            if timeout_seconds:
                stop.deadline = min(stop.deadline, admitted + timeout_seconds)
            env['BENCHMARK_STAGE_DEADLINE'] = str(stop.deadline)
            if phase_clock:
                phase_clock.update(clock_id, 'running')
            event({'type': 'model_admitted', 'admission_unit': 'codex_turn',
                'queue_seconds': admitted - began})
            next_prompt = prompt + f'\nThis stage has {max(0, int(stop.deadline-time.time()))} seconds remaining, including model and tools. Save the declared deliverables within this budget; the deadline is not extended.'
            while not stop.is_set():
                call_dir = Path(response_path).parent / f'codex_call_{len(calls)+1:03d}'
                call_dir.mkdir(parents=True, exist_ok=True)
                if os.environ.get('ROBOLAB_SERIES_PRIVATE'):
                    from .skill_evidence import put
                    put(call_dir/'request-start.json',dict(started_at=time.time(),turn=turn,model=model))
                invocation_running = True
                rc, payload = run_codex_cli_agent(prompt=next_prompt, model=model,
                    reasoning_effort=reasoning_effort, workspace=workspace,
                    response_path=call_dir/'response.json', log_path=call_dir/'runtime.log',
                    timeout_seconds=max(1, math.ceil(stop.deadline-time.time())),
                    max_output_tokens=model_config['max_tokens'], session_id=native_id,
                    environment=env, executable=executable or model_config['executable'],
                    dynamic_tools=tools, tool_handler=tool if tools else None,
                    input_items=completion_input(completion_contract) if completion_contract else None,
                    disable_builtin_tools=True, max_transient_attempts=1,
                    cancel_event=stop, deadline_at=stop.deadline, enforce_output_budget=False)
                invocation_running = False
                if os.environ.get('ROBOLAB_SERIES_PRIVATE'):
                    put(call_dir/'request-end.json',dict(finished_at=time.time(),rc=rc))
                payload['native_terminal_reason']=payload.get('terminal_reason')
                calls.append(str(call_dir/'response.json'))
                provider_response_ids.extend(payload.get('provider_response_ids', []))
                usage_complete = usage_complete and not payload.get('usage_unknown', True)
                native_id = payload.get('session_id') or native_id
                for key in totals:
                    totals[key] += (payload.get('usage_known') or payload.get('usage') or {}).get(key) or 0
                if completion_contract or rc:
                    break
                delivery = delivery_status(workspace, policy.get('required_files', []),
                    policy.get('required_file_baselines'), policy.get('distinct_files'), policy.get('optional_files'))
                payload['delivery'] = delivery
                if delivery['complete']:
                    break
                next_prompt = 'Saved deliverables are incomplete. Correct these actual problems in the same remaining stage budget: ' + json.dumps(delivery)
            if not payload or stop.is_set():
                payload.update(is_error=True, **stop.stop_result('Codex stage deadline exhausted or cancelled'))
                rc = 1
    except TimeoutError as exc:
        usage_complete = usage_complete and not invocation_running
        failure = stop.stop_result(str(exc)) if stop.is_set() else dict(
            terminal_reason='api_error', result='Model connection timed out: ' + str(exc))
        payload.update(is_error=True, **failure)
        rc = 1
    except (OSError, HTTPException, RuntimeError, ValueError) as exc:
        usage_complete = usage_complete and not invocation_running
        failure = stop.stop_result(str(exc)) if stop.is_set() else dict(terminal_reason='adapter_error', result=str(exc))
        payload.update(is_error=True, **failure)
        rc = 1
    finally:
        execution_finished = payload.get('stage_execution_finished_at')
        observed_at = time.time()
        if phase_clock:
            phase_clock.update(clock_id, 'finished')
        try:
            finish_workspace_jobs(workspace, cancel=True)
        except Exception as exc:
            payload.setdefault('cleanup_errors', []).append(f'workspace jobs: {type(exc).__name__}: {exc}')
        finally:
            if completion_contract or stop.is_set() or rc:
                try:
                    close_codex_cli_session(workspace)
                except Exception as exc:
                    payload.setdefault('cleanup_errors', []).append(f'Codex session: {type(exc).__name__}: {exc}')
    payload.update(provider='codex_cli', session_id=native_id, native_responses=calls,
        tool_calls=tool_calls, provider_response_ids=list(dict.fromkeys(provider_response_ids)),
        active_seconds=max(0., (execution_finished or observed_at)-admitted) if admitted is not None else 0.,
        active_seconds_basis='native_terminal' if execution_finished is not None else 'local_observation',
        cleanup_seconds=max(0., time.time()-execution_finished) if execution_finished is not None else None,
        admission_excluded_seconds=(admitted or time.time())-began,
        duration_ms=round((time.time()-began)*1000), temperature_applied=False,
        max_tokens_enforced=False, thinking_token_budget_applied=False,
        usage_scope='codex_native_turns', admission_unit='codex_turn',
        request_policy=policy, time_budget={**policy['time_budget'],
            'deadline_at': stop.deadline, 'remaining_seconds': max(0., stop.deadline-observed_at),
            'expired': observed_at >= stop.deadline})
    payload.setdefault('usage', {}).update(totals if usage_complete else {k: None for k in totals})
    payload['usage_unknown'] = not usage_complete
    payload['usage_known'] = dict(totals)
    payload['usage_accounting'] = {'known_usage': dict(totals), 'complete': usage_complete,
        'source': 'codex_native_turns', 'estimated': False, 'native_responses': calls}
    payload['cleanup_ref']=str(Path(response_path).with_suffix('.cleanup.json'))
    if cleanup_state.get('receipt_error'):payload.setdefault('cleanup_errors',[]).append(cleanup_state['receipt_error'])
    payload['cleanup_confirmed']=cleanup_state.get('confirmed',False) and cleanup_state.get('renewer_stopped',True) and not payload.get('cleanup_errors')
    payload.setdefault('native_turn_state','ended' if payload.get('terminal_reason')=='completed' else 'not_submitted' if not calls else 'unresolved')
    deadline_expired = time.time() >= stop.deadline or (
        phase_clock is not None and phase_clock.snapshot()['remaining_seconds'] <= 0)
    externally_cancelled = cancel_event is not None and cancel_event.is_set()
    if (not completion_contract and rc and deadline_expired and not externally_cancelled
            and not stop.failed.is_set() and payload.get('terminal_reason') in {'timeout', 'stage_time_exhausted'}):
        delivery = delivery_status(workspace, policy.get('required_files', []),
            policy.get('required_file_baselines'), policy.get('distinct_files'), policy.get('optional_files'))
        payload['delivery'] = delivery
        if artifacts and before != delivery_baselines(workspace, artifacts) and delivery['complete']:
            rc = 0
            payload.update(completion_basis='required_files_at_deadline', result='Saved files are eligible for delivery acceptance at deadline')
    control=dict(lease_lost=cleanup_state.get('lease_lost'),
        stop_reason=('external_cancelled' if externally_cancelled else 'lease_lost' if cleanup_state.get('lease_lost') is True
                     else 'idle_timeout' if payload.get('idle_timeout')
                     else 'stage_time_exhausted' if payload.get('terminal_reason') in ('timeout','stage_time_exhausted') else None),
        terminal_reason=payload.get('terminal_reason'),native_terminal_reason=payload.get('native_terminal_reason'),
        completion_basis=payload.get('completion_basis'))
    cleanup_state.update(control,control_finalized=cleanup_state.get('renewer_stopped') is True and type(control['lease_lost']) is bool)
    payload.update(control,control_finalized=finalized_control(cleanup_state))
    try:_json(Path(cleanup_state['file']),cleanup_state)
    except OSError as exc:
        payload.setdefault('cleanup_errors',[]).append('cleanup terminal facts: '+str(exc))
        payload['cleanup_confirmed']=False
    if not payload['cleanup_confirmed'] or payload['native_turn_state']=='unresolved' or not payload['control_finalized']:rc=1
    if runtime_metadata:payload.update(runtime_metadata)
    _json(Path(response_path), payload)
    Path(log_path).write_text(json.dumps({'native_responses': calls}) + '\n')
    return rc, payload
