"""Manual Lift2 program: point at the air-fryer, grasp its front, and pull 10 cm.

Run with:
  python policies/capx_family/evaluate_lift2.py \
      --task-file robolab/tasks/open_airfryer.py \
      --code-file manual_codes/open_airfryer_molmo_horizontal_pull.py \
      --headless

The public tool contract uses XYZW quaternions for TCP poses, but WXYZ for
solve_ik.  This program deliberately performs the conversion explicitly.
"""

import numpy as np


OBJECT = "air fryer"
ARM = 0
PULL_DISTANCE_M = 0.10


def _quat_wxyz_from_rotation_matrix(R):
    """Convert a proper 3x3 rotation matrix to a normalized WXYZ quaternion."""
    R = np.asarray(R, dtype=float)
    trace = float(np.trace(R))
    if trace > 0.0:
        s = 2.0 * np.sqrt(trace + 1.0)
        w = 0.25 * s
        x = (R[2, 1] - R[1, 2]) / s
        y = (R[0, 2] - R[2, 0]) / s
        z = (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = 2.0 * np.sqrt(max(1.0 + R[0, 0] - R[1, 1] - R[2, 2], 1e-12))
        w = (R[2, 1] - R[1, 2]) / s
        x = 0.25 * s
        y = (R[0, 1] + R[1, 0]) / s
        z = (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = 2.0 * np.sqrt(max(1.0 + R[1, 1] - R[0, 0] - R[2, 2], 1e-12))
        w = (R[0, 2] - R[2, 0]) / s
        x = (R[0, 1] + R[1, 0]) / s
        y = 0.25 * s
        z = (R[1, 2] + R[2, 1]) / s
    else:
        s = 2.0 * np.sqrt(max(1.0 + R[2, 2] - R[0, 0] - R[1, 1], 1e-12))
        w = (R[1, 0] - R[0, 1]) / s
        x = (R[0, 2] + R[2, 0]) / s
        y = (R[1, 2] + R[2, 1]) / s
        z = 0.25 * s
    q = np.asarray([w, x, y, z], dtype=float)
    return q / max(float(np.linalg.norm(q)), 1e-12)


def _horizontal_tcp_quaternion_wxyz(approach_xy):
    """Make TCP +X point horizontally toward the object and +Z point up."""
    x_axis = np.asarray([approach_xy[0], approach_xy[1], 0.0], dtype=float)
    x_axis /= max(float(np.linalg.norm(x_axis)), 1e-12)
    z_axis = np.asarray([0.0, 0.0, 1.0], dtype=float)
    y_axis = np.cross(z_axis, x_axis)
    y_axis /= max(float(np.linalg.norm(y_axis)), 1e-12)
    # Columns are the world directions of the TCP's local X/Y/Z axes.
    return _quat_wxyz_from_rotation_matrix(np.column_stack((x_axis, y_axis, z_axis)))


def _molmo_xy(result):
    """Accept Molmo's normal {label: (x, y)} response and common variants."""
    if not isinstance(result, dict):
        return None
    for value in result.values():
        if isinstance(value, (tuple, list)) and len(value) >= 2:
            if value[0] is not None and value[1] is not None:
                return (float(value[0]), float(value[1]))
    return None


def _safe_home():
    try:
        return bool(goto_home_joint_position(arm=ARM, max_steps=160, settle_steps=15))
    except Exception as exc:
        print("home failed:", repr(exc))
        return False


# Start from a known gripper state.  Home is attempted before and after the task.
_safe_home()
open_gripper(arm=ARM)

rgb, depth = get_env_observation()
save_current_observation("air_fryer_manual_initial")

# 1) Find the object by rotating the mobile base if it is not currently visible.
try:
    find_object_base_rotate(OBJECT)
except Exception as exc:
    print("find_object_base_rotate failed:", repr(exc))
rgb, depth = get_env_observation()
save_current_observation("air_fryer_manual_after_find")

# 2) Ask Molmo for a pixel point, then use that point to request point-prompt
#    segmentation.  get_object_pose below still returns the full world point cloud.
molmo = point_prompt_molmo(rgb, OBJECT)
pixel_xy = _molmo_xy(molmo)
if pixel_xy is not None:
    try:
        segment_sam3_point_prompt(rgb, pixel_xy)
    except Exception as exc:
        print("point segmentation failed:", repr(exc))
else:
    print("Molmo did not return a valid point; continuing with text pose query")
save_current_observation("air_fryer_manual_after_molmo")

# 3) Obtain world-frame OBB pose and segmented point cloud.
pose = get_object_pose(OBJECT, return_bbox_extent=True)
position, quat_wxyz, extent, points, obb = pose
if position is None or points is None or len(points) < 10:
    print("No valid object pose/point cloud; aborting")
    _safe_home()
else:
    pts = np.asarray(points, dtype=float)
    obj_center = np.median(pts, axis=0)
    base_xyz, _, _ = get_robot_position()
    base_xy = np.asarray(base_xyz[:2], dtype=float)

    # Front side = side of the segmented cloud nearest the robot.  Select a
    # middle-height point on that side as a conservative handle/grasp point.
    dxy = np.linalg.norm(pts[:, :2] - base_xy[None, :], axis=1)
    front = pts[dxy <= np.percentile(dxy, 15.0)]
    if len(front) < 10:
        front = pts[np.argsort(dxy)[: min(len(pts), 80)]]
    z_min, z_max = float(np.min(pts[:, 2])), float(np.max(pts[:, 2]))
    z_lo = z_min + 0.35 * (z_max - z_min)
    z_hi = z_min + 0.70 * (z_max - z_min)
    handle_pts = front[(front[:, 2] >= z_lo) & (front[:, 2] <= z_hi)]
    if len(handle_pts) < 5:
        handle_pts = front
    grasp_point = np.median(handle_pts, axis=0)

    # Pull direction is from the fryer toward the robot; approach direction is
    # the opposite direction, i.e. TCP +X points into the fryer during contact.
    pull_xy = base_xy - grasp_point[:2]
    pull_xy /= max(float(np.linalg.norm(pull_xy)), 1e-12)
    approach_xy = -pull_xy
    tcp_quat_wxyz = _horizontal_tcp_quaternion_wxyz(approach_xy)

    # Keep the contact height near the estimated handle, while avoiding the
    # extreme bottom/top of the segmented object.
    contact = grasp_point.copy()
    contact[2] = float(np.clip(contact[2], z_min + 0.04, z_max - 0.03))
    pregrasp = contact - np.array([0.08 * approach_xy[0], 0.08 * approach_xy[1], 0.0])
    pull_target = contact + np.array([PULL_DISTANCE_M * pull_xy[0], PULL_DISTANCE_M * pull_xy[1], 0.0])

    try:
        # 4) IK and move to a horizontal pregrasp, then to contact.
        q_pre = solve_ik(pregrasp, tcp_quat_wxyz, arm=ARM)
        if not move_to_joint_positions(q_pre, max_steps=100, settle_steps=12):
            raise RuntimeError("pregrasp joint execution returned False")
        q_contact = solve_ik(contact, tcp_quat_wxyz, arm=ARM)
        if not move_to_joint_positions(q_contact, max_steps=100, settle_steps=12):
            raise RuntimeError("contact joint execution returned False")

        # 5) Close, pull exactly 10 cm in short increments, and release.
        close_gripper(arm=ARM)
        for distance in (0.03, 0.06, 0.10):
            target = contact + np.array([distance * pull_xy[0], distance * pull_xy[1], 0.0])
            q_target = solve_ik(target, tcp_quat_wxyz, arm=ARM)
            if not move_to_joint_positions(q_target, max_steps=80, settle_steps=10):
                print("pull stopped early at distance", distance)
                break
        open_gripper(arm=ARM)
    except Exception as exc:
        print("manipulation failed:", repr(exc))
        try:
            open_gripper(arm=ARM)
        except Exception:
            pass
    finally:
        # 6) Always attempt to return the working arm home.
        _safe_home()
        save_current_observation("air_fryer_manual_final")
