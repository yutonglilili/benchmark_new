"""Pull open the door of the brown bedside table.

Program 03 = program 01 with a second, INDEPENDENT source for the seat.

The whole chain rests on one assumption: that the handle BAND measured from the
public handle cloud (front-most 8 mm, tangential median, height median) is where
a parallel jaw can close on the bar.  The dominant recorded failure is an air
close in which the hand sat exactly on that band, so the assumption itself is the
thing to test.  This program asks sample_grasp_pose for grasp poses of the same
public detection and uses the best candidate whose approach axis enters the door
face within 55 deg of the measured door normal (the circular pull rotates the
wrist about the door's vertical axis, which assumes a pinch into the door face).
Pregrasp and grasp are executed with the same joint-first Cartesian mover, then
the close is judged by the same frozen decision tool.

If the sampled seat is missing, misaligned, not reached, or rejected by the
measured gate, the program falls through to the unchanged measured-band ladder of
program 01.  So the alternative can only replace a seat that would otherwise have
closed on air, and it never loosens the acceptance rule: commit + bilateral +
two sides under the tight and symmetric limits, with a contract rejection or
missing telemetry treated as no decision.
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
