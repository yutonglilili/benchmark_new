#!/usr/bin/env python3
"""Run one manual program on a frozen benchmark seed, with actual task verdict/video."""
from __future__ import annotations

import argparse
import ctypes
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


def main():
    # Load the environment's C++ runtime before Kit's plugins load the older
    # system copy (otherwise sqlite/ICU imports fail inside Kit extensions).
    cpp_runtime = Path(sys.prefix)/'lib/libstdc++.so.6'
    if cpp_runtime.exists():
        ctypes.CDLL(str(cpp_runtime), mode=ctypes.RTLD_GLOBAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--code-budget', type=float, default=180,
                        help='Stop issuing new tool calls after this wall time; an in-flight tool is allowed to return')
    parser.add_argument('--oracle', action='store_true', help='Use simulator geometry; exercise public motion tools without model services')
    parser.add_argument('--grasp-mode', choices=('atomic','ik'), default='atomic',
                        help='Oracle manual grasp path: grasp_object or explicit IK/joint/gripper/lift tools')
    parser.add_argument('--video-fps', type=int, default=15, choices=(5, 15))
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env', override=False)
    # Recording cadence is independent of physics dt and control decimation.
    os.environ['ROBOLAB_MOTION_CAMERA_PERIOD_S'] = str(1.0 / args.video_fps)
    os.environ['OMNI_KIT_ACCEPT_EULA'] = 'YES'
    os.environ['ACCEPT_EULA'] = 'Y'
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=False)
    manifest = ROOT / 'assets/optimized_sinle_skill_tasks_small' / (args.task[0].upper()+args.task[1:]) / 'seeds/manifest.json'
    from robolab.benchmark import resolve_seed_scene
    scene = resolve_seed_scene(manifest, args.seed)
    if scene is None:
        raise ValueError('Expected a frozen seed scene')
    os.environ['ROBOLAB_TASK_SCENE_USD'] = str(scene)
    os.environ['LYT_OUTPUT_DIR'] = str(out)
    os.environ['ROBOLAB_MANUAL_PROJECT_ROOT'] = str(ROOT)
    os.environ['ROBOLAB_MANUAL_GRASP_MODE'] = args.grasp_mode
    report = {'task': args.task, 'seed': args.seed, 'scene': str(scene), 'oracle':args.oracle,
              'grasp_mode':args.grasp_mode,
              'manual_completed': False, 'task_success': False, 'tool_calls': []}
    def write_report():
        (out/'report.json').write_text(json.dumps(report, indent=2, default=str)+'\n')
    write_report()
    source_dir = out/'manual_source'
    source_dir.mkdir(exist_ok=True)
    for filename in ('runner.py', 'tools_common.py', 'oracle.py', args.task+'.py'):
        shutil.copy2(ROOT/'manual_codes/single_skill'/filename, source_dir/filename)
    for relative in ('robolab/core/runtime/isaac_lift2.py', 'robolab/core/capabilities/lift2.py',
                     'robolab/tasks/single_skill_tasks/_usd_joint.py'):
        snapshot=out/'runtime_source'/relative
        snapshot.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/relative,snapshot)
    # Execute the archived snapshot, independent of later local policy edits.
    sys.path.insert(0, str(source_dir))
    args.enable_cameras = True
    launch_start = time.monotonic()
    launcher = AppLauncher(args)
    backend = session = None
    try:
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs
        import runner
        constants.set_output_dir(str(out))
        task_file = ROOT/'robolab/tasks/single_skill_tasks'/f'{args.task}.py'
        task = load_task_from_file(str(task_file))
        generated = register_full_scene_envs(task=str(task_file), action_mode='joint_position', decimation=8, evaluation_mode='full')
        if args.oracle:
            # IsaacLab disables scene queries by default in headless runs.
            # The privileged cabinet corridor diagnostic needs real ray hits.
            class OracleEnvCfg(generated[args.task]):
                def __init__(self):
                    super().__init__()
                    self.sim.enable_scene_query_support = True
            generated[args.task] = OracleEnvCfg
        paths = task.object_prim_paths
        configure_lift2_runtime(generated[args.task], device=args.device, evaluation_mode='full',
            rendering_mode='performance', dynamic_object_names=tuple(paths), dynamic_object_prim_paths=tuple(paths.values()))
        backend = IsaacLift2Runtime(enable_render=True)
        session = Lift2ToolSession.create(backend, tuple(task.agent_tools), output_dir=out,
            service_config=str(ROOT/'configs/agent_tools/services_remote_models.yaml'), device=args.device, evaluation_mode='full')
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
                except Exception as error:
                    states[name] = {'error':str(error)}
            return states
        report['initial_objects'] = object_states()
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
        def capture_step(result):
            old_update(result)
            stride=max(1,round(1.0/(args.video_fps*backend.get_sim_step_dt())))
            if backend._sim_step_count % stride == 0:
                backend._record_frame()
        backend._update_step_result = capture_step
        backend._record_frame()
        report['startup_seconds'] = time.monotonic()-launch_start
        start = time.monotonic()
        def wrap(name, function):
            def call(*pos, **kw):
                if backend.task_completed():
                    raise ManualTaskCompleted()
                if time.monotonic()-start > args.code_budget:
                    raise TimeoutError('Manual diagnostic code budget exhausted')
                entry = {'tool': name, 'start_seconds': time.monotonic()-start}
                report['tool_calls'].append(entry)
                print('MANUAL_CALL', name, flush=True)
                try:
                    value = function(*pos, **kw)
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
        try:
            report['manual_completed'] = bool(runner.run(args.task, tools))
            if not backend.task_completed():
                backend._settle_robot(30)
        except ManualTaskCompleted:
            report['manual_completed'] = True
            report['stopped_on_success'] = True
        except Exception as error:
            report['error'] = f'{type(error).__name__}: {error}'
            traceback.print_exc()
        finally:
            report['execution_seconds'] = time.monotonic()-start
            report['task_success'] = bool(backend.task_completed())
            report['final_objects'] = object_states()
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
