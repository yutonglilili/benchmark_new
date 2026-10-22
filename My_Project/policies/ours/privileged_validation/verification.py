"""Necessary geometry/constraint checks for proposed tools, not success oracles."""
import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import mesh_points, unit


def grasp_checks(grasp, position, quaternion_xyzw):
    points = mesh_points(grasp.meshes)
    lo, hi = points.min(0), points.max(0)
    position = np.asarray(position)
    outside = float(np.linalg.norm(np.maximum(np.maximum(lo - position, position - hi), 0)))
    rotation = Rotation.from_quat(quaternion_xyzw)
    approach, jaw = rotation.apply([1, 0, 0]), rotation.apply([0, 1, 0])
    alignment = float(np.dot(-approach, grasp.outward))
    span = float(np.ptp(points @ jaw))
    # A knob can also be grasped from above: alignment with one inferred panel
    # normal is a preference, not ground truth about every valid orientation.
    return {"outside_part_aabb_m": outside, "approach_outward_alignment": alignment,
            "closing_span_m": span, "necessary_checks_passed": bool(outside < .02 and span < .088),
            "limitation": "necessary geometric conditions only; contact and task progress must be measured"}


def trajectory_checks(points, axis, initial_position):
    """Consistency with a fixed, rigid grasp model, not tool validity.

    Command targets may depart from this model while physical compliance or
    regrasping still produces a successful executed trajectory.
    """
    points = np.asarray(points)
    direction = unit(axis["direction_world"])
    initial = np.asarray(initial_position)
    if axis["kind"] == "prismatic":
        displacement = points - initial
        residual = displacement - (displacement @ direction)[:, None] * direction
        value = float(np.linalg.norm(residual, axis=1).max())
        return {"max_off_axis_m": value, "rigid_model_consistent": value < .01,
                "can_reject_tool_without_execution": False}
    origin = np.asarray(axis["point_world"])
    offsets = points - origin
    initial_offset = initial - origin
    height = offsets @ direction
    radius = np.linalg.norm(offsets - height[:, None] * direction, axis=1)
    initial_height = float(initial_offset @ direction)
    initial_radius = np.linalg.norm(initial_offset - initial_height * direction)
    radial = float(np.abs(radius - initial_radius).max())
    axial = float(np.abs(height - initial_height).max())
    return {"max_radial_constraint_error_m": radial, "max_axial_constraint_error_m": axial,
            "rigid_model_consistent": radial < .01 and axial < .01,
            "can_reject_tool_without_execution": False}
