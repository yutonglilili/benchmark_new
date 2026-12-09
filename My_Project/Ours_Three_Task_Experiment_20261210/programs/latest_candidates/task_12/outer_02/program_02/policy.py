"""Pull open the door of the brown bedside table.

Program 02 = program 01 (the round-best chain with the pinch decision made by
the frozen tight-and-symmetric gate trial_w02_p01) plus a recovery for the
dominant recorded failure of this round: a close that measured BOTH pads below
the contact floor, i.e. the jaws met each other with nothing between them.

The incumbent re-seat already corrects the measured depth along the door normal
and the measured lateral offset from the handle band, so a pinch that stopped
in front of, behind or beside the bar is re-aimed correctly.  When the hand sat
on the handle's own normal/lateral position and the jaws still closed on air,
those two measured corrections are ~0 and the ladder repeats the same seat and
the same air close.  The height of the pinch centre relative to the measured
handle band is the one degree of freedom that ladder never corrects, so after an
air close the next seat goal is offset vertically by Z_SWEEP_M on alternating
sides of the measured band.  The pads are already open at that point (the gate
opens them for every non-commit), so the sweep costs one seat move, not a
release.

Every pull is still admitted only by the frozen acceptance rule
(action == "commit" and grip_state == "bilateral" and pinch_sides == 2) over a
pinch that is also tight (<= 0.010875 rad) and symmetric (<= 0.0025 rad); a
contract rejection, unusable telemetry or any other label opens the pads and
re-seats instead of pulling.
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
