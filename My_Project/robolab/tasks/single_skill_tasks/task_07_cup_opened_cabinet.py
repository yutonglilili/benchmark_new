"""Task 07 — put the orange cup into the open cabinet.

Scene: assets/optimized_sinle_skill_tasks_small/Task_07_cup_opened_cabinet
Start state: the cup rests on the counter, the sliding cabinet door is open.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_07_cup_opened_cabinet")

MOVABLE = {
    "cup": "/root/kitchen/model_Cup_B0CMPB8FNY_LavaBurst_69323/E_Cup_B0CMPB8FNY_LavaBurst001_2"
}
TARGETS = {"cabinet": "/root/kitchen/model_sliding_door_2/E_body_1"}

Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS)


def success(env, object="cup", container="cabinet", env_id=None):
    """Cup stored inside the cabinet, below its rim, and released."""
    return common.into_container_below_rim(
        env, object=object, container=container, env_id=env_id
    )


@dataclass
class Task07CupOpenedCabinet(Task):
    """Pick the cup off the counter and store it in the open cabinet."""

    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["cup"]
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
        success, {"object": "cup", "container": "cabinet"}
    )
    instruction = {
        "default": "Put the orange cup into the open cabinet.",
        "vague": "Put the cup in the cabinet.",
        "specific": "Use the Lift2 robot to grasp the orange cup on the counter and place it inside the open sliding-door cabinet.",
    }
    episode_length_s: int = common.PICK_PLACE_SECONDS
    attributes = common.ATTRIBUTES_PICK_PLACE
    subtasks = []
