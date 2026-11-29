"""Timeout signals shared by the CaP-X trial runner and code executor."""

import os
import time
from contextlib import contextmanager


# Project benchmark default. The official CAP-X runner has its own upstream
# default, but unified runs must enforce the configured total trial budget.
TRIAL_TIMEOUT_SECONDS = int(os.environ.get("CAPX_TRIAL_TIMEOUT_SECONDS", "1800"))
if TRIAL_TIMEOUT_SECONDS < 1:
    raise ValueError("CAPX_TRIAL_TIMEOUT_SECONDS must be positive")


class TrialTimeout(BaseException):
    """Uncatchable-by-default signal that aborts the current trial attempt.

    Agent-generated programs commonly use ``except Exception`` around motion
    and perception calls.  A normal ``TimeoutError`` is an ``Exception`` and
    can therefore be mistaken for an ordinary tool failure.  Inheriting
    directly from ``BaseException`` keeps the trial watchdog outside that
    error-handling path, like ``KeyboardInterrupt`` and ``SystemExit``.
    """


_simulation_step_depth = 0

def in_simulation_step() -> bool:
    return _simulation_step_depth > 0


_pending_message: str | None = None
_execution_deadline: tuple[float, str] | None = None


@contextmanager
def execution_deadline(deadline: float, message: str):
    """Independent elapsed-time check; a lost/disarmed SIGALRM cannot disable it."""
    global _execution_deadline
    previous = _execution_deadline
    _execution_deadline = (deadline, message)
    try:
        yield
    finally:
        _execution_deadline = previous


def mark_trial_timed_out(message: str) -> None:
    """Record that the active attempt exhausted its wall-clock budget."""

    global _pending_message
    _pending_message = message


def clear_trial_timeout() -> None:
    """Clear timeout state before and after one trial attempt."""

    global _pending_message
    _pending_message = None


def raise_if_trial_timed_out() -> None:
    """Raise at a safe Python boundary if SIGALRM was caught below it."""

    if _execution_deadline is not None and time.monotonic() >= _execution_deadline[0]:
        mark_trial_timed_out(_execution_deadline[1])
    if _pending_message is not None:
        raise TrialTimeout(_pending_message)


def guard_simulation_step(step):
    """Re-raise swallowed Kit callback timeouts at the outer Python boundary.

    Install only on the CAP-X backend's environment step. This leaves actions,
    physics settings and tool algorithms untouched.
    """
    from functools import wraps

    @wraps(step)
    def guarded(*args, **kwargs):
        global _simulation_step_depth
        raise_if_trial_timed_out()
        _simulation_step_depth += 1
        try:
            return step(*args, **kwargs)
        finally:
            _simulation_step_depth -= 1
            raise_if_trial_timed_out()

    return guarded
