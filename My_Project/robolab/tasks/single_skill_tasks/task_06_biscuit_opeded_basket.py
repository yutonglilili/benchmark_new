"""Task 06 — put the biscuit box into the pink storage box.

Scene: assets/optimized_sinle_skill_tasks_small/Task_06_biscuit_opeded_basket
Start state: the biscuit box rests on the dining table next to the open storage box.
"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.single_skill_tasks import common

SCENE_PATH = common.task_scene("Task_06_biscuit_opeded_basket")

MOVABLE = {"biscuit": "/root/kitchen/model_snack032/E_snack_1"}
TARGETS = {"box": "/root/kitchen/model_pinkstoragebox/E_body_7"}

Scene = common.build_scene(SCENE_PATH, MOVABLE, TARGETS)


def success(env, object="biscuit", container="box", env_id=None):
    """Biscuit box inside the storage box and released by both grippers."""
    return common.into_container(env, object=object, container=container, env_id=env_id)


@dataclass
class Task06BiscuitOpededBasket(Task):
    """Pick the biscuit box off the table and drop it into the storage box."""

    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = ["biscuit"]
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
        success, {"object": "biscuit", "container": "box"}
    )
    instruction = {
        "default": "Put the biscuit box into the pink storage box.",
        "vague": "Put the biscuits in the box.",
        "specific": "Use the Lift2 robot to grasp the biscuit box on the table and place it inside the open pink storage box.",
    }
    episode_length_s: int = common.PICK_PLACE_SECONDS
    attributes = common.ATTRIBUTES_PICK_PLACE
    subtasks = []
