from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_ROOT = ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2"
RUNBOOK_ROOT = ROOT / "policies/ASPIRE/aspire/sim/.claude/lift2"


def _load_script(name: str):
    path = SCRIPT_ROOT / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"lift2_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    with pytest.raises(FileExistsError, match="destination"):
        module.freeze_snapshot(
            source,
            destination,
            tmp_path / "other-manifest.json",
            [contract],
        )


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


def test_candidate_discovery_requires_code_and_ranking_is_deterministic(tmp_path):
    module = _load_script("evaluate_candidates")
    for name in ("candidate_A", "candidate_B"):
        candidate = tmp_path / name
        candidate.mkdir()
        (candidate / "code.py").write_text(f"# {name}\n", encoding="utf-8")
    ignored = tmp_path / "candidate_C"
    ignored.mkdir()

    assert tuple(module.discover_candidates(tmp_path)) == (
        "candidate_A",
        "candidate_B",
    )
    ranked = module.rank_candidates(
        [
            {
                "candidate": "candidate_B",
                "success_rate": 0.5,
                "average_reward": 0.8,
                "execution_error_count": 0,
            },
            {
                "candidate": "candidate_A",
                "success_rate": 0.5,
                "average_reward": 0.8,
                "execution_error_count": 0,
            },
            {
                "candidate": "candidate_C",
                "success_rate": 1.0,
                "average_reward": 0.1,
                "execution_error_count": 2,
            },
        ]
    )
    assert [item["candidate"] for item in ranked] == [
        "candidate_C",
        "candidate_A",
        "candidate_B",
    ]


def test_candidate_main_parallel_workers_write_one_ranked_summary(
    monkeypatch, tmp_path
):
    module = _load_script("evaluate_candidates")
    for name in ("candidate_A", "candidate_B"):
        candidate = tmp_path / name
        candidate.mkdir()
        (candidate / "code.py").write_text("RESULT = True\n", encoding="utf-8")
    task_file = tmp_path / "task.py"
    task_file.write_text("TASK = True\n", encoding="utf-8")
    services = tmp_path / "services.yaml"
    services.write_text("services: []\n", encoding="utf-8")
    calls = []

    def fake_evaluate(candidate, _code_path, instance_id, **_kwargs):
        calls.append((candidate, instance_id))
        return {
            "trial": 1,
            "instance_id": instance_id,
            "task_completed": candidate == "candidate_B",
            "reward": 1.0 if candidate == "candidate_B" else 0.0,
            "execution_success": True,
            "sandbox_rc": 0,
            "artifact_dir": None,
        }

    monkeypatch.setattr(module, "_evaluate_one_seed", fake_evaluate)
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "evaluate_candidates.py",
            "--iteration-dir", str(tmp_path),
            "--task-file", str(task_file),
            "--instance-ids", "1", "2",
            "--service-config", str(services),
            "--protocol", "aspire_evosearch_development",
            "--expected-candidates", "2",
            "--parallel-workers", "4",
        ],
    )

    assert module.main() == 0
    summary = json.loads((tmp_path / "iter_summary.json").read_text())
    assert sorted(calls) == sorted([
        ("candidate_A", 1), ("candidate_B", 1),
        ("candidate_A", 2), ("candidate_B", 2),
    ])
    # Candidate/seed pairs can use more workers than the seed count.
    assert summary["configured_parallel_workers"] == 4
    assert summary["parallel_workers"] == 4
    assert summary["scheduling_unit"] == "candidate_seed_bundle"
    assert summary["best_candidate"] == "candidate_B"


def test_candidate_seed_timeout_is_scored_without_stopping_other_jobs(
    monkeypatch, tmp_path
):
    module = _load_script("evaluate_candidates")
    for name in ("candidate_A", "candidate_B"):
        candidate = tmp_path / name
        candidate.mkdir()
        (candidate / "code.py").write_text("RESULT = True\n", encoding="utf-8")
    task_file = tmp_path / "task.py"
    task_file.write_text("TASK = True\n", encoding="utf-8")
    services = tmp_path / "services.yaml"
    services.write_text("services: []\n", encoding="utf-8")

    def timed_out(*_args, **_kwargs):
        raise module.subprocess.TimeoutExpired(["runner"], 600)

    monkeypatch.setattr(module, "_run_candidate_process", timed_out)
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "evaluate_candidates.py", "--iteration-dir", str(tmp_path),
            "--task-file", str(task_file), "--instance-ids", "1", "2",
            "--service-config", str(services), "--protocol", "aspire_evosearch_development",
            "--expected-candidates", "2", "--parallel-workers", "2",
            "--seed-timeout-seconds", "600",
        ],
    )

    assert module.main() == 0
    summary = json.loads((tmp_path / "iter_summary.json").read_text())
    assert summary["seed_timeout_seconds"] == 600
    assert all(item["trial_count"] == 2 for item in summary["candidates"])
    assert all(
        trial["terminal_status"] == "policy_timeout"
        for item in summary["candidates"] for trial in item["trials"]
    )


def test_candidate_watchdog_interrupt_is_classified_as_policy_timeout(
    monkeypatch, tmp_path
):
    module = _load_script("evaluate_candidates")
    candidate = tmp_path / "candidate_A"
    candidate.mkdir()
    code = candidate / "code.py"
    code.write_text("RESULT = True\n", encoding="utf-8")
    task_file = tmp_path / "task.py"
    task_file.write_text("TASK = True\n", encoding="utf-8")
    services = tmp_path / "services.yaml"
    services.write_text("services: []\n", encoding="utf-8")

    def interrupted(_command, *, log, **_kwargs):
        log.write("Trial 1: soft timeout after 180s, interrupting worker\n")
        log.flush()
        return module.subprocess.CompletedProcess(["runner"], 1)

    monkeypatch.setattr(module, "_run_candidate_process", interrupted)
    args = SimpleNamespace(
        seed_file=None,
        protocol="aspire_evosearch_development",
        evaluation_mode="fast",
        retry_eula_terminal=False,
        resume=False,
        seed_timeout_seconds=180,
    )

    trial = module._evaluate_one_seed(
        "candidate_A",
        code,
        1,
        args=args,
        passthrough=[],
        iteration_dir=tmp_path,
        task_file=task_file,
        service_config=services,
        runner=tmp_path / "runner.py",
    )

    assert trial["terminal_status"] == "policy_timeout"
    manifest = json.loads(
        (
            candidate
            / "evaluation_attempts/seed_0001/attempt_001/attempt-manifest.json"
        ).read_text(encoding="utf-8")
    )
    assert manifest["status"] == "policy_timeout"


def test_candidate_parser_uses_native_oracle_replay_output_directory(tmp_path):
    module = _load_script("evaluate_candidates")
    base = tmp_path / "candidate_A" / "eval" / "run"
    assert module.native_replay_output_dir(base) == (
        tmp_path / "candidate_A" / "eval" / "oracle" / "run"
    )


def test_frozen_replay_merges_isolated_schema_v2_seed_results(tmp_path):
    module = _load_script("run_frozen_program")
    output = tmp_path / "attempt" / "run"
    for seed in (1, 2):
        run = output / "oracle" / f"seed_{seed:04d}"
        run.mkdir(parents=True)
        payload = {
            "schema_version": 2,
            "run_status": "complete",
            "protocol": "aspire_evosearch_development",
            "requested_instance_ids": [seed],
            "tasks": {
                "task": {
                    "trials": [
                        {
                            "instance_id": seed,
                            "task_completed": seed == 1,
                            "execution_success": True,
                            "reward": float(seed),
                        }
                    ]
                }
            },
        }
        (run / "benchmark_results.json").write_text(json.dumps(payload), encoding="utf-8")

    module._merge_scene_seed_results(
        output_dir=output,
        instance_ids=[1, 2],
        protocol="aspire_evosearch_development",
    )
    merged = json.loads(
        (output.parent / "oracle" / output.name / "benchmark_results.json").read_text()
    )
    assert merged["requested_instance_ids"] == [1, 2]
    assert [trial["instance_id"] for trial in merged["tasks"]["task"]["trials"]] == [1, 2]
    assert [trial["trial"] for trial in merged["tasks"]["task"]["trials"]] == [1, 2]
    assert merged["isolated_schema_v2_replays"] is True


def test_frozen_replay_merges_policy_timeout_and_keeps_full_denominator(tmp_path):
    module = _load_script("run_frozen_program")
    output = tmp_path / "attempt" / "run"
    completed = output / "oracle" / "seed_0001"
    completed.mkdir(parents=True)
    (completed / "benchmark_results.json").write_text(
        json.dumps({
            "schema_version": 2,
            "run_status": "complete",
            "protocol": "aspire_evosearch_development",
            "requested_instance_ids": [1],
            "tasks": {"task": {"trials": [{
                "instance_id": 1,
                "task_completed": True,
                "execution_success": True,
                "reward": 1.0,
            }]}},
        }),
        encoding="utf-8",
    )
    timed_out = output / "oracle" / "seed_0002"
    timed_out.mkdir(parents=True)
    terminal = timed_out / "terminal_status.json"
    terminal.write_text(
        json.dumps({"status": "policy_timeout", "error": "600s"}),
        encoding="utf-8",
    )

    module._merge_scene_seed_results(
        output_dir=output,
        instance_ids=[1, 2],
        protocol="aspire_evosearch_development",
    )

    merged = json.loads(
        (output.parent / "oracle" / output.name / "benchmark_results.json").read_text()
    )
    trials = merged["tasks"]["task"]["trials"]
    assert [trial["instance_id"] for trial in trials] == [1, 2]
    assert merged["trial_count"] == 2
    assert merged["failure_count"] == 1
    assert trials[1]["terminal_status"] == "policy_timeout"
    assert trials[1]["terminal_artifact"] == str(terminal.resolve())


def test_candidate_summary_preserves_missing_results(tmp_path):
    module = _load_script("evaluate_candidates")
    code = tmp_path / "code.py"
    code.write_text("pass\n", encoding="utf-8")
    output = tmp_path / "eval"
    first = output / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1"
    first.mkdir(parents=True)
    log = tmp_path / "runner.log"
    log.write_text("runner failed before trial two\n", encoding="utf-8")

    result = module._candidate_summary(
        "candidate_A",
        code,
        [7, 42],
        output,
        1,
        log,
    )

    assert result["command_returncode"] == 1
    assert result["evaluation_output_dir"] == str(output)
    assert result["trial_count"] == 2
    assert result["trials"][0]["instance_id"] == 7
    assert result["trials"][1]["instance_id"] == 42
    assert result["trials"][1]["missing_result"] is True
    assert result["execution_error_count"] == 1


def test_candidate_resume_abandons_partial_attempt_and_appends_new_attempt(
    monkeypatch, tmp_path
):
    module = _load_script("evaluate_candidates")
    candidate = tmp_path / "candidate_A"
    candidate.mkdir()
    code = candidate / "code.py"
    code.write_text("RESULT = True\n", encoding="utf-8")
    task_file = tmp_path / "task.py"
    task_file.write_text("TASK = True\n", encoding="utf-8")
    service_config = tmp_path / "services.yaml"
    service_config.write_text("services: {}\n", encoding="utf-8")
    expected = module._input_record(
        candidate="candidate_A",
        code_path=code,
        task_file=task_file,
        service_config=service_config,
        seed_file=None,
        instance_ids=[42],
        protocol="aspire_validation",
        evaluation_mode="diagnostic",
    )
    first = candidate / "evaluation_attempts" / "seed_0042" / "attempt_001"
    first.mkdir(parents=True)
    module._write_json(
        first / "attempt-manifest.json",
        {
            "schema_version": 1,
            "status": "running",
            "input": expected,
            "evaluation_output_dir": str(first / "oracle" / "run"),
        },
    )

    def fake_run(command, **_kwargs):
        base = Path(command[command.index("--output-dir") + 1])
        output = module.native_replay_output_dir(base)
        trial = output / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1"
        trial.mkdir(parents=True)
        executed = trial / "code.py"
        executed.write_bytes(code.read_bytes())
        (output / "benchmark_results.json").write_text(
            json.dumps(
                {
                    "protocol": "aspire_validation",
                    "run_status": "complete",
                    "requested_instance_ids": [42],
                    "tasks": {
                        "task": {
                            "trials": [
                                {
                                    "trial": 1,
                                    "instance_id": 42,
                                    "task_completed": True,
                                    "execution_success": True,
                                    "reward": 1.0,
                                    "sandbox_rc": 0,
                                    "artifact_dir": str(trial),
                                    "code_path": str(executed),
                                }
                            ]
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(module, "_run_candidate_process", lambda command, **kwargs: fake_run(command, **kwargs))
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "evaluate_candidates.py",
            "--iteration-dir",
            str(tmp_path),
            "--task-file",
            str(task_file),
            "--instance-ids",
            "42",
            "--service-config",
            str(service_config),
            "--protocol",
            "aspire_validation",
            "--expected-candidates",
            "1",
            "--resume",
        ],
    )

    assert module.main() == 0
    first_record = json.loads(
        (first / "attempt-manifest.json").read_text(encoding="utf-8")
    )
    second = candidate / "evaluation_attempts" / "seed_0042" / "attempt_002"
    second_record = json.loads(
        (second / "attempt-manifest.json").read_text(encoding="utf-8")
    )
    result = json.loads(
        (candidate / "candidate_result.json").read_text(encoding="utf-8")
    )
    assert first_record["status"] == "abandoned"
    assert second_record["status"] == "complete"
    assert result["input"]["evaluation_schema"] == 2
    assert result["trials"][0]["code_path"] == str(
        second / "oracle" / "run" / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1" / "code.py"
    )


def test_select_winner_requires_complete_validation_and_freezes_policy(tmp_path):
    module = _load_script("select_winner")
    fix = tmp_path / "fix.py"
    evo = tmp_path / "evo.py"
    fix.write_text("# fix\n", encoding="utf-8")
    evo.write_text("# evo\n", encoding="utf-8")
    summary = {
        "instance_ids": [105, 106],
        "ranking_rule": [
            "success_rate_desc",
            "average_reward_desc",
            "execution_error_count_asc",
            "candidate_name_asc",
        ],
        "candidates": [
            {
                "candidate": "candidate_fix",
                "trial_count": 2,
                "command_returncode": 0,
                "success_rate": 0.5,
                "average_reward": 0.5,
                "execution_error_count": 0,
                "trials": [{"trial": 1}, {"trial": 2}],
                "code_path": str(fix),
                "code_sha256": _sha256(fix),
            },
            {
                "candidate": "candidate_evosearch",
                "trial_count": 2,
                "command_returncode": 0,
                "success_rate": 1.0,
                "average_reward": 0.75,
                "execution_error_count": 0,
                "trials": [{"trial": 1}, {"trial": 2}],
                "code_path": str(evo),
                "code_sha256": _sha256(evo),
            },
        ],
    }
    summary_path = tmp_path / "validation.json"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    winner_policy = tmp_path / "frozen" / "winner-policy.py"
    winner_record = tmp_path / "frozen" / "winner-record.json"

    result = module.select_winner(
        summary_path,
        winner_policy,
        winner_record,
        expected_candidates=("candidate_fix", "candidate_evosearch"),
    )

    assert result["winner"] == "candidate_evosearch"
    assert winner_policy.read_text(encoding="utf-8") == "# evo\n"
    assert winner_policy.stat().st_mode & 0o222 == 0
    assert result["frozen_policy_sha256"] == _sha256(winner_policy)


def test_select_winner_rejects_partial_validation(tmp_path):
    module = _load_script("select_winner")
    code = tmp_path / "code.py"
    code.write_text("pass\n", encoding="utf-8")
    candidates = []
    for name in ("candidate_fix", "candidate_evosearch"):
        candidates.append(
            {
                "candidate": name,
                "trial_count": 2,
                "command_returncode": 0,
                "success_rate": 0.0,
                "average_reward": 0.0,
                "execution_error_count": 1,
                "trials": [
                    {"trial": 1},
                    {"trial": 2, "missing_result": name == "candidate_fix"},
                ],
                "code_path": str(code),
                "code_sha256": _sha256(code),
            }
        )
    summary = tmp_path / "partial.json"
    summary.write_text(
        json.dumps(
            {
                "instance_ids": [105, 106],
                "ranking_rule": ["success_rate_desc"],
                "candidates": candidates,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing validation result"):
        module.select_winner(
            summary,
            tmp_path / "winner.py",
            tmp_path / "winner.json",
            expected_candidates=("candidate_fix", "candidate_evosearch"),
        )


def test_select_winner_scores_schema_v2_policy_timeout(tmp_path):
    module = _load_script("select_winner")
    code = tmp_path / "code.py"
    code.write_text("pass\n", encoding="utf-8")
    candidate = {
        "candidate": "candidate_fix",
        "trial_count": 2,
        "command_returncode": 1,
        "success_rate": 0.0,
        "average_reward": 0.0,
        "execution_error_count": 1,
        "trials": [
            {"trial": 1, "terminal_status": "policy_timeout"},
            {"trial": 2, "execution_success": True},
        ],
        "input": {"evaluation_schema": 2},
        "code_path": str(code),
        "code_sha256": _sha256(code),
    }
    summary = tmp_path / "validation.json"
    summary.write_text(json.dumps({
        "instance_ids": [1, 2],
        "ranking_rule": ["success_rate_desc"],
        "candidates": [candidate],
    }), encoding="utf-8")

    result = module.select_winner(
        summary, tmp_path / "winner.py", tmp_path / "winner.json",
        expected_candidates=("candidate_fix",),
    )

    assert result["winner"] == "candidate_fix"


def test_complete_fix_loop_and_evosearch_protocol_files_are_present():
    fix_files = {
        "INSTRUCTIONS.md",
        "SKILL.md",
        "clean-task-slate.md",
        "stage1-skill-acquisition-prompt.md",
    }
    evo_files = {
        "INSTRUCTIONS.md",
        "SKILL.md",
        "clean-task-slate.md",
        "subagent-prompt.md",
        "skills/README.md",
        "skills/evosearch-iteration.md",
        "skills/motion-efficiency.md",
        "skills/push-contact-tasks.md",
        "skills/trace-diagnosis.md",
        "skills/wrist-rotation-blocking.md",
    }
    assert all((RUNBOOK_ROOT / "fix-loop" / path).is_file() for path in fix_files)
    assert all((RUNBOOK_ROOT / "evosearch" / path).is_file() for path in evo_files)

    fix_text = "\n".join(
        (RUNBOOK_ROOT / "fix-loop" / path).read_text(encoding="utf-8")
        for path in sorted(fix_files)
    ).lower()
    evo_text = "\n".join(
        (RUNBOOK_ROOT / "evosearch" / path).read_text(encoding="utf-8")
        for path in sorted(evo_files)
    ).lower()
    for token in ("coordinator", "actor", "promotion", "freeze", "held-out"):
        assert token in fix_text
    for token in (
        "coordinator",
        "actor",
        "candidate",
        "trace",
        "winner",
        "validation",
        "held-out",
    ):
        assert token in evo_text
    for forbidden_launcher in (
        "r1procontrolapi",
        "frankacontrolapi",
        "robosuite launch",
        "mujoco launch",
    ):
        assert forbidden_launcher not in fix_text
        assert forbidden_launcher not in evo_text


def test_candidate_gpu_slots_are_exclusive_and_released_after_failure(monkeypatch):
    import concurrent.futures
    import queue
    import threading
    import time
    module = _load_script('evaluate_candidates')
    slots = queue.Queue()
    for gpu in ['5', '6', '7']:
        slots.put(gpu)
    active = set()
    seen = []
    lock = threading.Lock()
    barrier = threading.Barrier(3)

    def fake_bundle(seed, candidates, *, gpu_id):
        with lock:
            assert gpu_id not in active
            active.add(gpu_id)
            seen.append((seed, gpu_id))
        try:
            if seed <= 3:
                barrier.wait(timeout=5)
            time.sleep(.01)
            if seed == 2:
                raise RuntimeError('infrastructure failure')
            return seed
        finally:
            with lock:
                active.remove(gpu_id)

    monkeypatch.setattr(module, '_evaluate_seed_bundle', fake_bundle)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        fs = [executor.submit(module._evaluate_seed_with_gpu, slots, seed, {})
              for seed in [1, 2, 3, 4]]
        assert fs[0].result() == 1
        with __import__('pytest').raises(RuntimeError, match='infrastructure'):
            fs[1].result()
        assert fs[2].result() == 3
        assert fs[3].result() == 4
    assert len(seen) == 4 and not active and slots.qsize() == 3
    assert {gpu for seed, gpu in seen[:3]} == {'5', '6', '7'}


def test_candidate_resident_pins_child_gpu_without_changing_parent(monkeypatch, tmp_path):
    module = _load_script('evaluate_candidates')
    monkeypatch.setenv('CUDA_VISIBLE_DEVICES', '6')
    captured = {}
    class Child:
        pass
    def fake_popen(*args, **kwargs):
        captured.update(kwargs)
        return Child()
    monkeypatch.setattr(module.subprocess, 'Popen', fake_popen)
    resident = module._ResidentReplayExecutor(cwd=tmp_path, gpu_id='7')
    child = resident._start()
    assert captured['env']['CUDA_VISIBLE_DEVICES'] == '7'
    assert module.os.environ['CUDA_VISIBLE_DEVICES'] == '6'
    module._RESIDENT_PROCESSES.discard(child)


def test_eight_residents_share_one_gpu_and_cover_all_candidate_seed_pairs(monkeypatch, tmp_path):
    import threading
    module = _load_script('evaluate_candidates')
    for label in 'ABCDEFGH':
        directory = tmp_path / f'candidate_{label}'
        directory.mkdir()
        (directory / 'code.py').write_text('RESULT = True\n')
    task = tmp_path / 'task.py'
    task.write_text('TASK = True\n')
    services = tmp_path / 'services.yaml'
    services.write_text('services: []\n')
    barrier = threading.Barrier(8)
    lock = threading.Lock()
    calls, residents = [], []

    class Resident:
        def __init__(self, cwd, gpu_id=None):
            self.gpu_id = gpu_id
            self.started = False
            self.closed = False
            residents.append(self)

        def close(self, force=False):
            self.closed = True

    def evaluate(candidate, path, seed, resident_executor, **kwargs):
        if not resident_executor.started:
            resident_executor.started = True
            barrier.wait(timeout=10)
        with lock:
            calls.append((candidate, seed, resident_executor.gpu_id))
        return dict(trial=1, instance_id=seed, task_completed=True, reward=1.0,
                    execution_success=True, sandbox_rc=0, artifact_dir=None)

    monkeypatch.setattr(module, '_ResidentReplayExecutor', Resident)
    monkeypatch.setattr(module, '_evaluate_one_seed', evaluate)
    monkeypatch.setattr(module.sys, 'argv', [
        'evaluate_candidates.py', '--iteration-dir', str(tmp_path),
        '--task-file', str(task), '--instance-ids', '1', '2', '3', '4',
        '--service-config', str(services), '--protocol', 'aspire_evosearch_development',
        '--parallel-workers', '8', '--gpu-ids', '0',
    ])
    assert module.main() == 0
    assert len(calls) == 32
    assert set(calls) == {(f'candidate_{c}', seed, '0') for c in 'ABCDEFGH' for seed in range(1, 5)}
    assert len(residents) == 8 and all(r.closed for r in residents)
    summary = json.loads((tmp_path / 'iter_summary.json').read_text())
    assert summary['parallel_workers'] == 8
    assert all(c['trial_count'] == 4 for c in summary['candidates'])


@pytest.mark.parametrize('workers', [1, 3, 4, 8, 12, 32, 64])
def test_candidate_seed_partition_has_no_duplicates_or_missing_jobs(workers):
    module = _load_script('evaluate_candidates')
    candidates = {str(i): Path(str(i)) for i in range(8)}
    count, bundles = module._candidate_seed_bundles([1, 2, 3, 4], candidates, workers)
    pairs = [(seed, candidate) for seed, subset in bundles for candidate in subset]
    assert count == min(workers, 32)
    assert len(pairs) == 32
    assert set(pairs) == {(seed, str(i)) for seed in range(1, 5) for i in range(8)}
    if workers == 8:
        assert len(bundles) == 8
        assert all(len(subset) == 4 for _, subset in bundles)
