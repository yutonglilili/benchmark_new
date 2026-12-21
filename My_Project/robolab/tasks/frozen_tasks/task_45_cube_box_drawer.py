"""Put the puzzle cube from the bedroom bookshelf and the canister of disinfecting wipes from the desk in either or both drawers of the bedside table. Close both drawers."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.frozen_tasks import common

TASK_KEY = "Task_45_cube_box_drawer"
MOVABLE = {
    "wipes": "/root/second_bedroom/model_Clorox_69323/E_Clorox001_2",
    "cube": "/root/second_bedroom/model_Toy_Puzzle_559F907A_RubiksCube_1_69323/E_Toy_Puzzle_559F907A_RubiksCube_002_2",
    "upper": "/root/second_bedroom/model_bedsidetable/Upperdrawer_3",
    "lower": "/root/second_bedroom/model_bedsidetable/underdrawer_5",
}
TARGETS = {
    "cabinet": "/root/second_bedroom/model_bedsidetable/E_body_20",
    "shelf": "/root/second_bedroom/model_B07GP6DMDF_69324",
    "desk": "/root/second_bedroom/model_RIDSPO_Desk_oak_140X70cm",
}
JOINTS = {
    "upper": [
        "cabinet",
        "/root/second_bedroom/model_bedsidetable/Upperdrawer_3/PrismaticJoint_bedsidetable_up",
        "lower",
    ],
    "lower": [
        "cabinet",
        "/root/second_bedroom/model_bedsidetable/underdrawer_5/PrismaticJoint_bedsidetable_down",
        "lower",
    ],
}
BINDING = common.bind(TASK_KEY, MOVABLE, TARGETS, JOINTS)


@dataclass
class FrozenTask45(Task):
    instruction = {
        "default": "Put the puzzle cube from the bedroom bookshelf and the canister of disinfecting wipes from the desk in either or both drawers of the bedside table. Close both drawers."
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
