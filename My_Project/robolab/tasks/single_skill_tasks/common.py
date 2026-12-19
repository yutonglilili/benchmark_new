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
from isaaclab.assets import ArticulationCfg, AssetBaseCfg
from isaaclab.managers import EventTermCfg, TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass
from pxr import Usd, UsdPhysics

from robolab.tasks.single_skill_tasks.joint_opening import closed_reference, joint_open, joint_closed

from robolab.constants import LYT_SCENE_DIR, SCENE_DIR
from robolab.core.motion.lift2_model import (
    ARM_JOINT_NAMES,
    LIFT2_NAVIGATION_ARM_HOME,
)
from robolab.core.scenes import (
    find_scene_file,
    import_scene_from_prim_paths,
)
from robolab.tasks.benchmark_geometry import navigation_near, pickup, placement, settled, clear_of_grippers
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

PICK_PLACE_SECONDS = ARTICULATION_SECONDS = NAVIGATION_SECONDS = 300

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
    "lift2.check_navigation_reachability@1",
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
    """

    scene = import_scene_from_prim_paths(scene_path, dict(movable))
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


def _select(mask, env_id):
    return mask if env_id is None else bool(mask[env_id])


def released(env, object, env_id=None):
    """Compatibility for manual policies only. No success predicate needs release."""
    return _select(~pickup(get_world(env), object), env_id)


def _placed(env, object, target, mode, env_id, source=None, shelf=None):
    world = get_world(env)
    points = world.get_support_points(object)
    valid = placement(world, object, target, mode, points=points)
    if source:
        valid &= placement(world, object, source, "outside", points=points)
    if shelf:
        valid &= placement(world, object, shelf, "surface", points=points)
    valid &= clear_of_grippers(world, object)
    bodies = (object, target) + tuple(x for x in (source, shelf) if x)
    stable = settled(world, f"{mode}:{object}:{target}:{source}:{shelf}", valid, *bodies)
    return _select(stable, env_id)


def onto_shelf_inside(env, object, container, shelf, env_id=None):
    return _placed(env, object, container, "inside", env_id, shelf=shelf)


def into_container(env, object, container, env_id=None, *, mode="tray"):
    return _placed(env, object, container, mode, env_id)


def into_container_below_rim(env, object, container, env_id=None):
    return _placed(env, object, container, "inside", env_id)


def onto_surface(env, object, surface, env_id=None):
    return _placed(env, object, surface, "surface", env_id)


def out_of_container_onto_surface(env, object, container, surface, env_id=None):
    return _placed(env, object, surface, "surface", env_id, source=container)


def opened_joint(env, object, env_id=None):
    world = get_world(env)
    valid = joint_open(world, object, env.cfg.joint_opening_references[object])
    valid &= clear_of_grippers(world, object)
    return _select(settled(world, "open:" + object, valid, object), env_id)


def closed_joint(env, object, env_id=None):
    world = get_world(env)
    valid = joint_closed(world, object, env.cfg.joint_opening_references[object])
    valid &= clear_of_grippers(world, object)
    return _select(settled(world, "close:" + object, valid, object), env_id)


def navigated_to(env, target, env_id=None):
    world = get_world(env)
    valid = navigation_near(world, target)
    return _select(settled(world, "nav:" + target, valid, "robot", target), env_id)
