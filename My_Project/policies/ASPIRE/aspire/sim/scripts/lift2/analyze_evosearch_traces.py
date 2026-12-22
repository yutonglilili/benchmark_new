# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Analyze the public Lift2 development evidence for a supplied summary."""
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
                        'get_env_observation', 'get_robot_relative_eef_pose'):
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
                    'target_world', 'final_tcp_world', 'requested_goal_reached'}}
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
        print(f"{row['candidate']}: task_success_rate={rate if rate is not None else 'unavailable'} "
              f"({row.get('success_count', 0)}/{row.get('trial_count', 0)}) "
              f"progress={progress if progress is not None else 'unavailable'} "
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--iter-dir", type=Path, help="Accepted for compatibility with the shared CLI")
    parser.add_argument("--candidate")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    analyze_lift2(args.summary, args.candidate, args.summary_only)


if __name__ == "__main__":
    main()
