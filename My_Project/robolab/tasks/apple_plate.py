import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
import torch
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes import import_scene_from_prim_paths
from robolab.core.task.conditionals import object_grabbed, object_in_container, pick_and_place
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.task import Task
from robolab.constants import LYT_SCENE_DIR


# Scene paths are resolved relative to ``robolab.constants.SCENE_DIR``
# (``assets/lyt_scenes``).  The optimized task scenes live one directory
# above that location, so avoid including the repository-level ``assets/``
# prefix here (otherwise it would be joined as ``assets/lyt_scenes/assets/...``).
SCENE_PATH = "../optimized_tasks/scene_1_apple_plate/scene.usda"
OBJECT_PRIM_PATHS = {
    "model_apple_01": "/root/kitchen/model_apple_003_69323/E_apple_001_apple_001_2",
    "model_plate": "/root/kitchen/model_plate/E_body_92",
}


def apple_on_plate_success(
    env,
    object: str,
    container: str,
    tolerance: float = 0.05,
    env_id: int | None = None,
):
    """Success when the apple is on/in the plate, touching the plate, and released."""
    placed = object_in_container(
        env,
        object=object,
        container=container,
        tolerance=tolerance,
        require_contact_with=True,
        require_gripper_detached=False,
        env_id=env_id,
    )
    left_detached = torch.logical_not(object_grabbed(env, object=object, gripper_name="left_gripper", env_id=env_id))
    right_detached = torch.logical_not(object_grabbed(env, object=object, gripper_name="right_gripper", env_id=env_id))
    return torch.logical_and(placed, torch.logical_and(left_detached, right_detached))


ApplePlateScene = import_scene_from_prim_paths(SCENE_PATH, OBJECT_PRIM_PATHS)


@configclass
class ApplePlateTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=apple_on_plate_success,
        params={
            "object": "model_apple_01",
            "container": "model_plate",
            "tolerance": 0.05,
        },
    )


@dataclass
class ApplePlateTask(Task):
    object_prim_paths = OBJECT_PRIM_PATHS

    # Expose the complete Lift2 tool surface so the agent can search, navigate,
    # adjust the platform, and manipulate throughout the evaluation episode.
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
        "lift2.get_room_context@1",
        "lift2.get_room_navigation_route@1",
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

    contact_object_list = ["model_apple_01", "model_plate"]
    scene = ApplePlateScene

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

    terminations = ApplePlateTerminations
    instruction = {
        "default": "Pick up the apple and place it on the plate.",
        "vague": "Put the apple on the plate.",
        "specific": "Use the Lift2 robot to grasp the apple on the kitchen counter and place it onto the nearby plate.",
    }
    episode_length_s: int = 240
    attributes = ["pick_place", "semantics", "dual_arm", "mobile_base"]
    subtasks = [
        pick_and_place(
            object=["model_apple_01"],
            container="model_plate",
            logical="all",
            score=1.0,
            gripper_name="left_gripper",
        )
    ]
