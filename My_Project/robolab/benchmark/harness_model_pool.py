"""Local shared lease coordinator for Harness's per-request model routing.

It does not generate prompts, run agents, store conversations or proxy model
responses. Official Harness runtimes retain those responsibilities; their
transport hook obtains a backend lease and releases it after the SSE ends.
"""
from __future__ import annotations

import argparse
from collections import Counter, OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import select
import socket
import time
import uuid


class ModelPools:
    def __init__(self, pools, per_backend=None, lease_seconds=215):
        if not pools or any(not members for members in pools.values()):
            raise ValueError('Pools must be nonempty')
        self.pools = pools
        # ``None`` means the evaluator does not impose an inference
        # concurrency limit.  The upstream model service remains responsible
        # for its own rate/concurrency limits and errors.  Keeping admission
        # unlimited here is required for CAP-X's nine candidate requests to
        # be submitted together instead of being serialized by this process.
        self.limit = per_backend
        self.ttl = lease_seconds
        self.condition = threading.Condition()
        self.leases = {}
        self.assigned = Counter()
        self.finished = Counter()
        self.pending = Counter()
        self.affinities = OrderedDict()

    def expire(self):
        for ident, lease in list(self.leases.items()):
            if lease['expires'] <= time.monotonic():
                self.leases.pop(ident)
                self.finished[(lease['pool'], 'lease_expired')] += 1

    def acquire(self, pool, timeout=0, request_seconds=None, affinity_key=None, cancelled=None):
        if pool not in self.pools:
            raise ValueError('Unknown Harness model pool')
        if affinity_key is not None and (not isinstance(affinity_key, str) or not 1 <= len(affinity_key) <= 256):
            raise ValueError('Invalid session affinity key')
        started = time.monotonic()
        with self.condition:
            self.pending[pool] += 1
            try:
                while True:
                    if cancelled is not None and cancelled():
                        raise ConnectionAbortedError('Queued model request cancelled')
                    self.expire()
                    active = Counter((v['pool'], v['index']) for v in self.leases.values())
                    available = [i for i in range(len(self.pools[pool]))
                                 if self.limit is None or active[(pool, i)] < self.limit]
                    if available:
                        index = min(available, key=lambda i: (active[(pool, i)], self.assigned[(pool, i)], i))
                        hit = False
                        if affinity_key is not None:
                            key = (pool, affinity_key)
                            preferred = self.affinities.get(key)
                            # At most one extra in-flight request over the least
                            # loaded replica. Never wait solely for affinity.
                            if preferred in available and active[(pool, preferred)] <= active[(pool, index)] + 1:
                                index = preferred
                                hit = True
                            self.affinities[key] = index
                            self.affinities.move_to_end(key)
                            while len(self.affinities) > 4096:
                                self.affinities.popitem(last=False)
                        ident = uuid.uuid4().hex
                        ttl = max(self.ttl, (request_seconds if request_seconds is not None else timeout) + 15)
                        self.leases[ident] = {'pool': pool, 'index': index, 'expires': time.monotonic() + ttl,
                                              'duration': ttl, 'renewable': request_seconds == 0}
                        self.assigned[(pool, index)] += 1
                        result = {'lease_id': ident, 'pool': pool, 'backend_index': index,
                                  'queue_seconds': time.monotonic() - started, **self.pools[pool][index]}
                        if request_seconds == 0:
                            result.update(lease_seconds=ttl, renew_after_seconds=min(30, ttl / 4))
                        if affinity_key is not None:
                            result['affinity_hit'] = hit
                        return result
                    remaining = timeout - (time.monotonic() - started)
                    if timeout > 0 and remaining <= 0:
                        raise TimeoutError('Harness pool admission deadline exceeded')
                    self.condition.wait(min(remaining, .2) if timeout > 0 else .2)
            finally:
                self.pending[pool] -= 1

    def renew(self, ident):
        """Keep a live unbounded request counted; abandoned clients still expire."""
        with self.condition:
            self.expire()
            lease = self.leases.get(ident)
            if lease is None:
                return {'ok': False, 'error': 'lease_missing_or_expired'}
            if not lease['renewable']:
                raise ValueError('Only no-deadline inference leases can renew')
            lease['expires'] = time.monotonic() + lease['duration']
            return {'ok': True, 'lease_seconds': lease['duration']}

    def release(self, ident, status='completed'):
        with self.condition:
            lease = self.leases.pop(ident, None)
            if lease:
                self.finished[(lease['pool'], status)] += 1
            self.condition.notify_all()

    def metrics(self):
        with self.condition:
            self.expire()
            active = Counter((v['pool'], v['index']) for v in self.leases.values())
            return {pool: {'pending': self.pending[pool], 'backends': [
                {**backend, 'active': active[(pool, i)], 'assigned': self.assigned[(pool, i)]}
                for i, backend in enumerate(backends)],
                'finished': {status: count for (p, status), count in self.finished.items() if p == pool}}
                for pool, backends in self.pools.items()}


def make_server(pools, port=0, event_path=None):
    event_lock = threading.Lock()
    def record(event):
        if event_path:
            with event_lock, Path(event_path).open('a') as stream:
                stream.write(json.dumps({'time': time.time(), **event}) + '\n')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def reply(self, status, value):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            if self.path in ('/health', '/metrics'):
                self.reply(200, {'status': 'ok', 'pools': pools.metrics()})
            else:
                self.reply(404, {'error': 'not a model inference proxy'})
        def do_POST(self):
            lease = None
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 4096:
                    raise ValueError('Invalid request size')
                body = json.loads(self.rfile.read(size))
                if self.path == '/lease':
                    timeout = body.get('timeout_seconds', 0)
                    # Admission wait and admitted request lifetime are distinct.
                    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 900:
                        raise ValueError('Unsupported pool request deadline')
                    request_seconds = body.get('request_seconds', timeout)
                    if isinstance(request_seconds, bool) or not isinstance(request_seconds, (int, float)) or not 0 <= request_seconds <= 900:
                        raise ValueError('Unsupported inference deadline')
                    def disconnected():
                        readable, _, _ = select.select([self.connection], [], [], 0)
                        return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
                    options = {'timeout': timeout, 'request_seconds': request_seconds, 'cancelled': disconnected}
                    if body.get('affinity_key') is not None:
                        options['affinity_key'] = body['affinity_key']
                    lease = pools.acquire(body['pool'], **options)
                    self.reply(200, lease)
                    record({'event': 'acquire', **lease})
                elif self.path == '/renew':
                    renewed = pools.renew(body['lease_id'])
                    self.reply(200, renewed)
                    record({'event': 'renew', 'lease_id': body['lease_id'], 'ok': renewed['ok']})
                elif self.path == '/release':
                    pools.release(body['lease_id'], body.get('status', 'completed'))
                    self.reply(200, {'ok': True})
                    record({'event': 'release', 'lease_id': body['lease_id'], 'status': body.get('status')})
                else:
                    self.reply(404, {'error': 'unknown route'})
            except ConnectionError:
                if lease:
                    pools.release(lease['lease_id'], 'client_disconnected')
            except (ValueError, KeyError, TimeoutError) as exc:
                self.reply(400, {'error': str(exc)})
    class PoolServer(ThreadingHTTPServer):
        # Bursts include candidates, releases and health probes from all workers.
        request_queue_size = 256

    return PoolServer(('127.0.0.1', port), Handler)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--port', type=int, default=18880)
    p.add_argument('--events', type=Path, required=True)
    args = p.parse_args()
    config = json.loads(args.config.read_text())
    args.events.parent.mkdir(parents=True, exist_ok=True)
    make_server(ModelPools(config['pools'], config.get('max_inflight_per_backend')),
                args.port, args.events).serve_forever()


if __name__ == '__main__':
    main()
