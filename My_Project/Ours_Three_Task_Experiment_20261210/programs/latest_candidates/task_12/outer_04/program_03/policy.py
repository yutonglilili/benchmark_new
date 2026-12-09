"""Pull open the door of the brown bedside table.

Program 03 = program 02's signed pinch decision at the close and on every arc
step, plus a distinct RECOVERY for a pinch that is lost mid-drag.

The recorded failures show the committed pairs were tight and symmetric and the
bar then slid out of them during the circular drag, i.e. the hand was still at
the door when the pair failed.  Aborting to a full re-observe / re-plan costs a
whole seating ladder; instead, when the signed decision reports a definite
non-retained pair, this program spends ONE bounded local re-pinch: the pads are
opened, the decision's own correction selects a short move (shift toward the
reported bar side, or come back out of the door when the pads ran past the bar),
the gripper is closed again and the same measured joint read is re-decided.  If
it is retained again the arc resumes from the measured opening; otherwise the
drag is given up and the banked opening is kept for the outer re-seat.

Everything else is the same: a pull is admitted only by a retained bilateral
pinch under the declared limits, a rejection or missing telemetry is no
decision, and the local re-pinch can never widen those limits - it only produces
another measured close that the same frozen tool must accept.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_HELPERS = os.path.join(_HERE, "helpers")
if _HELPERS not in sys.path:
    sys.path.insert(0, _HELPERS)

import door_pull_core as core  # noqa: E402


def run_task(public, tools):
    """Bind the given public operations and run the door-pull policy."""
    core.bind(public, tools)
    core.execute()
