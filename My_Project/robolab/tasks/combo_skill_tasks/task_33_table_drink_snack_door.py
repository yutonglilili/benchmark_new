"""将客厅茶几上的饮料和零食放到厨房湖蓝色柜子里，并关闭柜门。"""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.combo_skill_tasks import common

TASK_KEY = 'Task_33_table_drink_snack_door'
SCENE_PATH = common.task_scene(TASK_KEY)
MOVABLE = {'snack': '/root/living_room/model_snack030/E_snack_1',
 'drink': '/root/living_room/model_drink059/E_Component87_1',
 'door': '/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7'}
TARGETS = {'cabinet': '/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_MUSKEN_bedside_table_brown_45x58cm_4'}
JOINTS = {'door': ('cabinet',
          '/root/kitchen/model_MUSKEN_bedside_table__brown_45x58cm/E_door_7/RevoluteJoint_middle',
          'lower')}
STAGES = {'navigate_to_cabinet': {'kind': 'navigate',
                         'object': 'cabinet',
                         'max_distance': 0.6,
                         'after': []},
 'navigate_to_snack': {'kind': 'navigate',
                       'object': 'snack',
                       'max_distance': 0.6,
                       'after': [],
                       'anchor': 'initial'},
 'navigate_to_drink': {'kind': 'navigate',
                       'object': 'drink',
                       'max_distance': 0.6,
                       'after': [],
                       'anchor': 'initial'},
 'open_door': {'kind': 'open',
               'object': 'door',
               'fixed': 'cabinet',
               'threshold': 60.0,
               'after': ['navigate_to_cabinet'],
               'near': 'navigate_to_cabinet'},
 'grasp_snack': {'kind': 'grasp',
                 'object': 'snack',
                 'after': ['navigate_to_snack'],
                 'near': 'navigate_to_snack'},
 'grasp_drink': {'kind': 'grasp',
                 'object': 'drink',
                 'after': ['navigate_to_drink'],
                 'near': 'navigate_to_drink'},
 'navigate_to_cabinet_with_snack': {'kind': 'navigate',
                                    'object': 'cabinet',
                                    'max_distance': 0.6,
                                    'after': ['grasp_snack']},
 'navigate_to_cabinet_with_drink': {'kind': 'navigate',
                                    'object': 'cabinet',
                                    'max_distance': 0.6,
                                    'after': ['grasp_drink']},
 'place_snack': {'kind': 'place',
                 'object': 'snack',
                 'target': 'cabinet',
                 'mode': 'inside',
                 'after': ['open_door',
                           'grasp_snack',
                           'navigate_to_cabinet_with_snack'],
                 'final': True,
                 'near': 'navigate_to_cabinet_with_snack'},
 'place_drink': {'kind': 'place',
                 'object': 'drink',
                 'target': 'cabinet',
                 'mode': 'inside',
                 'after': ['open_door',
                           'grasp_drink',
                           'navigate_to_cabinet_with_drink'],
                 'final': True,
                 'near': 'navigate_to_cabinet_with_drink'},
 'close_door': {'kind': 'close',
                'object': 'door',
                'fixed': 'cabinet',
                'tolerance': 10.0,
                'after': ['place_snack', 'place_drink'],
                'final': True}}
Scene, REFERENCES = common.prepare(SCENE_PATH, MOVABLE, TARGETS, JOINTS)
SCORED_STAGES = ('navigate_to_snack', 'navigate_to_cabinet', 'open_door',
                 'place_drink', 'place_snack', 'close_door')


def success(env, env_id=None):
    """All required milestones reached and all final placements valid now."""
    _, result = common.evaluate(env, task_key=TASK_KEY, stages=STAGES, references=REFERENCES,
                                score_stages=SCORED_STAGES)
    return bool(result[env_id]) if env_id is not None else result


@dataclass
class ComboTask33(Task):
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
    instruction = {'default': '将客厅茶几上的饮料和零食放到厨房湖蓝色柜子里，并关闭柜门。'}
    episode_length_s: int = 600
    attributes = ["navigation", "combo_skill", "pick_place", "mobile_base", "dual_arm", "articulation"]
    subtasks = common.make_subtasks(success, TASK_KEY, STAGES, REFERENCES, SCORED_STAGES)
