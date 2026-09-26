import concurrent.futures
import time

from robolab.benchmark.harness_model_pool import ModelPools


def members(n):
    return [{'base_url': f'http://127.0.0.1:{8000+i}/v1', 'model': f'qwen-{i}'} for i in range(n)]


def test_pools_are_separate_and_balance_per_request():
    pool = ModelPools({'aspire': members(4), 'capx': members(4)})
    leases = [pool.acquire('aspire') for _ in range(8)]
    assert [x['backend_index'] for x in leases] == [0,1,2,3,0,1,2,3]
    assert sum(x['active'] for x in pool.metrics()['capx']['backends']) == 0
    for lease in leases:
        pool.release(lease['lease_id'])
    assert sum(x['active'] for x in pool.metrics()['aspire']['backends']) == 0


def test_two_backend_admission_queues_until_release():
    pool = ModelPools({'capx': members(2)}, per_backend=1)
    one, two = pool.acquire('capx'), pool.acquire('capx')
    with concurrent.futures.ThreadPoolExecutor() as executor:
        future = executor.submit(pool.acquire, 'capx', 2)
        time.sleep(0.05)
        assert not future.done()
        pool.release(one['lease_id'])
        queued = future.result(timeout=2)
        assert queued['backend_index'] == one['backend_index']
        assert queued['queue_seconds'] >= 0.04
    pool.release(two['lease_id'])
    pool.release(queued['lease_id'])


def test_orphaned_lease_expires_instead_of_blocking_forever(monkeypatch):
    pool = ModelPools({'aspire': members(1)}, per_backend=1, lease_seconds=0.01)
    lease = pool.acquire('aspire')
    expired_at = pool.leases[lease['lease_id']]['expires'] + 1
    monkeypatch.setattr(time, 'monotonic', lambda: expired_at)
    pool.acquire('aspire', timeout=0.1)
    assert pool.metrics()['aspire']['finished']['lease_expired'] == 1


def test_synthesis_lease_survives_the_longer_request_deadline():
    pool = ModelPools({'capx': members(1)})
    lease = pool.acquire('capx', timeout=400)
    assert pool.leases[lease['lease_id']]['expires'] - time.monotonic() > 414
