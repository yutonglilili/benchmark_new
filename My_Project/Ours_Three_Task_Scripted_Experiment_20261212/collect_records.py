"""Archive public robot receipts and compact indexes without model transcripts."""
from pathlib import Path
from collections import Counter
import json
import shutil
import time
import hashlib

ROOT = Path(__file__).resolve().parent


def write_json(path, value):
    content = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if len(content.encode()) >= 100_000_000:
        raise ValueError(f"Archive file exceeds limit: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content)
    temporary.replace(path)


def collect():
    config = json.loads((ROOT / "configuration/process.json").read_text())
    source = Path(config["execution"]) / "ours/tasks"
    summary = {"updated_at": time.time(), "tasks": {}}
    for task in config["tasks"]:
        rows = []
        for path in sorted((source / task / "executions").glob("*/attempts/*/record.json")):
            record = json.loads(path.read_text())
            # Explicit field allowlist; model messages and internal reasoning excluded.
            row = {key: record.get(key) for key in (
                "execution_id", "execution_key", "attempt_sequence", "task_id",
                "seed_id", "phase", "terminal_label", "trusted_terminal",
                "execution_seconds", "source_program_hash", "failure_fingerprint",
                "trial_finish", "native_trial", "resident_lifecycle",
                "process_tree_stopped", "service_process_tree_stopped",
            )}
            row["source_record"] = str(path)
            relative = path.relative_to(source / task / "executions")
            write_json(ROOT / "results" / task / "executions" / relative, row)
            diagnostic = path.parent / 'policy_terminal.json'
            if diagnostic.exists():
                trace = json.loads((path.parent / 'trace.json').read_text())
                expected = trace.get('files', {}).get(str(diagnostic))
                actual = hashlib.sha256(diagnostic.read_bytes()).hexdigest()
                write_json(ROOT / 'results' / task / 'executions' / relative.parent / 'policy_terminal.json', {
                    'source': str(diagnostic),
                    'integrity_verified': expected is not None and expected == actual,
                    'terminal': json.loads(diagnostic.read_text()),
                })
            rows.append({key: row[key] for key in (
                "execution_key", "attempt_sequence", "seed_id", "phase",
                "terminal_label", "execution_seconds", "source_program_hash",
            )})
        write_json(ROOT / "results" / task / "execution_index.json", rows)
        groups = {}
        for row in rows:
            key = (row["phase"], row["source_program_hash"])
            group = groups.setdefault(key, {"phase": key[0], "source_program_hash": key[1],
                                            "attempt_count": 0, "labels": {}, "seed_ids": []})
            group["attempt_count"] += 1
            label = row["terminal_label"]
            group["labels"][label] = group["labels"].get(label, 0) + 1
            group["seed_ids"].append(row["seed_id"])
        write_json(ROOT / "results" / task / "execution_by_program.json", {
            "updated_at": time.time(),
            "note": "All recorded attempts grouped by phase and program. Includes retries; partial counts are not final rates.",
            "groups": list(groups.values()),
        })
        stages = []
        for path in sorted((source / task / "stages").rglob("terminal.json")):
            terminal = json.loads(path.read_text())
            stage = path.parent.relative_to(source / task / "stages")
            destination = ROOT / "results" / task / "stages" / stage
            stage_root = path.parent
            while not (stage_root / 'capability.json').exists() and stage_root != source / task / 'stages':
                stage_root = stage_root.parent
            acceptance = None
            for candidate in (path.parent / 'acceptance.json', stage_root / 'acceptance.json'):
                if candidate.exists():
                    value = json.loads(candidate.read_text())
                    if value.get('job') == terminal.get('job'):
                        acceptance = value
                        break
            if acceptance is not None:
                write_json(destination / 'acceptance.json', acceptance)
            elif (destination / 'acceptance.json').exists():
                (destination / 'acceptance.json').unlink()
            write_json(destination / "terminal.json", terminal)
            attempts = []
            for result_file in sorted((path.parent / "scripted/attempts").glob("*/result.json"),
                                      key=lambda item: item.stat().st_mtime):
                response_data = json.loads(result_file.read_text()).get("response", {})
                check = response_data.get("check", {})
                attempts.append({
                    "attempt_id": result_file.parent.name,
                    "source": str(result_file),
                    "ok": response_data.get("ok"),
                    "phase": response_data.get("phase"),
                    "ready_for_acceptance": response_data.get("ready_for_acceptance"),
                    "check_passed": check.get("passed"),
                    "sample_count": check.get("sample_count"),
                    "failures": check.get("failures", []),
                    "error": response_data.get("error"),
                })
            write_json(destination / "delivery_attempts.json", attempts)
            for filename in ("delivery.json", "budget.json"):
                artifact = path.parent / filename
                if artifact.exists():
                    write_json(destination / filename, json.loads(artifact.read_text()))
            # Final business artifacts and Host checks, never scratch/model logs.
            for directory in ("sealed_submission", "host_checks"):
                for artifact in (path.parent / directory).rglob("*"):
                    if not artifact.is_file() or artifact.is_symlink():
                        continue
                    if artifact.suffix not in (".json", ".py", ".md", ".txt"):
                        continue
                    if artifact.stat().st_size >= 100_000_000:
                        raise ValueError(f"Artifact exceeds archive limit: {artifact}")
                    target = destination / artifact.relative_to(path.parent)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target.with_suffix(target.suffix + ".tmp")
                    shutil.copyfile(artifact, temporary)
                    temporary.replace(target)
            response = Path(terminal.get("response_ref", ""))
            usage = {}
            if response.is_file():
                raw_response = json.loads(response.read_text())
                payload = raw_response.get("payload", raw_response)
                usage = {key: payload.get(key) for key in (
                    "usage", "usage_known", "usage_unknown", "usage_accounting",
                    "duration_ms", "num_turns", "total_cost_usd", "terminal_reason",
                )}
                write_json(destination / "usage.json", usage)
            stages.append({"stage": str(stage), "delivery_eligible": terminal.get("delivery_eligible"),
                           "accepted": acceptance is not None,
                           "scripted_read_batches": len(list((path.parent / "scripted/reads").glob("*.json"))),
                           "scripted_delivery_attempts": len(attempts),
                           "shell_call_logs": len(list((path.parent / "workspace/outputs/.bash").glob("*/stderr.txt"))),
                           "usage": usage.get("usage"),
                           "usage_known": usage.get("usage_known"),
                           "usage_unknown": usage.get("usage_unknown")})
        write_json(ROOT / "results" / task / "stage_index.json", stages)
        for filename in ("feedback.json", "receipt.json", "search_exit.json", "problem_state.json", "wave.json",
                         "deployment_manifest.json", "outer_receipt.json", "maintenance_receipt.json"):
            for artifact in (source / task).glob(f"outer_*/**/{filename}"):
                write_json(ROOT / "results" / task / artifact.relative_to(source / task),
                           json.loads(artifact.read_text()))
        summary["tasks"][task] = {
            "completed_attempts": len(rows),
            "labels_all_programs_and_attempts": dict(Counter(row["terminal_label"] for row in rows)),
            "note": "Interim counts across programs and attempts; not final benchmark success rate.",
            "model_terminal_records": len(stages),
            "accepted_stage_deliveries": sum(stage['accepted'] for stage in stages),
        }
    write_json(ROOT / "results/progress.json", summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    collect()
