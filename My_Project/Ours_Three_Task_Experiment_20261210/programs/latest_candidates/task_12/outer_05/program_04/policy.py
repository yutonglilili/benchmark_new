"""Pull open the door of the brown bedside table.

Program 04 of this round = the incumbent with the two geometric corrections of
programs 02 and 03 plus the measured-pinch drag control of program 01, all three
unchanged and each still gated by the same frozen decision tool.

They act at different points of one chain, so testing them combined asks a
question none of the single-change programs answers: after a correct seat, a
pull still fails either because the pads leave the bar while the arm keeps
advancing, or because the commanded arc is derived from a guessed hinge radius
and drags the bar across the pads; and before a correct seat, the close ladder can
spend its whole retry budget on one pinch geometry.

* seat: a goal within 12 mm of a close that already failed is moved 30 mm out of
  the door face and 20 mm off the failed height, so a retry is a different seat;
* arc: r = g_out / sin(phi) from the door's own measured handle motion, adopted
  as soon as it is plausible (0.10-0.60 m), with the hinge side following the
  first two measured lateral samples and an implausible measurement treated as no
  decision;
* drag: the pull stops when the measured pad pair leaves the retain band (both
  pads above the contact floor, widest at or below the tight limit, span within
  tolerance), re-closes in place, and only a bilateral tight symmetric commit
  from the frozen tool resumes it.

No acceptance rule is loosened anywhere: every close and every re-close is judged
by `trial_w03_p01`'s commit / reseat / abandon branch, a contract rejection is a
"no decision" that forbids the pull, and missing telemetry is never repaired.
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
