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
    """Measured-residual seat closure plus the wrist-side refinement.

    CFG_MAIN: trial_w04_p01 may buy ONE bounded base step per seat plan (two per
    episode) from the measured shortfall; trial_w01_p01 stays as the wrist-side
    check after that failed, and its infeasible_within_cone verdict may buy one
    planar-radius reposition.  The pads are only closed after a measured TCP
    residual inside 0.050 m.
    """
    return pull_core.run_episode(public, tools, pull_core.CFG_MAIN)
