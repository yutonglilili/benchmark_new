"""Put the bowl from the living room coffee table and the cup from the bedroom desk in either or both drawers of the dishwasher next to the refrigerator. Close both drawers."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_54_cup_boal_wash_machine"
MOVABLE = {
    "bowl": "/root/living_room/model_bowl/E_Arc001_10",
    "cup": "/root/second_bedroom/model_Cup_B0CNJP2KZF_PurpleOrange_69323/E_Cup_B0CNJP2KZF_PurpleOrangeM002_2",
    "upper": "/root/kitchen/model_l_dishwasher_3/E_drawer_1_4",
    "lower": "/root/kitchen/model_l_dishwasher_3/E_drawer_1",
}
TARGETS = {
    "dishwasher": "/root/kitchen/model_l_dishwasher_3/E_body_7",
    "table": "/root/living_room/model_tea_table_003",
    "fridge": "/root/kitchen/model_fridge_1",
}
JOINTS = {
    "upper": [
        "dishwasher",
        "/root/kitchen/model_l_dishwasher_3/E_drawer_1_4/PrismaticJoint_l_dishwasher_3_up",
        "upper",
    ],
    "lower": [
        "dishwasher",
        "/root/kitchen/model_l_dishwasher_3/E_drawer_1/PrismaticJoint_l_dishwasher_3_down",
        "upper",
    ],
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask54(Task):
    instruction = {
        "default": "Put the bowl from the living room coffee table and the cup from the bedroom desk in either or both drawers of the dishwasher next to the refrigerator. Close both drawers."
    }
    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = list(MOVABLE)
    joint_opening_references = BINDING.joints
    scene = BINDING.scene
    robot_profile = common.LIFT2_ROBOT_PROFILE
    agent_tools = (
        "lift2.get_env_observation@1",
        "lift2.segment_sam3_text_prompt@1",
        "lift2.segment_sam3_point_prompt@1",
        "lift2.point_prompt_molmo@1",
        "lift2.get_sam3_mask@1",
        "lift2.get_object_pose@1",
        "lift2.sample_grasp_pose@1",
        "lift2.get_current_joint_positions@1",
        "lift2.check_navigation_reachability@1",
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
        "lift2.save_current_observation@1",
        "lift2.write_video@1",
        "lift2.move_lift@1",
    )
    skill_plan = []
    subtask_event_tracking = False
    terminations = BINDING.terminations
    subtasks = BINDING.subtasks
    episode_length_s: int = 900
    attributes = ["frozen", "mobile_base", "dual_arm"]
