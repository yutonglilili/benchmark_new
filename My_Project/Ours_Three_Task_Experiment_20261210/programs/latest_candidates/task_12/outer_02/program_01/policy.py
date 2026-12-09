"""Pull open the door of the brown bedside table.

Program 01 keeps the whole round-best manipulation chain of the incumbent
(localize support/body/door/handle, dock, seat a horizontal pinch behind the
handle's front face, close, then drag the door along the circle its own handle
follows, with base retreats along the door normal) and changes ONE decision: the
ad-hoc "is this close attempt a usable pinch, do we pull, re-seat or abandon"
step is now made by the frozen generated tool trial_w02_p01 from the public 20D
joint read (left pads at indices 16/17), the close_gripper report, the
check_object_in_hand report, the policy's own finger model
(FINGER_FLOOR_RAD = 0.002 rad, FINGER_OPEN_LIMIT_RAD = 0.0435 rad) and the two
explicit usability limits of that contract (TIGHT_PAD_LIMIT_RAD = 0.010875 rad,
PAD_SPAN_TOLERANCE_RAD = 0.0025 rad).

A pull therefore starts only for a bilateral measured pinch of two pads that are
also seated TIGHT and SYMMETRIC (widest pad at or below the tight-pad limit and
|left - right| at or below the span tolerance).  The recorded failing close
attempts of this round were wide and asymmetric pad pairs (e.g. 0.0088/0.0194,
0.0131/0.0180, 0.0426/0.0099, 0.0162/0.0365 rad) that the previous gate pulled
on; they now open the pads, record the measurement and re-seat on the measured
shortfall instead of spending the pull phase on them.  A contract rejection, a
branch that fails the acceptance rule and unavailable telemetry all open the
pads, record that no pull happened, and fall back to the policy's own strict
measured re-seat from fresh public observations.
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
