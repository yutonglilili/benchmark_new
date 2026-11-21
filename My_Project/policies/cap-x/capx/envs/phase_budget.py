"""Per-phase CAP-X deadlines; no reset/retry of the enclosing seed."""
from contextlib import contextmanager, ExitStack
import json
import faulthandler
import os
from pathlib import Path
import signal
import time
import tempfile
from robolab.benchmark.active_budget import ActiveBudget

from capx.envs.timeouts import TrialTimeout, clear_trial_timeout, mark_trial_timed_out, execution_deadline, in_simulation_step


class PhaseTimeout(TrialTimeout):
    pass


def _write_status(path, payload):
    """Publish complete JSON without sharing a temporary name with other writers."""
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent,
                                     prefix=path.name + '.', suffix='.tmp',
                                     delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(payload, stream)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


@contextmanager
def phase_budget(kind, seconds, round_index):
    if seconds is None:
        yield None
        return
    monotonic_deadline = time.monotonic() + seconds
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
    handling_alarm = False

    def expire(*_):
        # Python signal handlers can themselves be interrupted by SIGALRM while
        # filesystem I/O releases the GIL. Never nest a status/budget update.
        nonlocal handling_alarm
        if handling_alarm:
            return
        handling_alarm = True
        try:
            check_deadline()
        finally:
            handling_alarm = False

    def check_deadline():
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
                    _write_status(path, {'phase': kind, 'round': round_index,
                        'deadline': time.time() + (900 if state['paused'] else remaining),
                        'status': 'running', 'active_seconds': state['used_seconds'],
                        'admission_paused': state['paused']})
                return
        signal.setitimer(signal.ITIMER_REAL, 0)
        fired = True
        mark_trial_timed_out(f'{kind} exceeded {seconds}s in round {round_index}')
        # Never inject a Python exception into Kit/PhysX callback machinery.
        # The guarded outer step raises after native work has returned.
        if kind == 'execution' and in_simulation_step():
            return
        raise PhaseTimeout(f'{kind} deadline reached')
    previous = signal.signal(signal.SIGALRM, expire)
    clear_trial_timeout()
    if kind == 'generation':
        os.environ['CAPX_ROUND_DEADLINE_EPOCH'] = str(deadline)
    try:
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_status(path, {'phase': kind, 'round': round_index, 'deadline': deadline, 'status': 'running'})
        with ExitStack() as stack:
            if kind == 'execution':
                stack.enter_context(execution_deadline(
                    monotonic_deadline, f'execution exceeded {seconds}s in round {round_index}'))
                if path:
                    # faulthandler uses a native watchdog thread, so it can dump
                    # Python stacks even when the main thread cannot handle SIGALRM.
                    diagnostic = stack.enter_context(
                        (path.parent / f'execution-timeout-round-{round_index}.stacks.log').open('w'))
                    diagnostic.write(f'pid={os.getpid()} round={round_index} budget_seconds={seconds}\n')
                    diagnostic.flush()
                    faulthandler.dump_traceback_later(
                        max(.001, monotonic_deadline - time.monotonic() + 1),
                        file=diagnostic, repeat=False)
                    stack.callback(faulthandler.cancel_dump_traceback_later)
            signal.setitimer(signal.ITIMER_REAL, max(.001, .1 if active else monotonic_deadline - time.monotonic()), .1 if active else 0)
            stack.callback(signal.setitimer, signal.ITIMER_REAL, 0)
            yield active
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        # Do not report success merely because the signal handler never ran.
        if kind == 'execution' and time.monotonic() >= monotonic_deadline:
            fired = True
        signal.signal(signal.SIGALRM, previous)
        clear_trial_timeout()
        if old_clock is None: os.environ.pop('CAPX_ACTIVE_BUDGET_FILE', None)
        else: os.environ['CAPX_ACTIVE_BUDGET_FILE'] = old_clock
        if old is None: os.environ.pop('CAPX_ROUND_DEADLINE_EPOCH', None)
        else: os.environ['CAPX_ROUND_DEADLINE_EPOCH'] = old
        if path:
            _write_status(path, {'phase': kind, 'round': round_index, 'deadline': deadline, 'status': 'timeout' if fired else 'ended'})
        if fired:
            raise PhaseTimeout(f'{kind} exceeded {seconds}s')
