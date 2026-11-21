"""Frozen-policy CLI over the existing shared TrialExecutor, not a new evaluator."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import signal
import sys

import yaml

from robolab.benchmark.aspire_execution import write_json
from robolab.benchmark.unified import ROOT, resolve, environment, worker_gpu_ids
from robolab.eval.benchmark_results import single_task_document
from policies.ours.config import PROTOCOLS
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.execution import ExecutionCache, bundle_execution_manifest
from policies.ours.tool_pool.manifest import make_task_manifest, native_config_hash
from policies.ours.tool_pool.native import NativeTrials
from policies.ours.tool_pool.storage import read_json
from threading import Event


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/benchmark/default.yaml")
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--replay-code", type=Path, required=True)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed-file", type=Path)
    parser.add_argument("--service-config", type=Path)
    parser.add_argument("--protocol", choices=PROTOCOLS, default="ours_heldout")
    parser.add_argument("--evaluation-mode", choices=("fast", "diagnostic", "full"))
    parser.add_argument("--gpu", type=int)
    parser.add_argument("--seed-timeout-seconds", type=int)
    parser.add_argument("--record-video", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    raw = yaml.safe_load(args.config.read_text())
    catalog = yaml.safe_load((ROOT / raw["tasks"]).read_text())
    task = next(
        (t for t in catalog["tasks"] if (ROOT / t["task_file"]).resolve() == args.task_file.resolve()), None
    )
    if task is None:
        parser.error("--task-file must be a task from the selected benchmark catalog")
    if len(args.instance_ids) != len(set(args.instance_ids)) or any(seed < 1 for seed in args.instance_ids):
        parser.error("--instance-ids must be distinct positive integers")
    config = resolve(
        args.config,
        "ours",
        tasks=[task["task_id"]],
        gpus=[[args.gpu]] if args.gpu is not None else None,
        mode=args.evaluation_mode,
    )
    if Path(sys.executable).resolve() != Path(config["deployment"]["python"]).resolve():
        parser.error("use deployment.python from the benchmark configuration")
    task = dict(task)
    if args.seed_file is not None:
        task["seed_file"] = str(args.seed_file.resolve(strict=True))
    if args.service_config is not None:
        config["services"]["config"] = str(args.service_config.resolve(strict=True))
    if args.seed_timeout_seconds is not None:
        if args.seed_timeout_seconds < 1:
            parser.error("--seed-timeout-seconds must be positive")
        config["runtime"]["execution_seconds"][task["tier"]] = args.seed_timeout_seconds
    if args.record_video is not None:
        config["runtime"]["record_video"] = args.record_video
    from robolab.benchmark.storage import output_path, prepare_storage

    root = output_path(args.output_dir)
    if root.exists() and any(root.iterdir()) and not args.resume:
        parser.error("output exists; use a fresh --output-dir or --resume")
    code = args.replay_code.resolve(strict=True)
    root.mkdir(parents=True, exist_ok=True)
    with ExitStack() as cleanup:
        previous = dict(os.environ)
        cleanup.callback(os.environ.update, previous)
        cleanup.callback(os.environ.clear)
        import tempfile

        cleanup.callback(setattr, tempfile, "tempdir", tempfile.tempdir)
        os.environ.update(prepare_storage(environment(config, root)))
        manifest = make_task_manifest(config, task, code)
        descriptor = code.parent / "bundle.json"
        bundle = (
            Builder.verify(read_json(descriptor))
            if descriptor.is_file()
            else Builder(root, None, manifest, None).initial()
        )
        if Path(bundle["code"]).read_bytes() != code.read_bytes():
            raise ValueError("submitted entry differs from sealed bundle")
        cancelled = Event()
        native = NativeTrials(
            root,
            config,
            task,
            worker_gpu_ids(config["runtime"], config["runtime"]["gpu_groups"][0]),
            cancelled=cancelled,
        )
        cache = ExecutionCache(root, run_trial=lambda b, m, d, a: native.run(b, m, d, a, phase=args.protocol))

        def stop(signum, frame):
            cancelled.set()
            raise KeyboardInterrupt(f"signal {signum}")

        for sig in (signal.SIGINT, signal.SIGTERM):
            cleanup.callback(signal.signal, sig, signal.signal(sig, stop))
        trials = []
        for seed in args.instance_ids:
            physical = bundle_execution_manifest(bundle, manifest, seed)
            physical["execution_config_hash"] = native_config_hash(config, task, args.protocol)
            if args.protocol != "ours_development":
                physical["capture_requirements"] = {}
            record, _ = cache.ensure(bundle, physical, stage_id=args.protocol, outer=0)
            trials.append(record["native_trial"])
    from robolab.benchmark.aspire_execution import summarize

    row = summarize(trials, args.instance_ids, combo_task="combo_skill_tasks" in args.task_file.parts)
    document = single_task_document(
        task_name=task["task_id"],
        model="frozen-replay",
        trials=row["trials"],
        git_commit="",
        git_dirty=True,
        elapsed_time_s=sum(t["execution_wall_seconds"] for t in row["trials"]),
        architecture="ours",
        protocol=args.protocol,
    )
    write_json(
        root / "benchmark_summary.json",
        document | {"run_status": "complete" if row["complete"] else "partial"},
    )
    return 0 if row["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
