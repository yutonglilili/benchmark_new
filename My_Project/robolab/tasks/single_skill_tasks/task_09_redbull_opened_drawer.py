"""Task 09 — put the energy drink can into the open drawer.

Scene: assets/optimized_sinle_skill_tasks_small/Task_09_redbull_opened_drawer
Start state: the can rests on the dining table next to the chest of drawers,
whose drawer is pulled open.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_09_redbull_opened_drawer")

MOVABLE = {
    "can": "/root/kitchen/model_drink065/E_Component151_1",
    # The drawer box stays a dynamic rigid body in the optimized scene, so it is
    # bound as a rigid object and doubles as the receiving container.
    "drawer": "/root/kitchen/model_drawer/E_drawer_59",
}
TARGETS = {}

Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS)


def success(env, object="can", container="drawer", env_id=None):
    """Energy drink can inside the open drawer and released."""
    return common.into_container(env, object=object, container=container, env_id=env_id)


@dataclass
class Task09RedbullOpenedDrawer(Task):
    """Pick the energy drink can off the table and drop it into the open drawer."""

    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["can", "drawer"]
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
        success, {"object": "can", "container": "drawer"}
    )
    instruction = {
        "default": "Put the energy drink can into the open drawer.",
        "vague": "Put the can in the drawer.",
        "specific": "Use the Lift2 robot to grasp the energy drink can on the table and place it inside the pulled-out drawer.",
    }
    episode_length_s: int = common.PICK_PLACE_SECONDS
    attributes = common.ATTRIBUTES_PICK_PLACE
    subtasks = []
