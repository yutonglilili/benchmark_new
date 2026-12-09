"""Pull open the door of the brown bedside table.

Program 03 of this round = the incumbent's perception ladder, seat search, drag
arc and frozen pinch gate, with ONE change: the close ladder remembers the seats
that already failed and refuses to repeat one.

Why that is a supported uncertainty: the sampled failing executions close, open
and close again at nearly the same measured point.  The measured corrections of
the ladder are ~0 in exactly those cases - the hand really is on the band's
normal and lateral position - so the retry differs only in bookkeeping (a small
height sweep, a depth dither) and meets the same 25 mm bar at the same place with
the same pads.  A retry budget spent on one pinch geometry is not a search.

So this program records every close that did not commit as a world TCP point,
and a later seat landing within 12 mm of one is moved 30 mm out of the door face
and 20 mm off the height that just failed, alternating in a deterministic
direction.  Two consequences are deliberate: the second full grasp attempt (which
re-observes and re-plans to the same nominal handle band) also lands on a
different seat instead of the one that just failed twice, and a sampled
grasp-model seat that gets rejected is remembered the same way.  The acceptance
rule is untouched - the shifted seat is executed and then judged by the same
frozen decision tool (bilateral, tight and symmetric, or no pull) - so the change
can only alter WHERE the pads try again, never whether a pinch counts as a grip.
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
