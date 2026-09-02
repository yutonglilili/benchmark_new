from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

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


def test_candidate_parser_uses_native_oracle_replay_output_directory(tmp_path):
    module = _load_script("evaluate_candidates")
    base = tmp_path / "candidate_A" / "eval" / "run"
    assert module.native_replay_output_dir(base) == (
        tmp_path / "candidate_A" / "eval" / "oracle" / "run"
    )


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


def test_complete_fix_loop_and_evosearch_protocol_files_are_present():
    fix_files = {
        "INSTRUCTIONS.md",
        "SKILL.md",
        "campaign-state-template.md",
        "clean-task-slate.md",
        "main-agent-prompt.md",
        "stage1-skill-acquisition-prompt.md",
        "stage2-evaluation-instance-prompt.md",
    }
    evo_files = {
        "INSTRUCTIONS.md",
        "SKILL.md",
        "clean-task-slate.md",
        "main-agent-prompt.md",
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
