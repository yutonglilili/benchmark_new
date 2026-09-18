#!/usr/bin/env python3
"""Real Isaac manual public-tool regression; no Agent or scored campaign.

Each case starts from reset and samples a fresh grasp. Videos include failed
actions. Ground-truth object state is recorded only as diagnostic evidence.
Use --seed-file to load an actual frozen seed USD; reset(seed=N) alone does
not select one of the benchmark's different scenes.
"""
from __future__ import annotations

import argparse
import faulthandler
import json
import math
import os
from pathlib import Path
import sys
import time
import traceback

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from test_grasp_object_diagnostic import GraspDiagnostic, _jsonable, _write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-file', required=True)
    parser.add_argument('--object-name', required=True)
    parser.add_argument('--target-name', default=None)
    parser.add_argument('--support-name', default='dining table')
    parser.add_argument('--seed-file')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--candidate-index', type=int, default=0)
    parser.add_argument('--place-clearance', type=float, default=.12)
    parser.add_argument('--keep-arm-extended', action='store_true',
                        help='For target placement, reposition without an empty-hand home pose.')
    parser.add_argument('--cases', nargs='+', default=['place_back', 'carry_place', 'reset_held', 'miss'])
    parser.add_argument('--approach', action='store_true')
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--service-config', default=str(ROOT/'configs/agent_tools/services_remote_models.yaml'))
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    args.enable_cameras = True
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ['LYT_OUTPUT_DIR'] = str(output)
    if args.seed_file:
        from robolab.benchmark import resolve_seed_scene
        scene = resolve_seed_scene(args.seed_file, args.seed)
        if scene is None:
            raise ValueError('manual regression expects a frozen schema-v2 seed')
        os.environ['ROBOLAB_TASK_SCENE_USD'] = str(scene)
    else:
        os.environ.pop('ROBOLAB_TASK_SCENE_USD', None)
    _write_json(output/'invocation.json', {**vars(args), 'scene_override': os.getenv('ROBOLAB_TASK_SCENE_USD')})
    faulthandler.enable()
    faulthandler.dump_traceback_later(180, repeat=True)
    print('MANUAL_STAGE launch_isaac', flush=True)
    launcher = AppLauncher(args)
    app = launcher.app
    backend = session = None
    reports = []
    try:
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs
        constants.set_output_dir(str(output))
        task_file = str(Path(args.task_file).resolve())
        print('MANUAL_STAGE register_scene', flush=True)
        task = load_task_from_file(task_file)
        generated = register_full_scene_envs(task=task_file, action_mode='joint_position', decimation=8, evaluation_mode='full')
        paths = task.object_prim_paths
        configure_lift2_runtime(generated[Path(task_file).stem], device=args.device,
            evaluation_mode='full', rendering_mode='performance',
            dynamic_object_names=tuple(paths), dynamic_object_prim_paths=tuple(paths.values()))
        print('MANUAL_STAGE create_runtime', flush=True)
        backend = IsaacLift2Runtime(enable_render=True)
        print('MANUAL_STAGE create_tools', flush=True)
        session = Lift2ToolSession.create(backend, tuple(task.agent_tools), output_dir=output,
            service_config=args.service_config, device=args.device, evaluation_mode='full')
        tools = dict(session.bound_tools.functions())
        for case_index, case in enumerate(args.cases):
            case_dir = output/f'{case_index:02d}_{case}'
            case_dir.mkdir()
            report = {'case': case, 'seed': args.seed, 'events': [], 'passed': False}
            reports.append(report)
            print(f'MANUAL_STAGE {case} reset', flush=True)
            backend.reset(seed=args.seed)
            session.begin_episode()
            diagnostic = GraspDiagnostic(backend, session, tools, case_dir, args.object_name, args.seed)
            # Record at a fixed simulated cadence, irrespective of tool nesting.
            backend.start_streaming_video_capture(case_dir/'spool', fps=5)
            backend.start_streaming_video_turn(0)
            old_update = backend._update_step_result
            def record_step(result):
                old_update(result)
                if backend._sim_step_count % 3 == 0:
                    backend._record_frame()
            backend._update_step_result = record_step
            backend._record_frame()

            def event(label, value=None):
                record = diagnostic.snapshot(label)
                def pack(item, key='value'):
                    if isinstance(item, np.ndarray) and item.size > 128:
                        path = case_dir/f'{label}_{key}.npz'
                        np.savez_compressed(path, data=item)
                        return {'array_file': str(path), 'shape': list(item.shape)}
                    if isinstance(item, dict):
                        return {k: pack(v, key+'_'+str(k)) for k, v in item.items()}
                    if isinstance(item, (list, tuple)):
                        return [pack(v, key+'_'+str(i)) for i, v in enumerate(item)]
                    return _jsonable(item)
                record['value'] = pack(value)
                record['retention'] = _jsonable(backend._grasp_retention)
                record['task_completed'] = backend.task_completed()
                report['events'].append(record)
                _write_json(case_dir/'progress.json', report)
                print(f'MANUAL_STAGE {case} {label}: {json.dumps(record["value"])[:1600]}', flush=True)

            def call(label, name, *pos, **kw):
                print(f'MANUAL_CALL {case} {label}', flush=True)
                started = time.monotonic()
                value = tools[name](*pos, **kw)
                event(label, {'result': value, 'wall_seconds': time.monotonic()-started})
                return value

            restore_hooks = None
            try:
                event('initial')
                if case == 'empty_close':
                    call('empty_close', 'close_gripper', arm=0)
                    if tools['check_object_in_hand'](arm=0) or backend._grasp_retention[0]:
                        raise AssertionError('empty gripper incorrectly owns an object')
                    call('empty_open', 'open_gripper', arm=0)
                    report['passed'] = True
                    continue
                if args.approach:
                    obj = call('observe_object', 'get_object_pose', args.object_name)
                    support = call('observe_support', 'get_object_pose', args.support_name)
                    if obj[3] is None or support[3] is None:
                        raise RuntimeError('perception did not locate the requested object/support')
                    goal = call('dock_pose', 'get_navigation_pose', support[3], obj[3])
                    nav = call('approach', 'navigate_to_pose', goal)
                    if not nav.get('success'):
                        raise RuntimeError('approach navigation failed')
                elif case == 'place_target':
                    obj = call('observe_object', 'get_object_pose', args.object_name)
                pregrasps, grasps = call('sample', 'sample_grasp_pose', args.object_name)
                pre = (np.array(pregrasps[args.candidate_index][0]), np.array(pregrasps[args.candidate_index][1]))
                grasp = (np.array(grasps[args.candidate_index][0]), np.array(grasps[args.candidate_index][1]))
                if case == 'miss':
                    pre[0][2] += 0.18
                    grasp[0][2] += 0.18
                restore_hooks = diagnostic._install_stage_hooks(pre, grasp)
                result = call('grasp', 'grasp_object', pre, grasp, args.object_name, arm=0)
                restore_hooks()
                restore_hooks = None
                report['grasp'] = result
                if case == 'miss':
                    report['passed'] = not result.get('success') and not backend._grasp_retention[0]
                    continue
                if not result.get('success') or not result.get('retention_established'):
                    raise RuntimeError('grasp did not establish verified retention')
                backend._settle_robot(30)
                event('hold_observe')
                if case == 'reset_held':
                    backend.finish_streaming_video_turn()
                    report['videos'] = backend.finalize_streaming_video_capture(case_dir/'videos')
                    backend._update_step_result = old_update
                    backend.reset(seed=args.seed)
                    event('after_reset')
                    from pxr import UsdPhysics
                    import omni.usd
                    stage = omni.usd.get_context().get_stage()
                    if stage.GetPrimAtPath('/World/envs/env_0/RoboLabGraspRetention_left').IsValid():
                        raise AssertionError('reset left a retention joint')
                    report['passed'] = not tools['check_object_in_hand'](arm=0)
                    continue
                if case == 'carry_place':
                    origin, _, yaw = tools['get_robot_position']()
                    origin_goal = np.array([origin[0], origin[1], yaw])
                    for i, delta in enumerate((-.20, -.20, -.20)):
                        nav = call(f'carry_back_{i}', 'navigate_relative', forward_m=delta)
                        if not nav.get('success'):
                            raise RuntimeError('carrying navigation failed')
                        if i == 0:
                            tucked = call('carry_tuck', 'goto_home_joint_position', arm=0)
                            # The tool reports a strict joint tolerance. For
                            # manual transport accept <= 0.03 rad from home;
                            # navigation still validates the measured full
                            # footprint, and the raw False remains recorded.
                            error = np.max(np.abs(backend.get_arm_joint_positions(0)-backend.get_home_arm_joint_positions(0)))
                            if not tucked and error > .03:
                                raise RuntimeError('carrying arm could not tuck')
                    for i, angle in enumerate((math.pi/4, -math.pi/4)):
                        nav = call(f'carry_turn_{i}', 'navigate_relative', delta_yaw=angle)
                        if not nav.get('success'):
                            raise RuntimeError('carrying turn failed')
                    nav = call('carry_return', 'navigate_to_pose', origin_goal)
                    if not nav.get('success'):
                        raise RuntimeError('return navigation failed')
                    if not tools['check_object_in_hand'](arm=0):
                        raise AssertionError('dropped during carrying')
                place_position = grasp[0].copy()
                place_position[2] += .025
                if case == 'place_target':
                    target = call('observe_target', 'get_object_pose', args.target_name)
                    if target[3] is None or len(target[3]) == 0:
                        raise RuntimeError('perception did not locate the placement target')
                    # Perception-derived centre; approach above the observed rim,
                    # then use explicit IK for the final contact/insertion move.
                    points = np.asarray(target[3])
                    place_position[:2] = np.median(points[:, :2], axis=0)
                    object_points = np.asarray(obj[3])
                    # A TCP above the rim does not imply the carried object's
                    # bottom clears it. Estimate that offset from the original
                    # observed cloud and selected grasp, preserving orientation.
                    tcp_to_bottom = float(grasp[0][2]-np.percentile(object_points[:, 2], 5))
                    place_position[2] = float(np.percentile(points[:, 2], 5)) + tcp_to_bottom + .03
                    above_target_z = float(np.percentile(points[:, 2], 95)) + tcp_to_bottom + args.place_clearance
                    event('placement_geometry', {'tcp_to_bottom_m': tcp_to_bottom,
                          'release_tcp_z': float(place_position[2]), 'approach_tcp_z': above_target_z})
                    # Reposition the base laterally toward the receiving box;
                    # asking the left arm alone to cross to the far right of
                    # the table is not a valid test of reachable placement.
                    if not args.keep_arm_extended:
                        call('place_tuck', 'goto_home_joint_position', arm=0)
                    current_tcp, _ = backend.get_tcp_pose_world(0)
                    _, _, yaw = tools['get_robot_position']()
                    lateral = float(np.dot(place_position[:2]-current_tcp[:2], [-math.sin(yaw), math.cos(yaw)]))
                    for i in range(max(1, int(math.ceil(abs(lateral)/.20)))):
                        amount = lateral/max(1, int(math.ceil(abs(lateral)/.20)))
                        nav = call(f'place_lateral_{i}', 'navigate_relative', lateral_m=amount)
                        if not nav.get('success'):
                            raise RuntimeError('lateral positioning for target failed')
                above = place_position.copy()
                above[2] += args.place_clearance
                if case == 'place_target':
                    above[2] = above_target_z
                    if not call('place_approach', 'move_hand', (above, grasp[1]), arm=0):
                        raise RuntimeError('place approach failed; see move_hand trace for planning versus execution failure')
                else:
                    # Returning to the source needs only the short descent
                    # along the already successful lift, not another upward
                    # excursion near the arm's upper workspace boundary.
                    above, quat = backend.get_tcp_pose_world(0)
                    above = np.asarray(above).copy()
                joints = call('place_ik', 'solve_ik', place_position, grasp[1][[3,0,1,2]], arm=0, include_lift=False)
                joint_reached = call('place_lower', 'move_to_joint_positions', joints, max_steps=200, settle_steps=5)
                measured, _ = backend.get_tcp_pose_world(0)
                error = float(np.linalg.norm(np.asarray(measured)-place_position))
                report['place_position_error_m'] = error
                if not joint_reached and error > .03:
                    raise RuntimeError(f'place lowering missed its Cartesian goal by {error:.3f}m')
                call('release', 'open_gripper', arm=0)
                if backend._grasp_retention[0] or tools['check_object_in_hand'](arm=0):
                    raise AssertionError('opening failed to release retention')
                if not backend.task_completed():
                    call('retreat', 'move_hand', (above, grasp[1]), arm=0)
                backend._settle_robot(45)
                event('placed_observe')
                final_object = diagnostic.stages[-1]['object']
                report['placed_speed_m_s'] = float(np.linalg.norm(final_object['linear_velocity_world']))
                initial_object = np.asarray(report['events'][0]['object']['position_world'])
                final_position = np.asarray(final_object['position_world'])
                report['placed_height_change_m'] = float(final_position[2]-initial_object[2])
                if case != 'place_target':
                    if abs(final_position[2]-initial_object[2]) > .05 or np.linalg.norm(final_position[:2]-initial_object[:2]) > .12:
                        raise AssertionError('object did not settle back at the source surface')
                elif not backend.task_completed():
                    raise AssertionError('target placement did not satisfy the actual task predicate')
                if report['placed_speed_m_s'] > .1:
                    raise AssertionError('released object is still moving')
                report['passed'] = True
                report['benchmark_task_completed'] = backend.task_completed()
            except Exception as error:
                report['error'] = f'{type(error).__name__}: {error}'
                traceback.print_exc()
            finally:
                if restore_hooks:
                    restore_hooks()
                backend._update_step_result = old_update
                report['diagnostic_stages'] = diagnostic.stages
                if 'videos' not in report:
                    backend._record_frame()
                    backend.finish_streaming_video_turn()
                    report['videos'] = backend.finalize_streaming_video_capture(case_dir/'videos')
                _write_json(case_dir/'report.json', report)
                _write_json(output/'summary.json', reports)
                print(f'MANUAL_RESULT {case} passed={report["passed"]} error={report.get("error")}', flush=True)
        return 0 if all(r['passed'] for r in reports) else 1
    finally:
        faulthandler.cancel_dump_traceback_later()
        if session:
            session.close()
        if backend:
            backend.close()
        app.close()


if __name__ == '__main__':
    raise SystemExit(main())
