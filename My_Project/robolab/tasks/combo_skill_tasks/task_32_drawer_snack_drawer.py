"""Move the snack canister from the drawer on the dining table to the open drawer in the living room coffee table. Close both drawers."""

from dataclasses import dataclass

from robolab.core.task.task import Task
from robolab.tasks.combo_skill_tasks import common

TASK_KEY = 'Task_32_drawer_snack_drawer'
SCENE_PATH = common.task_scene(TASK_KEY)
MOVABLE = {'snack': '/root/kitchen/model_snack025/E_snack_1',
 'source_drawer': '/root/kitchen/model_drawer/E_drawer_59',
 'target_drawer': '/root/furnished_living_and_dining/living_coffee_table/E_drawer1_30'}
TARGETS = {'source_base': '/root/kitchen/model_drawer/E_body_43',
 'target_base': '/root/furnished_living_and_dining/living_coffee_table/E_tea_table_1'}
JOINTS = {'source_drawer': ('source_base',
                   '/root/kitchen/model_drawer/E_drawer_59/PrismaticJoint_drawer_down',
                   'upper'),
 'target_drawer': ('target_base',
                   '/root/furnished_living_and_dining/living_coffee_table/E_drawer1_30/PrismaticJoint_tea_table_003_down5',
                   'lower')}
STAGES = {
    'navigate_to_source_drawer': {'kind': 'navigate', 'object': 'source_drawer', 'weight': 5, 'anchor': 'initial'},
    'open_source_drawer': {'kind': 'open',
         'object': 'source_drawer',
         'fixed': 'source_base',
         'weight': 15,
         'after': ['navigate_to_source_drawer']},
    'close_source_drawer': {'kind': 'close',
         'object': 'source_drawer',
         'fixed': 'source_base',
         'weight': 10,
         'after': ['open_source_drawer'],
         'final': True,
         'outside': 'snack'},
    'navigate_to_target_drawer': {'kind': 'navigate', 'object': 'target_drawer', 'weight': 5},
    'place_snack': {'kind': 'place',
         'object': 'snack',
         'target': 'target_drawer',
         'mode': 'drawer',
         'weight': 50,
         'after': ['open_source_drawer', 'navigate_to_target_drawer'],
         'final': True,
         'source': 'source_drawer'},
    'close_target_drawer': {'kind': 'close',
         'object': 'target_drawer',
         'fixed': 'target_base',
         'weight': 15,
         'after': ['place_snack'],
         'final': True},
}
Scene, REFERENCES = common.prepare(SCENE_PATH, MOVABLE, TARGETS, JOINTS)
SCORED_STAGES = tuple(STAGES)


def success(env, env_id=None):
    """All required final states are simultaneously stable."""
    _, result = common.evaluate(env, task_key=TASK_KEY, stages=STAGES, references=REFERENCES,
                                score_stages=SCORED_STAGES)
    return bool(result[env_id]) if env_id is not None else result


@dataclass
class ComboTask32(Task):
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
        "lift2.check_navigation_reachability@1", "lift2.get_robot_relative_eef_pose@1",
        "lift2.get_robot_position@1", "lift2.get_room_context@1",
        "lift2.get_room_navigation_route@1", "lift2.find_object_base_rotate@1",
        "lift2.get_navigation_pose@1", "lift2.measure_surface_clearance@1", "lift2.navigate_relative@1", "lift2.navigate_to_pose@1",
        "lift2.solve_ik@1", "lift2.move_to_joint_positions@1",
        "lift2.goto_home_joint_position@1", "lift2.move_hand@1",
        "lift2.grasp_object@1", "lift2.lift_arm@1",
        "lift2.open_gripper@1", "lift2.close_gripper@1",
        "lift2.save_current_observation@1",
        "lift2.write_video@1", "lift2.move_lift@1",
    )
    skill_plan = []
    subtask_event_tracking = False
    terminations = common.make_terminations(success, {})
    instruction = {"default": "Move the snack canister from the drawer on the dining table to the open drawer in the living room coffee table. Close both drawers."}
    episode_length_s: int = 600
    attributes = ["navigation", "combo_skill", "pick_place", "mobile_base", "dual_arm", "articulation"]
    subtasks = common.make_subtasks(success, TASK_KEY, STAGES, REFERENCES, SCORED_STAGES)
