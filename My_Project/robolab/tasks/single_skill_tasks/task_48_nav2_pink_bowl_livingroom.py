"""Task 48 — drive the base to the pink bowl in the living room.

Scene: assets/optimized_sinle_skill_tasks_small/Task_48_nav2_pink_bowl_livingroom
Start state: the robot base spawns about 6.9 m away from the bowl.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_48_nav2_pink_bowl_livingroom")

MOVABLE = {}
TARGETS = {
    "target": "/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/E_Bowl_B07YZ5XG5T_Pink_1_TU001_2"
}

Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS, contact_sensors=False)


def success(env, target="target", env_id=None):
    """Robot base close enough to the pink bowl boundary in XY."""
    return common.navigated_to(env, target=target, env_id=env_id)


@dataclass
class Task48Nav2PinkBowlLivingroom(Task):
    """Navigate the mobile base to the pink bowl in the living room."""

    object_prim_paths = MOVABLE | TARGETS
    scene = Scene
    agent_tools = (
        "lift2.get_env_observation@1", "lift2.segment_sam3_text_prompt@1",
        "lift2.segment_sam3_point_prompt@1", "lift2.point_prompt_molmo@1",
        "lift2.get_sam3_mask@1", "lift2.get_object_pose@1",
        "lift2.sample_grasp_pose@1", "lift2.get_current_joint_positions@1",
        "lift2.get_current_eef_pose@1", "lift2.get_robot_relative_eef_pose@1",
        "lift2.get_robot_position@1", "lift2.get_room_context@1",
        "lift2.get_room_navigation_route@1", "lift2.find_object_base_rotate@1",
        "lift2.get_navigation_pose@1", "lift2.measure_surface_clearance@1", "lift2.navigate_relative@1", "lift2.navigate_to_pose@1",
        "lift2.solve_ik@1", "lift2.move_to_joint_positions@1",
        "lift2.goto_home_joint_position@1", "lift2.move_hand@1",
        "lift2.grasp_object@1", "lift2.lift_arm@1",
        "lift2.open_gripper@1", "lift2.close_gripper@1",
        "lift2.check_object_in_hand@1", "lift2.save_current_observation@1",
        "lift2.write_video@1", "lift2.move_lift@1",
    )
    robot_profile = common.LIFT2_ROBOT_PROFILE
    skill_plan = []
    terminations = common.make_terminations(success, {"target": "target"})
    instruction = {
        "default": "Navigate to the pink bowl in the living room.",
        "vague": "Go to the pink bowl.",
        "specific": "Use the Lift2 mobile base to drive across the room to the pink bowl lying in the living room.",
    }
    episode_length_s: int = common.NAVIGATION_SECONDS
    attributes = common.ATTRIBUTES_NAVIGATION
    subtasks = []
