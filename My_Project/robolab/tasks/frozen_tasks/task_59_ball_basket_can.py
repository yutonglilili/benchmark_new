"""Take the toy ball out of the open top drawer of the bedside table and close the drawer. Then put the ball in the orange bin next to the living room TV stand. Put both drink cans from the living room in the kitchen trash can."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_59_ball_basket_can"
MOVABLE = {
    "ball": "/root/second_bedroom/model_ball_025_69323/E_Scan_2",
    "can1": "/root/living_room/model_drink066/E_Component140_1",
    "can2": "/root/living_room/model_drink071/E_Component149_1",
    "drawer": "/root/second_bedroom/model_bedsidetable/Upperdrawer_3",
}
TARGETS = {
    "basket": "/root/living_room/model_pinkstoragebox",
    "trash": "/root/kitchen/model_B07YPV6SNV_69324",
    "console": "/root/living_room/model_tvcabinet",
    "cabinet": "/root/second_bedroom/model_bedsidetable/E_body_20",
}
JOINTS = {
    "drawer": [
        "cabinet",
        "/root/second_bedroom/model_bedsidetable/Upperdrawer_3/PrismaticJoint_bedsidetable_up",
        "lower",
    ]
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask59(Task):
    instruction = {
        "default": "Take the toy ball out of the open top drawer of the bedside table and close the drawer. Then put the ball in the orange bin next to the living room TV stand. Put both drink cans from the living room in the kitchen trash can."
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
