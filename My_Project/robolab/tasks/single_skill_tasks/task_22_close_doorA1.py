"""Task 22 — push the door of the grey-green bedside table closed.

Scene: assets/optimized_single_skill_tasks/Task_22_close_doorA1
Seed scenes start with the door 35-85% open; success needs the door back
within 10 degrees of the closed orientation (closed side = upper limit).
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_22_close_doorA1")

MOVABLE = {
    "door": "/root/second_room/model_OLDERDALEN_bedside_table_grey_green_pine_47x43cm_1_/E_door_7"
}
TARGETS = {}
JOINT_PRIM = (
    "/root/second_room/model_OLDERDALEN_bedside_table_grey_green_pine_47x43cm_1_"
    "/E_door_7/RevoluteJoint"
)

REFERENCE = common.joint_reference(SCENE_PATH, JOINT_PRIM, closed_side="upper")

Scene, OPENING_REFS = common.articulation_scene(SCENE_PATH, MOVABLE, closed_side="upper")


def success(env, object="door", env_id=None):
    """Door back within 10 degrees of the closed orientation."""
    return common.closed_joint(env, object, common.REVOLUTE_CLOSE_RESIDUAL_DEG, env_id)


@dataclass
class Task22CloseDoorA1(Task):
    """Grasp the door and push it closed."""

    joint_opening_references = OPENING_REFS
    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["door"]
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
    terminations = common.make_terminations(success, {"object": "door"})
    instruction = {
        "default": "Push the door of the grey-green bedside table closed.",
        "vague": "Close the door.",
        "specific": "Use the Lift2 robot to push the open door of the grey-green bedside table all the way closed.",
    }
    episode_length_s: int = common.ARTICULATION_SECONDS
    attributes = common.ATTRIBUTES_ARTICULATION
    subtasks = []
