import json

from robolab.benchmark.capx_launch_gate import wait_for_launch


def test_unpaused_seed_is_untouched(tmp_path):
    output = tmp_path/'capx/task/seed_9'
    wait_for_launch(output, output/'stage-status.json')
    assert not output.exists()


def test_only_marked_campaign_defers_before_simulator_start(tmp_path, monkeypatch):
    output = tmp_path/'one/capx/task/seed_9'
    marker = tmp_path/'one/pause-new-seeds.json'
    marker.parent.mkdir()
    marker.write_text('{}')
    other = tmp_path/'two/capx/task/seed_9'
    wait_for_launch(other, other/'stage-status.json')
    assert not other.exists()
    def release(_):
        state = json.loads((output/'stage-status.json').read_text())
        assert state['phase'] == 'scheduled_pause'
        assert state['deadline'] > state['updated_at']
        assert state['simulator_started'] is False
        marker.unlink()
    monkeypatch.setattr('robolab.benchmark.capx_launch_gate.time.sleep', release)
    wait_for_launch(output, output/'stage-status.json')
    assert (output/'launch-deferred.json').exists()
