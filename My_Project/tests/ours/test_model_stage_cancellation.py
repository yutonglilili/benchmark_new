"""A resource stop must not become another bounded generation attempt."""
import json
from threading import Event

import pytest

from robolab.benchmark.agent_session import AgentSession
from policies.ours.scheduler import Budget, Journal, ModelStageTimeout


def test_cancelled_campaign_reserves_no_new_model_stage(tmp_path):
    stopped = Event()
    stopped.set()
    budget = Budget(tmp_path / 'budget.json', {'policy': 2})
    journal = Journal(tmp_path / 'stages', cancelled=stopped)
    with pytest.raises(InterruptedError):
        journal.model('prepare_001', {}, lambda: pytest.fail('must not call model'),
                      budget, 'policy')
    assert budget.remaining('policy') == 2
    assert not budget.path.exists()
    assert not journal.root.exists()


def test_harness_cancellation_propagates_without_consuming_next_preparation(tmp_path):
    stopped = Event()
    budget = Budget(tmp_path / 'budget.json', {'plan': 1, 'policy': 2})
    journal = Journal(tmp_path / 'stages', cancelled=stopped)

    def cancelled_harness():
        stopped.set()
        raise RuntimeError('cancelled: InterruptedError: Caller cancelled the model invocation')

    with pytest.raises(InterruptedError):
        journal.model('outer_001_plan', {}, cancelled_harness, budget, 'plan')
    stage = journal.root / 'outer_001_plan.json'
    assert json.loads(stage.read_text())['status'] == 'running'
    with pytest.raises(InterruptedError):
        journal.model('outer_001_policy_001', {}, lambda: None, budget, 'policy')
    assert budget.remaining('policy') == 2
    # A truly started but uncompleted attempt still consumes its original slot.
    resumed = Journal(journal.root)
    with pytest.raises(ModelStageTimeout, match='outer_001_plan'):
        resumed.model('outer_001_plan', {}, lambda: pytest.fail('must not retry'),
                     budget, 'plan')
    assert json.loads(stage.read_text())['status'] == 'timeout'
    assert budget.remaining('plan') == 0


def test_ordinary_generation_error_remains_invalid(tmp_path):
    budget = Budget(tmp_path / 'budget.json', {'policy': 2})
    journal = Journal(tmp_path / 'stages', cancelled=Event())

    def bad_generation():
        raise RuntimeError('invalid delivery')

    result = journal.model('prepare_001', {}, bad_generation, budget, 'policy')
    assert result['status'] == 'invalid'
    assert result['error'] == 'RuntimeError: invalid delivery'
    assert budget.remaining('policy') == 1


def test_completed_delivery_is_saved_even_if_stop_arrives_at_return(tmp_path):
    stopped = Event()
    budget = Budget(tmp_path / 'budget.json', {'plan': 1})
    journal = Journal(tmp_path / 'stages', cancelled=stopped)

    def delivered():
        stopped.set()
        return {'delivered': True}

    result = journal.model('plan', {}, delivered, budget, 'plan')
    assert result['status'] == 'complete'
    assert result['result'] == {'delivered': True}


def test_model_timeout_is_persisted_and_is_not_retried(tmp_path):
    budget = Budget(tmp_path / 'budget.json', {'actor': 2})
    journal = Journal(tmp_path / 'stages')
    calls = []

    def timed_out():
        calls.append(1)
        return {'terminal_reason': 'stage_time_exhausted', 'result': 'deadline'}

    first = journal.model('inner_001_generate', {}, timed_out, budget, 'actor', 't001')
    assert first['status'] == 'timeout'
    assert len(calls) == 1
    second = Journal(tmp_path / 'stages').model('inner_001_generate', {},
        lambda: calls.append(2), budget, 'actor', 't001')
    assert second['status'] == 'timeout'
    assert calls == [1]
    assert budget.remaining('actor', 't001') == 1


def test_agent_session_running_stage_is_failed_without_same_stage_retry(tmp_path):
    root = tmp_path / 'actor'
    root.mkdir()
    session = AgentSession({}, root, tmp_path / 'workspace')
    session.state['stages']['inner_001_generate'] = {
        'status': 'running', 'response': str(root / 'turn_001' / 'response.json')}
    session.path.write_text(json.dumps(session.state))
    result = session.run('inner_001_generate', 'unused', prepare_inputs=lambda: pytest.fail('must not retry'))
    assert result['terminal_reason'] == 'stage_time_exhausted'
    assert session.state['stages']['inner_001_generate']['status'] == 'timeout'
