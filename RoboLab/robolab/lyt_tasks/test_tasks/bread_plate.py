import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
import isaaclab.sim as sim_utils
import torch
from isaaclab.assets import AssetBaseCfg, RigidObjectCfg
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.task.conditionals import object_grabbed, object_in_container, pick_and_place
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.task import Task

SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes")


def bread_on_plate_success(
    env,
    object: str,
    container: str,
    tolerance: float = 0.05,
    env_id: int | None = None,
):
    """Success when the bread is on/in the plate, touching the plate, and released."""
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


@configclass
class BreadPlateScene:
    scene = AssetBaseCfg(
        prim_path="{ENV_REGEX_NS}/scene",
        spawn=sim_utils.UsdFileCfg(
            usd_path=os.path.join(SCENE_DIR, "scene_1_task_1.usda"),
            activate_contact_sensors=True,
        ),
    )
    model_bread_001_69323 = RigidObjectCfg(
        prim_path="{ENV_REGEX_NS}/scene/kitchen/model_bread_001_69323/E_mianbao_2",
        spawn=None,
        init_state=RigidObjectCfg.InitialStateCfg(
            pos=(3.623041270232137, 4.661784631294657, 0.895791121401259),
            rot=(0.70710677, 0.0, -0.70710677, 0.0),
        ),
    )
    model_plate = RigidObjectCfg(
        prim_path="{ENV_REGEX_NS}/scene/kitchen/model_plate/E_body_92",
        spawn=None,
        init_state=RigidObjectCfg.InitialStateCfg(
            pos=(3.153539701351476, 4.687600399538548, 0.8618891244936323),
            rot=(1.0, 0.0, 0.0, 0.0),
        ),
    )


@configclass
class BreadPlateTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=bread_on_plate_success,
        params={
            "object": "model_bread_001_69323",
            "container": "model_plate",
            "tolerance": 0.05,
        },
    )


@dataclass
class BreadPlateTask(Task):
    object_prim_paths = {
        "model_bread_001_69323": "/root/kitchen/model_bread_001_69323/E_mianbao_2",
        "model_plate": "/root/kitchen/model_plate/E_body_92",
    }

    contact_object_list = ["model_bread_001_69323", "model_plate"]
    scene = BreadPlateScene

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

    skill_plan = []

    terminations = BreadPlateTerminations
    instruction = {
        "default": "Pick up the bread and place it on the plate.",
        "vague": "Put the bread on the plate.",
        "specific": "Use the Lift2 robot to grasp the bread on the kitchen counter and place it onto the nearby plate.",
    }
    episode_length_s: int = 120
    attributes = ["pick_place", "semantics", "dual_arm", "mobile_base"]
    subtasks = [
        pick_and_place(
            object=["model_bread_001_69323"],
            container="model_plate",
            logical="all",
            score=1.0,
            gripper_name="left_gripper",
        )
    ]
