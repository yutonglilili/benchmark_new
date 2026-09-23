import hashlib
import yaml

from scripts.prepare_harness_stage import ROOT, prepare


def test_stage_changes_scope_but_not_protocol_or_experiment(tmp_path):
    baseline_path = ROOT / 'campaigns/archive/20260923/aspire_qwen_128k_two_task_diagnostic.yaml'
    before = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
    baseline = yaml.safe_load(baseline_path.read_text())
    stage = yaml.safe_load(prepare(tmp_path / 'stage', 1).read_text())
    assert hashlib.sha256(baseline_path.read_bytes()).hexdigest() == before
    assert stage['protocol'] == baseline['protocol']
    assert stage['experiment'] == baseline['experiment']
    assert len(stage['tasks']) == 3
    assert all(task['instances'] == {'development': [1], 'validation': [5], 'evaluation': [9]}
               for task in stage['tasks'])
    assert stage['execution']['isaac_processes'] == 1
    assert stage['scheduler']['queue_path'] != baseline['scheduler']['queue_path']
