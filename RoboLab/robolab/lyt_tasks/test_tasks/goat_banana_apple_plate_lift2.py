import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.task import Task

SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes")


@configclass
class GoatBananaApplePlateLift2Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)


@dataclass
class GoatBananaApplePlateLift2Task(Task):
    # goat_1.usda contains the fruit under /scene/kitchen/*, which RoboLab's
    # contact-object scraper does not expose as top-level scene.<name> assets.
    # Keep this teleop collection task contact-free so the full scene loads.
    contact_object_list = []
    scene = import_scene(os.path.join(SCENE_DIR, "goat_1.usda"), contact_object_list)

    robot_profile = RobotProfileCfg(
        route=ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE,
        name="lift2",
        mount_name="lift2_mount_bbox",
        default_arm="left",
        active_arms=("left", "right"),
        active_base=True,
        base_command_mode="xyyaw",
        action_mode="relative_ik",
        camera_mode="fixed",
        initial_joint_positions={"joint4": 0.4},
    )

    skill_plan = []

    terminations = GoatBananaApplePlateLift2Terminations
    instruction = {
        "default": "Pick up the banana and apple from the kitchen and place them in the plate on the living room coffee table.",
        "vague": "Put the fruit in the plate on the coffee table.",
        "specific": "Use the Lift2 robot to move the kitchen banana and apple into the large plate on the living room tea table.",
    }
    episode_length_s: int = 180
    attributes = ["pick_place", "semantics", "dual_arm", "mobile_base", "teleop_collection"]
    subtasks = []
