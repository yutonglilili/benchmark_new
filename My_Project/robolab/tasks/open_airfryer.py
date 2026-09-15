"""Task for pulling open the air-fryer basket/door in scene 1."""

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


# Use the benchmark-optimized override for evaluation.  The original scene is
# retained as the source asset under assets/lyt_scenes/.
SCENE_PATH = os.path.join(LYT_SCENE_DIR, "../optimized_tasks/scene_1_opne_airfryer/scene.usda")
AIRFRYER_BASKET_PRIM_PATH = "/root/kitchen/model_airfryer001/E_basket_4"
OBJECT_PRIM_PATHS = {"airfryer_basket": AIRFRYER_BASKET_PRIM_PATH}


def airfryer_open(
    env,
    object: str = "airfryer_basket",
    displacement: float = 0.08,
    env_id: int | None = None,
):
    """Succeed when the air-fryer basket has translated away from reset pose."""
    world = get_world(env)
    position, _ = world.get_pose(object, env_id=env_id)
    key = f"airfryer_open:{object}:{displacement}"

    def reset(env_ids):
        state["initial_position"][env_ids] = 0
        state["initialized"][env_ids] = False

    state = world.get_or_init_predicate_state(key, lambda: {
        "initial_position": position.new_zeros((env.num_envs, 3)),
        "initialized": torch.zeros(env.num_envs, dtype=torch.bool, device=position.device),
        "__reset__": reset,
    })

    if env_id is None:
        fresh = ~state["initialized"]
        if torch.any(fresh):
            state["initial_position"][fresh] = position[fresh]
            state["initialized"][fresh] = True
        return torch.linalg.vector_norm(position - state["initial_position"], dim=1) >= displacement

    if not bool(state["initialized"][env_id]):
        state["initial_position"][env_id] = position
        state["initialized"][env_id] = True
        return False
    return bool(torch.linalg.vector_norm(position - state["initial_position"][env_id]) >= displacement)


@configclass
class OpenAirfryerTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=airfryer_open,
        params={"object": "airfryer_basket", "displacement": 0.08},
    )


OpenAirfryerScene = import_scene_from_prim_paths(SCENE_PATH, OBJECT_PRIM_PATHS)


@dataclass
class OpenAirfryerTask(Task):
    """Use Lift2 to pull the air-fryer basket open."""

    object_prim_paths = OBJECT_PRIM_PATHS
    contact_object_list = ["airfryer_basket"]
    scene = OpenAirfryerScene

    agent_tools = (
        "lift2.get_env_observation@1", "lift2.segment_sam3_text_prompt@1",
        "lift2.segment_sam3_point_prompt@1", "lift2.point_prompt_molmo@1",
        "lift2.get_sam3_mask@1", "lift2.get_object_pose@1", "lift2.sample_grasp_pose@1",
        "lift2.get_current_joint_positions@1", "lift2.get_current_eef_pose@1",
        "lift2.get_robot_relative_eef_pose@1", "lift2.get_robot_position@1",
        "lift2.find_object_base_rotate@1", "lift2.get_navigation_pose@1",
        "lift2.measure_surface_clearance@1",
        "lift2.navigate_relative@1",
        "lift2.navigate_to_pose@1", "lift2.solve_ik@1", "lift2.move_to_joint_positions@1",
        "lift2.goto_home_joint_position@1", "lift2.move_hand@1", "lift2.grasp_object@1",
        "lift2.lift_arm@1", "lift2.open_gripper@1", "lift2.close_gripper@1",
        "lift2.check_object_in_hand@1", "lift2.save_current_observation@1",
        "lift2.write_video@1", "lift2.move_lift@1",
    )

    robot_profile = RobotProfileCfg(
        route=ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, name="lift2", mount_name="lift2_mount_bbox",
        default_arm="left", active_arms=("left", "right"), active_base=True,
        base_command_mode="xyyaw", action_mode="absolute_ik", camera_mode="fixed",
        initial_joint_positions={"joint4": 0.45},
    )

    skill_plan = []
    terminations = OpenAirfryerTerminations
    instruction = {
        "default": "Open the air fryer.",
        "vague": "Pull it open.",
        "specific": "Use the Lift2 robot to grasp the air-fryer basket handle and pull the basket completely open.",
    }
    episode_length_s: int = 180
    attributes = ["airfryer_opening", "manipulation", "dual_arm", "mobile_base"]
    subtasks = []
