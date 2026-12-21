"""Take the laundry detergent out of the turquoise cabinet in the bedroom, close both doors, and set the detergent beside the kitchen sink. Then put the nearby brush in the sink, followed by the toy dinosaur from the living room coffee table."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_61_detergent_brush_toy"
MOVABLE = {
    "detergent": "/root/second_room/model_detergent011/E_Component41_2",
    "dinosaur": "/root/living_room/model_toy1/E_Component7_1",
    "brush": "/root/kitchen/broom/body",
    "right": "/root/second_room/model_GREAKER_cabinet_with_drawers_white_84X101cm/E_door1_13",
    "left": "/root/second_room/model_GREAKER_cabinet_with_drawers_white_84X101cm/E_door2_15",
}
TARGETS = {
    "cabinet": "/root/second_room/model_GREAKER_cabinet_with_drawers_white_84X101cm/E_GREAKER_cabinet_with_drawers_white_84X101cm_7",
    "sink": "/root/kitchen/model_largecabinet/E_body_146/E_parts014_163",
}
JOINTS = {
    "right": [
        "cabinet",
        "/root/second_room/model_GREAKER_cabinet_with_drawers_white_84X101cm/E_door1_13/RevoluteJoint_right",
        "lower",
    ],
    "left": [
        "cabinet",
        "/root/second_room/model_GREAKER_cabinet_with_drawers_white_84X101cm/E_door2_15/RevoluteJoint_left",
        "upper",
    ],
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask61(Task):
    instruction = {
        "default": "Take the laundry detergent out of the turquoise cabinet in the bedroom, close both doors, and set the detergent beside the kitchen sink. Then put the nearby brush in the sink, followed by the toy dinosaur from the living room coffee table."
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
