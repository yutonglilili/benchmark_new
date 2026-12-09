"""Pull open the door of the brown bedside table.

Program 03 keeps the program-01 chain and the same frozen measured pinch
decision (trial_w01_p01) but changes the seating assumption.  In the sampled
evidence the seating move often stops 0.03-0.10 m short of the pinch aim while
re-solving from the same stand-off, and the jaws then close on nothing even
though check_object_in_hand reports True; the band-derived re-seat that follows
moves only a few millimetres and stays empty.

So when the measured seat residual after the seat legs is still large, this
program treats it as an arm-reach limit rather than a band error: it steps the
base once toward the door along the door's own normal, re-solves the SAME world
pinch goal from the nearer stand-off, and closes.  Only the measured bilateral
verdict (two pads stopped on the bar) starts the pull; reseat, abandon, a
contract rejection or missing telemetry open the pads and keep the pull budget.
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
