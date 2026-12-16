"""Parallel execution of frozen programs on independent benchmark cohorts."""
from pathlib import Path

from .execution import ExecutionCache, bundle_execution_manifest, run_native_slots
from .manifest import native_config_hash
from .storage import publish


def evaluate_programs(native, bundles, manifest, seeds, output, phase, *, workers, resume):
    from robolab.benchmark.aspire_execution import summarize
    from .builder import Builder
    bundles = {pid:Builder.verify(bundle) for pid,bundle in bundles.items()}
    if any(pid != bundle["program_id"] for pid,bundle in bundles.items()):
        raise RuntimeError("evaluation program identity mismatch")

    if hasattr(native, "close"):
        native.close()  # Phase boundary; no development resident enters evaluation.

    cache = ExecutionCache(Path(output)/'executions_store', resume=resume,
        run_trial=lambda b,m,d,a: native.run(b,m,d,a,phase=phase))
    cache.workers, cache.gpus = workers, native.gpus
    cache.retire_native = getattr(native, "close", None)
    jobs = [(pid, bundle, seed) for pid, bundle in bundles.items() for seed in seeds]
    config_hash = native_config_hash(native.config, native.task, phase)
    manifests = {pid: bundle_execution_manifest(bundle, manifest) for pid, bundle in bundles.items()}

    def run_seed(job):
        pid, bundle, seed = job
        physical = dict(manifests[pid], seed=seed, execution_config_hash=config_hash, capture_requirements={})
        record, _ = cache.ensure(bundle, physical)
        return pid, record['native_trial']
    grouped = {pid:[] for pid in bundles}
    for pid, trial in run_native_slots(jobs, cache, run_seed):
        grouped[pid].append(trial)
    result = dict(stage='S17' if phase == 'ours_validation' else 'S19',phase=phase,
        candidates=[dict(summarize(sorted(rows,key=lambda t:t['instance_id']),seeds,
        combo_task='combo_skill_tasks' in Path(native.task['task_file']).parts), candidate=pid)
        for pid,rows in grouped.items()])
    publish(Path(output)/'summary.json',result)
    return result
