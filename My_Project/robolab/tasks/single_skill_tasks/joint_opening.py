"""Joint opening in the fixed body's frame. Pose quaternions use wxyz."""

from typing import NamedTuple

import math

import torch


# Sole benchmark thresholds; task callbacks and YAML cannot override them.
# See docs/benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#joint-standard.
DOOR_OPEN_MIN_DEG = 75.0
DOOR_CLOSED_MAX_DEG = 5.0
DRAWER_OPEN_MIN_FRACTION = 0.75
DRAWER_CLOSED_MAX_FRACTION = 0.05


class JointGeometry(NamedTuple):
    opening: torch.Tensor
    residual: torch.Tensor
    transverse: torch.Tensor | None


def conjugate(q):
    return q * q.new_tensor([1, -1, -1, -1])


def multiply(a, b):
    aw, av = a[..., :1], a[..., 1:]
    bw, bv = b[..., :1], b[..., 1:]
    av, bv = torch.broadcast_tensors(av, bv)
    return torch.cat((aw * bw - (av * bv).sum(-1, keepdim=True),
                      aw * bv + bw * av + torch.linalg.cross(av, bv)), -1)


def rotate(q, v):
    qv, v = torch.broadcast_tensors(q[..., 1:], v)
    t = 2 * torch.linalg.cross(qv, v)
    return v + q[..., :1] * t + torch.linalg.cross(qv, t)


def closed_reference(stage, joint, movable_path, fixed, closed_side):
    """Bind the USD joint's closed limit, local frames and scaled anchors."""
    from pxr import Gf, UsdGeom, UsdPhysics

    if closed_side not in ("upper", "lower"):
        raise ValueError(f"Invalid closed side {closed_side}")
    revolute = joint.IsA(UsdPhysics.RevoluteJoint)
    if not revolute and not joint.IsA(UsdPhysics.PrismaticJoint):
        raise ValueError(f"Unsupported opening joint {joint.GetPath()}")
    limit = float(joint.GetAttribute(f"physics:{closed_side}Limit").Get())
    lower = float(joint.GetAttribute("physics:lowerLimit").Get())
    upper = float(joint.GetAttribute("physics:upperLimit").Get())
    travel = upper - lower
    if not math.isfinite(travel) or travel <= 0:
        raise ValueError(f"Invalid joint limits on {joint.GetPath()}: {lower}, {upper}")
    token = str(joint.GetAttribute("physics:axis").Get())
    axis = (Gf.Vec3d.XAxis(), Gf.Vec3d.YAxis(), Gf.Vec3d.ZAxis())["XYZ".index(token)]
    frames, anchors, paths = [], [], []
    cache = UsdGeom.XformCache()
    for i in (0, 1):
        path, = joint.GetRelationship(f"physics:body{i}").GetTargets()
        paths.append(str(path))
        transform = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(path))
        rotation = transform.RemoveScaleShear().ExtractRotationQuat().GetNormalized()
        local_pos = Gf.Vec3d(joint.GetAttribute(f"physics:localPos{i}").Get())
        anchors.append(rotation.GetInverse().Transform(transform.TransformDir(local_pos)))
        frames.append(Gf.Quatd(joint.GetAttribute(f"physics:localRot{i}").Get()).GetNormalized())
    if paths[1] != movable_path:
        raise ValueError(f"{joint.GetPath()} body1 differs from moving entity {movable_path}")
    fixed_axis = frames[0].Transform(axis)
    rotation = Gf.Rotation(axis, limit).GetQuat() if revolute else Gf.Quatd(1)
    closed_q = (frames[0] * rotation * frames[1].GetInverse()).GetNormalized()
    closed_anchor = anchors[0] if revolute else anchors[0] + fixed_axis * limit
    closed_pos = closed_anchor - closed_q.Transform(anchors[1])
    opening_axis = fixed_axis if closed_side == "lower" else -fixed_axis
    return {
        "fixed": fixed, "fixed_path": paths[0], "joint_path": str(joint.GetPath()),
        "closed_side": closed_side, "revolute": revolute, "travel": travel,
        "axis": list(fixed_axis), "opening_axis": list(opening_axis),
        "closed_position": list(closed_pos),
        "closed_quaternion": [closed_q.GetReal(), *closed_q.GetImaginary()],
        "closed_anchor": list(closed_anchor), "moving_anchor": list(anchors[1]),
    }


def joint_geometry(world, object, reference, env_id=None):
    """Measure signed opening, closure error and (for slides) off-axis error."""
    args = {} if env_id is None else {"env_id": env_id}
    pos, q = world.get_pose(object, **args)
    base_pos, base_q = world.get_pose(reference["fixed"], **args)
    # Round the final measurement in float64 so the same JSON number and tensor
    # scalar compare identically at decimal thresholds on a sliding joint.
    pos, q, base_pos, base_q = pos.double(), q.double(), base_pos.double(), base_q.double()
    local_q = multiply(conjugate(base_q), q)
    axis = q.new_tensor(reference["opening_axis"])
    if reference["revolute"]:
        delta = multiply(local_q, conjugate(q.new_tensor(reference["closed_quaternion"])))
        # Pick the shortest quaternion representative before extracting hinge twist.
        delta = torch.where(delta[..., :1] < 0, -delta, delta)
        twist = 2 * torch.atan2((delta[..., 1:] * axis).sum(-1), delta[..., 0])
        residual = 2 * torch.atan2(torch.linalg.vector_norm(delta[..., 1:], dim=-1), delta[..., 0])
        return JointGeometry(
            torch.rad2deg(twist).round(decimals=4),
            torch.rad2deg(residual).round(decimals=4),
            None,
        )
    pos = rotate(conjugate(base_q), pos - base_pos)
    offset = pos + rotate(local_q, pos.new_tensor(reference["moving_anchor"])) - pos.new_tensor(reference["closed_anchor"])
    opening = (offset * axis).sum(-1)
    transverse = offset - opening.unsqueeze(-1) * axis
    return JointGeometry(
        opening.round(decimals=6),
        torch.linalg.vector_norm(offset, dim=-1).round(decimals=6),
        torch.linalg.vector_norm(transverse, dim=-1).round(decimals=6),
    )


def joint_measurement(world, object, reference, env_id=None):
    """Return signed opening and residual to closure in degrees or metres."""
    measured = joint_geometry(world, object, reference, env_id)
    return measured.opening, measured.residual


def joint_open(world, object, reference, env_id=None):
    """The benchmark's sole open criterion, relative to full closure."""
    geometry = joint_geometry(world, object, reference, env_id)
    if reference["revolute"]:
        return geometry.residual >= DOOR_OPEN_MIN_DEG
    # The USD limits shift together when a seed rebases the joint.
    return geometry.opening >= round(reference["travel"] * DRAWER_OPEN_MIN_FRACTION, 6)


def joint_closed(world, object, reference, env_id=None):
    """Doors use the shortest angle; slides use absolute axial distance."""
    geometry = joint_geometry(world, object, reference, env_id)
    if reference["revolute"]:
        return geometry.residual <= DOOR_CLOSED_MAX_DEG
    return geometry.opening.abs() <= round(reference["travel"] * DRAWER_CLOSED_MAX_FRACTION, 6)
