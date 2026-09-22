import json

from scripts.audit_capx_layout_results import audit


def test_audit_does_not_hide_errors_behind_success(tmp_path):
    item = dict(worker=0, replica=0, task='navigation', seed=9, endpoint='local')
    (tmp_path / 'placement.json').write_text(json.dumps([item]))
    (tmp_path / 'results.json').write_text(json.dumps([{**item, 'returncode': 0}]))
    log = tmp_path / 'replica_0/navigation/seed_9/pilot.log'
    log.parent.mkdir(parents=True)
    log.write_text('Time taken to query model: 10.00 seconds\n'
                   '[Single Model Ensemble] model temp=0.3 FAILED: Read timed out\n'
                   'ValueError: Unknown destination\nValueError: Unknown destination\n'
                   'Trial 1 timed out (attempt 1/3). Retrying...\n'
                   'Task success rate: 1/1 (1.000)\n')
    result = audit(tmp_path)
    assert result['provisional'] is False
    assert result['successful_tasks_reported'] == 1
    assert result['candidate_request_failures'] == 1
    assert result['trial_timeout_retry_events'] == 1
    assert result['workers_with_runtime_errors'] == [0]
    assert result['workers'][0]['runtime_error_messages'] == ['ValueError: Unknown destination']
    assert result['completed_query_seconds']['max'] == 10


def test_no_results_is_provisional_not_success(tmp_path):
    (tmp_path / 'placement.json').write_text(json.dumps([
        dict(worker=0, replica=0, task='banana', seed=9, endpoint='local')]))
    result = audit(tmp_path)
    assert result['provisional'] is True
    assert result['finished_workers'] == 0
    assert result['workers'][0]['task_success'] is None
    assert result['completed_query_seconds']['max'] is None
