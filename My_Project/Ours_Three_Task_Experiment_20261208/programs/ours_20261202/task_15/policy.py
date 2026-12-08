"""Proposal one -- side-first sampler ladder at the measured grasp height.

Task: "Put the orange cup into the open cabinet" (Lift2 mobile manipulator, arm 0).

What the recorded development traces of this task show:

* the cup stands on the counter with its centre at z ~ 0.905-0.918 and the open
  cabinet's mouth faces +Y, so the base pose that ends up inside it is
  ``(cup_x, cup_y + 0.44, -pi/2)``; the planner usually stops ~4 cm short and a
  relative correction is needed;
* eight grasps were retained after the lift in the incumbent's runs, all of
  them closed at TCP z = 0.900 m; grasps at 0.879-0.887 m mostly ended in
  ``OBJECT_NOT_RETAINED_AFTER_LIFT`` and grasps at >= 0.92 m never retained;
* **only the two horizontal (side) grasps survived the drive to the cabinet**:
  approach axis (-1, 0, 0), pregrasp at the same height, cup kept upright, and
  both episodes were graded success after the recorded three-rung insertion.
  Every tilted grasp at the same height and position either lost the cup on the
  first carry hop (``PAYLOAD_CONTACT_LOST``) or dropped it before the insert;
* pregrasps carried 9-11 cm above the grasp (the tilted families) were also the
  ones rejected with ``PREGRASP_PLANNING_FAILED``, so keeping the pregrasp at
  the grasp height is worth as much as the height itself.

Pipeline:
  1. one observation, cup + cabinet detection, one rotated-base retry;
  2. dock at ``(cup_x, cup_y + 0.44, -pi/2)`` with up to three corrections;
  3. up to three sampling rounds (home, fresh observation, fresh sample).  Each
     round orders the sampler output side-approach first -- preferred axis
     (-1,0,0), then any other horizontal axis -- then the shallow tilts, then
     near-vertical, and takes the best two.  Every candidate's TCP height is
     moved into 0.896-0.904 m and its pregrasp kept at that height;
  4. carry to (4.755, -5.452) in 0.18 m hops with a payload check after each;
  5. replay the recorded insertion (x ~ 4.73, z 1.086 m, y -6.004/-6.069/-6.179,
     down to 1.056 m, release) with a base-push fallback.

All public calls go through helpers.scalar.Robot, so a miss or an unreachable
pose only moves control to the next candidate.
"""

import numpy as np

try:  # helper folder ships next to this file
    from helpers.scalar import Robot, box_model, describe, log, now
    from helpers.side import (GRASP_Z, INSERT_BASE, carry, cup_point, dock,
                              insert_replay, order, sampler_rows, synth_rows)
except Exception:  # pragma: no cover - flat layout fallback
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from helpers.scalar import Robot, box_model, describe, log, now
    from helpers.side import (GRASP_Z, INSERT_BASE, carry, cup_point, dock,
                              insert_replay, order, sampler_rows, synth_rows)

ROUNDS = 3
PER_ROUND = 2
GRASP_Z_TARGET = 0.900
STANDOFF_M = 0.44


def locate(robot):
    robot.observe(":start")
    robot.save("p1_start")
    cup = robot.cup("cup:start")
    cabinet = robot.box("box:start")
    if cup is None:
        robot.find_base_rotate("orange cup")
        robot.observe(":scan")
        robot.save("p1_scan")
        cup = robot.cup("cup:scan")
        if cabinet is None:
            cabinet = robot.box("box:scan")
    return cup, cabinet


def round_candidates(robot, cup):
    """Side grasps first, built from the sampler and from the measurement."""
    point = cup_point(cup)
    rows = sampler_rows(robot, 0.06, 5, tag=":r")
    picked = order(rows, point, z=GRASP_Z_TARGET, side_pre_dz=0.0,
                   tilt_pre_dz=0.015)
    synth = order(synth_rows(cup, z=GRASP_Z_TARGET), point, z=GRASP_Z_TARGET)
    if synth:
        # deterministic side grasps go right after the sampler's own side rows
        sides = [row for row in picked if row["rung"] == 0]
        rest = [row for row in picked if row["rung"] != 0]
        picked = sides + synth + rest
    return picked[:max(1, PER_ROUND)]


def grasp_rounds(robot, cup):
    robot.home(":pre")
    robot.open_grip(":pre")
    for round_index in range(ROUNDS):
        if robot.late(150.0):
            log("round %d skipped: wall budget" % round_index)
            break
        robot.home(":reset%d" % round_index)
        robot.observe(":g%d" % round_index)
        robot.save("p1_view_%d" % round_index)
        fresh = robot.track(cup, "cup:g%d" % round_index)
        if fresh is None:
            break
        cup = fresh
        log("cup before round %d: %s" % (round_index,
                                        np.round(cup_point(cup), 3).tolist()))
        candidates = round_candidates(robot, cup)
        picked = False
        for index, row in enumerate(candidates):
            if robot.late(120.0):
                log("candidate %d skipped: wall budget" % index)
                break
            picked = True
            if robot.try_grasp(row, tag=":r%dc%d" % (round_index, index)) or robot.held():
                return row, cup
            robot.home(":after%dc%d" % (round_index, index))
        if not picked:
            log("round %d had no acceptable candidate" % round_index)
    return None, cup


def plan(public, tools):
    robot = Robot(public, tools, budget_s=290.0)

    cup, cabinet = locate(robot)
    geom = box_model(None if cabinet is None else cabinet["pts"])
    log("cabinet model: %s" % describe(geom))
    if cup is None:
        log("no cup in any view; nothing to grasp")
        return "no_cup"
    log("cup at %s" % np.round(cup_point(cup), 3).tolist())

    dock(robot, cup, standoff=STANDOFF_M)
    robot.observe(":dock")
    robot.save("p1_docked")
    cup = robot.track(cup, "cup:dock")
    if cup is None:
        return "no_cup"

    row, cup = grasp_rounds(robot, cup)
    if row is None:
        robot.save("p1_nograsp")
        return "grasp_failed"
    robot.save("p1_grasped")
    log("grasped with family %s axis %s"
        % (row.get("family"), np.round(row["axis"], 2).tolist()))

    current = robot.eef(tag=":carry")
    quat = np.asarray(row["gq"], dtype=float) if current is None or current[1] is None \
        else np.asarray(current[1], dtype=float)
    log("carry quaternion %s" % np.round(quat, 3).tolist())
    if not robot.held():
        log("payload check did not report the cup; carrying anyway")

    if not carry(robot, INSERT_BASE, step=0.18, max_hops=5, tag=":carry"):
        robot.save("p1_payload_lost")
        return "payload_lost"
    robot.save("p1_at_insert_base")

    cabinet = robot.box("box:carry") or cabinet
    geom = box_model(None if cabinet is None else cabinet["pts"])
    log("insert cabinet model: %s" % describe(geom))

    report = insert_replay(robot, geom, quat, tag=":ins")
    robot.save("p1_placed")
    robot.observe(":end")
    log("insert released=%s depth=%s" % (report.get("released"), report.get("depth")))
    return "placed" if report.get("released") else "insert_attempted"


def run_task(public, tools):
    status = "unknown"
    try:
        status = plan(public, tools)
    except Exception as exc:  # never let a policy exception escape
        log("policy exception: %r" % (exc,))
        status = "policy_exception"
    log("RESULT proposal_one %s at %.1f s" % (status, now()))
    return status
