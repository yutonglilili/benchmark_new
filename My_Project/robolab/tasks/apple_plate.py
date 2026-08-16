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


SCENE_PATH = os.path.join(LYT_SCENE_DIR, "scene_1_task_2.usda")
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

    # This tabletop task is already in manipulation range. Keep navigation and
    # platform-height control available in the bridge but hidden from the agent.
    capx_apis = (
        "Lift2PerceptionApi",
        "Lift2ManipulationApi",
        "Lift2DebugApi",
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
    episode_length_s: int = 120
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
