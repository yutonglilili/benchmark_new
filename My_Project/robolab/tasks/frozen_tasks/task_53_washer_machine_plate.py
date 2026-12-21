"""Take the plate from the lower rack of the kitchen dishwasher. Slide the rack back in and close the dishwasher door. Put the plate on the dining table."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_53_washer_machine_plate"
MOVABLE = {
    "plate": "/root/kitchen/model_plate/E_body_92",
    "door": "/root/kitchen/model_dishwasher_1/E_door_4",
    "rack": "/root/kitchen/model_dishwasher_1/E_shelf_1_8",
}
TARGETS = {"dishwasher": "/root/kitchen/model_dishwasher_1/E_body_1", "table": "/root/kitchen/model_board"}
JOINTS = {
    "door": [
        "dishwasher",
        "/root/kitchen/model_dishwasher_1/E_door_4/RevoluteJoint_dishwasher_1_middle",
        "lower",
    ],
    "rack": [
        "dishwasher",
        "/root/kitchen/model_dishwasher_1/E_shelf_1_8/PrismaticJoint_dishwasher_1_down",
        "upper",
    ],
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask53(Task):
    instruction = {
        "default": "Take the plate from the lower rack of the kitchen dishwasher. Slide the rack back in and close the dishwasher door. Put the plate on the dining table."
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
