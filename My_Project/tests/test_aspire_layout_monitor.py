from scripts.monitor_qwen_aspire_layout import snapshot


def test_monitor_does_not_count_versioned_sibling_root(monkeypatch, tmp_path):
    root = tmp_path / 'run'
    root.mkdir()
    listing = (
        'PID PPID COMMAND\n'
        f'100 1 python /project/scripts/isaac_sim_worker.py --campaign-root {root}/runs/group_0\n'
        f'101 1 python /project/scripts/isaac_sim_worker.py --campaign-root {root}_v2/runs/group_2\n'
        '102 100 python -m policies.aspire_family.persistent_evaluate\n'
        '103 101 python -m policies.aspire_family.persistent_evaluate\n'
        '104 100 python /project/evaluate_candidates.py\n'
        '105 104 python -m policies.aspire_family.persistent_evaluate\n'
    )
    monkeypatch.setattr('scripts.monitor_qwen_aspire_layout.subprocess.check_output',
                        lambda *a, **k: listing)
    result = snapshot(root)
    assert result['queue_workers_alive'] == 1
    assert result['resident_processes_alive'] == 2


def test_includes_native_development_actor_records_without_evidence_copies(monkeypatch, tmp_path):
    import json
    from scripts.audit_aspire_layout_results import audit
    task = tmp_path / 'runs/group_1/tasks/navigation'
    for prefix in ('', 'development/', 'reasoning/evidence/'):
        path = task / (prefix + 'agent-invocations/actor/turn_001/response.json')
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'api_calls': [{'status': 'completed', 'duration_ms': 100}]}))
    monkeypatch.setattr('scripts.monitor_qwen_aspire_layout.subprocess.check_output',
                        lambda *a, **k: 'PID PPID COMMAND\n')
    assert snapshot(tmp_path)['recorded_api_calls'] == 2
    assert audit(tmp_path)['groups']['group_1']['recorded_request_cycles'] == 2
