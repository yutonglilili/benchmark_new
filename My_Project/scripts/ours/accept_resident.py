"""Explicit GPU acceptance: three uncached native requests, seed A -> B -> A.

This script starts Isaac/MPS. It is never invoked by offline tests or campaign
code. Supply a current frozen bundle; use a new dedicated output directory.
"""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import signal
import sys
from threading import Event

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",type=Path,default=ROOT/"configs/benchmark/ours_default.yaml")
    parser.add_argument("--task-id",required=True)
    parser.add_argument("--bundle",type=Path,required=True,help="Current frozen bundle.json")
    parser.add_argument("--seeds",nargs=2,type=int,required=True,metavar=("A","B"))
    parser.add_argument("--gpu",type=int,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args(argv)
    from robolab.benchmark.unified import resolve,environment
    from robolab.benchmark.storage import output_path,prepare_storage
    from robolab.benchmark.cuda_mps import MpsPool,cleanup_on_exit
    from policies.ours.tool_pool.builder import Builder
    from policies.ours.tool_pool.manifest import make_task_manifest
    from policies.ours.tool_pool.native import NativeTrials
    from policies.ours.tool_pool.execution import bundle_execution_manifest
    from policies.ours.tool_pool.storage import read_json,publish
    from policies.ours.tool_pool.resident_slots import SLOT

    config = resolve(args.config,"ours",tasks=[args.task_id],gpus=[[args.gpu]])
    if args.seeds[0] == args.seeds[1] or set(args.seeds)-set(config["seeds"]["development"]):
        parser.error("A and B must be different development seeds")
    root = output_path(args.output)
    root.mkdir(parents=True,exist_ok=False)
    publish(root/"resolved.json",config)
    task = config["selected_tasks"][0]
    bundle = Builder.verify(read_json(args.bundle.resolve(strict=True)))
    manifest = make_task_manifest(config,task,Path(bundle["code"]))
    publish(root/"task_manifest.json",manifest)
    publish(root/"bundle.json",bundle)
    cancelled = Event()
    records = []
    with ExitStack() as cleanup:
        previous = dict(os.environ)
        cleanup.callback(os.environ.update,previous)
        cleanup.callback(os.environ.clear)
        os.environ.update(prepare_storage(environment(config,root)))
        mps = MpsPool([args.gpu],root/"mps",enabled=config["runtime"]["cuda_mps"])
        cleanup.enter_context(cleanup_on_exit(mps.close))
        os.environ.update(mps.environment(dict(os.environ)))
        native = NativeTrials(root,config,task,[args.gpu],cancelled=cancelled)
        cleanup.enter_context(cleanup_on_exit(native.close))
        def stop(signum,frame):
            cancelled.set()
            raise KeyboardInterrupt(f"acceptance signal {signum}")
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
            cleanup.callback(signal.signal,sig,signal.signal(sig,stop))
        token = SLOT.set(0)
        cleanup.callback(SLOT.reset,token)
        for sequence,seed in enumerate([*args.seeds,args.seeds[0]]):
            # Direct existing NativeTrials interface: no ExecutionCache lookup,
            # cache-bypass parameter, attempt-rule change or formal re-scoring.
            directory = root/f"trial_{sequence:02d}_seed_{seed}"
            physical = bundle_execution_manifest(bundle,manifest,seed)
            record = native.run(bundle,physical,directory,sequence)
            publish(directory/"record.json",record)
            records.append(record)
            if not record["trusted_terminal"] or not record["process_tree_stopped"]:
                raise RuntimeError("native acceptance did not produce a trusted finalized trial")
        publish(root/"records.json",records)
        if len({r["execution_id"] for r in records}) != 3 or len({r["resident_job"] for r in records}) != 1:
            raise RuntimeError("acceptance did not execute three unique trials in the same resident")
        simulator=[r["trial_finish"].get("simulator_identity") for r in records]
        if (any(not s or not s.get("process") or not s.get("application_instance") for s in simulator)
                or any(s!=simulator[0] for s in simulator)):
            raise RuntimeError("acceptance did not prove the same Isaac process/application across A-B-A")
    publish(root/"acceptance.json",dict(executions=[r["execution_id"] for r in records],
        seeds=[*args.seeds,args.seeds[0]],resident_job=records[0]["resident_job"],simulator_identity=simulator[0],closed=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
