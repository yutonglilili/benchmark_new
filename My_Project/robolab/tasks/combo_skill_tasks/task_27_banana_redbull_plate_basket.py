"""Put the banana in the pink basket and the Red Bull can on the pink plate. Either object may be moved first."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.combo_skill_tasks import common

TASK_KEY = 'Task_27_banana_redbull_plate_basket'
SCENE_PATH = common.task_scene(TASK_KEY)
MOVABLE = {'banana': '/root/kitchen/model_Banana_A_69323/E_Object002_2',
 'redbull': '/root/kitchen/model_drink065/E_Component151_1'}
TARGETS = {'plate': '/root/kitchen/model_plate/E_body_92',
 'basket': '/root/kitchen/model_pinkstoragebox/E_body_7'}
JOINTS = {}
STAGES = {'grasp_banana': {'kind': 'grasp', 'object': 'banana', 'after': []},
 'place_banana': {'kind': 'place',
                  'object': 'banana',
                  'target': 'basket',
                  'mode': 'tray',
                  'after': ['grasp_banana'],
                  'final': True},
 'grasp_redbull': {'kind': 'grasp', 'object': 'redbull', 'after': []},
 'place_redbull': {'kind': 'place',
                   'object': 'redbull',
                   'target': 'plate',
                   'mode': 'tray',
                   'after': ['grasp_redbull'],
                   'final': True}}
Scene, REFERENCES = common.prepare(SCENE_PATH, MOVABLE, TARGETS, JOINTS)


def success(env, env_id=None):
    """All required milestones reached and all final placements valid now."""
    _, result = common.evaluate(env, task_key=TASK_KEY, stages=STAGES, references=REFERENCES)
    return bool(result[env_id]) if env_id is not None else result


@dataclass
class ComboTask27(Task):
    object_prim_paths = MOVABLE | TARGETS
    contact_object_list = list(MOVABLE)
    scene = Scene
    robot_profile = common.LIFT2_ROBOT_PROFILE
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
    skill_plan = []
    subtask_event_tracking = False
    terminations = common.make_terminations(success, {})
    instruction = {"default": 'Put the banana in the pink basket and the Red Bull can on the pink plate. Either object may be moved first.'}
    episode_length_s: int = 600
    attributes = ["combo_skill", "pick_place", "mobile_base", "dual_arm"]
    subtasks = common.make_subtasks(success, TASK_KEY, STAGES, REFERENCES)
