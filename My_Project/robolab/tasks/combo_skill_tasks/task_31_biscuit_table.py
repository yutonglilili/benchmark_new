"""Take the biscuits from the open kitchen cupboard and put them on the white plate on the living-room coffee table."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.combo_skill_tasks import common

TASK_KEY = 'Task_31_biscuit_table'
SCENE_PATH = common.task_scene(TASK_KEY)
MOVABLE = {'biscuit': '/root/kitchen/model_snack032/E_snack_1',
           'orange': '/root/kitchen/model_Orange_A_69323/E_Object002_2',
           'distractor_drink': '/root/kitchen/model_drink016/E_fanta_ca_1'}
TARGETS = {'tray': '/root/living_room/model_redtray/E_redtray_28'}
JOINTS = {}
STAGES = {'navigate_to_biscuit': {'kind': 'navigate',
                         'object': 'biscuit',
                         'max_distance': 0.6,
                         'after': [],
                         'anchor': 'initial'},
 'grasp_biscuit': {'kind': 'grasp',
                   'object': 'biscuit',
                   'after': ['navigate_to_biscuit'],
                   'near': 'navigate_to_biscuit'},
 'navigate_to_tray_with_biscuit': {'kind': 'navigate',
                                   'object': 'tray',
                                   'max_distance': 0.6,
                                   'after': ['grasp_biscuit']},
 'place_biscuit': {'kind': 'place',
                   'object': 'biscuit',
                   'target': 'tray',
                   'mode': 'tray',
                   'after': ['grasp_biscuit', 'navigate_to_tray_with_biscuit'],
                   'final': True,
                   'near': 'navigate_to_tray_with_biscuit'}}
Scene, REFERENCES = common.prepare(SCENE_PATH, MOVABLE, TARGETS, JOINTS)


def success(env, env_id=None):
    """All required milestones reached and all final placements valid now."""
    _, result = common.evaluate(env, task_key=TASK_KEY, stages=STAGES, references=REFERENCES)
    return bool(result[env_id]) if env_id is not None else result


@dataclass
class ComboTask31(Task):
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
    instruction = {'default': 'Navigate near each pickup object before grasping it, and near its destination before placing it. Take the biscuits from the open kitchen cupboard and put them on the white plate on the living-room coffee table.'}
    episode_length_s: int = 600
    attributes = ["navigation", "combo_skill", "pick_place", "mobile_base", "dual_arm"]
    subtasks = common.make_subtasks(success, TASK_KEY, STAGES, REFERENCES)
