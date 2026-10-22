from __future__ import annotations

import hashlib

import importlib.util

import json

from pathlib import Path

from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]

SCRIPT_ROOT = ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2"

RUNBOOK_ROOT = ROOT / "policies/ASPIRE/aspire/sim/.claude/lift2"

def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_script(name: str):
    path = SCRIPT_ROOT / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"lift2_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def test_freeze_snapshot_hashes_and_makes_skill_tree_read_only(tmp_path):
    module = _load_script("freeze_snapshot")
    source = tmp_path / "working"
    source.mkdir()
    (source / "skill.md").write_text("# promoted skill\n", encoding="utf-8")
    contract = tmp_path / "contract.json"
    contract.write_text('{"schema": 1}\n', encoding="utf-8")
    destination = tmp_path / "frozen"
    manifest = tmp_path / "frozen-manifest.json"

    result = module.freeze_snapshot(
        source,
        destination,
        manifest,
        [contract],
        metadata={"task": "apple_plate"},
    )

    assert result["frozen_files"] == [
        {"path": "skill.md", "sha256": _sha256(destination / "skill.md")}
    ]
    assert result["contract_inputs"][0]["sha256"] == _sha256(contract)
    assert result["metadata"] == {"task": "apple_plate"}
    assert (destination / "skill.md").stat().st_mode & 0o222 == 0
    assert destination.stat().st_mode & 0o222 == 0
    assert module.freeze_snapshot(source, destination, manifest, [contract]) == result
    # A missing manifest is completed from the existing matching snapshot.
    manifest.unlink()
    recovered = module.freeze_snapshot(source, destination, manifest, [contract])
    assert recovered['frozen_tree_sha256'] == result['frozen_tree_sha256']

def test_frozen_skill_companion_still_executes(tmp_path):
    import subprocess
    module = _load_script('freeze_snapshot')
    source = tmp_path/'working';source.mkdir()
    script = source/'companion.sh'
    script.write_text('#!/bin/sh\nprintf "usable companion"\n');script.chmod(0o755)
    destination = tmp_path/'frozen'
    module.freeze_snapshot(source,destination,tmp_path/'manifest.json',[])
    result = subprocess.run([str(destination/'companion.sh')],capture_output=True,text=True,check=True)
    assert result.stdout=='usable companion'
    assert (destination/'companion.sh').stat().st_mode & 0o222 == 0


def test_freeze_snapshot_recovers_published_tree_without_manifest(tmp_path):
    module = _load_script("freeze_snapshot")
    source = tmp_path / "working"
    source.mkdir()
    (source / "skill.md").write_text("skill\n", encoding="utf-8")
    destination = tmp_path / "frozen"
    destination.mkdir()
    (destination / "skill.md").write_bytes((source / "skill.md").read_bytes())
    contract = tmp_path / "contract.json"
    contract.write_text("{}\n", encoding="utf-8")
    manifest = tmp_path / "frozen-manifest.json"
    
    result = module.freeze_snapshot(
        source, destination, manifest, [contract], metadata={"task": "one"}
    )

    assert manifest.is_file()
    assert result["frozen_tree_sha256"]
    assert (destination / "skill.md").stat().st_mode & 0o222 == 0

def test_promotion_verify_rejects_working_library_drift(tmp_path):
    module = _load_script("record_skill_promotion")
    library = tmp_path / "skill-library" / "working"
    library.mkdir(parents=True)
    skill = library / "skill.md"
    skill.write_text("before\n", encoding="utf-8")
    findings = tmp_path / "tasks" / "task_one" / "development" / "findings.md"
    findings.parent.mkdir(parents=True)
    findings.write_text("evidence\n", encoding="utf-8")

    module.begin_promotion(tmp_path, suite="lift2", task="task_one")
    skill.write_text("after\n", encoding="utf-8")
    module.finish_promotion(tmp_path, suite="lift2", task="task_one")
    module.verify_promotion(tmp_path, suite="lift2", task="task_one")

    skill.write_text("drifted\n", encoding="utf-8")
    with pytest.raises(ValueError, match="drifted after promotion"):
        module.verify_promotion(tmp_path, suite="lift2", task="task_one")

@pytest.mark.parametrize('timeout_seed', [None, 2])
def test_frozen_replay_merges_native_writer_results(tmp_path, timeout_seed):
    from policies.aspire_family.evaluate import _write_benchmark_results
    module = _load_script('run_frozen_program')
    output = tmp_path / 'attempt/run'
    protocol = 'aspire_evosearch_development'
    code = tmp_path / 'code.py'; code.write_text('print(1)\n')
    for seed in (1, 2):
        run = output / 'oracle' / f'seed_{seed:04d}'; run.mkdir(parents=True)
        if seed == timeout_seed:
            (run / 'terminal_status.json').write_text(json.dumps({'status':'policy_timeout','error':'600s'}))
            continue
        trial = run / f'trial_01_sandboxrc_0_reward_{float(seed==1):.3f}_taskcompleted_{int(seed==1)}'
        trial.mkdir(); (trial / 'code.py').write_bytes(code.read_bytes())
        (run / 'oracle_code.py').write_bytes(code.read_bytes())
        args = SimpleNamespace(model='frozen-replay', protocol=protocol, evaluation_mode='fast',
            instance_ids=[seed], replay_code=code, task_file=ROOT/'robolab/tasks/apple_plate.py',
            service_config=ROOT/'configs/agent_tools/services_local_models.yaml')
        _write_benchmark_results(args=args, task_name='task', run_output_dir=run,
            generated_config=run/'config.yaml', elapsed_time_s=1., run_error=None)
    module._merge_scene_seed_results(output_dir=output, instance_ids=[1,2], protocol=protocol, task_name='task')
    merged = json.loads((output.parent / 'oracle' / output.name / 'benchmark_results.json').read_text())
    group = merged['architectures']['aspire']['protocols'][protocol]
    trials = group['tasks']['task']['trials']
    assert merged['requested_instance_ids']==[1,2]
    assert [t['instance_id'] for t in trials]==[1,2]
    assert [t['trial'] for t in trials]==[1,2]
    assert group['trial_count']==2 and group['success_count']==1
    assert merged['isolated_schema_v2_replays']
    if timeout_seed:
        assert trials[1]['terminal_status']=='policy_timeout'
