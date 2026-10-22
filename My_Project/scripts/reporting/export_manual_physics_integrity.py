#!/usr/bin/env python3
"""Audit retained physical execution evidence for the packaged fixed cohorts."""
import argparse
import hashlib
import json
from pathlib import Path


def export(manifest_path):
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    hashes = {}
    violations = []
    horizon_observations = []
    trials = grasp_calls = 0
    for program in manifest['programs']:
        run = Path(program['run'])
        for seed in range(1, 17):
            case = run/f"{program['task']}_seed{seed:02d}"
            report = json.loads((case/'report.json').read_text())
            cfg = json.loads((case/'env_cfg.json').read_text())
            last_step = max((call.get('physical_state_after', {}).get('sim_step', 0)
                             for call in report.get('tool_calls', [])), default=0)
            final_step = report.get('execution_end_sim_step')
            observed_seconds = (final_step if final_step is not None else last_step)*report['simulation']['control_dt_s']
            horizon_observations.append(dict(task=program['task'], seed=seed,
                task_success=report['task_success'], observed_simulated_seconds=observed_seconds,
                episode_length_s=cfg['episode_length_s'],
                observation_scope='execution_end' if final_step is not None else 'last_tool_snapshot_lower_bound'))
            trials += 1
            for flag in ('violent_handle_poke', 'direct_base_ram_on_blocked_poke',
                         'diagnostic_accept_transfer_staging'):
                if report.get(flag):
                    violations.append(dict(case=str(case), flag=flag))
            for call in report.get('tool_calls', []):
                if call['tool'] != 'grasp_object':
                    continue
                grasp_calls += 1
                result = call.get('result')
                if isinstance(result, dict) and result.get('retention_established'):
                    violations.append(dict(case=str(case), flag='retention_established',
                                           start_seconds=call.get('start_seconds')))
            for path in (case/'runtime_source').rglob('*.py'):
                relative = str(path.relative_to(case/'runtime_source'))
                hashes.setdefault(relative, set()).add(hashlib.sha256(path.read_bytes()).hexdigest())
    result = dict(selected_proven_cohort_trials=trials, atomic_grasp_calls=grasp_calls,
                  abuse_or_synthetic_retention_flags=violations,
                  runtime_hashes={key: sorted(value) for key, value in sorted(hashes.items())},
                  horizon_observations=horizon_observations,
                  successes_observed_beyond_episode_horizon=[row for row in horizon_observations
                      if row['task_success'] and row['observed_simulated_seconds']>row['episode_length_s']],
                  scope='Selected complete proven programs only; private observations and settle '
                        'advance physics; manipulation uses normal public tools. '
                        'Flags and runtime fingerprints are evidence checks, not a proof '
                        'of correctness for unrecorded behavior.')
    output = manifest_path.parent.parent/'verified_program_physics_integrity.json'
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    result = export(parser.parse_args().manifest)
    print(json.dumps(dict(trials=result['selected_proven_cohort_trials'],
                          violations=len(result['abuse_or_synthetic_retention_flags']))))
