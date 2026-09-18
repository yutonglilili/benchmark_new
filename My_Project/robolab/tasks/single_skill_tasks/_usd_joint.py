"""Pure-USD joint geometry for the single-skill benchmark tasks.

The optimized scenes keep the task's movable part as a dynamic rigid body
driven by a single PhysX joint, and they deliberately remove every
articulation root.  Isaac Lab can therefore read the movable body's pose but
not a joint angle, so the task predicates need the joint frame (axis and the
closed-side limit) straight from the scene USD.

This module depends only on ``pxr`` and the standard library, so it can be
exercised without launching Isaac Sim.

Note: task files are loaded through ``importlib`` without being registered in
``sys.modules`` (see ``robolab.core.task.task_utils.load_task_from_file``), so
this module -- like every task file -- must not combine
``from __future__ import annotations`` with ``@dataclass``.
"""

import math
from dataclasses import dataclass

_AXIS_VECTORS = {
    "X": (1.0, 0.0, 0.0),
    "Y": (0.0, 1.0, 0.0),
    "Z": (0.0, 0.0, 1.0),
}


@dataclass(frozen=True)
class JointReference:
    """Closed-side reference for one task joint.

    ``delta`` is measured from the joint value authored in the loaded scene
    (``0`` in every generated seed) to the closed-side limit: metres for a
    prismatic joint, degrees for a revolute joint.  Its *sign* is resolved from
    the scene geometry (see :func:`_signed_closing_delta`) because the joint
    axis convention alone is not reliable across asset families.
    """

    joint_prim_path: str
    revolute: bool
    axis_world: tuple[float, float, float]
    delta: float

    @property
    def delta_radians(self) -> float:
        return math.radians(self.delta)

    @property
    def magnitude(self) -> float:
        return abs(self.delta)


def joint_reference(
    scene_usd: str,
    joint_prim_path: str,
    closed_side: str = "upper",
) -> JointReference:
    """Read the closed-side joint reference of ``joint_prim_path``.

    Args:
        scene_usd: Absolute path of the scene actually loaded (base scene or a
            generated seed scene).
        joint_prim_path: USD path of the task joint.
        closed_side: ``"upper"`` or ``"lower"`` — which limit is the closed
            configuration for this asset family.
    """
    from pxr import Gf, Usd, UsdGeom, UsdPhysics

    if closed_side not in ("upper", "lower"):
        raise ValueError(f"closed_side must be 'upper' or 'lower', got {closed_side!r}")

    stage = Usd.Stage.Open(str(scene_usd))
    if stage is None:
        raise ValueError(f"Failed to open scene USD: {scene_usd}")
    joint = stage.GetPrimAtPath(joint_prim_path)
    if joint is None or not joint.IsValid():
        raise ValueError(f"Joint prim {joint_prim_path!r} not found in {scene_usd}")

    lower = joint.GetAttribute("physics:lowerLimit").Get()
    upper = joint.GetAttribute("physics:upperLimit").Get()
    if lower is None or upper is None:
        raise ValueError(f"Joint {joint_prim_path!r} has no authored limits")
    closed = upper if closed_side == "upper" else lower

    revolute = joint.IsA(UsdPhysics.RevoluteJoint)
    axis_world = _joint_axis_world(stage, joint)
    delta = _signed_closing_delta(
        stage=stage,
        joint=joint,
        axis_world=axis_world,
        nominal_delta=float(closed) - _authored_joint_value(joint),
        revolute=revolute,
    )
    return JointReference(
        joint_prim_path=joint_prim_path,
        revolute=revolute,
        axis_world=axis_world,
        delta=delta,
    )


def _authored_joint_value(joint) -> float:
    """Joint value authored in the scene (0 means "as authored")."""

    for attribute_name in (
        "state:linear:physics:position",
        "state:angular:physics:position",
    ):
        attribute = joint.GetAttribute(attribute_name)
        if attribute and attribute.Get() is not None:
            return float(attribute.Get())
    return 0.0


def _joint_axis_world(stage, joint) -> tuple[float, float, float]:
    """Unit joint axis in world coordinates at the scene's authored state."""

    from pxr import Gf, UsdGeom

    axis_token = str(joint.GetAttribute("physics:axis").Get() or "X")
    axis_local = _AXIS_VECTORS.get(axis_token.upper())
    if axis_local is None:
        raise ValueError(f"Unsupported physics:axis token {axis_token!r}")

    # physics:axis lives in the joint frame, which is physics:localRot0 applied
    # on body0.
    local_rot = _as_rotation(joint.GetAttribute("physics:localRot0").Get(), Gf)
    axis_joint = local_rot.TransformDir(Gf.Vec3d(*axis_local)) if local_rot else Gf.Vec3d(*axis_local)

    body0_paths = joint.GetRelationship("physics:body0").GetTargets()
    if not body0_paths:
        raise ValueError(f"Joint {joint.GetPath()} has no physics:body0 target")
    body0 = stage.GetPrimAtPath(body0_paths[0])
    if body0 is None or not body0.IsValid():
        raise ValueError(f"Joint body0 {body0_paths[0]} is not present in the scene")

    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(body0)
    # Gf uses row-vector transforms. Taking matrix columns applies the
    # inverse rotation and mixes nonuniform scale into the joint direction.
    # Transform each basis vector using Gf itself, then remove its scale.
    basis = [matrix.TransformDir(Gf.Vec3d(*(1.0 if i == j else 0.0 for j in range(3))))
             for i in range(3)]
    lengths = [vector.GetLength() for vector in basis]
    if any(length <= 1e-9 for length in lengths):
        raise ValueError(f"Body0 {body0_paths[0]} has a degenerate world transform")

    world = Gf.Vec3d(0.0)
    for index, vector in enumerate(basis):
        world += (vector / lengths[index]) * axis_joint[index]
    if world.GetLength() <= 1e-9:
        raise ValueError(f"Joint {joint.GetPath()} resolved to a zero-length world axis")
    world = world.GetNormalized()
    return (float(world[0]), float(world[1]), float(world[2]))


def _as_rotation(quaternion, Gf):
    """Convert an authored ``physics:localRot0`` value to a ``Gf.Rotation``."""

    if quaternion is None:
        return None
    real = float(quaternion.GetReal())
    imaginary = quaternion.GetImaginary()
    return Gf.Rotation(
        Gf.Quatd(real, Gf.Vec3d(float(imaginary[0]), float(imaginary[1]), float(imaginary[2])))
    )


def _signed_closing_delta(
    *,
    stage,
    joint,
    axis_world,
    nominal_delta: float,
    revolute: bool,
) -> float:
    """Pick the closing direction by geometry, then attach the limit magnitude.

    ``physics:axis`` plus the closed-side limit gives the travel needed to
    close the joint, but the sign of that travel relative to the world axis is
    not consistent across asset families (the drawer of the white bedside
    table closes opposite to its authored axis, the chest of drawers closes
    along it).  Closing always retracts the movable part toward the furniture,
    so both candidate directions are evaluated on the authored scene and the
    one that brings the movable part's centre closer to the fixed body wins.
    """

    magnitude = abs(nominal_delta)
    if magnitude <= 1e-6:
        return nominal_delta

    body0 = _related_prim(stage, joint, "physics:body0")
    body1 = _related_prim(stage, joint, "physics:body1")
    if body0 is None or body1 is None:
        return nominal_delta

    fixed_center = _world_center(body0)
    movable_center = _world_center(body1)
    if fixed_center is None or movable_center is None:
        return nominal_delta

    hinge = _joint_anchor_world(joint, body0) if revolute else None
    best_delta = nominal_delta
    best_distance = None
    for sign in (1.0, -1.0):
        candidate = sign * magnitude
        moved = _moved_center(
            movable_center=movable_center,
            axis_world=axis_world,
            delta=candidate,
            hinge=hinge,
            revolute=revolute,
        )
        distance = (moved - fixed_center).GetLength()
        if best_distance is None or distance < best_distance - 1e-9:
            best_distance = distance
            best_delta = candidate
    return best_delta


def _moved_center(*, movable_center, axis_world, delta, hinge, revolute):
    """Centre of the movable part after moving the joint by ``delta``."""

    from pxr import Gf

    axis = Gf.Vec3d(*axis_world)
    if not revolute:
        return movable_center + axis * delta
    if hinge is None:
        return movable_center
    rotation = Gf.Rotation(axis, delta)
    return rotation.TransformDir(movable_center - hinge) + hinge


def _joint_anchor_world(joint, body0):
    """World position of the joint frame on body0 (the hinge origin)."""

    from pxr import Gf, UsdGeom

    local = joint.GetAttribute("physics:localPos0").Get()
    if local is None:
        return None
    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(body0)
    return matrix.Transform(Gf.Vec3d(float(local[0]), float(local[1]), float(local[2])))


def _world_center(prim):
    """Bounding-box centre of ``prim`` in world coordinates."""

    from pxr import Gf, Usd, UsdGeom

    if prim is None or not prim.IsValid():
        return None
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    bounds = cache.ComputeWorldBound(prim).ComputeAlignedRange()
    if bounds.IsEmpty():
        return None
    lower, upper = bounds.GetMin(), bounds.GetMax()
    return Gf.Vec3d(*(0.5 * (lower[i] + upper[i]) for i in range(3)))


def _related_prim(stage, joint, relationship_name):
    """Resolve a joint relationship (``physics:body0`` / ``physics:body1``)."""

    relationship = joint.GetRelationship(relationship_name)
    if not relationship:
        return None
    targets = relationship.GetTargets()
    if not targets:
        return None
    prim = stage.GetPrimAtPath(targets[0])
    return prim if prim is not None and prim.IsValid() else None
