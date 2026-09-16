"""Task 41 — drive the base to the microwave.

Scene: assets/optimized_sinle_skill_tasks_small/Task_41_nav2_microwave
Start state: the robot base spawns about 4.3 m away from the microwave.
Success: the XY distance from ``base_link`` to the point where the robot-to
target line crosses the microwave boundary is below 0.6 m.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_41_nav2_microwave")

MOVABLE = {}
TARGETS = {"target": "/root/kitchen/model_microwave_3"}

# Navigation scenes keep no rigid body at all, and no contact is required.
Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS, contact_sensors=False)


def success(env, target="target", env_id=None):
    """Robot base close enough to the microwave boundary in XY."""
    return common.navigated_to(env, target=target, env_id=env_id)


@dataclass
class Task41Nav2Microwave(Task):
    """Navigate the mobile base to the microwave."""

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
        "default": "Navigate to the microwave.",
        "vague": "Go to the microwave.",
        "specific": "Use the Lift2 mobile base to drive to the microwave and stop next to it.",
    }
    episode_length_s: int = common.NAVIGATION_SECONDS
    attributes = common.ATTRIBUTES_NAVIGATION
    subtasks = []
