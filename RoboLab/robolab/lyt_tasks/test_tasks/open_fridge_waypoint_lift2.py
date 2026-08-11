import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.skills import waypoint_skill
from robolab.core.task.task import Task


REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SCENE_PATH = os.path.join(REPO_DIR, "assets", "lyt_scenes", "scene_1_task_1.usda")
SKILL_PATH = os.path.join(
    REPO_DIR,
    "assets",
    "skill_library",
    "waypoint",
    "open_fridge_capture_v5_fixed_exact.json",
)


@configclass
class Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)


@dataclass
class OpenFridgeWaypointTask(Task):
    object_prim_paths = {
        "fridge": "/root/kitchen/model_fridge_1",
    }
    contact_object_list = []
    scene = import_scene(SCENE_PATH, contact_object_list)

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

    skill_plan = [waypoint_skill(SKILL_PATH, navigate=True)]
    terminations = Terminations
    instruction = {"default": "Open the refrigerator door."}
    episode_length_s = 240
    attributes = ["waypoint_skill", "articulation", "mobile_base"]
    subtasks = []
