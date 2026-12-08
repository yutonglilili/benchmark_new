"""Task 11 — pull open the drawer of the white bedside table.

Scene: assets/optimized_single_skill_tasks/Task_11_open_drawerB1
Joint travel is 0.305 m, so 60% of a full opening is 0.183 m (rounded to 0.18).
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_11_open_drawerB1")

MOVABLE = {
    "drawer": "/root/second_room/model_GULLABERG_Bedside_table_with_1_drawe_with_shelf_white_53x43x69cm/E_drawer_4"
}
TARGETS = {}

OPEN_DISPLACEMENT = 0.18

Scene, OPENING_REFS = common.articulation_scene(SCENE_PATH, MOVABLE, closed_side="upper")


def success(env, object="drawer", env_id=None):
    """Drawer pulled at least 60% of its 0.305 m stroke."""
    return common.opened_joint(env, object, OPEN_DISPLACEMENT, env_id)


@dataclass
class Task11OpenDrawerB1(Task):
    """Grasp the drawer handle and pull the drawer open."""

    joint_opening_references = OPENING_REFS
    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["drawer"]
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
    terminations = common.make_terminations(success, {"object": "drawer"})
    instruction = {
        "default": "Pull open the drawer of the white bedside table.",
        "vague": "Open the drawer.",
        "specific": "Use the Lift2 robot to grasp the drawer of the white bedside table and pull it open.",
    }
    episode_length_s: int = common.ARTICULATION_SECONDS
    attributes = common.ATTRIBUTES_ARTICULATION
    subtasks = []
