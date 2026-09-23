"""Shared wall-time budget excluding admission waits, including parallel requests.

A phase starts at its first admitted request. Once started, tool/analysis time
counts; only intervals with pending requests and no admitted request are paused.
Parallel waiting intervals are never summed or deducted from active inference.
"""
import fcntl
import json
import time
from pathlib import Path


def advance(state, now):
    running = any(value == 'running' for value in state['requests'].values())
    waiting = any(value == 'waiting' for value in state['requests'].values())
    paused = not state['started'] or (waiting and not running)
    if not paused:
        state['used_seconds'] += max(0., now - state['updated_at'])
    state['updated_at'] = now
    if paused:
        state.setdefault('paused_since', now)
    else:
        state.pop('paused_since', None)
    return paused


class ActiveBudget:
    def __init__(self, path):
        self.path = Path(path)

    def initialize(self, seconds):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('w') as stream:
            json.dump({'limit_seconds': seconds, 'used_seconds': 0., 'started': False,
                       'updated_at': time.time(), 'paused_since': time.time(), 'requests': {}}, stream)

    def snapshot(self, *, nonblocking=False):
        # Polling readers must not rewrite the shared file for every candidate.
        with self.path.open() as stream:
            fcntl.flock(stream, fcntl.LOCK_SH | (fcntl.LOCK_NB if nonblocking else 0))
            state = json.load(stream)
        paused = advance(state, time.time())
        return {**state, 'paused': paused,
                'remaining_seconds': max(0., state['limit_seconds']-state['used_seconds'])}

    def update(self, request=None, status=None):
        with self.path.open('r+') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            state = json.load(stream)
            advance(state, time.time())
            if request is not None:
                if status == 'finished':
                    state['requests'].pop(request, None)
                else:
                    state['requests'][request] = status
                    if status == 'running':
                        state['started'] = True
            paused = advance(state, state['updated_at'])
            stream.seek(0); json.dump(state, stream); stream.truncate()
            return {**state, 'paused': paused,
                    'remaining_seconds': max(0., state['limit_seconds']-state['used_seconds'])}
