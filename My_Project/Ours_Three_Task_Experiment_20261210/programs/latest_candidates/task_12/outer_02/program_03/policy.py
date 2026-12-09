"""Pull open the door of the brown bedside table.

Program 03 = program 01 (the round-best chain with the pinch decision made by
the frozen tight-and-symmetric gate trial_w02_p01) plus one PRE-close check that
the seat ladder of the incumbent does not make: the measured height of the
pinch centre against the measured height of the handle band.

The recorded failing closes of this round are dominated by the jaws meeting each
other (both pad apertures below the contact floor), which happens when the pinch
centre is not on the bar.  The incumbent corrects the measured depth along the
door normal and the measured lateral offset before it closes again, and it
accepts a seat up to 0.040 m short and closes anyway - but a hand that is one
pad-height off the bar closes on air however well it is centred along the door
normal and laterally, and none of those corrections looks at height.  Before
each close, the measured TCP height is therefore compared with the height of the
handle band measured in the same front frame, and one bounded vertical move
(<= 0.020 m, only when the error exceeds 0.008 m) is spent on it.

The pull is still admitted only by the frozen acceptance rule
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
