"""Take the bowl out of the middle drawer of the three-drawer cabinet by the dining table, close the drawer, and set the bowl on the living room coffee table. Then put the banana from the kitchen in the bowl."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_63_bowl_drawer_banana"
MOVABLE = {
    "bowl": "/root/kitchen/model_bowl/E_Arc001_10",
    "banana": "/root/kitchen/model_banana_035_69323/E_banana_2",
    "drawer": "/root/kitchen/model_HAUGA_chest_of_3_drawers__beige_70x46x84cm/E_drawer2_44",
}
TARGETS = {
    "cabinet": "/root/kitchen/model_HAUGA_chest_of_3_drawers__beige_70x46x84cm/E_HAUGA_chest_of_3_drawers_beige_70x46x84cm_6",
    "table": "/root/living_room/model_tea_table_003",
}
JOINTS = {
    "drawer": [
        "cabinet",
        "/root/kitchen/model_HAUGA_chest_of_3_drawers__beige_70x46x84cm/E_drawer2_44/PrismaticJoint_middle",
        "upper",
    ]
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask63(Task):
    instruction = {
        "default": "Take the bowl out of the middle drawer of the three-drawer cabinet by the dining table, close the drawer, and set the bowl on the living room coffee table. Then put the banana from the kitchen in the bowl."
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
