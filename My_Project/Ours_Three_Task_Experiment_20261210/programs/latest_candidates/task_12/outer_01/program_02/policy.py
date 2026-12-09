"""Pull open the door of the brown bedside table.

Program 02 keeps the same action chain as program 01 (localize support/body/
door/handle, dock, seat a horizontal pinch behind the handle's front face,
close, then drag the door along the handle's own circle with base retreats) and
the same frozen measured pinch decision (trial_w01_p01), but changes the
recovery assumption for the failure seen most often in the sampled evidence:
the seating move stops 0.03-0.10 m beside the bar and the jaws then close on
nothing while check_object_in_hand still reports True.  The band-derived
correction there was ~0.007 m and the pinch stayed empty on the next close.

So when the measured gate reports no pad on the bar, this program does not only
repeat the band-derived re-seat: it runs a bounded search of the aim that
alternates +-half-a-handle-width sideways (starting toward the door's free
edge) at one notch deeper behind the front face, and closes there.  Only the
same bilateral measured verdict (two pads stopped on the bar) is allowed to
start the pull; every other branch opens the pads and keeps the pull budget.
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
