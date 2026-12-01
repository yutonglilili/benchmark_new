"""Evaluate a frozen Ours program using the campaign's native execution path."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import signal
from threading import Event

from robolab.benchmark.unified import ROOT, resolve, environment, worker_gpu_ids
from robolab.benchmark.storage import prepare_storage, output_path
from robolab.benchmark.cuda_mps import MpsPool,cleanup_on_exit
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.evaluation import evaluate_programs
from policies.ours.tool_pool.manifest import make_task_manifest
from policies.ours.tool_pool.native import NativeTrials
from policies.ours.tool_pool.storage import read_json, publish


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=ROOT/'configs/benchmark/ours_default.yaml')
    parser.add_argument('--task-file',type=Path,required=True)
    parser.add_argument('--replay-code',type=Path,required=True)
    parser.add_argument('--instance-ids',type=int,nargs='+',required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--gpu',type=int)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args(argv)
    config=resolve(args.config,'ours',gpus=[[args.gpu]] if args.gpu is not None else None)
    task=next(t for t in config['selected_tasks'] if (ROOT/t['task_file']).resolve()==args.task_file.resolve())
    root=output_path(args.output_dir)
    if root.exists() and any(root.iterdir()) and not args.resume:
        parser.error('output exists; use --resume')
    code=args.replay_code.resolve(strict=True)
    descriptor=code.parent/'bundle.json'
    bundle=Builder.verify(read_json(descriptor)) if descriptor.exists() else None
    if bundle is not None and Path(bundle['code']).resolve(strict=True) != code:
        raise ValueError(f'replay entry mismatch: requested={code}; descriptor={descriptor}; declared={bundle["code"]}')
    manifest=make_task_manifest(config,task,code)
    bundle=bundle if bundle is not None else Builder(root,None,manifest).initial()
    cancelled=Event()
    with ExitStack() as cleanup:
        previous=dict(os.environ)
        cleanup.callback(os.environ.update,previous)
        cleanup.callback(os.environ.clear)
        os.environ.update(prepare_storage(environment(config,root)))
        group=config['runtime']['gpu_groups'][0]
        mps=MpsPool(group,root/'mps',enabled=config['runtime']['cuda_mps'])
        cleanup.enter_context(cleanup_on_exit(mps.close))
        os.environ.update(mps.environment(dict(os.environ)))
        def stop(signum,frame):
            cancelled.set()
            raise KeyboardInterrupt(f'signal {signum}')
        for sig in (signal.SIGINT,signal.SIGTERM):
            cleanup.callback(signal.signal,sig,signal.signal(sig,stop))
        gpus=worker_gpu_ids(config['runtime'],group)
        native=NativeTrials(root,config,task,gpus,cancelled=cancelled)
        cleanup.enter_context(cleanup_on_exit(native.close))
        result=evaluate_programs(native,{bundle['program_id']:bundle},manifest,args.instance_ids,
                                root/'heldout','ours_heldout',workers=len(gpus),resume=args.resume)
    from robolab.eval.benchmark_results import single_task_document
    trials=result['candidates'][0]['trials']
    publish(root/'benchmark_summary.json',single_task_document(task_name=task['task_id'],model='frozen-replay',
        trials=trials,git_commit='',git_dirty=True,elapsed_time_s=sum(t['execution_wall_seconds'] for t in trials),
        architecture='ours',protocol='ours_heldout'))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
