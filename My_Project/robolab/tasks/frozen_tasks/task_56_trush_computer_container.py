"""Put the drink can from the bedside table in the kitchen trash can, close the laptop on the bedroom desk, and put the remote control from that desk in the gray bin on the living room coffee table."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_56_trush_computer_container"
MOVABLE = {
    "can": "/root/second_room/model_drink062/E_Component57_1",
    "remote": "/root/second_room/model_remote_control_033_69323/E_Scan_2",
    "screen": "/root/second_room/model_computer_21/E_display_10",
}
TARGETS = {
    "laptop": "/root/second_room/model_computer_21/E_body_1",
    "trash": "/root/kitchen/model_B07YPV6SNV_69323",
    "box": "/root/living_room/model_pinkstoragebox_01",
    "table": "/root/living_room/model_tea_table_005",
}
JOINTS = {
    "screen": [
        "laptop",
        "/root/second_room/model_computer_21/E_display_10/RevoluteJoint_computer_21_up",
        "upper",
    ]
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask56(Task):
    instruction = {
        "default": "Put the drink can from the bedside table in the kitchen trash can, close the laptop on the bedroom desk, and put the remote control from that desk in the gray bin on the living room coffee table."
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
