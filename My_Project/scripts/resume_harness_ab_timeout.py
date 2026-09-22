"""Audited, explicit operator resume of one stopped A/B campaign on node1.

Does not edit experiment manifests, prompts, model settings, or raw responses.
Run only for a request timeout after the controller exhausted auto-recovery.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True)
    parser.add_argument("--reference-pid", type=int, required=True)
    args = parser.parse_args()
    root = Path('/home/lyt/benchmark_new/My_Project')
    stage = (root / args.stage).resolve()
    stage.relative_to(root / 'outputs/harness_ab_20260922')
    campaign = stage / 'campaign'
    with (campaign / 'controller.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = campaign / 'controller-state.json'
        state = json.loads(path.read_text())
        assert state['status'] == 'blocked', 'only a stopped blocked campaign may resume'
        blocked = [(task, entry) for task, entry in state['tasks'].items()
                   if entry['status'] == 'blocked']
        assert len(blocked) == 1
        task, entry = blocked[0]
        task_root = campaign / 'tasks' / task
        invocation_roots = [task_root / 'agent-invocations',
                            task_root / 'development' / 'agent-invocations']
        invocations = []
        for invocation_root in invocation_roots:
            invocations.extend(invocation_root.glob('*/*/invocation.json'))
        failed = []
        for candidate in invocations:
            try:
                payload = json.loads(candidate.read_text())
            except Exception:
                continue
            if (payload.get('status') == 'failed' and
                    payload.get('agent_result', {}).get('terminal_reason') in
                    ('timeout', 'api_error', 'incomplete_response')):
                failed.append((payload.get('started_at', ''), candidate))
        missing_artifact = False
        if failed:
            latest = max(failed, key=lambda item: item[0])[1]
        elif 'findings.md' in str(entry.get('reason', '')):
            # EvoSearch can reach a measured complete response while the
            # required handoff file was not written.  This is a recoverable
            # artifact interruption, not evidence of a successful phase.
            role = 'evosearch-findings'
            candidates = []
            for candidate in invocations:
                payload = json.loads(candidate.read_text())
                if (candidate.parent.parent.name == role and
                        payload.get('status') == 'complete'):
                    candidates.append((payload.get('started_at', ''), candidate))
            assert candidates, 'blocked artifact gate has no findings invocation'
            latest = max(candidates, key=lambda item: item[0])[1]
            missing_artifact = True
        else:
            raise AssertionError('blocked campaign has no recoverable invocation')
        invocation = json.loads(latest.read_text())
        if not missing_artifact:
            assert invocation['status'] == 'failed'
            assert invocation['agent_result']['terminal_reason'] == 'timeout'
        raw_env = Path('/proc/%d/environ' % args.reference_pid).read_bytes()
        env = dict(item.decode().split('=', 1) for item in raw_env.split(b'\0') if item)
        expected = '18883' if '/abA/' in str(stage) else '18884'
        assert env.get('DSH_MODEL_POOL_URL', '').endswith(':' + expected)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = campaign / ('operator-resume-' + stamp)
        backup.mkdir()
        shutil.copy2(path, backup / 'controller-state.json')
        # Preserve all historical invocation evidence before the native resume
        # helper annotates recoverable failures and links continuation turns.
        for old in invocations:
            target = backup / old.relative_to(campaign)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, target)
        entry.setdefault('manual_recoveries', []).append({
            'recorded_at': datetime.now(timezone.utc).isoformat(),
            'reason': ('user-authorized continuation after missing EvoSearch artifact'
                       if missing_artifact else
                       'user-authorized continuation after recorded request timeout'),
            'previous_block': entry.get('reason'), 'backup': str(backup),
            'invocation': str(latest),
        })
        # Explicit operator continuation: old superseded timeouts otherwise
        # consume the automatic slots again before the newest failure is read.
        # Keep immutable backups and raw responses; do not label failures as
        # successful or bypass output validation.
        for old in invocations:
            payload = json.loads(old.read_text())
            if ((payload.get('status') == 'failed' and
                 payload.get('agent_result', {}).get('terminal_reason') == 'timeout')
                    or (missing_artifact and old == latest)):
                payload.update(status='recoverable_interruption',
                               recovery_pending=True, superseded_by='continuation_pending',
                               recovery='explicit operator resume; original evidence in ' + str(backup))
                old.write_text(json.dumps(payload, indent=2) + '\n')
        for session_name, session in entry.get('agent_sessions', {}).items():
            if session.get('status') in ('failed', 'recoverable_interruption'):
                session['recovery_attempts'] = 0
                session['status'] = 'recoverable_interruption'
            if missing_artifact and session_name == 'evosearch-findings':
                session['recovery_attempts'] = 0
                session['status'] = 'recoverable_interruption'
        entry['status'] = 'development_running'
        state['status'] = 'running'
        temp = path.with_name('controller-state.operator-tmp.json')
        temp.write_text(json.dumps(state, indent=2) + '\n')
        temp.replace(path)
    command = [env.get('VIRTUAL_ENV', '/home/lyt/miniconda3/envs/lyt_isaac50') + '/bin/python',
               str(root / 'scripts/run_aspire_campaign.py'), str(stage / 'manifest.yaml'),
               '--campaign-root', str(campaign), '--service-config',
               str(root / 'configs/agent_tools/services_local_models.yaml'), '--resume']
    command[0] = '/home/lyt/miniconda3/envs/lyt_isaac50/bin/python'
    log = stage / ('controller-operator-resume-' + stamp + '.log')
    with log.open('x') as output:
        child = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                 stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
    record = {'pid': child.pid, 'log': str(log), 'backup': str(backup), 'command': command}
    (backup / 'launch.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record))


if __name__ == '__main__':
    main()
