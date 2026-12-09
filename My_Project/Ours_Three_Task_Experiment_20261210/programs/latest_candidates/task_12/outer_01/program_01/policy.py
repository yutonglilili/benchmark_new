"""Pull open the door of the brown bedside table.

Program 01: the current policy chain (localize support/body/door/handle, dock,
seat a horizontal pinch behind the handle's front face, close, then drag the
door along the circle its own handle follows, with base retreats along the
door normal) with the pinch decision turned into a measured capability call.

The only decision that used to be ad hoc - "is there a usable pinch, do we
pull, re-seat or give up" - is now made by the frozen generated tool
trial_w01_p01 from the public 20D joint read (left pads at indices 16/17), the
close_gripper report, the check_object_in_hand report and the declared finger
model constants.  A pull is started only for a bilateral measured pinch
(pinch_sides == 2); reseat, abandon, a contract rejection or unavailable
telemetry all open the pads, record that no pull happened, and fall back to
the policy's own measured re-seat from fresh public observations.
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
