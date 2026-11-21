"""将红薯放进厨房的微波炉并关门。"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.combo_skill_tasks import common

TASK_KEY = 'Task_29_potato_plate_microwave'
SCENE_PATH = common.task_scene(TASK_KEY)
MOVABLE = {'potato': '/root/kitchen/model_sweet_potato_004_69323/E_hongshu_2',
 'door': '/root/kitchen/model_microwave_3/E_door_10'}
TARGETS = {'microwave': '/root/kitchen/model_microwave_3/E_body_3',
 'plate': '/root/kitchen/model_plate/E_body_92'}
JOINTS = {'door': ('microwave',
          '/root/kitchen/model_microwave_3/E_door_10/RevoluteJoint_microwave_3_left',
          'upper')}
STAGES = {'navigate_to_potato': {'kind': 'navigate',
                        'object': 'potato',
                        'max_distance': 0.6,
                        'after': [],
                        'anchor': 'initial'},
 'navigate_to_microwave': {'kind': 'navigate',
                           'object': 'microwave',
                           'max_distance': 0.6,
                           'after': []},
 'grasp_potato': {'kind': 'grasp',
                  'object': 'potato',
                  'after': ['navigate_to_potato'],
                  'near': 'navigate_to_potato'},
 'open_microwave': {'kind': 'open',
                    'object': 'door',
                    'fixed': 'microwave',
                    'threshold': 60.0,
                    'after': ['navigate_to_microwave'],
                    'near': 'navigate_to_microwave'},
 'navigate_to_microwave_with_potato': {'kind': 'navigate',
                                       'object': 'microwave',
                                       'max_distance': 0.6,
                                       'after': ['grasp_potato']},
 'place_potato': {'kind': 'place',
                  'object': 'potato',
                  'target': 'microwave',
                  'mode': 'inside',
                  'after': ['grasp_potato',
                            'open_microwave',
                            'navigate_to_microwave_with_potato'],
                  'final': True,
                  'near': 'navigate_to_microwave_with_potato'},
 'close_microwave': {'kind': 'close',
                     'object': 'door',
                     'fixed': 'microwave',
                     'tolerance': 10.0,
                     'after': ['place_potato'],
                     'final': True}}
Scene, REFERENCES = common.prepare(SCENE_PATH, MOVABLE, TARGETS, JOINTS)
SCORED_STAGES = ('navigate_to_potato', 'navigate_to_microwave', 'open_microwave',
                 'place_potato', 'close_microwave')


def success(env, env_id=None):
    """All required milestones reached and all final placements valid now."""
    _, result = common.evaluate(env, task_key=TASK_KEY, stages=STAGES, references=REFERENCES,
                                score_stages=SCORED_STAGES)
    return bool(result[env_id]) if env_id is not None else result


@dataclass
class ComboTask29(Task):
    joint_opening_references = {name: REFERENCES[name] for name in JOINTS}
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
    instruction = {'default': '将红薯放进厨房的微波炉并关门。'}
    episode_length_s: int = 600
    attributes = ["navigation", "combo_skill", "pick_place", "mobile_base", "dual_arm", "articulation"]
    subtasks = common.make_subtasks(success, TASK_KEY, STAGES, REFERENCES, SCORED_STAGES)
