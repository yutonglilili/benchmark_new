"""One predeclared development campaign with isolated task branches and a publication barrier."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import threading
from robolab.benchmark.cuda_mps import cleanup_on_exit

from .tool_pool.config import PROTOCOL
from .tool_pool.controller import run_task
from .tool_pool.manifest import import_fix, public_tool_catalog, refresh_execution_manifest
from .tool_pool.services import TaskServices
from .tool_pool.pool import Pool
from .tool_pool.storage import experiment_root, identity, locked, publish, publish_bytes, read_json


class OursCampaign:
    def __init__(self, config, root, *, fix_source=None, services_type=TaskServices, resume=False):
        self.config, self.root = config, experiment_root(root)
        self.resume = resume
        inputs = config.get("ours_inputs", {})
        source = fix_source or inputs.get("fix_source")
        if not source:
            raise ValueError("Ours needs a completed ASPIRE Fix source")
        self.fix_source = Path(source).resolve()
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
            return refresh_execution_manifest(manifest, self.config, task)
        return import_fix(self.config, task, self.fix_source, frozen.parent / "imported_fix")

    def run(self, task_ids=None):
        from robolab.benchmark.model_policy import _json
        from robolab.benchmark.unified import worker_gpu_ids
        from robolab.eval.benchmark_results import aggregate_documents

        tasks = {t["task_id"]: t for t in self.config["selected_tasks"]}
        order = self.config["ours"]["development_task_order"] or list(tasks)
        if task_ids is not None and set(task_ids) != set(order):
            raise ValueError("pool inheritance requires the frozen task order; resume the campaign as a whole")
        if len(set(order)) != len(order) or set(order) != tasks.keys():
            raise ValueError("development order must identify every selected task exactly once")
        from .tool_pool.interpretation import check_waves
        for existing in (self.root / "tasks").glob("*"):
            check_waves(existing)
        shared = self.root / "library"
        apis = public_tool_catalog()
        publish(self.root / "public_registry/current.json", apis)
        pool = Pool(shared, apis)
        width = self.config["ours"]["task_batch_size"]
        groups = self.config["runtime"]["gpu_groups"]
        batches = [order[i:i + width] for i in range(0, len(order), width)]
        allocations = [worker_gpu_ids(self.config["runtime"], group) for group in groups]
        if width > 1:
            needed = min(width, len(order))
            slots = [set(group) for group in allocations[:needed]]
            if len(slots) != needed or any(a & b for i, a in enumerate(slots) for b in slots[:i]):
                raise ValueError("parallel tasks require distinct worker GPU groups")
        publish(shared / "campaign.json", dict(scope=self.config["ours"]["pool_scope_id"], order=order,
                                              batches=batches, start=pool.initial))

        def develop(tid, gpus, start, history):
            if self.cancelled.is_set():
                raise InterruptedError("campaign cancelled")
            root = self.root / "tasks" / tid
            publish(root / "pool_start.json", {"pool_ref": start})
            manifest = self._manifest(tasks[tid])
            baseline = root / "task_manifest.json"
            if not baseline.exists():
                publish(baseline, manifest)
            manifest_file = root / "task_manifests" / (identity(manifest) + ".json")
            publish(manifest_file, manifest)
            _json(root / "current_task_manifest.json", dict(file=str(manifest_file), identity=identity(manifest)))
            branch = Pool(shared, apis, branch=root / "pool_branch") if width > 1 else pool
            service = self.services_type(self.config, tasks[tid], root, manifest, branch, shared, gpus, self.cancelled)
            service.cache.resume = self.resume
            service.prior_waves = history
            interrupted = root / "interruption.json"
            if self.resume and interrupted.is_file():
                history_file = root / "interruptions" / f"{interrupted.stat().st_mtime_ns}.json"
                publish_bytes(history_file, interrupted.read_bytes())
                interrupted.unlink()
            native=getattr(service,"native",None)
            with cleanup_on_exit(native.close if hasattr(native,"close") else lambda:None):
                result, end = run_task(service, start)
            if result["status"] == "complete":
                publish(root / "pool_end.json", {"pool_ref": end})
            return result, end, service

        results = {}
        with locked(shared / "campaign.lock"):
            base, waves = pool.initial, []
            for index, batch in enumerate(batches):
                directory = shared / "batches" / f"batch_{index + 1:02d}"
                publish(directory / "start.json", dict(tasks=batch, pool=base))
                completed = {}
                with ThreadPoolExecutor(max_workers=len(batch)) as executor:
                    pending = {
                        executor.submit(develop, tid, allocations[(index * width + pos) % len(allocations)]
                                        if width == 1 else allocations[pos], base, waves): tid
                        for pos, tid in enumerate(batch)
                    }
                    for future in as_completed(pending):
                        tid = pending[future]
                        try:
                            results[tid], end, service = future.result()
                            completed[tid] = (end, service)
                        except Exception as exc:
                            if isinstance(exc, InterruptedError) and self.cancelled.is_set():
                                raise
                            results[tid] = dict(status="interrupted", error=type(exc).__name__ + ": " + str(exc))
                            _json(self.root / "tasks" / tid / "interruption.json", results[tid])
                        _json(self.root / "state.json", {"tasks": {k: {"status": v["status"]} for k, v in results.items()}})
                if any(results[tid]["status"] != "complete" for tid in batch):
                    break
                ends = {tid: completed[tid][0] for tid in batch}
                for tid in batch:
                    root = self.root / "tasks" / tid
                    waves.append(read_json(root / "wave_00.json"))
                    waves.extend(read_json(p) for p in sorted(root.glob("outer_*/wave.json")))
                after = ends[batch[0]]
                if width > 1:
                    from .tool_pool.batch import merge_snapshots
                    snapshot, conflicts = merge_snapshots(pool.load(base), {tid: pool.load(end) for tid, end in ends.items()})
                    publish(directory / "conflicts.json", conflicts)
                    reporter = completed[batch[0]][1]
                    reporter.formal, reporter.prior_waves = snapshot, waves
                    stats = reporter.stats([], {})
                    snapshot["execution_stats_ref"] = identity(stats)
                    publish(shared / "statistics" / (identity(stats) + ".json"), stats)
                    after = pool.seal(snapshot)
                publish(directory / "merge.json", dict(before=base, branches=ends, after=after))
                base = after
        docs = [r["benchmark"] for r in results.values() if "benchmark" in r and r["status"] == "complete"]
        if docs:
            _json(self.root / "benchmark_summary.json", aggregate_documents(docs))
        return int(len(results) != len(order) or any(r["status"] != "complete" for r in results.values()))
