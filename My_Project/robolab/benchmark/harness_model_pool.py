"""Local shared lease coordinator for Harness's per-request model routing.

It does not generate prompts, run agents, store conversations or proxy model
responses. Official Harness runtimes retain those responsibilities; their
transport hook obtains a backend lease and releases it after the SSE ends.
"""
from __future__ import annotations

import argparse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
import uuid


class ModelPools:
    def __init__(self, pools, per_backend=32, lease_seconds=215):
        if not pools or any(not members for members in pools.values()):
            raise ValueError('Pools must be nonempty')
        self.pools = pools
        self.limit = per_backend
        self.ttl = lease_seconds
        self.condition = threading.Condition()
        self.leases = {}
        self.assigned = Counter()
        self.finished = Counter()
        self.pending = Counter()

    def expire(self):
        for ident, lease in list(self.leases.items()):
            if lease['expires'] <= time.monotonic():
                self.leases.pop(ident)
                self.finished[(lease['pool'], 'lease_expired')] += 1

    def acquire(self, pool, timeout=200, request_seconds=None):
        if pool not in self.pools:
            raise ValueError('Unknown Harness model pool')
        started = time.monotonic()
        with self.condition:
            self.pending[pool] += 1
            try:
                while True:
                    self.expire()
                    active = Counter((v['pool'], v['index']) for v in self.leases.values())
                    available = [i for i in range(len(self.pools[pool])) if active[(pool, i)] < self.limit]
                    if available:
                        index = min(available, key=lambda i: (active[(pool, i)], self.assigned[(pool, i)], i))
                        ident = uuid.uuid4().hex
                        ttl = max(self.ttl, (request_seconds if request_seconds is not None else timeout) + 15)
                        self.leases[ident] = {'pool': pool, 'index': index, 'expires': time.monotonic() + ttl}
                        self.assigned[(pool, index)] += 1
                        return {'lease_id': ident, 'pool': pool, 'backend_index': index,
                                'queue_seconds': time.monotonic() - started, **self.pools[pool][index]}
                    remaining = timeout - (time.monotonic() - started)
                    if remaining <= 0:
                        raise TimeoutError('Harness pool admission deadline exceeded')
                    self.condition.wait(min(remaining, 1))
            finally:
                self.pending[pool] -= 1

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
            if self.path == '/v1/models':
                self.reply(200, {'object': 'list', 'data': [{'id': 'Qwen3.8-27B-FP8', 'max_model_len': 131072}]})
            elif self.path in ('/health', '/metrics'):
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
                    timeout = body.get('timeout_seconds', 200)
                    # Admission wait and admitted request lifetime are distinct.
                    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 900:
                        raise ValueError('Unsupported pool request deadline')
                    request_seconds = body.get('request_seconds', timeout)
                    if isinstance(request_seconds, bool) or not isinstance(request_seconds, (int, float)) or not 0 < request_seconds <= 900:
                        raise ValueError('Unsupported inference deadline')
                    lease = pools.acquire(body['pool'], timeout=timeout, request_seconds=request_seconds)
                    self.reply(200, lease)
                    record({'event': 'acquire', **lease})
                elif self.path == '/release':
                    pools.release(body['lease_id'], body.get('status', 'completed'))
                    self.reply(200, {'ok': True})
                    record({'event': 'release', 'lease_id': body['lease_id'], 'status': body.get('status')})
                else:
                    self.reply(404, {'error': 'unknown route'})
            except (BrokenPipeError, ConnectionResetError):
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
    make_server(ModelPools(config['pools'], config.get('max_inflight_per_backend', 32)),
                args.port, args.events).serve_forever()


if __name__ == '__main__':
    main()
