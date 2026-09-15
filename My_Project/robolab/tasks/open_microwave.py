"""Task definition for opening the microwave door in scene 1.

The microwave asset is authored as a payload.  Its movable door is exposed at
``model_microwave001/E_door_2`` and is therefore bound explicitly below so that
the task can both track it and evaluate whether the agent opened it.
"""

import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
import torch
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.constants import LYT_SCENE_DIR
from robolab.core.scenes import import_scene_from_prim_paths
from robolab.core.task.task import Task
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.world.world_state import get_world


SCENE_PATH = os.path.join(LYT_SCENE_DIR, "scene_1_open_microwave.usda")
DOOR_PRIM_PATH = "/root/kitchen/model_microwave001/E_door_2"
OBJECT_PRIM_PATHS = {"microwave_door": DOOR_PRIM_PATH}


def microwave_door_open(
    env,
    object: str = "microwave_door",
    displacement: float = 0.08,
    env_id: int | None = None,
):
    """Return true once the door has moved away from its reset pose.

    The door rotates about a hinge, so its centroid also translates as it
    opens.  Measuring displacement from the first observation makes the
    predicate independent of the authored world origin and of the hinge axis.
    The initial pose is stored per environment and cleared automatically by
    :class:`WorldState` on reset.
    """

    world = get_world(env)
    position, _ = world.get_pose(object, env_id=env_id)
    state_key = f"microwave_door_open:{object}:{displacement}"

    def _reset(env_ids):
        state["initial_position"][env_ids] = position.new_zeros((len(env_ids), 3))
        state["initialized"][env_ids] = False

    # Allocate batched state lazily; this also supports single-env predicate
    # calls made by the condition-state machine.
    state = world.get_or_init_predicate_state(state_key, lambda: {
        "initial_position": position.new_zeros((env.num_envs, 3)),
        "initialized": torch.zeros(env.num_envs, dtype=torch.bool, device=position.device),
        "__reset__": _reset,
    })

    if env_id is None:
        new_rows = torch.logical_not(state["initialized"])
        if torch.any(new_rows):
            state["initial_position"][new_rows] = position[new_rows]
            state["initialized"][new_rows] = True
        return torch.linalg.vector_norm(position - state["initial_position"], dim=1) >= displacement

    if not bool(state["initialized"][env_id]):
        state["initial_position"][env_id] = position
        state["initialized"][env_id] = True
        return False
    return bool(torch.linalg.vector_norm(position - state["initial_position"][env_id]) >= displacement)


@configclass
class OpenMicrowaveTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=microwave_door_open,
        params={"object": "microwave_door", "displacement": 0.08},
    )


OpenMicrowaveScene = import_scene_from_prim_paths(SCENE_PATH, OBJECT_PRIM_PATHS)


@dataclass
class OpenMicrowaveTask(Task):
    """Use the Lift2 robot to open the microwave door."""

    object_prim_paths = OBJECT_PRIM_PATHS
    contact_object_list = ["microwave_door"]
    scene = OpenMicrowaveScene

    agent_tools = (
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

    robot_profile = RobotProfileCfg(
        route=ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE,
        name="lift2",
        mount_name="lift2_mount_bbox",
        default_arm="left",
        active_arms=("left", "right"),
        active_base=True,
        base_command_mode="xyyaw",
        action_mode="absolute_ik",
        camera_mode="fixed",
        initial_joint_positions={"joint4": 0.45},
    )

    skill_plan = []
    terminations = OpenMicrowaveTerminations
    instruction = {
        "default": "Open the microwave door.",
        "vague": "Open it.",
        "specific": "Use the Lift2 robot to grasp the microwave door handle and pull the door open.",
    }
    episode_length_s: int = 180
    attributes = ["articulation", "manipulation", "dual_arm", "mobile_base"]
    subtasks = []
