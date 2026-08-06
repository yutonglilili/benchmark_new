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
    "apple_to_plate": PnPOffsets(
        name="apple_to_plate",
        pre_grasp=(0.0, 0.0, 0.12),
        grasp=(0.0, 0.0, -0.02),
        post_grasp=(0.0, 0.0, 0.14),
        pre_place=(0.02, 0.0, 0.14),
        place=(0.02, 0.0, 0.04),
        post_place=(0.02, 0.0, 0.14),
    ),
    "banana_to_plate": PnPOffsets(
        name="banana_to_plate",
        pre_grasp=(0.02, 0.0, 0.12),
        grasp=(0.02, 0.0, -0.02),
        post_grasp=(0.02, 0.0, 0.14),
        pre_place=(0.02, 0.0, 0.14),
        place=(-0.02, 0.0, 0.04),
        post_place=(0.02, 0.0, 0.14),
    ),
}


@configclass
class Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)


@dataclass
class Task(Task):
    object_prim_paths = {
        "apple_01": "/root/kitchen/apple_01",
        "banana": "/root/kitchen/banana",
        "plate_large": "/root/living_room/plate_large",
        "model_largecabinet": "/root/kitchen/model_largecabinet",
        "model_tea_table_005": "/root/living_room/model_tea_table_005",
    }

    contact_object_list = []
    scene = import_scene(os.path.join(SCENE_DIR, "goat_2.usda"), contact_object_list)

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
        navigate_to_object("apple_01", purpose="pick", arm="left"),
        grasp(
            object="apple_01",
            arm="left",
            pnp_offsets=PNP_OFFSET_GROUPS["apple_to_plate"],
            grasp_hint="top",
        ),
        navigate_to_object("banana", purpose="pick", arm="right"),
        grasp(
            object="banana",
            arm="right",
            pnp_offsets=PNP_OFFSET_GROUPS["banana_to_plate"],
            grasp_hint="top",
        ),
        navigate_to_object("plate_large", purpose="place", arm="left"),
        place(
            object="apple_01",
            target="plate_large",
            arm="left",
            pnp_offsets=PNP_OFFSET_GROUPS["apple_to_plate"],
            place_hint="inside_or_on",
        ),
        place(
            object="banana",
            target="plate_large",
            arm="right",
            pnp_offsets=PNP_OFFSET_GROUPS["banana_to_plate"],
            place_hint="inside_or_on",
        ),
        go_home(),
    ]

    terminations = Terminations
    instruction = {
        "default": "Pick up the kitchen apple and banana and place them in the large plate in the living room.",
        "vague": "Put the fruit in the living room plate.",
        "specific": "Use the Lift2 robot to navigate to apple_01 and banana in the kitchen, pick them up, then navigate to plate_large in the living room and place both fruit inside it.",
    }
    episode_length_s: int = 240
    attributes = ["pick_place", "semantics", "dual_arm", "mobile_base", "navigation"]
    subtasks = []