import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.skills import PnPOffsets, go_home, grasp, navigate_to_object, place
from robolab.core.task.task import Task

SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes")

PNP_OFFSET_GROUPS = {
    
}


@configclass
class Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)


@dataclass
class Task(Task):
    object_prim_paths = {
    }

    contact_object_list = []
    scene = import_scene(os.path.join(SCENE_DIR, "scene_1_task_1.usda"), contact_object_list)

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
        initial_joint_positions={"joint4": 0.4},
    )

    skill_plan = [
        
    ]

    terminations = Terminations
    instruction = {
        "default": "Make breakfast",
    }
    episode_length_s: int = 240
    attributes = ["pick_place", "semantics", "dual_arm", "mobile_base"]
    subtasks = []