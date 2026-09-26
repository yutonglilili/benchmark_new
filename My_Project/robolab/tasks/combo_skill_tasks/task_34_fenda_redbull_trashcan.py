"""Throw the Red Bull can from the bedroom and the Fanta can from the living room into the dining-room trash can. Either object may be moved first."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.combo_skill_tasks import common

TASK_KEY = 'Task_34_fenda_redbull_trashcan'
SCENE_PATH = common.task_scene(TASK_KEY)
MOVABLE = {'fanta': '/root/living_room/model_drink016/E_fanta_ca_1',
 'redbull': '/root/second_room/model_drink065/E_Component151_1'}
TARGETS = {'trashcan': '/root/kitchen/model_pressthetrashcan1/E_body_8'}
JOINTS = {}
STAGES = {'navigate_to_fanta': {'kind': 'navigate',
                       'object': 'fanta',
                       'max_distance': 0.6,
                       'after': [],
                       'anchor': 'initial'},
 'navigate_to_redbull': {'kind': 'navigate',
                         'object': 'redbull',
                         'max_distance': 0.6,
                         'after': [],
                         'anchor': 'initial'},
 'grasp_fanta': {'kind': 'grasp',
                 'object': 'fanta',
                 'after': ['navigate_to_fanta'],
                 'near': 'navigate_to_fanta'},
 'grasp_redbull': {'kind': 'grasp',
                   'object': 'redbull',
                   'after': ['navigate_to_redbull'],
                   'near': 'navigate_to_redbull'},
 'navigate_to_trashcan_with_fanta': {'kind': 'navigate',
                                     'object': 'trashcan',
                                     'max_distance': 0.6,
                                     'after': ['grasp_fanta']},
 'navigate_to_trashcan_with_redbull': {'kind': 'navigate',
                                       'object': 'trashcan',
                                       'max_distance': 0.6,
                                       'after': ['grasp_redbull']},
 'place_fanta': {'kind': 'place',
                 'object': 'fanta',
                 'target': 'trashcan',
                 'mode': 'inside',
                 'after': ['grasp_fanta', 'navigate_to_trashcan_with_fanta'],
                 'final': True,
                 'near': 'navigate_to_trashcan_with_fanta'},
 'place_redbull': {'kind': 'place',
                   'object': 'redbull',
                   'target': 'trashcan',
                   'mode': 'inside',
                   'after': ['grasp_redbull',
                             'navigate_to_trashcan_with_redbull'],
                   'final': True,
                   'near': 'navigate_to_trashcan_with_redbull'}}
Scene, REFERENCES = common.prepare(SCENE_PATH, MOVABLE, TARGETS, JOINTS)


def success(env, env_id=None):
    """All required milestones reached and all final placements valid now."""
    _, result = common.evaluate(env, task_key=TASK_KEY, stages=STAGES, references=REFERENCES)
    return bool(result[env_id]) if env_id is not None else result


@dataclass
class ComboTask34(Task):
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
    instruction = {'default': 'Navigate near each pickup object before grasping it, and near its destination before placing it. Throw the Red Bull can from the bedroom and the Fanta can from the living room into the dining-room trash can. Either object may be moved first.'}
    episode_length_s: int = 600
    attributes = ["navigation", "combo_skill", "pick_place", "mobile_base", "dual_arm"]
    subtasks = common.make_subtasks(success, TASK_KEY, STAGES, REFERENCES)
