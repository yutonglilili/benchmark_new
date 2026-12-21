"""Put the apple from the living room coffee table in the refrigerator. Then take the can of cola out of the upper compartment, close both refrigerator doors, and put the cola on the bedroom desk."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_57_apple_fridge_coke"
MOVABLE = {
    "apple": "/root/living_room/model_apple_051_69323/E_apple_006_2",
    "soda": "/root/kitchen/model_drink062/E_Component57_1",
    "upper": "/root/kitchen/model_fridge_1/E_door_1",
    "lower": "/root/kitchen/model_fridge_1/E_door2_9",
}
TARGETS = {
    "fridge": "/root/kitchen/model_fridge_1/E_body_12",
    "desk": "/root/second_bedroom/model_RIDSPO_Desk_oak_140X70cm",
}
JOINTS = {
    "upper": ["fridge", "/root/kitchen/model_fridge_1/E_door_1/RevoluteJoint_fridge_1_up", "lower"],
    "lower": ["fridge", "/root/kitchen/model_fridge_1/E_door2_9/RevoluteJoint_fridge_1_down", "lower"],
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask57(Task):
    instruction = {
        "default": "Put the apple from the living room coffee table in the refrigerator. Then take the can of cola out of the upper compartment, close both refrigerator doors, and put the cola on the bedroom desk."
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
