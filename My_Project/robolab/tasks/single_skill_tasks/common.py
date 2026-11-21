"""Shared helpers for the optimized single-skill benchmark tasks.

Every task file in this package selects one optimized scene from
``assets/optimized_single_skill_tasks/<Task_Name>/`` and declares

* the movable body the robot has to manipulate (registered as a
  ``RigidObjectCfg``),
* the static receiving / reference prims (registered as ``AssetBaseCfg``
  extras, i.e. read-only views that never change the scene's physics),
* one success predicate built from the helpers below.

The optimized scene USD stays the single source of truth for what is dynamic:
non-task rigid bodies have their ``PhysicsRigidBodyAPI`` deleted and non-task
joints are authored ``active = false``, so registering a table, cabinet or
plate here does not make its doors or internal parts move.

Predicates follow the framework contract in ``robolab.core.task.conditionals``:
``env_id=None`` returns a ``(num_envs,)`` boolean tensor, ``env_id=<int>``
returns a python ``bool``.
"""

from __future__ import annotations

import os
from typing import Any, Mapping

import isaaclab.envs.mdp as mdp
import isaaclab.sim as sim_utils
import torch
from isaaclab.assets import ArticulationCfg, AssetBaseCfg
from isaaclab.managers import EventTermCfg, TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass
from pxr import Usd, UsdPhysics

from robolab.tasks.single_skill_tasks.joint_opening import closed_reference, joint_measurement

from robolab.constants import LYT_SCENE_DIR, SCENE_DIR
from robolab.core.motion.lift2_model import (
    ARM_JOINT_NAMES,
    LIFT2_NAVIGATION_ARM_HOME,
)
from robolab.core.scenes import (
    find_scene_file,
    import_scene_from_prim_paths,
    rigid_object_cfg_from_usd,
)
from robolab.core.task.conditionals import object_grabbed, object_in_container
from robolab.core.task.predicate_logic import _and, _not
from robolab.core.task.robot_profile import (
    ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE,
    RobotProfileCfg,
)
from robolab.core.events.reset_pose import reset_pose_to_default
from robolab.core.world.world_state import get_world
from robolab.tasks.single_skill_tasks._usd_joint import (
    JointReference,
    joint_reference as _usd_joint_reference,
)

# Scene root of the generated single-skill benchmark assets.  Paths handed to
# the scene importer are resolved relative to ``assets/lyt_scenes``.
SINGLE_SKILL_SCENE_DIR = "../optimized_single_skill_tasks"

# Set this to an absolute ``seed_XXXX.usda`` path to replay one frozen seed
# instead of the task's base scene.  The campaign passes one scene per run, so
# a single process-wide override is enough.
SCENE_OVERRIDE_ENV = "ROBOLAB_TASK_SCENE_USD"

LEFT_GRIPPER = "left_gripper"
RIGHT_GRIPPER = "right_gripper"
ROBOT_NAME = "robot"

# Thresholds agreed for the benchmark.  See docs in the task package.
CONTAINER_TOLERANCE = 0.05
SURFACE_XY_TOLERANCE = 0.02
# Resting band around the surface's top face.  The scene importer measures the
# *visual* mesh bbox while PhysX resolves the simplified collision hull, so a
# settled object can sit a few centimetres below the visual top face; the upper
# bound still rejects objects held in the air.
SURFACE_Z_TOLERANCE = 0.02
SURFACE_Z_DEPTH = 0.06
RIM_MARGIN = 0.01
STATIONARY_SPEED = 0.10
PRISMATIC_CLOSE_RESIDUAL = 0.02
REVOLUTE_CLOSE_RESIDUAL_DEG = 10.0
REVOLUTE_OPEN_DEG = 60.0
NAVIGATION_MAX_DISTANCE = 0.6

PICK_PLACE_SECONDS = 240
ARTICULATION_SECONDS = 180
NAVIGATION_SECONDS = 300

ATTRIBUTES_PICK_PLACE = ["pick_place", "semantics", "dual_arm", "mobile_base"]
ATTRIBUTES_ARTICULATION = ["articulation", "manipulation", "dual_arm", "mobile_base"]
ATTRIBUTES_NAVIGATION = ["navigation", "mobile_base"]

# Complete Lift2 tool surface: the agent may search, navigate, adjust the
# platform and manipulate throughout the episode.
LIFT2_AGENT_TOOLS = (
    "lift2.get_env_observation@1",
    "lift2.segment_sam3_text_prompt@1",
    "lift2.segment_sam3_point_prompt@1",
    "lift2.point_prompt_molmo@1",
    "lift2.get_sam3_mask@1",
    "lift2.get_object_pose@1",
    "lift2.sample_grasp_pose@1",
    "lift2.get_current_joint_positions@1",
    "lift2.get_current_eef_pose@1",
    "lift2.get_robot_relative_eef_pose@1",
    "lift2.get_robot_position@1",
    "lift2.find_object_base_rotate@1",
    "lift2.get_navigation_pose@1",
        "lift2.measure_surface_clearance@1",
        "lift2.navigate_relative@1",
    "lift2.navigate_to_pose@1",
    "lift2.solve_ik@1",
    "lift2.move_to_joint_positions@1",
    "lift2.goto_home_joint_position@1",
    "lift2.move_hand@1",
    "lift2.grasp_object@1",
    "lift2.lift_arm@1",
    "lift2.open_gripper@1",
    "lift2.close_gripper@1",
    "lift2.check_object_in_hand@1",
    "lift2.save_current_observation@1",
    "lift2.write_video@1",
    "lift2.move_lift@1",
)

LIFT2_ROBOT_PROFILE = RobotProfileCfg(
    route=ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE,
    name="lift2",
    mount_name="lift2_mount_bbox",
    default_arm="left",
    active_arms=("left", "right"),
    active_base=True,
    base_command_mode="xyyaw",
    action_mode="absolute_ik",
    camera_mode="fixed",
    initial_joint_positions={
        "joint4": 0.45,
        **dict(zip(ARM_JOINT_NAMES[0], LIFT2_NAVIGATION_ARM_HOME, strict=True)),
        **dict(zip(ARM_JOINT_NAMES[1], LIFT2_NAVIGATION_ARM_HOME, strict=True)),
    },
)



# --------------------------------------------------------------------------
# Scene assembly
# --------------------------------------------------------------------------


def task_scene(task_name: str) -> str:
    """Return the scene path of one single-skill task.

    ``ROBOLAB_TASK_SCENE_USD`` overrides the base scene so a frozen
    ``seed_XXXX.usda`` (object poses, joint frame/limits and the navigation
    start are baked into it) can be replayed as the scene itself.
    """

    override = os.environ.get(SCENE_OVERRIDE_ENV)
    if override:
        return override
    return os.path.join(LYT_SCENE_DIR, SINGLE_SKILL_SCENE_DIR, task_name, "scene.usda")


def build_scene(
    scene_path: str,
    movable: Mapping[str, str],
    targets: Mapping[str, str] | None = None,
    contact_sensors: bool = True,
) -> Any:
    """Build the scene config for one task.

    Args:
        scene_path: Path handed to :func:`import_scene_from_prim_paths`.
        movable: ``alias -> prim path`` for dynamic bodies.  Each entry becomes
            a ``RigidObjectCfg`` (the prim is already a dynamic rigid body in
            the optimized USD).
        targets: ``alias -> prim path`` for static receiving / reference prims.
            Static colliders have no ``PhysicsRigidBodyAPI``, so they are bound
            as ``AssetBaseCfg`` extras: readable via ``world.get_pose`` /
            ``world.get_bbox``, but without touching physics.
        contact_sensors: Set to ``False`` for navigation scenes whose USD keeps
            no rigid body at all.  Isaac Lab refuses to activate contact
            sensors on a scene prim without rigid bodies.
    """

    scene = _scene_class(scene_path, movable, contact_sensors)
    if targets:
        stage = Usd.Stage.Open(find_scene_file(scene_path, SCENE_DIR))
        if stage is None:
            raise ValueError(f"Failed to open scene USD: {scene_path}")
        default_prim = stage.GetDefaultPrim()
        if not default_prim:
            raise ValueError(f"Scene USD has no default prim: {scene_path}")
        default_path = str(default_prim.GetPath())
        for alias, prim_path in targets.items():
            if alias in movable:
                raise ValueError(f"Alias {alias!r} is used for both movable and target")
            setattr(
                scene,
                alias,
                AssetBaseCfg(
                    prim_path=_runtime_prim_path(default_path, prim_path),
                    spawn=None,
                ),
            )
    return scene


def _scene_class(scene_path: str, movable: Mapping[str, str], contact_sensors: bool):
    """Scene config class for one task.

    ``import_scene_from_prim_paths`` always spawns the scene with
    ``activate_contact_sensors=True``, which Isaac Lab rejects for a scene USD
    that keeps no rigid body at all (the navigation scenes).  Such scenes get a
    hand-built config with the flag turned off; everything else uses the shared
    importer.
    """

    if contact_sensors:
        return import_scene_from_prim_paths(scene_path, dict(movable))

    resolved = find_scene_file(scene_path, SCENE_DIR)

    @configclass
    class ContactlessSceneConfig:
        scene = AssetBaseCfg(
            prim_path="{ENV_REGEX_NS}/scene",
            spawn=sim_utils.UsdFileCfg(
                usd_path=resolved,
                activate_contact_sensors=False,
            ),
        )

    for name, prim_path in movable.items():
        if name == "scene":
            raise ValueError("'scene' is reserved and cannot be used as an object name")
        setattr(ContactlessSceneConfig, name, rigid_object_cfg_from_usd(resolved, prim_path))
    return ContactlessSceneConfig


def _runtime_prim_path(default_prim_path: str, prim_path: str) -> str:
    """Map a source-stage prim path to its cloned Isaac Lab path."""

    path = "/" + str(prim_path).strip().lstrip("/")
    if path == default_prim_path:
        suffix = ""
    elif path.startswith(default_prim_path + "/"):
        suffix = path[len(default_prim_path):]
    else:
        raise ValueError(
            f"Prim path {prim_path!r} is outside scene default prim {default_prim_path!r}"
        )
    return "{ENV_REGEX_NS}/scene" + suffix


def joint_reference(
    scene_path: str,
    joint_prim_path: str,
    closed_side: str = "upper",
) -> JointReference:
    """Closed-side joint reference of the scene that will actually be loaded."""

    return _usd_joint_reference(
        find_scene_file(scene_path, SCENE_DIR),
        joint_prim_path,
        closed_side=closed_side,
    )


def make_terminations(success_func, params: Mapping[str, Any]):
    """Build the ``time_out`` + ``success`` termination config for one task.

    The locals are bound to names that the class body does not assign: a class
    body resolves a name to its own namespace (then globals) as soon as that
    name is assigned anywhere in the body, so ``func=success`` would raise
    ``NameError`` here.
    """

    terminations_params = dict(params)

    @configclass
    class SingleSkillTerminations:
        time_out = DoneTerm(func=mdp.time_out, time_out=True)
        success = DoneTerm(func=success_func, params=terminations_params)

    return SingleSkillTerminations


# --------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------


def _finish(result, env_id: int | None):
    """Normalise a predicate result to the framework contract."""

    if env_id is None:
        if isinstance(result, torch.Tensor):
            return result
        return torch.as_tensor(bool(result))
    if isinstance(result, torch.Tensor):
        return bool(result.reshape(-1)[0])
    return bool(result)


def _to_tensor(values, device: torch.device) -> torch.Tensor:
    if isinstance(values, torch.Tensor):
        return values.to(device=device, dtype=torch.float32)
    return torch.tensor(
        [[float(v[0]), float(v[1]), float(v[2])] for v in values],
        dtype=torch.float32,
        device=device,
    )


def _bounds(world, name: str, env_id: int | None):
    """Return ``(min_xyz, max_xyz, centroid)`` of one body's oriented bbox."""

    device = torch.device(world.env.device)
    corners, centroid = world.get_bbox(name, env_id=env_id)
    if env_id is None:
        corners = corners.to(device=device, dtype=torch.float32)
        centroid = centroid.to(device=device, dtype=torch.float32)
        return corners.min(dim=1).values, corners.max(dim=1).values, centroid
    corners = _to_tensor(corners, device)
    centroid = _to_tensor([centroid], device)[0]
    return corners.min(dim=0).values, corners.max(dim=0).values, centroid


def _slow_enough(world, name: str, threshold: float, env_id: int | None):
    velocity = world.get_velocity(name, env_id=env_id)
    if env_id is None:
        return torch.linalg.vector_norm(velocity[:, :3], dim=1) <= threshold
    return torch.linalg.vector_norm(velocity[:3]) <= threshold


def _oriented_box(world, name: str, env_id: int | None):
    """Return ``(centroid, half_extents, quaternion, single)`` of one body's OBB.

    The half extents are expressed in the body's own frame, derived from the
    ``world.get_bbox`` corners so they stay consistent with ``world.get_pose``
    (unlike ``world.get_aabb``, which keeps the authored absolute translation).
    """

    corners, centroid = world.get_bbox(name, env_id=env_id)
    _, quaternion = world.get_pose(name, env_id=env_id)
    device = torch.device(world.env.device)
    single = env_id is not None
    if single:
        corners = _to_tensor(corners, device).unsqueeze(0)
        centroid = _to_tensor([centroid], device)
        quaternion = quaternion.to(device=device, dtype=torch.float32).unsqueeze(0)
    else:
        corners = corners.to(device=device, dtype=torch.float32)
        centroid = centroid.to(device=device, dtype=torch.float32)
        quaternion = quaternion.to(device=device, dtype=torch.float32)

    num_envs, num_corners = corners.shape[0], corners.shape[1]
    repeated = quaternion.unsqueeze(1).expand(num_envs, num_corners, 4).reshape(-1, 4)
    local = _rotate_by_quat_inverse(
        (corners - centroid.unsqueeze(1)).reshape(-1, 3), repeated
    ).reshape(num_envs, num_corners, 3)
    half_extents = (local.amax(dim=1) - local.amin(dim=1)) * 0.5
    return centroid, half_extents, quaternion, single


def _inside_oriented_box(
    world,
    object: str,
    container: str,
    tolerance: float,
    env_id: int | None,
):
    """True when the object's centroid lies inside the container's own OBB."""

    container_centroid, half_extents, quaternion, single = _oriented_box(
        world, container, env_id
    )
    object_centroid = _bounds(world, object, env_id)[2]
    if single:
        object_centroid = object_centroid.unsqueeze(0)
    offset = _rotate_by_quat_inverse(object_centroid - container_centroid, quaternion)
    inside = (offset.abs() <= half_extents + tolerance).all(dim=-1)
    return inside, single


# --------------------------------------------------------------------------
# Closed references for the joint tasks
# --------------------------------------------------------------------------


@configclass
class PassiveArticulationEvents:
    """The articulation owns its links' reset poses and velocities."""
    reset = EventTermCfg(func=reset_pose_to_default, mode="reset", params={"asset_cfg": ["robot", "joint_base"]})


def articulation_scene(scene_path, movable, closed_side, targets=None, *, passive_articulation=False):
    name, path = next(iter(movable.items()))
    stage = Usd.Stage.Open(find_scene_file(scene_path, SCENE_DIR))
    joint, = (p for p in Usd.PrimRange(stage.GetPrimAtPath(path))
              if p.IsA(UsdPhysics.RevoluteJoint) or p.IsA(UsdPhysics.PrismaticJoint))
    ref = closed_reference(stage, joint, path, "joint_base", closed_side)
    scene = build_scene(scene_path, movable, {**(targets or {}), "joint_base": ref["fixed_path"]})
    if passive_articulation:
        from robolab.core.scenes.utils import _prim_world_pose
        base = stage.GetPrimAtPath(ref["fixed_path"])
        if not base.HasAPI(UsdPhysics.ArticulationRootAPI):
            raise ValueError(f"Expected a passive articulation root at {base.GetPath()}")
        position, orientation = _prim_world_pose(base)
        scene.joint_base = ArticulationCfg(
            prim_path=scene.joint_base.prim_path, spawn=None, actuators={},
            init_state=ArticulationCfg.InitialStateCfg(pos=position, rot=orientation),
        )
    return scene, {name: ref}


# Success predicates
# --------------------------------------------------------------------------


def released(env, object: str, env_id: int | None = None):
    """True when neither Lift2 gripper is touching ``object``."""

    left = _not(object_grabbed(env, object=object, gripper_name=LEFT_GRIPPER, env_id=env_id))
    right = _not(object_grabbed(env, object=object, gripper_name=RIGHT_GRIPPER, env_id=env_id))
    return _finish(_and(left, right), env_id)


def into_container(
    env,
    object: str,
    container: str,
    tolerance: float = CONTAINER_TOLERANCE,
    require_released: bool = True,
    env_id: int | None = None,
):
    """Object settled inside an open-top container and no longer held.

    The shared convex-hull predicate deliberately removes the top faces of an
    open container, making its accepted volume unbounded above the rim.  That
    behavior is useful for approach reasoning but is too permissive for a
    terminal benchmark condition: merely releasing an object high above the
    target used to end the episode before its landing was observed.  Bound the
    terminal volume at the rim (with the configured geometry allowance) and
    require the object to have settled.
    """

    result = object_in_container(
        env,
        object=object,
        container=container,
        tolerance=tolerance,
        require_contact_with=False,
        require_gripper_detached=False,
        env_id=env_id,
    )
    world = get_world(env)
    container_centroid, half_extents, quaternion, single = _oriented_box(
        world, container, env_id
    )
    object_centroid = _bounds(world, object, env_id)[2]
    if single:
        object_centroid = object_centroid.unsqueeze(0)
    object_local = _rotate_by_quat_inverse(
        object_centroid - container_centroid, quaternion
    )
    below_rim_allowance = object_local[..., 2] <= (
        half_extents[..., 2] + tolerance
    )
    result = _and(result, below_rim_allowance)
    result = _and(result, _slow_enough(world, object, STATIONARY_SPEED, env_id))
    if require_released:
        result = _and(result, released(env, object=object, env_id=env_id))
    return _finish(result, env_id)


def into_container_below_rim(
    env,
    object: str,
    container: str,
    tolerance: float = CONTAINER_TOLERANCE,
    rim_margin: float = RIM_MARGIN,
    require_released: bool = True,
    env_id: int | None = None,
):
    """Container placement that must also end below the container rim.

    ``object_in_container`` drops the top faces of an open-top container, so
    the region above the rim also counts as "inside".  A cabinet shell is such
    a case: an object resting on top of the cabinet would pass the geometric
    test, so require the object's bottom to sit ``rim_margin`` below the rim.

    The cabinet shell is hollow, so the containment test uses the shell's own
    oriented box rather than a convex hull of its surface meshes.
    """

    world = get_world(env)
    inside, single = _inside_oriented_box(world, object, container, tolerance, env_id)
    object_min, _, _ = _bounds(world, object, env_id)
    _, container_max, _ = _bounds(world, container, env_id)
    below_rim = object_min[..., 2] <= container_max[..., 2] - rim_margin
    if single:
        below_rim = below_rim.unsqueeze(0)
    result = _and(inside, below_rim)
    # Match the terminal semantics of ``into_container``.  A released object
    # can briefly cross the cabinet/drawer volume while it is still falling;
    # that transient frame must not terminate the episode as a successful
    # placement.
    result = _and(result, _slow_enough(world, object, STATIONARY_SPEED, env_id))
    if require_released:
        result = _and(result, released(env, object=object, env_id=env_id))
    return _finish(result, env_id)


def onto_surface(
    env,
    object: str,
    surface: str,
    xy_tolerance: float = SURFACE_XY_TOLERANCE,
    z_tolerance: float = SURFACE_Z_TOLERANCE,
    z_depth: float = SURFACE_Z_DEPTH,
    require_stationary: bool = True,
    require_released: bool = True,
    env_id: int | None = None,
):
    """Object resting on a static surface (table, counter, shelf).

    The receiving surface is a static collider without a contact sensor, so the
    test is geometric: the object's centroid lies inside the surface footprint
    and its bottom face sits within ``z_tolerance`` above / ``z_depth`` below
    the surface's top face, at rest and released.
    """

    world = get_world(env)
    object_min, _, object_centroid = _bounds(world, object, env_id)
    surface_min, surface_max, _ = _bounds(world, surface, env_id)

    inside_footprint = (
        (object_centroid[..., 0] >= surface_min[..., 0] - xy_tolerance)
        & (object_centroid[..., 0] <= surface_max[..., 0] + xy_tolerance)
        & (object_centroid[..., 1] >= surface_min[..., 1] - xy_tolerance)
        & (object_centroid[..., 1] <= surface_max[..., 1] + xy_tolerance)
    )
    height_error = object_min[..., 2] - surface_max[..., 2]
    resting = (height_error <= z_tolerance) & (height_error >= -z_depth)
    result = _and(inside_footprint, resting)
    if require_stationary:
        result = _and(result, _slow_enough(world, object, STATIONARY_SPEED, env_id))
    if require_released:
        result = _and(result, released(env, object=object, env_id=env_id))
    return _finish(result, env_id)


def out_of_container_onto_surface(
    env,
    object: str,
    container: str,
    surface: str,
    tolerance: float = CONTAINER_TOLERANCE,
    xy_tolerance: float = SURFACE_XY_TOLERANCE,
    z_tolerance: float = SURFACE_Z_TOLERANCE,
    z_depth: float = SURFACE_Z_DEPTH,
    env_id: int | None = None,
):
    """Object taken out of its container and set down on the table.

    Used by the correlated scenes, where the object starts inside or on top of
    the container: success is the negation of the ``into_container`` test plus
    a resting placement on the table that carries the container.
    """

    inside = object_in_container(
        env,
        object=object,
        container=container,
        tolerance=tolerance,
        require_contact_with=False,
        require_gripper_detached=False,
        env_id=env_id,
    )
    placed = onto_surface(
        env,
        object=object,
        surface=surface,
        xy_tolerance=xy_tolerance,
        z_tolerance=z_tolerance,
        z_depth=z_depth,
        env_id=env_id,
    )
    return _finish(_and(_not(inside), placed), env_id)


def opened_joint(env, object, min_opening, env_id=None):
    ref = env.cfg.joint_opening_references[object]
    opening, _ = joint_measurement(get_world(env), object, ref, env_id)
    return _finish(opening >= min_opening, env_id)


def closed_joint(env, object, tolerance, env_id=None):
    ref = env.cfg.joint_opening_references[object]
    _, residual = joint_measurement(get_world(env), object, ref, env_id)
    return _finish(residual <= tolerance, env_id)


def navigated_to(
    env,
    target: str,
    max_distance: float = NAVIGATION_MAX_DISTANCE,
    env_id: int | None = None,
):
    """Robot base within ``max_distance`` of the target's footprint in XY.

    The measured distance is the XY distance from the robot's ``base_link``
    centre to the point where the straight line from the robot to the target's
    centre crosses the target's boundary.  Height is ignored.

    The boundary is the target's oriented bounding box, rebuilt from
    ``world.get_bbox`` corners inside the target's own frame.  ``world.get_aabb``
    must not be used here: for these scenes it returns the primitive's local
    bound, which still carries the authored absolute translation, while
    ``get_pose`` returns the root pose.
    """

    world = get_world(env)
    robot_position, _ = world.get_pose(ROBOT_NAME, env_id=env_id)
    _, target_orientation = world.get_pose(target, env_id=env_id)
    corners, centroid = world.get_bbox(target, env_id=env_id)

    device = torch.device(world.env.device)
    single = env_id is not None
    if single:
        robot_position = robot_position.unsqueeze(0)
        target_orientation = target_orientation.unsqueeze(0)
        corners = _to_tensor(corners, device).unsqueeze(0)
        centroid = _to_tensor([centroid], device)
    else:
        robot_position = robot_position.to(device=device, dtype=torch.float32)
        target_orientation = target_orientation.to(device=device, dtype=torch.float32)
        corners = corners.to(device=device, dtype=torch.float32)
        centroid = centroid.to(device=device, dtype=torch.float32)

    num_envs, num_corners = corners.shape[0], corners.shape[1]
    repeated = target_orientation.unsqueeze(1).expand(num_envs, num_corners, 4).reshape(-1, 4)
    local_corners = _rotate_by_quat_inverse(
        (corners - centroid.unsqueeze(1)).reshape(-1, 3), repeated
    ).reshape(num_envs, num_corners, 3)
    half_extents = (local_corners.amax(dim=1) - local_corners.amin(dim=1)) * 0.5

    offset = robot_position - centroid
    origin = _rotate_by_quat_inverse(offset, target_orientation)[..., :2]
    direction = -origin
    reach = torch.linalg.vector_norm(offset[..., :2], dim=-1)

    lower = -half_extents[..., :2]
    upper = half_extents[..., :2]
    epsilon = 1e-8
    safe = torch.where(direction.abs() < epsilon, torch.full_like(direction, epsilon), direction)
    enter = torch.minimum(
        (lower - origin) / safe, (upper - origin) / safe
    ).max(dim=-1).values.clamp(min=0.0)

    boundary_distance = enter * reach
    if single:
        return bool(boundary_distance.reshape(-1)[0] <= max_distance)
    return boundary_distance <= max_distance


def _rotate_by_quat_inverse(vector: torch.Tensor, quaternion: torch.Tensor) -> torch.Tensor:
    """Rotate ``vector`` (N,3) by the inverse of ``quaternion`` (N,4, wxyz)."""

    w = quaternion[..., 0:1]
    xyz = quaternion[..., 1:4]
    inverse = torch.cat([w, -xyz], dim=-1)
    return _quat_rotate(vector, inverse)


def _quat_rotate(vector: torch.Tensor, quaternion: torch.Tensor) -> torch.Tensor:
    w = quaternion[..., 0:1]
    xyz = quaternion[..., 1:4]
    term1 = torch.cross(xyz, vector, dim=-1)
    term2 = torch.cross(xyz, term1, dim=-1)
    return vector + 2.0 * (w * term1 + term2)
