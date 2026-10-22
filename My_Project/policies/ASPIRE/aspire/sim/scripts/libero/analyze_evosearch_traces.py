# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""
analyze_evosearch_traces.py

Post-eval analysis for a Evolutionary Search iteration directory.
Reports gripper, IK, segmentation, and motion signals across success vs failure
trials for each candidate. Task-agnostic: signals are derived from function names
present in the trace rather than assuming a fixed call-index structure.

Usage:
    python3 scripts/libero/analyze_evosearch_traces.py --iter-dir outputs/claude_evosearch/.../iter_01
    python3 scripts/libero/analyze_evosearch_traces.py --iter-dir ... --candidate candidate_F
    python3 scripts/libero/analyze_evosearch_traces.py --iter-dir ... --summary-only
"""
import argparse
import json
from pathlib import Path
import numpy as np


def lift2_motion_target(feedback):
    """World gripper-center target, including IK's requested-EEF-frame offset."""
    target = feedback.get('target_tcp_world', feedback.get('target_world'))
    if not isinstance(target, dict):
        return None
    position = np.asarray(target['xyz_m'], dtype=float)
    if feedback.get('phase') == 'solve_ik':
        offset = np.asarray(feedback['offset_translation_m'], dtype=float)
        quaternion = np.asarray(target['quaternion_wxyz'], dtype=float)
        quaternion /= np.linalg.norm(quaternion)
        w, vector = quaternion[0], quaternion[1:]
        # Rotate the EEF-local offset into world coordinates, then subtract it,
        # exactly as solve_lift2_ik_world does in the robot-base frame.
        rotated = (2 * np.dot(vector, offset) * vector
                   + (w * w - np.dot(vector, vector)) * offset
                   + 2 * w * np.cross(vector, offset))
        position = position - rotated
    return position.tolist()


def lift2_signals(root: Path):
    """Read public operation records, retaining frame and unit distinctions."""
    from collections import Counter, defaultdict, deque
    calls, failures = Counter(), []
    signals = {'ik_failures': 0, 'segmentation_calls': 0, 'empty_segmentations': 0,
               'segmentation_rejections': 0, 'grippers': [], 'records': [],
               'motions': [], 'segmentation_prompts': set()}
    for index in sorted(root.rglob('evidence-index.jsonl')):
        planned_targets = {}
        for line in index.read_text().splitlines():
            entry = json.loads(line)
            path = index.parent / entry['manifest']
            event = json.loads(path.read_text())
            signals['records'].append(str(path))
            name, result = event['public_name'], event.get('result')
            calls[name] += 1
            failure = event.get('status') not in (None, 'completed') or result is False or event.get('exception')
            if isinstance(result, dict):
                failure = failure or result.get('success') is False
            if failure:
                failures.append({'function': name, 'status': event.get('status'),
                    'failure_code': event.get('failure_code'), 'result': result,
                    'exception': event.get('exception'), 'record': str(path)})
            ik_failures = sum(item.get('phase') == 'solve_ik' and item.get('status') == 'exception'
                              for item in event.get('capability_events', []))
            if name == 'solve_ik' and (result is None or failure):
                ik_failures = max(1, ik_failures)
            signals['ik_failures'] += ik_failures
            # Composite Lift2 tools perform perception internally. Count the
            # actual service events once, including those from direct tools.
            for feedback in event.get('capability_events', []):
                if feedback.get('phase') in ('sam3_text_segmentation', 'sam3_point_segmentation'):
                    signals['segmentation_calls'] += 1
                    signals['empty_segmentations'] += feedback['detection_count'] == 0
                    if feedback.get('prompt') is not None:
                        signals['segmentation_prompts'].add(feedback['prompt'])
                # Use the consumer's actual threshold decision, not the
                # segmentation debug overlay's default acceptance threshold.
                signals['segmentation_rejections'] += feedback.get('status') == 'sam3_below_threshold'
            before = event.get('state_before', {}).get('arms', {})
            after = event.get('state_after', {}).get('arms', {})
            for arm, observed in after.items():
                prior = before.get(arm, {})
                if name in ('close_gripper', 'open_gripper', 'grasp_object', 'lift_arm'):
                    signals['grippers'].append({'function': name, 'arm': arm,
                        'before': prior.get('gripper'), 'after': observed.get('gripper'), 'record': str(path)})
                start = prior.get('tcp_world', {}).get('xyz_m')
                end = observed.get('tcp_world', {}).get('xyz_m')
                if start is not None and end is not None and name not in (
                        'get_env_observation', 'get_current_eef_pose', 'get_robot_relative_eef_pose'):
                    displacement = float(np.linalg.norm(np.asarray(end) - np.asarray(start)))
                    if displacement > 0 or name in ('move_hand', 'move_to_joint_positions', 'lift_arm'):
                        signals['motions'].append({'function': name, 'arm': arm,
                            'displacement_m': displacement, 'actual_world': end, 'record': str(path)})
            phase_states = defaultdict(deque)
            for snapshot in event.get('during', []):
                phase_states[(snapshot['phase'], snapshot['phase_name'])].append(snapshot['details'])
            targets = {}

            def measure_target(arm, state, phase):
                requested = targets.pop(arm, None)
                actual = state.get('arms', {}).get(arm, {}).get('tcp_world', {}).get('xyz_m')
                if requested is not None and actual is not None:
                    signals['motions'].append({'function': name, 'arm': arm, 'phase': phase,
                        'target_world': requested, 'actual_world': actual,
                        'target_error_m': float(np.linalg.norm(np.asarray(requested) - np.asarray(actual))),
                        'record': str(path)})

            for feedback in event.get('capability_events', []):
                # These are observed Lift2 outcomes, not guessed Franka thresholds.
                outcome = {key: value for key, value in feedback.items() if key in {
                    'phase', 'phase_name', 'arm', 'runtime_result', 'success', 'reached',
                    'failure_phase', 'failure_code', 'error', 'target_tcp_world',
                    'target_world', 'final_tcp_world', 'contact_at_grasp', 'object_in_hand',
                    'contact_after_lift', 'object_retained', 'requested_goal_reached'}}
                if any(outcome.get(key) is False for key in ('runtime_result', 'success', 'reached', 'requested_goal_reached')):
                    failures.append({'function': name, 'feedback': outcome, 'record': str(path)})
                target = lift2_motion_target(feedback)
                arm = str(feedback.get('arm', event.get('state_after', {}).get('selected_arm', 0)))
                if name == 'solve_ik' and target is not None and isinstance(feedback.get('solution_rad'), list):
                    planned_targets.setdefault(tuple(feedback['solution_rad']), {})[arm] = target
                if event.get('side_effect') == 'robot_motion':
                    if name == 'move_to_joint_positions' and feedback.get('phase') == 'joint_execution':
                        # Planning can explore several IK solutions or revisit an
                        # older one. Only the executed joint vector identifies
                        # its Cartesian goal; unrelated commands have no such goal.
                        targets.update(planned_targets.get(tuple(feedback['target_rad']), {}))
                    if target is not None:
                        targets[arm] = target
                    phase = feedback.get('phase_name') or feedback.get('phase')
                    snapshots = phase_states[(feedback.get('phase'), phase)]
                    if snapshots and feedback.get('phase') == 'grasp_phase':
                        # Composite tools move several times. Compare each goal
                        # with that phase's measurement, never the final lift pose.
                        # The carriage-only substep is not completion of the full
                        # post-grasp TCP goal; grasp_phase records that boundary.
                        snapshot = snapshots.popleft()
                        measure_target(arm, snapshot.get('robot_state', {}), phase)
            if not event.get('during'):
                # Atomic motion tools have only a terminal observation. Repeated
                # planning events for that motion do not create extra movements.
                for arm in list(targets):
                    measure_target(arm, event.get('state_after', {}), 'operation_end')
    return signals | {'calls': calls, 'failures': failures}


def analyze_lift2(summary_path: Path, candidate: str | None, summary_only: bool):
    """Compare successful and failed trials using Lift2's public physical signals."""
    from collections import Counter
    workspace = summary_path.parent.parent
    summary = json.loads(summary_path.read_text())
    for row in summary['candidates']:
        if candidate and row['candidate'] != candidate:
            continue
        rate = row.get('success_rate')
        progress = row.get('mean_progress_score')
        print(f"{row['candidate']}: progress={progress if progress is not None else 'unavailable'} "
              f"task_success_rate={rate if rate is not None else 'unavailable'} "
              f"({row.get('success_count', 0)}/{row.get('trial_count', 0)}) "
              f"missing={row.get('missing_seeds', [])}")
        if summary_only:
            continue
        groups = {'SUCCESS': [], 'FAILURE': [], 'UNAVAILABLE': []}
        for trial in row['trials']:
            group = ('UNAVAILABLE' if trial.get('task_completed') is None else
                     'SUCCESS' if trial['task_completed'] else 'FAILURE')
            signals = lift2_signals(workspace / trial['evidence']) if trial.get('evidence') else None
            groups[group].append(signals)
            print(f"  seed={trial['instance_id']} status={trial['status']} "
                  f"execution_success={trial.get('execution_success')} "
                  f"sandbox_rc={trial.get('sandbox_rc')} "
                  f"task_completed={trial.get('task_completed')} "
                  f"progress_score={trial.get('progress_score')} "
                  f"evidence={trial.get('evidence')}")
            if trial.get('error'):
                print(f"    replay_error={trial['error']}")
            if trial.get('evidence'):
                # The native frozen-code runner stores program stdout/stderr in
                # summary.txt. A completed replay can still have a Python error;
                # the scheduler's optional error field does not describe it.
                summaries = sorted((workspace / trial['evidence']).glob('trial_*/summary.txt'))
                for path in summaries:
                    print(f"    program_output={path} (Environment response: stdout/stderr)")
        for label, trials in groups.items():
            measured = [item for item in trials if item is not None]
            totals = Counter()
            for item in measured:
                totals.update(item['calls'])
            print(f"  {label}: trials={len(trials)} calls={dict(totals)} "
                  f"ik_failures={sum(item['ik_failures'] for item in measured)} "
                  f"segmentation_calls={sum(item['segmentation_calls'] for item in measured)} "
                  f"empty_segmentations={sum(item['empty_segmentations'] for item in measured)} "
                  f"segmentation_rejections={sum(item['segmentation_rejections'] for item in measured)}")
            prompts = sorted(set().union(*(item['segmentation_prompts'] for item in measured)))
            if prompts:
                print(f"    segmentation_prompts={prompts}")
            if measured:
                records = [path for item in measured for path in item['records']]
                print(f"    records={records[:3]}")
                # Match the upstream success/failure group summary: count all
                # signals and show representative details, not a dump per seed.
                for category in ('failures', 'grippers', 'motions'):
                    values = [value for item in measured for value in item[category]]
                    print(f"    {category}: count={len(values)}")
                    for value in values[:3]:
                        result = value.get('result')
                        if isinstance(result, dict) and 'candidate_attempts' in result:
                            # The linked record retains every planned route and
                            # execution detail behind these attempt counts.
                            attempts = result['candidate_attempts']
                            value = value | {
                                'result': {k: v for k, v in result.items() if k != 'candidate_attempts'},
                                'candidate_attempt_count': len(attempts),
                                'candidate_attempt_failures': dict(Counter(
                                    item['failure_code'] for item in attempts if item.get('failure_code'))),
                            }
                        print('      ' + json.dumps(value, ensure_ascii=False))


def load_trials(eval_dir: Path):
    """Load all trials from a candidate's eval/ directory."""
    trials = []
    for trial_dir in sorted(eval_dir.iterdir()):
        trace_path = trial_dir / "trace.json"
        if not trace_path.exists():
            continue
        trace = json.loads(trace_path.read_text())
        success = "reward_1.000" in trial_dir.name
        trials.append({"name": trial_dir.name, "trace": trace, "success": success})
    return trials


def extract_signals(trial):
    """Extract task-agnostic signals from a trial's trace."""
    trace = trial["trace"]
    sig = {"success": trial["success"], "name": trial["name"]}

    # --- Gripper signals ---
    close_steps = [s for s in trace if s.get("function") == "close_gripper"]
    open_steps  = [s for s in trace if s.get("function") == "open_gripper"]

    # All close_gripper widths (not just first — catches retries)
    sig["close_widths"] = [
        s["result"].get("gripper_width")
        for s in close_steps
        if isinstance(s.get("result"), dict)
    ]
    sig["grasp_width"] = sig["close_widths"][0] if sig["close_widths"] else None

    # Width at the last open_gripper (proxy for "was something held at release?")
    sig["release_width"] = (
        open_steps[-1]["result"].get("gripper_width")
        if open_steps and isinstance(open_steps[-1].get("result"), dict)
        else None
    )
    sig["n_close"] = len(close_steps)
    sig["n_open"]  = len(open_steps)

    # --- IK / motion signals ---
    solve_iks = [s for s in trace if s.get("function") == "solve_ik"]
    move_steps = [s for s in trace if s.get("function") == "move_to_joints"]

    # All IK target positions (not indexed — avoids assuming call order)
    sig["ik_positions"] = [
        s["args"]["position"]
        for s in solve_iks
        if isinstance(s.get("args"), dict) and "position" in s["args"]
    ]
    sig["n_ik"]   = len(solve_iks)
    sig["n_moves"] = len(move_steps)

    # IK failures: solve_ik called but returned None
    sig["n_ik_failures"] = sum(
        1 for s in solve_iks
        if s.get("result") is None or s.get("result", {}) == {}
    )

    # --- Segmentation signals ---
    sam3_steps = [s for s in trace if s.get("function") == "segment_sam3_text_prompt"]
    sig["n_sam3_calls"] = len(sam3_steps)
    sig["n_sam3_empty"] = sum(
        1 for s in sam3_steps
        if isinstance(s.get("result"), dict) and s["result"].get("num_masks", 1) == 0
    )
    sig["sam3_prompts"] = list({
        s["args"].get("text", s["args"].get("prompt", "?"))
        for s in sam3_steps
        if isinstance(s.get("args"), dict)
    })

    # --- Robot state displacement ---
    # Use robot_cartesian_pos from get_observation results to measure total movement
    obs_steps = [s for s in trace if s.get("function") == "get_observation"]
    positions = [
        s["result"].get("robot_cartesian_pos")
        for s in obs_steps
        if isinstance(s.get("result"), dict) and "robot_cartesian_pos" in s["result"]
    ]
    if len(positions) >= 2:
        first, last = np.array(positions[0]), np.array(positions[-1])
        sig["eef_displacement"] = float(np.linalg.norm(last[:3] - first[:3]))
    else:
        sig["eef_displacement"] = None

    # --- Blocking detection ---
    # For each get_observation, compare the last solve_ik target before it
    # against the actual robot_cartesian_pos. Discrepancy >3cm = arm was blocked.
    blocking_events = []
    last_ik_target = None
    for step in trace:
        fn = step.get("function")
        if fn == "solve_ik":
            args = step.get("args", {})
            result = step.get("result")
            # Only track IK calls that succeeded (non-None result)
            if isinstance(args, dict) and result is not None and "position" in args:
                last_ik_target = args["position"]
        elif fn == "get_observation" and last_ik_target is not None:
            result = step.get("result", {})
            if isinstance(result, dict):
                actual = result.get("robot_cartesian_pos")
                if actual is not None:
                    target = np.array(last_ik_target[:3])
                    actual_xyz = np.array(actual[:3])
                    error = float(np.linalg.norm(target - actual_xyz))
                    if error > 0.03:
                        blocking_events.append({
                            "ik_target": [round(v, 4) for v in last_ik_target[:3]],
                            "actual_pos": [round(v, 4) for v in actual[:3]],
                            "error_m": round(error, 4),
                        })
                    last_ik_target = None  # reset: paired with this observation
    sig["blocking_events"] = blocking_events
    sig["n_blocked"] = len(blocking_events)

    # --- Error / metadata ---
    sig["code_error"] = "sandboxrc_1" in trial["name"]
    sig["n_steps"]    = len(trace)

    return sig


def summarize_group(signals, label):
    print(f"\n  {label} ({len(signals)} trials):")
    if not signals:
        print("    (none)")
        return

    # Gripper
    gw = [s["grasp_width"] for s in signals if s["grasp_width"] is not None]
    if gw:
        print(f"    close_gripper width:  mean={np.mean(gw):.4f}  "
              f"min={np.min(gw):.4f}  max={np.max(gw):.4f}")

    rw = [s["release_width"] for s in signals if s["release_width"] is not None]
    if rw:
        print(f"    last open_gripper width:  mean={np.mean(rw):.4f}  "
              f"min={np.min(rw):.4f}  max={np.max(rw):.4f}")

    multi_close = sum(1 for s in signals if s["n_close"] > 1)
    if multi_close:
        print(f"    trials with >1 close_gripper: {multi_close}/{len(signals)}")

    # IK
    ik_fails = [s["n_ik_failures"] for s in signals]
    if any(f > 0 for f in ik_fails):
        total = sum(ik_fails)
        print(f"    IK failures: {total} across {sum(1 for f in ik_fails if f > 0)} trials")

    # Segmentation
    empty = sum(s["n_sam3_empty"] for s in signals)
    if empty:
        print(f"    SAM3 empty returns: {empty}")

    prompts = set(p for s in signals for p in s["sam3_prompts"])
    if prompts:
        print(f"    SAM3 prompts seen: {sorted(prompts)}")

    # Motion
    disps = [s["eef_displacement"] for s in signals if s["eef_displacement"] is not None]
    if disps:
        print(f"    EEF displacement (first→last obs):  "
              f"mean={np.mean(disps):.3f}  min={np.min(disps):.3f}  max={np.max(disps):.3f}")

    steps = [s["n_steps"] for s in signals]
    print(f"    trace steps:  mean={np.mean(steps):.0f}  "
          f"min={np.min(steps)}  max={np.max(steps)}")

    # Blocking detection
    blocked_trials = [s for s in signals if s["n_blocked"] > 0]
    if blocked_trials:
        total_blocks = sum(s["n_blocked"] for s in blocked_trials)
        print(f"    *** ARM BLOCKED: {total_blocks} events across {len(blocked_trials)}/{len(signals)} trials ***")
        # Show representative blocked positions (most common target)
        all_events = [e for s in blocked_trials for e in s["blocking_events"]]
        for ev in all_events[:3]:
            print(f"        target={ev['ik_target']}  actual={ev['actual_pos']}  "
                  f"error={ev['error_m']:.3f}m")
        if len(all_events) > 3:
            print(f"        ... ({len(all_events) - 3} more blocking events)")

    errors = sum(1 for s in signals if s["code_error"])
    if errors:
        print(f"    code_errors: {errors}")


def analyze_candidate(candidate_dir: Path, verbose: bool = True):
    eval_dir = candidate_dir / "eval"
    if not eval_dir.exists():
        print(f"  No eval/ directory in {candidate_dir}")
        return None

    trials = load_trials(eval_dir)
    if not trials:
        print(f"  No trials found in {eval_dir}")
        return None

    signals = [extract_signals(t) for t in trials]
    successes = [s for s in signals if s["success"]]
    failures  = [s for s in signals if not s["success"]]
    pass_rate = len(successes) / len(signals)

    print(f"\n{'='*60}")
    print(f"Candidate: {candidate_dir.name}  —  {pass_rate:.1%} ({len(successes)}/{len(signals)})")

    if verbose:
        summarize_group(successes, "SUCCESS")
        summarize_group(failures,  "FAILURE")

    return {"pass_rate": pass_rate, "n_trials": len(signals), "signals": signals}


def main():
    parser = argparse.ArgumentParser(description="Analyze Evolutionary Search eval traces")
    parser.add_argument("--iter-dir",     required=True,        help="Path to iter_NN directory")
    parser.add_argument("--candidate",    default=None,          help="Analyze one specific candidate")
    parser.add_argument("--summary-only", action="store_true",   help="Skip per-signal breakdown, leaderboard only")
    parser.add_argument("--summary", type=Path, help="Lift2 public candidate summary under workspace inputs/")
    args = parser.parse_args()

    if args.summary is not None:
        analyze_lift2(args.summary, args.candidate, args.summary_only)
        return

    iter_dir = Path(args.iter_dir)
    assert iter_dir.exists(), f"Not found: {iter_dir}"

    # Leaderboard from iter_summary.json
    summary_path = iter_dir / "iter_summary.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text())
        print(f"\nLeaderboard ({iter_dir}):")
        for c in summary["candidates"]:
            print(f"  {c['candidate']:<20} {c['pass_rate']:.1%}  errors={c['errors']}")
        print(f"  Winner: {summary['best_candidate']} ({summary['best_pass_rate']:.1%})")

    if args.summary_only:
        return

    # Per-candidate signal breakdown
    if args.candidate:
        analyze_candidate(iter_dir / args.candidate)
    else:
        for cand_dir in sorted(iter_dir.iterdir()):
            if cand_dir.is_dir() and cand_dir.name.startswith("candidate_"):
                analyze_candidate(cand_dir)


if __name__ == "__main__":
    main()
