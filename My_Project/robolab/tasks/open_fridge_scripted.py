import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.skills import waypoint_skill
from robolab.core.task.task import Task
from robolab.constants import LYT_SCENE_DIR, WAYPOINT_DIR
from robolab.tasks.single_skill_tasks import common


SCENE_PATH = os.environ.get(common.SCENE_OVERRIDE_ENV) or os.path.join(LYT_SCENE_DIR, "scene_1_task_1.usda")
SKILL_PATH = os.path.join(WAYPOINT_DIR, "open_fridge_capture_1.json")
TARGETS = {"fridge": "/root/kitchen/model_fridge_1"}
MOVABLE = {"fridge_door": "/root/kitchen/model_fridge_1/E_door_1"}
Scene, OPENING_REFS = common.articulation_scene(SCENE_PATH, MOVABLE, closed_side="lower", targets=TARGETS, passive_articulation=True)


@configclass
class Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(func=common.opened_joint, params={"object": "fridge_door", "min_opening": common.REVOLUTE_OPEN_DEG})


@dataclass
class OpenFridgeScriptedTask(Task):
    events = common.PassiveArticulationEvents
    joint_opening_references = OPENING_REFS
    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = []
    scene = Scene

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
