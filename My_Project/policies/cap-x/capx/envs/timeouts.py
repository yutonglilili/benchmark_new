"""Timeout signals shared by the CaP-X trial runner and code executor."""

import os


# Keep the initial watchdog and its post-reset rearm on the same budget.
TRIAL_TIMEOUT_SECONDS = int(os.environ.get("CAPX_TRIAL_TIMEOUT_SECONDS", "1500"))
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


_pending_message: str | None = None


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

    if _pending_message is not None:
        raise TrialTimeout(_pending_message)
