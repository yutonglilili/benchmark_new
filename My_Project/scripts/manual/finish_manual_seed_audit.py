#!/usr/bin/env python3
"""Finish independent navigation diagnostics after the owned primary suite."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]


def alive(pid):
    status = Path(f'/proc/{pid}/status')
    return status.exists() and 'State:\tZ' not in status.read_text()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launch-json', type=Path, required=True)
    args = parser.parse_args()
    launch = json.loads(args.launch_json.read_text())
    primary = Path(launch['root'])
    metadata = Path(launch['metadata'])
    diagnostic = primary.with_name(primary.name + '_navigation_diagnostic')
    while alive(launch['pid']):
        time.sleep(10)
    report = primary / 'seed_audit_summary.json'
    if not report.exists() or not json.loads(report.read_text())['complete']:
        (metadata / 'navigation_followup_not_started.json').write_text(json.dumps({'reason': 'Primary suite exited incomplete'}))
        return 1
    # The primary process has exited and released its MPS locks. The follow-up
    # owns fresh private services, independent of every other experiment.
    command = [sys.executable, '-u', str(ROOT / 'scripts/manual/run_manual_single_skill_suite.py'),
               '--output-dir', str(diagnostic), '--tasks', 'task_43_nav2_dining_table_with_drawer',
               'task_47_nav2_apple_dining_table', '--gpus', '5', '0', '3', '--workers-per-gpu', '8',
               '--seeds', *map(str, range(1, 17)), '--oracle', '--code-budget', '900',
               '--startup-allowance', '600', '--video-fps', '5', '--owned-mps',
               '--diagnostic-exact-navigation-mesh', '--diagnostic-accept-transfer-staging']
    log = diagnostic.with_suffix('.log')
    with log.open('w') as stream:
        process = subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
    (metadata / 'navigation_followup_launch.json').write_text(json.dumps(
        {'pid': process.pid, 'root': str(diagnostic), 'log': str(log), 'command': command}, indent=2))
    process.wait()
    report = diagnostic / 'seed_audit_summary.json'
    if not report.exists() or not json.loads(report.read_text())['complete']:
        (metadata / 'finalization_incomplete.json').write_text(json.dumps({'reason': 'Diagnostic suite exited incomplete'}))
        return 1
    return subprocess.run([sys.executable, str(ROOT / 'scripts/reporting/finalize_manual_seed_audit.py'),
                           '--primary', str(primary), '--diagnostic', str(diagnostic),
                           '--metadata', str(metadata)], cwd=ROOT).returncode


if __name__ == '__main__':
    raise SystemExit(main())
