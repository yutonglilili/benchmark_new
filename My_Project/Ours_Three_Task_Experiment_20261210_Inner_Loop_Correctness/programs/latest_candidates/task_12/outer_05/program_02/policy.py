"""Pull open the door of the brown bedside table (Lift2, single stage).

Plan (all coordinates from public observations only):
  1. localize the support (white table) and the brown cabinet with a prompt
     ladder plus point-count / span / height / base-distance gates;
  2. dock to a planner pose built from the two world clouds (index 3), with a
     support-anchored lane stand-off as the fallback;
  3. from the docked view re-observe, build the door's own front frame
     (outward normal n, lateral axis t, front-face projection), measure the
     thin handle's front face in that SAME frame, and seat a horizontal pinch
     behind the handle's front face at the handle's own height.  The seat is
     closed-loop: the measured Cartesian residual is pushed out once, and the
     pinch is deepened once if the TCP ended up in front of the handle face;
  4. verify the pinch from the FINGER joints (entries 16/17) with the
     generated four-way verdict, and let that verdict - not the
     close_gripper / check_object_in_hand booleans, which are recorded only
     as evidence - decide the branch: bilateral_contact starts the pull;
     single_pad_contact gives the bar back and re-seats on the measured
     offset; open re-approaches the pregrasp; closed_empty abandons the
     grasp instead of pushing the door with a shut hand.  The same two
     joints are re-read after every pull step and the door is banked at the
     opening it reached as soon as the pads stop reporting a bilateral
     contact, so a dropped pinch is never dragged through the panel);
  5. drag the door open along the circle its own handle must follow.  The
     circle's RADIUS is the measured distance from the handle to the door's
     FAR front-face edge (the hinge edge, ~0.34 m on a bedside-table door) and
     its hinge side is the far edge from the handle, corrected once by the
     measured lateral travel of the handle.  Each goal is an ABSOLUTE point on
     that circle one bite further open than the MEASURED opening, so the hand
     keeps being pulled back onto the arc instead of accumulating an off-arc
     drag from wherever the TCP drifted, and the commanded angle can never run
     far ahead of the real door.  (The first version of this policy used the
     handle-to-panel-centre distance, 0.16 m, as the radius; that made every
     commanded angle ~2.3x too steep, the pull turned toward the hinge, and
     the pinch was dragged off the 25 mm handle bar after 15-21 deg.)  Stop
     when the measured opening is large, when the door stops turning under a
     still-moving hand, when the fingers report an empty pinch, or when the
     phase budget is spent; a retained pinch is kept to the end so a released
     door cannot swing shut first.
  6. keep the pinch able to survive the swing: the commanded wrist yaw follows
     the measured opening (the bar rotates inside the fingers otherwise), and
     because the door face swings back toward the robot and reaches the Lift2
     body (0.30 m tucked / 0.41 m with the arm out) at about 20 deg, the base
     is stepped back ALONG THE DOOR'S OWN NORMAL - the direction the handle
     itself travels - whenever the measured door plane gets closer than a
     stand-off floor.  That is where the previous version stopped: it pulled a
     21 deg opening into its own chassis and the bar left the pads.

Round-3 seating notes: the seating move is executed as a JOINT path with a
fixed number of control steps (max_steps), and a seating target that only the
arm's FAR IK branch can reach (~2.3-2.7 rad of shoulder travel) ran out of
steps mid-swing: the TCP then stopped 0.06-0.10 m to one SIDE of the bar and
the jaws closed on air, on every recorded short seat.  The seat is now given
enough control steps and, while the measured residual is still large, re-solved
from the configuration the arm actually reached (each fresh solve_ik only needs
the remainder) BEFORE the first close; the retry after an empty close moves by
the FULL measured offset instead of a 24 mm nudge; and a re-observed handle
that jumps - or cannot be segmented at all - while the door is still shut is
replaced by the twice-confirmed first estimate, because with the arm parked on
the bar the second view returns the forearm/upper panel instead (the old code
then fell through to an edge pinch whose pose was IK-infeasible).

A4 (round-4) control notes.  Two consumer-side conditions were measured on the
last 12-seed sample and are repaired here; the geometry, the docking and the
grasp ladder are unchanged.

(1) The "closed on nothing" floor of the inline three-way finger rule sat at
    0.0060 rad, i.e. INSIDE the band of apertures the accepted seats actually
    measured (the four successes seated at a max pad displacement of
    0.00625-0.00755 rad, while a measured empty close reads 0.0-0.00021 rad).
    A clean, almost perfectly symmetric two-pad pinch at [0.00580, 0.00596] rad
    was therefore released as "empty" without a single pull step.  The floor is
    now 0.0015 rad - the frozen closed band of the four-way pinch verdict and of
    the seat-time aperture veto - so one measurement can no longer be "held" for
    the pull gate and "shut" for the release, and the same line is used at the
    seat and after every pull step.

(2) Every close and every pull step carries its own verdict context in
    RESULT["gates"] / RESULT["grips"] / RESULT["pull_checks"], so the decision
    behind each physical action is attributable to that measurement instead of
    to whichever action happened last.

Round-4b control notes (A4).  The measured bottleneck in the last sample was
the Cartesian arm path itself, so that path is repaired here; the seating
ladder, the docking and the grip thresholds are left alone.

(a) move_hand was also tried with a homogeneous (2, 4) stacking of the two
    parts; the recorded runtime rejected that shape on 78 of 78 calls, so the
    Cartesian servo never contributed.  Only the frozen
    target_pose=(position_xyz, quaternion_xyzw) pair is sent now.
(b) The Cartesian attempt used to be judged with a `before` reading captured
    BEFORE the preceding joint leg, so a truncated joint step could be credited
    to it.  Every attempt now measures its own TCP displacement from the state
    that attempt started in.
(c) A joint leg that stops short is re-solved from the arm the executor
    actually reached before the Cartesian path is tried, and a pull step counts
    as progress only when the MEASURED TCP moved or the MEASURED opening grew -
    never on an executor boolean.
(d) solve_ik branch preference (CFG["ik_pick"]) is enabled: recorded seats took
    the far arm branch, which the fixed step budget could not finish.
(e) The seat/pull branch is decided by the frozen generated four-way verdict
    (CFG["gate"]="candidate", alias "trial_w01_p01"), so its normal output
    (pull / re-seat / re-approach / abandon) really drives the robot and not
    just the log.  The control program of this round keeps the same seat repair
    under the incumbent inline three-way rule (CFG["gate"]="legacy", no tool
    declared), which isolates the gate as the only difference.
(f) The "never seated" / "never turned" recoveries are enabled here
    (CFG["fresh_view_reseat"] with a measured back-off before the fresh view,
    and CFG["hinge_retry"]), so both are available when the gate reports no
    usable pinch or the pull produces no measured opening.

Quaternion conventions: get_object_pose/solve_ik take WXYZ; TCP getters,
move_hand and sampled poses take XYZW.

Round-5 (A4) seat notes.  The measured bottleneck in the last sample is the
seat, not the pull: every success reached a bilateral_contact close and no
failure did, and the recorded failures sit in three groups - a close that
leaves BOTH pads wide open (0.016/0.036, 0.008/0.017, 0.015/0.024 rad, so the
jaws never touched the bar), a close on nothing (<= 0.0006 rad) and a
single-pad close after which the handle could no longer be observed.  This
program therefore treats the measured seat as data instead of as an executor
acknowledgement:

  * seat_residual() computes, from the public handle band and the public TCP
    pose only, how deep the hand is behind the handle's front face, how far
    sideways from the band centre and how far off in height, and that vector is
    logged for EVERY close (RESULT["seat_checks"], RESULT["grips"]).
  * when the measured residual is large (or the joint leg reported that it
    stopped short), ONE bounded corrective leg is commanded along that
    measured residual and the residual is re-measured - still before the close.
  * a close whose two pads both stay above WIDE_OPEN_RAD never reached the bar;
    it is reported as "single_pad_wide" and the attempt is abandoned so the
    existing fresh-view re-seat rebuilds the handle band from a clear view,
    instead of three closes against the same cached offset (which is what the
    recorded failure did).

This program adds the SEAT VETO branch on top of that seat repair
(CFG["seat_veto"], SEAT_VETO_M): while the measured residual says the hand is
more than SEAT_VETO_M off the bar, the jaws are not closed at all.  Up to two
bounded corrective legs spend the budget on the residual itself; if the hand is
still off the bar afterwards the attempt is abandoned with the jaws open and the
caller re-observes, so a close is never commanded from a seat the measurement
says is off the bar.  The measured residual therefore GATES the close command
(control flow), not only its log.
"""

import math
import time

import numpy as np

T0 = time.time()
HALT = [False]                 # set once the episode context is expired
BASE = [None, None]            # last measured (world xyz, yaw)
SCENE = {"support": None, "body": None, "door": None, "handle": None}
HANDLE_MEM = [None]            # last accepted handle point (world)
AIM_MEM = [None]               # last accepted aim/pregrasp/band of THIS door
MEM_GUARD = [False]            # armed while the door has never been opened
ORIGIN = {"t": None, "n": None}  # first front frame: keeps the opening
                                 # angle absolute across re-plans

TASK_TEXT = "Pull open the door of the brown bedside table."

# ---- time budget (seconds from policy start) -------------------------------
HARD_END_S = 286.0
DOCK_END_S = 110.0
GRASP_END_S = 150.0
PULL_END_S = 258.0

# ---- prompts ---------------------------------------------------------------
SUPPORT_PROMPTS = ("white table", "tabletop", "table", "white desk", "desk")
BODY_PROMPTS = ("brown bedside table", "bedside table", "nightstand",
                "brown cabinet", "wooden cabinet", "cabinet", "wooden box")
DOOR_PROMPTS = ("cabinet door", "door panel", "brown door",
                "bedside table door", "door")
HANDLE_PROMPTS = ("door handle", "handle", "cabinet handle", "drawer handle",
                  "door knob", "knob")

# ---- perception gates ------------------------------------------------------
MIN_SUPPORT_POINTS = 150
MIN_BODY_POINTS = 60
MIN_DOOR_POINTS = 25
MIN_HANDLE_POINTS = 6
MAX_BODY_SPAN_M = 1.10
MAX_DOOR_SPAN_M = 0.90
MAX_HANDLE_SPAN_M = 0.28
SUPPORT_Z_BAND = (0.15, 1.40)
BODY_Z_BAND = (0.20, 1.75)
MAX_BASE_DIST_M = 6.0
MIN_BASE_DIST_M = 0.18

# ---- manipulation constants ------------------------------------------------
ARM = 0
STEP_RAD = 0.175                # angular bite of one drag segment (~10 deg)
STEP_MIN_M = 0.026              # smallest chord we command
STEP_MAX_M = 0.045              # largest chord a held part can still follow
MAX_VDZ_M = 0.015              # one height correction
SEAT_DEEP_M = 0.018            # pinch centre behind the part's front face
SEAT_SHALLOW_M = 0.011
PREGRASP_M = 0.060
PHI_TARGET_DEG = 85.0
MAX_PULL_STEPS = 10
MAX_ATTEMPTS = 2
RESEAT_END_S = 150.0           # only start a second grasp before this
SEAT_TOL_M = 0.015             # accepted seat residual
SEAT_ACCEPT_M = 0.040          # a seat this short is worth closing anyway
SEAT_BUDGET_S = 62.0           # wall clock for ONE grasp attempt
SEAT_STEPS = 45                # control steps of ONE seating move.  The
                               # executor advances the joint path by ~0.18 rad
                               # per control step, so the 14 used before could
                               # not finish the 2.3-2.7 rad shoulder swing that
                               # every short seat needed; 45 leaves it room.
SEAT_LEGS = 3                  # seat moves allowed before the FIRST close
DEEPEN_M = 0.010               # fallback depth increment between closes
SEAT_TARGET_M = 0.011           # wanted pinch depth behind the handle front
LATERAL_FIX_M = 0.012          # sideways fix when one pad never touched
RETRY_LAT_MAX_M = 0.100        # a short seat lands up to this far beside the bar
RETRY_DEPTH_MAX_M = 0.100      # ... and up to this far in front of it
RETRY_BACK_MAX_M = 0.030       # only a little correction back out of the door
HANDLE_MEM_TOL_M = 0.055       # re-observed handle this far from memory = junk
STEP_CAP_M = 0.050             # largest commanded pull step (grip shock)
BLOCKED_ADV_M = 0.010          # an arm step this small = door resisted
HINGE_FLIP_LAT_M = 0.020       # measured lateral travel that flips the side
GRIP_MIN_RAD = 0.0015          # both fingers below this = closed on nothing;
                               # this is the frozen closed band of the four-way
                               # verdict.  The old 0.0060 sat INSIDE the observed
                               # seated band (accepted seats measured max pad
                               # displacement 0.00625-0.00755 rad; empty closes
                               # read 0.0-0.00021 rad), so a clean symmetric
                               # pinch at [0.00580, 0.00596] rad was released as
                               # "empty" and never pulled.
GRIP_OPEN_RAD = 0.0435         # a finger here never left its open limit
MAX_NUDGES = 1
MAX_RETREATS = 8               # base steps back while the door is held
RETREAT_M = 0.120              # largest base step along the door normal
RETREAT_MIN_M = 0.060
DOOR_CLEAR_KEEP_M = 0.40       # door face -> base centre stand-off floor
DOOR_CLEAR_TARGET_M = 0.48     # stand-off a retreat restores
REACH_MIN_M = 0.26
DEFAULT_RADIUS_M = 0.30         # fallback hinge radius (handle->far edge)
MIN_RADIUS_M = 0.12
MAX_RADIUS_M = 0.48
NUDGE_M = 0.12
LANE_STANDOFF_M = 0.46

# ---- consumer-side repairs -------------------------------------------------
# A retained pinch whose pads stop at different depths is still around the bar:
# the one recorded success pulled through [0.00200, 0.01880] and
# [0.00441, 0.01280] rad, so only an aperture that is OPEN or SHUT is a lost
# grip.  The pull therefore continues while the measured max pad displacement
# stays off its closed limit and the pad asymmetry stays inside this band.
PULL_KEEP_RAD = 0.0040
PULL_KEEP_ASYM = 0.020
# Verdicts whose grip still authorises a base step back along the door normal.
# The incumbent wrote this set with the three-way vocabulary (held/marginal),
# so once the pull ran under a four-way verdict ("bilateral_contact") the
# retreat below could never fire again - on the recorded success every one of
# the three retreats happened under the three-way label.
RETREAT_GRIPS = ("held", "marginal", "bilateral_contact", "single_pad_keep")
# Measured-aperture veto: a "pinch" whose pads never left their closed limit,
# or never left their open limit, is not a pinch whatever a label says.
APERTURE_MIN_RAD = 0.0015
APERTURE_OPEN_RAD = 0.040
# A close that leaves BOTH pads above this never got a pad onto the bar.  It is
# not a near-miss to be nudged again: the recorded failure closes read
# 0.016/0.036, 0.008/0.017 and 0.015/0.024 rad, i.e. the close never reduced the
# aperture at all, and re-seating at the same measured offset reproduced the
# same miss three times in a row.
WIDE_OPEN_RAD = 0.0060
# Measured seat residual (m) that buys ONE extra corrective leg before a close.
SEAT_FIX_M = 0.022
SEAT_FIX_MAX_M = 0.060
# Measured residual (m) above which this program refuses to close at all: the
# hand is measurably off the bar, so a close would only burn a grip attempt
# (and, on the recorded seeds, either leave both pads wide open or run them to
# their closed limit).  Two corrective legs are spent first.
SEAT_VETO_M = 0.032
# Arm travel (rad, worst joint) above which a solve_ik answer is treated as a
# DIFFERENT arm branch and the near alternatives are probed.
IK_NEAR_RAD = 0.70
IK_PICK_OFFSETS = ((0.0, 0.0, 0.012), (0.012, 0.0, 0.0), (0.0, 0.012, 0.0))

RESULT = {}
# Which close / pull step a pinch verdict belongs to.  Set immediately before
# each pinch_gate() call so every verdict is recorded with its own physical
# context instead of being attributed to whichever action happened last.
GATE_CTX = [None]
# ---------------------------------------------------------------------------
# A4 binding: live public robot API + the generated pinch classifier
#
# The public Lift2 operations arrive through the `public` argument of
# run_task(); they are not module globals.  These thin forwarders bind every
# robot call of this run to that live public object, so the geometry and
# planning code below stays readable while never touching a bare API name.
# ---------------------------------------------------------------------------
PUB = [None]
TOOLS = [None]
BANKED = [{"deg": 0.0, "steps": 0}]

CFG = {
    # "candidate": gate the pull phase on the frozen four-way pinch verdict.
    # "legacy":    keep the incumbent inline three-way finger rule instead.
    "gate": "candidate",
    "alias": "trial_w01_p01",
    # Recover from a non-bilateral pinch by withdrawing the hand, re-observing
    # the handle from a clear view and re-planning the seat (instead of moving
    # by the offsets measured against the cached handle band).
    "fresh_view_reseat": True,
    # When a held pinch is dragged but the door never turns, re-anchor the same
    # arc on the OTHER hinge side once before calling the door immovable.
    "hinge_retry": True,
    # Step the base back along the door's own normal when the measured opening
    # stops advancing under a still-commanded hand, instead of ending the pull.
    "stall_retreat": True,
    # Prefer the solve_ik branch that needs the least arm travel from the
    # configuration the arm actually holds.
    "ik_pick": True,
    # Never close the jaws on a hand that the measured seat residual says is
    # off the bar: spend the moves on correction instead.
    "seat_veto": True,
}

PINCH_STATES = ("bilateral_contact", "single_pad_contact", "open", "closed_empty")


def _pub(name):
    public = PUB[0]
    if public is None:
        raise RuntimeError("public API is not bound for %r" % (name,))
    fn = getattr(public, name, None)
    if fn is None and isinstance(public, dict):
        fn = public.get(name)
    if fn is None:
        raise AttributeError("public API has no operation %r" % (name,))
    return fn


def get_robot_position(*args, **kwargs):
    return _pub("get_robot_position")(*args, **kwargs)


def get_current_joint_positions(*args, **kwargs):
    return _pub("get_current_joint_positions")(*args, **kwargs)


def get_current_eef_pose(*args, **kwargs):
    return _pub("get_current_eef_pose")(*args, **kwargs)


def get_env_observation(*args, **kwargs):
    return _pub("get_env_observation")(*args, **kwargs)


def get_object_pose(*args, **kwargs):
    return _pub("get_object_pose")(*args, **kwargs)


def get_navigation_pose(*args, **kwargs):
    return _pub("get_navigation_pose")(*args, **kwargs)


def navigate_relative(*args, **kwargs):
    return _pub("navigate_relative")(*args, **kwargs)


def navigate_to_pose(*args, **kwargs):
    return _pub("navigate_to_pose")(*args, **kwargs)


def solve_ik(*args, **kwargs):
    return _pub("solve_ik")(*args, **kwargs)


def move_to_joint_positions(*args, **kwargs):
    return _pub("move_to_joint_positions")(*args, **kwargs)


def move_hand(*args, **kwargs):
    return _pub("move_hand")(*args, **kwargs)


def close_gripper(*args, **kwargs):
    return _pub("close_gripper")(*args, **kwargs)


def open_gripper(*args, **kwargs):
    return _pub("open_gripper")(*args, **kwargs)


def check_object_in_hand(*args, **kwargs):
    return _pub("check_object_in_hand")(*args, **kwargs)


def point_prompt_molmo(*args, **kwargs):
    return _pub("point_prompt_molmo")(*args, **kwargs)


def segment_sam3_point_prompt(*args, **kwargs):
    return _pub("segment_sam3_point_prompt")(*args, **kwargs)


def save_current_observation(*args, **kwargs):
    return _pub("save_current_observation")(*args, **kwargs)


def grasp_deadline():
    """Last moment at which this grasp attempt may still close the jaws.

    A run that has banked no opening at all has nothing to lose by spending its
    remaining pull budget on one more freshly observed seat; a run that has
    already turned the door must protect its banked angle instead.
    """
    try:
        banked = float((BANKED[0] or {}).get("deg") or 0.0)
    except Exception:
        banked = 0.0
    return GRASP_END_S if banked >= 5.0 else PULL_END_S - 45.0


# ---------------------------------------------------------------------------
# pinch verdicts
# ---------------------------------------------------------------------------
def _fmt_pair(fingers):
    if fingers is None:
        return "n/a"
    try:
        return "[%.4f, %.4f]" % (float(fingers[0]), float(fingers[1]))
    except Exception:
        return "n/a"


def inline_state(pair):
    """The frozen four-way rule, recomputed locally (fallback only).

    Used only when the generated tool cannot be invoked or returns something
    that does not satisfy its own frozen output schema.  It never replaces a
    verdict the tool actually returned.
    """
    if pair is None:
        return ("unevaluated", None, None)
    lo = float(min(pair))
    hi = float(max(pair))
    asym = hi - lo
    if lo >= 0.040:
        return ("open", hi, asym)
    if hi <= 0.0015:
        return ("closed_empty", hi, asym)
    if lo > 0.0015 and hi < 0.040 and asym <= 0.006:
        return ("bilateral_contact", hi, asym)
    return ("single_pad_contact", hi, asym)


def legacy_state(pair):
    """The incumbent's inline three-way finger rule (baseline gate)."""
    if pair is None:
        return ("unknown", None, None)
    lo = float(min(pair))
    hi = float(max(pair))
    asym = hi - lo
    if hi >= GRIP_OPEN_RAD:
        return ("marginal", hi, asym)
    if hi < GRIP_MIN_RAD:
        return ("empty", hi, asym)
    if lo < 0.003:
        return ("marginal", hi, asym)
    return ("held", hi, asym)


def _candidate_verdict(scope, pair):
    """One call of the frozen pinch tool against the two public joint entries."""
    out = scope.call(CFG["alias"], inputs={"finger_positions": [float(pair[0]),
                                                              float(pair[1])]})
    if not isinstance(out, dict):
        raise ValueError("pinch verdict is not an object")
    state = out["state"]
    if state not in PINCH_STATES:
        raise ValueError("unknown pinch state %r" % (state,))
    hi = float(out["max_pad_displacement_rad"])
    asym = float(out["pad_asymmetry_rad"])
    if not (math.isfinite(hi) and math.isfinite(asym)):
        raise ValueError("non-finite pad measurements")
    return (str(state), hi, asym)


def pinch_gate(fingers, decide):
    """Classify the left pinch and run the caller's branch inside one effect scope.

    `fingers` is the (index 16, index 17) pair from ONE
    get_current_joint_positions() call - right after close_gripper for a grasp
    verdict, or right after a pull step for a retained-pinch check.  The frozen
    generated tool is invoked inside tools.effect(<that joint observation>) and
    `decide(state, max_pad_rad, pad_asym_rad)` - the real consumption decision
    and the robot actions it commands - runs inside the same scope.

    Honest fallbacks: no joint read -> "unevaluated" (never a pinch pass); tool
    error or an output that violates the frozen schema -> the frozen rule
    recomputed locally, flagged as such in RESULT.  The legacy-gate variant has
    no generated tool and always uses the incumbent inline rule.
    """
    pair = None
    if fingers is not None:
        try:
            pair = [float(fingers[0]), float(fingers[1])]
        except Exception:
            pair = None
    if pair is not None and not (math.isfinite(pair[0]) and math.isfinite(pair[1])):
        pair = None
    tools = TOOLS[0]
    if CFG["gate"] != "candidate" or not CFG["alias"] or tools is None or pair is None:
        state = (legacy_state(pair) if CFG["gate"] != "candidate"
                 else inline_state(pair))
        RESULT.setdefault("gates", []).append(
            {"ctx": GATE_CTX[0],
             "source": "inline-only" if pair is not None else "no-joint-read",
             "state": state[0],
             "max_pad_rad": None if state[1] is None else round(state[1], 5),
             "pad_asym_rad": None if state[2] is None else round(state[2], 5)})
        return decide(*state)

    context = None
    try:
        context = tools.latest_observation()
    except Exception as exc:
        log("pinch gate: latest_observation failed (%r)" % (exc,))
        context = None
    scope_cm, scope = None, None
    if context is not None:
        # The verdict is tied to the public observation the two finger joints
        # were read from; without one the scope is not opened and the frozen
        # rule is recomputed locally instead of inventing a context.
        try:
            scope_cm = tools.effect(context)
            scope = scope_cm.__enter__()
        except Exception as exc:
            log("pinch gate: effect scope unavailable (%r)" % (exc,))
            scope_cm, scope = None, None
    if scope is None:
        state, hi, asym = inline_state(pair)
        log("pinch gate: generated tool unavailable, using the frozen rule "
            "locally -> %s" % state)
        RESULT.setdefault("gates", []).append(
            {"ctx": GATE_CTX[0], "source": "inline-fallback", "state": state,
             "max_pad_rad": None if hi is None else round(hi, 5),
             "pad_asym_rad": None if asym is None else round(asym, 5)})
        return decide(state, hi, asym)

    completed = False
    failure = None
    try:
        source = "candidate"
        try:
            verdict = _candidate_verdict(scope, pair)
        except Exception as exc:
            log("pinch gate: %r gave no usable verdict (%r)" % (CFG["alias"], exc))
            verdict = inline_state(pair)
            source = "inline-fallback"
        state, hi, asym = verdict
        RESULT.setdefault("gates", []).append(
            {"ctx": GATE_CTX[0], "source": source, "state": state,
             "max_pad_rad": None if hi is None else round(float(hi), 5),
             "pad_asym_rad": None if asym is None else round(float(asym), 5)})
        log("pinch gate [%s]: %s (max_pad %s rad, asym %s rad)"
            % (source, state,
               "n/a" if hi is None else "%.5f" % float(hi),
               "n/a" if asym is None else "%.5f" % float(asym)))
        out = decide(state, hi, asym)
        completed = True
        return out
    except BaseException as exc:
        failure = exc
        raise
    finally:
        if completed:
            args = (None, None, None)
        else:
            err = failure if failure is not None else RuntimeError(
                "pinch branch did not complete")
            args = (type(err), err, err.__traceback__)
        try:
            scope_cm.__exit__(*args)
        except BaseException as exc:
            if completed:
                log("pinch gate: scope close reported %r" % (exc,))


# ---------------------------------------------------------------------------
# bookkeeping
# ---------------------------------------------------------------------------
def elapsed():
    return time.time() - T0


def log(msg):
    print("[%6.1f s] %s" % (elapsed(), msg))


def call(label, fn, *args, **kwargs):
    """Invoke one tool; a tool error becomes evidence, never a crash."""
    if HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


def save(name):
    call("save:" + name, save_current_observation, name)


# ---------------------------------------------------------------------------
# small geometry helpers
# ---------------------------------------------------------------------------
def unit(v, fallback=None):
    v = np.asarray(v, float).reshape(3)
    n = float(np.linalg.norm(v))
    if not np.isfinite(n) or n < 1e-9:
        return None if fallback is None else np.asarray(fallback, float).reshape(3)
    return v / n


def horiz(v):
    v = np.asarray(v, float).reshape(3).copy()
    v[2] = 0.0
    return unit(v)


def perp(v):
    return np.array([-float(v[1]), float(v[0]), 0.0])


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def quat_from_R(R):
    """Rotation matrix -> unit quaternion in XYZW order."""
    m = np.asarray(R, float)
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
             (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s,
             (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s,
             (m[1, 2] + m[2, 1]) / s]
    else:
        s = 2.0 * math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s,
             (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    # every branch above is written straight out of the matrix trace formulas,
    # which yield (w, x, y, z); reorder to the documented XYZW output.
    out = np.asarray([q[1], q[2], q[3], q[0]], float)      # (x, y, z, w)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def to_wxyz(q_xyzw):
    q = np.asarray(q_xyzw, float).reshape(4)
    return np.array([q[3], q[0], q[1], q[2]])


def point_at(frame, proj, tang, z):
    """World point from the door-frame projections (xy only) plus a height."""
    p = frame["n"] * float(proj) + frame["t"] * float(tang)
    p[2] = float(z)
    return p


def plane_frame(pts, toward, min_pts=20):
    """Lateral axis / outward normal of a mostly-planar horizontal cloud face."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < min_pts:
        return None
    C = np.cov(P[:, :2].T)
    if C.shape != (2, 2) or not np.all(np.isfinite(C)):
        return None
    w, V = np.linalg.eigh(C)
    order = np.argsort(w)
    t = horiz(np.array([V[0, order[-1]], V[1, order[-1]], 0.0]))
    if t is None:
        return None
    n = perp(t)
    tw = horiz(toward) if toward is not None else None
    if tw is not None and float(n @ tw) < 0.0:
        n = -n
    return {"t": t, "n": n,
            "linearity": float(w[order[-1]] / max(float(w[order[0]]), 1e-12)),
            "count": int(len(P))}


def dominant_z(pts, bin_m=0.02):
    """Height of the dominant horizontal plane of a cloud (support top)."""
    z = np.asarray(pts, float).reshape(-1, 3)[:, 2]
    z = z[np.isfinite(z)]
    if len(z) < 20:
        return None if len(z) == 0 else float(np.median(z))
    lo, hi = float(np.min(z)), float(np.max(z))
    if hi - lo < bin_m:
        return float(np.median(z))
    nb = max(1, int(math.ceil((hi - lo) / bin_m)))
    hist, edges = np.histogram(z, bins=nb, range=(lo, hi + 1e-6))
    i = int(np.argmax(hist))
    sel = z[(z >= edges[i]) & (z <= edges[i + 1])]
    return float(np.median(sel)) if len(sel) else float(np.median(z))


def band_face(pts, frame, face_proj):
    """Front face, tangential centre and height of a thin band in ONE frame."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < 4:
        return None
    n, t = frame["n"], frame["t"]
    proj = P[:, :2] @ n[:2]
    tang = P[:, :2] @ t[:2]
    top = proj >= float(np.percentile(proj, 90)) - 0.010
    h_tang = float(np.median(tang[top])) if int(np.sum(top)) >= 6 else float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(np.sum(near)) < 8:
        near = np.ones(len(P), dtype=bool)
    h_proj = float(np.percentile(proj[near], 90))
    band = near & (proj >= h_proj - 0.008)
    out = {"proj": h_proj, "tang": float(np.median(tang[band])),
           "z": float(np.median(P[band, 2])), "count": int(len(P))}
    if face_proj is not None and not (-0.045 <= h_proj - float(face_proj) <= 0.075):
        out["reject"] = "protrusion %+0.3f m from the parent face" % (h_proj - float(face_proj))
    return out


def seat_residual(plan, tcp):
    """Measured residual of the TCP against the handle band's own frame.

    depth : measured distance of the TCP BEHIND the handle's front face along
            the door's outward normal (the aim wants plan["seat"], ~18 mm)
    lat   : measured sideways offset from the handle band's centre (want 0)
    dz    : measured height offset from the band's height (want 0)
    vec   : the world correction that would put the TCP on the aim point
    miss  : norm of (depth - want, lat, dz), i.e. how far off the bar it is

    Built ONLY from the public scene estimate (the handle band measured in the
    door's own frame) and the public TCP pose; no commanded target is used, so
    a truncated joint leg shows up as a large residual instead of being
    credited to the executor's own return value.  Returns None when either
    input is missing.
    """
    if plan is None or tcp is None:
        return None
    hb = plan.get("handle_band") or {}
    fr = plan.get("frame") or {}
    if "proj" not in hb or "tang" not in hb or "n" not in fr or "t" not in fr:
        return None
    try:
        p = np.asarray(tcp, float).reshape(3)
        n = np.asarray(fr["n"], float).reshape(3)
        t = np.asarray(fr["t"], float).reshape(3)
        proj = float(hb.get("proj", 0.0))
        tang = float(hb.get("tang", 0.0))
        zband = float(hb.get("z", p[2]))
    except Exception:
        return None
    want = float(plan.get("seat") or SEAT_DEEP_M)
    depth = proj - float(p[:2] @ n[:2])
    lat = tang - float(p[:2] @ t[:2])
    dz = zband - float(p[2])
    vec = (n * (depth - want) + t * lat
           + np.array([0.0, 0.0, dz], float))
    return {"depth": float(depth), "lat": float(lat), "dz": float(dz),
            "want": float(want), "vec": vec,
            "miss": float(np.linalg.norm(
                np.array([depth - want, lat, dz], float)))}


# ---------------------------------------------------------------------------
# robot state
# ---------------------------------------------------------------------------
def fresh_base():
    out = call("base", get_robot_position)
    if out is None:
        return BASE[0], BASE[1]
    try:
        BASE[0] = np.asarray(out[0], float).reshape(3)
        BASE[1] = float(out[2])
    except Exception as exc:
        log("base pose unreadable: %r" % (exc,))
    j = call("joints", get_current_joint_positions)
    if j is not None:
        try:
            j = np.asarray(j, float).reshape(-1)
            log("base=%s yaw=%+0.2f joint4=%.3f" %
                (np.round(BASE[0], 3).tolist(), BASE[1] if BASE[1] else 0.0, float(j[3])))
        except Exception:
            pass
    return BASE[0], BASE[1]


def tcp_now():
    out = call("tcp", get_current_eef_pose, ARM)
    if out is None:
        return None
    try:
        return np.asarray(out[0], float).reshape(3)
    except Exception:
        return None


def step_ok(before, after, goal, expected_m=None, tol_m=0.045):
    """Accept a Cartesian step on measured displacement."""
    if after is None:
        return False
    after = np.asarray(after, float).reshape(3)
    if expected_m is None:
        return float(np.linalg.norm(after - np.asarray(goal, float).reshape(3))) <= tol_m
    if before is None:
        return False
    advanced = float(np.linalg.norm(after - np.asarray(before, float).reshape(3)))
    return advanced >= max(0.008, 0.45 * float(expected_m))


def joints_now():
    """The complete 20D joint state, or None when it cannot be read."""
    j = call("joints", get_current_joint_positions)
    if j is None:
        return None
    try:
        a = np.asarray(j, float).reshape(-1)
    except Exception:
        return None
    if a.size < 20 or not np.all(np.isfinite(a)):
        return None
    return a


def _as_joints(target):
    if target is None:
        return None
    try:
        q = np.asarray(target, float).reshape(-1)
    except Exception:
        return None
    if q.size < 20 or not np.all(np.isfinite(q)):
        return None
    if not (0.0 <= float(q[3]) <= 0.46):
        return None
    return q


def solve_near(goal, quat_xyzw, label):
    """solve_ik, preferring the branch nearest the arm's current configuration.

    solve_ik returned a completely different arm branch for almost the same
    Cartesian goal on the recorded seeds: the seat goal [4.556, -0.526, 1.14]
    came back once as arm [1.433, 0.0, 1.134, -1.134, 1.338] (a 0.08 m move)
    and once as arm [-1.084, 0.752, 0.891, -0.139, -1.179].  The joint path to
    the far branch ran out of its fixed step budget, stopped with the TCP
    0.06-0.17 m to the side of the bar, and the jaws then closed on air.  The
    frozen interface exposes no seed control, so the branch is selected here:
    if the first answer needs more than IK_NEAR_RAD of travel on some arm
    joint, a few 12 mm Cartesian offsets are probed and the answer closest to
    the joints the arm actually holds is commanded.
    """
    goal = np.asarray(goal, float).reshape(3)
    wxyz = to_wxyz(quat_xyzw)
    first = _as_joints(call(label + "-ik", solve_ik, goal, wxyz,
                            arm=ARM, include_lift=True))
    if first is None:
        return None
    if not CFG.get("ik_pick"):
        return first
    j0 = joints_now()
    if j0 is None:
        return first
    cost = float(np.max(np.abs(first[4:10] - j0[4:10])))
    if cost <= IK_NEAR_RAD:
        return first
    best = (cost, first, goal)
    for idx, off in enumerate(IK_PICK_OFFSETS):
        g = goal + np.asarray(off, float).reshape(3)
        cand = _as_joints(call("%s-ikp%d" % (label, idx + 1), solve_ik, g, wxyz,
                               arm=ARM, include_lift=True))
        if cand is None:
            continue
        c = float(np.max(np.abs(cand[4:10] - j0[4:10])))
        if c < best[0]:
            best = (c, cand, g)
    log("%s: first IK answer needed %.2f rad of arm travel; commanding the "
        "%.2f rad branch at %s" % (label, cost, best[0],
                                   np.round(best[2], 3).tolist()))
    return best[1]


def cart_move(goal, quat_xyzw, label, before=None, expected_m=None, tol_m=0.045):
    """Cartesian motion using ONLY the frozen target_pose contract.

    move_hand's frozen signature is target_pose=(position, quaternion) in world
    XYZ / XYZW.  The previous version additionally tried a homogeneous (2, 4)
    stacking of the two parts; the recorded runtime rejected that shape with
    ValueError('cannot reshape array of size 4 into shape (3,)') on 78 of 78
    calls, so the Cartesian servo never contributed.  It also judged the call
    with a `before` reading captured BEFORE the preceding joint attempt, so a
    truncated joint step could be credited to it.  Now: one canonical pack, and
    the attempt is believed only when the MEASURED TCP advanced from the state
    this Cartesian call actually started in (or already sits inside tol_m).
    """
    goal = np.asarray(goal, float).reshape(3)
    q = np.asarray(quat_xyzw, float).reshape(4)
    if HALT[0]:
        return False
    here = tcp_now() if before is None else np.asarray(before, float).reshape(3)
    if here is None:
        log("%s: no TCP reading, Cartesian attempt not made" % label)
        return False
    out = call(label + "-cart", move_hand, (goal.tolist(), q.tolist()),
               arm=ARM, allow_lift=True)
    after = tcp_now()
    if after is None:
        return False
    after = np.asarray(after, float).reshape(3)
    advanced = float(np.linalg.norm(after - here))
    left = float(np.linalg.norm(after - goal))
    if expected_m is None:
        ok = left <= float(tol_m)
    else:
        ok = (left <= float(tol_m)
              or advanced >= max(0.008, 0.45 * float(expected_m)))
    RESULT.setdefault("cart_calls", []).append(
        {"label": label, "returned": out, "advanced_m": round(advanced, 4),
         "left_m": round(left, 4), "ok": bool(ok)})
    log("%s: move_hand(contract pair) -> %r advanced %.3f m, %.3f m from goal, "
        "ok=%s" % (label, out, advanced, left, ok))
    return bool(ok)


def tcp_move(goal, quat_xyzw, label, expected_m=None, tol_m=0.045,
             max_steps=30, settle_steps=8, legs=1, deadline=None):
    """Joint-space execution of the solve_ik target first, move_hand second.

    Each leg re-solves the SAME absolute Cartesian goal from the joint state the
    executor actually reached, so a truncated contact move only has to cover the
    remainder instead of being thrown away.  Every leg is judged on the
    displacement measured since that leg started; no executor boolean is used.
    """
    goal = np.asarray(goal, float).reshape(3)
    quat_xyzw = np.asarray(quat_xyzw, float).reshape(4)
    ok = False
    how = "none"
    for leg in range(max(1, int(legs))):
        if HALT[0]:
            break
        if deadline is not None and elapsed() > float(deadline):
            log("%s: leg %d skipped (phase budget spent)" % (label, leg + 1))
            break
        before = tcp_now()
        if before is None:
            break
        target = solve_near(goal, quat_xyzw,
                            label if leg == 0 else "%s-l%d" % (label, leg + 1))
        if target is None:
            break
        call(label + ("-joint" if leg == 0 else "-j%d" % (leg + 1)),
             move_to_joint_positions, target,
             max_steps=max_steps, settle_steps=settle_steps)
        after = tcp_now()
        if after is None:
            break
        after = np.asarray(after, float).reshape(3)
        start = np.asarray(before, float).reshape(3)
        advanced = float(np.linalg.norm(after - start))
        left = float(np.linalg.norm(after - goal))
        if expected_m is None:
            ok = left <= float(tol_m)
        else:
            ok = (left <= float(tol_m)
                  or advanced >= max(0.008, 0.45 * float(expected_m)))
        how = "joint"
        RESULT.setdefault("moves", []).append(
            {"label": label, "leg": leg + 1, "advanced_m": round(advanced, 4),
             "left_m": round(left, 4), "ok": bool(ok)})
        log("%s: joint leg %d advanced %.3f m, %.3f m from goal, ok=%s"
            % (label, leg + 1, advanced, left, ok))
        if ok or advanced < 0.0015:
            break
    if not ok and not HALT[0]:
        if cart_move(goal, quat_xyzw, label, None, expected_m, tol_m):
            how = "cart"
            ok = True
    return ok, how


def servo_to(goal, quat_xyzw, label, tol_m=0.020, tries=2,
             max_steps=30, settle_steps=8):
    """Command a Cartesian goal, then push out the measured residual.

    The joint executor truncates long contact moves, so a command that reports
    success can still leave the TCP a couple of centimetres short. Re-command
    the difference once instead of trusting the acknowledgement.
    """
    goal = np.asarray(goal, float).reshape(3)
    best = None
    for k in range(max(1, int(tries))):
        tgt = goal if best is None else goal + (goal - best)
        tcp_move(tgt, quat_xyzw, "%s-t%d" % (label, k + 1),
                 expected_m=None, tol_m=tol_m,
                 max_steps=max_steps, settle_steps=settle_steps)
        best = tcp_now()
        if best is None:
            return False, None
        d = float(np.linalg.norm(np.asarray(best, float) - goal))
        log("%s: residual %.3f m after try %d" % (label, d, k + 1))
        if d <= tol_m:
            return True, np.asarray(best, float)
    return False, None if best is None else np.asarray(best, float)


def finger_state():
    """Left-gripper finger joints (rad); open limit is ~0.044, closed is 0."""
    j = call("joints", get_current_joint_positions)
    if j is None:
        return None
    try:
        a = np.asarray(j, float).reshape(-1)
        return float(a[16]), float(a[17])
    except Exception:
        return None


def grip_class(fingers, inhand=None):
    """Classify the pinch from finger telemetry (the reliable public signal).

    open limit ~0.044 rad, fully closed on nothing = 0.0 rad. A held part stops
    both fingers between those; one finger left at the open limit, or one that
    closed to zero while the other stopped, means the part was off-centre.
    """
    if fingers is None:
        return "unknown"
    lo, hi = float(min(fingers)), float(max(fingers))
    if hi >= GRIP_OPEN_RAD:
        return "marginal"
    if hi < GRIP_MIN_RAD:
        return "empty"
    if lo < 0.003:
        return "marginal"
    return "held"


def ik_ok(pos, quat_xyzw):
    tgt = call("ik-probe", solve_ik, np.asarray(pos, float).reshape(3),
               to_wxyz(quat_xyzw), arm=ARM, include_lift=True)
    if tgt is None:
        return False
    try:
        q = np.asarray(tgt, float).reshape(-1)
        if q.size < 20 or not np.all(np.isfinite(q)):
            return False
        return 0.0 <= float(q[3]) <= 0.46
    except Exception:
        return False


# ---------------------------------------------------------------------------
# perception
# ---------------------------------------------------------------------------
def as_cloud(out):
    if out is None or len(out) < 5 or out[0] is None:
        return None
    pts = out[3]
    if pts is None:
        return None
    pts = np.asarray(pts, float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 4:
        return None
    try:
        pos = np.asarray(out[0], float).reshape(3)
    except Exception:
        pos = np.median(pts, axis=0)
    return {"points": pts, "centre": np.median(pts, axis=0), "pos": pos,
            "extent": None if out[2] is None else np.asarray(out[2], float).reshape(-1),
            "prompt": None}


def pose_of(prompt, min_score=None):
    kw = {} if min_score is None else {"min_score": float(min_score)}
    cloud = as_cloud(call("pose:%r" % prompt, get_object_pose, prompt, **kw))
    if cloud is not None:
        cloud["prompt"] = prompt
        cloud["score_floor"] = min_score
    return cloud


def near_gate(ref, max_xy, z_band, min_points, max_span, label):
    """Reject skies, planes, slivers, the robot's own body and far furniture."""
    def gate(cloud):
        pts = np.asarray(cloud["points"], float).reshape(-1, 3)
        c = cloud["centre"]
        if len(pts) < min_points:
            return "only %d points" % len(pts)
        span = float(np.max(np.ptp(pts, axis=0)))
        if span > max_span:
            return "span %.2f m" % span
        if z_band is not None and not (z_band[0] <= float(c[2]) <= z_band[1]):
            return "height %.2f m" % c[2]
        if BASE[0] is not None:
            db = float(np.linalg.norm(c[:2] - BASE[0][:2]))
            if not (MIN_BASE_DIST_M <= db <= MAX_BASE_DIST_M):
                return "%.2f m from base" % db
        if ref is not None:
            d = float(np.linalg.norm(c[:2] - ref["centre"][:2]))
            if d > max_xy:
                return "%.2f m from %s" % (d, label)
        return None
    return gate


def segment(prompts, label, gate, min_score=None):
    for prompt in prompts:
        cloud = pose_of(prompt, min_score=min_score)
        if cloud is None:
            log("%s: no confident detection for %r" % (label, prompt))
            continue
        reason = None if gate is None else gate(cloud)
        if reason:
            log("%s: rejected %r (%s)" % (label, prompt, reason))
            continue
        log("%s: accepted %r, %d pts, centre %s" %
            (label, prompt, len(cloud["points"]),
             np.round(cloud["centre"], 3).tolist()))
        return cloud
    return None


def best_mask(results):
    """Highest-score boolean mask from a SAM3 result list (best effort)."""
    best, best_score = None, -1.0
    if not isinstance(results, (list, tuple)):
        return None
    for item in results:
        if not isinstance(item, dict):
            continue
        try:
            score = float(item.get("score", item.get("confidence", 0.0)) or 0.0)
        except Exception:
            score = 0.0
        raw = item.get("mask", item.get("segmentation", item.get("bool_mask")))
        if raw is None:
            continue
        mask = np.asarray(raw)
        if mask.ndim == 3:
            mask = mask[..., 0] if mask.shape[-1] <= 4 else mask[0]
        mask = mask > 0.5 if mask.dtype != bool else mask
        if score > best_score:
            best, best_score = mask, score
    return best


def handle_via_point(label="handle"):
    """Molmo point -> SAM3 point mask -> the same depth projection path."""
    obs = call("obs", get_env_observation)
    if obs is None:
        return None
    rgb = np.asarray(obs[0])
    for text in ("door handle", "cabinet handle", "handle"):
        hits = call("molmo", point_prompt_molmo, rgb, text)
        xy = None
        if isinstance(hits, dict):
            for _key, val in hits.items():
                try:
                    if val is not None and val[0] is not None and val[1] is not None:
                        xy = (float(val[0]), float(val[1]))
                        break
                except Exception:
                    continue
        if xy is None:
            log("%s: molmo gave no point for %r" % (label, text))
            continue
        masks = call("ptseg", segment_sam3_point_prompt, rgb, xy)
        mask = best_mask(masks)
        if mask is None:
            log("%s: no usable point-prompt mask for %r" % (label, text))
            continue
        cloud = as_cloud(call("pose:mask", get_object_pose, "door handle", mask=mask))
        if cloud is None:
            log("%s: mask projection gave no cloud" % label)
            continue
        cloud["prompt"] = "molmo:%s" % text
        log("%s: molmo mask cloud at %s (%d pts)" %
            (label, np.round(cloud["centre"], 3).tolist(), len(cloud["points"])))
        return cloud
    return None


def observe_scene(tag):
    """Fresh gated localization of support, body, door and handle."""
    out = {"support": None, "body": None, "door": None, "handle": None}
    out["support"] = segment(SUPPORT_PROMPTS, tag + ":support",
                             near_gate(None, 0.0, SUPPORT_Z_BAND,
                                       MIN_SUPPORT_POINTS, 3.0, "support"))
    support = out["support"] if out["support"] is not None else SCENE["support"]
    sup_top = dominant_z(support["points"]) if support is not None else None
    if sup_top is not None:
        log("%s: support dominant plane z=%.3f" % (tag, sup_top))

    body_band = BODY_Z_BAND
    if sup_top is not None:
        body_band = (max(BODY_Z_BAND[0], sup_top - 0.02), BODY_Z_BAND[1])
    out["body"] = segment(BODY_PROMPTS, tag + ":body",
                          near_gate(support, 1.50, body_band,
                                    MIN_BODY_POINTS, MAX_BODY_SPAN_M, "support"))
    if out["body"] is not None and sup_top is not None:
        zlo = float(np.percentile(out["body"]["points"][:, 2], 10))
        if not (-0.06 <= zlo - sup_top <= 0.16):
            log("%s: body rejected, its low edge (%.3f) does not sit on the "
                "support plane (%.3f)" % (tag, zlo, sup_top))
            out["body"] = None

    body = out["body"] if out["body"] is not None else SCENE["body"]
    ref = body
    if ref is not None:
        zlo = float(np.percentile(ref["points"][:, 2], 5))
        zhi = float(np.percentile(ref["points"][:, 2], 95))
        z_band = (zlo - 0.05, zhi + 0.05)
    else:
        z_band = (0.25, 1.40)
    out["door"] = segment(DOOR_PROMPTS, tag + ":door",
                          near_gate(ref, 0.45, z_band, MIN_DOOR_POINTS,
                                    MAX_DOOR_SPAN_M, "body"))
    out["handle"] = segment(HANDLE_PROMPTS, tag + ":handle",
                            near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                                      MAX_HANDLE_SPAN_M, "body"))
    if out["handle"] is None:
        relaxed = segment(HANDLE_PROMPTS, tag + ":handle-relaxed",
                          near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                                    MAX_HANDLE_SPAN_M, "body"), min_score=0.05)
        out["handle"] = relaxed
    if out["handle"] is None:
        got = handle_via_point(tag + ":handle-molmo")
        if got is not None:
            reason = near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                               MAX_HANDLE_SPAN_M, "body")(got)
            if reason:
                log("%s: molmo handle cloud rejected (%s)" % (tag, reason))
            else:
                out["handle"] = got
    return out


def merge(old, new):
    out = dict(old or {})
    for key, val in (new or {}).items():
        if val is not None:
            out[key] = val
    return out


# ---------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------
def pinch_quat(frame):
    """Approach into the door face, close horizontally, binormal up."""
    x = -frame["n"]
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    return quat_from_R(np.column_stack([x, y, z]))


def edge_quat(frame, sign):
    """Approach along +/-t, close across the door thickness, binormal up."""
    x = sign * frame["t"]
    y = sign * frame["n"]
    z = np.cross(x, y)
    if float(z[2]) < 0.0:
        y = -y
        z = np.cross(x, y)
    return quat_from_R(np.column_stack([x, y, z]))


def make_plan(scene, seat=SEAT_DEEP_M):
    """Front frame + pinch geometry for the current scene estimate."""
    if BASE[0] is None:
        return None
    body, door, handle = scene.get("body"), scene.get("door"), scene.get("handle")
    ref = door if door is not None else body
    if ref is None:
        log("no plan: no body or door cloud")
        return None
    away = horiz(BASE[0] - ref["centre"])
    if away is None:
        return None
    frame = None
    if door is not None:
        frame = plane_frame(door["points"], away, min_pts=20)
    if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
        if body is not None:
            pts = body["points"]
            zmax = float(np.max(pts[:, 2]))
            lower = pts[pts[:, 2] <= zmax - 0.04]
            if len(lower) < 20:
                lower = pts
            cand = plane_frame(lower, away, min_pts=20)
            if cand is not None and abs(float(cand["n"] @ away)) >= math.cos(math.radians(55)):
                frame = cand
    if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
        frame = {"t": perp(away), "n": away, "linearity": 0.0, "count": 0}
        log("front frame taken from the base heading only")
    else:
        log("front frame: n=%s t=%s linearity=%.0f pts=%d" %
            (np.round(frame["n"], 2).tolist(), np.round(frame["t"], 2).tolist(),
             frame["linearity"], frame["count"]))
    if ORIGIN["t"] is not None and float(np.asarray(ORIGIN["t"]) @ frame["t"]) < 0.0:
        # PCA gives the lateral axis up to sign; keep ONE sign for the whole
        # episode so the measured opening keeps accumulating instead of being
        # re-zeroed at every re-plan.
        frame["t"] = -np.asarray(frame["t"], float)
    if ORIGIN["t"] is None:
        ORIGIN["t"] = np.asarray(frame["t"], float).copy()
        ORIGIN["n"] = np.asarray(frame["n"], float).copy()
    face_proj = float(np.percentile(ref["points"][:, :2] @ frame["n"][:2], 90))
    plan = {"frame": frame, "n_out": frame["n"], "t_axis": frame["t"],
            "t_init": np.asarray(ORIGIN["t"], float), "away": away,
            "face_proj": face_proj,
            "seat": float(seat), "mode": None, "h0": None,
            "aim": None, "pre": None, "quat": None,
            "hinge0": None, "radius0": None}
    log("front face proj=%.3f (parent depth)" % face_proj)

    hf = band_face(handle["points"], frame, face_proj) if handle is not None else None
    if hf is not None and hf.get("reject"):
        log("handle band rejected: %s" % hf["reject"])
        hf = None
    if hf is not None:
        plan["mode"] = "handle"
        plan["h0"] = point_at(frame, hf["proj"], hf["tang"], hf["z"])
        plan["aim"] = point_at(frame, hf["proj"] - float(seat), hf["tang"], hf["z"])
        plan["pre"] = point_at(frame, hf["proj"] + PREGRASP_M, hf["tang"], hf["z"])
        plan["quat"] = pinch_quat(frame)
        plan["handle_band"] = hf
        prev = AIM_MEM[0]
        if prev is not None and MEM_GUARD[0]:
            jumped = float(np.linalg.norm(np.asarray(plan["aim"], float)
                                          - np.asarray(prev["aim"], float)))
            if jumped > HANDLE_MEM_TOL_M:
                # The door has never been measured open, so its handle cannot
                # have moved.  The arm parked at the bar occludes it, and a
                # re-observation taken there segments the forearm or the upper
                # panel instead: on recorded seeds that moved the "handle"
                # 0.06-0.16 m and 0.13 m in height.  The first estimate was
                # confirmed twice from two viewpoints within 2 mm.
                log("handle estimate jumped %.3f m while the door is still "
                    "shut: keeping the remembered aim %s"
                    % (jumped, np.round(np.asarray(prev["aim"], float), 3).tolist()))
                plan["aim"] = np.asarray(prev["aim"], float).copy()
                plan["pre"] = np.asarray(prev["pre"], float).copy()
                plan["h0"] = np.asarray(prev["h0"], float).copy()
                plan["handle_band"] = dict(prev["band"])
                hf = plan["handle_band"]
        AIM_MEM[0] = {"aim": np.asarray(plan["aim"], float).copy(),
                      "pre": np.asarray(plan["pre"], float).copy(),
                      "h0": np.asarray(plan["h0"], float).copy(),
                      "band": dict(hf)}
        HANDLE_MEM[0] = plan["h0"]
        # A handle is mounted near a door's FREE vertical edge, so the hinge is
        # the far edge of the front face and the handle moves toward it as the
        # door swings. Estimate that edge from the widest front-face cloud
        # available (door first, then the whole body) instead of from a panel
        # centre, which is unreliable when the door prompt returns a sliver.
        hinge0 = None
        cand = []
        for panel in (door, body):
            if panel is None:
                continue
            pt = np.asarray(panel["points"], float)
            pt = pt[np.all(np.isfinite(pt), axis=1)]
            if len(pt) < 30:
                continue
            proj = pt[:, :2] @ frame["n"][:2]
            tang = pt[:, :2] @ frame["t"][:2]
            near_face = proj >= float(np.percentile(proj, 65))
            tv = tang[near_face] if int(np.sum(near_face)) >= 20 else tang
            lo = float(np.percentile(tv, 3))
            hi = float(np.percentile(tv, 97))
            if (hi - lo) < 0.12:
                continue
            cand.append((hi - lo, lo, hi))
        if cand:
            # take the WIDEST front-face span: a partial "cabinet door"
            # segmentation can be a 2 cm sliver whose span endpoints say
            # nothing about the door's edges.
            span, lo, hi = max(cand)
            d_lo = abs(float(hf["tang"]) - lo)
            d_hi = abs(hi - float(hf["tang"]))
            hinge0 = 1.0 if d_lo < d_hi else -1.0
            far_edge = hi if d_lo < d_hi else lo
            r0 = abs(float(hf["tang"]) - far_edge)
            plan["radius0"] = float(min(max(r0, MIN_RADIUS_M), MAX_RADIUS_M))
            log("hinge prior %+0.0f: front face t-span [%.3f, %.3f], handle at "
                "%.3f (%.3f m from its near edge, %.2f m from the far edge, "
                "span %.2f m)" % (hinge0, lo, hi, float(hf["tang"]),
                                  min(d_lo, d_hi), r0, span))
        if hinge0 is None:
            hinge0 = -1.0
            log("hinge prior %+0.0f: no usable front-face span, default side"
                % hinge0)
        plan["hinge0"] = hinge0
        if plan.get("radius0") is None:
            # a single-leaf bedside door is ~0.3-0.4 m wide; the old 0.16 m
            # guess was the handle-to-panel-CENTRE distance, which made the
            # commanded angle advance ~2x faster than the real door.
            plan["radius0"] = float(DEFAULT_RADIUS_M)
            log("hinge radius prior %.2f m (no front-face span; default)"
                % plan["radius0"])
        if AIM_MEM[0] is not None:
            # keep the hinge/radius priors with the aim so a later re-plan can
            # be rebuilt from memory alone (see the fallback below)
            AIM_MEM[0]["hinge0"] = float(plan["hinge0"])
            AIM_MEM[0]["radius0"] = float(plan["radius0"])
        log("handle pinch: front %.3f tang %.3f z %.3f -> aim %s (seat %.3f)" %
            (hf["proj"], hf["tang"], hf["z"], np.round(plan["aim"], 3).tolist(),
             plan["seat"]))
        return plan

    # Nothing usable as a handle in THIS view, but the door has never been
    # measured open, so its handle cannot have moved: rebuild the pinch from the
    # remembered aim instead of dropping to the edge fallback.  On recorded
    # seeds the fallback's cross-thickness pose was IK-infeasible (0.05-0.06 m
    # position error), so that route ends with no grip and zero pull steps,
    # whereas the remembered aim was confirmed from two viewpoints.
    if MEM_GUARD[0] and AIM_MEM[0] is not None:
        prev = AIM_MEM[0]
        log("no usable handle band, but the door has never been opened: "
            "reusing the remembered handle aim %s"
            % np.round(np.asarray(prev["aim"], float), 3).tolist())
        plan["mode"] = "handle"
        plan["aim"] = np.asarray(prev["aim"], float).copy()
        plan["pre"] = np.asarray(prev["pre"], float).copy()
        plan["h0"] = np.asarray(prev["h0"], float).copy()
        plan["handle_band"] = dict(prev["band"])
        plan["quat"] = pinch_quat(frame)
        plan["hinge0"] = float(prev.get("hinge0") or -1.0)
        plan["radius0"] = float(prev.get("radius0") or DEFAULT_RADIUS_M)
        HANDLE_MEM[0] = plan["h0"]
        log("handle pinch (remembered): z %.3f -> aim %s (seat %.3f)"
            % (float(plan["h0"][2]), np.round(plan["aim"], 3).tolist(),
               plan["seat"]))
        return plan

    # fallback: pinch the door's free vertical edge across its thickness
    panel = door if door is not None else body
    pts = np.asarray(panel["points"], float)
    proj = pts[:, :2] @ frame["n"][:2]
    tang = pts[:, :2] @ frame["t"][:2]
    front = proj >= float(np.percentile(proj, 80))
    tvals = tang[front] if int(np.sum(front)) >= 10 else tang
    t_lo = float(np.percentile(tvals, 3))
    t_hi = float(np.percentile(tvals, 97))
    side = 1.0
    if HANDLE_MEM[0] is not None:
        mem_t = float(HANDLE_MEM[0][:2] @ frame["t"][:2])
        side = 1.0 if abs(mem_t - t_lo) <= abs(mem_t - t_hi) else -1.0
    t_edge = t_lo if side > 0 else t_hi
    approach = 1.0 if side > 0 else -1.0
    z_mid = float(np.median(pts[front, 2])) if int(np.sum(front)) >= 10 else float(np.median(pts[:, 2]))
    plan["mode"] = "edge"
    plan["h0"] = point_at(frame, face_proj, t_edge, z_mid)
    plan["aim"] = point_at(frame, face_proj - 0.010, t_edge - approach * 0.020, z_mid)
    plan["pre"] = point_at(frame, face_proj - 0.010, t_edge - approach * PREGRASP_M, z_mid)
    plan["quat"] = edge_quat(frame, approach)
    # the gripped free edge is one end of the panel, the hinge the other, so
    # "toward the hinge" is the approach direction.
    plan["hinge0"] = float(approach)
    plan["radius0"] = float(min(max(abs(t_hi - t_lo), MIN_RADIUS_M),
                                MAX_RADIUS_M))
    log("no handle; edge-pinch fallback on the %s edge (t=%.3f), hinge prior %+0.0f, "
        "radius prior %.2f m" % ("low" if side > 0 else "high", t_edge,
                                 float(plan["hinge0"]), plan["radius0"]))
    return plan


# ---------------------------------------------------------------------------
# navigation
# ---------------------------------------------------------------------------
def go_to_pose(goal, label):
    if goal is None:
        log("%s: no goal" % label)
        return False
    try:
        result = navigate_to_pose((float(goal[0]), float(goal[1]), float(goal[2])))
    except Exception as exc:
        call("nav:" + label, lambda: (_ for _ in ()).throw(exc))
        log("%s: navigate_to_pose raised %r" % (label, exc))
        return False
    if not isinstance(result, dict):
        return bool(result)
    ok = bool(result.get("success"))
    alt = bool(result.get("alternative_candidate_reached"))
    log("%s: success=%s alt=%s candidate=%s failure=%s final=%s" %
        (label, ok, alt, result.get("candidate_number"),
         result.get("failure_code"), result.get("final_pose")))
    return ok or alt


def dock_sane(goal, body):
    if goal is None:
        return False
    g = np.asarray(goal, float).reshape(-1)[:2]
    if BASE[0] is not None and float(np.linalg.norm(g - BASE[0][:2])) > 3.0:
        log("planner goal %.2f m away: not a local dock" %
            float(np.linalg.norm(g - BASE[0][:2])))
        return False
    if body is not None:
        d = float(np.linalg.norm(g - body["centre"][:2]))
        if not (0.25 <= d <= 1.40):
            log("planner goal %.2f m from the body cloud: rejected" % d)
            return False
    return True


def lane_goal(support):
    """One stand-off outside the support's edge on the base's own side."""
    if support is None or BASE[0] is None:
        return None
    pts = np.asarray(support["points"], float)
    top = pts[pts[:, 2] >= float(np.max(pts[:, 2])) - 0.15]
    if len(top) < 20:
        top = pts
    anchor = np.array([0.5 * (float(np.min(top[:, 0])) + float(np.max(top[:, 0]))),
                       0.5 * (float(np.min(top[:, 1])) + float(np.max(top[:, 1])))])
    d = horiz(np.array([anchor[0] - BASE[0][0], anchor[1] - BASE[0][1], 0.0]))
    if d is None:
        return None
    proj = (pts[:, :2] - anchor) @ d[:2]
    near = float(np.max(proj))
    g = anchor + d[:2] * (near + LANE_STANDOFF_M)
    yaw = math.atan2(anchor[1] - float(g[1]), anchor[0] - float(g[0]))
    log("lane dock (%.2f, %.2f, %+.2f) anchor=%s near=%.2f" %
        (g[0], g[1], wrap(yaw), np.round(anchor, 2).tolist(), near))
    return (float(g[0]), float(g[1]), wrap(yaw))


def dock(scene):
    support, body = scene.get("support"), scene.get("body")
    goal = None
    if support is not None and body is not None:
        pose = call("navpose", get_navigation_pose, support["points"], body["points"])
        if pose is not None:
            try:
                cand = tuple(float(v) for v in np.asarray(pose, float).reshape(-1)[:3])
            except Exception:
                cand = None
            if cand is not None and dock_sane(cand, body):
                goal = cand
                log("planner dock (%s) %.2f m from the body cloud" %
                    (np.round(cand, 2).tolist(),
                     float(np.linalg.norm(np.asarray(cand[:2]) - body["centre"][:2]))))
    if goal is None:
        goal = lane_goal(support)
    if goal is None:
        return False
    if BASE[0] is not None and float(np.linalg.norm(np.asarray(goal[:2]) - BASE[0][:2])) < 0.12:
        log("already within 0.12 m of the dock pose; not driving")
        return True
    return go_to_pose(goal, "dock")


# ---------------------------------------------------------------------------
# grasp + pull
# ---------------------------------------------------------------------------
def reach_and_grasp(scene, plan, tag):
    """Pregrasp, seat the pinch, close, and verify the grip from the FINGERS.

    Close-first.  The previous version treated the seat as a servo problem: every
    correction was bought with a full-length contact move (20-35 s each), a miss
    over 0.035 m threw the seat away and restarted the whole ladder, and the
    empty-pinch branch walked all the way back to the pregrasp before retrying.
    On the recorded seeds that spent 100-240 s and five to seven long moves on a
    0.06 m approach, so seven seeds never closed the jaws at all (0 pull steps)
    or closed with 240 s gone - while a 3 cm short seat had in fact produced a
    held pinch.  Finger telemetry is nearly free, so it, not the Cartesian
    residual, now decides: seat once, close, and only spend another move if the
    fingers say nothing (or only one pad) is on the bar.

    Returns (ok, plan, scene, grip).
    """
    grasp_end = grasp_deadline()
    seat_deadline = min(elapsed() + SEAT_BUDGET_S, grasp_end)
    nudges = 0
    plan = make_plan(scene, seat=SEAT_DEEP_M)
    if plan is None:
        return False, plan, scene, "noplan"
    for _ in range(2):
        if ik_ok(plan["pre"], plan["quat"]) and ik_ok(plan["aim"], plan["quat"]):
            break
        if nudges >= MAX_NUDGES:
            log("%s: grasp pose still unreachable after %d nudges" % (tag, nudges))
            return False, plan, scene, "unreachable"
        nudges += 1
        res = call("nudge", navigate_relative, NUDGE_M, 0.0, 0.0)
        good = isinstance(res, dict) and bool(res.get("success"))
        log("%s: grasp pose not IK-reachable; forward nudge %d success=%s"
            % (tag, nudges, good))
        if not good:
            return False, plan, scene, "unreachable"
        fresh_base()
        scene = merge(scene, observe_scene(tag + "-nudge"))
        plan = make_plan(scene, seat=SEAT_DEEP_M)
        if plan is None:
            return False, plan, scene, "noplan"
    quat = plan["quat"]
    fr = plan["frame"]
    hb = plan.get("handle_band") or {}
    log("%s: pregrasp %s aim %s seat %.3f"
        % (tag, np.round(plan["pre"], 3).tolist(),
           np.round(plan["aim"], 3).tolist(), plan["seat"]))
    ok1, _ = servo_to(plan["pre"], quat, tag + "-pre", tol_m=0.030, tries=1,
                      max_steps=SEAT_STEPS)
    if not ok1:
        log("%s: pregrasp not reached; closing from where the hand is" % tag)
    cls = "unknown"
    fingers = None
    for k in range(3):
        if HALT[0]:
            return False, plan, scene, "halt"
        if elapsed() > grasp_end:
            log("%s: grasp phase budget spent" % tag)
            break
        goal = np.asarray(plan["aim"], float).reshape(3)
        if k > 0:
            cur0 = tcp_now()
            # The retry is MEASURED, not a fixed ladder.  What the fingers said
            # says whether anything is between the pads; the measured pinch depth
            # says which way to move.  A pinch a long way IN FRONT of the bar
            # (depth < target) has to go deeper, one that overshot past it
            # (depth > target) has to come back out - on a recorded seed the
            # hand ended 0.036 m behind the handle front, i.e. through the bar
            # and into the door, so the jaws closed on nothing and a fixed
            # "always deepen" ladder would have made it worse.  Sideways, the
            # measured handle centre moves the pinch onto the bar.
            off = 0.0
            if cur0 is not None and "tang" in hb:
                t_cur = float(np.asarray(cur0, float)[:2] @ fr["t"][:2])
                off = float(hb["tang"]) - t_cur
                # The measured offsets after a short seat are 0.06-0.10 m, so
                # the old 24 mm cap could never recover one; move by what the
                # measurement says (bounded by the door's own half width).
                off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, off))
            corr = -DEEPEN_M
            if cur0 is not None and hb:
                d_now = float(hb.get("proj", 0.0)) - float(np.asarray(cur0, float)[:2] @ fr["n"][:2])
                corr = max(-RETRY_DEPTH_MAX_M,
                           min(RETRY_BACK_MAX_M, d_now - SEAT_TARGET_M))
            goal = np.asarray(plan["aim"], float) + fr["n"] * corr + fr["t"] * off
            log("%s: close %d was %s (fingers %s) -> re-seat %+.3f m along the "
                "door normal, %+.3f m sideways"
                % (tag, k, cls,
                   "n/a" if fingers is None else "[%.4f, %.4f]" % (fingers[0], fingers[1]),
                   corr, off))
        else:
            goal = np.asarray(plan["aim"], float)
        if elapsed() > seat_deadline:
            log("%s: seat budget spent (%.1f s) - closing where the hand is"
                % (tag, elapsed()))
        # Seat legs.  A seating target that only the arm's far IK branch can
        # reach is executed as one long joint path at a fixed step budget, and
        # on the recorded seeds it ended 0.06-0.10 m sideways of the bar with
        # the jaws then closing on air.  Rather than closing there and paying a
        # 9 s open + 9 s close to try again, walk the SAME Cartesian goal again:
        # each fresh solve_ik starts from the configuration the arm actually
        # reached, so every leg only has to cover the remainder.
        ok2 = False
        tcp = None
        for leg in range(SEAT_LEGS):
            lab = ("%s-seat%d" % (tag, k + 1) if leg == 0 else
                   "%s-seat%d.%d" % (tag, k + 1, leg + 1))
            ok2, tcp = servo_to(goal, quat, lab, tol_m=SEAT_TOL_M, tries=1,
                                max_steps=SEAT_STEPS, settle_steps=4)
            cur = tcp_now()
            if cur is not None:
                resid = float(np.linalg.norm(np.asarray(cur, float) - goal))
            else:
                resid = None
            if ok2 or resid is None or resid <= SEAT_ACCEPT_M:
                break
            if HALT[0] or elapsed() > seat_deadline:
                break
            log("%s: seat%d still %.3f m short after leg %d - re-solving from "
                "the arm it reached" % (tag, k + 1, resid, leg + 1))
        cur = tcp_now()
        res = seat_residual(plan, cur)
        depth = None if res is None else res["depth"]
        if ok2:
            log("%s: seat%d reached at %s (pinch %.3f m behind the handle front)"
                % (tag, k + 1, np.round(np.asarray(cur, float), 3).tolist(),
                   -1.0 if depth is None else depth))
        else:
            miss = None if cur is None else float(
                np.linalg.norm(np.asarray(cur, float) - goal))
            log("%s: seat%d short (miss %s, pinch %.3f m) - closing anyway"
                % (tag, k + 1, "n/a" if miss is None else "%.3f m" % miss,
                   -1.0 if depth is None else depth))
        # Measured seat residual at EVERY close: the depth of the TCP behind the
        # handle's own front face, the sideways offset from the handle band
        # centre and the height offset, from the public cloud plus the TCP pose.
        # The executor boolean (ok2) reports what the arm believes it did; this
        # reports where the hand actually is relative to the bar.
        if res is not None:
            log("%s: seat%d residual: depth %+0.3f m (want %.3f), lateral "
                "%+0.3f m, dz %+0.3f m -> %.3f m off the bar"
                % (tag, k + 1, res["depth"], res["want"], res["lat"],
                   res["dz"], res["miss"]))
            RESULT.setdefault("seat_checks", []).append(
                {"tag": tag, "attempt": k + 1,
                 "depth_m": round(float(res["depth"]), 4),
                 "want_m": round(float(res["want"]), 4),
                 "lateral_m": round(float(res["lat"]), 4),
                 "dz_m": round(float(res["dz"]), 4),
                 "off_bar_m": round(float(res["miss"]), 4),
                 "executor_ok": bool(ok2)})
        # Correct the seat from that measurement: one extra leg along the
        # residual vector (bounded) when the hand is measurably off the bar or
        # the executor stopped short.  Re-measure afterwards; the leg's own
        # return value is never trusted.
        if (res is not None and not HALT[0]
                and elapsed() < seat_deadline - 8.0
                and (not ok2 or float(res["miss"]) > SEAT_FIX_M)):
            fix_vec = np.asarray(res["vec"], float).reshape(3)
            fix_len = float(np.linalg.norm(fix_vec))
            if fix_len > SEAT_FIX_MAX_M:
                fix_vec = fix_vec * (SEAT_FIX_MAX_M / fix_len)
            fix_goal = np.asarray(cur, float).reshape(3) + fix_vec
            log("%s: seat%d measured %.3f m off the bar - one corrective leg "
                "of %.3f m along the residual"
                % (tag, k + 1, fix_len, float(np.linalg.norm(fix_vec))))
            servo_to(fix_goal, quat, "%s-seatfix%d" % (tag, k + 1),
                     tol_m=SEAT_TOL_M, tries=1, max_steps=SEAT_STEPS,
                     settle_steps=4)
            cur = tcp_now()
            res = seat_residual(plan, cur)
            if res is not None:
                log("%s: seat%d residual after the correction leg: depth "
                    "%+0.3f m, lateral %+0.3f m, dz %+0.3f m -> %.3f m off the "
                    "bar" % (tag, k + 1, res["depth"], res["lat"], res["dz"],
                             res["miss"]))
                if RESULT.get("seat_checks"):
                    REC = RESULT["seat_checks"][-1]
                    REC["depth_after_m"] = round(float(res["depth"]), 4)
                    REC["lateral_after_m"] = round(float(res["lat"]), 4)
                    REC["off_bar_after_m"] = round(float(res["miss"]), 4)
        # Seat veto: when the MEASURED residual still puts the hand off the bar,
        # do not close at all.  On the recorded seeds a close from a seat that
        # far off produced only "both pads wide open" (the jaws never reached
        # the bar) or "closed_empty" (both pads ran to their limit), and each of
        # those costs a full close + open cycle before the same miss is retried.
        # Spend the budget on the residual instead; if it cannot be corrected,
        # hand the failure back with the jaws still open so the caller rebuilds
        # the seat from a clear view.
        if (CFG.get("seat_veto") and res is not None
                and float(res["miss"]) > SEAT_VETO_M and not HALT[0]):
            veto_rec = {"tag": tag, "attempt": k + 1,
                        "before_m": round(float(res["miss"]), 4),
                        "limit_m": SEAT_VETO_M}
            for vt in range(2):
                if HALT[0] or elapsed() > seat_deadline - 10.0:
                    break
                veto_vec = np.asarray(res["vec"], float).reshape(3)
                veto_len = float(np.linalg.norm(veto_vec))
                if veto_len <= 1e-6:
                    break
                if veto_len > SEAT_FIX_MAX_M:
                    veto_vec = veto_vec * (SEAT_FIX_MAX_M / veto_len)
                log("%s: seat%d is %.3f m off the bar (veto %.3f m) - refusing "
                    "to close; corrective leg %d of %.3f m along the residual"
                    % (tag, k + 1, float(res["miss"]), SEAT_VETO_M, vt + 1,
                       float(np.linalg.norm(veto_vec))))
                servo_to(np.asarray(cur, float).reshape(3) + veto_vec, quat,
                         "%s-seatveto%d.%d" % (tag, k + 1, vt + 1),
                         tol_m=SEAT_TOL_M, tries=1, max_steps=SEAT_STEPS,
                         settle_steps=4)
                cur = tcp_now()
                res = seat_residual(plan, cur)
                if res is None:
                    break
                veto_rec["after_m"] = round(float(res["miss"]), 4)
                if float(res["miss"]) <= SEAT_VETO_M:
                    break
            if res is not None and float(res["miss"]) > SEAT_VETO_M:
                veto_rec["action"] = "abandon"
                RESULT.setdefault("seat_vetoes", []).append(veto_rec)
                log("%s: seat%d still %.3f m off the bar after the corrective "
                    "legs - abandoning this grip attempt with the jaws open "
                    "instead of closing where the bar is not"
                    % (tag, k + 1, float(res["miss"])))
                RESULT.setdefault("grips", []).append(
                    {"tag": tag, "attempt": k + 1, "close": None,
                     "inhand": None,
                     "fingers": None if fingers is None else
                     [round(fingers[0], 4), round(fingers[1], 4)],
                     "seat": plan["seat"],
                     "depth": round(float(res["depth"]), 3),
                     "lateral": round(float(res["lat"]), 3),
                     "dz": round(float(res["dz"]), 3),
                     "off_bar": round(float(res["miss"]), 3),
                     "reaction": "seat_veto"})
                call("open", open_gripper, ARM)
                return False, plan, scene, "seat_off_bar"
            veto_rec["action"] = "corrected"
            RESULT.setdefault("seat_vetoes", []).append(veto_rec)
            log("%s: seat%d corrected to %s off the bar - closing now"
                % (tag, k + 1,
                   "n/a" if res is None else "%.3f m" % float(res["miss"])))
        save("t12_" + tag + "_seat")
        closed = call("close", close_gripper, ARM)
        inhand = call("inhand", check_object_in_hand, ARM)
        fingers = finger_state()
        RESULT.setdefault("grips", []).append(
            {"tag": tag, "attempt": k + 1, "close": closed, "inhand": inhand,
             "fingers": None if fingers is None else
             [round(fingers[0], 4), round(fingers[1], 4)],
             "seat": plan["seat"],
             "depth": None if res is None else round(float(res["depth"]), 3),
             "lateral": None if res is None else round(float(res["lat"]), 3),
             "dz": None if res is None else round(float(res["dz"]), 3),
             "off_bar": None if res is None else round(float(res["miss"]), 3)})
        log("%s: close_gripper=%s check_object_in_hand=%s fingers=%s"
            % (tag, closed, inhand, _fmt_pair(fingers)))

        def _react(state, hi_rad, asym_rad):
            # Runs INSIDE the pinch-gate effect scope: the verdict, the
            # decision and the immediate physical reaction.  close_gripper and
            # check_object_in_hand are recorded as evidence but are never
            # treated as proof of a pinch (close_gripper returns True when both
            # pads merely reach their empty closed limit, and
            # check_object_in_hand was True with fingers at [0.0, 0.0]).
            rec = RESULT["grips"][-1]
            rec["state"] = state
            rec["max_pad_rad"] = None if hi_rad is None else round(float(hi_rad), 5)
            rec["pad_asym_rad"] = None if asym_rad is None else round(float(asym_rad), 5)
            lo_meas = None if fingers is None else float(min(fingers))
            hi_meas = None if fingers is None else float(max(fingers))
            usable = (state == "bilateral_contact"
                      and hi_meas is not None
                      and hi_meas > APERTURE_MIN_RAD
                      and lo_meas is not None
                      and lo_meas < APERTURE_OPEN_RAD)
            why = "both pads stopped inside the bilateral band"
            if state == "bilateral_contact" and not usable:
                # The verdict and the aperture it was computed from are
                # re-checked here: a hand that never left its closed limit (or
                # its open limit) is not holding anything.
                why = ("the measured aperture %s contradicts the verdict"
                       % _fmt_pair(fingers))
                log("%s: %s - not pulling" % (tag, why))
                state = ("closed_empty" if (hi_meas is not None
                                            and hi_meas <= APERTURE_MIN_RAD)
                         else "open")
            if not usable and state in ("held", "marginal"):
                # Legacy control gate: reproduce the incumbent three-way label's
                # own acceptance rule ("held" pulls, "marginal" pulls unless one
                # pad never left its open limit or closed to zero).
                lo_l = None if fingers is None else float(min(fingers))
                hi_l = None if fingers is None else float(max(fingers))
                one_pad = (state == "marginal" and hi_l is not None
                           and (hi_l >= GRIP_OPEN_RAD or lo_l < 0.003))
                usable = not one_pad
                why = "the three-way label is %s%s" % (
                    state, ", one pad only" if one_pad else "")
                if one_pad:
                    state = "single_pad_contact"
            if usable:
                save("t12_" + tag + "_pinch%d" % (k + 1))
                log("%s: pinch %s - max %s rad, asym %s rad (%s) - this pinch "
                    "may pull"
                    % (tag, state,
                       "n/a" if hi_rad is None else "%.5f" % float(hi_rad),
                       "n/a" if asym_rad is None else "%.5f" % float(asym_rad),
                       why))
                return "pull"
            # Not a bilateral pinch: give the bar back before any pull.
            call("open", open_gripper, ARM)
            save("t12_" + tag + "_release%d" % (k + 1))
            if state == "single_pad_contact" and lo_meas is not None \
                    and lo_meas >= WIDE_OPEN_RAD:
                # Neither pad came anywhere near the bar: the close never
                # reduced the aperture, so this is not an off-centre near-miss
                # that a nudge would fix.  Report it as its own outcome; the
                # caller abandons this seat and re-observes from a clear view
                # instead of repeating the same miss at the same offset.
                rec["reaction"] = "wide_open"
                log("%s: both pads stayed wide open (%s rad) - the close never "
                    "reached the bar, so re-seating at the same offset is not "
                    "repeated" % (tag, _fmt_pair(fingers)))
                return "single_pad_wide"
            return state

        GATE_CTX[0] = "%s-close%d" % (tag, k + 1)
        verdict = pinch_gate(fingers, _react)
        cls = verdict
        log("%s: pinch gate -> %s (close_gripper=%s, check_object_in_hand=%s)"
            % (tag, verdict, closed, inhand))
        if verdict == "pull":
            return True, plan, scene, "bilateral_contact"
        if verdict == "single_pad_wide":
            log("%s: wide-open close (neither pad reached the bar) - abandoning "
                "this seat for a fresh view instead of nudging the same "
                "measured offset again" % tag)
            RESULT["grips"][-1]["reaction"] = "abandon_wide"
            return False, plan, scene, "single_pad_wide"
        if verdict == "single_pad_contact":
            if k < 2 and elapsed() < seat_deadline - 12.0:
                log("%s: single-pad pinch %s - re-seating on the measured offset "
                    "instead of spending the pull phase on it"
                    % (tag, _fmt_pair(fingers)))
                RESULT["grips"][-1]["reaction"] = "reseat"
                continue
            log("%s: single-pad pinch and no room for another short seat" % tag)
            return False, plan, scene, "single_pad_contact"
        if verdict == "open":
            if k < 2 and elapsed() < seat_deadline - 22.0:
                log("%s: neither pad closed off its open limit - re-approaching "
                    "the pregrasp instead of pulling" % tag)
                RESULT["grips"][-1]["reaction"] = "reapproach"
                servo_to(plan["pre"], quat, "%s-pre%d" % (tag, k + 2),
                         tol_m=0.030, tries=1, max_steps=SEAT_STEPS)
                continue
            return False, plan, scene, "open"
        if verdict == "closed_empty":
            log("%s: both pads ran to their closed limit - no pinch; abandoning "
                "this grasp instead of pushing the door with a shut hand" % tag)
            RESULT["grips"][-1]["reaction"] = "abandon"
            return False, plan, scene, "closed_empty"
        log("%s: the pinch could not be evaluated (%s); not pulling"
            % (tag, verdict))
        return False, plan, scene, verdict
    log("%s: no bilateral pinch after %d close(s) (%s); keeping the budget"
        % (tag, k + 1, cls))
    return False, plan, scene, cls


def opening_measure(scene, plan, want_handle):
    """Best available opening estimate in degrees, plus hinge/radius evidence."""
    out = {"deg": None, "source": None, "handle_pt": None}
    body = scene.get("body")
    door = scene.get("door")
    ref = door if door is not None else body
    if ref is not None:
        zlo = float(np.percentile(ref["points"][:, 2], 5))
        zhi = float(np.percentile(ref["points"][:, 2], 95))
        gate = near_gate(ref, 0.50, (zlo - 0.05, zhi + 0.05), MIN_DOOR_POINTS,
                         1.20, "door")
        got = segment(DOOR_PROMPTS[:2], "measure:door", gate)
        if got is None:
            got = segment(DOOR_PROMPTS[:2], "measure:door-relaxed", gate,
                          min_score=0.05)
        if got is not None:
            fr = plane_frame(got["points"], plan["away"], min_pts=MIN_DOOR_POINTS)
            if fr is not None and abs(float(fr["n"] @ plan["away"])) > math.cos(math.radians(75)):
                t0, t1 = plan["t_init"], fr["t"]
                cr = float(t0[0] * t1[1] - t0[1] * t1[0])
                dt = float(t0[0] * t1[0] + t0[1] * t1[1])
                out["deg"] = math.degrees(math.atan2(abs(cr), abs(dt) + 1e-9))
                out["source"] = "door"
    if want_handle or out["deg"] is None:
        got = segment(HANDLE_PROMPTS[:3], "measure:handle",
                      near_gate(ref, 0.45, None, MIN_HANDLE_POINTS,
                                MAX_HANDLE_SPAN_M, "body"))
        if got is not None:
            hf = band_face(got["points"], plan["frame"], plan["face_proj"])
            if hf is not None and not hf.get("reject"):
                p = point_at(plan["frame"], hf["proj"], hf["tang"], hf["z"])
                out["handle_pt"] = p
                g = np.asarray(p, float) - np.asarray(plan["h0"], float)
                g_out = float(g @ plan["n_out"])
                g_lat = float(g @ plan["t_axis"])
                out["g_out"] = g_out
                out["g_lat"] = g_lat
                if g_out > 0.004:
                    phi = 2.0 * math.atan2(abs(g_lat), g_out)
                    out["handle_deg"] = math.degrees(phi)
                    out["radius"] = g_out / max(math.sin(phi), 1e-3)
                    if abs(g_lat) > 0.005:
                        out["hinge_sign"] = 1.0 if g_lat > 0.0 else -1.0
                    if out["deg"] is None or out["handle_deg"] > out["deg"]:
                        out["deg"] = out["handle_deg"]
                        out["source"] = "handle"
    log("measure: deg=%s src=%s g_out=%s g_lat=%s r=%s" %
        ("n/a" if out["deg"] is None else "%.1f" % out["deg"], out["source"],
         "n/a" if out.get("g_out") is None else "%+0.3f" % out["g_out"],
         "n/a" if out.get("g_lat") is None else "%+0.3f" % out["g_lat"],
         "n/a" if out.get("radius") is None else "%.2f" % out["radius"]))
    return out


def qmul(a, b):
    """Hamilton product of two XYZW quaternions."""
    ax, ay, az, aw = (float(v) for v in np.asarray(a, float).reshape(4))
    bx, by, bz, bw = (float(v) for v in np.asarray(b, float).reshape(4))
    out = np.array([aw * bx + ax * bw + ay * bz - az * by,
                    aw * by - ax * bz + ay * bw + az * bx,
                    aw * bz + ax * by - ay * bx + az * bw,
                    aw * bw - ax * bx - ay * by - az * bz], float)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def rot_z(q_xyzw, ang):
    """Rotate an XYZW quaternion by `ang` about the WORLD z axis."""
    q = np.asarray(q_xyzw, float).reshape(4)
    half = 0.5 * float(ang)
    return qmul(np.array([0.0, 0.0, math.sin(half), math.cos(half)]), q)


def base_step(dir_world, dist, label):
    """Translate the base `dist` metres along a WORLD horizontal direction.

    Returns the distance actually travelled along that direction (0.0 when the
    planner refused or the base did not move).  Used to keep the stand-off from
    a door that is swinging toward the robot: the direction is the door's own
    normal at the current opening, i.e. exactly the direction the handle
    travels, so the hand is dragged along the door's arc and not across it.
    """
    d = np.asarray(dir_world, float).reshape(3).copy()
    d[2] = 0.0
    n = float(np.linalg.norm(d))
    if not np.isfinite(n) or n < 1e-6 or dist <= 0.0:
        return 0.0
    d = d / n
    fresh_base()
    if BASE[0] is None or BASE[1] is None:
        return 0.0
    yaw = float(BASE[1])
    fwd = np.array([math.cos(yaw), math.sin(yaw)], float)
    lft = np.array([-math.sin(yaw), math.cos(yaw)], float)
    dxy = d[:2] * float(dist)
    before = np.asarray(BASE[0], float)[:2].copy()
    got = call(label + "-nav", navigate_relative,
               forward_m=float(dxy @ fwd), lateral_m=float(dxy @ lft),
               delta_yaw=0.0)
    fresh_base()
    if BASE[0] is None:
        return 0.0
    moved = np.asarray(BASE[0], float)[:2] - before
    along = float(moved @ d[:2])
    log("%s: navigate_relative ok=%s asked %.3f m along %s -> moved %.3f m"
        % (label, None if not isinstance(got, dict) else got.get("success"),
           float(dist), np.round(d[:2], 2).tolist(), along))
    return along


def pull_door(plan, banked, tag):
    """Drag the door open along the circle its own handle must follow.

    The handle of a hinged door moves on a circle about the hinge, in the door
    plane.  Once the pinch is seated the pinch centre IS the handle, so the
    next goal is placed ON that circle at a slightly larger opening instead of
    "one chord from wherever the TCP happens to be": a relative step re-uses
    the drifted, off-arc TCP every time, while an absolute arc point pulls the
    hand back onto the circle.  Because the circle is built through the TCP
    itself, an error in the radius only scales the commanded step, it never
    biases the hand off the arc.

    Two things a pinched door needs besides a correct arc:

    * the pinch has to TURN with the door - the handle bar rotates about the
      vertical axis inside the fingers, and a fixed wrist scrapes the bar out
      of the pads, so the commanded wrist yaw follows the measured opening;
    * the door face swings back toward the robot, and a bedside cabinet door
      on a 0.40 m stand-off reaches the Lift2 body (0.30 m tucked / 0.41 m
      with the arm out) at about 20 deg of opening.  Once the measured door
      plane gets that close the base is stepped back ALONG THE DOOR'S OWN
      NORMAL - the direction the handle itself travels - which keeps the
      stand-off, drags the door a little further open, and lets the pull go on
      with the arm in the same pose.
    """
    n_out = unit(plan["n_out"])
    t_axis = unit(plan["t_axis"])
    if n_out is None or t_axis is None:
        return banked
    z_hold = float(np.asarray(plan["aim"], float)[2])
    # Radius of the circle the HANDLE has to follow.  It was the handle-to-
    # panel-centre distance (0.16 m) before, but the hinge sits at the far
    # panel edge, ~0.34-0.40 m from a bedside-table door handle; using 0.16
    # made every commanded angle a fixed multiple too steep, so the pull
    # rotated toward the hinge long before the door had really moved.
    r = float(plan.get("radius0") or DEFAULT_RADIUS_M)
    r = min(max(r, MIN_RADIUS_M), MAX_RADIUS_M)
    hinge = plan.get("hinge0")
    if hinge is None:
        hinge = -1.0
    hinge = 1.0 if hinge > 0 else -1.0
    quat0 = plan.get("quat")
    quat0 = None if quat0 is None else np.asarray(quat0, float).reshape(4)
    lat_hist = []
    flips = 0
    best = float(banked.get("deg") or 0.0)
    steps = 0
    dry = 0
    stall = 0
    retreats = 0
    prev_best = float(banked.get("deg") or 0.0)
    grip = "unknown"
    last_adv = None            # last measured arm advance
    p_h = None                 # hinge point (world), fixed once the pull starts
    tgt_deg = None
    for step in range(MAX_PULL_STEPS):
        if HALT[0]:
            break
        if elapsed() > PULL_END_S:
            log("%s: pull phase budget spent" % tag)
            break
        cur = tcp_now()
        if cur is None:
            break
        if p_h is None:
            # The pinch centre is the handle and the hinge is r away along t.
            # Anchor the circle so the CURRENT tcp lies at the CURRENT
            # measured opening: a second attempt starts with the door
            # already partly open, and anchoring at angle 0 would put the
            # next goal a whole arc-length away (0.24 m on a recorded seed,
            # which failed IK and yanked the bar).
            phi0 = math.radians(max(best, 0.0))
            u0 = (-hinge * math.cos(phi0) * t_axis
                  + math.sin(phi0) * n_out)
            p_h = np.asarray(cur, float) - r * u0
            log("%s: arc origin %s hinge point %s (hinge %+0.0f, r %.2f m)"
                % (tag, np.round(cur, 3).tolist(), np.round(p_h, 3).tolist(),
                   hinge, r))
        phi_now = math.radians(max(best, 0.0))
        # ---- wrist follows the door ----------------------------------------
        quat_cmd = quat0
        if quat0 is not None and abs(best) > 2.0:
            quat_cmd = rot_z(quat0, -hinge * phi_now)
        # ---- keep the door's own swing clear of the robot body --------------
        if (retreats < MAX_RETREATS and steps >= 1
                and grip in RETREAT_GRIPS
                and elapsed() < PULL_END_S - 18.0):
            fresh_base()
            if BASE[0] is not None:
                base_xy = np.asarray(BASE[0], float)[:2]
                n_phi = math.cos(phi_now) * n_out + hinge * math.sin(phi_now) * t_axis
                clear = float(n_phi[:2] @ (base_xy - np.asarray(p_h, float)[:2]))
                reach = float(np.linalg.norm(np.asarray(cur, float)[:2] - base_xy))
                blocked = (last_adv is not None and last_adv < BLOCKED_ADV_M)
                if clear > 0.05 and (clear < DOOR_CLEAR_KEEP_M
                                     or reach < REACH_MIN_M or blocked):
                    if blocked and clear >= DOOR_CLEAR_KEEP_M and reach >= REACH_MIN_M:
                        log("%s: the arm pushed but the door did not move "
                            "(%.3f m) - stepping back along the door's "
                            "normal instead of grinding the bar"
                            % (tag, last_adv))
                    # step back far enough that one more arm bite cannot put
                    # the door face inside the chassis before the next check
                    want = min(RETREAT_M, max(RETREAT_MIN_M,
                                              DOOR_CLEAR_TARGET_M - clear))
                    log("%s: door face %.2f m from the base, hand %.2f m out "
                        "-> stepping back %.2f m along the door's own normal"
                        % (tag, clear, reach, want))
                    moved = base_step(n_phi, want, "%s-ret%d"
                                      % (tag, retreats + 1))
                    retreats += 1
                    if moved > 0.004:
                        # the base step has just opened the door, so the next
                        # iteration owes the arm a turn before another retreat
                        last_adv = None
                        dphi = moved / max(r, 0.06)
                        # the hand is carried with the base, so the door (and
                        # this arc) advance by the same angle
                        p_h = np.asarray(p_h, float)   # hinge point is fixed
                        best = max(best, math.degrees(phi_now + dphi))
                        prev_best = best
                        tgt_deg = None
                        tc = tcp_now()
                        if tc is not None:
                            cur = tc
                        log("%s: base moved %.3f m -> +%.1f deg (banked %.1f)"
                            % (tag, moved, math.degrees(dphi), best))
                    else:
                        log("%s: base step did not move; continuing the pull"
                            % tag)
        theta = math.radians(max(best, 0.0))
        bite = min(max(r * STEP_RAD, STEP_MIN_M), STEP_MAX_M) / max(r, 0.06)
        # the target may advance one bite past its own last value, but never
        # more than two bites past the MEASURED opening: a dropped measurement
        # then costs a little dead reckoning instead of letting the commanded
        # direction run away from the real door.
        prev = math.radians(tgt_deg) if tgt_deg is not None else theta
        nxt = min(prev + bite, theta + 1.25 * bite,
                  math.radians(PHI_TARGET_DEG))
        tgt_deg = math.degrees(nxt)
        u_r = (-hinge * math.cos(nxt) * t_axis) + math.sin(nxt) * n_out
        goal = np.asarray(p_h, float) + r * u_r
        goal[2] = max(z_hold, float(cur[2]) - MAX_VDZ_M)   # downward-only cap
        expected = float(np.linalg.norm(goal - cur))
        if expected > STEP_CAP_M:
            # never jump to the arc point: walk toward it.  A long command
            # tears the bar out of the pads and can fail IK outright.
            d = (np.asarray(goal, float) - np.asarray(cur, float))
            goal = np.asarray(cur, float) + d * (STEP_CAP_M / expected)
            log("%s-pull%d: arc point %.3f m away, capped to %.3f m"
                % (tag, step + 1, expected, STEP_CAP_M))
            expected = STEP_CAP_M
        log("%s-pull%d: measured %.1f deg -> arc goal %.1f deg, step %.3f m"
            % (tag, step + 1, best, math.degrees(nxt), expected))
        tcp_move(goal, plan["quat"] if quat_cmd is None else quat_cmd,
                 "%s-pull%d" % (tag, step + 1),
                 expected_m=expected, tol_m=0.020, max_steps=40, settle_steps=6,
                 legs=2, deadline=PULL_END_S)
        after = tcp_now()
        if after is None:
            break
        adv = float(np.linalg.norm(np.asarray(after, float)
                                   - np.asarray(cur, float)))
        steps += 1
        last_adv = adv
        prev_best = best
        m = opening_measure(SCENE, plan,
                            want_handle=(best < 12.0))
        if m["deg"] is not None:
            best = max(best, float(m["deg"]))
        if m.get("g_lat") is not None and abs(float(m["g_lat"])) > 0.004:
            lat_hist.append(float(m["g_lat"]))
            # The hinge prior is a geometric fact (the handle sits near the
            # door's free edge), so only overturn it while the door is still
            # nearly closed - that is when the handle band is still measured
            # in the frame it was built from - and only on repeated evidence.
            if len(lat_hist) >= 3 and flips < 1 and best < 15.0:
                mean_lat = float(np.mean(lat_hist[-3:]))
                if abs(mean_lat) > HINGE_FLIP_LAT_M and (mean_lat > 0) != (hinge > 0):
                    # the handle swung the other way: rebuild the hinge point
                    flips += 1
                    hinge = 1.0 if mean_lat > 0.0 else -1.0
                    p_h = np.asarray(cur, float) + hinge * r * t_axis
                    tgt_deg = None
                    log("%s: handle travelled %+.3f m laterally -> hinge side "
                        "%+0.0f, arc re-anchored" % (tag, mean_lat, hinge))
        if m.get("radius") is not None and float(m.get("g_out") or 0.0) > 0.010:
            # g_out/sin(phi) is exact when the handle cloud is trustworthy, but
            # a mis-segmented handle makes phi small and r explode, so only
            # accept a bounded correction of the front-face estimate.
            new_r = min(max(float(m["radius"]), MIN_RADIUS_M), MAX_RADIUS_M)
            if abs(new_r - r) > 0.02 and abs(new_r - r) < 0.16:
                log("%s: hinge radius %.2f -> %.2f m (handle geometry)"
                    % (tag, r, new_r))
                r = new_r
                p_h = np.asarray(after, float) + hinge * r * t_axis
        fingers = finger_state()

        def _react_pull(state, hi_rad, asym_rad):
            # Runs INSIDE the pinch-gate effect scope after a real pull step:
            # the retained pinch is re-read from the same two finger joints
            # (entries 16/17), so the same frozen verdict applies.
            RESULT.setdefault("pull_checks", []).append(
                {"tag": tag, "step": step + 1, "state": state,
                 "max_pad_rad": None if hi_rad is None else round(float(hi_rad), 5),
                 "pad_asym_rad": None if asym_rad is None else round(float(asym_rad), 5)})
            if state in ("bilateral_contact", "unevaluated", "held",
                         "marginal"):
                return state
            if state == "single_pad_contact":
                # A bar that has rotated inside the pads is still held: the
                # MEASURED aperture shows a part between them (both pads off
                # their limits) even though the two pad stops differ by more
                # than the bilateral band.  The recorded success pulled
                # through [0.00200, 0.01880] and [0.00441, 0.01280] rad; only
                # an aperture that is fully open or fully shut is a lost grip.
                hi_ok = hi_rad is not None and float(hi_rad) >= PULL_KEEP_RAD
                asym_ok = (asym_rad is not None
                           and float(asym_rad) <= PULL_KEEP_ASYM)
                if hi_ok and asym_ok:
                    RESULT.setdefault("pull_kept", []).append(
                        {"tag": tag, "step": step + 1, "state": state,
                         "max_pad_rad": round(float(hi_rad), 5),
                         "pad_asym_rad": round(float(asym_rad), 5)})
                    log("%s-pull%d: pinch is off-centre but still around the "
                        "bar (max %.5f rad, asym %.5f rad) - keeping the pull"
                        % (tag, step + 1, float(hi_rad), float(asym_rad)))
                    return "single_pad_keep"
            # The bar left the pads: give it back instead of dragging the door
            # with a hand that is no longer holding it.
            call("open", open_gripper, ARM)
            withdraw_pinch(plan, quat_cmd, "%s-drop%d" % (tag, step + 1))
            return state

        GATE_CTX[0] = "%s-pull%d" % (tag, step + 1)
        state = pinch_gate(fingers, _react_pull)
        if state != "unevaluated":
            grip = state
        log("%s-pull%d: banked=%.1f deg adv=%.3f hinge=%+0.0f r=%.2f pinch=%s "
            "fingers=%s" % (tag, step + 1, best, adv, hinge, r, state,
                            _fmt_pair(fingers)))
        if state not in ("bilateral_contact", "unevaluated", "held",
                         "marginal", "single_pad_keep"):
            log("%s: the pinch is %s after %d pull step(s) - the bar was given "
                "back and the %.1f deg already banked are kept"
                % (tag, state, step + 1, best))
            banked["grip_recover"] = state
            HANDLE_MEM[0] = None
            AIM_MEM[0] = None
            MEM_GUARD[0] = False
            break
        gain = max(best - prev_best, 0.0)
        # A step counts as movement only on MEASURED evidence: either the TCP
        # advanced or the measured opening grew.  No executor boolean is
        # consulted, and three dry steps - not two - are allowed so a truncated
        # executor is not cut off while it is still walking the hand along the
        # arc.
        dry = 0 if (adv >= 0.006 or gain >= 0.25 * math.degrees(bite)) else dry + 1
        stall = stall + 1 if gain < 0.35 * math.degrees(bite) else 0
        if (stall >= 2 and CFG.get("stall_retreat") and retreats < MAX_RETREATS
                and not HALT[0] and elapsed() < PULL_END_S - 22.0):
            # The hand is still commanded along the arc but the MEASURED
            # opening does not advance: the door face is being pressed into
            # the chassis instead of swinging.  Step the base back along the
            # door's own normal once and credit the travel the handle itself
            # must have made, instead of ending the pull with the door shut.
            n_stall = (math.cos(phi_now) * n_out
                       + hinge * math.sin(phi_now) * t_axis)
            moved = base_step(n_stall, RETREAT_M,
                              "%s-stallret%d" % (tag, retreats + 1))
            retreats += 1
            log("%s: opening stalled at %.1f deg - stepped the base back "
                "%.3f m along the door's own normal" % (tag, best, moved))
            if moved > 0.004:
                dphi = moved / max(r, 0.06)
                best = max(best, math.degrees(phi_now + dphi))
                prev_best = best
                tgt_deg = None
                cur2 = tcp_now()
                if cur2 is not None:
                    cur = cur2
            stall = 0
            dry = 0
            last_adv = None
            continue
        if stall >= 3:
            log("%s: door stopped turning (%.1f deg) while the hand was still "
                "asked to move - keeping the opening instead of dragging the "
                "pinch off the handle" % (tag, best))
            break
        if best >= PHI_TARGET_DEG:
            log("%s: door measured open (%.1f deg)" % (tag, best))
            break
        if dry >= 3:
            log("%s: TCP stopped advancing (blocked or slipping)" % tag)
            break
    if (CFG["hinge_retry"] and not HALT[0]
            and grip in ("bilateral_contact", "held", "marginal")
            and best < 5.0 and steps >= 1 and elapsed() < PULL_END_S - 15.0):
        # The arc's hinge side comes from a front-face span prior.  If the door
        # never turned while the hand advanced, that prior - not the pinch - may
        # be wrong: re-anchor the SAME circle on the other hinge side and try a
        # few steps before calling the door immovable.  This only runs where the
        # previous policy ended with no measured opening at all.
        hinge = -hinge
        tc = tcp_now()
        if tc is not None:
            p_h = np.asarray(tc, float) + hinge * r * t_axis
        log("%s: no measured opening after %d step(s) - re-anchoring the arc on "
            "the other hinge side (%+0.0f)" % (tag, steps, hinge))
        for _alt in range(3):
            if HALT[0] or elapsed() > PULL_END_S - 8.0:
                break
            cur = tcp_now()
            if cur is None:
                break
            phi = math.radians(max(best, 0.0))
            bite = min(max(r * STEP_RAD, STEP_MIN_M), STEP_MAX_M) / max(r, 0.06)
            nxt = min(phi + bite, math.radians(PHI_TARGET_DEG))
            u_r = (-hinge * math.cos(nxt) * t_axis) + math.sin(nxt) * n_out
            goal = np.asarray(p_h, float) + r * u_r
            goal[2] = max(z_hold, float(cur[2]) - MAX_VDZ_M)
            expected = float(np.linalg.norm(goal - cur))
            if expected > STEP_CAP_M:
                d = np.asarray(goal, float) - np.asarray(cur, float)
                goal = np.asarray(cur, float) + d * (STEP_CAP_M / max(expected, 1e-9))
                expected = STEP_CAP_M
            quat_alt = None if quat0 is None else rot_z(quat0, -hinge * nxt)
            tcp_move(goal, plan["quat"] if quat_alt is None else quat_alt,
                     "%s-alt%d" % (tag, _alt + 1), expected_m=max(expected, 0.010),
                     tol_m=0.020, max_steps=30, settle_steps=6)
            steps += 1
            m_alt = opening_measure(SCENE, plan, want_handle=True)
            if m_alt["deg"] is not None:
                best = max(best, float(m_alt["deg"]))
            log("%s-alt%d: banked=%.1f deg (hinge %+0.0f)"
                % (tag, _alt + 1, best, hinge))
            if best >= 5.0:
                break
        banked["hinge_retry"] = True
    banked["deg"] = max(float(banked.get("deg") or 0.0), best)
    banked["steps"] = int(banked.get("steps") or 0) + steps
    banked["grip"] = grip
    banked["hinge"] = float(hinge)
    banked["radius"] = float(r)
    banked["retreats"] = int(retreats)
    cur = tcp_now()
    banked["tcp"] = None if cur is None else np.round(cur, 3).tolist()
    return banked


def withdraw(plan, tag):
    call("open", open_gripper, ARM)
    if plan is None or HALT[0]:
        return
    cur = tcp_now()
    if cur is None:
        return
    back = np.asarray(cur, float) + np.asarray(plan["n_out"], float) * 0.06
    tcp_move(back, plan["quat"], tag + "-withdraw", expected_m=0.06, tol_m=0.05)


def withdraw_pinch(plan, quat, label, back_m=0.12):
    """Back the hand off the door face along the door's own normal.

    Used after a pinch has been rejected or lost: the next seat has to start
    from a view of the handle that the parked forearm does not occlude, and the
    jaws must not drag across the panel on the way out.
    """
    if plan is None or HALT[0]:
        return False
    cur = tcp_now()
    if cur is None:
        return False
    n = unit(plan.get("n_out") if plan.get("n_out") is not None else plan.get("frame", {}).get("n"))
    if n is None:
        return False
    if quat is None:
        quat = plan.get("quat")
    if quat is None:
        return False
    back = np.asarray(cur, float) + n * float(back_m)
    ok, _ = servo_to(back, quat, label, tol_m=0.035, tries=1,
                     max_steps=SEAT_STEPS, settle_steps=4)
    log("%s: back-off %.3f m along the door normal -> ok=%s"
        % (label, float(back_m), ok))
    return ok


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def run():
    log("task: %s" % TASK_TEXT)
    fresh_base()
    save("t12_initial")
    scene = observe_scene("pre")
    SCENE.update(scene)
    plan = make_plan(SCENE)
    RESULT["start_base"] = None if BASE[0] is None else np.round(BASE[0], 3).tolist()

    if elapsed() < DOCK_END_S:
        drove = dock(SCENE)
        log("dock executed=%s at %.1f s" % (drove, elapsed()))
        if drove:
            fresh_base()
            scene = merge(SCENE, observe_scene("post"))
            SCENE.update(scene)
            save("t12_docked")
            plan = make_plan(SCENE)
            if plan is not None:
                log("post-dock handle distance from base: %s" %
                    ("n/a" if BASE[0] is None else
                     "%.2f m" % float(np.linalg.norm(np.asarray(plan["aim"], float)[:2]
                                                    - np.asarray(BASE[0], float)[:2]))))
    else:
        log("dock phase budget spent before docking")

    banked = {"deg": 0.0, "steps": 0}
    BANKED[0] = banked
    for attempt in range(MAX_ATTEMPTS):
        if HALT[0]:
            break
        tag = "a%d" % (attempt + 1)
        if attempt > 0:
            forced = bool(banked.get("grip_recover"))
            banked.pop("grip_recover", None)
            retry_end = (PULL_END_S - 40.0
                         if (forced or float(banked.get("deg") or 0.0) < 5.0)
                         else RESEAT_END_S)
            if elapsed() > retry_end:
                log("skipping re-seat: %.1f s elapsed after %.1f deg banked "
                    "(pinch %s)" % (elapsed(), float(banked.get("deg") or 0.0),
                                    banked.get("grip")))
                break
            require_fresh = bool(CFG["fresh_view_reseat"]) and (
                forced or float(banked.get("deg") or 0.0) < 5.0)
            if require_fresh:
                # The handle band the last seat was built from is suspect (the
                # pinch was never bilateral, or the bar slid out of it), and the
                # hand is parked on the bar: rebuild the aim from a view taken
                # with the hand backed off, and do not reuse the memory.
                if plan is not None and not HALT[0]:
                    # Physically leave the seat before looking: a forearm parked
                    # over the handle occludes exactly the band the next seat is
                    # built from, and a failed close leaves the jaws there.
                    withdraw_pinch(plan, plan.get("quat"),
                                   "re%s-backoff" % tag)
                    RESULT["retry_backoff"] = True
                AIM_MEM[0] = None
                HANDLE_MEM[0] = None
                MEM_GUARD[0] = False
            else:
                # Nothing has been pulled yet, so the handle cannot have moved:
                # distrust a re-observed handle that jumps (the arm is parked on it).
                MEM_GUARD[0] = float(banked.get("deg") or 0.0) < 5.0
            scene = merge(SCENE, observe_scene("re" + tag))
            SCENE.update(scene)
            plan = make_plan(SCENE)
            if plan is None:
                break
            RESULT["retry_fresh"] = bool(require_fresh)
            if require_fresh and plan.get("mode") != "handle":
                log("re-seat: the fresh view gave no handle band (mode %s); "
                    "refusing to pull a pinch that is not on the handle"
                    % plan.get("mode"))
                break
            log("re-seat at %.1f s after %.1f deg banked (pinch %s, fresh=%s)"
                % (elapsed(), float(banked.get("deg") or 0.0),
                   banked.get("grip"), bool(require_fresh)))
        ok, plan, scene, grip = reach_and_grasp(SCENE, plan, tag)
        SCENE.update(scene)
        if not ok:
            log("%s: no grip (%s); keeping the remaining budget" % (tag, grip))
            continue
        banked = pull_door(plan, banked, tag)
        RESULT["banked_deg"] = float(banked["deg"])
        log("%s: banked opening %.1f deg over %d steps (grip after pull %s)"
            % (tag, float(banked["deg"]), int(banked.get("steps") or 0),
               banked.get("grip")))
        if float(banked["deg"]) >= 0.85 * PHI_TARGET_DEG:
            break

    held = banked.get("grip") in RETREAT_GRIPS
    if held:
        log("door still pinched (grip %s): keeping the grip so a released "
            "door cannot swing shut before the episode ends"
            % banked.get("grip"))
    elif not HALT[0] and elapsed() < HARD_END_S - 12:
        withdraw(plan, "end")
    if not HALT[0]:
        m = opening_measure(SCENE, plan, True) if plan is not None else {"deg": None}
        banked["deg"] = max(float(banked.get("deg") or 0.0),
                            float(m.get("deg") or 0.0))
        save("t12_final")
    RESULT["final_open_deg"] = float(banked.get("deg") or 0.0)
    RESULT["steps"] = int(banked.get("steps") or 0)
    RESULT["mode"] = None if plan is None else plan.get("mode")
    RESULT["hinge"] = banked.get("hinge")
    RESULT["radius"] = banked.get("radius")
    RESULT["halted"] = bool(HALT[0])
    RESULT["elapsed_s"] = round(elapsed(), 1)
    log("RESULT %s" % RESULT)


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------
def run_task(public, tools):
    """Bind the live public API and tool runtime, then run the episode.

    The public Lift2 operations and the tool runtime are handed in as
    arguments; they are not module globals.  Everything in this module reaches
    them only through PUB/TOOLS, and every generated-tool call goes through
    tools.effect(...) inside pinch_gate().
    """
    PUB[0] = public
    TOOLS[0] = tools
    # The module may be imported once and asked to run several episodes: reset
    # the clock and every piece of remembered geometry before each one.
    globals()["T0"] = time.time()
    HALT[0] = False
    BASE[0] = None
    BASE[1] = None
    SCENE.update({"support": None, "body": None, "door": None, "handle": None})
    HANDLE_MEM[0] = None
    AIM_MEM[0] = None
    MEM_GUARD[0] = False
    ORIGIN["t"] = None
    ORIGIN["n"] = None
    RESULT.clear()
    GATE_CTX[0] = None
    BANKED[0] = {"deg": 0.0, "steps": 0}
    try:
        run()
    except Exception as exc:
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
        log("episode aborted: %s" % text)
    finally:
        log("RESULT %s" % RESULT)
    return RESULT
