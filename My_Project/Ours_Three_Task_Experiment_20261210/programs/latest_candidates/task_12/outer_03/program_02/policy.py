"""Pull open the door of the brown bedside table.

Program 02 = program 01 (same pull chain, attribution-driven re-seat, same
frozen pinch gate) plus a measured REACHABILITY guard around the seat.

The recorded failures of this round share one signature the incumbent cannot see:
the seat is not merely short.  solve_ik answers, but the joint path and the
Cartesian move both report failure and the hand stops 0.05-0.08 m to the side of
and above the bar; the jaws then close on air and the whole attempt is spent.  A
close is cheap but not free (an open and a close cost ~9 s each), so the guard
buys an executable re-seat first:

  1. re-ask for the SAME seat with the wrist rolled a half turn about its own
     approach axis - the pad geometry is identical (the pads swap sides) but the
     request lands on the arm's other IK branch;
  2. re-ask with the seat pulled 15 mm out of the door, where the arm's routed
     range is wider;
  3. if it is still out of range, step the base by the MEASURED normal shortfall
     (toward the door when the hand stopped in front of the seat, away from it
     when the hand stopped behind) and command the same absolute seat again.

Only after those attempts - and only if the measured shortfall is still large -
does the attempt close where the hand is, which is exactly what the incumbent did
immediately.  Every close is still judged by the frozen decision tool alone
(action == "commit" and grip_state == "bilateral" and pinch_sides == 2, plus the
tight and symmetric limits), so the guard can never authorise a pull: it can only
improve where the pads are closed.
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
