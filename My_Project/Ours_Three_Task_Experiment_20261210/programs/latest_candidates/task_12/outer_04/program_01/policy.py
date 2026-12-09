"""Pull open the door of the brown bedside table.

Program 01 = the round's best chain (circular door pull, measured-band seat plus
an independent sampled-grasp seat, and a close admitted only by the frozen
decision tool) with ONE addition aimed at the recorded failure class that the
chain cannot see: 9 of the 25 failing sampled executions committed a bilateral
pinch and then lost the bar during the circular drag, where the measured pads
drifted to 0.0028/0.0158, 0.0008/0.0190, 0.0021/0.0136, 0.00098/0.04314 and
0.00252/0.00002 rad while the policy's own coarse class still called the pinch
"marginal" and kept pulling.

The close decision is left exactly as it was (trial_w03_p01: commit only for a
bilateral, tight and symmetric measured pair, with its discrete attribution
steering the re-seat).  The new capability, trial_w04_p01, is used where the
failures are: after every arc step the SAME measured 20D joint read that the
close was judged from is re-decided by the frozen signed pad-pair contract
(state, retain, signed bar_side, correction).  While it reports a retained
bilateral pinch the drag continues; as soon as it reports a definite
non-retained pair (off-centre, single pad, closed empty, or pads that never
closed on the object) the drag stops, the pads are opened inside the same effect
scope, and the banked opening is kept for the next re-seat instead of being
dragged away.  A rejection, an incomplete answer or a missing joint read is no
decision: it never authorises a pull and it is never repaired with defaults.

Nothing else is loosened: the pull is still admitted only by the frozen close
decision, and no local rule can turn a non-retained pair into a pull.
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
