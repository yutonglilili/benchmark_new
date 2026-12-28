"""Move both cans from the dining table to the second shelf of the nearby cabinet."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_44_2can_cabinet"
MOVABLE = {
    "sardines": "/root/kitchen/model_Can_Toy_B0C1KFXZ6C_Sardines_69323/E_Can_Toy_B0C1KFXZ6C_Sardines001_2",
    "catfood": "/root/kitchen/model_Can_Toy_B09312SFGB_CatFood_69323/E_Can_Toy_B09312SFGB_CatFoodM002_2",
    "right": "/root/kitchen/model_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_1_/E_door1_3",
    "left": "/root/kitchen/model_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_1_/E_door2_50",
}
TARGETS = {
    "shelf": "/root/kitchen/model_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_1_/E_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_28/E_shelf_10",
    "cabinet": "/root/kitchen/model_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_1_/E_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_28",
    "table": "/root/kitchen/model_board",
}
JOINTS = {
    "right": [
        "cabinet",
        "/root/kitchen/model_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_1_/E_door1_3/RevoluteJoint",
        "lower",
    ],
    "left": [
        "cabinet",
        "/root/kitchen/model_HAVSTA_Cabinet_with_plinth_white_81x47x89cm_1_/E_door2_50/RevoluteJoint",
        "upper",
    ],
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask44(Task):
    instruction = {
        "default": "Move both cans from the dining table to the second shelf of the nearby cabinet."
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
