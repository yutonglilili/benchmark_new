"""Open the top drawer of the red filing cabinet in scene 1."""

import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
import torch
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.constants import LYT_SCENE_DIR
from robolab.core.scenes import import_scene_from_prim_paths
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.task import Task
from robolab.core.world.world_state import get_world


SCENE_PATH = os.path.join(LYT_SCENE_DIR, "scene_1_open_drawer.usda")
# The asset is "drawer filing cabinet005"; the uppermost drawer is the first
# drawer in its authored element map.
TOP_DRAWER_PRIM_PATH = "/root/living_room/model_chest_of_drawers_5/E_drawer_1_1"
OBJECT_PRIM_PATHS = {"top_drawer": TOP_DRAWER_PRIM_PATH}


def top_drawer_open(
    env,
    object: str = "top_drawer",
    displacement: float = 0.10,
    env_id: int | None = None,
):
    """Succeed when the top drawer translates at least ``displacement`` metres."""
    world = get_world(env)
    position, _ = world.get_pose(object, env_id=env_id)
    key = f"top_drawer_open:{object}:{displacement}"

    def reset(env_ids):
        state["initial_position"][env_ids] = 0
        state["initialized"][env_ids] = False

    state = world.get_or_init_predicate_state(key, lambda: {
        "initial_position": position.new_zeros((env.num_envs, 3)),
        "initialized": torch.zeros(env.num_envs, dtype=torch.bool, device=position.device),
        "__reset__": reset,
    })

    if env_id is None:
        uninitialized = ~state["initialized"]
        if torch.any(uninitialized):
            state["initial_position"][uninitialized] = position[uninitialized]
            state["initialized"][uninitialized] = True
        return torch.linalg.vector_norm(position - state["initial_position"], dim=1) >= displacement

    if not bool(state["initialized"][env_id]):
        state["initial_position"][env_id] = position
        state["initialized"][env_id] = True
        return False
    return bool(torch.linalg.vector_norm(position - state["initial_position"][env_id]) >= displacement)


@configclass
class OpenDrawerTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=top_drawer_open,
        params={"object": "top_drawer", "displacement": 0.10},
    )


OpenDrawerScene = import_scene_from_prim_paths(SCENE_PATH, OBJECT_PRIM_PATHS)


@dataclass
class OpenDrawerTask(Task):
    """Use Lift2 to pull open the uppermost drawer of the red cabinet."""

    object_prim_paths = OBJECT_PRIM_PATHS
    contact_object_list = ["top_drawer"]
    scene = OpenDrawerScene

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
    terminations = OpenDrawerTerminations
    instruction = {
        "default": "Pull open the top drawer of the red filing cabinet.",
        "vague": "Open the top drawer.",
        "specific": "Use the Lift2 robot to grasp the handle and pull out the uppermost drawer of the red drawer filing cabinet.",
    }
    episode_length_s: int = 180
    attributes = ["drawer_opening", "manipulation", "dual_arm", "mobile_base"]
    subtasks = []
