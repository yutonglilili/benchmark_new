"""One predeclared development campaign with sequential pool inheritance."""

from pathlib import Path
import threading

from .tool_pool.config import PROTOCOL
from .tool_pool.controller import run_task
from .tool_pool.manifest import make_task_manifest, verify_task_manifest
from .tool_pool.native import sha_file
from .tool_pool.services import TaskServices
from .tool_pool.pool import Pool
from .tool_pool.storage import experiment_root, locked, publish, read_json


class OursCampaign:
    def __init__(self, config, root, *, task_manifests=None, fix_source=None, services_type=TaskServices, resume=False):
        self.config, self.root = config, experiment_root(root)
        self.resume = resume
        inputs = config.get("ours_inputs", {})
        self.manifest_source = task_manifests or inputs.get("task_manifests")
        source = fix_source or inputs.get("fix_source")
        self.fix_source = Path(source).resolve() if source else None
        if bool(self.manifest_source) == bool(self.fix_source):
            raise ValueError("supply exactly one completed Fix source")
        if config["ours"]["protocol_id"] != PROTOCOL:
            raise ValueError("incompatible Ours experiment")
        self.services_type, self.cancelled = services_type, threading.Event()
        publish(self.root / "protocol.json", {"protocol_id": PROTOCOL, "method": config["ours"]})

    def cancel(self):
        self.cancelled.set()

    def _manifest(self, task):
        frozen = self.root / "tasks" / task["task_id"] / "task_manifest.json"
        if frozen.exists():
            manifest = read_json(frozen)
            if sha_file(manifest["initial"]["path"]) != manifest["initial"]["sha256"]:
                raise ValueError("frozen initial Fix bytes changed")
            verify_task_manifest(manifest, self.config, task)
            return manifest
        if self.manifest_source:
            source = Path(self.manifest_source)
            if source.is_dir():
                supplied = read_json(source / (task["task_id"] + ".json"))
            else:
                supplied = read_json(source)
                supplied = supplied["tasks"][task["task_id"]] if "tasks" in supplied else supplied
            verify_task_manifest(supplied, self.config, task)
            return supplied
        state = read_json(self.fix_source / "aspire/state.json")["tasks"]
        source_id = task.get("source_task_id", task["task_id"])
        if state.get(source_id, {}).get("fix") != "complete":
            raise ValueError("initial Fix is not a completed frozen source task: " + source_id)
        source = self.fix_source / "aspire/tasks" / source_id / "development/fix_code.py"
        return make_task_manifest(self.config, task, source)

    def run(self, task_ids=None):
        from robolab.benchmark.model_policy import _json
        from robolab.benchmark.unified import worker_gpu_ids
        from robolab.eval.benchmark_results import aggregate_documents
        from robolab.agent_tools import create_default_registry

        tasks = {t["task_id"]: t for t in self.config["selected_tasks"]}
        order = self.config["ours"]["development_task_order"] or list(tasks)
        if task_ids is not None and set(task_ids) != set(order):
            raise ValueError("pool inheritance requires the frozen task order; resume the campaign as a whole")
        if len(set(order)) != len(order) or set(order) != tasks.keys():
            raise ValueError("development order must identify every selected task exactly once")
        shared = self.root / "library"
        registry = create_default_registry()
        apis = [
            {
                "tool_id": tid,
                "name": registry.definition(tid).spec.public_name,
                "signature": registry.definition(tid).spec.python_signature,
                "summary": registry.definition(tid).spec.summary,
            }
            for tid in sorted(registry.ids)
        ]
        publish(self.root / self.config["ours"]["initial_public_registry"], apis)
        pool = Pool(shared, apis)
        publish(
            shared / "campaign.json",
            dict(scope=self.config["ours"]["pool_scope_id"], order=order, start=pool.initial),
        )
        results = {}
        groups = self.config["runtime"]["gpu_groups"]
        with locked(shared / "campaign.lock"):
            base = pool.initial
            waves = []
            for number, tid in enumerate(order):
                gpus = worker_gpu_ids(self.config["runtime"], groups[number % len(groups)])
                if self.cancelled.is_set():
                    raise InterruptedError("campaign cancelled")
                root = self.root / "tasks" / tid
                publish(root / "pool_start.json", {"pool_ref": base})
                try:
                    manifest = publish(root / "task_manifest.json", self._manifest(tasks[tid]))
                    service = self.services_type(
                        self.config, tasks[tid], root, manifest, pool, shared, gpus, self.cancelled
                    )
                    service.cache.resume = self.resume
                    service.prior_waves = waves
                    result, base = run_task(service, base)
                    publish(root / "pool_end.json", {"pool_ref": base})
                    if result["status"] == "SYSTEM_BLOCKED":
                        results[tid] = result
                        break
                    waves.append(read_json(root / "wave_00.json"))
                    waves.extend(read_json(p) for p in sorted(root.glob("outer_*/wave.json")))
                    results[tid] = result
                except InterruptedError:
                    raise
                except Exception as exc:
                    results[tid] = {"status": "interrupted", "error": type(exc).__name__ + ": " + str(exc)}
                    _json(root / "interruption.json", results[tid])
                    break
                finally:
                    _json(
                        self.root / "state.json",
                        {"tasks": {k: {"status": v["status"]} for k, v in results.items()}},
                    )
        docs = [r["benchmark"] for r in results.values() if r["status"] == "complete"]
        if docs:
            _json(self.root / "benchmark_summary.json", aggregate_documents(docs))
        return int(len(docs) != len(order))
