"""Execute saved rounds once in one scene, without generation or visual queries."""
import json
import os
import time
from pathlib import Path

from capx.envs import trial as native
from capx.utils.launch_utils import TrialSummary
from robolab.benchmark.capx_replay import load_replay
from capx.envs.phase_budget import PhaseTimeout, phase_budget
from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress, flush_progress


def finalize_trajectory(env, output):
    """Export the final recorder buffer without advancing or resetting physics."""
    backend = getattr(env.low_level_env, '_backend', None)
    simulation = getattr(backend, 'env', None)
    recorder = getattr(simulation, 'recorder_manager', None)
    if recorder is None:
        return
    recorder.export_episodes()
    (output/'trajectory_finalization.json').write_text(json.dumps({
        'exported_at': time.time(), 'status': 'exported' if (output/'data.hdf5').exists() else 'missing',
        'hdf5_exists': (output/'data.hdf5').exists(),
    }, indent=2))


def run(env, trial, args, config, multi_turn_prompt, partial_artifacts=None):
    plan = load_replay(os.environ['CAPX_REPLAY_SOURCE'])
    output = Path(config['output_dir'])
    output.mkdir(parents=True, exist_ok=True)
    (output/'replay_manifest.json').write_text(json.dumps(plan, indent=2))
    configure_progress(output, trial=trial, round=0, phase='reset', replay_source=plan['source'])
    obs, _ = env.reset(options={'trial': trial}, seed=trial)
    arm_timeout = config.get('_arm_trial_timeout')
    if arm_timeout is not None:
        arm_timeout()
    backend = getattr(env.low_level_env, '_backend', None)
    recorder = getattr(getattr(backend, 'env', None), 'recorder_manager', None)
    if recorder is not None and hasattr(recorder, 'set_episode_index'):
        # Short episodes never auto-flush: explicitly arm their final export.
        recorder.set_episode_index(0)
    recording = config['record_video'] and hasattr(env, 'get_video_frame_count')
    if recording and hasattr(env, 'start_streaming_video_capture'):
        env.start_streaming_video_capture(str(output/'.video_spool'), retain_turn_frames=False, fps=30)
    if recording and hasattr(env, 'enable_video_capture'):
        env.enable_video_capture(True, clear=True, wrist_camera=False)
    rows, codes, metadata, responses, frames = [], [], [], [], []
    info = dict(sandbox_rc=0, stdout='', stderr='', task_completed=False)
    reward = 0.
    terminated = truncated = False
    def persist():
        (output/'replay_rounds.json').write_text(json.dumps(rows, indent=2))
    for saved in plan['rounds']:
        index = saved['round']
        row = dict(round=index, original_status=saved['original_status'], code_sha256=saved['code_sha256'])
        rows.append(row)
        if saved['original_status']=='generation_timeout':
            row['status']='skipped_original_generation_timeout'
            persist()
            continue
        if saved['original_status']=='finish':
            reward = env.compute_reward()
            terminated = bool(env.low_level_env.task_completed())
            info['task_completed'] = terminated
            row['status']='original_finish'
            flush_progress(round=index, phase='finish')
            persist()
            break
        code = saved['code']
        codes.append(code)
        metadata.append({'generation':index-1,'regenerated':len(codes)>1})
        responses.append({'round':index,'code_blocks':[code],'decision':'fixed_code_replay'})
        frame_start = env.get_video_frame_count() if recording else 0
        if recording and hasattr(env, 'start_streaming_video_turn'):
            env.start_streaming_video_turn(index-1)
        row.update(started_at=time.time(), status='running')
        flush_progress(round=index, phase='execution')
        persist()
        try:
            with phase_budget('execution', plan['execution_seconds'], index):
                obs, reward, terminated, truncated, info = env.step(code)
            row['status']='executed'
        except PhaseTimeout as exc:
            obs = env._get_observation()
            reward = env.compute_reward()
            terminated = bool(env.low_level_env.task_completed())
            info = dict(sandbox_rc=1, stdout='', stderr=str(exc), task_completed=terminated)
            row['status']='execution_timeout'
        finally:
            row['ended_at']=time.time()
            row['info']=dict(info)
            flush_progress(round=index, phase=row['status'])
            if recording and hasattr(env, 'finish_streaming_video_turn'):
                env.finish_streaming_video_turn()
            if recording: frames.append((frame_start, env.get_video_frame_count()))
            persist()
        if native._task_execution_finished(info, reward, terminated) or truncated:
            break
    code = native._annotate_code_blocks(codes, metadata)
    log = native._build_log_lines(code, info, reward, terminated, truncated, max(0,len(codes)-1), 0, len(codes))
    path = native._save_trial_artifacts(config, trial, info['sandbox_rc'], reward, info.get('task_completed',False),
                                       code, '', responses, log, [])
    if recording and frames:
        native._save_turn_and_combined_videos(env, config, trial, info, reward, frames)
    finalize_trajectory(env, output)
    flush_progress(phase='replay_finished')
    persist()
    return TrialSummary(trial=trial, success=info['sandbox_rc']==0, reward=reward,
        terminated=terminated, truncated=truncated, sandbox_rc=info['sandbox_rc'], log='\n'.join(log),
        task_completed=info.get('task_completed',False), code_path=path,
        num_regenerations=max(0,len(codes)-1), num_finishes=0, num_code_blocks=len(codes), attempts=1)
