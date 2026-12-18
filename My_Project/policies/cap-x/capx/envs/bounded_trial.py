"""Continuous-scene CAP-X protocol with one outer trial budget."""
import copy
import json
import os
import time
from pathlib import Path

from capx.envs import trial as native
from capx.utils.launch_utils import TrialSummary
from capx.llm.client import ModelQueryArgs
from capx.envs.phase_budget import PhaseTimeout, phase_budget
from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress, flush_progress


def run(env, trial, args, config, multi_turn_prompt, partial_artifacts=None):
    # The only phase-independent limits are the model request timeout and the
    # outer trial watchdog.  Generation and execution must share that trial
    # budget instead of introducing hidden per-phase deadlines.
    generation_seconds = None
    initial_generation_seconds = None
    execution_seconds = None
    limit = int(os.environ.get('CAPX_MAX_CODE_ROUNDS', '10'))
    if not 1 <= limit <= 10:
        raise ValueError('invalid bounded CAP-X protocol')
    output = Path(config['output_dir']); output.mkdir(parents=True, exist_ok=True)
    configure_progress(output, trial=trial, round=0, phase='reset')
    started = time.time()
    obs, _ = env.reset(options={'trial': trial}, seed=trial)
    arm_timeout = config.get('_arm_trial_timeout')
    if arm_timeout is not None:
        arm_timeout()
    if partial_artifacts is not None:
        partial_artifacts['trial_started_at'] = started
    backend = getattr(env.low_level_env, '_backend', None)
    recorder = getattr(getattr(backend, 'env', None), 'recorder_manager', None)
    if recorder is not None and hasattr(recorder, 'set_episode_index'):
        recorder.set_episode_index(0)
    obs['full_prompt'] = copy.deepcopy(obs['full_prompt'])
    native._patch_libero_goal(env, obs)
    use_video_diff = config.get('use_video_differencing', False)
    if use_video_diff or config.get('use_wrist_camera', False):
        raise ValueError('bounded protocol currently supports the tested image-differencing profile')
    if config['record_video'] and hasattr(env, 'start_streaming_video_capture'):
        env.start_streaming_video_capture(str(output/'.video_spool'), retain_turn_frames=False,
                                          fps=getattr(backend, "motion_video_fps", 30))
    if config['record_video'] and hasattr(env, 'enable_video_capture'):
        env.enable_video_capture(True, clear=True, wrist_camera=True)
    recording = config['record_video'] and hasattr(env, 'get_video_frame_count')
    visual_args = ModelQueryArgs(model=args.visual_differencing_model,
        server_url=args.visual_differencing_model_server_url, api_key=args.visual_differencing_model_api_key,
        max_tokens=args.max_tokens, temperature=args.temperature, reasoning_effort=args.reasoning_effort, debug=args.debug)
    images, history, description = [], [], ''
    codes, metadata, responses, stderr_history, frames, ensembles, rounds = [], [], [], [], [], [], []
    info = {'sandbox_rc': 0, 'stdout': '', 'stderr': '', 'task_completed': False}
    reward = 0.; terminated = truncated = False
    initial_ensemble = None; raw_code = ''; regenerations = finishes = 0
    initial_ready = False
    from robolab.benchmark.capx_execution_timing import ExecutionTiming
    timing = ExecutionTiming(trial, root=output / 'timing')

    def persist():
        latest = rounds[-1] if rounds else {}
        flush_progress(round=latest.get('round', 0), phase=latest.get('status',
                       'execution' if 'execution_started_at' in latest else 'generation'))
        (output/'bounded_rounds.json').write_text(json.dumps({'protocol': 'continuous_scene_v1',
            'max_rounds': limit, 'generation_seconds': generation_seconds, 'initial_generation_seconds': initial_generation_seconds, 'execution_seconds': execution_seconds,
            'rounds': rounds, 'attempts': 1, 'elapsed_seconds': time.time()-started}, indent=2))

    for index in range(1, limit+1):
        row = {'round': index, 'started_at': time.time(), 'generation_budget_seconds': initial_generation_seconds if index == 1 else generation_seconds}; rounds.append(row); persist()
        generation_clock = None
        def record_generation_clock():
            if generation_clock is not None:
                row['generation_active_seconds'] = generation_clock.snapshot()['used_seconds']
                row['generation_excluded_seconds'] = max(0., time.time()-row['started_at']-row['generation_active_seconds'])
        generation_started = time.perf_counter()
        timing.record('generation_start', kind='initial' if index == 1 else 'regeneration',
                      generation=index - 1, started_at=time.time())
        try:
            with phase_budget('generation', row['generation_budget_seconds'], index) as generation_clock:
                if not initial_ready:
                    images, history, description = native._capture_initial_visual_feedback(env, obs, config, args, visual_args)
                    initial_ready = True
                if not codes:
                    if config.get('use_oracle_code'):
                        raw_code, reasoning, ensemble = env.oracle_code, None, None
                    else:
                        raw_code, reasoning, ensemble = native._query_initial_code(args, config, obs)
                    decision, new_code, prompt = 'regenerate', raw_code, obs['full_prompt']
                    initial_ensemble = ensemble
                else:
                    decision, new_code, reasoning, ensemble, prompt = native._handle_multi_turn_step(
                        env, obs, args, config, visual_args, multi_turn_prompt, codes, len(codes), info,
                        description, images, history, stderr_history,
                        turn_frames=None, wrist_turn_frames=None, wrist_base64_history=None)
                if decision not in ('regenerate', 'finish'):
                    raise ValueError(f'unsupported CAP-X decision: {decision}')
                if decision == 'regenerate':
                    # A returned program may have several fenced blocks; they are
                    # one generated code and share one execution deadline.
                    code = '\n\n'.join(native._extract_code(new_code))
                    if not code.strip(): raise ValueError('empty generated program')
            row['generation_ended_at'] = time.time()
            record_generation_clock()
            timing.record('generation_end', kind='initial' if index == 1 else 'regeneration',
                          generation=index - 1, status='delivered',
                          duration_s=time.perf_counter() - generation_started,
                          ended_at=time.time(), decision=decision)
        except (PhaseTimeout, TimeoutError) as exc:
            record_generation_clock()
            timing.record('generation_end', kind='initial' if index == 1 else 'regeneration',
                          generation=index - 1, status='timeout',
                          duration_s=time.perf_counter() - generation_started,
                          ended_at=time.time(), error=str(exc))
            row.update(status='generation_timeout', error=str(exc)); persist()
            info['stderr'] = str(exc)
            responses.append({'round': index, 'decision': 'generation_timeout', 'error': str(exc)})
            continue
        if decision == 'finish':
            finishes += 1
            reward = env.compute_reward()
            info['task_completed'] = bool(env.low_level_env.task_completed())
            terminated = info['task_completed']
            row['status'] = 'finish'; responses.append({'round': index, 'decision': 'finish', 'reasoning': reasoning})
            persist(); break
        if codes: regenerations += 1
        codes.append(code); metadata.append({'generation': index-1, 'regenerated': len(codes)>1})
        timing.record('code_delivered', generation=index - 1,
                      kind='initial' if len(codes) == 1 else 'regeneration',
                      code_blocks=1)
        responses.append({'round': index, 'code_blocks': [code], 'decision': 'initial' if len(codes)==1 else 'regenerate',
                          'reasoning': reasoning, 'multi_turn_prompt': prompt})
        if ensemble is not None and len(codes)>1: ensembles.append(ensemble)
        frame_start = env.get_video_frame_count() if recording else 0
        if recording and hasattr(env, 'start_streaming_video_turn'): env.start_streaming_video_turn(index-1)
        row['execution_started_at'] = time.time(); persist()
        try:
            with phase_budget('execution', execution_seconds, index):
                if timing is None: obs, reward, terminated, truncated, info = env.step(code)
                else: obs, reward, terminated, truncated, info = timing.step(env, code, len(codes), index-1)
            row['status'] = 'executed'
        except PhaseTimeout as exc:
            # The synchronous call has unwound. No scene reset or movement is
            # issued here; query the current scene through the normal adapter.
            obs = env._get_observation()
            reward = env.compute_reward()
            terminated = bool(env.low_level_env.task_completed())
            info = {'sandbox_rc': 1, 'stdout': '', 'stderr': str(exc), 'task_completed': terminated}
            row['status'] = 'execution_timeout'
        finally:
            row['execution_ended_at'] = time.time()
            if recording and hasattr(env, 'finish_streaming_video_turn'): env.finish_streaming_video_turn()
            if recording: frames.append((frame_start, env.get_video_frame_count()))
            persist()
        if native._task_execution_finished(info, reward, terminated) or truncated: break
        if config.get('use_oracle_code') or not multi_turn_prompt: break

    final_code = native._annotate_code_blocks(codes, metadata)
    log = native._build_log_lines(final_code, info, reward, terminated, truncated, regenerations, finishes, len(codes))
    code_path = native._save_trial_artifacts(config, trial, info['sandbox_rc'], reward, info.get('task_completed',False),
        final_code, raw_code, responses, log, images, ensemble_data=initial_ensemble, multiturn_ensemble_data=ensembles)
    if recording and frames: native._save_turn_and_combined_videos(env, config, trial, info, reward, frames)
    else: native._save_trial_video(env, config, trial, info, reward, len(codes))
    persist()
    from capx.envs.replay_trial import finalize_trajectory
    finalize_trajectory(env, output)
    flush_progress(phase='trial_finished')
    timing.trial_end(
        time.time() - started, 'completed', trial=trial,
        num_regenerations=regenerations, num_code_blocks=len(codes),
        reward=float(reward), task_completed=bool(info.get('task_completed', False)),
    )
    if partial_artifacts is not None: partial_artifacts['trial_video_saved'] = True
    return TrialSummary(trial=trial, success=info['sandbox_rc']==0, reward=reward, terminated=terminated,
        truncated=truncated, sandbox_rc=info['sandbox_rc'], log='\n'.join(log), task_completed=info.get('task_completed',False),
        code_path=code_path, num_regenerations=regenerations, num_finishes=finishes, num_code_blocks=len(codes), attempts=1)
