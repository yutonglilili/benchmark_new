"""Per-phase CAP-X deadlines; no reset/retry of the enclosing seed."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import time
import tempfile
from robolab.benchmark.active_budget import ActiveBudget

from capx.envs.timeouts import TrialTimeout, clear_trial_timeout, mark_trial_timed_out


class PhaseTimeout(TrialTimeout):
    pass


@contextmanager
def phase_budget(kind, seconds, round_index):
    deadline = time.time() + seconds
    path = Path(os.environ['CAPX_STAGE_STATUS']) if os.environ.get('CAPX_STAGE_STATUS') else None
    old = os.environ.get('CAPX_ROUND_DEADLINE_EPOCH')
    old_clock = os.environ.get('CAPX_ACTIVE_BUDGET_FILE')
    active = None
    if kind == 'generation' and os.environ.get('CAPX_EXCLUDE_ADMISSION_WAIT') == '1':
        base = path.parent if path else Path(tempfile.mkdtemp(prefix='capx-budget-'))
        active = ActiveBudget(base / f'generation-budget-{round_index}.json')
        active.initialize(seconds)
        os.environ['CAPX_ACTIVE_BUDGET_FILE'] = str(active.path)
    fired = False
    def expire(*_):
        nonlocal fired
        if active:
            try:
                state = active.snapshot(nonblocking=True)
            except BlockingIOError:
                return  # A signal must never wait on a lock held by this thread.
            remaining = state['remaining_seconds']
            if state['paused'] and time.time()-state.get('paused_since', time.time()) >= 900:
                signal.setitimer(signal.ITIMER_REAL, 0)
                raise RuntimeError('CAP-X admission/startup watchdog exceeded')
            if remaining > 0:
                if path:
                    temporary = path.with_suffix('.tmp')
                    temporary.write_text(json.dumps({'phase': kind, 'round': round_index,
                        'deadline': time.time() + (900 if state['paused'] else remaining),
                        'status': 'running', 'active_seconds': state['used_seconds'],
                        'admission_paused': state['paused']}))
                    temporary.replace(path)
                return
        signal.setitimer(signal.ITIMER_REAL, 0)
        fired = True
        mark_trial_timed_out(f'{kind} exceeded {seconds}s in round {round_index}')
        raise PhaseTimeout(f'{kind} deadline reached')
    previous = signal.signal(signal.SIGALRM, expire)
    clear_trial_timeout()
    if kind == 'generation':
        os.environ['CAPX_ROUND_DEADLINE_EPOCH'] = str(deadline)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'phase': kind, 'round': round_index, 'deadline': deadline, 'status': 'running'}))
        temporary.replace(path)
    signal.setitimer(signal.ITIMER_REAL, .1 if active else seconds, .1 if active else 0)
    try:
        yield active
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        clear_trial_timeout()
        if old_clock is None: os.environ.pop('CAPX_ACTIVE_BUDGET_FILE', None)
        else: os.environ['CAPX_ACTIVE_BUDGET_FILE'] = old_clock
        if old is None: os.environ.pop('CAPX_ROUND_DEADLINE_EPOCH', None)
        else: os.environ['CAPX_ROUND_DEADLINE_EPOCH'] = old
        if path:
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps({'phase': kind, 'round': round_index, 'deadline': deadline, 'status': 'timeout' if fired else 'ended'}))
            temporary.replace(path)
        if fired:
            raise PhaseTimeout(f'{kind} exceeded {seconds}s')
