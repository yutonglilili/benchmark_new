"""Open the top drawer of the red filing cabinet in scene 1."""

import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.constants import LYT_SCENE_DIR
from robolab.core.task.robot_profile import ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE, RobotProfileCfg
from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common


SCENE_PATH = os.environ.get(common.SCENE_OVERRIDE_ENV) or os.path.join(LYT_SCENE_DIR, "scene_1_open_drawer.usda")
# The asset is "drawer filing cabinet005"; the uppermost drawer is the first
# drawer in its authored element map.
TOP_DRAWER_PRIM_PATH = "/root/living_room/model_chest_of_drawers_5/E_drawer_1_1"
OBJECT_PRIM_PATHS = {"top_drawer": TOP_DRAWER_PRIM_PATH}


@configclass
class OpenDrawerTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=common.opened_joint,
        params={"object": "top_drawer", "min_opening": 0.10},
    )


OpenDrawerScene, OPENING_REFS = common.articulation_scene(SCENE_PATH, OBJECT_PRIM_PATHS, closed_side="upper", passive_articulation=True)


@dataclass
class OpenDrawerTask(Task):
    """Use Lift2 to pull open the uppermost drawer of the red cabinet."""

    events = common.PassiveArticulationEvents
    joint_opening_references = OPENING_REFS
    object_prim_paths = OBJECT_PRIM_PATHS
    contact_object_list = ["top_drawer"]
    scene = OpenDrawerScene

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
    terminations = OpenDrawerTerminations
    instruction = {
        "default": "Pull open the top drawer of the red filing cabinet.",
        "vague": "Open the top drawer.",
        "specific": "Use the Lift2 robot to grasp the handle and pull out the uppermost drawer of the red drawer filing cabinet.",
    }
    episode_length_s: int = 180
    attributes = ["drawer_opening", "manipulation", "dual_arm", "mobile_base"]
    subtasks = []
