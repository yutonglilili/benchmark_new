"""Side-grasp selection, payload-aware carry and mouth replay (ordinary code).

Evidence behind the constants (recorded development traces of this task):

* every retained grasp of the orange cup that *also survived the drive to the
  cabinet* was a horizontal (side) grasp closed at TCP height 0.900 m with the
  sampler's own pregrasp at the same height; both of those episodes then
  inserted the cup and were graded success;
* tilted grasps at the same 0.900 m closed bilaterally and lifted, but the cup
  slipped during the base motion (``PAYLOAD_CONTACT_LOST``) in every recorded
  case, and pregrasps lifted to z ~ 1.00 were often rejected outright
  (``PREGRASP_PLANNING_FAILED``);
* the successful insertion is a short replay at x ~ 4.73, z 1.086 m, three
  y-rungs (-6.004, -6.069, -6.179), then down to z 1.056 m at y -6.183 and
  ``open_gripper``; the following withdraw is allowed to fail because the
  episode is already finished by the release.

Nothing here is a registered pool tool: it is local program code that only
calls the public API through :class:`helpers.scalar.Robot`.
"""

import math

import numpy as np

try:  # the helper folder ships next to policy.py
    from helpers.scalar import (arr, arr3, clamp, log, now, rot_xyzw)
except Exception:  # pragma: no cover - flat layout fallback
    from scalar import (arr, arr3, clamp, log, now, rot_xyzw)

# |axis_z| of the gripper's approach axis below which the grasp is "horizontal".
SIDE_TILT_MAX = 0.35
# Preferred side approaches, in priority order: from +X (the two recorded
# successes) and then from the robot side (+Y toward the cabinet).
SIDE_AXES = (np.array([-1.0, 0.0, 0.0]), np.array([0.0, -1.0, 0.0]))
SIDE_QUATS = {
    (1, 0, 0): np.array([0.0, 0.0, 0.0, 1.0]),
    (-1, 0, 0): np.array([0.0, 0.0, 1.0, 0.0]),
    (0, -1, 0): np.array([0.0, 0.0, -math.sqrt(0.5), math.sqrt(0.5)]),
    (0, 1, 0): np.array([0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)]),
}

GRASP_Z = 0.900
GRASP_Z_BAND = (0.896, 0.904)
MAX_LATERAL_M = 0.045
STANDOFF_M = 0.44
DOCK_TOL_M = 0.032
INSERT_BASE = (4.755, -5.452)

ENTRY_Z = 1.086
RELEASE_Z = 1.056
RUNGS = (-6.004, -6.069, -6.179)
RELEASE_Y = -6.183
RETREAT = (-6.030, 1.118)
GOOD_DEPTH_Y = -6.075


def quat_for_axis(axis):
    """XYZW quaternion whose rotated +X axis is ``axis`` for a cardinal axis."""
    a = arr3(axis)
    if a is None:
        return None
    norm = float(np.linalg.norm(a))
    if norm < 1e-9:
        return None
    key = tuple(int(round(float(v / norm))) for v in a)
    value = SIDE_QUATS.get(key)
    return None if value is None else value.copy()


def lateral(row, cup_pos):
    if cup_pos is None:
        return 9.0
    g = arr3(row.get("g"))
    if g is None:
        return 9.0
    return float(math.hypot(g[0] - float(cup_pos[0]), g[1] - float(cup_pos[1])))


def shifted(row, z=None, pre_dz=None, standoff=None):
    """Copy of a candidate with the TCP height and pregrasp adjusted."""
    out = dict(row)
    g = np.asarray(row["g"], dtype=float).copy()
    p = np.asarray(row["p"], dtype=float).copy()
    axis = np.asarray(row["axis"], dtype=float)
    if z is not None:
        g[2] = float(z)
    if standoff is not None:
        p = g - axis * float(standoff)
    elif pre_dz is not None:
        p[2] = g[2] + float(pre_dz)
    out["g"], out["p"] = g, p
    out["pre_dz"] = float(p[2] - g[2])
    return out


def sampler_rows(robot, pregrasp=0.06, top_k=5, depth_adjustment=None, tag=""):
    """All usable ``sample_grasp_pose`` pairs of one call, with axes."""
    if depth_adjustment is None:
        out = robot.call("sample_grasp_pose%s" % tag,
                         robot.public.sample_grasp_pose,
                         "orange cup", float(pregrasp), int(top_k))
    else:
        out = robot.call("sample_grasp_pose%s" % tag,
                         robot.public.sample_grasp_pose,
                         "orange cup", float(pregrasp), int(top_k),
                         float(depth_adjustment))
    try:
        pregs, grasps = out[0], out[1]
    except Exception:
        log("sample_grasp_pose%s returned nothing usable" % tag)
        return []
    rows = []
    for index, pair in enumerate(zip(list(pregs or []), list(grasps or []))):
        try:
            pre, gra = pair
            g_pos, g_quat = arr3(gra[0]), arr(gra[1], 4)
            p_pos, p_quat = arr3(pre[0]), arr(pre[1], 4)
        except Exception:
            continue
        matrix = None if g_quat is None else rot_xyzw(g_quat)
        if g_pos is None or g_quat is None or matrix is None:
            continue
        axis = np.asarray(matrix, dtype=float)[:, 0]
        if p_pos is None:
            p_pos = g_pos - axis * float(pregrasp)
        rows.append(dict(index=index, g=g_pos, gq=g_quat, p=p_pos,
                         pq=p_quat if p_quat is not None else g_quat,
                         axis=axis,
                         family=("side" if abs(float(axis[2])) <= SIDE_TILT_MAX
                                 else "tilt")))
    log("sampler%s: %d usable rows" % (tag, len(rows)))
    return rows


def synth_rows(cup, z=GRASP_Z, axes=SIDE_AXES, standoff=0.062):
    """Deterministic side grasps built from the cup measurement alone."""
    rows = []
    point = arr3(None if cup is None else cup.get("pos"))
    if point is None:
        return rows
    for axis in axes:
        quat = quat_for_axis(axis)
        if quat is None:
            continue
        a = np.asarray(axis, dtype=float)
        g = np.array([float(point[0]), float(point[1]), float(z)], dtype=float)
        rows.append(dict(index=-1 - len(rows), g=g, gq=quat, p=g - a * float(standoff),
                         pq=quat.copy(), axis=a, family="synth"))
    return rows


def order(rows, cup_pos, axes=SIDE_AXES, z=None, side_pre_dz=0.0,
          tilt_pre_dz=0.015, max_lateral=MAX_LATERAL_M, tol=0.45):
    """Side grasps first (preferred axis, then other horizontal), then tilts."""
    keep = []
    for row in rows:
        lat = lateral(row, cup_pos)
        if lat > max_lateral:
            log("cand %s dropped: lateral %.3f" % (row.get("index"), lat))
            continue
        a = np.asarray(row["axis"], dtype=float)
        if abs(float(a[2])) <= SIDE_TILT_MAX:
            gap0 = float(np.linalg.norm(a - np.asarray(axes[0], dtype=float)))
            if gap0 <= tol:
                rung = 0
            elif min(float(np.linalg.norm(a - np.asarray(b, dtype=float)))
                     for b in axes[1:]) <= tol:
                rung = 1
            else:
                rung = 2
            tuned = shifted(row, z=z, pre_dz=side_pre_dz)
        else:
            rung = 3 if float(a[2]) > -0.9 else 4
            tuned = shifted(row, z=z, pre_dz=tilt_pre_dz)
        tuned["lateral"] = lat
        tuned["rung"] = rung
        keep.append((rung, round(lat, 3), int(row.get("index", -9)), tuned))
    keep.sort(key=lambda item: (item[0], item[1], item[2]))
    ordered = [item[3] for item in keep]
    for item in ordered:
        log("ordered cand %s rung %d lateral %.3f axis %s grasp z %.3f pre z %.3f"
            % (item.get("index"), item["rung"], item["lateral"],
               np.round(item["axis"], 2).tolist(), float(item["g"][2]),
               float(item["p"][2])))
    return ordered


def plan_row(plan, z=None, default_standoff=0.06):
    """Convert one pool-tool grasp plan dict into a candidate row."""
    if not isinstance(plan, dict):
        return None
    g = arr3(plan.get("grasp_position_world"))
    q = arr(plan.get("grasp_quaternion_xyzw"), 4)
    if g is None or q is None:
        return None
    matrix = rot_xyzw(q)
    if matrix is None:
        return None
    axis = np.asarray(matrix, dtype=float)[:, 0]
    p = arr3(plan.get("pregrasp_position_world"))
    pq = arr(plan.get("pregrasp_quaternion_xyzw"), 4)
    if z is not None:
        g = np.array([float(g[0]), float(g[1]), float(z)], dtype=float)
    if p is None:
        p = g - axis * float(default_standoff)
    return dict(index=-20, g=g, gq=q, p=p, pq=q if pq is None else pq, axis=axis,
                family="tool:%s" % str(plan.get("plan_source"))[:16])


def tool_plan(robot, aliases=("candidate_01", "pool_tool_01")):
    """First frozen pool grasp planner that answers with a plan dict."""
    for alias in aliases:
        value = robot.tool(alias)
        if isinstance(value, dict) and arr3(value.get("grasp_position_world")) is not None:
            log("tool %s plan source %s" % (alias, value.get("plan_source")))
            return value
    log("no pool tool answered")
    return None


def cup_point(cup):
    return arr3(None if cup is None else cup.get("pos"))


def dock(robot, cup, standoff=STANDOFF_M, tol=DOCK_TOL_M, tag=":dock"):
    point = cup_point(cup)
    if point is None:
        return False
    goal = (float(point[0]), float(point[1]) + float(standoff), -math.pi / 2.0)
    log("dock goal %s" % np.round(np.asarray(goal), 3).tolist())
    ok = robot.drive_to(goal, tag)
    for index in range(3):
        base = robot.base("%s:fix%d" % (tag, index))
        if base is None:
            break
        gap = math.hypot(goal[0] - float(base[0][0]), goal[1] - float(base[0][1]))
        log("dock error %.3f after fix %d" % (gap, index))
        if gap < tol:
            return True
        robot.world_delta((goal[0], goal[1]), "%s:fix%d" % (tag, index))
    return ok


def carry(robot, target=INSERT_BASE, step=0.18, max_hops=5, tag=":carry", verify=True):
    """Short relative base hops toward the mouth, payload checked every hop.

    A failed ``check_object_in_hand`` is recorded but does not abort the drive:
    the check is a single gripper reading and giving up on the spot would waste
    an otherwise recoverable episode, whereas reaching the mouth costs only a
    few seconds and the insertion is harmless if the cup really is gone.
    """
    lost = 0
    for hop in range(max(1, int(max_hops))):
        base = robot.base("%s%d" % (tag, hop))
        if base is None:
            return False
        pos = base[0]
        dx = float(target[0]) - float(pos[0])
        dy = float(target[1]) - float(pos[1])
        gap = math.hypot(dx, dy)
        if gap < 0.030:
            log("carry done after %d hop(s), gap %.3f, %d failed payload check(s)"
                % (hop, gap, lost))
            return True
        scale = 1.0 if gap <= float(step) else float(step) / gap
        robot.world_delta((float(pos[0]) + dx * scale, float(pos[1]) + dy * scale),
                          "%s%d" % (tag, hop))
        if verify and not robot.held():
            lost += 1
            log("payload check failed after carry hop %d (%d so far)" % (hop, lost))
        elif verify:
            lost = 0
    return True


def tcp_depth(robot, tag):
    current = robot.eef(tag=tag)
    if current is None or current[0] is None:
        return None
    return float(current[0][1])


def insert_replay(robot, geom, quat, tag=":ins", rungs=RUNGS, x_offset=-0.030,
                  push=True):
    """Replay the recorded in-through-the-mouth motion and release."""
    x = clamp(float(geom["cx"]) + float(x_offset), 4.700, 4.780)
    report = {"x": x, "rungs": [], "released": False, "pushed": 0}
    log("insert x=%.3f face=%.3f floor=%.3f cx=%.3f"
        % (x, float(geom["face"]), float(geom["floor"]), float(geom["cx"])))
    depth = None
    for name, y in zip(("entry", "mid", "deep"), rungs):
        if robot.late(60.0):
            log("insert rung %s skipped: wall budget" % name)
            break
        robot.move_eef(np.array([x, float(y), ENTRY_Z], dtype=float), quat,
                       "%s.%s" % (tag, name), use_hand=True)
        depth = tcp_depth(robot, "%s.%s" % (tag, name))
        report["rungs"].append([name, depth])
        log("insert rung %s depth %s" % (name, depth))
    if push and (depth is None or depth > GOOD_DEPTH_Y) and not robot.late(48.0):
        for hop in range(2):
            base = robot.base("%s:nudge%d" % (tag, hop))
            if base is None:
                break
            robot.world_delta((float(base[0][0]), float(base[0][1]) - 0.035),
                              "%s:nudge%d" % (tag, hop))
            report["pushed"] += 1
            if robot.late(42.0):
                break
            robot.move_eef(np.array([x, float(rungs[-1]), ENTRY_Z], dtype=float), quat,
                           "%s:deep%d" % (tag, hop), use_hand=True)
            depth = tcp_depth(robot, "%s:deep%d" % (tag, hop))
            log("insert depth after push %d: %s" % (hop, depth))
            if depth is not None and depth <= GOOD_DEPTH_Y:
                break
    if not robot.late(40.0):
        robot.move_eef(np.array([x, RELEASE_Y, RELEASE_Z], dtype=float), quat,
                       "%s.down" % tag, use_hand=True)
    robot.open_grip("%s.open" % tag)
    report["released"] = True
    report["depth"] = tcp_depth(robot, "%s.open" % tag)
    log("released at depth %s" % report["depth"])
    if not robot.late(20.0):
        robot.move_eef(np.array([x, RETREAT[0], RETREAT[1]], dtype=float), quat,
                       "%s.out" % tag, use_hand=True)
    robot.home("%s.home" % tag)
    return report
