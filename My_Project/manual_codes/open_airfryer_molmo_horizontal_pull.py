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


def _quat_xyzw_to_matrix(q):
    """Convert public XYZW TCP quaternion to a world rotation matrix."""
    x, y, z, w = np.asarray(q, dtype=float)
    n = np.sqrt(x*x + y*y + z*z + w*w)
    x, y, z, w = x/n, y/n, z/n, w/n
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ], dtype=float)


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

# 2) Ask Molmo for a pixel point, then segment the handle specifically with
#    SAM3.  The point is used to guide the handle mask; Contact-GraspNet will
#    subsequently estimate a 6D grasp pose from that mask and RGB-D data.
# Ask Molmo for the actual manipulation feature rather than the appliance
# center: the pull action must contact the air-fryer handle.
molmo = point_prompt_molmo(rgb, "空气炸锅的把手")
pixel_xy = _molmo_xy(molmo)
if pixel_xy is not None:
    try:
        segment_sam3_point_prompt(rgb, pixel_xy)
    except Exception as exc:
        print("point segmentation failed:", repr(exc))
else:
    print("Molmo did not return a valid point; continuing with text pose query")
save_current_observation("air_fryer_manual_after_molmo")

# 3) Obtain the full fryer pose for its surface-normal direction, and obtain a
#    Contact-GraspNet grasp from the handle mask (sample_grasp_pose internally
#    runs SAM3 text segmentation + grasp planning).
pose = get_object_pose(OBJECT, return_bbox_extent=True)
position, quat_wxyz, extent, points, obb = pose
if position is None or points is None or len(points) < 10:
    print("No valid object pose/point cloud; aborting")
    _safe_home()
else:
    pts = np.asarray(points, dtype=float)
    obj_center = np.asarray(position, dtype=float)
    base_xyz, _, _ = get_robot_position()
    base_xy = np.asarray(base_xyz[:2], dtype=float)

    handle_pregrasp, handle_grasps = sample_grasp_pose("air fryer handle")
    if handle_pregrasp is None or handle_grasps is None or len(handle_grasps) == 0:
        print("SAM3/Contact-GraspNet produced no handle grasp")
        _safe_home()
        pregrasp_pose = grasp_pose = None
    else:
        pregrasp_pose = handle_pregrasp[0]
        grasp_pose = handle_grasps[0]
    if pregrasp_pose is None or grasp_pose is None:
        save_current_observation("air_fryer_manual_final")
    else:
        pregrasp = np.asarray(pregrasp_pose[0], dtype=float)
        contact = np.asarray(grasp_pose[0], dtype=float)
        # sample_grasp_pose returns public XYZW; solve_ik alone requires WXYZ.
        grasp_quat_xyzw = np.asarray(grasp_pose[1], dtype=float)
        tcp_quat_wxyz = np.array([grasp_quat_xyzw[3], grasp_quat_xyzw[0], grasp_quat_xyzw[1], grasp_quat_xyzw[2]])

    # Select the OBB axis that is most aligned with the robot-facing surface.
    # That axis is the estimated outward normal of the fryer front surface.
        R_obj = _quat_xyzw_to_matrix([quat_wxyz[1], quat_wxyz[2], quat_wxyz[3], quat_wxyz[0]])
        to_robot = np.array([base_xy[0] - obj_center[0], base_xy[1] - obj_center[1], 0.0])
        to_robot /= max(float(np.linalg.norm(to_robot)), 1e-12)
        axes = R_obj[:, :]
        scores = [abs(float(np.dot(axis[:2], to_robot[:2]))) for axis in axes.T]
        surface_normal = axes[:, int(np.argmax(scores))]
        if float(np.dot(surface_normal[:2], to_robot[:2])) < 0.0:
            surface_normal = -surface_normal
        pull_xy = np.asarray(surface_normal[:2], dtype=float)
        pull_xy /= max(float(np.linalg.norm(pull_xy)), 1e-12)
        print("estimated fryer surface normal / pull direction:", pull_xy.tolist())

        try:
            # 4) IK and move to a horizontal pregrasp, then to contact.
            q_pre = solve_ik(pregrasp, tcp_quat_wxyz, arm=ARM)
            if not move_to_joint_positions(q_pre, max_steps=100, settle_steps=12):
                raise RuntimeError("pregrasp joint execution returned False")
            q_contact = solve_ik(contact, tcp_quat_wxyz, arm=ARM)
            if not move_to_joint_positions(q_contact, max_steps=100, settle_steps=12):
                raise RuntimeError("contact joint execution returned False")

            # 5) Close, pull along the estimated fryer front-surface normal, and release.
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
