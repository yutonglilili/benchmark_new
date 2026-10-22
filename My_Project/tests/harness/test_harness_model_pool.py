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


def test_zero_admission_timeout_waits_until_capacity_is_released():
    pool=ModelPools({'aspire':members(1)},per_backend=1)
    occupied=pool.acquire('aspire')
    with concurrent.futures.ThreadPoolExecutor() as executor:
        future=executor.submit(pool.acquire,'aspire',0,0)
        time.sleep(.1)
        assert not future.done()
        pool.release(occupied['lease_id'])
        admitted=future.result(timeout=2)
    assert admitted['queue_seconds']>=.09
    pool.release(admitted['lease_id'])


def test_cancelled_http_client_leaves_unbounded_admission_queue():
    import json, socket, threading
    from robolab.benchmark.harness_model_pool import make_server
    pool=ModelPools({'aspire':members(1)},per_backend=1)
    occupied=pool.acquire('aspire')
    server=make_server(pool)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    client=socket.create_connection(server.server_address)
    try:
        body=json.dumps({'pool':'aspire','timeout_seconds':0,'request_seconds':0}).encode()
        client.sendall(b'POST /lease HTTP/1.1\r\nHost: localhost\r\nContent-Length: '+str(len(body)).encode()+b'\r\n\r\n'+body)
        until=time.monotonic()+2
        while pool.pending['aspire']!=1 and time.monotonic()<until: time.sleep(.01)
        assert pool.pending['aspire']==1
        client.close()
        until=time.monotonic()+2
        while pool.pending['aspire'] and time.monotonic()<until: time.sleep(.01)
        assert pool.pending['aspire']==0
        assert len(pool.leases)==1
    finally:
        client.close();pool.release(occupied['lease_id'])
        server.shutdown();server.server_close()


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


def test_unbounded_lease_renews_but_cannot_be_resurrected(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(time, 'monotonic', lambda: now[0])
    pool = ModelPools({'aspire': members(1)}, per_backend=1, lease_seconds=20)
    lease = pool.acquire('aspire', request_seconds=0)
    assert lease['renew_after_seconds'] < lease['lease_seconds']
    for _ in range(5):
        now[0] += 10
        assert pool.renew(lease['lease_id'])['ok']
        assert pool.metrics()['aspire']['backends'][0]['active'] == 1
    now[0] += 21
    assert not pool.renew(lease['lease_id'])['ok']
    assert pool.metrics()['aspire']['backends'][0]['active'] == 0
    assert pool.metrics()['aspire']['finished']['lease_expired'] == 1


def test_released_unbounded_lease_stays_released():
    pool = ModelPools({'aspire': members(1)}, per_backend=1)
    lease = pool.acquire('aspire', request_seconds=0)
    pool.release(lease['lease_id'])
    assert not pool.renew(lease['lease_id'])['ok']
    assert not pool.leases


def test_optional_affinity_retains_session_and_spills_without_waiting():
    pool = ModelPools({'aspire': members(3)}, per_backend=2)
    first = pool.acquire('aspire', affinity_key='session-a')
    pool.release(first['lease_id'])
    second = pool.acquire('aspire', affinity_key='session-a')
    assert second['backend_index'] == first['backend_index']
    assert second['affinity_hit']
    third = pool.acquire('aspire', affinity_key='session-a')
    assert third['backend_index'] == second['backend_index']
    spilled = pool.acquire('aspire', affinity_key='session-a')
    assert spilled['backend_index'] != second['backend_index']
    assert not spilled['affinity_hit']
    assert spilled['queue_seconds'] < .1
    for lease in (second, third, spilled):
        pool.release(lease['lease_id'])


def test_affinity_does_not_mix_pools_or_grow_without_bound():
    pool = ModelPools({'aspire': members(2), 'capx': members(2)})
    for i in range(4100):
        lease = pool.acquire('aspire', affinity_key=str(i))
        pool.release(lease['lease_id'])
    assert len(pool.affinities) == 4096
    lease = pool.acquire('capx', affinity_key='4099')
    assert not lease['affinity_hit']
    assert lease['backend_index'] == 0
