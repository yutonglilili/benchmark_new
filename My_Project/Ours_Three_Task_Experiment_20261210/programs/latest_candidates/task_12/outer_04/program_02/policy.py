"""Pull open the door of the brown bedside table.

Program 02 = the same chain with the frozen signed pad-pair contract,
trial_w04_p01, as the ONLY pinch decision: at the close and on every step of the
pull arc.

At the close it replaces the previous revision's discrete action/attribution
answer with a signed pad-pair geometry (seated_bilateral / off_centre /
single_pad / closed_empty / pads_not_seated_wide plus retain, the signed
bar_side and a correction).  A pull is admitted only while `retain` is true AND
the echoed pair really is bilateral, tight and symmetric under the declared
limits; a definite non-retained pair opens the pads and selects the next seat by
`correction` - 'shift_lateral' moves toward the reported bar side (using the
measured handle-band offset whenever it is large enough to be real, and the
signed side only to break the ~0 tie), 'deepen' moves the seat further in - so
the re-seat is steered by a signed geometry instead of an unsigned label.

On the arc every step is re-decided from the same measured joint read; a
non-retained pair stops the drag and opens the pads inside the effect scope,
keeping the banked opening for the next re-seat.  A contract rejection, an
incomplete answer or a null joint read is no decision: never a pull, never
defaulted, and a runtime failure of the tool falls back only to the policy's own
strict measured rule with the same limits.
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
