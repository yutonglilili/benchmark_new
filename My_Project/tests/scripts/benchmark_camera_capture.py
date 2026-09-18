#!/usr/bin/env python3
"""Controlled Isaac camera/recording benchmark, without model calls.

Same scene, seed, fixed 120 Hz physics / 15 Hz control, identical commanded
arm motion, warm reset before every block. Overrides exist only in this script.
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--external-height', type=int, choices=[360, 720], required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--steps', type=int, default=90)
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    args.enable_cameras = True
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ['LYT_OUTPUT_DIR'] = str(output)
    os.environ.pop('ROBOLAB_TASK_SCENE_USD', None)
    start = time.perf_counter()
    launcher = AppLauncher(args)
    backend = None
    try:
        import numpy as np
        import torch
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.registrations.full_scene import register_full_scene_envs
        task = str(ROOT/'robolab/tasks/single_skill_tasks/task_05_coke_opened_basket.py')
        generated = register_full_scene_envs(task=task, action_mode='joint_position',
                                             decimation=8, evaluation_mode='full')
        original_cfg = generated[Path(task).stem]
        def camera_cfg():
            cfg = original_cfg()
            for name in ('over_shoulder_left_camera', 'egocentric_mirrored_camera'):
                camera = getattr(cfg.scene, name)
                camera.height = args.external_height
                camera.width = args.external_height*16//9
            return cfg
        configure_lift2_runtime(camera_cfg, device=args.device, evaluation_mode='full',
                                rendering_mode='performance')
        backend = IsaacLift2Runtime(enable_render=True)
        startup = time.perf_counter()-start
        cameras = {n:s for n,s in backend.env.scene.sensors.items()
                   if hasattr(s.cfg, 'data_types')}
        counters = {'renders':0, 'updates':{n:0 for n in cameras}, 'record_s':0.0}
        original_render = backend.env.sim.render
        def render(*a, **kw):
            counters['renders'] += 1
            return original_render(*a, **kw)
        backend.env.sim.render = render
        for name, sensor in cameras.items():
            original = sensor._update_buffers_impl
            def update(*a, _name=name, _original=original, **kw):
                counters['updates'][_name] += 1
                return _original(*a, **kw)
            sensor._update_buffers_impl = update
        report = {'invocation':vars(args), 'startup_wall_s':startup,
                  'step_dt':backend.env.step_dt, 'physics_dt':backend.env.cfg.sim.dt,
                  'cameras':{n:{'width':s.cfg.width,'height':s.cfg.height,
                                'update_period':s.cfg.update_period} for n,s in cameras.items()},
                  'blocks':[]}
        # Reversed second repetition limits one-way cache/warmup bias.
        profiles = [('low5',5,.4), ('high15',15,1/15), ('no_video',0,.4)]
        for index, (name,fps,period) in enumerate(profiles + list(reversed(profiles))):
            backend.reset(seed=1)
            backend._settle_robot(15)
            destination = output/f'{index:02d}_{name}'
            backend._base_motion_camera_period_s = period
            backend._base_motion_video_stride = max(1,round(period/backend.env.step_dt))
            backend._record_frames = False
            if fps:
                backend.start_streaming_video_capture(destination/'spool',fps=fps)
                backend.start_streaming_video_turn(0)
            counters['renders'] = 0
            counters['updates'] = {n:0 for n in cameras}
            counters['record_s'] = 0.0
            before = backend._sim_step_count
            home = backend.get_arm_joint_positions(0).copy()
            arm_slice = backend._term_slice(backend.schema.arm_term('left'),6)
            backend._begin_base_motion_camera_throttle()
            torch.cuda.synchronize()
            begin = time.perf_counter()
            frames = 0
            for step in range(args.steps):
                target = home.copy()
                target[0] += .12*math.sin(2*math.pi*(step+1)/args.steps)
                backend._action[:,arm_slice] = torch.as_tensor(target,device=backend.env.device,dtype=torch.float32)
                backend._step_once()
                if fps and (step+1) % round(15/fps) == 0:
                    stamp = time.perf_counter()
                    backend._record_frame()
                    counters['record_s'] += time.perf_counter()-stamp
                    frames += 1
            torch.cuda.synchronize()
            wall = time.perf_counter()-begin
            backend._end_base_motion_camera_throttle()
            count = backend._sim_step_count-before
            if count != args.steps:
                raise RuntimeError(f'benchmark stopped early: {count}/{args.steps}')
            finalize = time.perf_counter()
            if fps:
                backend.finish_streaming_video_turn()
                backend.finalize_streaming_video_capture(destination/'videos')
            final_s = time.perf_counter()-finalize
            item = {'profile':name,'steps':count,'frames':frames,'wall_s':wall,
                    'sim_s':count*backend.env.step_dt,'rtf':count*backend.env.step_dt/wall,
                    'finalize_s':final_s, 'render_calls':counters['renders'],
                    'camera_updates':dict(counters['updates']), 'record_calls_wall_s':counters['record_s'],
                    'final_arm':backend.get_arm_joint_positions(0).tolist()}
            report['blocks'].append(item)
            (output/'report.json').write_text(json.dumps(report,indent=2))
            print('BENCH_RESULT '+json.dumps(item),flush=True)
        return 0
    finally:
        if backend: backend.close()
        launcher.app.close()


if __name__ == '__main__':
    raise SystemExit(main())
