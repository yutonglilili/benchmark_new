"""Pull open the door of the brown bedside table.

Program 02 of this round = the incumbent's perception ladder, seating chain and
drag control with ONE change: the pull arc is calibrated from the door's own
measured motion instead of from the "hinge is at the panel's far front edge"
prior.

Why that is a supported uncertainty: the incumbent clamps that prior to
0.12-0.48 m and only accepts a measured correction of 20-160 mm, so the radius
that every commanded chord is derived from is, most of the time, a guess about
the panel.  On this object the guess can be wrong in both directions - a
picture-frame door whose front face ends well inside the hinge, or a hinge inset
from the visible edge - and a radius error does not show up as a small offset: it
scales each commanded step's angle, so the pads are dragged across the bar
rather than along the arc, which is exactly the way a held handle is lost.

The measurement itself is already in the perception: for a handle that moves on
the circle, the chord (g_lat, g_out) subtends the measured opening angle at the
hinge, so r = g_out / sin(phi) is exact.  This program adopts that value as soon
as it is physically plausible (0.10-0.60 m) and lets the hinge side follow the
first two measured lateral samples, with an explicit "implausible measurement is
no decision" branch that keeps the arc it already had.  Nothing else changes, so
the program isolates this one geometric assumption.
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
