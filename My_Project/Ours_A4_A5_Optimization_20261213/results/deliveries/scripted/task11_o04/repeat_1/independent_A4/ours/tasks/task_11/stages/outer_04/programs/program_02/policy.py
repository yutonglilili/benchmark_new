import os
import sys

_HERE = None
try:
    _HERE = os.path.dirname(os.path.abspath(__file__))
except Exception:
    _HERE = None
if _HERE and _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import pull_core


def run_task(public, tools):
    """Closure-only seat path with up to TWO closed correction cycles.

    CFG_LEAN: the wrist-side refinement tool is not wired, so no verdict except
    a MEASURED TCP residual inside 0.050 m can produce a grip.  After each
    bounded correction the shortfall is re-measured and, if the seat gate is
    still missed, a fresh closure plan is built from the NEW measurement (never
    from the old one), up to two cycles per plan and four per episode.
    """
    return pull_core.run_episode(public, tools, pull_core.CFG_LEAN)
