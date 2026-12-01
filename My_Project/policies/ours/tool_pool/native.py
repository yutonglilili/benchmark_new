"""Real execution record adapter; it does not reimplement robot scoring/timing."""

import hashlib
import json
import os
from pathlib import Path

from .builder import Builder
from .storage import experiment_root, identity, publish, read_json
from .execution import execution_key


def sha_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def public_evidence_roots(trial):
    """The shared native format stores public evidence beside trial_*."""
    artifact = Path(trial["artifact_dir"])
    candidates = {
        artifact / "agent_evidence",
        artifact.parent / "agent_evidence",
        *artifact.glob("**/agent_evidence"),
    }
    return sorted(path for path in candidates if path.is_dir() and not path.is_symlink())


class NativeTrials:
    def __init__(self, root, config, task, gpus, *, cancelled=None):
        from robolab.benchmark.process_job import ProcessJobs

        self.root = experiment_root(root)
        self.config, self.task, self.gpus, self.cancelled = config, task, list(gpus), cancelled
        self.jobs = ProcessJobs(self.root / "native-jobs")
        from .resident_slots import ResidentSlots
        self.residents = ResidentSlots(self.root / "resident-workers", self.jobs, config["deployment"]["python"], cancelled)
        if not self.gpus:
            raise ValueError("native execution requires a worker GPU allocation")

    def failure_reason(self, job_id, terminal):
        job = self.jobs.directory(job_id)
        log = job / "worker.log"
        detail = ""
        if log.exists():
            with log.open("rb") as stream:
                stream.seek(max(0, log.stat().st_size - 8000))
                detail = stream.read().decode(errors="replace")
        return (f"native worker {terminal['process_stop_cause']}: {terminal.get('error') or ''}; "
                f"status: {job / 'status.json'}; log: {log}\n{detail[-4000:]}")

    def run(self, bundle, manifest, directory, sequence, *, phase="ours_development"):
        directory = Path(directory)
        from robolab.benchmark.cuda_mps import ensure_mps_available, MAP_KEY, quarantine_mps
        ensure_mps_available(self.gpus[(manifest["seed"] - 1) % len(self.gpus)])
        Builder.verify(bundle)
        key = execution_key(manifest)
        job_id = "native_" + identity({"key": key, "attempt": sequence, "phase": phase})
        request = {
            "bundle": bundle,
            "config": self.config,
            "task": self.task,
            "seed": manifest["seed"],
            "gpu": self.gpus[(manifest["seed"] - 1) % len(self.gpus)],
            "phase": phase,
            "execution_id": identity({"job_id": job_id, "root": str(self.root)}),
            "experiment_root": str(self.root),
            "policy_tmp": str(directory / "policy-tmp"),
        }
        publish(directory / "request.json", request)
        from robolab.benchmark.aspire_execution import ROOT

        spec = {
            "argv": [
                self.config["deployment"]["python"],
                "-B",
                "-m",
                "policies.ours.tool_pool.robot_job",
                str(directory / "request.json"),
            ],
            "cwd": str(ROOT),
            "budget_owner": "native_executor",
            "inherit_environment": True,
            "mps_record": json.loads(os.environ.get(MAP_KEY, '{}')).get(str(request['gpu'])),
        }
        observed = self.residents.dispatch(directory / "request.json", spec)
        job_id = observed.get("resident_job", job_id)
        base = dict(
            execution_id=request["execution_id"],
            execution_key=key,
            original_execution_manifest=manifest,
            task_id=manifest["task_id"],
            seed_id=manifest["seed"],
            source_program_hash=bundle["program_hash"],
            attempt_sequence=sequence,
            origin="real_execution",
            phase={
                "ours_development": "development",
                "ours_validation": "validation",
                "ours_heldout": "heldout",
            }[phase],
        )
        if observed["state"] != "terminal":
            quarantine_mps(spec['mps_record'], observed['error'])
            worker_file = self.jobs.directory(job_id) / 'worker.json'
            worker = read_json(worker_file)['owner'] if worker_file.exists() else None
            return base | {
                "terminal_label": "UNKNOWN",
                "trusted_terminal": False,
                "process_tree_stopped": False,
                "error": observed["error"],
                "process_owners": [*observed.get('status', {}).get('process_owners', []), observed.get('owner'), worker],
            }
        terminal = observed["result"]
        if terminal["process_stop_cause"] == "cancelled" and self.cancelled is not None and self.cancelled.is_set():
            raise InterruptedError("native execution cancelled; stop entire task")
        if terminal.get("error"):
            return base | dict(terminal_label="UNKNOWN",trusted_terminal=False,
                process_tree_stopped=terminal.get("service_process_tree_stopped",False),error=terminal["error"])
        response = directory / "native-response.json"
        if not terminal["process_tree_stopped"] or not response.is_file():
            return base | {
                "terminal_label": "UNKNOWN",
                "trusted_terminal": False,
                "process_tree_stopped": terminal["process_tree_stopped"],
                "error": self.failure_reason(job_id, terminal),
                "process_owners": terminal.get('process_owners', []),
            }
        value = read_json(response)
        from .monitor import load_trial_finish
        try:
            finish = load_trial_finish(directory / "request.json")
            if finish != value.get("trial_finish") or value.get("task_tmp") != request["policy_tmp"]:
                raise RuntimeError("native response ownership receipt mismatch")
        except (RuntimeError,FileNotFoundError) as exc:
            return base | dict(terminal_label="UNKNOWN",trusted_terminal=False,
                process_tree_stopped=terminal.get("service_process_tree_stopped",False),error=str(exc))
        if not finish["reusable"]:
            return base | dict(terminal_label="UNKNOWN",trusted_terminal=False,
                process_tree_stopped=terminal.get("service_process_tree_stopped",False),error="trial finalization is not trusted",trial_finish=finish)
        trial = value["trial"]
        if trial.get("status") != "complete":
            return base | {
                "terminal_label": "UNKNOWN",
                "trusted_terminal": False,
                "process_tree_stopped": terminal.get("service_process_tree_stopped",False),
                "error": trial.get("error", "native executor has no trusted terminal"),
            }
        native_path = Path(trial["native_result"])
        native = read_json(native_path)
        entries = [
            row
            for task in native["architectures"]["ours"]["protocols"][phase]["tasks"].values()
            for row in task["trials"]
        ]
        if (
            len(entries) != 1
            or entries[0]["instance_id"] != manifest["seed"]
            or entries[0].get("executed_code_sha256") != sha_file(bundle["code"])
            or entries[0].get("missing_result")
        ):
            raise ValueError("native terminal does not match the actual submitted program and seed")
        success = bool(trial["task_completed"])
        # Single-skill public scoring defines completion progress as 0/1;
        # composed-task progress is read only from the native task scorer.
        progress = trial["progress"]["score"] if "progress" in trial else float(success)
        from .checksums import FileDigests
        monitor_path = directory / "monitor.json"
        monitor = read_json(monitor_path)
        paths = [native_path, response, monitor_path]
        paths.extend(file for file in (directory / "context-index").glob("*") if file.is_file())
        facts = directory / "facts"
        for root in [facts, *public_evidence_roots(trial)]:
            paths.extend(file for file in root.rglob("*") if file.is_file() and not file.is_symlink())
        files = FileDigests().batch(paths)
        private_index = str(facts / "index.json") if (facts / "index.json").exists() else None
        from .monitor import call_index

        calls = call_index(monitor["calls"])
        publish(
            directory / "trace.json",
            {
                "complete": True,
                "files": files,
                "tool_call_index": calls,
                "monitor_ref": str(monitor_path),
                "private_fact_index": private_index,
            },
        )
        return base | {
            "trial_finish": finish,
            "service_process_tree_stopped": terminal.get("service_process_tree_stopped",False),
            "resident_lifecycle": terminal.get("isolation_scope", "retired"),
            "resident_job": terminal.get("resident_job"),
            "terminal_label": "S" if success else "F",
            "trusted_terminal": True,
            "process_tree_stopped": finish["process_tree_stopped"],
            "progress": progress,
            "original_occurred_at": trial["started_at"],
            "trace_ref": str(directory / "trace.json"),
            "trace_checksum": sha_file(directory / "trace.json"),
            "tool_call_index": calls,
            "failure_fingerprint": {
                key: trial.get(key, "unknown") for key in ("error_code", "stage_id", "exception_class")
            },
            "native_trial": trial,
            "execution_seconds": trial["execution_wall_seconds"],
        }

    def close(self):
        self.residents.close()
