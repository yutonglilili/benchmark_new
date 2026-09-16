"""Task 18 — take the energy drink can out of the cabinet and put it on the table.

Scene: assets/optimized_sinle_skill_tasks_small/Task_18_redbull_opened_cabinet
Start state: the can already sits inside the open sliding-door cabinet on the
kitchen counter.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_18_redbull_opened_cabinet")

MOVABLE = {"can": "/root/kitchen/model_drink065/E_Component151_1"}
TARGETS = {
    "cabinet": "/root/kitchen/model_sliding_door_2/E_body_1",
    "table": "/root/kitchen/model_Kitchencabinet/E_body_27/E_tabletop_28",
}

Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS)


def success(env, object="can", container="cabinet", surface="table", env_id=None):
    """Energy drink can no longer in the cabinet and resting on the counter."""
    return common.out_of_container_onto_surface(
        env, object=object, container=container, surface=surface, env_id=env_id
    )


@dataclass
class Task18RedbullOpenedCabinet(Task):
    """Take the energy drink can out of the cabinet and set it on the counter."""

    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["can"]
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
        success, {"object": "can", "container": "cabinet", "surface": "table"}
    )
    instruction = {
        "default": "Take the energy drink can out of the cabinet and put it on the table.",
        "vague": "Take the can out of the cabinet.",
        "specific": "Use the Lift2 robot to take the energy drink can out of the open cabinet and set it down on the counter top.",
    }
    episode_length_s: int = common.PICK_PLACE_SECONDS
    attributes = common.ATTRIBUTES_PICK_PLACE
    subtasks = []
