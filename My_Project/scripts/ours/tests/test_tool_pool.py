"""Shared test paths. Experiment evidence stays on the data filesystem."""
from pathlib import Path
import os
from uuid import uuid4
PYTHON = "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python"
def work():
    root = Path(os.environ.get("OURS_TEST_OUTPUT", "/data-training/lyt/outputs/ours_v3_checks")) / uuid4().hex
    root.mkdir(parents=True)
    return root

def sealed_bundle(root, code='pass\n'):
    from policies.ours.tool_pool.builder import Builder
    return Builder(Path(root),None,{'dependency_lock_hash':'fixture-lock'}).seal(
        {'code.py':code,'tool_requirements.json':'{"aliases":[]}'},dict(tools={},aliases={},api={},sites=[]))


def write_program(folder, source, aliases=()):
    """Explicit A4 fixture delivery; no source inference or runtime defaults."""
    import json
    folder=Path(folder)
    (folder/'policy.py').write_text(source)
    (folder/'tool_requirements.json').write_text(json.dumps(dict(aliases=list(aliases))))


def stopped_attempt(root, attempt, bundle, manifest, sequence, *, stopped=True):
    """Original bound request and subreaper receipt; no processes are dispatched."""
    from robolab.benchmark.process_job import ProcessJobs, _fingerprint
    from policies.ours.tool_pool.execution import execution_key
    from policies.ours.tool_pool.storage import identity,publish
    job_id='native_'+identity(dict(key=execution_key(manifest),attempt=sequence,phase='ours_development'))
    request=dict(experiment_root=str(root),phase='ours_development',task=dict(task_id=manifest['task_id']),
                 seed=manifest['seed'],bundle=bundle,execution_manifest=manifest,
                 execution_id=identity(dict(job_id=job_id,root=str(root))))
    path=Path(attempt)/'request.json';publish(path,request)
    spec=dict(job_id=job_id,request=dict(argv=['native',str(path)]))
    jobs=ProcessJobs(Path(root)/'native-jobs');directory=jobs.directory(job_id)
    publish(directory/'request.json',spec)
    terminal=dict(job_id=job_id,request_identity=_fingerprint(spec),stop_scope='subreaper_owned_descendants_v2',
                  process_stop_cause='cancelled',process_tree_stopped=stopped)
    publish(directory/'result.json',terminal)
    return dict(execution_id=request['execution_id'],phase='development',
                stop_evidence=dict(request=str(path),request_identity=identity(request),job_id=job_id,terminal=terminal))

def trace_row(trace, monitor, *, execution='e', seed=1, program='p', outcome='failure'):
    """Seal a CPU trace fixture with its original accepted digest projection."""
    from policies.ours.tool_pool.storage import publish,read_json
    from policies.ours.tool_pool.native import sha_file
    source=read_json(trace)
    # Fixture construction only, before any record is accepted.
    Path(trace).unlink()
    source.update(complete=True,tool_call_index=source.get('tool_call_index',[]))
    source.setdefault('files',{})[str(monitor)]=sha_file(monitor)
    publish(trace,source)
    from policies.ours.tool_pool.execution import EXECUTION_FIELDS,execution_key
    manifest=dict.fromkeys(EXECUTION_FIELDS,'fixture')|dict(task_id='fixture-task',seed=seed)
    original=dict(execution_id=execution,seed_id=seed,trace_ref=str(trace),trace_checksum=sha_file(trace),
                  tool_call_index=source['tool_call_index'],task_id='fixture-task',source_program_hash=program,
                  phase='development',execution_key=execution_key(manifest),original_execution_manifest=manifest)
    return dict(execution_id=execution,seed=seed,program_id=program,task_outcome=outcome,
                trace_ref=str(trace),trace_checksum=sha_file(trace),execution_record=original)
