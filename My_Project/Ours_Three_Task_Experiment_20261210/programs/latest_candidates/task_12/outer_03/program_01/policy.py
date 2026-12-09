"""Pull open the door of the brown bedside table.

Program 01 = the round's best program (circular door pull whose pinch is
admitted ONLY by the frozen decision tool) with the decision tool upgraded to
this round's frozen candidate trial_w03_p01, whose output adds one discrete
failure_attribution per close attempt.

The pull chain is unchanged: localize support/body/door/handle, dock to the
planner pose, seat a horizontal pinch behind the handle's measured front face at
the handle band's own height, close, and pull the door along the circle its own
handle must follow while the wrist yaw follows the measured opening and the base
steps back along the door's own normal.

What changes is the re-seat after a rejected close.  The incumbent re-seated on
the measured depth and lateral shortfall only, so a close that measured nothing
between the pads repeated the same line (its own comment notes that in an air
close those two measured corrections are ~0).  The attribution now selects where
the next seat goes: wide_pair deepens and sweeps the height the other way,
asymmetric_pair takes a larger share of the measured lateral offset and comes
back out a little, unilateral_miss spends the full measured lateral offset,
slipped_past pulls OUT of the door, unattributed_contact closes again slightly
shallower, and no_object - when the measured corrections are already ~0 - sweeps
the height either side of the band and dithers the depth, i.e. searches a small
box instead of one line.

A pull is still admitted only by action == "commit" AND grip_state ==
"bilateral" AND pinch_sides == 2 over a pinch that is also tight (widest pad
<= 0.010875 rad) and symmetric (|left - right| <= 0.0025 rad).  A contract
rejection, unusable telemetry, any other label, or a failed tool invocation
forbids the pull: the pads are opened, the reason is recorded, and the attempt
re-seats or returns without pulling.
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
