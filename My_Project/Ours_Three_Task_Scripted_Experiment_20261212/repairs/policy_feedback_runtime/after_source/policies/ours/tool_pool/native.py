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
        from robolab.benchmark.cuda_mps import MAP_KEY, quarantine_mps
        bundle = Builder.verify(bundle)
        key = execution_key(manifest)
        original=directory/"request.json"
        if original.exists():
            saved=read_json(original)
            if execution_key(saved["execution_manifest"])!=key:
                raise RuntimeError("original native request physical identity mismatch")
            bundle=Builder.verify(saved["bundle"])
            manifest=saved["execution_manifest"]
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
            "execution_manifest":manifest,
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
        def unknown_record(error, finish=None):
            from .resident_slots import confirm_original_stop
            result_file=self.jobs.directory(job_id)/"result.json"
            terminal=read_json(result_file) if result_file.exists() else None
            evidence = dict(request=str(directory/"request.json"),request_identity=identity(request),
                            job_id=job_id,terminal=terminal,observation_state=observed["state"])
            observed_result=observed.get("result",{})
            raw = [*observed_result.get("process_owners",[]),*observed.get("status",{}).get("process_owners",[])]
            if "owner" in observed:raw.append(observed["owner"])
            for name in ("owner.json","worker.json","launch.json"):
                file=self.jobs.directory(job_id)/name
                if file.exists():raw.append(read_json(file).get("owner"))
            dispatch=directory/"resident_dispatch.json"
            if dispatch.exists():evidence["resident_dispatch"]=read_json(dispatch)
            if terminal is not None:
                evidence.update(terminal_ref=str(result_file),terminal_identity=identity(terminal))
            owners={};complete=True
            for owner in raw:
                if (not isinstance(owner,dict) or set(owner)!={"pid","started","boot_id"}
                        or type(owner["pid"]) is not int or not str(owner["started"]).isdigit() or not owner["boot_id"]):
                    complete=False
                    continue
                owners[(owner["pid"],owner["started"],owner["boot_id"])]=owner
            stopped=False
            try:
                confirm_original_stop(dict(state="terminal" if terminal is not None else "unknown",result=terminal or {}),
                                      binding=dict(job_id=job_id))
                stopped=True
            except RuntimeError:pass
            response_file = directory / "native-response.json"
            response = read_json(response_file) if response_file.exists() else {}
            return base | dict(terminal_label="UNKNOWN",trusted_terminal=False,process_tree_stopped=stopped,
                failure_phase=response.get("trial",{}).get("failure_phase"),
                service_process_tree_stopped=stopped,trial_process_tree_stopped=finish.get("process_tree_stopped") if finish else None,
                isolation_scope=observed_result.get("isolation_scope","service/job retirement required"),
                process_owners=list(owners.values()),owner_identities_valid=complete and bool(raw),original_process_owners=raw,
                stop_evidence=evidence,error=error,trial_finish=finish,diagnostics=observed.get("diagnostics",{}))
        if observed["state"] != "terminal":
            quarantine_mps(spec['mps_record'], observed['error'])
            return unknown_record(observed["error"])
        terminal = observed["result"]
        if terminal["process_stop_cause"] == "cancelled" and self.cancelled is not None and self.cancelled.is_set():
            raise InterruptedError("native execution cancelled; stop entire task")
        if terminal.get("error"):
            return unknown_record(terminal["error"])
        if observed.get("diagnostics",{}).get("receipt_error"):
            return unknown_record(observed["diagnostics"]["receipt_error"])
        response = directory / "native-response.json"
        if not terminal["process_tree_stopped"] or not response.is_file():
            return unknown_record(self.failure_reason(job_id,terminal))
        value = read_json(response)
        from .monitor import load_trial_finish
        monitor_path = directory / "monitor.json"
        try:
            monitor_bytes = monitor_path.read_bytes()
            monitor_record = read_json(monitor_path,data=monitor_bytes)
            finish = load_trial_finish(directory / "request.json",request=request,monitor=monitor_record)
            if finish != value.get("trial_finish") or value.get("task_tmp") != request["policy_tmp"]:
                raise RuntimeError("native response ownership receipt mismatch")
        except (RuntimeError,FileNotFoundError) as exc:
            return unknown_record(str(exc))
        if not finish["reusable"]:
            return unknown_record("trial finalization is not trusted",finish)
        trial = value["trial"]
        if trial.get("status") != "complete":
            return unknown_record(trial.get("error","native executor has no trusted terminal"),finish)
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
            or entries[0].get("executed_code_sha256") != bundle["hashes"]["code.py"]
            or entries[0].get("missing_result")
        ):
            raise ValueError("native terminal does not match the actual submitted program and seed")
        success = bool(trial["task_completed"])
        # Single-skill public scoring defines completion progress as 0/1;
        # composed-task progress is read only from the native task scorer.
        progress = trial["progress"]["score"] if "progress" in trial else float(success)
        from .checksums import FileDigests
        from .monitor import load_monitor
        monitor = load_monitor(monitor_path, record=monitor_record)
        from .rebuffer import public_trace, externalize
        from .views import link_object
        public_assets = {}
        content = public_trace(monitor, dict(execution_id=base["execution_id"],
            source_program_hash=base["source_program_hash"], seed=base["seed_id"], terminal_status="complete",
            task_outcome="success" if success else "failure", progress=progress), hashlib.sha256(monitor_bytes).hexdigest())
        content = externalize(content, public_assets, self.root.parent.parent / "library/objects", "public_assets")
        for name, data in public_assets.items():
            link_object(self.root.parent.parent / "library/objects", directory / name, data)
        public_path = directory / "public_trace.json"
        publish(public_path, content)
        paths = [native_path, response, monitor_path, public_path, *(directory / name for name in public_assets)]
        from .program_diagnostics import policy_exception
        policy_terminal = {key: trial.get(key) for key in ('execution_success', 'sandbox_rc')}
        policy_terminal['exception'] = None
        summary_path = Path(trial['summary_path']) if trial.get('summary_path') else None
        if (policy_terminal['execution_success'] is False or policy_terminal['sandbox_rc'] not in (None, 0)) and summary_path is not None and summary_path.is_file():
            with summary_path.open('rb') as stream:
                stream.seek(max(0, summary_path.stat().st_size - 65536))
                policy_terminal['exception'] = policy_exception(stream.read().decode(errors='replace'))
            paths.append(summary_path)
            policy_terminal['summary_sha256'] = sha_file(summary_path)
        policy_terminal_path = directory / 'policy_terminal.json'
        publish(policy_terminal_path, policy_terminal)
        paths.append(policy_terminal_path)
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
                "public_trace_ref": str(public_path),
                "policy_terminal_ref": str(policy_terminal_path),
                "private_fact_index": private_index,
            },
        )
        return base | {
            "trial_finish": finish,
            "service_process_tree_stopped": observed.get("diagnostics",{}).get(
                "service_process_tree_stopped",terminal.get("service_process_tree_stopped",False)),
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
