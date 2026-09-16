"""Task 20 — take the pink bowl out of the open drawer and put it on the table.

Scene: assets/optimized_sinle_skill_tasks_small/Task_20_bowl_opened_drawer
Start state: the bowl already sits inside the pulled-out drawer of the chest of
drawers on the dining table.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_20_bowl_opened_drawer")

MOVABLE = {
    "bowl": "/root/kitchen/model_Bowl_B07YZ5XG5T_Pink_1_TU_69323/E_Bowl_B07YZ5XG5T_Pink_1_TU001_2",
    # The drawer box stays a dynamic rigid body in the optimized scene, so it is
    # bound as a rigid object and doubles as the container the bowl starts in.
    "drawer": "/root/kitchen/model_drawer/E_drawer_59",
}
TARGETS = {
    "table": "/root/furnished_living_and_dining/dining_table",
}

Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS)


def success(env, object="bowl", container="drawer", surface="table", env_id=None):
    """Pink bowl no longer in the drawer and resting on the dining table."""
    return common.out_of_container_onto_surface(
        env, object=object, container=container, surface=surface, env_id=env_id
    )


@dataclass
class Task20BowlOpenedDrawer(Task):
    """Take the pink bowl out of the open drawer and set it on the table."""

    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["bowl", "drawer"]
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
    terminations = common.make_terminations(
        success, {"object": "bowl", "container": "drawer", "surface": "table"}
    )
    instruction = {
        "default": "Take the pink bowl out of the open drawer and put it on the table.",
        "vague": "Take the bowl out of the drawer.",
        "specific": "Use the Lift2 robot to lift the pink bowl out of the pulled-out drawer and set it down on the dining table.",
    }
    episode_length_s: int = common.PICK_PLACE_SECONDS
    attributes = common.ATTRIBUTES_PICK_PLACE
    subtasks = []
