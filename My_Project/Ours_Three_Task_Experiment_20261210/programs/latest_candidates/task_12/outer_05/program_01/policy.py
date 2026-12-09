"""Pull open the door of the brown bedside table.

Program 01 of this round = the measured-band seat + arc drag of the incumbent,
with ONE change to the drag control: the pull now watches the MEASURED pinch.

Why that is the change worth making: every sampled failing execution that got
as far as a commit had the measurable evidence of a bar leaving the pads - the
two apertures drift asymmetric (0.0028/0.0158, 0.0008/0.0190, 0.0021/0.0136,
0.00098/0.04314 rad) while the arm keeps advancing.  The old control only stopped
on "both pads closed = empty", on a commanded-motion stall and on a budget
break, so the drift was never used to decide anything: the remaining budget was
spent dragging a part that was already gone.

The recovery is the cheapest one the geometry allows: the hand is already on the
handle, so the pads are re-closed where they are and that close is judged by
exactly the same frozen decision tool as the first close (20D joint read, the
close / in-hand reports and the declared finger model).  Only a bilateral, tight,
symmetric commit resumes the drag, and its stall/blocked counters restart from
the fresh pinch; any other branch ends the pull with the opening already banked
instead of gambling the rest of the budget.  A missing joint read is treated as
missing evidence, never as a slip, so telemetry noise cannot loosen a good grip.

The seating chain, the perception ladder and the arc geometry are the
incumbent's, unchanged, so this program differs from it in one decision only.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_HELPERS = os.path.join(_HERE, "helpers")
if _HELPERS not in sys.path:
    sys.path.insert(0, _HELPERS)

import door_pull_core as core  # noqa: E402


def run_task(public, tools):
    """Bind the given public operations and tool runtime, then run the policy."""
    core.bind(public, tools)
    core.execute()
