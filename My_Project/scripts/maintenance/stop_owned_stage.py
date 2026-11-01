"""Snapshot and SIGTERM one verified evaluation process tree, never a GPU.

The root command must contain a caller-supplied identity string. All descendant
UIDs are checked before any signal. Start ticks prevent PID reuse mistakes.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import time


def processes():
    rows = {}
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            stat = (path / 'stat').read_text().split(') ', 1)[1].split()
            rows[int(path.name)] = {'ppid': int(stat[1]), 'start': stat[19], 'uid': path.stat().st_uid,
                'command': (path / 'cmdline').read_bytes().decode(errors='replace').replace('\0', ' ')}
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid', type=int, required=True)
    p.add_argument('--match', required=True)
    p.add_argument('--record', type=Path, required=True)
    a = p.parse_args()
    rows = processes()
    if a.pid not in rows or a.match not in rows[a.pid]['command'] or len(a.match) < 12:
        raise RuntimeError('Root process identity not verified')
    selected = {a.pid}
    while True:
        updated = selected | {pid for pid, row in rows.items() if row['ppid'] in selected}
        if selected == updated:
            break
        selected = updated
    if any(rows[pid]['uid'] != os.getuid() for pid in selected):
        raise RuntimeError('Refusing mixed-owner tree')
    a.record.parent.mkdir(parents=True, exist_ok=True)
    with a.record.open('x') as f:
        json.dump({'reason': 'superseded staged diagnostic; preserve results',
                   'processes': {pid: rows[pid] for pid in selected}}, f, indent=2)
    # Give the controller ownership of ordered cancellation and persistence.
    # Signalling every child at once races its workers' final usage/events.
    try:
        now = Path(f'/proc/{a.pid}/stat').read_text().split(') ', 1)[1].split()[19]
        if now == rows[a.pid]['start']:
            os.kill(a.pid, signal.SIGTERM)
    except (FileNotFoundError, ProcessLookupError):
        pass
    print(json.dumps({'signalled_owned_pids': [a.pid], 'record': str(a.record)}))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        current = processes()
        alive = {pid for pid in selected if pid in current and current[pid]['start'] == rows[pid]['start']}
        # A legacy controller may dispatch queued jobs while draining its pool.
        # Capture only new descendants of the already verified owned tree.
        added = {pid for pid, row in current.items() if row['ppid'] in alive and pid not in selected}
        for pid in added:
            if current[pid]['uid'] != os.getuid():
                raise RuntimeError('New descendant has another owner')
            rows[pid] = current[pid]
            selected.add(pid)
        if not alive and not added:
            break
        time.sleep(1)
    # Only after the controller's cleanup window expires, cancel any verified
    # leftovers; give those producers time to settle before forced termination.
    current = processes()
    remaining = [pid for pid in selected if pid in current and current[pid]['start'] == rows[pid]['start']]
    for pid in remaining:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    if remaining:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            current = processes()
            if not any(pid in current and current[pid]['start'] == rows[pid]['start'] for pid in remaining):
                break
            time.sleep(.2)
    current = processes()
    forced = []
    for pid in selected:
        if pid in current and current[pid]['start'] == rows[pid]['start']:
            try:
                os.kill(pid, signal.SIGKILL)
                forced.append(pid)
            except ProcessLookupError:
                pass
    with a.record.with_suffix('.completion.json').open('x') as f:
        json.dump({'all_owned_pids': sorted(selected), 'forced_after_grace': forced}, f, indent=2)
    print(json.dumps({'forced_after_grace': forced}), flush=True)


if __name__ == '__main__':
    main()
