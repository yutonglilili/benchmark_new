"""Manual Lift2 program for opening the uppermost drawer of the red cabinet."""

import numpy as np


ARM = 0
CABINET_QUERIES = ("red cabinet", "red filing cabinet", "filing cabinet", "cabinet")
DRAWER_QUERIES = ("top drawer", "top drawer handle", "drawer handle")


def _quat_wxyz_from_matrix(R):
    t = float(np.trace(R))
    if t > 0:
        s = 2.0 * np.sqrt(t + 1.0)
        q = np.array([0.25 * s, (R[2, 1]-R[1, 2])/s, (R[0, 2]-R[2, 0])/s, (R[1, 0]-R[0, 1])/s])
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = 2.0 * np.sqrt(max(1.0 + R[0, 0]-R[1, 1]-R[2, 2], 1e-12))
        q = np.array([(R[2, 1]-R[1, 2])/s, .25*s, (R[0, 1]+R[1, 0])/s, (R[0, 2]+R[2, 0])/s])
    elif R[1, 1] > R[2, 2]:
        s = 2.0 * np.sqrt(max(1.0 + R[1, 1]-R[0, 0]-R[2, 2], 1e-12))
        q = np.array([(R[0, 2]-R[2, 0])/s, (R[0, 1]+R[1, 0])/s, .25*s, (R[1, 2]+R[2, 1])/s])
    else:
        s = 2.0 * np.sqrt(max(1.0 + R[2, 2]-R[0, 0]-R[1, 1], 1e-12))
        q = np.array([(R[1, 0]-R[0, 1])/s, (R[0, 2]+R[2, 0])/s, (R[1, 2]+R[2, 1])/s, .25*s])
    return q / max(float(np.linalg.norm(q)), 1e-12)


def _horizontal_quat(forward_xy):
    x = np.array([forward_xy[0], forward_xy[1], 0.0], dtype=float)
    x /= max(float(np.linalg.norm(x)), 1e-12)
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    y /= max(float(np.linalg.norm(y)), 1e-12)
    return _quat_wxyz_from_matrix(np.column_stack((x, y, z)))


def _detect(queries):
    for name in queries:
        try:
            result = get_object_pose(name, return_bbox_extent=True)
            if result[0] is not None and result[3] is not None and len(result[3]) >= 10:
                return name, result
        except Exception:
            pass
    return None, (None, None, None, None, None)


def _home():
    try:
        return bool(goto_home_joint_position(arm=ARM, max_steps=160, settle_steps=15))
    except Exception as exc:
        print("home failed:", repr(exc))
        return False


_home()
open_gripper(arm=ARM)
save_current_observation("drawer_manual_initial")

# 1) Locate the cabinet and drawer, then navigate to the cabinet's front side.
cabinet_name, cabinet = _detect(CABINET_QUERIES)
drawer_name, drawer = _detect(("top drawer",))
if cabinet[3] is None or drawer[3] is None:
    for query in CABINET_QUERIES:
        try:
            if find_object_base_rotate(query):
                break
        except Exception:
            pass
    cabinet_name, cabinet = _detect(CABINET_QUERIES)
    drawer_name, drawer = _detect(("top drawer", "drawer"))

if cabinet[3] is None or drawer[3] is None:
    print("Could not obtain cabinet/drawer geometry; aborting")
    _home()
else:
    try:
        nav_pose = get_navigation_pose(np.asarray(cabinet[3]), np.asarray(drawer[3]))
        nav_result = navigate_to_pose(nav_pose)
        print("navigation:", nav_result)
    except Exception as exc:
        print("navigation failed:", repr(exc))
    # The navigation planner may reach a fallback candidate with a yaw that is
    # not exactly the requested docking yaw.  Before asking Molmo for a point,
    # explicitly rotate until SAM3 can see the target drawer.  This prevents a
    # left/right-facing camera from producing a point on the wrong side of the
    # cabinet after navigation.
    try:
        aligned = find_object_base_rotate("top drawer")
        print("drawer visual alignment:", aligned)
    except Exception as exc:
        print("drawer visual alignment failed:", repr(exc))
    save_current_observation("drawer_manual_after_navigation")

    # 2) Now ask Molmo to point at the uppermost drawer handle, and issue the
    #    corresponding point-prompt segmentation request.
    rgb, depth = get_env_observation()
    # The task defines drawer_1_1 as the first/uppermost drawer.  Point at the
    # drawer itself rather than asking Molmo to guess a tiny handle location;
    # the subsequent point-prompt segmentation and pose extraction then use
    # this drawer-level point cloud to estimate its front handle region.
    molmo = point_prompt_molmo(rgb, "红色柜子的第一个抽屉")
    xy = None
    if isinstance(molmo, dict):
        for value in molmo.values():
            if isinstance(value, (tuple, list)) and len(value) >= 2 and value[0] is not None and value[1] is not None:
                xy = (float(value[0]), float(value[1]))
                break
    if xy is not None:
        try:
            segment_sam3_point_prompt(rgb, xy)
        except Exception as exc:
            print("point segmentation failed:", repr(exc))
    save_current_observation("drawer_manual_after_molmo")

    # 3) Refresh the handle pose after navigation/pointing.  Fall back to the
    #    top-drawer cloud if a separate handle mask is unavailable.
    handle_name, handle = _detect(DRAWER_QUERIES)
    if handle[3] is None:
        print("Could not obtain top-drawer/handle point cloud; aborting")
        _home()
    else:
        pts = np.asarray(handle[3], dtype=float)
        center = np.median(pts, axis=0)
        base_xyz, _, _ = get_robot_position()
        base_xy = np.asarray(base_xyz[:2], dtype=float)
        # The visible front edge is the part of the cloud nearest the robot.
        d = np.linalg.norm(pts[:, :2] - base_xy[None, :], axis=1)
        front = pts[d <= np.percentile(d, 15.0)]
        if len(front) < 8:
            front = pts[np.argsort(d)[:min(80, len(pts))]]
        z0, z1 = float(np.min(pts[:, 2])), float(np.max(pts[:, 2]))
        band = front[(front[:, 2] >= z0 + .30*(z1-z0)) & (front[:, 2] <= z0 + .70*(z1-z0))]
        if len(band) < 5:
            band = front
        grasp = np.median(band, axis=0)

        # Drawer opening direction is from the cabinet toward the robot.
        pull_xy = base_xy - center[:2]
        pull_xy /= max(float(np.linalg.norm(pull_xy)), 1e-12)
        forward_xy = -pull_xy  # TCP points into the drawer while approaching.
        quat_wxyz = _horizontal_quat(forward_xy)
        grasp[2] = float(np.clip(grasp[2], z0 + .04, z1 - .03))
        pre = grasp - np.array([.08 * forward_xy[0], .08 * forward_xy[1], 0.0])

        try:
            q_pre = solve_ik(pre, quat_wxyz, arm=ARM)
            if not move_to_joint_positions(q_pre, max_steps=100, settle_steps=12):
                raise RuntimeError("pregrasp execution returned False")
            q_grasp = solve_ik(grasp, quat_wxyz, arm=ARM)
            if not move_to_joint_positions(q_grasp, max_steps=100, settle_steps=12):
                raise RuntimeError("grasp execution returned False")
            close_gripper(arm=ARM)
            # Pull 10 cm in short increments to avoid one long trajectory.
            for distance in (0.03, 0.06, 0.10):
                target = grasp + np.array([distance * pull_xy[0], distance * pull_xy[1], 0.0])
                q = solve_ik(target, quat_wxyz, arm=ARM)
                if not move_to_joint_positions(q, max_steps=80, settle_steps=10):
                    print("pull stopped at", distance, "m")
                    break
            open_gripper(arm=ARM)
        except Exception as exc:
            print("drawer manipulation failed:", repr(exc))
            try:
                open_gripper(arm=ARM)
            except Exception:
                pass
        finally:
            _home()
            save_current_observation("drawer_manual_final")
