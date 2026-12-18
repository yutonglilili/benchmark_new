"""Architecture-neutral provenance for the actual Lift2 simulator settings.

Read configuration only: never query contact data, step physics, or capture RGB-D.
"""
from __future__ import annotations

import os

SHARED_LIFT2_RUNTIME_REVISION = '2026-12-19-lift2-motion-v7'


def runtime_contract(backend, *, evaluation_mode: str) -> dict:
    env = getattr(backend, 'env', None)
    cfg = getattr(env, 'cfg', None)
    sim = getattr(cfg, 'sim', None)
    scene = getattr(env, 'scene', None)
    sensors = getattr(scene, 'sensors', {})
    sensor_settings = {}
    for name, sensor in sorted(sensors.items()):
        sensor_cfg = getattr(sensor, 'cfg', None)
        sensor_settings[name] = {
            key: getattr(sensor_cfg, key)
            for key in ('update_period', 'history_length', 'height', 'width', 'data_types')
            if hasattr(sensor_cfg, key)
        }
    robot = getattr(getattr(cfg, 'scene', None), 'robot', None)
    actuators = getattr(robot, 'actuators', {}) or {}
    return {
        'schema_version': 1,
        'shared_runtime_revision': SHARED_LIFT2_RUNTIME_REVISION,
        'evaluation_mode': evaluation_mode,
        'physics_dt': getattr(sim, 'dt', None),
        'decimation': getattr(cfg, 'decimation', None),
        'render_interval': getattr(sim, 'render_interval', None),
        'use_fabric': getattr(sim, 'use_fabric', None),
        'num_envs': getattr(env, 'num_envs', None),
        'sensors': sensor_settings,
        'warp_cache_path': os.environ.get('WARP_CACHE_PATH'),
        'gripper_drives': {
            name: {key: getattr(actuators[name], key, None)
                   for key in ('effort_limit_sim', 'velocity_limit_sim', 'stiffness', 'damping')}
            for name in ('left_gripper', 'right_gripper') if name in actuators
        },
        'motion_camera_period_s': getattr(backend, '_base_motion_camera_period_s', None),
        'fixed_navigation_models_preloaded': getattr(backend, '_agent_navigation_footprint_model', None) is not None,
        'python_hash_seed': os.environ.get('PYTHONHASHSEED'),
        'episode_state_policy': 'clear_search_cache_and_reset_curobo_samplers',
        # This describes launch intent, not a claim that a live server accepted it.
        'mps_configured': bool(os.environ.get('CUDA_MPS_PIPE_DIRECTORY')),
        'cpu_thread_environment': {key: os.environ.get(key) for key in (
            'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
            'NUMEXPR_NUM_THREADS', 'PXR_WORK_THREAD_LIMIT', 'OPENCV_FOR_THREADS_NUM',
            'CUDA_MPS_ACTIVE_THREAD_PERCENTAGE',
        )},
    }
