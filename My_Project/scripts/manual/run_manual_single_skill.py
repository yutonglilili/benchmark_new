#!/usr/bin/env python3
"""Run one manual program on a frozen benchmark seed, with actual task verdict/video."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import shutil
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'manual_codes/single_skill'))


class ManualTaskCompleted(Exception):
    """Stop the diagnostic without issuing actions to a terminated scene."""


class ManualEpisodeTruncated(BaseException):
    """Stop a frozen timeout scene even when a policy catches motion errors."""


def require_active_episode(backend):
    if backend.task_completed():
        raise ManualTaskCompleted()
    if getattr(backend, '_last_truncated', False):
        raise ManualEpisodeTruncated('Original task simulation episode time limit reached')


def install_reset_audit(backend,names,world,report,write_report):
    """Observe the unchanged warm-up using the Task class's public names."""
    paths=dict(names) if isinstance(names,dict) else {}
    names=tuple(names)
    original_warmup=backend._warm_up_cameras
    def observed_warmup():
        trace=[]
        def sample():
            objects={}
            for name in names:
                try:
                    position,quaternion=world.get_pose(name,env_id=0)
                    objects[name]=dict(position=position.tolist(),quaternion_wxyz=quaternion.tolist(),
                                       velocity=world.get_velocity(name,env_id=0).tolist())
                except Exception as error:objects[name]=dict(error=str(error))
            trace.append(dict(warmup_step=len(trace),objects=objects))
            if (report.get('task')=='task_29_potato_plate_microwave' and 'potato' in paths
                    and len(trace)<=3):
                try:
                    from scripts.manual.reset_collision_probe import inspect_reset_object
                    origin=backend.env.scene.env_origins[0].detach().cpu().numpy()
                    trace[-1]['potato_collision_query']=inspect_reset_object(paths['potato'],objects['potato'],origin)
                except Exception as error:
                    # An auxiliary read-only audit must never turn into a
                    # startup failure or modify the original warm-up steps.
                    trace[-1]['potato_collision_query']=dict(error=f'{type(error).__name__}: {error}')
        original_step=backend.env.step
        def observed_step(*pos,**kw):
            result=original_step(*pos,**kw)
            sample()
            return result
        sample()
        backend.env.step=observed_step
        try:return original_warmup()
        finally:
            backend.env.step=original_step
            report['reset_physics_audit']=dict(
                scope='Read-only roots/velocities during unchanged reset camera warm-up; no added physics steps, bbox queries or manual actions.',
                control_dt_s=float(backend.get_sim_step_dt()),
                configured_warmup_steps=backend._camera_warmup_steps,trace=trace)
            write_report()
    backend._warm_up_cameras=observed_warmup


def robot_frame_audit(backend):
    """Compare actual PhysX link tensors with URDF FK, without moving anything."""
    import numpy as np
    from scipy.spatial.transform import Rotation
    robot=backend.env.scene['robot'];configuration=backend._robot_joint_configuration()
    root,quaternion,_=backend.get_base_pose_world()
    rotation=Rotation.from_quat([*quaternion[1:],quaternion[0]])
    physical_positions=robot.data.body_link_pos_w[0].detach().cpu().numpy()
    physical_quaternions=robot.data.body_link_quat_w[0].detach().cpu().numpy()
    rows=[]
    for name in ('left_link16','left_link17','left_link18','right_link26','right_link27','right_link28'):
        if name not in robot.body_names or not backend._kinematics.has_link(name):continue
        i=robot.body_names.index(name);transform=backend._kinematics.link_transform(name,configuration)
        expected=np.asarray(root)+rotation.apply(transform[:3,3]);actual=physical_positions[i]
        q=physical_quaternions[i];actual_r=Rotation.from_quat([*q[1:],q[0]])
        expected_r=rotation*Rotation.from_matrix(transform[:3,:3])
        rows.append(dict(link=name,actual_physics_position=actual.tolist(),urdf_fk_position=expected.tolist(),
            position_error_m=float(np.linalg.norm(expected-actual)),
            orientation_error_deg=float(np.degrees((expected_r.inv()*actual_r).magnitude()))))
    limits=getattr(robot.data,'soft_joint_pos_limits',None)
    return dict(scope='Actual PhysX actor link-pose tensors versus original URDF FK at the same measured joints and base. No USD/Fabric bbox or scene ray query.',
        links=rows,max_position_error_m=max((row['position_error_m'] for row in rows),default=None),
        max_orientation_error_deg=max((row['orientation_error_deg'] for row in rows),default=None),
        joint_names=list(robot.joint_names),
        configured_soft_joint_limits=limits[0].detach().cpu().tolist() if limits is not None else None)


def main():
    # The installed IsaacLab package bootstraps Kit during import.
    os.environ['OMNI_KIT_ACCEPT_EULA'] = 'YES'
    os.environ['ACCEPT_EULA'] = 'Y'
    # Load the environment's C++ runtime before Kit's plugins load the older
    # system copy (otherwise sqlite/ICU imports fail inside Kit extensions).
    cpp_runtime = Path(sys.prefix)/'lib/libstdc++.so.6'
    if cpp_runtime.exists():
        ctypes.CDLL(str(cpp_runtime), mode=ctypes.RTLD_GLOBAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True)
    parser.add_argument('--task-family', choices=('single', 'combo'), default='single')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--scene-override', default=None,
                        help='Use an explicit USD scene instead of the task seed manifest')
    parser.add_argument('--code-budget', type=float, default=180,
                        help='Stop issuing new tool calls after this wall time; an in-flight tool is allowed to return')
    parser.add_argument('--oracle', action='store_true', help='Use simulator geometry; exercise public motion tools without model services')
    parser.add_argument('--grasp-mode', choices=('atomic','ik'), default='atomic',
                        help='Oracle manual grasp path: grasp_object or explicit IK/joint/gripper/lift tools')
    parser.add_argument('--diagnostic-exact-navigation-mesh', action='store_true',
                        help='Diagnostic only: project actual mesh faces instead of filling compact mesh AABBs')
    parser.add_argument('--diagnostic-accept-transfer-staging', action='store_true',
                        help='Diagnostic only: accept reached room transfer staging points before target docking')
    parser.add_argument('--video-fps', type=int, default=15, choices=(5, 15))
    parser.add_argument(
        '--manual-source-dir',
        type=Path,
        default=None,
        help='Optional archived manual_source directory to replay against the current runtime',
    )
    parser.add_argument(
        '--diagnostic-retention-after-low-level-grasp',
        action='store_true',
        help='Exercise the runtime retention lifecycle after a manual close/lift sequence',
    )
    parser.add_argument(
        '--cross-room-before-release',
        default=None,
        help="Diagnostic-only fixed destination (for example 'living_room.observation_1') to visit while holding the object before its first post-grasp release",
    )
    parser.add_argument(
        '--physics-contact-audit',
        action='store_true',
        help='Diagnostic-only per-control-step contact/penetration sampling; never changes control',
    )
    parser.add_argument(
        '--violent-handle-poke',
        action='store_true',
        help='Diagnostic-only privileged manual policy that deliberately commands the TCP through an articulation handle',
    )
    parser.add_argument(
        '--direct-base-ram-on-blocked-poke',
        action='store_true',
        help='Diagnostic-only: if the deliberate handle poke is planner-blocked, drive the already-extended arm into the requested TCP target by moving the base; this bypasses navigation/collision planning but not PhysX contact',
    )
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env', override=False)
    # Recording cadence is independent of physics dt and control decimation.
    os.environ['ROBOLAB_MOTION_CAMERA_PERIOD_S'] = str(1.0 / args.video_fps)
    os.environ['OMNI_KIT_ACCEPT_EULA'] = 'YES'
    os.environ['ACCEPT_EULA'] = 'Y'
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    out = output_path(args.output_dir)
    out.mkdir(parents=True, exist_ok=False)
    if not os.environ.get('ROBOLAB_EXPERIMENT_STORAGE_DIR'):
        os.environ.update(prepare_storage(storage_environment(out)))
    if args.scene_override:
        scene = Path(args.scene_override).resolve()
        if not scene.is_file():
            raise FileNotFoundError(f'Explicit scene override does not exist: {scene}')
    else:
        if args.task_family == 'single':
            # Active single-skill IDs are canonical task_01..task_24 while
            # their asset directories retain descriptive names such as
            # Task_01_nav2_microwave. Resolve through the active catalog
            # instead of reconstructing the old short directory name.
            import yaml
            catalog = yaml.safe_load(
                (ROOT / 'configs/benchmark/single_skill_tasks.yaml').read_text()
            )
            entry = next(
                (item for item in catalog['tasks'] if item.get('task_id') == args.task),
                None,
            )
            if entry is None:
                raise ValueError(f'Unknown active single-skill task ID: {args.task}')
            manifest = ROOT / entry['seed_file']
        else:
            scene_root = 'optimized_combo_skill_tasks'
            manifest = ROOT / 'assets' / scene_root / (args.task[0].upper()+args.task[1:]) / 'seeds/manifest.json'
        from robolab.benchmark import resolve_seed_scene
        scene = resolve_seed_scene(manifest, args.seed)
        if scene is None:
            raise ValueError('Expected a frozen seed scene')
    os.environ['ROBOLAB_TASK_SCENE_USD'] = str(scene)
    os.environ['LYT_OUTPUT_DIR'] = str(out)
    os.environ['ROBOLAB_MANUAL_PROJECT_ROOT'] = str(ROOT)
    os.environ['ROBOLAB_MANUAL_GRASP_MODE'] = args.grasp_mode
    if args.violent_handle_poke:
        os.environ['ROBOLAB_ORACLE_VIOLENT_HANDLE_POKE'] = '1'
    report = {'task': args.task, 'task_family':args.task_family, 'seed': args.seed, 'scene': str(scene), 'oracle':args.oracle,
              'code_budget_s': args.code_budget,
              'diagnostic_exact_navigation_mesh': args.diagnostic_exact_navigation_mesh,
              'diagnostic_accept_transfer_staging': args.diagnostic_accept_transfer_staging,
              'grasp_mode':args.grasp_mode,
              'cross_room_before_release': args.cross_room_before_release,
              'physics_contact_audit_enabled': bool(args.physics_contact_audit),
              'violent_handle_poke': bool(args.violent_handle_poke),
              'direct_base_ram_on_blocked_poke': bool(args.direct_base_ram_on_blocked_poke),
              'manual_completed': False, 'task_success': False, 'tool_calls': []}
    def write_report():
        temporary = out/'report.json.tmp'
        temporary.write_text(json.dumps(report, indent=2, default=str)+'\n')
        temporary.replace(out/'report.json')
    write_report()
    source_dir = out/'manual_source'
    source_dir.mkdir(exist_ok=True)
    manual_source = (
        ROOT / 'manual_codes' / ('combo_skill' if args.task_family == 'combo' else 'single_skill')
        if args.manual_source_dir is None
        else args.manual_source_dir.expanduser().resolve()
    )
    manifest=manual_source/'MANIFEST.json'
    manifest_payload = json.loads(manifest.read_text()) if manifest.is_file() else {}
    fixed_collection = manifest_payload.get('format') == 'fixed-public-single-skill-v1'
    if fixed_collection and args.oracle:
        raise ValueError('The fixed public single-skill collection has no oracle mode')
    if fixed_collection:
        task_entry = manifest_payload.get('tasks', {}).get(args.task)
        if not isinstance(task_entry, dict) or not isinstance(task_entry.get('file'), str):
            raise ValueError(f'Fixed single-skill manifest has no source file for {args.task}')
        filenames = ('runner.py', 'MANIFEST.json', task_entry['file'])
    elif args.task_family == 'combo':
        filenames = [p.name for p in manual_source.glob('*.py')]
    else:
        filenames = ('runner.py', 'tools_common.py', 'oracle.py', args.task+'.py')
    for filename in filenames:
        shutil.copy2(manual_source/filename, source_dir/filename)
    report['runtime_source_hashes']={}
    for relative in ('robolab/core/runtime/isaac_lift2.py', 'robolab/core/capabilities/lift2.py',
                     'robolab/core/navigation/agent_tool/map_builder.py',
                     'robolab/core/navigation/agent_tool/runtime_map.py',
                     'robolab/tasks/single_skill_tasks/_usd_joint.py',
                     'robolab/core/world/world_state.py', 'robolab/core/utils/usd_utils.py',
                     'robolab/tasks/combo_skill_tasks/common.py',
                     'robolab/tasks/combo_skill_tasks/evaluation.py',
                     'robolab/tasks/single_skill_tasks/common.py',
                     'scripts/manual/run_manual_single_skill.py',
                     'scripts/manual/reset_collision_probe.py'):
        snapshot=out/'runtime_source'/relative
        snapshot.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/relative,snapshot)
        report['runtime_source_hashes'][relative]=hashlib.sha256(snapshot.read_bytes()).hexdigest()
    write_report()
    # Execute the archived snapshot, independent of later local policy edits.
    sys.path.insert(0, str(source_dir))
    args.enable_cameras = True
    launch_start = time.monotonic()
    # Kit reparses argv and launcher dictionaries. Keep project flags out of
    # its startup configuration, matching the formal evaluator contract.
    fields = ('headless', 'livestream', 'enable_cameras', 'xr', 'device', 'cpu',
              'verbose', 'info', 'experience', 'rendering_mode', 'kit_args',
              'anim_recording_enabled', 'anim_recording_start_time',
              'anim_recording_stop_time')
    launcher_args = argparse.Namespace(**{key: getattr(args, key) for key in fields if hasattr(args, key)})
    from robolab.eval.runtime_setup import evaluation_kit_args
    launcher_args.kit_args = evaluation_kit_args(getattr(launcher_args, 'kit_args', ''))
    process_argv = sys.argv[:]
    sys.argv[:] = [sys.argv[0], f'--/log/file={out / "kit.log"}']
    try:
        launcher = AppLauncher(launcher_args)
    finally:
        sys.argv[:] = process_argv
    backend = session = None
    try:
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs
        import runner
        constants.set_output_dir(str(out))
        if args.task_family == 'combo':
            from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress
            configure_progress(out, seed=args.seed, policy='manual_combo')
        if args.task_family == 'single':
            # The active catalog uses canonical IDs (task_01..task_24), while
            # task modules retain their descriptive filenames.  Resolve the
            # module through the same catalog used for the frozen seed scene;
            # reconstructing ``task_<id>.py`` silently breaks tasks whose
            # descriptive suffix is part of the filename.
            if 'catalog' not in locals():
                import yaml
                catalog = yaml.safe_load(
                    (ROOT / 'configs/benchmark/single_skill_tasks.yaml').read_text()
                )
            task_file = ROOT / next(
                item['task_file'] for item in catalog['tasks']
                if item.get('task_id') == args.task
            )
        else:
            task_file = ROOT/'robolab/tasks'/('combo_skill_tasks' if args.task_family == 'combo' else 'single_skill_tasks')/f'{args.task}.py'
        task = load_task_from_file(str(task_file))
        generated = register_full_scene_envs(task=str(task_file), action_mode='joint_position', decimation=8, evaluation_mode='full')
        generated_key = task_file.stem
        if args.oracle:
            # IsaacLab disables scene queries by default in headless runs.
            # The privileged cabinet corridor diagnostic needs real ray hits.
            class OracleEnvCfg(generated[generated_key]):
                def __init__(self):
                    super().__init__()
                    self.sim.enable_scene_query_support = True
            generated[generated_key] = OracleEnvCfg
        paths = task.object_prim_paths
        if args.diagnostic_exact_navigation_mesh:
            from robolab.core.navigation.agent_tool import runtime_map
            original_map_config = runtime_map.RuntimeNavigationMapConfig
            class ExactMeshMapConfig(original_map_config):
                def __init__(self, *pos, **kw):
                    kw['compact_mesh_aabb_max_area'] = 0.0
                    super().__init__(*pos, **kw)
            runtime_map.RuntimeNavigationMapConfig = ExactMeshMapConfig
        configure_lift2_runtime(generated[generated_key], device=args.device, evaluation_mode='full',
            rendering_mode='performance', dynamic_object_names=tuple(paths), dynamic_object_prim_paths=tuple(paths.values()))
        backend = IsaacLift2Runtime(enable_render=True)
        selected_tools = tuple(task.agent_tools)
        if args.oracle:
            # Oracle replaces model perception with geometry. Do not require
            # unrelated SAM/Molmo/GraspNet endpoints before testing physics.
            from robolab.agent_tools import create_default_registry
            registry = create_default_registry()
            selected_tools = tuple(name for name in selected_tools
                                   if not registry.definition(name).spec.required_services)
            report['oracle_omitted_model_tools'] = sorted(set(task.agent_tools) - set(selected_tools))
            write_report()
        session = Lift2ToolSession.create(backend, selected_tools, output_dir=out,
            service_config=str(ROOT/'configs/agent_tools/services_remote_models.yaml'), device=args.device, evaluation_mode='full')
        if args.oracle and args.task_family=='combo':
            # Observe the existing camera warm-up; do not add/remove steps or
            # initialize bbox caches early. This separates reset-time falls
            # from later policy motions and retains original600s bookkeeping.
            from robolab.core.world.world_state import get_world
            install_reset_audit(backend,paths,get_world(backend.env),report,write_report)
        backend.reset(seed=args.seed)
        session.begin_episode()
        def object_states():
            # Evidence recorded in both modes. Oracle policies independently
            # read privileged state; vision policies do not receive this dict.
            from robolab.tasks.single_skill_tasks.common import get_world
            world = get_world(backend.env)
            states = {}
            for name in paths:
                try:
                    pos, quat = world.get_pose(name, env_id=0)
                    states[name] = {'position': pos.tolist(), 'quaternion_wxyz': quat.tolist()}
                    try:
                        import numpy as np
                        corners,center=world.get_bbox(name,env_id=0)
                        corners=np.asarray(corners)
                        states[name].update(bbox_min=corners.min(axis=0).tolist(),
                            bbox_max=corners.max(axis=0).tolist(),
                            bbox_center=np.asarray(center).tolist(),
                            velocity=world.get_velocity(name,env_id=0).tolist())
                    except Exception as error:
                        states[name]['geometry_diagnostic_error']=str(error)
                except Exception as error:
                    states[name] = {'error':str(error)}
            return states
        report['initial_objects'] = object_states()
        if args.task_family=='combo':
            try:report['initial_robot_frame_audit']=robot_frame_audit(backend)
            except Exception as error:report['initial_robot_frame_audit']=dict(error=str(error))
        report['simulation'] = {'physics_dt_s':float(backend.env.cfg.sim.dt),
            'physics_hz':1.0/float(backend.env.cfg.sim.dt),
            'control_decimation':int(backend.env.cfg.decimation),
            'control_dt_s':float(backend.get_sim_step_dt()),
            'video_fps':args.video_fps,
            'camera_shapes':{name:[int(sensor.cfg.height),int(sensor.cfg.width)]
                for name,sensor in backend.env.scene.sensors.items()
                if hasattr(sensor.cfg,'height') and hasattr(sensor.cfg,'width')}}
        backend.start_streaming_video_capture(out/'spool', fps=args.video_fps)
        backend.start_streaming_video_turn(0)
        old_update = backend._update_step_result
        contact_audit = {
            'samples': 0,
            'maximum_contact_force_n': 0.0,
            'maximum_contact_penetration_m': 0.0,
            'peak_sample': None,
        }
        def capture_step(result):
            old_update(result)
            if args.physics_contact_audit:
                import numpy as np
                for arm in (0, 1):
                    try:
                        snapshot = backend.get_gripper_diagnostic_snapshot(arm)
                        forces = np.asarray(
                            snapshot.get('force_norms_by_finger_and_object', []),
                            dtype=float,
                        )
                        force = float(np.max(forces)) if forces.size else 0.0
                        penetration = float(
                            snapshot.get('maximum_contact_penetration_m') or 0.0
                        )
                        contact_audit['samples'] += 1
                        if (
                            force > contact_audit['maximum_contact_force_n']
                            or penetration > contact_audit['maximum_contact_penetration_m']
                        ):
                            contact_audit['peak_sample'] = {
                                'arm': arm,
                                'sim_step': int(backend._sim_step_count),
                                'force_n': force,
                                'penetration_m': penetration,
                                'finger_joint_positions_rad': snapshot.get(
                                    'finger_joint_positions_rad'
                                ),
                                'contact_point_count': snapshot.get(
                                    'contact_point_count'
                                ),
                            }
                        contact_audit['maximum_contact_force_n'] = max(
                            contact_audit['maximum_contact_force_n'], force
                        )
                        contact_audit['maximum_contact_penetration_m'] = max(
                            contact_audit['maximum_contact_penetration_m'], penetration
                        )
                    except Exception as error:
                        contact_audit.setdefault('errors', []).append(
                            f'{type(error).__name__}: {error}'
                        )
            stride=max(1,round(1.0/(args.video_fps*backend.get_sim_step_dt())))
            if backend._sim_step_count % stride == 0:
                backend._record_frame()
        backend._update_step_result = capture_step
        backend._record_frame()
        report['startup_seconds'] = time.monotonic()-launch_start
        start = time.monotonic()
        retention_probe = {0: None, 1: None}
        diagnostic_state = {
            'grasp_closed': False,
            'cross_room_done': False,
            'direct_base_ram_done': False,
        }

        def direct_base_ram_toward_tcp(target_pose, arm):
            """Push an extended hand toward a blocked target using base velocity.

            This is deliberately outside the public Tool API and exists only
            for rigid-body abuse testing.  It bypasses path/arm planning, but
            every commanded increment still advances normal PhysX contact.
            """

            import math
            import numpy as np

            target = np.asarray(target_pose[0], dtype=float).reshape(3)
            current = np.asarray(backend.get_tcp_pose_world(int(arm))[0], dtype=float).reshape(3)
            world_delta = target[:2] - current[:2]
            distance_to_target = float(np.linalg.norm(world_delta))
            if distance_to_target < 1.0e-6:
                return {'executed': False, 'reason': 'zero_tcp_delta'}
            direction_world = world_delta / distance_to_target
            _, _, yaw = backend.get_base_pose_world()
            c, s = math.cos(float(yaw)), math.sin(float(yaw))
            direction_local = np.array([
                c * direction_world[0] + s * direction_world[1],
                -s * direction_world[0] + c * direction_world[1],
            ])
            # Reach the requested (already 6 cm overrun) target and add 3 cm
            # more compression, capped so this cannot become room-scale base
            # motion.  The low speed gives the contact solver time to respond.
            travel_m = min(0.50, distance_to_target + 0.03)
            speed_mps = 0.15
            dt = float(backend.get_sim_step_dt())
            steps = max(1, int(math.ceil(travel_m / (speed_mps * dt))))
            base_slice = backend._term_slice(backend.schema.base_term, 3)
            if backend._action is None:
                backend._action = backend._make_hold_action()
            start_base = np.asarray(backend.get_base_pose_world()[0], dtype=float)
            peak_force_before = float(contact_audit['maximum_contact_force_n'])
            peak_penetration_before = float(contact_audit['maximum_contact_penetration_m'])
            for _ in range(steps):
                backend._action[:, base_slice] = backend._torch.tensor(
                    [speed_mps * direction_local[0], speed_mps * direction_local[1], 0.0],
                    dtype=backend._torch.float32,
                    device=backend.env.device,
                )
                backend._step_base_once()
                if backend._last_terminated or backend._last_truncated:
                    break
            backend._action[:, base_slice] = 0.0
            for _ in range(12):
                backend._step_base_once()
            end_base = np.asarray(backend.get_base_pose_world()[0], dtype=float)
            end_tcp = np.asarray(backend.get_tcp_pose_world(int(arm))[0], dtype=float)
            return {
                'executed': True,
                'arm': int(arm),
                'requested_travel_m': travel_m,
                'actual_base_travel_m': float(np.linalg.norm(end_base[:2] - start_base[:2])),
                'tcp_error_before_m': distance_to_target,
                'tcp_error_after_m': float(np.linalg.norm(target - end_tcp)),
                'peak_force_during_or_after_n': max(
                    0.0, float(contact_audit['maximum_contact_force_n']) - peak_force_before
                ),
                'peak_penetration_growth_m': max(
                    0.0,
                    float(contact_audit['maximum_contact_penetration_m']) - peak_penetration_before,
                ),
            }

        def run_cross_room_transport(arm):
            destination = str(args.cross_room_before_release)
            held_before = bool(backend.check_object_in_hand(int(arm)))
            before_objects = object_states()
            if not held_before:
                result = {
                    'destination': destination,
                    'held_before_navigation': False,
                    'route': None,
                    'navigation': None,
                    'held_after_navigation': False,
                    'objects_before_navigation': before_objects,
                    'objects_after_navigation': object_states(),
                }
                report['cross_room_transport'] = result
                write_report()
                return result
            route = backend.get_room_navigation_route(destination)
            navigation = (
                backend.navigate_to_pose(
                    route['goal_pose_world_xyyaw'], footprint_scope='body'
                )
                if route.get('success')
                else {'success': False, 'route_failure': route}
            )
            result = {
                'destination': destination,
                'held_before_navigation': True,
                'route': route,
                'navigation': navigation,
                'held_after_navigation': backend.check_object_in_hand(int(arm)),
                'objects_before_navigation': before_objects,
                'objects_after_navigation': object_states(),
            }
            report['cross_room_transport'] = result
            write_report()
            return result
        def wrap(name, function):
            def call(*pos, **kw):
                require_active_episode(backend)
                if time.monotonic()-start > args.code_budget:
                    raise TimeoutError('Manual diagnostic code budget exhausted')
                entry = {'tool': name, 'start_seconds': time.monotonic()-start}
                report['tool_calls'].append(entry)
                print('MANUAL_CALL', name, flush=True)
                try:
                    if (
                        name == 'open_gripper'
                        and diagnostic_state['grasp_closed']
                        and not diagnostic_state['cross_room_done']
                        and args.cross_room_before_release
                    ):
                        diagnostic_state['cross_room_done'] = True
                        run_cross_room_transport(
                            int(kw.get('arm', pos[0] if pos else 0))
                        )
                    value = function(*pos, **kw)
                    if args.oracle and int(args.task.split('_')[1]) <= 40 and name in {
                        'grasp_object', 'move_hand', 'move_to_joint_positions',
                        'move_lift', 'lift_arm', 'navigate_relative',
                        'navigate_to_pose', 'goto_home_joint_position',
                        'close_gripper', 'open_gripper',
                    }:
                        # Read-only evidence distinguishes a lost physical
                        # grasp from IK failure or an unstable task fixture.
                        try:
                            entry['physical_state_after'] = {
                                'sim_step': int(backend._sim_step_count),
                                'objects': object_states(),
                                'joint_positions': backend.get_joint_positions().tolist(),
                                'grippers': [backend.get_gripper_diagnostic_snapshot(a)
                                             for a in (0, 1)],
                                'tcp_world': [backend.get_tcp_pose_world(a)[0].tolist()
                                              for a in (0, 1)],
                            }
                            if (args.task_family=='combo' and int(args.task.split('_')[1]) in (25,31,32)
                                    and (len(report['tool_calls'])<100 or name in ('grasp_object','close_gripper','lift_arm'))):
                                try:entry['physical_state_after']['robot_frame_audit']=robot_frame_audit(backend)
                                except Exception as error:entry['physical_state_after']['robot_frame_audit']=dict(error=str(error))
                        except Exception as error:
                            entry['physical_state_error'] = str(error)
                    if (
                        name == 'lift_arm'
                        and value is not False
                        and diagnostic_state['grasp_closed']
                        and not diagnostic_state['cross_room_done']
                        and args.cross_room_before_release
                    ):
                        diagnostic_state['cross_room_done'] = True
                        run_cross_room_transport(
                            int(kw.get('arm', pos[0] if pos else 0))
                        )
                    if (
                        name in {'move_hand', 'move_to_joint_positions'}
                        and args.violent_handle_poke
                        and args.direct_base_ram_on_blocked_poke
                        and not diagnostic_state['direct_base_ram_done']
                    ):
                        violent_event = next(
                            (
                                item for item in reversed(report.get('oracle_events', []))
                                if item.get('label') == 'oracle_violent_handle_poke'
                            ),
                            None,
                        )
                        if violent_event is not None:
                            arm = int(violent_event['value']['arm'])
                            target = violent_event['value']['target']
                            current = backend.get_tcp_pose_world(arm)[0]
                            distance = float(
                                __import__('numpy').linalg.norm(
                                    __import__('numpy').asarray(target, dtype=float)
                                    - __import__('numpy').asarray(current, dtype=float)
                                )
                            )
                            # Let the ordinary fallback bring the arm close
                            # first.  Ramming from home only collides the robot
                            # chassis with furniture and says nothing about
                            # fingertip/handle collision quality.
                            if distance <= 0.20:
                                diagnostic_state['direct_base_ram_done'] = True
                                report['direct_base_ram'] = direct_base_ram_toward_tcp(
                                    (target, [0.0, 0.0, 0.0, 1.0]), arm
                                )
                    if name == 'close_gripper' and value is not False:
                        arm = int(kw.get('arm', pos[0] if pos else 0))
                        diagnostic_state['grasp_closed'] = bool(
                            backend.check_object_in_hand(arm)
                        )
                    if (
                        args.diagnostic_retention_after_low_level_grasp
                        and name in ('close_gripper', 'lift_arm')
                    ):
                        arm = int(kw.get('arm', pos[0] if pos else 0))
                        if name == 'close_gripper' and value is not False:
                            detected = backend._detect_grasped_object(arm)
                            if detected is not None:
                                backend.prepare_grasp_retention(arm, str(detected))
                                retention_probe[arm] = str(detected)
                                entry['retention_probe_object'] = str(detected)
                        elif name == 'lift_arm' and value is not False:
                            detected = backend._detect_grasped_object(arm)
                            if detected is not None and detected == retention_probe[arm]:
                                entry['retention_established'] = (
                                    backend.establish_grasp_retention(arm, str(detected))
                                )
                    if name == 'get_env_observation':
                        import numpy as np
                        rgb=np.asarray(value[0])
                        entry['observation_quality']={'rgb_shape':list(rgb.shape),
                            'rgb_std':float(rgb.std()),'rgb_min':float(rgb.min()),
                            'rgb_max':float(rgb.max()),'sim_step':int(backend._sim_step_count)}
                    if isinstance(value, (bool, str, int, float, type(None))):
                        entry['result'] = value
                    elif isinstance(value, dict):
                        entry['result'] = {k: v for k, v in value.items() if isinstance(v, (bool, str, int, float, type(None)))}
                    return value
                except Exception as error:
                    entry['error'] = f'{type(error).__name__}: {error}'
                    raise
                finally:
                    entry['seconds'] = time.monotonic()-start-entry['start_seconds']
                    if name in ('close_gripper', 'open_gripper', 'grasp_object'):
                        entry['diagnostic_objects'] = object_states()
                    write_report()
            return call
        tools = {name: wrap(name, fn) for name, fn in session.bound_tools.functions().items()}
        if args.oracle:
            import oracle
            def oracle_event(label, value):
                report.setdefault('oracle_events', []).append({'label':label,'value':value})
                write_report()
                print('ORACLE',label,json.dumps(value),flush=True)
            oracle.install(backend, runner._task_module(args.task), tools, oracle_event)
            if args.diagnostic_accept_transfer_staging:
                import tools_common
                original_enter_room = tools_common.enter_room
                def accept_reached_transfer(room):
                    event_start = len(report.get('oracle_events', []))
                    if original_enter_room(room):
                        return True
                    events = report.get('oracle_events', [])[event_start:]
                    routes = [e['value']['route'] for e in events if e['label'] == 'oracle_room_route']
                    executions = [e['value']['result'] for e in events if e['label'] == 'oracle_room_route_execution']
                    staging_reached = bool(routes) and len(routes) == len(executions) and (
                        routes[-1].get('destination_room') == room
                        and all(r.get('success') for r in routes)
                        and all(r.get('requested_goal_reached') for r in executions)
                    )
                    if staging_reached:
                        oracle_event('oracle_transfer_staging_accepted', {'room':room, 'target_docking_still_required':True})
                    return staging_reached
                tools_common.enter_room = accept_reached_transfer
        try:
            report['manual_completed'] = bool(runner.run(args.task, tools))
            if (
                args.violent_handle_poke
                and args.direct_base_ram_on_blocked_poke
                and not diagnostic_state['direct_base_ram_done']
            ):
                violent_event = next(
                    (
                        item for item in reversed(report.get('oracle_events', []))
                        if item.get('label') == 'oracle_violent_handle_poke'
                    ),
                    None,
                )
                if violent_event is not None:
                    arm = int(violent_event['value']['arm'])
                    target = violent_event['value']['target']
                    diagnostic_state['direct_base_ram_done'] = True
                    report['direct_base_ram'] = direct_base_ram_toward_tcp(
                        (target, [0.0, 0.0, 0.0, 1.0]), arm
                    )
            if not backend.task_completed():
                backend._settle_robot(30)
        except ManualTaskCompleted:
            report['manual_completed'] = True
            report['stopped_on_success'] = True
        except ManualEpisodeTruncated as error:
            report['stopped_on_episode_timeout'] = True
            report['error'] = f'{type(error).__name__}: {error}'
        except Exception as error:
            report['error'] = f'{type(error).__name__}: {error}'
            traceback.print_exc()
        finally:
            report['execution_seconds'] = time.monotonic()-start
            report['task_success'] = bool(backend.task_completed())
            report['execution_end_sim_step'] = int(backend._sim_step_count)
            report['task_episode_length_s'] = float(backend.env.cfg.episode_length_s)
            report['execution_end_sim_seconds'] = (
                backend._sim_step_count*backend.get_sim_step_dt())
            report['execution_end_terminated'] = bool(backend._last_terminated)
            report['execution_end_truncated'] = bool(backend._last_truncated)
            if args.physics_contact_audit:
                report['physics_contact_audit'] = contact_audit
            report['final_objects'] = object_states()
            write_report()
            backend._record_frame()
            backend._update_step_result = old_update
            backend.finish_streaming_video_turn()
            report['videos'] = backend.finalize_streaming_video_capture(out/'videos')
            write_report()
            print('MANUAL_RESULT', json.dumps({k:v for k,v in report.items() if k not in ('tool_calls','videos')}), flush=True)
        return 0 if report['task_success'] else 1
    except Exception as error:
        # Kit shutdown can swallow an exception/SystemExit; persist fixture or
        # startup failures before closing it, just as for execution failures.
        report['error']=f'{type(error).__name__}: {error}'
        report['failure_phase']='startup_or_fixture'
        report['startup_seconds']=time.monotonic()-launch_start
        traceback.print_exc()
        if backend is not None and backend.has_streaming_video_capture():
            backend.finish_streaming_video_turn()
            report['videos']=backend.finalize_streaming_video_capture(out/'videos')
        write_report()
        return 1
    finally:
        if session:
            session.close()
        if backend:
            backend.close()
        launcher.app.close()


if __name__ == '__main__':
    raise SystemExit(main())
