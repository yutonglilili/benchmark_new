import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.conditionals import object_groups_in_containers, pick_and_place
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.skills import (
    PnPOffsets,
    base_backward,
    base_forward,
    base_left,
    base_right,
    base_turn_left,
    base_turn_right,
    go_home,
    grasp,
    place,
)
from robolab.core.task.task import Task

SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes")

PNP_OFFSET_GROUPS = {
    "orange_to_plate": PnPOffsets(
        name="orange_to_plate",
        pre_grasp=(-0.01, 0.0, 0.10),
        grasp=(-0.01, 0.0, 0.02),
        post_grasp=(0.0, 0.0, 0.10),
        pre_place=(0.0, 0.0, 0.10),
        place=(0.0, 0.0, 0.04),
        post_place=(0.0, 0.0, 0.10),
    ),
}


@configclass
class KitchenOrangePlateLift2Terminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    
    success = DoneTerm(
        func=object_groups_in_containers,
        params={
            "groups": [
                {
                    "object": ["banana"],
                    "container": "bowl1",
                    "require_contact_with": True,
                    "require_gripper_detached": True,
                    "tolerance": 0.05,
                    "gripper_name": "left_gripper",
                },
                {
                    "object": ["red_onion"],
                    "container": "bowl2",
                    "require_contact_with": True,
                    "require_gripper_detached": True,
                    "tolerance": 0.05,
                    "gripper_name": "right_gripper",
                },
            ]
        },
    )
    


@dataclass
class KitchenOrangePlateLift2Task(Task):
    contact_object_list = ["banana", "red_onion", "bowl1", "bowl2", "model_cupboard"]
    scene = import_scene(os.path.join(SCENE_DIR, "kitchen_pnp_lift2.usda"), contact_object_list)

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

    skill_plan = [
        base_turn_left(1.57),
        base_forward(2.0),
        grasp(
            object="banana",
            arm="left",
            pnp_offsets=PNP_OFFSET_GROUPS["orange_to_plate"],
            grasp_hint="top",
        ),
        grasp(
            object="red_onion",
            arm="right",
            pnp_offsets=PNP_OFFSET_GROUPS["orange_to_plate"],
            grasp_hint="top",
        ),
        base_turn_right(3.14),
        base_forward(1.5),
        base_turn_left(1.57),
        base_right(0.5),
        place(
            object="banana",
            target="bowl1",
            arm="left",
            pnp_offsets=PNP_OFFSET_GROUPS["orange_to_plate"],
            place_hint="inside_or_on",
        ),
        place(
            object="red_onion",
            target="bowl2",
            arm="right",
            pnp_offsets=PNP_OFFSET_GROUPS["orange_to_plate"],
            place_hint="inside_or_on",
        ),
        go_home(),
    ]

    terminations = KitchenOrangePlateLift2Terminations
    instruction = {
        "default": "Pick up the orange with the Lift2 robot and place it in the plate",
        "vague": "Put the fruit in the plate",
        "specific": "Use the right arm of the Lift2 robot to grasp the orange and place it inside the plate on the table",
    }
    episode_length_s: int = 60
    attributes = ["pick_place", "semantics", "dual_arm"]
    subtasks = []
    
    subtasks = [
        pick_and_place(
            object=["banana"],
            container="bowl1",
            score=0.5,
            gripper_name="left_gripper",
        ),
        pick_and_place(
            object=["red_onion"],
            container="bowl2",
            score=0.5,
            gripper_name="right_gripper",
        ),
    ]
    
